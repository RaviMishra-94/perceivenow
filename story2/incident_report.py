"""

# Incident Summary

One invoice batch (same submission_id, same data, same time) got created as two separate rows in database. Logs are showing multiple workers tried to insert at same time. Database had unique constraint on submission_id but still duplicates came.

## Root Cause Analysis - How duplicates can still happen

**Race between read+insert (check-then-act)**
Workers usually do SELECT first to check if record exists, then INSERT if not found. If two workers do SELECT at same time and both see "not found", then both will INSERT - this race condition creates duplicate inserts even if unique constraint is there but not used properly.

**Constraint enforcement delay / eventual consistency**
In distributed databases or multi-node setups, unique index might be enforced on one node first then replicated to others. If replication takes time, two nodes can accept inserts before they know about each other's constraint - duplicates get created.

**Unreliable uniqueness enforcement / wrong schema**
Maybe unique constraint is missing (schema changed), or index is on wrong column (like submission_id vs submission_id::text), or using client-side deduplication which is not atomic.

**Transactions not used or wrong isolation level**
If inserts are not happening inside transactions, or isolation level is weak (READ UNCOMMITTED), then duplicates can slip through.

**Multiple physical writes due to retries**
Clients or middleware might retry request after timeout without idempotency keys. If original insert succeeded but client didn't get acknowledgment, retry will create second row if database doesn't deduplicate.

**Application-level generated IDs**
If system is generating database primary key or related unique ID at write-time instead of using the authoritative submission_id, then duplicates can be stored with different generated keys.

## Why unique IDs alone are not enough

Uniqueness constraint prevents duplication only if it is always present and enforced atomically. But race conditions, missing constraints, multi-node replication delays, or wrong transaction handling allow duplicates to appear before constraint can prevent them. If constraint error is ignored, retried incorrectly, or handled by creating another record, then duplicates will remain.

## Detection & Prevention Strategy

### Real-time Detection

**Idempotency verification layer**
Ask clients to send Idempotency-Key header or use authoritative submission_id. Track this key on server side in idempotency table (key → stored response/reserved state). If key already seen, return stored response only.

**Metric & anomaly alerts**
Monitor count of submissions by submission_id and raise alert if duplicates found (count>1).

Track high rate of IntegrityError or duplicate-key exceptions.

**Transaction-level logging**
Log all attempts that get IntegrityError with stack trace and worker ID. Automatically count conflicting_writes metric.

**Periodic dedupe sweeps**
Run periodic job to find submission_id groups where count>1 and produce remediation report or fix them.

### Prevention (strong, concurrency-safe methods)

**Primary strategy - authoritative uniqueness + upsert / idempotency table**
Use database INSERT ... ON CONFLICT DO NOTHING/UPDATE (Postgres) or INSERT OR IGNORE (SQLite). It will return existing row if conflict happens.

Keep dedicated idempotency_keys table to reserve a key at start of processing (atomic INSERT) so competing workers cannot reserve same key.

**Atomic reservation**
Try to INSERT the idempotency key (key, request_id, created_at). If insert succeeds, you proceed with processing. If it fails (duplicate key error), fetch the stored response (or wait for processing to finish) and return it.

**Return stored response**
Save the final response (body, status code) along with idempotency key. So future identical requests get exact same response.

**Use proper transactions & isolation**
Wrap all writes in transaction and use database features to ensure atomic check-and-set operations.

**Client-side guidance**
Tell clients to send Idempotency-Key. If clients don't send, use the provided submission_id as key.

**Retry semantics**
Implement safe retry logic: clients retry with same idempotency key, server returns same response every time.

**Monitoring & observability**
Expose metrics like: idempotency_hits, idempotency_misses, duplicate_key_errors, dedupe_job_count.

Add detailed logs showing key reservation, processing started/completed, and final response returned.


"""