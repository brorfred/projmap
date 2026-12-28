"""Settings files, regions and the module-level helpers."""

import os
import pathlib
import subprocess
import sys
import tomllib

import pytest

import projmap
from projmap import config


def test_available_regions_are_lower_case():
    regions = config.available_regions()
    assert {"default", "nwa", "mixedcase"} <= regions


@pytest.mark.parametrize("name", ["mixedCase", "mixedcase", "MIXEDCASE"])
def test_region_names_ignore_case(name):
    assert projmap.Map(name).lon2 == 20


def test_unknown_region():
    with pytest.raises(ValueError, match="'nosuch'.*Available regions:.*nwa"):
        projmap.Map("nosuch")


def test_unknown_region_keeps_active_region():
    config.change_env("nwa")
    with pytest.raises(ValueError):
        config.change_env("nosuch")
    assert config.settings.lon1 == -95


def test_region_falls_back_to_default_values():
    config.change_env("mixedCase")
    assert config.settings.fontsize == "small"


# --- init, show_regions, show_region ---------------------------------------


def test_init_writes_valid_skeleton(tmp_path):
    target = tmp_path / "projmap_settings.toml"
    projmap.init(target)
    regions = tomllib.loads(target.read_text())
    assert set(regions) == {"default", "nwa", "korea", "antarctic"}
    needed = {"lat1", "lat2", "lat0", "lon1", "lon2", "lon0", "projection", "style"}
    assert needed <= set(regions["default"])


def test_init_overwrite(tmp_path, capsys):
    target = tmp_path / "settings.toml"
    target.write_text("mine")
    projmap.init(target)
    assert target.read_text() == "mine"
    assert "already exists" in capsys.readouterr().out
    projmap.init(target, overwrite=True)
    assert target.read_text() != "mine"


def test_show_regions(capsys):
    projmap.show_regions()
    out = capsys.readouterr().out
    assert "nwa" in out and "North West Atlantic" in out


def test_show_region(capsys):
    projmap.show_region("nwa")
    out = capsys.readouterr().out
    assert "lon1" in out and "-95" in out
    projmap.show_region("nosuch")
    assert "not found" in capsys.readouterr().out


def test_show_region_ignores_case(capsys):
    projmap.show_region("NWA")
    assert "not found" not in capsys.readouterr().out


# --- file lookup: needs a fresh interpreter --------------------------------


@pytest.fixture
def run(tmp_path):
    """Run code in a fresh interpreter with its own HOME and cwd."""
    home, cwd = tmp_path / "home", tmp_path / "cwd"
    (home / ".config/projmap").mkdir(parents=True)
    cwd.mkdir()

    def _run(code, script_dir=None, **env):
        clean = {k: v for k, v in os.environ.items() if not k.startswith("PROJMAP")}
        clean |= {"HOME": str(home), "MPLBACKEND": "Agg", **env}
        if script_dir is None:
            args = ["-c", code]
        else:
            script = script_dir / "script.py"
            script.write_text(code)
            args = [str(script)]
        return subprocess.run(
            [sys.executable, *args], cwd=cwd, env=clean, text=True, capture_output=True
        )

    _run.user_file = home / ".config/projmap/projmap_settings.toml"
    _run.cwd_file = cwd / "projmap_settings.toml"
    return _run


def settings_text(lon1):
    base = projmap._SKELETON_SETTINGS
    return base + f'\n[probe]\nprojection = "merc"\nlon1 = {lon1}\n'


PRINT_LON1 = "import projmap; print(projmap.Map('probe').lon1)"


def test_later_files_override_earlier_ones(run, tmp_path):
    run.user_file.write_text(settings_text(1))
    assert run(PRINT_LON1).stdout.strip() == "1"
    run.cwd_file.write_text(settings_text(2))
    assert run(PRINT_LON1).stdout.strip() == "2"
    extra = tmp_path / "extra.toml"
    extra.write_text(settings_text(3))
    result = run(PRINT_LON1, PROJMAP_SETTINGS_FILE_FOR_DYNACONF=str(extra))
    assert result.stdout.strip() == "3"


def test_project_defaults_do_not_replace_user_regions(run):
    """E.g. after projmap.init() in a project directory."""
    region = '[probe]\nprojection = "merc"\nlon1 = 1\nlat1 = 2\n'
    run.user_file.write_text(region + '[probe.style]\nlandface = "red"\n')
    run.cwd_file.write_text(projmap._SKELETON_SETTINGS)
    code = """
import projmap
m = projmap.Map("probe")
print(m.projection, m.lon1, m.lon2, m.style["landface"], m.style["landedge"])
print(projmap.Map("default").lon1, projmap.Map("PROBE").lon1)
"""
    assert run(code).stdout.split() == "merc 1 179 red 0.4 -180 1".split()
    assert run(PRINT_LON1, PROJMAP_LON1="5").stdout.strip() == "5"


def test_script_directory_is_not_searched(run, tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "projmap_settings.toml").write_text(settings_text(99))
    run.cwd_file.write_text(settings_text(2))
    assert run(PRINT_LON1, script_dir=scripts).stdout.strip() == "2"


def test_show_region_prints_the_effective_file(run):
    run.user_file.write_text(settings_text(1))
    run.cwd_file.write_text(settings_text(2))
    out = run("import projmap; projmap.show_region('probe')").stdout
    assert str(run.cwd_file) in out


def test_show_region_combines_files_like_the_settings_do(run):
    run.user_file.write_text(settings_text(1) + "lon2 = 7\n")
    run.cwd_file.write_text(settings_text(2))
    code = "import projmap; m = projmap.Map('probe'); print(m.lon1, m.lon2)"
    assert run(code).stdout.split() == ["2", "7"]
    out = run("import projmap; projmap.show_region('probe')").stdout
    shown = dict(line.split(maxsplit=1) for line in out.splitlines()[3:])
    assert (shown["lon1"], shown["lon2"]) == ("2", "7")


def test_show_region_does_not_print_secrets(run):
    run.cwd_file.write_text(settings_text(2))
    run.cwd_file.with_name(".secrets.toml").write_text('[probe]\nkey = "hush"\n')
    out = run("import projmap; projmap.show_region('probe')").stdout
    assert "lon1" in out and "hush" not in out


HAS_SYSTEM_SETTINGS = pathlib.Path("/etc/projmap/projmap_settings.toml").exists()


@pytest.mark.skipif(HAS_SYSTEM_SETTINGS, reason="system-wide settings exist")
def test_warns_without_settings(run):
    result = run("import projmap")
    assert result.returncode == 0
    assert "projmap.init()" in result.stderr


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="needs chmod")
def test_import_with_read_only_home(run, tmp_path):
    home = tmp_path / "readonly"
    home.mkdir()
    home.chmod(0o500)
    result = run("import projmap", HOME=str(home), MPLCONFIGDIR=str(tmp_path))
    assert result.returncode == 0, result.stderr
