# Created on Dec 27, 2026, Author: Xinyuan Wei.
# The Map View tab of SnowVisual without its window: it reads the SWE maps of a folder, works out the numbers that the tab shows of them, and gives both to the page, which draws them.
# The maps are read by Data_Files.py of the desktop app. The numbers are made as in Map_View.py of the desktop app.
import os
import numpy as np
import pandas as pd
import Data_Files
import Gpr_Tab
import Pictures
import Shared
from pyproj import Transformer

# -----------------------------------------------------------------------------
# Parameters.
# -----------------------------------------------------------------------------
# The color range of the difference ends at the difference that this share of the mapped cells of all maps stay within, in percent.
# The few cells beyond it would leave the rest of the maps pale.
Difference_Share = 99
# The smallest width of a color range (m w.e.), which is one step of the last decimal of the color range boxes.
Least_Range = 0.1
# The two percentiles of the statistics of a map, and the number of bars of its histogram.
# The histogram of the difference from the mean of all maps has this many bars inside its color range, and at most Most_Bars in all, so that it is drawn quickly.
Percentiles = [10, 90]
Histogram_Bars = 40
Most_Bars = 200
# The statistics of a map, in the order of the table of all maps, with the name of each. The SWE of the cells comes first, and the sums of the map last.
Statistic_Names = {"Mean": "Mean SWE", "Median": "Median SWE", "Deviation": "Standard deviation", "Lowest": "Lowest SWE", "Highest": "Highest SWE", "Low": f"{Percentiles[0]}th percentile", "High": f"{Percentiles[1]}th percentile", "Volume": "Water volume", "Area": "Mapped area", "Cells": "Cells with SWE"}
# Units of the statistics in the saved table, where an area is always in km2 and a water volume in Gt. The others are SWE in m w.e.
Table_Units = {"Cells": "", "Area": " (km2)", "Volume": " (Gt)"}
# The most letters of a file name in the charts and the table, and the most on the map, where a name has more room. Longer names are cut.
# A name that is cut at its start keeps Kept_Letters of the letters that all names of the folder have in common before the letters in which they differ, so that a number is read with its word, as in run_2.
# Names that differ in two places keep their end too, behind the three points. Its end has End_Share percent of its letters.
Name_Letters = 16
Title_Letters = 24
Kept_Letters = 4
End_Share = 40
# The page draws the maps on the web map by itself (Pictures.py), so the reader makes no pictures in degrees: with this limit they have a few pixels only.
Data_Files.Picture_Cells = 1
# The maps that are open in the tab, or None.
Shown = {"Data": None}

# -----------------------------------------------------------------------------
# Read a map folder.
# -----------------------------------------------------------------------------
# Mean of the layers in each cell, over the layers that have a number there. A cell without a number in any layer stays empty.
def mean_layer(layers):
    total, count = np.zeros(layers.shape[1:]), np.zeros(layers.shape[1:], dtype = int)
    for layer in layers:
        filled = np.isfinite(layer)
        total[filled] += layer[filled]
        count += filled
    return np.where(count > 0, total / np.maximum(count, 1), np.nan).astype("float32")
