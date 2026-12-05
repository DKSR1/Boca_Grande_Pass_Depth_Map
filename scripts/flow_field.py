"""Tidal current field for Boca Grande Pass, built from the project depth grid and calibrated to NOAA.

Run in the QGIS Python console (Plugins, Python Console, Show Editor, Open, Run), after tide_data.py wrote tides.json.

Method: friction-dominated tidal flow. Water level (eta) is solved on the depth grid from
    div( h^1.5 * grad(eta) ) = 0
with eta = 1 on the open Gulf boundary and 0 on the open Charlotte Harbor boundary. Velocity is
u = -sqrt(h) * grad(eta), so currents run faster through deep channels and constrictions, and they
follow the shoreline. The field is then scaled so the speed at the NOAA station ACT8316 equals the
station's typical strong flood, and the ebb field is the same pattern reversed.
This is a screening estimate, not a hydrodynamic model.

Outputs (in this folder):
  flow_flood_speed_kt.tif, flow_flood_dir_deg.tif, flow_ebb_speed_kt.tif, flow_ebb_dir_deg.tif   (EPSG:2237, 120 ft cells)
  flow_arrows.gpkg   (layer flow_arrows: points with speed and direction for flood and ebb)
  flow_field.json    (grid in lon/lat for the web map)
  depth_overlay.png  (depth colors in lon/lat) and depth_overlay.json (its bounds)
"""
import json
import math
from pathlib import Path

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla
from osgeo import gdal, ogr, osr
from PIL import Image
from scipy import ndimage as ndi

gdal.UseExceptions()
OUT = r"C:\QGIS\Projects\BocaGrandDepth"          # the project folder used by the other scripts
HERE = Path(OUT)
SRC = str(Path(OUT) / "depth_ft.tif")
FT = 0.3048006
F = 8                                               # block size: 15 ft cells -> 120 ft cells
tides = json.load(open(HERE / "tides.json"))

# ------------------------------------------------------------------ depth grid
ds = gdal.Open(SRC)
gt = ds.GetGeoTransform()
depth = ds.GetRasterBand(1).ReadAsArray().astype(np.float32)
ny0, nx0 = depth.shape
ny, nx = ny0 // F, nx0 // F
blk = depth[:ny * F, :nx * F].reshape(ny, F, nx, F)
valid = blk > -9000
cnt = valid.sum(axis=(1, 3))
h_ft = np.where(valid, blk, 0).sum(axis=(1, 3)) / np.maximum(cnt, 1)
water = (cnt >= F * F * 0.5) & (h_ft > 0.5)
h_m = np.maximum(h_ft * FT, 0.4)
dx = gt[1] * F * FT                                 # meters per cell
x0, y0 = gt[0], gt[3]
print("grid", ny, nx, "cell m", round(dx, 1), "water share", round(float(water.mean()), 3))

srs = osr.SpatialReference(wkt=ds.GetProjection())
wgs = osr.SpatialReference()
wgs.ImportFromEPSG(4326)
wgs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
to_proj = osr.CoordinateTransformation(wgs, srs)
to_wgs = osr.CoordinateTransformation(srs, wgs)
px_, py_, _ = to_proj.TransformPoint(tides["lon"], tides["lat"])

# cell centers in projected feet
cols = np.arange(nx)
rows = np.arange(ny)
CX = x0 + (cols[None, :] + 0.5) * gt[1] * F + 0 * rows[:, None]
CY = y0 + (rows[:, None] + 0.5) * gt[5] * F + 0 * cols[None, :]

# ------------------------------------------------------------------ boundaries: open water on the raster edge
# Open water on the west edge is the Gulf (eta = 1) and on the east edge is Charlotte Harbor (eta = 0).
# The north and south edges are closed (no flow across), so every pass in the grid carries its share of the tide.
gulf = np.zeros_like(water)
harbor = np.zeros_like(water)
gulf[:, 0] = water[:, 0]
harbor[:, -1] = water[:, -1]
print("boundary cells gulf", int(gulf.sum()), "harbor", int(harbor.sum()))

