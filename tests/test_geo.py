import pytest

from src.geo import geojson_lv95_to_wgs84, lv95_to_wgs84


def test_swisstopo_worked_example():
    # Example from swisstopo's documentation of the approximate formulas:
    # E 2'700'000, N 1'100'000  ->  8°43'49.79" E, 46°02'38.87" N
    lon, lat = lv95_to_wgs84(2_700_000, 1_100_000)
    assert lon == pytest.approx(8 + 43 / 60 + 49.79 / 3600, abs=1e-4)
    assert lat == pytest.approx(46 + 2 / 60 + 38.87 / 3600, abs=1e-4)


def test_lausanne_lands_in_lausanne():
    lon, lat = lv95_to_wgs84(2_538_200, 1_152_600)
    assert 6.60 < lon < 6.70
    assert 46.50 < lat < 46.55

def test_geojson_polygon_and_multipolygon_are_converted():
    lausanne = [2_538_200, 1_152_600]
    carte = {"features": [
        {"geometry": {"type": "Polygon", "coordinates": [[lausanne, lausanne]]}},
        {"geometry": {"type": "MultiPolygon", "coordinates": [[[lausanne]]]}},
    ]}
    result = geojson_lv95_to_wgs84(carte)

    lon, lat = result["features"][0]["geometry"]["coordinates"][0][0]
    assert lon == pytest.approx(6.633, abs=1e-3)
    assert lat == pytest.approx(46.522, abs=1e-3)

    lon, lat = result["features"][1]["geometry"]["coordinates"][0][0][0]
    assert lon == pytest.approx(6.633, abs=1e-3)
    assert lat == pytest.approx(46.522, abs=1e-3)


def test_geojson_unknown_geometry_is_refused():
    carte = {"features": [
        {"geometry": {"type": "Point", "coordinates": [2_538_200, 1_152_600]}},
    ]}
    with pytest.raises(ValueError):
        geojson_lv95_to_wgs84(carte)    