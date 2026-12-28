"""Construction, projections, extent, style and base-map features."""

from importlib.metadata import version

import cartopy.crs as ccrs
import matplotlib.pyplot as plt
import numpy as np
import pytest
from cartopy.mpl.geoaxes import GeoAxes

import projmap


def test_version():
    assert projmap.__version__ == version("projmap")


def test_map_is_alias():
    assert projmap.Map is projmap.Projmap


# --- constructor ---------------------------------------------------------


def test_region_settings_are_loaded():
    mp = projmap.Map("nwa")
    assert (mp.lon1, mp.lon2, mp.lat1, mp.lat2) == (-95, -50, 10, 50)
    assert (mp.lon0, mp.lat0, mp.projection) == (-68, 44, "lcc")


def test_keywords_override_region():
    mp = projmap.Map("nwa", lat1=20, projection="merc", custom="x")
    assert (mp.lat1, mp.lat2) == (20, 50)
    assert mp.projection == "merc"
    assert mp.custom == "x"


@pytest.mark.parametrize("lonkey", ["lon", "lonvec", "lonmat", "llon", "lons"])
def test_lon_aliases(lonkey):
    assert projmap.Map("nwa", **{lonkey: [1, 2]}).lonarr == [1, 2]


@pytest.mark.parametrize("latkey", ["lat", "latvec", "latmat", "llat", "lats"])
def test_lat_aliases(latkey):
    assert projmap.Map("nwa", **{latkey: [1, 2]}).latarr == [1, 2]


def test_lon0_none_is_centred():
    assert projmap.Map("nwa", lon0=None).lon0 == pytest.approx(-72.5)


@pytest.mark.parametrize("clf, naxes", [(True, 0), (False, 1)])
def test_clf(clf, naxes):
    fig = plt.figure()
    fig.add_subplot()
    projmap.Map("nwa", clf=clf)
    assert len(fig.axes) == naxes


def test_fig_kw_is_used():
    mp = projmap.Map("nwa", fig_kw={"figsize": (3, 2)})
    mp.new_map()
    assert tuple(mp.fig.get_size_inches()) == (3, 2)


# --- projections ---------------------------------------------------------


@pytest.mark.parametrize(
    "region, cls",
    [
        ("default", ccrs.Robinson),
        ("nwa", ccrs.LambertConformal),
        ("mixedCase", ccrs.Mercator),
        ("eckert", ccrs.EckertIV),
        ("arctic", ccrs.NorthPolarStereo),
        ("antarctic", ccrs.SouthPolarStereo),
    ],
)
def test_projection_class(region, cls):
    mp = projmap.Map(region)
    assert type(mp.proj) is cls
    mp.new_map()
    assert type(mp.ax.projection) is cls


def test_lcc_centre():
    params = projmap.Map("nwa").proj.proj4_params
    assert (params["lon_0"], params["lat_0"]) == (-68, 44)


def test_robinson_uses_region_lon0():
    assert projmap.Map("dark").proj.proj4_params["lon_0"] == 100


def test_robinson_uses_lon0_keyword():
    assert projmap.Map("default", lon0=150).proj.proj4_params["lon_0"] == 150


def test_mercator_uses_lon0():
    assert projmap.Map("dateline").proj.proj4_params["lon_0"] == 160


def test_dateline_region_is_not_global():
    mp = projmap.Map("dateline")
    mp.new_map()
    x0, x1, _, _ = mp.ax.get_extent()
    world = np.ptp(mp.ax.projection.x_limits)
    assert (x1 - x0) / world == pytest.approx(81 / 360, abs=0.02)


# --- extent and boundary -------------------------------------------------


def test_set_extent_updates_attributes_and_axes():
    mp = projmap.Map("mixedCase")
    mp.set_extent(lon1=5, lat2=15)
    assert (mp.lon1, mp.lon2, mp.lat1, mp.lat2) == (5, 20, 0, 15)
    assert mp.ax.get_extent(ccrs.PlateCarree()) == pytest.approx((5, 20, 0, 15))


def test_circle_boundary():
    mp = projmap.Map("arctic")
    mp.set_circle_boundary()
    verts = mp.ax.patch.get_path().vertices
    centre = (verts.max(axis=0) + verts.min(axis=0)) / 2
    radii = np.hypot(*(verts - centre).T)
    assert radii == pytest.approx(radii.mean(), rel=0.01)


