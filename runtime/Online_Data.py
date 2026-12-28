# Created on Oct 12, 2026, Author: Xinyuan Wei.
# Downloads of SnowVisual, without window parts: elevation (Copernicus GLO-30), daily climate (ERA5 and CMIP6 through Open-Meteo) and the glacier mask (ITS_LIVE).
import datetime
import http.client
import json
import os
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import numpy as np
import pandas as pd
import rasterio
import Shared
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject, transform_bounds
from rasterio.windows import Window

# -----------------------------------------------------------------------------
# Parameters.
# -----------------------------------------------------------------------------
# Name that the app gives to the servers, the seconds that it waits for an answer, and the tries of a download when the connection breaks, with the seconds between them.
Agent = "SnowVisual/" + Shared.Version.rsplit(".", 1)[0]
Timeout = 30
Tries = 3
Try_Pause = 2
# Bytes read at a time, so that a stop of the user is noticed soon, and the seconds between two progress notes.
Block_Size = 65536
Note_Interval = 0.2
# Sentences that several messages share: what to check when a file cannot be saved, what a download leaves behind when it ends early, and the note while a download waits for the next minute of Open-Meteo, with a place for the seconds.
Disk_Advice = "The disk may be full, or the folder cannot be written."
Kept_Note = "What was downloaded so far is kept."
Wait_Note = "Open-Meteo limits the data per minute. Going on in {} s"
# Addresses of the elevation and the climate server for the check of the internet, and the seconds that the check waits for each. Any answer shows that there is internet.
Check_Addresses = ["https://copernicus-dem-30m.s3.amazonaws.com/tileList.txt", "https://archive-api.open-meteo.com/v1/archive"]
Check_Time = 4
# The downloads are kept in these folders of the user, so that each file is downloaded once.
Dem_Folder = os.path.join(Shared.Download_Folder, "Elevation")
Climate_Folder = os.path.join(Shared.Download_Folder, "Climate")
Ice_Folder = os.path.join(Shared.Download_Folder, "Glacier")
# Copernicus GLO-30 elevation: one tile for each degree of latitude and longitude, named after its south-west corner, such as N58 and W135.
# The server has no tile where there is only sea, and none for Armenia and Azerbaijan, whose tiles are not public. Heights are above the EGM2008 geoid, so the sea is near 0 m.
Dem_Address = "https://copernicus-dem-30m.s3.amazonaws.com/{0}/{0}.tif"
Dem_Tile = "Copernicus_DSM_COG_10_{}_00_{}_00_DEM"
# The cells of a tile are 1 arc second from south to north. From west to east they are wider toward the poles:
# each pair is a latitude and the cell width in arc seconds of the tiles below that latitude.
Arc_Seconds = 3600
Dem_Widths = [(50, 1), (60, 1.5), (70, 2), (80, 3), (85, 5), (90, 10)]
# Kilometres of elevation data added on each side of the box that is asked for, since the terrain factors of a cell look up to 2 km around it, and the kilometres in a degree of latitude.
Dem_Margin = 5
Degree_Length = 111.32
# The most cells of the elevation file of one download: a box of about 3 by 3 degrees, which is some 300 km from south to north. A tile has up to 13 million cells and 45 MB.
Most_Dem_Cells = 120e6
# Share of the progress of an elevation download that the tiles take. The rest is for joining them in one file.
Tile_Share = 0.9
# Names of the tiles that the server does not have, as far as the app has asked in this session. They are sea, so they are not asked for again and not counted in a download.
Sea_Tiles = set()
# Open-Meteo gives the daily climate: ERA5 from its archive, as in the paper, and climate models of CMIP6 (HighResMIP) from its climate service. Days are counted in GMT.
Climate_Addresses = {"ERA5": "https://archive-api.open-meteo.com/v1/archive", "CMIP6": "https://climate-api.open-meteo.com/v1/climate"}
# First and last day of each source. ERA5 has no last day: it follows the present, about a week behind.
Climate_Periods = {"ERA5": ["1940-01-01", None], "CMIP6": ["1950-01-01", "2050-12-31"]}
Era5_Delay = 7
# Columns of the climate table with their names at Open-Meteo: mean temperature (°C), precipitation (mm), highest wind speed (km/h) and main wind direction (degrees).
# The climate models have no wind direction, so only ERA5 gives the two wind columns.
Climate_Values = {"Temp": "temperature_2m_mean", "Precip": "precipitation_sum", "Wind_Speed": "wind_speed_10m_max", "Wind_Dir": "wind_direction_10m_dominant"}
Wind_Values = ["Wind_Speed", "Wind_Dir"]
# Climate models of Open-Meteo, with their home and the width of their cells. All follow a strong warming scenario (close to RCP8.5), from 1950 to 2050.
# Open-Meteo corrects each model month by month to the ERA5-Land climate of the place (cells of 0.1 degrees). The days are weather of the model, not of the real days.
Climate_Models = {"MRI_AGCM3_2_S": "Japan, 20 km", "EC_Earth3P_HR": "Europe, 29 km", "MPI_ESM1_2_XR": "Germany, 51 km", "CMCC_CM2_VHR4": "Italy, 30 km", "FGOALS_f3_H": "China, 28 km", "HiRAM_SIT_HR": "Taiwan, 25 km", "NICAM16_8S": "Japan, 31 km"}
Default_Model = "MRI_AGCM3_2_S"
# The climate is asked for at the nodes of the ERA5 grid, 0.25 degrees apart, as in the paper.
Node_Step = 0.25
# A season starts on this day (month and day): 1 October north of the equator, as in the paper, and half a year later in the south.
Season_Starts = {"North": "10-01", "South": "04-01"}
# Rules of the free service of Open-Meteo. A call counts as one call for up to 10 values and 14 days of one place, and as more calls in proportion beyond that.
# One address can make 600 such calls a minute, 5,000 an hour and 10,000 a day. The app stays below the limit of a minute and asks for at most Call_Weight calls at a time.
# The counts of an hour and of a day start anew at the full hour and at midnight GMT. Open-Meteo clears them within a minute, so the app names a time 2 minutes later.
Call_Values = 10
Call_Days = 14
Call_Weight = 100
Minute = 60
Minute_Weight = 500
Hour_Weight = 5000
Day_Weight = 10000
Limit_Slack = 2
# ITS_LIVE land ice masks (version 2, cells of 120 m, 1 where there is glacier ice): one file for each glacier region.
# Each region has its name and the box around its file in degrees (west, south, east, north). The low latitudes have no file, and the file of Antarctica has no ice south of about 85 degrees.
# A mask of the app has at most Most_Ice_Cells cells, which is a box of about 800 km.
Ice_Address = "https://its-live-data.s3.us-west-2.amazonaws.com/velocity_mosaic/v2/static/cog/ITS_LIVE_velocity_120m_{}_0000_v02_landice.tif"
Most_Ice_Cells = 50e6
Ice_Regions = {
    "RGI01A": ["Alaska", -171.6, 51.0, -124.5, 65.5],
    "RGI02A": ["western Canada and USA", -131.5, 44.8, -114.0, 55.3],
    "RGI03A": ["Arctic Canada north", -108.5, 73.0, -53.1, 84.2],
    "RGI04A": ["Arctic Canada south", -87.8, 61.6, -58.5, 76.5],
    "RGI05A": ["Greenland", -94.4, 58.3, 11.4, 84.5],
    "RGI06A": ["Iceland", -26.6, 62.0, -10.7, 68.4],
    "RGI07A": ["Svalbard", 3.3, 75.9, 36.3, 81.6],
    "RGI08A": ["Scandinavia", -4.2, 58.6, 30.5, 71.5],
    "RGI09A": ["Russian Arctic", 23.1, 69.9, 110.6, 85.4],
    "RGI10A": ["Altai", 84.0, 45.7, 95.3, 52.6],
    "RGI11A": ["Alps and Pyrenees", 4.9, 43.2, 15.3, 48.1],
    "RGI12A": ["Caucasus", 38.8, 41.3, 47.6, 44.5],
    "RGI14A": ["High Mountain Asia", 62.8, 23.0, 108.2, 47.3],
    "RGI17A": ["southern Andes", -75.0, -56.2, -65.2, -40.4],
    "RGI18A": ["New Zealand", 166.1, -46.2, 173.6, -41.4],
    "RGI19A": ["Antarctica", -180.0, -90.0, 180.0, -56.9],
}

