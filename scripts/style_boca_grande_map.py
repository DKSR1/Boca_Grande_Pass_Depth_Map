"""
Boca Grande depth map: finished styling + print layout.

Run AFTER boca_grande_map.py has finished once.
QGIS > Plugins > Python Console > Show Editor > Open this file > Run.

What it does
  - Bathymetry color ramp in fixed depth steps (shallow aqua to deep navy)
  - Hillshade of the bottom so channels and the pass look 3D
  - Contours: thin every 5 ft, bold and labeled every 10 ft
  - A marker and label on the deepest point
  - A print layout (Letter, landscape) with title, legend, scale bar,
    north arrow and source note
  - Exports boca_grande_depths.png (300 dpi) and .pdf, and saves the project

To tweak later: Project > Layout Manager > "Boca Grande depths".
"""

import os

import numpy as np
from osgeo import gdal

from qgis.core import (
    QgsProject, QgsRasterLayer, QgsVectorLayer, QgsFeature, QgsGeometry, QgsPointXY,
    QgsField, QgsRasterShader, QgsColorRampShader, QgsSingleBandPseudoColorRenderer,
    QgsHillshadeRenderer, QgsRuleBasedRenderer, QgsLineSymbol, QgsMarkerSymbol,
    QgsFillSymbol, QgsSingleSymbolRenderer, QgsPalLayerSettings, QgsTextFormat,
    QgsTextBufferSettings, QgsVectorLayerSimpleLabeling, QgsPrintLayout,
    QgsLayoutItemMap, QgsLayoutItemLabel, QgsLayoutItemLegend, QgsLayoutItemScaleBar,
    QgsLayoutItemPicture, QgsLayoutItemPage, QgsLayoutPoint, QgsLayoutSize,
    QgsUnitTypes, QgsLayoutExporter, QgsRectangle, QgsCoordinateReferenceSystem,
)
from qgis.PyQt.QtCore import QVariant, QMetaType
from qgis.core import Qgis
from qgis.PyQt.QtGui import QColor, QFont, QPainter


def enum(*paths):
    """Return the first enum path that exists. QGIS 4 (Qt6) moved many enums."""
    for path in paths:
        try:
            return eval(path)
        except AttributeError:
            continue
    raise AttributeError(f"none of {paths} exist in this QGIS")


MULTIPLY = enum("QPainter.CompositionMode.CompositionMode_Multiply", "QPainter.CompositionMode_Multiply")
BOLD = enum("QFont.Weight.Bold", "QFont.Bold")
LINEAR = enum("Qgis.ShaderInterpolationMethod.Linear", "QgsColorRampShader.Interpolated")
ON_LINE = enum("Qgis.LabelPlacement.Line", "QgsPalLayerSettings.Line")
LANDSCAPE = enum("QgsLayoutItemPage.Orientation.Landscape", "QgsLayoutItemPage.Landscape")
MM = enum("Qgis.LayoutUnit.Millimeters", "QgsUnitTypes.LayoutMillimeters")
MILES = enum("Qgis.DistanceUnit.Miles", "QgsUnitTypes.DistanceMiles")
STRING = enum("QMetaType.Type.QString", "QVariant.String")

# Same folder the build script used. The first one that exists wins.
CANDIDATES = [
    r"C:\QGIS\Projects\BocaGrandeDepths",
    os.path.join(os.path.expanduser("~"), "QGIS", "Projects", "BocaGrandeDepths"),
    os.path.join(os.path.expanduser("~"), "Documents", "BocaGrandeDepths"),
]
OUT = next((d for d in CANDIDATES if os.path.exists(os.path.join(d, "depth_ft.tif"))), None)
if OUT is None:
    raise Exception("Can't find depth_ft.tif. Put your output folder at the top of CANDIDATES.")
P = lambda n: os.path.join(OUT, n)
EPSG = 2237
TITLE = "Boca Grande Water Depths"
SUBTITLE = "Gasparilla Island, Boca Grande Pass and Gasparilla Sound, Florida"
print(f"Using {OUT}")

