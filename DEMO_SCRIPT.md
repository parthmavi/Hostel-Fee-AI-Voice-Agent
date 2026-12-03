# Demo plan (maximum seven minutes)

Record your own screen and consenting testers' phones. Use real calls, not simulated evidence. Stop before seven minutes; preconfigure accounts and hide secrets. Do not show real phone numbers, account tokens or personal information. Have 3-5 verified test phones ready.

| Time | Show |
|---|---|
| 0:00–0:35 | Your name/roll number, mock hostel fee problem, architecture diagram and why Python + Twilio. |
| 0:35–1:50 | Dashboard in live mode: queue at least 3 real outbound calls (ideally 5), all ringing/active at once. Show the job statuses and distinct CallSids. |
| 1:50–2:35 | English call: press 1, enter demo PIN, ask dues and payment method. Ask “repeat” to demonstrate memory. |
| 2:35–3:20 | Hindi call: press 2, enter PIN, ask “मेरा बकाया कितना है?” then “भुगतान कैसे करूँ?” |
| 3:20–4:15 | Inbound call: press 1/2, enter mock ID + PIN, ask an out-of-scope question, request callback. |
| 4:15–5:05 | Failure: invalid PIN, silence, or a consenting unanswered call and retry; show the relevant event. Do not simulate provider outage and label it real. |
| 5:05–5:55 | Search by CallSid; show transcript, timestamps, outcome and retry. Re-trigger same campaign to show duplicates skipped. |
| 5:55–6:45 | Load test results (clearly synthetic), measured live speech-to-audio latencies, scale plan, limitations and cost. |

If live calls are blocked by trial provisioning, document the exact blocker; ask placement officer whether a simulation is acceptable rather than presenting it as a real call.
