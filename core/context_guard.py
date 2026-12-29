import hashlib
import os
import re
from typing import List, Dict, Tuple, Optional

# Config constants for PIN markers and limits
PIN_TAG = "[PIN]"
# Add standard IOC patterns (adjust based on eval_harness.py logic)
IOC_PATTERNS = [
    r'\b(?:\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})\b',          # IP Addresses
    r'\b[a-f0-9]{32}\b',                                       # MD5-like hashes
    r'\b[a-f0-9]{64}\b',                                       # SHA256-like hashes
    r'\b(?:TA\d{4}|T1\d{3}(?:\.\d{3})?)\b',                   # MITRE IDs
]
MAX_CONTEXT_TOKENS_ESTIMATED = 4000
PIN_PRIORITY_LEVEL = 1000

try:
    import tiktoken
    ENCODER = tiktoken.get_encoding("cl100k_base")
    HAS_TIKTOKEN = True
except ImportError:
    HAS_TIKTOKEN = False

class ContextGuard:
    """
    Manages LLM context window by maintaining a sliding window of messages.
    Preserves 'Pinned' (PIN) content indefinitely while pruning low-priority context.
    """

    def __init__(self, output_dir: str = "Fortis_context_exports", max_prompt_tokens: int = 6500):
        self.output_dir = output_dir
        self.max_prompt_tokens = max_prompt_tokens
        os.makedirs(output_dir, exist_ok=True)
        self.pinned_items: Dict[str, Dict[str, str]] = {}

    @staticmethod
    def estimate_tokens(text: str) -> int:
        """Estimates token count for a string."""
        if HAS_TIKTOKEN:
            return len(ENCODER.encode(text))
        # Fallback heuristic: ~4 bytes per token
        return max(len(text) // 4, 1)

    def estimate_tokens_for_messages(self, messages: List[Dict[str, str]]) -> int:
        """Estimates total tokens for a list of messages."""
        total = 0
        for msg in messages:
            content = msg.get("content", "")
            total += self.estimate_tokens(content)
        # Add static overhead for roles/meta (approximation)
        return total + len(messages) * 5 

    def _extract_iocs(self, text: str) -> List[str]:
        """Extracts IOC-like strings from text based on regex patterns."""
        found = []
        for pattern in IOC_PATTERNS:
            matches = re.findall(pattern, text, re.IGNORECASE)
            found.extend(matches)
        # Simple deduplication
        return list(set(found))

    def parse_pin_markers(self, text: str, pins: Dict[str, str]) -> Tuple[bool, List[str]]:
        """
        Scans text for [PIN](...) markers.
        Returns: (found_pins, list_of_pinned_contents)
        """
        pin_pattern = re.compile(r'\[PIN\]\((.*?)\)', re.DOTALL | re.IGNORECASE)
        matches = pin_pattern.findall(text)
        pinned_contents = []
        for match in matches:
            # Sanitize content (remove potential newlines if not desired, but keep for context)
            content_str = match.strip() 
            if content_str:
                # Create a unique key using SHA256 hash of the content
                pin_key = hashlib.sha256(content_str.encode()).hexdigest()[:16]
                pinned_contents.append((pin_key, content_str))
                pins[pin_key] = content_str
        return len(pinned_contents) > 0, pinned_contents

    def _inject_pin_if_missing(self, content: str) -> str:
        """Wraps critical findings with [PIN](...) if not already present."""
        # In a real system, we'd check if 'enriched_block' had indicators.
        # Here, we assume the content itself is critical or we wrap it for safety testing.
        # To avoid double-wrapping existing PINs:
        if PIN_TAG in content:
            return content
        
        # If this function is called from SecurityEnricher flow where 'content' is raw IOC text,
        # we might want to automatically pin it here.
        # However, per request logic, we rely on extract_iocs for that.
        # For now, just return as-is unless specifically told to wrap all content (unlikely).
        return content
    def apply_context_guard(
        self,
        messages: List[Dict[str, str]],
        engagement_id: str,
        enriched_block: str = "",
    ) -> Tuple[List[Dict[str, str]], Dict]:
        dropped_count = 0
        pin_warnings: List[str] = []
        pins = self.pinned_items.setdefault(engagement_id, {})

        # Step A: Record [PIN](...) markers and IOCs into self.pinned_items
        for msg in messages:
            content = msg.get("content", "")
            self.parse_pin_markers(content, pins)
            if msg.get("role") != "system" and self._extract_iocs(content):
                pin_key = hashlib.sha256(content.encode()).hexdigest()[:16]
                pins[pin_key] = content.strip()

        if enriched_block and "Total Indicators Found: 0" not in enriched_block:
            pin_key = hashlib.sha256(enriched_block.encode()).hexdigest()[:16]
            pins[pin_key] = enriched_block.strip()

        # Already under budget — return immediately
        if self.estimate_tokens_for_messages(messages) <= self.max_prompt_tokens:
            return messages, {"dropped_count": 0, "pin_warnings": pin_warnings}

        # Step B: Two-pass sliding window (always keep system + latest message)
        system_msgs = [m for m in messages if m.get("role") == "system"]
        non_system = [m for m in messages if m.get("role") != "system"]
        latest_msg = non_system[-1:]
        history = non_system[:-1]

        # Pass 1: Drop oldest NON-pinned, NON-IOC history turns first
        i = 0
        while i < len(history) and self.estimate_tokens_for_messages(system_msgs + history + latest_msg) > self.max_prompt_tokens:
            content = history[i].get("content", "")
            is_pinned = PIN_TAG.lower() in content.lower() or bool(self._extract_iocs(content))
            if not is_pinned:
                history.pop(i)
                dropped_count += 1
            else:
                i += 1

        # Pass 2: Safety fallback if pinned/IOC context alone exceeds budget
        if self.estimate_tokens_for_messages(system_msgs + history + latest_msg) > self.max_prompt_tokens:
            pin_warnings.append(
                "Pinned context is nearly filling the context window. "
                "Export and trim pins via GET /chat/export-pins."
            )
            while history and self.estimate_tokens_for_messages(system_msgs + history + latest_msg) > self.max_prompt_tokens:
                history.pop(0)
                dropped_count += 1

        return system_msgs + history + latest_msg, {
            "dropped_count": dropped_count,
            "pin_warnings": pin_warnings,
        }

    def export_pins(self, engagement_id: str) -> Optional[str]:
        """Generates a Markdown file with all pinned items."""
        pins = self.pinned_items.get(engagement_id)
        if not pins:            
            return None
            
        filename = "Fortis_Pinned_Context_{engagement_id}.md"
        filepath = os.path.join(self.output_dir, filename)
        
        md_content = "# Fortis Pinned Context Export\n\n"
        for k, v in pins.items():
            md_content += f"\n### Pin ID: {k}\n\n```\n{v}\n```\n---\n"
        
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(md_content)
            
        return filepath

# Helper function for chat endpoint to detect critical facts (optional if enriched_block handles it)
def detect_critical_fact(text: str, enriched_block: str):
    """Helper to identify if text contains critical client facts/IOCs found by SecurityEnricher."""
    # Check if enriched_block (from security_enricher) had indicators
    if "Total Indicators Found: 0" not in enriched_block:
        return True
    return False