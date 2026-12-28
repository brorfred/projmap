"""Configuration management for the projmap package.

This module handles loading and managing configuration settings using
Dynaconf. The template shipped with the package (``TEMPLATE``) gives the
defaults. It is followed by these files, in order of increasing priority
(missing files are skipped):

1. Global settings (/etc/projmap/projmap_settings.toml)
2. User settings (~/.config/projmap/projmap_settings.toml)
3. Current directory settings (./projmap_settings.toml)
4. Environment variable specified file (PROJMAP_SETTINGS_FILE_FOR_DYNACONF)

Attributes
----------
ENV : str
    Default environment name.
USER_DIR : pathlib.Path
    Path to user configuration directory.
GLOB_DIR : pathlib.Path
    Path to global configuration directory.
CURR_DIR : pathlib.Path
    Path to current working directory.
TEMPLATE : pathlib.Path
    The commented settings file shipped with the package.
settings_files : list of pathlib.Path
    Every settings file checked, in loading order (after ``TEMPLATE``).
settings : Dynaconf
    The Dynaconf settings object with loaded configuration.
"""

import os
import pathlib
import tomllib
import warnings

from dynaconf import Dynaconf

USER_DIR = pathlib.Path("~/.config/projmap").expanduser()
GLOB_DIR = pathlib.Path("/etc/projmap/")
CURR_DIR = pathlib.Path("./").absolute()
TEMPLATE = pathlib.Path(__file__).with_name("settings_template.toml")
settings_files = [
    GLOB_DIR / "projmap_settings.toml",
    GLOB_DIR / ".secrets.toml",
    USER_DIR / "projmap_settings.toml",
    USER_DIR / ".secrets.toml",
    CURR_DIR / "projmap_settings.toml",
    CURR_DIR / ".secrets.toml",
]
extra_file = os.getenv("PROJMAP_SETTINGS_FILE_FOR_DYNACONF")
if extra_file:
    settings_files.append(pathlib.Path(extra_file).absolute())

# Absolute paths, in increasing priority.  A bare "projmap_settings.toml"
# would make Dynaconf search the invoked script's directory and its parents
# before the cwd, and use the first file it finds there instead.
settings = Dynaconf(
    merge_enabled=False,
    envvar_prefix="PROJMAP",
    # DEBUG_LEVEL_FOR_DYNACONF="DEBUG",
    settings_files=[str(p) for p in [TEMPLATE, *settings_files]],
    environments=True,
    env="default",
    default_env="default",
    # load_dotenv=True,
)


#: Keys projmap reads from a region's table.
KNOWN_KEYS = frozenset(
    {
        "description",
        "projection",
        "lon0",
        "lon1",
        "lon2",
        "lat0",
        "lat1",
        "lat2",
        "fontsize",
        "locations",
        "merid",
        "paral",
        "style",
        "extra_keys",
    }
)
#: Keys of the ``[region.style]`` table.
KNOWN_STYLE_KEYS = frozenset(
    {
        "landface",
        "landedge",
        "landwidth",
        "landresolution",
        "landzorder",
        "oceancolor",
        "rivercolor",
        "statecolor",
        "eezcolor",
        "eezwidth",
        "dynaconf_merge",
    }
)
#: Keys of each entry in ``locations``.
KNOWN_LOCATION_KEYS = frozenset({"name", "lon", "lat", "color", "ha", "va"})

# Regions that Map() has already checked in this process.
_checked = set()


def read_settings_files(secrets=False):
    """Read the settings files without combining them.

    Parameters
    ----------
    secrets : bool, optional
        Include the ``.secrets.toml`` files. Defaults to False.

    Returns
    -------
    list of tuple
        ``(path, tables)`` for ``TEMPLATE`` and every existing file, in
        loading order. *tables* maps region names, as written, to dicts.
    """
    contents = []
    for path in [TEMPLATE, *settings_files]:
        if path.suffix != ".toml" or not path.exists():
            continue
        if path.name == ".secrets.toml" and not secrets:
            continue
        with open(path, "rb") as f:
            tables = tomllib.load(f)
        contents.append(
            (path, {key: val for key, val in tables.items() if isinstance(val, dict)})
        )
    return contents


def _region_tables(region, secrets=False):
    """Return ``(path, table)`` for every file that defines *region*."""
    return [
        (path, table)
        for path, tables in read_settings_files(secrets)
        for name, table in tables.items()
        if name.lower() == region.lower()
    ]


def default_style():
    """Return the default style: ``[default.style]`` of all files combined.

    The files are read directly, since Dynaconf keeps only the last table and
    caches ``settings.from_env("default")`` until the end of the process.

    Returns
    -------
    dict
        Style keys and values. The template makes it complete enough to draw.
    """
    style = {}
    for _, table in _region_tables("default", secrets=True):
        style.update(table.get("style", {}))
    return style


