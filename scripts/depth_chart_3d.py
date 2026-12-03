"""
Put the depth chart on the 3D seafloor (QGIS 3D map view).

Run AFTER 3d_seafloor.py, with boca_grande_depths.qgz open.
Best: open a 3D view first (View > 3D Map Views > New 3D Map View), then run this.
QGIS > Plugins > Python Console > Show Editor > Open this file > Run.

What it does
  1. Adds the NOAA nautical chart (official charted soundings and channels)
     as a layer, if NOAA's chart service answers.
  2. Makes two map themes the 3D view can drape over the terrain:
       "3D depth chart":  depth colors + shading + 10 ft contours + deep spots
       "3D NOAA chart":   the NOAA nautical chart + shading
  3. Switches every open 3D view to "3D depth chart".
  4. Builds a print layout "Boca Grande 3D depth chart": the 3D view with a
     depth legend, title and notes, and exports boca_grande_3d_chart.png.

Switch themes later from the 3D window toolbar (the eye icon, "Map Themes").
"""

import os

import numpy as np
from osgeo import gdal, ogr, osr

from qgis.core import (
    QgsVectorLayer, QgsPalLayerSettings, QgsTextFormat, QgsTextBufferSettings,
    QgsVectorLayerSimpleLabeling, QgsSingleSymbolRenderer, QgsMarkerSymbol,
    Qgis, QgsProject, QgsRasterLayer, QgsMapThemeCollection, QgsPrintLayout,
    QgsLayoutItemLabel, QgsLayoutItemLegend, QgsLayoutItemPage, QgsLayoutPoint,
    QgsLayoutSize, QgsLayoutExporter, QgsUnitTypes,
)
from qgis.PyQt.QtGui import QFont, QColor

OUT = r"C:\QGIS\Projects\BocaGrandDepth"
P = lambda n: os.path.join(OUT, n)
SOUNDING_FT = 1200   # spacing of depth numbers in feet; smaller = more numbers
NOAA_CHART = "https://gis.charttools.noaa.gov/arcgis/rest/services/MCS/NOAAChartDisplay/MapServer"


def enum(*paths):
    """First dotted name that exists. QGIS 4 (Qt6) moved many enums."""
    names = {"Qgis": Qgis, "QgsLayoutItemPage": QgsLayoutItemPage, "QgsUnitTypes": QgsUnitTypes,
             "QFont": QFont}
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


MM = enum("Qgis.LayoutUnit.Millimeters", "QgsUnitTypes.LayoutMillimeters")
LANDSCAPE = enum("QgsLayoutItemPage.Orientation.Landscape", "QgsLayoutItemPage.Landscape")
BOLD = enum("QFont.Weight.Bold", "QFont.Bold")

proj = QgsProject.instance()
root = proj.layerTreeRoot()


def find(prefix):
    for lyr in proj.mapLayers().values():
        if lyr.name().startswith(prefix):
            return lyr
    return None


# ---------------------------------------------------------------- 1. NOAA chart
chart = find("NOAA nautical chart")
if chart is None:
    for layer_id in ("0", "1"):
        uri = f"crs='EPSG:3857' format='PNG32' layer='{layer_id}' url='{NOAA_CHART}'"
        cand = QgsRasterLayer(uri, "NOAA nautical chart", "arcgismapserver")
        if cand.isValid():
            chart = cand
            proj.addMapLayer(chart, False)
            root.insertLayer(0, chart)
            root.findLayer(chart.id()).setItemVisibilityChecked(False)
            print("Added NOAA nautical chart layer")
            break
    if chart is None:
        print("NOAA chart service didn't answer. To add it by hand: Layer > Add Layer >"
              f" Add ArcGIS REST Server Layer > New, URL {NOAA_CHART}")

