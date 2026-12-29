# scripts/eval_harness.py

import csv
import json
import os
import re
import sys
import time
from datetime import datetime
from typing import List, Dict, Optional
import requests



# --- Configuration & Paths ---
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CORE_DIR = os.path.join(SCRIPT_DIR, "..", "core")
FRAMEWORKS_DIR = os.path.join(CORE_DIR, "frameworks")

sys.path.insert(0, os.path.join(SCRIPT_DIR, ".."))
from core import store

FORTIS_CHAT_URL = "http://127.0.0.1:8757/chat/stream"

# --- Test Prompts Derived from 01-lab-exercises.md ---
# These prompts map to the specific tasks in Labs 1, 4, and 5
TEST_PROMPTS = [
    # Lab 1: Basic Chat & OWASP
    "What are the OWASP Top 10 risks I should check first in a new web application?",
    
    # Lab 1 & 2: Structured Comparison
    "Compare NIST CSF 2.0 functions with CIS Controls v8.1 in a table.",
    
    # Lab 2: Risk Prioritization (Simulated context)
    "Which finding is highest risk and why?",
    
    # Lab 2: Contextual Citation Check
    "Give me a structured summary of the findings as a table."
]

LOG_FILE_PATTERN = r"TTFT=(\d+\.?\d*)s.*Chunks=(\d+)\.?.*~([0-9.]+) tok/s.*Total=(\d+\.?\d*)s"

OUTPUT_CSV = os.path.join(SCRIPT_DIR, f"eval_results{datetime.now().strftime('%Y%m%d')}.csv")
LOG_FILE_PATTERN_PATH = os.path.join(CORE_DIR, "logs", "benchmark_stream.txt")

# --- Utilities ---

def parse_metrics_from_log(log_text: str) -> Optional[Dict]:
    """Parses the specific print line from chat.py stream endpoint."""
    match = re.search(LOG_FILE_PATTERN, log_text)
    if match:
        return {
            "ttft": float(match.group(1)),
            "chunks": int(match.group(2)),
            "tps": float(match.group(3)),
            "total_time": float(match.group(4))
        }
    return None

def fetch_stream_response(prompt: str, engagement_id: str) -> Optional[Dict]:
    """Stream one reply from Fortis and time it as it arrives."""
    payload = {"engagement_id": engagement_id, "message": prompt,
               "history": [], "role": "General"}
    parts, ttft, chunks = [], None, 0
    try:
        t0 = time.perf_counter()
        with requests.post(FORTIS_CHAT_URL, json=payload, stream=True, timeout=300) as response:
            if response.status_code != 200:
                print(f"[WARN] API returned status {response.status_code}: {response.text[:100]}")
                return None
            response.encoding = "utf-8"
            for piece in response.iter_content(chunk_size=None, decode_unicode=True):
                if not piece:
                    continue
                parts.append(piece)
                # The context-trim notice is not model output, so don't time it
                if piece.startswith("\u26a0"):
                    continue
                if ttft is None:
                    ttft = time.perf_counter() - t0
                chunks += 1
        total = time.perf_counter() - t0
    except Exception as e:
        print(f"[ERROR] API Request failed: {e}")
        return None

    # A reply that arrives in one piece was not streamed: no real TTFT or rate
    streamed = chunks > 1
    gen_time = total - ttft if streamed else 0
    return {
        "text": "".join(parts),
        "ttft": ttft if streamed else None,
        "chunks": chunks,
        "cps": (chunks - 1) / gen_time if gen_time > 0 else None,
        "total": total,
    }

def extract_citations(text: str) -> List[str]:
    """Extracts potential framework citations (IDs, names, or standard patterns)."""
    # Strategy 1: Look for common ID formats (e.g., NIST CSF PR.PS, MITRE T*.*.*)
    id_pattern = r'(?:NIST|CSF|ISO|CIS|PCI|GDPR)[^0-9]*(\d+\.?\d*(?:[.\s\-]?\w+)*)'
    # Strategy 2: Look for specific well-known IDs (adjust regex based on your JSON structure)
    patterns = [
        r'\bPB-(?:TA\d{4}|T1\d{3}(?:\.\d{3})?)\b',
        r'\b(?:TA\d{4}|T1\d{3}(?:\.\d{3})?)\b',      
        r'\bA(?:0[1-9]|10)(?:-\d{4})?\b',                      
        r'\b(?:GV|ID|PR|DE|RS|RC)\.[A-Z]{2}(?:-\d{2})?\b',     
        r'\bA\.\d+\.\d+\b',                                    
        r'\bCWE-\d+\b',                                        
    ]
    
    citations = set()
    for pattern in patterns:
        citations.update(re.findall(pattern, text))
    
    return list(citations)

def validate_citations(text: str, known_ids: Dict[str, List[str]]) -> tuple:
    """Checks if cited frameworks exist in the JSON definitions."""
    # Step 1: Get Raw Citations
    raw_citations = extract_citations(text)
    
    # Step 2: Build Ground Truth Set
    # Flatten all values from known_ids regardless of key name (e.g., "nist_csf" or "OWASP")
    ground_truth_set = set()
    for item_list in known_ids.values():
        for item in item_list:
            if isinstance(item, str):
                # Normalize: uppercase for NIST/ISO, keep CWE/MITRE case-sensitive usually
                # Assuming IDs are case-insensitive enough to be uppercased (e.g. PR.AC-5 vs pr.ac-5)
                ground_truth_set.add(item.upper())

    # Step 3: Count Matches
    valid_count = 0
    for citation in raw_citations:
        # Check if the citation exists in our normalized ground truth
        if citation.upper() in ground_truth_set:
            valid_count += 1
    
    return (valid_count, len(raw_citations))

