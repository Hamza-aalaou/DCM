"""Swiss LV95 coordinates (metres) to WGS84 longitude/latitude (degrees).

Approximate formulas published by swisstopo, accurate to about 1 metre.
"""


def lv95_to_wgs84(east: float, north: float) -> tuple[float, float]:
    y = (east - 2_600_000) / 1_000_000
    x = (north - 1_200_000) / 1_000_000

    lon = (2.6779094
           + 4.728982 * y
           + 0.791484 * y * x
           + 0.1306 * y * x**2
           - 0.0436 * y**3)

    lat = (16.9023892
           + 3.238272 * x
           - 0.270978 * y**2
           - 0.002528 * x**2
           - 0.0447 * y**2 * x
           - 0.0140 * x**3)

    return lon * 100 / 36, lat * 100 / 36

def _convert_ring(ring: list) -> list:
    return [list(lv95_to_wgs84(east, north)) for east, north, *_ in ring]


def geojson_lv95_to_wgs84(geojson: dict) -> dict:
    for feature in geojson["features"]:
        geometry = feature["geometry"]
        if geometry["type"] == "Polygon":
            geometry["coordinates"] = [_convert_ring(r) for r in geometry["coordinates"]]
        elif geometry["type"] == "MultiPolygon":
            geometry["coordinates"] = [[_convert_ring(r) for r in polygon]
                                       for polygon in geometry["coordinates"]]
        else:
            raise ValueError(f"Unexpected geometry type: {geometry['type']}")
    return geojson