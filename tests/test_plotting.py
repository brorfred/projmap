"""Data plotting and annotation methods."""

import cartopy.crs as ccrs
import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pytest
from matplotlib.backend_bases import ResizeEvent
from matplotlib.colors import to_rgba

import projmap
from projmap.cartomap import _split_triangles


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


# --- curvilinear grids ---------------------------------------------------------


def _rotated_grid(step=1.0, pole=(40, 60)):
    """Return a global grid whose poles are elsewhere, as in some ocean models."""
    crs = ccrs.RotatedPole(pole_longitude=pole[0], pole_latitude=pole[1])
    lon, lat = np.meshgrid(np.arange(0, 360, step), np.arange(-89, 89.1, step))
    points = ccrs.PlateCarree().transform_points(crs, lon, lat)
    return points[..., 0], points[..., 1]


CURVILINEAR_REGIONS = {
    "nwa": dict(),
    "scandinavia": dict(lon1=5, lon2=43, lat1=53, lat2=70, lat0=44, lon0=10),
    "florida": dict(lon1=-83.5, lon2=-80.5, lat1=24, lat2=26.5, lon0=-68),
    # The next two have cells on the cut of the map, or opposite its centre
    "mercator": dict(projection="merc", lon1=-80, lon2=-10, lat1=-30, lat2=30),
    "antarctic": dict(
        projection="south_stereo", lon1=-180, lon2=180, lat1=-90, lat2=-50
    ),
    "north pacific": dict(
        projection="robinson", lon1=-260, lon2=-75, lat1=0, lat2=70, lon0=180
    ),
}


@pytest.mark.parametrize("shift", [0, 360], ids=["-180 to 180", "0 to 360"])
@pytest.mark.parametrize(
    "options", CURVILINEAR_REGIONS.values(), ids=CURVILINEAR_REGIONS.keys()
)
def test_contourf_on_a_curvilinear_grid(options, shift):
    lon, lat = _rotated_grid()
    lon = np.where(lon < 0, lon + shift, lon)
    mp = projmap.Map("nwa", **options)
    data = _field(lon, lat)
    mp.contourf(lon, lat, data, levels=LEVELS, colors=COLORS, antialiased=False)
    assert _wrong_colors(mp) < 0.03


@pytest.mark.parametrize("lon0", [0, 137.3])
def test_contourf_on_a_curvilinear_grid_has_no_gap_at_the_cut(lon0):
    lon, lat = _rotated_grid(4)
    mp = projmap.Map("default", lon0=lon0)
    mp.contourf(lon, lat, np.ones(lon.shape), levels=[0, 2], colors="red")
    mp.ax.set_facecolor("blue")
    mp.fig.canvas.draw()
    image = np.asarray(mp.fig.canvas.buffer_rgba()).astype(int)
    blue = (image[..., 2] - image[..., 0]) > 100
    red = (image[..., 0] - image[..., 2]) > 100
    # The grid leaves out two small discs around its poles
    assert blue.sum() < 0.005 * red.sum()


def test_split_triangles_keep_area_and_values():
    west = -180
    corners = np.array([[[179.0, 0, 1], [-179.0, 0, 3], [-179.0, 2, 3]]])
    pieces = _split_triangles(corners, west).reshape(-1, 3, 3)
    assert abs(np.ptp(pieces[..., 0], axis=1)).max() < 1.001
    a, b, c = np.moveaxis(pieces[..., :2], 1, 0)
    area = np.cross(np.c_[b - a, np.zeros(len(a))], np.c_[c - a, np.zeros(len(a))])
    assert abs(area[:, 2]).sum() / 2 == pytest.approx(2, abs=1e-4)
    on_cut = abs(abs(pieces[..., 0]) - 180) < 1e-5
    np.testing.assert_allclose(pieces[on_cut][:, 2], 2)
    around_pole = np.array([[[60.0, 89, 1], [180, 89, 1], [300, 89, 1]]])
    assert len(_split_triangles(around_pole, 0)) == 0


