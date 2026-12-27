# Dellivery NDR rescue pilot

A local multilingual delivery-exception agent, TMS integration and live operations desk. The customer chat is available at `/chat/{conversation_id}`. The desk opens at `/`.

## Quick start

```sh
python app.py
```

Open http://localhost:8000. The synthetic demo requires no test login. Select a shipment, then use Customer chat to send a reply. The desk supports takeover and confirmed manual outcomes. There are no built-in login accounts.

`.env.example` lists example process variables. The Python app reads the process environment directly. To use the example with Docker, copy it to `.env` and pass `--env-file .env` to `docker run`. Set the sandbox key in your deployment environment for real TMS integration. See [architecture](ARCHITECTURE.md) for the data model and trade-offs.

## Feature status

| Feature | Status |
| --- | --- |
| Discovery and rollout notes | Complete |
| Paginated TMS polling, retries and idempotent writes | Implemented and sandbox write-back tested |
| Multilingual chat, confirmation and opt-out | Implemented |
| Desk filters, timeline, takeover and metrics | Implemented |
| Pincode serviceability and script replies | Implemented |
| Evaluation hooks and 300-conversation harness | Implemented |
| Production messaging and account login | Outside pilot scope |
| Hosted deployment | Container definition supplied, hosting unverified |

## AI usage log

* OpenAI Codex assisted with discovery synthesis, implementation, tests and documentation.
* The application uses a local Naive Bayes clarification model and multilingual rules. No external LLM receives customer messages.
* The provided development conversations informed rule refinement. The reported 300/300 action score is a development-set result.

## Run locally

Python 3.11 or newer is sufficient. No third-party packages or model credentials are required.

```sh
python app.py
```

Open [http://localhost:8000](http://localhost:8000). Without a TMS key, the app starts with synthetic demo shipments. Select a shipment and open Customer chat to try a conversation. Take over from the desk to send a desk reply or record a confirmed outcome.

For a sandbox tenant, create a key with the documented `POST /v1/sandbox/tenants` endpoint and set `TMS_API_KEY` in the process environment before starting. The worker polls all open pages and creates one conversation per NDR. The initial full scan can take several minutes because the shared limit is 30 requests per minute. The worker continues polling after the scan.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `TMS_API_KEY` | empty | Sandbox tenant key for polling and write-back |
| `EVAL_ENABLED` | false | Set to `true` to enable the two evaluation hooks |
| `DB_PATH` | `pilot.sqlite3` beside app | Persistent SQLite database |
| `PORT` | 8000 | HTTP port |
| `DEMO_MODE` | true | Seed synthetic data when no key is set |
| `REMINDER_SECONDS` | 1800 | Inactivity before one reminder, then desk handoff after another interval |
| `PILOT_COST_INR` | unset | Total measured pilot spend for the cost-per-rescue display |

Edit `brands.json` to override the default tone, languages and allowed actions for a named brand. Supported tones are `polite` and `warm`. Supported languages are `en`, `hinglish`, `hi`, and `ta`. Unsupported languages and disallowed actions go to the desk. STOP always takes priority.

## Evaluation hooks

With `EVAL_ENABLED=true`, `POST /api/eval/conversations` accepts `{"awb":"…","tms_api_key":"…"}` and returns `{"conversation_id":"…","messages":[{"text":"…"}]}`. It reads the open NDR from the supplied tenant. `POST /api/eval/conversations/{id}/messages` accepts `{"text":"…"}` and returns `{"messages":[{"text":"…"}]}` after processing and any required write. A customer must confirm the proposed change before a write occurs. STOP is handled immediately.

## Tests and pilot evaluation

```sh
python -m unittest discover -s tests -v
python evaluate.py /path/to/sample_conversations.jsonl --output eval-results.json
```

The evaluator runs the supplied conversation turns through the same local workflow with a simulated TMS. It reports action accuracy, exact structured-field accuracy for reattempts and address updates, and mismatch IDs. For examples with an invalid pincode, the simulator rejects the provided invalid code. These results do not establish real delivery success or performance on unseen conversations. The pilot pack and tenant keys are deliberately excluded from the repository.

On the supplied pack, the local workflow scored 300/300 actions and 152/152 structured reattempt/address outcomes. The same pack informed rule development, so these are development-set results.

## Container deployment

```sh
docker build -t dellivery-rescue .
docker run --rm -p 8000:8000 -v dellivery-data:/data -e DEMO_MODE=true -e EVAL_ENABLED=true dellivery-rescue
```

For a hosted pilot, deploy the container with a persistent volume at `/data` and configure the TMS key and evaluation flag in the deployment environment. The application is a single-process pilot. Its desk and chat endpoints are intended for a controlled demonstration. Production access management, data retention and customer-channel onboarding require separate work before exposing real customer data. The container has no external AI dependency.

## Workflow and reliability

The poller reads the paginated open feed. The agent combines a local Naive Bayes intent model with multilingual rules and slot extraction. The model can select a clarification question, while the rules require structured details and customer confirmation before a write. The agent checks pincode serviceability and proposes changes. Unclear input is redirected to the delivery. Abuse closes the conversation, and STOP records the opt-out and suppresses future messages for that customer in the tenant. After one unanswered reminder, the desk takes over.

TMS calls share a per-key sliding-window limiter. Transient failures and 429 responses are retried with backoff. Each confirmed operation is persisted before the request and uses a stable idempotency key derived from NDR and action. If the response is lost after a successful write, the same operation is retried with the same key. The SQLite timeline records state changes and messages. Address messages and confirmations are redacted in the desk timeline. No customer text is sent to an external model. The TMS receives the structured fields needed for the requested action.

The console’s rescue rate is the share of contacted conversations with a confirmed reattempt, address update or prepaid switch. This is a provisional action-based measure. Confirm actual deliveries in the TMS for the business RTO and reattempt metrics. Cost per rescue uses configured total spend divided by these actions.

## Walkthrough

See [discovery](docs/discovery.md) and [rollout and incident walkthrough](docs/walkthrough.md).
