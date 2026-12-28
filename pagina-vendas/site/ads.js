/* PLANET-IA — página de vendas — medição de publicidade com consentimento.
   Desligada enquanto config.js não tiver adsPixel.enabled = true (ou adsPixel.meta.enabled = true).
   Aviso na primeira visita (faixa no rodapé, "Recusar" e "Aceitar" com o mesmo destaque), que não
   bloqueia o conteúdo. A escolha fica num cookie comum à página e ao aplicativo
   (adsPixel.cookieDomain), por 180 dias, e pode ser mudada nas "Preferências de privacidade" do
   aplicativo (link no rodapé, aqui e lá). O pixel só é carregado depois do aceite; sem resposta ou
   com recusa, nada é carregado nem enviado às plataformas, e recusar apaga os identificadores delas.
   Plataformas: TikTok (adsPixel.id/enabled) e Meta (adsPixel.meta.id/enabled), cada uma desligada por
   padrão e com a MESMA escolha. Eventos desta página: visita (page / PageView) e, na Meta,
   ViewContent (seção de planos ou, na versão curta, botão principal; uma vez por visita). Cadastro,
   início de checkout e compra são medidos no aplicativo, com a mesma escolha. Sem a tag noscript do
   código-base: ela dispararia a visita sem consentimento. */
