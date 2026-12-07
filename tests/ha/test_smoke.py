from homeassistant.core import HomeAssistant


async def test_hass_starts(hass: HomeAssistant) -> None:
    assert hass.state is not None
