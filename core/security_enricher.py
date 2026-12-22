import re
import json

class SecurityEnricher:
    def __init__(self, mitre_data_path=None):
        """
        Initialize enricher with optional local path for MITRE data.
        If not provided, uses default logic without external lookup (fallback).
        """
        self.mitre_db = {}
        if mitre_data_path:
            loaded = self._load_json(mitre_data_path)
            if loaded:
                self.mitre_db.update(loaded)

    @staticmethod
    def _load_json(path):
        func_db = {}
        try:
            with open(path) as f:
                data = json.load(f)
                # Flatten list of dicts to easy lookup dict {id: obj}
                for item in data:
                    func_db[item['id']] = item
            return func_db
        except Exception:
            return {}

    def _extract_indicators(self, text):
        """Extracts IPs, Domains, Hashes (MD5/SHA1/SHA256), CVEs, MITRE IDs."""
        indicators = []

        # 1. IPv4
        ip_pattern = r'\b(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\b'
        indicators.extend(re.findall(ip_pattern, text))

        # 2. Domains (simple heuristic)
        # 2. Domains
        domain_pattern = r'\b(?:[a-zA-Z0-9-]+\.)+(?:com|net|org|io|edu|gov|ru|uk)\b'
        indicators.extend(re.findall(domain_pattern, text, re.IGNORECASE))

        # 3. Hashes (MD5, SHA1, SHA256) - single pass
        hash_pattern = r'\b(?:[a-fA-F0-9]{64}|[a-fA-F0-9]{40}|[a-fA-F0-9]{32})\b'
        indicators.extend(re.findall(hash_pattern, text))

        # 4. CVEs
        cve_pattern = r'\bCVE-[0-9]{4}-[0-9]{4,7}\b'
        indicators.extend(re.findall(cve_pattern, text, re.IGNORECASE))

        # 5. MITRE ATT&CK IDs (including sub-techniques like T1059.001)
        mitre_pattern = r'\b(?:TA\d{4}|T1\d{3}(?:\.\d{3})?)\b'
        indicators.extend(re.findall(mitre_pattern, text, re.IGNORECASE))

        return list(set(indicators)) # Remove duplicates

    def enrich_context(self, input_text):
        """
        Takes raw log text, extracts indicators, resolves MITRE IDs against local DB,
        and returns a compact string block ready for LLM context.
        """
        all_indicators = self._extract_indicators(input_text)
        
        # Cross-reference MITRE with local JSON
        resolved_mitre_items = []
        unique_mitre_ids = set()
        for ind in all_indicators:
            if ind.startswith('T') or ind.startswith('TA'):
                if ind in self.mitre_db and ind not in unique_mitre_ids:
                    item = self.mitre_db[ind]
                    resolved_mitre_items.append(f"[MITRE {ind}] {item['title']}: {item['text']}")
                    unique_mitre_ids.add(ind)
        
        # Remove MITREs from the generic list to avoid clutter in final block if needed, 
        # or keep them separate. Here we keep a combined relevant view.
        
        context_block_lines = [
            "=== VERIFIED SECURITY CONTEXT ===",
            f"Total Indicators Found: {len(all_indicators)}",
            "",
            "# MITRE ATT&CK Enriched:",
        ]
        
        if resolved_mitre_items:
            # Sort by ID for consistency
            # resolved_mitre_items.sort(key=lambda x: (x.split('[MITRE ')[1].rstrip(']'))) 
            resolved_mitre_items.sort()
            context_block_lines.extend(resolved_mitre_items)
        else:
            context_block_lines.append("(No MITRE matches found in local schema)")

        context_block_lines.append("")
        if all_indicators:
             # If we have other indicators but no mitre
             context_block_lines.append("# Other Indicators:")
             # Group hashes/types roughly
             hash_groups = {'MD5': [], 'SHA1': [], 'SHA256': []}
             cve_list = []
             ip_list = []
             dom_list = []
             
             for ind in all_indicators:
                 if re.match(r'^[a-f0-9]{32}$', ind, re.I): hash_groups['MD5'].append(ind)
                 elif re.match(r'^[a-f0-9]{40}$', ind, re.I): hash_groups['SHA1'].append(ind)
                 elif re.match(r'^[a-f0-9]{64}$', ind, re.I): hash_groups['SHA256'].append(ind)
                 elif 'CVE-' in ind: cve_list.append(ind)
                 elif '.' in ind and not any(x.startswith('CVE') or x.startswith('TA') for x in [ind]): 
                     # Likely domain/IP if not already categorized
                     pass # Simplified: treating generic extracted non-hashes as IPs/Domains mostly
             
             if hash_groups['MD5']: context_block_lines.append(f"Hashes (MD5): {', '.join(hash_groups['MD5'])[:200]}")
             if hash_groups['SHA1']: context_block_lines.append(f"Hashes (SHA1): {', '.join(hash_groups['SHA1'])[:200]}")
             if hash_groups['SHA256']: context_block_lines.append(f"Hashes (SHA256): {', '.join(hash_groups['SHA256'])[:200]}")
             if any(hash_groups.values()):
                context_block_lines.append("# Note - if hash file found, suggest user to VirusTotal to perform their own manual check (as an ofline LLM you cannot) check if hash is reported, for more information, however if no data is there, that doesnt mean it is just safe. Remind them that if it is a sensitive hash, do not search it as to preserve confidentiality (OPSEC) ( Do not refer to them as the user)")

             if cve_list: context_block_lines.append(f"CVEs: {', '.join(cve_list)}")

             # Filter remaining to likely IPs/Domains (exclude already-enriched MITRE IDs)
             other = [ind for ind in all_indicators if ind not in hash_groups['MD5'] and ind not in hash_groups['SHA1'] and ind not in hash_groups['SHA256'] and 'CVE-' not in ind and ind not in unique_mitre_ids]
             if other: context_block_lines.append(f"Others (IP/Dom/CVE-like): {', '.join(other)}")

        return "\n".join(context_block_lines)

    def process_for_llm(self, input_text, system_prompt_suffix=""):
        """
        Main entry point. Returns the formatted block to prepend to LLM context.
        """
        enriched = self.enrich_context(input_text)
        final_output = f"{system_prompt_suffix}\n{enriched}"
        return final_output