// Created on Dec 27, 2026, Author: Xinyuan Wei.
// The map of a tab: an online base map (Leaflet), the layers of the tab, a toolbar, a color bar, and a guide while the tab has no data.
//     const canvas = new Map_Canvas(box);                       A map in an element of the page.
//     canvas.set_guide(text);                                   While the tab has no data: the text stands in the place of the map.
//     canvas.show_extent([west, south, east, north]);           Once for new data. The Reset button goes back to this extent.
//     canvas.set_cells(place, values, colors, low, high, 0.85); The colors of a grid. The place is what runtime/Pictures.py gives.
//     canvas.add_layer(draw);                                   A layer that the tab draws by itself, such as many points: draw(context, view).
//     canvas.set_bar(colors, low, high, "SWE (m w.e.)");        The color bar below the map.
//     canvas.moved, canvas.left, canvas.clicked                 Functions of the tab for the cursor and for a click, with longitude and latitude.
"use strict";

// ----------------------------------------------------------------------------
// Parameters.
// ----------------------------------------------------------------------------
// Base maps: the address of their tiles, the credit that their owner asks for, and the deepest zoom that the page asks for. With blankTile=false, Esri gives no gray picture where it has no tile.
const Esri = "https://server.arcgisonline.com/ArcGIS/rest/services/";
const Base_Maps = {
    "Satellite": { Address: Esri + "World_Imagery/MapServer/tile/{z}/{y}/{x}?blankTile=false", Credit: "Esri, Vantor, Earthstar Geographics", Zoom: 19 },
    "Topographic": { Address: Esri + "World_Topo_Map/MapServer/tile/{z}/{y}/{x}?blankTile=false", Credit: "Esri, HERE, Garmin, USGS, NPS, NRCan", Zoom: 19 },
    "Shaded relief": { Address: Esri + "Elevation/World_Hillshade/MapServer/tile/{z}/{y}/{x}?blankTile=false", Credit: "Esri, Vantor, Airbus DS, USGS, NGA, NASA", Zoom: 16 },
    "Street map": { Address: "https://tile.openstreetmap.org/{z}/{x}/{y}.png", Credit: "© OpenStreetMap contributors", Zoom: 19 },
    "None": { Address: "", Credit: "", Zoom: 19 }
};
const Tile_Size = 256, Closest_Zoom = 21;
// Where a base map has no tile, the tile above it is shown in its place, enlarged. At most so many steps are taken up.
const Most_Steps = 8;
// Margin around the extent of the data, as a share of the extent, and the part of a layer that is drawn beyond each side of the map, so that a short move shows no empty edge.
const Extent_Margin = 0.03, Layer_Margin = 0.25;
// Milliseconds that a view must rest before the Back button keeps it.
const Rest_Time = 500;
// Saved pictures have so many pixels for one of the screen.
const Picture_Scale = 3;
const No_Base_Map = "Base map not available. Check the internet connection.";
const Figure_Font = "'Times New Roman', Times, serif";

