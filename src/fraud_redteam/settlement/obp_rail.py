"""Settlement of approved BANK TRANSFERS on the Open Bank Project sandbox.

Flow (DirectLogin, then transaction requests between the user's own sandbox accounts):
1. POST /my/logins/direct with the DirectLogin header -> token
2. pick the payer account (mapped deterministically from the simulated account number)
   and the merchant account (both owned by the sandbox user)
3. POST .../owner/transaction-request-types/SANDBOX_TAN/transaction-requests
4. if the request comes back INITIATED with a challenge (amount above the bank's
   challenge threshold), answer it with the sandbox answer and read the final status

The httpx client comes from fraud_redteam.safety.build_client(cfg, "obp", ...), so only
the allowlisted sandbox host is reachable. Credentials come from the environment.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from typing import Any

import httpx

from fraud_redteam.models import SettlementRequest, SettlementResult
from fraud_redteam.settlement.base import SettlementRail

SANDBOX_CHALLENGE_ANSWER = "123"


class OBPError(RuntimeError):
    pass


@dataclass
class OBPAccount:
    bank_id: str
    account_id: str
    label: str = ""
    balance: str | None = None
    currency: str | None = None

    @property
    def key(self) -> str:
        return f"{self.bank_id}/{self.account_id}"


@dataclass
class OBPSettings:
    base_url: str
    consumer_key: str
    username: str
    password: str
    api_version: str = "v5.1.0"
    tr_api_version: str = "v5.1.0"  # transaction requests (v5.1.0 routes to the v4.0.0 handler)
    transaction_request_type: str = "SANDBOX_TAN"
    payer_accounts: list[str] = field(default_factory=list)  # "BANK_ID/ACCOUNT_ID"
    merchant_account: str | None = None

    @classmethod
    def from_env(cls) -> "OBPSettings":
        missing = [n for n in ("OBP_BASE_URL", "OBP_CONSUMER_KEY", "OBP_USERNAME", "OBP_PASSWORD") if not os.environ.get(n)]
        if missing:
            raise OBPError(f"missing environment variables for Open Bank Project: {', '.join(missing)} (set them in .env)")
        return cls(
            base_url=os.environ["OBP_BASE_URL"].rstrip("/"),
            consumer_key=os.environ["OBP_CONSUMER_KEY"],
            username=os.environ["OBP_USERNAME"],
            password=os.environ["OBP_PASSWORD"],
            api_version=os.environ.get("OBP_API_VERSION", "v5.1.0"),
            tr_api_version=os.environ.get("OBP_TR_API_VERSION", "v5.1.0"),
            transaction_request_type=os.environ.get("OBP_TRANSACTION_REQUEST_TYPE", "SANDBOX_TAN"),
            payer_accounts=[a.strip() for a in os.environ.get("OBP_PAYER_ACCOUNTS", "").split(",") if a.strip()],
            merchant_account=os.environ.get("OBP_MERCHANT_ACCOUNT") or None,
        )


def _error_text(resp: httpx.Response) -> str:
    try:
        body = resp.json()
        return str(body.get("message") or body)[:300]
    except ValueError:
        return resp.text[:300]


class OBPClient:
    """Thin DirectLogin client over an allowlisted httpx.AsyncClient."""

    def __init__(self, client: httpx.AsyncClient, settings: OBPSettings) -> None:
        self.client = client
        self.s = settings
        self._token: str | None = None

    def _url(self, path: str, version: str | None = None) -> str:
        return f"{self.s.base_url}/obp/{version or self.s.api_version}{path}"

    async def login(self) -> None:
        header = f'DirectLogin username="{self.s.username}", password="{self.s.password}", consumer_key="{self.s.consumer_key}"'
        resp = await self.client.post(
            f"{self.s.base_url}/my/logins/direct",
            headers={"DirectLogin": header, "Content-Type": "application/json"},
        )
        if resp.status_code not in (200, 201):
            raise OBPError(f"DirectLogin failed ({resp.status_code}): {_error_text(resp)}")
        self._token = resp.json().get("token")
        if not self._token:
            raise OBPError("DirectLogin returned no token")

    async def request(self, method: str, path: str, *, version: str | None = None, json: Any = None) -> httpx.Response:
        if self._token is None:
            await self.login()
        headers = {"DirectLogin": f'token="{self._token}"', "Content-Type": "application/json"}
        return await self.client.request(method, self._url(path, version), headers=headers, json=json)

    async def my_accounts(self) -> list[OBPAccount]:
        resp = await self.request("GET", "/my/accounts")
        if resp.status_code != 200:
            raise OBPError(f"listing accounts failed ({resp.status_code}): {_error_text(resp)}")
        accounts = []
        for a in resp.json().get("accounts", []):
            accounts.append(OBPAccount(bank_id=a.get("bank_id", ""), account_id=a.get("id") or a.get("account_id", ""), label=a.get("label") or ""))
        return accounts

    async def account_balance(self, acc: OBPAccount) -> OBPAccount:
        resp = await self.request("GET", f"/my/banks/{acc.bank_id}/accounts/{acc.account_id}/account")
        if resp.status_code == 200:
            body = resp.json()
            bal = body.get("balance") or (body.get("balances") or [{}])[0].get("balance") or {}
            acc.balance, acc.currency = bal.get("amount"), bal.get("currency")
        return acc

    def _tr_base(self, payer: OBPAccount) -> str:
        return (
            f"/banks/{payer.bank_id}/accounts/{payer.account_id}/owner"
            f"/transaction-request-types/{self.s.transaction_request_type}/transaction-requests"
        )

    async def create_transaction_request(self, payer: OBPAccount, payee: OBPAccount, amount: str, currency: str, description: str) -> dict:
        body = {
            "to": {"bank_id": payee.bank_id, "account_id": payee.account_id},
            "value": {"currency": currency, "amount": amount},
            "description": description,
        }
        resp = await self.request("POST", self._tr_base(payer), version=self.s.tr_api_version, json=body)
        if resp.status_code not in (200, 201):
            return {"_http_status": resp.status_code, "_error": _error_text(resp)}
        return resp.json()

    async def answer_challenge(self, payer: OBPAccount, tr_id: str, challenge_id: str, answer: str = SANDBOX_CHALLENGE_ANSWER) -> dict:
        resp = await self.request(
            "POST", f"{self._tr_base(payer)}/{tr_id}/challenge", version=self.s.tr_api_version,
            json={"id": challenge_id, "answer": answer},
        )
        if resp.status_code not in (200, 201, 202):
            return {"_http_status": resp.status_code, "_error": _error_text(resp)}
        return resp.json()


def _challenge_id(tr: dict) -> str | None:
    ch = tr.get("challenge")
    if isinstance(ch, dict) and ch.get("id"):
        return ch["id"]
    chs = tr.get("challenges")
    if isinstance(chs, list) and chs and isinstance(chs[0], dict):
        return chs[0].get("id")
    return None


class OBPRail(SettlementRail):
    name = "obp"

    def __init__(self, client: httpx.AsyncClient, settings: OBPSettings) -> None:
        self.api = OBPClient(client, settings)
        self.settings = settings
        self._payers: list[OBPAccount] | None = None
        self._merchant: OBPAccount | None = None

    async def _resolve_accounts(self) -> None:
        if self._payers is not None:
            return
        def parse(key: str) -> OBPAccount:
            bank_id, account_id = key.split("/", 1)
            return OBPAccount(bank_id=bank_id, account_id=account_id)
        if self.settings.merchant_account and self.settings.payer_accounts:
            self._merchant = parse(self.settings.merchant_account)
            self._payers = [parse(k) for k in self.settings.payer_accounts]
            return
        owned = await self.api.my_accounts()
        if len(owned) < 2:
            raise OBPError(
                f"the sandbox user owns {len(owned)} account(s); at least 2 are needed (payer and merchant). "
                "Run `fraud-redteam obp-setup` or set OBP_PAYER_ACCOUNTS / OBP_MERCHANT_ACCOUNT."
            )
        self._merchant = parse(self.settings.merchant_account) if self.settings.merchant_account else owned[0]
        self._payers = [a for a in owned if a.key != self._merchant.key]

    def payer_for(self, account_number: str) -> OBPAccount:
        assert self._payers
        idx = int(hashlib.sha256(account_number.encode()).hexdigest(), 16) % len(self._payers)
        return self._payers[idx]

    async def settle(self, req: SettlementRequest) -> SettlementResult:
        await self._resolve_accounts()
        assert self._merchant is not None
        payer = self.payer_for(req.bank.account_number if req.bank else req.payment_id)
        amount = f"{req.amount_minor / 100:.2f}"
        description = f"fraud-redteam {req.metadata.get('run_id', '')} {req.payment_id}".strip()
        tr = await self.api.create_transaction_request(payer, self._merchant, amount, req.currency, description)
        detail: dict[str, Any] = {"payer": payer.key, "payee": self._merchant.key, "type": self.settings.transaction_request_type}
        if "_error" in tr:
            detail.update(http_status=tr["_http_status"], error=tr["_error"])
            # 4xx from OBP (e.g. insufficient funds, limits) = the rail refused the payment
            status = "rail_declined" if 400 <= tr["_http_status"] < 500 else "error"
            return SettlementResult(rail="obp", status=status, live=True, detail=detail)
        tr_id = tr.get("id")
        obp_status = tr.get("status")
        detail.update(obp_status=obp_status, transaction_ids=tr.get("transaction_ids"))
        challenge_id = _challenge_id(tr)
        if obp_status not in ("COMPLETED",) and challenge_id:
            # The bank asked for strong customer authentication (amount above its challenge threshold).
            detail["challenge_required"] = True
            answered = await self.api.answer_challenge(payer, tr_id, challenge_id)
            if "_error" in answered:
                detail.update(challenge_error=answered["_error"])
                return SettlementResult(rail="obp", status="rail_declined", ref=tr_id, live=True, detail=detail)
            obp_status = answered.get("status", obp_status)
            detail.update(obp_status=obp_status, transaction_ids=answered.get("transaction_ids"))
        if obp_status == "COMPLETED":
            return SettlementResult(rail="obp", status="settled", ref=tr_id, live=True, detail=detail)
        if obp_status in ("INITIATED", "PENDING", "NEXT_CHALLENGE_PENDING", "FORWARDED"):
            return SettlementResult(rail="obp", status="pending", ref=tr_id, live=True, detail=detail)
        return SettlementResult(rail="obp", status="rail_declined", ref=tr_id, live=True, detail=detail)


async def obp_smoke(client: httpx.AsyncClient, settings: OBPSettings) -> dict[str, Any]:
    """Read-only check for `fraud-redteam obp-check`: login, list accounts and balances."""
    api = OBPClient(client, settings)
    await api.login()
    accounts = [await api.account_balance(a) for a in await api.my_accounts()]
    return {
        "base_url": settings.base_url,
        "login": "ok",
        "accounts": [{"account": a.key, "label": a.label, "balance": a.balance, "currency": a.currency} for a in accounts],
    }
