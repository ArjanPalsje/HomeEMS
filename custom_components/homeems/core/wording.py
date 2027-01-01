"""How texts to people are written: the language and the sign of the currency."""

from __future__ import annotations

MONEY_SIGNS = {"EUR": "€", "USD": "$", "GBP": "£"}


def is_dutch(language: str | None) -> bool:
    """Dutch, or a variant of it (nl-BE); every other language gets English."""
    return (language or "").lower().startswith("nl")


def money_sign(currency: str | None) -> str:
    """Its sign, or its own code when it has none here; euro when no currency is set."""
    code = currency or "EUR"
    return MONEY_SIGNS.get(code, code)
