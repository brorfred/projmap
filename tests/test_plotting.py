"""Data plotting and annotation methods."""

import cartopy.crs as ccrs
import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pytest
from matplotlib.backend_bases import ResizeEvent
from matplotlib.colors import to_rgba

import projmap


@pytest.fixture
def mp():
    return projmap.Map("nwa")


# --- gridded data --------------------------------------------------------


@pytest.mark.parametrize("method", ["pcolor", "contourf", "contour"])
def test_explicit_and_stored_coordinates_agree(method, grid):
    lon, lat, data = grid
    explicit = projmap.Map("nwa")
    getattr(explicit, method)(lon, lat, data)
    expected = explicit._im.get_paths() if method != "pcolor" else None
    array = explicit._im.get_array()

    stored = projmap.Map("nwa", lonarr=lon, latarr=lat)
    getattr(stored, method)(data)
    np.testing.assert_array_equal(stored._im.get_array(), array)
    if expected is not None:
        for a, b in zip(expected, stored._im.get_paths(), strict=True):
            np.testing.assert_allclose(a.vertices, b.vertices)


def test_pcolor_forwards_keywords(mp, grid):
    mp.pcolor(*grid, vmin=-3, vmax=4, cmap="RdBu", fieldname="ignored")
    assert mp._im.get_clim() == (-3, 4)
    assert mp._im.get_cmap().name == "RdBu"


def test_contour_positional_levels(mp, grid):
    mp.contour(*grid, [-5, 0, 5])
    np.testing.assert_array_equal(mp._im.levels, [-5, 0, 5])


def test_contour_stored_coordinates_with_positional_levels(grid):
    lon, lat, data = grid
    mp = projmap.Map("nwa", lonarr=lon, latarr=lat)
    mp.contour(data, [-5, 0, 5])
    np.testing.assert_array_equal(mp._im.levels, [-5, 0, 5])


@pytest.mark.parametrize("two_d", [False, True])
def test_clabel_labels_every_level(mp, grid, two_d):
    lon, lat, data = grid
    if two_d:
        lon, lat = np.meshgrid(lon, lat)
    levels = [-6, -3, 0, 3, 6]
    mp.contour(lon, lat, data, levels=levels, clabel=True)
    labels = {float(t.get_text().replace("−", "-")) for t in mp._im.labelTexts}
    assert labels == set(levels)


def test_clabel_contours_lie_where_the_data_says(mp):
    """The reprojected 30N contour of field=lat must sit on 30N."""
    lon, lat = np.arange(-180, 181, 1.0), np.arange(-80, 81, 1.0)
    mp.contour(lon, lat, np.meshgrid(lon, lat)[1], levels=[30], clabel=True)
    verts = mp._im.get_paths()[0].vertices
    lats = ccrs.PlateCarree().transform_points(mp.ax.projection, *verts.T)[:, 1]
    assert lats == pytest.approx(30, abs=0.05)


def test_clabel_options(mp, grid):
    mp.contour(*grid, levels=[0], clabel={"fontsize": 9, "fmt": "L%d"})
    assert {t.get_text() for t in mp._im.labelTexts} == {"L0"}
    assert {t.get_fontsize() for t in mp._im.labelTexts} == {9}


def test_clabel_false(mp, grid):
    mp.contour(*grid, clabel=False)
    assert len(getattr(mp._im, "labelTexts", [])) == 0


def test_clabel_dict_is_not_modified(mp, grid):
    options = {"fontsize": 9}
    mp.contour(*grid, clabel=options)
    assert options == {"fontsize": 9}


def test_clabel_respects_mask(mp, grid):
    lon, lat, data = grid
    masked = np.ma.masked_less(data, 0)
    masked.data[masked.mask] = -99999
    mp.contour(lon, lat, masked, clabel=True)
    assert mp._im.levels.min() >= 0


def test_clabel_with_0_360_longitudes(mp, grid):
    _, lat, _ = grid
    lon = np.arange(0, 360, 2.5)
    mp.contour(lon, lat, np.meshgrid(lon, lat)[1], levels=[30], clabel=True)
    assert len(mp._im.labelTexts) > 0


