// Created on Dec 27, 2026, Author: Xinyuan Wei.
// The calculations of SnowVisual, next to the page. This worker loads Python (Pyodide) with its libraries, puts the files of the user in the memory of the browser, and runs the steps of runtime/App.py one after the other.
// Nothing is sent to a server. The page talks with it through js/engine.js.
"use strict";

// ----------------------------------------------------------------------------
// Parameters.
// ----------------------------------------------------------------------------
const Python_Address = "https://cdn.jsdelivr.net/pyodide/v0.29.3/full/";
// The libraries of GPR View and Map View come first, so that these tabs are ready soon. Those of the models follow while the page is in use.
const First_Packages = ["numpy", "pandas", "pyproj", "rasterio", "ssl"];
const Model_Packages = ["scipy", "scikit-learn", "xgboost", "micropip"];
const Excel_Package = "openpyxl==3.1.5";
const Runtime_Files = ["App.py", "Browser.py", "Data_Files.py", "Future_Tab.py", "Gpr_Tab.py", "Map_Tab.py", "Model_Tab.py", "Online_Data.py", "Pictures.py", "Shared.py", "SWE_Model.py"];
// The steps that write or read Excel files.
const Excel_Steps = ["model_make_maps", "model_upload_climate", "future_open_model"];
// Downloads of large files: how many run at one time, how often each is tried, the pause between two tries, and the time between two progress notes (ms).
const Downloads = 4, Tries = 3, Try_Pause = 2000, Note_Interval = 150;

let python = null, app = null, excel = null, line = Promise.resolve();
// The steps that the user has stopped, and the download that runs now.
const stopped = new Set();
let running = null;

// ----------------------------------------------------------------------------
// Start.
// ----------------------------------------------------------------------------
const first = load_first(), models = first.then(load_models);
first.catch(() => {});
models.catch(() => {});
async function load_first() {
    try {
        postMessage({ kind: "loading", text: "Loading Python" });
        importScripts(Python_Address + "pyodide.js");
        python = await loadPyodide({ indexURL: Python_Address, stdout: (text) => console.log(text), stderr: (text) => console.warn(text) });
        postMessage({ kind: "loading", text: "Loading the map libraries" });
        const texts = Promise.all(Runtime_Files.map(async (name) => {
            const reply = await fetch("../runtime/" + name, { cache: "no-cache" });
            if (!reply.ok) throw new Error(`runtime/${name} is missing`);
            return [name, await reply.text()];
        }));
        await load_packages(First_Packages);
        python.FS.mkdirTree("/app");
        python.FS.mkdirTree("/work");
        for (const [name, text] of await texts) python.FS.writeFile("/app/" + name, text);
        python.runPython("import sys\nsys.path.insert(0, '/app')");
        app = python.pyimport("App");
        postMessage({ kind: "ready", part: "first" });
    } catch (error) {
        console.error(error);
        postMessage({ kind: "broken", text: reason(error) });
        throw error;
    }
}
async function load_models() {
    try {
        postMessage({ kind: "loading", text: "Loading the model libraries" });
        await load_packages(Model_Packages);
        await get_excel().catch(() => {});
        // A step of the user that came in the meantime goes first.
        await line;
        postMessage({ kind: "loading", text: "Starting the model libraries" });
        app.load_models();
        postMessage({ kind: "ready", part: "models" });
    } catch (error) {
        console.error(error);
        postMessage({ kind: "broken", text: reason(error), part: "models" });
        throw error;
    }
}
// Load libraries of Pyodide. It only writes a warning when one could not be downloaded, so the list of the loaded ones is looked at.
async function load_packages(names) {
    await python.loadPackage(names, { messageCallback: () => {}, errorCallback: (text) => console.warn(text) });
    const missing = names.filter((name) => !(name in python.loadedPackages));
    if (missing.length) throw new Error(`${missing.join(", ")} could not be downloaded`);
}
// The library for Excel files is no part of Pyodide and comes from the Python Package Index. A download that failed is tried again when a step needs it.
function get_excel() {
    if (!excel) excel = (async () => { const pip = python.pyimport("micropip"); await pip.install(Excel_Package); })().catch((error) => { excel = null; throw error; });
    return excel;
}
function reason(error) {
    return String(error && error.message ? error.message : error).trim().split("\n").pop();
}

