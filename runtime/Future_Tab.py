# Created on Dec 27, 2026, Author: Xinyuan Wei.
# The Future Prediction tab of SnowVisual without its window: the SWE map of a model in a warmer or wetter climate, next to the SWE map of today.
# The steps, their rules and their texts are those of Future_Prediction.py of the desktop app. The page calls the functions of Future_Tab, and shows what each of them gives back.
import datetime
import os
import shutil
import time
import zipfile
import numpy as np
import pandas as pd
import Browser
import Online_Data
import Pictures
import Shared
import SWE_Model

# -----------------------------------------------------------------------------
# Parameters.
# -----------------------------------------------------------------------------
# Subfolder of the saved maps that takes the map of the change. Map View shows every map of a folder as an SWE map and takes the mean of them all, so the folder itself holds SWE maps only.
Change_Subfolder = "Change of SWE"
# Limits of a climate scenario, and the steps of its sliders: the warming in °C and the change of precipitation in %. Zero and zero is the climate of today.
# The model of the paper predicts no further loss of SWE beyond a warming of about 5 °C, so the limit of 8 °C shows where a model ends, with room to spare.
Warming_Limits = [-2, 8]
Warming_Step = 0.1
Precip_Limits = [-50, 50]
Precip_Step = 1
# The curve of mean SWE against warming has one point for each degree between the limits of the warming.
Curve_Step = 1
# Each point of the curve is a SWE map of every chosen season, so the curve is made from at most this many of the mapped cells, evenly chosen.
# For the 105,469 mapped cells of the paper, the mean SWE of so many cells was within 0.02 m w.e. of the mean of all cells. The point of the scenario in the chart is the mean of all cells.
Curve_Cells = 2000
# The curve is flat from the warming after which each of its steps is smaller than this share of its steepest step.
Flat_Share = 0.1
# Height of the elevation bands in m. The paper used bands of 200 m around the middle of the icefield.
Band_Width = 200
# The model that is fitted with constraints (SWE_Model.Signs): its SWE can only fall with warming and rise with precipitation. The SWE of the other five models can do either.
Constrained_Model = "XGBoost"
# A share of the mapped cells inside the climate range of the model data below this rounds to 0%. It is said in words, and the model then has no data for the climate of the scenario.
Least_Share = 0.005
# A climate model gives weather of its own, so one of its seasons says little about its climate. The seasons that stand for the climate of today are at least this many.
Least_Period = 10
# The future period that is offered first, as its first and last season. The climate models of Open-Meteo end in 2050, and EC_Earth3P_HR on 31 December 2049, so it has no season 2050.
Future_Period = [2040, 2049]
# The climate model is asked at the climate nodes around the middle of the mapped cells. A download is for a box, so the middle is given as a box that reaches this many degrees from it, which is a tenth of a metre.
Node_Reach = 1e-6
# Shares of the progress bar: reading the model folder while a model is opened, and mapping the SWE while a scenario is predicted. The rest is for the maps of today and for the pictures.
Read_Share = 0.1
Map_Share = 0.9
# All climate models of Open-Meteo follow one path of strong warming. The card of the climate model and the text file of saved maps say so in the same words.
Strong_Warming = "The climate model follows strong warming (close to RCP8.5)."
Change_Guide = f"It gives the change from the seasons above to this period. With fewer than {Least_Period} seasons, it takes {Least_Period} around them. {Strong_Warming}"
# The folder where the maps of a scenario are written before they are packed.
Save_Root = "/work/scenario"

# -----------------------------------------------------------------------------
# Texts.
# -----------------------------------------------------------------------------
# A change with its sign, such as +2.0. Zero has no sign.
def signed(value, digits):
    return f"{value:+.{digits}f}" if round(value, digits) else f"{0:.{digits}f}"
# A scenario in words, such as +2.0 °C, +10% precipitation.
def scenario_text(warming, precip):
    return f"{signed(warming, 1)} °C, {signed(precip, 0)}% precipitation"
# The seasons of a mean in words.
def season_text(seasons):
    return f"the season {seasons[0]}" if len(seasons) == 1 else f"{len(seasons)} seasons, {SWE_Model.year_text(seasons)}"