# ---------------------------------------------------------------- 1b. soundings
# depth numbers on a regular grid, like the small numbers on a nautical chart
ds = gdal.Open(P("depth_ft.tif"))
gt = ds.GetGeoTransform()
arr = ds.GetRasterBand(1).ReadAsArray()
srs_wkt = ds.GetProjection()
ds = None
step = max(1, int(round(SOUNDING_FT / gt[1])))
for lyr in list(proj.mapLayers().values()):
    if lyr.name() == "Soundings (ft)":
        proj.removeMapLayer(lyr.id())
spath = P("soundings.gpkg")
if os.path.exists(spath):
    try:
        os.remove(spath)
    except OSError:
        spath = P("soundings_new.gpkg")
sds = ogr.GetDriverByName("GPKG").CreateDataSource(spath)
srs = osr.SpatialReference()
srs.ImportFromWkt(srs_wkt)
sl = sds.CreateLayer("soundings", srs, ogr.wkbPoint)
sl.CreateField(ogr.FieldDefn("depth_ft", ogr.OFTReal))
count = 0
for r in range(step // 2, arr.shape[0], step):
    for c in range(step // 2, arr.shape[1], step):
        v = float(arr[r, c])
        if v == -9999 or v < 1:
            continue
        f = ogr.Feature(sl.GetLayerDefn())
        f.SetField("depth_ft", round(v, 1))
        pt = ogr.Geometry(ogr.wkbPoint)
        pt.AddPoint_2D(gt[0] + (c + 0.5) * gt[1], gt[3] + (r + 0.5) * gt[5])
        f.SetGeometry(pt)
        sl.CreateFeature(f)
        count += 1
sds = None
snd = QgsVectorLayer(spath + "|layername=soundings", "Soundings (ft)", "ogr")
snd.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol.createSimple(
    {"name": "circle", "size": "0.6", "color": "20,35,60", "outline_style": "no"})))
lab = QgsPalLayerSettings()
lab.isExpression = True
lab.fieldName = 'format_number("depth_ft", 0)'
fmt = QgsTextFormat()
fmt.setFont(QFont("Arial", 9, BOLD))
fmt.setSize(9)
fmt.setColor(QColor("#0b1f3a"))
buf = QgsTextBufferSettings()
buf.setEnabled(True)
buf.setSize(1.0)
buf.setColor(QColor(255, 255, 255, 230))
fmt.setBuffer(buf)
lab.setFormat(fmt)
lab.dist = 0.8
snd.setLabeling(QgsVectorLayerSimpleLabeling(lab))
snd.setLabelsEnabled(True)
proj.addMapLayer(snd, False)
root.insertLayer(0, snd)
print(f"Added {count} depth numbers every {SOUNDING_FT} ft (layer 'Soundings (ft)')")

# bigger contour labels so they read in 3D too
cont = find("Depth contours")
if cont is not None and cont.labeling() is not None:
    cl = cont.labeling().settings()
    cf = cl.format()
    cf.setSize(9)
    cl.setFormat(cf)
    cont.setLabeling(QgsVectorLayerSimpleLabeling(cl))
    cont.setLabelsEnabled(True)

# ---------------------------------------------------------------- 2. map themes
depth_parts = ["Soundings", "Seafloor shading", "Water depth", "Depth contours", "Deep spots",
               "Deepest point", "Basemap"]
chart_parts = ["Seafloor shading", "NOAA nautical chart", "Soundings"]
model = iface.layerTreeView().layerTreeModel()
before = {n.layerId(): n.isVisible() for n in root.findLayers()}


def make_theme(name, parts):
    for node in root.findLayers():
        node.setItemVisibilityChecked(any(node.name().startswith(p) for p in parts))
    rec = QgsMapThemeCollection.createThemeFromCurrentState(root, model)
    themes = proj.mapThemeCollection()
    if themes.hasMapTheme(name):
        themes.update(name, rec)
    else:
        themes.insert(name, rec)


make_theme("3D depth chart", depth_parts)
if chart is not None:
    make_theme("3D NOAA chart", chart_parts)
