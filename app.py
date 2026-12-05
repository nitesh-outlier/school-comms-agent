"""School Comms Agent — Streamlit UI."""
import base64
import uuid
from datetime import date, datetime, time as dtime, timedelta

import streamlit as st
from langgraph.types import Command

import db
from agent import build_graph, write_digest
from samples import SAMPLES

st.set_page_config(page_title="School Comms Agent", page_icon="🎒", layout="wide")
st.title("🎒 School Comms Agent")
st.markdown(
    "**Turns chaotic school messages into an organized week — with the parent "
    "always in the loop.** Paste a WhatsApp text or upload a circular; the agent "
    "extracts events, fees and to-dos, waits for your approval, then builds your "
    "calendar and weekly digest."
)

with st.sidebar:
    st.header("How the agent works")
    st.markdown(
        """
Four LangGraph nodes, one human checkpoint:

1. **🧾 Intake** — text, screenshot or PDF goes to Claude directly (no OCR)
2. **🔎 Extract** — strict JSON: type, date, time, amount, confidence
3. **🧠 Plan** — proposes calendar event / reminder / to-do; flags anything
   uncertain for review
4. **🙋 Approve** — the graph *pauses* (LangGraph interrupt) until the parent
   approves, edits or rejects each item

Nothing is saved without a human yes. Low-confidence items are flagged 🚩, never
silently trusted.
        """
    )
    st.divider()
    st.caption("Built with Streamlit · LangGraph · Claude · SQLite")
    st.caption("Parent-facing tool. No child data is stored.")

TYPE_BADGE = {
    "event": "🗓️ Event",
    "fee": "💸 Fee",
    "item_to_bring": "🎒 To bring",
    "holiday": "🏖️ Holiday",
    "fyi": "ℹ️ FYI",
}


@st.cache_resource
def get_graph():
    return build_graph()


graph = get_graph()
ss = st.session_state
ss.setdefault("pending", None)      # items awaiting approval
ss.setdefault("decisions", {})      # index -> {"approved": bool, "item": dict}
ss.setdefault("editing", set())     # indices in edit mode
ss.setdefault("thread_id", None)
ss.setdefault("trace", [])
ss.setdefault("done_msg", None)

tab1, tab2, tab3 = st.tabs(["Add message", "This week", "Weekly digest"])

# ---------------------------------------------------------------- Tab 1
with tab1:
    st.caption("Paste a WhatsApp message, upload a circular (PDF) or screenshot, "
               "or try a sample.")

    sample = st.selectbox("Try a sample", ["—"] + list(SAMPLES.keys()))
    text = st.text_area("Message text",
                        value=SAMPLES.get(sample, ""),
                        height=120,
                        placeholder="Paste the school message here…")
    upload = st.file_uploader("Or upload a circular / screenshot",
                              type=["png", "jpg", "jpeg", "pdf"])

    if st.button("Process message", type="primary",
                 disabled=not (text.strip() or upload)):
        inputs = {"text": text.strip() or None, "trace": []}
        if upload:
            mt = ("application/pdf" if upload.name.lower().endswith(".pdf")
                  else "image/png" if upload.name.lower().endswith(".png")
                  else "image/jpeg")
            inputs["file_b64"] = base64.standard_b64encode(upload.read()).decode()
            inputs["file_media_type"] = mt
        ss.thread_id = str(uuid.uuid4())
        config = {"configurable": {"thread_id": ss.thread_id}}
        with st.spinner("Agent reading the message…"):
            result = graph.invoke(inputs, config)
        intr = result.get("__interrupt__")
        payload = intr[0].value if intr else {"items": [], "trace": []}
        ss.pending = payload["items"]
        ss.trace = payload["trace"]
        ss.decisions, ss.editing, ss.done_msg = {}, set(), None
        st.rerun()

    if ss.done_msg:
        st.success(ss.done_msg)

    if ss.pending is not None:
        if not ss.pending:
            st.info("No actionable items found in that message.")
            ss.pending = None
        else:
            st.subheader("Review extracted items")
            for i, item in enumerate(ss.pending):
                decided = ss.decisions.get(i)
                with st.container(border=True):
                    top = st.columns([3, 1])
                    flag = " 🚩 needs review" if item.get("needs_review") else ""
                    top[0].markdown(
                        f"**{TYPE_BADGE.get(item['type'], item['type'])}** — "
                        f"{item['title']}{flag}")
                    top[1].markdown(f"confidence: **{item['confidence']:.0%}**")
                    st.write(
                        f"📅 {item.get('date') or '—'}  ·  "
                        f"🕐 {item.get('time') or '—'}  ·  "
                        f"₹ {item.get('amount_inr') or '—'}  ·  "
                        f"action: **{item.get('proposed_action')}**")
                    st.caption(f"“{item.get('source_quote', '')}” — "
                               f"{item.get('action_needed', '')}")

                    if decided:
                        st.markdown("✅ **Approved**" if decided["approved"]
                                    else "❌ **Rejected**")
                    elif i in ss.editing:
                        with st.form(f"edit_{i}"):
                            c = st.columns(4)
                            new_title = c[0].text_input("Title", item["title"])
                            new_date = c[1].text_input("Date (YYYY-MM-DD)",
                                                       item.get("date") or "")
                            new_time = c[2].text_input("Time (HH:MM)",
                                                       item.get("time") or "")
                            new_amt = c[3].text_input("Amount ₹",
                                                      str(item.get("amount_inr") or ""))
                            if st.form_submit_button("Save & approve"):
                                edited = dict(item)
                                edited["title"] = new_title
                                edited["date"] = new_date or None
                                edited["time"] = new_time or None
                                try:
                                    edited["amount_inr"] = float(new_amt) if new_amt else None
                                except ValueError:
                                    edited["amount_inr"] = None
                                ss.decisions[i] = {"approved": True, "item": edited}
                                ss.editing.discard(i)
                                st.rerun()
                    else:
                        b = st.columns([1, 1, 1, 5])
                        if b[0].button("✅ Approve", key=f"a{i}"):
                            ss.decisions[i] = {"approved": True, "item": item}
                            st.rerun()
                        if b[1].button("✏️ Edit", key=f"e{i}"):
                            ss.editing.add(i)
                            st.rerun()
                        if b[2].button("❌ Reject", key=f"r{i}"):
                            ss.decisions[i] = {"approved": False, "item": item}
                            st.rerun()

            # all decided -> resume the graph (saves approved items)
            if len(ss.decisions) == len(ss.pending):
                decisions = [ss.decisions[i] for i in range(len(ss.pending))]
                config = {"configurable": {"thread_id": ss.thread_id}}
                result = graph.invoke(Command(resume={"decisions": decisions}), config)
                ss.trace = result.get("trace", ss.trace)
                n = sum(1 for d in decisions if d["approved"])
                ss.done_msg = f"Saved {n} approved item(s). See the “This week” tab."
                ss.pending = None
                st.rerun()

    if ss.trace:
        with st.expander("🔍 Agent trace"):
            for line in ss.trace:
                st.text(line)

