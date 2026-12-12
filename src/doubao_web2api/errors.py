from __future__ import annotations


class DoubaoWebError(RuntimeError):
    """Base error for this package."""


class LoginRequired(DoubaoWebError):
    """The browser profile is not logged in (or the login expired)."""


class QuotaExceeded(DoubaoWebError):
    """Doubao reports that the daily free quota has been used up."""


class GenerationFailed(DoubaoWebError):
    """Doubao reported a generation failure."""


class GenerationTimeout(DoubaoWebError):
    """The generation did not finish before the configured timeout."""


class VerificationRequired(DoubaoWebError):
    """Doubao showed a human verification challenge (captcha)."""


class ModelUnavailable(DoubaoWebError):
    """The requested model needs a subscription or is not offered."""


class AccountUnavailable(DoubaoWebError):
    """The requested account is cooling down, logged out, or missing."""


class BrowserLaunchFailed(DoubaoWebError):
    """Chrome could not be launched."""
