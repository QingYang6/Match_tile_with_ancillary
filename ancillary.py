"""
Fetch Landcover (ESA WorldCover 2020) and DEM (GLO-30) for a reference tile and reproject to its grid.
Uses the same ideas as SIENA ancillarydata_merge (download + reproject_and_merge); self-contained, no SIENA import.
"""
import os
import tempfile
import numpy as np
import rasterio
from rasterio.warp import reproject, transform_bounds, Resampling
import requests

try:
    from osgeo import ogr
except ImportError:
    ogr = None

# Default cache dir next to this file
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CACHE = os.path.join(_SCRIPT_DIR, "cache")
LCC_CACHE = os.path.join(DEFAULT_CACHE, "LCC_download")
DEM_CACHE = os.path.join(DEFAULT_CACHE, "DEM_download")


def get_tile_meta(tif_path):
    """Read raster with rasterio; return meta, bounds, and WGS84 bounds for tile lists."""
    with rasterio.open(tif_path) as src:
        meta = src.meta.copy()
        bounds = src.bounds
        crs = src.crs
    if crs != rasterio.crs.CRS.from_epsg(4326):
        wgs84_bounds = transform_bounds(crs, rasterio.crs.CRS.from_epsg(4326), *bounds)
    else:
        wgs84_bounds = (bounds.left, bounds.bottom, bounds.right, bounds.top)
    return {
        "meta": meta,
        "bounds": bounds,
        "wgs84_bounds": wgs84_bounds,
        "crs": crs,
    }


def _validate_tif(path):
    with rasterio.open(path) as src:
        _ = src.count, src.width, src.height
    return True


def download_file(url, folder, retries=3, timeout=60):
    """Download a single file to folder; return local path. Idempotent."""
    if isinstance(url, str) and url.startswith("/vsicurl/"):
        url = url[len("/vsicurl/"):]
    os.makedirs(folder, exist_ok=True)
    filename = os.path.basename(url.split("?")[0]) or "tile.tif"
    finalpath = os.path.join(folder, filename)
    if os.path.exists(finalpath):
        try:
            _validate_tif(finalpath)
            return finalpath
        except Exception:
            try:
                os.remove(finalpath)
            except Exception:
                pass
    for attempt in range(1, retries + 1):
        try:
            r = requests.get(url, stream=True, timeout=timeout)
            r.raise_for_status()
            with open(finalpath, "wb") as out:
                for chunk in r.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        out.write(chunk)
            _validate_tif(finalpath)
            return finalpath
        except Exception as e:
            if os.path.exists(finalpath):
                try:
                    os.remove(finalpath)
                except Exception:
                    pass
            if attempt == retries:
                raise
    return finalpath


def download_files(file_list, local_folder):
    paths = []
    for url in file_list:
        paths.append(download_file(url, local_folder))
    return paths


def reproject_and_merge_max(file_list, ref_meta, nodata_src=None):
    """Reproject each source band 1 into ref grid and merge with np.maximum (for LCC)."""
    dst_crs = ref_meta["crs"]
    dst_transform = ref_meta["transform"]
    dst_width = ref_meta["width"]
    dst_height = ref_meta["height"]
    out = np.zeros((dst_height, dst_width), dtype=np.float32)
    for fp in file_list:
        try:
            with rasterio.open(fp) as src:
                temp = np.zeros((dst_height, dst_width), dtype=np.float32)
                rasterio.warp.reproject(
                    source=rasterio.band(src, 1),
                    destination=temp,
                    src_transform=src.transform,
                    src_crs=src.crs,
                    dst_transform=dst_transform,
                    dst_crs=dst_crs,
                    resampling=Resampling.nearest,
                    src_nodata=nodata_src or getattr(src, "nodata", None),
                    dst_nodata=0,
                )
                np.maximum(out, temp, out=out)
        except Exception:
            continue
    return out


def reproject_and_merge_mean(file_list, ref_meta, nodata_src=None):
    """Reproject each source band 1 into ref grid and merge with mean (for DEM)."""
    dst_crs = ref_meta["crs"]
    dst_transform = ref_meta["transform"]
    dst_width = ref_meta["width"]
    dst_height = ref_meta["height"]
    out = np.zeros((dst_height, dst_width), dtype=np.float32)
    count = np.zeros((dst_height, dst_width), dtype=np.float32)
    for fp in file_list:
        try:
            with rasterio.open(fp) as src:
                temp = np.zeros((dst_height, dst_width), dtype=np.float32)
                rasterio.warp.reproject(
                    source=rasterio.band(src, 1),
                    destination=temp,
                    src_transform=src.transform,
                    src_crs=src.crs,
                    dst_transform=dst_transform,
                    dst_crs=dst_crs,
                    resampling=Resampling.bilinear,
                    src_nodata=nodata_src or getattr(src, "nodata", None),
                    dst_nodata=np.nan,
                )
                valid = np.isfinite(temp)
                out[valid] += temp[valid]
                count[valid] += 1
        except Exception:
            continue
    np.divide(out, count, out=out, where=count > 0)
    out[count == 0] = 0
    return out.astype(np.float32)


