// Created on Dec 27, 2026, Author: Xinyuan Wei.
// The page around the tabs: the tab buttons, the dark status bar, and the note on the libraries that are being loaded.
"use strict";

const Page = (() => {
    // The first visit loads Python with its libraries. After that they come from the memory of the browser.
    const First_Visit = "The first visit loads about 66 MB.";
    const Private_Note = "Your files stay on your computer.", Private_Tip = "The page does its work in your browser. It sends no file of yours to a server.";
    // The hint and the data note of each tab. They stand in the status bar while the tab shows.
    const notes = { team: ["SnowVisual 1.0.0, released 25 October 2026", ""] };
    // The page of a tab has the name of the tab with this ending as its id. The address has the name alone: the browser would scroll to a page with that id.
    const Ending = "-tab";
    let tabs = null;
    const now = () => (tabs ? tabs.shown.replace(Ending, "") : "");

    // Write a readout of a tab on the left of the status bar: a text, or parts that stand apart.
    function say(tab, parts) {
        if (tab === now()) $("status-text").replaceChildren(...[].concat(parts).filter(Boolean).map((text) => make("span", { text })));
    }
    function set_notes(tab, hint, note) {
        notes[tab] = [hint, note];
        if (tab === now()) show_notes(tab);
    }
    function show_notes(tab) {
        const [hint, note] = notes[tab] || ["", ""];
        say(tab, hint);
        $("status-note").textContent = note;
    }
    // Scroll the column of cards so that a card is seen, and something above it too when it is given. In a narrow window the cards stand below the map, and the page stays where it is.
    function show_card(card, above = card) {
        const column = card.closest(".cards");
        if (!column || column.scrollHeight <= column.clientHeight + 1) return;
        const now = column.scrollTop, start = now - column.getBoundingClientRect().top, top = start + above.getBoundingClientRect().top, bottom = start + card.getBoundingClientRect().bottom;
        column.scrollTo({ top: Math.min(top, Math.max(now, bottom - column.clientHeight)), behavior: "smooth" });
    }
    function show_engine(state) {
        const line = $("engine");
        line.className = state.broken ? "bad" : state.first && state.models ? "" : "busy";
        line.title = state.first && state.models ? Private_Tip : "";
        line.textContent = state.broken || (state.first && state.models ? Private_Note : `${state.text || "Loading the libraries"}. ${First_Visit}`);
    }
    function start() {
        for (const view of [Gpr_View, Map_View, Future_View, Model_View]) view.start();
        // The address names the tab that shows. An address without the name of a tab shows the first one.
        const names = [...document.querySelectorAll("#tabs [data-page]")].map((button) => button.dataset.page.replace(Ending, ""));
        const named = () => (names.includes(location.hash.slice(1)) ? location.hash.slice(1) : names[0]), first = named();
        tabs = make_tabs($("tabs"), (page) => {
            const tab = page.replace(Ending, "");
            show_notes(tab);
            if (location.hash.slice(1) !== tab) history.replaceState(null, "", `#${tab}`);
            // In a narrow window the page scrolls. A tab that a button of a card opens shows from its top.
            window.scrollTo(0, 0);
            for (const listener of listeners) listener(tab);
        });
        show_tab(first);
        window.addEventListener("hashchange", () => show_tab(named()));
        Engine.listen(show_engine);
        // A page that is closed or loaded again loses its data. The browser asks first while there is a model that the user has made, or a step runs.
        window.addEventListener("beforeunload", (event) => { if (Model_View.holds) event.preventDefault(); });
        // The wheel of the mouse scrolls the page, and does not change the number box that has the cursor.
        document.addEventListener("wheel", (event) => { if (event.target === document.activeElement && event.target.type === "number") event.target.blur(); }, { passive: true });
    }
    const listeners = [], show_tab = (tab) => tabs.choose(tab + Ending);
    return { start, say, set_notes, show_card, show_tab, listen: (listener) => listeners.push(listener), get tab() { return now(); } };
})();
Page.start();
