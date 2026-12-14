"""Typed nonprofit jobs with error grouping at the business boundary."""

from __future__ import annotations

import traceback
from typing import Annotated, Literal, Protocol, Union

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from infrai_client import InfraiClient, InfraiError


class DonorReceipt(BaseModel):
    kind: Literal["donor_receipt"]
    donation_id: str
    campaign_id: str
    donor_email: str
    amount_cents: int = Field(gt=0)


class VolunteerReminder(BaseModel):
    kind: Literal["volunteer_reminder"]
    shift_id: str
    volunteer_id: str
    destination: str


class CampaignReport(BaseModel):
    kind: Literal["campaign_report"]
    campaign_id: str
    reporting_period: str


NonprofitJob = Annotated[
    Union[DonorReceipt, VolunteerReminder, CampaignReport],
    Field(discriminator="kind"),
]


class JobResult(BaseModel):
    status: Literal["completed"]
    job_kind: str
    reference: str


class DeliveryPort(Protocol):
    def deliver(self, job: NonprofitJob) -> str:
        raise AssertionError("DeliveryPort is an interface")


class ConsoleDelivery:
    def deliver(self, job: NonprofitJob) -> str:
        if isinstance(job, DonorReceipt):
            return job.donation_id
        if isinstance(job, VolunteerReminder):
            return job.shift_id
        return f"{job.campaign_id}:{job.reporting_period}"


def grouping_key(job: NonprofitJob) -> list[str]:
    """Group actionable failures without splitting on each recipient or donation."""
    if isinstance(job, DonorReceipt):
        scope = job.campaign_id
    elif isinstance(job, VolunteerReminder):
        scope = job.shift_id
    else:
        scope = job.campaign_id
    return ["nonprofit-delivery", job.kind, scope]


def run_job(job: NonprofitJob, delivery: DeliveryPort, infrai: InfraiClient) -> JobResult:
    try:
        reference = delivery.deliver(job)
    except Exception as exc:
        infrai.errors.capture(
            title=f"{job.kind} delivery failed",
            message=str(exc),
            exception=traceback.format_exc(),
            level="error",
            fingerprint=grouping_key(job),
            context={"job": job.model_dump(mode="json")},
        )
        raise
    return JobResult(status="completed", job_kind=job.kind, reference=reference)


app = FastAPI(title="Nonprofit delivery error capture")


@app.post("/jobs/run", response_model=JobResult)
def run_job_route(job: NonprofitJob) -> JobResult:
    infrai = InfraiClient()
    try:
        return run_job(job, ConsoleDelivery(), infrai)
    except InfraiError as exc:
        status = exc.status_code if 400 <= exc.status_code < 500 else 502
        raise HTTPException(status_code=status, detail={"code": exc.code}) from exc
    finally:
        InfraiClient.close(infrai)