lab, nlab = ndi.label(water)
keep = np.zeros_like(water)
for i in np.unique(lab[(gulf | harbor)]):
    if i:
        keep |= lab == i
water = keep
gulf &= water
harbor &= water

# ------------------------------------------------------------------ solve div(k grad eta) = 0, k = h^1.5
k = h_m ** 1.5
idx = -np.ones(water.shape, np.int64)
idx[water] = np.arange(int(water.sum()))
n = int(water.sum())
data, ri, ci = [], [], []
diag = np.zeros(n)
for dyx in ((0, 1), (1, 0)):
    a = water[:ny - dyx[0], :nx - dyx[1]] & water[dyx[0]:, dyx[1]:]
    ka = k[:ny - dyx[0], :nx - dyx[1]][a]
    kb = k[dyx[0]:, dyx[1]:][a]
    w = 2 * ka * kb / (ka + kb)
    ia = idx[:ny - dyx[0], :nx - dyx[1]][a]
    ib = idx[dyx[0]:, dyx[1]:][a]
    ri += [ia, ib]; ci += [ib, ia]; data += [-w, -w]
    np.add.at(diag, ia, w)
    np.add.at(diag, ib, w)
ri.append(np.arange(n)); ci.append(np.arange(n)); data.append(diag)
A = sp.csr_matrix((np.concatenate(data), (np.concatenate(ri), np.concatenate(ci))), shape=(n, n)).tolil()
rhs = np.zeros(n)
fixed = (gulf | harbor)[water]
val = np.where(gulf[water], 1.0, 0.0)
A = A.tocsr()
big = 1e12 * (diag.max() + 1)
A = A + sp.diags(np.where(fixed, big, 0.0))
rhs = np.where(fixed, big * val, 0.0)
print("solving", n, "unknowns")
eta_v = spla.spsolve(A.tocsc(), rhs)
eta = np.zeros(water.shape)
eta[water] = eta_v

# ------------------------------------------------------------------ velocity u = -sqrt(h) grad(eta)
def grad(eta, water, step):
    """Central differences in the water, one sided at the shore (x east, y north in the grid, rows grow south)."""
    e = np.where(water, eta, np.nan)
    ex = np.full_like(e, np.nan)
    ey = np.full_like(e, np.nan)
    E, W = np.roll(e, -1, axis=1), np.roll(e, 1, axis=1)
    S, N = np.roll(e, -1, axis=0), np.roll(e, 1, axis=0)
    ex = np.where(np.isfinite(E) & np.isfinite(W), (E - W) / 2, np.where(np.isfinite(E), E - e, np.where(np.isfinite(W), e - W, 0)))
    ry = np.where(np.isfinite(S) & np.isfinite(N), (S - N) / 2, np.where(np.isfinite(S), S - e, np.where(np.isfinite(N), e - N, 0)))
    return ex / step, -ry / step                      # d/dx east, d/dy north


gx, gy = grad(eta, water, dx)
u = np.where(water, -np.sqrt(h_m) * gx, 0.0)
v = np.where(water, -np.sqrt(h_m) * gy, 0.0)
u, v = ndi.gaussian_filter(u, 0.8), ndi.gaussian_filter(v, 0.8)
u, v = np.where(water, u, 0), np.where(water, v, 0)
spd = np.hypot(u, v)