# Read the maps of a folder and work out all numbers that the tab shows of them.
# All numbers come from the maps themselves, and are summed in double precision.
def read_folder(folder, task):
    task.report(f"Reading the maps in {os.path.basename(folder) or folder}")
    data = Data_Files.read_maps(folder)
    task.check()
    task.report("Working out the statistics")
    maps, cell_area = data["Maps"], data["Cell_Area"]
    # The histograms of all maps have the same bars, from the lowest to the highest SWE of all maps, so that they can be compared while the maps play.
    edges = np.histogram_bin_edges([np.nanmin(maps), np.nanmax(maps)], bins = Histogram_Bars)
    rows, shares = [], []
    for layer in maps:
        task.check()
        values = layer[np.isfinite(layer)]
        low, median, high = np.percentile(values, [Percentiles[0], 50, Percentiles[1]])
        # Area in km2, and water volume in Gt: one m w.e. on one square metre is one tonne of water.
        rows.append({"Cells": len(values), "Area": len(values) * cell_area / 1e6, "Mean": values.mean(dtype = "float64"), "Median": float(median), "Deviation": values.std(dtype = "float64"), "Lowest": float(values.min()), "Highest": float(values.max()), "Low": float(low), "High": float(high), "Volume": values.sum(dtype = "float64") * cell_area / 1e9})
        shares.append(np.histogram(values, bins = edges)[0] / len(values) * 100)
    data["Statistics"] = pd.DataFrame(rows, columns = list(Statistic_Names)).astype({"Cells": int})
    data["Histograms"] = [{"Edges": edges, "Shares": np.array(shares), "Mean": data["Statistics"]["Mean"].to_numpy(), "Median": data["Statistics"]["Median"].to_numpy()}]
    # The names of the maps for the places with little room and for those with more. Years and short file names stay as they are.
    data["Names"], data["Titles"] = shorten(data["Labels"], Name_Letters), shorten(data["Labels"], Title_Letters)
    # The color range of SWE starts at Swe_Min and ends at the highest SWE of the maps, rounded up to a whole number, or to a tenth when it is below 1 m w.e.
    # Maps with values below zero, such as maps of a change of SWE, have a range that starts at their lowest value, rounded down in the same way.
    lowest, highest = float(data["Statistics"]["Lowest"].min()), float(data["Statistics"]["Highest"].max())
    parts = 1 if max(highest, -lowest) > 1 else 10
    low, high = min(float(np.floor(lowest * parts) / parts), Shared.Swe_Min), max(float(np.ceil(highest * parts) / parts), Shared.Swe_Min)
    data["Ranges"] = [[low, max(high, low + Least_Range)]]
    data["Steps"] = [0.5 if parts == 1 else 0.1]
    # With two maps or more: the mean of all maps in each cell, and the difference of each map from it.
    if len(maps) > 1:
        data["Mean_Map"] = mean_layer(maps)
        # The differences are worked out map by map, and twice, so that the cells of all maps need not be kept at the same time.
        # The first time gives their mean and median in each map, the largest of them, and their number in steps of a tenth.
        steps = np.linspace(0, 2 * Shared.Swe_Limit, round(2 * Shared.Swe_Limit / Least_Range) + 1)
        counts, means, medians, largest = np.zeros(len(steps) - 1), [], [], 0
        for layer in maps:
            task.check()
            difference = layer - data["Mean_Map"]
            difference = difference[np.isfinite(difference)]
            counts += np.histogram(np.abs(difference), bins = steps)[0]
            means.append(difference.mean(dtype = "float64"))
            medians.append(float(np.median(difference)))
            largest = max(largest, float(np.abs(difference).max()))
        # The color range of the difference is centered on zero. It ends at the difference that nearly all cells of all maps stay within, rounded up to a tenth, or to a half when it is above 1 m w.e.
        spread = round(float(steps[1:][np.searchsorted(np.cumsum(counts), Difference_Share / 100 * counts.sum())]), 1)
        spread = float(np.ceil(spread * 2) / 2) if spread > 1 else spread
        data["Ranges"].append([-spread, spread])
        data["Steps"].append(0.5 if spread > 1 else 0.1)
        # The second time gives the histograms of the difference. Their bars reach as far below zero as above it, to the largest difference.
        # A few cells far beyond the color range would need too many bars, so the bars are then wider.
        width = max(2 * spread / Histogram_Bars, 2 * largest / Most_Bars)
        edges, shares = np.arange(-np.ceil(largest / width), np.ceil(largest / width) + 1) * width if largest > 0 else np.array([-width, 0, width]), []
        for layer in maps:
            task.check()
            difference = layer - data["Mean_Map"]
            difference = difference[np.isfinite(difference)]
            shares.append(np.histogram(difference, bins = edges)[0] / len(difference) * 100)
        data["Histograms"].append({"Edges": edges, "Shares": np.array(shares), "Mean": np.array(means), "Median": np.array(medians)})
    return data
