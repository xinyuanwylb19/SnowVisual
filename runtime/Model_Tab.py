# Created on Dec 27, 2026, Author: Xinyuan Wei.
# The Model Development tab of SnowVisual without its window: an SWE model from GPR surveys, terrain and climate in the five steps of the paper, with its validation and its annual SWE maps.
# The steps, their rules and their texts are those of Model_Development.py of the desktop app. The page calls the functions of Model_Tab, and shows what each of them gives back.
import datetime
import os
import shutil
import zipfile
import numpy as np
import pandas as pd
import Data_Files
import Gpr_Tab
import Online_Data
import Pictures
import Shared
import SWE_Model
from pyproj import CRS, Geod, Transformer
from pyproj.exceptions import ProjError

# -----------------------------------------------------------------------------
# Parameters.
# -----------------------------------------------------------------------------
# What the note of the factors of step 4 says before step 3 is done.
Variable_Guide = "The factors show here after step 3."
# Titles and units of the factors of the paper, for the lists, the color bars and the charts. A factor of another name, from a factor file of the user, is shown under its own name.
Factor_Titles = {
    "Elevation": ["Elevation", "m"], "Slope": ["Slope", "°"], "Northness": ["Northness", ""], "Eastness": ["Eastness", ""],
    "Position_500": ["Position 500 m", "m"], "Position_2000": ["Position 2,000 m", "m"], "Wind_Exposure": ["Wind exposure", "°"], "Coast_Distance": ["Distance to the sea", "km"],
    "Winter_Precip": ["Winter precipitation", "m w.e."], "Snow_Precip": ["Snowfall", "m w.e."], "Winter_Temp": ["Winter temperature", "°C"], "Spring_Melt": ["Spring melt", "°C day"]}
# Name of the model of the paper in the list of models. The other five are listed under their own names.
Model_Titles = {"XGBoost": "XGBoost with monotone constraints"}
# The method settings of the dialog: name in the settings of SWE_Model, title, unit, lowest and highest value, step of the arrows, decimals, and the number that the shown value is multiplied with.
Setting_Rows = [
    ["Min_Points", "Fewest GPR points in a cell", "points", 1, 1000, 1, 0, 1],
    ["Min_Picks", "Fewest radar picks in a cell", "picks", 1, 1000, 1, 0, 1],
    ["Block_Size", "Block size of the tests", "km", 0.1, 1000, 1, 1, 1000],
    ["Folds", "Test groups", "groups", 2, 50, 1, 0, 1],
    ["Lapse_Rate", "Temperature change with elevation", "°C per km", -20, 0, 0.5, 1, 1],
    ["Snow_Temp", "Warmest day with snow", "°C", -10, 10, 0.5, 1, 1],
    ["Wind_Reach", "Reach of the wind exposure", "m", 10, 10000, 50, 0, 1]]
# The first step that uses each method setting. A change of the setting clears the results from this step on.
Setting_Steps = {"Min_Points": 1, "Min_Picks": 1, "Block_Size": 1, "Wind_Reach": 2, "Sea_Limits": 2, "Lapse_Rate": 3, "Snow_Temp": 3, "Survey_Day": 3, "Folds": 4}
# What the line below the plots says while no step runs: the step that comes next, and after the last step that all is done.
Next_Steps = ["Start with step 1: upload GPR data.", "Next is step 2: terrain.", "Next is step 3: climate.", "Next is step 4: model.", "Next is step 5: maps.", "All five steps are done. Download the model folder to keep it."]
# What the line says while the first tables wait for the coordinate system of their east and north.
Epsg_Step = "Step 1 needs an EPSG number. Type it in card 1 and press Enter."
# What the line of the Maps card says about the glacier mask, and that of the Terrain card about the study area.
Mask_Titles = {"None": "No mask", "Download": "Mask: downloaded glacier mask", "File": "Mask: {}"}
Area_Titles = {"None": "No study area", "File": "Study area: {}"}
# First year of a survey or a map. ERA5 starts in 1940, and a season starts in the autumn before its year.
First_Year = 1941
# The surveys of a model are of one area. A table whose points lie farther than this (km) from those of the first table is refused.
Far_Survey = 500
# A download is asked about first when it brings more megabytes than this, or when it takes more minutes than this at the limit of Open-Meteo.
Ask_Megabytes = 20
Ask_Minutes = 1
# Shares of the progress of a step that its first part takes: the download before the terrain factors, the terrain factors with the wind before the climate factors of the cells,
# the climate data before these two, the tests before the fit, the glacier mask before the maps, and the mask with the maps before they are saved.
Download_Share = 0.1
Terrain_Share = 0.8
Climate_Share = 0.85
Test_Share = 0.95
Mask_Share = 0.1
Map_Share = 0.75
# The percentiles of a factor at the two ends of its colors, so that a few extreme cells do not take the colors from all others.
Color_Percentiles = [2, 98]
# The folder of the models that the page has made. Each run of step 5 writes a new one, and the name of the folder in the zip file.
Model_Root = "/work/made"
Zip_Name = "SWE_Model"

# -----------------------------------------------------------------------------
# Texts.
# -----------------------------------------------------------------------------
# Title of a factor, with its unit when it has one and the unit is wanted.
def factor_title(name, unit = True):
    title, measure = Factor_Titles.get(name, [name.replace("_", " "), ""])
    return f"{title} ({measure})" if unit and measure else title
# A number of things with their name, which is in the plural for all numbers but one.
def count(number, name):
    return f"{number:,} {name}" + ("" if number == 1 else "s")
# The digits of an EPSG number as it was typed, so that EPSG:32608 and 32608 are told as the same number.
def epsg_digits(text):
    return "".join(letter for letter in str(text) if letter.isdigit())
# A day of the year, which the settings keep as month and day, in words: 07-15 is 15 July.
def day_text(day):
    return f"{int(day[3:])} {datetime.date(2001, int(day[:2]), 1):%B}"
# A water volume in gigatonnes as text. A volume below 1 Gt is given in megatonnes, and one below 1 Mt in kilotonnes, since a small mapped area would read 0.00 Gt.
def volume_text(volume):
    return f"{volume:.2f} Gt" if volume >= 1 else f"{volume * 1e3:,.1f} Mt" if volume >= 1e-3 else f"{volume * 1e6:,.1f} kt"

# -----------------------------------------------------------------------------
# The work of the five steps.
# -----------------------------------------------------------------------------
# A part of a long step. It shows its own progress, from 0 to 1, as a part of the progress of the step: from the share done at its start to the share at its end.
class Part:
    def __init__(self, task, start, end):
        self.task, self.start, self.end = task, start, end
    def report(self, text, share = -1):
        self.task.report(text, self.start + (self.end - self.start) * share if share >= 0 else -1)
    def check(self):
        self.task.check()
