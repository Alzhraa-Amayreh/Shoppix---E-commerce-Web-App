"""SCRUM-18. PayPal Orders v2 sandbox adapter. No card data reaches Django."""
import base64
import json
import os
import re
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from django.conf import settings

BASE = "https://api-m.sandbox.paypal.com"


class GatewayError(Exception):
    """No verified settlement. Keep the order pending for a safe retry."""


class Declined(GatewayError):
    """The provider reported a definitive refusal."""


def mode():
    if os.getenv("PAYPAL_SANDBOX_CLIENT_ID") and os.getenv("PAYPAL_SANDBOX_CLIENT_SECRET"):
        return "sandbox"
    if settings.DEBUG and os.getenv("SHOPPIX_PAYMENT_DEMO") == "1":
        return "demo"
    return "unavailable"


def _post(path, body, headers):
    req = Request(BASE + path, body, headers, method="POST")
    try:
        with urlopen(req, timeout=8) as reply:
            result = json.load(reply)
    except HTTPError as error:
        if error.code == 422:
            try:
                issue = json.load(error)["details"][0]["issue"]
            except (KeyError, TypeError, ValueError, IndexError, OSError):
                raise GatewayError from error
            if issue in ("INSTRUMENT_DECLINED", "PAYER_CANNOT_PAY", "TRANSACTION_REFUSED"):
                raise Declined from error
        raise GatewayError from error
    except (OSError, ValueError) as error:
        raise GatewayError from error
    if not isinstance(result, dict):
        raise GatewayError
    return result


def _request(path, payload, request_id):
    client = os.environ["PAYPAL_SANDBOX_CLIENT_ID"]
    secret = os.environ["PAYPAL_SANDBOX_CLIENT_SECRET"]
    basic = base64.b64encode(f"{client}:{secret}".encode()).decode()
    auth = _post("/v1/oauth2/token", b"grant_type=client_credentials", {
        "Authorization": "Basic " + basic, "Content-Type": "application/x-www-form-urlencoded",
    })
    if not auth.get("access_token"):
        raise GatewayError
    return _post("/v2/checkout/orders" + path, json.dumps(payload).encode(), {
        "Authorization": "Bearer " + auth["access_token"], "Content-Type": "application/json",
        "PayPal-Request-Id": request_id, "Prefer": "return=representation",
    })


def create(order):
    data = _request("", {"intent": "CAPTURE", "purchase_units": [{
        "custom_id": str(order.pk), "amount": {"currency_code": "USD", "value": str(order.total)},
    }]}, f"shoppix-create-{order.pk}")
    ref = data.get("id")
    if not isinstance(ref, str) or not re.fullmatch(r"[A-Z0-9]{1,36}", ref):
        raise GatewayError
    return ref


def capture(order, ref):
    # Reuse the same provider request ID after timeouts or an interrupted response.
    data = _request(f"/{ref}/capture", {}, f"shoppix-capture-{ref}")
    try:
        unit, = data["purchase_units"]
        receipt, = unit["payments"]["captures"]
        if (data["id"] == ref and unit["custom_id"] == str(order.pk)
                and receipt["status"] in ("DECLINED", "FAILED")):
            raise Declined
        amount = receipt["amount"]
        valid = (
            data["id"] == ref and data["status"] == "COMPLETED"
            and unit["custom_id"] == str(order.pk) and receipt["status"] == "COMPLETED"
            and amount["currency_code"] == "USD" and Decimal(amount["value"]) == order.total
        )
    except (TypeError, KeyError, ValueError, InvalidOperation) as error:
        raise GatewayError from error
    if not valid:
        raise GatewayError