# ---------- Tile list helpers (SIENA-style) ----------
def glo30list(bounds):
    """GLO-30 DEM tile URLs for given WGS84 bounds (left, bottom, right, top)."""
    if ogr is None:
        return []
    geojson_url = "https://asf-dem-west.s3.amazonaws.com/v2/cop30-2021.geojson"
    try:
        dataSource = ogr.Open(geojson_url)
    except Exception:
        return []
    if dataSource is None:
        return []
    layer = dataSource.GetLayer()
    extent_geom = ogr.Geometry(ogr.wkbPolygon)
    ring = ogr.Geometry(ogr.wkbLinearRing)
    ring.AddPoint(bounds[0], bounds[1])
    ring.AddPoint(bounds[2], bounds[1])
    ring.AddPoint(bounds[2], bounds[3])
    ring.AddPoint(bounds[0], bounds[3])
    ring.AddPoint(bounds[0], bounds[1])
    extent_geom.AddGeometry(ring)
    elements = []
    for feature in layer:
        geom = feature.GetGeometryRef()
        if extent_geom.Intersects(geom):
            elements.append(feature.GetField("file_path"))
    dataSource = None
    return elements


def get_lcc_tile_list(bounds):
    """ESA WorldCover 2020 tile URLs for given WGS84 bounds."""
    if ogr is None:
        return []
    s3_url = "https://esa-worldcover.s3.eu-central-1.amazonaws.com"
    geojson_url = f"{s3_url}/v100/2020/esa_worldcover_2020_grid.geojson"
    try:
        dataSource = ogr.Open(geojson_url)
    except Exception:
        return []
    if dataSource is None:
        return []
    layer = dataSource.GetLayer()
    extent_geom = ogr.Geometry(ogr.wkbPolygon)
    ring = ogr.Geometry(ogr.wkbLinearRing)
    ring.AddPoint(bounds[0], bounds[1])
    ring.AddPoint(bounds[2], bounds[1])
    ring.AddPoint(bounds[2], bounds[3])
    ring.AddPoint(bounds[0], bounds[3])
    ring.AddPoint(bounds[0], bounds[1])
    extent_geom.AddGeometry(ring)
    elements = []
    for feature in layer:
        geom = feature.GetGeometryRef()
        if extent_geom.Intersects(geom):
            tile = feature.GetField("ll_tile")
            elements.append(f"{s3_url}/v100/2020/map/ESA_WorldCover_10m_2020_v100_{tile}_Map.tif")
    dataSource = None
    return elements


def get_lcc_for_tile(ref_meta, bounds_wgs84, cache_dir=None):
    """
    Fetch ESA WorldCover 2020 for the tile extent and reproject to ref_meta grid.
    Returns dict with 'arr' (float32), 'meta' (copy of ref_meta), 'bounds'.
    """
    cache_dir = cache_dir or LCC_CACHE
    tile_list = get_lcc_tile_list(bounds_wgs84)
    if not tile_list:
        h, w = ref_meta["height"], ref_meta["width"]
        return {"arr": np.zeros((h, w), dtype=np.float32), "meta": ref_meta.copy(), "bounds": None}
    local_list = download_files(tile_list, cache_dir)
    arr = reproject_and_merge_max(local_list, ref_meta)
    return {"arr": arr, "meta": ref_meta.copy(), "bounds": None}


def get_dem_for_tile(ref_meta, bounds_wgs84, cache_dir=None):
    """
    Fetch GLO-30 DEM for the tile extent and reproject to ref_meta grid.
    Returns dict with 'arr' (float32), 'meta' (copy of ref_meta), 'bounds'.
    """
    cache_dir = cache_dir or DEM_CACHE
    tile_list = glo30list(bounds_wgs84)
    if not tile_list:
        h, w = ref_meta["height"], ref_meta["width"]
        return {"arr": np.zeros((h, w), dtype=np.float32), "meta": ref_meta.copy(), "bounds": None}
    local_list = download_files(tile_list, cache_dir)
    arr = reproject_and_merge_mean(local_list, ref_meta)
    return {"arr": arr, "meta": ref_meta.copy(), "bounds": None}
