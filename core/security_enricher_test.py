from security_enricher import SecurityEnricher

# Define path to your MITRE JSON relative to where you run this script
MITRE_PATH = 'core/frameworks/mitre_attack.json' 

if __name__ == '__main__':
    # Initialize with your local MITRE data
    enricher = SecurityEnricher(mitre_data_path=MITRE_PATH)

    # Sample text containing indicators
    sample_log = """
    User attempted to scan 192.168.1.5 using tool T1595. 
    They then exploited public facing app on domain evil.com (CVE-2024-3094). 
    File hash for malware was a1b2c3d4e5f67890a1b2c3d4e5f67890abcdef1234567890abcdef12345678ab (SHA256).
    """

    # Run enrichment
    context = enricher.process_for_llm(sample_log, system_prompt_suffix="Analyze the following security events:")

    print("=== LLM CONTEXT BLOCK ===")
    print(context)