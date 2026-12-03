"""
Boca Grande 3D seafloor, in the style of the USGS Puerto Rico Trench model.

Run in the QGIS Python console AFTER the build script has run once.
QGIS > Plugins > Python Console > Show Editor > Open this file > Run.

What it makes (all in C:\\QGIS\\Projects\\BocaGrandDepth)
  1. topobathy_ft.tif: land and seafloor in one surface, feet vs NAVD88.
  2. A "Seafloor relief" layer in your project with a USGS-like color ramp
     (purple deepest, blues, pale shallows, green and tan land) plus hillshade.
  3. Sets that surface as the project terrain for QGIS 3D views,
     with the height stretched 25x so the pass and channels stand out.
  4. boca_grande_3d.html: a 3D model you can spin, tilt and zoom in any
     web browser. Double click it to open.

Then for the QGIS 3D view: View > 3D Map Views > New 3D Map View.
"""

import os
import json

import numpy as np
from osgeo import gdal

from qgis.core import (
    Qgis, QgsProject, QgsRasterLayer, QgsRasterShader, QgsColorRampShader,
    QgsSingleBandPseudoColorRenderer, QgsHillshadeRenderer,
)
from qgis.PyQt.QtGui import QColor, QPainter

OUT = r"C:\QGIS\Projects\BocaGrandDepth"
EXAGGERATION = 25          # QGIS 3D height stretch; the area is flat, so it needs a lot
HTML_Z = 0.15              # browser model height as a share of its width
HTML_COLUMNS = 450         # grid size for the browser model; higher = sharper, slower
M_TO_FT = 3.28084
P = lambda n: os.path.join(OUT, n)


def enum(*paths):
    """First dotted name that exists. QGIS 4 (Qt6) moved many enums."""
    names = {"Qgis": Qgis, "QgsColorRampShader": QgsColorRampShader, "QPainter": QPainter}
    for path in paths:
        head, *rest = path.split(".")
        obj = names[head]
        try:
            for part in rest:
                obj = getattr(obj, part)
            return obj
        except AttributeError:
            continue
    raise AttributeError(f"none of {paths} exist in this QGIS")


LINEAR = enum("Qgis.ShaderInterpolationMethod.Linear", "QgsColorRampShader.Interpolated")
MULTIPLY = enum("QPainter.CompositionMode.CompositionMode_Multiply", "QPainter.CompositionMode_Multiply")

# Color stops in feet (negative = below sea level), close to the USGS figure
STOPS = [
    (-85, "#4b0f8c"), (-70, "#5a1fd6"), (-50, "#1f3fd8"), (-35, "#1663e0"),
    (-22, "#1e88e5"), (-12, "#42a5f5"), (-6, "#7cc4f7"), (-2, "#c6e6fb"),
    (0, "#e8f6fd"), (0.5, "#4caf50"), (5, "#8bc34a"), (12, "#d9b26f"), (25, "#f2e2c4"),
]

# ---------------------------------------------------------------- 1. surface
src = gdal.Open(P("bottom_elev_m.tif"))
gt, prj = src.GetGeoTransform(), src.GetProjection()
elev = src.GetRasterBand(1).ReadAsArray().astype("float32")
src = None
valid = elev != -9999
elev_ft = np.where(valid, elev * M_TO_FT, -9999).astype("float32")

topo = P("topobathy_ft.tif")
proj = QgsProject.instance()
for lyr in list(proj.mapLayers().values()):
    if lyr.name() == "Seafloor relief" or lyr.name() == "Seafloor shading":
        proj.removeMapLayer(lyr.id())
if os.path.exists(topo):
    try:
        os.remove(topo)
    except OSError:
        topo = P("topobathy_ft_new.tif")
ds = gdal.GetDriverByName("GTiff").Create(topo, elev.shape[1], elev.shape[0], 1, gdal.GDT_Float32,
                                          ["COMPRESS=DEFLATE", "TILED=YES"])
ds.SetGeoTransform(gt)
ds.SetProjection(prj)
ds.GetRasterBand(1).SetNoDataValue(-9999)
ds.GetRasterBand(1).WriteArray(elev_ft)
ds = None
lo, hi = float(elev_ft[valid].min()), float(elev_ft[valid].max())
print(f"Surface ready: {lo:.0f} ft to {hi:.0f} ft")

# ---------------------------------------------------------------- 2. QGIS layers
relief = QgsRasterLayer(topo, "Seafloor relief")
ramp = QgsColorRampShader(STOPS[0][0], STOPS[-1][0])
ramp.setColorRampType(LINEAR)
ramp.setColorRampItemList([QgsColorRampShader.ColorRampItem(v, QColor(c), f"{v:g} ft") for v, c in STOPS])
sh = QgsRasterShader()
sh.setRasterShaderFunction(ramp)
relief.setRenderer(QgsSingleBandPseudoColorRenderer(relief.dataProvider(), 1, sh))

shade = QgsRasterLayer(topo, "Seafloor shading")
hr = QgsHillshadeRenderer(shade.dataProvider(), 1, 315, 35)
hr.setZFactor(6)
hr.setMultiDirectional(True)
hr.setOpacity(0.55)
shade.setRenderer(hr)
shade.setBlendMode(MULTIPLY)

proj.addMapLayer(relief, False)
proj.addMapLayer(shade, False)
root = proj.layerTreeRoot()
root.insertLayer(0, relief)
root.insertLayer(0, shade)
print("Added 'Seafloor relief' and 'Seafloor shading' at the top of the layer list")

