// Use the browser's selection and Copy command. No item text is read by this script.
(() => {
    "use strict";
    const box = ".item-popup, .itemBoxContent";
    const target = ":is(.resultset, .results) .row[data-id] :is(" + box + ")";
    const label = "Скопировать лот · PoE2Track";
    const attached = new WeakMap();

    function install(item) {
        if (!item.isConnected || item.parentElement.closest(box) || attached.get(item)?.parentNode === item) return;
        const button = document.createElement("button");
        button.type = "button";
        button.className = "poe2track-copy";
        button.setAttribute("aria-label", label);
        button.title = "Скопировать описание. Для сравнения нажмите Ctrl+Alt+Shift+F9";
        let reset;
        button.addEventListener("click", event => {
            if (!event.isTrusted || !item.matches(target) || button.parentNode !== item) return;
            event.preventDefault();
            event.stopPropagation();
            const selection = window.getSelection();
            if (!selection) return;
            selection.selectAllChildren(item);
            let copied = false;
            // Deliberately avoid clipboard permissions and reading the selection into JS.
            try {
                copied = !selection.isCollapsed && document.execCommand("copy");
            } catch {
                // Browsers can disable the legacy command. Keep the selection for Ctrl+C.
            }
            button.toggleAttribute("data-ok", copied);
            button.setAttribute("aria-label", copied ? "Скопировано · Ctrl+Alt+Shift+F9" : "Выделено · нажмите Ctrl+C");
            clearTimeout(reset);
            reset = setTimeout(() => {
                button.removeAttribute("data-ok");
                button.setAttribute("aria-label", label);
            }, 2400);
        });
        attached.set(item, button);
        item.append(button);
    }

    // Trade renders new rows in place on search, filtering, and scrolling.
    const observer = new MutationObserver(changes => {
        for (const change of changes) {
            if (change.type === "attributes") {
                if (change.target.matches(".row[data-id]")) change.target.querySelectorAll(target).forEach(install);
                continue;
            }
            if (change.target.matches?.(target)) install(change.target);
            for (const node of change.addedNodes) {
                if (node.nodeType !== Node.ELEMENT_NODE || node.classList.contains("poe2track-copy")) continue;
                if (node.matches(target)) install(node);
                node.querySelectorAll(target).forEach(install);
            }
        }
    });
    document.querySelectorAll(target).forEach(install);
    observer.observe(document.documentElement, {subtree: true, childList: true, attributeFilter: ["data-id"]});
})();
