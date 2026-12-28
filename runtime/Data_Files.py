# Created on Oct 12, 2026, Author: Xinyuan Wei.
# Read the data files of SnowVisual: one GPR table (csv), and the SWE maps (GeoTIFF) of a folder.
import codecs
import os
import re
import numpy as np
import pandas as pd
import rasterio
import Shared
from pyproj import CRS, Proj, Transformer
from pyproj.exceptions import ProjError
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject, transform_bounds

# -----------------------------------------------------------------------------
# Parameters.
# -----------------------------------------------------------------------------
# The SWE maps of a folder are in this subfolder, or in the folder itself when it has no such subfolder.
Map_Subfolder = "SWE_Map"
# The most cells that all maps of a folder can have together, so that they fit in the memory, and the most cells of the picture of one map on the screen.
# Maps with more cells than their pictures can have are drawn with less detail. All numbers still come from the maps themselves.
Most_Cells = 50e6
Picture_Cells = 8e6
# The most that a coordinate system can stretch distances. Areas and track lengths are measured in its units.
Most_Stretch = 0.01
# Columns of a GPR table that the app knows, each with the column names that it looks for, in small letters. The plain name of each column, such as swe, is one of them.
# A table has longitude and latitude, or east and north in a coordinate system in metres that the user names. The other columns can be missing.
Gpr_Names = {"Line": ["profile", "line"], "East": ["east", "easting"], "North": ["north", "northing"], "Longitude": ["longitude", "lon"], "Latitude": ["latitude", "lat"], "Twtt": ["twtt1", "twtt"], "Depth": ["aa_avg_depth_m", "depth_m", "depth"], "SWE": ["aa_swe_avg_m", "aa_swe_m", "swe_m", "swe"], "Elevation": ["elev_dem_m", "elevation_m", "elevation"]}
# Values of a GPR table that the app knows, with their axis titles. Any other column of numbers is a value too, under its own name.
Gpr_Values = {"SWE": "SWE (m w.e.)", "Depth": "Snow depth (m)", "Twtt": "Two-way travel time (ns)", "Elevation": "Elevation (m)"}
# Columns that every prepared GPR table has, before its values: the line name, the position in metres and in degrees, the distance along the line (m) and the segment number.
Own_Columns = ["Line", "East", "North", "Longitude", "Latitude", "Distance", "Segment"]
# A step longer than 50 m between GPR points starts a new segment of the line.
Break_Distance = 50
# No survey on the snow is this long (m). A point farther than this from the middle of its table has a wrong position, such as zeros where the GPS had no fix.
Far_Distance = 1e6
# A file of text in UTF-16 starts with one of these two marks.
Utf16_Marks = [codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE]

# -----------------------------------------------------------------------------
# Read a GPR table.
# -----------------------------------------------------------------------------
# Raised when a table has east and north only, and their coordinate system was not given. The tab then asks the user for its EPSG number and reads the table again.
class Crs_Needed(Shared.Data_Error):
    pass
# A csv file as a table, or only its first rows. Columns are separated by commas, or by semicolons, often with decimal commas, as some spreadsheet programs write them.
# The first line has more of the one or of the other. The text is UTF-8, or else Windows-1252. UTF-16 has an empty character after each letter and is refused.
# A file with empty characters that does not start with a mark of UTF-16 is no text at all, such as an Excel workbook, and is told so.
# What is wrong with a table is raised as a ValueError of one or two short sentences. The message that the user reads starts with the name of the file (table_error).
def read_table(file, rows = None):
    with open(file, "rb") as start:
        mark = start.read(len(Utf16_Marks[0]))
    with open(file, encoding = "utf-8-sig", errors = "replace") as text:
        first, second = text.readline(), text.readline()
    if chr(0) in first:
        raise ValueError("Its text is UTF-16. Save it as csv in UTF-8." if mark in Utf16_Marks else "It is not a text file. Save the table as csv.")
    semicolons = first.count(";") > first.count(",")
    commas = semicolons and "," in second
    try:
        table = pd.read_csv(file, encoding = "utf-8-sig", sep = ";" if semicolons else ",", decimal = "," if commas else ".", nrows = rows)
    except UnicodeDecodeError:
        table = pd.read_csv(file, encoding = "cp1252", encoding_errors = "replace", sep = ";" if semicolons else ",", decimal = "," if commas else ".", nrows = rows)
    if len(table.columns) < 2:
        raise ValueError("Its first line must name the columns, separated by commas or semicolons.")
    # Rows with more values than the first line has names, such as rows that end with a comma, would be read with each value under the name of its neighbor.
    if not isinstance(table.index, pd.RangeIndex):
        raise ValueError("Its rows have more values than its first line has names. Name each column in the first line.")
    return table
