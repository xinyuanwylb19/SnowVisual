// Created on Dec 27, 2026, Author: Xinyuan Wei.
// The charts of the page (Plotly), in the style of the figures of the desktop app.
//     const chart = new Chart(box, "SWE profile");       A chart in an element of the page. The name is that of a saved picture.
//     chart.draw((width, height) => ({ traces, layout }));   Draw the chart, now or when its element shows, and again when its size changes. With fixed: true, its view cannot be moved.
"use strict";

// ----------------------------------------------------------------------------
// Style.
// ----------------------------------------------------------------------------
// Times New Roman for all figure text, at one size. The grid is light, so that the data stand out.
const Chart_Font = { family: "Times New Roman, Times, serif", size: 14, color: "#000000" };
const Grid_Color = "#e9edf2", Axis_Color = "#8d99a6", Terrain_Color = "#cfd8e3", Line_Color = Sky;
// Plotly reads some signs of a text as a style. The names of files, lines and columns are shown letter by letter.
const safe = (text) => String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
// The title of an axis, cut when it is a long column name.
const Title_Length = 32;
const short_title = (title) => safe(title.length <= Title_Length ? title : title.slice(0, Title_Length - 3) + "...");
// An axis with its title. More holds other settings of Plotly.
const make_axis = (title, more = {}) => ({ title: { text: title, standoff: 8 }, showline: true, linecolor: Axis_Color, ticks: "outside", ticklen: 4, tickcolor: Axis_Color, gridcolor: Grid_Color, zeroline: false, automargin: true, separatethousands: true, ...more });
// The layout of a chart: its title on the left, and its legend in a row above the plot.
function make_layout(title, more = {}) {
    const legend = more.showlegend;
    return {
        font: Chart_Font, paper_bgcolor: "#ffffff", plot_bgcolor: "#ffffff", margin: { l: 58, r: 14, t: legend ? 52 : 30, b: 46 }, showlegend: false, hovermode: "closest", dragmode: "zoom", bargap: 0,
        title: { text: title, x: 0, xref: "paper", xanchor: "left", y: 1, yref: "container", yanchor: "top", pad: { t: 8 }, font: { size: 14 } },
        legend: { orientation: "h", x: 0, xanchor: "left", y: 1, yanchor: "bottom", bgcolor: "rgba(255, 255, 255, 0)", font: { size: 13 }, itemclick: false, itemdoubleclick: false },
        hoverlabel: { bgcolor: "#ffffff", bordercolor: Border, font: { family: "Segoe UI, sans-serif", size: 12.5, color: Rock } }, ...more
    };
}
// The title of a chart, and that of its x axis, stand on two lines when they are longer than a narrow plot, with the unit on the second line when that is enough.
// A letter takes about so many pixels, and a second line of the title makes the space above the plot so much higher. Plotly sets the first of two lines higher than a single one, so there is more space above it.
const Letter_Width = 6.6, Line_Height = 17, Title_Height = 28, Folded_Top = 13;
function fold_title(text, width) {
    if (text.includes("<") || text.length * Letter_Width <= width) return text;
    const unit = text.lastIndexOf(" ("), spaces = [...text.matchAll(/ /g)].map((space) => space.index), middle = spaces.sort((a, b) => Math.abs(a - text.length / 2) - Math.abs(b - text.length / 2))[0], place = unit > 0 && unit * Letter_Width <= width ? unit : middle;
    return place ? `${text.slice(0, place)}<br>${text.slice(place + 1)}` : text;
}
// The title of a low panel of a chart, above its upper left corner: a turned title would be longer than the panel. The top is the upper end of the panel, from 0 to 1.
const panel_title = (text, top) => ({ text, x: 0, y: top, xref: "paper", yref: "paper", xanchor: "left", yanchor: "bottom", showarrow: false, font: { size: 13 } });
// A chart that has only a text, for data that cannot be drawn.
const text_chart = (title, text) => ({ traces: [], layout: make_layout(title, { xaxis: { visible: false }, yaxis: { visible: false }, annotations: [{ text: safe(text).replace(/\n/g, "<br>"), x: 0.5, y: 0.5, xref: "paper", yref: "paper", showarrow: false, font: { size: 15 } }] }) });
// A line across the plot with a legend entry, for a mean or a median.
const cross_line = (x, top, name, dash = "solid") => ({ type: "scatter", mode: "lines", x: [x, x], y: [0, top], name, line: { color: Rock, width: 1.5, dash }, hoverinfo: "skip" });

