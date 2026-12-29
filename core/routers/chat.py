import time
from typing import List, Dict, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from .. import rag, store
from .. import report_intent as ri
from ..config import settings
from ..condense import condense_query
from ..rag import ROLE_PRESETS
from ..structured import FORMAT_INSTRUCTIONS, REPAIR_INSTRUCTIONS, detect_structured_output_request, reply_has_valid_diagram, is_valid_gfm_table
from .report import generate_report_result
from engine import chat, chat_stream
from core.security_enricher import SecurityEnricher
from core.triage_workflow import convert_triage_to_escalation

from ..context_guard import ContextGuard
context_guard = ContextGuard()
enricher = SecurityEnricher(mitre_data_path="core/frameworks/mitre_attack.json")
router = APIRouter(prefix="/chat", tags=["chat"])


class ChatRequest(BaseModel):
    engagement_id: str
    message: str
    history: Optional[List[Dict[str, str]]] = None
    role: Optional[str] = None


def _require_engagement(engagement_id: str) -> None:
    if not store.get_engagement(engagement_id):
        raise HTTPException(404, f"Engagement '{store.clean(engagement_id)}' not found. Create or select one first.")

    

async def _persist_turn(engagement_id: str, user_text: str, assistant_text: str) -> None:
    """Best-effort persistence of a chat turn; a failed write must never break
    the chat reply itself."""
    try:
        store.append_chat_message(engagement_id, "user", user_text)
        store.append_chat_message(engagement_id, "assistant", assistant_text)
    except Exception:
        pass


async def run_structured_turn(engagement_id: str, message: str, history, intent: str, role: Optional[str] = None) -> str:
    if role is not None and role not in ROLE_PRESETS:
        role = None
    messages = rag.build_chat_messages(engagement_id, message, history, role=role)
    messages[-1]["content"] += "\n\n" + FORMAT_INSTRUCTIONS[intent]
    reply = await chat(messages)
    
    valid = reply_has_valid_diagram(reply) if intent == "diagram" else is_valid_gfm_table(reply)
    if not valid:
        repair_history = history[-12:] + [{"role": "assistant", "content": reply}]
        messages = rag.build_chat_messages(engagement_id, REPAIR_INSTRUCTIONS[intent], repair_history, role=role)
        messages[-1]["content"] += "\n\nOriginal request: " + message
        reply = await chat(messages)
    
    return reply


@router.post("")
async def chat_endpoint(req: ChatRequest):
    _require_engagement(req.engagement_id)
    req.message = store.clean(req.message)  

    if req.history:
        for entry in req.history:
            entry["content"] = store.clean(entry.get("content", ""))
    fmt = ri.detect_report_request(req.message)
   
    if fmt:
        if ri.is_stub_backend():
            reply = ri.chat_stub_gate_reply()
            await _persist_turn(req.engagement_id, req.message, reply)
            return {"reply": reply}
        result = await generate_report_result(req.engagement_id, fmt, req.message)
        if "error" in result:
            raise HTTPException(result.get("status", 400), result["error"])
        reply = ri.format_report_reply(result, ri.is_stub_backend())
        await _persist_turn(req.engagement_id, req.message, reply)
        return {"reply": reply}
    role = req.role if req.role in ROLE_PRESETS else None
    retrieval_query = await condense_query(req.history, req.message, settings.rag_level)
    intent = detect_structured_output_request(req.message)

    if intent:
        reply = await run_structured_turn(req.engagement_id, req.message, req.history or [], intent, role)
        await _persist_turn(req.engagement_id, req.message, reply)
        return {"reply": reply}
    messages = rag.build_chat_messages(req.engagement_id, req.message, req.history, role=role, retrieval_query=retrieval_query)

    enriched_block = enricher.process_for_llm(req.message)
    if "Total Indicators Found: 0" not in enriched_block:    
        print(enriched_block, flush=True)                    
        messages.append({"role": "system", "content": enriched_block})

    cleaned_messages, meta_data = context_guard.apply_context_guard(messages, req.engagement_id, enriched_block)
    warning_prfix = ""
    if meta_data.get("dropped_count", 0) > 0 or bool(meta_data.get("pin_warnings")):
        dropped = meta_data.get("dropped_count", 0)
        warning_prfix = (
            f"⚠️ **Context Window Notice:** {dropped} older message(s) trimmed to stay within budget. "
            f"Pinned facts (`[PIN]`) and IOCs are preserved — "
            f"[Download Fortis_Pinned_Context.md](/chat/export-pins?engagement_id={req.engagement_id})\n\n"
        )

    final_message = cleaned_messages
    if warning_prfix:
        final_message.insert(-1, {"role": "system", "content": f"{warning_prfix} Please review pinned findings carefully."})

    reply = await chat(final_message)
    await _persist_turn(req.engagement_id, req.message, reply)
    return {"reply": reply}

