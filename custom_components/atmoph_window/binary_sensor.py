"""Binary sensor entities for Atmoph Window."""

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import AtmophConfigEntry, AtmophCoordinator
from .entity import AtmophEntity
from .protocol import AtmophState


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AtmophConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Atmoph binary sensors."""
    coordinator = entry.runtime_data
    if coordinator.data.view_id_supported:
        async_add_entities([AtmophInSyncSensor(coordinator)])


class AtmophInSyncSensor(AtmophEntity, BinarySensorEntity):
    """Whether a panorama follower shows the same panorama as its leader.

    Unknown unless this window is a follower and exactly one leader is
    connected: windows do not report which leader they follow. A leader's
    change is picked up on this window's own next update, at most a poll later.
    """

    _attr_translation_key = "in_sync"

    def __init__(self, coordinator: AtmophCoordinator) -> None:
        super().__init__(coordinator, "in_sync")

    @property
    def is_on(self) -> bool | None:
        """Compare this window's view with the leader's."""
        state = self.coordinator.data
        # Disconnected leaders count too: with two panoramas, the one still
        # connected may not be this window's.
        leaders = [
            entry.runtime_data
            for entry in self.hass.config_entries.async_loaded_entries(DOMAIN)
            if _has_role(entry.runtime_data.data, "L")
        ]
        if not _has_role(state, "F") or len(leaders) != 1:
            return None
        leader = leaders[0]
        if not (leader.last_update_success and leader.data.view_id and state.view_id):
            return None
        return _panorama_id(state.view_id) == _panorama_id(leader.data.view_id)


def _has_role(state: AtmophState, role: str) -> bool:
    return (state.panorama_role or "").startswith(role)


def _panorama_id(view_id: str) -> str:
    """Drop the `LAT1_` style prefix, which only says which third is shown."""
    return view_id.split("_", 1)[-1]