// ----------------------------------------------------------------------------
// Chart.
// ----------------------------------------------------------------------------
class Chart {
    constructor(box, name) {
        Object.assign(this, { box, name, build: null, wired: false, picked: null, viewed: null });
        box.classList.add("chart");
        new ResizeObserver(() => { if (this.build && (box.clientWidth !== this.width || box.clientHeight !== this.height)) this.render(); }).observe(box);
    }
    draw(build) {
        this.build = build;
        this.render();
    }
    render() {
        const width = this.width = this.box.clientWidth, height = this.height = this.box.clientHeight;
        if (width < 60 || height < 60) return;
        const { traces, layout: given, fixed } = this.build(width, height), layout = { ...given }, title = fold_title(layout.title.text, width - layout.margin.l);
        if (title !== layout.title.text) Object.assign(layout, { title: { ...layout.title, text: title, pad: { t: Folded_Top } }, margin: { ...layout.margin, t: layout.margin.t + Line_Height } });
        if (layout.xaxis && layout.xaxis.title) layout.xaxis = { ...layout.xaxis, title: { ...layout.xaxis.title, text: fold_title(layout.xaxis.title.text, width - layout.margin.l - layout.margin.r) } };
        const buttons = traces.length ? "hover" : false;
        Plotly.react(this.box, traces, { ...layout, width, height }, { displaylogo: false, displayModeBar: buttons, modeBarButtons: [fixed ? ["toImage"] : ["zoom2d", "pan2d", "resetScale2d", "toImage"]], toImageButtonOptions: { format: "png", scale: Picture_Scale, filename: this.name }, doubleClick: "reset" });
        // A legend with more rows than the space above the plot has moves the plot down, so that it does not cover the title.
        const legend = this.box.querySelector(".legend .bg"), top = legend ? Title_Height + (title === layout.title.text && title.includes("<br>") ? Line_Height : 0) + Number(legend.getAttribute("height")) : 0;
        if (top > layout.margin.t + 1) Plotly.relayout(this.box, { "margin.t": top });
        if (this.wired) return;
        this.wired = true;
        // A click on a bar or a point, and a change of the view by the user.
        this.box.on("plotly_click", (event) => { if (this.picked) this.picked(event.points[0]); });
        this.box.on("plotly_relayout", (change) => { if (this.viewed && Object.keys(change).some((key) => /axis\d*\.(range|autorange)/.test(key))) this.viewed(); });
    }
    clear() {
        this.build = null;
        if (this.wired) Plotly.purge(this.box);
        this.wired = false;
    }
}

// ----------------------------------------------------------------------------
// Charts that two tabs or more have.
// ----------------------------------------------------------------------------
// Histogram: the share of the values in each bar, in the colors of the map, with the mean and the median. More traces, such as an outline, can be given.
function histogram_chart({ title, edges, shares, colors, low, high, mean, median, axis, unit, outline = null, share_axis, top = null, places = null }) {
    const middles = shares.map((share, k) => (edges[k] + edges[k + 1]) / 2), highest = top || 1.06 * Math.max(...shares, ...(outline || [0])), edge = places === null ? step_digits(edges[1] - edges[0]) + 1 : places;
    const traces = [{ type: "bar", x: middles, y: shares, width: shares.map((share, k) => edges[k + 1] - edges[k]), marker: { color: middles.map((value) => color_text(colors, color_step(value, low, high))), line: { color: "#ffffff", width: 0.7 } }, showlegend: false, customdata: shares.map((share, k) => `${comma(edges[k], edge)} to ${comma(edges[k + 1], edge)}${unit ? ` ${safe(unit)}` : ""}`), hovertemplate: "<b>%{y:.2f}%</b><br>%{customdata}<extra></extra>" }];
    if (outline) traces.push({ type: "scatter", mode: "lines", x: Array.from({ length: 2 * edges.length }, (part, k) => edges[k >> 1]), y: Array.from({ length: 2 * edges.length }, (part, k) => (k === 0 || k === 2 * edges.length - 1 ? 0 : outline[(k - 1) >> 1])), name: "All lines", line: { color: Muted, width: 1 }, hoverinfo: "skip" });
    traces.push(cross_line(mean[0], highest, safe(mean[1])), cross_line(median[0], highest, safe(median[1]), "dash"));
    return { traces, layout: make_layout(title, { showlegend: true, xaxis: make_axis(axis, { range: [edges[0], edges[edges.length - 1]], showgrid: false }), yaxis: make_axis(share_axis, { range: [0, highest] }) }) };
}
// Shares in percent of the numbers of an array from one place to another between the edges. The last bar has its upper edge too.
function make_shares(values, edges, start = 0, stop = values.length) {
    const bars = edges.length - 1, low = edges[0], width = (edges[bars] - low) / bars, counts = new Array(bars).fill(0);
    let size = 0;
    for (let k = start; k < stop; k++) {
        const value = values[k];
        if (!isFinite(value)) continue;
        size++;
        let bar = Math.min(Math.max(Math.floor((value - low) / width), 0), bars - 1);
        // The edges are not exact decimal numbers, so a value next to an edge is compared with the edge itself.
        if (value < edges[bar] && bar > 0) bar--;
        else if (bar < bars - 1 && value >= edges[bar + 1]) bar++;
        counts[bar]++;
    }
    return counts.map((number) => (size ? 100 * number / size : 0));
}
