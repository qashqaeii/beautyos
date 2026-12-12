/* BeautyOS editorial select: original controls remain the form source of truth. */
(() => {
  "use strict";
  if (!HTMLElement.prototype.showPopover) return;
  let current = null, serial = 0;
  const disabled = option => option.disabled || option.parentElement?.disabled;
  const eligible = el => el instanceof HTMLSelectElement && !el.multiple &&
    el.size <= 1 && !el.matches(":disabled,.appt-choice-native,[data-native-select]") &&
    !el.closest("[data-native-select],.appt-choice") &&
    !el.matches(".appt-booking-form--modal .appt-booking-fields select[name=service],.appt-booking-form--modal .appt-booking-fields select[name=staff]") &&
    el.getClientRects().length > 0;
  function close(focus = false) {
    const state = current;
    if (!state) return;
    current = null;
    state.observer.disconnect();
    state.panel.hidePopover();
    state.panel.remove();
    if (state.expanded === null) state.select.removeAttribute("aria-expanded");
    else state.select.setAttribute("aria-expanded", state.expanded);
    if (state.controls === null) state.select.removeAttribute("aria-controls");
    else state.select.setAttribute("aria-controls", state.controls);
    if (focus && state.select.isConnected) state.select.focus({preventScroll:true});
  }
  function position() {
    if (!current) return;
    const {select,panel} = current;
    if (!select.isConnected || !eligible(select)) { close(); return; }
    const r = select.getBoundingClientRect(), viewport = window.visualViewport;
    const leftEdge = viewport?.offsetLeft || 0, topEdge = viewport?.offsetTop || 0;
    const vw = viewport?.width || document.documentElement.clientWidth;
    const vh = viewport?.height || window.innerHeight;
    if (r.bottom < topEdge || r.top > topEdge + vh) { close(); return; }
    const width = Math.min(Math.max(r.width, 200), vw - 16);
    const below = topEdge + vh - r.bottom - 12, above = r.top - topEdge - 12;
    const upwards = below < 200 && above > below;
    panel.style.width = width + "px";
    panel.style.maxHeight = Math.max(60, Math.min(320, upwards ? above : below)) + "px";
    panel.style.left = Math.max(leftEdge + 8, Math.min(r.right - width, leftEdge + vw - width - 8)) + "px";
    panel.style.top = (upwards ? Math.max(topEdge + 8, r.top - panel.offsetHeight - 6) : r.bottom + 6) + "px";
  }
  function choose(index) {
    if (!current) return;
    const {select} = current, option = select.options[index];
    if (!option || disabled(option)) return;
    const changed = select.selectedIndex !== index;
    select.selectedIndex = index;
    close(true);
    if (changed) {
      select.dispatchEvent(new Event("input", {bubbles:true}));
      select.dispatchEvent(new Event("change", {bubbles:true}));
    }
  }
  function open(select) {
    if (!eligible(select)) return;
    if (current?.select === select) { close(true); return; }
    close();
    const panel = document.createElement("div");
    panel.className = "bo-select-menu";
    panel.id = "bo-select-menu-" + (++serial);
    panel.setAttribute("popover","manual");
    panel.setAttribute("role","listbox");
    panel.setAttribute("aria-label",select.getAttribute("aria-label") || select.labels?.[0]?.textContent?.trim() || "انتخاب گزینه");
    panel.dir = getComputedStyle(select).direction;
    const items = [];
    const render = () => {
      panel.replaceChildren(); items.length = 0;
      for (const child of select.children) {
        if (child.tagName === "OPTGROUP") {
          const label = document.createElement("div");
          label.className = "bo-select-group"; label.textContent = child.label;
          label.setAttribute("aria-hidden","true"); panel.append(label);
        }
        const options = child.tagName === "OPTGROUP" ? [...child.children] : [child];
        for (const option of options) {
          if (option.tagName !== "OPTION" || option.hidden || option.parentElement.hidden) continue;
          const item = document.createElement("div");
          item.className = "bo-select-option"; item.setAttribute("role","option");
          item.setAttribute("aria-selected",String(option.selected));
          item.setAttribute("aria-disabled",String(!!disabled(option)));
          item.tabIndex = -1;
          const label = document.createElement("span"); label.textContent = option.label;
          item.append(label);
          item.addEventListener("click", () => choose(option.index));
          panel.append(item);
          if (!disabled(option)) items.push(item);
        }
      }
      if (!panel.children.length) {
        const empty = document.createElement("div"); empty.className="bo-select-group";
        empty.textContent="گزینه‌ای موجود نیست"; panel.append(empty);
      }
    };
    const observer = new MutationObserver(() => { if (!eligible(select)) close(); else {render(); position();} });
    current = {select,panel,observer,expanded:select.getAttribute("aria-expanded"),controls:select.getAttribute("aria-controls")};
    select.setAttribute("aria-expanded","true"); select.setAttribute("aria-controls",panel.id);
    (select.closest("dialog[open]") || document.body).append(panel);
    render();
    panel.addEventListener("keydown", event => {
      const index = items.indexOf(document.activeElement);
      let next;
      if (event.key === "Escape") {event.preventDefault();event.stopPropagation();close(true);return;}
      if (event.key === "Tab") {close(true);return;}
      if (event.key === "ArrowDown") next = Math.min(items.length-1,index+1);
      else if (event.key === "ArrowUp") next = Math.max(0,index-1);
      else if (event.key === "Home") next = 0;
      else if (event.key === "End") next = items.length-1;
      else if (event.key === "Enter" || event.key === " ") {event.preventDefault();document.activeElement.click();return;}
      else if (event.key.length === 1 && !event.ctrlKey && !event.metaKey) {
        const term = event.key.normalize("NFKC").toLocaleLowerCase();
        next = items.findIndex((item,i)=>i>index && item.textContent.trim().normalize("NFKC").toLocaleLowerCase().startsWith(term));
        if(next<0) next=items.findIndex(item=>item.textContent.trim().normalize("NFKC").toLocaleLowerCase().startsWith(term));
      } else return;
      event.preventDefault(); items[next]?.focus({preventScroll:true}); items[next]?.scrollIntoView({block:"nearest"});
    });
    try { panel.showPopover(); } catch (_) {close();return;}
    position();
    const active = items.find(item=>item.getAttribute("aria-selected")==="true") || items[0];
    if (active) {active.focus({preventScroll:true});active.scrollIntoView({block:"nearest"});}
    else {panel.tabIndex=-1;panel.focus({preventScroll:true});}
    observer.observe(select,{childList:true,subtree:true,attributes:true,characterData:true});
  }
  document.addEventListener("pointerdown",event => {
    if (eligible(event.target) && event.button === 0) {event.preventDefault(); open(event.target);}
    else if (current && !current.panel.contains(event.target)) close();
  },true);
  document.addEventListener("click",event => {
    if (eligible(event.target)) {event.preventDefault(); if(event.detail===0) open(event.target);}
  },true);
  document.addEventListener("keydown",event => {
    if (eligible(event.target) && ["Enter"," ","ArrowDown","ArrowUp","F4"].includes(event.key)) {
      event.preventDefault(); open(event.target);
    }
  },true);
  document.addEventListener("change",event=>{if(current?.select===event.target)close();},true);
  document.addEventListener("reset",()=>close(),true);
  document.addEventListener("beautyos:page-ready",()=>close());
  document.addEventListener("htmx:beforeSwap",()=>close());
  window.addEventListener("resize",position,{passive:true});
  document.addEventListener("scroll",event=>{if(current && !current.panel.contains(event.target))position();},true);
  window.visualViewport?.addEventListener("resize",position);
  window.visualViewport?.addEventListener("scroll",position);
})();
