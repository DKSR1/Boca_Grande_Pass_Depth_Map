"""
3D depth numbers for the QGIS 3D map view.

The QGIS 3D view does not draw text labels from vector layers, so this script
bakes the depth numbers into a transparent image layer that lies on the map.
The 3D view drapes image layers over the seafloor, so the numbers follow the
floor's shape, the same way the depth colors and contours do.

Before running:
  1. Open C:\\QGIS\\Projects\\BocaGrandDepth\\boca_grande_depths.qgz
  2. Run 3d_seafloor.py once (it builds the 3D floor surface)
  3. Open a 3D view: View > 3D Map Views > New 3D Map View
Then run this file from the Python console editor.

Settings below: SPACING_FT (distance between numbers) and TEXT_FT (height of
the numbers in feet on the ground; bigger = readable from farther away).
"""

import os

import numpy as np
from osgeo import gdal, ogr, osr

from qgis.core import (
    Qgis, QgsProject, QgsVectorLayer, QgsRasterLayer, QgsMapThemeCollection,
    QgsPalLayerSettings, QgsTextFormat, QgsTextBufferSettings, QgsVectorLayerSimpleLabeling,
    QgsNullSymbolRenderer, QgsMapSettings, QgsMapRendererCustomPainterJob, QgsUnitTypes,
)
from qgis.PyQt.QtGui import QFont, QColor, QImage, QPainter
from qgis.PyQt.QtCore import QSize, Qt

OUT = r"C:\QGIS\Projects\BocaGrandDepth"
SPACING_FT = 2000         # one number per block this wide
TEXT_FT = 260             # number height on the ground, in feet
MIN_DEPTH_FT = 2          # skip very shallow water
IMAGE_WIDTH = 6000        # pixels; higher = sharper numbers, bigger file
THEME = "3D depth chart"
P = lambda n: os.path.join(OUT, n)
proj = QgsProject.instance()
root = proj.layerTreeRoot()


def enum(*paths):
    """First dotted name that exists. QGIS 4 (Qt6) moved many enums."""
    names = {"Qgis": Qgis, "QFont": QFont, "QImage": QImage, "Qt": Qt, "QgsUnitTypes": QgsUnitTypes}
    for path in paths:
        head, *rest = path.split(".")
        obj = names.get(head)
        try:
            for part in rest:
                obj = getattr(obj, part)
            return obj
        except AttributeError:
            continue
    raise AttributeError(f"none of {paths} exist in this QGIS")


MAP_UNITS = enum("Qgis.RenderUnit.MapUnits", "QgsUnitTypes.RenderMapUnits")
BOLD = enum("QFont.Weight.Bold", "QFont.Bold")
ARGB = enum("QImage.Format.Format_ARGB32", "QImage.Format_ARGB32")
TRANSPARENT = enum("Qt.GlobalColor.transparent", "Qt.transparent")


def find(prefix):
    for lyr in proj.mapLayers().values():
        if lyr.name().startswith(prefix):
            return lyr
    return None


# clean up the earlier attempts (yellow spheres, crowded soundings, old image)
for old in ("Soundings (ft)", "3D depth numbers", "Depth numbers"):
    lyr = find(old)
    while lyr:
        proj.removeMapLayer(lyr.id())
        lyr = find(old)

# ---------------------------------------------------------------- 1. points
ds = gdal.Open(P("depth_ft.tif"))
gt = ds.GetGeoTransform()
arr = ds.GetRasterBand(1).ReadAsArray()
wkt = ds.GetProjection()
nx, ny = ds.RasterXSize, ds.RasterYSize
ds = None
xmin, ymax = gt[0], gt[3]
xmax, ymin = xmin + nx * gt[1], ymax + ny * gt[5]
step = max(1, int(round(SPACING_FT / gt[1])))
half = step // 2

path = P("depth_numbers.gpkg")
if os.path.exists(path):
    try:
        os.remove(path)
    except OSError:
        path = P("depth_numbers_new.gpkg")
