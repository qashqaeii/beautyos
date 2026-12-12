(() => {
 function init(){
    if (!window.beautyosPageScope) window.beautyosPageScope = new AbortController();
    const signal = window.beautyosPageScope.signal;
  const page=document.querySelector(".ld-page");if(!page)return;
  const open=id=>{const d=document.getElementById(id);if(d instanceof HTMLDialogElement&&!d.open)d.showModal();};
  document.addEventListener("click",e=>{
   const t=e.target.closest("[data-ld-open],[data-ld-close]");if(!t)return;
   if(t.hasAttribute("data-ld-close")){t.closest("dialog")?.close();return;}
   const d=document.getElementById(t.dataset.ldOpen);
   if(d?.querySelector('input[name="action"][value="edit"]')&&t.dataset.ldOpen==="lead-form")return;
   e.preventDefault();open(t.dataset.ldOpen);
  }, {signal});
  const d=page.querySelector("dialog[data-ld-auto]");
  if(d){d.addEventListener("close",()=>{if(d.querySelector('input[name="action"][value="edit"]')){location.replace(location.pathname);return;}const u=new URL(location.href);u.searchParams.delete("new");history.replaceState(null,"",u);});open(d.id);}
 }
 if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",init,{once:true});else init();
  document.addEventListener("beautyos:page-ready", init);
})();

(() => {
  function init() {
    if (!window.beautyosPageScope) window.beautyosPageScope = new AbortController();
    const signal = window.beautyosPageScope.signal;
    const page = document.querySelector('.ld-page');
    if (!page) return;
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
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, {once:true});
  else init();
  document.addEventListener("beautyos:page-ready", init);
})();

document.addEventListener("change",e=>{
 if(!e.target.matches("#lead-form select[name=source]"))return;
 const field=document.querySelector("#lead-form input[name=contact_handle]");
 if(field)field.placeholder=({instagram:"شناسه اینستاگرام",whatsapp:"شماره واتساپ",website:"ایمیل یا شناسه ارتباطی"})[e.target.value]||"شناسه یا راه ارتباطی دیگر";
});
