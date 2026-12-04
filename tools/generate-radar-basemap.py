#!/usr/bin/env python3
"""Convert Natural Earth 5.1.2 GeoJSON into the offline radar basemap."""

import argparse
import gzip
import json
from pathlib import Path


def features(source: Path, name: str) -> list:
    return json.loads((source / f"{name}.geojson").read_text(encoding="utf-8"))["features"]


def outlines(geometry: dict) -> list:
    kind = geometry["type"]
    points = geometry["coordinates"]
    if kind == "LineString":
        return [points]
    if kind in {"MultiLineString", "Polygon"}:
        return points
    if kind == "MultiPolygon":
        return [ring for polygon in points for ring in polygon]
    raise ValueError(f"Unsupported basemap geometry {kind}")


def compact_line(points: list) -> list:
    coordinates = [[round(lon, 4), round(lat, 4)] for lon, lat in points]
    longitude, latitude = zip(*coordinates)
    return [[min(longitude), min(latitude), max(longitude), max(latitude)], coordinates]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="directory containing the Natural Earth GeoJSON files")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    layers = {
        "coasts": "ne_50m_coastline",
        "borders": "ne_50m_admin_0_boundary_lines_land",
        "lakes": "ne_50m_lakes",
    }
    basemap = {}
    for layer, dataset in layers.items():
        basemap[layer] = [
            compact_line(points)
            for feature in features(args.source, dataset)
            for points in outlines(feature["geometry"])
        ]
    places = []
    for feature in features(args.source, "ne_10m_populated_places_simple"):
        properties = feature["properties"]
        if properties["pop_max"] >= 18000 and properties["name"]:
            lon, lat = feature["geometry"]["coordinates"]
            places.append((properties["pop_max"], round(lon, 4), round(lat, 4), properties["name"]))
    places.sort(reverse=True)
    basemap["places"] = [(lon, lat, name) for _, lon, lat, name in places]
    payload = json.dumps(basemap, ensure_ascii=False, separators=(",", ":")).encode()
    args.output.write_bytes(gzip.compress(payload, mtime=0))


if __name__ == "__main__":
    main()
