"""Simplify the creation of maps with Cartopy.

Projmap sets up projections and domains for areas often used in a project.
These *regions* are defined in ``projmap_settings.toml`` files, see
``projmap.config`` for where they are searched for.

>>> import projmap
>>> projmap.init()  # create a skeleton settings file
>>> projmap.show_regions()  # list all available regions
>>> mp = projmap.Map("nwa")
>>> mp.nice()  # land, ocean and borders
"""

import tomllib
from importlib.metadata import PackageNotFoundError, version

from . import config
from .cartomap import Projmap
from .cartomap import Projmap as Map

try:
    __version__ = version("projmap")
except PackageNotFoundError:
    __version__ = "unknown"

settings = config.settings


def _load_toml_regions():
    """Collect the regions of all settings files.

    Files are read in increasing priority and combined key by key, as
    Dynaconf does. ``.secrets.toml`` files are left out since the result is
    meant to be printed.

    Returns
    -------
    dict
        Lower-case region name -> (name, settings dict, list of source Paths).
    """
    regions = {}
    for cfg_file in config.settings_files:
        if cfg_file.name == ".secrets.toml" or not cfg_file.exists():
            continue
        with open(cfg_file, "rb") as f:
            data = tomllib.load(f)
        for name, values in data.items():
            if not isinstance(values, dict):
                continue
            _, old, files = regions.get(name.lower(), (name, {}, []))
            regions[name.lower()] = (name, {**old, **values}, [*files, cfg_file])
    return regions


_SKELETON_SETTINGS = """\
[default]
description = "Global Robinson projection"
projection = "robinson"
lon1 = -180
lon2 = 179
lat1 = -80
lat2 = 80
lat0 = 0
lon0 = 0
merid = []
paral = []
fontsize = "small"
[default.style]
    landedge = "0.4"
    landface = "0.6"
    landwidth = 0.2
    landresolution = "50m"
    rivercolor = "dodgerblue"
    statecolor = "olivedrab"
    oceancolor = "0.8"

[nwa]
description = "North West Atlantic"
projection = "lcc"
lon1 = -95
lon2 = -50
lat1 = 10
lat2 = 50
lat0 = 44
lon0 = -68
merid = [-90, -80, -70, -60]
paral = [20, 30, 40, 50, 60]

[korea]
description = "Korean Peninsula and surrounding waters"
projection = "lcc"
lon1 = 118
lon2 = 130
lat1 = 28
lat2 = 41
lat0 = 30
lon0 = 124
merid = [120, 125, 130]
paral = [30, 35, 40]

[antarctic]
description = "Antarctic region"
projection = "south_stereo"
lon1 = -180
lon2 = 180
lat1 = -90
lat2 = -40
merid = []
paral = []
"""


def init(path="projmap_settings.toml", overwrite=False):
    """Create a skeleton projmap_settings.toml in the current directory.

    Parameters
    ----------
    path : str, optional
        Output file path. Defaults to ``"projmap_settings.toml"``.
    overwrite : bool, optional
        Overwrite an existing file. Defaults to False.
    """
    import pathlib

    target = pathlib.Path(path)
    if target.exists() and not overwrite:
        print(f"{target} already exists. Use overwrite=True to replace it.")
        return
    target.write_text(_SKELETON_SETTINGS)
    print(f"Created {target.resolve()}")


def show_regions():
    """Print all available regions and their descriptions.

    Settings files are searched in this order:

    1. ``/etc/projmap/projmap_settings.toml``
    2. ``~/.config/projmap/projmap_settings.toml``
    3. ``./projmap_settings.toml``
    4. Path in ``PROJMAP_SETTINGS_FILE_FOR_DYNACONF``
    """
    by_file = {}
    for name, values, files in _load_toml_regions().values():
        desc = values.get("description", "")
        by_file.setdefault(files[-1], []).append((name, desc))
    for src, items in by_file.items():
        print(f"\nRegions in {src}:")
        for region, desc in items:
            print(f"   {region:<20} {desc}")


def show_region(region):
    """Print all settings for a specific region.

    Parameters
    ----------
    region : str
        Region name as defined in a projmap_settings.toml file.
    """
    regions = _load_toml_regions()
    if region.lower() not in regions:
        print(f"Region '{region}' not found.")
        return
    name, values, files = regions[region.lower()]
    sources = ", ".join(str(path) for path in files)
    print(f"\nSettings for region '{name}' (from {sources}):\n")
    for key, val in values.items():
        print(f"   {key:<20} {val}")