# Run a download. Without the internet it ends with a message, which also names the way of the step that needs no internet.
def download(work, what, other):
    try:
        return work()
    except Shared.Data_Error:
        if Online_Data.internet():
            raise
        raise Shared.Data_Error(f"There is no internet connection. {what} cannot be downloaded. Check the connection and try again. Or {other}.")
# Take a GPR table into the list of surveys, with its survey date: the year in its file name and the survey day of the settings.
# A table that cannot be a survey of the model is refused with a sentence. A table without a year in its name gets a year, and a remark on it is given back.
def take_survey(table, tables, settings):
    name, taken, remark = table["Name"], {other["Year"]: other["Name"] for other in tables}, None
    if "SWE" not in table["Table"]:
        raise Shared.Data_Error(f"{name} has no SWE column. The model needs SWE in m w.e. Name the column {Data_Files.Gpr_Names['SWE'][-1]}.")
    day = settings["Survey_Day"] or SWE_Model.Season_Days["South" if table["Table"]["Latitude"].median() < 0 else "North"][3]
    year = table["Year"]
    if year is None:
        # The year is the last one whose survey day has passed, and that no other table has.
        today = datetime.date.today()
        year = today.year - (f"{today:%m-%d}" <= day)
        while year in taken:
            year -= 1
        remark = f"{name} has no year in its name. Its survey date is set to {year}-{day}. Change it in the list if needed."
    if year in taken:
        raise Shared.Data_Error(f"{name} is not added. {taken[year]} is already the survey of {year}. Use one table for each survey year.")
    if tables:
        first = tables[0]["Table"]
        distance = Geod(ellps = "WGS84").inv(first["Longitude"].median(), first["Latitude"].median(), table["Table"]["Longitude"].median(), table["Table"]["Latitude"].median())[2] / 1000
        if distance > Far_Survey:
            raise Shared.Data_Error(f"{name} is not added. Its points are {distance:,.0f} km from {tables[0]['Name']}. All surveys must be in one area. Check the EPSG number of both tables. A table with a wrong number must be removed and uploaded again.")
    # Number is the coordinate system that the east and north of the table were read with, or None for a table with longitude and latitude.
    tables.append(dict(table, Year = year, Day = day, Number = table.get("Number")))
    tables.sort(key = lambda table: table["Year"])
    return remark
# Whether an EPSG number cannot be the coordinate system of the east and north of a table: it names no coordinate system, or the middle of the points is no place in it in metres with true distances.
def wrong_number(file, number, roles):
    try:
        crs = CRS.from_user_input(number)
        table = Data_Files.read_table(file)
        east, north = [float(table[roles[key]].dropna().median()) for key in ["East", "North"]]
        lon, lat = Transformer.from_crs(crs, "EPSG:4326", always_xy = True).transform(east, north)
        return bool(np.isfinite(east + north)) and not (np.isfinite(lon + lat) and SWE_Model.keeps_distances(crs, lon, lat))
    except ProjError:
        return True
    except (OSError, ValueError, TypeError, KeyError):
        return False
# Step 1: read new GPR tables, and average the points of all tables into the cells of the grid around them, or of the grid of the study area. A table that cannot be used is left out, with a sentence that says why.
# A table with east and north only is read with the EPSG number of the card. Without a number it waits for one, and so does a table that the number does not fit.
def read_surveys(task, files, ready, tables, crs, settings, area):
    before, waiting, problems = len(tables), [], []
    for k, file in enumerate(files):
        task.check()
        task.report(f"Reading {os.path.basename(file)}", k / (len(files) + 1))
        try:
            if any(table["Name"] == os.path.basename(file) for table in tables):
                problems.append(f"{os.path.basename(file)} is already in the list.")
            else:
                table = Data_Files.read_gpr(file, crs or None)
                ready.append(dict(table, Number = None if table["Degrees"] else crs))
        except Data_Files.Crs_Needed:
            waiting.append(file)
        except Shared.Data_Error as error:
            text = str(error)
            try:
                roles = Data_Files.gpr_columns(file)["Roles"]
                metres, degrees = None not in [roles["East"], roles["North"]], None not in [roles["Longitude"], roles["Latitude"]]
                # A GPR table whose columns of the position have names that the app does not know is read in GPR View, where its columns are chosen.
                if not metres and not degrees:
                    text += " For other column names, upload it in GPR View first. Then use Add GPR View Data."
                # A table with east and north only goes on waiting when the EPSG number does not fit it, so that it is read again with a better one.
                waiting += [file] if crs and metres and not degrees and wrong_number(file, crs, roles) else []
            except Shared.Data_Error:
                pass
            problems += [text] if text not in problems else []
    for table in ready:
        try:
            remark = take_survey(table, tables, settings)
            problems += [remark] if remark else []
        except Shared.Data_Error as error:
            problems.append(str(error))
    result = {"Tables": tables, "Waiting": waiting, "Problems": problems, "Settings": settings, "Area": area, "Grid": None, "Cells": None, "Remarks": [], "Same": bool(files or ready) and len(tables) == before}
    if tables and not result["Same"]:
        task.check()
        task.report("Averaging the GPR points into cells", len(files) / (len(files) + 1))
        result["Grid"] = SWE_Model.make_grid(tables, settings["Cell_Size"], settings["Grid_Margin"], area)
        result["Cells"], result["Remarks"] = SWE_Model.grid_cells(tables, result["Grid"], settings)
    return result
# Step 2: the terrain factors on the grid, from downloaded elevation data, from an elevation file, or from a ready factor file.
# A factor file brings its own grid, on which the cells are made again. So are they on a fresh grid, which follows a factor file. The wind exposure needs the storm wind direction of the climate data, so it follows in step 3.
def make_terrain(task, kind, file, grid, fresh, tables, settings, area):
    result = {"Kind": kind, "Grid": grid, "Cells": None, "Remarks": []}
    if fresh:
        task.report("Averaging the GPR points into cells", 0)
        result["Cells"], result["Remarks"] = SWE_Model.grid_cells(tables, grid, settings)
    if kind == "Factors":
        task.report(f"Reading {os.path.basename(file)}", 0)
        terrain = SWE_Model.read_factors(file)
        if area is not None:
            terrain = SWE_Model.area_terrain(terrain, area)
        task.check()
        task.report("Averaging the GPR points into cells", 0.3)
        result["Grid"] = terrain["Grid"]
        result["Cells"], result["Remarks"] = SWE_Model.grid_cells(tables, terrain["Grid"], settings)
    else:
        if kind == "Download":
            file = download(lambda: Online_Data.download_dem(*SWE_Model.grid_extent(grid, SWE_Model.Coast_Reach), Part(task, 0, Download_Share)), "The elevation data", "upload elevation data")
        terrain = SWE_Model.terrain_factors(file, grid, None, Part(task, Download_Share if kind == "Download" else 0, 1), settings)
    return dict(result, Terrain = terrain, File = file)
