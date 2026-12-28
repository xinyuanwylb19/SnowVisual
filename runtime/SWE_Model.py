# Created on Oct 12, 2026, Author: Xinyuan Wei.
# The method of the paper as plain functions, without windows: grid cells, terrain and climate factors, models, validation, annual SWE maps and the model folder.
#
# The steps in the order of the paper, with what each function gives. Long functions take a task (Shared.Task), which shows their progress and stops them.
#   settings = paper_settings()                              The settings of the paper, as a dict that can be changed. Every function takes it, and uses the values of the paper without it.
#   grid = make_grid(tables, cell, margin)                   Grid around the GPR tables of Data_Files.read_gpr: "Crs", "Left", "Top", "Cell", "Rows", "Cols", "Transform", "Hemisphere".
#   area = read_area(file)                                   Study area from a polygon shapefile: "File", "Name", "Crs", "Polygons", "Outline". make_grid(tables, cell, margin, area) gives the grid
#                                                            that covers it, with its cells inside the study area in "Area". write_area(file, polygons, crs) saves a study area as a shapefile.
#   grid_extent(grid, margin)                                West, south, east and north of the grid in degrees, for the downloads. cell_lonlat(grid, rows, cols) gives the cell centres.
#   cells, remarks = grid_cells(tables, grid, settings)      Cell values as in sheet Cells of Model Data.xlsx: Year, Row, Col, Line, Points, Picks, SWE, SWE_SD, SWE_P10, SWE_P90, East, North, Longitude, Latitude, Block.
#   terrain = terrain_factors(file, grid, direction, task)   Terrain factors from an elevation GeoTIFF: "Grid", "Factors" (name -> array on the grid), "Wind_Direction", "Remarks".
#   terrain = read_factors(file)                             The same from a ready factor GeoTIFF with named bands, which also gives the grid. write_factors(file, terrain) saves one.
#   daily = read_climate(file)                               Daily climate table: Season, Node_Lat, Node_Lon, Node_Elev, Date, Temp, Precip, and Wind_Speed, Wind_Dir when the file has them.
#   daily = join_climate(tables)                             Several daily climate tables as one, such as a table of the survey years with wind and a table of all years to map.
#   storm_direction(daily, settings)                         Main wind direction on wet days in degrees, or None without wind data.
#   climate_seasons(daily, grid, day)                        The years whose season the table covers. season_days(season, day, hemisphere) gives the days of a season.
#   climate_factors(daily, grid, elevation, season, ...)     The four climate factors of one season, for all cells of the grid or for the cells of the given rows and columns.
#   data, remarks = cell_factors(cells, terrain, daily)      The model data: the cells with every factor of their survey year. factor_names(data) lists the factors.
#   results = validate(data, models, settings, task)         "Tests", "Models", "Accuracy", "Comparison", "Importance", "Predictions", "Remarks".
#   model = fit(data, name, settings, task)                  "Name", "Factors", "Fitted", "Data", "Settings", "Ranges", "Predicted", "Accuracy".
#   mask = read_mask(file, grid)                             Glacier cells of a mask GeoTIFF on any grid, as a True and False array on the model grid.
#   maps = map_swe(model, terrain, daily, years, mask)       "Years", "Maps" (year, row, col), "Summary", "Cells", "Mask_Cells", "Day", "Remarks". Also the prediction for any other daily climate table.
#   write_map(file, layer, grid)                             One SWE map as a GeoTIFF.
#   save_model(folder, model, terrain, daily, ...)           Writes the model folder. load_model(folder) reads it: "Folder", "Model", "Terrain", "Daily", "Mask", "Summary", "Years", "Map_Day".
#   check_folder(folder, years)                              Tells before a long step whether save_model would refuse the folder. year_text(years) writes years as 2013 to 2020, 2022 and 2023.
#   shift_climate(daily, warming, precip_change)             The daily climate table of a warmer or wetter climate, for Future Prediction.
import datetime
import json
import os
import struct
import traceback
import zipfile
import numpy as np
import pandas as pd
import rasterio
import Shared
from pyproj import CRS, Proj, Transformer
from pyproj.exceptions import ProjError
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject, transform_bounds

# -----------------------------------------------------------------------------
# Parameters (the values of the paper).
# -----------------------------------------------------------------------------
# Grid cells and test blocks in m. A cell needs 10 GPR points (about 10 m of track) and 3 separate radar picks.
Cell_Size = 100
Block_Size = 5000
Min_Points = 10
Min_Picks = 3
# The grid reaches 10 km beyond the outermost GPR points, so that the glaciers around the survey lines are mapped. The grid of the paper reached 15 to 22 km.
Grid_Margin = 10000
# The most cells of a grid, and the most fine cells of the elevation data in it, so that the factors fit in the memory. The grid of the paper has 0.56 million cells and 56 million fine cells.
Most_Cells = 4e6
Most_Fine_Cells = 60e6
# The most that the coordinate system of the grid can stretch distances, as for the SWE maps in Data_Files. Cell areas and distances are measured in map units.
Most_Stretch = 0.01
# The most that the north of the grid can be turned from true north, in degrees. Aspect and the wind direction are measured along the rows and columns of the grid.
# A UTM zone is turned by less than 3 degrees, and a polar coordinate system by any angle.
Most_Turn = 3
# A study area is a shapefile of polygons. These are its shape types: polygons, and polygons with heights (Z) or measures (M) as well. The other types hold points or lines.
Polygon_Types = [5, 15, 25]
Point_Types = [1, 8, 11, 18, 21, 28]
Line_Types = [3, 13, 23]
# A straight edge of a study area in another coordinate system than the grid is curved in the grid. It is cut into parts until each bows from a straight line by this share of a cell at most,
# and into this many parts at most. The short edges of a detailed outline bow by nothing, and are moved as they are.
Area_Bend = 0.001
Area_Parts = 256
# An edge of a study area that lies on a cell edge, give or take this share of a cell, counts as lying on it. A rectangle on the cell edges of a grid then gives that grid again.
Snap = 1e-6
# A line with at least 90% of its points at the positions of an earlier line of the same survey is a second pick of that line. In the paper this is line nwbn3 of 2024, with 96%.
Doubled_Share = 0.9
# The fine cells of the elevation data, for the cell mean and the wind exposure, are 10 m at the smallest, as the ArcticDEM mosaic of the paper.
Dem_Cell = 10
# Values outside these limits (m) are no elevations of the Earth. They are a value for no data that the file does not name.
Elevation_Limits = [-500, 9000]
# A remark tells the user when more than 1% of the grid cells have no elevation.
Empty_Share = 0.01
# Topographic position is measured in square windows that extend 500 m and 2,000 m from the cell, and the wind exposure within 300 m upwind.
Position_Radii = [500, 2000]
Wind_Reach = 300
# Remark of the terrain factors that are made without a wind direction. Model Development makes them first without it, and again once the climate data are there, so it leaves this remark out the first time.
No_Wind = "The wind exposure is left out: the climate data have no wind direction on wet days."
# Sea cells lie at 6 m or less, in connected areas of at least 5 km2. The sea is mapped in cells of 100 m, up to 50 km around the grid.
Sea_Level = 6
Min_Sea_Area = 5e6
Coast_Cell = 100
Coast_Reach = 50000
# Wet days have at least 10 mm of precipitation.
Storm_Precip = 10
# Lapse rate in C per km, and the highest daily mean temperature for snow in C.
Lapse_Rate = -6.5
Snow_Temp = 1.0
# First day of the season, last day of winter, first day of spring and the survey day when none is given, as month and day. In the southern hemisphere all of them are half a year later.
Season_Days = {"North": ["10-01", "04-30", "04-01", "07-15"], "South": ["04-01", "10-31", "10-01", "01-15"]}
# A season may miss this many days of climate data. Some climate models have no 29 February.
Most_Missing_Days = 3
# The most values of one block of cells in the climate factors (cells times days), so that all cells of a large grid fit in the memory.
Climate_Values = 5e6
# Temperatures beyond this (C) have another unit, such as kelvin.
Temp_Limit = 80
# Climate nodes that are no full grid, such as weather stations, give a cell the values of its 4 nearest nodes, as many as the nodes around a cell of a full grid.
Near_Nodes = 4
# The climate nodes can end this far from a cell, in degrees. A cell outside the nodes takes the climate at their nearest edge, which is fair close to them only.
# A table of another area, or one with longitudes from 0 to 360, is refused.
Node_Reach = 1
# The factors of the paper, in the order in which the model takes them: terrain, then climate.
Terrain_Factors = ["Elevation", "Slope", "Northness", "Eastness", "Position_500", "Position_2000", "Wind_Exposure", "Coast_Distance"]
Climate_Factors = ["Winter_Precip", "Snow_Precip", "Winter_Temp", "Spring_Melt"]
# Climate factors may only raise (1) or lower (-1) SWE in the selected model.
Signs = {"Winter_Precip": 1, "Snow_Precip": 1, "Winter_Temp": -1, "Spring_Melt": -1}
# Candidate models in the order of the paper, with the settings that its search on the new place test chose. The last one, XGBoost with monotone constraints, is the selected model.
Models = ["K-nearest neighbors", "Support vector machine", "Neural network", "Random forest", "XGBoost without constraints", "XGBoost"]
Model_Settings = {
    "K-nearest neighbors": {"n_neighbors": 40, "weights": "distance"},
    "Support vector machine": {"C": 1, "epsilon": 0.05},
    "Neural network": {"hidden_layer_sizes": [128, 64], "alpha": 1, "early_stopping": True, "max_iter": 2000},
    "Random forest": {"n_estimators": 500, "min_samples_leaf": 5, "max_features": 0.5},
    "XGBoost without constraints": {"n_estimators": 500, "learning_rate": 0.03, "max_depth": 4, "subsample": 0.8, "colsample_bytree": 0.8},
    "XGBoost": {"n_estimators": 500, "learning_rate": 0.03, "max_depth": 4, "subsample": 0.8, "colsample_bytree": 0.8}}
# Test groups, so each group holds about 20% of the 5 km blocks.
Folds = 5
# Shuffles of each factor in the importance test, and the seed of all random draws.
Repeats = 5
Seed = 1
# A model needs at least this many cells. With fewer, the tests say little and the folds have fewer cells than the 40 neighbors of the first model.
Least_Cells = 50
# A model needs at least this many factors: a machine-learning model finds its patterns among several factors. Four still allows a model of the four climate factors alone.
Least_Factors = 4
# A model without a climate factor gives every year the same map and cannot follow a climate scenario, so it makes no maps.
No_Climate = "The model has no climate factor, so every year would get the same SWE map. Choose at least one climate factor in step 4 and fit the model again."
# A map gets a remark when fewer than half of its cells have all climate factors inside the range of the model cells.
Low_Share = 0.5
# Columns of the cell values. Every other column of the model data is a factor.
Cell_Columns = ["Year", "Row", "Col", "Line", "Points", "Picks", "SWE", "SWE_SD", "SWE_P10", "SWE_P90", "East", "North", "Longitude", "Latitude", "Block"]
Accuracy_Columns = ["Test", "Model", "Year", "Cells", "RMSE", "MAE", "Bias", "R2"]
Summary_Columns = ["Year", "Mean SWE (m w.e.)", "Water volume (Gt)", "Share in climate range", "Mean winter precipitation (m w.e.)", "Share set to 0"]
# Columns of a daily climate table. Temperature is in C, precipitation in mm, node elevation in m, wind direction in degrees.
Climate_Columns = ["Node_Lat", "Node_Lon", "Node_Elev", "Date", "Temp", "Precip"]
Wind_Columns = ["Wind_Speed", "Wind_Dir"]
# The same columns as a text, each with its unit, for the messages and for the tip of the button Upload Climate Data.
Climate_Column_Text = "Node_Lat, Node_Lon, Node_Elev (m), Date, Temp (°C), Precip (mm)"
# Files of a model folder. The maps are in a subfolder, so that Map View opens a model folder as it opens a data folder.
Model_File = "SWE Model.json"
Settings_File = "Model Settings.json"
Data_File = "Model Data.csv"
Factor_File = "Terrain Factors.tif"
Climate_File = "Daily Climate Data.csv"
Result_File = "Model Results.xlsx"
Mask_File = "Glacier Mask.tif"
Summary_File = "SWE Map Summary.csv"
Map_Subfolder = "SWE_Map"
Folder_Files = [Model_File, Settings_File, Data_File, Factor_File, Climate_File, Result_File, Mask_File, Summary_File]

