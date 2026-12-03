(() => {
  "use strict";
  const board = document.querySelector("[data-sales-board]");
  if (!board) return;
  const workspace = board.closest(".kb-workspace");
  if (workspace) {
    workspace.classList.add("kb-enhanced");
    board.addEventListener("click", event => {
      const toggle = event.target.closest(".kb-move-toggle");
      if (!toggle) return;
      const form = toggle.closest("[data-sales-card]").querySelector("form");
      const open = form.classList.toggle("kb-open");
      toggle.setAttribute("aria-expanded", String(open));
    });
  }
  let card = null;
  const reset = () => {
    if (card) card.classList.remove("sales-dragging");
    card = null;
    board.querySelectorAll(".sales-drop-target").forEach(el => el.classList.remove("sales-drop-target"));
  };
  board.addEventListener("dragstart", event => {
    const handle = event.target.closest(".sales-drag-handle");
    if (!handle || !event.dataTransfer) return;
    card = handle.closest("[data-sales-card]");
    if (!card) return;
    card.classList.add("sales-dragging");
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", "sales-card");
  });
  board.addEventListener("dragover", event => {
    const column = event.target.closest("[data-stage]");
    if (!card || !column || column === card.closest("[data-stage]")) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    board.querySelectorAll(".sales-drop-target").forEach(el => el.classList.toggle("sales-drop-target", el === column));
    column.classList.add("sales-drop-target");
  });
  board.addEventListener("drop", event => {
    const column = event.target.closest("[data-stage]");
    if (!card || !column) return;
    event.preventDefault();
    if (column === card.closest("[data-stage]")) { reset(); return; }
    const form = card.querySelector("form");
    const select = form.elements.stage;
    const previous = select.value;
    select.value = column.dataset.stage;
    if (select.value === "lost" && !form.elements.loss_reason.value.trim()) {
      form.classList.add("kb-open");
      const toggle = card.querySelector(".kb-move-toggle");
      if (toggle) toggle.setAttribute("aria-expanded", "true");
      form.elements.loss_reason.focus();
      form.elements.loss_reason.setCustomValidity("دلیل عدم خرید را وارد کنید.");
      form.elements.loss_reason.reportValidity();
      form.elements.loss_reason.addEventListener("input", () => form.elements.loss_reason.setCustomValidity(""), {once:true});
      reset();
      return;
    }
    if (form.reportValidity()) form.requestSubmit();
    else select.value = previous;
    reset();
  });
  board.addEventListener("dragend", reset);
})();
