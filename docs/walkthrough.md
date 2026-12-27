# Walkthrough

## Wrong reattempt role-play

**Ops head:** Why did the courier receive the wrong slot?

**FDE:** I would first establish the AWB, the customer’s confirmed message, the exact TMS timeline and the operation key. I would ask the desk to contact the customer and coordinate with dispatch. I would pause automated handling for the affected cohort while we establish whether the issue came from parsing, confirmation or a stale event. I would not send another reattempt until dispatch confirms the existing booking and the customer confirms the intended slot.

**Ops head:** What if the first write timed out?

**FDE:** A timeout can follow a successful write. We retain the original operation and retry its key, so the TMS can deduplicate it. If the recorded outcome is still unclear, the desk checks the shipment timeline before any different action is issued. The documented API has no cancellation endpoint, so dispatch must coordinate any correction.

## Scoping trade-offs

Polling is the source of truth because the kickoff reported dropped webhooks. Local language rules avoid sending customer details to an external model and make the confirmation gate deterministic. This limits handling of open-ended language. The web chat demonstrates the channel without production WhatsApp onboarding. The pilot runs one process with SQLite and routes uncertainty to the desk.

## Week one

Start with a small brand cohort and a desk-only comparison group. Monitor contact within 30 minutes, wrong-slot and duplicate-action rates, opt-outs, language-level handoff rates, TMS retry counts, and median resolution time. Match the TMS delivery outcome to each confirmed action. Report RTO rate, reattempt success and spend per delivered rescue, with sample sizes. Review mistakes daily with the desk and expand only after the team can explain failures.
