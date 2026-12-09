import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from profil_vers_seiscomp import km_to_rectangle, parse_inventory, read_station_list


def test_read_station_list_formats(tmp_path):
    f = tmp_path / "stations.txt"
    f.write_text("# commentaire\nOGCB\nFR.CIEL\nFR SURF   Surf station\n\nRA OGAG 00 HN\n")
    assert read_station_list(f) == {"OGCB", "CIEL", "SURF", "OGAG"}


def test_km_to_rectangle():
    region = (44.0, 6.0, 45.0, 7.0)
    assert km_to_rectangle(44.5, 6.5, region) == 0
    assert abs(km_to_rectangle(46.0, 6.5, region) - 111.2) < 1e-6
    d = km_to_rectangle(44.5, 8.0, region)
    assert 75 < d < 82  # 1° de longitude à 44,5° N


def test_parse_inventory_keeps_first_network():
    text = ("#Network|Station|Latitude|Longitude|Elevation|SiteName|StartTime|EndTime\n"
            "FR|OGCB|44.5|6.1|1200|x|2010-01-01|\n"
            "RA|OGCB|44.6|6.2|1000|y|2010-01-01|\n"
            "FR|SURF|45.0|6.5|800|z|2010-01-01|\n")
    inv = parse_inventory(text)
    assert inv["OGCB"] == (44.5, 6.1, 1.2)
    assert set(inv) == {"OGCB", "SURF"}
    assert parse_inventory("") == {}
