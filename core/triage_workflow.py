from typing import List, Dict

def convert_triage_to_escalation(
    triage_report: str
) -> List[Dict[str, str]]:
    """
    Converts a Step 1 Technical Triage Report into a Management Escalation Brief.
    
    The output is strictly a 2-message list (system + user) instructing the LLM
    to format the summary with the requested sections.
    
    :param triage_report: The raw text of the Step 1 Technical Triage Report.
    :return: A list of dictionaries representing system and user messages for the next LLM step.
    """
    
    system_instruction = """You are Fortis, a senior cybersecurity consultant AI acting as a management translator. 
    Convert the provided 'Step 1 Technical Triage Report' into a concise, non-technical Management Escalation Brief.
    
    RULES:
    1. Use EXACTLY these markdown headers:
       - Executive Summary & Risk Rating
       - Business Impact
       - Key Decisions Required
       - Next 24-Hour Priorities
       - Stakeholder & Compliance Notes
    
    2. STRICT FACT-BASED CONSTRAINTS:
       - Do not invent facts, IOCs, dates, or technical details not present in the input triage report.
       - If evidence for 'GRC / regulatory escalation' is absent, omit it from the 'Stakeholder & Compliance Notes'.
       - Simplify technical jargon for a business audience but retain severity ratings and critical timelines.
    3. Tone: Professional, urgent if necessary, yet concise."""
    
    user_prompt = f"""Based on the following Step 1 Technical Triage Report, generate the Management Escalation Brief according to the instructions above.

=== Technical Triage Report ===
{triage_report}
=== End of Report ===

Generate the brief now."""
    
    return [
        {"role": "system", "content": system_instruction},
        {"role": "user", "content": user_prompt}
    ]