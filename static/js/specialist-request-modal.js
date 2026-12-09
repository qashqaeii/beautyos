(() => {
 const dialog=document.getElementById("sr-dialog");
 if(!dialog)return;
 dialog.addEventListener("cancel",e=>{e.preventDefault();window.location.assign(dialog.dataset.return);});
 if(typeof dialog.showModal==="function")dialog.showModal();else dialog.setAttribute("open","");
 const kind=dialog.querySelector('[name="kind"]');
 const dates=dialog.querySelector("[data-request-dates]");
 const hint=dialog.querySelector("[data-date-hint]");
 function sync(){
   const visible=["leave","shift"].includes(kind.value);
   // Keep bound fields visible if the server returned date errors.
   const errors=!!dates.querySelector(".errorlist");
   dates.hidden=!visible&&!errors;
   hint.hidden=dates.hidden;
   dates.querySelectorAll("input,select,button").forEach(el=>{el.disabled=dates.hidden;});
 }
 kind.addEventListener("change",sync);sync();
})();