# A day of the year, which a model folder keeps as month and day, in words: 07-15 is 15 July.
def day_text(day):
    return f"{int(day[3:])} {datetime.date(2001, int(day[:2]), 1):%B}"
# The highest value of a color range: a whole number, or a tenth when it is below 1 m w.e., as in Map View.
def round_up(highest):
    return float(np.ceil(highest) if highest > 1 else max(np.ceil(highest * 10) / 10, 0.1))
# The share of cells inside the climate range of the model data, as the start of a sentence. A share that rounds to 0% is said in words.
def share_text(share, low):
    return "None of the mapped cells are" if share == 0 else "Under 1% of the mapped cells are" if share < Least_Share else f"{'Only ' if low else ''}{share:.0%} of the mapped cells are"

# -----------------------------------------------------------------------------
# The model and its SWE of today.
# -----------------------------------------------------------------------------
# A part of a long step, for a function that reports its own progress from 0 to 1: its progress fills a part of the progress bar of the whole step, from first on.
class Part:
    def __init__(self, task, first, share):
        self.task, self.first, self.share = task, first, share
    def report(self, text, share = -1):
        self.task.report(text, self.first + self.share * share if share >= 0 else -1)
    def check(self):
        self.task.check()
# Accuracy of the model in the hardest test that its folder has, as a row of the note of the model: for a year that the model has not seen, or else for a new place, or within a year.
# The results file is an extra of the folder. Without it, or without a test in it, the accuracy for the model cells themselves is given, which flatters the model, so the name of the row says that it is no test.
def accuracy_row(folder, model):
    table = model["Accuracy"]
    try:
        table = pd.concat([pd.read_excel(os.path.join(folder, SWE_Model.Result_File), sheet_name = "Accuracy"), table], ignore_index = True)
    except Exception:
        pass
    table = table[(table["Year"].astype(str) == "All") & (table["Model"] == model["Name"])]
    for test, name in [("New year", "New year test"), ("New place", "New place test"), ("Within year", "Within year test"), ("Calibration", "Fit (no test)")]:
        if (table["Test"] == test).any():
            row = table[table["Test"] == test].iloc[0]
            return name, f"RMSE {row['RMSE']:.2f} m w.e., R² {row['R2']:.2f}"
    return "Accuracy", "Not given"
