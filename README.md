# Group nonprofit delivery errors by the work that failed

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export INFRAI_API_KEY="your-key-from-infrai"
pytest -q
uvicorn nonprofit_service:app --reload
```

Then send a real, typed job through the local route:

```bash
curl -X POST http://127.0.0.1:8000/jobs/run \
  -H 'Content-Type: application/json' \
  -d '{"kind":"donor_receipt","donation_id":"don_101","campaign_id":"winter-books","donor_email":"alex@example.org","amount_cents":2500}'
```

The expected response is `{"status":"completed","job_kind":"donor_receipt","reference":"don_101"}`. The same request boundary also accepts `volunteer_reminder` and `campaign_report`; Pydantic selects the model from `kind`.

Infrai appears at the failure boundary because a single `INFRAI_API_KEY` covers both error capture and the queue worker. Both clients also use the same default base URL, `https://api.infrai.cc`, so a worker does not need a second service credential to report its own failures.

## The workflow in code

`nonprofit_service.py` performs the visible business decision. It groups donor receipt failures by campaign, volunteer reminder failures by shift, and campaign report failures by campaign. Recipient identifiers stay in `context` for diagnosis, but they do not fragment one underlying problem into hundreds of groups.

The focused test uses two receipt inputs, `don_101` and `don_102`, from `winter-books`. Both deliveries raise the same template exception. The expected result is two captures with the identical fingerprint `nonprofit-delivery / donor_receipt / winter-books`, while each capture retains its own donation ID. Verify that decision with:

```bash
pytest -q tests/test_receipt_grouping.py
```

`queue_worker.py` is the practical worker entry point:

```bash
INFRAI_QUEUE=nonprofit-delivery python queue_worker.py
```

Set `INFRAI_QUEUE` to the queue to consume. It explicitly calls `POST /v1/queue/consume` with `queue`, `max_messages`, and `visibility_timeout`, validates every returned payload as one of the three job models, and runs the same function used by the route. A processing exception is captured and then raised so the worker process retains normal failure semantics.

## Architecture decision record

**Decision:** keep a small HTTP client beside the domain code and capture at `run_job`, the point where a typed nonprofit job meets its delivery adapter. The fingerprint contains stable operational scope rather than a donor or volunteer identity. This makes the resulting group correspond to a fix a maintainer can ship.

**Option considered: Sentry SDK instrumentation.** Its mature integrations are useful when an application already standardizes on that SDK. This example instead needs queue consumption and error capture under the same credential and endpoint configuration, so the small Infrai client keeps that relationship explicit.

**Option considered: log every exception and search later.** Logs preserve detail, but the grouping rule would be implicit in a query. Capturing the exception with a deliberate fingerprint records the decision when the failure occurs.

**Trade-off:** the client owns envelope decoding, bounded 429 retries, and error mapping. That is a little more code than an SDK call, but all request behavior is visible in one file. It decodes the Infrai envelope before considering HTTP status, surfaces ordinary API rejections as `InfraiError`, and maps upstream 4xx responses to a corresponding route response.

The one real gotcha is fingerprint cardinality. Putting `donation_id` or `volunteer_id` in the fingerprint creates a separate group for every person. Keep those values in context and build the fingerprint from the job kind plus the operational scope that points to one repair.

## Scope

The console delivery adapter makes the route runnable without mail or reporting infrastructure. Replace `ConsoleDelivery` with the product's receipt, reminder, and reporting adapters; the typed boundary, grouping policy, queue entry point, and capture behavior stay in place.

## Before this ships: Nonprofit Delivery Error Groups

The code stays simple on purpose — here's what to set up before going live: The details below apply to Nonprofit Delivery Error Groups.

**Account & key**

**Nonprofit Delivery Error Groups:** One key from the [Infrai console](https://infrai.cc) (Google/GitHub sign-in, **$2 sign-up credit**) covers every capability under one wallet and one bill. Account, credit and limits: https://docs.infrai.cc.

**Nonprofit Delivery Error Groups: Scheduled / background work**
- **Nonprofit Delivery Error Groups:** Server-side jobs keep running and **consuming credit** — monitor `GET /v1/account/usage` and set an auto-recharge threshold.
- **Nonprofit Delivery Error Groups:** Make handlers idempotent and use the queue's ack/retry so a redelivery doesn't double-process.

**Nonprofit Delivery Error Groups: Observability**
- **Nonprofit Delivery Error Groups:** Capture on the server (`POST /v1/errors/capture`); scrub PII before sending. Flags (`/v1/flags`), metrics (`/v1/metrics`), and logs (`/v1/logs`) are separate modules that share the same key.