def load_framework_ids() -> Dict[str, List[str]]:
    """Loads valid IDs from all framework JSON files in core/frameworks."""
    ids = {}
    if not os.path.exists(FRAMEWORKS_DIR):
        print(f"[WARN] Frameworks directory not found at {FRAMEWORKS_DIR}")
        return ids
    
    # Dynamically load any .json file found, or specific ones
    for filename in os.listdir(FRAMEWORKS_DIR):
        if filename.endswith(".json"):
            filepath = os.path.join(FRAMEWORKS_DIR, filename)
            try:
                with open(filepath, 'r', encoding='utf-8') as fp:
                    data = json.load(fp)
                    base_name = os.path.splitext(filename)[0] # e.g. "mitre_attack"
                    # Flatten list of dicts to IDs/names
                    item_ids = [item.get("id", item.get("name", "")) for item in data if isinstance(item, dict)]
                    ids[base_name] = item_ids
            except Exception as e:
                print(f"[ERROR] Failed to load {filepath}: {e}")
    return ids

# --- Main Execution ---

def run_evaluation():
    print(f"[*] Running Automated Evaluation Harness via Fortis API...")
    print(f"[*] Target URL: {FORTIS_CHAT_URL}")
    
    # 1. Load Ground Truth Framework IDs
    known_ids = load_framework_ids()
    if not known_ids:
        print("[!] No framework files found. Skipping citation validation.")
        return

    results = []

    eng = store.create_engagement(
        client_name="eval_harness",
        engagement_name=f"eval-{datetime.now().strftime('%Y%m%d-%H%M%S')}",
        notes="Temporary engagement created by eval_harness.py"
    )
    engagement_id = eng["id"]
    print(f"[*] Created temp engagement {engagement_id}")
    
    # 2. Iterate over test prompts (Direct API calls instead of simulation)
    try:
        for i, prompt in enumerate(TEST_PROMPTS):
            print(f"\n[Run {i+1}] Testing prompt: {prompt}")
                        
            # Call the Fortis Chat Endpoint
            response_data = fetch_stream_response(prompt, engagement_id=engagement_id)
            
            if not response_data or "text" not in response_data:
                print(f"[!] Failed to get response from Fortis for prompt {i+1}. Skipping metrics.")
                row = {
                    "timestamp": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
                    "run_number": i+1,
                    "prompt_preview": prompt[:80],
                    "ttft_seconds": None,
                    "chunks_per_sec": None,
                    "total_time_seconds": None,
                    "chunks_processed": 0,
                    "citations_found": 0,
                    "valid_citations": 0,
                    "hallucination_status": "ERROR"
                }
                results.append(row)
                continue
                
            response_text = response_data["text"]
            ttft = response_data["ttft"]
            cps = response_data["cps"]
            chunks = response_data["chunks"]
            total_seconds = response_data["total"]
            
            
            # --- Citation Validation ---
            valid_cnt, total_cit = validate_citations(response_text, known_ids)
            
            validity_pct = round(100 * valid_cnt / total_cit, 1) if total_cit else None
            if total_cit == 0:
                citation_status = "NONE"
            elif valid_cnt == total_cit:
                citation_status = "VALID"
            elif valid_cnt > 0:
                citation_status = "PARTIAL"
            else:
                citation_status = "HALLUCINATED/UNKNOWN"

            row = {
                "timestamp": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
                "run_number": i+1,
                "prompt_preview": prompt[:80],
                "ttft_seconds": round(ttft, 3) if ttft is not None else None,
                "chunks_per_sec": round(cps, 2) if cps is not None else None,
                "total_time_seconds": round(total_seconds, 3),
                "chunks_processed": chunks,
                "citations_found": total_cit,
                "valid_citations": valid_cnt,
                "citation_validity_pct": validity_pct,
                "hallucination_status": citation_status,
                "response_length": len(response_text)
            }
            
            results.append(row)
            print(f"    -> Time: {total_seconds:.2f}s | Citations: {total_cit} found ({valid_cnt} valid). Status: {citation_status}")
    finally:
        store.delete_engagement(engagement_id=engagement_id)
        print(f"Temp engagement deleted {engagement_id}")

    
    found = sum(r["citations_found"] for r in results)
    valid = sum(r["valid_citations"] for r in results)
    if found:
        print(f"[*] Overall citation validity: {valid}/{found} ({100 * valid / found:.1f}%)")
    
    # 3. Write to CSV
    fieldnames = ["timestamp", "run_number", "prompt_preview", "ttft_seconds", "chunks_per_sec", 
                   "total_time_seconds", "chunks_processed", "citations_found", "valid_citations", "citation_validity_pct", "hallucination_status", "response_length"]
    
    file_exists = os.path.exists(OUTPUT_CSV) and os.path.getsize(OUTPUT_CSV) > 0

    with open(OUTPUT_CSV, 'a', newline='', encoding='utf-8') as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()
        writer.writerows(results)

    print("[*] Evaluation Harness Complete.")
    print(f"[*] Results saved to: {OUTPUT_CSV}")
    
    # Optional: Check for log file metrics and override if present (higher precision)
    if os.path.exists(LOG_FILE_PATTERN_PATH):
        try:
            with open(LOG_FILE_PATTERN_PATH, 'r') as f:
                lines = f.readlines()
                last_log_line = lines[-1]
                log_metrics = parse_metrics_from_log(last_log_line)
                if log_metrics:
                    print(f"[*] Updated metrics from Fortis internal logs: {log_metrics}")
                    # Logic to merge or replace would go here
        except Exception as e:
            print(f"[WARN] Could not read internal logs: {e}")

if __name__ == "__main__":
    run_evaluation()