# The names of the maps of a folder, each cut to so many letters when it is longer. Three points stand for the letters that are left out.
# Each name keeps the letters where the names start to differ, so that the maps are still told apart. The rules are those of the desktop app (Map_View.py).
def shorten(labels, letters):
    same = len(os.path.commonprefix(labels)) if len(labels) > 1 else 0
    first, names = max(same - Kept_Letters, 0), []
    for label in labels:
        if len(label) <= letters:
            names.append(label)
        elif same + Kept_Letters <= letters - 3:
            names.append(label[:letters - 3].rstrip() + "...")
        elif len(label) - first <= letters - 3:
            names.append("..." + label[len(label) - letters + 3:])
        else:
            names.append("..." + label[first:first + letters - 6].rstrip() + "...")
    # Names that are cut to the same letters differ further on. Every name that was cut at its end then keeps its end too, behind the three points.
    if len(set(names)) < len(set(labels)):
        cut, end = names, (letters - 3) * End_Share // 100
        for start in [0, max(same - Kept_Letters // 2, 0), same]:
            room = letters - 3 - end - (3 if start else 0)
            other = [name if name == label or not name.endswith("...") else ("..." if start else "") + label[start:len(label) - end].lstrip()[:room].rstrip() + "..." + label[len(label) - end:].lstrip() for label, name in zip(labels, cut)]
            names = max(names, other, key = lambda choice: len(set(choice)))
    return names

# -----------------------------------------------------------------------------
# What the page asks for.
# -----------------------------------------------------------------------------
# Open a folder of maps. The page gets each map as one value for every cell that any map has, and the place of these cells on the web map.
def open_folder(task, folder):
    data = read_folder(folder, task)
    Shown["Data"] = data
    maps = data["Maps"]
    task.report("Drawing the maps")
    valid = np.isfinite(maps).any(axis = 0)
    cells = np.flatnonzero(valid)
    table = data["Statistics"].rename(columns = {key: name + Table_Units.get(key, " (m w.e.)") for key, name in Statistic_Names.items()})
    table.insert(0, "Map", data["Labels"])
    return {
        "Folder": os.path.basename(folder), "Labels": data["Labels"], "Names": data["Names"], "Titles": data["Titles"], "Years": data["Years"], "Remarks": data["Remarks"][:5] + ([f"And {len(data['Remarks']) - 5} more."] if len(data["Remarks"]) > 5 else []),
        "Place": Pictures.place_grid(*maps.shape[1:], data["Transform"], data["Crs"], valid), "Cells": cells.astype("int32"), "Values": maps[:, valid].astype("float32").ravel(), "Mean_Map": data["Mean_Map"][valid].astype("float32") if len(maps) > 1 else None,
        "Statistics": {key: data["Statistics"][key].to_numpy(dtype = "float64") for key in Statistic_Names}, "Statistic_Names": Statistic_Names, "Ranges": data["Ranges"], "Steps": data["Steps"],
        "Histograms": [{"Edges": histogram["Edges"], "Shares": histogram["Shares"].ravel(), "Mean": histogram["Mean"], "Median": histogram["Median"]} for histogram in data["Histograms"]],
        "Table": table.to_csv(index = False, float_format = "%.8g", lineterminator = "\n"), "Gpr": locate_points(task)}
def remove_maps(task):
    Shown["Data"] = None
# The map cell of each GPR point of GPR View, or -1 for a point beside the grid of the maps. None without maps, or without a GPR table with SWE.
# East and north of the table are taken to the coordinate system of the maps. They stay as they are when the table is in that coordinate system already.
def locate_points(task):
    gpr, data = Gpr_Tab.Shown["Data"], Shown["Data"]
    if gpr is None or data is None or "SWE" not in gpr["Table"]:
        return None
    rows, cols = data["Maps"].shape[1:]
    table = Gpr_Tab.Shown["Points"]
    col, row = ~data["Transform"] * Transformer.from_crs(gpr["Crs"], data["Crs"], always_xy = True).transform(table["East"].to_numpy(dtype = float), table["North"].to_numpy(dtype = float))
    inside = np.isfinite(row) & np.isfinite(col) & (row >= 0) & (row < rows) & (col >= 0) & (col < cols)
    return {"Cell": np.where(inside, np.floor(np.where(inside, row, 0)) * cols + np.floor(np.where(inside, col, 0)), -1).astype("int32"), "Inside": int(inside.sum())}