# calibrate to NOAA at the station (max within 250 m)
sx = (px_ - x0) / (gt[1] * F)
sy = (py_ - y0) / (gt[5] * F)
si, sj = int(sy), int(sx)
r = int(250 / dx) + 1
win = (slice(max(si - r, 0), si + r + 1), slice(max(sj - r, 0), sj + r + 1))
wmask = water[win]
print("station cell", si, sj, "water cells in window", int(wmask.sum()))
peak = float(spd[win][wmask].max())
ref = tides["flood_kt_strong"]
scale = ref / peak
u_kt, v_kt = u * scale, v * scale
# the edge of the grid joins the Gulf and harbor boundaries, which makes artificial jumps: fade the 8 cells next to it
yy, xx = np.mgrid[0:ny, 0:nx]
edge_d = np.minimum(np.minimum(yy, ny - 1 - yy), np.minimum(xx, nx - 1 - xx))
fade = np.clip((np.minimum(xx, nx - 1 - xx) - 1) / 6.0, 0, 1)
u_kt, v_kt = u_kt * fade, v_kt * fade
spd_kt = np.hypot(u_kt, v_kt)
cap = 4.0                                    # soft limit: speeds above about 2.5 kt are compressed toward 4 kt
soft_k = cap * np.tanh(spd_kt / cap) / np.maximum(spd_kt, 1e-6)
u_kt, v_kt = u_kt * soft_k, v_kt * soft_k
spd_kt = np.hypot(u_kt, v_kt)
print("speed percentiles kt (water):", [round(float(np.percentile(spd_kt[water], q)), 2) for q in (50, 90, 99, 99.9, 100)])
ang = (np.degrees(np.arctan2(u_kt, v_kt)) + 360) % 360             # direction the water moves toward, deg from north
st_dir = float(np.degrees(np.arctan2(u_kt[win][wmask][spd[win][wmask].argmax()], v_kt[win][wmask][spd[win][wmask].argmax()])) % 360)
print("model flood direction at the station", round(st_dir), "NOAA", tides["flood_dir"], "| max speed kt", round(float(spd_kt.max()), 2))
ebb_ratio = tides["ebb_kt_strong"] / tides["flood_kt_strong"]

# ------------------------------------------------------------------ GeoTIFFs and arrows
NOD = -9999.0


def write_tif(name, arr):
    drv = gdal.GetDriverByName("GTiff")
    out = drv.Create(str(HERE / name), nx, ny, 1, gdal.GDT_Float32, options=["COMPRESS=DEFLATE"])
    out.SetGeoTransform((x0, gt[1] * F, 0, y0, 0, gt[5] * F))
    out.SetProjection(ds.GetProjection())
    b = out.GetRasterBand(1)
    b.SetNoDataValue(NOD)
    b.WriteArray(np.where(water, arr, NOD).astype(np.float32))
    out = None


write_tif("flow_flood_speed_kt.tif", spd_kt)
write_tif("flow_flood_dir_deg.tif", ang)
write_tif("flow_ebb_speed_kt.tif", spd_kt * ebb_ratio)
write_tif("flow_ebb_dir_deg.tif", (ang + 180) % 360)

gp = HERE / "flow_arrows.gpkg"
if gp.exists():
    gp.unlink()
drv = ogr.GetDriverByName("GPKG")
dso = drv.CreateDataSource(str(gp))
lyr = dso.CreateLayer("flow_arrows", srs, ogr.wkbPoint)
for nm, tp in (("speed_flood_kt", ogr.OFTReal), ("dir_flood_deg", ogr.OFTReal), ("speed_ebb_kt", ogr.OFTReal), ("dir_ebb_deg", ogr.OFTReal), ("depth_ft", ogr.OFTReal)):
    lyr.CreateField(ogr.FieldDefn(nm, tp))
