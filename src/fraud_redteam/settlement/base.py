"""Settlement: after the fraud engine approves, the merchant settles the payment on a rail.

- card          -> Stripe test mode (settlement/stripe_rail.py), PaymentMethod test tokens only
- bank_transfer -> Open Bank Project sandbox (settlement/obp_rail.py), transaction requests
- anything else, or once a rail's live budget is used up -> SimulatedRail (issuer simulation only)

Rails receive an allowlisted httpx client built by fraud_redteam.safety.build_client.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from fraud_redteam.models import SettlementRequest, SettlementResult


class SettlementRail(ABC):
    name: str

    @abstractmethod
    async def settle(self, req: SettlementRequest) -> SettlementResult: ...

    async def aclose(self) -> None:
        return None


class SimulatedRail(SettlementRail):
    """No network. Dead cards are refused by the simulated issuer."""

    name = "simulated"

    async def settle(self, req: SettlementRequest) -> SettlementResult:
        if req.card is not None and not req.card.issuer_live:
            return SettlementResult(rail="simulated", status="issuer_declined", detail={"decline_code": "card_declined"})
        return SettlementResult(rail="simulated", status="settled", ref=f"sim_{req.payment_id}")


class SettlementRouter:
    """Routes by payment method and enforces each rail's live-call budget."""

    def __init__(
        self,
        card_rail: SettlementRail | None = None,
        bank_rail: SettlementRail | None = None,
        *,
        max_live_card: int = 0,
        max_live_bank: int = 0,
        on_live_call: "callable | None" = None,
    ) -> None:
        self.card_rail = card_rail
        self.bank_rail = bank_rail
        self.simulated = SimulatedRail()
        self.max_live = {"card": max_live_card, "bank_transfer": max_live_bank}
        self.used = {"card": 0, "bank_transfer": 0}
        self.on_live_call = on_live_call  # e.g. RunControl.check, called before each live call

    async def settle(self, req: SettlementRequest) -> SettlementResult:
        rail = self.card_rail if req.method == "card" else self.bank_rail
        if rail is None or self.used[req.method] >= self.max_live[req.method]:
            return await self.simulated.settle(req)
        if self.on_live_call is not None:
            self.on_live_call()
        self.used[req.method] += 1
        try:
            return await rail.settle(req)
        except Exception as exc:  # a rail failure must not crash the run
            return SettlementResult(rail=rail.name, status="error", live=True, detail={"error": type(exc).__name__, "message": str(exc)[:300]})

    async def aclose(self) -> None:
        for rail in (self.card_rail, self.bank_rail):
            if rail is not None:
                await rail.aclose()
