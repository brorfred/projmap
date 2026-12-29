# Changelog

All notable changes to this project will be documented in this file.

## [Unreleased]

## [2.2.1] - 2026-12-29

### Fixed
- `contourf()`, `hatch()` and `contour(clabel=...)` on curvilinear grids, such as
  output from ocean models and satellite swaths. Most maps had areas in the wrong
  color or left empty, without a warning; some failed or took very long.

## [2.2.0] - 2026-12-28

### Added
- `quiver()` draws arrows of a vector field in the true direction, optionally
  thinned out to a regular grid and with an arrow that shows the scale.
- `tricontourf()` draws filled contours of scattered data.
- `hist2d()` shows the number of points in each cell of a grid.

### Fixed
- `streamplot()` drew lines in the wrong direction away from the equator, unless
  the flow was straight along a meridian or parallel. Typical errors for a flow
  to the north-east were 4 degrees in the North West Atlantic and 20 degrees in
  Scandinavia.

## [2.1.0] - 2026-12-28

### Added
- Exclusive economic zones: `nice(eez=True)` and `add_eez()` draw all boundaries,
  or the zones of given countries. The data are downloaded from Marine Regions
  once. The style settings `eezcolor` and `eezwidth` set the look.
- Gridlines: `nice(grid=True)` and `add_grid()` draw the meridians and parallels
  in a region's `merid` and `paral` settings, or choose positions if there are
  none.
- Built-in settings (`settings_template.toml`): projmap works without a
  settings file, and settings files may leave out any default. The warning at
  import about a missing file is gone. `projmap.init()` writes a commented copy.
- `projmap.check_settings()` finds settings that projmap does not use, such as
  misspelt ones. `Map()` checks `[default]` and its region, and warns once. List
  keys that your own scripts read in `extra_keys`.
- MIT license
- A test suite that needs neither network access nor your own settings files

### Changed
- Renamed `settings.toml` to `projmap_settings.toml` to avoid name collisions in project directories
- A region's style extends `[default.style]` instead of replacing it.
- `subplots()` uses the `fig_kw` given to `Map()`, extended by its own.
- GSHHG land honours `landzorder` and the keywords of `add_land()`.
- Importing projmap no longer creates `~/.config/projmap`.
- Lower minimum versions: Cartopy 0.23, Matplotlib 3.8 and NumPy 1.26.
  matplotlib-scalebar, which was never used, is no longer required.
- Dynaconf 3.2.13 or later is required. Older versions can run code from a
  settings file if jinja2 is installed (CVE-2026-33154).
- Shapely, used directly, is a declared dependency.
- `Map.style` is a plain dict; use `mp.style["landface"]`, not
  `mp.style.landface`.
- SciPy is a dependency; Cartopy needs it for `streamplot()`.
- The wheel no longer contains the old Basemap module and its data files, and
  the source package no longer contains unrelated files from the project
  directory.
- Removed the outdated `poetry.lock`; `uv.lock` is the lock file.

### Fixed
- `contourf()` and `hatch()` could draw areas in the wrong color or leave them
  empty, without a warning. It depended on the region, the grid and the Cartopy
  version. Regular grids are now projected before contouring, which is also
  faster. Curvilinear grids still rely on Cartopy; compare them with `pcolor()`.
- Shapes could be turned inside out with Cartopy 0.26.
- `[default]` in a project's settings file, e.g. from `projmap.init()`, replaced
  the values of regions defined in `~/.config/projmap`.
- `colorbar=False` and `clabel=False` switched the feature on.
- `plot(color=...)` and `rectangle(color=... / edgecolor=...)` crashed.
- `streamplot(colorbar=True)` crashed.
- With several subplots, only the newest colorbar followed its map on resize,
  and colorbars were misplaced until then.
- `add_land(scale=...)` rejected the documented GSHHG scales.
- `set_style(landfill=...)` had no effect; it is an alias of `landface`.
- `text("label", ha=...)` ignored `ha`; a wrong number of arguments now raises
  a `TypeError`.
- `show_region()` and `show_regions()` described the file with the lowest
  priority instead of the settings in effect. `show_region()` ignores case.
- `subplots()` cleared an unrelated current figure when given a `num`, and
  modified the caller's `fig_kw`. `contour()` modified the `clabel` dict.
- Plotting after `subplots()` with an Axes object, or without `ax`, closed the
  figure and drew a new map. Without `ax`, the panel used last is now used,
  starting with the first. A map also survives another figure being current.
- `contour(clabel=...)` contoured the fill values of masked arrays, failed on
  0..360 longitudes and coarse grids, and drew lines across maps whose cut is
  not at the dateline.
- `hatch()` crashed with Matplotlib 3.10.
- Mercator ignored `lon0`, so regions crossing the dateline spanned the globe.
  Robinson ignored a `lon0` keyword. `lon0=None` was never centred.
- Polygons covering the whole globe vanished on polar and conic maps.
- A partial `[region.style]` made `nice()` crash.
- Creating a second `Map` changed the style, locations and font size of the
  first, and `nice()` discarded a `style` given to `Map()`.
- `add_locations()`, and thereby `nice()`, replaced the data that a following
  `colorbar()` describes.
- Settings were read from the wrong `projmap_settings.toml`. Dynaconf was given
  the bare file name, so it searched the invoked script's directory and its
  parents before the cwd and used the first file found there. Launching from
  this repo's venv (e.g. `.venv/bin/ipython`) therefore loaded this repo's file
  even from a project directory with its own settings. `/etc/projmap` and
  `~/.config/projmap` were not searched at all. Dynaconf now gets the
  documented absolute paths.
- `Map(region)` with a region that no settings file defines silently drew the
  global `[default]` map. `config.change_env` now raises `ValueError` listing
  the available regions (new helper `config.available_regions()`).

## [2.0.0] - 2026-03-16

### Added
- `projmap.init()` — scaffolds a skeleton `projmap_settings.toml` in the current directory
- `projmap.show_region(region)` — prints all settings for a specific region
- `contour()` — `clabel` option for contour labels, with clip-and-reproject fix for correct Cartopy label placement
- Warning at import time if no `projmap_settings.toml` is found
- Full README with usage examples, API reference, and configuration documentation

### Changed
- Major rewrite of `cartomap.py` — new Cartopy-based backend replacing Basemap
- Configuration now uses Dynaconf with TOML files instead of `configparser` `.cfg` files
- `show_regions()` rewritten using `tomllib` instead of `configparser`
- Regions migrated from `map_regions.cfg` to `projmap_settings.toml`
- Moved to `src/` layout with `pyproject.toml`

### Removed
- Basemap dependency
- Legacy `map_regions.cfg` configuration format
