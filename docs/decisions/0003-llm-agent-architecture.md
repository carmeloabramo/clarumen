# ADR-0003: Synchronous LLM calls, no task queue

> ⛔ **SUPERSEDED 2026-06-06 (migration `0146`).** Assessments now run through a durable `assessment_queue` drained by a dedicated worker process (`backend/app/worker.py`; the `clarumen-worker` service on Render), with a lease + reaper. The nginx `proxy_read_timeout` note below is also void — there is no nginx in production. Retained as a record of the original reasoning.


## Context

LLM calls (assessment, tailoring, coaching) take 10–30 seconds. This is unusual for a web API — standard practice for long-running operations is to use an async task queue (Celery, RQ, etc.) so the HTTP response returns immediately and the client polls for results.

## Decision

LLM calls are synchronous. The HTTP request blocks until the LLM response is complete. No task queue, no Redis, no worker process.

## Consequences

- **Simpler stack.** No Redis, no Celery workers, no job state management. Three containers instead of five or six.
- **Simpler frontend.** No polling logic, no job status pages. A spinner and a response is all that's needed.
- **Acceptable at personal scale.** The expected user count is 1–10 people. Each LLM call is triggered by a deliberate user action. Concurrent long-running requests are rare and acceptable to queue at the uvicorn level.
- **Does not scale to SaaS.** At hundreds of concurrent users, synchronous LLM calls would exhaust the thread pool and cause timeouts. This will need revisiting in Phase 4 (platform/multi-tenant mode).
- **30-second browser timeouts.** Some proxies and mobile browsers time out long-running requests. Mitigation: nginx `proxy_read_timeout` is set to 120s. For longer calls, streaming responses can be added without changing the queue architecture.
