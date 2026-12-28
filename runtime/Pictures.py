# Created on Dec 27, 2026, Author: Xinyuan Wei.
# How a grid in metres lies on the web map. The page gets two things for each grid, and draws every layer of the grid with them by itself:
# a picture in the projection of web maps, whose pixels name the grid cell under them, and a small table that turns longitude and latitude into east and north.
import numpy as np
import Shared
from pyproj import Transformer
from rasterio.transform import Affine, from_origin
from rasterio.warp import Resampling, reproject, transform_bounds

# -----------------------------------------------------------------------------
# Parameters.
# -----------------------------------------------------------------------------
# The coordinate system of web maps, and the most pixels of a picture, as in the desktop app. A larger grid is drawn with less detail.
Web_Crs = "EPSG:3857"
Picture_Cells = 4e6
# Rows and columns of the table of east and north, and the share of the grid that it reaches beyond each side. Between its points the page takes the straight line, which is right to less than a metre on a grid of 100 km.
Table_Size = 65
Table_Margin = 0.1

# -----------------------------------------------------------------------------
# Grid on the web map.
# -----------------------------------------------------------------------------
# The place of a grid on the map: its rows, columns and cell, its corner, its picture with the box of the picture in degrees, and its table of east and north.
# Each pixel has the number of its cell, counted along the rows from the upper left corner, or -1 beside the grid. The pixels are half as wide as the cells, so that the cells keep their shape.
# With the cells that have values, the picture is of the smallest box around them, and pixels without a value are -1 as well.
def place_grid(rows, cols, transform, crs, valid = None):
    wide, high = transform.a, -transform.e
    if valid is None:
        first_row, last_row, first_col, last_col = 0, rows, 0, cols
    else:
        used_rows, used_cols = np.flatnonzero(valid.any(axis = 1)), np.flatnonzero(valid.any(axis = 0))
        first_row, last_row, first_col, last_col = used_rows[0], used_rows[-1] + 1, used_cols[0], used_cols[-1] + 1
    left, top = transform.c + first_col * wide, transform.f - first_row * high
    right, bottom = transform.c + last_col * wide, transform.f - last_row * high
    west, south, east, north = transform_bounds(crs.to_wkt(), "EPSG:4326", left, bottom, right, top)
    if not west < east:
        raise Shared.Data_Error("The grid lies across the 180° meridian. The app cannot draw it.")
    x_low, y_low, x_high, y_high = transform_bounds(crs.to_wkt(), Web_Crs, left, bottom, right, top)
    # A metre on the ground is longer on the web map, the more so the farther from the equator.
    step = min(wide, high) / 2 / np.cos(np.radians((south + north) / 2))
    step *= np.sqrt(max(1, (x_high - x_low) / step * (y_high - y_low) / step / Picture_Cells))
    width, height = int(np.ceil((x_high - x_low) / step)), int(np.ceil((y_high - y_low) / step))
    numbers = np.arange(rows * cols, dtype = "int32").reshape(rows, cols)
    if valid is not None:
        numbers = np.where(valid, numbers, -1).astype("int32")
    picture = np.full((height, width), -1, dtype = "int32")
    reproject(numbers, picture, src_transform = transform, src_crs = crs.to_wkt(), src_nodata = -1, dst_transform = from_origin(x_low, y_high, step, step), dst_crs = Web_Crs, dst_nodata = -1, resampling = Resampling.nearest)
    lon, lat = Transformer.from_crs(Web_Crs, "EPSG:4326", always_xy = True).transform([x_low, x_low + width * step], [y_high - height * step, y_high])
    return {"Rows": int(rows), "Cols": int(cols), "Wide": float(wide), "High": float(high), "Left": float(transform.c), "Top": float(transform.f), "Width": width, "Height": height, "Picture": picture.ravel(), "Box": [lon[0], lat[0], lon[1], lat[1]], "Extent": [west, south, east, north], "Table": place_table(west, south, east, north, crs)}
# East and north at the points of a table over a box in degrees.
def place_table(west, south, east, north, crs):
    wide, high = (east - west) * Table_Margin, (north - south) * Table_Margin
    lons, lats = np.linspace(max(west - wide, -180), min(east + wide, 180), Table_Size), np.linspace(max(south - high, -89.9), min(north + high, 89.9), Table_Size)
    x, y = Transformer.from_crs("EPSG:4326", crs, always_xy = True).transform(*np.meshgrid(lons, lats))
    return {"Size": Table_Size, "Box": [float(lons[0]), float(lats[0]), float(lons[-1]), float(lats[-1])], "East": np.asarray(x, dtype = "float64").ravel(), "North": np.asarray(y, dtype = "float64").ravel()}
# The place of a grid of SWE_Model on the map.
def place_model_grid(grid, valid = None):
    return place_grid(grid["Rows"], grid["Cols"], Affine(grid["Cell"], 0, grid["Left"], 0, -grid["Cell"], grid["Top"]), grid["Crs"], valid)
