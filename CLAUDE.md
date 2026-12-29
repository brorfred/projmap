# CLAUDE.md — projmap

projmap makes it simple to draw maps with Cartopy. A *region* in a settings
file defines projection, extent and style; `projmap.Map("region")` draws it.

The rules here are shared with the sibling packages seagrid
(`~/code/seagrid`) and tracmass (`~/code/tracmass/tracmass_jax`), adapted to
projmap. tracmass_jax installs **this checkout** as an editable dependency, so
a change here takes effect there at once. Don't break the public API
without asking.

## Running Python

Always use **uv**:

```bash
uv run python script.py
uv run pytest                          # everything, about 20 s, no network
uv run pytest tests/test_plotting.py   # one file
uv build --out-dir /some/temp/dir      # don't fill dist/ with test builds
```

## Shell and git safety

- **Never use `sed -i`.** On this machine it can silently zero a file when the
  pattern does not match. Use the Edit/Write tools or an inline
  `uv run python - <<'EOF' ... EOF` script.
- Stage only files that are tracked or that you created in the current task.
  **Never `git add` untracked files you did not create.** The repository root
  holds user data and scratch files (`gebco.nc`, `omi_cruise.py`, `config.py`,
  `set.toml`, `.git_old/`, `src/projmap/cartomap copy.py`).
