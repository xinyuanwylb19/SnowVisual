// Created on Dec 27, 2026, Author: Xinyuan Wei.
// Colors, number texts, statistics and interface parts that all tabs of the page use.
"use strict";

// ----------------------------------------------------------------------------
// Colors.
// ----------------------------------------------------------------------------
// The interface colors from the icefield photo: sky blue, snow and dark rock. They are those of css/styles.css.
const Sky = "#3e68a7", Rock = "#1c2633", Muted = "#5b6b7f", Border = "#d3dde9", Ground = "#e6e9ed", Mapped = "#c6d8ef", Gold = "#b8a100";
// A color scale from its colors at even steps, or at given places from 0 to 1. It is a table of 256 colors with red, green and blue in turn.
function make_colors(colors, places = colors.map((color, k) => k / (colors.length - 1))) {
    const parts = colors.map((color) => [1, 3, 5].map((k) => parseInt(color.slice(k, k + 2), 16))), table = new Uint8Array(256 * 3);
    for (let k = 0; k < 256; k++) {
        const place = k / 255;
        let step = 0;
        while (step < places.length - 2 && place > places[step + 1]) step++;
        const share = Math.min(Math.max((place - places[step]) / (places[step + 1] - places[step]), 0), 1);
        for (let part = 0; part < 3; part++) table[3 * k + part] = Math.round(parts[step][part] + (parts[step + 1][part] - parts[step][part]) * share);
    }
    return table;
}
// The cold-to-warm colors of the paper figures, those of a difference from the mean of all maps, and the red and blue of a change of SWE. Elevation and all other values of a GPR table have colors of their own.
const Swe_Colors = make_colors(["#08306b", "#2171b5", "#1c9099", "#41ab5d", "#b8a100"]);
const Difference_Colors = make_colors(["#8e2a1a", "#d2715a", "#b4bcc6", "#6d8fc7", "#27477f"]);
const Change_Colors = make_colors(["#67001f", "#b1182b", "#d6604d", "#f3a481", "#fddbc7", "#f6f7f7", "#d1e5f0", "#90c4dd", "#4393c3", "#2065ab", "#053061"]);
const Elevation_Colors = make_colors(["#000000", "#ffa167", "#ffc77f"], [0, 0.8095, 1]);
const Other_Colors = make_colors(["#440154", "#470d60", "#48186a", "#482374", "#472d7b", "#453781", "#424086", "#3e4989", "#3b528b", "#375b8d", "#33638d", "#2f6b8e", "#2c728e", "#297a8e", "#26828e", "#23898e", "#21918c", "#1f988b", "#1fa088", "#22a785", "#28ae80", "#32b67a", "#3fbc73", "#4ec36b", "#5ec962", "#70cf57", "#84d44b", "#98d83e", "#addc30", "#c2df23", "#d8e219", "#ece51b", "#fde725"]);
// The colors of the survey years.
const Year_Colors = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#D55E00", "#56B4E9", "#F0E442", "#000000"];
// The place of a value in a color table, and a color of the table as text.
const color_step = (value, low, high) => Math.min(Math.max(Math.floor((value - low) / (high - low) * 256), 0), 255);
const color_text = (colors, step) => `rgb(${colors[3 * step]}, ${colors[3 * step + 1]}, ${colors[3 * step + 2]})`;

