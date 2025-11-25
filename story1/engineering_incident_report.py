"""
# Root Cause Hypothesis

Possible reasons for the problem, sorted by most likely first:

**Non-deterministic replay ordering**
The replay system is not processing events in the same order every time. Maybe it's using hash-based structures (which don't have fixed order), or reading from database without ORDER BY. If events apply in different order each time, the final result will be different.

**Non-idempotent event handlers**
Some event handlers are not idempotent means they give different results when run multiple times. Like if handler does INSERT with auto-generated ID, or calls external API, or increases counter without checking if already done - then running again will give different output.

**Racing/writer concurrency during replay**
If replay is running with multiple threads or background workers, and they are all writing to same data without proper locks or transactions, then different runs will give different results due to race conditions.

**Use of non-deterministic DB features**
Using database features that generate random or different values each time - like AUTO_INCREMENT, SERIAL, UUID() function. These will give different values in each replay run.

**Clock-skew or timestamp truncation**
If we are using timestamps for ordering, but they are getting rounded off or truncated differently, or system time is not consistent, then event order can change between runs.

**Schema/version drift in event format**
Event structure changed over time, so old events are interpreted differently now. Some events might get ignored or applied wrongly.

**Partial failures / retries with missing compensations**
If previous replay failed partially and retried, it might have left system in weird state. Next replay will start from different point and give different result.

## How replay could produce inconsistent results - simple examples

- If two events affect same record (first A then B), but system applies them as B then A, final state will be different.

- If event handler uses database INSERT with auto-ID, then each replay run will create different IDs or cause conflicts.

- If handler uses in-memory cache that gets reset differently in each run, it might use old/stale values inconsistently.

## Verification plan (how we can confirm the problem)

**Deterministic checksum comparison**
Run the replay 2-3 times locally with exact same event file. After each run, calculate hash of final summary (sort JSON keys properly). If hash is different each time, then we confirm non-determinism problem.

**Ordering audit**
Add logs to print order in which events are being applied (print sequence_id, timestamp, event_type, entity_id). Compare logs from different runs using diff command. If order is changing, that's the root cause.

Check if event store has sequence numbers and whether it returns events in same sequence always.

**Idempotency checks**
Add logs in handlers to track if they're doing non-idempotent operations (INSERT vs UPSERT, generate_id=True etc).

Run replay in "dry run" mode where actual database writes are replaced by in-memory operations. Compare with real run.

**Database queries for invariants**
Run count queries by entity and match with replay summary numbers.

Run queries before and after replay inside transaction to catch intermediate differences.

**Isolation-level tests**
Try running replay with stricter database transaction isolation (like SERIALIZABLE) to see if problem goes away.

**Re-run under different interleavings**
If replay uses concurrency, try running in single-threaded mode. If problem disappears, means concurrency was causing it.

**Event format/version checks**
Validate schema of all events. Add checks in replay code to fail loudly if unknown/wrong format is found.

**Reproduce with a unit test**
Write test that: (a) loads same event list, (b) runs replay N times, (c) checks if final hash is same. This test will fail when problem exists and help us find exact code path.

## Permanent fix proposal (long-term solution)

**Deterministic ordering**
All replays must process events in fixed order always: sort by (global_sequence_number, ledger_timestamp, event_id). Event store must maintain proper sequence numbers.

**Event immutability & append-only store**
Events should never be modified once written. Keep append-only log. Replay should read from this immutable log only.

**Idempotent handlers**
Make all handlers idempotent - they should handle same event multiple times safely. Use idempotency keys, INSERT ... ON CONFLICT DO NOTHING/UPDATE, deduplicate by event_id.

**Snapshotting + deterministic aggregation**
Take periodic snapshots of state to reduce replay time. Snapshots must be reproducible (use stable key ordering when serializing).

**Transaction guarantees**
Wrap event applications in transactions. Don't allow partial application, or provide compensating events.

**Schema/versioning & compatibility**
Version all event schemas properly. Replay code must handle old versions explicitly with migration rules.

**Deterministic ID generation**
Don't generate IDs during replay at runtime. If unique ID needed, generate deterministically from event_id (like sha256(event_id + purpose)), or store the original ID in event itself.

**Replay verification / checksum & monitoring**
After each replay, calculate and save deterministic checksum of final state. On re-run, checksums must match. Raise alert if they don't match.

Keep logs and checksums for each replay run for audit purpose.

**Improve observability + run in isolated environment**
Run replays in sandbox with no external side-effects (no emails, no external API calls). If side-effects needed, capture and replay them deterministically also.

**CI tests**
Add replay tests in CI pipeline using sample event files to catch issues early.

## Quick remediation (short-term fixes)

- Force single-threaded replay with explicit ORDER BY or sort by sequence.

- Add checksum verification at end of replay. Fail or alert if checksum doesn't match between runs.

- Convert database writes to idempotent upserts for replay code path.



"""