- **Never commit credentials** or a `.secrets.toml`.
- Don't commit, push or publish unless asked. PyPI versions cannot be replaced.
- Another session may be working in the same checkout. Leave changes you did
  not make alone (don't revert, stage or reformat them).

## Layout

```
src/projmap/
  __init__.py       # public API: Map, init(), show_regions(), show_region(),
                    # check_settings()
  cartomap.py       # Projmap (alias Map): the map class
  config.py         # Dynaconf loader, available_regions(), change_env(),
                    # check_settings(), KNOWN_KEYS
  settings_template.toml   # built-in settings, copied by projmap.init()
  eez.py            # downloads and reads EEZs from Marine Regions
  patch.py          # replaces cartopy's Projection._rings_to_multi_polygon
  basemap.py, map_region.py, map_regions.cfg, data/   # old Basemap version:
                    # not imported, not in the wheel; don't extend
projmap_settings.toml   # the user's own regions, also an example
tests/
  conftest.py       # isolates the settings, blocks map downloads
  data/projmap_settings.toml   # regions used by the tests
```

## Configuration (Dynaconf)

All configuration lives in TOML settings files read by `projmap.config`, which
follows the same design as `tracmass.config` and `seagrid.config`. Never put
paths, regions or default styles in module code.

### Files

The package's `settings_template.toml` is loaded first and gives the defaults.
It is followed by these files; a later file wins and missing files are skipped:

1. `/etc/projmap/projmap_settings.toml` (+ `.secrets.toml`)
2. `~/.config/projmap/projmap_settings.toml` (+ `.secrets.toml`)
3. `./projmap_settings.toml` (+ `.secrets.toml`)
4. `$PROJMAP_SETTINGS_FILE_FOR_DYNACONF`

- The file is called `projmap_settings.toml`, never `settings.toml`, to avoid
  name collisions in project directories.
- Give Dynaconf **absolute paths**. With a bare file name it searches the
  directory of the running script and its parents first, and loads the wrong
  file.
- The list of files is fixed when projmap is imported ("current directory" is
  the one at import). Their contents are read again for every `Map`.
- The template is the lowest-priority file, with the same rules as the others.
  Every key in it must be one projmap uses. Keep it free of `landzorder`.
- `config.settings_files` does not include the template. Read the files with
  `config.read_settings_files()`, which does.
- `PROJMAP_<KEY>` environment variables override single keys in all files.

### Regions

- Every top-level table is a region (a Dynaconf *environment*). Names ignore
  case. `[default]` holds the fallback values for all regions.
- **A region's own values always win over `[default]`**, whichever files they
  come from. Dynaconf alone does not do this: it loads `[default]` and the
  region file by file, so `[default]` in a project file would replace a region
  from `~/.config`. `config._restore_region_settings` corrects it.
- `[region.style]` *extends* `[default.style]`; it does not replace it. The
  merge is done in `Projmap.__init__` with `config.default_style()`, not with
  Dynaconf's `merge_enabled`, which would also join lists.
- An unknown region raises `ValueError` listing the available ones. Never fall
  back to `[default]` silently.
- Precedence for a map: `[default]` < region < environment variable < keyword
  to `Map()`.

### Rules for code that uses settings

- `config.settings` is global and describes the **most recently created**
  `Map`. Copy what a map needs in `Projmap.__init__` (as `self.style`,
  `self.locations`, `self.fontsize`) and never read `settings` in other
  methods, or maps will change each other.
- Never modify `settings` or the caller's dicts to change one map.
- No work at import time beyond reading settings: no `mkdir`, no network.
  Create directories when writing to them.
- Never print `.secrets.toml` values. `show_region()` skips those files.
- `show_regions()` and `show_region()` must show the values in effect, so keep
  them consistent with the loading order above.
- `check_settings()` warns about keys projmap does not use; `Map()` runs it once
  per region and process. Keys that a user's own scripts read go in
  `extra_keys`, not in `KNOWN_KEYS`.
- **When you add or rename a key**, update together: the code that reads it,
  `KNOWN_KEYS` (or `KNOWN_STYLE_KEYS`, `KNOWN_LOCATION_KEYS`) in `config.py`,
  `settings_template.toml`, `README.md`, `CHANGELOG.md`, and
  `tests/data/projmap_settings.toml` if a test needs it. Check the user's
  regions in `projmap_settings.toml` as well.

The keys in use are `KNOWN_KEYS` and its companions. Empty `merid` and `paral`
settings mean automatic gridlines; an empty list passed to `add_grid()` means
none.

### Differences from seagrid and tracmass

These parts of the shared design do not exist here. Ask before adding them,
and then follow `seagrid.config`:

- no per-project files (`trm_*.toml` / `sg_*.toml`)
- `init()` prints a message instead of raising `FileExistsError`, and takes
  only a file name, not a directory

## Maps and figures

- `contour(clabel=...)`, `contourf()` and `hatch()` must keep their own pipeline,
  `_project_grid()`: unwrap the longitudes, clip to the extent, reproject, then
  contour **without** `transform=`. Cartopy's `transform=` breaks contours into
  pieces, so that most levels lose their labels, and may silently fill areas
  with the wrong color.
- Curvilinear grids go through `_contour_cells()`. It splits cells at the cut of
  the map, leaves out cells that the projection stretches across the map, and
  calls the methods of Matplotlib's `Axes`, since those of `GeoAxes` project the
  shapes once more.
- `streamplot()` and `quiver()` must turn vectors with `_rotate_vectors()`, never
  with Cartopy's `transform_vectors()` or `transform=`. Cartopy takes eastward
  speed as degrees of longitude, so directions are wrong away from the equator.
- `patch.py` replaces a private Cartopy method. A single leftover polygon is
  kept only if there are no exterior rings; otherwise stray rings from
  `contourf` flood the whole map. Run the tests with each new Cartopy release.
- Every method gets its axes from `_get_or_create_axis`. Never rely on
  `plt.gcf()` or `plt.gca()` to find a map's figure.
- `self._im` is the source of the next colorbar. Only data plotting methods
  set it, never decorations such as `add_locations()`.
- EEZ data are downloaded once to `eez.cache_dir()`. Never ship them with the
  package: Marine Regions asks not to redistribute them. Keep the citation in
  `README.md` and `eez.CITATION` the same.
- After changing projections, `patch.py`, styles or contours, render the
  regions in `projmap_settings.toml` before and after and look at the
  differences. Compare filled contours with the data, not with an older version.

## Coding standards

- Follow NumPy conventions. `snake_case` for functions, variables and modules,
  `PascalCase` for classes. Maximum line length 88.
- NumPy-style docstrings for all public functions, methods and classes: a
  one-line summary ending in a period, then `Parameters`, `Returns`, `Raises`,
  `Notes`, `Examples` as relevant.
- Type hints on new public functions. Existing code has none; don't add them
  in unrelated changes.
- Raise specific errors with a message that says what to do. Never use a bare
  `except:`, and never swallow the original exception (`raise ... from err`).

## Testing

- Every new function gets a test. Every bug fix gets a regression test.
- Tests never use the network, the repository's `projmap_settings.toml` or
  `~/.config/projmap`. `conftest.py` takes care of this; write only to
  `tmp_path`.
- Which settings file is used can only be tested in a fresh interpreter: use
  the `run` fixture in `tests/test_config.py`.

## Dependencies and packaging

- **Build:** hatchling. The version exists only in `pyproject.toml` (change it
  with `uv version`); `projmap.__version__` reads the installed metadata.
- **The sdist is an explicit include list.** The repository root holds user
  data that must never be published; extend the list rather than removing it.
- **Minimum versions are the oldest that pass the tests**, not the newest
  available. Raise one only when the code needs it or an older version has a
  security problem that affects projmap, and test the declared
  minimums in a temporary environment:

  ```bash
  uv venv --python 3.11 "$TMP/old"
  uv pip install --python "$TMP/old/bin/python" --resolution lowest-direct \
      -r pyproject.toml 'pytest>=8'
  uv pip install --python "$TMP/old/bin/python" --no-deps .
  "$TMP/old/bin/python" -m pytest tests
  ```

- Declare every package that is imported directly, even if Cartopy already
  installs it.

## Documentation

Update these in the same change as the code:

- **`README.md`**: keep examples, names and the API table in sync. The examples
  must run.
- **`CHANGELOG.md`**: add every user-visible change under `[Unreleased]`,
  following [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
