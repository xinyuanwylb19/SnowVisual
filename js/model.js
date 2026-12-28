// Created on Dec 27, 2026, Author: Xinyuan Wei.
// The Model Development tab: an SWE model from GPR surveys, terrain and climate in five steps, with its tests and the SWE map of each year.
// Python does the work of the steps and writes their notes (runtime/Model_Tab.py). After each step it gives the state of the cards, and the numbers of the plots that have changed. The page shows them.
"use strict";

const Model_View = (() => {
    // ------------------------------------------------------------------------
    // Parameters.
    // ------------------------------------------------------------------------
    const Guide = "Build an SWE model in five steps.\n\n1 GPR surveys: upload one GPR table for each survey year.\n2 Terrain: download or upload elevation data.\n3 Climate: download or upload climate data.\n4 Model: fit and test the model.\n5 Maps: make the SWE map of each year.";
    const Factor_Guide = "Factor maps show here after steps 2 and 3.", Test_Guide = "The model tests show here after step 4.", Map_Guide = "The SWE maps show here after step 5.";
    const Empty_Hint = "Upload GPR data to start.", Data_Hint = "Move over a map to read a cell. Click a cell to see its values.";
    // The inner tab that shows the result of a step.
    const Pages = { Cells: "model-cells-page", Factors: "model-factors-page", Validation: "model-tests-page", Maps: "model-maps-page" };
    // Milliseconds that a changed number or date rests before its step starts, so that several clicks on an arrow are one change.
    const Edit_Time = 900;
    const Layer_Alpha = 0.85;
    // The smallest width in pixels of the square of a cell, so that the cells are seen from far.
    const Least_Square = 3;
    // The name of the model folder in Map View and Future Prediction. It must agree with Zip_Name in runtime/Model_Tab.py.
    const Folder_Name = "SWE_Model";
    const Kept_Note = "What was downloaded so far is kept.";
    const Months = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"], Month_Days = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
    // The state of the tab until Python is there and gives its own. The settings come with that.
    const Now = new Date().getFullYear(), Off = Array(5).fill(false);
    const First_State = {
        Done: Off, Notes: Off.map(() => ["Muted", "", []]), Last: "", Next: "Start with step 1: upload GPR data.", Note: "", Surveys: [], Waiting: false, Asks_Crs: false, Crs: "", Cell_Size: 100, Margin: 10, Area: "No study area", Has_Area: false,
        Years: [Now, Now], Map_Years: [Now, Now], First_Year: 1941, Last_Year: Now, Factors: [], Factor_Note: "The factors show here after step 3.", Factors_Right: false, Mask: "No mask", Has_Mask: false, Models: [["XGBoost", "XGBoost with monotone constraints"]], Problems: []
    };

    // The state, and the numbers of the four inner tabs, which are null until their steps are done. Busy is the work that runs now, and the sentence is what the line below the plots says about the last one.
    let state = First_State, cells = null, factors = null, tests = null, maps = null, busy = null, sentence = "", timer = null;
    // The chosen survey, the clicked cell, the factor map that shows, the climate factors of the last year that was looked at, and the shown SWE map.
    let survey = 0, clicked = null, layer = null, climate = null, shown = 0;
    // The factors that are out, the changes of them that Python has not answered yet, the years that Python gave last, the files of the user in the memory, and the model folder that the user has saved.
    let dropped = new Set(), choosing = 0, given = {}, uploads = [], saved = null;
    let cell_map, cell_layer, frame, factor_map, swe_map, tabs, test_chart, importance_chart;
    const extents = new Map();

    // ------------------------------------------------------------------------
    // Work: one step at a time, with the progress bar and the Stop button.
    // ------------------------------------------------------------------------
    // A part of the work: a step of Python with its values and its files.
    const call = (name, values = [], files = []) => (note) => Engine.run(`model_${name}`, values, { files, note });
    // Run the parts of a step. They get a function that runs one part and gives its answer. A part that was stopped or did not work ends the step, and so does the answer No of the user.
    // The number is that of the card, or 0 for work that changes nothing in the tab. The parts may give a sentence for the line below the plots. The answer says whether the step is done.
    async function work(number, parts, online = false) {
        if (busy) return false;
        clearTimeout(timer);
        const mine = busy = { Job: null, Stopped: false };
        const go = async (start) => {
            if (mine.Stopped) throw { End: "Stopped" };
            mine.Job = start((text, share) => { if (!mine.Stopped) show_progress(text, share); });
            const end = await mine.Job.end;
            if (end.End !== "Done") throw end;
            return end.Answer;
        };
        let end = { End: "Done" };
        sentence = "";
        show_progress("Starting", -1);
        refresh();
        try {
            sentence = await parts(go) || "";
        } catch (stop) {
            // Anything else than the end of a part is an error of the page itself.
            end = stop.End ? stop : { End: "Failed", Text: `The result of the step could not be shown (${stop.message}).` };
            if (!stop.End) console.error(stop);
        }
        // The boxes and lists go back to what the steps were made with.
        if (number && end.End !== "Done") {
            const now = await Engine.run("model_view").end;
            if (now.End === "Done") show(now.Answer);
            const kept = state.Done[number - 1] ? " Its earlier result is kept." : "";
            if (end.End === "Stopped") sentence = `Step ${number} was stopped.${online ? ` ${Kept_Note}` : ""}${kept}`;
            else if (end.End === "Failed") sentence = `Step ${number} did not finish.${kept}`;
            else sentence = end.Text;
            if (end.End === "Failed" && !kept) state.Notes[number - 1] = ["Bad", end.Text, []];
        }
        busy = null;
        set_progress($("model-bar"), null);
        write_notes();
        refresh();
        clean_files();
        // A climate factor stays chosen when step 3 is done again. Its map is made now.
        if (number && factors && !layer) draw_factors();
        if (end.End === "Failed") show_message(end.Text);
        else if (number && end.End === "Done") {
            if (state.Problems.length) show_message(state.Problems.join("\n\n"));
            if (state.Show) Page.show_card($(`model-card-${Math.min(number + 1, 5)}`), $(`model-note-${number}`));
        }
        return end.End === "Done";
    }
    // A step that is one call of Python.
    const step = (number, name, values = [], online = false) => work(number, async (go) => show(await go(call(name, values))), online);
    // A step with files of the user. The files stay in the memory while a later step may read them again, such as the elevation data, which step 3 needs too.
    async function send(number, name, files, values, kind) {
        const placed = Engine.place(files), root = placed[0][0].split("/").slice(0, 4).join("/");
        const right = await work(number, async (go) => show(await go(call(name, values(placed.map(([path]) => path)), placed))));
        uploads.push({ Kind: right ? kind : "", Root: root });
        clean_files();
    }
    // Take the files that no step needs any more out of the memory. All climate tables are read again when more are added, and all GPR tables that wait for their EPSG number. Of the others, only the last file counts.
    function clean_files() {
        const needed = { Surveys: state.Waiting, Terrain: state.Done[1], Climate: state.Done[2], Mask: state.Has_Mask }, gone = [];
        uploads = uploads.filter(({ Kind, Root }, k) => {
            const keep = needed[Kind] && (Kind === "Surveys" || Kind === "Climate" || !uploads.some((other, number) => number > k && other.Kind === Kind));
            if (!keep && Root) gone.push(Root);
            return keep;
        });
        Engine.forget(gone);
    }
    // Download the files of a plan of Python, after a question to the user when there is one.
    async function fetch_files(go, plan, declined) {
        if (plan.Question && !(await ask_question(plan.Question, "Download"))) throw { End: "Declined", Text: declined };
        if (plan.Files && plan.Files.length) await go((note) => Engine.download(plan.Files, plan.Label, note));
    }
    function show_progress(text, share) {
        $("model-line").textContent = text;
        set_progress($("model-bar"), share);
    }
    function stop() {
        if (!busy || busy.Stopped) return;
        busy.Stopped = true;
        if (busy.Job) busy.Job.stop();
        $("model-line").textContent = "Stopping after the part that runs now.";
        refresh();
    }
    // Start a step when a box has rested for a moment, or at once when the user leaves the box or presses Enter. The function is told whether the user has left the box.
    function watch(box, change) {
        const now = (left) => { clearTimeout(timer); change(left); };
        box.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(change, Edit_Time, false); });
        box.addEventListener("blur", () => now(true));
        box.addEventListener("keydown", (event) => { if (event.key === "Enter") now(false); });
    }

    // ------------------------------------------------------------------------
    // The cards.
    // ------------------------------------------------------------------------
    // What Python gives after a step: the state of the cards, and the parts of the plots that have changed. A part without an answer has been cleared.
    function show(view) {
        state = view.State;
        if ("Cells" in view) take_cells(view.Cells || null);
        if ("Factors" in view) take_factors(view.Factors || null);
        if ("Tests" in view) take_tests(view.Tests || null);
        if ("Maps" in view) take_maps(view.Maps || null);
        write_cards();
        if (state.Show) tabs.choose(Pages[state.Show]);
    }
    function write_cards() {
        write_surveys();
        $("model-crs").value = state.Crs;
        $("model-cell").value = state.Cell_Size;
        $("model-margin").value = state.Margin;
        $("model-area-note").textContent = state.Area;
        // The boxes of the years keep what the user has typed, until a step gives other years.
        for (const [key, first, last] of [["Years", "model-first", "model-last"], ["Map_Years", "model-map-first", "model-map-last"]]) {
            for (const id of [first, last]) Object.assign($(id), { min: state.First_Year, max: state.Last_Year });
            if (String(given[key]) !== String(state[key])) [$(first).value, $(last).value] = state[key];
            given[key] = state[key];
        }
        if ($("model-name").options.length !== state.Models.length) fill_list($("model-name"), state.Models, $("model-name").value);
        write_variables();
        $("model-mask-note").textContent = state.Mask;
        write_notes();
        Page.set_notes("model", state.Surveys.length ? Data_Hint : Empty_Hint, state.Note);
    }
    // The note of each step: green when the step is done, red when it needs something, and gray otherwise. The remarks of the method stand below it.
    function write_notes() {
        state.Notes.forEach(([kind, text, remarks], k) => $(`model-note-${k + 1}`).replaceChildren(...(text ? [make("p", { class: { Good: "good", Bad: "bad" }[kind] || "more", text })] : []), ...remarks.map((remark) => make("p", { class: "more", text: remark }))));
    }
    // Which buttons and boxes are in use: a card is on when the steps before it are done, and nothing is while a step runs. A button that removes data is off while there is nothing to remove.
    function refresh() {
        const off = Boolean(busy), done = state.Done;
        for (let number = 1; number <= 5; number++) {
            const card = $(`model-card-${number}`), on = done.slice(0, number - 1).every(Boolean);
            card.classList.toggle("off", !on);
            for (const part of card.querySelectorAll("button, input, select")) part.disabled = off || !on;
        }
        for (const [id, use] of [["model-add-view", Gpr_View.data], ["model-remove", state.Surveys.length || state.Waiting], ["model-margin", !state.Has_Area], ["model-area-remove", state.Has_Area], ["model-terrain-remove", done[1]], ["model-climate-remove", done[2]],
            ["model-all", dropped.size], ["model-fit", state.Factors_Right], ["model-mask-remove", state.Has_Mask], ["model-save", state.Folder], ["model-show", state.Folder], ["model-use", state.Folder]]) if (!use) $(id).disabled = true;
        $("model-crs-row").hidden = !state.Asks_Crs;
        $("model-settings").disabled = $("model-factor").disabled = off;
        $("model-factor-year").disabled = off || !is_climate();
        $("model-stop").hidden = !off;
        $("model-stop").disabled = off && busy.Stopped;
        if (!off) $("model-line").textContent = `${sentence || state.Last} ${is_saved() ? "All five steps are done." : state.Next}`.trim();
    }
    // Whether the user has saved the model folder that was made last.
    const is_saved = () => Boolean(state.Folder) && saved === state.Folder;
    // A whole number of a box within its limits, or the number of before when the box has none.
    function read_box(id, low, high, before) {
        const box = $(id), number = Math.round(Number(box.value));
        box.value = box.value === "" || !isFinite(number) ? before : Math.min(Math.max(number, low), high);
        return Number(box.value);
    }
    const read_years = (key, first, last) => [read_box(first, state.First_Year, state.Last_Year, state[key][0]), read_box(last, state.First_Year, state.Last_Year, state[key][1])];

    // ------------------------------------------------------------------------
    // Step 1: GPR surveys.
    // ------------------------------------------------------------------------
    // The list of the surveys, each with its survey date. One table of the list is always chosen: the button Remove GPR Data takes it out.
    function write_surveys() {
        const today = new Date(), last = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
        survey = Math.min(survey, Math.max(state.Surveys.length - 1, 0));
        const lines = state.Surveys.map(({ Name, Date: day, Tip }, k) => {
            const box = make("input", { type: "date", value: day, min: `${state.First_Year}-01-01`, max: day > last ? day : last, title: "Day of the survey. The climate factors run up to this day.", "aria-label": `Survey date of ${Name}` });
            watch(box, (left) => change_date(k, box, left));
            return make("tr", { onclick: () => choose_survey(k), onfocusin: () => choose_survey(k) }, make("td", { text: Name, title: `${Name}\n${Tip}` }), make("td", {}, box));
        });
        $("model-surveys").replaceChildren(make("thead", {}, make("tr", {}, ["GPR table", "Survey date"].map((text) => make("th", { text })))), make("tbody", {}, lines));
        choose_survey(survey);
    }
    function choose_survey(k) {
        survey = k;
        [...$("model-surveys").querySelectorAll("tbody tr")].forEach((line, number) => line.classList.toggle("chosen", number === k));
    }
    // A date that is not whole yet waits for the rest of its digits. When the user leaves the box without it, the date of before is back.
    function change_date(k, box, left) {
        const before = state.Surveys[k];
        if (busy || !before || !box.isConnected) return;
        if (box.value && box.validity.valid) { if (box.value !== before.Date) step(1, "change_date", [k, box.value]); }
        else if (left) box.value = before.Date;
    }
    function change_crs() {
        const crs = $("model-crs").value.trim();
        if (!busy && (crs !== String(state.Crs) || (state.Waiting && crs))) step(1, "change_crs", [crs]);
    }
    // Another cell size or margin: the cells are made again on the new grid.
    function change_grid() {
        if (busy || !state.Done[0]) return;
        const cell = read_box("model-cell", 1, 10000, state.Cell_Size), margin = read_box("model-margin", 0, 500, state.Margin);
        if (cell !== state.Cell_Size || margin !== state.Margin) step(1, "change_grid", [cell, margin]);
    }

    // ------------------------------------------------------------------------
    // Steps 2 and 3: terrain and climate.
    // ------------------------------------------------------------------------
    // The study area is a shapefile of several files. The .shp file has the borders, and the page needs the others for its coordinate system.
    function upload_area(files) {
        const shape = files.findIndex((file) => /\.shp$/i.test(file.name));
        if (shape < 0) return show_message("Choose the .shp file of the study area together with its .shx, .dbf and .prj files.");
        return send(1, "upload_area", files, (paths) => [paths[shape]], "");
    }
    // The server says how large the elevation data are. The user is asked before a large download.
    async function download_elevation() {
        const right = await work(2, async (go) => {
            await fetch_files(go, await go(call("ask_elevation")), "The elevation data were not downloaded.");
            show(await go(call("make_terrain", ["Download"])));
        }, true);
        if (right) uploads.push({ Kind: "Terrain", Root: null });
    }
    const upload_terrain = (kind) => ([file]) => send(2, "make_terrain", [file], ([path]) => [kind, path], "Terrain");
    const download_climate = () => work(3, async (go) => {
        await fetch_files(go, await go(call("ask_climate", read_years("Years", "model-first", "model-last"))), "The climate data were not downloaded.");
        show(await go(call("download_climate")));
    }, true);
    const upload_climate = (files) => send(3, "upload_climate", files, (paths) => [paths, ...read_years("Years", "model-first", "model-last")], "Climate");

    // ------------------------------------------------------------------------
    // Step 4: model.
    // ------------------------------------------------------------------------
    // The factors of the model, each with its box. The boxes of the same factors stay in place, so that the keyboard stays on the box that was changed.
    function write_variables() {
        const box = $("model-variables"), names = state.Factors.map(({ Name }) => Name);
        if (!choosing) dropped = new Set(state.Factors.filter(({ On }) => !On).map(({ Name }) => Name));
        if (String(names) !== String([...box.querySelectorAll("input")].map((input) => input.value))) {
            box.replaceChildren(...state.Factors.map(({ Name, Title, Tip }) => make("label", { class: "check", title: Tip }, make("input", { type: "checkbox", value: Name, onchange: (event) => { if (event.target.checked) dropped.delete(Name); else dropped.add(Name); choose_factors(); } }), Title)));
        }
        for (const input of box.querySelectorAll("input")) input.checked = !dropped.has(input.value);
        box.hidden = $("model-variables-title").hidden = !names.length;
        $("model-variables-note").textContent = state.Factor_Note;
        $("model-variables-note").classList.toggle("bad", names.length > 0 && !state.Factors_Right);
    }
    // A factor is taken out of the model or put back in. The user can go on choosing while Python works out what that changes.
    async function choose_factors() {
        choosing++;
        sentence = "";
        const end = await Engine.run("model_choose_factors", [[...dropped]]).end;
        choosing--;
        if (end.End === "Done") show(end.Answer);
        refresh();
        if (factors && !layer) draw_factors();
    }

    // ------------------------------------------------------------------------
    // Step 5: maps and the model folder.
    // ------------------------------------------------------------------------
    async function download_mask() {
        const right = await work(5, async (go) => {
            await fetch_files(go, await go(call("ask_mask")));
            show(await go(call("download_mask")));
        }, true);
        if (right) uploads.push({ Kind: "Mask", Root: null });
    }
    // Map View and Future Prediction open the new folder when they show the one of before, whose files are gone.
    async function make_maps() {
        const before = state.Folder;
        if (!await step(5, "make_maps", read_years("Map_Years", "model-map-first", "model-map-last")) || !before) return;
        if (Map_View.path === before) Map_View.open({ name: Folder_Name, path: state.Folder, quiet: true });
        if (Future_View.path === before) Future_View.open({ name: Folder_Name, path: state.Folder });
    }
    const save_folder = () => work(0, async (go) => {
        const folder = state.Folder, file = await go(call("zip_folder")), bytes = await go(() => Engine.read(file.File, true));
        save_file(file.Name, bytes, "application/zip");
        saved = folder;
        return `The model folder is saved as ${file.Name}.`;
    });
    function use_folder(view, tab) {
        view.open({ name: Folder_Name, path: state.Folder });
        Page.show_tab(tab);
    }

    // ------------------------------------------------------------------------
    // Method settings.
    // ------------------------------------------------------------------------
    async function open_settings() {
        if (!state.Settings && !await work(0, async (go) => show(await go(call("view"))))) return;
        const { Rows, Day, Default_Day, Sea } = state.Settings, month = make("select", { "aria-label": "Month" }), day = make("input", { type: "number", min: 1, max: 31, "aria-label": "Day" });
        // An arrow of a number box goes from its lowest number in full steps, so that number is a whole number of steps.
        const boxes = Rows.map(({ Low, High, Step }) => make("input", { type: "number", min: Math.ceil(Low / Step - 1e-9) * Step, max: High, step: Step })), sides = ["West", "East", "South", "North"].map((name) => make("input", { type: "text", inputmode: "decimal", placeholder: "no limit", "aria-label": `Sea limit ${name}` }));
        fill_list(month, Months.map((name, k) => [k + 1, name]), 1);
        const fill = (values, chosen, limits) => {
            boxes.forEach((box, k) => { box.value = Rows[k][values].toFixed(Rows[k].Digits); });
            [month.value, day.value] = chosen.split("-").map(Number);
            sides.forEach((box, k) => { box.value = limits[k] == null ? "" : general(limits[k], 6); });
        };
        fill("Value", Day, Sea);
        // A decimal comma is read as a point. An empty limit is none.
        const read_sides = () => sides.map((box) => (box.value.trim() ? Number(box.value.trim().replace(",", ".")) : undefined));
        const check = () => {
            const wrong = Rows.findIndex(({ Low, High }, k) => boxes[k].value === "" || boxes[k].value < Low || boxes[k].value > High), limits = read_sides(), [west, east, south, north] = limits;
            let text = "";
            if (wrong >= 0) text = `${Rows[wrong].Title} goes from ${comma(Rows[wrong].Low, Rows[wrong].Low % 1 ? 1 : 0)} to ${comma(Rows[wrong].High)} ${Rows[wrong].Unit}.`;
            else if (!(day.value >= 1 && day.value <= Month_Days[month.value - 1] && day.value % 1 === 0)) text = `${Months[month.value - 1]} has the days 1 to ${Month_Days[month.value - 1]}.`;
            else if (limits.some((limit) => Number.isNaN(limit))) text = "A sea limit is not a number. Type degrees, such as -120.5. Or leave the field empty.";
            else if (limits.some((limit, k) => Math.abs(limit) > [180, 180, 90, 90][k]) || west >= east || south >= north) text = "The sea limits do not fit. Longitude goes from -180 to 180. Latitude goes from -90 to 90. West must be below east, and south below north.";
            return { Right: !text, Text: text };
        };
        const defaults = make("button", { type: "button", class: "plain", text: "Default Values", onclick: () => { fill("Default", Default_Day, []); day.dispatchEvent(new Event("input", { bubbles: true })); } });
        const answer = await open_dialog({
            text: "A change clears the steps that used the old value.", width: 470, extra: defaults, check,
            read: () => [Object.fromEntries(Rows.map(({ Key }, k) => [Key, Number(boxes[k].value)])), [month.value, day.value].map((part) => String(Number(part)).padStart(2, "0")).join("-"), read_sides()],
            controls: make("div", { class: "form settings" }, Rows.map(({ Title, Unit }, k) => make("label", {}, make("span", { text: Title }), boxes[k], make("span", { text: Unit }))),
                make("div", { class: "wide" }, make("span", { text: "Day of the maps and of new surveys" }), make("span", { class: "day" }, day, month)),
                make("p", { text: "Sea limits for the distance to the sea" }), make("div", { class: "sides" }, sides.map((box) => make("label", {}, box.getAttribute("aria-label").slice(10), box))),
                make("p", { class: "note", text: "Only sea inside these limits counts. Use degrees, with west and south negative." }))
        });
        if (answer) step(1, "apply_settings", answer);
    }

    // ------------------------------------------------------------------------
    // Plots: the maps of the cells, the factors and the SWE.
    // ------------------------------------------------------------------------
    // A map shows the extent of the grid, which is set once for each new grid, or a guide while there is nothing to show.
    function show_grid(canvas) {
        const extent = String(cells.Grid.Extent);
        if (extents.get(canvas) !== extent) canvas.show_extent(cells.Grid.Extent);
        extents.set(canvas, extent);
    }
    function show_guide(canvas, text) {
        extents.delete(canvas);
        canvas.set_cells(null);
        canvas.set_guide(text);
    }
    // The readout of the status bar: the place of the cursor and what is there, from the number of its cell or -1.
    const read_out = (read) => (lon, lat) => {
        const at = cell_at(cells.Grid, lon, lat);
        Page.say("model", [place_text(lon, lat), at.East === undefined ? "" : `E ${comma(at.East)} m, N ${comma(at.North)} m`, read(at.Cell)]);
    };
    // A value of a factor with four digits and its unit.
    const factor_text = ({ Values, Unit }, number) => (isFinite(Values[number]) ? general(Values[number], 4).replace(/^(-?\d)(\d{3})$/, "$1,$2") + (Unit === "°" ? Unit : Unit ? ` ${Unit}` : "") : "No value");
    const round_up = (highest) => (highest > 1 ? Math.ceil(highest) : 1);

    // The cells of the surveys: their places on the web map, and which of them are at each place of the grid.
    function take_cells(answer) {
        cells = answer;
        clicked = null;
        $("model-cells-side").hidden = !cells;
        if (!cells) {
            frame.hide();
            $("model-cells-year").replaceChildren();
            cell_layer.redraw();
            return show_guide(cell_map, Guide);
        }
        cells.Shown = [];
        cells.Places = new Map();
        cells.SWE.forEach((swe, k) => {
            const number = cells.Row[k] * cells.Grid.Cols + cells.Col[k];
            if (!cells.Places.has(number)) cells.Places.set(number, []);
            cells.Places.get(number).push(k);
        });
        cells.World_X = cells.Longitude.map(world_x);
        cells.World_Y = cells.Latitude.map(world_y);
        cells.Border = cells.Outline.map((part, k) => part.map(k ? world_y : world_x));
        cells.Highest = round_up(cells.SWE.reduce((highest, swe) => Math.max(highest, swe), 0));
        const years = [...new Set(cells.Year)].sort((a, b) => a - b);
        fill_list($("model-cells-year"), [["", "All surveys"], ...years.map((year) => [year, year])], "");
        fill_table($("model-cells-table"), ["Year", "Cells", "Mean", "Lowest", "Highest"], cells.Summary);
        show_grid(cell_map);
        draw_cells();
    }
    // Cell map: the cells as squares in the colors of their SWE, of one survey year or the mean of all, and the border of the grid.
    function draw_cells() {
        const year = $("model-cells-year").value;
        cells.Shown = year ? Array.from(cells.SWE, (swe, k) => [k, swe]).filter(([k]) => cells.Year[k] === Number(year)) : [...cells.Places.values()].map((list) => [list[0], list.reduce((sum, k) => sum + cells.SWE[k], 0) / list.length]);
        cell_map.set_text(year ? `Cells of ${year}` : "Cells of all surveys, mean SWE");
        cell_map.set_bar(Swe_Colors, 0, cells.Highest, "SWE (m w.e.)");
        cell_layer.redraw();
        write_cell();
    }
    // The squares are as large as the cells of the grid, and from far not smaller than Least_Square. The border is dark below and white on top, so that it shows on every base map.
    function draw_squares(context, view) {
        if (!cells) return;
        const [x, y] = cells.Border, side = Math.max(cells.Grid.Wide / cell_map.pixel_metres(cells.Latitude[0]), Least_Square);
        for (const [color, width, dash] of [[Rock, 2.6, []], ["#ffffff", 1.3, [5, 4]]]) {
            context.beginPath();
            // A border of several parts has a gap between them.
            for (let k = 0, on = false; k < x.length; k++) {
                if (!isFinite(x[k])) { on = false; continue; }
                context[on ? "lineTo" : "moveTo"](x[k] * view.Scale - view.Left, y[k] * view.Scale - view.Top);
                on = true;
            }
            context.strokeStyle = color;
            context.lineWidth = width;
            context.setLineDash(dash);
            context.stroke();
        }
        for (const [k, swe] of cells.Shown) {
            const left = cells.World_X[k] * view.Scale - view.Left - side / 2, top = cells.World_Y[k] * view.Scale - view.Top - side / 2;
            if (left < -side || top < -side || left > view.Width || top > view.Height) continue;
            context.fillStyle = color_text(Swe_Colors, color_step(swe, 0, cells.Highest));
            context.fillRect(left, top, side, side);
        }
    }
    const read_cell = read_out((number) => (cells.Places.has(number) ? `SWE of the cell: ${cells.Places.get(number).map((k) => `${cells.SWE[k].toFixed(2)} m w.e. in ${cells.Year[k]}`).join(", ")}` : "No cell of a survey"));
    function click_cell(lon, lat) {
        const at = cell_at(cells.Grid, lon, lat);
        if (at.Cell < 0) return;
        clicked = { Cell: at.Cell, Middle: cell_middle(cells.Grid, at.Row, at.Col, lon, lat) };
        write_cell();
    }
    // The values of the clicked cell: its SWE in each survey year, and its terrain factors once they are there. The gray line below each SWE is about the GPR points in the cell.
    function write_cell() {
        if (!cells) return;
        if (!clicked) {
            frame.hide();
            return write_guide($("model-cells-values"), "Click a cell on the map to read its values.");
        }
        const rows = (cells.Places.get(clicked.Cell) || []).flatMap((k) => [[[`SWE ${cells.Year[k]}`, `${cells.SWE[k].toFixed(2)} m w.e.`]], [["10th to 90th percentile", `${cells.SWE_P10[k].toFixed(2)} to ${cells.SWE_P90[k].toFixed(2)}, ${count(cells.Points[k], "point")}, line ${cells.Lines[k]}`, "muted"]]]);
        if (!rows.length) rows.push([["GPR survey", "No cell of a survey"]]);
        for (const factor of factors ? factors.Layers : []) rows.push([[factor.Title, factor_text(factor, clicked.Cell)]]);
        frame.show(...clicked.Middle, cells.Grid.Wide);
        write_pairs($("model-cells-values"), `Cell at ${place_text(...clicked.Middle)}`, rows);
    }

    // The terrain factors, and the names of the climate factors. The lists keep what the user has chosen.
    const is_climate = () => Boolean(factors) && factors.Climate.some(([name]) => name === $("model-factor").value);
    function take_factors(answer) {
        const [name, year] = [$("model-factor").value, $("model-factor-year").value];
        factors = answer;
        climate = null;
        fill_list($("model-factor"), factors ? [...factors.Layers.map(({ Name, Title }) => [Name, Title]), ...factors.Climate.map(([other, title]) => [other, title])] : [], name);
        fill_list($("model-factor-year"), factors ? factors.Seasons.map((season) => [season, season]) : [], year);
        draw_factors();
        write_cell();
    }
    // Factor map. The climate factors of a year on the whole grid take a few seconds, so they are made in work of their own when the year is chosen. Those of the last year are kept.
    function draw_factors() {
        layer = null;
        $("model-factor-year").disabled = Boolean(busy) || !is_climate();
        if (!factors) return show_guide(factor_map, Factor_Guide);
        const year = Number($("model-factor-year").value);
        if (is_climate() && !(climate && climate.Year === year)) { if (!busy) make_climate(year); return; }
        layer = (is_climate() ? climate : factors).Layers.find(({ Name }) => Name === $("model-factor").value);
        show_grid(factor_map);
        factor_map.set_cells(cells.Grid, layer.Values, Swe_Colors, ...layer.Range, Layer_Alpha);
        factor_map.set_bar(Swe_Colors, ...layer.Range, layer.Label);
        factor_map.set_text(is_climate() ? `${layer.Title}, ${year}` : layer.Title);
    }
    // When this is stopped or does not work, the list goes back to the first factor, so that the list and the map show the same.
    async function make_climate(year) {
        const right = await work(0, async (go) => { climate = await go(call("climate_layers", [year])); });
        if (!right && factors) $("model-factor").value = factors.Layers[0].Name;
        draw_factors();
    }
    const read_factor = read_out((number) => (layer && number >= 0 ? `${layer.Title}: ${factor_text(layer, number)}` : "No value"));

    // The new SWE maps. A click on a year of the summary shows its map. The colors of all years have one range, so that the years can be compared.
    function take_maps(answer) {
        maps = answer;
        $("model-maps-side").hidden = !maps;
        if (!maps) return show_guide(swe_map, Map_Guide);
        fill_table($("model-maps-table"), ["Year", "Mean", "Volume", "In range"], maps.Summary, { pick: choose_map });
        $("model-maps-note").textContent = maps.Note;
        show_grid(swe_map);
        choose_map(0);
    }
    const map_values = () => { const size = cells.Grid.Rows * cells.Grid.Cols; return maps.Values.subarray(shown * size, (shown + 1) * size); };
    function choose_map(k) {
        shown = k;
        choose_row($("model-maps-table"), k);
        swe_map.set_cells(cells.Grid, map_values(), Swe_Colors, 0, round_up(maps.Highest), Layer_Alpha);
        swe_map.set_bar(Swe_Colors, 0, round_up(maps.Highest), "SWE (m w.e.)");
        swe_map.set_text(`SWE map ${maps.Years[k]}`);
    }
    const read_map = read_out((number) => (number >= 0 && isFinite(map_values()[number]) ? `SWE ${maps.Years[shown]}: ${map_values()[number].toFixed(2)} m w.e.` : "Not mapped"));

    // ------------------------------------------------------------------------
    // Plots: the tests of the model.
    // ------------------------------------------------------------------------
    // The lists of the tests and of the models that were tested. The calibration, which is the fit with all cells, is the last in the list of tests.
    function take_tests(answer) {
        tests = answer;
        $("model-tests-guide").hidden = Boolean(tests);
        $("model-tests-split").hidden = !tests;
        if (!tests) return [test_chart, importance_chart].forEach((chart) => chart.clear());
        fill_list($("model-test"), tests.Tests.map((name) => [name, name]), "New place");
        fill_list($("model-tested"), tests.Models, tests.Name);
        draw_tests();
    }
    // Observed against predicted SWE of the cells that were held out in the chosen test, in the colors of the survey years, as in the performance figure of the paper.
    // Beside it are the accuracy of each survey year, the importance of the factors, and the comparison of the models when more than one was tested.
    function draw_tests() {
        const test = $("model-test").value, several = tests.Models.length > 1, whole = test === "Calibration";
        // The calibration is of the fitted model alone, so the list of models shows it then.
        if (whole) $("model-tested").value = tests.Name;
        $("model-tested").disabled = whole || !several;
        const name = $("model-tested").value, observed = tests.Observed, predicted = tests.Predicted[`${name}, ${test}`], rows = tests.Accuracy.filter((row) => row.Test === test && row.Model === name), all = rows.find(({ Year }) => Year === "All");
        const top = Math.max(Math.ceil([observed, predicted].reduce((highest, values) => values.reduce((most, value) => Math.max(most, value), highest), 0)), 1), years = [...new Set(tests.Year)].sort((a, b) => a - b);
        const traces = years.map((year, k) => {
            const chosen = Array.from(tests.Year.keys()).filter((number) => tests.Year[number] === year), pick = (values) => chosen.map((number) => values[number]);
            return { type: "scatter", mode: "markers", name: String(year), x: pick(observed), y: pick(predicted), marker: { color: Year_Colors[k % Year_Colors.length], size: 5, opacity: 0.5 }, hovertemplate: `<b>Predicted %{y:.2f} m w.e.</b><br>Observed %{x:.2f} m w.e., ${year}<extra></extra>` };
        });
        traces.push({ type: "scatter", mode: "lines", x: [0, top], y: [0, top], line: { color: "#000000", width: 1 }, showlegend: false, hoverinfo: "skip" });
        const box = { text: `R² = ${all.R2.toFixed(2)}<br>RMSE = ${all.RMSE.toFixed(2)} m w.e.`, x: 0.04, y: 0.97, xref: "x domain", yref: "y domain", xanchor: "left", yanchor: "top", align: "left", showarrow: false, bgcolor: "rgba(255, 255, 255, 0.8)" };
        test_chart.draw(() => ({ traces, layout: make_layout(safe(`${test}, ${name}`), { showlegend: true, annotations: [box], xaxis: make_axis("Observed SWE (m w.e.)", { range: [0, top], constrain: "domain" }), yaxis: make_axis("Predicted SWE (m w.e.)", { range: [0, top], constrain: "domain", scaleanchor: "x" }) }) }));
        $("model-accuracy-note").textContent = whole ? "Accuracy of the fitted model by survey year (m w.e.)" : `Accuracy for the test cells, ${test} (m w.e.)`;
        fill_table($("model-accuracy"), ["Year", "Cells", "RMSE", "MAE", "Bias", "R²"], rows.map((row) => row.Cells));
        draw_importance(tests.Importance ? tests.Importance[name] : null);
        $("model-comparison-note").hidden = $("model-comparison-box").hidden = !several;
        if (several) fill_table($("model-comparison"), ["Model", ...tests.Tests.slice(0, -1)], tests.Comparison);
    }
    // Importance of the factors: the rise of the RMSE in the new place test when a factor is shuffled, with the largest on top.
    function draw_importance(rows) {
        if (!rows) return importance_chart.draw(() => text_chart("", "The importance of the factors\nneeds the test New place."));
        const bars = { type: "bar", orientation: "h", x: rows.map(([title, value]) => value), y: rows.map(([title]) => safe(title)), width: 0.72, marker: { color: Sky }, hovertemplate: "<b>%{x:.3f} m w.e.</b><br>%{y}<extra></extra>" };
        return importance_chart.draw(() => ({ traces: [bars], layout: make_layout("", { margin: { l: 10, r: 14, t: 6, b: 24 }, font: { ...Chart_Font, size: 12.5 }, dragmode: false, xaxis: make_axis("", { fixedrange: true, zeroline: true, zerolinecolor: Rock }), yaxis: make_axis("", { fixedrange: true, showgrid: false, ticks: "", showline: false }) }), fixed: true }));
    }

    // ------------------------------------------------------------------------
    // Start.
    // ------------------------------------------------------------------------
    function start() {
        [cell_map, factor_map, swe_map] = ["model-cells-map", "model-factors-map", "model-maps-map"].map((id) => new Map_Canvas($(id)));
        for (const id of ["model-cells-base", "model-factors-base", "model-maps-base"]) Map_Canvas.fill_base_list($(id));
        cell_layer = cell_map.add_layer(draw_squares);
        frame = cell_map.make_frame();
        const left = () => Page.say("model", Data_Hint);
        Object.assign(cell_map, { moved: read_cell, left, clicked: click_cell });
        Object.assign(factor_map, { moved: read_factor, left });
        Object.assign(swe_map, { moved: read_map, left });
        [test_chart, importance_chart] = [["model-tests-chart", "Model test"], ["model-importance", "Factor importance"]].map(([id, name]) => new Chart($(id), name));
        write_plot_guide($("model-tests-guide"), Test_Guide);
        tabs = make_tabs($("model-tabs"));

        const click = (id, action) => $(id).addEventListener("click", action), files = (choice, action) => () => choose_files(choice, action), maps_only = { accept: ".tif,.tiff" };
        click("model-add", files({ accept: ".csv", multiple: true }, (chosen) => send(1, "upload_surveys", chosen, (paths) => [paths, $("model-crs").value.trim()], "Surveys")));
        click("model-add-view", () => step(1, "add_view_survey", [$("model-crs").value.trim()]));
        click("model-remove", () => step(1, "remove_survey", [survey]));
        click("model-area", files({ accept: ".shp,.shx,.dbf,.prj,.cpg", multiple: true }, upload_area));
        click("model-area-remove", () => step(1, "remove_area"));
        click("model-dem", download_elevation);
        click("model-elevation", files(maps_only, upload_terrain("Elevation")));
        click("model-factors", files(maps_only, upload_terrain("Factors")));
        click("model-terrain-remove", () => step(2, "remove_terrain"));
        click("model-climate", download_climate);
        click("model-climate-file", files({ accept: ".csv,.xlsx", multiple: true }, upload_climate));
        click("model-climate-remove", () => step(3, "remove_climate"));
        click("model-all", () => { dropped = new Set(); choose_factors(); });
        click("model-fit", () => step(4, "fit_model", [$("model-name").value, $("model-compare").checked]));
        click("model-mask", download_mask);
        click("model-mask-file", files(maps_only, ([file]) => send(5, "upload_mask", [file], ([path]) => [path], "Mask")));
        click("model-mask-remove", () => step(5, "remove_mask"));
        click("model-maps", make_maps);
        click("model-save", save_folder);
        click("model-show", () => use_folder(Map_View, "maps"));
        click("model-use", () => use_folder(Future_View, "future"));
        click("model-settings", open_settings);
        click("model-stop", stop);
        for (const id of ["model-cell", "model-margin"]) watch($(id), change_grid);
        $("model-crs").addEventListener("change", change_crs);
        $("model-crs").addEventListener("keydown", (event) => { if (event.key === "Enter") change_crs(); });
        $("model-cells-year").addEventListener("change", draw_cells);
        for (const id of ["model-factor", "model-factor-year"]) $(id).addEventListener("change", draw_factors);
        for (const id of ["model-test", "model-tested"]) $(id).addEventListener("change", draw_tests);
        Gpr_View.listen(refresh);

        for (const take of [take_cells, take_factors, take_tests, take_maps]) take(null);
        write_cards();
        refresh();
        // The state of Python, as soon as its libraries are there.
        Engine.run("model_view").end.then((end) => { if (end.End === "Done" && !busy && !state.Settings) { show(end.Answer); refresh(); } });
    }
    // Whether the page holds something that the user would lose with it: a step that runs, or a model whose folder is not saved.
    return { start, get holds() { return Boolean(busy || (state.Done[3] && !is_saved())); } };
})();
