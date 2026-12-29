# projmap

A Python package that simplifies the creation of geographic maps using [Cartopy](https://scitools.org.uk/cartopy/). Projmap handles projection setup, map styling, and common plotting tasks so you can focus on your data. Originally developed for oceanography but applicable to any domain.

## Installation

```bash
pip install projmap
```

## Quick start

```python
import projmap

mp = projmap.Map("nwa")
mp.nice()
```

`nice()` draws land, ocean background, and country borders in one call.

## Configuration and regions

### Getting started with a settings file

Projmap has a few built-in regions (`default`, `nwa`, `korea` and `antarctic`) and works without a settings file. To define your own, run this once in your project directory:

```python
projmap.init()
```

This creates a commented `projmap_settings.toml`, a copy of the built-in settings, as a starting point. To overwrite an existing file, pass `overwrite=True`.

### Settings file format

Maps are defined by *regions* stored in TOML configuration files. Projmap searches for settings in this order:

1. `/etc/projmap/projmap_settings.toml`
2. `~/.config/projmap/projmap_settings.toml`
3. `./projmap_settings.toml` (current directory)
4. Path in the environment variable `PROJMAP_SETTINGS_FILE_FOR_DYNACONF`

Later files override earlier ones, and all of them override the built-in settings. Only these paths are read: the directory
of the running script is not searched. Asking for a region that none of the
files define (e.g. `projmap.Map("nosuchregion")`) raises a `ValueError` listing
the available regions. It no longer falls back to `[default]` silently.

Each region is a top-level TOML table with projection parameters and optional styling:

```toml
[myregion]
description = "My custom region"
lat1 = 48.0
lat2 = 62.0
lon1 = -10.0
lon2 = 20.0
projection = "lcc"      # Lambert Conformal Conic

[myregion.style]
oceancolor = "0.15"
landface = "0.6"
landresolution = "10m"  # Natural Earth resolution: 10m, 50m, 110m
```

**Supported projections:** `lcc` (Lambert Conformal), `merc` (Mercator), `eckert4` (Eckert IV), `north_stereo`, `south_stereo`, and Robinson (default).

### Listing and inspecting regions

```python
projmap.show_regions()       # list all available regions across all settings files
projmap.show_region("nwa")   # show all settings for a specific region
```

### Finding misspelt settings

A misspelt setting has no effect, so `Map()` warns about settings of its region that projmap does not use. To check all regions at once:

```python
projmap.check_settings()
```

If a script of yours reads its own settings from the file, list them in `extra_keys`, for one region or in `[default]` for all:

```toml
[default]
extra_keys = ["cruise_id"]
```

### Overriding a region

Projection parameters can also be passed directly to the constructor to override or extend a region:

```python
mp = projmap.Map("default", lat1=48, lat2=62, lon1=-10, lon2=20)
```

## Usage

### Basic map

```python
import projmap

mp = projmap.Map("myregion")
mp.nice()                          # land + ocean + borders
mp.nice(rivers=True, states=True)  # optionally add rivers and state borders
mp.nice(grid=True)                 # optionally add meridians and parallels
mp.nice(eez=True)                  # optionally add exclusive economic zones
```

### Gridlines

`mp.nice(grid=True)` draws the meridians and parallels given in the region's settings. Without them, suitable positions are chosen automatically:

```toml
[myregion]
merid = [-10, 0, 10, 20]
paral = [50, 55, 60]
```

`mp.add_grid()` does the same on an existing map and takes other positions, labels and line styles:

```python
mp.add_grid(merid=[-5, 5, 15], paral=[55], color="red", linewidth=1)

mp.add_grid(labels=True)  # labels are outside the map ...
mp.fig.savefig("map.png", bbox_inches="tight")  # ... so make room for them
```

### Exclusive economic zones

```python
mp.add_eez()                                    # all boundaries, as lines
mp.add_eez(countries=["Ghana", "Togo"])         # filled zones
mp.add_eez("GHA", color="red", facecolor="none", linewidth=1)

projmap.eez.countries()                         # all names
```

Unsettled boundaries, joint regimes and overlapping claims are dashed. Overseas territories have their own names, such as `"Azores"` or `"Hawaii"`. Set the default look with `eezcolor` and `eezwidth` in a region's style.

The data are downloaded from [Marine Regions](https://www.marineregions.org/) and kept for later use offline: the boundaries of the whole world (7 MB) at the first `add_eez()`, and each country's zone the first time it is drawn. They have no legal value and are licensed under [CC-BY 4.0](https://creativecommons.org/licenses/by/4.0/), so cite them when you publish a map:

> Flanders Marine Institute (2023). Maritime Boundaries Geodatabase: Maritime Boundaries and Exclusive Economic Zones (200NM), version 12. Available online at https://www.marineregions.org/. https://doi.org/10.14284/632

### Plotting data

All plotting methods accept lon/lat arrays and pass extra keyword arguments through to the underlying Matplotlib/Cartopy call. A `colorbar` keyword can be added to any of them.

```python
import numpy as np

# Filled contours
mp.contourf(lon, lat, data, levels=20, cmap="RdBu_r", colorbar=True)

# Contour lines with automatic labels on all levels
mp.contour(lon, lat, data, levels=[-1000, -500, -200, -100],
           colors="0.5", linewidths=0.5, clabel=True)

# Contour labels with custom options
mp.contour(lon, lat, data, levels=[-1000, -500, -200, -100],
           colors="0.4", clabel=dict(fontsize=6, fmt=" {:.0f} ".format))

# Pseudocolor
mp.pcolor(lon, lat, data, cmap="viridis", colorbar=True)

# Scatter plot
mp.scatter(lons, lats, c=values, s=10, cmap="plasma", colorbar=True)

# Line / track
mp.plot(lons, lats, color="red", linewidth=1)

# Vector field
mp.streamplot(u, v, lon=lon, lat=lat, color="white", density=1.5)

# Arrows, thinned out to 20 along the shorter side of the map, with a scale
mp.quiver(lon, lat, u, v, regrid_shape=20, key=dict(U=0.5, label="0.5 m/s"))

# Scattered data: filled contours, or the number of points per grid cell
mp.tricontourf(station_lon, station_lat, temperature, colorbar=True)
mp.hist2d(drifter_lon, drifter_lat, bins=100, colorbar=True)
```

### Multiple subplots

```python
mp = projmap.Map("myregion")
fig, axes = mp.subplots(nrows=1, ncols=2)

mp.pcolor(lon, lat, sst, ax=axes[0], cmap="RdYlBu_r")
mp.contourf(lon, lat, ssh, ax=axes[1], levels=20, cmap="viridis")
```

### Annotations

```python
mp.text(lon, lat, "Label", fontsize=8, color="white")
mp.rectangle(lon1=-5, lat1=50, lon2=10, lat2=58, edgecolor="red", linewidth=1)
```

### Colorbars

```python
mp.contourf(lon, lat, data, cmap="RdBu_r")
mp.colorbar()   # add colorbar after the fact
```

### Tile imagery

```python
import cartopy.io.img_tiles as cimgt

mp = projmap.Map("myregion")
mp.add_tiles(zoom=8)                                       # OpenStreetMap (default)
mp.add_tiles(zoom=10, tile_source=cimgt.Stamen("terrain"))
```

### Styling

```python
mp = projmap.Map("myregion")
mp.set_style(landface="0.65", landedge="0.4")
mp.nice()
```

Style values can also be set permanently in your `projmap_settings.toml`:

```toml
[myregion.style]
landface = "0.65"
landedge = "0.4"
oceancolor = "0.15"
landresolution = "10m"   # Natural Earth resolution: 10m, 50m, 110m
```

A region's style only needs the values that differ from `[default.style]`.

### Named locations

Add labelled point markers to a region by defining them in `projmap_settings.toml`:

```toml
[[myregion.locations]]
name = "Oslo"
lon = 10.75
lat = 59.91
color = "white"
ha = "left"    # horizontal alignment
va = "bottom"  # vertical alignment
```

They are drawn automatically by `mp.nice()` / `mp.add_locations()`.

## API reference

| Method | Description |
|--------|-------------|
| `Map(region, **proj_kw)` | Create a map for the given region |
| `nice(borders, rivers, states, grid, eez)` | Draw a complete base map |
| `pcolor(lon, lat, data, **kw)` | Pseudocolor plot |
| `contourf(lon, lat, data, **kw)` | Filled contour plot |
| `contour(lon, lat, data, **kw)` | Contour lines (supports `clabel=True`) |
| `scatter(lons, lats, **kw)` | Scatter plot |
| `plot(lons, lats, **kw)` | Line plot |
| `streamplot(u, v, lon, lat, **kw)` | Vector streamlines |
| `quiver(lon, lat, u, v, c, key, regrid_shape, **kw)` | Vector arrows, with an optional scale arrow |
| `tricontourf(lons, lats, data, **kw)` | Filled contours of scattered data |
| `hist2d(lons, lats, bins, weights, **kw)` | Number of points in each grid cell |
| `hatch(lon, lat, mask, **kw)` | Hatching over masked regions |
| `text(lon, lat, s, **kw)` | Text annotation |
| `rectangle(lon1, lat1, lon2, lat2, **kw)` | Projection-correct rectangle |
| `colorbar(**kw)` | Add horizontal colorbar |
| `add_tiles(zoom, tile_source)` | Add tile imagery |
| `add_land(**kw)` | Draw land features |
| `add_eez(countries, **kw)` | Draw exclusive economic zones |
| `add_grid(merid, paral, labels, **kw)` | Draw meridians and parallels |
| `subplots(nrows, ncols, **kw)` | Create multi-panel figure |
| `set_style(landface, landedge, ...)` | Override map style |
| `set_extent(**kw)` | Set geographic extent |
| `set_circle_boundary()` | Circular boundary (polar projections) |
| `check_settings(region)` | List settings that projmap does not use |
| `init(path, overwrite)` | Create a commented `projmap_settings.toml` in the current directory |
| `show_regions()` | List all available regions |
| `show_region(region)` | Print all settings for a specific region |

All plotting methods accept a `colorbar=True` keyword to add a colorbar, and pass remaining keyword arguments to the underlying Matplotlib/Cartopy function.

## Dependencies

Python >= 3.11 and

- [Cartopy](https://scitools.org.uk/cartopy/) >= 0.23
- [Matplotlib](https://matplotlib.org/) >= 3.8
- [NumPy](https://numpy.org/) >= 1.26
- [SciPy](https://scipy.org/) >= 1.11 (interpolates vectors)
- [Shapely](https://shapely.readthedocs.io/) >= 2.0
- [Dynaconf](https://www.dynaconf.com/) >= 3.2.13

## License

MIT, see [LICENSE](LICENSE).