// ----------------------------------------------------------------------------
// Places.
// ----------------------------------------------------------------------------
// The place of a longitude and a latitude on the web map: from 0 at 180°W to 1 at 180°E, and from 0 at 85°N to 1 at 85°S.
const world_x = (lon) => lon / 360 + 0.5;
const world_y = (lat) => 0.5 - Math.log(Math.tan(Math.PI / 4 + Math.min(Math.max(lat, -85.0511), 85.0511) * Math.PI / 360)) / (2 * Math.PI);
// East and north at a longitude and latitude, from the table of a grid, or null beside the table.
function east_north(place, lon, lat) {
    const { Size, Box: [west, south, east, north], East, North } = place.Table;
    const x = (lon - west) / (east - west) * (Size - 1), y = (lat - south) / (north - south) * (Size - 1);
    if (!(x >= 0 && y >= 0 && x <= Size - 1 && y <= Size - 1)) return null;
    const col = Math.min(Math.floor(x), Size - 2), row = Math.min(Math.floor(y), Size - 2), a = x - col, b = y - row, k = row * Size + col;
    return [East, North].map((table) => (table[k] * (1 - a) + table[k + 1] * a) * (1 - b) + (table[k + Size] * (1 - a) + table[k + Size + 1] * a) * b);
}
// The grid cell at a longitude and latitude: its row, column and number, or a number of -1 beside the grid, with its east and north.
function cell_at(place, lon, lat) {
    const metres = east_north(place, lon, lat);
    if (!metres) return { Cell: -1 };
    const row = Math.floor((place.Top - metres[1]) / place.High), col = Math.floor((metres[0] - place.Left) / place.Wide);
    return { East: metres[0], North: metres[1], Row: row, Col: col, Cell: row >= 0 && col >= 0 && row < place.Rows && col < place.Cols ? row * place.Cols + col : -1 };
}
// Longitude and latitude of the middle of a grid cell, found from a place near it in a few steps.
function cell_middle(place, row, col, lon, lat) {
    const east = place.Left + (col + 0.5) * place.Wide, north = place.Top - (row + 0.5) * place.High, step = 1e-4;
    for (let turn = 0; turn < 6; turn++) {
        const here = east_north(place, lon, lat), right = east_north(place, lon + step, lat), up = east_north(place, lon, lat + step);
        if (!here || !right || !up) break;
        const a = (right[0] - here[0]) / step, b = (up[0] - here[0]) / step, c = (right[1] - here[1]) / step, d = (up[1] - here[1]) / step, size = a * d - b * c;
        lon += (d * (east - here[0]) - b * (north - here[1])) / size;
        lat += (a * (north - here[1]) - c * (east - here[0])) / size;
    }
    return [lon, lat];
}

// Values that are given for the mapped cells only: the picture of the grid gets the numbers of these values in place of those of the grid cells. The answer gives the number of the value of each grid cell, or -1.
function number_cells(place, cells) {
    const lookup = new Int32Array(place.Rows * place.Cols).fill(-1);
    cells.forEach((number, k) => { lookup[number] = k; });
    place.Picture = place.Picture.map((number) => (number < 0 ? -1 : lookup[number]));
    return lookup;
}

// ----------------------------------------------------------------------------
// Tiles of the base maps.
// ----------------------------------------------------------------------------
// The tiles that a base map does not have, so that they are not asked for again.
const Missing_Tiles = new Set();
const load_tile = (address) => new Promise((resolve, reject) => {
    const image = new Image();
    image.crossOrigin = "anonymous";
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error("no tile"));
    image.src = address;
});
async function draw_tile(name, { x, y, z }, tile) {
    const missing = [];
    for (let up = 0; up <= Math.min(Most_Steps, z); up++) {
        const parts = 2 ** up, col = Math.floor(x / parts), row = Math.floor(y / parts), key = `${name} ${z - up} ${col} ${row}`;
        if (Missing_Tiles.has(key)) continue;
        try {
            const image = await load_tile(Base_Maps[name].Address.replace("{z}", z - up).replace("{x}", col).replace("{y}", row)), side = image.width / parts;
            tile.getContext("2d").drawImage(image, (x - col * parts) * side, (y - row * parts) * side, side, side, 0, 0, Tile_Size, Tile_Size);
            for (const other of missing) Missing_Tiles.add(other);
            return;
        } catch (error) {
            missing.push(key);
        }
    }
    throw new Error("no tile");
}
const Base_Layer = L.GridLayer.extend({
    createTile(coords, done) {
        const tile = document.createElement("canvas");
        tile.width = tile.height = Tile_Size;
        draw_tile(this.options.name, coords, tile).then(() => done(null, tile), (error) => done(error, tile));
        return tile;
    }
});