// ----------------------------------------------------------------------------
// Numbers and their texts.
// ----------------------------------------------------------------------------
// A number with its decimals and with commas in the thousands. A number that rounds to zero has no sign.
function comma(value, digits = 0) {
    const text = Math.abs(value).toFixed(digits), [whole, part] = text.split(".");
    return (value < 0 && Number(text) !== 0 ? "-" : "") + whole.replace(/\B(?=(\d{3})+$)/g, ",") + (part ? `.${part}` : "");
}
// A number with its sign. A number that rounds to zero has none.
function signed(value, digits) {
    const text = Math.abs(value).toFixed(digits);
    return (Number(text) === 0 ? "" : value < 0 ? "-" : "+") + text;
}
// A number with so many digits in all, and with a power of ten when it is very large or very small.
function general(value, digits) {
    if (!isFinite(value)) return "";
    if (value === 0) return "0";
    const [number, power] = value.toExponential(digits - 1).split("e"), short = (text) => (text.includes(".") ? text.replace(/\.?0+$/, "") : text);
    if (Number(power) < -4 || Number(power) >= digits) return `${short(number)}e${power[0]}${power.slice(1).padStart(2, "0")}`;
    return short(value.toFixed(digits - 1 - Number(power)));
}
// A number of things with their name, which is in the plural for all numbers but one.
const count = (number, name) => `${comma(number)} ${name}${number === 1 ? "" : "s"}`;
// Degrees with the hemisphere letter, such as 134.25°W.
const degrees = (value, sides, digits) => `${digits === undefined ? general(Math.abs(value), 6) : Math.abs(value).toFixed(digits)}°${value < 0 ? sides[0] : sides[1]}`;
const place_text = (lon, lat, digits = 4) => `${degrees(lat, "SN", digits)}, ${degrees(lon, "WE", digits)}`;
// A distance in metres as text: in m below 1 km, and in km from there.
const distance_text = (distance) => (distance < 1000 ? `${comma(distance)} m` : distance < 1e5 ? `${comma(distance / 1000, 1)} km` : `${comma(distance / 1000)} km`);
// The unit of a value from its title, such as m w.e. from SWE (m w.e.), and the title without the unit.
const unit_of = (title) => (title.match(/ \(([^()]*)\)$/) || ["", ""])[1];
const name_of = (title) => title.replace(/ \([^()]*\)$/, "");
// A step of 1, 2 or 5 times a power of ten, so that a span has about the given number of steps.
function round_step(span, steps) {
    const size = 10 ** Math.floor(Math.log10(span / steps));
    return size * [1, 2, 5, 10].find((times) => times * size >= span / steps * (1 - 1e-12));
}
// The decimals that a step needs.
const step_digits = (step) => Math.max(0, -Math.floor(Math.log10(step) + 1e-9));

// ----------------------------------------------------------------------------
// Statistics.
// ----------------------------------------------------------------------------
// A percentile of sorted numbers, with the straight line between two neighbors.
function percentile(sorted, share) {
    const place = (sorted.length - 1) * share / 100, low = Math.floor(place), high = Math.min(low + 1, sorted.length - 1);
    return sorted[low] + (sorted[high] - sorted[low]) * (place - low);
}
// Statistics of the numbers of an array from one place to another. Gaps are left out. The standard deviation is that of a sample, and needs two numbers.
function summarize(values, start = 0, stop = values.length) {
    const sorted = values.slice(start, stop).filter((value) => isFinite(value)).sort(), size = sorted.length;
    if (!size) return { Points: 0, Mean: NaN, Median: NaN, Deviation: NaN, Lowest: NaN, Highest: NaN, Low: NaN, High: NaN };
    let sum = 0, squares = 0;
    for (const value of sorted) sum += value;
    const mean = sum / size;
    for (const value of sorted) squares += (value - mean) ** 2;
    return { Points: size, Mean: mean, Median: percentile(sorted, 50), Deviation: size > 1 ? Math.sqrt(squares / (size - 1)) : NaN, Lowest: sorted[0], Highest: sorted[size - 1], Low: percentile(sorted, 10), High: percentile(sorted, 90) };
}

