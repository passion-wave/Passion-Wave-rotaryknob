"""4.1 catalog: shared fixtures (Python and C++), JSON and HA migration (A3)."""

import asyncio
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from custom_components.passion_wave import catalog
from custom_components.passion_wave.catalog import Resolved

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/catalog"
SPOTIFY = "spotify:playlist:37i9dQZF1DXaIrEwuQ3hyy"


def _rows(name):
    for line in (FIXTURES / name).read_text().splitlines():
        if line and not line.startswith("#"):
            yield line.split("\t")


def _expand(value):
    if value.startswith("radio:url:@"):
        return catalog.radio_url_id(value[11:])
    if value.startswith("@"):
        return catalog.radio_url_id(value[1:])
    return value


@pytest.mark.parametrize("row", list(_rows("ids.tsv")), ids=lambda r: r[0][:40] or "empty")
def test_id_fixtures(row):
    raw, want, kind, routes = (row + [""] * 4)[:4]
    got = catalog.normalize_id(raw)
    assert got == _expand(want)
    assert catalog.kind_for(got) == kind
    assert (str(catalog.default_routes(got)) if got else "0") == routes


@pytest.mark.parametrize("row", list(_rows("items.tsv")), ids=lambda r: f"{r[0][:24]}-{r[6] or 'ok'}")
def test_item_fixtures(row):
    content_id, kind, title, cover, stream, routes, error = (row + [""] * 7)[:7]
    item = {"id": _expand(content_id), "kind": kind, "title": title,
            "cover": cover, "stream": stream, "routes": int(routes)}
    assert catalog.validate(item) == error


@pytest.mark.skipif(shutil.which("c++") is None, reason="no host C++ compiler")
def test_firmware_rules_match_fixtures(tmp_path):
    binary = tmp_path / "catalog_core_test"
    subprocess.run(["c++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-o", str(binary),
                    str(ROOT / "tests/catalog_core_test.cpp")], check=True)
    result = subprocess.run([str(binary), str(FIXTURES)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == "OK"


def test_dumps_matches_the_firmware_fixture():
    items = []
    for row in _rows("items.tsv"):
        content_id, kind, title, cover, stream, routes, error = (row + [""] * 7)[:7]
        item = {"id": _expand(content_id), "kind": kind, "title": title,
                "cover": cover, "stream": stream, "routes": int(routes)}
        if not error:
            assert catalog.validate(item) == ""
            items.append(item)
    assert catalog.dumps(items) == (FIXTURES / "valid.json").read_text().strip()
    assert catalog.dumps(catalog.loads(catalog.dumps(items))) == catalog.dumps(items)


def test_json_round_trip_drops_invalid_and_duplicates():
    text = catalog.dumps([
        {"id": SPOTIFY, "kind": "playlist", "title": "A", "routes": 3},
        {"id": "ma:library://playlist/7", "kind": "playlist", "title": "B", "routes": 2},
    ])
    assert '"routes"' not in text  # defaults are omitted
    items = catalog.loads(text.replace('"items":[', '"items":[{"id":"bad"},') [:-2]
                          + ',{"id":"%s","kind":"playlist","title":"dup"}]}' % SPOTIFY)
    assert [i["id"] for i in items] == [SPOTIFY, "ma:library://playlist/7"]
    assert items[1]["routes"] == catalog.ROUTE_MA
    assert catalog.loads("not json") == []


def _migrate(options, known, library=None):
    async def resolve(uri):
        if uri == "boom":
            raise RuntimeError("MA down")
        return known.get(uri)

    async def list_library(category):
        return (library or {}).get(category, [])

    return asyncio.run(catalog.migrate_options(options, resolve, list_library))


def test_migration_resolves_spotify_and_keeps_local_playlists_for_ma():
    known = {
        "library://playlist/1": Resolved("library://playlist/1", "playlist", "Die drei ???",
                                         "https://i.scdn.co/image/x", spotify=SPOTIFY),
        "library://playlist/2": Resolved("library://playlist/2", "playlist", "Lokal"),
    }
    result = _migrate({"visible_playlists": ["__all__", "library://playlist/1",
                                             "library://playlist/2", "library://playlist/9", "boom"]}, known)
    assert [(i["id"], i["routes"]) for i in result.items] == [
        (SPOTIFY, catalog.ROUTE_ALL), ("ma:library://playlist/2", catalog.ROUTE_MA)]
    assert result.items[0]["cover"] == "https://i.scdn.co/image/x"
    assert result.skipped == [("library://playlist/9", "unresolved"), ("boom", "unresolved")]
    assert result.summary["music_assistant_only"] == 1


def test_legacy_wildcard_migrates_nothing():
    result = _migrate({"visible_radios": ["__all__"], "visible_podcasts": "__all__"}, {})
    assert result.items == [] and result.skipped == []


def test_allow_all_except_becomes_a_fixed_list():
    stream = "https://example.org/live.mp3"
    uuid = "9617a958-0601-11e8-ae97-52543be04c81"
    known = {
        "library://radio/1": Resolved("library://radio/1", "radio", "Teddy", radio_uuid=uuid, stream=stream),
        "library://radio/2": Resolved("library://radio/2", "radio", "Manuell", stream=stream + "?x"),
    }
    result = _migrate(
        {"radio_approval_mode": "allow_all_except", "excluded_radios": ["library://radio/3"]},
        known, {"radio": ["library://radio/1", "library://radio/2", "library://radio/3"]})
    assert [i["id"] for i in result.items] == [f"radio:rb:{uuid}", catalog.radio_url_id(stream + "?x")]
    assert all(i["kind"] == "radio" and i["stream"] for i in result.items)


def test_limit_duplicates_and_idempotence():
    known = {f"library://playlist/{n}": Resolved(f"library://playlist/{n}", "playlist", f"P{n}")
             for n in range(catalog.MAX_ITEMS + 2)}
    known["library://playlist/0"] = Resolved("library://playlist/0", "playlist", "S", spotify=SPOTIFY)
    known["library://playlist/1"] = Resolved("library://playlist/1", "playlist", "S2", spotify=SPOTIFY)
    options = {"visible_playlists": list(known)}
    first = _migrate(options, known)
    assert len(first.items) == catalog.MAX_ITEMS
    assert ("library://playlist/1", "duplicate") in first.skipped
    assert sum(reason == "limit" for _, reason in first.skipped) == 1
    assert catalog.dumps(_migrate(options, known).items) == catalog.dumps(first.items)


def test_resolve_with_mass_reads_provider_mappings():
    item = SimpleNamespace(
        name="Kids", media_type=SimpleNamespace(value="playlist"),
        provider_mappings=[SimpleNamespace(provider_domain="spotify", item_id="37i9dQZF1DXaIrEwuQ3hyy")])

    async def get_item_by_uri(uri):
        return item

    mass = SimpleNamespace(music=SimpleNamespace(get_item_by_uri=get_item_by_uri),
                           get_media_item_image_url=lambda _item: "https://i.scdn.co/image/k")
    found = asyncio.run(catalog.resolve_with_mass(mass, "library://playlist/5"))
    assert found.spotify == SPOTIFY and found.image.endswith("/k") and found.name == "Kids"
