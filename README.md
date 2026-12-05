# 🎒 School Comms Agent

**An agentic AI assistant that turns chaotic school messages into an organized
week — with the parent always in the loop.**

Parents get school updates as WhatsApp texts, circular PDFs, and photo
screenshots — events, fees, dress codes, holidays, things to send, all mixed
together. This agent reads them, extracts what matters, **asks the parent to
approve every item**, and then builds a weekly view, a downloadable calendar
(.ics), and a plain-language weekly digest.

Built with **Streamlit · LangGraph · Claude (Anthropic API) · SQLite**.

**▶️ Live demo: [school-comms-agent.streamlit.app](https://school-comms-agent.streamlit.app/)** —
pick **"0. Busy week (all item types)"** from the sample dropdown and press
**Process message**. (Free hosting: if the app is asleep, the wake-up takes
~30 seconds.)

![Home](docs/01-home.jpg)

## The use case, end to end

One real-world circular contains all five kinds of school communication:

> *"Dear Parents, a few updates for the coming week: PTM is this Saturday from
> 10 am to 12:30 pm in the junior block. The Term 2 activity fee of Rs 2,750 is
> due by Monday. On Tuesday we have Show and Tell, please send one favourite
> toy with your child. School will remain closed on Wednesday for staff
> training day. And congratulations to our chess team for winning the district
> tournament!"*

**1. The agent extracts five structured items** — event, fee, item-to-bring,
holiday, and FYI — each with a resolved date ("this Saturday" → an actual ISO
date), amount, confidence score, and the exact quote it came from. Anything
uncertain is flagged 🚩 for review, never silently trusted:

![Review](docs/02-review.jpg)

**2. The parent approves, edits, or rejects each item.** This is a real
human-in-the-loop checkpoint: the LangGraph graph *pauses* on an `interrupt`
and only resumes — and only saves — after the parent decides.

**3. The approved items become an organized week** with at-a-glance totals and
a one-click calendar export:

![This week](docs/03-week.jpg)

**4. One click writes the weekly digest** — fees and to-dos first, and it even
warns the parent when a date in the original message was ambiguous:

![Digest](docs/04-digest.jpg)

## Why this is *agentic* (and why the human stays in the loop)

```mermaid
graph LR
    A[🧾 intake<br/>text / image / PDF] --> B[🔎 extract<br/>strict JSON + confidence]
    B --> C[🧠 plan<br/>calendar / reminder / todo]
    C --> D{🙋 approve<br/>LangGraph interrupt}
    D -->|parent approves| E[(SQLite)]
    D -->|parent rejects| F[discarded]
    E --> G[📅 .ics export]
    E --> H[📬 weekly digest]
```

Design decisions, from a product lens:

- **Trust is the product.** An agent that silently adds wrong dates to your
  calendar gets deleted in a week. Every item carries a confidence score and a
  source quote; low-confidence or undated items are flagged; *nothing* is saved
  without an explicit parent "yes".
- **The interrupt is the feature, not a workaround.** LangGraph's `interrupt`
  pauses the graph mid-run and resumes with the parent's decisions — the
  approval step is part of the agent's state machine, not UI glue.
- **No OCR pipeline.** Screenshots and PDF circulars go to Claude directly as
  image/document content blocks — one less component to break.
- **Deterministic where it matters.** The LLM extracts; plain Python decides
  what happens next (fees → reminder 1 day before at 7 pm, events → calendar,
  fyi → nothing). Rules are debuggable; vibes are not.
- **Privacy by design.** No child name, age, or photo is requested or stored —
  only the message text and the extracted items.

## Run it locally

```bash
git clone <this repo> && cd school-comms-agent
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

mkdir -p .streamlit
echo 'ANTHROPIC_API_KEY = "sk-ant-..."' > .streamlit/secrets.toml

streamlit run app.py
```

Open http://localhost:8501, pick **"0. Busy week (all item types)"** from the
sample dropdown, press **Process message**, and approve the items.

The model defaults to `claude-sonnet-5-5`; override with the `ANTHROPIC_MODEL`
env var. The **🔍 Agent trace** expander on the first tab shows what each node
did on every run.

## Test

```bash
python tests/test_extract.py
```

Runs the built-in samples through intake → extract → plan and prints item
counts, types, resolved dates, and proposed actions.

## Deploy to Streamlit Community Cloud

1. Push this repo to GitHub.
2. [share.streamlit.io](https://share.streamlit.io) → **New app** → pick the
   repo and `app.py`.
3. App **Settings → Secrets** → add `ANTHROPIC_API_KEY = "sk-ant-..."`.
4. Deploy.

(SQLite is ephemeral on Community Cloud — fine for a demo.)

## Project layout

| File | What it is |
|---|---|
| `agent.py` | The LangGraph graph: intake → extract → plan → approve (interrupt), plus the digest writer |
| `app.py` | Streamlit UI: add/review, weekly view + .ics export, digest |
| `db.py` | SQLite storage (messages + approved items) |
| `samples.py` | Built-in sample school messages |
| `tests/test_extract.py` | Extraction smoke test over the samples |

---

*Parent-facing tool. No child data is stored.*
