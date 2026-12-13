(function () {
  "use strict";
  let active=null, opener=null;
  function openDialog(dialog, trigger) {
    if (!dialog || typeof dialog.showModal !== "function") return false;
    if (active && active !== dialog) active.close();
    opener=trigger || null;
    if (trigger?.dataset.clubCustomer) { const field=dialog.querySelector("[name=customer]"); if(field) field.value=trigger.dataset.clubCustomer; }
    if (!dialog.open) dialog.showModal();
    active=dialog;
    document.documentElement.classList.add("club-dialog-open");
    const invalid=dialog.querySelector("[aria-invalid='true']");
    (invalid || dialog.querySelector("h2"))?.focus({preventScroll:true});
    return true;
  }
  document.addEventListener("click", event => {
    const trigger=event.target.closest("[data-club-open]");
    if (trigger && openDialog(document.getElementById(trigger.dataset.clubOpen),trigger)) {
      event.preventDefault(); return;
    }
    const close=event.target.closest("[data-club-close]");
    if (close) close.closest("dialog")?.close();
    if (event.target === active && active) {
      const rect=active.getBoundingClientRect();
      if (event.clientX<rect.left || event.clientX>rect.right || event.clientY<rect.top || event.clientY>rect.bottom) active.close();
    }
  });
  function initPicker(root) {
    if(root.dataset.pickerReady)return;
    const input=root.querySelector("[data-picker-search]"),value=root.querySelector("[data-picker-value]"),results=root.querySelector("[data-picker-results]"),status=root.querySelector("[data-picker-status]");
    if(!input)return;
    root.dataset.pickerReady="1";
    let timer, generation=0, controller;
    const hide=()=>{results.hidden=true;results.replaceChildren();};
    const invalidate=()=>{generation++;clearTimeout(timer);controller?.abort();};
    async function search(){
      const current=++generation;
      controller?.abort();controller=new AbortController();
      status.textContent="در حال جست‌وجو…";
      try{
        const url=new URL(root.dataset.searchUrl,location.origin);url.searchParams.set("q",input.value.trim());
        const response=await fetch(url,{credentials:"same-origin",headers:{Accept:"application/json"},signal:controller.signal});
        if(!response.ok)throw Error("search");
        const data=await response.json();if(current!==generation||!root.isConnected)return;
        results.replaceChildren();
        for(const row of data.results||[]){
          const button=document.createElement("button");button.type="button";button.className="club-picker-option";
          const name=document.createElement("strong");name.textContent=row.name;
          const phone=document.createElement("small");phone.dir="ltr";phone.textContent=row.phone;
          button.append(name,phone);button.addEventListener("click",()=>{invalidate();value.value=String(row.id);input.value=row.name;input.setCustomValidity("");status.textContent="مشتری انتخاب شد";hide();input.focus();});results.append(button);
        }
        results.hidden=!results.childElementCount;
        status.textContent=results.childElementCount?(data.has_more?"برای نتایج دقیق‌تر، نام یا شماره بیشتری وارد کنید.":"مشتری موردنظر را انتخاب کنید."):"مشتری یافت نشد.";
      }catch(error){if(current===generation&&error.name!=="AbortError"){hide();status.textContent="جست‌وجو ناموفق بود؛ دوباره تلاش کنید.";}}
    }
    input.addEventListener("input",()=>{invalidate();value.value="";input.setCustomValidity("مشتری را از نتایج انتخاب کنید.");hide();timer=setTimeout(search,250);});
    input.addEventListener("focus",()=>{if(!value.value)search();});
    input.addEventListener("keydown",event=>{if(event.key==="Escape"&&!results.hidden){event.preventDefault();event.stopPropagation();invalidate();hide();}else if(event.key==="ArrowDown"&&!results.hidden){event.preventDefault();results.querySelector("button")?.focus();}else if(event.key==="Enter"&&!value.value){event.preventDefault();search();}});
    root.closest("dialog")?.addEventListener("close",()=>{invalidate();hide();});
    input.setCustomValidity(value.value?"":"مشتری را از نتایج انتخاب کنید.");
  }
  function init() {
    document.querySelectorAll("[data-club-picker]").forEach(initPicker);
    document.querySelectorAll(".club-dialog__form").forEach(form=>{
      if(form.dataset.clubSubmitReady)return;form.dataset.clubSubmitReady="1";
      form.addEventListener("submit",event=>{
        if(form.dataset.submitting){event.preventDefault();return;}
        if(event.defaultPrevented)return;
        form.dataset.submitting="1";
        const button=form.querySelector("button[type=submit]");
        if(button)button.disabled=true;
      });
    });
    window.addEventListener("pageshow",()=>document.querySelectorAll(".club-dialog__form").forEach(form=>{delete form.dataset.submitting;const button=form.querySelector("button[type=submit]");if(button)button.disabled=false;}));
    document.querySelectorAll(".club-dialog").forEach(dialog => {
      if(dialog.dataset.clubDialogReady)return;dialog.dataset.clubDialogReady="1";
      dialog.addEventListener("close", () => {
        if (active!==dialog) return;
        if (window.__beautyosJalaliCalendarOpen) {
          dialog.querySelectorAll("[data-jalali-date]").forEach(el=>window.Alpine?.$data(el)?.closeCalendar?.());
        }
        active=null;
        document.documentElement.classList.remove("club-dialog-open");
        if (opener?.isConnected) opener.focus({preventScroll:true});
        opener=null;
      });
      dialog.addEventListener("cancel",event=>{if(window.__beautyosJalaliCalendarOpen)event.preventDefault();});
    });
    const invalid=document.querySelector(".club-dialog[data-club-autopen]");
    if (invalid) openDialog(invalid,document.querySelector('[data-club-open="'+invalid.id+'"]'));
  }
  document.addEventListener("beautyos:page-ready",init);
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",init,{once:true});else init();
})();