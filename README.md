# Hostel Fee Voice Agent

A reference implementation for the AIML hiring challenge. Python 3.10+ (standard library only), SQLite, Twilio Programmable Voice, optional Gemini classifier. **Local simulation is verified; live telephony is not yet verified.** Do not submit the simulated transcripts as real phone-call evidence. Review and personalize the project, understand its design, and disclose AI assistance if required by your placement rules. No payment details are needed or requested by this project.

## 1. Run locally (Windows)

Extract the zip, open the `hostel_voice_agent` folder in VS Code, then open its terminal. Python 3.10 or later is needed.

```powershell
python --version
Copy-Item .env.example .env
python app.py
```

Open http://127.0.0.1:8000/ in Chrome. Login: `admin`, password `change-this-to-a-long-random-password` (or your own `ADMIN_TOKEN` value). Change the token before exposing the server. The mode banner must say `sim`. Enter campaign `demo-1` and student IDs `1001,1002,1003,1004,1005,1006,1007`, then **Queue calls**. Refresh the dashboard. Reusing the campaign ID skips duplicates. In simulation, the worker creates synthetic call transcripts and runs a short overlap of five calls. No phone rings. For a new batch use another campaign ID.

For macOS/Linux, use `cp .env.example .env` instead of `Copy-Item`.

## 2. Run automated tests

Open a second terminal in the same folder.

```powershell
python -m unittest discover -s tests -v
python load_test.py --callers 100 --concurrency 25 --output evidence/my_run/load_results.json
python load_test.py --callers 1000 --concurrency 100 --output evidence/my_scale/load_results.json
```

The load script launches an isolated sim server and temporary DB, simulates concurrent callers via HTTP, checks five scenarios, and triggers seven outbound jobs twice. It outputs JSON metrics and up to five synthetic transcripts (for 100 callers, all five; the dashboard caps the sample to 300 calls). The checked-in evidence is a previous actual local run. It is NOT a telephone/network test. `app_ms` includes state read and intent processing before final event persistence; HTTP timings include the full local request round trip. No carrier, STT, TTS or Gemini call is included.

## 3. Configure real phone calls (required for the final demo)

1. Go to https://www.twilio.com/try-twilio and create a free trial. Do not add a card. In Console, obtain the trial voice-capable number, Account SID and Auth Token; verify your phone and other consenting testers using the provider's permitted verification flow. Confirm your trial can dial Indian mobiles and can receive calls from your testers. Twilio states that calls to India originate from non-Indian numbers, and trial countries/verified-number restrictions apply. International inbound dialing may cost the caller; check their plan. If your trial cannot provision a working number or the required testers, do not upgrade or misrepresent results; contact TPO for an approved alternate provider (Exotel or a permitted local trial). The current adapter is Twilio-specific.
2. Download ngrok from https://ngrok.com/download, create a free account, and follow its Console authentication instructions. Open a separate terminal: `ngrok http 8000`. Copy the HTTPS forwarding URL, **without a trailing slash**. Never expose sim mode publicly. First stop the sim server with Ctrl+C. Set `.env` values as shown below, then start the app in live mode.

```dotenv
MODE=live
ADMIN_TOKEN=YOUR_LONG_RANDOM_PRIVATE_PASSWORD
PUBLIC_URL=https://YOUR_ACTUAL_NGROK_DOMAIN
TWILIO_ACCOUNT_SID=AC_YOUR_ACCOUNT_SID
TWILIO_AUTH_TOKEN=YOUR_AUTH_TOKEN
TWILIO_FROM=+YOUR_TRIAL_VOICE_NUMBER
CONCURRENCY=5
```

`PORT=8000` and `RETRY_SECONDS=30` can stay as supplied. Use a different DB for live tests (`DB_PATH=live_calls.sqlite`), so the evidence is not mixed with simulation. Keep `GEMINI_API_KEY` blank for a reliable offline classifier. Optionally create a free key at https://aistudio.google.com/apikey, set `GEMINI_API_KEY` and select a supported free model in `GEMINI_MODEL`; only unrecognized intent text is sent, and timeout/invalid output returns a safe response. Do not share actual personal information with the model. Optional external classifier was not exercised in this environment.

