"""Simplify the creation of maps with Cartopy.

Projmap sets up projections and domains for areas often used in a project.
These *regions* are defined in ``projmap_settings.toml`` files, see
``projmap.config`` for where they are searched for.

>>> import projmap
>>> projmap.init()  # create a settings file to change
>>> projmap.show_regions()  # list all available regions
>>> mp = projmap.Map("nwa")
>>> mp.nice()  # land, ocean and borders
"""

from importlib.metadata import PackageNotFoundError, version

from . import config, eez
from .cartomap import Projmap
from .cartomap import Projmap as Map
from .config import check_settings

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
    for path, tables in config.read_settings_files():
        for name, values in tables.items():
            _, old, files = regions.get(name.lower(), (name, {}, []))
            regions[name.lower()] = (name, {**old, **values}, [*files, path])
    return regions


def init(path="projmap_settings.toml", overwrite=False):
    """Create a commented projmap_settings.toml in the current directory.

    The file is a copy of the built-in settings, for you to change.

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
    target.write_text(config.TEMPLATE.read_text())
    print(f"Created {target.resolve()}")


def show_regions():
    """Print all available regions and their descriptions.

    The built-in regions come first, followed by those in these files:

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
