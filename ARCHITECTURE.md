# Architecture

## Flow

```text
TMS open NDR feed
       |
       v
Paginated poller --> SQLite sessions and timeline
       |                       ^
       v                       |
Conversation service <--> Customer web chat
       |                       ^
       +--> Local intent model |
       +--> Rules and confirmation gate
       |
       v
Durable operation --> TMS write-back
       |
       v
Operations desk --> Human takeover
```

## Data model

* Sessions contain the NDR ID, AWB, tenant identifier, minimal shipment metadata and conversation state.
* State includes language, status, pending confirmation, reminder flag, takeover flag and any operation awaiting reconciliation.
* Timeline entries record messages, NDR creation, takeover and write events. Address details are omitted from desk timeline messages.
* Opt-out records suppress subsequent conversations for the same customer within a tenant.
* A confirmed operation is persisted before the TMS call. Its stable idempotency key is reused after transient failures or lost responses.

## Decisions and trade-offs

Polling accommodates the dropped webhooks described in the kickoff. The shared per-key limiter and retry backoff keep the sandbox within its request budget. A full initial scan can take several minutes.

The local Naive Bayes model selects clarification questions. Multilingual rules extract structured values and require confirmation before TMS writes. This keeps customer text away from external AI services, with limited coverage of open-ended language.

SQLite and a single application process simplify the pilot. Multiple workers would require shared coordination for rate limits and operations. The web chat provides the pilot channel. Production messaging onboarding, access management and retention policies remain separate rollout work.

The desk reports confirmed rescue actions as a proxy. Actual delivery and RTO outcomes must be reconciled with TMS delivery results to measure business impact.
