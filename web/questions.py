"""Interview question bank — the guess-and-react UX from reference/interview.md, as data.

Two groups, asked in order: the 10 structural **axes** (the shape floor `match` runs on), then the
3 first-class **enterprise** questions the doctrine says an architect can't skip — cost sensitivity,
model availability, and data sourcing. Each maps to a plain-language question and human-readable
choices (recommended/most-likely first). The web UI shows one at a time; the user picks a choice or
types their own (freeform maps back via `custom`). This is the deterministic, no-LLM slice; a real
deployment layers LLM reverse-questioning and adaptive follow-ups on top.
"""

# order matters: design-critical axes first so the shape is decided early
AXIS_QUESTIONS = [
    {
        "axis": "autonomy_level",
        "q": "How far should the system act on its own?",
        "choices": [
            {"value": "supervised", "label": "Handle routine cases itself, escalate risky ones to a human"},
            {"value": "assistive", "label": "Only propose; a human decides and acts"},
            {"value": "autonomous", "label": "Act end-to-end on its own, minimal human involvement"},
        ],
    },
    {
        "axis": "decision_stakes",
        "q": "What's the cost of a wrong decision?",
        "choices": [
            {"value": "high", "label": "High — money, legal, or safety exposure"},
            {"value": "low", "label": "Low — easily corrected, no major fallout"},
        ],
    },
    {
        "axis": "action_reversibility",
        "q": "If it acts wrongly, can you cheaply undo it?",
        "choices": [
            {"value": "reversible", "label": "Yes — actions can be rolled back"},
            {"value": "irreversible", "label": "No — some actions commit money or can't be undone"},
        ],
    },
    {
        "axis": "regulatory_regime",
        "q": "Is this work subject to regulation?",
        "choices": [
            {"value": "internal_policy", "label": "Internal policy only"},
            {"value": "none", "label": "No particular rules"},
            {"value": "regulated", "label": "Yes — outside regulators (finance, health, etc.)"},
        ],
    },
    {
        "axis": "data_sensitivity",
        "q": "How sensitive is the data it touches?",
        "choices": [
            {"value": "pii", "label": "Personal data (names, contacts, orders)"},
            {"value": "internal", "label": "Internal business data, no personal info"},
            {"value": "public", "label": "Public / non-sensitive"},
            {"value": "regulated_special", "label": "Health or financial (special-category)"},
        ],
    },
    {
        "axis": "topic_breadth",
        "q": "Does one item usually cover one thing, or several at once?",
        "choices": [
            {"value": "multi", "label": "Several types can come up in one item"},
            {"value": "single", "label": "Mostly one type / one topic"},
        ],
    },
    {
        "axis": "volume",
        "q": "How much traffic will it handle?",
        "choices": [
            {"value": "medium", "label": "Medium — hundreds to a few thousand / month"},
            {"value": "high", "label": "High — tens of thousands+ / month"},
            {"value": "low", "label": "Low — a handful / month"},
        ],
    },
    {
        "axis": "latency_sla",
        "q": "How fast must it respond?",
        "choices": [
            {"value": "interactive", "label": "Interactive — someone is waiting (seconds)"},
            {"value": "realtime", "label": "Realtime — live voice/stream, sub-second"},
            {"value": "batch", "label": "Batch — overnight is fine"},
        ],
    },
    {
        "axis": "input_shape",
        "q": "What comes in?",
        "choices": [
            {"value": "text", "label": "Free text (messages, tickets)"},
            {"value": "structured", "label": "Structured records / forms"},
            {"value": "document", "label": "Documents (PDFs, images, receipts)"},
            {"value": "multimodal", "label": "Mixed — voice, images, and text"},
        ],
    },
    {
        "axis": "system_of_record",
        "q": "Where does the result have to land?",
        "choices": [
            {"value": "crm", "label": "A CRM"},
            {"value": "ticketing", "label": "A ticketing system"},
            {"value": "erp", "label": "An ERP / finance system"},
            {"value": "custom", "label": "A custom / internal system"},
            {"value": "none", "label": "Nowhere in particular"},
        ],
    },
]

# First-class enterprise questions (NOT structural axes): cost, per-agent model choice, and where
# the data comes from. reference/interview.md treats these as must-ask ground an architect can't
# skip — they drive model tiering, the budget envelope, and what the system can actually ground on.
# Keyed under `axis` for front-end compatibility, but their keys are not part of the 10-axis floor.
EXTRA_QUESTIONS = [
    {
        "axis": "cost_sensitivity",
        "q": "How cost-sensitive is this? (drives which model each agent gets)",
        "choices": [
            {"value": "balanced", "label": "Balance cost and accuracy — cheap models for routine work, premium only for hard cases"},
            {"value": "cheap", "label": "Keep it as cheap as possible (accept some accuracy loss)"},
            {"value": "accuracy", "label": "Accuracy first, cost is secondary"},
            {"value": "ceiling", "label": "There's a hard monthly budget ceiling to fit"},
        ],
    },
    {
        "axis": "model_availability",
        "q": "Which models can you actually use in your Azure environment?",
        "choices": [
            {"value": "default", "label": "Not sure — recommend a cost/efficiency-optimal default per agent and flag it for approval"},
            {"value": "standard", "label": "Standard Azure OpenAI (gpt-4.1 family) is fine"},
            {"value": "approved_only", "label": "Only specific approved models are allowed"},
            {"value": "residency", "label": "Data-residency limits us to certain regions/models"},
        ],
    },
    {
        "axis": "data_sourcing",
        "q": "What does the agent ground its answers/actions in, and where does that live?",
        "choices": [
            {"value": "kb", "label": "Existing docs / knowledge base (SharePoint, wiki) → a search index (RAG)"},
            {"value": "db", "label": "A database / data lake"},
            {"value": "api", "label": "External systems via live API"},
            {"value": "none", "label": "Nothing yet — we'd build the knowledge source"},
        ],
    },
]

# The full ordered interview: the 10-axis shape floor, then the 3 first-class enterprise questions.
QUESTIONS = AXIS_QUESTIONS + EXTRA_QUESTIONS

AXES = [q["axis"] for q in AXIS_QUESTIONS]          # the 10 structural axes (match runs on these)
EXTRA_KEYS = [q["axis"] for q in EXTRA_QUESTIONS]   # cost / model / data — threaded into compose
BY_AXIS = {q["axis"]: q for q in QUESTIONS}
