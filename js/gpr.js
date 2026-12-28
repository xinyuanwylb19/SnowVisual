// Created on Dec 27, 2026, Author: Xinyuan Wei.
// The GPR View tab: the points of a GPR survey on a map, with the profile of each line, statistics, a histogram, the change with elevation and a table of the lines.
// Python reads the table (runtime/Gpr_Tab.py). Everything else is worked out here from its arrays, so that the tab stays quick while a step of another tab runs.
"use strict";

const Gpr_View = (() => {
    // ------------------------------------------------------------------------
    // Parameters.
    // ------------------------------------------------------------------------
    const Guide = "Upload GPR data with the button on the left.\n\nThe file is a csv table with one row for each point.\nIt needs longitude and latitude, or east and north in metres.\nEvery other column of numbers can be shown.\nClick a point on the map to see its values.";
    const Empty_Hint = "Upload GPR data to start.", Open_Hint = "Move over the map to read a point. Click to see its values.";
    const No_Elevation = "The table has no elevation.";
    const Crs_Hint = "UTM north: 326, then the zone in two digits. UTM south: 327, then the zone.";
    // Names of the columns in the dialog for a table with other column names. A table needs the first two or the next two.
    const Column_Titles = { Longitude: "Longitude (degrees)", Latitude: "Latitude (degrees)", East: "East (m)", North: "North (m)", Line: "Line name", SWE: "SWE (m w.e.)", Depth: "Snow depth (m)", Twtt: "Two-way travel time (ns)", Elevation: "Elevation (m)" };
    // The colors and the decimals of the values that the app knows, and their names in a sentence. Any other value has about three digits.
    const Value_Colors = { SWE: Swe_Colors, Depth: Swe_Colors, Twtt: Swe_Colors, Elevation: Elevation_Colors };
    const Value_Digits = { SWE: 2, Depth: 2, Twtt: 1, Elevation: 0 }, Most_Digits = 6;
    const Value_Words = { SWE: "SWE", Depth: "snow depth", Twtt: "two-way travel time", Elevation: "elevation" };
    // The map draws one point for each square of so many pixels. The sizes are the widths in pixels of the points of the chosen lines and of their dark rim, and those of the other lines with their light rim.
    const Point_Cell = 2, Dot_Size = 4, Rim_Size = 6.3, Other_Size = 2.7, Other_Rim = 4.4, Sparse_Scale = 1.6, Blank_Color = "#8d99a6";
    // A click farther than so many pixels from its nearest point is not on the line, and the card then says how far the point is.
    const Near_Pixels = 6, Earth_Radius = 6371000;
    const Bars = 40, Relation_Points = 4000, Relation_Bands = 12, Most_Lines = 500;

    let data = null, path = null, columns = null, job = null, last_crs = "", ranges = {}, point = null, far = null, digits = {}, whole = null, table = [];
    let canvas, points_layer, ring, mark, range, tabs, profile, histogram, relation, hint = Empty_Hint, shown = null, drawn = null;
    const listeners = [];

    // ------------------------------------------------------------------------
    // Numbers of the table.
    // ------------------------------------------------------------------------
    const key = () => $("gpr-value").value;
    const values = () => data.Values[key()];
    // The chosen line, or -1 for all lines, and the part of the arrays with its points.
    const line = () => Number($("gpr-line").value);
    const part = () => (line() < 0 ? [0, data.Code.length] : [data.Starts[line()], data.Starts[line() + 1]]);
    const chosen_name = () => (line() < 0 ? "all lines" : `line ${data.Lines[line()]}`);
    const chosen_title = () => (line() < 0 ? "All lines" : `Line ${data.Lines[line()]}`);
    const track = () => (line() < 0 ? data.Track : data.Lengths[line()]);
    // A number with the decimals of its value and its unit, or with a power of ten when it would need too many decimals.
    const write = (value, places, unit = "") => (isFinite(value) ? (places <= Most_Digits ? comma(value, places) : general(value, 3)) + (unit ? ` ${unit}` : "") : "Not given");
    function find_digits(array) {
        let largest = 0;
        for (const value of array) if (isFinite(value) && Math.abs(value) > largest) largest = Math.abs(value);
        return largest > 0 ? Math.max(3 - Math.ceil(Math.log10(largest)), 0) : 0;
    }
    const along_line = (k) => data.Along[k] - data.Along[data.Starts[data.Code[k]]];
    const point_texts = (k) => [`Line ${data.Lines[data.Code[k]]}`, `${along_line(k).toFixed(3)} km along the line`, `${name_of(data.Titles[key()])} ${write(values()[k], digits[key()], unit_of(data.Titles[key()]))}`];
    // The GPR point nearest to a place, found in space, which holds at any distance and on both hemispheres, and its distance along the ground in m.
    function nearest(lon, lat) {
        const a = lon * Math.PI / 180, b = lat * Math.PI / 180, wide = 6378137 / Math.sqrt(1 - 0.00669437999014 * Math.sin(b) ** 2);
        const x = wide * Math.cos(b) * Math.cos(a), y = wide * Math.cos(b) * Math.sin(a), z = wide * (1 - 0.00669437999014) * Math.sin(b), { X, Y, Z } = data;
        let best = Infinity, index = 0;
        for (let k = 0; k < X.length; k++) {
            const distance = (X[k] - x) ** 2 + (Y[k] - y) ** 2 + (Z[k] - z) ** 2;
            if (distance < best) { best = distance; index = k; }
        }
        return [index, 2 * Earth_Radius * Math.asin(Math.min(Math.sqrt(best) / (2 * Earth_Radius), 1))];
    }

    // ------------------------------------------------------------------------
    // GPR file.
    // ------------------------------------------------------------------------
    // The page asks for two things before it reads a table: which column is which, when it cannot tell the position from the column names, and the coordinate system of east and north when the table has no longitude and latitude.
    async function open_file(file) {
        const place = Engine.place([file])[0];
        const found = await work("gpr_columns", [place[0]], [place], file.name);
        if (!found) return Engine.forget([place[0]]);
        const guess = { ...found.Roles };
        let names = null;
        if (!(guess.Longitude && guess.Latitude) && !(guess.East && guess.North)) {
            for (const [role, column] of Object.entries(columns || {})) if (column && found.Columns.includes(column)) guess[role] = column;
            names = await ask_columns(file.name, found.Columns, guess);
            if (!names) return Engine.forget([place[0]]);
        }
        const roles = names || guess;
        let crs = null;
        if (!(roles.Longitude && roles.Latitude)) {
            crs = await ask_crs(file.name);
            if (crs === null) return Engine.forget([place[0]]);
        }
        await read(place[0], file.name, crs, names);
    }
    async function read(file, name, crs, names) {
        const answer = await work("gpr_open", [file, crs, names], [], name);
        if (answer && answer.Needs_Crs) {
            const number = await ask_crs(name);
            return number === null ? Engine.forget([file]) : read(file, name, number, names);
        }
        if (!answer) return file !== path && Engine.forget([file]);
        if (path && path !== file) Engine.forget([path]);
        path = file;
        columns = names;
        show_data(answer);
    }
    // Run a step, and give its answer, or nothing when it did not work or was stopped.
    async function work(step, inputs, files, name) {
        const reading = `Reading ${name}.`;
        job = Engine.run(step, inputs, { files, note: (text, share) => show_reading(/^(Starting|Reading)/.test(text) ? reading : `${text}.`, share) });
        set_buttons();
        const end = await job.end;
        job = null;
        show_reading("");
        set_buttons();
        if (end.End === "Failed") show_message(end.Text);
        return end.End === "Done" ? end.Answer : null;
    }
    function show_reading(text) {
        $("gpr-reading").textContent = text;
        $("gpr-reading").hidden = !text;
        if (!data) {
            canvas.set_guide(text || Guide);
            set_notes(text || Empty_Hint, "");
        }
    }
    function set_buttons() {
        $("gpr-upload").disabled = $("gpr-change").disabled = Boolean(job);
        $("gpr-remove").disabled = Boolean(job) || !data;
    }
    function set_notes(text, note) {
        hint = text;
        Page.set_notes("gpr", text, note);
    }
    // The EPSG number of the coordinate system of east and north from the user, or null. The box starts with the number that the user typed the last time.
    async function ask_crs(name) {
        const box = make("input", { type: "text", inputmode: "numeric", maxlength: 8, class: "short", value: last_crs, "aria-label": "EPSG number" });
        const number = await open_dialog({
            text: `The points of ${name} are in east and north. Give the EPSG number of their coordinate system.`,
            controls: make("div", { class: "form" }, make("label", {}, make("span", { text: "EPSG number" }), box), make("p", { class: "note", text: Crs_Hint })),
            check: () => find_crs(box.value.trim()), read: () => Number(box.value.trim())
        });
        if (number !== null) last_crs = String(number);
        return number;
    }
    // The name of a coordinate system. The UTM zones of WGS 84 are known here. Any other number is looked up by Python, which may have to end a step first.
    function find_crs(text) {
        const zone = text.match(/^32([67])(0[1-9]|[1-5]\d|60)$/);
        if (zone) return { Right: true, Text: `WGS 84 / UTM zone ${Number(zone[2])}${zone[1] === "6" ? "N" : "S"}` };
        if (!/^\d+$/.test(text)) return { Right: false, Text: text ? "An EPSG number has digits only." : "" };
        return Engine.run("gpr_crs", [text]).end.then((end) => (end.End === "Done" ? end.Answer : { Right: false, Text: end.Text || "" }));
    }
    // Which column of a table is which, for a table whose column names the app does not know.
    function ask_columns(name, found, guess) {
        const lists = Object.entries(Column_Titles).map(([role, title]) => {
            const list = make("select", { "aria-label": title });
            fill_list(list, [["", "Not in the table"], ...found.map((column) => [column, column])], guess[role] || "");
            return [role, title, list];
        });
        const chosen = () => Object.fromEntries(lists.map(([role, title, list]) => [role, list.value || null]));
        return open_dialog({
            text: `Choose the columns of ${name}. It needs longitude and latitude, or east and north. Other columns of numbers are shown too.`, width: 460,
            controls: make("div", { class: "form" }, lists.map(([role, title, list]) => make("label", {}, make("span", { text: title }), list))), read: chosen,
            check: () => {
                const roles = chosen(), used = Object.values(roles).filter(Boolean), twice = used.filter((column, k) => used.indexOf(column) !== k).sort()[0], degrees_there = roles.Longitude && roles.Latitude;
                if (twice) return { Right: false, Text: `The column ${twice} is chosen twice.` };
                if (!degrees_there && !(roles.East && roles.North)) return { Right: false, Text: "Choose longitude and latitude, or east and north." };
                return { Right: true, Text: degrees_there ? "The points use longitude and latitude." : "The points use east and north. Next, give their EPSG number." };
            }
        });
    }
    async function change_crs() {
        const number = await ask_crs(data.Name);
        if (number !== null && number !== data.Epsg && !job) read(path, data.Name, number, columns);
    }
    function remove_data() {
        if (!data || job) return;
        Engine.run("gpr_remove");
        if (path) Engine.forget([path]);
        data = path = columns = point = far = whole = null;
        show_empty();
        tell();
    }
    const tell = () => { for (const listener of listeners) listener(data); };

    // ------------------------------------------------------------------------
    // The tab without data, and with a new table.
    // ------------------------------------------------------------------------
    function show_empty() {
        canvas.set_guide(Guide);
        $("gpr-side").hidden = true;
        for (const chart of [profile, histogram, relation]) chart.clear();
        ring.hide();
        mark.hide();
        points_layer.redraw();
        $("gpr-file").textContent = "No GPR data.";
        for (const id of ["gpr-note", "gpr-remarks", "gpr-crs", "gpr-reading"]) $(id).hidden = true;
        for (const list of [$("gpr-value"), $("gpr-line")]) list.replaceChildren();
        $("gpr-terrain").checked = true;
        $("gpr-range-label").textContent = "Color range";
        range.set([0, 0], [0, 0], 0.01);
        write_guide($("gpr-statistics"), "The statistics of the shown value.");
        write_point();
        set_cards(false);
        set_buttons();
        set_notes(Empty_Hint, "");
    }
    function set_cards(on) {
        for (const card of ["gpr-view-card", "gpr-statistics-card", "gpr-point-card"]) $(card).classList.toggle("off", !on);
        for (const part of $("gpr-view-card").querySelectorAll("select, input, button")) part.disabled = !on;
    }
    function show_data(answer) {
        const before = data ? key() : null, size = answer.Code.length;
        data = answer;
        data.World_X = data.Longitude.map(world_x);
        data.World_Y = data.Latitude.map(world_y);
        data.Track = data.Lengths.reduce((sum, length) => sum + length, 0);
        digits = Object.fromEntries(Object.entries(data.Values).map(([name, array]) => [name, name in Value_Digits ? Value_Digits[name] : find_digits(array)]));
        ranges = {}; point = null; far = null;
        $("gpr-file").textContent = data.Name;
        $("gpr-note").textContent = `${comma(size)} GPR points on ${count(data.Lines.length, "line")}, ${distance_text(data.Track)} of track${data.Year ? `, surveyed in ${data.Year}` : ""}.`;
        $("gpr-note").hidden = false;
        $("gpr-remarks").textContent = data.Remarks.join(" ");
        $("gpr-remarks").hidden = !data.Remarks.length;
        $("gpr-crs-note").textContent = `East and north: ${data.Crs}`;
        $("gpr-crs").hidden = data.Degrees;
        set_cards(true);
        $("gpr-side").hidden = false;
        fill_list($("gpr-value"), Object.entries(data.Titles), before);
        fill_list($("gpr-line"), [[-1, "All lines"], ...data.Lines.map((name, k) => [k, name])], -1);
        // The plot against elevation needs a column of elevation.
        const button = document.querySelector('[data-page="gpr-relation-page"]');
        button.disabled = !("Elevation" in data.Values);
        button.title = button.disabled ? No_Elevation : "";
        if (button.disabled && tabs.shown === "gpr-relation-page") tabs.choose("gpr-histogram-page");
        const [west, east] = ends(data.Longitude), [south, north] = ends(data.Latitude);
        canvas.show_extent([west, south, east, north]);
        change_value();
        write_point();
        set_buttons();
        set_notes(Open_Hint, `${data.Name}: ${comma(size)} GPR points on ${count(data.Lines.length, "line")}`);
        tell();
    }
    function ends(array) {
        let low = Infinity, high = -Infinity;
        for (const value of array) { if (value < low) low = value; if (value > high) high = value; }
        return [low, high];
    }

    // ------------------------------------------------------------------------
    // View: the value, the lines and the color range.
    // ------------------------------------------------------------------------
    // Another value: the color range gets the range and the steps of this value, the table of the lines is filled, and all plots are drawn.
    function change_value() {
        // The start of the color range: the 2nd and the 98th percentile of the value, rounded outwards to a step, so that a few extreme points do not take the colors from all others.
        const sorted = values().filter((value) => isFinite(value)).sort(), low = percentile(sorted, 2), high = percentile(sorted, 98), step = round_step(high > low ? high - low : Math.abs(high) || 1, 10);
        const first = high > low ? [Math.floor(low / step) * step, Math.ceil(high / step) * step] : [low - step, high + step], unit = unit_of(data.Titles[key()]);
        whole = { Low: sorted[0], High: sorted[sorted.length - 1] };
        $("gpr-range-label").textContent = `Color range${unit ? ` (${unit})` : ""}`;
        range.set(ranges[key()] || first, first, step, "Back to the range from percentile 2 to 98.");
        fill_lines();
        show_choice();
    }
    function change_line() {
        choose_row($("gpr-lines"), line() + 1);
        show_choice();
    }
    function show_choice() {
        write_statistics();
        draw_map();
        draw_profile();
        draw_tab();
    }
    function change_range(what) {
        if (what === "reset") delete ranges[key()];
        else ranges[key()] = range.values;
        draw_map();
        if (tabs.shown === "gpr-histogram-page") draw_histogram();
    }

    // ------------------------------------------------------------------------
    // Map.
    // ------------------------------------------------------------------------
    function draw_map() {
        const [low, high] = range.values;
        canvas.set_bar(Value_Colors[key()] || Other_Colors, low, high, data.Titles[key()]);
        canvas.set_text((data.Year ? `GPR survey ${data.Year}` : data.Name.replace(/\.[^.]*$/, "")) + (line() < 0 ? "" : `\n${chosen_title()}`));
        if (point === null) mark.hide();
        else mark.show(data.Longitude[point], data.Latitude[point]);
        points_layer.redraw();
    }
    // The points of the view: the first point of each small square of the screen. Far out this is a small share of all points, and close up it is all of them.
    // The points of the chosen lines are larger and have a dark rim. Those of the other lines are small and have a light rim, and points without the value are gray.
    function draw_points(context, view) {
        if (!data) return;
        const { World_X, World_Y } = data, array = values(), [start, stop] = part(), [low, high] = range.values, colors = Value_Colors[key()] || Other_Colors, scale = data.Sparse ? Sparse_Scale : 1;
        const wide = Math.ceil(view.Width / Point_Cell), taken = [0, 1, 2].map(() => new Uint8Array(wide * Math.ceil(view.Height / Point_Cell))), groups = [[], [], []];
        for (let k = 0; k < World_X.length; k++) {
            const x = World_X[k] * view.Scale - view.Left, y = World_Y[k] * view.Scale - view.Top;
            if (!(x >= 0 && y >= 0 && x < view.Width && y < view.Height)) continue;
            const group = !isFinite(array[k]) ? 0 : k >= start && k < stop ? 2 : 1, square = Math.floor(y / Point_Cell) * wide + Math.floor(x / Point_Cell);
            if (taken[group][square]) continue;
            taken[group][square] = 1;
            groups[group].push(x, y, isFinite(array[k]) ? color_step(array[k], low, high) : 0);
        }
        const dots = (places, size, color) => {
            context.fillStyle = color;
            context.beginPath();
            for (let k = 0; k < places.length; k += 3) { context.moveTo(places[k] + size / 2, places[k + 1]); context.arc(places[k], places[k + 1], size / 2, 0, 2 * Math.PI); }
            context.fill();
        };
        const colored = (places, size) => {
            for (let k = 0; k < places.length; k += 3) { context.fillStyle = color_text(colors, places[k + 2]); context.beginPath(); context.arc(places[k], places[k + 1], size / 2, 0, 2 * Math.PI); context.fill(); }
        };
        dots(groups[0], Other_Size * scale, Blank_Color);
        dots(groups[1], Other_Rim * scale, "#ffffff");
        colored(groups[1], Other_Size * scale);
        dots(groups[2], Rim_Size * scale, Rock);
        colored(groups[2], Dot_Size * scale);
    }
    function read_map(lon, lat) {
        const [index, distance] = nearest(lon, lat);
        ring.show(data.Longitude[index], data.Latitude[index]);
        Page.say("gpr", [place_text(lon, lat), `Nearest GPR point, ${distance_text(distance)} away:`, ...point_texts(index)]);
    }
    function leave_map() {
        ring.hide();
        Page.say("gpr", hint);
    }
    function click_map(lon, lat) {
        const [index, distance] = nearest(lon, lat);
        choose_point(index, distance > Near_Pixels * canvas.pixel_metres(lat) ? distance : null);
    }
    // Choose a point: its line is chosen, the map and the profile mark it, and the card lists its values.
    function choose_point(index, distance = null) {
        point = index;
        far = distance;
        write_point();
        if (line() !== data.Code[index]) {
            $("gpr-line").value = data.Code[index];
            change_line();
        } else {
            mark.show(data.Longitude[index], data.Latitude[index]);
            place_marks();
        }
        Page.show_card($("gpr-point-card"));
    }
    function write_point() {
        if (point === null) return write_guide($("gpr-point"), "Click a point to see its values.");
        const k = point, rows = far === null ? [] : [[["From the click", distance_text(far)]]];
        rows.push([["Longitude", degrees(data.Longitude[k], "WE", 5)]], [["Latitude", degrees(data.Latitude[k], "SN", 5)]], [["East", `${comma(data.East[k], 1)} m`]], [["North", `${comma(data.North[k], 1)} m`]], [["Along the line", `${along_line(k).toFixed(3)} km`]]);
        for (const [name, title] of Object.entries(data.Titles)) rows.push([[name_of(title), write(data.Values[name][k], digits[name], unit_of(title))]]);
        write_pairs($("gpr-point"), `Line ${data.Lines[data.Code[k]]}`, rows);
    }

    // ------------------------------------------------------------------------
    // Profile.
    // ------------------------------------------------------------------------
    // The shown value along the chosen line, against the distance from its first point. With all lines, the lines stand one after the other, with a thin line where each starts. The elevation stands below, on the same distance.
    // Many points share a pixel, so only the lowest and the highest value of each pixel are drawn. A closer view is thinned anew.
    function thin(array, start, stop, from, to, wide) {
        const x = [], y = [], origin = data.Along[start], per = wide / Math.max(to - from, 1e-9), { Along, Segment } = data;
        let column = null, segment = null, low = -1, high = -1;
        const flush = () => {
            if (low < 0) return;
            for (const k of low === high ? [low] : low < high ? [low, high] : [high, low]) { x.push(Along[k] - origin); y.push(array[k]); }
            low = high = -1;
        };
        for (let k = start; k < stop; k++) {
            const place = Along[k] - origin;
            if (place < from || place > to) continue;
            const here = Math.floor((place - from) * per);
            if (Segment[k] !== segment) {
                flush();
                if (segment !== null) { x.push(place); y.push(null); }
                [segment, column] = [Segment[k], here];
            } else if (here !== column) { flush(); column = here; }
            if (!isFinite(array[k])) { flush(); if (y.length && y[y.length - 1] !== null) { x.push(place); y.push(null); } continue; }
            if (low < 0 || array[k] < array[low]) low = k;
            if (high < 0 || array[k] > array[high]) high = k;
        }
        flush();
        return { x, y };
    }
    function draw_profile() {
        const [start, stop] = part(), reach = data.Along[stop - 1] - data.Along[start], every = line() < 0, title = chosen_title(), name = key(), array = values();
        const useful = "Elevation" in data.Values && name !== "Elevation" && reach > 0, shows = useful && $("gpr-terrain").checked;
        $("gpr-terrain-box").hidden = !useful;
        shown = null;
        drawn = { start, stop, reach };
        if (!(reach > 0)) return profile.draw(() => text_chart(safe(title), every ? "No profile:\nthe lines have no length." : `No profile:\n${title} has no length.`));
        const [lowest, highest] = ends(array.slice(start, stop).filter((value) => isFinite(value)));
        if (!isFinite(lowest)) return profile.draw(() => text_chart(safe(title), `The table has no ${Value_Words[name] || name}\nfor ${chosen_name()}.`));
        const slack = (highest - lowest || Math.abs(highest) || 1) * 0.05, edge = reach * 0.01, terrain = shows ? data.Values.Elevation : null;
        const [bottom, top] = shows ? ends(terrain.slice(start, stop).filter((value) => isFinite(value))) : [0, 1], hill = shows && isFinite(bottom);
        profile.draw((width) => {
            const [from, to] = shown || [-edge, reach + edge], line_part = thin(array, start, stop, from, to, width);
            const traces = [{ type: "scatter", ...line_part, mode: data.Sparse ? "markers" : "lines", line: { color: Line_Color, width: 1.2 }, marker: { color: Line_Color, size: 5 }, connectgaps: false, hoverinfo: "skip" }];
            if (hill) traces.push({ type: "scatter", ...thin(terrain, start, stop, from, to, width), mode: "lines", line: { color: Axis_Color, width: 1 }, fill: "tozeroy", fillcolor: Terrain_Color, connectgaps: false, hoverinfo: "skip", yaxis: "y2" });
            const shapes = every && data.Lines.length > 1 && data.Lines.length <= Most_Lines ? Array.from(data.Starts.slice(1, -1), (k) => ({ type: "line", x0: data.Along[k], x1: data.Along[k], y0: 0, y1: 1, xref: "x", yref: "paper", line: { color: Border, width: 1 }, layer: "below" })) : [];
            const layout = make_layout(safe(title), { shapes, hovermode: false, uirevision: `${name} ${line()} ${path}`, xaxis: make_axis(every ? "Distance along the lines (km)" : "Distance along the line (km)", { range: [from, to], anchor: hill ? "y2" : "y", showgrid: false }), yaxis: make_axis(short_title(data.Titles[name]), { range: [lowest - slack, highest + slack], domain: hill ? [0.38, 1] : [0, 1], fixedrange: false }) });
            if (hill) {
                layout.annotations = [panel_title("Elevation (m)", 0.26)];
                layout.yaxis2 = make_axis("", { range: [bottom - (top - bottom || 1) * 0.08, top + (top - bottom || 1) * 0.08], domain: [0, 0.26], nticks: 4, fixedrange: true });
            }
            requestAnimationFrame(place_marks);
            return { traces, layout };
        });
    }
    // The user has zoomed or moved the profile: the line is thinned anew for the new view.
    function view_profile() {
        const axis = profile.box._fullLayout && profile.box._fullLayout.xaxis;
        if (!axis || !drawn) return;
        const [from, to] = axis.range.map(Number), edge = drawn.reach * 0.01;
        const next = Math.abs(from + edge) < 1e-6 * drawn.reach && Math.abs(to - drawn.reach - edge) < 1e-6 * drawn.reach ? null : [from, to];
        if (String(next) === String(shown)) return place_marks();
        shown = next;
        profile.render();
    }
    // The place of a point of the table on the profile in pixels, or null when it is not in the view.
    function profile_place(index) {
        const layout = profile.box._fullLayout, value = data && values()[index];
        if (!layout || !layout.xaxis || layout.xaxis.visible === false || !drawn || !(drawn.reach > 0) || index < drawn.start || index >= drawn.stop || !isFinite(value)) return null;
        const x = layout.xaxis.d2p(data.Along[index] - data.Along[drawn.start]), y = layout.yaxis.d2p(value);
        return x >= -1 && x <= layout.xaxis._length + 1 && y >= -1 && y <= layout.yaxis._length + 1 ? [layout.xaxis._offset + x, layout.yaxis._offset + y] : null;
    }
    function put_dot(dot, place) {
        dot.hidden = !place;
        if (place) Object.assign(dot.style, { left: `${place[0]}px`, top: `${place[1]}px` });
    }
    const place_marks = () => put_dot($("gpr-profile-mark"), point === null ? null : profile_place(point));
    // The point of the profile nearest to the cursor along the distance, or null when the cursor is not on the plot.
    function profile_point(event) {
        const layout = profile.box._fullLayout;
        if (!data || !layout || !layout.xaxis || !drawn || !(drawn.reach > 0)) return null;
        const frame = profile.box.getBoundingClientRect(), x = event.clientX - frame.left - layout.xaxis._offset, y = event.clientY - frame.top;
        if (x < 0 || x > layout.xaxis._length || y < layout._size.t || y > layout._size.t + layout._size.h) return null;
        const place = layout.xaxis.p2d(x) + data.Along[drawn.start];
        let low = drawn.start, high = drawn.stop - 1;
        while (low < high) { const middle = (low + high) >> 1; if (data.Along[middle] < place) low = middle + 1; else high = middle; }
        return low > drawn.start && place - data.Along[low - 1] < data.Along[low] - place ? low - 1 : low;
    }
    function read_profile(event) {
        const index = profile_point(event);
        if (index === null) return leave_profile();
        const place = profile_place(index), [name, distance, value] = point_texts(index), tip = $("gpr-profile-tip");
        put_dot($("gpr-profile-ring"), place);
        tip.hidden = !place;
        if (place) {
            tip.replaceChildren(make("b", { text: write(values()[index], digits[key()], unit_of(data.Titles[key()])) }), make("div", { text: `${name}, ${along_line(index).toFixed(3)} km` }));
            Object.assign(tip.style, { left: `${Math.min(Math.max(place[0], 70), profile.box.clientWidth - 80)}px`, top: `${place[1]}px` });
            tip.classList.toggle("below", place[1] < 70);
        }
        ring.show(data.Longitude[index], data.Latitude[index]);
        Page.say("gpr", [name, distance, value, place_text(data.Longitude[index], data.Latitude[index])]);
    }
    function leave_profile() {
        for (const id of ["gpr-profile-ring", "gpr-profile-tip"]) $(id).hidden = true;
        if (data) leave_map();
    }

    // ------------------------------------------------------------------------
    // Statistics, histogram, elevation and the table of the lines.
    // ------------------------------------------------------------------------
    function write_statistics() {
        const [start, stop] = part(), title = data.Titles[key()], places = digits[key()], unit = unit_of(title), found = summarize(values(), start, stop), size = stop - start;
        const text = (item) => write(found[item], places, unit);
        write_pairs($("gpr-statistics"), `${name_of(title)} of ${chosen_name()}`, [[["Mean", text("Mean")], ["Median", text("Median")]], [["Lowest", text("Lowest")], ["Highest", text("Highest")]], [["10th pct.", text("Low")], ["90th pct.", text("High")]],
            [["Std. dev.", text("Deviation")], ["Lines", line() < 0 ? comma(data.Lines.length) : "1"]], [["Points", comma(found.Points) + (found.Points === size ? "" : ` of ${comma(size)}`)], ["Track", distance_text(track())]]]);
    }
    function draw_tab() {
        if (!data) return;
        if (tabs.shown === "gpr-histogram-page") draw_histogram();
        else if (tabs.shown === "gpr-relation-page") draw_relation();
    }
    // Histogram of the shown value for the chosen lines, with its mean and median. The bars have the colors of the map and span the whole table, so that the lines can be compared. With one line chosen, a gray outline shows all lines.
    function draw_histogram() {
        const [start, stop] = part(), title = data.Titles[key()], places = digits[key()], unit = unit_of(title), found = summarize(values(), start, stop), name = safe(chosen_title());
        if (!found.Points) return histogram.draw(() => text_chart(name, `The table has no ${Value_Words[key()] || key()}\nfor ${chosen_name()}.`));
        const [low, high] = whole.High > whole.Low ? [whole.Low, whole.High] : [whole.Low - 0.5, whole.High + 0.5], edges = Array.from({ length: Bars + 1 }, (part, k) => low + (high - low) * k / Bars), [first, last] = range.values;
        const chart = histogram_chart({ title: name, edges, shares: make_shares(values(), edges, start, stop), colors: Value_Colors[key()] || Other_Colors, low: first, high: last, mean: [found.Mean, `Mean ${write(found.Mean, places, unit)}`], median: [found.Median, `Median ${write(found.Median, places, unit)}`], axis: short_title(title), unit, outline: line() < 0 ? null : make_shares(values(), edges), share_axis: "Share of points (%)", places: Math.min(places + 1, Most_Digits) });
        histogram.draw(() => chart);
    }
    // The shown value against elevation for the chosen lines: points, the mean of each elevation band, and the fitted straight line with its gradient for each 100 m of elevation.
    function draw_relation() {
        const [start, stop] = part(), title = data.Titles[key()], name = safe(chosen_title()), array = values(), terrain = data.Values.Elevation;
        if (!terrain || key() === "Elevation") return relation.draw(() => text_chart(name, terrain ? "Choose another value to see\nhow it changes with elevation." : No_Elevation));
        const x = [], y = [];
        for (let k = start; k < stop; k++) if (isFinite(terrain[k]) && isFinite(array[k])) { x.push(terrain[k]); y.push(array[k]); }
        const [low, high] = ends(x), size = x.length;
        if (size < 2 || !(high > low)) return relation.draw(() => text_chart(name, `Too few points with ${Value_Words[key()] || key()}\nand elevation for ${chosen_name()}.`));
        // The mean of each band stands at the mean elevation of its points.
        const step = round_step(high - low, Relation_Bands), bands = new Map();
        let sum_x = 0, sum_y = 0;
        for (let k = 0; k < size; k++) {
            sum_x += x[k]; sum_y += y[k];
            const number = Math.floor(x[k] / step), band = bands.get(number) || [0, 0, 0];
            band[0] += x[k]; band[1] += y[k]; band[2]++;
            bands.set(number, band);
        }
        let xx = 0, xy = 0, yy = 0;
        for (let k = 0; k < size; k++) { const a = x[k] - sum_x / size, b = y[k] - sum_y / size; xx += a * a; xy += a * b; yy += b * b; }
        const slope = xy / xx, fit = yy > 0 ? xy * xy / (xx * yy) : 0, unit = unit_of(title), every = Math.max(1, Math.floor(size / Relation_Points)), pick = (values) => values.filter((value, k) => k % every === 0), means = [...bands.keys()].sort((a, b) => a - b).map((number) => bands.get(number)), places = digits[key()];
        const value_text = (value) => write(value, places, unit), steep = general(Math.abs(slope * 100), 3);
        const traces = [
            { type: "scatter", mode: "markers", x: pick(x), y: pick(y), marker: { color: Sky, size: 4, opacity: 0.35 }, showlegend: false, hoverinfo: "skip" },
            { type: "scatter", mode: "lines", x: [low, high], y: [low, high].map((value) => sum_y / size + slope * (value - sum_x / size)), line: { color: Rock, width: 2 }, name: `${slope < 0 ? "-" : "+"}${steep}${unit ? ` ${safe(unit)}` : ""} per 100 m (R² ${fit.toFixed(2)})`, hoverinfo: "skip" },
            { type: "scatter", mode: "markers", x: means.map((band) => band[0] / band[2]), y: means.map((band) => band[1] / band[2]), marker: { color: "#ffffff", size: 9, line: { color: Rock, width: 1.8 } }, name: `Mean of each ${general(step, 6)} m band`, customdata: means.map((band) => [value_text(band[1] / band[2]), comma(band[0] / band[2]), comma(band[2])]), hovertemplate: "<b>%{customdata[0]}</b><br>at %{customdata[1]} m, %{customdata[2]} points<extra></extra>" }];
        relation.draw(() => ({ traces, layout: make_layout(name, { showlegend: true, xaxis: make_axis(short_title(data.Titles.Elevation), { showgrid: false }), yaxis: make_axis(short_title(title)) }) }));
    }
    // The table of the lines: the statistics of the shown value for all lines together and for each line.
    function fill_lines() {
        const title = data.Titles[key()], places = digits[key()], row = (name, start, stop, length) => { const found = summarize(values(), start, stop); return [name, found.Points, length / 1000, found.Mean, found.Median, found.Deviation, found.Lowest, found.Highest]; };
        table = [row("All lines", 0, data.Code.length, data.Track), ...data.Lines.map((name, k) => row(name, data.Starts[k], data.Starts[k + 1], data.Lengths[k]))];
        fill_table($("gpr-lines"), ["Line", "Points", "Length", "Mean", "Median", "Std. dev.", "Lowest", "Highest"], table.slice(0, Most_Lines + 1).map((cells) => [cells[0], comma(cells[1]), comma(cells[2], 2), ...cells.slice(3).map((value) => (isFinite(value) ? write(value, places) : ""))]), { chosen: line() + 1, pick: (k) => { $("gpr-line").value = k - 1; change_line(); } });
        $("gpr-lines-note").textContent = `${title} of each line, and its length in km.${table.length <= Most_Lines + 1 ? "" : ` The first ${Most_Lines} of ${comma(table.length - 1)} lines show. The saved table has all.`}`;
    }
    function save_lines() {
        const title = data.Titles[key()], cell = (text) => (/[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text), number = (value) => general(value, 6);
        const rows = [["Line", "Points", "Length (km)", ...["Mean", "Median", "Standard deviation", "Lowest", "Highest"].map((name) => `${name} ${title}`)], ...table.map((cells) => [cells[0], String(cells[1]), ...cells.slice(2).map(number)])];
        save_file(`${data.Name.replace(/\.[^.]*$/, "")} ${name_of(title)} of the lines.csv`, "\ufeff" + rows.map((row) => row.map(cell).join(",")).join("\r\n") + "\r\n", "text/csv");
    }

    // ------------------------------------------------------------------------
    // Start.
    // ------------------------------------------------------------------------
    function start() {
        canvas = new Map_Canvas($("gpr-map"));
        points_layer = canvas.add_layer(draw_points);
        ring = canvas.make_dot(11, Sky);
        mark = canvas.make_dot(13, Rock);
        Object.assign(canvas, { moved: read_map, left: leave_map, clicked: click_map });
        [profile, histogram, relation] = [["gpr-profile", "Profile"], ["gpr-histogram", "Histogram"], ["gpr-relation", "Change with elevation"]].map(([id, name]) => new Chart($(id), name));
        profile.viewed = view_profile;
        range = make_range($("gpr-range"), change_range);
        tabs = make_tabs($("gpr-tabs"), draw_tab_later);
        Map_Canvas.fill_base_list($("gpr-base"));
        $("gpr-upload").addEventListener("click", () => choose_files({ accept: ".csv" }, ([file]) => open_file(file)));
        $("gpr-remove").addEventListener("click", remove_data);
        $("gpr-change").addEventListener("click", change_crs);
        $("gpr-value").addEventListener("change", change_value);
        $("gpr-line").addEventListener("change", change_line);
        $("gpr-terrain").addEventListener("change", draw_profile);
        $("gpr-save").addEventListener("click", save_lines);
        const box = $("gpr-profile-box");
        let from = null;
        box.addEventListener("mousemove", read_profile);
        box.addEventListener("mouseleave", leave_profile);
        // A click on the profile chooses its point. A drag is a zoom of the chart.
        box.addEventListener("pointerdown", (event) => { from = [event.clientX, event.clientY]; }, true);
        box.addEventListener("click", (event) => { const index = profile_point(event); if (index !== null && from && Math.hypot(event.clientX - from[0], event.clientY - from[1]) < 4 && !event.target.closest(".modebar")) choose_point(index); }, true);
        show_empty();
    }
    const draw_tab_later = () => { if (tabs) draw_tab(); };
    return { start, get data() { return data; }, listen: (listener) => listeners.push(listener), open_file };
})();