# close the open project first, so Windows lets us overwrite its files
QgsProject.instance().clear()

# ---------------------------------------------------------------- data prep
ds = gdal.Open(P("depth_ft.tif"))
gt = ds.GetGeoTransform()
arr = ds.GetRasterBand(1).ReadAsArray()
water = arr != -9999
max_depth = float(arr[water].max())
iy, ix = np.unravel_index(np.argmax(np.where(water, arr, -1)), arr.shape)
deep_x, deep_y = gt[0] + (ix + 0.5) * gt[1], gt[3] + (iy + 0.5) * gt[5]

# bottom surface for hillshade: negative feet, land left empty
neg = np.where(water, -arr, -9999).astype("float32")
drv = gdal.GetDriverByName("GTiff")
import glob, time
for old_file in glob.glob(P("bottom_ft*.tif")):
    try:
        os.remove(old_file)
    except OSError:
        pass   # still open in QGIS, harmless
BOTTOM_TIF = P(f"bottom_ft_{int(time.time())}.tif")
bottom = drv.Create(BOTTOM_TIF, ds.RasterXSize, ds.RasterYSize, 1, gdal.GDT_Float32,
                    ["COMPRESS=DEFLATE", "TILED=YES"])
bottom.SetGeoTransform(gt)
bottom.SetProjection(ds.GetProjection())
bottom.GetRasterBand(1).SetNoDataValue(-9999)
bottom.GetRasterBand(1).WriteArray(neg)
bottom = None
ds = None

# ---------------------------------------------------------------- project
proj = QgsProject.instance()
proj.read(P("boca_grande_depths.qgz"))
proj.setCrs(QgsCoordinateReferenceSystem(f"EPSG:{EPSG}"))
root = proj.layerTreeRoot()


def layer_named(prefix):
    for lyr in proj.mapLayers().values():
        if lyr.name().startswith(prefix):
            return lyr
    return None


def drop(prefix):
    lyr = layer_named(prefix)
    if lyr:
        proj.removeMapLayer(lyr.id())


for old in ("Bottom relief", "Deepest point", "Esri World Imagery", "Basemap"):
    drop(old)

# flat 2D basemap at the bottom. Swap BASEMAP_URL for another style if you like:
#   Esri light gray: .../Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}
#   OpenStreetMap:   https://tile.openstreetmap.org/{z}/{x}/{y}.png
BASEMAP_URL = ("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/"
               "World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}")
base = QgsRasterLayer(f"type=xyz&url={BASEMAP_URL}&zmax=16&zmin=0", "Basemap", "wms")
proj.addMapLayer(base, False)
root.addLayer(base)   # added last = drawn underneath everything

# depth raster: fixed bathymetry steps
depth = layer_named("Water depth")
stops = [
    (0, "#e6f9fb", "0 ft"), (3, "#b8eef3", "3 ft"), (6, "#86dde8", "6 ft"),
    (10, "#4fc3dc", "10 ft"), (15, "#2a9fd0", "15 ft"), (25, "#1f74b8", "25 ft"),
    (40, "#1b4f93", "40 ft"), (60, "#12306a", "60 ft"),
    (max(max_depth, 61), "#08183f", f"{max_depth:.0f} ft"),
]
ramp = QgsColorRampShader(0, stops[-1][0])
ramp.setColorRampType(LINEAR)
ramp.setColorRampItemList([QgsColorRampShader.ColorRampItem(v, QColor(c), lbl) for v, c, lbl in stops])
shader = QgsRasterShader()
shader.setRasterShaderFunction(ramp)
rend = QgsSingleBandPseudoColorRenderer(depth.dataProvider(), 1, shader)
rend.setOpacity(0.9)
depth.setRenderer(rend)
depth.setName("Water depth (ft)")

