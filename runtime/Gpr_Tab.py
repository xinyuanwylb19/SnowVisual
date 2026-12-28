# Created on Dec 27, 2026, Author: Xinyuan Wei.
# The GPR View tab of SnowVisual without its window: it reads a GPR table and gives its points and values to the page, which draws them.
# The table is read by Data_Files.py of the desktop app. The other tabs find the open table in Shown.
import os
import numpy as np
import pandas as pd
import Data_Files
from pyproj import CRS, Transformer
from pyproj.exceptions import CRSError

# The table that is open in the tab, as Data_Files.read_gpr gives it, or None. Points is the same table in the order in which the page has its points.
Shown = {"Data": None, "Points": None}
# The place of a longitude and latitude in space, as metres from the middle of the Earth. The GPR point nearest to the cursor is the nearest one in space, which holds at any distance and on both hemispheres.
To_Space = Transformer.from_crs("EPSG:4326", "EPSG:4978", always_xy = True)

# -----------------------------------------------------------------------------
# What the page asks before it opens a table.
# -----------------------------------------------------------------------------
# The coordinate system of an EPSG number, and its name. Without a coordinate system in metres, the sentence that says why. An empty box is nothing wrong yet, and has no sentence.
def find_crs(task, text):
    text = str(text).strip()
    try:
        crs = CRS.from_epsg(int(text))
    except (ValueError, CRSError):
        return {"Right": False, "Text": f"EPSG has no number {text}." if text else ""}
    if not crs.is_projected or crs.axis_info[0].unit_conversion_factor != 1:
        return {"Right": False, "Text": f"{crs.name} is not in metres. Give a system in metres, such as UTM."}
    return {"Right": True, "Text": crs.name}
# The column names of a table, and the column that the app would take for each value, or None.
def find_columns(task, file):
    found = Data_Files.gpr_columns(file)
    return {"Columns": [str(name) for name in found["Columns"]], "Roles": {key: None if name is None else str(name) for key, name in found["Roles"].items()}}

# -----------------------------------------------------------------------------
# Open a table.
# -----------------------------------------------------------------------------
# Read a table, and give its points to the page. A table whose columns of longitude and latitude are empty needs the coordinate system of its east and north after all, and the page then asks for it.
def open_table(task, file, crs = None, columns = None):
    task.report(f"Reading {os.path.basename(file)}.")
    try:
        data = Data_Files.read_gpr(file, crs or None, columns)
    except Data_Files.Crs_Needed:
        return {"Needs_Crs": True}
    table, lines = data["Table"], data["Lines"]
    # The points of each line stand together, in the order of the file, so that a line is one part of each array. A table whose lines come in turns is put in that order.
    code = pd.Categorical(table["Line"], categories = lines).codes.astype("int32")
    if (np.diff(code) < 0).any():
        order = np.argsort(code, kind = "stable")
        table, code = table.iloc[order].reset_index(drop = True), code[order]
    Shown["Data"], Shown["Points"] = data, table
    starts = np.searchsorted(code, np.arange(len(lines) + 1))
    lon, lat, distance = [table[name].to_numpy(dtype = "float64") for name in ["Longitude", "Latitude", "Distance"]]
    x, y, z = To_Space.transform(lon, lat, np.zeros(len(table)))
    # Length of each line in m, and the place of each point along the whole survey in km, with the lines one after the other.
    lengths = distance[starts[1:] - 1]
    number = data["Crs"].to_epsg()
    return {
        "Name": data["Name"], "Year": data["Year"], "Remarks": data["Remarks"], "Sparse": data["Sparse"], "Degrees": data["Degrees"], "Epsg": number,
        "Crs": (f"EPSG:{number}, " if number else "") + data["Crs"].name, "Lines": lines, "Titles": data["Values"], "Code": code, "Starts": starts.astype("int32"), "Lengths": lengths.astype("float64"),
        "Along": (distance + np.r_[0, np.cumsum(lengths)][code]) / 1000, "Segment": table["Segment"].to_numpy(dtype = "int32"),
        "Longitude": lon, "Latitude": lat, "East": table["East"].to_numpy(dtype = "float64"), "North": table["North"].to_numpy(dtype = "float64"),
        "X": np.asarray(x, dtype = "float64"), "Y": np.asarray(y, dtype = "float64"), "Z": np.asarray(z, dtype = "float64"),
        "Values": {key: table[key].to_numpy(dtype = "float64") for key in data["Values"]}}
def remove_table(task):
    Shown["Data"], Shown["Points"] = None, None