# ---------------------------------------------------------------- Tab 2
with tab2:
    st.subheader("Next 7 days")
    week = db.get_items_next_days(7)
    if not week:
        st.info("Nothing approved for the next 7 days yet.")
    else:
        m = st.columns(3)
        m[0].metric("Events & holidays",
                    sum(1 for i in week if i["type"] in ("event", "holiday")))
        m[1].metric("Fees due",
                    f"₹{sum(i['amount_inr'] or 0 for i in week if i['type'] == 'fee'):,.0f}")
        m[2].metric("Things to send",
                    sum(1 for i in week if i["type"] == "item_to_bring"))
        by_day = {}
        for it in week:
            by_day.setdefault(it["date"], []).append(it)
        for day, items in sorted(by_day.items()):
            d = date.fromisoformat(day)
            st.markdown(f"#### {d.strftime('%A, %d %b')}")
            for it in items:
                amt = f" · ₹{it['amount_inr']:,.0f}" if it["amount_inr"] else ""
                tm = f" · {it['time']}" if it["time"] else ""
                st.markdown(f"- {TYPE_BADGE.get(it['type'], it['type'])} "
                            f"**{it['title']}**{tm}{amt} — {it['action_needed']}")

    approved = [i for i in db.get_all_approved()
                if i["date"] and i["proposed_action"] in ("calendar_event", "reminder")]
    if approved:
        from icalendar import Calendar, Event

        cal = Calendar()
        cal.add("prodid", "-//School Comms Agent//EN")
        cal.add("version", "2.0")
        for it in approved:
            ev = Event()
            d = date.fromisoformat(it["date"])
            if it["proposed_action"] == "reminder":
                # reminder: 1 day before at 7 pm
                start = datetime.combine(d - timedelta(days=1), dtime(19, 0))
                ev.add("summary", f"Reminder: {it['title']}")
                ev.add("dtstart", start)
                ev.add("dtend", start + timedelta(minutes=30))
            elif it["time"]:
                h, m = map(int, it["time"].split(":"))
                start = datetime.combine(d, dtime(h, m))
                ev.add("summary", it["title"])
                ev.add("dtstart", start)
                ev.add("dtend", start + timedelta(hours=1))
            else:
                ev.add("summary", it["title"])
                ev.add("dtstart", d)  # all-day
            ev.add("description", it["action_needed"] or "")
            ev.add("uid", f"item-{it['id']}@school-comms-agent")
            cal.add_component(ev)
        st.download_button("📥 Download calendar (.ics)",
                           data=cal.to_ical(),
                           file_name="school_week.ics",
                           mime="text/calendar")

# ---------------------------------------------------------------- Tab 3
with tab3:
    st.subheader("Weekly digest")
    if st.button("✍️ Write my weekly digest"):
        week = db.get_items_next_days(7)
        if not week:
            st.info("No approved items in the next 7 days to summarize.")
        else:
            with st.spinner("Writing digest…"):
                digest = write_digest(week)
            with st.container(border=True):
                st.markdown(f"#### 📬 Your week ahead\n\n{digest}")

st.divider()
st.caption("Parent-facing tool. No child data is stored.")
