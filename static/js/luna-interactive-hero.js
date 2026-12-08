/* Pointer-driven bounded gravity, no dependencies or permanent animation loop. */
(() => {
  "use strict";
  const stage = document.querySelector("[data-beauty-stage]");
  if (!stage) return;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const items = [...stage.querySelectorAll("[data-item]")].map(el => ({el,x:0,y:0,vx:0,vy:0,r:0,vr:0,active:false,id:null}));
  let frame=0,last=0;
  const clamp=(v,a,b)=>Math.min(Math.max(v,a),b);
  function measure(o){
    const w=stage.clientWidth,h=stage.clientHeight;
    const style=getComputedStyle(o.el);
    o.homeX=parseFloat(style.left);o.homeY=parseFloat(style.top);
    o.hw=o.el.offsetWidth/2;o.hh=o.el.offsetHeight/2;
    o.angle=parseFloat(style.getPropertyValue("--angle"))||0;
    o.minX=o.hw-o.homeX;o.maxX=Math.max(o.minX,w-o.hw-o.homeX);
    o.minY=o.hh-o.homeY;o.maxY=Math.max(o.minY,h-o.hh-38-o.homeY);
  }
  function paint(o){o.el.style.transform="translate(-50%,-50%) translate3d("+o.x+"px,"+o.y+"px,0) rotate("+(o.angle+o.r)+"deg)";}
  function reset(){for(const o of items){if(o.id!==null && o.el.hasPointerCapture(o.id)) o.el.releasePointerCapture(o.id);o.id=null;o.active=false;o.el.classList.remove("is-grabbed");o.x=o.y=o.vx=o.vy=o.r=o.vr=0;measure(o);paint(o);}cancelAnimationFrame(frame);frame=0;last=0;}
  function wake(){if(!frame){last=0;frame=requestAnimationFrame(tick);}}
  function tick(now){
    frame=0;const dt=last?Math.min((now-last)/1000,.032):1/60;last=now;let moving=false;
    for(const o of items){
      if(!o.active||o.id!==null)continue;
      o.vy+=1050*dt;o.x+=o.vx*dt;o.y+=o.vy*dt;o.r+=o.vr*dt;
      if(o.x<o.minX||o.x>o.maxX){o.x=clamp(o.x,o.minX,o.maxX);o.vx*=-.35;}
      if(o.y<o.minY){o.y=o.minY;o.vy=Math.abs(o.vy)*.3;}
      if(o.y>=o.maxY){o.y=o.maxY;o.vy*=-.32;o.vx*=.76;o.vr*=.65;if(Math.abs(o.vy)<35&&Math.abs(o.vx)<15&&Math.abs(o.vr)<12){o.active=false;o.vx=o.vy=o.vr=0;}}
      o.vx*=Math.exp(-1.4*dt);o.vr*=Math.exp(-1.7*dt);o.r=clamp(o.r,-55,55);paint(o);moving ||= o.active;
    }
    if(moving)frame=requestAnimationFrame(tick);else last=0;
  }
  function release(o,e,cancel=false){if(o.id!==e.pointerId)return;o.id=null;o.el.classList.remove("is-grabbed");if(o.el.hasPointerCapture(e.pointerId))o.el.releasePointerCapture(e.pointerId);if(cancel||reduced.matches){o.active=false;return;}if(performance.now()-o.time>100)o.vx=o.vy=0;o.vr=clamp(o.vx*.15,-180,180);o.active=true;wake();}
  for(const o of items){
    o.el.addEventListener("pointerdown",e=>{if(o.id!==null||e.button!==0)return;measure(o);o.id=e.pointerId;o.active=false;o.vx=o.vy=0;o.sx=e.clientX;o.sy=e.clientY;o.ox=o.x;o.oy=o.y;o.px=e.clientX;o.py=e.clientY;o.time=performance.now();o.el.setPointerCapture(e.pointerId);o.el.classList.add("is-grabbed");e.preventDefault();});
    o.el.addEventListener("pointermove",e=>{if(o.id!==e.pointerId)return;const t=performance.now(),dt=Math.max((t-o.time)/1000,.008);o.vx=clamp((e.clientX-o.px)/dt,-850,850);o.vy=clamp((e.clientY-o.py)/dt,-850,850);o.x=clamp(o.ox+e.clientX-o.sx,o.minX,o.maxX);o.y=clamp(o.oy+e.clientY-o.sy,o.minY,o.maxY);o.px=e.clientX;o.py=e.clientY;o.time=t;paint(o);});
    o.el.addEventListener("pointerup",e=>release(o,e));
    o.el.addEventListener("pointercancel",e=>release(o,e,true));
    o.el.addEventListener("lostpointercapture",e=>release(o,e,true));
    o.el.addEventListener("keydown",e=>{const d={ArrowLeft:[-18,0],ArrowRight:[18,0],ArrowUp:[0,-18],ArrowDown:[0,18]}[e.key];if(d){e.preventDefault();measure(o);o.active=false;o.x=clamp(o.x+d[0],o.minX,o.maxX);o.y=clamp(o.y+d[1],o.minY,o.maxY);paint(o);}else if(e.key==="Escape"){reset();}else if(e.key==="Enter"||e.key===" "){e.preventDefault();measure(o);if(!reduced.matches){o.active=true;o.vx=o.vy=0;wake();}}});
  }
  stage.querySelector("[data-beauty-reset]").addEventListener("click",reset);
  if("ResizeObserver" in window)new ResizeObserver(reset).observe(stage);else window.addEventListener("resize",reset);
  reduced.addEventListener?.("change",reset);
  reset();
})();
