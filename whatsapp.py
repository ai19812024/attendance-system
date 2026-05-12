"""
whatsapp.py
-----------
Meta WhatsApp Cloud API integration for birthday notifications.

CRITICAL CORRECTNESS NOTE:
    The official Meta WhatsApp Cloud API DOES NOT support sending
    messages to WhatsApp groups. Outbound messages can only be sent to
    individual user phone numbers (E.164). Any "send to group" feature
    here is implemented as a 1:1 fan-out to each parent's phone.

Security + memory:
    * Credentials read from env vars on every call (never cached at
      import time, never logged).
    * Token NEVER appears in error strings — `_redact()` scrubs any
      long token-like blob before it's surfaced to the UI.
    * HTTP requests have hard timeouts; one request, one response,
      no connection pool, no socket leak.
    * Phone numbers are normalized to E.164 server-side and masked
      in responses.

Environment variables (read on every call, see `_load_config`):
    WHATSAPP_API_TOKEN          : Cloud API bearer token. SECRET.
    WHATSAPP_PHONE_NUMBER_ID    : Sender phone-number ID from Meta.
    WHATSAPP_API_VERSION        : Default "v19.0".
    WHATSAPP_TEMPLATE_BIRTHDAY  : Approved HSM template name for
                                  birthday wishes (default "birthday_wishes").
    WHATSAPP_TEMPLATE_LANG      : Template language code
                                  (default "en_US").
    WHATSAPP_CRON_SECRET        : Shared secret required by the
                                  /cron/birthdays/send endpoint
                                  (sent as X-Cron-Token header only;
                                  query-string support is intentionally
                                  removed to avoid access-log leaks).
    WHATSAPP_GROUP_ID           : ACCEPTED for backward compatibility
                                  with older configs. NOT used —
                                  Cloud API has no group recipient.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)

# `requests` is imported lazily so the rest of the app can boot — and
# the core attendance flow can work fully offline — even when the
# WhatsApp dependency is not installed. CLAUDE.md: "System must work
# offline locally." The lazy loader returns None if `requests` cannot
# be imported; every function that needs it surfaces a clean error
# instead of a hard crash.

_requests_mod = None
_requests_import_error: Optional[str] = None


def _get_requests():
    """Return the `requests` module on demand, or None if unavailable."""
    global _requests_mod, _requests_import_error
    if _requests_mod is not None:
        return _requests_mod
    if _requests_import_error is not None:
        return None
    try:
        import requests as _rq
    except ImportError as exc:
        _requests_import_error = (
            "Python package 'requests' is not installed; "
            "WhatsApp features are disabled. "
            "Install with: pip install -r requirements.txt"
        )
        logger.warning(_requests_import_error)
        return None
    _requests_mod = _rq
    return _requests_mod

# --- Limits -----------------------------------------------------------------

MAX_RETRIES = 3
RETRY_BACKOFF = (1, 2, 4)              # exponential backoff in seconds
REQUEST_TIMEOUT = 15                   # seconds
MAX_MESSAGE_LENGTH = 4096
MAX_RECIPIENTS_PER_BATCH = 500
INTER_SEND_DELAY_SEC = 0.05            # ~20 msg/s, well under Meta's 80/s

# E.164: leading '+' followed by 8-15 digits.
_E164_RE = re.compile(r"^\+\d{8,15}$")


# --- Errors -----------------------------------------------------------------

class WhatsAppError(Exception):
    """Base exception for WhatsApp operations."""


class ConfigError(WhatsAppError):
    """Configuration is incomplete or invalid."""


class SendError(WhatsAppError):
    """Failed to send message (non-retryable)."""


class RateLimitError(WhatsAppError):
    """Rate limited by Meta API."""


# --- Config (resolved per call, never cached at import time) ---------------

@dataclass(frozen=True)
class _Config:
    api_version: str
    phone_number_id: str
    token: str
    template_birthday: str
    template_lang: str

    def is_complete(self) -> bool:
        return bool(self.token and self.phone_number_id and self.template_birthday)


def _load_config() -> _Config:
    return _Config(
        api_version=os.environ.get("WHATSAPP_API_VERSION", "v19.0").strip(),
        phone_number_id=os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "").strip(),
        token=os.environ.get("WHATSAPP_API_TOKEN", "").strip(),
        template_birthday=os.environ.get(
            "WHATSAPP_TEMPLATE_BIRTHDAY",
            os.environ.get("WHATSAPP_MESSAGE_TEMPLATE_BIRTHDAY", "birthday_wishes"),
        ).strip(),
        template_lang=os.environ.get("WHATSAPP_TEMPLATE_LANG", "en_US").strip(),
    )


def public_config_view() -> dict:
    """Safe-to-render config snapshot. Token always masked."""
    cfg = _load_config()
    return {
        "configured": cfg.is_complete(),
        "api_version": cfg.api_version,
        "phone_number_id": cfg.phone_number_id or "(not set)",
        "template_birthday": cfg.template_birthday,
        "template_lang": cfg.template_lang,
        "token_set": bool(cfg.token),
        "token_preview": _mask_token(cfg.token) if cfg.token else "",
    }


# --- Validation + sanitization -----------------------------------------------

def _sanitize_text(text: str, max_len: int = MAX_MESSAGE_LENGTH) -> str:
    """Remove newlines/control chars, cap length."""
    if not text:
        return ""
    # Remove control characters except newline/tab.
    text = "".join(c for c in text if ord(c) >= 32 or c in "\n\t")
    # Cap length.
    return text[:max_len]


def normalize_phone(raw: str) -> Optional[str]:
    """
    Normalize a stored phone string to E.164 (leading +, digits only).
    Returns None if the input cannot be reasonably interpreted.
    """
    if not raw:
        return None
    text = str(raw).strip()
    # Strip everything non-digit; we always re-add the leading +.
    digits = re.sub(r"\D+", "", text)
    if not digits:
        return None
    candidate = "+" + digits
    return candidate if _E164_RE.match(candidate) else None


def _build_headers(token: str) -> dict:
    """Return HTTP headers for Cloud API requests."""
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


# --- Message building -------------------------------------------------------

def _build_text_message(to_e164_no_plus: str, body: str) -> dict:
    """Build a free-form text message payload (24h service window only)."""
    body = _sanitize_text(body)
    if not body:
        raise ValueError("Message body cannot be empty.")
    return {
        "messaging_product": "whatsapp",
        "to": to_e164_no_plus,
        "type": "text",
        "text": {"body": body},
    }


def _build_template_message(
    to_e164_no_plus: str,
    template_name: str,
    template_lang: str,
    parameters: Optional[list[dict]] = None,
) -> dict:
    """Build a HSM template message payload."""
    payload = {
        "messaging_product": "whatsapp",
        "to": to_e164_no_plus,
        "type": "template",
        "template": {
            "name": template_name,
            "language": {"code": template_lang},
        },
    }
    if parameters:
        payload["template"]["components"] = [
            {"type": "body", "parameters": parameters}
        ]
    return payload


# --- HTTP request + retry ---------------------------------------------------

def _api_url(cfg: _Config, suffix: str) -> str:
    """
    Build a Graph API URL. Uses graph.facebook.com — graph.instagram.com
    is a different product and does NOT serve the WhatsApp Cloud API.
    """
    return f"https://graph.facebook.com/{cfg.api_version}/{suffix}"


def _post_messages(cfg: _Config, payload: dict) -> dict:
    """POST to /{phone_number_id}/messages with retry + safe error redaction."""
    rq = _get_requests()
    if rq is None:
        raise ConfigError(
            "Python package 'requests' is not installed; "
            "WhatsApp features are disabled."
        )
    url = _api_url(cfg, f"{cfg.phone_number_id}/messages")
    headers = _build_headers(cfg.token)

    for attempt in range(MAX_RETRIES):
        try:
            resp = rq.post(
                url, json=payload, headers=headers, timeout=REQUEST_TIMEOUT,
            )
        except rq.Timeout:
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_BACKOFF[attempt])
                continue
            raise SendError("Request timed out.") from None
        except rq.RequestException as exc:
            raise SendError(_redact(f"Network error: {exc}")) from None

        if resp.status_code == 429:
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_BACKOFF[attempt])
                continue
            raise RateLimitError("Rate limited by Meta. Try again later.")

        if 200 <= resp.status_code < 300:
            try:
                return resp.json()
            except ValueError:
                raise SendError("Bad JSON from WhatsApp.") from None

        if 400 <= resp.status_code < 500:
            raise SendError(_redact(_extract_error(resp)))

        # 5xx — retry
        if attempt < MAX_RETRIES - 1:
            time.sleep(RETRY_BACKOFF[attempt])
            continue
        raise SendError(_redact(f"Server error ({resp.status_code})."))

    raise SendError("All retry attempts failed.")


# --- Public API -------------------------------------------------------------

def test_connection() -> dict:
    """
    Verify token + phone-number-id without sending any message.

    Hits GET /{phone_number_id} and returns the verified business
    name and display number. Idempotent. Returns:
        {"ok": bool, "message": str, "details": dict|None}
    """
    cfg = _load_config()
    if not cfg.is_complete():
        return {"ok": False,
                "message": "WhatsApp not configured (missing token, phone ID, "
                           "or template).",
                "details": None}

    rq = _get_requests()
    if rq is None:
        return {"ok": False,
                "message": ("Python package 'requests' is not installed; "
                            "WhatsApp features are disabled."),
                "details": None}

    url = _api_url(cfg, cfg.phone_number_id)
    try:
        resp = rq.get(
            url, headers=_build_headers(cfg.token), timeout=REQUEST_TIMEOUT,
        )
    except rq.RequestException as exc:
        return {"ok": False,
                "message": _redact(f"Network error: {exc}"),
                "details": None}

    if 200 <= resp.status_code < 300:
        try:
            body = resp.json()
        except ValueError:
            return {"ok": False, "message": "Bad JSON from WhatsApp.",
                    "details": None}
        return {
            "ok": True,
            "message": "Connection OK.",
            "details": {
                "verified_name": body.get("verified_name"),
                "display_phone_number": body.get("display_phone_number"),
                "quality_rating": body.get("quality_rating"),
            },
        }

    return {"ok": False,
            "message": _redact(_extract_error(resp)),
            "details": None}


def send_birthday_to_parent(parent_phone_e164: str,
                            student_name: str,
                            parent_name: str = "") -> dict:
    """
    Send the approved birthday HSM template to ONE parent's phone.

    Returns: {"ok": bool, "message_id": str|None, "error": str|None}
    """
    cfg = _load_config()
    if not cfg.is_complete():
        return {"ok": False, "message_id": None,
                "error": "WhatsApp not configured."}
    if not _E164_RE.match(parent_phone_e164 or ""):
        return {"ok": False, "message_id": None,
                "error": "Invalid recipient phone."}

    student_name = _sanitize_text(student_name, 100)
    parent_name  = _sanitize_text(parent_name,  100)
    if not student_name:
        return {"ok": False, "message_id": None,
                "error": "Student name is required."}

    params = [{"type": "text", "text": student_name}]
    if parent_name:
        params.append({"type": "text", "text": parent_name})

    payload = _build_template_message(
        to_e164_no_plus=parent_phone_e164.lstrip("+"),
        template_name=cfg.template_birthday,
        template_lang=cfg.template_lang,
        parameters=params,
    )

    try:
        body = _post_messages(cfg, payload)
    except WhatsAppError as exc:
        return {"ok": False, "message_id": None, "error": str(exc)}

    msg_id = (body.get("messages") or [{}])[0].get("id")
    return {"ok": True, "message_id": msg_id, "error": None}


def send_birthdays_to_parents_batch(students: list[dict]) -> dict:
    """
    Fan out the birthday template 1:1 to each student's parent phone.

    Each `students` item must have keys:
        Name (student),
        ParentName (optional),
        Phone (parent's phone, will be normalized to E.164).

    Returns:
        {
          "configured": bool,
          "sent": int,
          "failed": int,
          "skipped_invalid_phone": int,
          "rate_limited": bool,
          "results": [{phone(masked), student, ok, error|message_id}, ...],
        }
    """
    cfg = _load_config()
    if not cfg.is_complete():
        return {"configured": False, "sent": 0, "failed": 0,
                "skipped_invalid_phone": 0, "rate_limited": False,
                "results": [], "error": "WhatsApp not configured."}

    if len(students) > MAX_RECIPIENTS_PER_BATCH:
        students = students[:MAX_RECIPIENTS_PER_BATCH]

    sent = failed = skipped = 0
    rate_limited = False
    results: list[dict] = []

    for s in students:
        student_name = (s.get("Name") or "").strip()
        parent_name  = (s.get("ParentName") or "").strip()
        phone_e164   = normalize_phone(s.get("Phone") or "")

        if not phone_e164:
            skipped += 1
            results.append({
                "phone": _mask_phone(s.get("Phone") or ""),
                "student": student_name, "ok": False,
                "error": "Invalid phone number.",
            })
            continue

        outcome = send_birthday_to_parent(
            phone_e164, student_name=student_name, parent_name=parent_name,
        )

        if outcome["ok"]:
            sent += 1
        else:
            failed += 1
            if outcome.get("error", "").lower().startswith("rate limited"):
                rate_limited = True

        results.append({
            "phone": _mask_phone(phone_e164),
            "student": student_name,
            "ok": outcome["ok"],
            "message_id": outcome.get("message_id"),
            "error": outcome.get("error"),
        })

        if rate_limited:
            break
        time.sleep(INTER_SEND_DELAY_SEC)

    return {
        "configured": True,
        "sent": sent,
        "failed": failed,
        "skipped_invalid_phone": skipped,
        "rate_limited": rate_limited,
        "results": results,
    }


# --- Redaction helpers ------------------------------------------------------

def _mask_token(token: str) -> str:
    """Show first 4 + last 4 only. For status display only."""
    if not token:
        return ""
    if len(token) <= 12:
        return "****"
    return f"{token[:4]}…{token[-4:]}"


def _mask_phone(phone: str) -> str:
    """Mask all but the last 4 digits."""
    digits = re.sub(r"\D+", "", phone or "")
    if not digits:
        return "****"
    plus = "+" if (phone or "").startswith("+") else ""
    return plus + ("*" * max(0, len(digits) - 4)) + digits[-4:]


def _redact(text: str) -> str:
    """
    Last-ditch defense: scrub anything resembling a long bearer token
    from free-form error text before surfacing to the UI / logs.
    """
    if not text:
        return ""
    return re.sub(r"[A-Za-z0-9_\-]{30,}", "[REDACTED]", text)


def _extract_error(resp) -> str:
    """Pull Meta's structured error message; never echoes request payload."""
    try:
        data = resp.json()
        err = data.get("error", {}) if isinstance(data, dict) else {}
        return err.get("message") or f"HTTP {resp.status_code}"
    except (ValueError, AttributeError):
        return f"HTTP {resp.status_code}"