def test_curvilinear_mask_hatch_and_labels(mp):
    lon, lat = _rotated_grid()
    data = np.ma.masked_where(lon > -70, lat)
    mp.contourf(lon, lat, data, levels=[0, 60], colors="red", colorbar=True)
    assert mp._cb.mappable is mp._im
    x = np.concatenate([path.vertices for path in mp._im.get_paths()])
    plate = ccrs.PlateCarree()
    drawn = plate.transform_points(mp.ax.projection, *x.T)[:, 0]
    assert drawn.max() < -69

    mp.contour(lon, lat, lat, levels=[20, 30, 40], clabel=True)
    assert {t.get_text().strip() for t in mp._im.labelTexts} == {"20", "30", "40"}
    mp.hatch(lon, lat, lat > 30, color="red")


@pytest.mark.parametrize("options", [{}, {"levels": [0, 1]}])
def test_contourf_of_a_curvilinear_grid_outside_the_map(mp, options):
    lon, lat = np.meshgrid(np.arange(60, 80.0), np.arange(-40, -20.0))
    mp.contourf(lon + lat / 10, lat, lat, **options)
    mp.fig.canvas.draw()


def test_contourf_leaves_other_coordinate_systems_to_cartopy(monkeypatch, mp):
    monkeypatch.setattr(projmap.Map, "_contour_cells", None)
    x, y = np.meshgrid(np.linspace(-3e6, 3e6, 20), np.linspace(-3e6, 3e6, 20))
    crs = ccrs.LambertConformal(central_longitude=-68, central_latitude=44)
    mp.contourf(x, y, x, transform=crs)


# --- vectors -----------------------------------------------------------------

# Regions where the parallels curve, a map cut at 0 degrees, and both hemispheres
VECTOR_REGIONS = {
    "nwa": {},
    "scand": dict(lon1=5, lon2=43, lat1=53, lat2=70, lat0=44, lon0=10),
    "npac": dict(
        projection="robinson", lon1=-260, lon2=-75, lat1=0, lat2=70, lon0=180
    ),
    "south": dict(projection="merc", lon1=0, lon2=60, lat1=-70, lat2=-30),
}


def _angle_errors(mp, x, y, dx, dy, u, v):
    """Return degrees between arrows on the map and the true direction there."""
    plate, proj = ccrs.PlateCarree(), mp.ax.projection
    lon, lat, _ = plate.transform_points(proj, x, y).T
    # Two points about 1 km apart in the direction of the flow
    dlon, dlat = 5e-3 * u / np.cos(np.radians(lat)), 5e-3 * v
    ends = [
        proj.transform_points(plate, lon + s * dlon, lat + s * dlat)[:, :2]
        for s in (-1, 1)
    ]
    true = np.arctan2(*(ends[1] - ends[0]).T[::-1])
    error = np.exp(1j * (np.arctan2(dy, dx) - true))
    return abs(np.degrees(np.angle(error)))


@pytest.fixture(params=VECTOR_REGIONS.values(), ids=VECTOR_REGIONS.keys())
def vector_map(request):
    return projmap.Map("nwa", **request.param)


@pytest.mark.parametrize("u, v", [(1, 0), (1, 1), (-1, 2)])
@pytest.mark.parametrize("lon", GRIDS.values(), ids=GRIDS.keys())
def test_streamplot_direction(vector_map, lon, u, v):
    lat = np.arange(-88, 89, 2.0)
    ones = np.ones((lat.size, lon.size))
    vector_map.streamplot(u * ones, v * ones, lon, lat)
    lines = [line for line in vector_map._im.get_segments() if len(line) > 1]
    start = np.concatenate([line[:-1] for line in lines])
    end = np.concatenate([line[1:] for line in lines])
    x, y = ((start + end) / 2).T
    errors = _angle_errors(vector_map, x, y, *(end - start).T, u, v)
    # Matplotlib repeats some points; there the line has no direction
    length = np.hypot(*(end - start).T)
    errors = errors[length > length.max() * 1e-6]
    assert np.percentile(errors, 99) < 1


