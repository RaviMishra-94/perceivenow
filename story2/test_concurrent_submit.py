# test_concurrent_submit.py
import threading
import requests
import uuid

URL = "http://127.0.0.1:8000/submit"
CONCURRENCY = 10

def worker(idx, submission_id, idempotency_key=None):
    payload = {
        "submission_id": submission_id,
        "data": {"value": "invoice-batch", "batch_id": "BATCH-123"}
    }
    headers = {}
    if idempotency_key:
        headers["idempotency-key"] = idempotency_key
    try:
        r = requests.post(URL, json=payload, headers=headers, timeout=10)
        print(f"worker {idx} status={r.status_code} resp={r.json()}")
    except Exception as e:
        print(f"worker {idx} error: {e}")

def run_test():
    submission_id = "SUB-" + str(uuid.uuid4())[:8]
    threads = []
    # Use same idempotency key to simulate client resubmits or retries
    idemp_key = "idem-" + submission_id
    for i in range(CONCURRENCY):
        t = threading.Thread(target=worker, args=(i, submission_id, idemp_key))
        threads.append(t)
    # start near-simultaneously
    for t in threads:
        t.start()
    for t in threads:
        t.join()

if __name__ == "__main__":
    run_test()