# hillshade on top of the colors, multiply blend
hs = QgsRasterLayer(BOTTOM_TIF, "Bottom relief")
hr = QgsHillshadeRenderer(hs.dataProvider(), 1, 315, 45)
hr.setZFactor(3)
hr.setOpacity(0.35)
hs.setRenderer(hr)
hs.setBlendMode(MULTIPLY)
proj.addMapLayer(hs, False)
idx = [n.layerId() for n in root.findLayers()].index(depth.id())
root.insertLayer(idx, hs)

# contours: thin 5 ft, bold 10 ft with labels
cont = layer_named("Depth contours")
rroot = QgsRuleBasedRenderer.Rule(None)
major = QgsRuleBasedRenderer.Rule(QgsLineSymbol.createSimple({"color": "20,35,60,200", "width": "0.35"}),
                                  filterExp='"depth_ft" % 10 = 0', label="Every 10 ft")
minor = QgsRuleBasedRenderer.Rule(QgsLineSymbol.createSimple({"color": "20,35,60,110", "width": "0.15"}),
                                  filterExp='"depth_ft" % 10 <> 0', label="Every 5 ft")
rroot.appendChild(major)
rroot.appendChild(minor)
cont.setRenderer(QgsRuleBasedRenderer(rroot))
cont.setName("Depth contours")
lab = QgsPalLayerSettings()
lab.isExpression = True
lab.fieldName = "CASE WHEN \"depth_ft\" % 10 = 0 THEN format_number(\"depth_ft\", 0) || ' ft' END"
lab.placement = ON_LINE
fmt = QgsTextFormat()
fmt.setFont(QFont("Arial"))
fmt.setSize(7)
fmt.setColor(QColor("#14233c"))
buf = QgsTextBufferSettings()
buf.setEnabled(True)
buf.setSize(0.8)
buf.setColor(QColor(255, 255, 255, 220))
fmt.setBuffer(buf)
lab.setFormat(fmt)
cont.setLabeling(QgsVectorLayerSimpleLabeling(lab))
cont.setLabelsEnabled(True)

# deep spots: outline only
deep = layer_named("Deep spots")
deep.setRenderer(QgsSingleSymbolRenderer(QgsFillSymbol.createSimple(
    {"color": "230,57,70,40", "outline_color": "230,57,70", "outline_width": "0.35"})))

# deepest point marker + label
pt = QgsVectorLayer(f"Point?crs=EPSG:{EPSG}", "Deepest point", "memory")
pt.dataProvider().addAttributes([QgsField("label", STRING)])
pt.updateFields()
f = QgsFeature(pt.fields())
f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(deep_x, deep_y)))
f["label"] = f"Deepest: {max_depth:.0f} ft"
pt.dataProvider().addFeatures([f])
pt.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol.createSimple(
    {"name": "star", "color": "255,200,0", "outline_color": "60,40,0", "size": "5"})))
pl = QgsPalLayerSettings()
pl.fieldName = "label"
pfmt = QgsTextFormat()
pfmt.setFont(QFont("Arial", 9, BOLD))
pfmt.setSize(9)
pbuf = QgsTextBufferSettings()
pbuf.setEnabled(True)
pbuf.setSize(1.2)
pbuf.setColor(QColor("white"))
pfmt.setBuffer(pbuf)
pl.setFormat(pfmt)
pl.dist = 2
pt.setLabeling(QgsVectorLayerSimpleLabeling(pl))
pt.setLabelsEnabled(True)
# save the point so the project keeps it
from qgis.core import QgsVectorFileWriter, QgsCoordinateTransformContext
opts = QgsVectorFileWriter.SaveVectorOptions()
opts.driverName = "GPKG"
QgsVectorFileWriter.writeAsVectorFormatV3(pt, P("deepest_point.gpkg"), QgsCoordinateTransformContext(), opts)
ptf = QgsVectorLayer(P("deepest_point.gpkg"), "Deepest point", "ogr")
ptf.setRenderer(pt.renderer().clone())
ptf.setLabeling(pt.labeling().clone())
ptf.setLabelsEnabled(True)
proj.addMapLayer(ptf)