# -----------------------------------------------------------------------------
# Internet, the download of one file, and the box of a download.
# -----------------------------------------------------------------------------
# All downloads go through this opener, which uses the proxy of Windows, as a browser does.
Opener = urllib.request.build_opener()
Opener.addheaders = [("User-Agent", Agent)]
# What Python raises when there is no connection, or when it breaks.
Connection_Errors = (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError, ssl.SSLError)
# Open an address, and wait at most some seconds for the server. Whatever goes wrong with the connection is raised as a URLError,
# so that an error of the network, such as a network that is down, is never taken for an error of the disk.
def open_url(address, headers = None, method = "GET", seconds = Timeout):
    try:
        return Opener.open(urllib.request.Request(address, headers = headers or {}, method = method), timeout = seconds)
    except urllib.error.URLError:
        raise
    except (OSError, http.client.HTTPException) as error:
        raise urllib.error.URLError(error)
# Read bytes from an open address, all of them or up to a number. Whatever goes wrong is raised as a URLError, as in open_url.
def read_url(reply, size = None):
    try:
        return reply.read(size)
    except (OSError, http.client.HTTPException) as error:
        raise urllib.error.URLError(error)
# Tells within a few seconds whether there is internet. An answer with an error is an answer too.
def internet():
    for address in Check_Addresses:
        try:
            open_url(address, method = "HEAD", seconds = Check_Time).close()
            return True
        except urllib.error.HTTPError:
            return True
        except Connection_Errors:
            pass
    return False
# Why a connection did not work, in a few words.
def reason_of(error):
    reason = getattr(error, "reason", None) or error
    return (str(reason) or type(reason).__name__).strip().rstrip(".")
# Wait some seconds in small steps, so that a stop of the user is noticed. The note has a place for the seconds that are left.
def pause(seconds, task, note = None, share = -1):
    end = time.time() + seconds
    while time.time() < end:
        task.check()
        if note:
            task.report(note.format(int(np.ceil(end - time.time()))), share)
        time.sleep(max(0, min(Note_Interval, end - time.time())))
