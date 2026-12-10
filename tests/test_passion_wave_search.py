"""4.1 beta.7: Spotify search of the web interface through Music Assistant.

The web interface searched Spotify itself and needed an own Spotify app
(client ID). In Music Assistant mode Home Assistant searches with Music
Assistant's Spotify login instead (search.py, "s:" request).
"""

import asyncio
import json
from types import SimpleNamespace

from custom_components.passion_wave import carousel, catalog, search

SUNSET = "spotify--P6bF5buK://playlist/37i9dQZF1EIhbb05MSdzdC"
ALBUM = "spotify://album/4aawyAB9vmqN3uQ7FjRGTy"
SEARCH = {
    "playlists": [
        {"media_type": "playlist", "uri": "library://playlist/151", "name": "Kontor Sunset Chill 2026",
         "image": "https://image-cdn-ak.spotifycdn.com/image/a"},
        {"media_type": "playlist", "uri": SUNSET, "name": "Sunset Mix", "image": "https://seed/img",
         "owner": "Spotify"},
        {"media_type": "playlist", "uri": "library://playlist/9", "name": "Nur lokal", "image": ""},
        {"media_type": "playlist", "uri": SUNSET, "name": "Sunset Mix (twice)", "image": ""},
    ],
    "albums": [
        {"media_type": "album", "uri": ALBUM, "name": "Global Warming", "image": "",
         "artists": [{"name": "Pitbull"}]},
        {"media_type": "album", "uri": "library://album/3", "name": "Lokales Album", "image": ""},
    ],
}
LIBRARY_ITEMS = {
    # Kontor is a Spotify playlist in the MA library; "Nur lokal" only exists in MA.
    "library://playlist/151": SimpleNamespace(
        name="Kontor Sunset Chill 2026", media_type="playlist",
        provider_mappings=[SimpleNamespace(provider_domain="spotify", item_id="5MlpM2zWEsKkzR3NMmjojt")]),
    "library://playlist/9": SimpleNamespace(name="Nur lokal", media_type="playlist", provider_mappings=[]),
    "library://album/3": SimpleNamespace(name="Lokales Album", media_type="album", provider_mappings=[]),
}


def make(response=SEARCH, results_action=True):
    async def get_item_by_uri(uri):
        return LIBRARY_ITEMS.get(uri)

    mass = SimpleNamespace(music=SimpleNamespace(get_item_by_uri=get_item_by_uri),
                           get_media_item_image_url=lambda item: "")
    calls = []

    class Services:
        def has_service(self, domain, service):
            return results_action and (domain, service) == ("esphome", "passionwave_knob_pw_search_results")

        async def async_call(self, domain, service, data, blocking=False, return_response=False):
            calls.append((domain, service, data))
            if (domain, service) == ("music_assistant", "search"):
                return response
            if (domain, service) == ("music_assistant", "get_library"):
                return {"items": response["playlists"]}
            return None

    entries = {
        "s3": SimpleNamespace(data={"device_name": "passionwave-knob"}),
        "ma": SimpleNamespace(runtime_data=SimpleNamespace(mass=mass)),
    }
    hass = SimpleNamespace(services=Services(),
                           config_entries=SimpleNamespace(async_get_entry=lambda eid: entries.get(eid)))
    entry = SimpleNamespace(entry_id="e1", options={}, data={
        "s3_config_entry_id": "s3", "music_assistant_config_entry_id": "ma"})
    return hass, entry, calls


def answer(calls):
    [payload] = [data["payload"] for domain, service, data in calls
                 if (domain, service) == ("esphome", "passionwave_knob_pw_search_results")]
    return json.loads(payload)


def test_parse_search_request():
    assert carousel.parse_request("s:3:Sunset Chill") == ("s", 3, 0, 0, "Sunset Chill")
    assert carousel.parse_request("s:4:") == ("s", 4, 0, 0, "")  # the library playlists
    assert carousel.parse_request("s:5:a:b") == ("s", 5, 0, 0, "a:b")
    assert carousel.parse_request("s:x:a") is None


def test_spotify_ids_of_music_assistant_uris():
    assert search.spotify_id(SUNSET) == "spotify:playlist:37i9dQZF1EIhbb05MSdzdC"
    assert search.spotify_id(ALBUM) == "spotify:album:4aawyAB9vmqN3uQ7FjRGTy"
    assert search.spotify_id("tunein--GtTp4K9j://radio/s299525") == ""
    assert search.spotify_id("spotify://playlist/short") == ""


def test_search_answers_valid_catalog_entries():
    hass, entry, calls = make()
    asyncio.run(carousel.async_handle_request(hass, entry, "s:1:Sunset"))
    assert calls[0] == ("music_assistant", "search", {
        "config_entry_id": "ma", "name": "Sunset", "media_type": ["playlist", "album", "podcast"], "limit": 10})
    result = answer(calls)
    assert result["state"] == "done" and result["q"] == "Sunset"
    ids = [item["id"] for item in result["items"]]
    # Library entries resolve to Spotify; MA-only playlists stay ("ma:"),
    # duplicates and MA-only albums (they would play as a playlist) go.
    assert ids == ["spotify:playlist:5MlpM2zWEsKkzR3NMmjojt", "spotify:playlist:37i9dQZF1EIhbb05MSdzdC",
                   "ma:library://playlist/9", "spotify:album:4aawyAB9vmqN3uQ7FjRGTy"]
    for item in result["items"]:
        stored = {key: item[key] for key in ("id", "kind", "title", "cover", "routes") if key in item}
        assert catalog.validate(stored) == "", item
    assert result["items"][1]["info"] == "Playlist · Spotify"
    assert result["items"][2]["info"].endswith("nur Music Assistant")
    assert result["items"][3]["info"] == "Album · Pitbull"


