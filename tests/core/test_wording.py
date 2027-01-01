"""The language and the currency of texts to people."""

import pytest

from custom_components.homeems.core.wording import is_dutch, money_sign


@pytest.mark.parametrize(("language", "dutch"), [("nl", True), ("nl-BE", True), ("NL", True), ("en", False), ("de", False), ("", False), (None, False)])
def test_dutch_or_english(language: str | None, dutch: bool) -> None:
    assert is_dutch(language) is dutch


def test_a_currency_without_a_sign_is_its_code() -> None:
    assert [money_sign(c) for c in ("EUR", "USD", "GBP", "CHF", None)] == ["€", "$", "£", "CHF", "€"]
