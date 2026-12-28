"""Configuration management for the projmap package.

This module handles loading and managing configuration settings using
Dynaconf. Settings are loaded from multiple locations in order of
increasing priority:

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
settings : Dynaconf
    The Dynaconf settings object with loaded configuration.
"""

import os
import pathlib
import tomllib

from dynaconf import Dynaconf

USER_DIR = pathlib.Path("~/.config/projmap").expanduser()
GLOB_DIR = pathlib.Path("/etc/projmap/")
CURR_DIR = pathlib.Path("./").absolute()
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

if not any(p.exists() for p in settings_files if p.suffix == ".toml" and not p.name.startswith(".")):
    import warnings
    warnings.warn(
        "No projmap projmap_settings.toml found. Run projmap.init() to create one in the current directory.",
        UserWarning,
        stacklevel=2,
    )

# Absolute paths, in increasing priority.  A bare "projmap_settings.toml"
# would make Dynaconf search the invoked script's directory and its parents
# before the cwd, and use the first file it finds there instead.
settings = Dynaconf(
    merge_enabled=False,
    envvar_prefix="PROJMAP",
    # DEBUG_LEVEL_FOR_DYNACONF="DEBUG",
    settings_files=[str(p) for p in settings_files],
    environments=True,
    env="default",
    default_env="default",
    # load_dotenv=True,
)


def available_regions():
    """Return the region names defined in the loaded settings files.

    Returns
    -------
    set of str
        Lower-case top-level table names (Dynaconf environments) of every
        existing ``.toml`` file in ``settings_files``.
    """
    regions = set()
    for path in settings_files:
        if path.suffix != ".toml" or not path.exists():
            continue
        with open(path, "rb") as f:
            regions.update(key.lower() for key in tomllib.load(f))
    return regions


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
    regions = available_regions()
    if new_env.lower() != "default" and new_env.lower() not in regions:
        files = [str(p) for p in settings_files if p.suffix == ".toml" and p.exists()]
        raise ValueError(
            f"Region {new_env!r} is not defined in any projmap settings file "
            f"({', '.join(files) or 'none found'}).  "
            f"Available regions: {', '.join(sorted(regions - {'default'}))}"
        )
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
    shadowed = {}
    for path in settings_files:
        if path.suffix != ".toml" or not path.exists():
            continue
        with open(path, "rb") as f:
            tables = {key.lower(): val for key, val in tomllib.load(f).items()}
        own = tables.get(region.lower(), {})
        defaults = {key.lower() for key in tables.get("default", {})}
        # (value, True if a [default] loaded later has replaced it)
        shadowed = {
            key: (value, lost or key.lower() in defaults)
            for key, (value, lost) in shadowed.items()
        }
        shadowed.update({key: (value, False) for key, value in own.items()})
    for key, (value, lost) in shadowed.items():
        if lost and f"PROJMAP_{key.upper()}" not in os.environ:
            settings.set(key, value)