(function () {
  "use strict";
  var cfg = (window.PLANET_CONFIG || {}).adsPixel || {};
  var texts = window.PLANET_ADS_I18N || {};
  var KEY = "planet_ads_consent", VERSION = "v2";
  var root = document.documentElement, loaded = false;
  var app = (window.PLANET_CONFIG || {}).appUrl || "";

  /* Rodapé: "Preferências de privacidade" fica sempre visível e abre a página do aplicativo
     (medição interna e publicidade). Os detalhes estão na Política de Privacidade. */
  function tr(k) {
    var l = texts[root.lang] || texts["pt-BR"] || {};
    return l[k] || (texts["pt-BR"] || {})[k] || "";
  }
  var link = document.getElementById("foot-ads");
  if (link && app) {
    link.href = (location.origin === app ? "" : app) + "/preferencias-privacidade";
    if (location.origin !== app) { link.target = "_blank"; link.rel = "noopener"; }
    link.hidden = false;
    var relabel = function () { link.textContent = tr("link"); };
    new MutationObserver(relabel).observe(root, { attributes: true, attributeFilter: ["lang"] });
    relabel();
  }

  var meta = cfg.meta || {};
  var ttOn = !!cfg.enabled && /^[A-Z0-9]{20}$/.test(cfg.id || "");
  var fbOn = !!meta.enabled && /^\d{15,16}$/.test(meta.id || "");
  if (!ttOn && !fbOn) return;

  function cookie(name) {
    var m = document.cookie.match(new RegExp("(?:^|; )" + name + "=([^;]*)"));
    return m ? decodeURIComponent(m[1]) : "";
  }
  /* Mesmo formato do aplicativo: "<1|0>.v2.AAAAMMDD" (escolhas v1 valem como "não escolhido"). */
  function read() {
    var v = cookie(KEY).split(".");
    if (v[1] !== VERSION) return null;
    return v[0] === "1" ? true : (v[0] === "0" ? false : null);
  }
  function load() {
    if (loaded) return; loaded = true;
    if (fbOn) loadMeta();
    if (ttOn) !function (w, d, t) {
      w.TiktokAnalyticsObject = t; var ttq = w[t] = w[t] || [];
      ttq.methods = ["page", "track", "identify", "instances", "debug", "on", "off", "once", "ready", "alias", "group", "enableCookie", "disableCookie", "holdConsent", "revokeConsent", "grantConsent"];
      ttq.setAndDefer = function (o, m) { o[m] = function () { o.push([m].concat(Array.prototype.slice.call(arguments, 0))); }; };
      for (var i = 0; i < ttq.methods.length; i++) ttq.setAndDefer(ttq, ttq.methods[i]);
      ttq.instance = function (n) { var o = ttq._i[n] || []; for (var k = 0; k < ttq.methods.length; k++) ttq.setAndDefer(o, ttq.methods[k]); return o; };
      ttq.load = function (e, n) {
        var r = "https://analytics.tiktok.com/i18n/pixel/events.js";
        ttq._i = ttq._i || {}; ttq._i[e] = []; ttq._i[e]._u = r; ttq._t = ttq._t || {}; ttq._t[e] = +new Date();
        ttq._o = ttq._o || {}; ttq._o[e] = n || {};
        var s = d.createElement("script"); s.type = "text/javascript"; s.async = true; s.src = r + "?sdkid=" + e + "&lib=" + t;
        var f = d.getElementsByTagName("script")[0]; f.parentNode.insertBefore(s, f);
      };
      ttq.load(cfg.id);
      ttq.page();
    }(window, document, "ttq");
  }

  function loadMeta() {
    /* Código-base oficial do Pixel da Meta, sem a tag noscript e com eventos automáticos desligados. */
    !function (f, b, e, v, n, t, s) {
      if (f.fbq) return; n = f.fbq = function () { n.callMethod ? n.callMethod.apply(n, arguments) : n.queue.push(arguments); };
      if (!f._fbq) f._fbq = n; n.push = n; n.loaded = !0; n.version = "2.0"; n.queue = [];
      t = b.createElement(e); t.async = !0; t.src = v; s = b.getElementsByTagName(e)[0]; s.parentNode.insertBefore(t, s);
    }(window, document, "script", "https://connect.facebook.net/en_US/fbevents.js");
    window.fbq("set", "autoConfig", false, meta.id);
    window.fbq("init", meta.id);
    window.fbq("track", "PageView");
    /* ViewContent: a seção de planos entrou na tela, uma vez por visita. Sem valor (os preços
       dependem do mercado escolhido e não são inventados aqui). Na versão curta (/comece/), o
       alvo é o elemento com data-view-content: o botão principal. */
    var short = document.querySelector("[data-view-content]");
    var plans = short || document.getElementById("planos");
    var view = short ? short.getAttribute("data-view-content") : "planos";
    var viewName = short ? "Comece" : "Planos";
    var seen = false;
    try { seen = sessionStorage.getItem("planet_meta_vc") === "1"; } catch (e) {}
    if (plans && !seen && "IntersectionObserver" in window) {
      var watcher = new IntersectionObserver(function (items) {
        if (!items.some(function (i) { return i.isIntersecting; })) return;
        watcher.disconnect();
        try { sessionStorage.setItem("planet_meta_vc", "1"); } catch (e) {}
        window.fbq("track", "ViewContent", { content_type: "product", content_ids: [view], content_name: viewName });
      }, { threshold: 0.25 });
      watcher.observe(plans);
    }
  }

  /* Atribuição entre os domínios: no clique para o aplicativo, o identificador do clique no
     anúncio (ttclid) segue no endereço, lido da própria URL de chegada (nada é gravado no
     aparelho); o aplicativo só o guarda se o visitante marcar a caixa no cadastro. O
     identificador do navegador na plataforma (_ttp) só existe, e só segue, após o aceite. */
  var arrival = "";
  try { arrival = new URLSearchParams(location.search).get("ttclid") || ""; } catch (e) {}
  if (!/^[A-Za-z0-9._-]{8,512}$/.test(arrival)) arrival = "";
  /* Meta: fbclid do anúncio (também só lido da URL de chegada). */
  var arrivalFb = "";
  try { arrivalFb = new URLSearchParams(location.search).get("fbclid") || ""; } catch (e) {}
  if (!/^[A-Za-z0-9_-]{8,512}$/.test(arrivalFb)) arrivalFb = "";
  function carryClick() {
    document.addEventListener("click", function (e) {
      var a = e.target.closest && e.target.closest("a[href]");
      if (!a) return;
      var u; try { u = new URL(a.href, location.href); } catch (err) { return; }
      if (u.origin !== location.origin && u.origin !== app) return;
      if (!/^\/(assinatura|conta\/|experimentar)/.test(u.pathname)) return;
      if (ttOn && arrival) u.searchParams.set("ttclid", arrival);
      var ttp = ttOn && read() === true ? cookie("_ttp") : "";
      if (/^[A-Za-z0-9._-]{8,128}$/.test(ttp)) u.searchParams.set("ttp", ttp);
      if (fbOn && arrivalFb) u.searchParams.set("fbclid", arrivalFb);
      var fbp = fbOn && read() === true ? cookie("_fbp") : "";
      if (/^fb\.\d\.\d{10,13}\.\d{4,20}$/.test(fbp)) u.searchParams.set("fbp", fbp);
      a.href = u.href;
    }, true);
  }
  carryClick();

  /* Recusa: apaga os identificadores das plataformas, também no domínio compartilhado. */
  function forget() {
    var shared = (cfg.cookieDomain || "").replace(/^\./, "");
    ["_ttp", "_fbp", "_fbc"].forEach(function (name) {
      if (!cookie(name)) return;
      document.cookie = name + "=; Max-Age=0; Path=/";
      document.cookie = name + "=; Max-Age=0; Path=/; Domain=" + location.hostname;
      if (shared) document.cookie = name + "=; Max-Age=0; Path=/; Domain=" + shared;
    });
  }

  /* Grava a escolha no formato do aplicativo. O domínio comum só é usado quando a página está nele. */
  function save(accepted) {
    var d = new Date(), two = function (n) { return (n < 10 ? "0" : "") + n; };
    var value = (accepted ? "1" : "0") + "." + VERSION + "." + d.getFullYear() + two(d.getMonth() + 1) + two(d.getDate());
    var shared = (cfg.cookieDomain || "").replace(/^\./, ""), host = location.hostname;
    var inside = !!shared && (host === shared || host.slice(-shared.length - 1) === "." + shared);
    if (inside) document.cookie = KEY + "=; Max-Age=0; Path=/; Secure; SameSite=Lax"; /* cópia antiga só deste endereço */
    document.cookie = KEY + "=" + value + "; Max-Age=" + 180 * 86400 + "; Path=/; SameSite=Lax; Secure" +
      (inside ? "; Domain=" + shared : "");
  }

  /* Faixa do aviso: fixa no rodapé, sem camada sobre a página. O espaço dela é reservado no fim do
     documento para nada ficar inacessível. */
  function ask() {
    var css = document.createElement("style");
    css.textContent = "#ads-notice{position:fixed;left:0;right:0;bottom:0;z-index:25;background:#0A1F18;border-top:1px solid rgba(156,255,210,.26);color:#ECF5EF;padding:10px 16px calc(10px + env(safe-area-inset-bottom,0px));font-size:.84rem;line-height:1.4}" +
      "#ads-notice .in{max-width:1040px;margin:0 auto;display:flex;flex-wrap:wrap;align-items:center;justify-content:center;gap:8px 20px}" +
      "#ads-notice p{margin:0;flex:1 1 300px;max-width:none;color:#ECF5EF}" +
      "#ads-notice a{color:#9CFFD2;text-decoration:underline;display:inline-block}" +
      "#ads-notice .bt{display:grid;grid-template-columns:1fr 1fr;gap:10px;flex:0 1 340px;min-width:min(100%,260px)}" +
      "#ads-notice button{min-height:44px;margin:0;padding:6px 12px;border-radius:999px;border:1px solid #ECF5EF;background:#ECF5EF;color:#02130B;font:600 .92rem/1.2 inherit;font-family:inherit;cursor:pointer}" +
      "#ads-notice button:focus-visible{outline:2px solid #9CFFD2;outline-offset:3px}" +
      "@media (max-height:500px){#ads-notice{padding:6px 12px;font-size:.76rem;line-height:1.3}#ads-notice .in{gap:6px 14px}#ads-notice p{flex:1 1 220px}#ads-notice .bt{flex:0 1 240px;min-width:220px}}" +
      /* Telas baixas, só enquanto o aviso está aberto: a abertura da página completa fica mais
         compacta para o botão principal não ficar atrás da faixa. */
      "@media (max-height:620px){html.ads-open .hero{align-items:start;padding-top:80px}html.ads-open .hero .wrap{align-items:start}" +
      "html.ads-open .hero h1{font-size:clamp(1.5rem,6vh,2.2rem);line-height:1.1;max-width:18ch}html.ads-open .hero .slogan{margin-top:8px;font-size:.95rem;line-height:1.3;max-width:44ch}" +
      "html.ads-open .hero .hero-ctas{margin-top:12px}}" +
      "@media (max-height:620px) and (max-width:680px){html.ads-open main .hero{padding-top:108px}}" +
      "@media (max-height:400px){html.ads-open .hero .wrap>div:first-child{display:flex;flex-direction:column;align-items:flex-start}html.ads-open .hero .slogan{order:1}}";
    var box = document.createElement("div");
    box.id = "ads-notice";
    box.setAttribute("role", "region");
    box.innerHTML = '<div class="in"><p><span></span> <a target="_blank" rel="noopener"></a></p><div class="bt"><button type="button" data-choice="0"></button><button type="button" data-choice="1"></button></div></div>';
    var buttons = box.querySelectorAll("button"), privacy = box.querySelector("a");
    function label() {
      box.setAttribute("aria-label", tr("label"));
      box.querySelector("span").textContent = tr("text");
      privacy.textContent = tr("policy");
      privacy.href = (location.origin === app ? "" : app) + "/privacidade?lang=" + encodeURIComponent(root.lang || "pt-BR");
      buttons[0].textContent = tr("reject");
      buttons[1].textContent = tr("accept");
      reserve();
    }
    function reserve() { if (box.isConnected) document.body.style.paddingBottom = box.offsetHeight + "px"; }
    document.head.appendChild(css);
    var skip = document.querySelector("body > a.skip");
    document.body.insertBefore(box, skip ? skip.nextSibling : document.body.firstChild);
    var watcher = new MutationObserver(label);
    watcher.observe(root, { attributes: true, attributeFilter: ["lang"] });
    window.addEventListener("resize", reserve);
    root.classList.add("ads-open");
    label();
    box.addEventListener("click", function (e) {
      var b = e.target.closest("button");
      if (!b) return;
      var accepted = b.getAttribute("data-choice") === "1";
      save(accepted);
      watcher.disconnect();
      window.removeEventListener("resize", reserve);
      box.remove();
      root.classList.remove("ads-open");
      document.body.style.paddingBottom = "";
      if (accepted) load(); else forget();
    });
  }

  var choice = read();
  if (choice === true) load();
  else if (choice === false) forget(); /* recusou (aqui ou no aplicativo) */
  else ask();
}());
