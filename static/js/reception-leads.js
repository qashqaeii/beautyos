(() => {
 function init(){
  const page=document.querySelector(".ld-page");if(!page)return;
  const open=id=>{const d=document.getElementById(id);if(d instanceof HTMLDialogElement&&!d.open)d.showModal();};
  document.addEventListener("click",e=>{
   const t=e.target.closest("[data-ld-open],[data-ld-close]");if(!t)return;
   if(t.hasAttribute("data-ld-close")){t.closest("dialog")?.close();return;}
   const d=document.getElementById(t.dataset.ldOpen);
   if(d?.querySelector('input[name="action"][value="edit"]')&&t.dataset.ldOpen==="lead-form")return;
   e.preventDefault();open(t.dataset.ldOpen);
  });
  const d=page.querySelector("dialog[data-ld-auto]");
  if(d){d.addEventListener("close",()=>{if(d.querySelector('input[name="action"][value="edit"]')){location.replace(location.pathname);return;}const u=new URL(location.href);u.searchParams.delete("new");history.replaceState(null,"",u);});open(d.id);}
 }
 if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",init,{once:true});else init();
})();
