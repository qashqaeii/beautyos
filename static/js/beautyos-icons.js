(function () {
  "use strict";

  // Crop the approved artwork once, then reuse transparent, in-memory icons.
  // Coordinates are normalized to the original 1408 x 1056 presentation.
  var script = document.currentScript;
  var source = script && script.dataset.iconSheet;
  var crops = {
    expenses:[122,230,150,110], payments:[403,226,146,111], staff:[688,218,130,124],
    customers:[925,226,141,110], services:[1167,217,145,123],
    salon:[118,420,159,122], inventory:[388,413,166,128], loyalty:[678,421,135,116],
    members:[925,426,135,109], commission:[1184,439,133,105],
    specialist:[118,618,147,126], reception:[395,615,172,128], management:[673,623,145,122],
    overview:[927,615,125,121], portfolio:[1168,628,150,111],
    support:[495,822,154,123], calendar:[781,821,150,117]
  };
  var aliases = {
    "receipt":"expenses","receipt-text":"expenses","wallet":"payments","wallet-cards":"payments",
    "credit-card":"payments","user-round":"staff","users":"customers","users-round":"customers",
    "scissors":"services","flower-2":"services","store":"salon","building-2":"salon",
    "boxes":"inventory","package":"inventory","gem":"loyalty","crown":"loyalty",
    "user-plus":"members","percent":"commission","sparkles":"specialist",
    "concierge-bell":"reception","briefcase":"management","briefcase-business":"management",
    "settings":"management","layout-dashboard":"overview","images":"portfolio","image":"portfolio",
    "life-buoy":"support","headset":"support","calendar-days":"calendar","calendar":"calendar",
    "calendar-check":"calendar","calendar-clock":"calendar","user-round-check":"staff"
  };
  var cache = Object.create(null);
  function paintBrandIcons() {
    document.querySelectorAll("svg[data-lucide], svg.lucide").forEach(function (svg) {
      var name = svg.getAttribute("data-lucide");
      if (!name) {
        var cls = (svg.getAttribute("class") || "").match(/(?:^|\s)lucide-([\w-]+)/);
        name = cls && cls[1];
      }
      var key = aliases[name];
      if (svg.closest(".maison-sidebar-footer__avatar")) return;
      if (svg.closest(".management-hub-emblem") && name === "sparkles") key = "loyalty";
      if (svg.closest(".management-hub-emblem") && name === "briefcase-business") key = "services";
      if (!key || !cache[key]) return;
      svg.classList.add("beautyos-art-icon");
      svg.style.setProperty("--beautyos-art", 'url("' + cache[key] + '")');
    });
  }
  function loadArtwork() {
    if (!source) return;
    var image = new Image();
    image.onload = function () {
      try {
        Object.keys(crops).forEach(function (key) {
          var box = crops[key], canvas = document.createElement("canvas");
          var w = box[2], h = box[3];
          canvas.width = w; canvas.height = h;
          var ctx = canvas.getContext("2d", {willReadFrequently:true});
          ctx.drawImage(image, box[0]*image.width/1408, box[1]*image.height/1056,
            w*image.width/1408, h*image.height/1056, 0, 0, w, h);
          var pixels = ctx.getImageData(0,0,w,h), d = pixels.data;
          // Estimate the pale backdrop from the four corners; remove connected
          // backdrop only, so light highlights inside the illustration remain.
          var corners = [0,(w-1)*4,(h-1)*w*4,(w*h-1)*4];
          var bg = [0,1,2].map(function(c){return corners.reduce(function(sum,i){return sum+d[i+c];},0)/4;});
          var visited = new Uint8Array(w*h), queue = [];
          function add(p) {
            if (p<0 || p>=w*h || visited[p]) return;
            visited[p]=1;
            var i=p*4, delta=Math.max(Math.abs(d[i]-bg[0]),Math.abs(d[i+1]-bg[1]),Math.abs(d[i+2]-bg[2]));
            if(delta>35) return;
            d[i+3]=Math.round(255*Math.max(0,(delta-12)/23));
            queue.push(p);
          }
          for(var x=0;x<w;x++){add(x);add((h-1)*w+x);}
          for(var y=0;y<h;y++){add(y*w);add(y*w+w-1);}
          for(var q=0;q<queue.length;q++){
            var p=queue[q]; if(p%w) add(p-1); if(p%w<w-1) add(p+1);
            add(p-w);add(p+w);
          }
          ctx.putImageData(pixels,0,0);
          cache[key]=canvas.toDataURL("image/png");
        });
        paintBrandIcons();
      } catch (err) { /* retain accessible Lucide fallback */ }
    };
    image.src = source;
  }

  function initLucideIcons() {
    var api = window.lucide;
    if (!api || typeof api.createIcons !== "function") {
      return false;
    }
    api.createIcons({
      attrs: {
        "stroke-width": "1.75",
        "aria-hidden": "true",
      },
    });
    paintBrandIcons();
    return true;
  }

  function scheduleInit() {
    if (initLucideIcons()) {
      return;
    }
    var attempts = 0;
    var timer = window.setInterval(function () {
      attempts += 1;
      if (initLucideIcons() || attempts >= 40) {
        window.clearInterval(timer);
      }
    }, 50);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", scheduleInit);
  } else {
    scheduleInit();
  }

  window.addEventListener("load", initLucideIcons);
  document.addEventListener("alpine:initialized", initLucideIcons);
  document.body.addEventListener("htmx:afterSwap", initLucideIcons);
  document.addEventListener("beautyos:icons", initLucideIcons);

  window.beautyosInitIcons = initLucideIcons;
  loadArtwork();
})();