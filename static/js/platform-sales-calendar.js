(() => {
  const section=document.querySelector(".sc-schedule");
  if (!section) return;
  document.addEventListener("click", event => {
    const link=event.target.closest("[data-schedule-day]");
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    section.querySelector("[name=day]").value=link.dataset.scheduleDay;
    if (link.dataset.scheduleLead) section.querySelector("[name=lead]").value=link.dataset.scheduleLead;
    else section.querySelector("[name=lead]").value="";
    section.scrollIntoView({block:"nearest"});
    section.querySelector("[name=lead]").focus({preventScroll:true});
  });
})();
