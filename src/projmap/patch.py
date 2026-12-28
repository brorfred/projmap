import cartopy.crs as ccrs
import numpy as np
import shapely
import shapely.geometry as sgeom
from shapely.prepared import prep


def _is_ccw(ring):
    """Return True if a ring runs counter-clockwise, from its signed area.

    Same as in Cartopy 0.26. ``ring.is_ccw`` is unreliable for rings that touch
    themselves, and disagreeing with Cartopy turns shapes inside out.
    """
    x, y = shapely.get_coordinates(ring).T
    return bool(np.dot(x[:-1], y[1:]) > np.dot(x[1:], y[:-1]))


def _fixed_rings_to_multi_polygon(self, rings, is_ccw):
    exterior_rings, interior_rings = [], []
    for ring in rings:
        (interior_rings if _is_ccw(ring) != is_ccw else exterior_rings).append(ring)

    polygon_bits = []
    for exterior_ring in exterior_rings:
        polygon = sgeom.Polygon(exterior_ring)
        prep_polygon = prep(polygon)
        holes = []
        for interior_ring in interior_rings[:]:
            if prep_polygon.contains(interior_ring) or polygon.crosses(interior_ring):
                holes.append(interior_ring)
                interior_rings.remove(interior_ring)
        polygon_bits.append((exterior_ring.coords, [r.coords for r in holes]))

    if interior_rings:
        boundary_poly = self.domain
        x3, y3, x4, y4 = boundary_poly.bounds
        bx, by = (x4 - x3) * 0.1, (y4 - y3) * 0.1
        x3 -= bx
        y3 -= by
        x4 += bx
        y4 += by
        interior_polys = []
        for ring in interior_rings:
            polygon = shapely.make_valid(sgeom.Polygon(ring))
            if not polygon.is_empty:
                if isinstance(polygon, sgeom.Polygon):
                    interior_polys.append(polygon)
                elif isinstance(polygon, sgeom.MultiPolygon):
                    interior_polys.extend(polygon.geoms)
                elif isinstance(polygon, sgeom.GeometryCollection):
                    for geom in polygon.geoms:
                        if isinstance(geom, sgeom.Polygon):
                            interior_polys.append(geom)
                        elif isinstance(geom, sgeom.MultiPolygon):
                            interior_polys.extend(geom.geoms)
                else:
                    continue
                x1, y1, x2, y2 = polygon.bounds
                bx, by = (x2 - x1) * 0.1, (y2 - y1) * 0.1
                x3, y3 = min(x1 - bx, x3), min(y1 - by, y3)
                x4, y4 = max(x2 + bx, x4), max(y2 + by, y4)
        polygon = boundary_poly.intersection(
            sgeom.box(x3, y3, x4, y4, ccw=is_ccw).difference(
                shapely.make_valid(sgeom.MultiPolygon(interior_polys))
            )
        )
        if not polygon.is_empty:
            if isinstance(polygon, sgeom.Polygon):
                # Without exterior rings this is a shape covering the globe.
                # With them, it comes from a stray, degenerate ring left over
                # from e.g. contourf, and would flood the whole map.
                if not exterior_rings:
                    polygon_bits.append(polygon)
            elif isinstance(polygon, sgeom.MultiPolygon):
                polygon_bits.extend(polygon.geoms)
            elif isinstance(polygon, sgeom.GeometryCollection):
                for geom in polygon.geoms:
                    if isinstance(geom, sgeom.Polygon):
                        polygon_bits.append(geom)
                    elif isinstance(geom, sgeom.MultiPolygon):
                        polygon_bits.extend(geom.geoms)
                    # skip degenerate sub-geometries (LineString, Point, etc.)

    return sgeom.MultiPolygon(polygon_bits)

#  ccrs.Projection._rings_to_multi_polygon = _fixed_rings_to_multi_polygon
