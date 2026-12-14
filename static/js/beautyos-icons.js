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
    "calendar-check":"calendar","calendar-clock":"calendar","user-round-check":"staff",
    "banknote":"cash-art","landmark":"bank-art","file-check":"document-art","arrow-left-right":"transfer-art",
    "shield-check":"shield","calendar-check-2":"bookable"
  };
  var cache = Object.create(null);
  // Standalone artwork follows the existing rose-gold icon palette.
  var supplemental = {"shield":"<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 96 96\"><defs><linearGradient id=\"a\" x2=\".85\" y2=\"1\"><stop stop-color=\"#fff1e8\"/><stop offset=\".47\" stop-color=\"#e9b5a6\"/><stop offset=\"1\" stop-color=\"#b77c70\"/></linearGradient><linearGradient id=\"b\" x2=\"1\" y2=\"1\"><stop stop-color=\"#fff7ef\"/><stop offset=\"1\" stop-color=\"#e6b3a3\"/></linearGradient></defs><path d=\"M48 8Q63 19 79 21V47Q77 70 48 86Q19 70 17 47V21Q34 19 48 8Z\" fill=\"url(#a)\" stroke=\"#b98175\" stroke-width=\"2\"/><path d=\"M48 16Q61 25 71 26V47Q70 65 48 77Q26 65 25 47V26Q37 24 48 16Z\" fill=\"url(#b)\" stroke=\"#fff5ee\" stroke-width=\"2\"/><path d=\"m33 46 10 10 20-22\" fill=\"none\" stroke=\"#a66e63\" stroke-width=\"7\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/><path d=\"M80 6q1 9 10 11-9 2-10 11-2-9-11-11 9-2 11-11Z\" fill=\"#edc7ad\"/></svg>","bookable":"<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 96 96\"><defs><linearGradient id=\"a\" x2=\"1\" y2=\"1\"><stop stop-color=\"#fff3eb\"/><stop offset=\"1\" stop-color=\"#dba396\"/></linearGradient><linearGradient id=\"b\" x2=\"0\" y2=\"1\"><stop stop-color=\"#eec2b5\"/><stop offset=\"1\" stop-color=\"#b87d70\"/></linearGradient></defs><rect x=\"10\" y=\"18\" width=\"70\" height=\"65\" rx=\"12\" fill=\"url(#a)\" stroke=\"#b98175\" stroke-width=\"2\"/><path d=\"M22 18h46q12 0 12 12v10H10V30q0-12 12-12Z\" fill=\"url(#b)\"/><path d=\"M27 10v17M62 10v17\" stroke=\"#ad786c\" stroke-width=\"7\" stroke-linecap=\"round\"/><path d=\"M27 10v13M62 10v13\" stroke=\"#f8dbce\" stroke-width=\"3\" stroke-linecap=\"round\"/><g fill=\"#c58f83\"><rect x=\"23\" y=\"48\" width=\"10\" height=\"9\" rx=\"2\"/><rect x=\"40\" y=\"48\" width=\"10\" height=\"9\" rx=\"2\"/><rect x=\"57\" y=\"48\" width=\"10\" height=\"9\" rx=\"2\"/><rect x=\"23\" y=\"64\" width=\"10\" height=\"9\" rx=\"2\"/><rect x=\"40\" y=\"64\" width=\"10\" height=\"9\" rx=\"2\"/></g><circle cx=\"73\" cy=\"72\" r=\"19\" fill=\"#dce9d7\" stroke=\"#fffaf6\" stroke-width=\"3\"/><path d=\"m64 72 6 6 12-13\" fill=\"none\" stroke=\"#63876b\" stroke-width=\"4.5\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/></svg>"};
  Object.assign(supplemental, {"cash-art":"<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 96 96\"><defs><linearGradient id=\"g\" x2=\"1\" y2=\"1\"><stop stop-color=\"#fff0e5\"/><stop offset=\"1\" stop-color=\"#bd8175\"/></linearGradient></defs><rect x=\"8\" y=\"25\" width=\"80\" height=\"48\" rx=\"9\" fill=\"url(#g)\" stroke=\"#b98175\" stroke-width=\"2\"/><rect x=\"15\" y=\"32\" width=\"66\" height=\"34\" rx=\"5\" fill=\"none\" stroke=\"#fff3e9\" stroke-width=\"2\"/><circle cx=\"48\" cy=\"49\" r=\"12\" fill=\"#fff4e9\"/><path d=\"M22 49h8m36 0h8\" stroke=\"#ad786c\" stroke-width=\"4\" stroke-linecap=\"round\"/></svg>","bank-art":"<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 96 96\"><defs><linearGradient id=\"g\" x2=\"1\" y2=\"1\"><stop stop-color=\"#fff0e5\"/><stop offset=\"1\" stop-color=\"#bd8175\"/></linearGradient></defs><path d=\"M8 31 48 9 88 31Z\" fill=\"url(#g)\" stroke=\"#b98175\"/><path d=\"M13 78h70v9H13z\" fill=\"url(#g)\"/><g fill=\"url(#g)\" stroke=\"#b98175\"><rect x=\"20\" y=\"36\" width=\"12\" height=\"37\" rx=\"3\"/><rect x=\"42\" y=\"36\" width=\"12\" height=\"37\" rx=\"3\"/><rect x=\"64\" y=\"36\" width=\"12\" height=\"37\" rx=\"3\"/></g></svg>","document-art":"<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 96 96\"><defs><linearGradient id=\"g\" x2=\"1\" y2=\"1\"><stop stop-color=\"#fff0e5\"/><stop offset=\"1\" stop-color=\"#bd8175\"/></linearGradient></defs><rect x=\"18\" y=\"9\" width=\"58\" height=\"78\" rx=\"10\" fill=\"url(#g)\" stroke=\"#b98175\"/><path d=\"M29 29h35M29 40h27M29 51h24\" stroke=\"#fff7ef\" stroke-width=\"4\" stroke-linecap=\"round\"/><circle cx=\"70\" cy=\"71\" r=\"18\" fill=\"#e5eee2\"/><path d=\"m61 71 6 6 12-13\" fill=\"none\" stroke=\"#63876b\" stroke-width=\"4\" stroke-linecap=\"round\"/></svg>","transfer-art":"<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 96 96\"><defs><linearGradient id=\"g\" x2=\"1\" y2=\"1\"><stop stop-color=\"#fff0e5\"/><stop offset=\"1\" stop-color=\"#bd8175\"/></linearGradient></defs><path d=\"M12 30h62l-12-12 7-7 22 24-22 23-7-7 12-12H12Z\" fill=\"url(#g)\" stroke=\"#b98175\"/><path d=\"M84 66H22l12-12-7-7L5 71l22 23 7-7-12-12h62Z\" fill=\"url(#g)\" stroke=\"#b98175\"/></svg>"});
  supplemental["task-art"] = "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 96 96\"><defs><linearGradient id=\"a\" x2=\"1\" y2=\"1\"><stop stop-color=\"#fff1e7\"/><stop offset=\"1\" stop-color=\"#cb9385\"/></linearGradient><linearGradient id=\"b\" x2=\"0\" y2=\"1\"><stop stop-color=\"#eac1aa\"/><stop offset=\"1\" stop-color=\"#ae7766\"/></linearGradient></defs><rect x=\"15\" y=\"13\" width=\"66\" height=\"76\" rx=\"11\" fill=\"url(#a)\" stroke=\"#b98175\" stroke-width=\"2\"/><rect x=\"33\" y=\"7\" width=\"30\" height=\"15\" rx=\"5\" fill=\"url(#b)\" stroke=\"#b98175\"/><g fill=\"#fff7ef\" stroke=\"#b98175\"><rect x=\"25\" y=\"33\" width=\"12\" height=\"12\" rx=\"3\"/><rect x=\"25\" y=\"50\" width=\"12\" height=\"12\" rx=\"3\"/><rect x=\"25\" y=\"67\" width=\"12\" height=\"12\" rx=\"3\"/></g><g fill=\"none\" stroke=\"#a66e63\" stroke-linecap=\"round\" stroke-linejoin=\"round\" stroke-width=\"3\"><path d=\"m27 38 3 3 5-6m-8 20 3 3 5-6M44 39h23M44 56h23M44 73h23\"/></g></svg>";
  Object.keys(supplemental).forEach(function(key) {
    cache[key] = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(supplemental[key]);
  });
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
      if (svg.closest(".management-hub-link-icon") && name === "clipboard-check") key = "document-art";
      if (svg.closest(".management-hub-link-icon") && name === "clipboard-list") key = "task-art";
      if (svg.closest(".management-hub-link-icon") && name === "inbox") key = "customers";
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