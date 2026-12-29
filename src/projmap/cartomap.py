"""Module to simplify the use of cartopy"""

# pylint: disable=bad-indentation
# pylint: disable=no-member
import numbers

import cartopy.crs as ccrs
import cartopy.feature
import cartopy.io.img_tiles as cimgt
import matplotlib.path as mpath
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes
from matplotlib.colors import to_rgba
from matplotlib.quiver import QuiverKey
from matplotlib.tri import Triangulation
from numpy.typing import ArrayLike
from scipy.interpolate import LinearNDInterpolator, RegularGridInterpolator

from projmap import config
from projmap import eez as eez_data
from projmap.config import settings
from projmap.patch import _fixed_rings_to_multi_polygon

ccrs.Projection._rings_to_multi_polygon = _fixed_rings_to_multi_polygon


def _grid_axes(lon, lat, data):
    """Return the 1-D axes of a regular grid, or None if it is not regular."""
    lon, lat = np.asarray(lon), np.asarray(lat)
    if lon.ndim == lat.ndim == 2 and lon.shape == lat.shape and lon.size:
        if (lon == lon[:1]).all() and (lat == lat[:, :1]).all():
            lon, lat = lon[0], lat[:, 0]
    if lon.ndim == lat.ndim == 1 and np.shape(data) == (lat.size, lon.size):
        return lon, lat
    return None


def _close_globe(lon, data, west):
    """Extend a global grid to both sides of the map's cut, at *west*.

    Grids normally leave out the last column or have a cell across the cut.
    Either would show as a gap. Other grids are returned unchanged.
    """
    lon_gap = 360 - (lon[-1] - lon[0])
    if len(lon) < 3 or not 1e-4 < lon_gap <= 1.5 * _spacing(lon):
        return lon, data
    weight = (west + 360 - lon[-1]) / lon_gap
    column = (1 - weight) * data[:, -1:] + weight * data[:, :1]
    if lon[0] - west > 1e-4:
        lon = np.concatenate([[west + 1e-6], lon])
        data = np.ma.concatenate([column, data], axis=1)
    if west + 360 - lon[-1] > 1e-4:
        lon = np.concatenate([lon, [west + 360 - 1e-6]])
        data = np.ma.concatenate([data, column], axis=1)
    return lon, data


def _close_curvilinear(lon, lat, data):
    """Repeat the first column at the end if a grid goes around the globe.

    Without it there would be a gap between the two. Grids that already repeat
    columns, and regional grids, are returned unchanged.
    """
    if lon.shape[1] < 3:
        return lon, lat, data

    def distance(a, b):
        dlon = (lon[:, a] - lon[:, b] + 180) % 360 - 180
        return np.hypot(dlon * np.cos(np.radians(lat[:, a])), lat[:, a] - lat[:, b])

    with np.errstate(invalid="ignore"):
        gap, step = distance(-1, 0), np.maximum(distance(1, 0), distance(-1, -2))
        is_next = (gap > 1e-6) & (gap <= 1.5 * step)
    if is_next.mean() < 0.9:
        return lon, lat, data
    return tuple(
        np.ma.concatenate([a, a[:, :1]], axis=1) if a is data else np.c_[a, a[:, :1]]
        for a in (lon, lat, data)
    )


def _cell_limits(values):
    """Return the lowest and highest corner of each cell of a 2-D array."""
    corners = [values[:-1, :-1], values[1:, :-1], values[1:, 1:], values[:-1, 1:]]
    return np.minimum.reduce(corners), np.maximum.reduce(corners)


def _cell_range(values):
    """Return the difference between the corners of each cell."""
    low, high = _cell_limits(values)
    return high - low


def _cell_corners(cells):
    """Return two triangles for each selected cell, as flat point indices."""
    row, column = np.nonzero(cells)
    width = cells.shape[1] + 1
    a = row * width + column
    b, c, d = a + 1, a + width + 1, a + width
    return np.concatenate([np.stack([a, b, c], -1), np.stack([a, c, d], -1)])


def _split_triangles(triangles, west):
    """Split triangles along the meridian where the map is cut.

    Parameters
    ----------
    triangles : numpy.ndarray
        Longitude, latitude and value of each corner, with shape ``(n, 3, 3)``.
        Longitudes are between *west* and *west* + 360.
    west : float
        Longitude of the cut.

    Returns
    -------
    numpy.ndarray
        Corners of the pieces, with shape ``(3 * m, 3)``. Triangles around a pole
        are left out.
    """
    pieces = []
    for corners in triangles:
        # Continuous longitudes, with the cut at 0
        lon = corners[:, 0] - west
        lon = np.where(lon > 180, lon - 360, lon)
        if np.ptp(lon) > 180:
            continue
        for sign, edge in [(1, west + 1e-6), (-1, west + 360 - 1e-6)]:
            polygon = []
            for k in range(3):
                here, there = corners[k], corners[(k + 1) % 3]
                x0, x1 = sign * lon[k], sign * lon[(k + 1) % 3]
                if x0 >= 0:
                    side = west if sign > 0 else west + 360
                    at = np.clip(side + lon[k], west + 1e-6, west + 360 - 1e-6)
                    polygon.append([at, *here[1:]])
                if (x0 >= 0) != (x1 >= 0):
                    part = x0 / (x0 - x1)
                    polygon.append([edge, *(here + part * (there - here))[1:]])
            for k in range(1, len(polygon) - 1):
                pieces += [polygon[0], polygon[k], polygon[k + 1]]
    return np.array(pieces, dtype=float).reshape(-1, 3)


def _spacing(coord):
    """Return the median distance between neighbours in a 1-D coordinate."""
    return float(np.median(np.abs(np.diff(coord)))) if len(coord) > 1 else 0.0


class _QuiverKey(QuiverKey):
    """A scale arrow that is not cropped by ``bbox_inches="tight"``."""

    def get_window_extent(self, renderer=None):
        """Return the extent of the label; Matplotlib reports nothing."""
        return self.text.get_window_extent(renderer)


def _in_degrees(transform):
    """Return True if a coordinate system has longitudes and latitudes."""
    return isinstance(transform, (ccrs.PlateCarree, ccrs.Geodetic))


def _filled(data):
    """Return an array of floats with NaN where *data* is masked."""
    return np.ma.filled(np.ma.asarray(data).astype(float), np.nan)


def _positions(lon, lat, data):
    """Return coordinates with the same shape as *data*."""
    lon, lat = _filled(lon), _filled(lat)
    if np.ndim(data) == 2 and lon.ndim == lat.ndim == 1:
        lon, lat = np.meshgrid(lon, lat)
    if not lon.shape == lat.shape == np.shape(data):
        raise ValueError(
            f"lon {lon.shape} and lat {lat.shape} do not fit data {np.shape(data)}"
        )
    return lon, lat


def _rotate_vectors(ax, transform, lon, lat, u, v):
    """Turn eastward and northward components into map components.

    Cartopy's ``transform_vectors`` takes the components as degrees, not
    distances, which gives the wrong direction away from the equator.

    Parameters
    ----------
    ax : cartopy.mpl.geoaxes.GeoAxes
        The map axes.
    transform : cartopy.crs.CRS
        Coordinate system of *lon* and *lat*, in degrees.
    lon, lat : numpy.ndarray
        Positions of the vectors.
    u, v : array_like
        Eastward and northward components.

    Returns
    -------
    u, v : numpy.ndarray
        Components along the axes of the map, with the same speed. NaN at the
        poles and where the vectors are missing.
    """
    u, v = _filled(u), _filled(v)

    def project(lon, lat):
        inside = abs(lat) <= 90
        points = ax.projection.transform_points(
            transform, np.where(inside, lon, 0.0), np.where(inside, lat, 0.0)
        )
        return np.where(inside[..., None], points[..., :2], np.nan)

    def step(dlon, dlat):
        # Use both sides, unless one is beyond a pole or across the map's cut
        ahead = project(lon + dlon, lat + dlat) - here
        behind = here - project(lon - dlon, lat - dlat)
        size_ahead = np.linalg.norm(ahead, axis=-1, keepdims=True)
        size_behind = np.linalg.norm(behind, axis=-1, keepdims=True)
        only_ahead = ~np.isfinite(size_behind) | (size_behind > 2 * size_ahead)
        only_behind = ~np.isfinite(size_ahead) | (size_ahead > 2 * size_behind)
        both = np.where(only_behind, behind, (ahead + behind) / 2)
        return np.where(only_ahead, ahead, both)

    with np.errstate(invalid="ignore", divide="ignore"):
        here = project(lon, lat)
        coslat = np.cos(np.radians(lat))
        coslat = np.where(coslat < 1e-6, np.nan, coslat)
        # Steps of 1 km: Robinson has jumps of some metres every 5 degrees
        east = step(0.01, 0) / coslat[..., None]
        north = step(0, 0.01)
        moved = u[..., None] * east + v[..., None] * north
        length = np.hypot(moved[..., 0], moved[..., 1])
        scale = np.where(length > 0, np.hypot(u, v) / length, 1.0)
    return moved[..., 0] * scale, moved[..., 1] * scale


