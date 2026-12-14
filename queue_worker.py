"""Pull typed nonprofit work with the credential used for error capture."""

import os

from pydantic import TypeAdapter

from infrai_client import InfraiClient
from nonprofit_service import ConsoleDelivery, NonprofitJob, run_job


def run_once() -> int:
    infrai = InfraiClient()
    handled = 0
    try:
        batch = infrai.queue.consume(
            queue=os.environ["INFRAI_QUEUE"], max_messages=5, visibility_timeout=60
        )
        adapter = TypeAdapter(NonprofitJob)
        for item in batch.get("items", []):
            job = adapter.validate_python(item["payload"])
            result = run_job(job, ConsoleDelivery(), infrai)
            print(f"completed {result.job_kind}: {result.reference}")
            handled += 1
    finally:
        InfraiClient.close(infrai)
    return handled


if __name__ == "__main__":
    print(f"handled {run_once()} job(s)")
