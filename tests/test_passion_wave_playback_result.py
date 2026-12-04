"""Playback completion must preserve the identity issued by the display."""

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.passion_wave import broker
from custom_components.passion_wave.media import LatestPlaybackQueue


@pytest.mark.parametrize(
    ("request_id", "action", "extra"),
    [
        (0, "passion_wave_complete_media", {}),
        (463, "passion_wave_complete_media_request", {"request": 463}),
    ],
)
def test_playback_completion_uses_the_matching_firmware_action(request_id, action, extra):
    """Old endpoints keep their original action and new requests echo their ID."""
    command = LatestPlaybackQueue().submit(
        kind=5, index=2, media_id="library://track/12", media_type="track",
        request=request_id,
    )
    hass, entry = object(), object()
    with patch.object(broker, "_async_send_to_bridge", new_callable=AsyncMock) as send:
        asyncio.run(broker._async_complete_media(hass, entry, command, 5))
    send.assert_awaited_once_with(
        hass, entry, action, {"kind": 5, "index": 2, "result": 5, **extra}
    )