def available_regions():
    """Return the region names defined in the settings files.

    Returns
    -------
    set of str
        Lower-case top-level table names (Dynaconf environments) of
        ``TEMPLATE`` and every existing file in ``settings_files``.
    """
    return {
        name.lower()
        for _, tables in read_settings_files(secrets=True)
        for name in tables
    }


def _require_region(region):
    """Raise ValueError if no settings file defines *region*."""
    regions = available_regions()
    if region.lower() not in regions:
        files = [str(path) for path in settings_files if path.exists()]
        raise ValueError(
            f"Region {region!r} is not defined in any projmap settings file "
            f"({', '.join(files) or 'none found, projmap.init() creates one'}).  "
            f"Available regions: {', '.join(sorted(regions - {'default'}))}"
        )


def change_env(new_env):
    """Change the active Dynaconf environment.

    Parameters
    ----------
    new_env : str
        The region (environment) name to switch to, e.g. ``"gog"``.

    Raises
    ------
    ValueError
        If no loaded settings file defines *new_env*.  Dynaconf would
        otherwise silently fall back to ``[default]``.
    """
    _require_region(new_env)
    settings.setenv(new_env)
    settings.reload()
    _restore_region_settings(new_env)


def _restore_region_settings(region):
    """Let the region's own settings win over ``[default]`` in any file.

    Dynaconf loads ``[default]`` and the region file by file, so that
    ``[default]`` in a project file would replace the values of a region
    defined in the user's file.

    Parameters
    ----------
    region : str
        Name of the active region, in any case.
    """
    if region.lower() == "default":
        return
    own = dict(_region_tables(region, secrets=True))
    defaults = dict(_region_tables("default", secrets=True))
    shadowed = {}
    for path in [TEMPLATE, *settings_files]:
        replaced = {key.lower() for key in defaults.get(path, {})}
        # (value, True if a [default] loaded later has replaced it)
        shadowed = {
            key: (value, lost or key.lower() in replaced)
            for key, (value, lost) in shadowed.items()
        }
        shadowed.update({key: (val, False) for key, val in own.get(path, {}).items()})
    for key, (value, lost) in shadowed.items():
        if lost and f"PROJMAP_{key.upper()}" not in os.environ:
            settings.set(key, value)


def check_settings(region: str | None = None, *, warn: bool = True) -> list[str]:
    """Find settings that projmap does not use.

    A misspelt key does nothing, silently, because the value from
    ``[default]`` is used instead. ``Map()`` runs this check on ``[default]``
    and its own region, once per region and process.

    Keys that your own scripts read can be listed in ``extra_keys``, in the
    region or, for all regions, in ``[default]``.

    Parameters
    ----------
    region : str, optional
        Region to check. Defaults to all regions, including ``[default]``.
    warn : bool, optional
        Issue one warning per region with unused keys. Defaults to True.

    Returns
    -------
    list of str
        The unused keys, e.g. ``"nwa.lon3"`` or ``"nwa.style.landcolor"``.

    Raises
    ------
    ValueError
        If no settings file defines *region*.

    Warns
    -----
    UserWarning
        For each region with unused keys, if *warn* is True.
    """
    if region is not None:
        _require_region(region)
    return _check_settings(region, warn=warn, stacklevel=3)


def check_once(region, stacklevel=2):
    """Run `check_settings` on ``[default]`` and *region* if not done before.

    Parameters
    ----------
    region : str
        Name of the region, in any case.
    stacklevel : int, optional
        Which caller the warning points at, as in `warnings.warn`.
    """
    for name in ["default", region.lower()]:
        if name not in _checked:
            _checked.add(name)
            _check_settings(name, warn=True, stacklevel=stacklevel + 1)


def _check_settings(region, warn, stacklevel):
    """Do the work of `check_settings`."""
    extra = {
        key.lower()
        for _, table in _region_tables("default")
        for key in table.get("extra_keys", [])
    }
    unused = {}  # region -> keys, ordered and without duplicates
    for _, tables in read_settings_files():
        for name, table in tables.items():
            if region is not None and name.lower() != region.lower():
                continue
            own = extra | {
                key.lower()
                for _, other in _region_tables(name)
                for key in other.get("extra_keys", [])
            }
            found = [key for key in table if key.lower() not in KNOWN_KEYS | own]
            found += [
                f"style.{key}"
                for key in table.get("style", {})
                if key.lower() not in KNOWN_STYLE_KEYS | own
            ]
            found += [
                f"locations.{key}"
                for location in table.get("locations", [])
                for key in location
                if key.lower() not in KNOWN_LOCATION_KEYS | own
            ]
            if found:
                unused.setdefault(name, {}).update(dict.fromkeys(found))
    if warn:
        for name, keys in unused.items():
            warnings.warn(
                f"projmap does not use these settings of region [{name}]: "
                f"{', '.join(keys)}.  Are they misspelt or left over from an old "
                f"version?  If your own code reads them, list them in extra_keys.",
                UserWarning,
                stacklevel=stacklevel,
            )
    return [f"{name}.{key}" for name, keys in unused.items() for key in keys]
