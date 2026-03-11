# Match tile with ancillary

Match a **Sentinel-2 10-band crop** (e.g. [FloodPlanet](https://github.com/SocialPixelLab/FloodPlanet) S2 chips) with **ESA WorldCover 2020** (landcover) and **Copernicus GLO-30** (DEM), reproject to the tile grid, and write a **7-band GeoTIFF** for DL: **R, G, B, NIR, SWIR, Landcover, DEM**.

- **`ancillary.py`** — Fetch LCC/DEM tiles and reproject to your raster (SIENA-style).
- **`bands.py`** — Extract R,G,B,NIR,SWIR (FloodPlanet band order: 1=B, 2=G, 3=R, 7=NIR, 9=SWIR) and stack with LCC/DEM.
- **`tutorial_match_ancillary.ipynb`** — Step-by-step with plots.

**Run:** From the repo root, open `tutorial_match_ancillary.ipynb` and run all. Paths are relative: input `HRV_13_19.tif`, band order `sample_stac/HRV_13_19.json`, output `output/<basename>_7bands.tif`. LCC/DEM cache: `cache/`.

**Requires:** `rasterio`, `numpy`, `matplotlib`, `requests`. Optional: `osgeo` (GDAL) for LCC/DEM tile lookup.
