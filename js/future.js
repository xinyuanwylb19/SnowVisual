// Created on Dec 27, 2026, Author: Xinyuan Wei.
// The Future Prediction tab: the SWE map of a model in a warmer or wetter climate, next to the SWE map of today, and the change that a climate model expects.
// Python works out the maps, the numbers and their texts (runtime/Future_Tab.py). The page draws them.
"use strict";

const Future_View = (() => {
    // ------------------------------------------------------------------------
    // Parameters.
    // ------------------------------------------------------------------------
    const Guide = "Upload model data with the button on the left.\n\nChoose a model folder. Model Development writes one in its last step.\nSet a warming and a change of precipitation. Then press Predict.\nThe SWE of that climate shows next to the SWE of today.\nA climate model can suggest the change.\nThe model only knows the climate of its survey years. Large changes are less sure.";
    const Empty_Hint = "Upload model data to start.", Model_Hint = "Move over the map to read SWE. Click a cell to mark it.";
    const Change_Guide = "It gives the change from the seasons above to this period. With fewer than 10 seasons, it takes 10 around them. The climate model follows strong warming (close to RCP8.5).";
    // The files of a model folder that the tab reads. The maps in it are not needed. A folder with none of them is no model folder.
    const Model_Files = ["SWE Model.json", "Model Settings.json", "Model Data.csv", "Terrain Factors.tif", "Daily Climate Data.csv", "Model Results.xlsx", "Glacier Mask.tif", "SWE Map Summary.csv"], Settings_File = "Model Settings.json";
    // The climate models of Open-Meteo with their places, and the future period that is offered first. They must agree with runtime/Online_Data.py.
    const Climate_Models = { MRI_AGCM3_2_S: "Japan, 20 km", EC_Earth3P_HR: "Europe, 29 km", MPI_ESM1_2_XR: "Germany, 51 km", CMCC_CM2_VHR4: "Italy, 30 km", FGOALS_f3_H: "China, 28 km", HiRAM_SIT_HR: "Taiwan, 25 km", NICAM16_8S: "Japan, 31 km" };
    const Default_Model = "MRI_AGCM3_2_S", Future_Period = [2040, 2049];
    const Warming_Limits = [-2, 8], Curve_Step = 1, Band_Width = 200, Season_Letters = 30;
    // The buttons that start a long step, each with its text, its progress bar and its note.
    const Steps = { upload: "Upload Model Data", predict: "Predict", change: "Get Climate Model Change" };

    // The model, the result that shows, the clicked cell, where the scenario of the boxes comes from, and the seconds of the last prediction and of its curve.
    let model = null, result = null, cell = null, source = null, times = null, change = { Text: Change_Guide, Tip: "" }, job = null, active = null, turn = 0, hint = Empty_Hint;
    let canvas, frame, bands, curve;

    // ------------------------------------------------------------------------
    // Long steps.
    // ------------------------------------------------------------------------
    // Run a step of Python. The button of the step reads Stop until the step ends, and the other buttons are off. The note under the button tells the progress.
    async function run(button, step, values, files = []) {
        active = button;
        job = Engine.run(step, values, { files, note: (text, share) => { $(`future-${button}-note`).textContent = text; set_progress($(`future-${button}-bar`), share); } });
        set_buttons();
        set_progress($(`future-${button}-bar`), -1);
        $(`future-${button}-note`).scrollIntoView({ block: "nearest" });
        const end = await job.end;
        set_progress($(`future-${button}-bar`), null);
        job = active = null;
        return end;
    }
    function stop() {
        job.stop();
        $(`future-${active}-note`).textContent = active === "change" ? "Stopping. A download that runs ends first." : "Stopping.";
    }
    // The buttons and the notes of the cards: the model folder, how long a prediction takes, and the change of the climate model.
    function set_buttons() {
        for (const [button, text] of Object.entries(Steps)) {
            $(`future-${button}`).textContent = active === button ? "Stop" : text;
            $(`future-${button}`).disabled = active ? active !== button : button !== "upload" && !model;
        }
        $("future-zip").disabled = Boolean(active);
        $("future-remove").disabled = Boolean(active) || !model;
        $("future-save").disabled = Boolean(active) || !result || !result.Scenario;
        if (!active && model && !model.Ahead) $("future-change").disabled = true;
    }
    function write_notes() {
        set_buttons();
        $("future-upload-note").textContent = model ? model.Name : "No model data.";
        $("future-change-note").textContent = !model || model.Ahead ? change.Text : `The climate models end in ${model.Future_Limits[1]}. The seasons of this model reach that year.`;
        $("future-change-note").title = change.Tip;
        const seconds = model ? model.Seconds * seasons().length : 0, about = (value) => `${Math.max(Math.round(value), 1)} s`;
        $("future-predict-note").textContent = !model ? "" : times ? `The last prediction took ${about(times[0])}${times[1] === null ? "." : `, and its curve ${about(times[1])}.`}` : `A prediction takes about ${seconds >= 1.5 ? about(seconds) : "a second"}. Its curve follows.`;
    }

    // ------------------------------------------------------------------------
    // Model folder.
    // ------------------------------------------------------------------------
    // Files that the user has chosen: a folder, or a zip file of it. Of a folder, only the files of a model are read.
    function open_files(files) {
        const zip = files[0].webkitRelativePath ? null : files.find((file) => /\.zip$/i.test(file.name)), folder = zip ? "" : (files[0].webkitRelativePath || "").split("/")[0];
        const chosen = zip ? [zip] : files.filter((file) => file.webkitRelativePath.split("/").length === 2 && Model_Files.includes(file.name));
        if (!chosen.length) return show_message(`${folder} is not a model folder. Choose a folder that step 5 of Model Development wrote.`);
        const placed = Engine.place(chosen), root = placed[0][0].split("/").slice(0, 4).join("/");
        return open({ name: folder || zip.name.replace(/\.zip$/i, ""), path: `${root}/${folder}`, files: placed, zip: zip ? placed[0][0] : null, root });
    }
    // Open a model folder in the memory of the browser. Model Development opens its model with this too. A step that still runs is stopped first.
    async function open({ name, path, files = [], zip = null, root = null }) {
        const mine = ++turn;
        if (job) { job.stop(); await job.end; await null; }
        let end = zip ? await run("upload", "unzip", [zip, [Settings_File]], files) : null;
        if (mine === turn && (!end || end.End === "Done")) end = await run("upload", "future_open_model", [end ? end.Answer : path], end ? [] : files);
        if (root) Engine.forget([root]);
        if (mine !== turn) return;
        if (end.End === "Done") show_model({ ...end.Answer, Path: path }, name);
        else write_notes();
        if (end.End === "Failed") show_message(end.Text);
    }
    function remove_data() {
        if (job || !model) return;
        Engine.run("future_remove_model");
        show_empty();
    }

    // ------------------------------------------------------------------------
    // The tab without a model, and with a new one.
    // ------------------------------------------------------------------------
    function show_empty() {
        model = result = cell = source = times = null;
        change = { Text: Change_Guide, Tip: "" };
        for (const [id, value] of [["future-warming", 0], ["future-precip", 0]]) set_scenario(id, value);
        for (const id of ["future-first", "future-last"]) $(id).replaceChildren();
        $("future-model").value = Default_Model;
        set_future(Future_Period, Future_Period);
        $("future-rows").replaceChildren();
        $("future-remarks").textContent = "";
        set_cards(false);
        canvas.set_cells(null);
        canvas.set_guide(Guide);
        frame.hide();
        for (const chart of [bands, curve]) chart.clear();
        $("future-side").hidden = $("future-verdicts").hidden = true;
        write_notes();
        hint = Empty_Hint;
        Page.set_notes("future", hint, "");
    }
    function set_cards(on) {
        for (const id of ["future-scenario-card", "future-change-card"]) {
            $(id).classList.toggle("off", !on);
            for (const part of $(id).querySelectorAll("select, input")) part.disabled = !on;
        }
    }
    function set_future(limits, period) {
        [["future-from", period[0]], ["future-to", period[1]]].forEach(([id, year]) => Object.assign($(id), { min: limits[0], max: limits[1], value: Math.min(Math.max(year, limits[0]), limits[1]) }));
    }
    function show_model(answer, name) {
        model = answer;
        Object.assign(model, { Name: name, Lookup: number_cells(model.Place, model.Cells) });
        model.Note = model.Note.replace(/^[^:]*/, name);
        result = model.Result;
        cell = source = times = null;
        change = { Text: Change_Guide, Tip: "" };
        write_pairs($("future-rows"), "", model.Rows.map((row) => [row]));
        $("future-remarks").textContent = model.Remarks;
        const years = model.Seasons.map((year) => [year, year]);
        fill_list($("future-first"), years, model.Seasons[0]);
        fill_list($("future-last"), years, model.Seasons[model.Seasons.length - 1]);
        set_future(model.Future_Limits, Future_Period);
        set_cards(true);
        $("future-side").hidden = $("future-verdicts").hidden = false;
        $("future-view").value = "Today";
        $("future-view").disabled = true;
        canvas.show_extent(model.Place.Extent);
        show_result();
        write_notes();
        hint = Model_Hint;
        Page.set_notes("future", hint, model.Note);
    }
    // The seasons that are chosen now.
    const seasons = () => model.Seasons.filter((year) => year >= Number($("future-first").value) && year <= Number($("future-last").value));
    // The first season is not after the last one: the list that was not changed follows the other. With other seasons, the scenario of the boxes is no longer the change of a climate model.
    function order_seasons(id) {
        if (Number($("future-first").value) > Number($("future-last").value)) $(id === "future-first" ? "future-last" : "future-first").value = $(id).value;
        source = null;
        write_notes();
    }
    function order_future(id) {
        const box = $(id);
        box.value = Math.min(Math.max(Math.round(Number(box.value)) || Number(box.min), Number(box.min)), Number(box.max));
        if (Number($("future-from").value) > Number($("future-to").value)) $(id === "future-from" ? "future-to" : "future-from").value = box.value;
    }

    // ------------------------------------------------------------------------
    // Climate scenario and climate model.
    // ------------------------------------------------------------------------
    // The slider and the box of a scenario value show the same number.
    function set_scenario(id, value) {
        $(id).value = value;
        $(`${id}-box`).value = value.toFixed(id === "future-warming" ? 1 : 0);
    }
    const scenario_value = (id) => Number($(id).value);
    // A scenario that the user has changed is no longer the change of a climate model.
    function edit_scenario(id, value, typing) {
        source = null;
        $(id).value = value;
        if (!typing) $(`${id}-box`).value = Number(value).toFixed(id === "future-warming" ? 1 : 0);
    }
    // Predict the SWE of the scenario in the boxes, for the chosen seasons. The curve of mean SWE against warming follows, unless the curve of the last scenario still holds.
    async function predict() {
        const mine = turn, end = await run("predict", "future_predict", [scenario_value("future-warming"), scenario_value("future-precip"), Number($("future-first").value), Number($("future-last").value), source || undefined]);
        if (mine !== turn) return;
        if (end.End !== "Done") {
            write_notes();
            if (end.End === "Failed") show_message(end.Text);
            return;
        }
        const first = !result.Scenario;
        result = end.Answer;
        times = [result.Seconds, null];
        if (first) $("future-view").value = "Scenario";
        $("future-view").disabled = false;
        if (!result.Needs_Curve) {
            show_result();
            return write_notes();
        }
        const waiting = run("predict", "future_make_curve", []);
        show_result();
        const last = await waiting;
        if (mine !== turn) return;
        if (last.End === "Done") {
            result = last.Answer;
            times[1] = result.Curve.Seconds;
        }
        show_result();
        write_notes();
        if (last.End === "Failed") show_message(last.Text);
    }
    // Ask a climate model for its change from the chosen seasons to the future period. The change fills the boxes of the scenario, and that scenario is predicted.
    async function ask_change() {
        const mine = turn, end = await run("change", "future_ask_change", [$("future-model").value, Number($("future-first").value), Number($("future-last").value), Number($("future-from").value), Number($("future-to").value)]);
        if (mine !== turn) return;
        if (end.End === "Done") {
            set_scenario("future-warming", end.Answer.Warming);
            set_scenario("future-precip", end.Answer.Precip);
            source = end.Answer.Source;
            change = { Text: end.Answer.Text, Tip: end.Answer.Tip };
            write_notes();
            return predict();
        }
        write_notes();
        // Without the internet, or when Open-Meteo gives no data, a message says why, and its first words stay in the card. The scenario stays in use.
        if (end.End === "Failed") {
            $("future-change-note").textContent = `${end.Text.split(". ")[0].split(": ")[0].split(" (")[0].replace(/\.$/, "")}.`;
            show_message(end.Text);
        }
    }
    // The maps of the scenario as one zip file.
    async function save() {
        const end = await Engine.run("future_save", [], { note: (text) => { $("future-predict-note").textContent = `${text}.`; } }).end;
        if (end.End !== "Done") {
            write_notes();
            return end.End === "Failed" ? show_message(end.Text) : null;
        }
        const file = await Engine.read(end.Answer.File, true).end;
        save_file(end.Answer.Name, file.Answer, "application/zip");
        $("future-predict-note").textContent = `Saved ${end.Answer.Count} maps and a text file in ${end.Answer.Name}.`;
    }

    // ------------------------------------------------------------------------
    // Result.
    // ------------------------------------------------------------------------
    function show_result() {
        draw_map();
        draw_bands();
        draw_curve();
        $("future-title").textContent = result.Title;
        fill_table($("future-table"), ["", "Today", "Scenario", "Change"], result.Numbers);
        // The note is red as a warning, and gray otherwise.
        $("future-verdict").textContent = result.Verdict;
        $("future-verdict").classList.toggle("bad", result.Low);
        $("future-limits").textContent = result.Limits;
    }
    // Draw the SWE of the scenario, the SWE of today or the change, with the mark and the values of the clicked cell.
    // Today and the scenario have one color range, so that their maps can be compared. The colors of the change are the same on both sides of zero, so that white is no change.
    function draw_map() {
        const key = result.Scenario ? $("future-view").value : "Today", [colors, low, high] = key === "Change" ? [Change_Colors, -result.Limit, result.Limit] : [Swe_Colors, 0, result.Highest];
        canvas.set_cells(model.Place, result[key], colors, low, high, 1);
        canvas.set_bar(colors, low, high, key === "Change" ? "Change of SWE (m w.e.)" : "SWE (m w.e.)");
        const title = { Today: "SWE of today", Scenario: "SWE of the scenario", Change: "Change of SWE" }[key] + (key === "Today" ? "" : `\n${result.Scenario_Text}`), years = result.Seasons, first = years[0], last = years[years.length - 1];
        canvas.set_text(`${title}\n${years.length === 1 ? `Season ${first}` : last - first + 1 === years.length ? `Mean of ${years.length} seasons, ${first} to ${last}` : `Mean of ${years.length} seasons:\n${wrap_text(result.Season_Text, Season_Letters)}`}`);
        mark_cell();
    }
    function wrap_text(text, letters) {
        const lines = [];
        for (const word of text.split(" ")) {
            const last = lines.length - 1;
            if (last >= 0 && lines[last].length + 1 + word.length <= letters) lines[last] += ` ${word}`;
            else lines.push(word);
        }
        return lines.join("\n");
    }
    const swe = (values, k) => values[k].toFixed(2);
    function read_map(lon, lat) {
        const at = cell_at(model.Place, lon, lat), k = at.Cell >= 0 ? model.Lookup[at.Cell] : -1;
        const text = k < 0 ? "Not mapped" : result.Scenario ? `Today ${swe(result.Today, k)}, scenario ${swe(result.Scenario, k)}, change ${signed(result.Change[k], 2)} m w.e.` : `SWE today ${swe(result.Today, k)} m w.e.`;
        Page.say("future", [place_text(lon, lat), at.East === undefined ? "" : `E ${comma(at.East)} m, N ${comma(at.North)} m`, text]);
    }
    // A click marks a mapped cell, and a click beside the mapped cells takes the mark away.
    function click_map(lon, lat) {
        const at = cell_at(model.Place, lon, lat), k = at.Cell >= 0 ? model.Lookup[at.Cell] : -1;
        cell = k < 0 ? null : { Number: k, Middle: cell_middle(model.Place, at.Row, at.Col, lon, lat) };
        mark_cell();
    }
    function mark_cell() {
        if (!cell) {
            frame.hide();
            return canvas.set_corner();
        }
        const k = cell.Number, place = place_text(...cell.Middle), elevation = `${comma(model.Elevation[k])} m`;
        frame.show(...cell.Middle, model.Place.Wide);
        if (result.Scenario) canvas.set_corner(place, `${elevation}, today ${swe(result.Today, k)} m w.e.`, `Scenario ${swe(result.Scenario, k)} (${signed(result.Change[k], 2)}) m w.e.`);
        else canvas.set_corner(`${place}, ${elevation}`, `SWE today ${swe(result.Today, k)} m w.e.`);
    }

    // ------------------------------------------------------------------------
    // Charts.
    // ------------------------------------------------------------------------
    // Mean SWE of each elevation band, today and in the scenario.
    function draw_bands() {
        const edges = Array.from(model.Edges), names = edges.slice(0, -1).map((edge) => `${comma(edge)} to ${comma(edge + Band_Width)} m`), both = Boolean(result.Scenario);
        const bars = (values, name, color, shift) => ({ type: "bar", name, x: edges.slice(0, -1).map((edge) => edge + Band_Width * (0.5 + shift)), y: Array.from(values, (value) => (isFinite(value) ? value : null)), width: Band_Width * (both ? 0.36 : 0.7), marker: { color }, customdata: names, hovertemplate: `<b>%{y:.2f} m w.e.</b><br>${name}, %{customdata}<extra></extra>` });
        const traces = both ? [bars(result.Today_Bands, "Today", Sky, -0.19), bars(result.Scenario_Bands, "Scenario", Gold, 0.19)] : [bars(result.Today_Bands, "Today", Sky, 0)];
        const highest = Math.max(...traces.flatMap((trace) => trace.y.filter((value) => value !== null)));
        bands.draw(() => ({ traces, layout: make_layout(`Mean SWE of each ${Band_Width} m of elevation`, { showlegend: both, barmode: "overlay", xaxis: make_axis("Elevation (m)", { range: [edges[0], edges[edges.length - 1]], tickvals: edges.filter((edge, k) => k % Math.ceil(edges.length / 5) === 0), showgrid: false, fixedrange: true }), yaxis: make_axis("SWE (m w.e.)", { range: [0, highest > 0 ? highest * 1.08 : 0.1], fixedrange: true }), dragmode: false }), fixed: true }));
    }
    // The curve of mean SWE against warming, with the SWE of today and the point of the scenario. The share of the cells inside the climate range of the model data stands below, on the same warming.
    function draw_curve() {
        const title = "Mean SWE against warming", found = result.Curve;
        if (!found) return curve.draw(() => text_chart(title, !result.Scenario ? "Press Predict to see the curve." : active === "predict" ? "Computing the curve." : "No curve yet.\nPress Predict to make it."));
        const x = Array.from(found.Warmings), limits = [Warming_Limits[0] - Curve_Step / 2, Warming_Limits[1] + Curve_Step / 2], late = result.Warming > Warming_Limits[1] - 2 * Curve_Step, highest = Math.max(...found.Means, result.Today_Mean, result.Scenario_Mean) * 1.15 || 0.1;
        const text = (words, more) => ({ text: words, showarrow: false, font: { size: 13 }, bgcolor: "rgba(255, 255, 255, 0.8)", ...more }), degrees_text = x.map((value) => `${signed(value, 0)} °C`);
        const traces = [
            { type: "scatter", mode: "lines", x: limits, y: [result.Today_Mean, result.Today_Mean], line: { color: Sky, width: 2, dash: "dash" }, hoverinfo: "skip" },
            { type: "scatter", mode: "lines+markers", x, y: Array.from(found.Means), line: { color: Rock, width: 2 }, marker: { color: Rock, size: 7 }, customdata: degrees_text, hovertemplate: "<b>%{y:.2f} m w.e.</b><br>at %{customdata}<extra></extra>" },
            { type: "scatter", mode: "markers", x: [result.Warming], y: [result.Scenario_Mean], marker: { color: Gold, size: 13, symbol: "diamond", line: { color: Rock, width: 1.5 } }, hovertemplate: `<b>%{y:.2f} m w.e.</b><br>Scenario, ${signed(result.Warming, 1)} °C<extra></extra>` },
            { type: "scatter", mode: "lines+markers", x, y: Array.from(found.Shares), yaxis: "y2", line: { color: Muted, width: 2 }, marker: { color: Muted, size: 6 }, customdata: degrees_text, hovertemplate: "<b>%{y:.0f}%</b> in climate range<br>at %{customdata}<extra></extra>" }];
        const layout = make_layout(title, {
            dragmode: false,
            shapes: [{ type: "rect", x0: result.Warming - Curve_Step / 2, x1: result.Warming + Curve_Step / 2, y0: 0, y1: 1, xref: "x", yref: "paper", fillcolor: "#e4ecf6", line: { width: 0 }, layer: "below" }],
            annotations: [text("Today", { x: limits[1], y: result.Today_Mean, xanchor: "right", yanchor: "bottom" }), text("Scenario", { x: result.Warming, y: result.Scenario_Mean, xanchor: late ? "right" : "left", yanchor: "bottom", xshift: late ? -9 : 9, yshift: 4 }), panel_title("Cells in climate range (%)", 0.28)],
            xaxis: make_axis(found.Text + (found.Note ? `<br><span style="font-size: 12px">${found.Note}</span>` : ""), { range: limits, dtick: 2, tick0: 0, anchor: "y2", showgrid: false, fixedrange: true }), yaxis: make_axis("SWE (m w.e.)", { range: [0, highest], domain: [0.45, 1], fixedrange: true }), yaxis2: make_axis("", { range: [0, 105], domain: [0, 0.28], tickvals: [0, 50, 100], fixedrange: true })
        });
        curve.draw(() => ({ traces, layout, fixed: true }));
    }

    // ------------------------------------------------------------------------
    // Start.
    // ------------------------------------------------------------------------
    function start() {
        canvas = new Map_Canvas($("future-map"));
        frame = canvas.make_frame();
        Object.assign(canvas, { moved: read_map, left: () => Page.say("future", hint), clicked: click_map });
        [bands, curve] = [["future-bands", "Mean SWE by elevation"], ["future-curve", "Mean SWE against warming"]].map(([id, name]) => new Chart($(id), name));
        Map_Canvas.fill_base_list($("future-base"));
        fill_list($("future-model"), Object.entries(Climate_Models).map(([name, place]) => [name, `${name} (${place})`]), Default_Model);
        $("future-upload").addEventListener("click", () => (active ? stop() : choose_files({ folder: true }, open_files)));
        $("future-zip").addEventListener("click", () => choose_files({ accept: ".zip" }, open_files));
        $("future-remove").addEventListener("click", remove_data);
        // The second click of a double click belongs to the click that started the step, so it does not stop the step.
        $("future-predict").addEventListener("click", (event) => { if (active && event.detail < 2) stop(); else if (!active) predict(); });
        $("future-change").addEventListener("click", (event) => { if (active && event.detail < 2) stop(); else if (!active) ask_change(); });
        $("future-save").addEventListener("click", save);
        $("future-view").addEventListener("change", draw_map);
        for (const id of ["future-warming", "future-precip"]) {
            const box = $(`${id}-box`), clamp = () => Math.min(Math.max(Number(box.value) || 0, Number(box.min)), Number(box.max));
            $(id).addEventListener("input", () => edit_scenario(id, $(id).value, false));
            box.addEventListener("input", () => edit_scenario(id, clamp(), true));
            box.addEventListener("change", () => edit_scenario(id, clamp(), false));
        }
        for (const id of ["future-first", "future-last"]) $(id).addEventListener("change", () => order_seasons(id));
        for (const id of ["future-from", "future-to"]) $(id).addEventListener("change", () => order_future(id));
        show_empty();
    }
    return { start, open, open_files, get path() { return model && model.Path; } };
})();
