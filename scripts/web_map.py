"""
Boca Grande interactive web map (Folium / Leaflet), one HTML file.

Run in the QGIS Python console AFTER the build script has run once.
QGIS > Plugins > Python Console > Show Editor > Open this file > Run.
The first run installs Folium into QGIS's Python if it's missing (about 1 minute).

What you get: C:\\QGIS\\Projects\\BocaGrandDepth\\boca_grande_web_map.html
  - Depth colors over a flat 2D basemap (switch to satellite or streets top right)
  - Click anywhere on the water to see the depth there
  - 10 ft contours with depth on hover
  - Deepest 10% outlined in red, deepest point marked with a star
  - Legend, scale bar, and full screen button
Double click the HTML file to open it in any browser. It works offline except
for the basemap tiles, and you can email or host it as is.
"""

import os
import sys
import json
import base64
import subprocess

import numpy as np
from osgeo import gdal

OUT = r"C:\QGIS\Projects\BocaGrandDepth"
P = lambda n: os.path.join(OUT, n)
CELL_DEG = 0.0001          # overlay pixel size, about 11 m
CLICK_COLUMNS = 400        # grid size behind the click-for-depth popup

STOPS = [  # depth ft, color: same ramp as the print map
    (0, "#e6f9fb"), (3, "#b8eef3"), (6, "#86dde8"), (10, "#4fc3dc"), (15, "#2a9fd0"),
    (25, "#1f74b8"), (40, "#1b4f93"), (60, "#12306a"), (85, "#08183f"),
]

# ---------------------------------------------------------------- folium
try:
    import folium
except ImportError:
    py = os.path.join(sys.exec_prefix, "python.exe" if os.name == "nt" else "bin/python3")
    print(f"Installing folium with {py} ...")
    subprocess.check_call([py, "-m", "pip", "install", "--user", "folium"])
    import site
    sys.path.append(site.getusersitepackages())
    import folium
from folium import plugins
import branca.colormap as bcm
from branca.element import Element

# ---------------------------------------------------------------- depth grid in lon/lat
warped = gdal.Warp("", P("depth_ft.tif"), format="MEM", dstSRS="EPSG:4326",
                   xRes=CELL_DEG, yRes=CELL_DEG, resampleAlg="bilinear",
                   srcNodata=-9999, dstNodata=-9999)
gt = warped.GetGeoTransform()
depth = warped.GetRasterBand(1).ReadAsArray().astype("float32")
ny, nx = depth.shape
west, north = gt[0], gt[3]
east, south = west + nx * gt[1], north + ny * gt[5]
water = depth != -9999
print(f"Depth grid {nx} x {ny}, max {depth[water].max():.1f} ft")


def hex_rgb(h):
    return [int(h[i:i + 2], 16) for i in (1, 3, 5)]


# colorize to RGBA
vals = [v for v, _ in STOPS]
rgb = np.array([hex_rgb(c) for _, c in STOPS], dtype="float32")
d = np.clip(np.where(water, depth, 0), vals[0], vals[-1])
img = np.zeros((ny, nx, 4), dtype="uint8")
for k in range(3):
    img[..., k] = np.interp(d, vals, rgb[:, k]).astype("uint8")
img[..., 3] = np.where(water, 215, 0)

mem = gdal.GetDriverByName("MEM").Create("", nx, ny, 4, gdal.GDT_Byte)
for k in range(4):
    mem.GetRasterBand(k + 1).WriteArray(img[..., k])
gdal.GetDriverByName("PNG").CreateCopy("/vsimem/depth.png", mem)
f = gdal.VSIFOpenL("/vsimem/depth.png", "rb")
gdal.VSIFSeekL(f, 0, 2)
size = gdal.VSIFTellL(f)
gdal.VSIFSeekL(f, 0, 0)
png = gdal.VSIFReadL(1, size, f)
gdal.VSIFCloseL(f)
gdal.Unlink("/vsimem/depth.png")
png_url = "data:image/png;base64," + base64.b64encode(png).decode()