// ----------------------------------------------------------------------------
// Requests of the page.
// ----------------------------------------------------------------------------
// The requests are worked through one after the other. A request of a model tab waits for the model libraries, and lets the others pass until then.
onmessage = async (event) => {
    const request = event.data;
    if (request.kind === "stop") {
        stopped.add(request.id);
        if (running && running.id === request.id) running.abort.abort();
        return;
    }
    try {
        await (request.model ? models : first);
    } catch (error) {
        postMessage({ id: request.id, kind: "end", End: "Failed", Text: `Python could not be started (${reason(error)}). Check the internet connection and reload the page.` });
        return;
    }
    line = line.then(() => work(request));
};
async function work(request) {
    let end;
    if (stopped.has(request.id)) end = { End: "Stopped" };
    else try {
        postMessage({ id: request.id, kind: "begin" });
        end = request.kind === "download" ? await download(request) : request.kind === "read" ? read(request) : await run(request);
    } catch (error) {
        console.error(error);
        const full = error instanceof RangeError || /memory|allocation/i.test(String(error));
        end = { End: "Failed", Fatal: true, Text: full ? "The browser has no more memory for this step. Reload the page, close other pages, and use smaller files or a smaller area." : `The calculation part of the page has stopped (${reason(error)}). Reload the page and start again.` };
    }
    stopped.delete(request.id);
    postMessage({ id: request.id, kind: "end", ...end }, buffers(end.Answer));
}
// Run a step of App.py. The files of the user are put in the memory first. The address of the request can be read until the user presses Stop, which is how the running step notices it.
async function run(request) {
    for (const [path, file] of request.files || []) {
        python.FS.mkdirTree(path.slice(0, path.lastIndexOf("/")));
        python.FS.writeFile(path, new Uint8Array(await file.arrayBuffer()), { canOwn: true });
    }
    if (Excel_Steps.includes(request.step)) {
        try {
            await get_excel();
        } catch (error) {
            if (request.step === "model_make_maps") return { End: "Failed", Text: "The library for Excel files could not be downloaded from pypi.org. Check the internet connection and try again." };
        }
    }
    const send = (text, share) => postMessage({ id: request.id, kind: "progress", text, share });
    const values = python.toPy(bare(request.values || [])), named = python.toPy(bare(request.named || {}));
    const proxy = app.run(request.step, values, named, send, () => asked(request.stop));
    const end = proxy.toJs({ dict_converter: Object.fromEntries, create_pyproxies: false });
    for (const part of [proxy, values, named]) if (part && part.destroy) part.destroy();
    return end;
}
// Values of the page without null, which Python would not take for its None.
function bare(value) {
    if (Array.isArray(value)) return value.map(bare);
    if (value && typeof value === "object") return Object.fromEntries(Object.entries(value).map(([key, part]) => [key, bare(part)]));
    return value === null ? undefined : value;
}
function asked(address) {
    if (!address) return false;
    const request = new XMLHttpRequest();
    try {
        request.open("GET", address, false);
        request.send(null);
        return request.status !== 200;
    } catch (error) {
        return true;
    }
}
// The bytes of a file in the memory, for a download by the user.
function read(request) {
    const bytes = python.FS.readFile(request.path);
    if (request.remove) python.FS.unlink(request.path);
    return { End: "Done", Answer: bytes };
}
// The arrays of an answer are given to the page as they are, and not copied.
function buffers(value, found = new Set()) {
    if (ArrayBuffer.isView(value)) {
        if (value.byteLength === value.buffer.byteLength) found.add(value.buffer);
    } else if (Array.isArray(value)) {
        if (typeof value[0] === "object") for (const part of value) buffers(part, found);
    } else if (value && typeof value === "object") for (const part of Object.values(value)) buffers(part, found);
    return [...found];
}

// ----------------------------------------------------------------------------
// Downloads of large files.
// ----------------------------------------------------------------------------
// Download files to the places where Online_Data.py looks for them, several at one time. A file gets its place only when it is whole.
async function download(request) {
    const abort = new AbortController(), have = new Array(request.files.length).fill(0), sizes = new Array(request.files.length).fill(0);
    running = { id: request.id, abort };
    let next = 0, noted = 0, ready = 0;
    const note = () => {
        const now = Date.now();
        if (now - noted < Note_Interval) return;
        noted = now;
        const done = have.reduce((sum, size) => sum + size, 0), whole = sizes.reduce((sum, size) => sum + size, 0);
        // The sizes of the files that have not started yet are not known, so they are taken to be like the others.
        const known = sizes.filter((size) => size).length, all = known ? whole / known * sizes.length : 0;
        postMessage({ id: request.id, kind: "progress", text: `${request.label}: ${(done / 1e6).toFixed(1)}${all ? ` of ${known < sizes.length ? "about " : ""}${(all / 1e6).toFixed(1)}` : ""} MB`, share: all ? Math.min(done / all, 1) : -1 });
    };
    const get = async (k) => {
        const { Address, File } = request.files[k];
        for (let turn = 1; ; turn++) {
            try {
                const reply = await fetch(app.sign(Address), { signal: abort.signal });
                if (reply.status === 404) return;
                if (!reply.ok) throw new Error(`the server answered with the error ${reply.status}`);
                sizes[k] = Number(reply.headers.get("Content-Length")) || 0;
                have[k] = 0;
                const parts = [], reader = reply.body.getReader();
                for (;;) {
                    const { done, value } = await reader.read();
                    if (done) break;
                    parts.push(value);
                    have[k] += value.length;
                    note();
                }
                if (sizes[k] && have[k] < sizes[k]) throw new Error("the connection broke");
                sizes[k] = have[k];
                const bytes = new Uint8Array(have[k]);
                let place = 0;
                for (const part of parts) { bytes.set(part, place); place += part.length; }
                python.FS.mkdirTree(File.slice(0, File.lastIndexOf("/")));
                python.FS.writeFile(File, bytes, { canOwn: true });
                ready++;
                return;
            } catch (error) {
                if (abort.signal.aborted || error instanceof RangeError || turn === Tries) throw error;
                await new Promise((resolve) => setTimeout(resolve, Try_Pause));
            }
        }
    };
    const worker = async () => { while (next < request.files.length) await get(next++); };
    try {
        await Promise.all(Array.from({ length: Math.min(Downloads, request.files.length) }, worker));
        return { End: "Done", Answer: ready };
    } catch (error) {
        const user = stopped.has(request.id);
        abort.abort();
        if (user) return { End: "Stopped" };
        if (error instanceof RangeError) throw error;
        return { End: "Failed", Text: `The download did not finish: ${reason(error)}. Check the internet connection and try again. What was downloaded so far is kept until you close the page.` };
    } finally {
        running = null;
    }
}
