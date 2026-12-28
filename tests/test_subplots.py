"""Multi-panel figures."""

import cartopy.crs as ccrs
import matplotlib.pyplot as plt
import numpy as np
import pytest

import projmap


@pytest.fixture
def mp():
    return projmap.Map("nwa")


def test_returns_figure_and_axes(mp):
    fig, axes = mp.subplots(2, 3)
    assert fig is mp.fig and axes is mp.axes
    assert axes.shape == (2, 3)
    assert all(type(ax.projection) is ccrs.LambertConformal for ax in axes.flat)


def test_extent_is_set_on_every_axes():
    mp = projmap.Map("mixedCase")
    _, axes = mp.subplots(1, 2)
    for ax in axes:
        assert ax.get_extent(ccrs.PlateCarree()) == pytest.approx((0, 20, 0, 20))


def test_figsize(mp):
    fig, _ = mp.subplots(fig_kw={"figsize": (3, 2)})
    assert tuple(fig.get_size_inches()) == (3, 2)


def test_named_figure_is_cleared_between_calls(mp):
    """Rerunning a script must not stack new axes on the old ones."""
    for _ in range(2):
        fig, _ = mp.subplots(1, 2, fig_kw={"num": 8})
    assert fig.number == 8
    assert len(fig.axes) == 2


def test_integer_ax_selects_panel(mp, grid):
    _, axes = mp.subplots(1, 3)
    for i in range(3):
        mp.pcolor(*grid, ax=i)
        assert mp.ax is axes[i]
    assert [len(ax.collections) for ax in axes] == [1, 1, 1]


def test_integer_ax_with_single_subplot(mp):
    _, ax = mp.subplots()
    mp.plot([-70, -60], [30, 40], ax=0)
    assert len(ax.lines) == 1


def test_integer_ax_without_subplots(mp):
    with pytest.raises(RuntimeError, match="subplots"):
        mp.plot([-70, -60], [30, 40], ax=0)


def test_axes_object_after_integer(mp):
    _, axes = mp.subplots(1, 2)
    mp.plot([-70, -60], [30, 40], ax=0)
    mp.plot([-70, -60], [30, 40], ax=axes[1])
    assert [len(ax.lines) for ax in axes] == [1, 1]


def test_axes_object_first(mp):
    fig, axes = mp.subplots(1, 2)
    mp.plot([-70, -60], [30, 40], ax=axes[0])
    assert mp.fig is fig
    assert len(axes[0].lines) == 1


def test_no_ax_after_subplots_keeps_figure(mp):
    fig, _ = mp.subplots()
    mp.plot([-70, -60], [30, 40])
    assert mp.fig is fig


def test_axes_in_subfigure(mp, grid):
    fig = plt.figure()
    left, _ = fig.subfigures(1, 2)
    ax = left.add_subplot(projection=mp.proj)
    mp.pcolor(*grid, ax=ax, colorbar=True)
    mp.plot([-70, -60], [30, 40])
    assert mp.fig is fig
    assert len(ax.lines) == 1


def test_numpy_integer_ax(mp):
    _, axes = mp.subplots(1, 2)
    mp.plot([-70, -60], [30, 40], ax=0)
    mp.plot([-70, -60], [30, 40], ax=np.int64(1))
    assert len(axes[1].lines) == 1


def test_fig_kw_is_not_modified(mp):
    fig_kw = {"figsize": (3, 2)}
    mp.subplots(fig_kw=fig_kw)
    assert fig_kw == {"figsize": (3, 2)}


def test_constructor_fig_kw():
    mp = projmap.Map("nwa", fig_kw={"figsize": (3, 2)})
    mp.subplots()
    assert tuple(mp.fig.get_size_inches()) == (3, 2)


def test_other_current_figure_is_not_cleared():
    other = plt.figure(7)
    other.add_subplot()
    projmap.Map("nwa", clf=False).subplots(fig_kw={"num": 8})
    assert len(other.axes) == 1


def test_arctic_panels():
    lon, lat = np.linspace(-180, 180, 50), np.linspace(45, 85, 50)
    data = np.random.default_rng(0).random((50, 50))
    mp = projmap.Map("arctic")
    _, axes = mp.subplots(1, 3)
    for i, title in enumerate("ABC"):
        mp.set_extent(lat1=45, ax=i)
        mp.set_circle_boundary(ax=i)
        mp.pcolor(lon, lat, data, ax=i, vmin=0, vmax=1, rasterized=True)
        mp.nice()
        mp.text(225, 40, title, ax=i)
    mp.fig.colorbar(mp._im, ax=axes.tolist(), orientation="horizontal")
    for ax, title in zip(axes, "ABC"):
        assert [t.get_text() for t in ax.texts] == [title]
        assert ax.collections[0].get_clim() == (0, 1)
