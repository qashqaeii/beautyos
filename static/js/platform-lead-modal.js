(() => {
  "use strict";
  const dialog=document.querySelector("#lead-create-dialog");
  if(!dialog || typeof dialog.showModal!=="function")return;
  const body=dialog.querySelector("[data-lead-modal-body]");
  let opener=null, endpoint=null, generation=0, busy=false;
  const enhance=()=>{
    if(window.lucide?.createIcons)window.lucide.createIcons();
    const form=body.querySelector("form");
    if(!form)return;
    const stage=form.elements.stage,reason=form.elements.loss_reason;
    const sync=()=>{
      const visible=stage.value==="lost";
      reason.closest(".lc-field").hidden=!visible;
      reason.required=visible;
    };
    stage.addEventListener("change",sync);sync();
    (body.querySelector(".lc-invalid input,.lc-invalid select")||form.elements.name).focus();
  };
  document.addEventListener("click",async event=>{
    const link=event.target.closest("a[href]");
    if(!link||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey||event.button!==0)return;
    const url=new URL(link.href,location.href);
    if(url.origin!==location.origin||!url.pathname.endsWith("/control/sales/new/"))return;
    event.preventDefault();
    opener=link;endpoint=url.href;
    const current=++generation;
    body.textContent="در حال دریافت فرم…";
    if(!dialog.open)dialog.showModal();
    try{
      const response=await fetch(endpoint,{headers:{"X-Lead-Modal":"1"},credentials:"same-origin"});
      if(!response.ok||response.redirected)throw Error();
      const html=await response.text();
      if(current!==generation||!dialog.open)return;
      body.innerHTML=html;enhance();
    }catch{if(current===generation&&dialog.open)location.assign(endpoint);}
  });
  dialog.addEventListener("click",event=>{
    if(event.target.closest("[data-lead-close]")){event.preventDefault();if(!busy)dialog.close();return;}
    if(event.target===dialog&&!busy){
      const r=dialog.getBoundingClientRect();
      if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)dialog.close();
    }
  });
  dialog.addEventListener("cancel",event=>{if(busy)event.preventDefault();});
  dialog.addEventListener("close",()=>{++generation;body.replaceChildren();if(opener?.isConnected)opener.focus({preventScroll:true});});
  dialog.addEventListener("submit",async event=>{
    const form=event.target.closest("[data-lead-form]");
    if(!form)return;
    event.preventDefault();if(busy)return;busy=true;
    const button=form.querySelector("[type=submit]");
    button.disabled=true;
    try{
      const response=await fetch(form.action,{method:"POST",body:new FormData(form),headers:{"X-Lead-Modal":"1"},credentials:"same-origin"});
      if(response.status===422){body.innerHTML=await response.text();enhance();return;}
      if(!response.ok||response.redirected)throw Error();
      const data=await response.json();
      if(!data.saved)throw Error();
      busy=false;dialog.close();location.reload();
    }catch{
      let message=form.querySelector(".lc-request-error");
      if(!message){message=document.createElement("p");message.className="lc-request-error";message.setAttribute("role","alert");form.prepend(message);}
      message.textContent="نتیجه ثبت تأیید نشد. پیش از تلاش مجدد، بانک سرنخ‌ها را بررسی کنید.";
    }finally{busy=false;button.disabled=false;}
  });
})();
