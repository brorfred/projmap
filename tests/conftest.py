"""Shared fixtures.

``projmap.config`` resolves its settings files when it is imported, so it is
imported here with the cwd and HOME pointing at test-only directories.  The
tests then never depend on the developer's own settings files.
"""

import os
import pathlib
import tempfile

import matplotlib

matplotlib.use("Agg")

import cartopy.io  # noqa: E402  (before HOME changes, keeps its data dir)
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402

DATA_DIR = pathlib.Path(__file__).parent / "data"


def _import_projmap_isolated():
    old_cwd = os.getcwd()
    old_env = dict(os.environ)
    with tempfile.TemporaryDirectory() as home:
        try:
            os.environ["HOME"] = home
            os.environ.pop("PROJMAP_SETTINGS_FILE_FOR_DYNACONF", None)
            os.chdir(DATA_DIR)
            import projmap  # noqa: F401
        finally:
            os.chdir(old_cwd)
            os.environ.clear()
            os.environ.update(old_env)


_import_projmap_isolated()


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    """Start without figures and fail instead of downloading map data."""

    def no_download(self, url):
        raise RuntimeError(f"test tried to download {url}")

    monkeypatch.setattr("projmap.config._checked", set())
    monkeypatch.setattr(cartopy.io.Downloader, "_urlopen", no_download)
    plt.close("all")
    yield
    plt.close("all")


@pytest.fixture
def grid():
    """Global 2.5 degree grid: 1-D lon, 1-D lat and a smooth 2-D field."""
    lon = np.arange(-180, 180.1, 2.5)
    lat = np.arange(-80, 80.1, 2.5)
    lon2d, lat2d = np.meshgrid(lon, lat)
    return lon, lat, 10 * np.sin(np.radians(3 * lon2d)) * np.cos(np.radians(lat2d))
