# Boca Grande Pass Depth Map

Water depth in Boca Grande Pass, Florida, mapped in 2D and 3D with QGIS, Folium and Python. The deepest point in the mapped area is 82 ft.

![3D depth chart of the pass](docs/view-3d-chart.webp)

![Tidal current through the pass at peak flood](docs/tidal-flow.webp)

| 2D map | 2D depth chart |
|---|---|
| ![2D map](docs/map-2d-overview.webp) | ![2D depth chart](docs/map-2d-chart.webp) |

## What it does

- Downloads four NOAA NCEI CUDEM 1/9 arc-second topobathy tiles (about 3 m cells) and clips them to Gasparilla Island, the pass and the sound.
- Converts elevation to depth in feet below NAVD88, then builds 5 ft contours, 500 ft squares with the deepest value in each, and the deepest 10% of the bottom.
- Styles a 2D map with a fixed depth scale, hillshade and a labeled deepest point, and exports a 300 dpi print map.
- Builds an interactive Folium web map where you can click the water for its depth.
- Merges land and seafloor into one surface for a QGIS 3D view (25 times height) and a Plotly model that opens in any browser.
- Adds a tidal flow layer: animated streaks of the flood and ebb through the pass, with GIS rasters for QGIS (see Tidal flow layer below).
- Adds depth numbers to the 3D view. The QGIS 3D view did not draw vector text labels, so `3d_depth_layer.py` renders the numbers into a transparent image that drapes over the seafloor.

## Scripts

Run them in the QGIS Python console (Plugins, Python Console, Show Editor, Open, Run), in this order.

| Script | What it does |
|---|---|
| `scripts/boca_grande_map.py` | Downloads the data, builds depths, contours, squares and deep spots, saves the QGIS project. |
| `scripts/style_boca_grande_map.py` | Applies the color ramp and hillshade, then exports the print map. |
| `scripts/web_map.py` | Builds the Folium web map. Installs Folium into QGIS's Python on first run. |
| `scripts/3d_seafloor.py` | Builds the land and seafloor surface, sets the 3D terrain and writes the browser 3D model. |
| `scripts/depth_chart_3d.py` | Adds soundings, map themes and a 3D print layout. |
| `scripts/3d_depth_layer.py` | Bakes depth numbers into an image layer for the QGIS 3D view. |
| `scripts/tide_data.py` | Downloads NOAA's predicted currents for the pass (station ACT8316). |
| `scripts/flow_field.py` | Solves the flood and ebb flow from the depth grid and saves GIS layers. |
| `scripts/flow_map.py` | Builds the interactive flow map with a tide slider. |

Each script has an `OUT` folder near the top. Set the same folder in all of them.

## Tidal flow layer

A separate layer set shows how water moves through the pass. Run `tide_data.py`, then `flow_field.py`, then `flow_map.py`.

| File in `flow/` | What it is |
|---|---|
| `boca_grande_flow_map.html` | Web map with switchable layers: Depth, animated Water flow, Current speed and the NOAA station. A slider sets the tide, with buttons for Now, Peak flood and Peak ebb. |
| `flow_flood_speed_kt.tif`, `flow_flood_dir_deg.tif` | QGIS rasters at peak flood: speed in knots and the direction the water moves toward, in degrees from north (EPSG:2237, 120 ft cells). |
| `flow_ebb_speed_kt.tif`, `flow_ebb_dir_deg.tif` | The same at peak ebb. |
| `flow_arrows.gpkg` | Points with speed and direction for flood and ebb. Style them with an arrow marker rotated by `dir_flood_deg`. |

How it works: tidal flow is solved on the depth grid as a friction-dominated flow (flux conductance proportional to depth to the power 1.5), with the Gulf on the west edge and Charlotte Harbor on the east edge, so currents run faster through deep channels and constrictions. The pattern is then scaled to the typical strong flood and ebb that NOAA predicts at station ACT8316 in the pass. The modeled flood direction at the station is 53 degrees against NOAA's 57.

This is a screening estimate, not a hydrodynamic model, and it is not for navigation.

## Requirements

QGIS 3.28 or newer (built and tested on QGIS 4.2 for Windows), which brings GDAL and NumPy. Folium is installed by `web_map.py`. The browser 3D model loads Plotly from a CDN.

## Data and credits

- Elevation: NOAA NCEI CUDEM 1/9 arc-second topobathy.
- Basemaps: Esri.
- Predicted currents: NOAA CO-OPS, station ACT8316 (Boca Grande Pass).
- Depth is measured from NAVD88, which is close to mean sea level, and is not adjusted for tide.

## Notes

Visualization only. Not for navigation.

## License

MIT. See `LICENSE`.
