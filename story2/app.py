# app.py

from datetime import datetime, timezone
from fastapi import FastAPI, Header
from pydantic import BaseModel
import sqlite3
import json
import time
import uuid

DB_PATH = "submissions.db"

# ---------- DB helpers ----------
def init_db():
    conn = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)  # autocommit mode
    cur = conn.cursor()
    # submissions table - store canonical response for idempotency
    cur.execute("""
    CREATE TABLE IF NOT EXISTS submissions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        submission_id TEXT NOT NULL UNIQUE,
        payload TEXT NOT NULL,
        created_at TEXT NOT NULL,
        response_json TEXT NOT NULL
    );
    """)
    # idempotency keys table - reservation; one row per key
    cur.execute("""
    CREATE TABLE IF NOT EXISTS idempotency_keys (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        key TEXT NOT NULL UNIQUE,
        request_id TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    """)
    conn.commit()
    conn.close()

def db_get_submission_by_submission_id(submission_id):
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cur = conn.cursor()
    cur.execute("SELECT id, submission_id, payload, created_at, response_json FROM submissions WHERE submission_id = ?", (submission_id,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return None
    id, submission_id, payload, created_at, response_json = row
    return {
        "id": id,
        "submission_id": submission_id,
        "payload": json.loads(payload),
        "created_at": created_at,
        "response_json": json.loads(response_json),
    }

def db_try_reserve_idempotency_key(key, request_id):
    """
    Try to reserve idempotency key atomically. Returns True if reserved, False if already exists.
    """
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cur = conn.cursor()
    try:
        cur.execute("INSERT INTO idempotency_keys (key, request_id, created_at) VALUES (?, ?, ?)",
                    (key, request_id, datetime.utcnow().isoformat() + "Z"))
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        # key already exists
        return False
    finally:
        conn.close()

def db_store_submission(submission_id, payload_obj, response_obj):
    """
    Try to store submission row. If submission_id already exists, return existing row.
    """
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cur = conn.cursor()
    payload_json = json.dumps(payload_obj, separators=(',', ':'), sort_keys=True)
    response_json = json.dumps(response_obj, separators=(',', ':'), sort_keys=True)
    created_at = datetime.now(timezone.utc).isoformat() + "Z"
    try:
        cur.execute("INSERT INTO submissions (submission_id, payload, created_at, response_json) VALUES (?, ?, ?, ?)",
                    (submission_id, payload_json, created_at, response_json))
        conn.commit()
        rowid = cur.lastrowid
        return {
            "id": rowid,
            "submission_id": submission_id,
            "payload": payload_obj,
            "created_at": created_at,
            "response_json": response_obj,
            "created_new": True,
        }
    except sqlite3.IntegrityError:
        # already inserted by a concurrent worker -> fetch and return existing
        conn.rollback()
        conn.close()
        existing = db_get_submission_by_submission_id(submission_id)
        if existing:
            existing["created_new"] = False
            return existing
        # rare: conflict but row not visible; propagate error
        raise

# ---------- FastAPI app ----------
app = FastAPI()

class SubmitPayload(BaseModel):
    submission_id: str
    data: dict

@app.on_event("startup")
def startup():
    init_db()

@app.post("/submit")
async def submit(payload: SubmitPayload, idempotency_key: str | None = Header(None)):
    """
    Accepts submission and ensures concurrency-safe idempotency.
    Client may supply either an Idempotency-Key header or the submission_id field is used as the key.
    Each incoming request is logged with a server-side generated request_id.
    """
    # generate server-side request_id for trace logs
    request_id = str(uuid.uuid4())
    incoming_key = idempotency_key or payload.submission_id
    app_log = f"[{datetime.now(timezone.utc).isoformat()}Z] request_id={request_id} submission_id={payload.submission_id} idempotency_key={incoming_key}"
    print(app_log)

    # Fast path: if reported as already present in DB, return existing canonical response
    existing = db_get_submission_by_submission_id(payload.submission_id)
    if existing:
        print(f"{request_id} - found existing submission, returning existing response")
        return existing["response_json"]

    # Try to reserve idempotency key atomically
    reserved = db_try_reserve_idempotency_key(incoming_key, request_id)
    if not reserved:
        # Another worker reserved the key: wait briefly and return whatever is stored (polling)
        # In production we'd block/wait for processing to finish or return stored response.
        print(f"{request_id} - idempotency key already reserved, fetching existing or waiting...")
        # Simple polling with timeout for demo purposes
        wait_start = time.time()
        while time.time() - wait_start < 5.0:
            existing = db_get_submission_by_submission_id(payload.submission_id)
            if existing:
                print(f"{request_id} - found existing after wait, returning")
                return existing["response_json"]
            time.sleep(0.05)
        # If no row yet, return 409 or try reading idempotency owner. For demo, fall-through and attempt to insert.
        print(f"{request_id} - timeout waiting, attempting insert anyway (race fallback)")

    # Process submission (idempotent processing logic)
    # In a real system this might call downstream services; here we simulate deterministic response creation
    response_obj = {
        "status": "accepted",
        "submission_id": payload.submission_id,
        "processed_at": datetime.now(timezone.utc).isoformat() + "Z",
        "request_id": request_id,
        "note": "processed"
    }

    # Attempt to store canonical submission row. If a concurrent worker inserted, fetch that instead
    stored = db_store_submission(payload.submission_id, payload.data, response_obj)
    if stored.get("created_new"):
        print(f"{request_id} - stored new submission row id={stored['id']}")
        return stored["response_json"]
    else:
        print(f"{request_id} - submission already stored by another worker, returning stored response")
        return stored["response_json"]