// ----------------------------------------------------------------------------
// Layers.
// ----------------------------------------------------------------------------
// A layer that its tab draws, as large as the map with a margin. Draw gets the context and the view: the place of a point is x = world_x * Scale - Left and y = world_y * Scale - Top.
const Drawn_Layer = L.Layer.extend({
    initialize(draw) { this.draw = draw; },
    getEvents() { return { moveend: this.redraw, zoomanim: this.animate, resize: this.redraw }; },
    onAdd() {
        this.canvas = L.DomUtil.create("canvas", "leaflet-zoom-animated drawn-layer", this.getPane());
        this.redraw();
    },
    onRemove() { this.canvas.remove(); this.canvas = null; },
    redraw() {
        if (!this.canvas || !this._map) return;
        const map = this._map, size = map.getSize(), ratio = window.devicePixelRatio || 1;
        if (!size.x || !size.y) return;
        const pad = size.multiplyBy(Layer_Margin).round(), wide = size.x + 2 * pad.x, high = size.y + 2 * pad.y;
        this.zoom = map.getZoom();
        this.corner = map.containerPointToLatLng(pad.multiplyBy(-1));
        L.DomUtil.setPosition(this.canvas, map.containerPointToLayerPoint(pad.multiplyBy(-1)));
        this.canvas.width = Math.round(wide * ratio);
        this.canvas.height = Math.round(high * ratio);
        Object.assign(this.canvas.style, { width: `${wide}px`, height: `${high}px` });
        const context = this.canvas.getContext("2d"), start = map.getPixelBounds().min.subtract(pad);
        context.scale(ratio, ratio);
        this.draw(context, { Scale: Tile_Size * 2 ** this.zoom, Left: start.x, Top: start.y, Width: wide, Height: high });
    },
    animate(event) {
        if (this.canvas) L.DomUtil.setTransform(this.canvas, this._map._latLngToNewLayerPoint(this.corner, event.zoom, event.center), this._map.getZoomScale(event.zoom, this.zoom));
    }
});

// ----------------------------------------------------------------------------
// Map.
// ----------------------------------------------------------------------------
class Map_Canvas {
    // The chosen base map is one for all maps of the page. The browser remembers it.
    static base = Base_Maps[localStorage.getItem("Base_Map")] ? localStorage.getItem("Base_Map") : "Satellite";
    static all = [];
    static lists = [];
    static choose_base(name) {
        Map_Canvas.base = name;
        localStorage.setItem("Base_Map", name);
        for (const canvas of Map_Canvas.all) canvas.set_base();
        for (const list of Map_Canvas.lists) list.value = name;
    }
    // A list of the base maps.
    static fill_base_list(list) {
        fill_list(list, Object.keys(Base_Maps).map((name) => [name, name]), Map_Canvas.base);
        list.addEventListener("change", () => Map_Canvas.choose_base(list.value));
        Map_Canvas.lists.push(list);
    }
    constructor(box) {
        this.moved = this.left = this.clicked = this.zoomed = () => {};
        this.home = null; this.at_home = false; this.boxing = false; this.views = []; this.turn = -1; this.cells = null; this.colors = null;
        const tool = (text, title, work) => make("button", { type: "button", class: "tool", title, "aria-label": title, text, onclick: work });
        this.back = tool("‹", "Go back one view.", () => this.step_view(-1));
        this.forward = tool("›", "Go forward one view.", () => this.step_view(1));
        this.box_tool = tool("Zoom", "Drag a box to zoom in.", () => this.set_boxing(!this.boxing));
        // The lists that the page has in the place of the map stand at the right end of the row of tools.
        this.tools = make("div", { class: "tools" }, tool("Reset", "Reset the view.", () => this.show_home()), this.back, this.forward, this.box_tool, tool("Save", "Save the figure.", () => this.save_picture()), box.querySelector(".choices"));
        this.view = make("div", { class: "map" });
        this.label = make("div", { class: "map-text" });
        this.corner = make("div", { class: "map-corner" });
        this.note = make("div", { class: "map-note", text: No_Base_Map, hidden: true });
        this.guide = make("div", { class: "guide" });
        this.frame = make("div", { class: "map-frame" }, this.view, this.label, this.corner, this.note, this.guide);
        this.bar = make("div", { class: "color-bar" });
        box.classList.add("map-box");
        box.replaceChildren(this.tools, this.frame, this.bar);
        this.map = L.map(this.view, { zoomControl: false, doubleClickZoom: false, zoomSnap: 0.25, zoomDelta: 0.5, wheelPxPerZoomLevel: 140, maxZoom: Closest_Zoom, minZoom: 1, trackResize: false });
        this.map.attributionControl.setPrefix('<a href="https://leafletjs.com" target="_blank" rel="noopener">Leaflet</a>');
        L.control.zoom({ position: "topright" }).addTo(this.map);
        L.control.scale({ imperial: false, position: "bottomleft" }).addTo(this.map);
        // The cells of a grid lie below the layers that a tab draws, and the marks stand above all layers.
        this.map.createPane("cells").style.zIndex = 350;
        this.map.createPane("marks").style.zIndex = 650;
        this.map.getPane("marks").style.pointerEvents = "none";
        this.map.on("mousemove", (event) => { if (this.home) this.moved(event.latlng.lng, event.latlng.lat); });
        this.map.on("mouseout", () => { if (this.home) this.left(); });
        this.map.on("click", (event) => { if (this.home && !this.boxing) this.clicked(event.latlng.lng, event.latlng.lat); });
        this.map.on("moveend", () => this.rest());
        this.map.on("zoomend", () => this.zoomed());
        this.make_box_tool();
        // A map gets its size when its tab shows. The home view is fitted again when the size changes, until the user moves the view.
        new ResizeObserver(() => {
            if (!this.view.clientWidth || !this.view.clientHeight) return;
            this.fitting = true;
            this.map.invalidateSize({ pan: false });
            this.fitting = false;
            if (this.home && this.at_home) this.fit();
        }).observe(this.view);
        this.set_base();
        Map_Canvas.all.push(this);
    }

