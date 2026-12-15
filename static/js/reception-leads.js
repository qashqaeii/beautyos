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

(() => {
 function init(){
  const page=document.querySelector(".ld-page"), form=page?.querySelector(".ld-filter");
  if(!form||form.dataset.liveBound)return;form.dataset.liveBound="1";
  const signal=window.beautyosPageScope?.signal;
  let timer,controller;
  const formatDates=()=>page.querySelectorAll("[data-ld-history-time]").forEach(el=>{const d=new Date(el.dateTime);if(!Number.isNaN(+d))el.textContent=new Intl.DateTimeFormat("fa-IR-u-ca-persian",{dateStyle:"medium",timeStyle:"short"}).format(d);});
  formatDates();
  async function load(url,updateForm=false){
   clearTimeout(timer);controller?.abort();const active=new AbortController();controller=active;
   const feedback=page.querySelector("[data-ld-feedback]");feedback.hidden=false;feedback.textContent="در حال دریافت نتایج…";
   try{
    const res=await fetch(url,{credentials:"same-origin",cache:"no-store",signal:active.signal});
    if(!res.ok||res.redirected)throw Error("response");
    const doc=new DOMParser().parseFromString(await res.text(),"text/html");
    if(active.signal.aborted||!page.isConnected)return;
    const selectors=["[data-ld-results]","[data-ld-details]",".ld-toolbar",".ld-kpis"];
    if(selectors.some(s=>!doc.querySelector(s)||!page.querySelector(s)))throw Error("fragment");
    for(const s of selectors)page.querySelector(s).replaceWith(document.importNode(doc.querySelector(s),true));
    if(updateForm){const params=new URL(url).searchParams;for(const el of form.elements){if(el.name)el.value=params.get(el.name)|| (el.name==="view"?"table":"");}}
    history.replaceState(history.state,"",url);window.lucide?.createIcons();window.beautyosInitIcons?.();formatDates();feedback.hidden=true;
   }catch(e){if(!active.signal.aborted)feedback.textContent="دریافت نتایج ناموفق بود.";}
  }
  function submit(immediate){clearTimeout(timer);controller?.abort();const url=new URL(form.action,location.href);url.search=new URLSearchParams(new FormData(form));if(immediate)load(url);else timer=setTimeout(()=>load(url),300);}
  form.addEventListener("submit",e=>{e.preventDefault();submit(true);});
  form.addEventListener("input",e=>{if(e.target.name==="q"&&!e.isComposing)submit(false);});
  form.addEventListener("compositionend",()=>submit(false));
  form.addEventListener("change",e=>{if(e.target.tagName==="SELECT")submit(true);});
  page.addEventListener("click",e=>{const a=e.target.closest("[data-ld-filter-link],.ld-kpis a,.rp-pagination a");if(!a||e.defaultPrevented||e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;e.preventDefault();load(new URL(a.href),true);});
  signal?.addEventListener("abort",()=>{clearTimeout(timer);controller?.abort();},{once:true});
 }
 if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",init,{once:true});else init();
 document.addEventListener("beautyos:page-ready",init);
})();