out = ogr.GetDriverByName("GPKG").CreateDataSource(path)
srs = osr.SpatialReference()
srs.ImportFromWkt(wkt)
lyr = out.CreateLayer("depth_numbers", srs, ogr.wkbPoint)
lyr.CreateField(ogr.FieldDefn("depth_ft", ogr.OFTReal))
n = 0
for r in range(half, ny, step):
    for c in range(half, nx, step):
        r0, c0 = max(0, r - half), max(0, c - half)
        block = arr[r0: r + half, c0: c + half]
        wet = np.where(block != -9999, block, -1)
        if wet.max() < MIN_DEPTH_FT:
            continue
        br, bc = np.unravel_index(np.argmax(wet), wet.shape)   # deepest spot in the block
        f = ogr.Feature(lyr.GetLayerDefn())
        f.SetField("depth_ft", round(float(wet[br, bc]), 1))
        g = ogr.Geometry(ogr.wkbPoint)
        g.AddPoint_2D(xmin + (c0 + bc + 0.5) * gt[1], ymax + (r0 + br + 0.5) * gt[5])
        f.SetGeometry(g)
        lyr.CreateFeature(f)
        n += 1
out = None
print(f"{n} depth numbers, one per {SPACING_FT} ft block (deepest spot in each)")

pts = QgsVectorLayer(path + "|layername=depth_numbers", "tmp numbers", "ogr")
pts.setRenderer(QgsNullSymbolRenderer())          # numbers only, no dots
lab = QgsPalLayerSettings()
lab.isExpression = True
lab.fieldName = 'format_number("depth_ft", 0)'
fmt = QgsTextFormat()
fmt.setFont(QFont("Arial", 12, BOLD))
fmt.setSize(TEXT_FT)
fmt.setSizeUnit(MAP_UNITS)                         # size in feet on the ground
fmt.setColor(QColor("#0b1f3a"))
buf = QgsTextBufferSettings()
buf.setEnabled(True)
buf.setSize(TEXT_FT * 0.12)
buf.setSizeUnit(MAP_UNITS)
buf.setColor(QColor(255, 255, 255, 240))
fmt.setBuffer(buf)
lab.setFormat(fmt)
pts.setLabeling(QgsVectorLayerSimpleLabeling(lab))
pts.setLabelsEnabled(True)

# ---------------------------------------------------------------- 2. bake to an image
width = IMAGE_WIDTH
height = int(round(width * (ymax - ymin) / (xmax - xmin)))
ms = QgsMapSettings()
ms.setLayers([pts])
ms.setDestinationCrs(pts.crs())
from qgis.core import QgsRectangle
ms.setExtent(QgsRectangle(xmin, ymin, xmax, ymax))
ms.setOutputSize(QSize(width, height))
ms.setBackgroundColor(QColor(0, 0, 0, 0))
img = QImage(QSize(width, height), ARGB)
img.fill(TRANSPARENT)
painter = QPainter(img)
job = QgsMapRendererCustomPainterJob(ms, painter)
job.renderSynchronously()
painter.end()
png = P("depth_numbers_tmp.png")
img.save(png)

tif = P("depth_numbers.tif")
if os.path.exists(tif):
    try:
        os.remove(tif)
    except OSError:
        tif = P("depth_numbers_new.tif")
gdal.Translate(tif, png, outputSRS=wkt, outputBounds=[xmin, ymax, xmax, ymin],
               creationOptions=["COMPRESS=DEFLATE", "TILED=YES"])
os.remove(png)
print(f"Numbers baked into {os.path.basename(tif)} ({width} x {height} px)")

img_layer = QgsRasterLayer(tif, "Depth numbers")
proj.addMapLayer(img_layer, False)
root.insertLayer(0, img_layer)

# ---------------------------------------------------------------- 3. floor setup
drape = ["Depth numbers", "Seafloor shading", "Water depth", "Depth contours", "Basemap"]
for node in root.findLayers():
    node.setItemVisibilityChecked(any(node.name().startswith(p) for p in drape))
rec = QgsMapThemeCollection.createThemeFromCurrentState(root, iface.layerTreeView().layerTreeModel())
themes = proj.mapThemeCollection()
if themes.hasMapTheme(THEME):
    themes.update(THEME, rec)
else:
    themes.insert(THEME, rec)

views = []
try:
    views = list(iface.mapCanvases3D())
except Exception:
    pass
for v in views:
    s = v.mapSettings()
    try:
        s.setTerrainMapTheme(THEME)
        try:
            s.setMapTileResolution(2048)   # sharper floor image so numbers stay crisp
        except Exception:
            pass
    except Exception as e:
        print(f"Couldn't update an open 3D view ({e})")
print(f"Updated {len(views)} open 3D view(s)" if views else
      "No 3D view open. Open one (View > 3D Map Views > New 3D Map View).")

proj.write()
print("Saved. In the 3D view, pick '3D depth chart' under the eye (Map Themes) button if needed.")