# Column of each value that the app knows: the first of its names in Gpr_Names that the table has, in small letters, or None.
def guess_columns(names):
    small = {str(name).strip().lower(): name for name in reversed(list(names))}
    return {key: next((small[known] for known in Gpr_Names[key] if known in small), None) for key in Gpr_Names}
# The message for a table that could not be read: short sentences that name the file and say what to do, with plain words in place of the error text of Windows and pandas.
# Windows gives a short reason for a file that it did not open, such as Permission denied. Two causes are hard to tell from it: another program has the file open, or its path has 260 characters or more.
# The message names both as guesses, since the file can also be gone.
def table_error(name, error):
    if isinstance(error, OSError):
        return Shared.Data_Error(f"Windows did not open {name} ({error.strerror or error}). Another program may have it open. Or its path may have 260 characters or more.")
    if isinstance(error, pd.errors.ParserError):
        return Shared.Data_Error(f"{name} could not be read as a csv table ({str(error).split('C error: ')[-1].strip().rstrip('.')}). Check the file.")
    if isinstance(error, pd.errors.EmptyDataError):
        return Shared.Data_Error(f"{name} is empty.")
    if isinstance(error, UnicodeError):
        return Shared.Data_Error(f"{name} could not be read as a csv table. Save it as csv in UTF-8.")
    return Shared.Data_Error(f"{name} could not be read. {str(error).strip().rstrip('.')}.")
# The column names of a GPR table, and the column that read_gpr would take for each value, or None. A tab asks the user for the columns that could not be guessed.
def gpr_columns(file):
    try:
        names = list(read_table(file, 0).columns)
    except (OSError, ValueError) as error:
        raise table_error(os.path.basename(file), error)
    return {"Columns": names, "Roles": guess_columns(names)}
