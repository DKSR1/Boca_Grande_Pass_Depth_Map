"""
Boca Grande water depth map: QGIS 3.28 or newer (Windows OK).

What it does
  1. Downloads 4 NOAA CUDEM 1/9 arc-second topobathy tiles (about 3 m pixels).
  2. Clips them to Gasparilla Island, Boca Grande Pass and Gasparilla Sound.
  3. Keeps every cell whose bottom is below NAVD88 (about mean sea level)
     and converts it to feet of depth.
  4. Draws 5 ft depth contours.
  5. Splits the water into 500 ft squares and records the deepest value in each.
  6. Outlines the deepest 10% of the bottom as "deep spots".
  7. Styles everything and saves boca_grande_depths.qgz.

How to run
  QGIS > Plugins > Python Console > Show Editor > Open this file > Run.
  Change OUT below if you want the files somewhere else.
  Every step is written to build_log.txt in the output folder.

Notes
  Depth is measured from NAVD88, which is close to mean sea level.
  Open water here (the pass, the sound, the Gulf) comes from NOAA and USGS
  boat surveys, so those depths are measured. Narrow residential canals may
  show as land, because the laser survey recorded their water surface.
"""

import os
import urllib.request

import numpy as np
from osgeo import gdal, ogr, osr

import processing
from qgis.core import (
    Qgis, QgsProject, QgsVectorLayer, QgsRasterLayer, QgsCoordinateReferenceSystem,
    QgsRasterShader, QgsColorRampShader, QgsSingleBandPseudoColorRenderer,
    QgsGraduatedSymbolRenderer, QgsClassificationJenks, QgsStyle, QgsFillSymbol,
    QgsLineSymbol, QgsSingleSymbolRenderer, QgsPalLayerSettings,
    QgsVectorLayerSimpleLabeling, QgsTextFormat,
)
from qgis.PyQt.QtGui import QColor

# ---------------------------------------------------------------- settings
OUT = r"C:\QGIS\Projects\BocaGrandeDepths"
# Area: Gasparilla Island, Boca Grande Pass, Gasparilla Sound (lon/lat)
WEST, SOUTH, EAST, NORTH = -82.33, 26.68, -82.17, 26.87
TARGET_EPSG = 2237            # NAD83 / Florida West (US feet)
PIXEL_FT = 15                 # output cell size in feet
SECTION_FT = 500              # square size for "deepest section" stats
CONTOUR_FT = 5                # contour interval in feet
DEEP_PERCENTILE = 90          # deep spots = deeper than this percentile
M_TO_FT = 3.28084

TILE_BASE = ("https://chs.coast.noaa.gov/htdata/raster2/elevation/"
             "NCEI_ninth_Topobathy_2014_8483/FL/")
TILES = [
    "ncei19_n27x00_w082x50_2017v1.tif",
    "ncei19_n27x00_w082x25_2017v1.tif",
    "ncei19_n26x75_w082x50_2017v1.tif",
    "ncei19_n26x75_w082x25_2017v1.tif",
]

os.makedirs(OUT, exist_ok=True)
P = lambda name: os.path.join(OUT, name)
LOG = P("build_log.txt")
open(LOG, "w").close()


class StopScript(Exception):
    """Stops the script with a message. SystemExit would close QGIS itself."""


def log(msg):
    print(msg)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(msg + "\n")


