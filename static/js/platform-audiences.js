(()=>{const dialog=document.getElementById("sub-plan-dialog"),form=document.getElementById("au-builder"),body=document.getElementById("au-modal-body");if(!dialog||!form||!body)return;
requestAnimationFrame(()=>{body.scrollTop=0;const error=body.querySelector(".errorlist:not(:empty)");if(error)error.scrollIntoView({block:"nearest"});});
const label=document.getElementById("au-preview-label"),count=document.getElementById("au-preview-count");
const dirty=event=>{if(event.target.name==="name")return;label.textContent="شرایط تغییر کرده؛ پیش‌نمایش را بزنید";count.textContent="—";};
form.addEventListener("input",dirty);form.addEventListener("change",dirty);
})();