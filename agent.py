"""LangGraph agent: intake -> extract -> plan -> approve (human in the loop)."""
import base64
import json
import os
import re
from datetime import date
from typing import Optional, TypedDict

from anthropic import Anthropic
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel, Field, ValidationError

import db

VALID_TYPES = ("event", "fee", "item_to_bring", "holiday", "fyi")


def get_model() -> str:
    return os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")


def get_client() -> Anthropic:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        try:
            import streamlit as st

            key = st.secrets.get("ANTHROPIC_API_KEY")
        except Exception:
            key = None
    return Anthropic(api_key=key) if key else Anthropic()


class ExtractedItem(BaseModel):
    type: str = Field(pattern="^(event|fee|item_to_bring|holiday|fyi)$")
    title: str
    date: Optional[str] = None
    time: Optional[str] = None
    amount_inr: Optional[float] = None
    action_needed: str = ""
    confidence: float = Field(ge=0, le=1)
    source_quote: str = ""


class ItemList(BaseModel):
    items: list[ExtractedItem]


class AgentState(TypedDict, total=False):
    text: Optional[str]
    file_b64: Optional[str]
    file_media_type: Optional[str]  # image/png, image/jpeg, application/pdf
    content_blocks: list
    items: list  # list of dicts
    trace: list


# ---------- nodes ----------

def intake(state: AgentState) -> dict:
    blocks = []
    mt = state.get("file_media_type")
    if state.get("file_b64") and mt:
        if mt == "application/pdf":
            blocks.append(
                {"type": "document",
                 "source": {"type": "base64", "media_type": mt, "data": state["file_b64"]}}
            )
        else:
            blocks.append(
                {"type": "image",
                 "source": {"type": "base64", "media_type": mt, "data": state["file_b64"]}}
            )
    if state.get("text"):
        blocks.append({"type": "text", "text": state["text"]})
    kinds = [b["type"] for b in blocks]
    return {
        "content_blocks": blocks,
        "trace": state.get("trace", []) + [f"intake: built {len(blocks)} content block(s): {kinds}"],
    }


EXTRACT_PROMPT = """Today's date is {today} ({weekday}). You read school messages for parents.

Extract every actionable item from the parent message in the content above.
Return ONLY a JSON object, no prose, shaped exactly like:
{{"items": [{{"type": "...", "title": "...", "date": "...", "time": "...",
"amount_inr": 0, "action_needed": "...", "confidence": 0.9, "source_quote": "..."}}]}}

Rules:
- type: one of event, fee, item_to_bring, holiday, fyi
- title: short, parent-friendly
- date: ISO YYYY-MM-DD, resolving relative dates ("tomorrow", "this Friday") from today's date; null if no date
- time: HH:MM 24-hour, or null
- amount_inr: number, or null if no money involved
- action_needed: one short sentence telling the parent what to do (or "Nothing to do" for fyi)
- confidence: 0 to 1
- source_quote: max 12 words copied from the message
"""


def _parse_items(raw: str) -> list:
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    data = json.loads(m.group(0) if m else raw)
    return [i.model_dump() for i in ItemList(**data).items]


def extract(state: AgentState) -> dict:
    client = get_client()
    today = date.today()
    prompt = EXTRACT_PROMPT.format(today=today.isoformat(), weekday=today.strftime("%A"))
    content = state["content_blocks"] + [{"type": "text", "text": prompt}]
    trace = state.get("trace", [])

    items, last_err = [], None
    for attempt in (1, 2):  # retry once on invalid JSON
        resp = client.messages.create(
            model=get_model(),
            max_tokens=2000,
            messages=[{"role": "user", "content": content}],
        )
        raw = "".join(b.text for b in resp.content if b.type == "text")
        try:
            items = _parse_items(raw)
            break
        except (json.JSONDecodeError, ValidationError, AttributeError) as e:
            last_err = e
            trace.append(f"extract: attempt {attempt} invalid JSON ({type(e).__name__}), retrying")
            content = content + [{"type": "text",
                                  "text": f"Your previous reply was not valid JSON ({e}). "
                                          "Return ONLY the JSON object."}]
    else:
        raise ValueError(f"Extraction failed twice: {last_err}")

    trace.append(f"extract: {len(items)} item(s): {[i['type'] for i in items]}")
    return {"items": items, "trace": trace}


def plan(state: AgentState) -> dict:
    items = []
    for it in state["items"]:
        it = dict(it)
        if it["type"] == "fyi":
            it["proposed_action"] = "none"
        elif it["type"] in ("event", "holiday"):
            it["proposed_action"] = "calendar_event"
        elif it["type"] == "fee":
            it["proposed_action"] = "reminder"  # 1 day before at 7 pm
        else:  # item_to_bring
            it["proposed_action"] = "reminder" if it.get("date") else "todo"
        it["needs_review"] = bool(
            it.get("confidence", 0) < 0.7 or (it["type"] != "fyi" and not it.get("date"))
        )
        items.append(it)
    flagged = sum(1 for i in items if i["needs_review"])
    return {
        "items": items,
        "trace": state.get("trace", [])
        + [f"plan: proposed actions {[i['proposed_action'] for i in items]}, {flagged} flagged for review"],
    }


def approve(state: AgentState) -> dict:
    # Pause until the parent decides in the UI. Resume value:
    # {"decisions": [{"approved": bool, "item": {possibly edited item}}, ...]}
    result = interrupt({"items": state["items"], "trace": state["trace"]})
    decisions = result.get("decisions", [])
    message_id = db.save_message(state.get("text") or "[uploaded file]")
    saved = 0
    for d in decisions:
        if d.get("approved"):
            db.save_item(message_id, d["item"])
            saved += 1
    return {"trace": state["trace"] + [f"approve: saved {saved} of {len(decisions)} item(s)"]}


def build_graph():
    g = StateGraph(AgentState)
    g.add_node("intake", intake)
    g.add_node("extract", extract)
    g.add_node("plan", plan)
    g.add_node("approve", approve)
    g.add_edge(START, "intake")
    g.add_edge("intake", "extract")
    g.add_edge("extract", "plan")
    g.add_edge("plan", "approve")
    g.add_edge("approve", END)
    return g.compile(checkpointer=MemorySaver())


# ---------- weekly digest (plain API call, not part of the graph) ----------

def write_digest(items: list) -> str:
    client = get_client()
    today = date.today()
    listing = json.dumps(items, indent=0, default=str)
    resp = client.messages.create(
        model=get_model(),
        max_tokens=500,
        messages=[{
            "role": "user",
            "content": f"Today is {today.isoformat()} ({today.strftime('%A')}). "
                       f"Here are a parent's approved school items for the next 7 days:\n{listing}\n\n"
                       "Write a short, plain-language weekly digest for the parent, max 120 words. "
                       "List fees due and items to bring FIRST, then events and holidays. "
                       "No preamble, no markdown headers.",
        }],
    )
    return "".join(b.text for b in resp.content if b.type == "text")
