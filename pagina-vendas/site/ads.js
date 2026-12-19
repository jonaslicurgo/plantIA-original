/* PLANET-IA — página de vendas — medição de publicidade com consentimento.
   Desligada enquanto config.js não tiver adsPixel.enabled = true.
   Sem banner, caixa ou texto de consentimento: a escolha é feita só nas "Preferências de
   privacidade" do aplicativo (link no rodapé, aqui e lá) e fica num cookie comum à página e ao
   aplicativo (adsPixel.cookieDomain). Esta página só lê a escolha: o pixel é carregado apenas se
   o visitante aceitou; sem aceite, nada é carregado nem gravado.
   Eventos desta página: visita (page). Cadastro, início de checkout e compra são
   medidos no aplicativo, com a mesma escolha. */
(function () {
  "use strict";
  var cfg = (window.PLANET_CONFIG || {}).adsPixel || {};
  var texts = window.PLANET_ADS_I18N || {};
  var KEY = "planet_ads_consent", VERSION = "v1";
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

  if (!cfg.enabled || !/^[A-Z0-9]{20}$/.test(cfg.id || "")) return;

  function cookie(name) {
    var m = document.cookie.match(new RegExp("(?:^|; )" + name + "=([^;]*)"));
    return m ? decodeURIComponent(m[1]) : "";
  }
  /* Mesmo formato do aplicativo: "<1|0>.v1.AAAAMMDD". */
  function read() {
    var v = cookie(KEY).split(".");
    if (v[1] !== VERSION) return null;
    return v[0] === "1" ? true : (v[0] === "0" ? false : null);
  }
  function load() {
    if (loaded) return; loaded = true;
    !function (w, d, t) {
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

  /* Atribuição entre os domínios: no clique para o aplicativo, o identificador do clique no
     anúncio (ttclid) segue no endereço, lido da própria URL de chegada (nada é gravado no
     aparelho); o aplicativo só o guarda se o visitante marcar a caixa no cadastro. O
     identificador do navegador na plataforma (_ttp) só existe, e só segue, após o aceite. */
  var arrival = "";
  try { arrival = new URLSearchParams(location.search).get("ttclid") || ""; } catch (e) {}
  if (!/^[A-Za-z0-9._-]{8,512}$/.test(arrival)) arrival = "";
  function carryClick() {
    document.addEventListener("click", function (e) {
      var a = e.target.closest && e.target.closest("a[href]");
      if (!a) return;
      var u; try { u = new URL(a.href, location.href); } catch (err) { return; }
      if (u.origin !== location.origin && u.origin !== app) return;
      if (!/^\/(assinatura|conta\/)/.test(u.pathname)) return;
      if (arrival) u.searchParams.set("ttclid", arrival);
      var ttp = read() === true ? cookie("_ttp") : "";
      if (/^[A-Za-z0-9._-]{8,128}$/.test(ttp)) u.searchParams.set("ttp", ttp);
      a.href = u.href;
    }, true);
  }
  carryClick();

  var choice = read();
  if (choice === true) load();
  else if (choice === false && cookie("_ttp")) {
    /* Recusou depois de ter aceitado: apaga o identificador da plataforma também aqui. */
    var shared = (cfg.cookieDomain || "").replace(/^\./, "");
    document.cookie = "_ttp=; Max-Age=0; Path=/";
    document.cookie = "_ttp=; Max-Age=0; Path=/; Domain=" + location.hostname;
    if (shared) document.cookie = "_ttp=; Max-Age=0; Path=/; Domain=" + shared;
  }
}());
