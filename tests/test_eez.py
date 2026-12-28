"""Exclusive economic zones, with a stand-in for the Marine Regions server."""

import gzip
import io
import json
import urllib.error
import urllib.parse

import cartopy
import pytest
import shapely.geometry as sgeom
from cartopy.io import DownloadWarning
from cartopy.mpl.geoaxes import GeoAxes
from matplotlib.colors import to_rgba

import projmap
from projmap import eez

pytestmark = pytest.mark.filterwarnings("ignore::cartopy.io.DownloadWarning")


def _line(kind, lat):
    # Two identical parts, as in some lines of the real data
    part = [[-70, lat], [-65, lat + 1e-5], [-60, lat]]
    geometry = {"type": "MultiLineString", "coordinates": [part, part]}
    return {"type": "Feature", "properties": {"line_type": kind}, "geometry": geometry}


def _zone(mrgid, kind, first, iso, second=None):
    keys = ("territory", "iso_ter")
    properties = dict.fromkeys(f"{key}{n}" for key in keys for n in "123")
    properties |= {"mrgid": mrgid, "geoname": f"{first} zone", "pol_type": kind}
    properties |= {"territory1": first, "iso_ter1": iso, "territory2": second}
    box = sgeom.mapping(sgeom.box(-70 + mrgid, 20, -69 + mrgid, 30))
    return {"type": "Feature", "properties": properties, "geometry": box}


LINES = [
    _line("Treaty", 20),
    _line("200 NM", 25),
    _line("Unsettled (maritime)", 30),
    _line("Unsettled median line (land)", 32),
    _line("Joint regime", 35),
]
ZONES = [
    _zone(1, "200NM", "Ghana", "GHA"),
    _zone(2, "200NM", "Togo", "TGO"),
    _zone(3, "Overlapping claim", "Ghana", "GHA", "Togo"),
    _zone(4, "200NM", "Hawaii", None),
]


class Server:
    """Answer like the WFS does; `requests` holds the queries received."""

    def __init__(self):
        self.requests = []
        self.reply = None

    def __call__(self, request, timeout):
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(request.full_url)[3]))
        self.requests.append(query)
        if isinstance(self.reply, Exception):
            raise self.reply
        if self.reply is not None:
            return io.BytesIO(self.reply)
        if query["typeNames"].endswith("eez_boundaries"):
            features = LINES
        elif "cql_filter" in query:
            mrgid = int(query["cql_filter"].removeprefix("mrgid="))
            features = [z for z in ZONES if z["properties"]["mrgid"] == mrgid]
        else:
            features = [{**zone, "geometry": None} for zone in ZONES]
        return io.BytesIO(gzip.compress(json.dumps({"features": features}).encode()))


@pytest.fixture(autouse=True)
def server(monkeypatch, tmp_path):
    server = Server()
    monkeypatch.setattr("urllib.request.urlopen", server)
    monkeypatch.setitem(cartopy.config, "data_dir", tmp_path)
    _forget()
    yield server
    _forget()


def _forget():
    """Empty the caches in memory, as in a new process."""
    eez.boundaries.cache_clear()
    eez._zone_geometry.cache_clear()


@pytest.fixture
def drawn(monkeypatch):
    """Record add_geometries calls as (geometries, keywords)."""
    calls = []
    monkeypatch.setattr(
        GeoAxes, "add_geometries", lambda self, g, crs, **kw: calls.append((g, kw))
    )
    return calls


# --- data ------------------------------------------------------------------


def test_boundaries():
    settled, unsettled = eez.boundaries()
    assert [round(line.bounds[1]) for line in settled] == [20, 25]
    assert [round(line.bounds[1]) for line in unsettled] == [30, 32, 35]


def test_lines_are_simplified_and_repeats_removed():
    line = eez.boundaries()[0][0]
    assert list(line.coords) in ([(-70, 20), (-60, 20)], [(-60, 20), (-70, 20)])


def test_only_baselines_are_left_out(server):
    """Lines called '(land)' are at sea, around islands that are disputed."""
    eez.boundaries()
    assert server.requests[0]["cql_filter"] == "line_type NOT LIKE '%baseline%'"


def test_data_are_downloaded_once(server, tmp_path):
    with pytest.warns(DownloadWarning):
        eez.boundaries()
    _forget()
    eez.boundaries()
    assert len(server.requests) == 1
    files = [path.name for path in (tmp_path / "marine_regions").iterdir()]
    assert files == ["eez_boundaries.geojson"]


