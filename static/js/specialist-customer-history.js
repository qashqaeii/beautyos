(() => {
    const dialog = document.getElementById("sc-history");
    if (!dialog) return;
    dialog.addEventListener("cancel", event => {
        event.preventDefault();
        window.location.assign(dialog.dataset.return);
    });
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
})();