class Projmap(object):
    def __init__(
        self,
        region="default",
        latarr=None,
        lonarr=None,
        clf=True,
        fig_kw={},
        **proj_kw,
    ):
        """Initialize a Projmap instance for the given region.

        Parameters
        ----------
        region : str, optional
            Region name as defined in the settings file. Defaults to "default".
        latarr : array_like, optional
            Latitude array used by plotting methods that omit explicit coordinates.
        lonarr : array_like, optional
            Longitude array used by plotting methods that omit explicit coordinates.
        clf : bool, optional
            Clear the current figure on initialization. Defaults to True.
        **proj_kw : dict
            Additional projection keywords. Recognized keys include lat1, lat2,
            lat0, lon1, lon2, lon0, and projection, plus coordinate aliases
            (lon, lonvec, lonmat, llon, lons, lat, latvec, latmat, llat, lats).
            All extra keys are set as instance attributes.
        """
        config.change_env(region)
        config.check_once(region, stacklevel=3)
        self.region = region
        self.fig_kw = fig_kw
        self.proj_kw = proj_kw

        self.lonarr = lonarr
        for key in ["lon", "lonvec", "lonmat", "llon", "lons"]:
            if key in proj_kw:
                self.lonarr = proj_kw.get(key)
        self.latarr = latarr
        for key in ["lat", "latvec", "latmat", "llat", "lats"]:
            if key in proj_kw:
                self.latarr = proj_kw.get(key)
        for key in ["lat1", "lat2", "lat0", "lon1", "lon2", "lon0", "projection"]:
            setattr(self, key, proj_kw.get(key, settings[key]))
        # Copy everything needed later: ``settings`` always describes the most
        # recently created Map, which is not necessarily this one.
        self.fontsize = settings.get("fontsize", None)
        self.locations = list(settings.get("locations", []))
        self.merid = list(settings.get("merid", []))
        self.paral = list(settings.get("paral", []))
        for key, val in self.proj_kw.items():
            setattr(self, key, val)
        if self.lon0 is None:
            self.lon0 = self.lon1 + (self.lon2 - self.lon1) / 2
        # A partial style, from the region or the caller, extends the defaults.
        self.style = {
            **config.default_style(),
            **settings.get("style", {}),
            **proj_kw.get("style", {}),
        }
        if (len(plt.gcf().get_axes()) > 0) and clf:
            plt.clf()

    def set_style(self, **kwargs):
        """Override the default map style.

        Only this map is affected; styles not mentioned are kept.

        Parameters
        ----------
        **kwargs : dict
            Any key of the ``[region.style]`` settings table, e.g.
            ``landface``, ``landedge``, ``oceancolor`` or ``landresolution``.
            ``landfill`` is accepted as an alias of ``landface``.
        """
        if "landfill" in kwargs:
            kwargs.setdefault("landface", kwargs.pop("landfill"))
        self.style.update(kwargs)

    @property
    def proj(self):
        """Create main projection object.

        Returns
        -------
        proj : cartopy.crs.Projection
            The Cartopy projection corresponding to ``self.projection``.
            Supported values: ``"lcc"``, ``"eckert4"``, ``"merc"``,
            ``"north_stereo"``, ``"south_stereo"``. Any other value returns a
            Robinson projection.
        """
        self.llproj = ccrs.Geodetic()
        if self.projection == "lcc":
            if not hasattr(self, "lat0"):
                self.lat0 = self.lat1 + (self.lat2 - self.lat1) / 2
            return ccrs.LambertConformal(
                central_latitude=self.lat0, central_longitude=self.lon0
            )
        elif self.projection == "eckert4":
            return ccrs.EckertIV(central_longitude=self.lon0)
        elif self.projection == "merc":
            return ccrs.Mercator(central_longitude=self.lon0)
        elif self.projection == "north_stereo":
            self.llproj = ccrs.PlateCarree()
            return ccrs.NorthPolarStereo()
        elif self.projection == "south_stereo":
            self.llproj = ccrs.PlateCarree()
            return ccrs.SouthPolarStereo()
        else:
            return ccrs.Robinson(central_longitude=self.lon0)

    def _add_projection_to_dict(self, axes_kw=None):
        """Inject the current projection into an axes keyword dictionary.

        Parameters
        ----------
        axes_kw : dict, optional
            Existing keyword arguments for axes creation. A ``projection`` key
            is added if not already present. Defaults to an empty dict.

        Returns
        -------
        axes_kw : dict
            Updated keyword arguments with ``projection`` set.
        """
        axes_kw = dict(axes_kw or {})
        axes_kw["projection"] = axes_kw.get("projection", self.proj)
        return axes_kw

    def new_map(self, axes_kw=None, **proj_kw):
        """Create a new map axes on the current figure.

        Parameters
        ----------
        axes_kw : dict, optional
            Keyword arguments passed to ``plt.axes``. The projection is added
            automatically if not specified.
        **proj_kw : dict
            Currently unused; reserved for future use.
        """
        if hasattr(self, "fig"):
            plt.close(self.fig)  # avoid figure accumulation
        self.fig = plt.figure(**self.fig_kw)
        axes_kw = self._add_projection_to_dict(axes_kw)
        self.ax = self.fig.add_axes([0, 0, 1, 1], **axes_kw)
        # self.ax = plt.axes(**axes_kw)
        self.set_extent()
        self.fig.canvas.draw()

    def set_extent(self, **kwargs):
        """Set the geographic extent of the map.

        Parameters
        ----------
        lat1 : float, optional
            Southern-most latitude.
        lat2 : float, optional
            Northern-most latitude.
        lon1 : float, optional
            Western-most longitude.
        lon2 : float, optional
            Eastern-most longitude.
        ax : int or matplotlib.axes.Axes, optional
            Subplot index or axis object. Normally only used with subplots.
        """
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        for attr in ["lon1", "lon2", "lat1", "lat2"]:
            setattr(self, attr, kwargs.get(attr, getattr(self, attr)))
        ax.set_extent([self.lon1, self.lon2, self.lat1, self.lat2], ccrs.PlateCarree())

    def set_circle_boundary(self, **kwargs):
        """Apply a circular boundary to the current map axes.

        Useful for polar stereographic projections where a round frame
        is more natural than a rectangular one.

        Parameters
        ----------
        **kwargs : dict
            ax : int or matplotlib.axes.Axes, optional
                Subplot index or axis object.
        """
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        theta = np.linspace(0, 2 * np.pi, 100)
        center, radius = [0.5, 0.5], 0.5
        verts = np.vstack([np.sin(theta), np.cos(theta)]).T
        circle = mpath.Path(verts * radius + center)
        ax.set_boundary(circle, transform=ax.transAxes)

    def add_land(self, **kwargs):
        """Draw land on map.

        Parameters
        ----------
        scale : str, optional
            Resolution of coastline. For NaturalEarth one of ``'10m'``,
            ``'50m'``, or ``'110m'``. For GSHHG one of ``'auto'``, ``'crude'``,
            ``'low'``, ``'intermediate'``, ``'high'``, ``'full'``, or
            single-letter equivalents.
        facecolor : str, optional
            Color of land.
        edgecolor : str, optional
            Color of land outline.
        ax : int or matplotlib.axes.Axes, optional
            Subplot index or axis object. Normally only used with subplots.
        """
        stylekeys = [
            "landface",
            "landedge",
            "landwidth",
            "landresolution",
            "landzorder",
        ]
        landkeys = ["facecolor", "edgecolor", "linewidth", "scale", "zorder"]
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        for lkey, skey in zip(landkeys, stylekeys):
            kwargs[lkey] = kwargs.get(lkey, self.style.get(skey, None))

        if kwargs["scale"] in [
            "c",
            "coarse",
            "crude",
            "l",
            "low",
            "i",
            "intermediate",
            "h",
            "high",
            "f",
            "full",
            "auto",
        ]:
            if kwargs["scale"] == "crude":  # GSHHG's name, Cartopy's is "coarse"
                kwargs["scale"] = "coarse"
            kwargs = {key: val for key, val in kwargs.items() if val is not None}
            land = cartopy.feature.GSHHSFeature(**{"levels": [1], **kwargs})

        else:
            land = cartopy.feature.NaturalEarthFeature("physical", "land", **kwargs)
        ax.add_feature(land)

    def add_locations(self, **kwargs):
        """Add location markers and labels to the map.

        Locations are read from ``self.locations``. Each entry must have
        ``lon``, ``lat``, ``color``, and ``name`` keys, and optionally
        ``ha`` (horizontal alignment) and ``va`` (vertical alignment).

        Parameters
        ----------
        zorder : int, optional
            Drawing order for markers and labels. Defaults to 10.
        **kwargs : dict
            Additional keyword arguments (only ``zorder`` is used).
        """
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        for loc in self.locations:
            # Not self.scatter(): that would make the markers, instead of the
            # user's data, the source of the next colorbar.
            ax.scatter(
                loc["lon"],
                loc["lat"],
                c=loc["color"],
                zorder=kwargs.get("zorder", 10),
                transform=ccrs.PlateCarree(),
            )
            self.text(
                loc["lon"],
                loc["lat"],
                loc["name"],
                zorder=kwargs.get("zorder", 10),
                horizontalalignment=loc.get("ha", "right"),
                verticalalignment=loc.get("va", "bottom"),
            )

    def nice(
        self,
        linewidth=0.1,
        facecolor=None,
        borders=True,
        rivers=False,
        states=False,
        grid=False,
        eez=False,
        **kwargs,
    ):
        """Draw a complete base map with land, borders, and optional features.

        Parameters
        ----------
        linewidth : float, optional
            Line width for borders, rivers, and states. Defaults to 0.1.
        facecolor : str, optional
            Ocean/background color. Defaults to ``self.style["oceancolor"]``.
        borders : bool, optional
            Draw country borders. Defaults to True.
        rivers : bool, optional
            Draw major rivers. Defaults to False.
        states : bool, optional
            Draw state/province boundaries. Defaults to False.
        grid : bool or dict, optional
            Draw meridians and parallels. A dict is passed as keyword
            arguments to ``add_grid``. Defaults to False.
        eez : bool or dict, optional
            Draw exclusive economic zones. A dict is passed as keyword
            arguments to ``add_eez``. Defaults to False.
        **proj_kw : dict
            Additional keyword arguments forwarded to ``add_land`` and
            ``_get_or_create_axis``.
        """
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        self.set_style(**kwargs)
        self.add_land()
        self.add_locations()
        if borders:
            ax.add_feature(
                cartopy.feature.BORDERS, linewidth=linewidth, edgecolor="0.8"
            )
        if rivers:
            river_feature = cartopy.feature.NaturalEarthFeature(
                category="physical",
                name="rivers_lake_centerlines",
                scale="10m",
                facecolor="none",
                edgecolor=self.style["rivercolor"],
            )
            ax.add_feature(river_feature, linewidth=linewidth * 3)
        if states:
            ax.add_feature(
                cartopy.feature.STATES,
                linewidth=linewidth,
                edgecolor=self.style["statecolor"],
            )

        if eez or isinstance(eez, dict):
            self.add_eez(**(eez if isinstance(eez, dict) else {}))
        if grid or isinstance(grid, dict):
            self.add_grid(**(grid if isinstance(grid, dict) else {}))

        facecolor = self.style["oceancolor"] if facecolor is None else facecolor
        if facecolor is not None:
            ax.set_facecolor(facecolor)

    def add_eez(self, countries=None, **kwargs):
        """Draw exclusive economic zones (EEZs).

        Unsettled boundaries, joint regimes and overlapping claims are dashed.
        The data come from Marine Regions and are downloaded once, see
        ``projmap.eez``. Cite them as ``projmap.eez.CITATION``.

        Parameters
        ----------
        countries : str or list of str, optional
            Draw the zones of these countries as filled areas. Names are listed
            by ``projmap.eez.countries()``; three-letter ISO codes work too.
            Defaults to the boundaries of all zones, as lines.
        color, c, edgecolor : str, optional
            Line color. Defaults to ``self.style["eezcolor"]``.
        facecolor : str, optional
            Fill color of the zones of *countries*. Defaults to the line color.
        alpha : float, optional
            Opacity of the fill if *countries* is given (defaults to 0.2),
            otherwise of the lines.
        linewidth : float, optional
            Line width. Defaults to ``self.style["eezwidth"]``.
        linestyle : str, optional
            Use this line style for all lines, also unsettled ones.
        zorder : float, optional
            Drawing order. Defaults to 2, above data and, if ``landzorder`` is
            higher, below land.
        ax : int or matplotlib.axes.Axes, optional
            Subplot index or axis object. Normally only used with subplots.
        **kwargs : dict
            Additional keyword arguments passed to ``ax.add_geometries``.
        """
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        color = self.style["eezcolor"]
        for key in ["c", "color", "edgecolor"]:
            color = kwargs.pop(key, color)
        if countries is None:
            if "facecolor" in kwargs:
                raise ValueError("Give countries to fill their zones with facecolor")
            settled, unsettled = eez_data.boundaries()
            kwargs["facecolor"] = "none"
        else:
            settled, unsettled = eez_data.zones(countries)
            fill = kwargs.pop("facecolor", color)
            kwargs["facecolor"] = to_rgba(fill, kwargs.pop("alpha", 0.2))
        kwargs = {
            "edgecolor": color,
            "linewidth": self.style["eezwidth"],
            "zorder": 2,
            **kwargs,
        }
        for shapes, linestyle in [(settled, "-"), (unsettled, "--")]:
            if shapes:
                style = {"linestyle": linestyle, **kwargs}
                ax.add_geometries(shapes, ccrs.PlateCarree(), **style)

    def add_grid(self, merid=None, paral=None, labels=False, **kwargs):
        """Draw meridians and parallels.

        Parameters
        ----------
        merid : array_like, optional
            Longitudes of the meridians; an empty list draws none. Defaults to
            the region's ``merid`` setting. If that is empty or missing,
            Cartopy chooses the positions.
        paral : array_like, optional
            Latitudes of the parallels, with the same rules as *merid*.
        labels : bool, optional
            Label the lines outside the left and bottom edges. A single map
            fills its figure, so save it with ``bbox_inches="tight"`` to see
            them. Defaults to False.
        ax : int or matplotlib.axes.Axes, optional
            Subplot index or axis object. Normally only used with subplots.
        **kwargs : dict
            Additional keyword arguments passed to ``ax.gridlines``, such as
            ``color``, ``linewidth``, ``linestyle``, ``alpha`` and ``zorder``.

        Returns
        -------
        cartopy.mpl.gridliner.Gridliner
            The gridlines, for further changes.
        """
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        if merid is None:
            merid = self.merid if len(self.merid) > 0 else None
        if paral is None:
            paral = self.paral if len(self.paral) > 0 else None
        if merid is not None:
            # Cartopy only draws meridians within -180..180.
            merid = np.asarray(merid, dtype=float)
            wrapped = (merid + 180) % 360 - 180
            merid = np.unique(np.where(abs(merid) > 180, wrapped, merid))
        style = {"color": "0.3", "linewidth": 0.5, "linestyle": "--", "alpha": 0.6}
        if labels:
            style |= {
                "draw_labels": ["left", "bottom"],
                "x_inline": False,
                "y_inline": False,
                "rotate_labels": False,
                "xlabel_style": {"size": self.fontsize},
                "ylabel_style": {"size": self.fontsize},
            }
        return ax.gridlines(
            crs=ccrs.PlateCarree(), xlocs=merid, ylocs=paral, **{**style, **kwargs}
        )

    def subplots(
        self,
        nrows=1,
        ncols=1,
        sharex=True,
        sharey=True,
        squeeze=True,
        subplot_kw=None,
        gridspec_kw=None,
        fig_kw=None,
        **proj_kw,
    ):
        """Create a figure with multiple map subplots sharing the same projection.

        Parameters
        ----------
        nrows : int, optional
            Number of subplot rows. Defaults to 1.
        ncols : int, optional
            Number of subplot columns. Defaults to 1.
        sharex : bool, optional
            Share x-axis between subplots. Defaults to True.
        sharey : bool, optional
            Share y-axis between subplots. Defaults to True.
        squeeze : bool, optional
            Squeeze extra dimensions from the axes array. Defaults to True.
        subplot_kw : dict, optional
            Extra keyword arguments for each subplot.
        gridspec_kw : dict, optional
            Keyword arguments for the GridSpec. Defaults to {}.
        fig_kw : dict, optional
            Keyword arguments for the figure. Extends and overrides the
            ``fig_kw`` given to the constructor.
        **proj_kw : dict
            Additional projection keywords.

        Returns
        -------
        fig : matplotlib.figure.Figure
            The created figure.
        axes : numpy.ndarray or matplotlib.axes.Axes
            Array of axes (or a single Axes if squeeze is True and only one
            subplot is created).
        """
        if gridspec_kw is None:
            gridspec_kw = {}
        fig_kw = {**self.fig_kw, **(fig_kw or {})}
        figsize = fig_kw.pop("figsize", None)
        if fig_kw.get("num") is None:
            fig_kw["num"] = plt.gcf().number
        fig_kw.setdefault("clear", True)
        subplot_kw = self._add_projection_to_dict(subplot_kw)
        self.fig, self.axes = plt.subplots(
            nrows=nrows,
            ncols=ncols,
            sharex=sharex,
            sharey=sharey,
            squeeze=squeeze,
            subplot_kw=subplot_kw,
            gridspec_kw=gridspec_kw,
            **fig_kw,
        )
        if figsize is not None:
            self.fig.set_size_inches(figsize)
        for ax in self.fig.axes:
            ax.set_extent([self.lon1, self.lon2, self.lat1, self.lat2], self.llproj)
        self.ax = self.fig.axes[0]
        return self.fig, self.axes

    def _get_or_create_axis(self, **kwargs):
        """Return the current map axes, creating a new one if necessary.

        Parameters
        ----------
        ax : int or matplotlib.axes.Axes, optional
            If an integer, returns ``self.axes.flat[ax]`` (requires a prior
            call to ``subplots``). If an Axes object, sets it as the current
            axis. If None, returns the axis used last (the first panel right
            after ``subplots``), or creates a new map if there is none or its
            figure has been closed or cleared.
        **kwargs : dict
            Additional keyword arguments (only ``ax`` is used).

        Returns
        -------
        ax : matplotlib.axes.Axes
            The current map axes.
        """
        ax = kwargs.get("ax")
        if isinstance(ax, numbers.Integral):
            if not hasattr(self, "axes"):
                raise RuntimeError("Call subplots before referencing axis by number")
            if hasattr(self.axes, "flat"):
                setattr(self, "ax", self.axes.flat[ax])
            else:
                setattr(self, "ax", self.axes)
        elif ax is not None:
            self.ax = ax
            self.fig = ax.figure.canvas.figure  # not the SubFigure, if any
        elif not self._map_is_open():
            self.new_map()
        return self.ax

    def _map_is_open(self):
        """Return True if ``self.ax`` is still part of an open figure."""
        ax = getattr(self, "ax", None)
        if ax is None or ax not in self.fig.axes:
            return False
        # Figures created without pyplot have no number and are never closed.
        number = getattr(self.fig, "number", None)
        return number is None or plt.fignum_exists(number)

    def pcolor(self, *arg, **kwargs):
        """Create a pseudocolor plot in the current projection.

        Uses ``pcolormesh`` in the backend.

        Parameters
        ----------
        *arg :
            ``pcolor([lon, lat,] C, **kwargs)``. ``lon`` and ``lat`` can be
            omitted if they were set when creating the instance.
        C : array_like
            A scalar 2-D array. The values will be color-mapped.
        lon, lat : array_like, optional
            Longitude and latitude positions for the C array. Required if not
            set on the instance.
        transform : cartopy.crs.CRS, optional
            Coordinate reference system. Defaults to ``ccrs.PlateCarree()``.
        colorbar : bool or str, optional
            If true, add a colorbar below the plot.
        **kwargs : dict
            Additional keyword arguments passed to ``ax.pcolormesh``.
        """
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        if (len(arg) == 1) and (self.lonarr is not None):
            arg = (self.lonarr, self.latarr) + arg
        kwargs["transform"] = kwargs.get("transform", ccrs.PlateCarree())
        colorbar = kwargs.pop("colorbar", None)
        kwargs.pop("fieldname", None)
        self._im = ax.pcolormesh(*arg, **kwargs)
        if colorbar:
            self.colorbar(colorbar)

    def hatch(self, *arg, **kwargs):
        """Create a hatched plot in the current projection.

        True (1) values are hatched; False (0) and masked values are left empty.

        Parameters
        ----------
        *arg :
            ``hatch([lon, lat,] C, **kwargs)``. ``lon`` and ``lat`` can be
            omitted if they were set when creating the instance.
        C : array_like
            A 2-D array of booleans, or of zeros and ones. May be masked.
        lon, lat : array_like, optional
            Longitude and latitude positions for the C array.
        marker : str, optional
            Hatch pattern. Any combination of ``'/', '\\', '|', '-', '+',
            'x', 'o', 'O', '.', '*'``. Repeated letters increase density.
            Defaults to ``"xxxxx"``.
        color : str, optional
            Hatch color. Defaults to ``"0.5"``.
        border_lw : float, optional
            Line width of a border around the hatch. Defaults to 0 (no border).
        transform : cartopy.crs.CRS, optional
            Coordinate reference system. Defaults to ``ccrs.PlateCarree()``.
        **kwargs : dict
            Additional keyword arguments passed to ``ax.contourf``.
        """
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        if (len(arg) == 1) and (self.lonarr is not None):
            arg = (self.lonarr, self.latarr) + arg
        marker = kwargs.pop("marker", "xxxxx")
        marker_color = kwargs.pop("color", "0.5")
        border_lw = kwargs.pop("border_lw", 0)

        cs = self._fill_contours(
            ax, *arg, [-1, 0, 1], hatches=[None, marker], colors="none", **kwargs
        )
        cs.set_edgecolor(marker_color)
        cs.set_linewidth(border_lw)

    def contourf(self, *arg, **kwargs):
        """Create a filled contour plot on the map.

        Parameters
        ----------
        *arg :
            Passed to ``ax.contourf``. If fewer than 3 positional args are
            given and ``self.lonarr`` is set, lon/lat arrays are prepended.
        transform : cartopy.crs.CRS, optional
            Coordinate reference system. Defaults to ``ccrs.PlateCarree()``.
        colorbar : bool or str, optional
            If true, add a colorbar below the plot.
        **kwargs : dict
            Additional keyword arguments passed to ``ax.contourf``.

        Notes
        -----
        The grid is projected before contouring. It may be curvilinear, with 2-D
        longitudes and latitudes. Grids in a coordinate system that is not in
        degrees are left to Cartopy, which projects the filled shapes instead and
        may invert or lose some of them. Compare with ``pcolor`` if in doubt.
        """
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        if (len(arg) < 3) and (self.lonarr is not None):
            arg = (self.lonarr, self.latarr) + arg
        colorbar = kwargs.pop("colorbar", None)
        kwargs.pop("fieldname", None)
        self._im = self._fill_contours(ax, *arg, **kwargs)
        if colorbar:
            self.colorbar(colorbar)

    def _fill_contours(self, ax, *arg, transform=None, **kwargs):
        """Call ``ax.contourf``, with a projected grid if it is in degrees."""
        transform = ccrs.PlateCarree() if transform is None else transform
        known = len(arg) in (3, 4) and np.ndim(arg[2]) == 2 and _in_degrees(transform)
        if not known or "transform_first" in kwargs:
            return ax.contourf(*arg, transform=transform, **kwargs)
        axes = _grid_axes(*arg[:3])
        if axes is None:
            return self._contour_cells(ax, transform, "contourf", *arg, **kwargs)
        x, y, data = self._project_grid(*axes, arg[2], ax, transform)
        return ax.contourf(x, y, data, *arg[3:], **kwargs)

    def _contour_cells(self, ax, transform, method, lon, lat, data, *arg, **kwargs):
        """Contour a curvilinear grid, cut where the map is cut.

        Parameters
        ----------
        ax : cartopy.mpl.geoaxes.GeoAxes
            The map axes.
        transform : cartopy.crs.CRS
            Coordinate system of *lon* and *lat*, in degrees.
        method : {"contour", "contourf"}
            What to draw.
        lon, lat, data : array_like
            The grid.
        *arg, **kwargs :
            Passed on to Matplotlib.

        Returns
        -------
        matplotlib.contour.ContourSet
        """
        lon, lat = _positions(lon, lat, data)
        lon, lat, data = _close_curvilinear(lon, lat, np.ma.masked_invalid(data))
        west = self._map_cut(ax, transform)
        # Exactly on the cut, a point may be projected to either side
        lon = np.clip(west + (lon - west) % 360, west + 1e-6, west + 360 - 1e-6)
        xy = ax.projection.transform_points(transform, lon, lat)[..., :2]
        xy[~np.isfinite(xy).all(axis=-1)] = np.nan
        split = _cell_range(lon) > 180
        if not self._is_cut(ax, transform, west):
            split[:] = False
        # Leave out cells beyond the map, and those that are stretched across it
        # because they are close to the point opposite its centre
        with np.errstate(invalid="ignore"):
            size = np.hypot(_cell_range(xy[..., 0]), _cell_range(xy[..., 1]))
            unwrapped = np.where(split, 0, _cell_range(lon))
            north = np.cos(np.radians(_cell_limits(abs(lat))[0]))
            true_size = 111e3 * np.hypot(unwrapped * north, _cell_range(lat))
            usable = ~split & (size <= 100 * true_size)
            inside = usable.copy()
            for k, limits in enumerate([ax.get_xlim(), ax.get_ylim()]):
                low, high = _cell_limits(xy[..., k])
                inside &= (low <= max(limits)) & (high >= min(limits))
        rows, columns = (np.flatnonzero(inside.any(axis=k)) for k in (1, 0))
        if rows.size:
            box = np.s_[rows[0] : rows[-1] + 2, columns[0] : columns[-1] + 2]
            cells = np.s_[rows[0] : rows[-1] + 1, columns[0] : columns[-1] + 1]
            if usable[cells].all():
                draw = getattr(Axes, method)
                return draw(
                    ax, xy[box][..., 0], xy[box][..., 1], data[box], *arg, **kwargs
                )
        mask = np.ma.getmaskarray(data).ravel()
        triangles = _cell_corners(inside)
        triangles = triangles[~mask[triangles].any(axis=1)]
        crossing = _cell_corners(split)
        crossing = crossing[~mask[crossing].any(axis=1)]
        values = np.ma.getdata(data).ravel().astype(float)
        points = np.stack([lon.ravel(), lat.ravel(), values], axis=-1)
        pieces = _split_triangles(points[crossing], west)
        x, y, _ = ax.projection.transform_points(
            transform, pieces[:, 0], pieces[:, 1]
        ).T
        first = len(values)
        extra = np.arange(first, first + len(pieces)).reshape(-1, 3)
        corners = np.concatenate([xy.reshape(-1, 2), np.stack([x, y], axis=-1)])
        values = np.concatenate([values, pieces[:, 2]])
        triangles = np.concatenate([triangles, extra])
        # Cells without an area occur e.g. where tripolar grids are folded
        a, b, c = np.moveaxis(corners[triangles], 1, 0)
        area = (b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0]
        triangles = triangles[np.isfinite(area) & (area != 0)]
        if not len(triangles):
            # Nothing on the map: draw nothing, but keep levels and colors
            nothing = np.ma.masked_all((2, 2))
            if not arg and np.ndim(kwargs.get("levels")) == 0:
                kwargs["levels"] = [0, 1]
            return getattr(Axes, method)(ax, nothing, *arg, **kwargs)
        used = np.zeros(len(values), dtype=bool)
        used[triangles] = True
        mesh = Triangulation(*corners[used].T, (np.cumsum(used) - 1)[triangles])
        kwargs.pop("corner_mask", None)
        return getattr(Axes, f"tri{method}")(ax, mesh, values[used], *arg, **kwargs)

    @staticmethod
    def _is_cut(ax, transform, west):
        """Return True if the two sides of the map's cut are apart."""
        sides = ax.projection.transform_points(
            transform, np.array([west + 1e-6, west + 360 - 1e-6]), np.full(2, 10.0)
        )[:, :2]
        return not np.hypot(*(sides[1] - sides[0])) < 1e4

    def contour(self, *arg, **kwargs):
        """Create a contour line plot on the map.

        Parameters
        ----------
        *arg :
            Passed to ``ax.contour``. If fewer than 3 positional args are
            given and ``self.lonarr`` is set, lon/lat arrays are prepended.
            If exactly 4 positional args are given, the fourth is used as
            contour levels.
        transform : cartopy.crs.CRS, optional
            Coordinate reference system. Defaults to ``ccrs.PlateCarree()``.
        colorbar : bool or str, optional
            If true, add a colorbar below the plot.
        clabel : bool or dict, optional
            If True or a dict, add contour labels. A dict is passed as keyword
            arguments to ``ax.clabel``. Defaults to None.
        **kwargs : dict
            Additional keyword arguments passed to ``ax.contour``.
        """
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        if (len(arg) < 3) and (self.lonarr is not None):
            arg = (self.lonarr, self.latarr) + arg
        if len(arg) == 4:
            kwargs["levels"] = arg[-1]
            arg = arg[:3]
        transform = kwargs.pop("transform", ccrs.PlateCarree())
        colorbar = kwargs.pop("colorbar", None)
        clabel = kwargs.pop("clabel", None)
        kwargs.pop("fieldname", None)
        if clabel is not None and clabel is not False:
            if np.ndim(arg[0]) == 2 and _in_degrees(transform):
                self._im = self._contour_cells(ax, transform, "contour", *arg, **kwargs)
            else:
                x, y, data = self._project_grid(*arg, ax, transform)
                self._im = ax.contour(x, y, data, **kwargs)
            clabel_kw = dict(clabel) if isinstance(clabel, dict) else {}
            clabel_kw.setdefault("inline", True)
            clabel_kw.setdefault("fmt", " {:.0f} ".format)
            clabel_kw.setdefault("fontsize", 4)
            ax.clabel(self._im, **clabel_kw)
        else:
            kwargs["transform"] = transform
            self._im = ax.contour(*arg, **kwargs)
        if colorbar:
            self.colorbar(colorbar)

    def _project_grid(self, lon, lat, data, ax, transform):
        """Return a grid in map coordinates, clipped to the map.

        Clipping comes first: a global grid has points that cannot be
        projected, which would break contours at every level.

        Parameters
        ----------
        lon, lat : array_like
            Coordinates in *transform*. Only 1-D ones are clipped.
        data : array_like
            2-D data, may be masked.
        ax : cartopy.mpl.geoaxes.GeoAxes
            The map axes.
        transform : cartopy.crs.CRS
            Coordinate system of *lon* and *lat*.

        Returns
        -------
        x, y : numpy.ndarray
            2-D map coordinates.
        data : numpy.ma.MaskedArray
            Data on the same grid, masked where it cannot be projected.
        """
        lon, lat = np.asarray(lon), np.asarray(lat)
        data = np.ma.asarray(data)  # keep the mask, if any
        if lon.ndim == 1:
            lon_min, lon_max, lat_min, lat_max = ax.get_extent(crs=transform)
            # Parallels may curve beyond the extent that Cartopy reports
            edge_lat = self._edge_latitudes(ax, transform)
            lat_min = min(lat_min, edge_lat.min(initial=lat_min))
            lat_max = max(lat_max, edge_lat.max(initial=lat_max))
            in_degrees = _in_degrees(transform)
            if in_degrees:
                lon, order = self._unwrap_longitudes(lon, ax, transform)
                west = self._map_cut(ax, transform)
                lon, data = _close_globe(lon, data[:, order], west)
            # Pad by at least one grid cell so that coarse grids still
            # reach the edges of the map.
            pad_lon = max((lon_max - lon_min) * 0.05, _spacing(lon))
            pad_lat = max((lat_max - lat_min) * 0.05, _spacing(lat))
            offset = lon - (lon_min - pad_lon)
            if in_degrees:
                offset = offset % 360
            width = lon_max - lon_min + 2 * pad_lon
            ilon = np.where((offset >= 0) & (offset <= width))[0]
            ilat = np.where((lat >= lat_min - pad_lat) & (lat <= lat_max + pad_lat))[0]
            data = data[np.ix_(ilat, ilon)]
            lon, lat = np.meshgrid(lon[ilon], lat[ilat])
        xyz = ax.projection.transform_points(transform, lon, lat)
        x, y = xyz[..., 0], xyz[..., 1]
        missing = ~(np.isfinite(x) & np.isfinite(y))
        if missing.any() and not missing.all():
            data = np.ma.masked_where(missing, data)
            x = np.where(missing, x[~missing][0], x)
            y = np.where(missing, y[~missing][0], y)
        return x, y, data

    @staticmethod
    def _edge_latitudes(ax, transform):
        """Return the y coordinates in *transform* along the edges of the map."""
        (x0, x1), (y0, y1) = ax.get_xlim(), ax.get_ylim()
        x, y = np.linspace(x0, x1, 101), np.linspace(y0, y1, 101)
        x = np.concatenate([x, x, np.full(101, x0), np.full(101, x1)])
        y = np.concatenate([np.full(101, y0), np.full(101, y1), y, y])
        lat = transform.transform_points(ax.projection, x, y)[:, 1]
        return lat[np.isfinite(lat)]

    @staticmethod
    def _map_cut(ax, transform):
        """Return the longitude in *transform* where the map is cut open."""
        centre = ax.projection.proj4_params.get("lon_0", 0)
        return centre - transform.proj4_params.get("lon_0", 0) - 180

    @staticmethod
    def _unwrap_longitudes(lon, ax, transform):
        """Shift 1-D longitudes to be continuous across the map.

        The map is cut 180 degrees from its central longitude. Longitudes on
        both sides of that cut, or given as 0..360 on a -180..180 map, would
        otherwise produce contour lines running straight across the map.

        Parameters
        ----------
        lon : numpy.ndarray
            1-D longitudes in degrees, in any 360 degree range.
        ax : cartopy.mpl.geoaxes.GeoAxes
            The map axes.
        transform : cartopy.crs.CRS
            Geographic coordinate system of *lon*.

        Returns
        -------
        lon : numpy.ndarray
            Increasing longitudes without duplicates, within 180 degrees of
            the central longitude.
        order : numpy.ndarray
            Column indices that put the data in the same order.
        """
        west = Projmap._map_cut(ax, transform)
        east = west + 360
        outside = (lon < west) | (lon > east)
        lon = np.where(outside, (lon - west) % 360 + west, lon)
        lon, order = np.unique(lon, return_index=True)
        # Exactly on the cut, a point may be projected to either side.
        return np.clip(lon, west + 1e-6, east - 1e-6), order

    def streamplot(self, uvel=None, vvel=None, lon=None, lat=None, **kwargs):
        """Create a streamline plot of a vector field on the map.

        Parameters
        ----------
        uvel : array_like
            Eastward velocity component.
        vvel : array_like
            Northward velocity component.
        lon : array_like, optional
            Longitude coordinates. Defaults to ``self.lonarr``.
        lat : array_like, optional
            Latitude coordinates. Defaults to ``self.latarr``.
        transform : cartopy.crs.CRS, optional
            Coordinate reference system. Defaults to ``ccrs.PlateCarree()``.
        colorbar : bool or str, optional
            If true, add a colorbar below the plot.
        **kwargs : dict
            Additional keyword arguments passed to ``ax.streamplot``.

        Notes
        -----
        Vectors in a system that is not in degrees are left to Cartopy.
        """
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        lon = self.lonarr if lon is None else lon
        lat = self.latarr if lat is None else lat
        transform = kwargs.pop("transform", ccrs.PlateCarree())
        colorbar = kwargs.pop("colorbar", None)
        kwargs.pop("fieldname", None)
        if _in_degrees(transform):
            arrays = {
                key: kwargs[key]
                for key in ["color", "linewidth"]
                if np.ndim(kwargs.get(key)) == 2
            }
            # Finer than the lines are apart, to follow curved parallels
            size = max(100, int(30 * np.max(kwargs.get("density", 1))))
            x, y, u, v, *gridded = self._regrid_vectors(
                ax, transform, (size, size), lon, lat, uvel, vvel, *arrays.values()
            )
            kwargs.update(zip(arrays, gridded, strict=True))
            # Not the method of GeoAxes, which would regrid once more
            stream = Axes.streamplot(ax, x, y, u, v, **kwargs)
        else:
            stream = ax.streamplot(lon, lat, uvel, vvel, transform=transform, **kwargs)
        # The lines, unlike the StreamplotSet, can be used for a colorbar.
        self._im = stream.lines
        if colorbar:
            self.colorbar(colorbar)

    def quiver(
        self,
        *arg: ArrayLike,
        key: float | dict | None = None,
        regrid_shape: int | tuple[int, int] | None = None,
        **kwargs,
    ) -> None:
        """Draw arrows of a vector field, such as currents or wind.

        Parameters
        ----------
        *arg :
            ``quiver([lon, lat,] U, V[, C], **kwargs)``. ``lon`` and ``lat`` can
            be omitted if they were set when creating the instance.
        U, V : array_like
            Eastward and northward components. Masked values and NaN are left out.
        C : array_like, optional
            Values that set the colors of the arrows.
        lon, lat : array_like, optional
            Positions of the arrows, or the 1-D axes of a grid if U is 2-D.
        key : float or dict, optional
            Add an arrow of this length above the map, to show the scale. Like
            the colorbar it may lie outside the figure; save the figure with
            ``bbox_inches="tight"`` to include it. A dict
            is passed as keyword arguments to ``ax.quiverkey``, e.g.
            ``dict(U=0.5, label="0.5 m/s")``.
        regrid_shape : int or tuple of int, optional
            Interpolate to a regular grid on the map with this many arrows along
            the shorter side, or ``(nx, ny)``. Use it to thin out dense data.
        transform : cartopy.crs.CRS, optional
            Coordinate reference system. Defaults to ``ccrs.PlateCarree()``.
            Vectors in a system that is not in degrees are left to Cartopy.
        colorbar : bool or str, optional
            If true, add a colorbar below the plot. Requires C.
        **kwargs : dict
            Additional keyword arguments passed to ``ax.quiver``.

        Raises
        ------
        TypeError
            If the number of positional arguments is wrong.
        ValueError
            If a colorbar is requested without C.
        """
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        if len(arg) in (2, 3) and self.lonarr is not None:
            arg = (self.lonarr, self.latarr) + arg
        if len(arg) not in (4, 5):
            raise TypeError("quiver() takes [lon, lat,] U, V[, C]")
        transform = kwargs.pop("transform", ccrs.PlateCarree())
        colorbar = kwargs.pop("colorbar", None)
        kwargs.pop("fieldname", None)
        if colorbar and len(arg) == 4:
            raise ValueError("Give quiver() a third array, C, to show in a colorbar")
        if _in_degrees(transform):
            if regrid_shape is not None:
                shape = self._map_shape(ax, regrid_shape)
                arg = self._regrid_vectors(ax, transform, shape, *arg)
            else:
                lon, lat = _positions(*arg[:3])
                x, y, _ = np.moveaxis(
                    ax.projection.transform_points(transform, lon, lat), -1, 0
                )
                u, v = _rotate_vectors(ax, transform, lon, lat, *arg[2:4])
                arg = (x, y, u, v, *arg[4:])
            # Arrows outside the map would affect the length of the others
            (x0, x1), (y0, y1) = ax.get_xlim(), ax.get_ylim()
            arg = [_filled(values).ravel() for values in arg]
            use = np.all(np.isfinite(arg), axis=0)
            use &= (arg[0] >= x0) & (arg[0] <= x1) & (arg[1] >= y0) & (arg[1] <= y1)
            arg = [values[use] for values in arg]
            transform = ax.projection
        elif regrid_shape is not None:
            kwargs["regrid_shape"] = regrid_shape
        arrows = ax.quiver(*arg, transform=transform, **kwargs)
        if len(arg) == 5:
            self._im = arrows
        if key is not None:
            key = dict(key) if isinstance(key, dict) else {"U": key}
            key = {"X": 0.95, "Y": 1.03, "labelpos": "W", **key}
            key.setdefault("label", f"{key['U']:g}")
            ax.add_artist(_QuiverKey(arrows, **key)).set_clip_on(False)
        if colorbar:
            self.colorbar(colorbar)

    @staticmethod
    def _map_shape(ax, shape):
        """Return ``(nx, ny)`` from the number of points along the shorter side."""
        if np.ndim(shape) > 0:
            return tuple(shape)
        width, height = np.ptp(ax.get_xlim()), np.ptp(ax.get_ylim())
        short = min(width, height)
        return round(shape * width / short), round(shape * height / short)

    def _regrid_vectors(self, ax, transform, shape, lon, lat, u, v, *fields):
        """Interpolate vectors to a regular grid in map coordinates.

        Parameters
        ----------
        ax : cartopy.mpl.geoaxes.GeoAxes
            The map axes.
        transform : cartopy.crs.CRS
            Coordinate system of *lon* and *lat*, in degrees.
        shape : tuple of int
            Number of points in the x and y directions.
        lon, lat : array_like
            Positions of the data, or the 1-D axes of a grid.
        u, v : array_like
            Eastward and northward components.
        *fields : array_like
            Other data on the same grid.

        Returns
        -------
        list of numpy.ndarray
            2-D x and y, followed by the masked u, v and fields. The vectors are
            relative to the axes of the map.
        """
        x, y = np.meshgrid(
            np.linspace(*ax.get_xlim(), shape[0]), np.linspace(*ax.get_ylim(), shape[1])
        )
        points = transform.transform_points(ax.projection, x, y)
        new_lon, new_lat = points[..., 0], points[..., 1]
        fields = [_filled(values) for values in (u, v, *fields)]
        axes = _grid_axes(lon, lat, u)
        if axes is not None:
            lon, order = self._unwrap_longitudes(axes[0], ax, transform)
            west = self._map_cut(ax, transform)
            columns = [_close_globe(lon, f[:, order], west) for f in fields]
            lon = columns[0][0]
            rows = np.argsort(axes[1])
            values = np.stack([np.ma.getdata(f)[rows] for _, f in columns], axis=-1)
            # The ends of the grid are a little off the cut, see _unwrap_longitudes
            new_lon = west + (new_lon - west) % 360
            for end in (lon[0], lon[-1]):
                new_lon = np.where(abs(new_lon - end) < 1e-4, end, new_lon)
            interpolate = RegularGridInterpolator(
                (axes[1][rows], lon), values, bounds_error=False
            )
            result = interpolate(np.stack([new_lat, new_lon], axis=-1))
        else:
            lon, lat = _positions(lon, lat, u)
            points = ax.projection.transform_points(transform, lon, lat)[..., :2]
            use = np.isfinite(points).all(axis=-1)
            values = np.stack([f[use] for f in fields], axis=-1)
            result = LinearNDInterpolator(points[use], values)(x, y)
        u, v, *fields = np.moveaxis(result, -1, 0)
        u, v = _rotate_vectors(ax, transform, new_lon, new_lat, u, v)
        return [x, y, *(np.ma.masked_invalid(f) for f in (u, v, *fields))]

    def tricontourf(self, *arg: ArrayLike, **kwargs) -> None:
        """Draw filled contours of scattered data, without a grid.

        The data are interpolated between neighbouring points. The whole area
        between the outermost points is filled, however far apart they are.

        Parameters
        ----------
        *arg :
            ``tricontourf([lon, lat,] C[, levels], **kwargs)``. ``lon`` and
            ``lat`` can be omitted if they were set when creating the instance;
            give levels as a keyword then.
        lon, lat, C : array_like
            Positions and values, of the same shape. Masked values and NaN are
            left out.
        transform : cartopy.crs.CRS, optional
            Coordinate reference system. Defaults to ``ccrs.PlateCarree()``.
        colorbar : bool or str, optional
            If true, add a colorbar below the plot.
        **kwargs : dict
            Additional keyword arguments passed to ``ax.tricontourf``.

        Raises
        ------
        ValueError
            If there are fewer than three points with data.
        """
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        if len(arg) < 3 and self.lonarr is not None:
            arg = (self.lonarr, self.latarr) + arg
        transform = kwargs.pop("transform", ccrs.PlateCarree())
        colorbar = kwargs.pop("colorbar", None)
        kwargs.pop("fieldname", None)
        lon, lat, data = (_filled(values).ravel() for values in arg[:3])
        x, y, _ = ax.projection.transform_points(transform, lon, lat).T
        use = np.isfinite(x) & np.isfinite(y) & np.isfinite(data)
        if use.sum() < 3:
            raise ValueError("tricontourf() needs at least three points with data")
        self._im = ax.tricontourf(x[use], y[use], data[use], *arg[3:], **kwargs)
        if colorbar:
            self.colorbar(colorbar)

    def hist2d(
        self,
        lon: ArrayLike,
        lat: ArrayLike,
        bins: int | tuple = 50,
        weights: ArrayLike | None = None,
        **kwargs,
    ) -> None:
        """Draw the number of points in each cell of a longitude-latitude grid.

        Empty cells are left out.

        Parameters
        ----------
        lon, lat : array_like
            Positions in degrees, of any shape, e.g. trajectories. NaN is ignored.
        bins : int or tuple, optional
            Number of cells across the map, or a pair for longitude and latitude.
            Each of the pair is a number or an array of cell edges. Defaults to 50.
        weights : array_like, optional
            Add up these values, of the same shape as *lon*, instead of counting.
        density : bool, optional
            Show the share of points per square degree instead of counts.
        colorbar : bool or str, optional
            If true, add a colorbar below the plot.
        **kwargs : dict
            Additional keyword arguments passed to ``pcolor``.
        """
        ax = kwargs["ax"] = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        density = kwargs.pop("density", False)
        # Longitudes relative to the centre are continuous across the map
        centre = ax.projection.proj4_params.get("lon_0", 0)
        relative = ccrs.PlateCarree(central_longitude=centre)
        west, east, south, north = ax.get_extent(crs=relative)
        edge_lat = self._edge_latitudes(ax, relative)
        limits = [
            [centre + west, centre + east],
            [min([south, *edge_lat]), max([north, *edge_lat])],
        ]
        pair = tuple(bins) if isinstance(bins, tuple | list) else (bins, bins)
        first = limits[0][0] if np.ndim(pair[0]) == 0 else np.min(pair[0])
        lon, lat = _filled(lon).ravel(), _filled(lat).ravel()
        use = np.isfinite(lon) & np.isfinite(lat)
        lon, lat = first + (lon[use] - first) % 360, lat[use]
        if weights is not None:
            weights = _filled(weights).ravel()[use]
        count, lon_edges, lat_edges = np.histogram2d(lon, lat, pair, limits)
        total = count
        if weights is not None or density:
            total, _, _ = np.histogram2d(
                lon, lat, pair, limits, density=density, weights=weights
            )
        total = np.ma.masked_where(count == 0, total)
        self.pcolor(lon_edges, lat_edges, total.T, **kwargs)

    def colorbar(self, *args, **kwargs):
        """Add a horizontal colorbar below the current map axes.

        The colorbar position is updated automatically on figure resize events.

        Parameters
        ----------
        *args :
            Currently unused.
        ax : int or matplotlib.axes.Axes, optional
            Subplot index or axis object.
        **kwargs : dict
            Currently unused.
        """
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        cax = self.cax = self.fig.add_axes([0, 0, 0.1, 0.1])
        self._cb = self.fig.colorbar(
            self._im,
            cax=cax,
            orientation="horizontal",
            ticklocation="auto",
            fraction=40,
        )

        def place_colorbar():
            ax.apply_aspect()  # the map's true position, also before drawing
            posn = ax.get_position()
            cax.set_position([posn.x0, posn.y0 - 0.045, posn.width, 0.035])

        def resize_colorbar(event):
            place_colorbar()
            event.canvas.draw_idle()

        place_colorbar()

        self.fig.canvas.mpl_connect("resize_event", resize_colorbar)

    def scatter(self, lonvec, latvec, *args, **kwargs):
        """Plot scattered points on the map.

        Parameters
        ----------
        lonvec : array_like
            Longitude coordinates of the points.
        latvec : array_like
            Latitude coordinates of the points.
        *args :
            Positional args: first is ``s`` (marker size), second is ``c``
            (color array).
        transform : cartopy.crs.CRS, optional
            Coordinate reference system. Defaults to ``ccrs.PlateCarree()``.
        colorbar : bool or str, optional
            If true, add a colorbar below the plot.
        **kwargs : dict
            Additional keyword arguments passed to ``ax.scatter``.
        """
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        if len(args) > 0:
            kwargs["s"] = args[0]
        if len(args) > 1:
            kwargs["c"] = args[1]
        kwargs["transform"] = kwargs.get("transform", ccrs.PlateCarree())
        colorbar = kwargs.pop("colorbar", None)
        kwargs.pop("fieldname", None)
        self._im = ax.scatter(lonvec, latvec, **kwargs)
        if colorbar:
            self.colorbar(colorbar)

    def text(self, *args, **kwargs):
        """Add a text annotation to the map.

        Parameters
        ----------
        *args :
            Either a single string (placed in the top-right corner of the map
            extent) or three values ``(lon, lat, text)``.
        transform : cartopy.crs.CRS, optional
            Coordinate reference system. Defaults to ``ccrs.Geodetic()``.
        **kwargs : dict
            Additional keyword arguments passed to ``ax.text``.
        """
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        kwargs["transform"] = kwargs.get("transform", ccrs.Geodetic())
        fontsize = kwargs.pop("fontsize", self.fontsize)

        if len(args) == 1:
            lat = self.lat1 + (self.lat2 - self.lat1) * 0.9
            lon = self.lon1 + (self.lon2 - self.lon1) * 0.99
            text = args[0]
            if "horizontalalignment" not in kwargs:
                kwargs.setdefault("ha", "right")
        elif len(args) == 3:
            lon, lat, text = args
        else:
            raise TypeError(f"text() takes 1 or 3 positional arguments, got {len(args)}")
        ax.text(lon, lat, text, fontsize=fontsize, **kwargs)

    def rectangle(self, lon1, lat1, lon2, lat2, step=100, shade=None, **kwargs):
        """Draw a projection-correct rectangle on the map.

        Parameters
        ----------
        lon1 : float
            Western longitude of the rectangle.
        lat1 : float
            Southern latitude of the rectangle.
        lon2 : float
            Eastern longitude of the rectangle.
        lat2 : float
            Northern latitude of the rectangle.
        step : int, optional
            Number of points used to approximate each edge. Defaults to 100.
        shade : str or None, optional
            If provided, fill the rectangle interior with this color at
            50% opacity.
        transform : cartopy.crs.CRS, optional
            Coordinate reference system. Defaults to ``ccrs.Geodetic()``.
        c, color, edgecolor : str, optional
            Line color. Defaults to ``"0.5"``.
        **kwargs : dict
            Additional keyword arguments passed to ``ax.plot``.
        """
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        kwargs["transform"] = kwargs.get("transform", ccrs.Geodetic())
        color = "0.5"
        for key in ["c", "color", "edgecolor"]:
            color = kwargs.pop(key, color)
        kwargs["color"] = color
        latlist = []
        lonlist = []

        def line(lons, lats):
            ax.plot(lons, lats, **kwargs)
            latlist.append(lats)
            lonlist.append(lons)

        line([lon1] * step, np.linspace(lat1, lat2, step))
        line(np.linspace(lon1, lon2, step), [lat1] * step)
        line([lon2] * step, np.linspace(lat2, lat1, step))
        line(np.linspace(lon2, lon1, step), [lat2] * step)
        if shade is not None:
            lonlats = np.vstack((np.hstack(lonlist), np.hstack(latlist))).T
            p = plt.Polygon(
                lonlats,
                facecolor=shade,
                edgecolor=color,
                alpha=0.5,
                linewidth=1,
                transform=kwargs["transform"],
            )
            ax.add_patch(p)

    def add_tiles(self, zoom=8, tile_source=None, **kwargs):
        """Add a tile image (default OSM) to the map.

        Parameters
        ----------
        zoom : int, optional
            Tile zoom level. Higher values give more detail but are slower.
            Typical ranges: 5-9 for large regions, 10-15 for small regions.
            Defaults to 8.
        tile_source : cartopy img_tiles object, optional
            Tile source to use. Defaults to ``cimgt.OSM(cache=True)``.
            Examples: ``cimgt.GoogleTiles()``, ``cimgt.Stamen('terrain')``.
        **kwargs : dict
            Additional keyword arguments forwarded to ``_get_or_create_axis``.
        """
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        if tile_source is None:
            tile_source = cimgt.OSM(cache=True)
        ax.add_image(tile_source, zoom)

    def plot(self, lons, lats, **kwargs):
        """Draw a projection-correct line on the map.

        Parameters
        ----------
        lons : array_like
            Longitude coordinates of the line.
        lats : array_like
            Latitude coordinates of the line.
        transform : cartopy.crs.CRS, optional
            Coordinate reference system. Defaults to ``ccrs.Geodetic()``.
        c, color : str, optional
            Line color. Defaults to ``"0.5"``.
        **kwargs : dict
            Additional keyword arguments passed to ``ax.plot``.
        """
        ax = self._get_or_create_axis(ax=kwargs.pop("ax", None))
        kwargs["transform"] = kwargs.get("transform", ccrs.Geodetic())
        if "color" not in kwargs:
            kwargs.setdefault("c", "0.5")
        ax.plot(lons, lats, **kwargs)