@pytest.mark.parametrize(
    "reply",
    [
        urllib.error.URLError("no network"),
        TimeoutError("too slow"),
        b"<ows:ExceptionReport/>",
        b"\x1f\x8b damaged",
        b"{}",
    ],
)
def test_failed_download_can_be_repeated(server, reply):
    server.reply = reply
    with pytest.raises(ConnectionError, match="Could not download EEZ data"):
        eez.boundaries()
    assert not eez.cache_dir().exists()
    server.reply = None
    assert len(eez.boundaries()[0]) == 2


@pytest.mark.parametrize("name", ["Ghana", "ghana", "GHA", ["Ghana"]])
def test_zones(name):
    settled, unsettled = eez.zones(name)
    assert [zone.bounds[0] for zone in settled] == [-69]
    assert [zone.bounds[0] for zone in unsettled] == [-67]


def test_shared_zones_are_returned_once(server):
    settled, unsettled = eez.zones(["Ghana", "Togo"])
    assert (len(settled), len(unsettled)) == (2, 1)
    assert len(server.requests) == 4  # the index and three zones


def test_countries():
    assert eez.countries() == ["Ghana", "Hawaii", "Togo"]


def test_unknown_country():
    with pytest.raises(ValueError, match=r"No EEZ for 'Gana'.  Did you mean Ghana\?"):
        eez.zones("Gana")
    with pytest.raises(ValueError, match=r"No EEZ for 'xyz'.  projmap.eez.countries"):
        eez.zones("xyz")


# --- drawing ---------------------------------------------------------------


def test_add_eez_draws_unsettled_lines_dashed(drawn):
    projmap.Map("nwa").add_eez()
    (settled, solid), (unsettled, dashed) = drawn
    assert (len(settled), solid["linestyle"]) == (2, "-")
    assert (len(unsettled), dashed["linestyle"]) == (3, "--")
    assert solid["facecolor"] == "none"
    assert (solid["edgecolor"], solid["linewidth"]) == ("tab:blue", 0.5)


@pytest.mark.parametrize("key", ["c", "color", "edgecolor"])
def test_add_eez_options(drawn, key):
    projmap.Map("nwa").add_eez(linewidth=2, linestyle=":", **{key: "red"})
    assert {kw["edgecolor"] for _, kw in drawn} == {"red"}
    assert {kw["linewidth"] for _, kw in drawn} == {2}
    assert {kw["linestyle"] for _, kw in drawn} == {":"}


def test_add_eez_uses_the_style(drawn):
    projmap.Map("nwa", style={"eezcolor": "green", "eezwidth": 3}).add_eez()
    assert (drawn[0][1]["edgecolor"], drawn[0][1]["linewidth"]) == ("green", 3)


@pytest.mark.parametrize(
    "options, face",
    [
        ({}, to_rgba("tab:blue", 0.2)),
        ({"color": "red", "alpha": 0.5}, to_rgba("red", 0.5)),
        ({"color": "red", "facecolor": "blue"}, to_rgba("blue", 0.2)),
        ({"facecolor": "none"}, (0, 0, 0, 0)),
    ],
)
def test_add_eez_fills_countries(drawn, options, face):
    projmap.Map("nwa").add_eez("Togo", **options)
    assert [len(shapes) for shapes, _ in drawn] == [1, 1]
    assert drawn[0][1]["facecolor"] == face
    assert "alpha" not in drawn[0][1]


def test_add_eez_facecolor_needs_countries(drawn):
    with pytest.raises(ValueError, match="countries"):
        projmap.Map("nwa").add_eez(facecolor="red")


def test_nice_eez(drawn, monkeypatch):
    monkeypatch.setattr(GeoAxes, "add_feature", lambda *args, **kw: None)
    projmap.Map("nwa").nice()
    assert drawn == []
    projmap.Map("nwa").nice(eez={"countries": "Hawaii"})
    assert len(drawn) == 1
    projmap.Map("nwa").nice(eez=True)
    assert len(drawn) == 3


def test_eez_is_rendered():
    mp = projmap.Map("nwa")
    mp.subplots(1, 2)
    mp.add_eez(color="red", linewidth=3, ax=1)
    mp.fig.canvas.draw()
    rgb = memoryview(mp.fig.canvas.buffer_rgba())
    width = rgb.shape[1]
    red = [
        x
        for y in range(0, rgb.shape[0], 2)
        for x in range(0, width, 5)
        if rgb[y, x, 0] > 200 and rgb[y, x, 1] < 60
    ]
    assert len(red) > 20
    assert min(red) > width / 2
