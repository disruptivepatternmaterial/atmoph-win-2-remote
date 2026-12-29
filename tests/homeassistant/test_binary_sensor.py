"""Panorama sync sensor tests."""

from __future__ import annotations

import pytest
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.atmoph_window.config_flow import AtmophWindowConfigFlow
from custom_components.atmoph_window.const import (
    CONF_ADVERTISED_NAME,
    CONF_DEVICE_UUID,
    DOMAIN,
)
from custom_components.atmoph_window.protocol import PANORAMA_ROLE_UUID, VIEW_ID_UUID

from .fakes import (
    ROTATED_ADDRESS,
    SECOND_WINDOW_ADDRESS,
    SECOND_WINDOW_NAME,
    WINDOW_ADDRESS,
    FakeBleakClient,
    FakeBluetooth,
    make_service_info,
)
from .helpers import entity_id_for


async def _add_window(hass: HomeAssistant, name: str, address: str) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=name,
        unique_id=name,
        version=AtmophWindowConfigFlow.VERSION,
        data={
            CONF_ADVERTISED_NAME: name,
            "address": address,
            CONF_DEVICE_UUID: None,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)


@pytest.fixture
async def leader(
    hass: HomeAssistant, fake_bluetooth: FakeBluetooth, loaded_entry: MockConfigEntry
) -> FakeBleakClient:
    """Set up a second window and make it the leader of the first."""
    fake_bluetooth.service_infos.append(
        make_service_info(name=SECOND_WINDOW_NAME, address=SECOND_WINDOW_ADDRESS)
    )
    await _add_window(hass, SECOND_WINDOW_NAME, SECOND_WINDOW_ADDRESS)
    client = fake_bluetooth.client_at(SECOND_WINDOW_ADDRESS)
    client.notify(PANORAMA_ROLE_UUID, b"L")
    client.notify(VIEW_ID_UUID, b"LAT1_AAAA/1")
    fake_bluetooth.client_at(WINDOW_ADDRESS).notify(PANORAMA_ROLE_UUID, b"F")
    await hass.async_block_till_done()
    return client


async def test_a_follower_reports_whether_it_matches_its_leader(
    hass: HomeAssistant, fake_bluetooth: FakeBluetooth, leader: FakeBleakClient
) -> None:
    """The prefix differs between windows in step, so only the rest counts."""
    follower = fake_bluetooth.client_at(WINDOW_ADDRESS)
    in_sync = entity_id_for(hass, "binary_sensor", "in_sync")

    follower.notify(VIEW_ID_UUID, b"LAT2_AAAA/2")
    await hass.async_block_till_done()
    assert hass.states.get(in_sync).state == STATE_ON

    follower.notify(VIEW_ID_UUID, b"LAT2_BBBB/2")
    await hass.async_block_till_done()
    assert hass.states.get(in_sync).state == STATE_OFF


async def test_sync_is_unknown_without_a_leader_to_compare_with(
    hass: HomeAssistant, fake_bluetooth: FakeBluetooth, leader: FakeBleakClient
) -> None:
    """A disconnected leader's last view says nothing about now."""
    follower = fake_bluetooth.client_at(WINDOW_ADDRESS)

    await leader.disconnect()
    follower.notify(VIEW_ID_UUID, b"LAT2_AAAA/2")
    await hass.async_block_till_done()

    in_sync = entity_id_for(hass, "binary_sensor", "in_sync")
    assert hass.states.get(in_sync).state == STATE_UNKNOWN


async def test_sync_is_unknown_with_two_leaders_even_if_one_is_disconnected(
    hass: HomeAssistant, fake_bluetooth: FakeBluetooth, leader: FakeBleakClient
) -> None:
    """The leader still connected may belong to the other panorama."""
    fake_bluetooth.service_infos.append(
        make_service_info(name="Third Window", address=ROTATED_ADDRESS)
    )
    await _add_window(hass, "Third Window", ROTATED_ADDRESS)
    fake_bluetooth.client_at(ROTATED_ADDRESS).notify(PANORAMA_ROLE_UUID, b"L")

    await leader.disconnect()
    fake_bluetooth.client_at(WINDOW_ADDRESS).notify(VIEW_ID_UUID, b"LAT2_BBBB/2")
    await hass.async_block_till_done()

    in_sync = entity_id_for(hass, "binary_sensor", "in_sync")
    assert hass.states.get(in_sync).state == STATE_UNKNOWN


async def test_sync_is_unknown_for_a_window_outside_a_panorama(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    """A window on its own has nothing to be in step with."""
    in_sync = entity_id_for(hass, "binary_sensor", "in_sync")
    assert hass.states.get(in_sync).state == STATE_UNKNOWN


async def test_a_window_without_a_view_id_gets_no_sync_sensor(
    hass: HomeAssistant, fake_bluetooth: FakeBluetooth, config_entry: MockConfigEntry
) -> None:
    """There is nothing to compare, so there is no entity stuck on unknown."""
    fake_bluetooth.view_id_supported = False
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    entries = er.async_entries_for_config_entry(
        er.async_get(hass), config_entry.entry_id
    )
    assert "binary_sensor" not in {item.domain for item in entries}