// ----------------------------------------------------------------------------
// Interface parts.
// ----------------------------------------------------------------------------
const $ = (id) => document.getElementById(id);
// Make an element. The options are its attributes, its text, and its events, such as { class: "note", text: "Hello", onclick: work }.
function make(tag, options = {}, ...children) {
    const element = document.createElement(tag);
    for (const [key, value] of Object.entries(options)) {
        if (value === undefined || value === null || value === false) continue;
        if (key === "text") element.textContent = value;
        else if (key.startsWith("on")) element.addEventListener(key.slice(2), value);
        else element.setAttribute(key, value === true ? "" : value);
    }
    element.append(...children.flat().filter((child) => child !== null && child !== undefined));
    return element;
}
// Fill a list with pairs of a value and a text, and choose a value when the list has it, or else the first one.
function fill_list(list, items, chosen) {
    list.replaceChildren(...items.map(([value, text]) => make("option", { value, text })));
    list.value = items.some(([value]) => String(value) === String(chosen)) ? chosen : items.length ? items[0][0] : "";
}
// Names with their values, under a title. In a low card two pairs stand side by side. A pair with a long value has a row of its own.
const Pair_Letters = 12;
function write_pairs(box, title, rows) {
    const cells = [];
    for (const row of rows) {
        const side = row.length === 2 && row.every(([name, value]) => String(value).length <= Pair_Letters);
        for (const [name, value, kind] of row) cells.push(make("dt", { text: name }), make("dd", { text: value, class: [side ? "" : "wide", kind || ""].join(" ").trim() }));
    }
    box.replaceChildren(make("h4", { text: title }), make("dl", { class: rows.some((row) => row.length === 2) ? "pairs two" : "pairs" }, cells));
}
// A line of gray text in the place of values.
const write_guide = (box, text) => box.replaceChildren(make("p", { class: "note", text }));
// A table of texts. The first column stands on the left and the others on the right. Pick is called with the number of a clicked row.
function fill_table(table, head, rows, { pick = null, chosen = -1 } = {}) {
    const body = make("tbody", {}, rows.map((row, k) => {
        const line = make("tr", { class: k === chosen ? "chosen" : null }, row.map((text) => make("td", { text })));
        if (pick) {
            line.tabIndex = 0;
            line.addEventListener("click", () => pick(k));
            line.addEventListener("keydown", (event) => { if (event.key === "Enter") pick(k); });
        }
        return line;
    }));
    table.classList.toggle("picks", Boolean(pick));
    table.replaceChildren(make("thead", {}, make("tr", {}, head.map((text) => make("th", { text })))), body);
}
function choose_row(table, chosen) {
    const rows = [...table.querySelectorAll("tbody tr")];
    rows.forEach((row, k) => row.classList.toggle("chosen", k === chosen));
    const box = table.parentElement, row = rows[chosen];
    if (row && box.scrollHeight > box.clientHeight) box.scrollTop = Math.max(0, row.offsetTop - box.clientHeight / 2);
}
// The guide of a plot that has nothing to show: a title, and a list. A line that starts with a number keeps it as its mark, and the name before its colon is bold.
function write_plot_guide(box, text) {
    const [title, ...lines] = text.split("\n").filter((line) => line.trim());
    box.replaceChildren(make("div", { class: "guide-card" }, make("h3", { text: title }), lines.length ? make("ul", {}, lines.map((line) => {
        const step = line.match(/^(\d+) ([^:]+): (.*)$/);
        return step ? make("li", { "data-mark": step[1] }, make("b", { text: step[2] }), `: ${step[3]}`) : make("li", { "data-mark": "•", text: line });
    })) : null));
}
// The thin progress bar of a step: its share from 0 to 1, a share below 0 for a step that does not know it, or null when no step runs.
function set_progress(bar, share) {
    bar.hidden = share === null;
    bar.classList.toggle("moving", share !== null && share < 0);
    bar.firstElementChild.style.width = share !== null && share >= 0 ? `${100 * share}%` : "";
}
// Inner tabs: buttons with data-page, and the pages with these ids. Shown is called with the id of the page after every change.
function make_tabs(bar, shown = () => {}) {
    const buttons = [...bar.querySelectorAll("[data-page]")];
    const choose = (page) => {
        for (const button of buttons) {
            const on = button.dataset.page === page;
            button.setAttribute("aria-selected", on);
            button.tabIndex = on ? 0 : -1;
            $(button.dataset.page).hidden = !on;
        }
        bar.dataset.shown = page;
        shown(page);
    };
    for (const [k, button] of buttons.entries()) {
        button.setAttribute("role", "tab");
        button.setAttribute("aria-controls", button.dataset.page);
        $(button.dataset.page).setAttribute("role", "tabpanel");
        button.addEventListener("click", () => choose(button.dataset.page));
        button.addEventListener("keydown", (event) => {
            const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
            if (!step) return;
            let next = k;
            do next = (next + step + buttons.length) % buttons.length; while (buttons[next].disabled);
            buttons[next].focus();
            choose(buttons[next].dataset.page);
        });
    }
    bar.setAttribute("role", "tablist");
    choose(bar.dataset.shown || buttons[0].dataset.page);
    return { choose, get shown() { return bar.dataset.shown; } };
}
// The two boxes of a color range with their Reset button. Changed is called with the low and the high end, which always stays above the low end.
function make_range(box, changed) {
    const low = make("input", { type: "number", "aria-label": "Low end of the color range" }), high = make("input", { type: "number", "aria-label": "High end of the color range" });
    const reset = make("button", { type: "button", class: "plain", text: "Reset" });
    // The high end is at least so much above the low one. A centered range has the same number at both ends, with the other sign at the low one.
    const range = {
        first: [0, 1], step: 0.1, least: null, centered: false,
        // A new range with its steps. First is the range that Reset goes back to.
        set(values, first, step, tip) {
            Object.assign(range, { first, step });
            reset.title = tip || "";
            range.write(values);
            for (const part of [low, high]) part.step = step;
        },
        write(values) { [low.value, high.value] = values.map((value) => value.toFixed(step_digits(range.step))); },
        get values() {
            const start = low.value === "" || !isFinite(low.value) ? range.first[0] : Number(low.value), end = high.value === "" || !isFinite(high.value) ? range.first[1] : Number(high.value), least = range.least || range.step;
            return range.centered ? [-Math.max(Math.abs(end), least), Math.max(Math.abs(end), least)] : [start, Math.max(end, start + least)];
        },
        set disabled(off) { for (const part of [low, high, reset]) part.disabled = off; }
    };
    const follow = (box, other) => { if (range.centered && box.value !== "" && isFinite(box.value)) other.value = (-Number(box.value)).toFixed(step_digits(range.step)); };
    low.addEventListener("input", () => { follow(low, high); changed("low"); });
    high.addEventListener("input", () => { follow(high, low); changed("high"); });
    reset.addEventListener("click", () => { range.write(range.first); changed("reset"); });
    box.replaceChildren(low, make("span", { text: "to" }), high, reset);
    return range;
}
// The window of the browser for files of the user. Choose is called with the chosen files. With folder, the user chooses a whole folder.
function choose_files({ accept = "", multiple = false, folder = false }, choose) {
    const input = make("input", { type: "file", accept: folder ? null : accept, multiple: multiple || folder, webkitdirectory: folder, hidden: true });
    input.addEventListener("change", () => { if (input.files.length) choose([...input.files]); input.remove(); });
    input.addEventListener("cancel", () => input.remove());
    document.body.append(input);
    input.click();
}
// Give a file to the user, as a download of the browser.
function save_file(name, parts, type = "application/octet-stream") {
    const address = URL.createObjectURL(parts instanceof Blob ? parts : new Blob([].concat(parts), { type }));
    make("a", { href: address, download: name.replace(/[\\/:*?"<>|]/g, "_") }).click();
    setTimeout(() => URL.revokeObjectURL(address), 60000);
}

// ----------------------------------------------------------------------------
// Dialogs.
// ----------------------------------------------------------------------------
// A dialog: a text, the controls, a line that says what is wrong or right, and the buttons. It gives the answer of read(), or null when the user has cancelled it.
// Check gives { Right, Text }, at once or later, and the OK button is on only while it finds nothing wrong.
function open_dialog({ text, controls = null, check = null, read = () => true, width = 440, ok = "OK", cancel = "Cancel", extra = null }) {
    return new Promise((resolve) => {
        const note = make("p", { class: "dialog-note" }), accept = make("button", { type: "submit", text: ok });
        const form = make("form", { method: "dialog" }, make("p", { class: "dialog-text", text }), controls, check ? note : null,
            make("div", { class: "dialog-buttons" }, extra, make("span", { class: "gap" }), accept, cancel ? make("button", { type: "button", class: "plain", text: cancel, onclick: () => dialog.close() }) : null));
        const dialog = make("dialog", { style: `width: ${width}px` }, form);
        let answer = null, asked = 0;
        const tell = async () => {
            if (!check) return;
            const turn = ++asked;
            let found = check();
            if (found instanceof Promise) {
                accept.disabled = true;
                found = await found;
            }
            // The user may have typed on in the meantime. Only the last answer counts.
            if (turn !== asked) return;
            note.className = `dialog-note ${found.Right ? "good" : "bad"}`;
            note.textContent = found.Text;
            accept.disabled = !found.Right;
        };
        form.addEventListener("input", tell);
        form.addEventListener("submit", (event) => { event.preventDefault(); if (!accept.disabled) { answer = read(); dialog.close(); } });
        dialog.addEventListener("close", () => { dialog.remove(); resolve(answer); });
        document.body.append(dialog);
        dialog.showModal();
        const first = controls && dialog.querySelector("input, select");
        if (first) { first.focus(); if (first.select) first.select(); } else accept.focus();
        tell();
    });
}
// A message to the user, and a question that is answered with yes or no.
const show_message = (text) => open_dialog({ text, cancel: null });
const ask_question = async (text, yes) => Boolean(await open_dialog({ text, ok: yes }));
