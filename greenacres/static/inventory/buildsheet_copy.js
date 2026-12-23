// Ask what to do with unsaved edits before leaving an editor to copy a layout.
// Each editor provides window.buildsheetEditor: { isDirty, save, discard }.
(() => {
    "use strict";
    const link = document.querySelector("[data-copy-layout]");
    const dialog = document.getElementById("copy-unsaved");

    link.addEventListener("click", event => {
        if (!window.buildsheetEditor?.isDirty()) return;
        event.preventDefault();
        dialog.showModal();
    });

    dialog.addEventListener("click", async event => {
        const choice = event.target.dataset.copyChoice;
        if (!choice) return;
        dialog.close();
        if (choice === "cancel") return;
        // A failed save leaves the person in the editor with its error message.
        if (choice === "save" && !await window.buildsheetEditor.save()) return;
        window.buildsheetEditor.discard();
        window.location.assign(link.href);
    });
})();