# The end of step 3, for downloaded and for uploaded climate data: the terrain factors again with the storm wind direction, when they come from elevation data, and the factors of the model cells.
def join_factors(task, daily, files, cells, terrain, source, settings):
    task.check()
    direction = SWE_Model.storm_direction(daily, settings)
    if source["Kind"] != "Factors":
        terrain = SWE_Model.terrain_factors(source["File"], terrain["Grid"], direction, Part(task, 0, Terrain_Share), settings)
    task.check()
    task.report("Computing the climate factors of the cells", Terrain_Share)
    data, remarks = SWE_Model.cell_factors(cells, terrain, daily, settings)
    seasons = SWE_Model.climate_seasons(daily, terrain["Grid"], SWE_Model.chosen_day(settings, terrain["Grid"]))
    return {"Daily": daily, "Files": files, "Terrain": terrain, "Data": data, "Remarks": remarks, "Direction": direction, "Seasons": seasons}
# Step 3 with downloaded data: the ERA5 climate of the survey years up to their survey days, with the wind that gives the storm direction, and of the years to map up to the day of the maps.
def download_climate(task, days, years, day, cells, terrain, source, settings):
    box, share = SWE_Model.grid_extent(terrain["Grid"]), Climate_Share * len(days) / (len(days) + len(years))
    surveys = download(lambda: Online_Data.download_climate(*box, list(days), days, Part(task, 0, share), wind = True), "The climate data", "upload climate data")
    maps = download(lambda: Online_Data.download_climate(*box, years, day, Part(task, share, Climate_Share), wind = False), "The climate data", "upload climate data")
    return join_factors(Part(task, Climate_Share, 1), SWE_Model.join_climate([surveys, maps]), [], cells, terrain, source, settings)
# Step 3 with uploaded data: the daily climate tables of the user, joined into one.
def read_climate(task, files, cells, terrain, source, settings):
    tables = []
    for k, file in enumerate(files):
        task.check()
        task.report(f"Reading {os.path.basename(file)}", Climate_Share * k / len(files))
        tables.append(SWE_Model.read_climate(file))
    return join_factors(Part(task, Climate_Share, 1), SWE_Model.join_climate(tables), files, cells, terrain, source, settings)
# Step 4: the tests of the chosen model, or of all six, and the fit of the chosen model with all cells, with the chosen factors.
# The model data of step 3 have every factor. With fewer factors they are made again for these alone, so that a cell is left out only when it has no value for a factor that the model uses.
def fit_model(task, data, chosen, cells, terrain, daily, name, models, settings):
    if chosen != SWE_Model.factor_names(data):
        task.report("Making the model data of the chosen factors", 0)
        data = SWE_Model.cell_factors(cells, terrain, daily, settings, chosen)[0]
    results = SWE_Model.validate(data, models, settings, Part(task, 0, Test_Share))
    return {"Results": results, "Model": SWE_Model.fit(data, name, settings, Part(task, Test_Share, 1))}
# The glacier mask of step 5 from the internet, for the grid.
def download_mask(task, grid):
    return download(lambda: Online_Data.download_glacier_mask(*SWE_Model.grid_extent(grid), task), "The glacier mask", "upload mask data, or use no mask")
# Step 5: the glacier mask, the SWE maps of the years, and the model folder with all of it.
def make_maps(task, model, terrain, daily, results, years, kind, file, folder):
    grid, mask = terrain["Grid"], None
    if kind == "Download":
        file = download_mask(Part(task, 0, Mask_Share), grid)
    if kind != "None":
        task.check()
        task.report("Reading the glacier mask", Mask_Share)
        mask = SWE_Model.read_mask(file, grid)
    maps = SWE_Model.map_swe(model, terrain, daily, years, mask, None, Part(task, Mask_Share, Map_Share))
    SWE_Model.save_model(folder, model, terrain, daily, results, mask, maps, Part(task, Map_Share, 1))
    return {"Maps": maps, "Folder": folder, "Mask": mask}

