"""
replay_demo.py

Simple Flask app showing deterministic event replay and checksum.
Run:
    python replay_demo.py
Then open:
    http://127.0.0.1:5000/replay
    http://127.0.0.1:5000/replay?runs=5

Focus: deterministic ordering, idempotent apply, stable JSON hashing.
"""

from flask import Flask, jsonify, request
from datetime import datetime
import hashlib
import json
import copy

app = Flask(__name__)

# -----------------------------
# Example event log (immutable array)
# Each event contains:
# - event_id: unique id (string)
# - ts: ISO8601 timestamp (string)
# - seq: optional integer sequence (lower = earlier). If missing, 0.
# - type: event type: "credit", "debit", "create_account"
# - account: account id
# - amount: numeric (for credit/debit)
# -----------------------------
EVENT_LOG = [
    {"event_id": "e1", "ts": "2025-11-01T10:00:00.000Z", "seq": 1, "type": "create_account", "account": "A", "initial": 100},
    {"event_id": "e2", "ts": "2025-11-01T10:01:00.000Z", "seq": 2, "type": "credit", "account": "A", "amount": 50},
    {"event_id": "e3", "ts": "2025-11-01T10:01:00.000Z", "seq": 3, "type": "debit", "account": "A", "amount": 30},
    # intentionally out-of-order timestamp vs seq to show stable ordering uses seq then ts
    {"event_id": "e4", "ts": "2025-11-01T09:59:59.000Z", "seq": 4, "type": "credit", "account": "B", "amount": 200},
    {"event_id": "e5", "ts": "2025-11-01T10:05:00.000Z", "seq": 5, "type": "create_account", "account": "B", "initial": 0},
    # A second run could produce different DB-generated ids in real system; here we use deterministic keys.
    {"event_id": "e6", "ts": "2025-11-01T10:06:00.000Z", "seq": 6, "type": "debit", "account": "B", "amount": 20},
    # duplicate event to test idempotency (should be ignored if already applied)
    {"event_id": "e6-dup", "ts": "2025-11-01T10:06:00.000Z", "seq": 6, "type": "debit", "account": "B", "amount": 20},
]

# -----------------------------
# Deterministic replay implementation
# -----------------------------
def parse_iso(ts: str):
    # parse ISO8601 with Z
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S.%fZ")

def canonical_serialize(obj):
    """Return canonical JSON bytes for hashing: sorted keys, separators stable."""
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')

def compute_checksum(summary):
    """Compute sha256 of canonical JSON representation."""
    b = canonical_serialize(summary)
    return hashlib.sha256(b).hexdigest()

def deterministic_sort_key(event):
    """
    Sort by:
      1. seq (int) - primary deterministic ordering
      2. ts (datetime) - secondary
      3. event_id - tie-breaker
    """
    seq = event.get("seq", 0) or 0
    ts = parse_iso(event["ts"])
    eid = event.get("event_id", "")
    return seq, ts, eid

def apply_event(state, event, applied_event_ids):
    """
    Apply single event to state (idempotent).
    state: dict of accounts { account_id: { balance: number, events_applied: [ids] } }
    applied_event_ids: set of event_ids already applied (global for a replay)
    """
    eid = event["event_id"]
    if eid in applied_event_ids:
        # idempotency: skip duplicate application
        return

    applied_event_ids.add(eid)
    acct = event.get("account")
    if event["type"] == "create_account":
        if acct not in state:
            state[acct] = {"balance": float(event.get("initial", 0.0)), "applied": []}
        # if account exists, keep existing balance (idempotent)
    elif event["type"] == "credit":
        if acct not in state:
            # create implicitly with zero initial, deterministic behavior
            state[acct] = {"balance": 0.0, "applied": []}
        # deterministic numeric addition
        state[acct]["balance"] = float(state[acct]["balance"]) + float(event.get("amount", 0.0))
    elif event["type"] == "debit":
        if acct not in state:
            state[acct] = {"balance": 0.0, "applied": []}
        state[acct]["balance"] = float(state[acct]["balance"]) - float(event.get("amount", 0.0))
    else:
        # unknown event types ignored deterministically (or raise)
        pass

    # Record applied event ids in stable order (append)
    state[acct]["applied"].append(eid)

def replay_events(events):
    """
    Deterministically replay events and return a canonical summary.
    - Sort events by deterministic key
    - Apply with idempotency using event_id
    - Build summary dict: { accounts: {acct_id: {balance, event_count}}, total_accounts, total_events_applied }
    """
    # make defensive copy so original EVENT_LOG remains immutable
    events_copy = copy.deepcopy(events)

    # Sort deterministically
    events_sorted = sorted(events_copy, key=deterministic_sort_key)

    state = {}  # account -> {balance, applied: [event_id,...]}
    applied_event_ids = set()

    for ev in events_sorted:
        apply_event(state, ev, applied_event_ids)

    accounts_summary = {}
    for acct in sorted(state.keys()):
        acct_state = state[acct]
        accounts_summary[acct] = {
            "balance": round(acct_state["balance"], 6),
            "events_applied": list(acct_state["applied"])
        }

    summary = {
        "accounts": accounts_summary,
        "total_accounts": len(accounts_summary),
        "total_events_applied": len(applied_event_ids),
        "applied_event_ids_sorted": sorted(list(applied_event_ids)),
    }

    checksum = compute_checksum(summary)
    summary["checksum"] = checksum
    return summary

# -----------------------------
# Flask endpoints
# -----------------------------
@app.route("/replay", methods=["GET"])
def replay_endpoint():
    """Single deterministic replay run. Returns summary + checksum."""
    summary = replay_events(EVENT_LOG)
    return jsonify(summary)

@app.route("/replay_multiple", methods=["GET"])
def replay_multiple():
    """
    Run the replay multiple times (runs=N) and return list of checksums to prove determinism.
    Example: /replay_multiple?runs=5
    """
    try:
        runs = int(request.args.get("runs", "3"))
        if runs < 1:
            runs = 1
    except:
        runs = 3

    checksums = []
    summaries = []
    for i in range(runs):
        s = replay_events(EVENT_LOG)
        checksums.append(s["checksum"])
        summaries.append(s)

    all_equal = all(c == checksums[0] for c in checksums)
    return jsonify({
        "runs_requested": runs,
        "checksums": checksums,
        "all_equal": all_equal,
        # include last summary for inspection
        "last_summary": summaries[-1],
    })

def local_test():
    print("Running local deterministic replay test (3 runs)...")
    s1 = replay_events(EVENT_LOG)
    s2 = replay_events(EVENT_LOG)
    s3 = replay_events(EVENT_LOG)
    print("Checksum run1:", s1["checksum"])
    print("Checksum run2:", s2["checksum"])
    print("Checksum run3:", s3["checksum"])
    assert s1["checksum"] == s2["checksum"] == s3["checksum"], "Checksums differ! Non-deterministic replay detected."
    print("All checksums equal. Replay deterministic for this event log.")

if __name__ == "__main__":
    local_test()
    app.run(debug=True)