S_ = 8
count = 0
for i in range(S_ // 2, ny, S_):
    for j in range(S_ // 2, nx, S_):
        if water[i, j] and spd_kt[i, j] > 0.08:
            f = ogr.Feature(lyr.GetLayerDefn())
            f.SetField("speed_flood_kt", round(float(spd_kt[i, j]), 2))
            f.SetField("dir_flood_deg", round(float(ang[i, j]), 0))
            f.SetField("speed_ebb_kt", round(float(spd_kt[i, j] * ebb_ratio), 2))
            f.SetField("dir_ebb_deg", round(float((ang[i, j] + 180) % 360), 0))
            f.SetField("depth_ft", round(float(h_ft[i, j]), 1))
            pt = ogr.Geometry(ogr.wkbPoint)
            pt.AddPoint(float(CX[i, j]), float(CY[i, j]))
            f.SetGeometry(pt)
            lyr.CreateFeature(f)
            count += 1
dso = None
print("arrows", count)

# ------------------------------------------------------------------ lon/lat grid for the web map
corners = [to_wgs.TransformPoint(x0, y0)[:2], to_wgs.TransformPoint(x0 + nx0 * gt[1], y0)[:2],
           to_wgs.TransformPoint(x0, y0 + ny0 * gt[5])[:2], to_wgs.TransformPoint(x0 + nx0 * gt[1], y0 + ny0 * gt[5])[:2]]
lons = [c[0] for c in corners]
lats = [c[1] for c in corners]
west, east, south, north = min(lons), max(lons), min(lats), max(lats)
STEP = 0.0012
gx_ = np.arange(west, east, STEP)
gy_ = np.arange(north, south, -STEP)
GLON, GLAT = np.meshgrid(gx_, gy_)
pts = to_proj.TransformPoints(np.c_[GLON.ravel(), GLAT.ravel()].tolist())
PX = np.array([p[0] for p in pts]).reshape(GLON.shape)
PY = np.array([p[1] for p in pts]).reshape(GLON.shape)
ci_ = (PX - x0) / (gt[1] * F) - 0.5
ri_ = (PY - y0) / (gt[5] * F) - 0.5
inside = (ci_ >= 0) & (ci_ <= nx - 1) & (ri_ >= 0) & (ri_ <= ny - 1)
wm = ndi.map_coordinates(water.astype(np.float32), [ri_, ci_], order=1, mode="constant")
U = ndi.map_coordinates(u_kt.astype(np.float32), [ri_, ci_], order=1, mode="constant")
V = ndi.map_coordinates(v_kt.astype(np.float32), [ri_, ci_], order=1, mode="constant")
ok = inside & (wm > 0.99)
U = np.where(ok, U, 0.0)
V = np.where(ok, V, 0.0)
json.dump({"west": west, "north": north, "step": STEP, "nx": int(U.shape[1]), "ny": int(U.shape[0]),
           "u": np.round(U, 2).ravel().tolist(), "v": np.round(V, 2).ravel().tolist(),
           "ebb_ratio": ebb_ratio, "ref_kt": ref, "model_dir": st_dir},
          open(HERE / "flow_field.json", "w"), separators=(",", ":"))
print("web grid", U.shape, "bounds", round(west, 4), round(east, 4), round(south, 4), round(north, 4))

# ------------------------------------------------------------------ depth overlay (same color ramp as the print map)
CELL = 0.0001
wp = gdal.Warp("", SRC, format="MEM", dstSRS="EPSG:4326", xRes=CELL, yRes=CELL, resampleAlg="bilinear", srcNodata=-9999, dstNodata=-9999)
dgt = wp.GetGeoTransform()
dd = wp.GetRasterBand(1).ReadAsArray().astype(np.float32)
STOPS = [(0, "#e6f9fb"), (3, "#b8eef3"), (6, "#86dde8"), (10, "#4fc3dc"), (15, "#2a9fd0"), (25, "#1f74b8"), (40, "#1b4f93"), (60, "#12306a"), (85, "#08183f")]
xs_ = np.array([s_[0] for s_ in STOPS], float)
cs = np.array([[int(s_[1][i:i + 2], 16) for i in (1, 3, 5)] for s_ in STOPS], float)
rgb = np.stack([np.interp(np.clip(dd, 0, 85), xs_, cs[:, c]) for c in range(3)], axis=-1)
alpha = np.where(dd > -9000, 255, 0)
Image.fromarray(np.dstack([rgb, alpha]).astype(np.uint8), "RGBA").save(HERE / "depth_overlay.png", optimize=True)
json.dump({"west": dgt[0], "north": dgt[3], "east": dgt[0] + dd.shape[1] * dgt[1], "south": dgt[3] + dd.shape[0] * dgt[5]},
          open(HERE / "depth_overlay.json", "w"))
print("depth overlay", dd.shape)