# Read one GPR table and prepare it for the plots. Longitude and latitude are used when the table has them, and east and north are then in the UTM zone of the survey.
# A table with east and north only needs their coordinate system, as an EPSG number or a pyproj CRS. Without it, Crs_Needed is raised.
# The columns are the column names of the file for the values whose names the app does not know, such as {"SWE": "water", "Line": "transect"}. None for a value leaves its column out.
# The result says with "Degrees" whether the positions are the longitude and latitude of the table, and with "Sparse" whether its points are too far apart to be joined to lines.
def read_gpr(file, crs = None, columns = None):
    name = os.path.basename(file)
    years = sorted({int(year) for year in re.findall(Shared.Year_Pattern, name)})
    data = {"File": file, "Name": name, "Year": years[0] if len(years) == 1 else None, "Remarks": []}
    try:
        # An infinite number, as a division by zero leaves it in some tables, is a gap, as an empty cell is.
        source = read_table(file).replace([np.inf, -np.inf], np.nan)
        # Column of each value: the given one, or else the one that is guessed from its name. The values must be numbers, except the line names.
        columns = {**guess_columns(source.columns), **(columns or {})}
        for key in Gpr_Names:
            if columns[key] is not None and columns[key] not in source.columns:
                raise ValueError(f"It has no column named {columns[key]}.")
        # A table has longitude and latitude, or else east and north. The pair that is not used can hold anything.
        # With one column of a pair alone, the message names the one that is missing.
        degrees_given = columns["Longitude"] is not None and columns["Latitude"] is not None
        metres_given = columns["East"] is not None and columns["North"] is not None
        if not degrees_given and not metres_given:
            alone = [key for key, other in [("North", "East"), ("East", "North"), ("Latitude", "Longitude"), ("Longitude", "Latitude")] if columns[key] is None and columns[other] is not None]
            raise ValueError(f"It has no column for {alone[0].lower()}." if alone else "It has no position columns. It needs longitude and latitude, or east and north.")
        # A column of longitude or latitude without any number, as some programs write it next to east and north, is no position. The table is then read with its east and north.
        if degrees_given and metres_given and len(source) and source[[columns["Longitude"], columns["Latitude"]]].isna().all().any() and not source[[columns["East"], columns["North"]]].isna().all().any():
            degrees_given = False
        data["Degrees"] = degrees_given
        # East and north alone do not say where the survey is. Their coordinate system must be in metres, since the distances along the lines are measured in it.
        # An EPSG number can also be given as text, and an empty text is no coordinate system. A few old coordinate systems of EPSG cannot be turned into longitude and latitude.
        # Every message about the coordinate system of east and north has the two words "coordinate system", and no other message of this reader has them.
        # Model_Development.py tells by them that a table waits for a better EPSG number.
        if not degrees_given:
            if isinstance(crs, str):
                crs = crs.strip() or None
            if crs is None:
                raise Crs_Needed(f"{name} has its positions in east and north. Give the EPSG number of their coordinate system.")
            try:
                crs = CRS.from_user_input(crs)
                to_lonlat = Transformer.from_crs(crs, "EPSG:4326", always_xy = True)
            except ProjError:
                raise Shared.Data_Error(f"{crs} is not a coordinate system that the app knows. Give an EPSG number.")
            if not crs.is_projected or crs.axis_info[0].unit_conversion_factor != 1:
                raise Shared.Data_Error(f"{crs.to_string()} is not a coordinate system in metres. Give one in metres, such as UTM.")
        position = ["Longitude", "Latitude"] if degrees_given else ["East", "North"]
        table = pd.DataFrame({key: source[columns[key]] for key in ["Line"] + position + list(Gpr_Values) if columns[key] is not None})
        words = [str(columns[key]) for key in table.columns if key != "Line" and table[key].dtype == object]
        if len(table) and words:
            raise ValueError(f"{'Columns' if len(words) > 1 else 'Column'} {' and '.join(words)} {'have' if len(words) > 1 else 'has'} text where numbers must be.")
        # An SWE column without any number is no SWE column. The table is then read for its other values.
        if "SWE" in table and len(table) and table["SWE"].isna().all():
            table = table.drop(columns = "SWE")
        # Every other column of numbers is a value under its own name. A name that the prepared table uses itself, such as Distance, gets the words "of the file" behind it.
        for column in source.columns:
            if column not in columns.values() and pd.api.types.is_numeric_dtype(source[column]) and not pd.api.types.is_bool_dtype(source[column]):
                table[f"{column} of the file" if str(column) in Own_Columns + list(Gpr_Values) else str(column)] = source[column]
        # Gaps without a position or SWE are left out, and so are rows that come twice.
        few = "It has fewer than two GPR points. A point needs a position" + (" and an SWE above zero." if "SWE" in table else ".")
        table = table.dropna(subset = position)
        if "SWE" in table:
            table = table[table["SWE"] > 0]
        table = table.drop_duplicates(subset = [key for key in ["Line"] + position + list(Gpr_Values) if key in table]).reset_index(drop = True)
        if len(table) < 2:
            raise ValueError(few)
        # Longitude and latitude give east and north in the UTM zone of the middle of the survey. East and north give longitude and latitude.
        if degrees_given:
            longitude, latitude = table["Longitude"].median(), table["Latitude"].median()
            if not (abs(longitude) <= 180 and abs(latitude) <= 90):
                raise ValueError(f"Its points are near longitude {longitude:,.7g} and latitude {latitude:,.7g}. Both must be in degrees. West and south are negative.")
            # A survey with east and west longitudes that are all far from 0 lies across the 180° meridian. Its middle would be on the other side of the Earth.
            around = table["Longitude"][table["Longitude"].abs() <= 180]
            if around.max() - around.min() > 180 and (around.abs() > 90).all():
                raise ValueError("It lies across the 180° meridian. The app cannot show such a survey.")
            crs = CRS.from_epsg((32600 if latitude >= 0 else 32700) + int((longitude + 180) // 6) % 60 + 1)
            table["East"], table["North"] = Transformer.from_crs("EPSG:4326", crs, always_xy = True).transform(table["Longitude"].to_numpy(dtype = float), table["Latitude"].to_numpy(dtype = float))
        else:
            # East and north that would all fit in longitude and latitude are degrees. No coordinate system in metres has a survey that close to its origin.
            # The app takes degrees from columns that are named longitude and latitude, so the message asks for these names.
            if (table["East"].abs() <= 180).all() and (table["North"].abs() <= 90).all():
                raise ValueError(f"Its east and north are degrees, such as {table['East'].iloc[0]:g} and {table['North'].iloc[0]:g}. Name these columns longitude and latitude.")
            table["Longitude"], table["Latitude"] = to_lonlat.transform(table["East"].to_numpy(dtype = float), table["North"].to_numpy(dtype = float))
        # Points farther than Far_Distance from the middle of the table have a wrong position. A table with some such points is read without them, and that is said in a remark.
        far = ~(np.hypot(table["East"] - table["East"].median(), table["North"] - table["North"].median()) <= Far_Distance).values
        if far.any():
            example = f"longitude {table['Longitude'][far].iloc[0]:,.7g} and latitude {table['Latitude'][far].iloc[0]:,.7g}" if degrees_given else f"east {table['East'][far].iloc[0]:,.7g} and north {table['North'][far].iloc[0]:,.7g}"
            data["Remarks"].append(f"{name} has {far.sum():,} {'points' if far.sum() > 1 else 'point'} far from the others. {'They are' if far.sum() > 1 else 'It is'} left out. {'The first' if far.sum() > 1 else 'It'} is at {example}.")
            table = table[~far].reset_index(drop = True)
        if len(table) < 2:
            raise ValueError(few)
        # Track lengths are measured in east and north, so their coordinate system must keep true distances at the place of the survey. Web Mercator, for one, does not.
        # A few coordinate systems cannot be measured in this way, and east and north that are no place in their coordinate system have no measure at all.
        try:
            scale = Proj(crs).get_factors(table["Longitude"].median(), table["Latitude"].median())
        except ProjError:
            raise ValueError(f"The app cannot measure distances in the coordinate system {crs.to_string()}. Use one with true distances, such as UTM.")
        stretch = max(scale.tissot_semimajor - 1, 1 - scale.tissot_semiminor)
        if not np.isfinite(stretch):
            raise ValueError(f"Its east and north are no place in the coordinate system {crs.to_string()}. Check the EPSG number. East and north must be in metres.")
        if stretch > Most_Stretch:
            raise ValueError(f"Distances in the coordinate system {crs.to_string()} are off by {stretch:.1%} here. Use one with true distances, such as UTM.")
        # Values beyond Swe_Limit are not SWE in m w.e.
        if "SWE" in table and table["SWE"].max() > Shared.Swe_Limit:
            raise ValueError(f"Its SWE goes up to {table['SWE'].max():,.2f}. SWE must be in m w.e. Check the unit of column {columns['SWE']}.")
        # The values that the table has numbers for. A table with the position of its points only has nothing to show.
        values = [key for key in table.columns if key not in Own_Columns and table[key].notna().any()]
        if not values:
            raise ValueError("It has positions only. Add a column of numbers, such as SWE.")
        # Line names as text. A line number is written without a decimal point. A table without line names is one line.
        if "Line" not in table:
            table["Line"] = np.nan
        table["Line"] = table["Line"].fillna("Unnamed").map(lambda line: str(int(line) if isinstance(line, float) and line.is_integer() else line))
        # Distance along each line in m, in the order of the file. A long step starts a new segment and is not counted.
        step = np.hypot(table["East"].diff(), table["North"].diff()).fillna(0).to_numpy(copy = True)
        broken = (table["Line"] != table["Line"].shift()).values | (step > Break_Distance)
        # A table whose points are mostly far apart, such as one point for every 100 m of a line, has no segments to join. Each of its points is a segment of its own.
        # The distance along a line is then measured from each point of the line to its next one, with every step counted. A remark says that the points are not joined.
        data["Sparse"] = bool(broken.mean() > 0.5)
        if data["Sparse"]:
            data["Remarks"].append(f"Most points of {name} stand alone. They are not joined to lines.")
            step = np.hypot(table.groupby("Line", sort = False)["East"].diff(), table.groupby("Line", sort = False)["North"].diff()).fillna(0).to_numpy(copy = True)
            broken[:] = True
        else:
            step[broken] = 0
        table["Segment"] = np.cumsum(broken)
        table["Distance"] = pd.Series(step).groupby(table["Line"].values).cumsum().values
    # A table that Windows does not give to the app, or that is no table of text, is refused with plain words in place of the error text.
    except (OSError, ValueError) as error:
        raise table_error(name, error)
    # The prepared table has its own columns first and then its values, each of which has an axis title.
    data["Table"] = table[Own_Columns + values]
    data["Values"] = {key: Gpr_Values.get(key, key) for key in values}
    data["Crs"] = crs
    data["Lines"] = list(table["Line"].unique())
    return data

# -----------------------------------------------------------------------------
# Read the SWE maps of a folder.
# -----------------------------------------------------------------------------
# Read all maps of a folder and prepare them for the plots.
def read_maps(folder):
    # Every GeoTIFF file is a map. The maps are in the subfolder for maps, or in the folder itself when it has no such subfolder.
    # The order of the names is the one of Windows: without regard to capitals, and with the numbers in the names by their size, so that Map 2 comes before Map 10.
    map_folder = os.path.join(folder, Map_Subfolder) if os.path.isdir(os.path.join(folder, Map_Subfolder)) else folder
    try:
        names = sorted((name for name in os.listdir(map_folder) if name.lower().endswith((".tif", ".tiff"))), key = lambda name: [int(part) if part.isdecimal() else part for part in re.split(r"(\d+)", name.lower())])
    except OSError as error:
        raise Shared.Data_Error(f"Windows did not open the folder {map_folder} ({error.strerror or error}).")
    if not names:
        raise Shared.Data_Error(f"No SWE maps were found in {map_folder}. A SWE map is a GeoTIFF file, such as SWE 2024.tif.")
    # When every map has one year in its name and no year comes twice, the maps are labeled with their years and are in the order of the years.
    # Otherwise they are labeled with their file names, in the order of the names. With several maps and some years in their names, a remark says why the years are not used.
    found = {name: sorted({int(year) for year in re.findall(Shared.Year_Pattern, name)}) for name in names}
    data = {"Folder": folder, "Remarks": []}
    # A folder with the maps of two or more years can hold other GeoTIFF files too, such as a glacier mask or the terrain factors. They have no year in their names.
    # They are left out with a remark, since they would be shown as maps and counted in the mean of all maps.
    dated = [name for name in names if len(found[name]) == 1]
    others = [name for name in names if not found[name]]
    if others and len(dated) > 1 and len(dated) + len(others) == len(names) and len({found[name][0] for name in dated}) == len(dated):
        data["Remarks"].append(f"{', '.join(others[:-1]) + ' and ' + others[-1] if len(others) > 1 else others[0]} {'have' if len(others) > 1 else 'has'} no year in {'their names' if len(others) > 1 else 'its name'}. {'They are' if len(others) > 1 else 'It is'} left out.")
        names = dated
    if all(len(found[name]) == 1 for name in names) and len({found[name][0] for name in names}) == len(names):
        names = sorted(names, key = lambda name: found[name][0])
        data["Years"] = [found[name][0] for name in names]
        data["Labels"] = [str(year) for year in data["Years"]]
    else:
        # Two maps with the same name and another ending, .tif and .tiff, keep their endings in their labels, so that no label comes twice.
        labels = [os.path.splitext(name)[0] for name in names]
        data["Years"] = None
        data["Labels"] = labels if len(set(labels)) == len(labels) else list(names)
        if len(names) > 1 and any(found.values()):
            data["Remarks"].append("The maps are labeled by file name. For year labels, each name needs one year. No year may come twice.")
    layers = []
    for name in names:
        # A map that the app cannot show correctly is refused, with a message that names the file.
        # The reasons are too many cells, no coordinate system in metres, a turned grid, more than one band, or a grid that differs from the first map.
        try:
            src = rasterio.open(os.path.join(map_folder, name))
        except rasterio.RasterioIOError:
            raise Shared.Data_Error(f"{name} could not be read as a GeoTIFF file.")
        with src:
            if len(names) * src.width * src.height > Most_Cells:
                raise Shared.Data_Error(f"The SWE maps are too large: {len(names)} {'maps' if len(names) > 1 else 'map'} of {src.height:,} by {src.width:,} cells. All maps together can have at most {Most_Cells / 1e6:.0f} million cells.")
            if src.crs is None:
                raise Shared.Data_Error(f"{name} has no coordinate system.")
            if not src.crs.is_projected or src.crs.linear_units_factor[1] != 1:
                raise Shared.Data_Error(f"{name} is not in a coordinate system in metres, such as UTM.")
            if src.count != 1 or not src.transform.is_rectilinear or src.transform.a <= 0 or src.transform.e >= 0:
                raise Shared.Data_Error(f"{name} is not a north-up map with one band.")
            if layers and (src.crs != crs or not src.transform.almost_equals(transform) or src.shape != layers[0].shape):
                raise Shared.Data_Error(f"{name} is not on the same grid as {names[0]}. All maps need the same coordinate system, cell size and extent.")
            # SWE as the file gives it, with the scale and offset of the band when the file has them.
            try:
                layers.append(src.read(1, masked = True).astype("float32").filled(np.nan) * src.scales[0] + src.offsets[0])
            except rasterio.RasterioIOError:
                raise Shared.Data_Error(f"{name} could not be read to its end. The file may be damaged.")
            transform, crs = src.transform, src.crs
        # Values beyond Swe_Limit are not SWE in m w.e. They are another unit, or a value for no data that the map does not name.
        if not np.isfinite(layers[-1]).any():
            raise Shared.Data_Error(f"{name} has no data.")
        if np.nanmin(layers[-1]) < -Shared.Swe_Limit or np.nanmax(layers[-1]) > Shared.Swe_Limit:
            raise Shared.Data_Error(f"{name} has values from {np.nanmin(layers[-1]):g} to {np.nanmax(layers[-1]):g}. SWE must be in m w.e. Check its unit and its value for no data.")
    data["Maps"], data["Transform"], data["Crs"] = np.stack(layers), transform, CRS.from_wkt(crs.to_wkt())
    valid = np.isfinite(data["Maps"]).any(axis = 0)
    # Mean SWE of the mapped area of each map. With a million mapped cells or more it is summed in double precision, where the single precision of the maps would lose too many digits.
    data["Means"] = np.nanmean(data["Maps"][:, valid], axis = 1) if valid.sum() < 1e6 else np.array([np.nanmean(layer, dtype = "float64") for layer in data["Maps"]])
    data["Cell_Area"] = abs(transform.a * transform.e)
    rows, cols = data["Maps"].shape[1:]
    # Areas are measured in map units, so the coordinate system must keep true distances at the middle of the maps. Web Mercator, for one, does not.
    # A few old coordinate systems cannot be turned into longitude and latitude, or cannot be measured in this way, and are refused.
    try:
        data["To_Map"] = Transformer.from_crs("EPSG:4326", crs.to_wkt(), always_xy = True)
        data["To_Lonlat"] = Transformer.from_crs(crs.to_wkt(), "EPSG:4326", always_xy = True)
        scale = Proj(crs.to_wkt()).get_factors(*data["To_Lonlat"].transform(*(transform * (cols / 2, rows / 2))))
    except ProjError:
        raise Shared.Data_Error(f"The app cannot use the coordinate system of the maps ({data['Crs'].name}). Use one with true distances, such as UTM.")
    stretch = max(scale.tissot_semimajor - 1, 1 - scale.tissot_semiminor)
    if not stretch <= Most_Stretch:
        raise Shared.Data_Error(f"Distances in the coordinate system of the maps are off by {stretch:.1%}. Use one with true distances, such as UTM.")
    # Display grid in longitude and latitude around the mapped cells, at half the map cell size.
    valid_rows, valid_cols = np.flatnonzero(valid.any(axis = 1)), np.flatnonzero(valid.any(axis = 0))
    left, top = transform * (valid_cols[0], valid_rows[0])
    right, bottom = transform * (valid_cols[-1] + 1, valid_rows[-1] + 1)
    lon_min, lat_min, lon_max, lat_max = transform_bounds(crs, "EPSG:4326", left, bottom, right, top)
    if not lon_min < lon_max:
        raise Shared.Data_Error("The maps lie across the 180° meridian. The app cannot draw such maps.")
    pad_lon, pad_lat = 0.03 * (lon_max - lon_min), 0.03 * (lat_max - lat_min)
    lon_min, lat_min, lon_max, lat_max = lon_min - pad_lon, lat_min - pad_lat, lon_max + pad_lon, lat_max + pad_lat
    lat_step = abs(transform.e) / 2 / 111320
    lon_step = lat_step / np.cos(np.radians((lat_min + lat_max) / 2))
    # Large maps get a coarser display grid, so that the picture of a map has at most Picture_Cells cells, and the pictures of all maps together at most Most_Cells.
    coarser = np.sqrt(max(1, (lon_max - lon_min) / lon_step * (lat_max - lat_min) / lat_step / min(Picture_Cells, Most_Cells / len(names))))
    lat_step, lon_step = lat_step * coarser, lon_step * coarser
    width, height = int(np.ceil((lon_max - lon_min) / lon_step)), int(np.ceil((lat_max - lat_min) / lat_step))
    geo_transform = from_origin(lon_min, lat_max, lon_step, lat_step)
    data["Geo"] = np.full((len(names), height, width), np.nan, dtype = "float32")
    for k in range(len(names)):
        reproject(data["Maps"][k], data["Geo"][k], src_transform = transform, src_crs = crs, src_nodata = np.nan, dst_transform = geo_transform, dst_crs = "EPSG:4326", dst_nodata = np.nan, resampling = Resampling.nearest)
    data["Extent"] = [lon_min, lon_min + width * lon_step, lat_max - height * lat_step, lat_max]
    return data