@router.get("/export-pins")
async def export_pins_endpoint(engagement_id: str):
    """Returns a Markdown file with all pinned context items."""
    _require_engagement(engagement_id)
    path = context_guard.export_pins(engagement_id)
    if path:
        # In a real app, read file content and return as text or attachment
        # For now, returning path (or you could read content here)
        from fastapi.responses import FileResponse
        return FileResponse(path, media_type="text/markdown", filename="Fortis_Pinned_Context.md")
    else:
        raise HTTPException(404, "No pinned context items to export.")

@router.post("/stream")
async def chat_stream_endpoint(req: ChatRequest):
    _require_engagement(req.engagement_id)
    req.message = store.clean(req.message)

    if req.history:
        for entry in req.history:
            entry["content"] = store.clean(entry.get("content", ""))
    fmt = ri.detect_report_request(req.message)
    if fmt:
        if ri.is_stub_backend():
            async def gate_generator():
                reply = ri.chat_stub_gate_reply()
                await _persist_turn(req.engagement_id, req.message, reply)
                yield reply
            return StreamingResponse(gate_generator(), media_type="text/plain")
        result = await generate_report_result(req.engagement_id, fmt, req.message)
        if "error" in result:
            raise HTTPException(result.get("status", 400), result["error"])
        reply = ri.format_report_reply(result, ri.is_stub_backend())
        await _persist_turn(req.engagement_id, req.message, reply)
        async def generator():
            yield reply
        return StreamingResponse(generator(), media_type="text/plain")
    
    role = req.role if req.role in ROLE_PRESETS else None
    retrieval_query = await condense_query(req.history, req.message, settings.rag_level)
    intent = detect_structured_output_request(req.message)

    if intent:
        reply = await run_structured_turn(req.engagement_id, req.message, req.history or [], intent, role)
        await _persist_turn(req.engagement_id, req.message, reply)
        async def generator():
            yield reply
        return StreamingResponse(generator(), media_type="text/plain")
    messages = rag.build_chat_messages(req.engagement_id, req.message, req.history, role=role, retrieval_query=retrieval_query)

    enriched_block = enricher.process_for_llm(req.message)
    if "Total Indicators Found: 0" not in enriched_block:        
        print(enriched_block, flush=True)            
        messages.append({"role": "system", "content": enriched_block})

    cleaned_messages, meta_data = context_guard.apply_context_guard(messages, req.engagement_id, enriched_block)
    warning_prfix = ""
    if meta_data.get("dropped_count", 0) > 0 or bool(meta_data.get("pin_warnings")):
        dropped = meta_data.get("dropped_count", 0)
        warning_prfix = (
            f"⚠️ **Context Window Notice:** {dropped} older message(s) trimmed to stay within budget. "
            f"Pinned facts (`[PIN]`) and IOCs are preserved — "
            f"[Download Fortis_Pinned_Context.md](/chat/export-pins?engagement_id={req.engagement_id})\n\n"
        )
        

    final_message = cleaned_messages
    if warning_prfix:
        final_message.insert(-1, {"role": "system", "content": f"{warning_prfix}"})


    async def generator():
        acc = []
        if warning_prfix:
            acc.append(warning_prfix)
            yield warning_prfix
        t0 =  time.perf_counter()
        ttft = None
        chunks = 0
        async for token in chat_stream(final_message):
            if ttft is None:
                ttft = time.perf_counter() - t0
            chunks += 1
            acc.append(token)
            yield token

        if req.role == "soc_triage":
            step1_text = "".join(acc)
            divider = "\n\n---\n\n## Step 2: Management Escalation Brief\n\n"
            acc.append(divider)
            yield divider
            brief_messages = convert_triage_to_escalation(step1_text)
            async for token in chat_stream(brief_messages):
                acc.append(token)
                yield token
        
        total = time.perf_counter() - t0
        tps = chunks / total if total > 0 else 0
        print(
            f"TTFT={ttft or 0:.2f}s |  Chunks={chunks} | ~{tps:.1f} tok/s | Total={total:.2f}s |",
            flush=True,
        )
        await _persist_turn(req.engagement_id, req.message, "".join(acc))

    return StreamingResponse(generator(), media_type="text/plain")


@router.get("/history/{engagement_id}")
async def chat_history(engagement_id: str, limit: int = 500):
    _require_engagement(engagement_id)
    try:
        turns = store.get_chat_history(engagement_id, limit=limit)
    except (KeyError, ValueError):
        raise HTTPException(404, f"Engagement '{store.clean(engagement_id)}' not found.")
    return {"engagement_id": store.clean(engagement_id), "turns": turns}


@router.delete("/history/{engagement_id}")
async def chat_history_clear(engagement_id: str, confirm: bool = False):
    _require_engagement(engagement_id)
    if not confirm:
        raise HTTPException(400, "Pass confirm=true to delete chat history for this engagement.")
    removed = store.clear_chat_history(engagement_id)
    return {"engagement_id": store.clean(engagement_id), "removed": removed}