# --- figure handling -----------------------------------------------------


def test_axis_is_reused():
    mp = projmap.Map("nwa")
    mp.plot([-70, -60], [30, 40])
    ax = mp.ax
    mp.plot([-70, -60], [35, 45])
    assert mp.ax is ax
    assert len(ax.lines) == 2


def test_closed_figure_gives_new_map():
    mp = projmap.Map("nwa")
    mp.plot([-70, -60], [30, 40])
    old = mp.ax
    plt.close("all")
    mp.plot([-70, -60], [30, 40])
    assert mp.ax is not old
    assert len(mp.ax.lines) == 1


def test_map_survives_other_current_figure():
    mp = projmap.Map("nwa")
    mp.plot([-70, -60], [30, 40])
    fig = mp.fig
    plt.figure()
    mp.plot([-70, -60], [35, 45])
    assert mp.fig is fig
    assert len(mp.ax.lines) == 2


# --- style ---------------------------------------------------------------


def test_region_style():
    assert projmap.Map("dark").style["landface"] == "#262626"


def test_set_style():
    mp = projmap.Map("nwa")
    mp.set_style(landface="red")
    mp.nice()
    assert mp.style["landface"] == "red"


def test_style_does_not_leak_to_new_map():
    projmap.Map("nwa").set_style(landface="red")
    assert projmap.Map("nwa").style["landface"] == "0.6"


def test_partial_region_style_keeps_defaults():
    projmap.Map("dark").nice()


def test_partial_constructor_style_extends_region_style():
    style = {"landface": "red"}
    mp = projmap.Map("dark", style=style)
    assert mp.style["landface"] == "red"
    assert mp.style["oceancolor"] == "#353a3c"
    assert mp.style["landresolution"] == "50m"
    assert style == {"landface": "red"}


def test_style_is_kept_when_another_map_is_created():
    mp = projmap.Map("nwa")
    mp.set_style(landface="red")
    projmap.Map("places", clf=False)
    mp.nice()
    assert mp.style["landface"] == "red"


def test_constructor_style_survives_nice():
    style = {"landface": "red", "landresolution": "50m", "oceancolor": "blue"}
    mp = projmap.Map("nwa", style=style)
    mp.nice()
    assert mp.style["landface"] == "red"


def test_documented_landfill_keyword():
    mp = projmap.Map("nwa")
    mp.set_style(landfill="red")
    assert mp.style["landface"] == "red"


# --- base map ------------------------------------------------------------


@pytest.fixture
def features(monkeypatch):
    """Record add_feature calls as (feature, kwargs)."""
    calls = []
    monkeypatch.setattr(
        "cartopy.mpl.geoaxes.GeoAxes.add_feature",
        lambda self, feature, **kw: calls.append((feature, kw)),
    )
    return calls


def test_nice_default(features):
    mp = projmap.Map("nwa")
    mp.nice()
    assert [f.name for f, _ in features] == ["land", "admin_0_boundary_lines_land"]
    assert mp.ax.get_facecolor() == pytest.approx((0.8, 0.8, 0.8, 1))


def test_nice_options(features):
    mp = projmap.Map("nwa")
    mp.nice(borders=False, rivers=True, states=True, facecolor="red", linewidth=2)
    names = [f.name for f, _ in features]
    assert names[:2] == ["land", "rivers_lake_centerlines"]
    assert len(names) == 3
    assert features[1][1]["linewidth"] == 6
    assert features[2][1] == {"linewidth": 2, "edgecolor": "olivedrab"}
    assert mp.ax.get_facecolor() == (1, 0, 0, 1)


def test_add_land_natural_earth(features):
    projmap.Map("nwa").add_land(facecolor="red", scale="110m")
    land = features[0][0]
    assert land.scale == "110m"
    assert land.kwargs["facecolor"] == "red"
    assert land.kwargs["edgecolor"] == "0.4"


def test_add_land_gshhs_from_style(features):
    mp = projmap.Map("nwa")
    mp.set_style(landresolution="low")
    mp.add_land()
    assert type(features[0][0]).__name__ == "GSHHSFeature"