# Download one file, with the megabytes as progress. The bytes go into a file with the ending .part, which gets the name of the file only when it is whole,
# so a download that broke or was stopped is never taken for the file. The next try goes on from the bytes that are there.
# The progress runs from the share done to done + step. Returns False when the server has no such file.
def download_file(address, file, task, label, done = 0, step = 1):
    if os.path.isfile(file):
        return True
    part, name, host = file + ".part", os.path.basename(file), urllib.parse.urlsplit(address).netloc
    have, before, failures = 0, 0, 0
    while failures < Tries:
        try:
            os.makedirs(os.path.dirname(file), exist_ok = True)
            have = before = os.path.getsize(part) if os.path.isfile(part) else 0
            with open_url(address, {"Range": f"bytes={have}-"} if have else None) as reply:
                # A server that does not go on from the bytes that are there sends the whole file again.
                if reply.status != http.client.PARTIAL_CONTENT:
                    have = 0
                size = have + int(reply.headers.get("Content-Length") or 0)
                with open(part, "ab" if have else "wb") as out:
                    noted = 0
                    while True:
                        task.check()
                        block = read_url(reply, Block_Size)
                        if not block:
                            break
                        out.write(block)
                        have += len(block)
                        if time.time() - noted > Note_Interval:
                            noted = time.time()
                            task.report(f"{label}: {have / 1e6:.1f} of {size / 1e6:.1f} MB", done + step * min(have / max(size, 1), 1))
            # A connection that ends early gives fewer bytes than the server said. The next try asks for the rest.
            if have >= size:
                os.replace(part, file)
                return True
            problem = "the connection broke"
        except urllib.error.HTTPError as error:
            if error.code == http.client.NOT_FOUND:
                return False
            # The part is not the start of this file, so the next try starts anew.
            if error.code == http.client.REQUESTED_RANGE_NOT_SATISFIABLE and os.path.isfile(part):
                os.remove(part)
            problem = f"the server answered with the error {error.code}"
        except Connection_Errors as error:
            problem = f"there is no connection to {host} ({reason_of(error)})"
        except OSError as error:
            raise Shared.Data_Error(f"{name} could not be saved in {os.path.dirname(file)} ({error.strerror or error}). {Disk_Advice}")
        # A try that brought more of the file is not counted, so a weak connection gets a large file in several steps.
        failures = 0 if have > before else failures + 1
        if failures < Tries:
            pause(Try_Pause, task)
    raise Shared.Data_Error(f"{name} could not be downloaded: {problem}. Check the internet connection and try again. {Kept_Note}")
# The box of a download in degrees: west and east longitude, south and north latitude, with west and south as negative numbers.
def check_box(west, south, east, north):
    if not np.all(np.isfinite([west, south, east, north])) or abs(west) > 180 or abs(east) > 180 or not -90 <= south < north <= 90 or west == east:
        raise Shared.Data_Error(f"The download area is not a box in degrees: longitude {west:g} to {east:g}, latitude {south:g} to {north:g}. Longitude goes from -180 to 180, latitude from -90 to 90.")
    if west > east:
        raise Shared.Data_Error(f"The download area lies across the 180° meridian. It goes from {Shared.degrees(west, 'WE')} east to {Shared.degrees(east, 'WE')}. The app cannot download such an area. Use an area on one side of the meridian.")
# The box as a part of a file name, such as 134.950W 58.380S.
def box_name(west, south, east, north):
    return " ".join(f"{abs(value):.3f}{sides[0] if value < 0 else sides[1]}" for value, sides in [(west, "WE"), (south, "SN"), (east, "WE"), (north, "SN")])

# -----------------------------------------------------------------------------
# Elevation.
# -----------------------------------------------------------------------------
# Cell width in arc seconds of the tile whose south side is at the given latitude. It is that of the side of the tile nearer to the equator.
def dem_width(lat):
    return next(width for limit, width in Dem_Widths if (lat if lat >= 0 else -lat - 1) < limit)
