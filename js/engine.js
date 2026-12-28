// Created on Dec 27, 2026, Author: Xinyuan Wei.
// The link between the page and its calculations. Python runs in js/worker.js, next to the page, so that the page stays in use while a step runs.
//     const job = Engine.run("gpr_open", [path], { files, note });    Start a step of runtime/App.py. The files are pairs of a path in the memory and a file of the user.
//     const end = await job.end;                                      { End: "Done", Answer } or { End: "Stopped" } or { End: "Failed", Text }
//     job.stop();                                                     Ask the step to stop.
// The steps run one after the other. The note gets the text and the share (0 to 1, or -1) of the progress, also while the step waits.
"use strict";

const Engine = (() => {
    // Texts while a step waits: for the libraries, or for a step that was started before it.
    const Waiting = "Waiting for another step to end";
    const Broken = "The calculation part of the page has stopped. Reload the page and start again.";
    const worker = new Worker("js/worker.js");
    const jobs = new Map(), listeners = [];
    const state = { first: false, models: false, text: "Loading Python", broken: "" };
    let jobs_made = 0, folders_made = 0;
    // The files of the user lie in folders of the memory that only this page knows, so a text names a file or a folder without them.
    const clean = (text) => (text ? text.replace(/\/work\/(uploads|made)\/\d+\/?/g, "") : text);

    worker.onmessage = (event) => {
        const message = event.data, job = jobs.get(message.id);
        if (message.kind === "loading") change({ text: message.text });
        else if (message.kind === "ready") change(message.part === "first" ? { first: true, text: "" } : { models: true, text: "" });
        else if (message.kind === "broken") change({ broken: `${message.part === "models" ? "The model libraries" : "Python"} could not be loaded (${message.text}). Check the internet connection and reload the page.` });
        else if (!job) return;
        else if (message.kind === "begin") {
            job.waits = false;
            if (!job.stopped) job.note("Starting", -1);
        } else if (message.kind === "progress") {
            if (!job.stopped) job.note(clean(message.text), message.share);
        } else if (message.kind === "end") finish(job, message);
    };
    // The worker itself has failed, such as when its file could not be loaded. All steps that run or wait end with it.
    worker.onerror = (event) => {
        console.error(event.message || event);
        change({ broken: Broken });
        for (const job of [...jobs.values()]) finish(job, { End: "Failed", Fatal: true, Text: Broken });
    };
    function finish(job, message) {
        jobs.delete(job.id);
        URL.revokeObjectURL(job.address);
        // A step that ended although it was asked to stop has done its work, and its result counts.
        job.done({ End: message.End, Answer: message.Answer, Text: clean(message.Text), Fatal: message.Fatal });
        tell_waiting();
    }
    function change(values) {
        Object.assign(state, values);
        for (const listener of listeners) listener(state);
        tell_waiting();
    }
    function tell_waiting() {
        let first = true;
        for (const job of jobs.values()) {
            if (job.waits && !job.stopped) job.note(!state.first || (job.model && !state.models) ? state.text || "Loading the libraries" : first ? "Starting" : Waiting, -1);
            first = false;
        }
    }

    // Start a request of the worker: a step of Python, a download, or the reading of a file.
    function start(request, note, model) {
        const job = { id: ++jobs_made, note: note || (() => {}), model: Boolean(model), waits: true, stopped: false };
        // The worker asks this address while a step runs. It is there until the user presses Stop, which is how a step in Python notices it.
        job.address = URL.createObjectURL(new Blob(["go"]));
        job.end = new Promise((resolve) => { job.done = resolve; });
        job.stop = () => {
            if (job.stopped || !jobs.has(job.id)) return;
            job.stopped = true;
            URL.revokeObjectURL(job.address);
            worker.postMessage({ kind: "stop", id: job.id });
        };
        jobs.set(job.id, job);
        if (state.broken === Broken) {
            finish(job, { End: "Failed", Fatal: true, Text: Broken });
            return job;
        }
        worker.postMessage({ ...request, id: job.id, stop: job.address, model: job.model });
        tell_waiting();
        return job;
    }
    return {
        state,
        // Call a function at once and at every change of the state: whether the libraries are ready, and what is being loaded.
        listen(listener) { listeners.push(listener); listener(state); },
        run: (step, values = [], { named = {}, files = [], note = null } = {}) => start({ kind: "run", step, values, named, files }, note, /^(model|future)_/.test(step)),
        // Download files to paths in the memory. The addresses and paths come from a step of Python.
        download: (files, label, note) => start({ kind: "download", files, label }, note, true),
        // The bytes of a file in the memory. With remove, the file is taken out of the memory.
        read: (path, remove = false) => start({ kind: "read", path, remove }, null, false),
        // Places in the memory for files of the user, all in one new folder: pairs of a path and a file. A file of a chosen folder keeps its path in that folder.
        place(files) {
            const folder = `/work/uploads/${++folders_made}`;
            return [...files].map((file) => [`${folder}/${file.webkitRelativePath || file.name}`, file]);
        },
        // Take files or folders of the user out of the memory.
        forget(paths) { if (paths.length) start({ kind: "run", step: "forget", values: [paths], named: {}, files: [] }, null, false); }
    };
})();
