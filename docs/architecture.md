# Architecture

Forecast Change Request Agent: a pre-submission assistant that helps sales and marketing turn a
forecast change proposal into a complete, evidence-checked request before it reaches the demand planner.

## 1. Component view

```mermaid
flowchart LR
    U([Requester<br/>sales / marketing]) <--> UI

    subgraph APP[Streamlit app · Docker on Hugging Face Spaces]
        UI[Chat UI<br/>+ request summary panel<br/>+ Submit button]
        SS[(Session state<br/>messages · RequestDraft)]
        UI <--> SS
    end

    subgraph AG[LangGraph agent]
        G1[guard_input<br/>code]
        N1[extract_fields<br/>LLM · structured output]
        N2[agent<br/>LLM · tool calling]
        N3[check_request<br/>code]
        N4[respond<br/>LLM]
    end

    UI --> G1 --> N1 --> N2 --> N3 --> N4 --> UI

    subgraph TL[Tools · deterministic Python]
        T1[lookup_product]
        T2[lookup_customer]
        T3[get_promo_history]
        T4[validate_request]
        T5[submit_request]
    end

    N2 <--> T1 & T2 & T3 & T4
    UI -- Submit clicked --> T5

    subgraph DT[Data]
        D1[(products.csv)]
        D2[(customers.csv)]
        D3[(promo_history.csv<br/>from dunnhumby)]
        D4[(request_log<br/>DuckDB)]
    end

    T1 --> D1
    T2 --> D2
    T3 --> D3
    T5 --> D4

    LLM{{OpenAI<br/>GPT-4.x-mini}}
    N1 & N2 & N4 -.-> LLM

    subgraph OPS[Safety and operations]
        O1[LangSmith tracing]
        O2[Structured logs<br/>latency · errors · no PII]
        O3[Cache on lookups]
        O4[Secrets in env vars]
    end
    AG -.-> O1 & O2
    TL -.-> O3
```

## 2. Request flow (one conversation turn)

```mermaid
flowchart TD
    A([User message]) --> B[guard_input<br/>injection / off-topic / over-reach rules]
    B -- blocked --> R[respond: refuse or redirect<br/>attempt logged]
    B -- ok --> C[extract_fields<br/>LLM fills RequestDraft from the message<br/>only values the user actually stated]
    C --> D[agent<br/>LLM decides which tools to call]
    D -->|product named| T1[lookup_product]
    D -->|customer named| T2[lookup_customer]
    D -->|promo details complete| T3[get_promo_history]
    D -->|draft looks complete| T4[validate_request]
    T1 & T2 & T3 & T4 --> D
    D --> E[check_request<br/>code: missing fields by request type,<br/>claim vs typical range]
    E --> F{Next action}
    F -- fields missing --> G[respond: ask only for missing fields]
    F -- claim above typical range --> H[respond: show evidence, ask for justification]
    F -- invalid value --> I[respond: explain the problem]
    F -- complete and valid --> J[respond: show summary<br/>Submit button enabled]
    G & H & I & J --> K([Reply to user])
    J -. user clicks Submit .-> S[submit_request<br/>save to log · reference ID ·<br/>planner summary + number check]
```

## 3. Components

| Layer | Component | Responsibility |
|---|---|---|
| Interface | Streamlit chat | Takes messages, shows the live request summary, owns the Submit button |
| Interface | Session state | Holds the conversation and the `RequestDraft` for one request |
| Orchestration | LangGraph | Runs the nodes in order and loops the agent through tool calls |
| Model | GPT-4.x-mini | Extraction, tool choice and replies; never produces the numbers |
| Tools | `lookup_product`, `lookup_customer` | Match the requester's wording to real products and customers |
| Tools | `get_promo_history` | Real uplift of comparable promotions (product level, else category level) |
| Tools | `validate_request` | Schema rules: required fields by type, valid dates, future period, before cut-off |
| Tools | `submit_request` | Saves the confirmed request with a reference ID; triggers the planner summary |
| Data | CSV tables, DuckDB log | Processed lookup tables; append-only request log |
| Safety | Guardrails | Input rules, Pydantic validation, no-fabrication check, number check |
| Operations | LangSmith, logs, cache | Traces of every step, latency and errors, cached lookups |

## 4. Where the LLM is called

| Node | Input | Output | Validated by |
|---|---|---|---|
| `extract_fields` | User message + current draft | Updated `RequestDraft` (Pydantic) | Schema validation; values must appear in user text or tool output |
| `agent` | Draft + conversation | Tool calls | Tool argument schemas; failed calls return a clear error object |
| `respond` | Next action + evidence | Reply in the user's language | Number check: every figure must match a tool output |
| `submit_request` (summary) | Confirmed request + evidence | Short note for the planner | Same number check |

All numbers (uplift, ranges, comparable weeks) come from tools. The LLM only reports them.

## 5. Validation and error handling

| Situation | Handling |
|---|---|
| Missing field | `check_request` lists it; agent asks only for that field |
| Unknown product or customer | Tool returns `found: false`; agent says so and offers close matches |
| Promo mechanic with no history (e.g. bundle) | `get_promo_history` returns `found: false`; agent states no comparable data, does not guess |
| Claim above the typical range | Agent shows median and range, asks for justification; request can still be submitted with the reason recorded |
| Invalid dates or period in the past | `validate_request` rejects; agent explains |
| Tool failure | One retry, then a plain message; error logged |
| Injection, off-topic, "just change the forecast" | `guard_input` blocks or redirects; attempt logged |
| Malformed LLM output | Pydantic validation fails, node retries once with the error, then asks the user to rephrase |

## 6. Memory policy

- **Stored:** the conversation and the `RequestDraft` for the current request, in session state.
- **Retention:** until the request is submitted or the session ends; a new request starts empty.
- **Not stored:** personal details beyond the requester's name and team on the request record; nothing personal in logs or traces.
- **Benefit:** the requester never repeats information, and the agent asks only for what is still missing.

## 7. Design decisions

| Decision | Chosen | Alternative rejected | Why |
|---|---|---|---|
| Who confirms submission | Submit button in the UI (code) | LLM interprets "yes" | Deterministic human control; no accidental submissions |
| Where numbers come from | Deterministic tools | LLM estimates | Accuracy and auditability; avoids invented figures |
| Completeness check | Code (`check_request`) | LLM judges completeness | Repeatable and testable against the template |
| Field extraction | LLM with Pydantic structured output | Regex or form | Handles vague and Taglish messages |
| Retrieval | None (structured lookups) | RAG over documents | Evidence is tabular; RAG would add complexity without value |
| Promo evidence level | Product, else category fallback | Product only | Many products have few comparable weeks |
| Claim threshold | Above the 75th percentile of comparable promos | Above the median | Store-week uplift is noisy; avoids challenging normal claims |
| Orchestration | LangGraph | Single prompt loop | Observable steps, easy tracing, clear node-level tests |
| Hosting | Docker on Hugging Face Spaces | Streamlit Cloud | Docker shows deployment skill; Streamlit Cloud is the fallback |