# ---------------------------------------------------------------- print layout
lm = proj.layoutManager()
old = lm.layoutByName("Boca Grande depths")
if old:
    lm.removeLayout(old)
layout = QgsPrintLayout(proj)
layout.initializeDefaults()
layout.setName("Boca Grande depths")
layout.pageCollection().page(0).setPageSize("Letter", LANDSCAPE)
lm.addLayout(layout)

title = QgsLayoutItemLabel(layout)
title.setText(TITLE)
title.setFont(QFont("Arial", 22, BOLD))
title.attemptMove(QgsLayoutPoint(10, 7, MM))
title.attemptResize(QgsLayoutSize(260, 11, MM))
layout.addLayoutItem(title)

sub = QgsLayoutItemLabel(layout)
sub.setText(SUBTITLE)
sub.setFont(QFont("Arial", 11))
sub.attemptMove(QgsLayoutPoint(10, 18, MM))
sub.attemptResize(QgsLayoutSize(260, 7, MM))
layout.addLayoutItem(sub)

mp = QgsLayoutItemMap(layout)
mp.attemptMove(QgsLayoutPoint(10, 27, MM))
mp.attemptResize(QgsLayoutSize(190, 180, MM))
mp.setFrameEnabled(True)
ext = depth.extent()
mp.setExtent(QgsRectangle(ext))
mp.zoomToExtent(ext)
layout.addLayoutItem(mp)

legend = QgsLayoutItemLegend(layout)
legend.setTitle("Legend")
legend.setLinkedMap(mp)
legend.setAutoUpdateModel(False)
lroot = legend.model().rootGroup()
for prefix in ("Basemap", "Bottom relief", "500 ft squares"):
    lyr = layer_named(prefix)
    if lyr:
        lroot.removeLayer(lyr)
legend.attemptMove(QgsLayoutPoint(207, 27, MM))
layout.addLayoutItem(legend)
legend.adjustBoxSize()

north = QgsLayoutItemPicture(layout)
north.setPicturePath(":/images/north_arrows/layout_default_north_arrow.svg")
north.attemptMove(QgsLayoutPoint(230, 150, MM))
north.attemptResize(QgsLayoutSize(14, 20, MM))
north.setLinkedMap(mp)
layout.addLayoutItem(north)

sb = QgsLayoutItemScaleBar(layout)
sb.setStyle("Single Box")
sb.setLinkedMap(mp)
sb.setUnits(MILES)
sb.setUnitLabel("mi")
sb.setUnitsPerSegment(0.5)
sb.setNumberOfSegments(4)
sb.setNumberOfSegmentsLeft(0)
sb.attemptMove(QgsLayoutPoint(207, 175, MM))
layout.addLayoutItem(sb)
sb.update()

note = QgsLayoutItemLabel(layout)
note.setText(
    "Depth in feet below NAVD88 (about mean sea level), not adjusted for tide.\n"
    "Source: NOAA NCEI CUDEM 1/9 arc-second topobathy. Basemap: Esri.\n"
    "For study only. Not for navigation.")
note.setFont(QFont("Arial", 7))
note.attemptMove(QgsLayoutPoint(207, 190, MM))
note.attemptResize(QgsLayoutSize(65, 17, MM))
layout.addLayoutItem(note)

# ---------------------------------------------------------------- export + save
exp = QgsLayoutExporter(layout)
img = QgsLayoutExporter.ImageExportSettings()
img.dpi = 300
r1 = exp.exportToImage(P("boca_grande_depths.png"), img)
r2 = exp.exportToPdf(P("boca_grande_depths.pdf"), QgsLayoutExporter.PdfExportSettings())
proj.write(P("boca_grande_depths.qgz"))
iface.openLayoutDesigner(layout)
print(f"PNG export: {'ok' if r1 == 0 else r1}, PDF export: {'ok' if r2 == 0 else r2}")
print(f"Deepest point {max_depth:.0f} ft. Files in {OUT}")
