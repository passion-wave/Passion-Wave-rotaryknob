"""The picker and playlist browsing share one authoritative approval list."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from custom_components import passion_wave
from custom_components.passion_wave.const import MEDIA_ALLOW_ALL_EXCEPT


@pytest.mark.parametrize("legacy_options", [{}, {"visible_playlists": ["__all__"]}])
def test_missing_or_unrestricted_options_publish_an_empty_page(legacy_options):
    page, music_assistant = get_media(
        "get_library", legacy_options, media_type="playlist", offset=16, limit=8,
    )
    assert page == {
        "offset": 16, "limit": 8, "returned": 0, "total": 0,
        "has_more": False, "items": [],
    }
    music_assistant.assert_not_called()


def test_catalog_response_contains_only_explicit_playlist_approvals():
    kept = "library://playlist/7"
    page, music_assistant = get_media(
        "get_library", {"visible_playlists": ["__all__", kept]},
        response={"items": [
            {"uri": kept, "name": "Approved"},
            {"uri": "library://playlist/9", "name": "Unapproved"},
        ]},
        media_type="playlist", offset=0, limit=8,
    )
    music_assistant.assert_awaited_once()
    assert [item["uri"] for item in page["items"]] == [kept]


@pytest.mark.parametrize("media_type", ["playlist", "radio", "podcast"])
def test_allow_all_without_exceptions_preserves_provider_paging(media_type):
    uri = f"library://{media_type}/7"
    page, music_assistant = get_media(
        "get_library", {f"{media_type}_approval_mode": MEDIA_ALLOW_ALL_EXCEPT},
        response={"items": [{"uri": uri, "name": "Available"}]},
        media_type=media_type, offset=4, limit=8,
    )
    assert music_assistant.await_args.args[2]["offset"] == 4
    assert [item["uri"] for item in page["items"]] == [uri]


def test_allow_all_excludes_only_selected_exceptions():
    kept = "library://podcast/7"
    excluded = "library://podcast/5"
    page, _ = get_media(
        "get_library", {"podcast_approval_mode": MEDIA_ALLOW_ALL_EXCEPT,
                        "visible_podcasts": [excluded], "excluded_podcasts": [excluded]},
        response={"items": [{"uri": excluded}, {"uri": kept}]},
        media_type="podcast", offset=0, limit=8,
    )
    assert [item["uri"] for item in page["items"]] == [kept]


def test_excluded_playlist_cannot_expose_tracks():
    excluded = "library://playlist/5"
    page, music_assistant = get_media(
        "get_playlist_tracks", {"playlist_approval_mode": MEDIA_ALLOW_ALL_EXCEPT,
                                "excluded_playlists": [excluded]},
        playlist_id=excluded, offset=0, limit=8,
    )
    assert page["items"] == []
    music_assistant.assert_not_called()


def test_tracks_from_an_unapproved_playlist_are_inaccessible():
    page, music_assistant = get_media(
        "get_playlist_tracks", {"visible_playlists": ["library://playlist/7"]},
        playlist_id="library://playlist/9", offset=0, limit=8,
    )
    assert page["items"] == []
    music_assistant.assert_not_called()


def test_an_approved_playlist_exposes_its_tracks():
    playlist = "library://playlist/7"
    track = "library://track/3"
    page, music_assistant = get_media(
        "get_playlist_tracks", {"visible_playlists": [playlist]},
        response={"media_player.fixture": {"children": [
            {"media_content_id": track, "title": "Fixture track"},
        ]}},
        playlist_id=playlist, offset=0, limit=8,
    )
    assert music_assistant.await_args.args[2]["media_content_id"] == playlist
    assert [item["uri"] for item in page["items"]] == [track]


def get_media(service, options, *, response=None, **data):
    """Use the registered service handler with a synthetic HA runtime."""
    handlers = {}
    backend = AsyncMock(return_value=response)
    hass = SimpleNamespace(
        services=SimpleNamespace(
            async_call=backend,
            async_register=lambda domain, name, handler, **kwargs: handlers.setdefault(name, handler),
        ),
        http=SimpleNamespace(async_register_static_paths=AsyncMock()),
        config_entries=SimpleNamespace(
            flow=SimpleNamespace(
                async_subscribe_flow=lambda listener: lambda: None,
                async_progress_by_handler=lambda handler: [],
            )
        ),
    )
    entry = SimpleNamespace(
        data={"media_player": "media_player.fixture", "music_assistant_config_entry_id": "fixture"},
        options=options,
    )

    async def invoke():
        await passion_wave.async_setup(hass, {})
        return await handlers[service](SimpleNamespace(data={"config_entry_id": "fixture", **data}))

    with patch.object(passion_wave, "_get_loaded_entry", return_value=entry):
        page = asyncio.run(invoke())
    return page, backend
