"""Supplier adapter based on the request method in the supplied VEX bot source.
Secrets must be set in environment variables; never commit them to GitHub.
"""
import json, os, re, time
import requests

API_URL = os.getenv("SUPPLIER_API_URL", "https://bantibhaiya.to/api/reseller_v1.php")
API_KEY = os.getenv("SUPPLIER_API_KEY", "")
MASTER_KEY = os.getenv("SUPPLIER_MASTER_KEY", "")
_last_call = 0.0


def is_configured():
    return bool(API_URL and API_KEY and MASTER_KEY)


def parse_supplier_response(raw):
    if not raw:
        return None, "Empty supplier response"
    value = str(raw).strip()
    if value.startswith("{") and value.endswith("}"):
        try:
            data = json.loads(value)
            status = str(data.get("status", "")).lower()
            if status == "success":
                keys = data.get("keys")
                if isinstance(keys, list) and keys and str(keys[0]).strip():
                    return str(keys[0]).strip(), None
                key = data.get("key") or data.get("license_key")
                if key:
                    return str(key).strip(), None
            if status == "error":
                return None, str(data.get("message", "Supplier rejected the order"))
        except (ValueError, TypeError):
            pass
    if re.fullmatch(r"[A-Z0-9]{4}(?:-[A-Z0-9]{4}){3}", value):
        return value, None
    if any(word in value.lower() for word in ("maintenance", "stock", "error", "invalid", "failed", "not found")):
        return None, value[:300]
    if re.fullmatch(r"[A-Za-z0-9_-]{8,50}", value):
        return value, None
    return None, value[:300]


def create_supplier_order(*, product_code: str, duration: str, quantity: int = 1, android_id: str | None = None):
    """POST form fields exactly as the old bot did: api_key/action/product_id/duration/quantity.
    Device-bound products may additionally send android_id.
    """
    global _last_call
    if not is_configured():
        raise RuntimeError("Supplier API credentials are not configured in the hosting environment.")
    quantity = max(1, min(int(quantity), 100))
    wait = 1.0 - (time.monotonic() - _last_call)
    if wait > 0:
        time.sleep(wait)
    payload = {
        "api_key": API_KEY,
        "action": "buy",
        "product_id": str(product_code),
        "duration": str(duration),
        "quantity": quantity,
    }
    if android_id:
        payload["android_id"] = str(android_id)
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "x-master-key": MASTER_KEY,
        "User-Agent": "TEAM-VEX-Store/1.0",
    }
    try:
        response = requests.post(API_URL, data=payload, headers=headers, timeout=20, verify=True)
        _last_call = time.monotonic()
        response.raise_for_status()
    except requests.RequestException as exc:
        _last_call = time.monotonic()
        raise RuntimeError(f"Supplier connection failed: {type(exc).__name__}") from exc
    key, error = parse_supplier_response(response.text)
    if not key:
        raise RuntimeError(error or "Supplier did not return a key")
    return key