# -----------------------------------------------------------------------------
# Settings.
# -----------------------------------------------------------------------------
# The settings that the user can change, with the values of the paper. Survey_Days holds the survey day of single years, such as {2024: "07-20"}, and Survey_Day the day of all other years and of the maps.
# Without a day, the surveys and the maps are in mid-July, as in the paper, or in mid-January in the southern hemisphere.
# Sea_Limits holds the limits in degrees of the sea that counts for the distance to the sea: west, east, south and north, each a number or None for no limit.
# The limits [None, -134.52, None, None], for one, leave only the sea west of 134.52°W. Without limits the nearest sea on any side counts.
def paper_settings():
    return {"Cell_Size": Cell_Size, "Grid_Margin": Grid_Margin, "Min_Points": Min_Points, "Min_Picks": Min_Picks, "Block_Size": Block_Size, "Wind_Reach": Wind_Reach, "Storm_Precip": Storm_Precip, "Lapse_Rate": Lapse_Rate, "Snow_Temp": Snow_Temp, "Survey_Day": None, "Survey_Days": {}, "Sea_Limits": None, "Folds": Folds, "Repeats": Repeats, "Seed": Seed, "Models": {name: dict(values) for name, values in Model_Settings.items()}}
# Settings with every value: the given ones, and the values of the paper for the rest. The years of the survey days are numbers again after a settings file was read.
def complete(settings):
    full = paper_settings()
    full.update({key: value for key, value in (settings or {}).items() if key != "Models"})
    full["Models"].update((settings or {}).get("Models", {}))
    full["Survey_Days"] = {int(year): day for year, day in full["Survey_Days"].items()}
    return full
# The survey day of a year, or the day of the maps when no year is given.
def chosen_day(settings, grid, year = None):
    return settings["Survey_Days"].get(year) or settings["Survey_Day"] or Season_Days[grid["Hemisphere"]][3]

# -----------------------------------------------------------------------------
# Grid.
# -----------------------------------------------------------------------------
# A grid of square cells with its upper-left corner at left and top, in a coordinate system in metres. Rows run from north to south.
def new_grid(crs, left, top, cell, rows, cols):
    crs = CRS.from_user_input(crs)
    lon, lat = Transformer.from_crs(crs, "EPSG:4326", always_xy = True).transform(left + cols * cell / 2, top - rows * cell / 2)
    return {"Crs": crs, "Left": float(left), "Top": float(top), "Cell": float(cell), "Rows": int(rows), "Cols": int(cols), "Transform": from_origin(left, top, cell, cell), "Hemisphere": "South" if lat < 0 else "North"}
# Whether a coordinate system is in metres and keeps true distances at a place. Web Mercator and the polar projections, for example, do not.
def keeps_distances(crs, lon, lat):
    if not crs.is_projected or crs.axis_info[0].unit_conversion_factor != 1:
        return False
    scale = Proj(crs.to_wkt()).get_factors(lon, lat)
    return max(scale.tissot_semimajor - 1, 1 - scale.tissot_semiminor) <= Most_Stretch
# East and north of the points of a GPR table in the coordinate system of the grid. They are taken as they are when the table is in that system, and from longitude and latitude otherwise.
def positions(table, crs):
    points = table["Table"]
    if CRS.from_user_input(table["Crs"]).equals(crs, ignore_axis_order = True):
        return points["East"].to_numpy(dtype = float), points["North"].to_numpy(dtype = float)
    return Transformer.from_crs("EPSG:4326", crs, always_xy = True).transform(points["Longitude"].to_numpy(dtype = float), points["Latitude"].to_numpy(dtype = float))