    // ---------------------------- Views ----------------------------
    set_guide(text) {
        this.home = null;
        write_plot_guide(this.guide, text);
        this.guide.hidden = false;
        this.set_boxing(false);
        this.set_text("");
        this.set_corner("");
        this.clear_bar();
        this.frame.classList.add("empty");
        this.tools.hidden = true;
        this.set_base();
    }
    // The map shows an extent with a small margin. An extent of one point gets a view of a few hundred metres.
    show_extent([west, south, east, north]) {
        const wide = Math.max((east - west) * Extent_Margin, 1e-3), high = Math.max((north - south) * Extent_Margin, 1e-3), fresh = !this.home;
        this.home = L.latLngBounds([south - high, west - wide], [north + high, east + wide]);
        this.guide.hidden = true;
        this.frame.classList.remove("empty");
        this.tools.hidden = false;
        this.views = []; this.turn = -1;
        if (fresh) this.map.invalidateSize({ pan: false });
        this.fit();
        this.set_base();
        this.set_tools();
    }
    show_home() { if (this.home) this.fit(); }
    // A map of a tab that does not show has no size, and Leaflet must not be asked for one: it would keep it. Such a map is fitted when its tab shows.
    fit() {
        this.at_home = true;
        if (!this.view.clientWidth || !this.view.clientHeight) return;
        this.fitting = true;
        this.map.fitBounds(this.home, { animate: false });
        this.fitting = false;
    }
    // The view has come to rest. A view that the user has chosen is kept for the Back button, and the home view once, also when it is fitted to another size.
    rest() {
        if (!this.fitting) this.at_home = false;
        clearTimeout(this.timer);
        this.timer = setTimeout(() => {
            if (!this.home || this.stepping) { this.stepping = false; return; }
            const view = { center: this.map.getCenter(), zoom: this.map.getZoom(), home: this.at_home }, last = this.views[this.turn];
            if (last && (last.home && view.home || last.zoom === view.zoom && last.center.equals(view.center, 1e-7))) return;
            this.views = [...this.views.slice(0, this.turn + 1), view];
            this.turn = this.views.length - 1;
            this.set_tools();
        }, Rest_Time);
    }
    step_view(step) {
        const view = this.views[this.turn + step];
        if (!view) return;
        this.turn += step;
        this.stepping = true;
        if (view.home) this.fit();
        else this.map.setView(view.center, view.zoom, { animate: false });
        this.set_tools();
    }
    set_tools() {
        this.back.disabled = this.turn < 1;
        this.forward.disabled = this.turn >= this.views.length - 1;
    }
    set_boxing(on) {
        this.boxing = on;
        this.box_tool.classList.toggle("on", on);
        this.box_tool.setAttribute("aria-pressed", on);
        this.frame.classList.toggle("boxing", on);
        this.map.dragging[on ? "disable" : "enable"]();
    }
    make_box_tool() {
        let start = null, box = null;
        const place = (event) => { const frame = this.view.getBoundingClientRect(); return L.point(event.clientX - frame.left, event.clientY - frame.top); };
        this.view.addEventListener("pointerdown", (event) => {
            if (!this.boxing || event.button || event.target.closest(".leaflet-control")) return;
            start = place(event);
            box = make("div", { class: "zoom-box" });
            this.view.append(box);
            this.view.setPointerCapture(event.pointerId);
        });
        this.view.addEventListener("pointermove", (event) => {
            if (!start) return;
            const end = place(event);
            Object.assign(box.style, { left: `${Math.min(start.x, end.x)}px`, top: `${Math.min(start.y, end.y)}px`, width: `${Math.abs(end.x - start.x)}px`, height: `${Math.abs(end.y - start.y)}px` });
        });
        this.view.addEventListener("pointerup", (event) => {
            if (!start) return;
            const end = place(event), from = start;
            start = null;
            box.remove();
            if (Math.abs(end.x - from.x) > 5 && Math.abs(end.y - from.y) > 5) this.map.fitBounds([this.map.containerPointToLatLng(from), this.map.containerPointToLatLng(end)], { animate: false });
        });
    }
    // Metres on the ground of one pixel of the map at a latitude.
    pixel_metres(lat) { return 40075017 * Math.cos(lat * Math.PI / 180) / (Tile_Size * 2 ** this.map.getZoom()); }

