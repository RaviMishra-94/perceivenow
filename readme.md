Project Overview

This repository contains two self-contained engineering stories that demonstrate deterministic backend behavior, incident investigation, and concurrency-safe idempotency patterns.

📘 Story 1 — “The Replay that Changed History”

Location: story1/

It contains

engineering_incident_report.py → A full 2–3 page engineering incident report explaining replay inconsistencies, root cause hypothesis, verification plan, and long-term fixes.

replay_demo.py → A deterministic replay engine built using Flask.
It loads a small event log, replays it in a fully deterministic order, and returns a stable checksum so repeated runs always produce identical output.

How to run Story 1

Install dependencies:
pip install -r requirements.txt

cd story1
python replay_demo.py


Open in browser:

http://127.0.0.1:5000/replay
http://127.0.0.1:5000/replay?runs=5


This demonstrates deterministic replay and checksum stability across runs.

📗 Story 2 — “The Phantom Duplicate”

Location: story2/

It contains

incident_report.py → A concise RCA explaining how duplicate submissions occur under concurrency and how to detect/prevent them.

app.py → A FastAPI service implementing strong idempotency, atomic key reservation, and duplicate-safe inserts.

test_concurrent_submit.py → A small concurrency harness that fires multiple identical requests simultaneously to verify that the backend accepts only one submission.

How to run Story 2

Start API:

cd story2
uvicorn app:app --reload --port 8000


Run concurrency test in another terminal:

python test_concurrent_submit.py


Expected result:
Only one submission is stored, and all concurrent requests receive the same canonical response.

✔️ Summary

Story 1 → Deterministic event replay + engineering incident report.

Story 2 → Concurrency-safe submission API + RCA for phantom duplicates.