# -----------------------------------------------------------------------------
# The tab.
# -----------------------------------------------------------------------------
class Model_Tab:
    def __init__(self):
        self.crs, self.made = "", 0
        self.settings = SWE_Model.paper_settings()
        self.clear_all()
        self.years, self.map_years = [datetime.date.today().year] * 2, [datetime.date.today().year] * 2
    # Everything that the steps have given so far. A step is done when its result is there.
    def clear_all(self):
        self.tables, self.waiting, self.grid, self.cells, self.survey_remarks, self.area = [], [], None, None, [], None
        self.terrain, self.source, self.daily, self.seasons, self.data, self.layers = None, None, None, [], None, {}
        self.results, self.model, self.maps, self.folder = None, None, None, None
        self.dropped, self.climate_files, self.mask_kind, self.mask_file = set(), [], "None", None
        self.last, self.map_note = "", ""
        self.notes = {step: ["Muted", "", []] for step in range(1, 6)}
        self.problems, self.changed, self.show = [], {"Cells", "Factors", "Tests", "Maps"}, None

    # -------------------------------------------------------------------------
    # What the page shows.
    # -------------------------------------------------------------------------
    # The method settings for a step, with the survey day of each table.
    def method(self):
        return dict(self.settings, Survey_Days = {table["Year"]: table["Day"] for table in self.tables})
    def done(self):
        return [result is not None for result in [self.cells, self.terrain, self.data, self.model, self.maps]]
    # The note of a step: green when the step is done, red when it needs something, and gray otherwise. The remarks of the method stand below it.
    def write_note(self, step, kind, text, remarks = ()):
        self.notes[step] = [kind, text, list(remarks)]
    # Everything that the page needs after a step: the state of the cards, and the numbers of the plots that have changed. The lists of changes and of messages start anew.
    def view(self):
        done, factors = self.done(), SWE_Model.factor_names(self.data) if self.data is not None else []
        chosen = [name for name in factors if name not in self.dropped]
        variable_note = f"{len(chosen)} of {len(factors)} factors chosen. A model needs at least {SWE_Model.Least_Factors}." if factors else Variable_Guide
        if chosen and not any(name in SWE_Model.Climate_Factors for name in chosen):
            variable_note += " With no climate factor, the model can be tested but makes no SWE maps."
        parts = [count(len(self.tables), "GPR survey")] + ([f"{len(self.cells):,} cells"] if self.cells is not None else []) + ([self.model["Name"]] if self.model else []) + ([count(len(self.maps["Years"]), "SWE map")] if self.maps else [])
        state = {
            "Done": done, "Notes": [self.notes[step] for step in range(1, 6)],
            "Last": self.last, "Next": Epsg_Step if self.waiting and not done[0] else Next_Steps[(done + [False]).index(False)],
            "Note": ", ".join(parts) if self.tables else "",
            "Surveys": [{"Name": table["Name"], "Date": f"{table['Year']}-{table['Day']}", "Tip": f"{len(table['Table']):,} GPR points on {count(len(table['Lines']), 'line')}" + ("" if table["Degrees"] else f". East and north in {table['Crs'].to_string()}.")} for table in self.tables],
            "Waiting": bool(self.waiting), "Asks_Crs": bool(self.waiting or any(table["Number"] is not None for table in self.tables)), "Crs": self.crs,
            "Cell_Size": self.settings["Cell_Size"], "Margin": self.settings["Grid_Margin"] / 1000, "Area": Area_Titles["None"] if self.area is None else Area_Titles["File"].format(self.area["Name"]), "Has_Area": self.area is not None,
            "Years": self.years, "Map_Years": self.map_years, "First_Year": First_Year, "Last_Year": datetime.date.today().year,
            "Factors": [{"Name": name, "Title": factor_title(name, False), "Tip": factor_title(name), "On": name not in self.dropped} for name in factors], "Factor_Note": variable_note, "Factors_Right": len(chosen) >= SWE_Model.Least_Factors,
            "Mask": Mask_Titles[self.mask_kind].format(os.path.basename(self.mask_file or "")), "Has_Mask": self.mask_kind != "None", "Folder": self.folder,
            "Models": [[name, Model_Titles.get(name, name)] for name in SWE_Model.Models[::-1]], "Settings": self.setting_values(),
            "Problems": self.problems[:5] + ([f"And {len(self.problems) - 5} more."] if len(self.problems) > 5 else []), "Show": self.show}
        result = {"State": state}
        for part, give in [("Cells", self.give_cells), ("Factors", self.give_factors), ("Tests", self.give_tests), ("Maps", self.give_maps)]:
            if part in self.changed:
                result[part] = give()
        self.problems, self.changed, self.show = [], set(), None
        return result
    # The cells of the surveys, with the border of the study area, or of the grid without one, and the summary of each year.
    def give_cells(self):
        if self.cells is None:
            return None
        grid, cells = self.grid, self.cells
        if self.area is not None:
            lon, lat = self.area["Outline"]
        else:
            lon, lat = SWE_Model.cell_lonlat(grid, np.array([0, 0, grid["Rows"], grid["Rows"], 0]) - 0.5, np.array([0, grid["Cols"], grid["Cols"], 0, 0]) - 0.5)
        rows = [[str(year), f"{len(part):,}", f"{part['SWE'].mean():.2f}", f"{part['SWE'].min():.2f}", f"{part['SWE'].max():.2f}"] for year, part in list(cells.groupby("Year")) + [("All", cells)]]
        return {"Grid": Pictures.place_grid(grid["Rows"], grid["Cols"], grid["Transform"], grid["Crs"]), "Outline": [np.asarray(lon, dtype = float), np.asarray(lat, dtype = float)],
                "Lines": [str(line) for line in cells["Line"]], **{name: cells[name].to_numpy(dtype = "int32") for name in ["Year", "Row", "Col", "Points"]}, **{name: cells[name].to_numpy(dtype = "float64") for name in ["SWE", "SWE_P10", "SWE_P90", "Longitude", "Latitude"]},
                "Summary": rows[:-1] if len(rows) == 2 else rows}
    # The terrain factors with their titles and color ranges, and the names of the climate factors, whose maps are made for one year at a time.
    def give_factors(self):
        if self.terrain is None:
            return None
        climate = [[name, factor_title(name, False), factor_title(name), Factor_Titles[name][1]] for name in SWE_Model.Climate_Factors] if self.data is not None and self.seasons else []
        return {"Layers": [self.give_layer(name, layer) for name, layer in self.terrain["Factors"].items()], "Climate": climate, "Seasons": [int(year) for year in self.seasons]}
    def give_layer(self, name, layer):
        low, high = np.nanpercentile(layer, Color_Percentiles) if np.isfinite(layer).any() else [0, 1]
        return {"Name": name, "Title": factor_title(name, False), "Label": factor_title(name), "Unit": Factor_Titles.get(name, ["", ""])[1], "Values": np.asarray(layer, dtype = "float32").ravel(), "Range": [float(low), float(high if high > low else low + 1)]}
    # The climate factors of one year on the whole grid.
    def climate_layers(self, task, year):
        task.report(f"Computing the climate factors of {year}")
        layers = SWE_Model.climate_factors(self.daily, self.grid, self.terrain["Factors"]["Elevation"], year, settings = self.method())
        return {"Year": year, "Layers": [self.give_layer(name, layers[name]) for name in SWE_Model.Climate_Factors]}
    # The tests of the model: observed and predicted SWE, the accuracy, the importance of the factors, and the comparison of the models when more than one was tested.
    def give_tests(self):
        if self.model is None:
            return None
        data, results, name = self.model["Data"], self.results, self.model["Name"]
        predicted = {f"{model}, {test}": results["Predictions"][f"{model}, {test}"].to_numpy(dtype = "float32") for model in results["Models"] for test in results["Tests"]}
        predicted[f"{name}, Calibration"] = np.asarray(self.model["Predicted"], dtype = "float32")
        accuracy = [{"Test": row["Test"], "Model": row["Model"], "Year": str(row["Year"]), "RMSE": float(row["RMSE"]), "R2": float(row["R2"]), "Cells": [str(row["Year"]), f"{row['Cells']:,}", f"{row['RMSE']:.3f}", f"{row['MAE']:.3f}", f"{row['Bias']:+z.3f}", f"{row['R2']:.2f}"]} for row in pd.concat([results["Accuracy"], self.model["Accuracy"]], ignore_index = True).to_dict("records")]
        importance = results["Importance"]
        comparison = results["Comparison"]
        return {"Name": name, "Tests": results["Tests"] + ["Calibration"], "Models": [[model, Model_Titles.get(model, model)] for model in results["Models"]],
                "Observed": data["SWE"].to_numpy(dtype = "float32"), "Year": data["Year"].to_numpy(dtype = "int32"), "Predicted": predicted, "Accuracy": accuracy,
                "Importance": None if importance is None else {model: [[factor_title(factor, False), float(value)] for factor, value in importance.sort_values(model)[["Factor", model]].itertuples(index = False)] for model in results["Models"]},
                "Comparison": [[model] + [f"{comparison.loc[model, f'RMSE, {test}']:.3f} ({comparison.loc[model, f'R2, {test}']:.2f})" for test in results["Tests"]] for model in comparison.index] if len(results["Models"]) > 1 else None}
    # The new SWE maps, with their summary.
    def give_maps(self):
        if self.maps is None:
            return None
        summary = self.maps["Summary"]
        return {"Years": [int(year) for year in self.maps["Years"]], "Values": self.maps["Maps"].astype("float32").ravel(), "Highest": float(np.nanmax(self.maps["Maps"])), "Note": self.map_note,
                "Summary": [[str(row["Year"]), f"{row['Mean SWE (m w.e.)']:.2f}", volume_text(row["Water volume (Gt)"]), f"{row['Share in climate range']:.0%}"] for row in summary.to_dict("records")]}
    # A change of a step clears the results of the steps after it, since they were made with what the step gave before. Their notes and the line below the plots say so, with the reason as a sentence.
    # After data were removed, the notes of the cleared steps are empty, as at the start, and the line alone says what was cleared.
    def clear_from(self, step, reason, again = True):
        cleared = [number for number, result in [(2, self.terrain), (3, self.data), (4, self.model), (5, self.maps)] if number >= step and result is not None]
        if step <= 2:
            self.terrain, self.source = None, None
        if step <= 3:
            self.daily, self.seasons, self.data, self.layers, self.climate_files = None, [], None, {}, []
        # The wind exposure of elevation data was made with the storm wind of the climate data, so it goes with them. The terrain is then as step 2 gave it.
        if step == 3 and self.terrain is not None and self.source["Kind"] != "Factors" and "Wind_Exposure" in self.terrain["Factors"]:
            self.terrain = dict(self.terrain, Factors = {name: layer for name, layer in self.terrain["Factors"].items() if name != "Wind_Exposure"}, Wind_Direction = None)
            self.note_terrain()
        if step <= 4:
            self.results, self.model = None, None
        self.maps, self.folder = None, None
        if step <= 4 and not again:
            self.reset_maps()
        for number in range(max(step, 2), 6):
            self.write_note(number, "Muted", f"Do this step again. {reason}" if again and number in cleared else "")
        if cleared:
            self.last = f"{reason} {'Steps' if len(cleared) > 1 else 'Step'} {SWE_Model.year_text(cleared)} {'are' if len(cleared) > 1 else 'is'} cleared."
        self.changed |= {"Factors"} if step <= 3 else set()
        self.changed |= {"Tests"} if step <= 4 else set()
        self.changed |= {"Maps"}
    # The choices of step 5 as at the start: the year of now, and no mask.
    def reset_maps(self):
        self.map_years, self.mask_kind, self.mask_file = [datetime.date.today().year] * 2, "None", None

    # -------------------------------------------------------------------------
    # Step 1: GPR surveys.
    # -------------------------------------------------------------------------
    # Read new tables, or take ready ones, and make the cells of all tables again. Without new tables, the cells are made again for other tables, other settings or another grid.
    # The reason is a sentence for the notes of the later steps, which are cleared. With again as False their notes stay empty, as after data were removed.
    def add_surveys(self, task, files, ready = (), tables = None, settings = None, reason = "Step 1 changed.", again = True, area = "Same"):
        self.last = ""
        # The EPSG number of east and north is asked for once: while this tab has none, it takes the number of the table that is open in GPR View.
        shown = Gpr_Tab.Shown["Data"]
        if not self.crs and shown is not None and not shown["Degrees"]:
            self.crs = str(shown["Crs"].to_epsg() or "")
        tables, settings = list(self.tables if tables is None else tables), dict(settings or self.settings)
        area = self.area if isinstance(area, str) else area
        # The tables that wait for the EPSG number are read together with new tables once a number is there. Through a step without new tables they go on waiting.
        new = [os.path.basename(file) for file in files] + [table["Name"] for table in ready]
        waited = [file for file in self.waiting if os.path.basename(file) not in new]
        if self.crs and new:
            files, waited = list(files) + waited, []
        result = read_surveys(task, files, list(ready), tables, self.crs, settings, area)
        task.check()
        self.waiting = waited + result["Waiting"]
        if not result["Same"]:
            years = [table["Year"] for table in self.tables]
            self.tables, self.grid, self.cells, self.settings, self.area = result["Tables"], result["Grid"], result["Cells"], result["Settings"], result["Area"]
            self.clear_from(2, reason, again)
            # The years to map are those from the first to the last survey, until the user chooses others.
            if self.tables and [table["Year"] for table in self.tables] != years:
                self.years = [self.tables[0]["Year"], self.tables[-1]["Year"]]
            self.changed |= {"Cells"}
            self.show = "Cells"
        self.note_surveys(result["Remarks"] if not result["Same"] else None)
        self.problems += result["Problems"]
    # The note of step 1: the cells of each survey year, or the tables that wait for their coordinate system.
    def note_surveys(self, remarks = None):
        remarks = self.survey_remarks = self.survey_remarks if remarks is None else list(remarks)
        cells = ""
        if self.cells is not None:
            points, years = sum(len(table["Table"]) for table in self.tables), self.cells.groupby("Year").size()
            cells = f"{count(len(self.cells), 'cell')} of {self.grid['Cell']:g} m from {points:,} GPR points: {', '.join(f'{number:,} in {year}' for year, number in years.items())}."
        if self.waiting:
            names = ", ".join(os.path.basename(file) for file in self.waiting)
            self.write_note(1, "Bad", f"{names} {'need' if len(self.waiting) > 1 else 'needs'} the EPSG number of east and north. Type it above and press Enter.", ([cells] if cells else []) + remarks)
        else:
            self.write_note(1, "Good" if cells else "Muted", cells, remarks)
    def upload_surveys(self, task, files, crs = ""):
        self.crs = str(crs).strip()
        self.add_surveys(task, files)
    # Add the table that is open in GPR View, as it is read there, with the coordinate system of its east and north.
    def add_view_survey(self, task, crs = ""):
        table, self.crs = Gpr_Tab.Shown["Data"], str(crs).strip()
        if table is None:
            return
        if any(other["Name"] == table["Name"] for other in self.tables):
            raise Shared.Data_Error(f"{table['Name']} is already in the list.")
        self.add_surveys(task, [], ready = [dict(table, Number = None if table["Degrees"] else table["Crs"].to_string())])
    # Another survey date. Another year changes the cells, and another day the climate factors of the cells, so the later steps are cleared.
    def change_date(self, task, row, date):
        table = self.tables[row]
        year, day = int(date[:4]), date[5:10]
        other = next((other for other in self.tables if other is not table and other["Year"] == year), None)
        if other is not None:
            raise Shared.Data_Error(f"{other['Name']} is already the survey of {year}. Use one table for each survey year.")
        if year != table["Year"]:
            self.add_surveys(task, [], tables = sorted([dict(other, Year = year, Day = day) if other is table else other for other in self.tables], key = lambda other: other["Year"]), reason = f"The survey year of {table['Name']} changed.")
        elif day != table["Day"]:
            table["Day"], self.last = day, ""
            self.clear_from(2, f"The survey date of {table['Name']} changed.")
    # Take the chosen table out of the list. The cells of the other tables are made again. With the last table the tab is empty again, as at the start.
    def remove_survey(self, task, row):
        tables = [table for number, table in enumerate(self.tables) if number != row]
        if self.tables and tables and self.area is not None and self.cells is not None and not self.cells["Year"].isin([table["Year"] for table in tables]).any():
            raise Shared.Data_Error(f"{self.tables[row]['Name']} is not removed. The other surveys have no cell in the study area {self.area['Name']}. Remove the study area first, or upload one that covers them.")
        if self.tables and tables:
            self.add_surveys(task, [], tables = tables, reason = f"{self.tables[row]['Name']} was removed.")
        else:
            waiting = self.waiting if self.tables else []
            if self.area is not None:
                self.settings = dict(self.settings, Cell_Size = SWE_Model.Cell_Size)
            self.clear_all()
            self.waiting, self.show = waiting, "Cells"
            self.years, self.map_years = [datetime.date.today().year] * 2, [datetime.date.today().year] * 2
            self.note_surveys([])
    # The tables that waited for the EPSG number are read with it. The tables of the list keep the number that they were read with, since surveys can be in different coordinate systems.
    def change_crs(self, task, crs):
        self.crs = str(crs).strip()
        if self.waiting and self.crs:
            self.add_surveys(task, list(self.waiting))
        elif self.crs and any(table["Number"] is not None and epsg_digits(table["Number"]) != epsg_digits(self.crs) for table in self.tables):
            self.last = f"Tables in the list keep their EPSG number. To use {self.crs}, remove a table and upload it again."
    # Another cell size (m) or margin (km): the cells are made again on the new grid.
    def change_grid(self, task, cell, margin):
        margin = margin * 1000
        if (cell, margin) != (self.settings["Cell_Size"], self.settings["Grid_Margin"]):
            settings = dict(self.settings, Cell_Size = type(SWE_Model.Cell_Size)(cell), Grid_Margin = type(SWE_Model.Grid_Margin)(margin))
            if self.tables:
                self.add_surveys(task, [], settings = settings, reason = "The grid changed.")
            else:
                self.settings = settings

    # -------------------------------------------------------------------------
    # Step 2: terrain.
    # -------------------------------------------------------------------------
    # The study area, from the shapefile and its .prj file. The cells are made again on the grid that covers it.
    def upload_area(self, task, file):
        self.add_surveys(task, [], area = SWE_Model.read_area(file), reason = "The study area changed.")
    # Without the study area, the cells are made again on the grid of the margin around the surveys. The study area may have allowed a cell size that this grid cannot have, and is then kept.
    def remove_area(self, task):
        try:
            SWE_Model.make_grid(self.tables, self.settings["Cell_Size"], self.settings["Grid_Margin"])
        except Shared.Data_Error as error:
            raise Shared.Data_Error(f"The study area is kept. Without it: {error} The margin can be changed only once the study area is removed, so change the cell size first.")
        self.add_surveys(task, [], area = None, reason = "The study area was removed.", again = False)
    # The grid of the elevation ways is that of the cell size and the margin, or of the cell size and the study area. While the cells are on the grid of a factor file, it is made anew.
    def survey_grid(self):
        grid = SWE_Model.make_grid(self.tables, self.settings["Cell_Size"], self.settings["Grid_Margin"], self.area, edges_only = True)
        if grid["Crs"] == self.grid["Crs"] and all(grid[key] == self.grid[key] for key in ["Left", "Top", "Cell", "Rows", "Cols"]):
            return self.grid
        return SWE_Model.make_grid(self.tables, self.settings["Cell_Size"], self.settings["Grid_Margin"], self.area)
    # What the download of the elevation data brings: the question to the user when it is large, and the files that the page downloads before the step.
    def ask_elevation(self, task):
        box = SWE_Model.grid_extent(self.survey_grid(), SWE_Model.Coast_Reach)
        size = Online_Data.dem_size(*box, task)
        plan = Online_Data.dem_plan(*box)
        missing = [] if os.path.isfile(plan["File"]) else [tile[0] for tile in plan["Tiles"] if tile[0] not in Online_Data.Sea_Tiles and not os.path.isfile(os.path.join(Online_Data.Dem_Folder, tile[0] + ".tif"))]
        text = f"The elevation data are {count(size['Tiles'], 'tile')} with {size['Megabytes']:,.0f} MB. They are kept until you close the page.\n\nDownload them now?"
        return {"Question": text if size["Megabytes"] > Ask_Megabytes else None, "Files": [{"Address": Online_Data.Dem_Address.format(name), "File": os.path.join(Online_Data.Dem_Folder, name + ".tif")} for name in missing], "Label": "Downloading elevation tiles"}
    # Make the terrain factors in one of the three ways: Download, Elevation or Factors.
    def make_terrain(self, task, kind, file = None):
        self.last = ""
        grid = self.grid if kind == "Factors" else self.survey_grid()
        result = make_terrain(task, kind, file, grid, grid is not self.grid, list(self.tables), self.method(), self.area)
        task.check()
        self.clear_from(3, "Step 2 changed.")
        self.terrain, self.source = result["Terrain"], {"Kind": result["Kind"], "File": result["File"]}
        if result["Cells"] is not None:
            self.grid, self.cells = result["Grid"], result["Cells"]
            self.changed |= {"Cells"}
            self.note_surveys(result["Remarks"])
        self.note_terrain()
        self.changed |= {"Factors"}
        self.show = "Factors"
    # The note of step 2: where the terrain factors come from, and how many there are on which grid. Until the climate data are there, factors from elevation data wait for their wind exposure.
    def note_terrain(self):
        grid, kind = self.terrain["Grid"], self.source["Kind"]
        source = "Copernicus GLO-30 elevation" if kind == "Download" else os.path.basename(self.source["File"])
        inside = f", {int(grid['Area'].sum()):,} of them in the study area" if grid.get("Area") is not None else ""
        text = f"{source}: {count(len(self.terrain['Factors']), 'terrain factor')} on {grid['Rows']:,} by {grid['Cols']:,} cells of {grid['Cell']:g} m{inside}."
        if kind != "Factors" and self.data is None:
            text += " The wind exposure comes with step 3."
        self.write_note(2, "Good", text, [remark for remark in self.terrain["Remarks"] if remark != SWE_Model.No_Wind])
    # Take the elevation or factor data out. Cells on the grid of a factor file are made again on the grid of the cell size and the margin, so that nothing of the file is left.
    def remove_terrain(self, task):
        if self.source["Kind"] == "Factors":
            self.add_surveys(task, [], reason = "The terrain data were removed.", again = False)
        else:
            self.last = ""
            self.clear_from(2, "The terrain data were removed.", False)

    # -------------------------------------------------------------------------
    # Step 3: climate.
    # -------------------------------------------------------------------------
    # The years to map as the user has chosen them, and how long the download takes, since Open-Meteo gives a limited amount per minute.
    def ask_climate(self, task, first, last):
        self.years = [int(first), int(last)]
        years, days = list(range(self.years[0], self.years[1] + 1)), {table["Year"]: table["Day"] for table in self.tables}
        if not years:
            raise Shared.Data_Error(f"The years to map go from {first} to {last}. The first year must not be after the last.")
        box, day = SWE_Model.grid_extent(self.grid), SWE_Model.chosen_day(self.settings, self.grid)
        # A survey year among the years to map is counted once: its data, which are downloaded with the wind, serve its map as well.
        costs = [Online_Data.climate_cost(*box, list(days), days), Online_Data.climate_cost(*box, [year for year in years if year not in days], day, wind = False)]
        missing, weight, minutes = [sum(cost[key] for cost in costs) for key in ["Missing", "Weight", "Minutes"]]
        text = f"The ERA5 climate data are {count(len(set(years) | set(days)), 'season')} at {count(costs[0]['Nodes'], 'node')}. {count(missing, 'file')} must still be downloaded. This takes about {count(max(round(minutes), 1), 'minute')}. The files are kept until you close the page."
        if weight > Online_Data.Hour_Weight:
            text += " This is more than Open-Meteo gives in one hour. The download will stop on the way. Start it again after the full hour, and it goes on."
        return {"Question": text + "\n\nDownload them now?" if minutes > Ask_Minutes else None}
    def download_climate(self, task):
        self.last = ""
        days, years = {table["Year"]: table["Day"] for table in self.tables}, list(range(self.years[0], self.years[1] + 1))
        self.show_climate(task, download_climate(task, days, years, SWE_Model.chosen_day(self.settings, self.grid), self.cells, self.terrain, self.source, self.method()))
    # The daily climate tables of the user are read with those that were uploaded before.
    def upload_climate(self, task, files, first, last):
        self.last, self.years = "", [int(first), int(last)]
        names = [os.path.basename(file) for file in files]
        self.show_climate(task, read_climate(task, [file for file in self.climate_files if os.path.basename(file) not in names] + list(files), self.cells, self.terrain, self.source, self.method()))
    def remove_climate(self, task):
        self.last = ""
        self.clear_from(3, "The climate data were removed.", False)
    # The climate data are there, with the factors of the model cells. The terrain factors now have the wind exposure when they come from elevation data.
    def show_climate(self, task, result):
        task.check()
        self.clear_from(4, "Step 3 changed.")
        self.daily, self.seasons, self.data, self.terrain, self.climate_files, self.layers = result["Daily"], result["Seasons"], result["Data"], result["Terrain"], result["Files"], {}
        nodes, factors = len(self.daily[["Node_Lat", "Node_Lon"]].drop_duplicates()), SWE_Model.factor_names(self.data)
        source = ", ".join(os.path.basename(file) for file in self.climate_files) if self.climate_files else "ERA5 climate data"
        text = f"{source}: {count(nodes, 'node')}" + (f", {'seasons' if len(self.seasons) > 1 else 'season'} {SWE_Model.year_text(self.seasons)}." if self.seasons else ".")
        if result["Direction"] is not None:
            text += f" Storm wind from {result['Direction']:.0f}°." + (" The wind exposure is added." if self.source["Kind"] != "Factors" else "")
        text += f" {count(len(self.data), 'cell')} {'have' if len(self.data) > 1 else 'has'} all {len(factors)} factors."
        remarks = [remark for remark in self.terrain["Remarks"] if remark == SWE_Model.No_Wind and self.source["Kind"] != "Factors"] + result["Remarks"]
        self.note_terrain()
        # The years to map that the climate data have. A year without its whole season cannot be mapped, which is said in a remark.
        span = range(self.years[0], self.years[1] + 1)
        years, absent = [year for year in span if year in self.seasons], [year for year in span if year not in self.seasons]
        if absent and self.seasons:
            remarks.append(f"The climate data have no full season of {SWE_Model.year_text(absent)}. {'These years' if len(absent) > 1 else 'This year'} cannot be mapped. Add climate data for {'them' if len(absent) > 1 else 'it'}, or map the other years.")
        if not self.seasons:
            remarks.append(f"The climate data have no full season up to {day_text(SWE_Model.chosen_day(self.settings, self.grid))}. No year can be mapped. Add climate data up to that day. Or set an earlier day of the maps in Method Settings.")
        span = years or self.seasons or self.years
        self.map_years = [int(span[0]), int(span[-1])]
        self.write_note(3, "Good", text, remarks)
        self.changed |= {"Factors"}
        self.show = "Factors"

    # -------------------------------------------------------------------------
    # Step 4: model.
    # -------------------------------------------------------------------------
    # A factor is taken out of the model or put back in, or all are chosen again. A model and maps made with other factors are cleared.
    def choose_factors(self, task, out):
        out = {name for name in out if name in SWE_Model.factor_names(self.data)}
        if out != self.dropped:
            self.dropped = out
            if self.model is not None:
                self.clear_from(4, "The factors of the model changed.")
    def fit_model(self, task, name, compare):
        self.last = ""
        chosen = [factor for factor in SWE_Model.factor_names(self.data) if factor not in self.dropped]
        if len(chosen) < SWE_Model.Least_Factors:
            raise Shared.Data_Error(f"{count(len(chosen), 'factor')} chosen. A model needs at least {SWE_Model.Least_Factors}. Choose more factors in step 4.")
        result = fit_model(task, self.data, chosen, self.cells, self.terrain, self.daily, name, SWE_Model.Models if compare else [name], self.method())
        task.check()
        # The model is fitted and tested. The note has the accuracy of the cells that were held out in each test.
        self.clear_from(5, "Step 4 changed.")
        self.results, self.model = result["Results"], result["Model"]
        accuracy = self.results["Accuracy"]
        text = f"{Model_Titles.get(name, name)}: fitted with {count(len(self.model['Data']), 'cell')} and {count(len(self.model['Factors']), 'factor')}."
        for test in self.results["Tests"]:
            row = accuracy[(accuracy["Test"] == test) & (accuracy["Model"] == name) & (accuracy["Year"] == "All")]
            text += f" Test {test}: RMSE {row['RMSE'].iloc[0]:.2f} m w.e., R² {row['R2'].iloc[0]:.2f}."
        self.write_note(4, "Good", text, self.results["Remarks"])
        self.changed |= {"Tests"}
        self.show = "Validation"

    # -------------------------------------------------------------------------
    # Step 5: maps and the model folder.
    # -------------------------------------------------------------------------
    # The files of the glacier mask that the page downloads before the step: one for each glacier region of the grid.
    def ask_mask(self, task):
        box = SWE_Model.grid_extent(self.terrain["Grid"])
        regions = [region for region, (place, left, bottom, right, top) in Online_Data.Ice_Regions.items() if box[0] < right and box[2] > left and box[1] < top and box[3] > bottom]
        files = [{"Address": Online_Data.Ice_Address.format(region), "File": os.path.join(Online_Data.Ice_Folder, os.path.basename(Online_Data.Ice_Address.format(region)))} for region in regions]
        return {"Question": None, "Files": [file for file in files if not os.path.isfile(file["File"])], "Label": "Downloading the glacier mask"}
    def download_mask(self, task):
        self.set_mask("Download", download_mask(task, self.terrain["Grid"]), "The mask changed.")
    def upload_mask(self, task, file):
        self.set_mask("File", file, "The mask changed.")
    def remove_mask(self, task):
        self.set_mask("None", None, "The mask was removed.")
    # The mask of the next maps. Maps that were made with the mask of before are cleared.
    def set_mask(self, kind, file, reason):
        self.last, self.mask_kind, self.mask_file = "", kind, file
        self.clear_from(5, reason, kind != "None")
    # Map the SWE of the years and make the model folder. The factors of the model and the years are checked first, so that a long step does not end with a refusal.
    def make_maps(self, task, first, last):
        self.last, self.map_years = "", [int(first), int(last)]
        if not any(name in SWE_Model.Climate_Factors for name in self.model["Factors"]):
            raise Shared.Data_Error(SWE_Model.No_Climate)
        span = range(self.map_years[0], self.map_years[1] + 1)
        years, absent = [year for year in span if year in self.seasons], [year for year in span if year not in self.seasons]
        if not years:
            reason = "The first year must not be after the last."
            if span and self.seasons:
                reason = f"The climate data have no full season of these years. Choose years from {SWE_Model.year_text(self.seasons)}."
            elif span:
                reason = "The climate data have no full season. See the note of step 3."
            raise Shared.Data_Error(f"The maps go from {first} to {last}. {reason}")
        # Each run writes a new folder. The folder of before goes once the new one is whole, so that a run that was stopped leaves it as it is.
        self.made += 1
        folder, before = os.path.join(Model_Root, str(self.made), Zip_Name), self.folder
        try:
            result = make_maps(task, self.model, self.terrain, self.daily, self.results, years, self.mask_kind, self.mask_file, folder)
            task.check()
        except BaseException:
            shutil.rmtree(os.path.dirname(folder), ignore_errors = True)
            raise
        if before:
            shutil.rmtree(os.path.dirname(before), ignore_errors = True)
        self.maps, self.folder = result["Maps"], folder
        means, mapped = self.maps["Summary"]["Mean SWE (m w.e.)"], self.maps["Cells"]
        text = f"{count(len(self.maps['Years']), 'SWE map')} of {count(mapped, 'cell')}. Mean SWE: " + (f"{means.min():.2f} to {means.max():.2f}" if len(means) > 1 else f"{means.iloc[0]:.2f}") + " m w.e. Download the model folder to keep the model and its maps."
        remarks = list(self.maps["Remarks"])
        if absent:
            remarks.insert(0, f"Not mapped: {SWE_Model.year_text(absent)}. The climate data have no full season.")
        if result["Mask"] is not None:
            remarks.insert(0, f"The mask has {count(self.maps['Mask_Cells'], 'glacier cell')} in the {'grid' if self.grid.get('Area') is None else 'study area'}. {mapped:,} are mapped. The others have terrain outside the range of the model cells.")
        self.write_note(5, "Good", text, remarks)
        self.map_note = f"{count(mapped, 'cell')} of {self.grid['Cell']:g} m mapped, {mapped * self.grid['Cell'] ** 2 / 1e6:,.1f} km². The maps show the SWE on {day_text(self.maps['Day'])}."
        self.changed |= {"Maps"}
        self.show = "Maps"
    # The model folder as one zip file. The page gives it to the user, and takes its bytes from this path.
    def zip_folder(self, task):
        file = os.path.join(os.path.dirname(self.folder), Zip_Name + ".zip")
        if not os.path.isfile(file):
            names = sorted(os.path.join(place, name) for place, folders, files in os.walk(self.folder) for name in files)
            with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as target:
                for k, name in enumerate(names):
                    task.report("Packing the model folder", k / len(names))
                    target.write(name, os.path.relpath(name, os.path.dirname(self.folder)))
        return {"File": file, "Name": Zip_Name + ".zip"}

    # -------------------------------------------------------------------------
    # Method settings.
    # -------------------------------------------------------------------------
    # The settings of the dialog as the user reads them, with their default values. The day of the maps is mid-July, or mid-January for surveys in the southern hemisphere, when the settings name none.
    def setting_values(self):
        day, paper = SWE_Model.Season_Days[self.grid["Hemisphere"] if self.grid is not None else "North"][3], SWE_Model.paper_settings()
        rows = [{"Key": key, "Title": title, "Unit": unit, "Low": low, "High": high, "Step": step, "Digits": digits, "Value": self.settings[key] / scale, "Default": paper[key] / scale} for key, title, unit, low, high, step, digits, scale in Setting_Rows]
        return {"Rows": rows, "Day": self.settings["Survey_Day"] or day, "Default_Day": day, "Sea": self.settings["Sea_Limits"] or [None] * 4}
    # New method settings clear the results from the first step that uses a changed setting. The cells of step 1 are made again at once.
    # The terrain factors of a factor file are not made with the settings of step 2, so a change of these alone clears nothing then.
    def apply_settings(self, task, values, day, sea):
        limits = [None if limit is None else float(limit) for limit in sea]
        if any(limit is not None and abs(limit) > bound for limit, bound in zip(limits, [180, 180, 90, 90])) or any(low is not None and high is not None and low >= high for low, high in [limits[:2], limits[2:]]):
            raise Shared.Data_Error("The sea limits do not fit. Longitude goes from -180 to 180. Latitude goes from -90 to 90. West must be below east, and south below north.")
        paper, normal = SWE_Model.paper_settings(), self.setting_values()["Default_Day"]
        new = {key: type(paper[key])(round(values[key] * scale, 6)) for key, title, unit, low, high, step, digits, scale in Setting_Rows}
        new.update(Survey_Day = None if day == normal else day, Sea_Limits = limits if any(limit is not None for limit in limits) else None)
        ready, self.last = self.source is not None and self.source["Kind"] == "Factors", ""
        steps = [Setting_Steps[key] for key in new if new[key] != self.settings[key] and not (ready and Setting_Steps[key] == 2)]
        if steps and min(steps) == 1 and self.tables:
            self.add_surveys(task, [], settings = dict(self.settings, **new), reason = "The method settings changed.")
        else:
            self.settings = dict(self.settings, **new)
            if steps:
                self.clear_from(max(min(steps), 2), "The method settings changed.")
