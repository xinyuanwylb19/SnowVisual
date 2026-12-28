# SnowVisual: Web App

This repository hosts the browser-based SnowVisual. It shows snow surveys by ground-penetrating radar (GPR), builds models of snow water equivalent (SWE), makes SWE maps and predicts future SWE.

Open it here: https://xinyuanwylb19.github.io/SnowVisual/

## How it works

* Python runs in the browser through **Pyodide**. The calculations are those of the desktop app SnowVisual 1.0.0.
* There is no server. The files that you choose stay on your computer.
* The first visit loads about 66 MB. Later visits are faster.
* A computer with a current Chrome, Edge or Firefox works best. Models and maps need memory, so a phone is good for a look only.

## Tabs

* **GPR View** shows a GPR survey on a map, with its profile, statistics and lines.
* **Model Development** builds an SWE model in five steps: surveys, terrain, climate, model and maps.
* **Map View** shows SWE maps of one year or many.
* **Future Prediction** predicts the SWE of a warmer or wetter climate.
* **Team** names the team and the data sources.

## Data and file formats

* **GPR data**: a csv table with one row for each point. It needs longitude and latitude, or east and north in metres. Models need SWE in m w.e.
* **SWE maps**: GeoTIFF files (.tif) on one grid, with SWE in m w.e. and the year in the file name, such as `SWE 2024.tif`.
* **Model folder**: the folder that step 5 of Model Development writes. The page and the desktop app open the same folders.
* **Study area**: a polygon shapefile. Choose its .shp, .shx, .dbf and .prj files together.

This repository holds no GPR data and no SWE maps.

## Files

* `index.html`, `css/` and `js/`: the page.
* `runtime/`: the Python code.
* `assets/`: the pictures.

To run the page on your own computer, start `python -m http.server` in this folder and open http://localhost:8000.
