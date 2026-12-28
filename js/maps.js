// Created on Dec 27, 2026, Author: Xinyuan Wei.
// The Map View tab: the SWE maps of a folder, one at a time or in turn, with statistics, the SWE of a clicked cell in each year, and the GPR points of GPR View.
// Python reads the maps and works out their statistics (runtime/Map_Tab.py). The page draws them.
"use strict";

const Map_View = (() => {
    // ------------------------------------------------------------------------
    // Parameters.
    // ------------------------------------------------------------------------
    const Guide = "Upload map data with the button on the left.\n\nChoose a folder with one SWE map or many.\nEach map is a GeoTIFF file (.tif), with SWE in m w.e.\nAll maps need the same grid.\nIts coordinate system is in metres, such as UTM.\nThe year comes from the file name, as in SWE 2024.tif.";
    const Empty_Hint = "Upload map data to start.", Map_Subfolder = "SWE_Map";
    // Milliseconds between maps when the maps play, the smallest width of a color range (m w.e.), and the most GPR points that are drawn at one time.
    const Play_Interval = 900, Least_Range = 0.1, Most_Points = 10000;
    // The widths in pixels of a GPR point and of its white rim, which tells it from a map of the same colors.
    const Dot_Size = 3.4, Rim_Size = 5.6;
    // The axis of the maps in the chart of all maps is at least this many years, or maps, wide.
    const Least_Years = 5;
    // Pixels that a turned label of that axis needs, and those beside the plot.
    const Label_Room = 16, Side_Room = 72;
    // The statistics in the Statistics card: two of them in each row, under short names.
    const Card_Rows = [[["Mean", "Mean"], ["Median", "Median"]], [["Lowest", "Lowest"], ["Highest", "Highest"]], [["10th pct.", "Low"], ["90th pct.", "High"]], [["Std. dev.", "Deviation"], ["Cells", "Cells"]], [["Area", "Area"], ["Volume", "Volume"]]];

    // The maps with their folder in the memory of the browser, the clicked cell, the points of GPR View, and whether the user wants them on the map. The color range of SWE and that of the difference stay as the user has set them.
    let data = null, opened = null, cell = null, points = null, wanted = true, ranges = [], timer = null, job = null, turn = 0, hint = Empty_Hint, note = "";
    let canvas, points_layer, frame, range, tabs, means_chart, cell_chart, histogram;

    // ------------------------------------------------------------------------
    // Numbers of the maps.
    // ------------------------------------------------------------------------
    const shown = () => Number($("maps-slider").value);
    const differs = () => $("maps-kind").value === "1";
    const layer = (k) => data.Values.subarray(k * data.Size, (k + 1) * data.Size);
    const colors = () => (differs() ? Difference_Colors : Swe_Colors);
    const bar_title = () => (differs() ? "Difference from the mean (m w.e.)" : "SWE (m w.e.)");
    // The words for all maps in a hint on the clicked cell: in each year, in each map, or nothing for one map alone.
    const each = () => (data.Labels.length === 1 ? "" : data.Years ? " in each year" : " in each map");
    // Name of a map in a title, such as SWE map 2024, and in a readout, such as SWE 2024. A map without a year has its file name.
    const map_name = (k, word = "SWE map ") => (data.Years ? `${word}${data.Labels[k]}` : data.Titles[k]);
    // The number of the mapped cell at a cell of the grid, or -1.
    const mapped = (number) => (number >= 0 ? data.Lookup[number] : -1);
    // A number of the statistics as text. A small area gets three decimals, and a small water volume is given in Mt or kt.
    function statistic_text(key, value, unit = " m w.e.") {
        if (key === "Cells") return comma(value);
        if (key === "Area") return `${value >= 1 ? comma(value, 1) : value.toFixed(3)} km²`;
        if (key === "Volume") return Math.abs(value) >= 1 ? `${value.toFixed(2)} Gt` : Math.abs(value) >= 1e-3 ? `${comma(value * 1e3, 1)} Mt` : `${comma(value * 1e6, 1)} kt`;
        return value.toFixed(2) + unit;
    }

    // ------------------------------------------------------------------------
    // Map data.
    // ------------------------------------------------------------------------
    // Files that the user has chosen: a folder, some maps, or a zip file. Of a folder, only the maps in it are read, or those in its subfolder for maps, as in a model folder.
    function open_files(files) {
        const zip = files.find((file) => /\.zip$/i.test(file.name)), maps = files.filter((file) => /\.tiff?$/i.test(file.name)), place = (file) => file.webkitRelativePath.split("/");
        const folder = files[0].webkitRelativePath ? place(files[0])[0] : "";
        let chosen = zip ? [zip] : maps;
        if (folder) {
            const inner = maps.filter((file) => place(file).length === 3 && place(file)[1] === Map_Subfolder);
            chosen = inner.length ? inner : maps.filter((file) => place(file).length === 2);
        }
        if (!chosen.length) return show_message(`No SWE maps were found${folder ? ` in ${folder}` : ""}. A SWE map is a GeoTIFF file, such as SWE 2024.tif.`);
        const placed = Engine.place(chosen), root = placed[0][0].split("/").slice(0, 4).join("/");
        return open({ name: folder || (chosen.length === 1 ? chosen[0].name : count(chosen.length, "map file")), path: folder ? `${root}/${folder}` : root, files: placed, zip: zip ? placed[0][0] : null, root });
    }
    // Read a folder in the memory of the browser. Model Development opens its maps with this too. A reading that is still on its way is given up.
    // Quietly, the maps of a folder that was written again are read without a word, unless another reading is on its way.
    async function open({ name, path, files = [], zip = null, root = null, quiet = false }) {
        if (job && quiet) return;
        if (job) job.stop();
        const mine = ++turn, run = (step, values, given) => {
            job = Engine.run(step, values, { files: given, note: (text, share) => { if (mine === turn) show_reading(/^(Starting|Reading)/.test(text) ? `Reading the maps in ${name}` : text, share); } });
            set_buttons();
            return job.end;
        };
        let end = zip ? await run("unzip", [zip, [".tif", ".tiff"]], files) : null;
        if (mine === turn && (!end || end.End === "Done")) end = await run("map_open", [end ? end.Answer : path], end ? [] : files);
        if (root) Engine.forget([root]);
        if (mine !== turn) return;
        job = null;
        end_reading();
        if (end.End === "Failed") show_message(`The maps in ${name} could not be read.\n\n${end.Text}`);
        else if (end.End === "Done") {
            opened = path;
            show_data(end.Answer, name, quiet);
        }
    }
    function show_reading(text, share) {
        set_progress($("maps-bar"), share);
        $("maps-note").textContent = `${text}.`;
        $("maps-note").hidden = false;
        if (!data) canvas.set_guide(`${text}.`);
    }
    function end_reading() {
        set_progress($("maps-bar"), null);
        $("maps-note").textContent = note ? `${note}.` : "";
        $("maps-note").hidden = !note;
        if (!data) canvas.set_guide(Guide);
        set_buttons();
    }
    // While a folder is being read, the first button stops the reading.
    function set_buttons() {
        $("maps-upload").textContent = job ? "Stop" : "Upload Map Data";
        $("maps-files").disabled = Boolean(job);
        $("maps-remove").disabled = !data;
    }
    function stop_reading() {
        job.stop();
        $("maps-note").textContent = "Stopping.";
    }
    function remove_data() {
        if (job) job.stop();
        job = null;
        turn++;
        Engine.run("map_remove");
        show_empty();
    }

    // ------------------------------------------------------------------------
    // The tab without maps, and with the maps of a new folder.
    // ------------------------------------------------------------------------
    function show_empty() {
        data = opened = cell = null;
        ranges = [];
        if (timer) play();
        [hint, note] = [Empty_Hint, ""];
        canvas.set_cells(null);
        canvas.set_guide(Guide);
        frame.hide();
        $("maps-side").hidden = true;
        for (const chart of [means_chart, cell_chart, histogram]) chart.clear();
        $("maps-file").textContent = "No map data.";
        for (const id of ["maps-name", "maps-first", "maps-last"]) $(id).textContent = "";
        $("maps-name").title = "";
        $("maps-slider").max = $("maps-slider").value = 0;
        $("maps-kind").value = "0";
        range.centered = false;
        range.set([0, 0], [0, 0], 0.5);
        write_guide($("maps-statistics"), "The statistics of the shown map.");
        write_guide($("maps-cell"), "The SWE of the clicked cell.");
        set_cards(false);
        end_reading();
        read_points(Gpr_View.data);
        Page.set_notes("maps", hint, note);
    }
    function set_cards(on) {
        for (const id of ["maps-card", "maps-statistics-card", "maps-cell-card", "maps-gpr-card"]) $(id).classList.toggle("off", !on);
        for (const part of $("maps-card").querySelectorAll("select, input, button")) part.disabled = !on;
    }
    function show_data(answer, name, quiet) {
        data = answer;
        cell = null;
        data.Size = data.Cells.length;
        data.Lookup = number_cells(data.Place, data.Cells);
        const { Labels: labels, Years: years } = data, size = labels.length, slider = $("maps-slider");
        set_cards(true);
        $("maps-side").hidden = false;
        hint = `Move over the map to read SWE. Click a cell to see its SWE${each()}.`;
        note = `${count(size, "SWE map")}${years && size > 1 ? ` (${labels[0]} to ${labels[size - 1]})` : size === 1 ? ` (${labels[0]})` : ""}`;
        $("maps-file").textContent = name;
        end_reading();
        $("maps-name").classList.toggle("long", !years);
        $("maps-last").textContent = years ? labels[size - 1] : "";
        $("maps-years-tab").textContent = years ? "Years" : "Maps";
        slider.max = size - 1;
        slider.value = 0;
        if (size === 1 && timer) play();
        $("maps-kind").value = "0";
        for (const id of ["maps-play", "maps-slider", "maps-kind"]) $(id).disabled = size === 1;
        ranges = data.Ranges.map((limits) => [...limits]);
        fill_range();
        frame.hide();
        canvas.show_extent(data.Place.Extent);
        fill_table($("maps-table"), ["Map", ...Object.values(data.Statistic_Names).map((text) => text.replace(" ", "\n"))], labels.map((label, k) => [data.Names[k], ...Object.keys(data.Statistic_Names).map((key) => statistic_text(key, data.Statistics[key][k], ""))]), { pick: choose_map, chosen: 0 });
        if (points && data.Gpr && data.Gpr.Cell.length === points.SWE.length) take_points(data.Gpr);
        else if (points) locate_points();
        show_map();
        Page.set_notes("maps", hint, note);
        if (data.Remarks.length && !quiet) show_message(`The maps in ${name} are open. Notes on the files:\n\n${data.Remarks.join("\n\n")}`);
    }

    // ------------------------------------------------------------------------
    // The map.
    // ------------------------------------------------------------------------
    function choose_map(k) {
        $("maps-slider").value = k;
        show_map();
    }
    // Change the map in all parts of the tab: the name, the map, the statistics, the clicked cell, the table and the charts.
    function show_map() {
        if (!data) return;
        const k = shown(), { Labels: labels, Years: years } = data;
        $("maps-name").textContent = years ? labels[k] : data.Titles[k];
        $("maps-name").title = years ? "" : labels[k];
        $("maps-first").textContent = years ? labels[0] : `Map ${k + 1} of ${labels.length}`;
        draw_map();
        write_pairs($("maps-statistics"), years ? `SWE map ${labels[k]}` : labels[k], Card_Rows.map((row) => row.map(([name, key]) => [name, statistic_text(key, data.Statistics[key][k])])));
        write_cell();
        draw_plots();
    }
    // Draw the shown map: its SWE, or its difference from the mean of all maps. The view stays as it is.
    function draw_map() {
        const k = shown(), values = differs() ? layer(k).map((value, number) => value - data.Mean_Map[number]) : layer(k), [low, high] = range.values;
        canvas.set_cells(data.Place, values, colors(), low, high, $("maps-opacity").value / 100);
        canvas.set_bar(colors(), low, high, bar_title());
        canvas.set_text(map_name(k));
    }
    // The color range of what the map shows. SWE has a range from zero up, and the range of the difference has zero in its middle. The GPR points and the histogram have the colors of the map.
    function fill_range() {
        const kind = Number($("maps-kind").value);
        range.centered = kind === 1;
        range.set(ranges[kind], data.Ranges[kind], data.Steps[kind], "Back to the range of the maps.");
    }
    function change_range() {
        ranges[Number($("maps-kind").value)] = range.values;
        color_map();
    }
    function color_map() {
        draw_map();
        points_layer.redraw();
        draw_plots();
    }
    function change_opacity() {
        $("maps-opacity-text").textContent = `${$("maps-opacity").value} %`;
        canvas.set_opacity($("maps-opacity").value / 100);
    }
    function read_map(lon, lat) {
        const k = shown(), at = cell_at(data.Place, lon, lat), number = mapped(at.Cell), value = number >= 0 ? layer(k)[number] : NaN;
        let text = isFinite(value) ? `${map_name(k, "SWE ")}: ${value.toFixed(2)} m w.e.` : "Not mapped";
        if (isFinite(value) && differs()) text += ` (${signed(value - data.Mean_Map[number], 2)} from the mean of all maps)`;
        Page.say("maps", [place_text(lon, lat), at.East === undefined ? "" : `E ${comma(at.East)} m, N ${comma(at.North)} m`, text]);
    }
    // Choose the clicked cell: the map marks it, and its SWE stands in the Clicked cell card and in the chart of all maps.
    function click_map(lon, lat) {
        const at = cell_at(data.Place, lon, lat), { Place: place } = data;
        if (at.Cell < 0) return;
        const [middle_lon, middle_lat] = cell_middle(place, at.Row, at.Col, lon, lat);
        cell = { Cell: at.Cell, East: place.Left + (at.Col + 0.5) * place.Wide, North: place.Top - (at.Row + 0.5) * place.High, Place: place_text(middle_lon, middle_lat) };
        frame.show(middle_lon, middle_lat, Math.min(place.Wide, place.High));
        write_cell();
        Page.show_card($("maps-cell-card"));
        draw_plots();
    }

    // ------------------------------------------------------------------------
    // GPR points.
    // ------------------------------------------------------------------------
    // Take the points of the table of GPR View. A table without SWE has nothing to compare with the maps.
    function read_points(gpr) {
        points = gpr && "SWE" in gpr.Values ? { Year: gpr.Year, SWE: gpr.Values.SWE, World_X: gpr.World_X, World_Y: gpr.World_Y, Cell: null, Note: `${gpr.Name}: ${count(gpr.Values.SWE.length, "GPR point")} with SWE${gpr.Year ? `, surveyed in ${gpr.Year}` : ""}.` } : null;
        $("maps-gpr-note").textContent = points ? points.Note : gpr ? `${gpr.Name} has no SWE. Its points are not shown.` : "Upload GPR data in GPR View first.";
        $("maps-gpr").disabled = !points;
        $("maps-gpr").checked = Boolean(points) && wanted;
        if (points && data) locate_points();
        show_points();
    }
    // Python finds the map cell of each GPR point. The card says how many of the points are on the grid of the maps.
    async function locate_points() {
        const mine = points, end = await Engine.run("map_points").end;
        if (mine === points && data && end.End === "Done" && end.Answer && end.Answer.Cell.length === points.SWE.length) {
            take_points(end.Answer);
            show_points();
        }
    }
    function take_points(found) {
        points.Cell = found.Cell;
        $("maps-gpr-note").textContent = points.Note + (found.Inside === points.SWE.length ? "" : found.Inside ? ` ${comma(found.Inside)} of them are on the map grid.` : " None of them are on the map grid.");
    }
    const have_points = () => Boolean(data && points && points.Cell && $("maps-gpr").checked);
    function show_points() {
        points_layer.redraw();
        if (data) { write_cell(); draw_plots(); }
    }
    // The GPR points of the view in the colors of the map: their SWE, or its difference from the mean of all maps in their cells.
    function draw_points(context, view) {
        if (!have_points()) return;
        const { World_X, World_Y, SWE, Cell } = points, difference = differs(), [low, high] = range.values, seen = [];
        for (let k = 0; k < SWE.length; k++) {
            const x = World_X[k] * view.Scale - view.Left, y = World_Y[k] * view.Scale - view.Top;
            if (!(x >= 0 && y >= 0 && x < view.Width && y < view.Height)) continue;
            const number = mapped(Cell[k]), value = difference ? (number >= 0 ? SWE[k] - data.Mean_Map[number] : NaN) : SWE[k];
            if (isFinite(value)) seen.push([x, y, color_step(value, low, high)]);
        }
        const drawn = seen.filter((place, k) => k % Math.max(Math.ceil(seen.length / Most_Points), 1) === 0), dot = ([x, y], size) => { context.beginPath(); context.arc(x, y, size / 2, 0, 2 * Math.PI); context.fill(); };
        context.fillStyle = "#ffffff";
        for (const place of drawn) dot(place, Rim_Size);
        for (const place of drawn) { context.fillStyle = color_text(colors(), place[2]); dot(place, Dot_Size); }
    }
    // Mean SWE of the GPR points in the clicked cell, and their number, while the GPR points are shown. Null when the cell has none.
    function cell_points() {
        if (!cell || !have_points()) return null;
        let sum = 0, size = 0;
        for (let k = 0; k < points.Cell.length; k++) if (points.Cell[k] === cell.Cell && isFinite(points.SWE[k])) { sum += points.SWE[k]; size++; }
        return size ? { Mean: sum / size, Points: size } : null;
    }

    // ------------------------------------------------------------------------
    // Clicked cell.
    // ------------------------------------------------------------------------
    // SWE of the clicked cell in each map.
    const cell_values = () => { const number = mapped(cell.Cell); return data.Labels.map((label, k) => (number >= 0 ? layer(k)[number] : NaN)); };
    function write_cell() {
        if (!cell) return write_guide($("maps-cell"), `Click a cell on the map to see its SWE${each()}.`);
        const values = cell_values(), found = values.filter(isFinite), k = shown(), swe = (value) => `${value.toFixed(2)} m w.e.`;
        const rows = [[["East, north", `${comma(cell.East)} m, ${comma(cell.North)} m`]], [[data.Years ? `SWE ${data.Labels[k]}` : "SWE of this map", isFinite(values[k]) ? swe(values[k]) : "Not mapped"]]];
        if (values.length > 1 && found.length) {
            const named = (value) => `${swe(value)} (${data.Names[values.indexOf(value)]})`;
            rows.push([["Mean of all maps", swe(found.reduce((sum, value) => sum + value, 0) / found.length)]], [["Lowest", named(Math.min(...found))]], [["Highest", named(Math.max(...found))]]);
        }
        const gpr = cell_points();
        if (gpr) rows.push([[`GPR mean ${points.Year || ""}`.trim(), `${swe(gpr.Mean)} (${count(gpr.Points, "point")})`]]);
        write_pairs($("maps-cell"), cell.Place, rows);
    }

    // ------------------------------------------------------------------------
    // Charts and table of all maps.
    // ------------------------------------------------------------------------
    function draw_plots() {
        if (!data) return;
        if (tabs.shown === "maps-years-page") draw_years();
        else if (tabs.shown === "maps-histogram-page") draw_histogram();
        else choose_row($("maps-table"), shown());
    }
    // Mean SWE of the mapped area in each map, and the SWE of the clicked cell. Maps with years stand at their years, and maps without years side by side under their file names.
    function draw_years() {
        const { Labels: labels, Years: years } = data, k = shown(), places = years ? [...years] : labels.map((label, number) => number), means = Array.from(data.Statistics.Mean), names = years ? labels : data.Names.map(safe);
        const gpr = years && points && points.Year ? cell_points() : null, labeled = gpr ? [...new Set([...places, points.Year])].sort((a, b) => a - b) : places, first = labeled[0], last = labeled[labeled.length - 1];
        // The turned labels need some room each, so a narrow chart labels only the years that end in an even number, in 0 or 5, or in 0. An axis has twenty labels at most.
        const needed = (last - first) / Math.min(...labeled.slice(1).map((place, number) => place - labeled[number]), Infinity) + 1, room = Math.max(0.6, (Least_Years - (last - first) - 1) / 2 + 0.6);
        const x_axis = (width, more) => {
            const most = Math.min(Math.max(Math.floor((width - Side_Room) / Label_Room), 1), 20), step = [1, 2, 5, 10, 20, 50].find((size) => needed <= most * size) || 100;
            let ticks = labeled.filter((place) => place % step === 0);
            if (!years) ticks = places.filter((place) => place % Math.ceil(places.length / most) === 0);
            else if (!ticks.length) ticks = labeled.filter((place, number) => number % step === 0);
            return make_axis("", { range: [first - room, last + room], tickvals: ticks, ticktext: years ? ticks.map(String) : ticks.map((place) => names[place]), tickangle: -90, showgrid: false, fixedrange: true, ...more });
        };
        const y_axis = (low, high) => make_axis("SWE (m w.e.)", { range: [low, high > low ? high : 0.1], fixedrange: true, zeroline: low < 0, zerolinecolor: Rock, automargin: false });
        const shapes = [{ type: "rect", x0: places[k] - 0.5, x1: places[k] + 0.5, y0: 0, y1: 1, xref: "x", yref: "paper", fillcolor: "#e4ecf6", line: { width: 0 }, layer: "below" }], look = { shapes, hovermode: "x", dragmode: false };
        const bars = { type: "bar", x: places, y: means, width: 0.7, marker: { color: places.map((place, number) => (number === k ? Rock : Sky)) }, customdata: names, hovertemplate: "<b>%{y:.2f} m w.e.</b><br>%{customdata}<extra></extra>" };
        means_chart.draw((width) => ({ traces: [bars], layout: make_layout("Mean SWE of the mapped area", { ...look, xaxis: x_axis(width, { showticklabels: false, ticks: "" }), yaxis: y_axis(Math.min(...means, 0) * 1.15, Math.max(...means, 0) * 1.15), margin: { l: 58, r: 14, t: 30, b: 10 } }), fixed: true }));
        // The years stand below the lower chart, also before a cell is clicked.
        if (!cell) return cell_chart.draw((width) => { const chart = text_chart("SWE of the clicked cell", `Click a cell on the map\nto see its SWE${each()}.`); return { ...chart, layout: { ...chart.layout, ...look, xaxis: x_axis(width) } }; });
        const values = cell_values(), found = values.filter(isFinite), low = Math.min(...found, 0), high = Math.max(...found, gpr ? gpr.Mean : 0, 0.1);
        const traces = [{ type: "scatter", mode: "lines+markers", x: places, y: values.map((value) => (isFinite(value) ? value : null)), name: "Map", line: { color: Sky, width: 2 }, marker: { color: Sky, size: 8 }, customdata: names, hovertemplate: "<b>%{y:.2f} m w.e.</b><br>%{customdata}<extra></extra>" }];
        if (gpr) traces.push({ type: "scatter", mode: "markers", x: [points.Year], y: [gpr.Mean], name: "GPR mean", marker: { color: Rock, size: 11, symbol: "diamond", line: { color: "#ffffff", width: 1.5 } }, hovertemplate: `<b>%{y:.2f} m w.e.</b><br>GPR mean ${points.Year}<extra></extra>` });
        cell_chart.draw((width) => ({ traces, layout: make_layout(`SWE at ${cell.Place}${found.length ? "" : ", not mapped"}`, { ...look, showlegend: Boolean(gpr), xaxis: x_axis(width), yaxis: y_axis(low * 1.15, high * 1.15) }), fixed: true }));
    }
    // Histogram of what the map shows, as shares of its mapped area, with the mean and the median. The axes are the same for all maps of the folder.
    function draw_histogram() {
        const k = shown(), found = data.Histograms[Number($("maps-kind").value)], bars = found.Edges.length - 1, [low, high] = range.values, text = (value) => `${differs() ? signed(value, 2) : value.toFixed(2)} m w.e.`;
        const chart = histogram_chart({ title: safe(map_name(k)), edges: Array.from(found.Edges), shares: Array.from(found.Shares.subarray(k * bars, (k + 1) * bars)), colors: colors(), low, high, mean: [found.Mean[k], `Mean ${text(found.Mean[k])}`], median: [found.Median[k], `Median ${text(found.Median[k])}`], axis: bar_title(), unit: "m w.e.", share_axis: "Share of the mapped area (%)", top: 1.06 * found.Shares.reduce((most, share) => Math.max(most, share), 0), places: 2 });
        histogram.draw(() => chart);
    }

    // ------------------------------------------------------------------------
    // Play the maps in turn.
    // ------------------------------------------------------------------------
    function play() {
        if (timer) clearInterval(timer);
        timer = timer || !data ? null : setInterval(() => choose_map((shown() + 1) % data.Labels.length), Play_Interval);
        $("maps-play").textContent = timer ? "Pause" : "Play";
    }

    // ------------------------------------------------------------------------
    // Start.
    // ------------------------------------------------------------------------
    function start() {
        canvas = new Map_Canvas($("maps-map"));
        points_layer = canvas.add_layer(draw_points);
        frame = canvas.make_frame();
        Object.assign(canvas, { moved: read_map, left: () => Page.say("maps", hint), clicked: click_map });
        [means_chart, cell_chart, histogram] = [["maps-means", "Mean SWE"], ["maps-cells", "SWE of the clicked cell"], ["maps-histogram", "Histogram"]].map(([id, name]) => new Chart($(id), name));
        const pick = (point) => { const places = data.Years || data.Labels.map((label, k) => k), k = places.indexOf(point.x); if (k >= 0) choose_map(k); };
        means_chart.picked = cell_chart.picked = pick;
        range = make_range($("maps-range"), change_range);
        range.least = Least_Range;
        tabs = make_tabs($("maps-tabs"), () => { if (tabs) draw_plots(); });
        Map_Canvas.fill_base_list($("maps-base"));
        $("maps-upload").addEventListener("click", () => (job ? stop_reading() : choose_files({ folder: true }, open_files)));
        $("maps-files").addEventListener("click", () => choose_files({ accept: ".tif,.tiff,.zip", multiple: true }, open_files));
        $("maps-remove").addEventListener("click", remove_data);
        $("maps-play").addEventListener("click", play);
        $("maps-slider").addEventListener("input", show_map);
        $("maps-kind").addEventListener("change", () => { fill_range(); color_map(); });
        $("maps-opacity").addEventListener("input", change_opacity);
        $("maps-gpr").addEventListener("change", () => { wanted = $("maps-gpr").checked; show_points(); });
        $("maps-save").addEventListener("click", () => save_file("SWE Map Statistics.csv", data.Table, "text/csv"));
        Gpr_View.listen(read_points);
        // Playing stops when another tab is chosen, where the maps would play unseen.
        Page.listen((tab) => { if (tab !== "maps" && timer) play(); });
        show_empty();
    }
    return { start, open, open_files, get path() { return opened; } };
})();
