"""Exclusive economic zones (EEZs) from Marine Regions.

The data are downloaded from the web service of the Flanders Marine Institute
(VLIZ) the first time they are needed, and kept with Cartopy's other map data.
They are licensed under CC-BY 4.0. Cite them, e.g. in figure captions, as
``CITATION``. They have no legal value and are not meant for navigation.
"""

import difflib
import functools
import gzip
import json
import pathlib
import urllib.parse
import urllib.request
import warnings
import zlib

import cartopy
import shapely
import shapely.geometry as sgeom
from cartopy.io import DownloadWarning

URL = "https://geo.vliz.be/geoserver/MarineRegions/wfs"
CITATION = (
    "Flanders Marine Institute (2023). Maritime Boundaries Geodatabase: Maritime "
    "Boundaries and Exclusive Economic Zones (200NM), version 12. Available online "
    "at https://www.marineregions.org/. https://doi.org/10.14284/632"
)

#: Tolerance in degrees (about 100 m) when simplifying the shapes. It makes
#: drawing some 20 times faster.
TOLERANCE = 0.001

# Baselines follow the coast. Keep the types ending in "(land)": they are lines at
# sea that are unsettled because the ownership of the land is.
_BOUNDARY_FILTER = "line_type NOT LIKE '%baseline%'"


def cache_dir():
    """Return the directory where downloaded data are kept.

    Returns
    -------
    pathlib.Path
        ``marine_regions`` in Cartopy's ``data_dir``. Delete it to download the
        data again.
    """
    return pathlib.Path(cartopy.config["data_dir"]) / "marine_regions"


def _download(layer, **params):
    """Return the features of a Marine Regions layer as a list of dicts."""
    query = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": f"MarineRegions:{layer}",
        "outputFormat": "application/json",
        **params,
    }
    url = f"{URL}?{urllib.parse.urlencode(query)}"
    warnings.warn(f"Downloading EEZ data from {URL}", DownloadWarning, stacklevel=2)
    request = urllib.request.Request(url, headers={"Accept-Encoding": "gzip"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            data = response.read()
        if data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        # The server reports errors as XML, with status 200
        return json.loads(data)["features"]
    except (OSError, EOFError, zlib.error, ValueError, KeyError) as err:
        raise ConnectionError(
            f"Could not download EEZ data from {URL} ({err}).  The data are needed "
            f"once; after that they are read from {cache_dir()}."
        ) from err


def _simplify(feature):
    """Return a GeoJSON feature with fewer points."""
    geometry = sgeom.shape(feature["geometry"])
    if geometry.geom_type.endswith("LineString"):
        # Some lines contain the same stretch twice and would look thicker
        geometry = shapely.line_merge(shapely.unary_union(geometry))
    return {**feature, "geometry": sgeom.mapping(geometry.simplify(TOLERANCE))}


def _load(name, layer, **params):
    """Return features from the file *name*, downloading them if necessary."""
    path = cache_dir() / name
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))["features"]
    features = [
        _simplify(feature) if feature.get("geometry") else feature
        for feature in _download(layer, **params)
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    # Rename when complete: an interrupted run must not leave half a file
    partial = path.with_name(path.name + ".partial")
    content = {"type": "FeatureCollection", "features": features}
    partial.write_text(json.dumps(content), encoding="utf-8")
    partial.replace(path)
    return features


@functools.lru_cache(maxsize=1)
def boundaries():
    """Return the EEZ boundaries of the world.

    Returns
    -------
    settled : list of shapely geometries
        Boundaries from treaties and court rulings, 200 nautical mile limits
        and median lines.
    unsettled : list of shapely geometries
        Unsettled boundaries, including those around disputed islands, and the
        limits of joint regimes.
    """
    settled, unsettled = [], []
    for feature in _load(
        "eez_boundaries.geojson",
        "eez_boundaries",
        propertyName="line_id,line_type,the_geom",
        cql_filter=_BOUNDARY_FILTER,
    ):
        kind = feature["properties"]["line_type"]
        is_unsettled = kind.startswith("Unsettled") or kind == "Joint regime"
        geometry = sgeom.shape(feature["geometry"])
        (unsettled if is_unsettled else settled).append(geometry)
    return settled, unsettled


def _zone_index():
    """Return the properties of all zones, without their geometries."""
    numbers = "123"
    names = ["mrgid", "geoname", "pol_type"]
    names += [f"{key}{n}" for key in ("territory", "iso_ter") for n in numbers]
    features = _load("eez_index.json", "eez", propertyName=",".join(names))
    return [feature["properties"] for feature in features]


def _territories(zone):
    """Return the names and ISO codes that a zone can be found by."""
    keys = [f"{key}{n}" for key in ("territory", "iso_ter") for n in "123"]
    return {zone[key].lower() for key in keys if zone.get(key)}


def countries():
    """Return the names that `zones` accepts, besides three-letter ISO codes.

    Returns
    -------
    list of str
        Names of countries and overseas territories, sorted.
    """
    keys = ["territory1", "territory2", "territory3"]
    return sorted({zone[key] for zone in _zone_index() for key in keys if zone[key]})


@functools.lru_cache(maxsize=64)
def _zone_geometry(mrgid):
    """Return the area of one zone."""
    features = _load(f"eez_{mrgid}.geojson", "eez", cql_filter=f"mrgid={mrgid}")
    return sgeom.shape(features[0]["geometry"])


def zones(names):
    """Return the EEZs of countries or territories.

    Parameters
    ----------
    names : str or list of str
        Names as given by `countries`, or three-letter ISO codes, in any case.
        Overseas territories have their own names: ``"France"`` is only the
        zone of metropolitan France.

    Returns
    -------
    settled : list of shapely geometries
        The zones of the countries.
    unsettled : list of shapely geometries
        Areas that they share with, or that are also claimed by, others.

    Raises
    ------
    ValueError
        If a name is unknown.
    """
    index = _zone_index()
    wanted = {}  # by mrgid, since two countries may share an area
    for name in [names] if isinstance(names, str) else names:
        found = {z["mrgid"]: z for z in index if name.lower() in _territories(z)}
        if not found:
            known = {country.lower(): country for country in countries()}
            close = difflib.get_close_matches(name.lower(), known)
            hint = ""
            if close:
                hint = f"Did you mean {', '.join(known[c] for c in close)}?  "
            raise ValueError(
                f"No EEZ for {name!r}.  {hint}projmap.eez.countries() lists all names."
            )
        wanted.update(found)
    settled, unsettled = [], []
    for mrgid, zone in wanted.items():
        shapes = settled if zone["pol_type"] == "200NM" else unsettled
        shapes.append(_zone_geometry(mrgid))
    return settled, unsettled
