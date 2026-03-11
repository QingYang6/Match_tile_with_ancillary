"""
Sentinel-2 band extraction and stacking with Landcover and DEM.
Band order follows FloodPlanet STAC (e.g. stac_catalog/US-Texas/S2/HRV_13_19/HRV_13_19.json):
  Band 1=blue, 2=green, 3=red, 4=Red Edge 1, 5=Red Edge 2, 6=Red Edge 3, 7=NIR, 8=Red Edge 4, 9=SWIR 1, 10=SWIR 2.
"""
import os
import json
import numpy as np
import rasterio


# FloodPlanet 10-band S2 order (from source meta HRV_13_19.json eo:bands)
# 1=blue, 2=green, 3=red, 4-6=Red Edge 1-3, 7=NIR, 8=Red Edge 4, 9=SWIR 1, 10=SWIR 2
DEFAULT_BAND_INDICES = {
    "B": 1,
    "G": 2,
    "R": 3,
    "NIR": 7,
    "SWIR": 9,   # SWIR 1; use 10 for SWIR 2 if preferred
}


def get_band_indices_from_stac(stac_path):
    """
    Read FloodPlanet-style STAC item (eo:bands with description: blue, green, red, NIR, SWIR 1/2)
    and return 1-based band indices dict for R, G, B, NIR, SWIR.
    """
    with open(stac_path) as f:
        data = json.load(f)
    bands = data.get("properties", {}).get("eo:bands", [])
    if not bands:
        return None
    name_to_idx = {}
    for i, b in enumerate(bands, start=1):
        desc = (b.get("description") or b.get("name") or "").lower()
        if "blue" in desc:
            name_to_idx["B"] = i
        elif "green" in desc:
            name_to_idx["G"] = i
        elif desc == "red" or (desc.startswith("red") and "edge" not in desc):
            name_to_idx["R"] = i
        elif "nir" in desc:
            name_to_idx["NIR"] = i
        elif "swir 1" in desc or "swir1" in desc:
            name_to_idx["SWIR"] = i
        elif ("swir 2" in desc or "swir2" in desc) and "SWIR" not in name_to_idx:
            name_to_idx["SWIR"] = i
    if len(name_to_idx) == 5:
        return name_to_idx
    return None


def extract_rgb_nir_swir(tif_path, band_indices=None, stac_json_path=None):
    """
    Read Sentinel-2 TIFF and return R, G, B, NIR, SWIR arrays and shared meta/bounds.
    band_indices: dict with keys R, G, B, NIR, SWIR -> 1-based band index.
    If stac_json_path is set (e.g. FloodPlanet HRV_13_19.json), band order is read from eo:bands and overrides defaults.
    """
    if stac_json_path and os.path.isfile(stac_json_path):
        band_indices = get_band_indices_from_stac(stac_json_path) or band_indices
    band_indices = band_indices or DEFAULT_BAND_INDICES
    with rasterio.open(tif_path) as src:
        meta = src.meta.copy()
        bounds = src.bounds
        R = np.array(src.read(band_indices["R"]), dtype=np.float32)
        G = np.array(src.read(band_indices["G"]), dtype=np.float32)
        B = np.array(src.read(band_indices["B"]), dtype=np.float32)
        NIR = np.array(src.read(band_indices["NIR"]), dtype=np.float32)
        SWIR = np.array(src.read(band_indices["SWIR"]), dtype=np.float32)
    return {
        "R": R, "G": G, "B": B, "NIR": NIR, "SWIR": SWIR,
        "meta": meta,
        "bounds": bounds,
    }


def stack_with_ancillary(ref_meta, R, G, B, NIR, SWIR, LCC, DEM, out_path):
    """
    Stack 7 bands (R, G, B, NIR, SWIR, Landcover, DEM) and write one GeoTIFF.
    ref_meta: rasterio meta (crs, transform, width, height); count/dtype will be set.
    All arrays must have shape (height, width) matching ref_meta.
    """
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    meta = ref_meta.copy()
    meta.update(count=7, dtype=np.float32, compress="DEFLATE")
    bands = [np.asarray(R, dtype=np.float32), np.asarray(G, dtype=np.float32),
             np.asarray(B, dtype=np.float32), np.asarray(NIR, dtype=np.float32),
             np.asarray(SWIR, dtype=np.float32), np.asarray(LCC, dtype=np.float32),
             np.asarray(DEM, dtype=np.float32)]
    with rasterio.open(out_path, "w", **meta) as dst:
        for i, arr in enumerate(bands, start=1):
            dst.write(arr, i)
    return out_path


def load_7band_geotiff(path):
    """Load a 7-band GeoTIFF; return dict with band names and meta."""
    with rasterio.open(path) as src:
        meta = src.meta.copy()
        arr = src.read()
    names = ["R", "G", "B", "NIR", "SWIR", "LCC", "DEM"]
    return {
        "bands": {names[i]: arr[i] for i in range(min(7, arr.shape[0]))},
        "meta": meta,
        "arr": arr,
    }
