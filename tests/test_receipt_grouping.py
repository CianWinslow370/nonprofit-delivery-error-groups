import pytest

from nonprofit_service import DonorReceipt, run_job


class RejectingDelivery:
    def deliver(self, job: DonorReceipt) -> str:
        raise ValueError("receipt template has no tax-year field")


class CaptureSpy:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.errors = self

    def capture(self, **payload: object) -> dict:
        self.calls.append(payload)
        return {"event_id": "evt_test"}


def test_receipt_failures_group_by_campaign_and_keep_donation_context() -> None:
    client = CaptureSpy()
    receipts = [
        DonorReceipt(
            kind="donor_receipt",
            donation_id="don_101",
            campaign_id="winter-books",
            donor_email="alex@example.org",
            amount_cents=2500,
        ),
        DonorReceipt(
            kind="donor_receipt",
            donation_id="don_102",
            campaign_id="winter-books",
            donor_email="sam@example.org",
            amount_cents=4000,
        ),
    ]

    for receipt in receipts:
        with pytest.raises(ValueError, match="tax-year"):
            run_job(receipt, RejectingDelivery(), client)  # type: ignore[arg-type]

    assert [call["fingerprint"] for call in client.calls] == [
        ["nonprofit-delivery", "donor_receipt", "winter-books"],
        ["nonprofit-delivery", "donor_receipt", "winter-books"],
    ]
    assert [call["context"]["job"]["donation_id"] for call in client.calls] == [  # type: ignore[index]
        "don_101",
        "don_102",
    ]