# ---------------------------------------------------------------- 3. 3D terrain
try:
    from qgis.core import QgsRasterDemTerrainProvider
    tp = QgsRasterDemTerrainProvider()
    tp.setLayer(relief)
    tp.setScale(EXAGGERATION)
    proj.elevationProperties().setTerrainProvider(tp)
    print(f"Project terrain set to the seafloor surface, {EXAGGERATION}x height")
except Exception as e:
    print(f"Could not set terrain automatically ({e}).")
    print("In the 3D view: Configure (wrench) > Terrain > Type DEM (Raster Layer) >"
          f" Seafloor relief, Vertical scale {EXAGGERATION}.")
proj.write()

# ---------------------------------------------------------------- 4. browser model
step = max(1, elev_ft.shape[1] // HTML_COLUMNS)
small = elev_ft[::step, ::step]
z = np.where(small == -9999, np.nan, np.round(small, 1))
ny, nx = z.shape
cell = gt[1] * step                                # feet per grid cell
x = [round(i * cell / 5280, 3) for i in range(nx)]  # miles east
y = [round((ny - 1 - j) * cell / 5280, 3) for j in range(ny)]  # miles north
zlist = [[None if np.isnan(v) else float(v) for v in row] for row in z]

span = STOPS[-1][0] - STOPS[0][0]
colorscale = [[round((v - STOPS[0][0]) / span, 4), c] for v, c in STOPS]
deep_j, deep_i = np.unravel_index(np.nanargmin(z), z.shape)

# depth numbers floating just above the seafloor, like chart soundings
sk = max(1, nx // 14)
snd_x, snd_y, snd_z, snd_t, snd_c = [], [], [], [], []
for j in range(sk // 2, ny, sk):
    for i in range(sk // 2, nx, sk):
        v = z[j, i]
        if not np.isnan(v) and v < -1:
            snd_x.append(x[i]); snd_y.append(y[j])
            snd_z.append(float(v) + 0.08 * (hi - lo)); snd_t.append(f"{abs(v):.0f}")
            snd_c.append("#0b1f3a" if v > -25 else "#ffffff")   # dark on light water, white on deep
stretch = HTML_Z * x[-1] * 5280 / (hi - lo)
figure = {
    "data": [{
        "type": "surface", "x": x, "y": y, "z": zlist,
        "colorscale": colorscale, "cmin": STOPS[0][0], "cmax": STOPS[-1][0],
        "colorbar": {"title": {"text": "Feet"}, "len": 0.6},
        "lighting": {"ambient": 0.55, "diffuse": 0.8, "specular": 0.15, "roughness": 0.9},
        "lightposition": {"x": -1e5, "y": 1e5, "z": 5e4},
        "hovertemplate": "%{z:.0f} ft (negative = below sea level)<extra></extra>",
        # depth chart lines: one contour every 10 ft below sea level, drawn on the surface
        "contours": {"z": {"show": True, "start": -80, "end": -10, "size": 10,
                           "color": "rgba(10,20,40,0.75)", "width": 2,
                           "highlightcolor": "#ffc400", "project": {"z": False}}},
    }, {
        "type": "scatter3d", "mode": "markers+text",
        "x": [x[deep_i]], "y": [y[deep_j]], "z": [float(z[deep_j, deep_i]) + 0.6 * (hi - lo)],
        "text": [f"Deepest: {abs(z[deep_j, deep_i]):.0f} ft"], "textposition": "top center",
        "marker": {"size": 6, "color": "#ffc400"}, "hoverinfo": "text",
        "textfont": {"color": "#ffc400", "size": 14},
    }, {
        "type": "scatter3d", "mode": "text", "x": snd_x, "y": snd_y, "z": snd_z,
        "text": snd_t, "textfont": {"color": snd_c, "size": 11},
        "hovertemplate": "%{text} ft deep<extra></extra>", "showlegend": False,
    }],
    "layout": {
        "title": {"text": "Boca Grande seafloor, 3D (height stretched about %dx)" % stretch},
        "paper_bgcolor": "#0b1626", "showlegend": False, "font": {"color": "#e8eef7"},
        "margin": {"l": 0, "r": 0, "t": 40, "b": 0},
        "scene": {
            "xaxis": {"title": "Miles east", "showbackground": False},
            "yaxis": {"title": "Miles north", "showbackground": False},
            "zaxis": {"title": "Feet", "showbackground": False},
            "aspectmode": "manual",
            "aspectratio": {"x": 1, "y": round(y[0] / x[-1], 3), "z": HTML_Z},
            "camera": {"eye": {"x": 0.9, "y": -1.5, "z": 0.9}},
        },
    },
}
html = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Boca Grande 3D seafloor</title>
<script src="https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"></script>
<style>html,body{{margin:0;height:100%;background:#0b1626}}#m{{width:100%;height:100%}}</style>
</head><body><div id="m"></div>
<script>var f={json.dumps(figure)};Plotly.newPlot('m',f.data,f.layout,{{responsive:true}});</script>
</body></html>"""
with open(P("boca_grande_3d.html"), "w", encoding="utf-8") as fh:
    fh.write(html)
print(f"3D browser model saved: {P('boca_grande_3d.html')}")
print("For the QGIS 3D view: View > 3D Map Views > New 3D Map View")