@pytest.mark.parametrize("regrid_shape", [None, 12])
@pytest.mark.parametrize("u, v", [(1, 0), (3, 4)])
def test_quiver_direction_and_length(vector_map, u, v, regrid_shape):
    lon, lat = np.arange(0, 360, 5.0), np.arange(-85, 86, 5.0)
    ones = np.ones((lat.size, lon.size))
    vector_map.quiver(lon, lat, u * ones, v * ones, regrid_shape=regrid_shape)
    q = vector_map.ax.collections[-1]
    assert len(q.U) > 10
    assert _angle_errors(vector_map, q.X, q.Y, q.U, q.V, u, v).max() < 0.1
    np.testing.assert_allclose(np.hypot(q.U, q.V), np.hypot(u, v), rtol=1e-6)


def test_quiver_leaves_out_missing_and_distant_arrows(mp):
    lon, lat = np.array([-70, -65, -60, 100.0]), np.array([30, 30, 30, -30.0])
    u = np.ma.array([1.0, np.nan, 1, 1000], mask=[True, False, False, False])
    mp.quiver(lon, lat, u, np.ones(4))
    assert len(mp.ax.collections[-1].U) == 1


def test_quiver_at_the_pole_does_not_fail():
    mp = projmap.Map("arctic")
    mp.quiver([0, 0], [90, 80], [1, 1], [1, 1])
    assert len(mp.ax.collections[-1].U) == 1


def test_quiver_stored_coordinates_colors_and_colorbar(grid):
    lon, lat, data = grid
    ones = np.ones_like(data)
    mp = projmap.Map("nwa", lonarr=lon, latarr=lat)
    mp.pcolor(data)
    background = mp._im
    mp.quiver(ones, ones)
    assert mp._im is background  # plain arrows have nothing for a colorbar
    mp.quiver(ones, ones, data, colorbar=True)
    assert mp._cb.mappable is mp._im is not background
    with pytest.raises(ValueError, match="third array"):
        mp.quiver(ones, ones, colorbar=True)
    with pytest.raises(TypeError, match="takes"):
        projmap.Map("nwa").quiver(ones, ones)


@pytest.mark.parametrize(
    "key, text", [(0.5, "0.5"), ({"U": 2, "label": "2 m/s"}, "2 m/s")]
)
def test_quiver_key(mp, key, text):
    mp.quiver([-70, -60], [30, 30], [1, 1], [0, 1], key=key)
    keys = [a for a in mp.ax.artists if isinstance(a, matplotlib.quiver.QuiverKey)]
    assert [k.text.get_text() for k in keys] == [text]
    # Included in figures saved with bbox_inches="tight"
    mp.fig.canvas.draw()
    renderer = mp.fig.canvas.get_renderer()
    top = mp.ax.get_window_extent().y1
    assert mp.ax.get_tightbbox(renderer).y1 > top + 5


@pytest.mark.parametrize("method", ["quiver", "streamplot"])
def test_vectors_on_a_curvilinear_grid(mp, method):
    lon, lat = np.meshgrid(np.arange(-130, -20, 2.0), np.arange(0, 75, 2.0))
    lon = lon + lat / 10
    ones = np.ones(lon.shape)
    if method == "quiver":
        mp.quiver(lon, lat, ones, ones, regrid_shape=(8, 9))
        q = mp.ax.collections[-1]
        assert len(q.U) == 72
        assert _angle_errors(mp, q.X, q.Y, q.U, q.V, 1, 1).max() < 0.1
    else:
        mp.streamplot(ones, ones, lon, lat, color=lon, linewidth=ones)
        assert np.ma.count(mp._im.get_array()) > 100


