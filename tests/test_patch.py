"""The replacement for cartopy's Projection._rings_to_multi_polygon."""

import cartopy.crs as ccrs
import shapely.geometry as sgeom

import projmap  # noqa: F401  (installs the patch)
from projmap.patch import _fixed_rings_to_multi_polygon, _is_ccw


def ring(x0, y0, x1, y1, ccw):
    return sgeom.LinearRing(sgeom.box(x0, y0, x1, y1, ccw=ccw).exterior.coords)


def test_patch_is_installed():
    assert ccrs.Projection._rings_to_multi_polygon is _fixed_rings_to_multi_polygon


def test_hole_is_assigned_to_its_exterior():
    rings = [ring(0, 0, 10, 10, True), ring(2, 2, 4, 4, False), ring(20, 0, 30, 10, True)]
    result = ccrs.PlateCarree()._rings_to_multi_polygon(rings, is_ccw=True)
    assert sorted(p.area for p in result.geoms) == [96, 100]


def test_lone_interior_ring_is_inverted():
    proj = ccrs.PlateCarree()
    result = proj._rings_to_multi_polygon([ring(0, 0, 10, 10, False)], is_ccw=True)
    assert result.area == proj.domain.area - 100


def test_global_polygon_covers_polar_map():
    proj = ccrs.NorthPolarStereo()
    globe = sgeom.box(-180, -90, 180, 90)
    result = proj.project_geometry(globe, ccrs.PlateCarree())
    assert abs(result.area / proj.domain.area - 1) < 1e-6


def test_stray_ring_does_not_flood_the_map():
    """contourf leaves such rings behind; inverting them fills everything."""
    rings = [ring(0, 0, 10, 10, True), ring(50, 50, 50.001, 50.001, False)]
    result = ccrs.PlateCarree()._rings_to_multi_polygon(rings, is_ccw=True)
    assert [p.area for p in result.geoms] == [100]


def test_degenerate_geometry_is_skipped():
    """The reason for the patch: unpatched Cartopy raises TypeError here.

    The hole covers the first square except for its left edge, so the
    intersection is a GeometryCollection of a LineString and a Polygon.
    """

    class FakeProjection:
        domain = sgeom.MultiPolygon(
            [sgeom.box(0, 0, 10, 10), sgeom.box(20, 0, 30, 10)]
        )

    result = _fixed_rings_to_multi_polygon(
        FakeProjection(), [ring(0, -5, 15, 15, False)], is_ccw=True
    )
    assert [p.area for p in result.geoms] == [100]


def test_direction_of_a_ring_that_touches_itself():
    """Cartopy 0.26 uses the signed area; the patch must agree with it."""
    tail = [(0, 0), (10, 0), (10, 10), (10, 20), (10, 10), (0, 10), (0, 0)]
    assert _is_ccw(sgeom.LinearRing(tail))
    assert not _is_ccw(sgeom.LinearRing(tail[::-1]))