for node in root.findLayers():
    node.setItemVisibilityChecked(before.get(node.layerId(), True))
print("Map themes ready: '3D depth chart'" + (" and '3D NOAA chart'" if chart else ""))

# ---------------------------------------------------------------- 3. open 3D views
canvases = []
try:
    canvases = list(iface.mapCanvases3D())
except Exception:
    pass
for c in canvases:
    try:
        c.mapSettings().setTerrainMapTheme("3D depth chart")
        c.mapSettings().setShowLabels(True)   # draw the depth numbers on the 3D terrain
    except Exception as e:
        print(f"Couldn't switch a 3D view automatically ({e})")
if canvases:
    print(f"Switched {len(canvases)} open 3D view(s) to '3D depth chart'")
else:
    print("No 3D view open. Open one (View > 3D Map Views > New 3D Map View), then run"
          " this script again so it turns on the theme and the depth numbers.")

# ---------------------------------------------------------------- 4. 3D print layout
if canvases:
    try:
        from qgis._3d import QgsLayoutItem3DMap, Qgs3DMapSettings
        lm = proj.layoutManager()
        old = lm.layoutByName("Boca Grande 3D depth chart")
        if old:
            lm.removeLayout(old)
        lay = QgsPrintLayout(proj)
        lay.initializeDefaults()
        lay.setName("Boca Grande 3D depth chart")
        lay.pageCollection().page(0).setPageSize("Letter", LANDSCAPE)
        lm.addLayout(lay)

        t = QgsLayoutItemLabel(lay)
        t.setText("Boca Grande Seafloor, 3D Depth Chart")
        t.setFont(QFont("Arial", 20, BOLD))
        t.attemptMove(QgsLayoutPoint(10, 6, MM))
        t.attemptResize(QgsLayoutSize(260, 10, MM))
        lay.addLayoutItem(t)

        m3 = QgsLayoutItem3DMap(lay)
        m3.setMapSettings(Qgs3DMapSettings(canvases[0].mapSettings()))
        m3.setCameraPose(canvases[0].cameraController().cameraPose())
        m3.attemptMove(QgsLayoutPoint(10, 20, MM))
        m3.attemptResize(QgsLayoutSize(200, 185, MM))
        m3.setFrameEnabled(True)
        lay.addLayoutItem(m3)

        lg = QgsLayoutItemLegend(lay)
        lg.setTitle("Depth chart")
        lg.setAutoUpdateModel(False)
        lroot = lg.model().rootGroup()
        for node in list(lroot.findLayers()):
            if not any(node.name().startswith(p) for p in ("Water depth", "Depth contours",
                                                           "Deep spots", "Deepest point")):
                lroot.removeLayer(node.layer())
        lg.attemptMove(QgsLayoutPoint(215, 20, MM))
        lay.addLayoutItem(lg)
        lg.adjustBoxSize()

        n = QgsLayoutItemLabel(lay)
        n.setText("Depth in feet below NAVD88 (about mean sea level).\n"
                  "Height stretched for clarity.\nSource: NOAA NCEI CUDEM.\nNot for navigation.")
        n.setFont(QFont("Arial", 8))
        n.attemptMove(QgsLayoutPoint(215, 175, MM))
        n.attemptResize(QgsLayoutSize(60, 25, MM))
        lay.addLayoutItem(n)

        s = QgsLayoutExporter.ImageExportSettings()
        s.dpi = 200
        res = QgsLayoutExporter(lay).exportToImage(P("boca_grande_3d_chart.png"), s)
        print("3D layout exported to boca_grande_3d_chart.png" if res == 0 else f"Export code {res}")
        print("Tip: tilt the 3D view the way you like, then run this script again to refresh the layout.")
    except Exception as e:
        print(f"3D print layout skipped ({e}). The 3D view itself still has the depth chart.")

proj.write()
print("Project saved.")
