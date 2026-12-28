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


# --- check_settings --------------------------------------------------------


@pytest.fixture
def extra_file(tmp_path, monkeypatch):
    """Add a settings file for `check_settings`, given as text."""

    def _add(text, name="extra.toml"):
        path = tmp_path / name
        path.write_text(text)
        monkeypatch.setattr(config, "settings_files", [*config.settings_files, path])

    return _add


def test_built_in_and_test_settings_are_known(recwarn):
    assert projmap.check_settings() == []
    assert len(recwarn) == 0


def test_known_keys_cover_everything_map_reads():
    """Each key must be used in the code, or the check hides dead settings."""
    source = pathlib.Path(projmap.cartomap.__file__).read_text()
    source += pathlib.Path(projmap.__file__).read_text()
    known = config.KNOWN_KEYS | config.KNOWN_STYLE_KEYS | config.KNOWN_LOCATION_KEYS
    for key in known - {"extra_keys", "dynaconf_merge"}:
        assert f'"{key}"' in source, key


def test_unused_keys(extra_file):
    extra_file(
        "[New]\nlon3 = 1\nLON1 = 2\n"
        'locations = [{name = "a", lon = 1, lat = 2, colour = "red"}]\n'
        '[New.style]\nlandcolor = "red"\nlandface = "red"\n'
    )
    expected = ["New.lon3", "New.style.landcolor", "New.locations.colour"]
    with pytest.warns(UserWarning, match=r"\[New\]: lon3, style.landcolor") as record:
        assert projmap.check_settings("new") == expected
    assert len(record) == 1
    assert record[0].filename == __file__
    assert projmap.check_settings(warn=False) == expected
    assert projmap.check_settings("nwa") == []


@pytest.mark.parametrize("section", ["default", "new"])
def test_extra_keys(extra_file, section):
    extra_file("[new]\nlon3 = 1\n")
    extra_file(f'[{section}]\nextra_keys = ["Lon3"]\n', "second.toml")
    assert projmap.check_settings("new") == []


def test_check_settings_unknown_region():
    with pytest.raises(ValueError, match="nosuch"):
        projmap.check_settings("nosuch")


def test_check_settings_ignores_secrets(extra_file):
    extra_file('[nwa]\npassword = "hush"\n', ".secrets.toml")
    assert projmap.check_settings() == []


def test_map_warns_about_default_and_region_once(extra_file):
    extra_file("[default]\nrivers = 1\n[nwa]\nresolution = 1\n")
    with pytest.warns(UserWarning) as record:
        projmap.Map("nwa")
        projmap.Map("NWA")
        projmap.Map("dark")
    text = [str(w.message) for w in record]
    assert ["rivers" in t for t in text] == [True, False]
    assert ["resolution" in t for t in text] == [False, True]
    assert {w.filename for w in record} == {__file__}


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
    base = config.TEMPLATE.read_text()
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
    run.cwd_file.write_text(config.TEMPLATE.read_text())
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
def test_built_in_settings_without_any_file(run):
    code = """
import projmap
m = projmap.Map()
print(m.projection, m.lon1, m.style["landresolution"], projmap.Map("nwa").lat0)
projmap.show_region("nwa")
"""
    result = run(code)
    assert result.stdout.split()[:4] == ["robinson", "-180", "50m", "44"]
    assert "settings_template.toml" in result.stdout
    assert result.stderr == ""


def test_own_settings_win_over_the_built_in_ones(run):
    run.cwd_file.write_text(
        '[default]\nlon1 = 3\n[default.style]\nlandface = "red"\n[nwa]\nlat1 = 4\n'
    )
    code = """
import projmap
m = projmap.Map()
print(m.lon1, m.lon2, m.style["landface"], m.style["landedge"])
m = projmap.Map("nwa")
print(m.lon1, m.lat1, m.lat2, m.style["landface"])
"""
    assert run(code).stdout.split() == "3 179 red 0.4 -95 4 50 red".split()


def test_settings_are_read_again_for_every_map(run):
    code = """
import pathlib, projmap
print(projmap.Map().lon1, projmap.Map().style["landface"])
text = '[default]\\nlon1 = 3\\n[default.style]\\nlandface = "red"\\n'
pathlib.Path("projmap_settings.toml").write_text(text)
print(projmap.Map().lon1, projmap.Map().style["landface"])
"""
    assert run(code).stdout.split() == ["-180", "0.6", "3", "red"]


def test_warning_points_at_the_users_code_once(run):
    run.cwd_file.write_text("[nwa]\nlon3 = 1\n")
    code = "import projmap\n\nprojmap.Map('nwa')\nprojmap.Map('nwa')\n"
    stderr = run(code, script_dir=run.cwd_file.parent).stderr
    assert stderr.count("UserWarning") == 1
    assert "script.py:3: UserWarning" in stderr
    assert "[nwa]: lon3." in stderr


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="needs chmod")
def test_import_with_read_only_home(run, tmp_path):
    home = tmp_path / "readonly"
    home.mkdir()
    home.chmod(0o500)
    result = run("import projmap", HOME=str(home), MPLCONFIGDIR=str(tmp_path))
    assert result.returncode == 0, result.stderr