    // ---------------------------- Base map and layers ----------------------------
    // The tiles of the chosen base map. A map without data asks for none.
    set_base() {
        const name = Map_Canvas.base, wanted = this.home && name !== "None" ? name : null;
        if (this.base_name === wanted) return;
        if (this.base_layer) this.base_layer.remove();
        this.base_name = wanted;
        this.base_layer = null;
        this.note.hidden = true;
        if (!wanted) return;
        this.base_layer = new Base_Layer({ name, maxNativeZoom: Base_Maps[name].Zoom, maxZoom: Closest_Zoom, attribution: Base_Maps[name].Credit });
        this.base_layer.on("tileerror", () => { this.note.hidden = false; });
        this.base_layer.on("tileload", () => { this.note.hidden = true; });
        this.base_layer.addTo(this.map);
    }
    add_layer(draw, pane = "overlayPane") {
        const layer = new Drawn_Layer(draw);
        layer.options.pane = pane;
        return layer.addTo(this.map);
    }
    // The cells of a grid in the colors of their values. Without a place, the layer is taken away. The values are counted as the numbers in the picture of the place.
    set_cells(place, values, colors, low, high, alpha = 0.85) {
        if (!place) {
            if (this.cells) this.cells.layer.remove();
            this.cells = null;
            return;
        }
        if (!this.cells || this.cells.place !== place) {
            if (this.cells) this.cells.layer.remove();
            const canvas = make("canvas", { width: place.Width, height: place.Height });
            this.cells = { place, canvas, layer: L.svgOverlay(canvas, [[place.Box[1], place.Box[0]], [place.Box[3], place.Box[2]]], { className: "cells-layer", opacity: alpha, pane: "cells" }).addTo(this.map) };
        }
        const { canvas, layer } = this.cells, context = canvas.getContext("2d"), image = context.createImageData(place.Width, place.Height), pixels = new Uint32Array(image.data.buffer), picture = place.Picture;
        const table = new Uint32Array(256), scale = 256 / (high - low);
        for (let k = 0; k < 256; k++) table[k] = (255 << 24 | colors[3 * k + 2] << 16 | colors[3 * k + 1] << 8 | colors[3 * k]) >>> 0;
        for (let k = 0; k < picture.length; k++) {
            if (picture[k] < 0) continue;
            const value = values[picture[k]];
            if (value === value) pixels[k] = table[Math.min(Math.max(Math.floor((value - low) * scale), 0), 255)];
        }
        context.putImageData(image, 0, 0);
        layer.setOpacity(alpha);
    }
    set_opacity(alpha) { if (this.cells) this.cells.layer.setOpacity(alpha); }
    // A mark of one place: a white dot with an edge, or the frame of a grid cell, which is as large as the cell from near.
    make_dot(size, edge) {
        const dot = L.circleMarker([0, 0], { radius: size / 2, color: edge, weight: 2, fillColor: "#ffffff", fillOpacity: 1, interactive: false, pane: "marks", renderer: this.renderer = this.renderer || L.svg({ pane: "marks" }) });
        return { show: (lon, lat) => { dot.setLatLng([lat, lon]); if (!this.map.hasLayer(dot)) dot.addTo(this.map); }, hide: () => dot.remove() };
    }
    make_frame(least = 12) {
        let side = 0, place = null;
        const icon = make("div", { class: "cell-frame" }), marker = L.marker([0, 0], { interactive: false, keyboard: false, pane: "marks", icon: L.divIcon({ className: "", html: icon, iconSize: [0, 0] }) });
        const fit = () => { if (place) { const size = Math.max(side / this.pixel_metres(place[1]), least); Object.assign(icon.style, { width: `${size}px`, height: `${size}px` }); } };
        this.map.on("zoomend", fit);
        return { show: (lon, lat, metres) => { place = [lon, lat]; side = metres; marker.setLatLng([lat, lon]); if (!this.map.hasLayer(marker)) marker.addTo(this.map); fit(); }, hide: () => { place = null; marker.remove(); } };
    }

