(() => {
  function init() {
    if (!window.beautyosPageScope) window.beautyosPageScope = new AbortController();
    const signal = window.beautyosPageScope.signal;
    const page = document.querySelector(".ro-page");
    if (!page) return;
    const open = id => {
      const dialog = document.getElementById(id);
      if (dialog instanceof HTMLDialogElement && !dialog.open) dialog.showModal();
    };
    document.addEventListener("click", event => {
      const target = event.target.closest("[data-ro-open],[data-ro-close]");
      if (target?.hasAttribute("data-ro-open")) {
        event.preventDefault();
        open(target.dataset.roOpen);
      } else if (target?.hasAttribute("data-ro-close")) {
        target.closest("dialog")?.close();
      }
    }, {signal});
    page.querySelectorAll("dialog").forEach(dialog => {
      dialog.addEventListener("cancel", event => {
        if (window.__beautyosJalaliCalendarOpen) event.preventDefault();
      });
    });
    // Keep the picker in its native dialog's top layer, without nesting a modal.
    let clock = null;
    function closeClock(restoreFocus = false) {
      if (!clock) return;
      const current = clock;
      clock = null;
      current.popover.hidden = true;
      current.toggle.setAttribute("aria-expanded", "false");
      current.wrapper.appendChild(current.popover);
      if (restoreFocus && current.parent.open) current.toggle.focus();
    }
    function placeClock() {
      if (!clock) return;
      const {parent, toggle, popover} = clock;
      if (!parent.open) { closeClock(); return; }
      const b = parent.getBoundingClientRect();
      const a = toggle.getBoundingClientRect();
      const left = Math.max(0, b.left) + 10;
      const right = Math.min(innerWidth, b.right) - 10;
      const top = Math.max(0, b.top) + 10;
      const bottom = Math.min(innerHeight, b.bottom) - 10;
      if (a.bottom < top || a.top > bottom) { closeClock(); return; }
      popover.style.maxWidth = Math.max(0, right-left) + "px";
      popover.style.maxHeight = Math.max(0, bottom-top) + "px";
      const w = popover.offsetWidth, h = popover.offsetHeight;
      popover.style.left = Math.max(left, Math.min(a.left, right-w)) + "px";
      popover.style.top = Math.max(top, Math.min(a.top-h-8, bottom-h)) + "px";
    }
    page.addEventListener("click", event => {
      const toggle = event.target.closest("[data-ro-time-toggle]");
      if (toggle) {
        if (clock?.toggle === toggle) { closeClock(true); return; }
        closeClock();
        const wrapper = toggle.closest(".ro-time-picker");
        const parent = toggle.closest("dialog");
        const popover = wrapper.querySelector(".ro-time-popover");
        const input = wrapper.querySelector("input");
        if (!parent?.open || !input || !popover) return;
        const [hour, minute] = (input.value || "09:00").split(":");
        popover.querySelector("[data-ro-hour]").value = hour.padStart(2,"0");
        popover.querySelector("[data-ro-minute]").value = (minute || "00").padStart(2,"0");
        parent.appendChild(popover);
        clock = {wrapper,parent,popover,input,toggle};
        popover.hidden = false;
        toggle.setAttribute("aria-expanded","true");
        placeClock();
        return;
      }
      if (!clock) return;
      if (event.target.closest("[data-ro-time-confirm]") && clock.popover.contains(event.target)) {
        const {input,popover} = clock;
        input.value = popover.querySelector("[data-ro-hour]").value + ":" + popover.querySelector("[data-ro-minute]").value;
        input.dispatchEvent(new Event("input",{bubbles:true}));
        input.dispatchEvent(new Event("change",{bubbles:true}));
        closeClock(true);
      } else if (event.target.closest("[data-ro-time-close]") || !clock.popover.contains(event.target)) {
        closeClock();
      }
    });
    document.addEventListener("keydown", event => {
      if (event.key === "Escape" && clock) {
        event.preventDefault();
        event.stopImmediatePropagation();
        closeClock(true);
      }
    }, {capture:true,signal});
    page.querySelectorAll("dialog").forEach(dialog => {
      dialog.addEventListener("close", () => { if (clock?.parent === dialog) closeClock(); });
      dialog.addEventListener("scroll", placeClock, true);
    });
    window.addEventListener("resize", placeClock, {signal});
    const auto = page.querySelector("dialog[data-ro-auto]");
    if (auto) open(auto.id);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, {once:true});
  else init();
  document.addEventListener("beautyos:page-ready", init);
})();
