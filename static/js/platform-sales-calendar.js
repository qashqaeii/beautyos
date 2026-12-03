(() => {
  "use strict";
  const dialog=document.querySelector(".sc-dialog");
  if (!dialog || typeof dialog.showModal !== "function") return;
  const form=dialog.querySelector("form");
  const title=dialog.querySelector("#sc-dialog-title");
  const day=form.elements.day, lead=form.elements.lead, time=form.elements.time, note=form.elements.note;
  let opener=null;
  const open=(trigger, preserve=false) => {
    opener=trigger || document.activeElement;
    if (!preserve) {
      form.reset();
      day.value=trigger?.dataset.scheduleDay || day.defaultValue;
      lead.value=trigger?.dataset.scheduleLead || "";
      time.value=trigger?.dataset.scheduleTime || "10:00";
      note.value="";
      dialog.querySelectorAll(".errorlist").forEach(el=>el.remove());
    }
    title.textContent=lead.value ? "زمان‌بندی مجدد پیگیری" : "ثبت برنامه پیگیری";
    if (!dialog.open) dialog.showModal();
    (lead.value ? day : lead).focus();
  };
  document.addEventListener("click", event => {
    const trigger=event.target.closest("[data-schedule-day]");
    if (!trigger || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    open(trigger);
  });
  dialog.querySelectorAll("[data-schedule-close]").forEach(button=>button.addEventListener("click",()=>dialog.close()));
  dialog.addEventListener("click",event=>{
    if(event.target!==dialog)return;
    const r=dialog.getBoundingClientRect();
    if(event.clientX<r.left || event.clientX>r.right || event.clientY<r.top || event.clientY>r.bottom)dialog.close();
  });
  dialog.addEventListener("close",()=>{ if(opener?.isConnected)opener.focus({preventScroll:true}); });
  if(dialog.dataset.invalid==="true")open(null,true);
  else if(location.hash==="#schedule")open(document.querySelector(".pc-exec__heading [data-schedule-day]"));
})();