# The plan of an elevation download for a box: the path of its file, the tiles that the file is joined from, the place of the file among the cells of the tiles, and the box with its margin.
def dem_plan(west, south, east, north):
    check_box(west, south, east, north)
    file = os.path.join(Dem_Folder, f"Elevation {box_name(west, south, east, north)}.tif")
    # The box with its margin. A degree of longitude is shorter toward the poles.
    pad = Dem_Margin / Degree_Length
    pad_lon = pad / np.cos(np.radians(max(abs(south), abs(north))))
    south, north = max(south - pad, -90 + 1 / Arc_Seconds), min(north + pad, 90)
    # Cell centres of all tiles are on whole arc seconds from south to north. The rows of the file are counted in arc seconds from the equator.
    bottom, top = int(np.floor(south * Arc_Seconds)), int(np.ceil(north * Arc_Seconds))
    tile_lats = range((bottom - 1) // Arc_Seconds, (top - 1) // Arc_Seconds + 1)
    # The file has the narrowest cells of its tiles, and its columns are counted in these cells from the Greenwich meridian.
    width = min(dem_width(lat) for lat in tile_lats)
    count = int(Arc_Seconds / width)
    west, east = max(west - pad_lon, -180), min(east + pad_lon, 180 - 1 / count)
    left, right = int(np.floor(west * count)), int(np.ceil(east * count))
    if (top - bottom + 1) * (right - left + 1) > Most_Dem_Cells:
        raise Shared.Data_Error(f"The area is too large for an elevation download. It has {(top - bottom + 1) * (right - left + 1) / 1e6:,.0f} million cells of about 30 m. The most is {Most_Dem_Cells / 1e6:.0f} million, about 3 by 3 degrees. Use a smaller area, or upload elevation data.")
    # Part of the file that each tile fills: its first and last column, and its lowest and highest row. A tile with wider cells starts and ends half a cell further west.
    tiles = []
    for lat in tile_lats:
        ratio = dem_width(lat) / width
        for lon in range(max(int(np.floor(west)) - 1, -180), min(int(np.floor(east)) + 1, 179) + 1):
            first, last = max(left, int(np.ceil(lon * count - ratio / 2))), min(right, int(np.ceil((lon + 1) * count - ratio / 2)) - 1)
            low, high = max(bottom, lat * Arc_Seconds + 1), min(top, (lat + 1) * Arc_Seconds)
            if first <= last and low <= high:
                tiles.append([Dem_Tile.format(f"{'S' if lat < 0 else 'N'}{abs(lat):02d}", f"{'W' if lon < 0 else 'E'}{abs(lon):03d}"), lat, lon, ratio, first, last, low, high])
    return {"File": file, "Tiles": tiles, "Left": left, "Right": right, "Bottom": bottom, "Top": top, "Count": count, "Box": [west, south, east, north]}
# The megabytes that download_dem would bring for a box, and the number of its tiles: the tiles that are not kept yet, whose sizes the server tells without sending them.
# Both are zero when the file of the box or all its tiles are kept. The app says this size before a download starts. A tile that the server does not have is sea.
def dem_size(west, south, east, north, task):
    plan = dem_plan(west, south, east, north)
    missing = [] if os.path.isfile(plan["File"]) else [tile[0] for tile in plan["Tiles"] if not os.path.isfile(os.path.join(Dem_Folder, tile[0] + ".tif"))]
    count, size = 0, 0
    for k, name in enumerate(missing):
        task.check()
        task.report(f"Asking for the size of elevation tile {k + 1} of {len(missing)}", k / len(missing))
        # The bytes of a tile that are there from an earlier download are not downloaded again.
        part = os.path.join(Dem_Folder, name + ".tif.part")
        try:
            with open_url(Dem_Address.format(name), method = "HEAD") as reply:
                size += max(int(reply.headers.get("Content-Length") or 0) - (os.path.getsize(part) if os.path.isfile(part) else 0), 0)
                count += 1
        except urllib.error.HTTPError as error:
            if error.code != http.client.NOT_FOUND:
                raise Shared.Data_Error(f"The elevation data cannot be downloaded now. The server answered with error {error.code}. Try again later, or upload elevation data.")
            Sea_Tiles.add(name)
        except Connection_Errors as error:
            raise Shared.Data_Error(f"The elevation data cannot be downloaded. There is no connection to {urllib.parse.urlsplit(Dem_Address).netloc} ({reason_of(error)}). Check the internet connection and try again. Or upload elevation data.")
    return {"Tiles": count, "Megabytes": size / 1e6}
# Download the elevation of a box and its margin, and save it as one GeoTIFF in longitude and latitude (m above the geoid, 0 on the sea). Returns the path of the file.
def download_dem(west, south, east, north, task):
    plan = dem_plan(west, south, east, north)
    file, tiles, left, right, bottom, top, count = [plan[key] for key in ["File", "Tiles", "Left", "Right", "Bottom", "Top", "Count"]]
    west, south, east, north = plan["Box"]
    if os.path.isfile(file):
        return file
    # Download the tiles that are not kept yet. The progress counts these alone, as dem_size does, so that it names the number of tiles that the app has said before the download.
    found, tiles = [], [tile for tile in tiles if tile[0] not in Sea_Tiles]
    missing = [tile for tile in tiles if not os.path.isfile(os.path.join(Dem_Folder, tile[0] + ".tif"))]
    for tile in tiles:
        k = missing.index(tile) if tile in missing else 0
        if download_file(Dem_Address.format(tile[0]), os.path.join(Dem_Folder, tile[0] + ".tif"), task, f"Downloading elevation tile {k + 1} of {len(missing)}", Tile_Share * k / max(len(missing), 1), Tile_Share / max(len(missing), 1)):
            found.append(tile)
        else:
            Sea_Tiles.add(tile[0])
    if not found:
        raise Shared.Data_Error(f"There are no elevation data for this area: longitude {west:.2f} to {east:.2f}, latitude {south:.2f} to {north:.2f}. Copernicus GLO-30 has no tiles for the sea, Armenia and Azerbaijan. Check the longitude and the latitude.")
    # Join the tiles in one file. The cells of the sea, where there is no tile, stay 0. The file gets its name only when it is whole.
    transform = from_origin((left - 0.5) / count, (top + 0.5) / Arc_Seconds, 1 / count, 1 / Arc_Seconds)
    try:
        with rasterio.open(file + ".part", "w", driver = "GTiff", height = top - bottom + 1, width = right - left + 1, count = 1, dtype = "float32", crs = "EPSG:4326", transform = transform, compress = "deflate", tiled = True) as dst:
            for k, (name, lat, lon, ratio, first, last, low, high) in enumerate(found):
                task.check()
                task.report(f"Joining elevation tile {k + 1} of {len(found)}", Tile_Share + (1 - Tile_Share) * k / len(found))
                window = Window(first - left, top - high, last - first + 1, high - low + 1)
                # A tile that cannot be read is damaged. It is removed, so that the next download fetches it again. Reading and drawing raise different errors.
                try:
                    with rasterio.open(os.path.join(Dem_Folder, name + ".tif")) as src:
                        # A tile with the cells of the file is copied cell by cell. A tile with wider cells is drawn on the cells of the file.
                        if ratio == 1:
                            cells = src.read(1, window = Window(first - lon * count, (lat + 1) * Arc_Seconds - high, window.width, window.height))
                        else:
                            cells = np.zeros((window.height, window.width), dtype = "float32")
                            reproject(rasterio.band(src, 1), cells, dst_transform = rasterio.windows.transform(window, transform), dst_crs = "EPSG:4326", resampling = Resampling.bilinear)
                except (rasterio.RasterioIOError, rasterio.errors.WarpOperationError):
                    os.remove(os.path.join(Dem_Folder, name + ".tif"))
                    raise Shared.Data_Error(f"The elevation tile {name}.tif was damaged. It is removed. Start the download again.")
                dst.write(cells.astype("float32"), 1, window = window)
            dst.set_band_description(1, "Elevation (m)")
        os.replace(file + ".part", file)
    except (OSError, rasterio.errors.RasterioError) as error:
        raise Shared.Data_Error(f"The elevation file could not be saved in {Dem_Folder} ({getattr(error, 'strerror', None) or error}). {Disk_Advice}")
    return file

# -----------------------------------------------------------------------------
# Daily climate.
# -----------------------------------------------------------------------------
# Calls to Open-Meteo in the last minute, each with its time and its weight, and a lock, so that two downloads of the app ask one after the other.
Recent_Calls = []
Climate_Lock = threading.Lock()
# The survey day of a season as a date. The survey day is its month and day, such as 07-15, with or without a year in front, or a date, of which the month and the day are taken.
def survey_date(season, survey_day):
    try:
        month, day = survey_day.split("-")[-2:] if isinstance(survey_day, str) else (survey_day.month, survey_day.day)
        return pd.Timestamp(year = int(season), month = int(month), day = int(day))
    except (AttributeError, TypeError, ValueError):
        raise Shared.Data_Error(f"The survey day {survey_day} is not a day of the year {season}. A survey day is a month and a day, such as 07-15.")
# First and last day of a season. The season of a year starts on the last 1 October (1 April south of the equator) before the survey day of that year,
# and ends with the month of the survey day, as in the paper.
def season_dates(season, survey_day, south = False):
    survey = survey_date(season, survey_day)
    start = pd.Timestamp(f"{int(season)}-{Season_Starts['South' if south else 'North']}")
    return start - pd.DateOffset(years = int(start >= survey)), survey + pd.offsets.MonthEnd(0)
# Latitudes and longitudes of the climate nodes around a box: the lines of the grid that enclose it.
def climate_nodes(west, south, east, north):
    lats = Node_Step * np.arange(np.floor(south / Node_Step), np.ceil(north / Node_Step) + 1)
    lons = Node_Step * np.arange(np.floor(west / Node_Step), np.ceil(east / Node_Step) + 1)
    return lats, lons
# The local time of a moment as text, with the day when it is not today.
def clock(moment):
    moment = moment.astimezone()
    return f"{moment:%H:%M}" + ("" if moment.date() == datetime.date.today() else f" on {moment.day} {moment:%B}")
# The file that keeps the daily climate of one node and season of ERA5 or of a climate model.
def climate_file(name, season, lat, lon):
    return os.path.join(Climate_Folder, f"{name} {season} {abs(lat):.2f}{'S' if lat < 0 else 'N'} {abs(lon):.2f}{'W' if lon < 0 else 'E'}.csv")
# The number of calls that a request for some values of one place counts as at Open-Meteo, from the first to the last day.
def call_weight(values, start, end):
    return max(1, values / Call_Values * max(1, ((end - start).days + 1) / Call_Days))
# What download_climate would ask of Open-Meteo: the nodes around the box, the nodes and seasons that are not kept yet, the calls that these count as, and the minutes that they take at the limit of a minute.
# The app says this before a download starts. A kept file counts as there when it has the wind that is asked for. Its days are not read here.
def climate_cost(west, south, east, north, seasons, survey_day, source = "ERA5", model = None, wind = True):
    check_box(west, south, east, north)
    name = source if source == "ERA5" else model or Default_Model
    lats, lons = climate_nodes(west, south, east, north)
    values = len(Climate_Values) - (0 if source == "ERA5" and wind else len(Wind_Values))
    missing, weight = 0, 0
    for season in sorted({int(season) for season in seasons}):
        start, end = season_dates(season, survey_day.get(season) if isinstance(survey_day, dict) else survey_day, south + north < 0)
        for lat in lats:
            for lon in lons:
                try:
                    with open(climate_file(name, season, lat, lon), encoding = "utf-8") as kept:
                        there = Wind_Values[-1] in kept.readline() or values < len(Climate_Values)
                except OSError:
                    there = False
                if not there:
                    missing += 1
                    weight += call_weight(values, start, end)
    return {"Nodes": len(lats) * len(lons), "Missing": missing, "Weight": weight, "Minutes": weight / Minute_Weight}
# Ask Open-Meteo once and return its answers, one for each place. The weight is the number of calls that the request counts as.
def ask_climate(address, query, weight, task, share):
    # Another download of the app may be asking now. Its turn ends soon.
    while not Climate_Lock.acquire(timeout = Note_Interval):
        task.check()
    try:
        for attempt in range(Tries):
            # Wait until this call fits in the calls of the last minute.
            while True:
                now = time.time()
                Recent_Calls[:] = [call for call in Recent_Calls if now - call[0] < Minute]
                if not Recent_Calls or sum(call[1] for call in Recent_Calls) + weight <= Minute_Weight:
                    break
                pause(Recent_Calls[0][0] + Minute - now, task, Wait_Note, share)
            task.check()
            try:
                with open_url(address + "?" + urllib.parse.urlencode(query, safe = ",")) as reply:
                    answer = json.loads(read_url(reply).decode("utf-8"))
                Recent_Calls.append((time.time(), weight))
                return answer if isinstance(answer, list) else [answer]
            except urllib.error.HTTPError as error:
                # Open-Meteo says in a sentence what is wrong.
                try:
                    reason = str(json.loads(read_url(error).decode("utf-8")).get("reason", ""))
                except (ValueError, AttributeError, urllib.error.URLError):
                    reason = ""
                if error.code == http.client.TOO_MANY_REQUESTS:
                    # The limit of a minute, or two calls at the same time, is over after a minute. The limits of an hour and of a day end at the full hour and at midnight GMT.
                    now = datetime.datetime.now(datetime.timezone.utc)
                    if "Hourly" in reason:
                        wait = f"after {clock(now.replace(minute = 0, second = 0) + datetime.timedelta(hours = 1, minutes = Limit_Slack))}"
                    elif "Daily" in reason:
                        wait = f"after {clock(now.replace(hour = 0, minute = 0, second = 0) + datetime.timedelta(days = 1, minutes = Limit_Slack))}"
                    elif attempt < Tries - 1:
                        pause(Minute, task, Wait_Note, share)
                        continue
                    else:
                        wait = "in a few minutes"
                    raise Shared.Data_Error(f"This network has used up the free limit of Open-Meteo ({reason.rstrip('.') or 'error 429'}). {Kept_Note} Start the download again {wait}.")
                if error.code == http.client.BAD_REQUEST:
                    raise Shared.Data_Error(f"Open-Meteo did not accept the request for climate data: {reason.rstrip('.') or 'error 400'}. {Kept_Note}")
                problem = f"Open-Meteo answered with the error {error.code}"
            except Connection_Errors as error:
                problem = f"there is no connection to Open-Meteo ({reason_of(error)})"
            except ValueError:
                problem = "the answer of Open-Meteo could not be read"
            if attempt < Tries - 1:
                pause(Try_Pause, task)
        raise Shared.Data_Error(f"The climate data could not be downloaded: {problem}. Check the internet connection and try again later. {Kept_Note}")
    finally:
        Climate_Lock.release()
# Download the daily climate of the seasons at the nodes around a box, and return it as one table, in the layout of the Daily Climate Data of the paper:
# Season (the year in which it ends), Node_Lat, Node_Lon, Node_Elev (m, the height of the cell of the climate model, which the temperature belongs to), Date, Temp, Precip,
# and Wind_Speed and Wind_Dir when wind is asked for (ERA5 only). The survey day is one month and day for all seasons, or a dict with one for each season.
# Open-Meteo gives no height for four of the climate models (MPI_ESM1_2_XR, FGOALS_f3_H, HiRAM_SIT_HR and NICAM16_8S, as of October 2026). Their Node_Elev is empty.
# The app uses a climate model only for its change between two periods at the same nodes, which needs no height. ERA5 always needs it, since its temperature is moved to the elevation of each cell.
# The source is ERA5 or CMIP6, and the model is one of Climate_Models. Each node and season is kept in a file, so nothing is asked twice.
# A season is refused when its survey day is later than the last day of the source. ERA5 is about a week behind the present.
def download_climate(west, south, east, north, seasons, survey_day, task, source = "ERA5", model = None, wind = True):
    check_box(west, south, east, north)
    if source not in Climate_Addresses:
        raise Shared.Data_Error(f"{source} is not a source of climate data. The sources are {' and '.join(Climate_Addresses)}.")
    name = source if source == "ERA5" else model or Default_Model
    if source != "ERA5" and name not in Climate_Models:
        raise Shared.Data_Error(f"{name} is not a climate model of Open-Meteo. The models are {', '.join(Climate_Models)}.")
    seasons = sorted({int(season) for season in seasons})
    if not seasons:
        raise Shared.Data_Error("No season was chosen for the climate data.")
    lats, lons = climate_nodes(west, south, east, north)
    first, last = pd.Timestamp(Climate_Periods[source][0]), pd.Timestamp(Climate_Periods[source][1] or datetime.date.today() - datetime.timedelta(days = Era5_Delay))
    columns = ["Season", "Node_Lat", "Node_Lon", "Node_Elev", "Date", "Temp", "Precip"]
    # The kept files are read first. What is missing is listed by season and values, with the number of calls that it counts as.
    tables, missing, weights, nothing = [], {}, {}, pd.DataFrame(columns = columns)
    for season in seasons:
        day = survey_day.get(season) if isinstance(survey_day, dict) else survey_day
        start, end = season_dates(season, day, south + north < 0)
        # ERA5 follows the present. When the survey is over and its month is not, the season ends with the last day that ERA5 has.
        if source == "ERA5" and survey_date(season, day) <= last < end:
            end = last
        if start < first or end > last:
            limit = f"ERA5 has data from {first.year} to about a week ago" if source == "ERA5" else f"The climate models go from {first.year} to {last.year}"
            raise Shared.Data_Error(f"The season {season} goes from {start.day} {start:%B %Y} to {end.day} {end:%B %Y}. {limit}. Leave this season out.")
        for lat in lats:
            for lon in lons:
                file = climate_file(name, season, lat, lon)
                # A kept file is used when it has all values of every day of the season. A file that is not there, or that someone has changed, is downloaded.
                # A file with wind is asked for with wind again, so that a later download never gives less than the file had.
                table, values = nothing, columns[5:] + (Wind_Values if source == "ERA5" and wind else [])
                try:
                    kept = pd.read_csv(file)
                    kept["Date"] = pd.to_datetime(kept["Date"], format = "%Y-%m-%d")
                    if source == "ERA5" and set(Wind_Values) <= set(kept.columns):
                        values = columns[5:] + Wind_Values
                    table = kept[(kept["Date"] >= start) & (kept["Date"] <= end)][columns[:5] + values]
                except (OSError, KeyError, TypeError, ValueError):
                    pass
                if len(table) == (end - start).days + 1 and table["Date"].is_unique and not table.drop(columns = [] if source == "ERA5" else "Node_Elev").isna().values.any():
                    tables.append(table)
                else:
                    group = (season, start, end, tuple(values))
                    missing.setdefault(group, []).append((lat, lon, file))
                    weights[group] = call_weight(len(values), start, end)
    total, done = sum(len(nodes) for nodes in missing.values()), 0
    weight = sum(weights[group] * len(nodes) for group, nodes in missing.items())
    # The message gives the size as a share of what Open-Meteo allows in a day, rounded up, so that the user sees how much smaller the download must be.
    if weight > Day_Weight:
        raise Shared.Data_Error(f"This download is too large for the free service of Open-Meteo. {len(lats) * len(lons):,} nodes and {len(seasons)} {'seasons' if len(seasons) > 1 else 'season'} need {np.ceil(100 * weight / Day_Weight):,.0f}% of its daily limit. Use a smaller area or fewer years.")
    for (season, start, end, values), nodes in missing.items():
        # Several nodes go in one call, up to the weight of Call_Weight calls.
        size = max(1, int(Call_Weight // weights[season, start, end, values]))
        for k in range(0, len(nodes), size):
            part = nodes[k:k + size]
            task.report(f"Downloading {name} climate data, season {season}: {done} of {total} files", done / total)
            query = {"latitude": ",".join(f"{lat:g}" for lat, lon, file in part), "longitude": ",".join(f"{lon:g}" for lat, lon, file in part), "start_date": f"{start:%Y-%m-%d}", "end_date": f"{end:%Y-%m-%d}", "daily": ",".join(Climate_Values[value] for value in values), "models": "era5" if source == "ERA5" else name, "elevation": ",".join(["nan"] * len(part)), "timezone": "GMT"}
            answers = ask_climate(Climate_Addresses[source], query, weights[season, start, end, values] * len(part), task, done / total)
            # An answer is used when it has the daily values and the height of each place. A climate model can come without the height.
            try:
                found = [(pd.DataFrame({"Date": pd.to_datetime(answer["daily"]["time"]), **{value: answer["daily"][Climate_Values[value]] for value in values}}), float(answer["elevation"] if source == "ERA5" or answer.get("elevation") is not None else np.nan)) for answer in answers]
            except (KeyError, TypeError, ValueError):
                found = []
            if len(found) != len(part):
                raise Shared.Data_Error(f"Open-Meteo gave no climate data for the season {season}. {Kept_Note} Try again later.")
            for (lat, lon, file), (table, height) in zip(part, found):
                # ERA5 has no values for the last days before today, and a climate model can end before 2050.
                empty = table[table[list(values)].isna().any(axis = 1)]
                if len(empty) or len(table) != (end - start).days + 1:
                    raise Shared.Data_Error(f"Open-Meteo has no {name} data for {len(empty) or 'some'} {'day' if len(empty) == 1 else 'days'} of season {season}." + (f" They start on {empty['Date'].min().day} {empty['Date'].min():%B %Y}." if len(empty) else "") + f" Leave this season out. {Kept_Note}")
                for position, (column, value) in enumerate(zip(columns[:4], [season, lat, lon, height])):
                    table.insert(position, column, value)
                # The file of a node and season gets its name only when it is whole.
                try:
                    os.makedirs(Climate_Folder, exist_ok = True)
                    table.to_csv(file + ".part", index = False, date_format = "%Y-%m-%d")
                    os.replace(file + ".part", file)
                except OSError as error:
                    raise Shared.Data_Error(f"The climate data could not be saved in {Climate_Folder} ({error.strerror or error}). {Disk_Advice}")
                tables.append(table)
            done += len(part)
    task.report(f"The {name} climate data are ready", 1)
    values = columns + (Wind_Values if wind and source == "ERA5" else [])
    return pd.concat([table[values] for table in tables], ignore_index = True).sort_values(["Season", "Node_Lat", "Node_Lon", "Date"], ignore_index = True)

# -----------------------------------------------------------------------------
# Glacier mask.
# -----------------------------------------------------------------------------
# Download the land ice mask of ITS_LIVE for a box, and save it as a GeoTIFF with 1 on glacier ice and 0 elsewhere, in the coordinate system and the cells of 120 m of ITS_LIVE.
# Returns the path of the file. The mask of a region is a small file, which is downloaded whole and kept.
def download_glacier_mask(west, south, east, north, task):
    check_box(west, south, east, north)
    file = os.path.join(Ice_Folder, f"Glacier Mask {box_name(west, south, east, north)}.tif")
    if os.path.isfile(file):
        return file
    regions = [region for region, (place, left, bottom, right, top) in Ice_Regions.items() if west < right and east > left and south < top and north > bottom]
    masks = []
    for k, region in enumerate(regions):
        name = os.path.basename(Ice_Address.format(region))
        if not download_file(Ice_Address.format(region), os.path.join(Ice_Folder, name), task, f"Downloading the glacier mask of {Ice_Regions[region][0]}", k / len(regions), 1 / len(regions)):
            continue
        try:
            with rasterio.open(os.path.join(Ice_Folder, name)) as src:
                # Columns and rows of the file that the box covers. The box around a region in degrees is wider than its file, so the box can lie beside the file.
                box = transform_bounds("EPSG:4326", src.crs, west, south, east, north)
                if not np.all(np.isfinite(box)):
                    continue
                (left, bottom), (right, top) = ~src.transform * box[:2], ~src.transform * box[2:]
                left, top, right, bottom = int(np.floor(left)), int(np.floor(top)), int(np.ceil(right)), int(np.ceil(bottom))
                if left >= src.width or top >= src.height or right <= 0 or bottom <= 0:
                    continue
                inside = Window(max(left, 0), max(top, 0), min(right, src.width) - max(left, 0), min(bottom, src.height) - max(top, 0))
                if (right - left) * (bottom - top) > Most_Ice_Cells:
                    raise Shared.Data_Error(f"The area is too large for a glacier mask. It has {(right - left) * (bottom - top) / 1e6:,.0f} million cells of {src.transform.a:g} m. The most is {Most_Ice_Cells / 1e6:.0f} million. Use a smaller area, or upload mask data.")
                # The mask covers the whole box. The part of the box beside the file has no ice.
                ice = np.zeros((bottom - top, right - left), dtype = "uint8")
                ice[inside.row_off - top:inside.row_off - top + inside.height, inside.col_off - left:inside.col_off - left + inside.width] = src.read(1, window = inside) == 1
                masks.append([ice, src.crs, rasterio.windows.transform(Window(left, top, right - left, bottom - top), src.transform)])
        except rasterio.RasterioIOError:
            os.remove(os.path.join(Ice_Folder, name))
            raise Shared.Data_Error(f"The glacier mask {name} was damaged. It is removed. Start the download again.")
    if not masks:
        raise Shared.Data_Error(f"ITS_LIVE has no glacier mask for this area: longitude {west:.2f} to {east:.2f}, latitude {south:.2f} to {north:.2f}. Its masks cover these regions: {', '.join(place for place, *box in Ice_Regions.values())}. Upload mask data, or use no mask.")
    # Where the files of two regions overlap, each has the glaciers of its own region. The file with the most ice in the box gives the cells, and the ice of the other files is drawn on them.
    masks.sort(key = lambda mask: -int(mask[0].sum()))
    ice, crs, transform = masks[0]
    for other, other_crs, other_transform in masks[1:]:
        drawn = np.zeros(ice.shape, dtype = "uint8")
        reproject(other, drawn, src_transform = other_transform, src_crs = other_crs, dst_transform = transform, dst_crs = crs, resampling = Resampling.nearest)
        ice = np.maximum(ice, drawn)
    if not ice.any():
        raise Shared.Data_Error(f"The ITS_LIVE mask has no glacier ice in this area: longitude {west:.2f} to {east:.2f}, latitude {south:.2f} to {north:.2f}. Upload mask data, or use no mask.")
    # The file gets its name only when it is whole.
    try:
        with rasterio.open(file + ".part", "w", driver = "GTiff", height = ice.shape[0], width = ice.shape[1], count = 1, dtype = "uint8", crs = crs, transform = transform, compress = "deflate") as dst:
            dst.write(ice, 1)
            dst.set_band_description(1, "Glacier ice (1)")
        os.replace(file + ".part", file)
    except (OSError, rasterio.errors.RasterioError) as error:
        raise Shared.Data_Error(f"The glacier mask could not be saved in {Ice_Folder} ({getattr(error, 'strerror', None) or error}). {Disk_Advice}")
    return file