# Read a model folder and map its SWE of today: the SWE of each season of its daily climate data. The SWE is kept for the mapped cells only, one row for each season.
def read_model(folder, task):
    data = SWE_Model.load_model(folder, Part(task, 0, Read_Share))
    model, terrain, grid = data["Model"], data["Terrain"], data["Terrain"]["Grid"]
    data["Day"] = data["Map_Day"] or SWE_Model.chosen_day(model["Settings"], grid)
    began = time.time()
    maps = SWE_Model.map_swe(model, terrain, data["Daily"], None, data["Mask"], data["Day"], Part(task, Read_Share, Map_Share - Read_Share))
    rows, cols = np.nonzero(np.isfinite(maps["Maps"][0]))
    # The remarks of the mapping, such as cells outside the climate nodes, are those of every scenario too: a scenario changes the days of the climate data, and not its nodes.
    data.update({"Seasons": [int(year) for year in maps["Years"]], "Rows": rows, "Cols": cols, "Values": maps["Maps"][:, rows, cols], "Shares": maps["Summary"]["Share in climate range"].to_numpy(dtype = float), "Remarks": maps["Remarks"]})
    # Seconds that the SWE map of one season takes on this computer, for the note on how long a prediction takes.
    data["Seconds"] = (time.time() - began) / len(maps["Years"])
    task.report("Drawing the map", Map_Share)
    # Elevation band of each mapped cell. The bands start at a multiple of their height.
    data["Elevation"] = terrain["Factors"]["Elevation"][rows, cols].astype("float64")
    lowest = Band_Width * np.floor(data["Elevation"].min() / Band_Width)
    data["Bands"] = ((data["Elevation"] - lowest) // Band_Width).astype(int)
    data["Edges"] = lowest + Band_Width * np.arange(data["Bands"].max() + 2)
    data["Accuracy"] = accuracy_row(folder, model)
    data["Result"] = today_result(data, data["Seasons"])
    return data
# A value of each mapped cell as a layer on the grid of the model, empty where no cell is mapped.
def make_layer(values, data):
    grid = data["Terrain"]["Grid"]
    layer = np.full((grid["Rows"], grid["Cols"]), np.nan, dtype = "float32")
    layer[data["Rows"], data["Cols"]] = values
    return layer
# Mean SWE (m w.e.) and water volume (Gt) of the mapped cells, and the mean SWE of each elevation band. A band without cells stays empty.
def summarize(values, data):
    bands = len(data["Edges"]) - 1
    count = np.bincount(data["Bands"], minlength = bands)
    # Water volume in Gt: SWE (m) times cell area (m2), and 1 m3 of water is 1 t.
    return {"Mean": float(values.mean()), "Volume": float(values.sum()) * data["Terrain"]["Grid"]["Cell"] ** 2 / 1e9, "Bands": np.where(count > 0, np.bincount(data["Bands"], weights = values, minlength = bands) / np.maximum(count, 1), np.nan)}
# The SWE of today as a result without a scenario: the mean of the SWE maps of the chosen seasons, with the share of cells inside the climate range of the model data.
def today_result(data, seasons):
    chosen = [data["Seasons"].index(season) for season in seasons]
    today = data["Values"][chosen].mean(axis = 0, dtype = "float64")
    return {"Seasons": list(seasons), "Today": today, "Share_Today": float(data["Shares"][chosen].mean()), "Scenario": None}

# -----------------------------------------------------------------------------
# Climate scenarios.
# -----------------------------------------------------------------------------
# The SWE of a climate scenario: the warming and the change of precipitation are applied to the daily climate of the model, the SWE of each chosen season is mapped, and the maps are averaged.
# The source says where the scenario comes from, when it is the change of a climate model.
def predict_swe(data, warming, precip, seasons, source, task):
    began = time.time()
    maps = SWE_Model.map_swe(data["Model"], data["Terrain"], SWE_Model.shift_climate(data["Daily"], warming, precip), seasons, data["Mask"], data["Day"], Part(task, 0, Map_Share))
    task.report("Drawing the maps", Map_Share)
    result = today_result(data, seasons)
    scenario = maps["Maps"][:, data["Rows"], data["Cols"]].mean(axis = 0, dtype = "float64")
    result.update({"Warming": warming, "Precip": precip, "Source": source, "Scenario": scenario, "Change": scenario - result["Today"], "Share": float(maps["Summary"]["Share in climate range"].mean())})
    result["Seconds"] = time.time() - began
    return result
# The curve of mean SWE against warming, for one change of precipitation: the mean SWE of the chosen seasons at each warming, and the share of cells inside the climate range of the model data.
# It is made for every n-th mapped cell, with the rules of the maps (SWE_Model.map_swe): the climate factors of the changed climate, and the prediction of the model with negative SWE set to 0.
# A cell is inside the climate range when all its climate factors are inside the range of the model data.
def mean_curve(data, precip, seasons, task):
    began = time.time()
    model, grid, day, elevation = data["Model"], data["Terrain"]["Grid"], data["Day"], data["Terrain"]["Factors"]["Elevation"]
    step = int(np.ceil(len(data["Rows"]) / Curve_Cells))
    rows, cols = data["Rows"][::step], data["Cols"][::step]
    # The table has a row for each cell, also for a model without terrain factors.
    cells = pd.DataFrame({name: data["Terrain"]["Factors"][name][rows, cols] for name in model["Factors"] if name not in SWE_Model.Climate_Factors}, index = pd.RangeIndex(len(rows)))
    climate = [name for name in model["Factors"] if name in SWE_Model.Climate_Factors]
    # The days of each season are cut from the daily climate table once. The whole table would be searched again for each point of the curve, which takes twice as long.
    dates = pd.to_datetime(data["Daily"]["Date"])
    tables = [data["Daily"][dates.between(*SWE_Model.season_days(season, day, grid["Hemisphere"])[::3])] for season in seasons]
    warmings = np.arange(Warming_Limits[0], Warming_Limits[1] + Curve_Step / 2, Curve_Step)
    means, shares = np.zeros(len(warmings)), np.zeros(len(warmings))
    for k, warming in enumerate(warmings):
        task.report(f"Curve: mean SWE at {signed(warming, 0)} °C", k / len(warmings))
        for season, table in zip(seasons, tables):
            task.check()
            values = SWE_Model.climate_factors(SWE_Model.shift_climate(table, warming, precip), grid, elevation, season, day, rows, cols, model["Settings"])
            means[k] += np.clip(model["Fitted"].predict(cells.assign(**values)[model["Factors"]]), 0, None).mean() / len(seasons)
            shares[k] += np.mean(np.all([(values[name] >= model["Ranges"][name][0]) & (values[name] <= model["Ranges"][name][1]) for name in climate], axis = 0)) / len(seasons)
    return {"Precip": precip, "Seasons": list(seasons), "Warmings": warmings, "Means": means, "Shares": shares, "Cells": len(rows), "Seconds": time.time() - began}
# The warming from which the curve is flat: after it, each step of the curve is smaller than Flat_Share of its steepest step. None when the curve still changes at its end.
# A curve that does not change at all is flat from its start.
def flat_from(curve):
    steps = np.abs(np.diff(curve["Means"]))
    first = len(steps)
    while first > 0 and steps[first - 1] <= Flat_Share * steps.max():
        first -= 1
    return float(curve["Warmings"][first]) if first < len(steps) else None

# -----------------------------------------------------------------------------
# Change of a climate model.
# -----------------------------------------------------------------------------
# The change that a CMIP6 climate model sees between the climate of today and a future period: the warming in °C and the change of precipitation in %.
# Only the change of the climate model is used, and it is applied to the daily climate of the SWE model as a scenario. The days of the climate model are not used as they are.
# A climate model is warmer or colder and wetter or drier than the real climate, and its nodes stand at other heights than those of the SWE model.
# Both cancel in the difference between two periods of the same climate model at the same nodes, and the SWE model stays in the climate that it was fitted with.
# The climate of today is that of the chosen seasons: every season from the first to the last of them. When these are fewer than Least_Period, seasons are added on both sides.
# A single season of a climate model is weather and not climate. The change is one number for the whole area, so the nodes around the middle of the mapped cells are enough.
def model_change(data, name, seasons, future, task):
    grid, day = data["Terrain"]["Grid"], data["Day"]
    first, last = int(Online_Data.Climate_Periods["CMIP6"][0][:4]) + 1, int(Online_Data.Climate_Periods["CMIP6"][1][:4])
    if seasons[0] < first:
        raise Shared.Data_Error(f"The climate models start in {first}. The chosen seasons start in {seasons[0]}. Choose seasons from {first} on.")
    if not seasons[-1] < future[0] <= future[1] <= last:
        raise Shared.Data_Error(f"The future period is {future[0]} to {future[1]}. It must start after the last chosen season, {seasons[-1]}. It must end by {last}, where the climate models end.")
    # The seasons of today start where the climate models start, at the earliest, and end before the future period.
    short = max(Least_Period - (seasons[-1] - seasons[0] + 1), 0)
    base = [seasons[0] - (short + 1) // 2, seasons[-1] + short // 2]
    early = max(first - base[0], 0)
    late = max(base[1] + early - future[0] + 1, 0)
    base = [max(base[0] + early - late, first), base[1] + early - late]
    lon, lat = SWE_Model.cell_lonlat(grid, data["Rows"].mean(), data["Cols"].mean())
    table = Online_Data.download_climate(lon - Node_Reach, lat - Node_Reach, lon + Node_Reach, lat + Node_Reach, list(range(base[0], base[1] + 1)) + list(range(future[0], future[1] + 1)), day, task, source = "CMIP6", model = name)
    table = table.assign(Date = pd.to_datetime(table["Date"]))
    # Mean temperature and precipitation sum of each season, from its first day to the day of the maps, as the mean of the nodes.
    values = []
    for season, part in table.groupby("Season"):
        start, winter, spring, survey = SWE_Model.season_days(season, day, grid["Hemisphere"])
        part = part[part["Date"].between(start, survey)]
        values.append([season, part["Temp"].mean(), part.groupby(["Node_Lat", "Node_Lon"])["Precip"].sum().mean()])
    values = pd.DataFrame(values, columns = ["Season", "Temp", "Precip"])
    today, later = values[values["Season"] <= base[1]], values[values["Season"] >= future[0]]
    if not today["Precip"].mean() > 0:
        raise Shared.Data_Error(f"{name} has no precipitation in the seasons {base[0]} to {base[1]}. Its change in % cannot be given. Choose another climate model.")
    ratio = later["Precip"].mean() / today["Precip"].mean()
    # The seasons of a period differ from each other, so the change of the climate model is known only within a standard error, which follows from the spread of the seasons in the two periods.
    # A period of one season has no spread, and then the errors are empty.
    errors = [np.sqrt(today["Temp"].var() / len(today) + later["Temp"].var() / len(later)), 100 * ratio * np.sqrt(today["Precip"].var() / len(today) / today["Precip"].mean() ** 2 + later["Precip"].var() / len(later) / later["Precip"].mean() ** 2)]
    return {"Model": name, "Base": base, "Future": list(future), "Warming": float(later["Temp"].mean() - today["Temp"].mean()), "Precip": float(100 * (ratio - 1)), "Errors": [float(error) for error in errors], "Nodes": table.groupby(["Node_Lat", "Node_Lon"]).ngroups}

# -----------------------------------------------------------------------------
# Save the maps of a scenario.
# -----------------------------------------------------------------------------
# What the model can and cannot say about another climate, in short sentences. The note stands in the result of every scenario and in the text file of saved maps.
# A tree model stops at the edge of its data for each climate factor by itself, so only a part of a large change counts. With a change in one direction, the change of SWE is then too small.
# When warming and precipitation pull the SWE opposite ways, the part that is lost can also make it too large, so the note calls a large change less sure, and not too small.
def limit_text(data):
    name, years = data["Model"]["Name"], sorted(data["Model"]["Data"]["Year"].unique())
    seen = f"The model only knows the climate of one survey year, {years[0]}." if len(years) == 1 else f"The model only knows the climate of its survey years ({SWE_Model.year_text(years)})."
    free = "" if name == Constrained_Model else " This model has no constraints. Its SWE can rise with warming or fall with more precipitation."
    return f"{seen} Large changes are less sure.{free}"
# Save the SWE of today, the SWE of the scenario and the change as GeoTIFF files on the grid of the model, with a text file that says what scenario they are. Returns the names of the files.
# The names of all four files start with the scenario, so that the maps of several scenarios can be kept in one folder, each with the SWE of today that belongs to it.
# The names have no year in them: Map View would take a year in the name of a map for the year of the map.
def save_maps(folder, data, result):
    grid, model = data["Terrain"]["Grid"], data["Model"]
    label = f"SWE {signed(result['Warming'], 1)} C {signed(result['Precip'], 0)} percent"
    names = {"Today": f"{label}, today.tif", "Scenario": f"{label}, scenario.tif", "Change": os.path.join(Change_Subfolder, f"{label}, change.tif")}
    today, scenario = summarize(result["Today"], data), summarize(result["Scenario"], data)
    # The text file has one short line for each fact. A scenario that came from a climate model has a line that says so.
    lines = [
        f"SnowVisual {Shared.Version}, Future Prediction, web version. Saved on {datetime.date.today():%d %B %Y}.",
        "",
        f"Model folder: {os.path.basename(data['Folder'])}",
        f"Model: {model['Name']}. {len(model['Data']):,} cells from the surveys of {SWE_Model.year_text(model['Data']['Year'].unique())}.",
        f"Scenario: {signed(result['Warming'], 1)} °C and {signed(result['Precip'], 0)}% precipitation, applied to the model's daily climate.",
    ] + ([f"Climate model: {result['Source']['Text']}"] if result["Source"] else []) + [
        f"Seasons: {SWE_Model.year_text(result['Seasons'])}. Each map is the mean SWE of these seasons, in m w.e." if len(result["Seasons"]) > 1 else f"Season: {result['Seasons'][0]}. Each map is the SWE of this season, in m w.e.",
        f"Map day: {day_text(data['Day'])}.",
        f"Mapped cells: {len(data['Rows']):,} cells of {grid['Cell']:g} m.",
        "",
        f"{names['Today']}: SWE of today. Mean SWE {today['Mean']:.3f} m w.e., water volume {today['Volume']:.4f} Gt.",
        f"{names['Scenario']}: SWE of the scenario. Mean SWE {scenario['Mean']:.3f} m w.e., water volume {scenario['Volume']:.4f} Gt.",
        f"{names['Change']}: Scenario minus today. Mean change {scenario['Mean'] - today['Mean']:+.3f} m w.e., volume change {scenario['Volume'] - today['Volume']:+.4f} Gt.",
        "",
        f"Cells in climate range: {result['Share_Today']:.0%} today, {result['Share']:.0%} in the scenario. In range: every climate factor is inside the range of the model data.",
        limit_text(data) + " The maps are a model result, not a forecast.",
    ]
    os.makedirs(os.path.join(folder, Change_Subfolder), exist_ok = True)
    for key, name in names.items():
        SWE_Model.write_map(os.path.join(folder, name), make_layer(result[key], data), grid)
    with open(os.path.join(folder, f"{label}, notes.txt"), "w", encoding = "utf-8") as file:
        file.write("\n".join(lines) + "\n")
    return list(names.values()) + [f"{label}, notes.txt"]

# -----------------------------------------------------------------------------
# The tab.
# -----------------------------------------------------------------------------
class Future_Tab:
    def __init__(self):
        self.model, self.result, self.curve = None, None, None
    # Open a model folder: read it and map its SWE of today. The model of the desktop app is made ready for the XGBoost of the browser first.
    def open_model(self, task, folder):
        file = os.path.join(folder, SWE_Model.Model_File)
        if os.path.isfile(file):
            Browser.convert_model(file)
        data = read_model(folder, task)
        self.model, self.result, self.curve = data, data["Result"], None
        model, grid, seasons = data["Model"], data["Terrain"]["Grid"], data["Seasons"]
        area, last = len(data["Rows"]) * grid["Cell"] ** 2 / 1e6, int(Online_Data.Climate_Periods["CMIP6"][1][:4])
        valid = np.zeros((grid["Rows"], grid["Cols"]), dtype = bool)
        valid[data["Rows"], data["Cols"]] = True
        return {
            "Folder": os.path.basename(folder),
            "Rows": [["Model", f"{model['Name']}, {len(model['Factors'])} factors"], ["Surveys", SWE_Model.year_text(model["Data"]["Year"].unique())], ["Cells", f"{len(model['Data']):,} of {grid['Cell']:g} m"], ["Climate data", season_text(seasons).capitalize()], list(data["Accuracy"])],
            "Remarks": " ".join(data["Remarks"]), "Seasons": seasons, "Seconds": data["Seconds"],
            # The future period starts after the seasons of the model, and ends where the climate models end. A model whose seasons reach that end has no future period.
            "Future_Limits": [min(seasons[-1] + 1, last), last], "Ahead": seasons[-1] < last,
            "Note": f"{os.path.basename(folder)}: {len(data['Rows']):,} mapped cells, " + (f"{area:,.1f}" if area >= 1 else f"{area:.3f}") + f" km², {season_text(seasons)}",
            "Place": Pictures.place_model_grid(grid, valid), "Cells": np.flatnonzero(valid).astype("int32"), "Elevation": data["Elevation"], "Edges": data["Edges"], "Result": self.view()}
    def remove_model(self, task):
        self.__init__()
    # What the page shows of the result: the values of the maps, the numbers of the table, the notes under the map and the numbers of the charts.
    def view(self):
        data, result, curve = self.model, self.result, self.curve
        today = summarize(result["Today"], data)
        # A water volume below 1 Gt is given in megatonnes and one below 1 Mt in kilotonnes, since a small mapped area would read 0.00 Gt.
        scale, unit = (1, "Gt") if today["Volume"] >= 1 else (1e3, "Mt") if today["Volume"] >= 1e-3 else (1e6, "kt")
        flat = flat_from(curve) if curve is not None else None
        view = {"Seasons": result["Seasons"], "Season_Text": SWE_Model.year_text(result["Seasons"]), "Today": result["Today"], "Today_Mean": today["Mean"], "Today_Bands": today["Bands"], "Scenario": None, "Change": None}
        if result["Scenario"] is None:
            view["Title"] = "Press Predict to see a scenario."
            view["Numbers"] = [["Mean SWE (m w.e.)", f"{today['Mean']:.2f}", "", ""], [f"Water volume ({unit})", f"{today['Volume'] * scale:,.2f}", "", ""], ["Cells in climate range", f"{result['Share_Today']:.0%}", "", ""]]
            low = result["Share_Today"] < SWE_Model.Low_Share
            verdict = f"{share_text(result['Share_Today'], low)} inside the climate range today."
            view["Highest"] = round_up(result["Today"].max())
        else:
            scenario = summarize(result["Scenario"], data)
            view.update({"Scenario": result["Scenario"], "Change": result["Change"], "Scenario_Mean": scenario["Mean"], "Scenario_Bands": scenario["Bands"], "Warming": result["Warming"], "Precip": result["Precip"], "Scenario_Text": scenario_text(result["Warming"], result["Precip"]), "Seconds": result["Seconds"]})
            # Today and the scenario have one color range, so that their maps can be compared. The colors of the change are the same on both sides of zero, so that white is no change.
            view["Highest"], view["Limit"] = round_up(max(result["Today"].max(), result["Scenario"].max())), round_up(np.abs(result["Change"]).max())
            view["Title"] = scenario_text(result["Warming"], result["Precip"]) + (f", from {result['Source']['Label']}" if result["Source"] else "")
            share = f" ({signed(100 * (scenario['Mean'] / today['Mean'] - 1), 0)}%)" if today["Mean"] > 0 else ""
            view["Numbers"] = [
                ["Mean SWE (m w.e.)", f"{today['Mean']:.2f}", f"{scenario['Mean']:.2f}", signed(scenario["Mean"] - today["Mean"], 2) + share],
                [f"Water volume ({unit})", f"{today['Volume'] * scale:,.2f}", f"{scenario['Volume'] * scale:,.2f}", signed((scenario["Volume"] - today["Volume"]) * scale, 2) + share],
                ["Cells in climate range", f"{result['Share_Today']:.0%}", f"{result['Share']:.0%}", ""]]
            # The scenario is on the flat part of the curve, where the model has stopped to change, or few of its cells are inside the climate that the model has seen.
            low = result["Share"] < SWE_Model.Low_Share
            if flat is not None and result["Warming"] >= flat and result["Warming"] > 0:
                low, verdict = True, "This warming is on the flat part of the curve. The model shows no further loss there. The real SWE is likely lower."
            elif result["Share"] < Least_Share:
                # With next to no cell inside the climate that the model has seen, the change is not reliable. Its sign is sure only for the model with constraints, and only when the warming and the change of precipitation do not pull the SWE opposite ways.
                sure = data["Model"]["Name"] == Constrained_Model and result["Warming"] * result["Precip"] <= 0
                verdict = f"{share_text(result['Share'], low)} inside the climate range. The model has no data for this climate. " + ("The size of the change is not sure." if sure else "Even the sign of the change is not sure.")
            else:
                verdict = f"{share_text(result['Share'], low)} inside the climate range." + (" This prediction is less sure." if low else "")
        view.update({"Verdict": verdict, "Low": bool(low), "Limits": limit_text(data) + (f" The curve is flat from about {signed(flat, 0)}{chr(160)}°C, near {curve['Means'][-1]:.2f} m w.e." if flat is not None and flat < curve["Warmings"][-1] else "")})
        # The curve belongs to the seasons and the change of precipitation of the result.
        if curve is not None and result["Scenario"] is not None:
            view["Curve"] = {"Warmings": curve["Warmings"], "Means": curve["Means"], "Shares": 100 * curve["Shares"], "Seconds": curve["Seconds"], "Text": "Warming (°C)" + (f", at {signed(curve['Precip'], 0)}% precipitation" if curve["Precip"] else ""), "Note": f"Curve from {curve['Cells']:,} of the {len(data['Rows']):,} mapped cells" if curve["Cells"] < len(data["Rows"]) else ""}
        return view
    def seasons(self, first, last):
        return [season for season in self.model["Seasons"] if int(first) <= season <= int(last)]
    # Predict the SWE of a scenario for the chosen seasons. The curve of the last scenario stays when it is for the same seasons and the same change of precipitation. Otherwise the page asks for a new one next.
    def predict(self, task, warming, precip, first, last, source = None):
        result = predict_swe(self.model, round(float(warming), 1), int(round(float(precip))), self.seasons(first, last), source, task)
        self.result = result
        if self.curve is not None and (self.curve["Precip"] != result["Precip"] or self.curve["Seasons"] != result["Seasons"]):
            self.curve = None
        return dict(self.view(), Needs_Curve = self.curve is None)
    def make_curve(self, task):
        self.curve = mean_curve(self.model, self.result["Precip"], self.result["Seasons"], task)
        return self.view()
    # Ask a climate model for its change from the chosen seasons to the future period. The page fills the scenario with it.
    # A change beyond the limits of the scenario is cut at the limit, and the note says so.
    def ask_change(self, task, name, first, last, future_first, future_last):
        change = model_change(self.model, name, self.seasons(first, last), [int(future_first), int(future_last)], task)
        warming, precip = round(min(max(round(change["Warming"], 1), Warming_Limits[0]), Warming_Limits[1]), 1), min(max(round(change["Precip"]), Precip_Limits[0]), Precip_Limits[1])
        cut = abs(warming - change["Warming"]) > Warming_Step or abs(precip - change["Precip"]) > Precip_Step
        base, future = [str(start) if start == end else f"{start} to {end}" for start, end in [change["Base"], change["Future"]]]
        nodes = f"{change['Nodes']} climate {'nodes' if change['Nodes'] > 1 else 'node'}"
        known = bool(np.isfinite(change["Errors"]).all())
        limited = " Cut at the limits of a scenario." if cut else ""
        # The scenario keeps where it comes from: a few words for the result, and a line of short sentences for the text file of saved maps.
        source = {"Label": f"{change['Model']}, {future}", "Text": f"{change['Model']}, {future} against {base}. {signed(change['Warming'], 2)} °C" + (f" (standard error {change['Errors'][0]:.2f})" if known else "") + f" and {signed(change['Precip'], 1)}% precipitation" + (f" (standard error {change['Errors'][1]:.1f})" if known else "") + f". Mean of {nodes} near the middle of the map. {Strong_Warming}{limited}"}
        # A period of one season is the weather of one year of the climate model, and not its climate, which the note says.
        single = " One season is weather, not climate. This change is less sure." if change["Future"][0] == change["Future"][1] or change["Base"][0] == change["Base"][1] else ""
        text = f"{change['Model']}, {future} against {base}: {signed(change['Warming'], 1)}" + (f" ± {change['Errors'][0]:.1f}" if known else "") + f" °C, {signed(change['Precip'], 0)}" + (f" ± {change['Errors'][1]:.0f}" if known else "") + f"% precipitation.{limited}{single}"
        return {"Warming": warming, "Precip": precip, "Source": source, "Text": text, "Tip": ("± is the standard error. " if known else "") + Strong_Warming}
    # The maps of the scenario as one zip file. The page gives it to the user, and takes its bytes from this path.
    def save(self, task):
        task.report("Writing the maps")
        label = f"SWE {signed(self.result['Warming'], 1)} C {signed(self.result['Precip'], 0)} percent"
        shutil.rmtree(Save_Root, ignore_errors = True)
        folder, file = os.path.join(Save_Root, label), os.path.join(Save_Root, label + ".zip")
        names = save_maps(folder, self.model, self.result)
        with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as target:
            for name in names:
                target.write(os.path.join(folder, name), name)
        shutil.rmtree(folder, ignore_errors = True)
        return {"File": file, "Name": label + ".zip", "Count": len(names) - 1}