def test_streamplot_keeps_out_of_masked_areas(mp, grid):
    lon, lat, data = grid
    u = np.ma.masked_where(np.meshgrid(lon, lat)[0] > -70, np.ones_like(data))
    mp.streamplot(u, np.zeros_like(data), lon, lat)
    ends = np.concatenate(mp._im.get_segments())
    plate = ccrs.PlateCarree()
    assert plate.transform_points(mp.ax.projection, *ends.T)[:, 0].max() < -69


def test_vectors_that_do_not_match_the_coordinates(mp):
    with pytest.raises(ValueError, match="do not fit"):
        mp.quiver([0, 1], [0, 1], [1, 1, 1], [1, 1, 1])


@pytest.mark.parametrize("method", ["quiver", "streamplot", "tricontourf", "hist2d"])
def test_extent_is_kept(mp, grid, method):
    lon, lat, data = grid
    lon2, lat2 = np.meshgrid(lon, lat)
    mp.new_map()
    before = mp.ax.get_extent()
    if method == "streamplot":
        mp.streamplot(data, data, lon, lat)
    else:
        getattr(mp, method)(
            *dict(
                quiver=(lon, lat, data, data),
                tricontourf=(lon2, lat2, data),
                hist2d=(lon2, lat2),
            )[method]
        )
    mp.fig.canvas.draw()
    assert mp.ax.get_extent() == pytest.approx(before)


# --- scattered data ------------------------------------------------------------


@pytest.mark.parametrize("shift", [0, 360])
def test_tricontourf_colors_match_the_data(vector_map, shift):
    rng = np.random.default_rng(0)
    lon, lat = rng.uniform(0, 360, 60000), rng.uniform(-89, 89, 60000)
    data = _field(lon, lat)
    data[:100] = np.nan
    lon = lon - shift
    options = dict(levels=LEVELS, colors=COLORS, antialiased=False)
    vector_map.tricontourf(lon, lat, data, **options)
    assert _wrong_colors(vector_map) < 0.03


def test_tricontourf_stored_coordinates_and_colorbar():
    lon, lat = np.array([-80, -60, -70.0]), np.array([20, 20, 40.0])
    mp = projmap.Map("nwa", lonarr=lon, latarr=lat)
    mp.tricontourf(lat, levels=[20, 30, 40], colorbar=True)
    assert mp._cb.mappable is mp._im
    np.testing.assert_array_equal(mp._im.levels, [20, 30, 40])
    with pytest.raises(ValueError, match="three points"):
        mp.tricontourf(np.ma.masked_less(lat, 30))


def test_hist2d_counts(mp):
    lon = np.array([[-75.5, -75.5, np.nan], [284.5, -60.5, 100]])
    lat = np.array([[30.5, 30.5, 30.5], [30.5, 40.5, 30.5]])
    edges = np.arange(-95, -49), np.arange(10, 51)
    mp.hist2d(lon, lat, bins=edges)
    count = np.ma.asarray(mp._im.get_array()).reshape(40, 45)
    assert np.ma.count(count) == 2
    assert (count[20, 19], count[30, 34]) == (3, 1)

    mp.hist2d(lon, lat, bins=edges, weights=np.full(lon.shape, 0.5))
    count = np.ma.asarray(mp._im.get_array()).reshape(40, 45)
    assert (count[20, 19], count[30, 34]) == (1.5, 0.5)

    mp.hist2d(lon, lat, bins=edges, density=True, colorbar=True)
    assert mp._im.get_array().sum() == pytest.approx(1)
    assert mp._cb.mappable is mp._im


def test_hist2d_covers_the_map(vector_map):
    """Also where the map crosses the dateline or its parallels curve."""
    lon, lat = np.meshgrid(np.arange(0, 360, 0.5), np.arange(-89.75, 90, 0.5))
    vector_map.hist2d(lon, lat, bins=(20, 10), cmap="Reds_r", vmin=0, vmax=1e9)
    vector_map.ax.set_facecolor("blue")
    vector_map.fig.canvas.draw()
    image = np.asarray(vector_map.fig.canvas.buffer_rgba()).astype(int)
    assert ((image[..., 2] - image[..., 0]) > 100).mean() < 0.002