def test_empty_query_lists_the_library_playlists():
    hass, entry, calls = make()
    asyncio.run(carousel.async_handle_request(hass, entry, "s:2:"))
    assert calls[0][:2] == ("music_assistant", "get_library")
    assert calls[0][2]["media_type"] == "playlist"
    assert answer(calls)["items"][0]["id"] == "spotify:playlist:5MlpM2zWEsKkzR3NMmjojt"


def test_untitled_library_playlist_gets_a_readable_title():
    # Regression beta.7: a nameless MA playlist showed "library://playlist/118" as its title.
    LIBRARY_ITEMS["library://playlist/118"] = SimpleNamespace(name="", media_type="playlist", provider_mappings=[])
    try:
        nameless = {"playlists": [{"media_type": "playlist", "uri": "library://playlist/118", "name": "",
                                   "image": ""},
                                  {"media_type": "playlist", "uri": SUNSET, "name": "", "image": ""}]}
        hass, entry, calls = make(nameless)
        asyncio.run(carousel.async_handle_request(hass, entry, "s:6:"))
        titles = [item["title"] for item in answer(calls)["items"]]
        assert titles == ["Playlist ohne Namen", "Playlist ohne Namen"]
    finally:
        del LIBRARY_ITEMS["library://playlist/118"]


def test_long_titles_fit_the_knob():
    long = {"playlists": [{"media_type": "playlist", "uri": SUNSET, "name": "IBIZA Summer Mix 2026 🌴 " * 6,
                           "image": ""}], "albums": []}
    hass, entry, calls = make(long)
    asyncio.run(carousel.async_handle_request(hass, entry, "s:3:ibiza"))
    [item] = answer(calls)["items"]
    assert len(item["title"].encode()) <= catalog.MAX_TITLE


def test_no_music_assistant_answers_an_error():
    hass, entry, calls = make()
    entry.data["music_assistant_config_entry_id"] = "missing"
    asyncio.run(carousel.async_handle_request(hass, entry, "s:4:x"))
    result = answer(calls)
    assert result["state"] == "error" and result["items"] == []


def test_old_firmware_gets_no_search():
    hass, entry, calls = make(results_action=False)
    asyncio.run(carousel.async_handle_request(hass, entry, "s:5:x"))
    assert calls == []


PODCASTS = {
    "playlists": [{"media_type": "playlist", "uri": "library://playlist/114", "name": "Handelsblatt Disrupt",
                   "image": ""}],
    "albums": [],
    "podcasts": [
        {"media_type": "podcast", "uri": "library://podcast/22", "image": "https://i.scdn.co/image/ab67",
         "name": "Handelsblatt Morning Briefing - News aus Wirtschaft, Politik und Finanzen",
         "publisher": "Handelsblatt"},
        {"media_type": "podcast", "uri": "spotify--P6bF5buK://podcast/4dX2pDDj0ldeVQUdWdkJAu",
         "name": "Nur bei Spotify", "image": ""},
    ],
}


def test_podcasts_become_music_assistant_podcast_entries():
    # Regression beta.7: "Handelsblatt Morning Briefing" was not found; the search had no podcasts.
    hass, entry, calls = make(PODCASTS)
    asyncio.run(carousel.async_handle_request(hass, entry, "s:7::Handelsblatt"))
    items = answer(calls)["items"]
    podcasts = [item for item in items if item["kind"] == "podcast"]
    assert [item["id"] for item in podcasts] == [
        "ma:library://podcast/22", "ma:spotify://podcast/4dX2pDDj0ldeVQUdWdkJAu"]
    assert podcasts[0]["info"] == "Podcast · Handelsblatt · nur Music Assistant"
    for item in podcasts:
        stored = {key: item[key] for key in ("id", "kind", "title", "cover", "routes")}
        assert catalog.validate(stored) == "", item
        assert carousel.catalog_target(stored) == (item["id"][3:], "podcast")


def test_filter_letters_choose_the_types():
    assert search.parse_types("c:Handelsblatt") == (["podcast"], "Handelsblatt")
    assert search.parse_types("pa:x:y") == (["playlist", "album"], "x:y")
    assert search.parse_types(":Sunset") == (["playlist", "album", "podcast"], "Sunset")
    assert search.parse_types("Sunset") == (["playlist", "album", "podcast"], "Sunset")  # alpha firmware
    assert search.parse_types("Radio: Bayern 3") == (["playlist", "album", "podcast"], "Radio: Bayern 3")
    hass, entry, calls = make(PODCASTS)
    asyncio.run(carousel.async_handle_request(hass, entry, "s:8:c:Handelsblatt"))
    assert calls[0][2]["media_type"] == ["podcast"]
    assert {item["kind"] for item in answer(calls)["items"]} == {"podcast"}


def test_empty_query_with_a_filter_lists_that_library():
    hass, entry, calls = make()
    asyncio.run(carousel.async_handle_request(hass, entry, "s:9:c:"))
    assert calls[0][:2] == ("music_assistant", "get_library")
    assert calls[0][2]["media_type"] == "podcast"
