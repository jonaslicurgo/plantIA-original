/* PLANET-IA — página de vendas — medição de publicidade com consentimento.
   Desligada enquanto config.js não tiver adsPixel.enabled = true.
   Sem banner, caixa ou texto de consentimento: a escolha é feita só nas "Preferências de
   privacidade" do aplicativo (link no rodapé, aqui e lá) e fica num cookie comum à página e ao
   aplicativo (adsPixel.cookieDomain). Esta página só lê a escolha: o pixel é carregado apenas se
   o visitante aceitou; sem aceite, nada é carregado nem gravado.
   Plataformas: TikTok (adsPixel.id/enabled) e Meta (adsPixel.meta.id/enabled), cada uma desligada por
   padrão e com a MESMA escolha. Eventos desta página: visita (page / PageView) e, na Meta,
   ViewContent quando a seção de planos entra na tela (uma vez por visita). Cadastro, início de
   checkout e compra são medidos no aplicativo, com a mesma escolha. Sem a tag noscript do código-base: ela
   dispararia a visita sem consentimento. */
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
       dependem do mercado escolhido e não são inventados aqui). */
    var plans = document.getElementById("planos");
    var seen = false;
    try { seen = sessionStorage.getItem("planet_meta_vc") === "1"; } catch (e) {}
    if (plans && !seen && "IntersectionObserver" in window) {
      var watcher = new IntersectionObserver(function (items) {
        if (!items.some(function (i) { return i.isIntersecting; })) return;
        watcher.disconnect();
        try { sessionStorage.setItem("planet_meta_vc", "1"); } catch (e) {}
        window.fbq("track", "ViewContent", { content_type: "product", content_ids: ["planos"], content_name: "Planos" });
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
      if (!/^\/(assinatura|conta\/)/.test(u.pathname)) return;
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

  var choice = read();
  if (choice === true) load();
  else if (choice === false) {
    /* Recusou depois de ter aceitado: apaga os identificadores das plataformas também aqui. */
    var shared = (cfg.cookieDomain || "").replace(/^\./, "");
    ["_ttp", "_fbp", "_fbc"].forEach(function (name) {
      if (!cookie(name)) return;
      document.cookie = name + "=; Max-Age=0; Path=/";
      document.cookie = name + "=; Max-Age=0; Path=/; Domain=" + location.hostname;
      if (shared) document.cookie = name + "=; Max-Age=0; Path=/; Domain=" + shared;
    });
  }
}());
