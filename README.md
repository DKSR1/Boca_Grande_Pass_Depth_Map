# Boca Grande Pass Depth Map

Water depth in Boca Grande Pass, Florida, mapped in 2D and 3D with QGIS, Folium and Python. The deepest point in the mapped area is 82 ft.

![3D depth chart of the pass](docs/view-3d-chart.webp)

| 2D map | 2D depth chart |
|---|---|
| ![2D map](docs/map-2d-overview.webp) | ![2D depth chart](docs/map-2d-chart.webp) |

## What it does

- Downloads four NOAA NCEI CUDEM 1/9 arc-second topobathy tiles (about 3 m cells) and clips them to Gasparilla Island, the pass and the sound.
- Converts elevation to depth in feet below NAVD88, then builds 5 ft contours, 500 ft squares with the deepest value in each, and the deepest 10% of the bottom.
- Styles a 2D map with a fixed depth scale, hillshade and a labeled deepest point, and exports a 300 dpi print map.
- Builds an interactive Folium web map where you can click the water for its depth.
- Merges land and seafloor into one surface for a QGIS 3D view (25 times height) and a Plotly model that opens in any browser.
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

Each script has an `OUT` folder near the top. Set the same folder in all of them.

## Requirements

QGIS 3.28 or newer (built and tested on QGIS 4.2 for Windows), which brings GDAL and NumPy. Folium is installed by `web_map.py`. The browser 3D model loads Plotly from a CDN.

## Data and credits

- Elevation: NOAA NCEI CUDEM 1/9 arc-second topobathy.
- Basemaps: Esri.
- Depth is measured from NAVD88, which is close to mean sea level, and is not adjusted for tide.

## Notes

Visualization only. Not for navigation.

## License

MIT. See `LICENSE`.
