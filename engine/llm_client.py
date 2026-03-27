"""Shared utility for LLM client selection and billing error detection."""
import os
import logging

logger = logging.getLogger(__name__)


def has_api_key() -> bool:
    """True if ANTHROPIC_API_KEY is set to a non-empty value."""
    return bool(os.getenv("ANTHROPIC_API_KEY", "").strip())


def is_billing_error(e: Exception) -> bool:
    """True if the error is due to missing/expired API credits or invalid key."""
    try:
        import anthropic
        if isinstance(e, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
            return True
        if isinstance(e, anthropic.APIStatusError):
            msg = str(e).lower()
            return any(kw in msg for kw in ["credit", "billing", "balance", "insufficient", "quota"])
    except ImportError:
        pass
    return False