def download(url, path):
    if os.path.exists(path) and os.path.getsize(path) > 1000:
        log(f"  have {os.path.basename(path)}")
        return path
    log(f"  downloading {os.path.basename(path)}")
    req = urllib.request.Request(url, headers={"User-Agent": "QGIS-script"})
    tmp = path + ".part"
    with urllib.request.urlopen(req, timeout=600) as r, open(tmp, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
    os.replace(tmp, path)
    return path


def remove(path):
    if os.path.exists(path):
        os.remove(path)


log(f"QGIS {Qgis.version()}, GDAL {gdal.__version__}, output {OUT}")

# ---------------------------------------------------------------- 1. tiles
log("1/7 NOAA CUDEM tiles")
try:
    tile_paths = [download(TILE_BASE + t, P(t)) for t in TILES]
except Exception as e:
    raise StopScript(f"Tile download failed ({e}). Check your internet and run again.")
gdal.BuildVRT(P("cudem.vrt"), tile_paths)

# ---------------------------------------------------------------- 2. clip
log("2/7 Clip to Boca Grande area")
elev_tif = P("bottom_elev_m.tif")
remove(elev_tif)
gdal.Warp(
    elev_tif, P("cudem.vrt"),
    outputBounds=(WEST, SOUTH, EAST, NORTH), outputBoundsSRS="EPSG:4269",
    dstSRS=f"EPSG:{TARGET_EPSG}", xRes=PIXEL_FT, yRes=PIXEL_FT,
    resampleAlg="bilinear", dstNodata=-9999,
    creationOptions=["COMPRESS=DEFLATE", "TILED=YES"],
)

# ---------------------------------------------------------------- 3. depth
log("3/7 Convert to depth in feet")
src = gdal.Open(elev_tif)
arr = src.GetRasterBand(1).ReadAsArray().astype("float32")
gt, prj = src.GetGeoTransform(), src.GetProjection()
nx, ny = src.RasterXSize, src.RasterYSize
src = None

valid = arr != -9999
depth = np.full(arr.shape, -9999, dtype="float32")
depth[valid] = -arr[valid] * M_TO_FT
water = valid & (depth > 0)
depth[~water] = -9999

depth_tif = P("depth_ft.tif")
remove(depth_tif)
dst = gdal.GetDriverByName("GTiff").Create(depth_tif, nx, ny, 1, gdal.GDT_Float32,
                                           ["COMPRESS=DEFLATE", "TILED=YES"])
dst.SetGeoTransform(gt)
dst.SetProjection(prj)
db = dst.GetRasterBand(1)
db.SetNoDataValue(-9999)
db.WriteArray(depth)
db.FlushCache()

vals = depth[water]
if vals.size == 0:
    raise StopScript("No cells below sea level found. Check the area settings.")
p2, p25, p50, p75, p98 = np.percentile(vals, [2, 25, 50, 75, 98])
thr = float(np.percentile(vals, DEEP_PERCENTILE))
iy, ix = np.unravel_index(np.argmax(np.where(water, depth, -1)), depth.shape)
deep_x = gt[0] + (ix + 0.5) * gt[1]
deep_y = gt[3] + (iy + 0.5) * gt[5]
log(f"  {vals.size:,} water cells. Median {p50:.1f} ft, 98th pct {p98:.1f} ft, "
    f"max {vals.max():.1f} ft at x={deep_x:.0f}, y={deep_y:.0f} (EPSG:{TARGET_EPSG})")

# ---------------------------------------------------------------- 4. contours
log(f"4/7 {CONTOUR_FT} ft contours")
contours_gpkg = P("contours.gpkg")
remove(contours_gpkg)
srs = osr.SpatialReference()
srs.ImportFromEPSG(TARGET_EPSG)
cds = ogr.GetDriverByName("GPKG").CreateDataSource(contours_gpkg)
clyr = cds.CreateLayer("contours", srs, ogr.wkbLineString)
clyr.CreateField(ogr.FieldDefn("id", ogr.OFTInteger))
clyr.CreateField(ogr.FieldDefn("depth_ft", ogr.OFTReal))
gdal.ContourGenerate(db, CONTOUR_FT, 0, [], 1, -9999, clyr, 0, 1)
cds = None

# ---------------------------------------------------------------- 5. sections
log(f"5/7 {SECTION_FT} ft squares, deepest value in each")
xmin, ymax = gt[0], gt[3]
xmax, ymin = xmin + nx * gt[1], ymax + ny * gt[5]
grid = processing.run("native:creategrid", {
    "TYPE": 2,
    "EXTENT": f"{xmin},{xmax},{ymin},{ymax} [EPSG:{TARGET_EPSG}]",
    "HSPACING": SECTION_FT, "VSPACING": SECTION_FT,
    "HOVERLAY": 0, "VOVERLAY": 0,
    "CRS": QgsCoordinateReferenceSystem(f"EPSG:{TARGET_EPSG}"),
    "OUTPUT": "memory:",
})["OUTPUT"]
sections_gpkg = P("sections.gpkg")
remove(sections_gpkg)
processing.run("native:zonalstatisticsfb", {
    "INPUT": grid, "INPUT_RASTER": depth_tif, "RASTER_BAND": 1,
    "COLUMN_PREFIX": "d_", "STATISTICS": [0, 2, 6],   # count, mean, max
    "OUTPUT": sections_gpkg,
})

# ---------------------------------------------------------------- 6. deep spots
log(f"6/7 Deep spots (deeper than {thr:.1f} ft)")
mask = np.where(water & (depth >= thr), 1, 0).astype("uint8")
mem = gdal.GetDriverByName("MEM").Create("", nx, ny, 1, gdal.GDT_Byte)
mem.SetGeoTransform(gt)
mem.SetProjection(prj)
mb = mem.GetRasterBand(1)
mb.WriteArray(mask)
mb.SetNoDataValue(0)
deep_gpkg = P("deep_spots.gpkg")
remove(deep_gpkg)
dds = ogr.GetDriverByName("GPKG").CreateDataSource(deep_gpkg)
dlyr = dds.CreateLayer("deep_spots", srs, ogr.wkbPolygon)
dlyr.CreateField(ogr.FieldDefn("flag", ogr.OFTInteger))
gdal.Polygonize(mb, mb, dlyr, 0)
dds = None
mem = None
dst = None

# ---------------------------------------------------------------- 7. project
log("7/7 Build and save project")
proj = QgsProject.instance()
proj.clear()
proj.setCrs(QgsCoordinateReferenceSystem(f"EPSG:{TARGET_EPSG}"))

proj.addMapLayer(QgsRasterLayer(
    "type=xyz&url=https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}&zmax=19&zmin=0",
    "Esri World Imagery", "wms"))

rl = QgsRasterLayer(depth_tif, "Water depth, ft below NAVD88")
ramp = QgsColorRampShader()
ramp.setColorRampType(QgsColorRampShader.Interpolated)
stops = [(p2, "#f7fbff"), (p25, "#c6dbef"), (p50, "#6baed6"), (p75, "#2171b5"), (p98, "#08306b")]
ramp.setColorRampItemList([QgsColorRampShader.ColorRampItem(float(v), QColor(c), f"{v:.0f} ft")
                           for v, c in stops])
shader = QgsRasterShader()
shader.setRasterShaderFunction(ramp)
rl.setRenderer(QgsSingleBandPseudoColorRenderer(rl.dataProvider(), 1, shader))
rl.renderer().setOpacity(0.85)
proj.addMapLayer(rl)

sl = QgsVectorLayer(sections_gpkg, f"{SECTION_FT} ft squares, deepest point", "ogr")
sl.setSubsetString('"d_count" > 0')
gr = QgsGraduatedSymbolRenderer("d_max")
gr.setSourceSymbol(QgsFillSymbol.createSimple({"outline_style": "no"}))
gr.setClassificationMethod(QgsClassificationJenks())
gr.updateClasses(sl, 6)
gr.updateColorRamp(QgsStyle.defaultStyle().colorRamp("Blues"))
sl.setRenderer(gr)
proj.addMapLayer(sl)
proj.layerTreeRoot().findLayer(sl.id()).setItemVisibilityChecked(False)

cl = QgsVectorLayer(contours_gpkg + "|layername=contours", f"Depth contours ({CONTOUR_FT} ft)", "ogr")
cl.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple(
    {"color": "40,40,40,140", "width": "0.2"})))
lab = QgsPalLayerSettings()
lab.fieldName = "depth_ft"
lab.placement = QgsPalLayerSettings.Line
fmt = QgsTextFormat()
fmt.setSize(7)
lab.setFormat(fmt)
cl.setLabeling(QgsVectorLayerSimpleLabeling(lab))
cl.setLabelsEnabled(True)
proj.addMapLayer(cl)

dl = QgsVectorLayer(deep_gpkg + "|layername=deep_spots", f"Deep spots (> {thr:.0f} ft)", "ogr")
dl.setRenderer(QgsSingleSymbolRenderer(QgsFillSymbol.createSimple(
    {"color": "255,60,60,90", "outline_color": "220,0,0", "outline_width": "0.4"})))
proj.addMapLayer(dl)

qgz = P("boca_grande_depths.qgz")
proj.write(qgz)
iface.mapCanvas().setDestinationCrs(QgsCoordinateReferenceSystem(f"EPSG:{TARGET_EPSG}"))
iface.mapCanvas().setExtent(rl.extent())
iface.mapCanvas().refresh()

log(f"\nDone. Deepest point {vals.max():.1f} ft. Saved {qgz}")