def test_add_land_gshhs_keywords(features):
    mp = projmap.Map("nwa")
    mp.set_style(landresolution="low")
    mp.add_land(facecolor="red")
    assert features[0][0].kwargs["facecolor"] == "red"


@pytest.mark.parametrize("scale", ["c", "coarse", "crude", "low", "f", "auto"])
def test_add_land_gshhs_scale_keyword(features, scale):
    projmap.Map("nwa").add_land(scale=scale)
    assert type(features[0][0]).__name__ == "GSHHSFeature"


def test_add_locations():
    mp = projmap.Map("places")
    mp.add_locations()
    tema, accra = mp.ax.texts
    assert (tema.get_text(), accra.get_text()) == ("Tema", "Accra")
    assert (tema.get_ha(), tema.get_va()) == ("right", "top")
    assert (accra.get_ha(), accra.get_va()) == ("left", "bottom")
    assert len(mp.ax.collections) == 2


def test_locations_do_not_come_from_another_map():
    mp = projmap.Map("nwa")
    mp.new_map()
    projmap.Map("places", clf=False)
    mp.add_locations()
    assert len(mp.ax.texts) == 0


def test_locations_do_not_carry_over_to_next_map():
    projmap.Map("places")
    assert projmap.Map("nwa").locations == []


@pytest.fixture
def gridlines(monkeypatch):
    """Record the keyword arguments of ax.gridlines calls, then run them."""
    calls = []
    original = GeoAxes.gridlines

    def record(self, *args, **kw):
        calls.append(kw)
        return original(self, *args, **kw)

    monkeypatch.setattr(GeoAxes, "gridlines", record)
    return calls


def test_nice_has_no_grid_by_default(features, gridlines):
    projmap.Map("grid").nice()
    projmap.Map("grid").nice(grid=False)
    assert gridlines == []


@pytest.mark.parametrize("grid", [True, {}])
def test_nice_grid_uses_the_region(features, gridlines, grid):
    projmap.Map("grid").nice(grid=grid)
    (kw,) = gridlines
    assert list(kw["xlocs"]) == [-175, 170]
    assert list(kw["ylocs"]) == [-10, 0]


def test_nice_grid_options(features, gridlines):
    projmap.Map("grid").nice(grid={"paral": [5], "color": "red"})
    (kw,) = gridlines
    assert (list(kw["ylocs"]), kw["color"]) == ([5], "red")


def test_grid_positions(gridlines):
    projmap.Map("mixedCase").add_grid()  # nothing in the settings: automatic
    projmap.Map("grid").add_grid(merid=[])  # none
    projmap.Map("nwa", merid=[-70]).add_grid()
    assert gridlines[0]["xlocs"] is None and gridlines[0]["ylocs"] is None
    assert len(gridlines[1]["xlocs"]) == 0 and len(gridlines[1]["ylocs"]) == 2
    assert list(gridlines[2]["xlocs"]) == [-70]


def test_grid_lines_lie_on_the_meridians():
    mp = projmap.Map("grid")
    lines = mp.add_grid()
    mp.fig.canvas.draw()
    points = np.vstack([s for c in lines.xline_artists for s in c.get_segments()])
    lonlat = ccrs.PlateCarree().transform_points(ccrs.PlateCarree(), *points.T)
    assert set(np.round(lonlat[:, 0])) == {-175, 170}


def test_grid_labels():
    mp = projmap.Map("grid", merid=[170, 180])
    assert mp.add_grid().label_artists == []
    lines = mp.add_grid(labels=True)
    mp.fig.canvas.draw()
    texts = {t.get_text() for t in lines.label_artists if t.get_visible()}
    assert {"170°E", "0°"} <= texts


def test_grid_on_subplot():
    mp = projmap.Map("nwa")
    _, axes = mp.subplots(1, 2)
    assert mp.add_grid(ax=1).axes is axes[1]


def test_add_tiles(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "cartopy.mpl.geoaxes.GeoAxes.add_image",
        lambda self, source, zoom: calls.append((source, zoom)),
    )
    source = object()
    projmap.Map("nwa").add_tiles(zoom=3, tile_source=source)
    assert calls == [(source, 3)]