# Grid around the GPR tables, with a margin in m on each side. With a study area of read_area, the grid covers the study area instead, and the margin is not used.
# Such a grid has its cells inside the study area in "Area", as a True and False array. The study area then holds the cells of the model and the cells that are mapped.
# With edges_only, the grid has its edges but not yet the cells of the study area, which take the longest to find: enough to tell whether it is the grid of before.
def make_grid(tables, cell = Cell_Size, margin = Grid_Margin, area = None, edges_only = False):
    if not cell > 0:
        raise Shared.Data_Error(f"The cell size is {cell:g} m. Give a cell size above 0 m, such as {Cell_Size} m.")
    lon = np.concatenate([table["Table"]["Longitude"].to_numpy(dtype = float) for table in tables])
    lat = np.concatenate([table["Table"]["Latitude"].to_numpy(dtype = float) for table in tables])
    # The middle of the surveys. Surveys on both sides of the 180 degree line are counted from 0 to 360, so that their middle is at that line and not on the other side of the Earth.
    if np.nanmax(lon) - np.nanmin(lon) > 180:
        lon = lon % 360
    lon, lat = ((np.nanmin(lon) + np.nanmax(lon)) / 2 + 180) % 360 - 180, (np.nanmin(lat) + np.nanmax(lat)) / 2
    # The grid is in the coordinate system of the first table when that is in metres with true distances and with north up, so that east and north are used as they are, as in the paper (UTM zone 8N).
    # Otherwise it is in the UTM zone at the middle of the surveys. In a turned system, such as a polar one, northness, eastness and the wind exposure would be measured in wrong directions.
    crs = CRS.from_user_input(tables[0]["Crs"])
    if not keeps_distances(crs, lon, lat) or abs(Proj(crs.to_wkt()).get_factors(lon, lat).meridian_convergence) > Most_Turn:
        crs = CRS.from_epsg((32700 if lat < 0 else 32600) + min(int((lon + 180) // 6) + 1, 60))
    places = [positions(table, crs) for table in tables]
    east, north = np.concatenate([place[0] for place in places]), np.concatenate([place[1] for place in places])
    if area is None:
        # The corner lies on a multiple of the cell size. The cells then stay where they are when a survey is added or the margin changes, and the four surveys of the paper give the cells of the paper,
        # whose grid has its corner at 505,000 m east and 6,545,000 m north.
        left = np.floor((np.nanmin(east) - margin) / cell) * cell
        top = np.ceil((np.nanmax(north) + margin) / cell) * cell
        cols = int(np.floor((np.nanmax(east) + margin - left) / cell)) + 1
        rows = int(np.floor((top - np.nanmin(north) + margin) / cell)) + 1
        smaller = "a smaller margin"
    else:
        # The edges of the grid are those of the study area, each moved out to the next multiple of the cell size, in cells. A rectangle on such multiples, as the grid around the surveys, gives that grid again.
        polygons = area_polygons(area, crs, cell)
        corners = np.vstack([ring for polygon in polygons for ring in polygon])
        low, high = np.floor(corners.min(axis = 0) / cell + Snap), np.ceil(corners.max(axis = 0) / cell - Snap)
        # A study area away from the surveys is refused here. It may also be read in the wrong coordinate system, from a .prj file of another shapefile.
        if not ((east >= low[0] * cell) & (east <= high[0] * cell) & (north >= low[1] * cell) & (north <= high[1] * cell)).any():
            raise Shared.Data_Error(f"The study area {area['Name']} holds no GPR point. It must cover the surveys, or a part of them. If it does, check the coordinate system in its .prj file.")
        left, top, cols, rows = low[0] * cell, high[1] * cell, int(high[0] - low[0]), int(high[1] - low[1])
        smaller = "a smaller study area"
    if rows * cols > Most_Cells:
        raise Shared.Data_Error(f"The grid would have {rows:,} by {cols:,} cells of {cell:g} m. A grid can have at most {Most_Cells / 1e6:.0f} million cells. Use a larger cell size or {smaller}.")
    # Slope needs the cells on both sides of a cell.
    if min(rows, cols) < 3:
        raise Shared.Data_Error(f"The grid would have only {rows} by {cols} cells of {cell:g} m. Use a smaller cell size or {smaller.replace('smaller', 'larger')}.")
    grid = new_grid(crs, left, top, cell, rows, cols)
    if area is not None and not edges_only:
        grid["Area"] = polygon_cells(polygons, grid)
        if not grid["Area"].any():
            raise Shared.Data_Error(f"No cell of {cell:g} m has its centre inside the study area {area['Name']}. Use a smaller cell size.")
    return grid
# West, south, east and north in degrees of the grid with a margin in m, for the downloads of elevation and climate data. The sea is looked for up to Coast_Reach around the grid.
def grid_extent(grid, margin = 0):
    right, bottom = grid["Left"] + grid["Cols"] * grid["Cell"], grid["Top"] - grid["Rows"] * grid["Cell"]
    return transform_bounds(grid["Crs"].to_wkt(), "EPSG:4326", grid["Left"] - margin, bottom - margin, right + margin, grid["Top"] + margin)
# Longitude and latitude of the centres of grid cells.
def cell_lonlat(grid, rows, cols):
    east, north = grid["Left"] + (np.asarray(cols) + 0.5) * grid["Cell"], grid["Top"] - (np.asarray(rows) + 0.5) * grid["Cell"]
    return Transformer.from_crs(grid["Crs"], "EPSG:4326", always_xy = True).transform(east, north)

# -----------------------------------------------------------------------------
# Study area.
# -----------------------------------------------------------------------------
# A study area from a polygon shapefile: the .shp file, with its coordinate system in the .prj file of the same name. The other files of a shapefile are not needed.
# It has its file, its name, its coordinate system, its polygons, each as a list of rings of x and y, and its outline in longitude and latitude for the maps, with a gap between the rings.
# The rings of a polygon count by their direction, as in a shapefile: a clockwise ring is an outer ring, and a counterclockwise ring a hole (polygon_cells).
def read_area(file):
    name = os.path.basename(file)
    try:
        with open(file, "rb") as source:
            content = source.read()
    except OSError as error:
        raise Shared.Data_Error(f"{name} could not be read ({write_reason(error)}).")
    # The header of a shapefile starts with the number 9994 and gives the shape type of all its records.
    if len(content) < 100 or content[:4] != struct.pack(">i", 9994):
        raise Shared.Data_Error(f"{name} is not a shapefile.")
    shape = struct.unpack("<i", content[32:36])[0]
    if shape not in Polygon_Types:
        raise Shared.Data_Error(f"{name} holds {'points' if shape in Point_Types else 'lines' if shape in Line_Types else 'no polygons'}. A study area is a shapefile of polygons.")
    polygons, place = [], 100
    try:
        while place + 8 <= len(content):
            # Each record has its length, which is at least that of its shape type. A shorter one is damaged, and would not lead on to the next record.
            size = 2 * struct.unpack(">i", content[place + 4:place + 8])[0]
            if size < 4:
                raise ValueError(name)
            record, place = content[place + 8:place + 8 + size], place + 8 + size
            # A record of shape type 0 has no polygon.
            if struct.unpack("<i", record[:4])[0] == 0:
                continue
            parts, points = struct.unpack("<2i", record[36:44])
            if parts < 1 or points < 0:
                raise ValueError(name)
            starts = list(struct.unpack(f"<{parts}i", record[44:44 + 4 * parts])) + [points]
            xy = np.frombuffer(record, "<f8", 2 * points, 44 + 4 * parts).reshape(points, 2).astype(float)
            # A ring ends where it starts, and has three corners at least.
            rings = [ring if (ring[0] == ring[-1]).all() else np.vstack([ring, ring[:1]]) for ring in (xy[start:end] for start, end in zip(starts[:-1], starts[1:])) if len(ring)]
            rings = [ring for ring in rings if len(ring) >= 4]
            polygons += [rings] if rings else []
    except (struct.error, ValueError):
        raise Shared.Data_Error(f"{name} could not be read to its end. The file may be damaged.")
    if not polygons:
        raise Shared.Data_Error(f"{name} holds no polygon.")
    # The .prj file may start with the byte order mark of UTF-8, which some editors write. It is left out.
    try:
        with open(os.path.splitext(file)[0] + ".prj", encoding = "utf-8-sig", errors = "replace") as source:
            text = source.read().strip()
    except OSError:
        raise Shared.Data_Error(f"{name} has no coordinate system. A shapefile keeps it in a .prj file of the same name, which must be next to it.")
    try:
        crs = CRS.from_user_input(text)
    except ProjError:
        raise Shared.Data_Error(f"The .prj file of {name} names no coordinate system that the app knows.")
    # A local coordinate system, as of a building site, has no longitude and latitude at all, and neither has one of another planet.
    # A point without a longitude and a latitude is no place in the coordinate system of the .prj file, which is then not the system of the points.
    rings = [ring for polygon in polygons for ring in polygon]
    corners = np.vstack(rings)
    try:
        lon, lat = Transformer.from_crs(crs, "EPSG:4326", always_xy = True).transform(corners[:, 0], corners[:, 1])
    except ProjError:
        raise Shared.Data_Error(f"{name} is in {crs.name}, a coordinate system without longitude and latitude on the Earth, such as a local one. A study area needs a coordinate system of the Earth, such as UTM.")
    if not (np.isfinite(lon).all() and np.isfinite(lat).all()):
        raise Shared.Data_Error(f"{name} has points that are no places in its coordinate system, {crs.name}. Check its .prj file.")
    ends = np.cumsum([len(ring) for ring in rings])[:-1]
    return {"File": file, "Name": name, "Crs": crs, "Polygons": polygons, "Outline": [np.insert(lon, ends, np.nan), np.insert(lat, ends, np.nan)]}
# The polygons of a study area in another coordinate system, for a grid of cells of a given size. A straight edge in one system is curved in another.
# How much it bows is the distance between its moved middle and the middle of its moved ends. Cut into n parts, it bows n * n times less, so it gets as many parts as it needs (Area_Bend).
# An edge that ends where it starts in the other system, such as one along a parallel all around the Earth, bows without end, and gets the most parts.
# A study area that reaches too far for the other system, such as a continent for a UTM zone, has points there without coordinates, and is refused.
def area_polygons(area, crs, cell):
    if area["Crs"] == crs:
        return area["Polygons"]
    move, moved = Transformer.from_crs(area["Crs"], crs, always_xy = True), []
    for polygon in area["Polygons"]:
        rings = []
        for ring in polygon:
            ends = np.column_stack(move.transform(ring[:, 0], ring[:, 1]))
            middles = np.column_stack(move.transform((ring[:-1, 0] + ring[1:, 0]) / 2, (ring[:-1, 1] + ring[1:, 1]) / 2))
            with np.errstate(invalid = "ignore", over = "ignore"):
                bend = np.hypot(*(middles - (ends[:-1] + ends[1:]) / 2).T)
                parts = np.where(np.isfinite(bend), np.clip(np.ceil(np.sqrt(bend / (Area_Bend * cell))), 1, Area_Parts), Area_Parts).astype(int)
            if (parts > 1).any():
                # Each new point lies on its edge at a share of the way: 0, 1/n, ... (n-1)/n of the n parts of the edge, and then comes the last corner.
                edges = np.repeat(np.arange(len(parts)), parts)
                share = (np.arange(len(edges)) - np.repeat(np.cumsum(parts) - parts, parts)) / np.repeat(parts, parts)
                dense = np.vstack([ring[edges] + (ring[edges + 1] - ring[edges]) * share[:, None], ring[-1:]])
                ends = np.column_stack(move.transform(dense[:, 0], dense[:, 1]))
            rings.append(ends)
        moved.append(rings)
    if not all(np.isfinite(ring).all() for polygon in moved for ring in polygon):
        raise Shared.Data_Error(f"The study area {area['Name']} reaches too far for the coordinate system of the grid, {crs.name}. Use a study area around the surveys.")
    return moved
# The cells of a grid whose centres lie inside polygons in the coordinate system of the grid, as a True and False array on the grid.
# The rings of a polygon count by their direction, as the rule of a shapefile has it: a clockwise ring adds to the polygon, and a counterclockwise ring, a hole, takes from it.
# A hole is then left out, an island in the hole is in again, and two parts of one polygon that overlap are both in.
# A polygon whose rings all run the other way, as some programs write them, is turned around first, so that it adds as well. Then all rings are counted at once,
# and a cell is inside when the polygons over it add up to more than nothing: the polygons are joined.
def polygon_cells(polygons, grid):
    from rasterio.enums import MergeAlg
    from rasterio.features import rasterize
    shapes = []
    for polygon in polygons:
        # The area of a ring by the shoelace formula, counted from its first corner: below zero the ring runs clockwise.
        areas = []
        for ring in polygon:
            x, y = ring[:, 0] - ring[0, 0], ring[:, 1] - ring[0, 1]
            areas.append(np.sum(x[:-1] * y[1:] - x[1:] * y[:-1]))
        turn = 1 if sum(areas) < 0 else -1
        shapes += [({"type": "Polygon", "coordinates": [ring.tolist()]}, turn if area < 0 else -turn) for ring, area in zip(polygon, areas)]
    counts = rasterize(shapes, out_shape = (grid["Rows"], grid["Cols"]), transform = grid["Transform"], fill = 0, dtype = "int32", merge_alg = MergeAlg.add)
    return counts > 0
# The cells of a grid whose centres lie inside a study area, as a True and False array on the grid.
def area_cells(area, grid):
    return polygon_cells(area_polygons(area, grid["Crs"], grid["Cell"]), grid)
# Layers on a grid with a study area, with the cells outside the study area left empty. A grid without a study area keeps its layers as they are.
def area_layers(layers, grid):
    inside = grid.get("Area")
    return layers if inside is None else {name: np.where(inside, layer, np.nan).astype(layer.dtype) for name, layer in layers.items()}
# Terrain factors of a factor file inside a study area: the grid of the file gets the cells of the study area, and the factors of the cells outside it are left empty.
# The grid of a file may not reach as far as the study area. It is then marked as cut, since the GPR points off that grid may lie in the study area (grid_cells).
def area_terrain(terrain, area):
    grid = terrain["Grid"]
    polygons = area_polygons(area, grid["Crs"], grid["Cell"])
    corners = np.vstack([ring for polygon in polygons for ring in polygon])
    low, high, reach = corners.min(axis = 0), corners.max(axis = 0), Snap * grid["Cell"]
    cut = low[0] < grid["Left"] - reach or high[0] > grid["Left"] + grid["Cols"] * grid["Cell"] + reach or low[1] < grid["Top"] - grid["Rows"] * grid["Cell"] - reach or high[1] > grid["Top"] + reach
    grid = dict(grid, Area = polygon_cells(polygons, grid), Area_Cut = bool(cut))
    if not grid["Area"].any():
        raise Shared.Data_Error(f"No cell of the terrain factors lies inside the study area {area['Name']}. Use a factor file that covers the study area.")
    return dict(terrain, Grid = grid, Factors = area_layers(terrain["Factors"], grid))
# Save a study area as a polygon shapefile: the .shp file with its .shx index, the .dbf table with a name for each polygon, and the .prj file with the coordinate system.
# Each polygon is a list of rings of x and y, each ring ending where it starts. An outer ring runs clockwise, and a hole counterclockwise.
def write_area(file, polygons, crs, names = None):
    stem, crs, records = os.path.splitext(file)[0], CRS.from_user_input(crs), []
    for polygon in polygons:
        rings = [np.asarray(ring, dtype = "<f8") for ring in polygon]
        points = np.vstack(rings)
        starts = np.cumsum([0] + [len(ring) for ring in rings[:-1]])
        records.append(struct.pack("<i4d2i", 5, *points.min(axis = 0), *points.max(axis = 0), len(rings), len(points)) + struct.pack(f"<{len(rings)}i", *starts) + points.tobytes())
    every = np.vstack([np.vstack(polygon) for polygon in polygons]).astype(float)
    # The header gives the length of its file in 16-bit words, and the box of all polygons.
    def header(length):
        return struct.pack(">7i", 9994, 0, 0, 0, 0, 0, length // 2) + struct.pack("<2i8d", 1000, 5, *every.min(axis = 0), *every.max(axis = 0), 0, 0, 0, 0)
    body = b"".join(struct.pack(">2i", number, len(record) // 2) + record for number, record in enumerate(records, start = 1))
    offsets = np.cumsum([100] + [8 + len(record) for record in records[:-1]])
    index = b"".join(struct.pack(">2i", int(offset) // 2, len(record) // 2) for offset, record in zip(offsets, records))
    names, width, today = names or ["Study area"] * len(polygons), 50, datetime.date.today()
    table = struct.pack("<4BIHH20x", 3, today.year - 1900, today.month, today.day, len(polygons), 65, 1 + width) + struct.pack("<11sc4xBB14x", b"Name", b"C", width, 0) + b"\r"
    table += b"".join(b" " + name.encode("latin-1", "replace")[:width].ljust(width) for name in names) + b"\x1a"
    for ending, content in [(".shp", header(100 + len(body)) + body), (".shx", header(100 + len(index)) + index), (".dbf", table), (".prj", (crs.to_wkt("WKT1_ESRI") or crs.to_wkt("WKT1_GDAL")).encode("ascii"))]:
        with open(stem + ending, "wb") as target:
            target.write(content)

# -----------------------------------------------------------------------------
# Average the GPR points into grid cells.
# -----------------------------------------------------------------------------
# Cell values of the GPR tables (Data_Files.read_gpr) on the grid, with remarks on what was left out.
def grid_cells(tables, grid, settings = None):
    settings = complete(settings)
    cell, parts, remarks = grid["Cell"], [], []
    for table in tables:
        points = table["Table"]
        if table["Year"] is None:
            raise Shared.Data_Error(f"{table['Name']} has no survey year. The model needs the year of each GPR table.")
        if "SWE" not in points:
            raise Shared.Data_Error(f"{table['Name']} has no SWE column. The model needs SWE in m w.e.")
        east, north = positions(table, grid["Crs"])
        parts.append(pd.DataFrame({"Year": table["Year"], "Line": points["Line"].values, "East": east, "North": north, "Twtt": points["Twtt"].values if "Twtt" in points else np.nan, "Depth": points["Depth"].values if "Depth" in points else np.nan, "SWE": points["SWE"].values}))
    points = pd.concat(parts, ignore_index = True)
    # Gaps have no travel time and carry a zero or blank SWE. A survey without any travel time keeps every point with SWE.
    timed = points.groupby("Year")["Twtt"].transform("count") > 0
    points = points[(points["Twtt"].notna() | ~timed) & (points["SWE"] > 0) & np.isfinite(points["East"]) & np.isfinite(points["North"])]
    points = points.drop_duplicates().copy()
    # A line at the positions of an earlier line of the same survey is a second pick of that line, as line nwbn3 of 2024 in the paper. It is left out, so that no place is measured twice.
    owner = points.groupby(["Year", "East", "North"], sort = False)["Line"].transform("first")
    shared = (owner != points["Line"]).groupby([points["Year"], points["Line"]], sort = False).mean()
    for (year, line), share in shared[shared >= Doubled_Share].items():
        doubled = (points["Year"] == year) & (points["Line"] == line)
        remarks.append(f"Line {line} of {year} is left out. {share:.0%} of its {doubled.sum():,} points repeat an earlier line.")
        points = points[~doubled].copy()
    points["Row"] = ((grid["Top"] - points["North"]) // cell).astype(int)
    points["Col"] = ((points["East"] - grid["Left"]) // cell).astype(int)
    off = ~(points["Row"].between(0, grid["Rows"] - 1) & points["Col"].between(0, grid["Cols"] - 1)).to_numpy()
    outside = off.copy()
    # A grid with a study area keeps the points in the cells of the study area only. A grid of make_grid covers the study area, so the points off the grid are outside the study area as well.
    # The grid of a factor file may be cut off from a part of the study area (area_terrain). The points off that grid are then counted apart, since they may lie in the study area.
    area, cut = grid.get("Area"), grid.get("Area_Cut", False)
    if area is not None:
        outside[~off] = ~area[points["Row"].to_numpy()[~off], points["Col"].to_numpy()[~off]]
        if outside.all():
            raise Shared.Data_Error("No GPR point lies inside the study area on the grid of the terrain factors. Use a factor file that covers the surveys." if cut else "No GPR point lies inside the study area. It must cover the surveys, or a part of them.")
    if cut:
        remarks += [f"{number:,} GPR points outside {place} are left out." for number, place in [(off.sum(), "the grid of the terrain factors"), ((outside & ~off).sum(), "the study area")] if number]
    elif outside.any():
        remarks.append(f"{outside.sum():,} GPR points outside the {'grid' if area is None else 'study area'} are left out.")
    if outside.any():
        points = points[~outside].copy()
    # In 2012 and 2021 each radar pick repeats over several points, so separate picks are counted too. A survey without travel times counts its separate SWE values, since a repeated pick repeats its SWE.
    points["Pick"] = points["Twtt"].where(timed, points["SWE"])
    cells = points.groupby(["Year", "Row", "Col"]).agg(Line = ("Line", lambda x: x.mode()[0]), Points = ("SWE", "size"), Picks = ("Pick", "nunique"), SWE = ("SWE", "mean"), SWE_SD = ("SWE", "std"), SWE_P10 = ("SWE", lambda x: x.quantile(0.1)), SWE_P90 = ("SWE", lambda x: x.quantile(0.9))).reset_index()
    cells = cells[(cells["Points"] >= settings["Min_Points"]) & (cells["Picks"] >= settings["Min_Picks"])].reset_index(drop = True)
    if not len(cells):
        raise Shared.Data_Error(f"No cell of {cell:g} m has enough GPR points. A cell needs {settings['Min_Points']} points and {settings['Min_Picks']} radar picks. Use a larger cell size.")
    cells["East"] = grid["Left"] + (cells["Col"] + 0.5) * cell
    cells["North"] = grid["Top"] - (cells["Row"] + 0.5) * cell
    cells["Longitude"], cells["Latitude"] = cell_lonlat(grid, cells["Row"].values, cells["Col"].values)
    # Blocks of 5 km keep nearby cells in the same test group. They are counted from the origin of the coordinate system, so they do not depend on the grid.
    cells["Block"] = (cells["East"] // settings["Block_Size"]).astype(int).astype(str) + "_" + (cells["North"] // settings["Block_Size"]).astype(int).astype(str)
    return cells, remarks

# -----------------------------------------------------------------------------
# Terrain factors on the grid.
# -----------------------------------------------------------------------------
# Size in m of a cell of an open elevation file at the middle of the grid, as the mean of its two sides. A file in degrees has cells that are narrower than they are high.
def file_resolution(src, grid):
    east, north = grid["Left"] + grid["Cols"] * grid["Cell"] / 2, grid["Top"] - grid["Rows"] * grid["Cell"] / 2
    x, y = Transformer.from_crs(grid["Crs"], src.crs.to_wkt(), always_xy = True).transform(east, north)
    east, north = Transformer.from_crs(src.crs.to_wkt(), grid["Crs"], always_xy = True).transform([x, x + src.res[0], x], [y, y, y + src.res[1]])
    return float(np.sqrt(np.hypot(east[1] - east[0], north[1] - north[0]) * np.hypot(east[2] - east[0], north[2] - north[0])))
# Elevation of an open file on cells of the given size in the coordinate system of the grid, with the corner at left and top.
def read_elevation(src, grid, left, top, size, rows, cols, resolution):
    layer = np.full((rows, cols), np.nan, dtype = "float32")
    # A file with much smaller cells is averaged into the cells, and any other file is read between its cell centres. The paper did the same: its 10 m file was read into 10 m cells, and its 32 m file was averaged into 100 m cells.
    method = Resampling.average if 2 * resolution <= size else Resampling.bilinear
    reproject(rasterio.band(src, 1), layer, src_nodata = src.nodata, dst_transform = from_origin(left, top, size, size), dst_crs = grid["Crs"].to_wkt(), dst_nodata = np.nan, resampling = method)
    layer[(layer < Elevation_Limits[0]) | (layer > Elevation_Limits[1])] = np.nan
    return layer
# Mean of the fine cells in each grid cell. A cell without any fine cell with data stays empty.
def cell_mean(fine, rows, cols, step):
    blocks = fine.reshape(rows, step, cols, step)
    count = np.isfinite(blocks).sum(axis = (1, 3))
    return np.where(count > 0, np.nansum(blocks, axis = (1, 3)) / np.maximum(count, 1), np.nan).astype("float32")
# The eight terrain factors of the paper on the grid, from an elevation GeoTIFF in any coordinate system and of any cell size.
# The wind direction is where the wind comes from on wet days, in degrees from north (storm_direction). Without it, the wind exposure is left out.
def terrain_factors(dem_file, grid, wind_direction = None, task = None, settings = None):
    from scipy import ndimage
    task, settings = task or Shared.Quiet_Task(), complete(settings)
    # A grid with a study area has no margin around it. So the factors are made on the grid widened on each side by the widest window of the factors, and then cut back to the grid:
    # the cells at the edge of the study area have whole windows, as the margin around the surveys gives them without a study area. Without a study area, the grid is used as it is.
    given, pad = grid, 0
    if grid.get("Area") is not None:
        pad = int(np.ceil(max(max(Position_Radii), settings["Wind_Reach"]) / grid["Cell"])) + 1
        grid = new_grid(grid["Crs"], grid["Left"] - pad * grid["Cell"], grid["Top"] + pad * grid["Cell"], grid["Cell"], grid["Rows"] + 2 * pad, grid["Cols"] + 2 * pad)
    inner = (slice(pad, pad + given["Rows"]), slice(pad, pad + given["Cols"]))
    name, cell, rows, cols, remarks = os.path.basename(dem_file), grid["Cell"], grid["Rows"], grid["Cols"], []
    task.report("Reading the elevation data", 0)
    try:
        src = rasterio.open(dem_file)
    except rasterio.RasterioIOError:
        raise Shared.Data_Error(f"{name} could not be read as a GeoTIFF file.")
    with src:
        if src.crs is None:
            raise Shared.Data_Error(f"{name} has no coordinate system.")
        resolution = file_resolution(src, grid)
        if not 0 < resolution < np.inf:
            raise Shared.Data_Error(f"{name} has no elevation in the area of the grid. Use elevation data that cover the surveys.")
        # Fine cells for the cell mean and the wind exposure: each grid cell is cut into a whole number of fine cells of about the size of the cells of the file.
        # The paper cut its 100 m cells into 10 m cells of a 10 m file. A 30 m file gives fine cells of 25 or 33 m, and a file of 100 m or coarser gives the grid cells themselves.
        # Fine cells are not smaller than 10 m, and not more than the memory holds. They are counted on the grid itself, so that a widened grid has fine cells of the same size.
        step = max(1, min(int(round(cell / resolution)), int(cell // Dem_Cell), int(np.sqrt(Most_Fine_Cells / (given["Rows"] * given["Cols"])))))
        fine = cell / step
        try:
            dem = read_elevation(src, grid, grid["Left"], grid["Top"], fine, rows * step, cols * step, resolution)
            task.check()
            task.report("Looking for the sea", 0.2)
            # The sea is looked for in a wider area than the grid, in cells of 100 m as in the paper, or of the cell size when that is larger. Its corner is on a multiple of that size, so that the centres of the grid cells fall in its cells.
            side = max(Coast_Cell, cell)
            wide_left, wide_top = np.floor((grid["Left"] - Coast_Reach) / side) * side, np.ceil((grid["Top"] + Coast_Reach) / side) * side
            wide_rows, wide_cols = int(np.ceil((wide_top - grid["Top"] + rows * cell + Coast_Reach) / side)), int(np.ceil((grid["Left"] + cols * cell + Coast_Reach - wide_left) / side))
            wide = read_elevation(src, grid, wide_left, wide_top, side, wide_rows, wide_cols, resolution)
        except rasterio.RasterioIOError:
            raise Shared.Data_Error(f"{name} could not be read to its end. The file may be damaged.")
    task.check()
    elevation = cell_mean(dem, rows, cols, step)
    # The cells that count are those of the grid itself, and with a study area those inside it.
    area = given.get("Area") is not None
    known = elevation[inner][given["Area"]] if area else elevation
    if not np.isfinite(known).any():
        raise Shared.Data_Error(f"{name} has no elevation in the {'study area' if area else 'area of the grid'}. Use elevation data that cover the surveys.")
    if np.isnan(known).mean() > Empty_Share:
        remarks.append(f"{name} has no elevation for {np.isnan(known).mean():.0%} of the {'cells of the study area' if area else 'grid cells'}. These cells are not mapped.")
    task.report("Computing slope, aspect and position", 0.3)
    # Slope and aspect from the cell elevation, with rows running from north to south.
    grad_south, grad_east = np.gradient(elevation, cell)
    slope = np.degrees(np.arctan(np.hypot(grad_east, grad_south)))
    aspect = np.arctan2(-grad_east, grad_south)
    # Northness and eastness are weighted by slope, so flat cells stay near zero.
    factors = {"Elevation": elevation, "Slope": slope, "Northness": np.cos(aspect) * np.sin(np.radians(slope)), "Eastness": np.sin(aspect) * np.sin(np.radians(slope))}
    # Topographic position: elevation above the mean of the area around it. The window reaches the same distance at any cell size, and at least to the next cell.
    # At the border of the grid the window is filled with the cells at the border, as in the paper, so the margin of the grid keeps the survey cells away from it. A study area has the widening of its grid instead.
    nearest = ndimage.distance_transform_edt(np.isnan(elevation), return_distances = False, return_indices = True)
    filled = elevation[tuple(nearest)]
    for radius in Position_Radii:
        factors[f"Position_{radius}"] = elevation - ndimage.uniform_filter(filled, size = 2 * max(1, int(round(radius / cell))) + 1, mode = "nearest")
    # Wind exposure (Winstral Sx): steepest upwind horizon angle of the fine cells, positive when sheltered. The reach is the same distance at any cell size, and at least one fine cell.
    if wind_direction is None:
        remarks.append(No_Wind)
    else:
        theta, reach = np.radians(wind_direction), max(1, int(round(settings["Wind_Reach"] / fine)))
        sx = np.full(dem.shape, -90, dtype = "float32")
        for k in range(1, reach + 1):
            task.check()
            task.report("Computing the wind exposure", 0.3 + 0.6 * k / reach)
            di, dj = int(round(-k * np.cos(theta))), int(round(k * np.sin(theta)))
            # The angle is computed in the memory of the shifted elevation, since the fine cells of a large grid take much memory.
            angle = np.roll(dem, (-di, -dj), axis = (0, 1))
            angle -= dem
            angle /= np.float32(fine * np.hypot(di, dj))
            np.degrees(np.arctan(angle, out = angle), out = angle)
            np.fmax(sx, angle, out = sx)
        # Cells with no upwind elevation and cells near the border are left empty.
        sx[sx == -90] = np.nan
        sx[:reach, :], sx[-reach:, :], sx[:, :reach], sx[:, -reach:] = np.nan, np.nan, np.nan, np.nan
        factors["Wind_Exposure"] = cell_mean(sx, rows, cols, step)
    # Distance to the sea. The rule of the paper, heights of 6 m or less in connected areas of at least 5 km2, is used for every side of the grid.
    # The paper kept only the sea on the Lynn Canal side of the Juneau Icefield, which no rule can know for another area.
    # The level fits heights above the sea and heights above the ellipsoid where the two differ by a few metres, as at Juneau.
    task.report("Computing the distance to the sea", 0.9)
    sea = np.isfinite(wide) & (wide <= Sea_Level)
    labels, count = ndimage.label(sea)
    sizes = ndimage.sum(sea, labels, range(1, count + 1))
    sea = np.isin(labels, np.flatnonzero(sizes >= Min_Sea_Area / side ** 2) + 1)
    # The settings can limit the sea that counts to a range of longitude and latitude, for an area where the snow comes from the sea on one side.
    # The paper counted the sea west of 528 km east in UTM zone 8N, which is about 134.52°W. The sea outside the limits is left out after the small areas, as in the paper.
    limits = settings["Sea_Limits"] or [None] * 4
    limited = any(limit is not None for limit in limits)
    if limited:
        wide_east, wide_north = np.meshgrid(wide_left + (np.arange(wide_cols) + 0.5) * side, wide_top - (np.arange(wide_rows) + 0.5) * side)
        wide_lon, wide_lat = Transformer.from_crs(grid["Crs"], "EPSG:4326", always_xy = True).transform(wide_east, wide_north)
        for place, limit, lower in [(wide_lon, limits[0], True), (wide_lon, limits[1], False), (wide_lat, limits[2], True), (wide_lat, limits[3], False)]:
            if limit is not None:
                sea &= (place >= limit) if lower else (place <= limit)
    if sea.any():
        coast = ndimage.distance_transform_edt(~sea) * side / 1000
        wide_row = ((wide_top - (grid["Top"] - (np.arange(rows) + 0.5) * cell)) // side).astype(int)
        wide_col = ((grid["Left"] + (np.arange(cols) + 0.5) * cell - wide_left) // side).astype(int)
        factors["Coast_Distance"] = coast[np.ix_(wide_row, wide_col)].astype("float32")
    elif limited:
        remarks.append(f"The distance to the sea is left out. {name} shows no sea inside the sea limits. Check the limits in Method Settings.")
    else:
        remarks.append(f"The distance to the sea is left out. {name} shows no sea within {Coast_Reach / 1000:.0f} km of the grid. Sea is {Sea_Level} m or lower, on at least {Min_Sea_Area / 1e6:.0f} km². Use elevation data that reach the coast.")
    # A widened grid is cut back to the grid, and then the cells outside the study area are left empty.
    factors = {factor: factors[factor] for factor in Terrain_Factors if factor in factors}
    if pad:
        factors = {factor: layer[inner] for factor, layer in factors.items()}
    return {"Grid": given, "Factors": area_layers(factors, given), "Wind_Direction": wind_direction, "Remarks": remarks}
# Terrain factors from a ready GeoTIFF with one named band for each factor, such as Terrain Factors.tif of the paper. The file gives the grid. Any factors will do, with Elevation among them.
def read_factors(file):
    name = os.path.basename(file)
    try:
        src = rasterio.open(file)
    except rasterio.RasterioIOError:
        raise Shared.Data_Error(f"{name} could not be read as a GeoTIFF file.")
    with src:
        if src.crs is None:
            raise Shared.Data_Error(f"{name} has no coordinate system.")
        if not src.transform.is_rectilinear or src.transform.a <= 0 or src.transform.e >= 0 or abs(src.transform.a + src.transform.e) > 1e-6 * src.transform.a:
            raise Shared.Data_Error(f"{name} is not a north-up file with square cells.")
        if src.height * src.width > Most_Cells:
            raise Shared.Data_Error(f"{name} has {src.height:,} by {src.width:,} cells. A grid can have at most {Most_Cells / 1e6:.0f} million cells.")
        grid = new_grid(src.crs.to_wkt(), src.transform.c, src.transform.f, src.transform.a, src.height, src.width)
        if not keeps_distances(grid["Crs"], *cell_lonlat(grid, grid["Rows"] / 2, grid["Cols"] / 2)):
            raise Shared.Data_Error(f"{name} is not in metres with true distances. Use a coordinate system such as UTM.")
        names = [str(band).strip() if band else "" for band in src.descriptions]
        if "" in names or len(set(names)) < len(names):
            raise Shared.Data_Error(f"Each band of {name} needs a name, and no name twice. Name each band after its factor, such as Elevation. For elevation only, use Upload Elevation Data.")
        # The elevation moves the temperature to the cell, so no model works without it. A band with the name of a climate factor would be taken for that factor.
        if "Elevation" not in names:
            raise Shared.Data_Error(f"{name} has no band named Elevation. Its bands are {', '.join(names)}. The band with the elevation in m must have this name.")
        if set(names) & set(Climate_Factors + Cell_Columns):
            raise Shared.Data_Error(f"{name} has a band named {' and '.join(sorted(set(names) & set(Climate_Factors + Cell_Columns)))}. This name is used for another column of the model data.")
        try:
            factors = {band: src.read(k, masked = True).astype("float32").filled(np.nan) for k, band in enumerate(names, start = 1)}
        except rasterio.RasterioIOError:
            raise Shared.Data_Error(f"{name} could not be read to its end. The file may be damaged.")
    return {"Grid": grid, "Factors": factors, "Wind_Direction": None, "Remarks": []}
# Save terrain factors as a GeoTIFF with one named band for each factor.
def write_factors(file, terrain):
    grid, factors = terrain["Grid"], terrain["Factors"]
    with rasterio.open(file, "w", driver = "GTiff", height = grid["Rows"], width = grid["Cols"], count = len(factors), dtype = "float32", crs = grid["Crs"].to_wkt(), transform = grid["Transform"], nodata = np.nan, compress = "deflate") as dst:
        for band, name in enumerate(factors, start = 1):
            dst.write(factors[name].astype("float32"), band)
            dst.set_band_description(band, name)

# -----------------------------------------------------------------------------
# Daily climate data and climate factors.
# -----------------------------------------------------------------------------
# Read a daily climate table from a csv or xlsx file. It has one row for each day at each node, as Daily Climate Data.xlsx of the paper.
def read_climate(file):
    name = os.path.basename(file)
    guide = f"A climate table needs these columns: {Climate_Column_Text}."
    try:
        if file.lower().endswith((".xlsx", ".xlsm")):
            with pd.ExcelFile(file) as book:
                daily = book.parse("Daily" if "Daily" in book.sheet_names else book.sheet_names[0])
        else:
            # Columns are separated by commas, or by semicolons, often with decimal commas, as some spreadsheet programs write them.
            with open(file, encoding = "utf-8-sig", errors = "replace") as text:
                first, second = text.readline(), text.readline()
            semicolons = first.count(";") > first.count(",")
            daily = pd.read_csv(file, encoding = "utf-8-sig", sep = ";" if semicolons else ",", decimal = "," if semicolons and "," in second else ".")
    except OSError as error:
        raise Shared.Data_Error(f"Windows did not open {name} ({error.strerror or error}). Another program may have it open.")
    except (ValueError, KeyError, zipfile.BadZipFile):
        raise Shared.Data_Error(f"{name} could not be read as a table. {guide}")
    small = {str(column).strip().lower(): column for column in reversed(daily.columns)}
    missing = [column for column in Climate_Columns if column.lower() not in small]
    # A file without any of the columns is another kind of table. One that lacks some of them is told which.
    if len(missing) == len(Climate_Columns):
        raise Shared.Data_Error(f"{name} is not a climate table. {guide}")
    if missing:
        raise Shared.Data_Error(f"{name} has no {'columns' if len(missing) > 1 else 'column'} named {', '.join(missing)}. {guide}")
    daily = daily.rename(columns = {small[column.lower()]: column for column in ["Season"] + Climate_Columns + Wind_Columns if column.lower() in small})
    # A date written as one number, such as 20241001, is read as text. As a number it would be taken for a count of nanoseconds.
    daily["Date"] = pd.to_datetime(daily["Date"].astype(str) if pd.api.types.is_numeric_dtype(daily["Date"]) else daily["Date"], errors = "coerce")
    numbers = [column for column in Climate_Columns if column != "Date"]
    for column in numbers + [column for column in Wind_Columns if column in daily]:
        daily[column] = pd.to_numeric(daily[column], errors = "coerce")
    undated, empty = daily["Date"].isna(), daily[numbers].isna().any(axis = 1)
    if not len(daily):
        raise Shared.Data_Error(f"{name} has no rows. {guide}")
    if undated.any():
        raise Shared.Data_Error(f"{name} has {undated.sum():,} {'rows' if undated.sum() > 1 else 'row'} with a date the app cannot read. The first is in line {np.flatnonzero(undated)[0] + 2}. Write dates as year-month-day, such as 2024-10-01.")
    if empty.any():
        raise Shared.Data_Error(f"{name} has {empty.sum():,} {'rows' if empty.sum() > 1 else 'row'} with an empty value. The first is in line {np.flatnonzero(empty)[0] + 2}. {guide}")
    if daily["Temp"].abs().max() > Temp_Limit:
        raise Shared.Data_Error(f"{name} has temperatures up to {daily['Temp'].abs().max():g}, which cannot be °C. The column may have another unit, such as kelvin.")
    if daily["Precip"].min() < 0:
        raise Shared.Data_Error(f"{name} has precipitation below zero, down to {daily['Precip'].min():g}. Precipitation is the amount of each day in mm.")
    # The season of a day is the year in which its season ends. The factors use the dates, so this column is only a label. It is added when the table has none.
    if "Season" not in daily:
        first_month = int(Season_Days["South" if daily["Node_Lat"].mean() < 0 else "North"][0][:2])
        daily.insert(0, "Season", daily["Date"].dt.year + (daily["Date"].dt.month >= first_month))
    return daily[["Season"] + Climate_Columns + [column for column in Wind_Columns if column in daily]]
# Several daily climate tables as one table. A day at a node that more than one table has is taken once: from a table with wind data when there is one, since the wind gives the storm direction, and else from the table that is given first.
# The paper had two tables: the survey years with wind for the model cells, and all years without wind for the maps. Both have the same values where they have the same nodes and days.
# Joined, they give the cells and the maps the climate of the paper. The years of a joined table can have different nodes.
def join_climate(tables):
    daily = pd.concat(tables, ignore_index = True)
    if "Wind_Dir" in daily:
        daily = daily.sort_values("Wind_Dir", key = lambda column: column.isna(), kind = "stable")
    return daily.drop_duplicates(["Node_Lat", "Node_Lon", "Date"]).sort_index().reset_index(drop = True)
# Main wind direction on wet days, weighted by precipitation, in degrees from north. None when the table has no wind direction or no wet day.
def storm_direction(daily, settings = None):
    settings = complete(settings)
    if "Wind_Dir" not in daily:
        return None
    wet = daily[(daily["Precip"] >= settings["Storm_Precip"]) & daily["Wind_Dir"].notna()]
    if not len(wet):
        return None
    angle = np.radians(wet["Wind_Dir"])
    return float(np.degrees(np.arctan2((wet["Precip"] * np.sin(angle)).sum(), (wet["Precip"] * np.cos(angle)).sum())) % 360)
# The days of the season that ends in the given year: its first day, the last day of winter, the first day of spring and the survey day.
# The season starts on the last 1 October on or before the survey day, as in the paper, where it ran from 1 October to mid-July. Winter ends on 30 April and spring starts on 1 April.
# In the southern hemisphere the snow falls half a year later: the season starts on 1 April, winter ends on 31 October and spring starts on 1 October. A survey in January then closes the season that started in April of the year before.
# A survey before the end of winter cuts the winter at the survey day.
def season_days(season, day, hemisphere):
    first_day, winter_day, spring_day = Season_Days[hemisphere][:3]
    try:
        survey = pd.Timestamp(f"{int(season)}-{day}")
    except ValueError:
        raise Shared.Data_Error(f"{day} is not a day of {season}. A survey day is a month and a day, such as {Season_Days[hemisphere][3]}.")
    start = pd.Timestamp(f"{survey.year}-{first_day}")
    if start > survey:
        start = pd.Timestamp(f"{survey.year - 1}-{first_day}")
    winter = pd.Timestamp(f"{start.year + (winter_day < first_day)}-{winter_day}")
    spring = pd.Timestamp(f"{start.year + (spring_day < first_day)}-{spring_day}")
    return start, min(winter, survey), spring, survey
# The years whose season, from its first day to the survey day, is in a daily climate table. These are the years that can be mapped.
def climate_seasons(daily, grid, day = None):
    day = day or Season_Days[grid["Hemisphere"]][3]
    dates = pd.DatetimeIndex(pd.to_datetime(daily["Date"]).unique())
    seasons = []
    for year in range(dates.min().year, dates.max().year + 1):
        start, winter, spring, survey = season_days(year, day, grid["Hemisphere"])
        if ((dates >= start) & (dates <= survey)).sum() >= (survey - start).days + 1 - Most_Missing_Days:
            seasons.append(year)
    return seasons
# Share of each climate node in the value at each cell, as one row of weights for each cell.
def node_weights(node_lat, node_lon, lat, lon):
    lats, lons = np.unique(node_lat), np.unique(node_lon)
    weights, cells = np.zeros((len(lat), len(node_lat))), np.arange(len(lat))
    if len(node_lat) == len(lats) * len(lons):
        # Nodes on a full grid, as those of ERA5: bilinear weights of the four nodes around each cell, as in the paper. The nodes are in the order of latitude and then longitude.
        # A cell outside the nodes takes the values at the nearest edge of the nodes. The paper had no such cell, and values carried on beyond the nodes can become absurd.
        # With one row or one column of nodes, the weights are between two nodes, and one node alone gives its values to every cell.
        i0 = np.clip(np.searchsorted(lats, lat, side = "right") - 1, 0, max(len(lats) - 2, 0))
        j0 = np.clip(np.searchsorted(lons, lon, side = "right") - 1, 0, max(len(lons) - 2, 0))
        i1, j1 = np.minimum(i0 + 1, len(lats) - 1), np.minimum(j0 + 1, len(lons) - 1)
        fi = np.clip((lat - lats[i0]) / np.where(i1 > i0, lats[i1] - lats[i0], 1), 0, 1)
        fj = np.clip((lon - lons[j0]) / np.where(j1 > j0, lons[j1] - lons[j0], 1), 0, 1)
        for i, j, weight in [(i0, j0, (1 - fi) * (1 - fj)), (i0, j1, (1 - fi) * fj), (i1, j0, fi * (1 - fj)), (i1, j1, fi * fj)]:
            weights[cells, i * len(lons) + j] += weight
    else:
        # Other nodes, such as weather stations: the four nearest nodes, weighted by the inverse of their squared distance.
        distance = np.maximum(np.hypot((lon[:, None] - node_lon) * np.cos(np.radians(lat))[:, None], lat[:, None] - node_lat), 1e-9)
        near = np.argsort(distance, axis = 1)[:, :Near_Nodes]
        share = 1 / np.take_along_axis(distance, near, axis = 1) ** 2
        weights[cells[:, None], near] = share / share.sum(axis = 1, keepdims = True)
    return weights
# The four climate factors of one season on the grid, from a daily climate table and the elevation of the cells. The season is the year in which it ends, and the day is the survey day as month and day.
# With rows and columns, the factors are computed for these cells only, with one value for each cell. Without them they come as arrays on the grid, empty where the elevation is.
def climate_factors(daily, grid, elevation, season, day = None, rows = None, cols = None, settings = None):
    settings = complete(settings)
    day = day or chosen_day(settings, grid)
    start, winter_end, spring_start, survey = season_days(season, day, grid["Hemisphere"])
    whole = rows is None
    if whole:
        rows, cols = np.nonzero(np.isfinite(elevation))
    rows, cols = np.asarray(rows), np.asarray(cols)
    # The days of the season are chosen by their dates, so a table of any length and with any season labels will do.
    daily = daily.assign(Date = pd.to_datetime(daily["Date"]))
    part = daily[daily["Date"].between(start, survey)]
    span = f"{start.day} {start:%B %Y} to {survey.day} {survey:%B %Y}"
    if part["Date"].nunique() < (survey - start).days + 1 - Most_Missing_Days:
        raise Shared.Data_Error(f"The climate data have {part['Date'].nunique()} of the {(survey - start).days + 1} days of season {season}. The season is {span}. Add the missing days.")
    temp = part.pivot_table(index = "Date", columns = ["Node_Lat", "Node_Lon"], values = "Temp")
    precip = part.pivot_table(index = "Date", columns = ["Node_Lat", "Node_Lon"], values = "Precip") / 1000
    node_elev = part.groupby(["Node_Lat", "Node_Lon"])["Node_Elev"].first()
    if temp.shape[1] != len(node_elev) or precip.shape[1] != len(node_elev) or temp.isna().values.any() or precip.isna().values.any() or node_elev.isna().any():
        raise Shared.Data_Error(f"The climate data have gaps in season {season} ({span}). Each node needs its elevation. Each day needs temperature and precipitation.")
    node_lat, node_lon = node_elev.index.get_level_values(0).values, node_elev.index.get_level_values(1).values
    lon, lat = cell_lonlat(grid, rows, cols)
    # The nodes must lie around the cells, or close to them. Otherwise the table is of another area, and its climate would be given to the cells without a word.
    if len(rows) and max(node_lat.min() - lat.min(), lat.max() - node_lat.max(), node_lon.min() - lon.min(), lon.max() - node_lon.max()) > Node_Reach:
        raise Shared.Data_Error(f"The climate nodes are too far from the cells. Nodes: {Shared.degrees(node_lat.min(), 'SN')} to {Shared.degrees(node_lat.max(), 'SN')}, {Shared.degrees(node_lon.min(), 'WE')} to {Shared.degrees(node_lon.max(), 'WE')}. Cells: near {Shared.degrees(lat.mean(), 'SN', 2)}, {Shared.degrees(lon.mean(), 'WE', 2)}. Use climate data of the survey area. Longitudes go from -180 to 180.")
    height = elevation[rows, cols].astype("float64")
    winter, spring = np.asarray(temp.index <= winter_end), np.asarray(temp.index >= spring_start)
    values = {name: np.full(len(rows), np.nan) for name in Climate_Factors}
    # The cells are taken in blocks, so that the daily values of all cells of a large grid fit in the memory.
    block = max(1, int(Climate_Values / max(temp.shape)))
    for first in range(0, len(rows), block):
        chosen = slice(first, first + block)
        weights = node_weights(node_lat, node_lon, lat[chosen], lon[chosen])
        # Daily temperature moved to the cell elevation with a fixed lapse rate.
        cell_temp = weights @ temp.values.T + settings["Lapse_Rate"] * (height[chosen, None] - weights @ node_elev.values[:, None]) / 1000
        cell_precip = weights @ precip.values.T
        values["Winter_Precip"][chosen] = cell_precip[:, winter].sum(axis = 1)
        values["Snow_Precip"][chosen] = (cell_precip * (cell_temp <= settings["Snow_Temp"])).sum(axis = 1)
        values["Winter_Temp"][chosen] = cell_temp[:, winter].mean(axis = 1)
        values["Spring_Melt"][chosen] = np.clip(cell_temp[:, spring], 0, None).sum(axis = 1)
    # A cell without elevation has no temperature, so it gets no climate factor at all.
    for name in Climate_Factors:
        values[name][np.isnan(height)] = np.nan
    if not whole:
        return values
    layers = {name: np.full(elevation.shape, np.nan) for name in Climate_Factors}
    for name in Climate_Factors:
        layers[name][rows, cols] = values[name]
    return layers
# The number of cells outside the climate nodes of one season. Such a cell takes the climate at the nearest edge of the nodes, moved to its own elevation.
# A table that was joined from several tables can have other nodes in each season, so the nodes are those of the days of the season.
def outside_nodes(daily, grid, rows, cols, season, day):
    start, winter, spring, survey = season_days(season, day, grid["Hemisphere"])
    part = daily[pd.to_datetime(daily["Date"]).between(start, survey)]
    lon, lat = cell_lonlat(grid, rows, cols)
    return int(((lat < part["Node_Lat"].min()) | (lat > part["Node_Lat"].max()) | (lon < part["Node_Lon"].min()) | (lon > part["Node_Lon"].max())).sum())
# Years as a short text, with the years that follow each other as a range, such as 2013 to 2020, 2022 and 2023.
def year_text(years):
    years, parts = sorted({int(year) for year in years}), []
    for year in years:
        if parts and year == parts[-1][-1] + 1:
            parts[-1].append(year)
        else:
            parts.append([year])
    parts = [f"{part[0]} to {part[-1]}" if len(part) > 2 else ", ".join(str(year) for year in part) for part in parts]
    parts = ", ".join(parts).split(", ")
    return " and ".join([", ".join(parts[:-1]), parts[-1]]) if len(parts) > 1 else parts[0] if parts else ""
# The model data: the cells with their terrain factors, and with the climate factors of their survey year up to their survey day. Cells without a factor are left out, with a remark.
# With a list of factors, as the factors chosen in step 4 of Model Development, the model data have only these, so that a cell is left out only when it has no value for one of them.
def cell_factors(cells, terrain, daily, settings = None, factors = None):
    settings, grid, remarks = complete(settings), terrain["Grid"], []
    data = cells.copy()
    rows, cols = data["Row"].values, data["Col"].values
    # The rows and columns of the cells are places in the layers of the terrain factors, so both must be on one grid: each cell centre is where its row and column are in that grid.
    if max(np.abs(data["East"] - (grid["Left"] + (cols + 0.5) * grid["Cell"])).max(), np.abs(data["North"] - (grid["Top"] - (rows + 0.5) * grid["Cell"])).max()) > grid["Cell"] / 2:
        raise Shared.Data_Error("The cells and the terrain factors are on different grids. Make the cells again on the grid of the terrain factors.")
    for name, layer in terrain["Factors"].items():
        data[name] = layer[rows, cols]
    for name in Climate_Factors:
        data[name] = np.nan
    for year in sorted(data["Year"].unique()):
        chosen = (data["Year"] == year).values
        values = climate_factors(daily, grid, terrain["Factors"]["Elevation"], year, chosen_day(settings, grid, year), rows[chosen], cols[chosen], settings)
        for name in Climate_Factors:
            data.loc[chosen, name] = values[name]
    if factors is not None:
        data = data[[column for column in data.columns if column in Cell_Columns or column in factors]]
    empty = data[factor_names(data)].isna().any(axis = 1)
    if empty.any():
        remarks.append(f"{empty.sum():,} of the {len(data):,} cells are left out. They have no value for {', '.join(name for name in factor_names(data) if data[name].isna().any())}.")
    # A cell outside the climate nodes of its survey year takes the climate at the nearest edge of the nodes, which is said in a remark.
    data = data[~empty].reset_index(drop = True)
    outside = sum(outside_nodes(daily, grid, part["Row"].values, part["Col"].values, year, chosen_day(settings, grid, year)) for year, part in data.groupby("Year"))
    if outside:
        remarks.append(f"{outside:,} of the {len(data):,} cells lie outside the climate nodes. They take the climate of the nearest nodes, which is less sure.")
    return data, remarks
# The factors of the model data: every column that is not a cell value, in the order of the table. In the paper these are the eight terrain factors and then the four climate factors.
def factor_names(data):
    return [column for column in data.columns if column not in Cell_Columns]
# The daily climate table of another climate: warmer by a number of degrees, and with precipitation changed by a percentage. Future Prediction maps the SWE of such a climate.
# A change below -100% leaves no precipitation, since there is none below zero.
def shift_climate(daily, warming = 0, precip_change = 0):
    shifted = daily.copy()
    shifted["Temp"] = shifted["Temp"] + warming
    shifted["Precip"] = shifted["Precip"] * max(1 + precip_change / 100, 0)
    return shifted

# -----------------------------------------------------------------------------
# Models and validation.
# -----------------------------------------------------------------------------
# One of the six candidate models, not yet fitted. Factors are standardized for the distance-based models. The number of cells keeps the neighbors of the first model below the cells it is fitted with.
def make_model(name, factors, settings, cells):
    values = dict(settings["Models"][name])
    if name in ["XGBoost without constraints", "XGBoost"]:
        import xgboost
        if name == "XGBoost":
            values["monotone_constraints"] = tuple(Signs.get(factor, 0) for factor in factors)
        # One thread: with several threads the trees depend on their number, so each computer would give a slightly different model. A fit of a few thousand cells takes a third of a second.
        # The model of the paper could not be fitted again exactly, neither here nor with the library versions of the paper: the predictions for its cells differ by 0.02 m w.e. on average, as much as between two numbers of threads.
        return xgboost.XGBRegressor(random_state = settings["Seed"], n_jobs = 1, **values)
    if name == "Random forest":
        from sklearn.ensemble import RandomForestRegressor
        return RandomForestRegressor(n_jobs = -1, random_state = settings["Seed"], **values)
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    if name == "K-nearest neighbors":
        from sklearn.neighbors import KNeighborsRegressor
        values["n_neighbors"] = min(values["n_neighbors"], cells)
        return make_pipeline(StandardScaler(), KNeighborsRegressor(**values))
    if name == "Support vector machine":
        from sklearn.svm import SVR
        return make_pipeline(StandardScaler(), SVR(**values))
    from sklearn.neural_network import MLPRegressor
    return make_pipeline(StandardScaler(), MLPRegressor(random_state = settings["Seed"], **values))
# The model data must have enough cells and enough factors, and a number for the SWE and for every factor of every cell. Some models stop at an empty value, and others take it without a word.
def check_cells(data):
    if len(data) < Least_Cells:
        raise Shared.Data_Error(f"The model data have {len(data)} cells. A model needs at least {Least_Cells}. Add GPR surveys, or use a smaller cell size.")
    factors = factor_names(data)
    if len(factors) < Least_Factors:
        raise Shared.Data_Error(f"The model data have {len(factors)} {'factor' if len(factors) == 1 else 'factors'}. A model needs at least {Least_Factors}.")
    numbers = data[["SWE"] + factor_names(data)]
    empty = [column for column in numbers if not pd.api.types.is_numeric_dtype(numbers[column]) or not np.isfinite(numbers[column].to_numpy(dtype = float)).all()]
    if empty:
        raise Shared.Data_Error(f"The model data have cells without a number for {', '.join(empty)}. Each cell needs its SWE and every factor.")
# Accuracy of predicted SWE for all cells and for each survey year: RMSE, mean absolute error, mean bias and R2.
def accuracy(test, name, predicted, swe, years):
    table = []
    for year, chosen in [("All", np.full(len(swe), True))] + [(year, years == year) for year in sorted(set(years))]:
        error = predicted[chosen] - swe[chosen]
        spread = np.sum((swe[chosen] - swe[chosen].mean()) ** 2)
        table.append([test, name, year, chosen.sum(), np.sqrt(np.mean(error ** 2)), np.mean(np.abs(error)), np.mean(error), 1 - np.sum(error ** 2) / spread if spread > 0 else np.nan])
    return table
# Test group of each cell. Whole blocks go into the groups: the blocks with the most cells first, each into the group with the fewest cells so far, so that the groups hold about equal numbers of cells.
# This is the rule of GroupKFold of scikit-learn, which the paper used. With fewer blocks than groups, each block is a group of its own.
# Blocks with equal numbers of cells are taken in a fixed order, as scikit-learn does today. Its earlier versions, as the one of the paper, left their order to the sorting of NumPy,
# which changes with its version and with the processor. The Within year test of the paper therefore had some of these blocks in other groups, and its numbers differ a little (RMSE by up to 0.005 m w.e.).
def block_folds(blocks, folds):
    names, index = np.unique(blocks, return_inverse = True)
    counts = np.bincount(index)
    load, fold = np.zeros(min(folds, len(names))), np.zeros(len(names), dtype = int)
    for block in np.argsort(counts, kind = "stable")[::-1]:
        fold[block] = np.argmin(load)
        load[fold[block]] += counts[block]
    return fold[index]
# Validation of the chosen models with the three block cross-validations of the paper, and factor importance in the new place test. A test that the data cannot support is left out, with a remark.
def validate(data, models = None, settings = None, task = None):
    task, settings = task or Shared.Quiet_Task(), complete(settings)
    check_cells(data)
    # The models run in the order of the paper, with one series of random shuffles for all of them, so that all six models together give the numbers of the paper.
    models = [name for name in Models if name in (models or ["XGBoost"])]
    if not models:
        raise Shared.Data_Error(f"No model is chosen for the tests. The models are {', '.join(Models)}.")
    factors, swe, years, blocks = factor_names(data), data["SWE"].values, data["Year"].values, data["Block"].values
    survey_years, folds, repeats, tests, remarks = sorted(set(years)), settings["Folds"], settings["Repeats"], {}, []
    # With one test group, no cell would be left to fit the models with.
    if folds < 2 or repeats < 1:
        raise Shared.Data_Error(f"The tests need at least 2 test groups and 1 shuffle. The settings have {folds} and {repeats}.")
    # Within year: part of the 5 km blocks of one survey year is left out. New place: the same blocks are left out in all years. New year: one survey year is left out.
    # Each test is a list of the cells to fit the model with and the cells that are held out.
    if len(survey_years) < 2:
        remarks.append("The tests Within year and New year are left out. They need two or more survey years.")
    elif min(len(set(blocks[years == year])) for year in survey_years) < 2:
        remarks.append(f"The test Within year is left out. Each year needs cells in two or more blocks of {settings['Block_Size'] / 1000:g} km.")
    else:
        tests["Within year"] = []
        for year in survey_years:
            rows_year = np.flatnonzero(years == year)
            fold = block_folds(blocks[rows_year], folds)
            tests["Within year"] += [(np.setdiff1d(np.arange(len(data)), rows_year[fold == k]), rows_year[fold == k]) for k in range(fold.max() + 1)]
    if len(set(blocks)) < 2:
        remarks.append(f"The test New place and the factor importance are left out. All cells lie in one block of {settings['Block_Size'] / 1000:g} km.")
    else:
        fold = block_folds(blocks, folds)
        tests["New place"] = [(np.flatnonzero(fold != k), np.flatnonzero(fold == k)) for k in range(fold.max() + 1)]
    if len(survey_years) > 1:
        tests["New year"] = [(np.flatnonzero(years != year), np.flatnonzero(years == year)) for year in survey_years]
    # A test is left out as well when one of its models would be fitted with fewer cells than a model needs, such as New year when all but a few cells are of one survey.
    for test in list(tests):
        fewest = min(len(train) for train, held in tests[test])
        if fewest < Least_Cells:
            remarks.append(f"The test {test} is left out" + (" with the factor importance" if test == "New place" else "") + f". It would fit a model with {fewest} cells. A model needs at least {Least_Cells}.")
            del tests[test]
    # Importance is the rise in RMSE when one factor is shuffled among the held-out cells.
    rng = np.random.default_rng(settings["Seed"])
    outputs, importance = {}, pd.DataFrame({"Factor": factors})
    steps, step = len(models) * sum(len(splits) for splits in tests.values()), 0
    for test, splits in tests.items():
        for name in models:
            predicted = np.zeros(len(data))
            shuffled = np.zeros((len(factors), repeats, len(data)))
            for train, held in splits:
                task.check()
                task.report(f"Test {test}: {name}", step / steps)
                model = make_model(name, factors, settings, len(train)).fit(data.iloc[train][factors], swe[train])
                held_cells = data.iloc[held][factors]
                predicted[held] = model.predict(held_cells)
                if test == "New place":
                    for f, factor in enumerate(factors):
                        for r in range(repeats):
                            mixed = held_cells.copy()
                            mixed[factor] = rng.permutation(mixed[factor].values)
                            shuffled[f, r, held] = model.predict(mixed)
                step += 1
            outputs[(name, test)] = predicted
            if test == "New place":
                base = np.sqrt(np.mean((predicted - swe) ** 2))
                importance[name] = [np.mean(np.sqrt(np.mean((shuffled[f] - swe) ** 2, axis = 1))) - base for f in range(len(factors))]
    # Accuracy for all cells and for each survey year, and the comparison of the models: RMSE and R2 of each model in each test.
    table = pd.DataFrame([row for (name, test), predicted in outputs.items() for row in accuracy(test, name, predicted, swe, years)], columns = Accuracy_Columns)
    summary = table[table["Year"] == "All"].set_index(["Test", "Model"])
    comparison = pd.DataFrame({f"{metric}, {test}": summary.loc[test][metric] for test in tests for metric in ["RMSE", "R2"]}).reindex(models)
    comparison.index.name = "Model"
    predictions = data[[column for column in ["Year", "Row", "Col", "East", "North", "Block", "SWE"] if column in data]].copy()
    for (name, test), predicted in outputs.items():
        predictions[f"{name}, {test}"] = predicted
    return {"Tests": list(tests), "Models": models, "Accuracy": table, "Comparison": comparison, "Importance": importance.sort_values(models[-1], ascending = False).reset_index(drop = True) if "New place" in tests else None, "Predictions": predictions, "Remarks": remarks}
# Calibration of one model with all cells. The model keeps its data, its settings and the range of each factor, which the maps and the model folder need.
def fit(data, name = "XGBoost", settings = None, task = None):
    task, settings = task or Shared.Quiet_Task(), complete(settings)
    check_cells(data)
    factors, swe = factor_names(data), data["SWE"].values
    task.check()
    task.report(f"Fitting the model with {len(data):,} cells")
    fitted = make_model(name, factors, settings, len(data)).fit(data[factors], swe)
    predicted = fitted.predict(data[factors])
    ranges = {factor: [float(data[factor].min()), float(data[factor].max())] for factor in factors}
    return {"Name": name, "Factors": factors, "Fitted": fitted, "Data": data, "Settings": settings, "Ranges": ranges, "Predicted": predicted, "Accuracy": pd.DataFrame(accuracy("Calibration", name, predicted, swe, data["Year"].values), columns = Accuracy_Columns)}

# -----------------------------------------------------------------------------
# Annual SWE maps.
# -----------------------------------------------------------------------------
# Glacier cells of a mask GeoTIFF as a True and False array on the grid. A mask on another grid or in another coordinate system takes the nearest mask cell, as the 120 m glacier outlines of the paper. Cells above zero are glacier.
# On a grid with a study area, only the glacier cells inside the study area count.
def read_mask(file, grid):
    name = os.path.basename(file)
    mask = np.zeros((grid["Rows"], grid["Cols"]), dtype = "float32")
    try:
        with rasterio.open(file) as src:
            if src.crs is None:
                raise Shared.Data_Error(f"{name} has no coordinate system.")
            reproject(rasterio.band(src, 1), mask, src_nodata = src.nodata, dst_transform = grid["Transform"], dst_crs = grid["Crs"].to_wkt(), dst_nodata = 0, resampling = Resampling.nearest)
    except rasterio.RasterioIOError:
        raise Shared.Data_Error(f"{name} could not be read as a GeoTIFF file.")
    glacier = (mask > 0) if grid.get("Area") is None else (mask > 0) & grid["Area"]
    if not glacier.any():
        raise Shared.Data_Error(f"{name} has no glacier cell in the {'area of the grid' if grid.get('Area') is None else 'study area'}. A mask has values above zero on the glaciers and zero elsewhere.")
    return glacier
# SWE maps of the given years from a fitted model, the terrain factors and a daily climate table: the maps of the paper, and the prediction for any other climate.
# Without years, every season in the table is mapped. The mask is a True and False array on the grid (read_mask), and the day is the day of the maps as month and day.
def map_swe(model, terrain, daily, years = None, mask = None, day = None, task = None):
    task, grid, settings, ranges = task or Shared.Quiet_Task(), terrain["Grid"], model["Settings"], model["Ranges"]
    day = day or chosen_day(settings, grid)
    terrain_names = [name for name in model["Factors"] if name not in Climate_Factors]
    climate_names = [name for name in model["Factors"] if name in Climate_Factors]
    if not climate_names:
        raise Shared.Data_Error(No_Climate)
    missing = [name for name in terrain_names if name not in terrain["Factors"]]
    if missing:
        raise Shared.Data_Error(f"The terrain factors have no {', '.join(missing)}, which the model uses.")
    seasons = climate_seasons(daily, grid, day)
    years = seasons if years is None else list(years)
    if not years or set(years) - set(seasons):
        raise Shared.Data_Error(f"The climate data have no full season of {year_text(set(years) - set(seasons)) or 'any year'}. A season runs up to {int(day[3:])} {pd.Timestamp(f'2000-{day}'):%B}, the day of the maps. " + (f"The data have the seasons {year_text(seasons)}." if seasons else "The data have no full season."))
    # Glacier cells with terrain factors inside the range of the model cells. Outside it the model has no data, so these cells are left empty. The values are compared as they are in the model data.
    keep = np.full((grid["Rows"], grid["Cols"]), True) if mask is None else np.array(mask, dtype = bool)
    mask_cells = int(keep.sum())
    # The climate factors move the temperature to the elevation of each cell, so a cell without elevation is left empty, also when the model does not use the elevation itself.
    keep &= np.isfinite(terrain["Factors"]["Elevation"])
    for name in terrain_names:
        layer = terrain["Factors"][name].astype("float64")
        keep &= (layer >= ranges[name][0]) & (layer <= ranges[name][1])
    rows, cols = np.nonzero(keep)
    if not len(rows):
        raise Shared.Data_Error("No cell can be mapped. All " + ("mask " if mask is not None else "") + "cells have terrain outside the range of the model cells.")
    # The table of the mapped cells has a row for each of them, also for a model without terrain factors.
    cells = pd.DataFrame({name: terrain["Factors"][name][rows, cols] for name in terrain_names}, index = pd.RangeIndex(len(rows)))
    maps = np.full((len(years), grid["Rows"], grid["Cols"]), np.nan, dtype = "float32")
    summary = []
    for k, year in enumerate(years):
        task.check()
        task.report(f"Mapping the SWE of {year}", k / len(years))
        values = climate_factors(daily, grid, terrain["Factors"]["Elevation"], year, day, rows, cols, settings)
        swe = model["Fitted"].predict(cells.assign(**values)[model["Factors"]])
        # SWE cannot be negative, so negative predictions are set to 0.
        negative = np.mean(swe < 0)
        swe = np.clip(swe, 0, None)
        maps[k, rows, cols] = swe
        # Share of cells whose climate factors all fall inside the range of the survey years.
        inside = np.all([(values[name] >= ranges[name][0]) & (values[name] <= ranges[name][1]) for name in climate_names], axis = 0)
        # Water volume in Gt: SWE (m) times cell area (m2), and 1 m3 of water is 1 t.
        summary.append([year, swe.mean(), swe.sum() * grid["Cell"] ** 2 / 1e9, np.mean(inside), values["Winter_Precip"].mean(), negative])
    summary = pd.DataFrame(summary, columns = Summary_Columns)
    # A tree model predicts no SWE beyond what it has seen, so the maps of years with a climate outside the range of the survey years are less certain.
    low = list(summary["Year"][summary["Share in climate range"] < Low_Share])
    remarks = [f"The climate of {year_text(low)} is new to the model. Fewer than {Low_Share:.0%} of the cells are inside its range. The SWE of {'these years' if len(low) > 1 else 'this year'} is less sure."] if low else []
    # Cells outside the climate nodes of a year take the climate at the nearest edge of the nodes. The years with the same number of such cells share one remark, which names them when the years differ.
    outside = {}
    for year in years:
        outside.setdefault(outside_nodes(daily, grid, rows, cols, year, day), []).append(year)
    remarks += [(f"{year_text(group)}: " if len(outside) > 1 else "") + f"{count:,} of the {len(rows):,} cells lie outside the climate nodes. They take the climate of the nearest nodes, which is less sure." for count, group in outside.items() if count]
    return {"Years": years, "Maps": maps, "Summary": summary, "Cells": len(rows), "Mask_Cells": mask_cells, "Day": day, "Remarks": remarks}
# Why a file could not be written or read, in a few words: the reason that Windows gives, or else the first line of the error.
def write_reason(error):
    return getattr(error, "strerror", None) or (str(error) or type(error).__name__).splitlines()[0]
# Save one SWE map as a GeoTIFF with one band of SWE in m w.e. A map that cannot be written is told in a sentence.
# The errors of the writing have no common kind: a map of the same name that is read-only, or open in another program, raises an error that is not an error of Windows. So every error is caught here.
def write_map(file, layer, grid):
    try:
        with rasterio.open(file, "w", driver = "GTiff", height = grid["Rows"], width = grid["Cols"], count = 1, dtype = "float32", crs = grid["Crs"].to_wkt(), transform = grid["Transform"], nodata = np.nan, compress = "deflate") as dst:
            dst.write(layer.astype("float32"), 1)
            dst.set_band_description(1, "SWE (m w.e.)")
    except Exception as error:
        raise Shared.Data_Error(f"{os.path.basename(file)} could not be saved in {os.path.dirname(file)} ({write_reason(error)}). Another program may have the file open. Or the folder cannot be written.")

# -----------------------------------------------------------------------------
# Model folder.
# -----------------------------------------------------------------------------
# Whether a model with maps of the given years can be saved in a folder. A folder that cannot take it is refused with a sentence, also before a long step that ends with save_model.
# The app replaces only the files of an earlier model, and deletes nothing. A folder that is no model folder and has files of these names, such as the data of the paper or the example maps, is refused.
# So is a model folder with maps of years that this model does not map: Map View would show them together with the new maps.
def check_folder(folder, years = ()):
    map_folder, new = os.path.join(folder, Map_Subfolder), {f"SWE {year}.tif" for year in years}
    try:
        old = [name for name in os.listdir(map_folder) if name.lower().endswith((".tif", ".tiff"))] if os.path.isdir(map_folder) else []
    except OSError as error:
        raise Shared.Data_Error(f"Windows did not open the folder {map_folder} ({error.strerror or error}).")
    if not os.path.isfile(os.path.join(folder, Settings_File)):
        other = [name for name in Folder_Files if os.path.isfile(os.path.join(folder, name))] + [os.path.join(Map_Subfolder, name) for name in old]
        if other:
            raise Shared.Data_Error(f"The folder {folder} already has {other[0]}" + (f" and {len(other) - 1} more {'files' if len(other) > 2 else 'file'}" if len(other) > 1 else "") + ". No model of this app wrote " + ("them" if len(other) > 1 else "it") + ". Choose a new or empty folder for the model.")
    elif set(old) - new:
        raise Shared.Data_Error(f"The model folder {folder} has other SWE maps, such as {sorted(set(old) - new)[0]}. The new model does not replace them. Choose a new folder for the model.")
# Save a model with all that Future Prediction and Map View need: the fitted model, its settings and data, the terrain factors, the daily climate table, the results of the validation,
# the glacier mask and the maps. The files of an earlier model in the folder are replaced.
def save_model(folder, model, terrain, daily, results = None, mask = None, maps = None, task = None):
    task, grid, map_folder = task or Shared.Quiet_Task(), terrain["Grid"], os.path.join(folder, Map_Subfolder)
    task.report("Saving the model folder", 0)
    check_folder(folder, maps["Years"] if maps else [])
    try:
        os.makedirs(map_folder if maps else folder, exist_ok = True)
        # An XGBoost model is saved as it is, as in the paper. The other models have no such file: they are fitted again from the model data when the folder is opened, which gives the same model.
        if hasattr(model["Fitted"], "save_model"):
            model["Fitted"].save_model(os.path.join(folder, Model_File))
        else:
            with open(os.path.join(folder, Model_File), "w", encoding = "utf-8") as file:
                json.dump({"Model": model["Name"], "Note": f"This model is fitted again from {Data_File} when the folder is opened."}, file, indent = 4)
        notes = {"Version": Shared.Version, "Model": model["Name"], "Factors": model["Factors"], "Ranges": model["Ranges"], "Settings": model["Settings"], "Wind_Direction": terrain["Wind_Direction"], "Mask": mask is not None, "Map_Day": maps["Day"] if maps else None, "Years": [int(year) for year in maps["Years"]] if maps else []}
        with open(os.path.join(folder, Settings_File), "w", encoding = "utf-8") as file:
            json.dump(notes, file, indent = 4, default = float)
        # The factors are written with all their digits. Terrain factors are kept with seven digits in the memory, and a model fitted again from rounded values would have other ranges and slightly other predictions.
        model["Data"].astype({factor: "float64" for factor in model["Factors"]}).to_csv(os.path.join(folder, Data_File), index = False)
        write_factors(os.path.join(folder, Factor_File), terrain)
        daily.assign(Date = pd.to_datetime(daily["Date"]).dt.strftime("%Y-%m-%d")).to_csv(os.path.join(folder, Climate_File), index = False)
        task.check()
        task.report("Saving the model results", 0.3)
        # Accuracy and predictions of the calibration, after those of the tests when there are any.
        predictions = (results["Predictions"] if results else model["Data"][[column for column in ["Year", "Row", "Col", "East", "North", "Block", "SWE"] if column in model["Data"]]]).copy()
        predictions[f"{model['Name']}, Calibration"] = model["Predicted"]
        with pd.ExcelWriter(os.path.join(folder, Result_File)) as writer:
            if results:
                results["Comparison"].to_excel(writer, sheet_name = "Comparison", index_label = "Model")
            pd.concat([results["Accuracy"], model["Accuracy"]] if results else [model["Accuracy"]], ignore_index = True).to_excel(writer, sheet_name = "Accuracy", index = False)
            if results and results["Importance"] is not None:
                results["Importance"].to_excel(writer, sheet_name = "Importance", index = False)
            predictions.to_excel(writer, sheet_name = "Predictions", index = False)
        if mask is not None:
            with rasterio.open(os.path.join(folder, Mask_File), "w", driver = "GTiff", height = grid["Rows"], width = grid["Cols"], count = 1, dtype = "uint8", crs = grid["Crs"].to_wkt(), transform = grid["Transform"], compress = "deflate") as dst:
                dst.write(mask.astype("uint8"), 1)
        if maps:
            maps["Summary"].to_csv(os.path.join(folder, Summary_File), index = False)
            for k, year in enumerate(maps["Years"]):
                task.check()
                task.report(f"Saving the SWE map of {year}", 0.5 + 0.5 * k / len(maps["Years"]))
                write_map(os.path.join(map_folder, f"SWE {year}.tif"), maps["Maps"][k], grid)
    # A stop of the user and the sentence of a map that could not be written go on as they are. Every other error of the writing is told in a sentence here.
    # The files are written by several libraries, whose errors have no common kind: a GeoTIFF that is read-only, or open in another program, raises an error that is not an error of Windows.
    except (Shared.Stopped, Shared.Data_Error):
        raise
    except Exception as error:
        raise Shared.Data_Error(f"The model folder {folder} could not be written ({write_reason(error)}). Another program may have one of its files open. Or its path is longer than 260 characters.")
# Read a model folder: the model, ready to predict, with its terrain factors, its daily climate table, its glacier mask and the summary of its maps.
def load_model(folder, task = None):
    task = task or Shared.Quiet_Task()
    task.report("Reading the model folder", 0)
    # A folder without any file of a model is another kind of folder. A model folder that lacks some of its files is told which.
    needed = [Settings_File, Model_File, Data_File, Factor_File, Climate_File]
    absent = [name for name in needed if not os.path.isfile(os.path.join(folder, name))]
    if len(absent) == len(needed):
        raise Shared.Data_Error(f"{folder} is not a model folder. Choose a folder that step 5 of Model Development wrote.")
    if absent:
        raise Shared.Data_Error(f"The model folder {folder} is not complete. It has no {', '.join(absent)}. Make the folder again in Model Development.")
    try:
        with open(os.path.join(folder, Settings_File), encoding = "utf-8") as file:
            notes = json.load(file)
        # The numbers are read exactly as they were written. The fast reading of pandas can be off in the last digit, which is enough to change a model that is fitted again.
        data = pd.read_csv(os.path.join(folder, Data_File), dtype = {"Block": str, "Line": str}, float_precision = "round_trip")
        name, factors, settings = notes["Model"], notes["Factors"], complete(notes["Settings"])
        # The factors stand after the cell values in the model data, in the order of the model.
        data = data[[column for column in data.columns if column not in factors] + factors]
        terrain = read_factors(os.path.join(folder, Factor_File))
        terrain["Wind_Direction"] = notes["Wind_Direction"]
        task.check()
        task.report("Reading the climate data", 0.3)
        daily = read_climate(os.path.join(folder, Climate_File))
        task.check()
        task.report("Reading the model", 0.7)
        if name in ["XGBoost without constraints", "XGBoost"]:
            import xgboost
            fitted = xgboost.XGBRegressor()
            fitted.load_model(os.path.join(folder, Model_File))
            predicted = fitted.predict(data[factors])
            model = {"Name": name, "Factors": factors, "Fitted": fitted, "Data": data, "Settings": settings, "Ranges": notes["Ranges"], "Predicted": predicted, "Accuracy": pd.DataFrame(accuracy("Calibration", name, predicted, data["SWE"].values, data["Year"].values), columns = Accuracy_Columns)}
        else:
            # The ranges are those of the saved model, so that the same cells are mapped whatever the digits of the model data.
            model = dict(fit(data, name, settings), Ranges = notes["Ranges"])
        # A mask or a summary of an earlier model in the folder is not read.
        absent = [part for part, saved in [(Mask_File, notes["Mask"]), (Summary_File, notes["Years"])] if saved and not os.path.isfile(os.path.join(folder, part))]
        if absent:
            raise Shared.Data_Error(f"The model folder {folder} has no {' and no '.join(absent)}. Make the folder again in Model Development.")
        mask = read_mask(os.path.join(folder, Mask_File), terrain["Grid"]) if notes["Mask"] else None
        summary = pd.read_csv(os.path.join(folder, Summary_File)) if notes["Years"] else None
        return {"Folder": folder, "Model": model, "Terrain": terrain, "Daily": daily, "Mask": mask, "Summary": summary, "Years": notes["Years"], "Map_Day": notes["Map_Day"]}
    # A file that Windows does not open is told with the reason that Windows gives.
    except OSError as error:
        raise Shared.Data_Error(f"The model folder {folder} could not be read ({write_reason(error)}). Another program may have one of its files open. Or its path is longer than 260 characters.")
    # A settings file that lacks one of its entries, or that is no list of entries, as one that was changed by hand, is told as any other file that is damaged.
    # The words of the error are for a programmer. They are not shown, and are printed for the error file of the app.
    except (KeyError, TypeError, ValueError):
        traceback.print_exc()
        raise Shared.Data_Error(f"The model folder {folder} could not be read. One of its files was changed or is damaged. Make the folder again in Model Development.")