def test_hatch_fills_true_cells_only():
    lon, lat = np.arange(0, 21.0), np.arange(0, 21.0)
    mask = np.meshgrid(lon, lat)[0] > 10
    mp = projmap.Map("mixedCase")
    mp.hatch(lon, lat, mask, color="red")
    mp.fig.canvas.draw()
    rgb = np.asarray(mp.fig.canvas.buffer_rgba())[..., :3].astype(int)
    red = (rgb[..., 0] - rgb[..., 1]) > 100
    x0, y0, x1, y1 = mp.ax.get_window_extent().extents.astype(int)
    red = red[:, x0:x1]
    west, east = np.array_split(red, 2, axis=1)
    assert east.sum() > 1000
    assert west[:, : west.shape[1] * 9 // 10].sum() == 0


def _longest_step(mp):
    """Longest contour segment as a fraction of the map width."""
    steps = []
    for path in mp._im.get_paths():
        lengths = np.hypot(*np.diff(path.vertices, axis=0).T)
        steps.append(lengths[path.codes[1:] == path.LINETO].max())
    return max(steps) / np.ptp(mp.ax.get_xlim())


@pytest.mark.parametrize("start", [-180, 0])
@pytest.mark.parametrize("region, lon0", [("default", 0), ("default", 180), ("dark", 100)])
def test_clabel_has_no_lines_across_the_map(region, lon0, start):
    lon, lat = np.arange(start, start + 360.1, 2.5), np.arange(-80, 80.1, 2.5)
    field = np.meshgrid(lon, lat)[1]
    mp = projmap.Map(region, lon0=lon0)
    mp.contour(lon, lat, field, levels=[-30, 30], clabel={"inline": False})
    assert _longest_step(mp) < 0.05


def test_clabel_across_the_dateline(grid):
    lon, lat, _ = grid
    mp = projmap.Map("dateline")
    field = np.meshgrid(lon, lat)[1]
    mp.contour(lon, lat, field, levels=[-50], clabel={"inline": False})
    x = np.vstack([p.vertices for p in mp._im.get_paths()])[:, 0]
    left, right = mp.ax.get_xlim()
    assert x.min() <= left and x.max() >= right
    assert _longest_step(mp) < 0.05


def test_clabel_with_grid_coarser_than_the_map():
    lon, lat = np.arange(-180, 181, 15.0), np.arange(-75, 76, 15.0)
    mp = projmap.Map("mixedCase", lon1=2, lon2=12, lat1=2, lat2=12)
    mp.contour(lon, lat, np.meshgrid(lon, lat)[1], levels=[7], clabel=True)
    assert len(mp._im.labelTexts) == 1


def test_streamplot(mp, grid):
    lon, lat, data = grid
    mp.streamplot(np.ones_like(data), np.ones_like(data), lon, lat)
    assert len(mp.ax.collections) > 0


def test_streamplot_colorbar(mp, grid):
    lon, lat, data = grid
    ones = np.ones_like(data)
    mp.streamplot(ones, ones, lon, lat, color=data, colorbar=True)
    assert mp._cb.mappable is mp._im


# --- colorbar ------------------------------------------------------------


def test_colorbar_keyword(mp, grid):
    mp.pcolor(*grid, colorbar=True)
    assert mp._cb.mappable is mp._im
    ax_pos, cax_pos = mp.ax.get_position(), mp.cax.get_position()
    assert (cax_pos.x0, cax_pos.width) == pytest.approx((ax_pos.x0, ax_pos.width))
    assert cax_pos.y0 < ax_pos.y0


def test_colorbar_false(mp, grid):
    mp.pcolor(*grid, colorbar=False)
    assert not hasattr(mp, "cax")


def test_locations_do_not_replace_the_colorbar_source(grid):
    mp = projmap.Map("places")
    mp.pcolor(*grid)
    data_im = mp._im
    mp.add_locations()
    assert mp._im is data_im


def test_each_subplot_colorbar_follows_its_axes_on_resize(mp, grid):
    mp.subplots(1, 2)
    caxes = []
    for i in range(2):
        mp.pcolor(*grid, ax=i, colorbar=True)
        caxes.append(mp.cax)
    mp.fig.set_size_inches(12, 4)
    event = ResizeEvent("resize_event", mp.fig.canvas)
    mp.fig.canvas.callbacks.process("resize_event", event)
    for ax, cax in zip(mp.axes, caxes):
        assert cax.get_position().x0 == pytest.approx(ax.get_position().x0)


# --- points, lines and text ----------------------------------------------


def test_scatter_positional_size_and_colour(mp):
    mp.scatter([-70, -60], [30, 40], 12, [1, 2])
    assert mp._im.get_sizes() == [12]
    np.testing.assert_array_equal(mp._im.get_array(), [1, 2])
    np.testing.assert_allclose(mp._im.get_offsets(), [[-70, 30], [-60, 40]])


def test_plot(mp):
    mp.plot([-70, -60], [30, 40], linewidth=3)
    (line,) = mp.ax.lines
    assert (line.get_color(), line.get_linewidth()) == ("0.5", 3)
    np.testing.assert_array_equal(line.get_xdata(orig=True), [-70, -60])


def test_plot_color_keyword(mp):
    mp.plot([-70, -60], [30, 40], color="red")
    assert mp.ax.lines[0].get_color() == "red"


def test_rectangle(mp):
    mp.rectangle(-70, 30, -60, 40, step=5, c="red")
    assert len(mp.ax.lines) == 4
    points = np.vstack([ln.get_xydata() for ln in mp.ax.lines])
    assert (points.min(axis=0) == [-70, 30]).all()
    assert (points.max(axis=0) == [-60, 40]).all()
    assert len(mp.ax.patches) == 0


def test_rectangle_shade(mp):
    mp.rectangle(-70, 30, -60, 40, shade="blue")
    (patch,) = mp.ax.patches
    assert patch.get_facecolor() == to_rgba("blue", 0.5)


@pytest.mark.parametrize("key", ["c", "color", "edgecolor"])
def test_rectangle_colour_keywords(mp, key):
    mp.rectangle(lon1=-70, lat1=30, lon2=-60, lat2=40, shade="b", **{key: "red"})
    assert {line.get_color() for line in mp.ax.lines} == {"red"}
    assert mp.ax.patches[0].get_edgecolor() == to_rgba("red", 0.5)


def test_text_at_position(mp):
    mp.text(-70, 30, "hello", color="red")
    (text,) = mp.ax.texts
    assert text.get_text() == "hello"
    assert text.get_position() == (-70, 30)
    assert text.get_fontsize() < plt.rcParams["font.size"]  # region: "small"


def test_text_in_corner(mp):
    mp.text("hello")
    (text,) = mp.ax.texts
    assert text.get_position() == pytest.approx((-50.45, 46))
    assert text.get_ha() == "right"


def test_text_in_corner_ha(mp):
    mp.text("hello", ha="left")
    assert mp.ax.texts[0].get_ha() == "left"


def test_text_wrong_number_of_arguments(mp):
    with pytest.raises(TypeError):
        mp.text(-70, 30)


# --- filled contours show the right values ----------------------------------

LEVELS = np.arange(-10, 11, 2.5)
COLORS = matplotlib.colormaps["viridis"](np.linspace(0, 1, 8))


def _field(lon, lat):
    return 10 * np.sin(np.radians(6 * lon)) * np.cos(np.radians(3 * lat))


def _wrong_colors(mp):
    """Return the share of the map drawn in the color of another level."""
    ax = mp.ax
    mp.fig.canvas.draw()
    image = np.asarray(mp.fig.canvas.buffer_rgba())[::-1, :, :3] / 255
    box = ax.get_window_extent()
    px, py = np.meshgrid(
        np.arange(int(box.x0) + 5, int(box.x1) - 5, 5),
        np.arange(int(box.y0) + 5, int(box.y1) - 5, 5),
    )
    x, y = ax.transData.inverted().transform(np.c_[px.ravel(), py.ravel()] + 0.5).T
    lon, lat, _ = ccrs.PlateCarree().transform_points(ax.projection, x, y).T
    value = _field(lon, lat)
    # Skip pixels too close to a contour, or beyond the ends of the grid
    use = np.isfinite(value) & (abs(lat) < 85)
    use &= abs(value[:, None] - LEVELS).min(axis=1) > 0.4
    assert use.sum() > 500
    expected = COLORS[((value[use] + 10) // 2.5).astype(int), :3]
    drawn = image[py.ravel(), px.ravel()][use]
    return (abs(drawn - expected).max(axis=1) > 0.05).mean()


GRIDS = {
    "-180 to 180": np.arange(-180, 181, 2.0),
    "without last column": np.arange(-180, 180, 2.0),
    "0 to 360": np.arange(0, 361, 2.0),
    "cell centres": np.arange(1, 360, 2.0),
}


@pytest.mark.parametrize("lon", GRIDS.values(), ids=GRIDS.keys())
@pytest.mark.parametrize(
    "options",
    [
        # Drawn wrong when Cartopy projects the filled shapes
        dict(projection="lcc", lon1=5, lon2=43, lat1=53, lat2=70, lat0=44, lon0=10),
        dict(projection="lcc", lon1=117, lon2=143, lat1=24, lat2=48, lon0=130),
        dict(projection="lcc", lon1=-83.5, lon2=-80.5, lat1=24, lat2=26.5, lon0=-68),
        dict(projection="robinson", lon1=-260, lon2=-75, lat1=0, lat2=70, lon0=180),
        # The cut of the map crosses the data
        dict(projection="north_stereo", lon1=-180, lon2=180, lat1=50, lat2=90),
    ],
    ids=["scandinavia", "east asia", "florida", "pacific", "arctic"],
)
@pytest.mark.parametrize("mesh", [False, True], ids=["1-D", "meshgrid"])
def test_contourf_colors_match_the_data(options, lon, mesh):
    mp = projmap.Map("nwa", **options)
    lat = np.arange(-89, 90, 2.0)
    data = _field(*np.meshgrid(lon, lat))
    grid = np.meshgrid(lon, lat) if mesh else (lon, lat)
    mp.contourf(*grid, data, levels=LEVELS, colors=COLORS, antialiased=False)
    assert _wrong_colors(mp) < 0.02


def test_contourf_draws_over_the_edge_of_a_global_grid():
    """No gap where the last longitude of the grid meets the first."""
    lon, lat = np.arange(0, 360, 2.0), np.arange(-89, 90, 2.0)
    mp = projmap.Map("arctic")
    mp.contourf(lon, lat, np.ones((90, 180)), levels=[0, 2], colors="red")
    mp.ax.set_facecolor("blue")
    mp.fig.canvas.draw()
    image = np.asarray(mp.fig.canvas.buffer_rgba())
    row = image[image.shape[0] // 4 : image.shape[0] * 2 // 5].astype(int)
    assert ((row[..., 2] - row[..., 0]) > 50).sum() == 0


def test_contourf_reaches_the_edge_where_parallels_curve():
    options = dict(lon1=-75.5, lon2=-56, lat1=35, lat2=46, lat0=40, lon0=-65.5)
    mp = projmap.Map("nwa", **options)
    lon, lat = np.arange(-180, 181, 0.25), np.arange(-89, 90, 0.25)
    data = np.ones((lat.size, lon.size))
    mp.contourf(lon, lat, data, levels=[0, 2], colors="red")
    mp.ax.set_facecolor("blue")
    mp.fig.canvas.draw()
    image = np.asarray(mp.fig.canvas.buffer_rgba()).astype(int)
    assert ((image[..., 2] - image[..., 0]) > 100).sum() == 0


def test_contourf_keeps_the_mask(grid):
    lon, lat, data = grid
    mp = projmap.Map("nwa")
    mp.contourf(lon, lat, np.ma.masked_all(data.shape), levels=[0, 1])
    assert all(len(path.vertices) == 0 for path in mp._im.get_paths())


def test_contourf_leaves_curvilinear_grids_to_cartopy(monkeypatch, grid):
    monkeypatch.setattr(projmap.Map, "_project_grid", None)
    lon, lat = np.meshgrid(*grid[:2])
    mp = projmap.Map("nwa")
    mp.contourf(lon + lat / 100, lat, grid[2])
    assert mp._im.get_array() is not None
