# Dellivery NDR rescue — discovery

## Users and current process
The Gurugram NDR desk (40 people) calls from a spreadsheet after a failed delivery. About 35% of customers are reached, often after the courier has marked a return. The courier needs a reliable next action in the TMS. Customers need a short conversation in their preferred language. Ritu owns pilot outcomes, Fatima owns desk operations, and Karan owns the TMS integration.

## Pilot and measures
Contact customers within 30 minutes of NDR creation. Poll the paginated feed because webhooks can drop. Offer a valid re-attempt, address correction with serviceability check, or prepaid conversion when appropriate. Confirm details before writing. Route ambiguous cases and unanswered conversations to the desk after one reminder. Honor STOP immediately. Show the desk a timeline and takeover controls.

Measure four-week RTO rate on pilot brands against the 31% baseline and target below 24%. Measure successful deliveries after re-attempt divided by scheduled re-attempts, targeting above 70%. Track median NDR-to-resolution time against two hours, contact latency, opt-outs, write failures, and cost per rescued shipment against the ₹10 finance threshold. A scheduled action is a proposed rescue until delivery is confirmed in the TMS.

## Scope and risks
The pilot covers COD NDR chat and TMS updates. Actual payment collection, refunds, discounts, free delivery, courier routing and production WhatsApp onboarding are outside scope. No phone numbers or addresses go to external AI services. The pilot uses local language rules and a web chat. A desk agent handles uncertain cases. TMS limits are 30 requests/minute/key, and writes can succeed even if the response is lost. Stable idempotency keys and durable action records prevent duplicate bookings. Sunday and dates beyond three days are invalid. Pincode serviceability can change and must be checked before address updates.

## Week-one rollout
Start with a small brand cohort and compare against a contemporaneous desk-only cohort. Review wrong actions daily with the desk, audit a language-stratified sample, and pause automation for a brand if errors rise. Track actual delivery outcomes separately from chat resolution and distinguish spend on messaging and infrastructure from freight avoided.
