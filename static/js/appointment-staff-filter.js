(function () {
  "use strict";
  const initialized = new WeakSet();
  function init(staff) {
    if (initialized.has(staff)) return;
    const form = staff.closest("form");
    const service = form && form.elements.namedItem("service");
    if (!service || service.tagName !== "SELECT") return;
    initialized.add(staff);
    const options = Array.from(staff.options).filter(option => option.value).map(option => option.cloneNode(true));
    const hint = document.createElement("p");
    hint.className = "text-xs text-ink-muted";
    hint.style.marginTop = "4px";
    hint.setAttribute("aria-live", "polite");
    staff.insertAdjacentElement("afterend", hint);
    function filter() {
      const previous = staff.value;
      const eligible = service.value ? options.filter(option =>
        (option.dataset.serviceIds || "").split(",").includes(service.value)) : [];
      const placeholder = document.createElement("option");
      placeholder.value = "";
      placeholder.textContent = !service.value ? "ابتدا خدمت را انتخاب کنید" :
        eligible.length ? "انتخاب متخصص" : "متخصصی برای این خدمت تعریف نشده";
      staff.replaceChildren(placeholder, ...eligible.map(option => option.cloneNode(true)));
      staff.value = eligible.some(option => option.value === previous) ? previous : "";
      staff.disabled = !service.value || !eligible.length;
      hint.textContent = service.value && !eligible.length ? "برای این خدمت متخصص قابل رزرو تعریف نشده است." : "";
      hint.classList.toggle("appt-staff-unavailable", !!hint.textContent);
      if (staff.value !== previous) staff.dispatchEvent(new Event("change", { bubbles: true }));
    }
    service.addEventListener("change", filter);
    filter();
  }
  // Progressive enhancement: retain the real select for POST and validation.
  // Search lives inside the opened picker, never as an extra permanent field.
  const enhanced = new WeakSet();
  const normalize = text => String(text).normalize("NFKC").replace(/ي/g,"ی").replace(/ك/g,"ک").replace(/‌/g," ").trim().toLowerCase();
  function enhance(select) {
    if (enhanced.has(select)) return;
    const wrapper = select.closest(".customer-form-field");
    if (!wrapper) return;
    enhanced.add(select);
    const isStaff = select.name === "staff";
    const form = select.closest("form");
    const service = form?.elements.namedItem("service");
    const picker = document.createElement("div");
    picker.className = "appt-choice";
    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "appt-choice-trigger";
    trigger.setAttribute("aria-expanded", "false");
    trigger.setAttribute("aria-controls", select.id + "-choices");
    trigger.setAttribute("aria-label", isStaff ? "انتخاب متخصص" : "انتخاب خدمت");
    const value = document.createElement("span");
    value.className = "appt-choice-value";
    const arrow = document.createElement("span");
    arrow.className = "appt-choice-arrow";
    arrow.setAttribute("aria-hidden","true");
    trigger.append(value, arrow);
    const panel = document.createElement("div");
    panel.className = "appt-choice-panel";
    panel.id = select.id + "-choices";
    panel.hidden = true;
    panel.setAttribute("role", "group");
    panel.setAttribute("aria-label", isStaff ? "گزینه‌های متخصص" : "گزینه‌های خدمت");
    const search = document.createElement("input");
    search.type = "search";
    search.className = "input-field appt-choice-search";
    search.placeholder = isStaff ? "جست‌وجوی متخصص…" : "جست‌وجوی خدمت…";
    search.setAttribute("aria-label", search.placeholder);
    search.autocomplete = "off";
    const list = document.createElement("div");
    list.className = "appt-choice-list";
    const status = document.createElement("p");
    status.className = "appt-choice-empty";
    status.setAttribute("role","status");
    panel.append(search, list, status);
    picker.append(trigger,panel);
    select.insertAdjacentElement("afterend",picker);
    select.classList.add("appt-choice-native");
    select.tabIndex = -1;
    const label = wrapper.querySelector("label");
    label?.addEventListener("click", event => { event.preventDefault(); trigger.focus(); });
    function close(restoreFocus=false) {
      panel.hidden = true;
      trigger.setAttribute("aria-expanded","false");
      if (restoreFocus) trigger.focus();
    }
    function render() {
      const selected = select.selectedOptions[0];
      const options = Array.from(select.options).filter(o=>o.value && !o.disabled);
      const term = normalize(search.value);
      value.textContent = selected?.value ? selected.textContent.trim() :
        isStaff && !service?.value ? "ابتدا خدمت را انتخاب کنید" :
        isStaff && !options.length ? "متخصص قابل رزرو ندارد" :
        isStaff ? "انتخاب متخصص" : "انتخاب خدمت";
      trigger.classList.toggle("is-placeholder",!selected?.value);
      trigger.title = value.textContent;
      trigger.disabled = select.disabled;
      search.disabled = select.disabled || !options.length;
      list.replaceChildren();
      for (const option of options.filter(o=>normalize(o.textContent).includes(term))) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "appt-choice-option";
        button.textContent = option.textContent.trim();
        button.setAttribute("aria-pressed",String(option.selected));
        button.addEventListener("click",()=>{
          select.value = option.value;
          select.dispatchEvent(new Event("input",{bubbles:true}));
          select.dispatchEvent(new Event("change",{bubbles:true}));
          close(true);
        });
        list.append(button);
      }
      status.textContent = list.children.length ? "" : options.length ? "نتیجه‌ای پیدا نشد." :
        isStaff && !service?.value ? "ابتدا خدمت موردنظر را انتخاب کنید." :
        isStaff ? "برای این خدمت متخصص فعال و قابل رزروی تعریف نشده است. خدمت دیگری انتخاب کنید یا از مدیر سالن بخواهید تخصیص خدمات را بررسی کند." :
        "خدمت فعالی برای رزرو ثبت نشده است.";
      status.hidden = !status.textContent;
    }
    trigger.addEventListener("click",()=>{
      if (select.disabled) return;
      if (!panel.hidden) { close(); return; }
      form.querySelectorAll(".appt-choice-panel:not([hidden])").forEach(other=>{
        if(other!==panel){other.hidden=true;other.previousElementSibling.setAttribute("aria-expanded","false");}
      });
      search.value="";
      render();
      panel.hidden=false;
      trigger.setAttribute("aria-expanded","true");
      if(!search.disabled) search.focus({preventScroll:true});
      panel.scrollIntoView({block:"nearest",inline:"nearest"});
    });
    search.addEventListener("input",render);
    picker.addEventListener("keydown",event=>{
      if(event.key==="Escape" && !panel.hidden){event.preventDefault();event.stopPropagation();close(true);}
      if(event.key==="Enter" && event.target===search){event.preventDefault();list.querySelector("button")?.click();}
      if(event.key==="ArrowDown" && event.target===search){event.preventDefault();list.querySelector("button")?.focus();}
    });
    picker.addEventListener("focusout",event=>{if(event.relatedTarget && !picker.contains(event.relatedTarget))close();});
    document.addEventListener("pointerdown", event => {
      if (!panel.hidden && !picker.contains(event.target)) close();
    });
    select.addEventListener("invalid",event=>{event.preventDefault();trigger.focus();trigger.setAttribute("aria-invalid","true");if(panel.hidden)trigger.click();});
    select.addEventListener("change",()=>{trigger.removeAttribute("aria-invalid");search.value="";render();});
    select.addEventListener("invalid",()=>{trigger.setAttribute("aria-invalid","true");});
    new MutationObserver(() => {
      if (select.disabled && !panel.hidden) close();
      render();
    }).observe(select,{childList:true,attributes:true,attributeFilter:["disabled"]});
    render();
  }
  function scan(root) {
    if (root.matches?.("select[data-booking-staff-filter]")) init(root);
    root.querySelectorAll?.("select[data-booking-staff-filter]").forEach(init);
    const selector = ".appt-booking-form--modal .appt-booking-fields select[name=service], .appt-booking-form--modal .appt-booking-fields select[name=staff]";
    if (root.matches?.(selector)) enhance(root);
    root.querySelectorAll?.(selector).forEach(enhance);
  }
  function start() {
    scan(document);
    new MutationObserver(records => {
      for (const record of records) for (const node of record.addedNodes) {
        if (node.nodeType === 1) scan(node);
      }
    }).observe(document.body, { childList: true, subtree: true });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start, { once: true });
  else start();
})();