# coarse grid for click popups
step = max(1, nx // CLICK_COLUMNS)
small = depth[::step, ::step]
click_grid = [[None if v == -9999 else round(float(v), 1) for v in row] for row in small]
iy, ix = np.unravel_index(np.argmax(np.where(water, depth, -1)), depth.shape)
deep_lat, deep_lon = north + (iy + 0.5) * gt[5], west + (ix + 0.5) * gt[1]
max_depth = float(depth[iy, ix])


# ---------------------------------------------------------------- vectors to GeoJSON
def to_geojson(src, layer, where=None, simplify=None):
    opts = dict(format="GeoJSON", dstSRS="EPSG:4326", layers=[layer],
                layerCreationOptions=["COORDINATE_PRECISION=6"])
    if where:
        opts["where"] = where
    if simplify:
        opts["simplifyTolerance"] = simplify
    gdal.VectorTranslate("/vsimem/tmp.geojson", src, **opts)
    f = gdal.VSIFOpenL("/vsimem/tmp.geojson", "rb")
    gdal.VSIFSeekL(f, 0, 2)
    n = gdal.VSIFTellL(f)
    gdal.VSIFSeekL(f, 0, 0)
    data = json.loads(gdal.VSIFReadL(1, n, f))
    gdal.VSIFCloseL(f)
    gdal.Unlink("/vsimem/tmp.geojson")
    return data


contours = to_geojson(P("contours.gpkg"), "contours",
                      where="CAST(depth_ft AS INTEGER) % 10 = 0", simplify=8)
deep_spots = to_geojson(P("deep_spots.gpkg"), "deep_spots", simplify=8)
print(f"{len(contours['features'])} contour lines, {len(deep_spots['features'])} deep spot areas")


# ---------------------------------------------------------------- map
def build_map():
    m = folium.Map(location=[(north + south) / 2, (west + east) / 2], zoom_start=12,
                   tiles=None, control_scale=True)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
        attr="Esri, HERE, Garmin, OpenStreetMap contributors", name="Light 2D map").add_to(m)
    folium.TileLayer("OpenStreetMap", name="Streets").add_to(m)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Esri World Imagery", name="Satellite").add_to(m)

    folium.raster_layers.ImageOverlay(
        image=png_url, bounds=[[south, west], [north, east]], name="Water depth",
        opacity=1, interactive=False, zindex=2).add_to(m)

    folium.GeoJson(
        contours, name="Depth contours (10 ft)",
        style_function=lambda f: {"color": "#14233c", "weight": 1.2, "opacity": 0.7},
        tooltip=folium.GeoJsonTooltip(fields=["depth_ft"], aliases=["Depth (ft)"]),
    ).add_to(m)

    folium.GeoJson(
        deep_spots, name="Deepest 10%",
        style_function=lambda f: {"color": "#e63946", "weight": 1.5, "fillColor": "#e63946",
                                  "fillOpacity": 0.15},
        tooltip="Deepest 10% of the bottom",
    ).add_to(m)

    folium.Marker(
        [deep_lat, deep_lon], tooltip=f"Deepest point: {max_depth:.0f} ft",
        popup=f"<b>Deepest point</b><br>{max_depth:.1f} ft below NAVD88",
        icon=folium.Icon(color="orange", icon="star"),
    ).add_to(m)

    bcm.LinearColormap([c for _, c in STOPS], index=vals, vmin=vals[0], vmax=vals[-1],
                       caption="Water depth (ft below NAVD88, about mean sea level)").add_to(m)
    plugins.Fullscreen().add_to(m)
    folium.LayerControl(collapsed=False).add_to(m)

    # click anywhere for the depth at that spot
    js = f"""
    window.addEventListener('load', function() {{
      var grid = {json.dumps(click_grid, separators=(',', ':'))};
      var W = {west}, N = {north}, dx = {gt[1] * step}, dy = {gt[5] * step};
      var map = {m.get_name()};
      map.on('click', function(e) {{
        var r = Math.floor((e.latlng.lat - N) / dy), c = Math.floor((e.latlng.lng - W) / dx);
        var v = (grid[r] || [])[c];
        var msg = (v === null || v === undefined) ? 'Land or no data here'
                  : '<b>' + v.toFixed(1) + ' ft</b> deep';
        L.popup().setLatLng(e.latlng).setContent(msg).openOn(map);
      }});
    }});
    """
    m.get_root().script.add_child(Element(js))
    title = ('<div style="position:fixed;top:10px;left:60px;z-index:9999;background:white;'
             'padding:6px 12px;border-radius:6px;box-shadow:0 1px 4px rgba(0,0,0,.3);'
             'font:600 16px Arial">Boca Grande Water Depths'
             '<div style="font:400 11px Arial;color:#555">Click the water for depth. '
             'NOAA CUDEM data. Not for navigation.</div></div>')
    m.get_root().html.add_child(Element(title))
    return m


m = build_map()
out = P("boca_grande_web_map.html")
m.save(out)
print(f"Saved {out} ({os.path.getsize(out) / 1e6:.1f} MB). Double click it to open.")