    // ---------------------------- Texts and color bar ----------------------------
    // The text of the tab in the upper left corner, and the lines in the lower left corner.
    set_text(text) { this.label.textContent = text; this.label.hidden = !text; }
    set_corner(...lines) { this.corner.replaceChildren(...lines.filter(Boolean).map((text) => make("div", { text }))); this.corner.hidden = !this.corner.childElementCount; }
    set_bar(colors, low, high, label) {
        this.colors = { colors, low, high, label };
        const stops = Array.from({ length: 33 }, (part, k) => color_text(colors, Math.round(k * 255 / 32)));
        this.bar.replaceChildren(make("div", { class: "bar-colors", style: `background: linear-gradient(to right, ${stops.join(", ")})` }),
            make("div", { class: "bar-ticks" }, bar_ticks(low, high).map(([place, text]) => make("span", { style: `left: ${100 * place}%`, text }))), make("div", { class: "bar-label", text: label }));
        this.bar.hidden = false;
    }
    clear_bar() { this.colors = null; this.bar.hidden = true; }

    // ---------------------------- Saved picture ----------------------------
    // Save the map as it is seen, with its texts, its credit, its scale bar and its color bar.
    async save_picture() {
        const wide = this.view.clientWidth, high = this.view.clientHeight, foot = this.colors ? 58 : 0, canvas = make("canvas", { width: wide * Picture_Scale, height: (high + foot) * Picture_Scale }), context = canvas.getContext("2d");
        const frame = this.view.getBoundingClientRect(), draw = (element, image = element) => { const box = element.getBoundingClientRect(); context.drawImage(image, box.left - frame.left, box.top - frame.top, box.width, box.height); };
        context.scale(Picture_Scale, Picture_Scale);
        context.fillStyle = "#ffffff";
        context.fillRect(0, 0, wide, high + foot);
        context.save();
        context.beginPath();
        context.rect(0, 0, wide, high);
        context.clip();
        context.fillStyle = Ground;
        context.fillRect(0, 0, wide, high);
        for (const tile of this.view.querySelectorAll("canvas.leaflet-tile-loaded")) draw(tile);
        for (const layer of ["cells", "overlay", "marks"].flatMap((pane) => [...this.view.querySelectorAll(`.leaflet-${pane}-pane canvas, .leaflet-${pane}-pane svg`)])) {
            context.globalAlpha = layer.style.opacity === "" ? 1 : Number(layer.style.opacity);
            context.imageSmoothingEnabled = !layer.classList.contains("cells-layer");
            if (layer.tagName === "CANVAS") draw(layer);
            else {
                const image = new Image();
                image.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(new XMLSerializer().serializeToString(layer))}`;
                await image.decode().then(() => draw(layer, image), () => {});
            }
            context.globalAlpha = 1;
        }
        for (const mark of this.view.querySelectorAll(".cell-frame")) {
            const box = mark.getBoundingClientRect();
            for (const [color, width] of [["#ffffff", 5], [Rock, 2]]) { context.strokeStyle = color; context.lineWidth = width; context.strokeRect(box.left - frame.left, box.top - frame.top, box.width, box.height); }
        }
        const write = (lines, x, y, size) => {
            context.font = `${size}px ${Figure_Font}`;
            const width = Math.max(...lines.map((line) => context.measureText(line).width));
            context.fillStyle = "rgba(255, 255, 255, 0.7)";
            context.fillRect(x < 0 ? wide - width - 10 : x, y < 0 ? high - lines.length * size * 1.25 - 6 : y, width + 10, lines.length * size * 1.25 + 6);
            context.fillStyle = "#000000";
            lines.forEach((line, k) => context.fillText(line, (x < 0 ? wide - width - 10 : x) + 5, (y < 0 ? high - lines.length * size * 1.25 - 6 : y) + (k + 1) * size * 1.2));
        };
        if (!this.label.hidden) write(this.label.textContent.split("\n"), 6, 6, 15);
        if (!this.corner.hidden) write([...this.corner.children].map((line) => line.textContent), 6, this.corner.getBoundingClientRect().top - frame.top, 13);
        if (this.base_name) write([Base_Maps[this.base_name].Credit], -1, -1, 10);
        const bar = this.view.querySelector(".leaflet-control-scale-line"), place = bar.getBoundingClientRect(), [left, right, top, bottom] = [place.left - frame.left, place.right - frame.left, place.top - frame.top, place.bottom - frame.top];
        context.fillStyle = "rgba(255, 255, 255, 0.8)";
        context.fillRect(left, top, right - left, bottom - top);
        context.strokeStyle = Rock;
        context.lineWidth = 1.5;
        context.beginPath();
        for (const [k, point] of [[left, top], [left, bottom], [right, bottom], [right, top]].entries()) context[k ? "lineTo" : "moveTo"](...point);
        context.stroke();
        context.fillStyle = "#000000";
        context.font = `12px ${Figure_Font}`;
        context.fillText(bar.textContent, left + 5, bottom - 5);
        context.restore();
        if (this.colors) {
            const { colors, low, high: most, label } = this.colors, side = 40, length = wide - 2 * side;
            for (let k = 0; k < 256; k++) { context.fillStyle = color_text(colors, k); context.fillRect(side + length * k / 256, high + 8, length / 256 + 0.5, 11); }
            context.fillStyle = "#000000";
            context.textAlign = "center";
            context.font = `14px ${Figure_Font}`;
            for (const [share, text] of bar_ticks(low, most)) { context.fillRect(side + length * share - 0.4, high + 19, 0.8, 4); context.fillText(text, side + length * share, high + 35); }
            context.fillText(label, wide / 2, high + 52);
        }
        canvas.toBlob((file) => save_file(`${(this.label.textContent || "SnowVisual map").replace(/\n/g, ", ")}.png`, file));
    }
}
// The ticks of a color bar: their places from 0 to 1, and their texts.
function bar_ticks(low, high) {
    const step = round_step(high - low, 6), digits = step_digits(step), ticks = [], wide = Math.max(Math.abs(low), Math.abs(high)) < 1e-3 || digits > 6;
    for (let k = Math.ceil(low / step - 1e-9); k * step <= high + 1e-9 * step; k++) ticks.push([(k * step - low) / (high - low), wide ? general(k * step, 3) : comma(k * step + 0, digits).replace(/^-(0(\.0+)?)$/, "$1")]);
    return ticks;
}