3. Make a private `phone_map.json` from `phone_map.example.json`. Set each mock ID to a DIFFERENT verified phone number (E.164, e.g. +91 followed by the mobile digits), with explicit consent. Do not copy it into public GitHub. You need 3 simultaneous live phones for the video and ideally 5 to exercise the full concurrency requirement. Mock PINs can be read from `data/students.csv` (1001 = 4100, 1002 = 4101, etc.); never enter a real bank PIN.
4. In Twilio Console > Phone Numbers > Manage > Active Numbers > your trial number > Voice configuration: set **A call comes in** to Webhook, `https://YOUR_DOMAIN/voice/start`, HTTP POST. If a call status callback option is available, set `https://YOUR_DOMAIN/voice/status`, POST. Set an independent fallback URL if available: create a TwiML Bin with the contents of `fallback.xml`, then use its URL for the incoming call fallback and `TWILIO_FALLBACK_URL` in `.env` for outgoing calls. If the trial UI does not allow this, the fallback is untested/unavailable; report that limitation. Restart `python app.py` after updating `.env`. Visit the ngrok `/health` path and confirm `mode=live`. Local dashboard still uses http://127.0.0.1:8000/.
5. First test ONE outbound number from the dashboard: campaign `live-smoke`, ID `1001`. Answer, press 1 for English, enter 4100, ask 'How much do I owe?', 'What is the due date?', 'How can I pay?', then 'bye'. Keep the call open while checking the dashboard. For Hindi choose 2 at the start or during the conversation, enter the matching mock PIN, ask 'मेरा बकाया कितना है?' and 'भुगतान कैसे करूँ?'. For inbound call the configured trial number from a verified tester: choose language, enter student ID, enter its PIN, ask questions. Call again to demonstrate incorrect PIN, silence or out-of-scope request. The app caps live turns at eight to stay within the trial hop limit (10); the provider may enforce additional quotas. Voice recognition is per chosen language; free-form code switching is not guaranteed. Keypad language changes are explicit.
6. Batch call IDs `1001,1002,1003` (or five if available) using a fresh campaign. Ask testers to stay on the call for 20 seconds so the calls overlap; Twilio submission is paced at ~1 call per second. Show the simultaneous ringing/active calls and their real CallSids. Test retry by not answering one consenting test phone, then answer on attempt 2. Re-trigger the same campaign to show dedupe. Do not leave voicemail with mock account details.
7. Export `/api/logs` (browser: http://127.0.0.1:8000/api/logs) to `live_evidence/`. Remove any real personal data before submission; select 5 actual call transcripts or recordings, with consent. Use `evidence/live_latency_template.csv` to record end-of-speech and start-of-reply time from a consenting recording (seconds), calculate difference, and update report with p50/p95 plus failures. If a status callback is missing, cross-check Twilio Console Call Logs and mark the outcome unknown locally. Do not submit until you have accurately stated what worked.

## 4. API and internals

- `GET /health`: health and mode. `GET /` and `/api/logs?q=...`: Basic auth, searchable operations view (latest 300 matches).
- `POST /api/outbound`: Basic auth; JSON `{"campaign":"demo-2","students":["1001","1002"]}`. Idempotent per campaign + student. The private allowlist maps mock IDs to consented phone numbers. Only one active job per student; unresolved uncertain jobs block that student until manual reconciliation.
- `/voice/start`, `/voice/turn?step=N`, `/voice/status`: signed Twilio form webhooks in live mode. Per-call state and cached reply prevent duplicate step side effects. Never pass a PIN in speech; the demo uses keypad input. Log redacts ID/PIN input and long number runs.
- `agent.py` uses deterministic bilingual phrase matching, contextual repeat and optional allowlisted Gemini intent classification. It never generates dues from an LLM. `store.py` uses SQLite WAL and an atomic transaction to limit five concurrent dispatching/active jobs. Failed-before-answer/busy/no-answer may retry once; accepted-call ambiguity does not automatically redial. A stale call becomes uncertain after 15 minutes; reconcile manually via provider logs (no built-in reconciliation UI). An independently hosted fallback can speak an apology when reachable. A total carrier outage cannot guarantee audio. `ThreadingHTTPServer` and SQLite are development-scale, single process, not production-grade.

## 5. Evidence and submission

- `architecture.png` / `.svg`: original system diagram. `architecture.dot`: editable source.
- `report.pdf`: preliminary 5-page engineering report; replace the pending live measurements with your real test results before submitting.
- `evidence/load_results.json`, `evidence/scale/load_results.json`, `evidence/simulated_transcripts.json`, `evidence/unit_tests.txt`: local tests. `DEMO_SCRIPT.md`: 7-minute plan.
- Create your own public GitHub repository or zip, omit `.env`, `phone_map.json`, live databases and unsanitized logs. Verify no secret is present before publishing. Make meaningful improvements you can explain, and don't represent AI-generated work as entirely your own if prohibited. No video or actual telephone recordings have been created here.
- Email tpo@miet.ac.in with subject `AIML Voice Agent - RollNumber - Full Name` by **4 Dec 2026, 07:00 AM IST**, attaching/linking code, real demo video, real evidence, diagram, final PDF.

## References and attribution

Original Python implementation generated with AI assistance for this challenge; no third-party source files were copied. Protocol and prices checked against public docs (3 Dec 2026):
- Twilio trial limits: https://www.twilio.com/docs/usage/trials/try-out-voice
- India voice guidelines: https://www.twilio.com/en-us/guidelines/in/voice
- TwiML Gather: https://www.twilio.com/docs/voice/twiml/gather
- TTS voices: https://www.twilio.com/docs/voice/twiml/say/text-speech
- Webhook signatures: https://www.twilio.com/docs/usage/security
- Calls API: https://www.twilio.com/docs/voice/api/call-resource
- Pricing: https://www.twilio.com/en-us/voice/pricing/in ; https://www.twilio.com/en-us/voice/pricing/us
- Gemini API: https://ai.google.dev/gemini-api/docs/quickstart ; https://ai.google.dev/gemini-api/docs/pricing

### Rebuild the PDF (optional)

`generate_report.py` is the report source. Edit candidate details and the live-test findings in it. To regenerate locally, install the open-source ReportLab package with `python -m pip install reportlab` and run `python generate_report.py` from the project folder. The voice server itself needs no pip packages. Review the resulting PDF for the six-page limit.
