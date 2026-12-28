# Created on Dec 27, 2026, Author: Xinyuan Wei.
# The link between the page and the calculation files of SnowVisual. The worker (js/worker.js) calls run() with the name of a step and its values, and gives the answer to the page.
import gc
import os
import shutil
import traceback
import zipfile
import numpy as np
import Browser
import Shared
from Browser import sign
Browser.prepare()
import Gpr_Tab
import Map_Tab

# The steps that the page can call, by their names. Those of the model come later, since their libraries take longer to load.
Steps = {
    "gpr_crs": Gpr_Tab.find_crs, "gpr_columns": Gpr_Tab.find_columns, "gpr_open": Gpr_Tab.open_table, "gpr_remove": Gpr_Tab.remove_table,
    "map_open": Map_Tab.open_folder, "map_remove": Map_Tab.remove_maps, "map_points": Map_Tab.locate_points}
# The tabs that keep a model. They are made in load_models().
Tabs = {}
# The steps of Model Development that change the tab. Each of them gives back what the page shows after it. The others give back an answer of their own.
Model_Steps = ["upload_surveys", "add_view_survey", "change_date", "remove_survey", "change_crs", "change_grid", "upload_area", "remove_area", "make_terrain", "remove_terrain", "download_climate", "upload_climate", "remove_climate", "choose_factors", "fit_model", "download_mask", "upload_mask", "remove_mask", "make_maps", "apply_settings"]
Model_Questions = ["ask_elevation", "ask_climate", "ask_mask", "climate_layers", "zip_folder"]
Future_Steps = ["open_model", "remove_model", "predict", "make_curve", "ask_change", "save"]
# The most bytes that the files of a zip file can have together, so that a wrong file does not fill the memory.
Most_Bytes = 1.5e9

# -----------------------------------------------------------------------------
# Start.
# -----------------------------------------------------------------------------
# Load the tabs that need the model libraries. The tests and the maps of the model use these libraries, so they are loaded here once, and not in the middle of the first step.
def load_models():
    import scipy.ndimage
    import sklearn.ensemble
    import sklearn.neighbors
    import sklearn.neural_network
    import sklearn.pipeline
    import sklearn.preprocessing
    import sklearn.svm
    import xgboost
    import Future_Tab
    import Model_Tab
    Tabs["Model"], Tabs["Future"] = Model_Tab.Model_Tab(), Future_Tab.Future_Tab()
    for name in Model_Steps:
        Steps["model_" + name] = change_model(getattr(Tabs["Model"], name))
    for name in Model_Questions:
        Steps["model_" + name] = getattr(Tabs["Model"], name)
    Steps["model_view"] = change_model(lambda task: None)
    for name in Future_Steps:
        Steps["future_" + name] = getattr(Tabs["Future"], name)
# A step that changes Model Development, followed by what the page shows of it. A step that fails leaves the tab as it was, and the page keeps what it shows.
def change_model(step):
    def work(task, *values, **named):
        step(task, *values, **named)
        return Tabs["Model"].view()
    return work

# -----------------------------------------------------------------------------
# Run a step.
# -----------------------------------------------------------------------------
# Run a step, and tell how it ended: Done with its answer, Stopped, or Failed with a sentence for the user. An error that the step did not expect is printed too.
def run(name, values, named, send, asked):
    task = Shared.Task(send, asked)
    try:
        return {"End": "Done", "Answer": plain(Steps[name](task, *values, **named))}
    except Shared.Stopped:
        return {"End": "Stopped"}
    except Shared.Data_Error as error:
        return {"End": "Failed", "Text": str(error)}
    except MemoryError:
        traceback.print_exc()
        return {"End": "Failed", "Text": "The browser has no more memory for this step. Close other pages, reload this page, and use a smaller area or fewer years."}
    except Exception as error:
        traceback.print_exc()
        return {"End": "Failed", "Text": f"This step did not work ({type(error).__name__}: {error}). Check the data and try again."}
    finally:
        gc.collect()
# An answer with plain values and arrays, which the worker can give to the page. A number that is not finite stays so in an array, and is None elsewhere.
def plain(value):
    if isinstance(value, dict):
        return {str(key): plain(part) for key, part in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(part) for part in value]
    if isinstance(value, np.ndarray):
        # JavaScript has no plain whole numbers of 64 bits. None of the arrays of the tabs needs them.
        value = np.ascontiguousarray(value).ravel()
        return value.astype("int32") if value.dtype.kind in "iu" and value.dtype.itemsize == 8 else value.astype("uint8") if value.dtype == bool else value
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value

# -----------------------------------------------------------------------------
# Files of the user.
# -----------------------------------------------------------------------------
# Unpack a zip file next to itself, and give the folder that holds the wanted files: the first one from the top with a file that ends with one of the endings.
def unzip(task, file, endings):
    folder = os.path.splitext(file)[0]
    try:
        with zipfile.ZipFile(file) as source:
            parts = [part for part in source.infolist() if not part.is_dir() and not part.filename.startswith("__MACOSX")]
            if sum(part.file_size for part in parts) > Most_Bytes:
                raise Shared.Data_Error(f"The files in {os.path.basename(file)} are too large for a browser.")
            for k, part in enumerate(parts):
                task.check()
                task.report(f"Unpacking {os.path.basename(file)}", k / len(parts))
                source.extract(part, folder)
    except zipfile.BadZipFile:
        raise Shared.Data_Error(f"{os.path.basename(file)} is not a zip file.")
    finally:
        os.remove(file)
    for place, folders, names in os.walk(folder):
        if any(name.lower().endswith(tuple(ending.lower() for ending in endings)) for name in names):
            # The maps of a model folder stand in its subfolder for maps. The folder above it is the one to open.
            return place
    raise Shared.Data_Error(f"{os.path.basename(file)} has no {' or '.join(endings)}" + (" file." if endings[0].startswith(".") else ". Choose the zip file of a model folder."))
Steps["unzip"] = unzip
# Take files or folders of the user out of the memory.
def forget(task, paths):
    for path in paths:
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors = True)
        elif os.path.isfile(path):
            os.remove(path)
Steps["forget"] = forget
