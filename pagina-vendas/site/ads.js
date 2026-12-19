/* PLANET-IA — página de vendas — medição de publicidade com consentimento.
   Desligada enquanto config.js não tiver adsPixel.enabled = true.
   Nada é carregado antes do "Aceitar". A escolha fica neste aparelho por 180 dias, num
   cookie comum à página e ao aplicativo (adsPixel.cookieDomain): o visitante escolhe uma
   vez só e pode mudar em "Preferências de publicidade", no rodapé (aqui ou no aplicativo).
   Eventos desta página: visita (page). Cadastro, início de checkout e compra são
   medidos no aplicativo, com a mesma escolha. */
(function () {
  "use strict";
  var cfg = (window.PLANET_CONFIG || {}).adsPixel || {};
  var texts = window.PLANET_ADS_I18N || {};
  if (!cfg.enabled || !/^[A-Z0-9]{20}$/.test(cfg.id || "")) return;
  var KEY = "planet_ads_consent", VERSION = "v1", AGE = 180 * 86400;
  var host = location.hostname, shared = (cfg.cookieDomain || "").replace(/^\./, "");
  var domain = shared && (host === shared || host.slice(-shared.length - 1) === "." + shared) ? "; Domain=" + shared : "";
  var secure = location.protocol === "https:" ? "; Secure" : "";
  var root = document.documentElement, bar = null, loaded = false;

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
  function save(choice) {
    var d = new Date(), stamp = d.getFullYear() + ("0" + (d.getMonth() + 1)).slice(-2) + ("0" + d.getDate()).slice(-2);
    document.cookie = KEY + "=" + (choice ? "1" : "0") + "." + VERSION + "." + stamp + "; Max-Age=" + AGE + "; Path=/; SameSite=Lax" + domain + secure;
  }
  function tr(k) {
    var l = texts[root.lang] || texts["pt-BR"] || {};
    return l[k] || (texts["pt-BR"] || {})[k] || "";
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
    carryClick();
  }

  /* Atribuição entre os domínios: no clique para o aplicativo seguem o identificador do clique
     no anúncio (ttclid, da URL de chegada) e o identificador do navegador na plataforma (_ttp).
     Só depois do aceite. As UTMs já são repassadas pela página. */
  var arrival = "";
  try { arrival = new URLSearchParams(location.search).get("ttclid") || ""; } catch (e) {}
  if (/^[A-Za-z0-9._-]{8,512}$/.test(arrival)) { try { sessionStorage.setItem("planet-ttclid", arrival); } catch (e) {} }
  function carryClick() {
    document.addEventListener("click", function (e) {
      var a = e.target.closest && e.target.closest("a[href]");
      if (!a || read() !== true) return;
      var u; try { u = new URL(a.href, location.href); } catch (err) { return; }
      var app = (window.PLANET_CONFIG || {}).appUrl || "";
      if (u.origin !== location.origin && u.origin !== app) return;
      if (!/^\/(assinatura|conta\/)/.test(u.pathname)) return;
      var click = ""; try { click = sessionStorage.getItem("planet-ttclid") || ""; } catch (err) {}
      var ttp = cookie("_ttp");
      if (/^[A-Za-z0-9._-]{8,512}$/.test(click)) u.searchParams.set("ttclid", click);
      if (/^[A-Za-z0-9._-]{8,128}$/.test(ttp)) u.searchParams.set("ttp", ttp);
      a.href = u.href;
    }, true);
  }

  function style() {
    if (document.getElementById("ads-style")) return;
    var s = document.createElement("style"); s.id = "ads-style";
    s.textContent =
      ".ads-bar{position:fixed;inset-inline:12px;bottom:12px;z-index:60;max-width:880px;margin-inline:auto;display:flex;flex-wrap:wrap;gap:12px 18px;align-items:center;" +
      "padding:16px 18px;border:1px solid var(--line-2);border-radius:18px;background:rgba(6,19,16,.96);color:var(--ink);box-shadow:0 20px 60px -20px #000;font-size:.92rem;line-height:1.5}" +
      ".ads-bar p{margin:0;flex:1 1 320px;color:var(--muted)}.ads-bar strong{display:block;color:var(--ink);margin-bottom:2px}" +
      ".ads-bar a{color:var(--mint)}.ads-bar .ads-act{display:flex;flex-wrap:wrap;gap:10px;flex:0 1 auto}" +
      ".ads-bar .btn{--h:44px;padding:0 20px;font-size:.95rem;flex:1 1 auto}" +
      "@media (max-width:480px){.ads-bar{inset-inline:8px;bottom:8px;padding:14px}.ads-bar .ads-act{width:100%}}";
    document.head.appendChild(s);
  }

  function render() {
    if (!bar) return;
    bar.setAttribute("aria-label", tr("title"));
    bar.querySelector("strong").textContent = tr("title");
    bar.querySelector(".ads-txt").textContent = tr("notice") + " ";
    var priv = bar.querySelector(".ads-priv"), foot = document.querySelector('[data-i18n="foot.privacy"]');
    priv.textContent = foot ? foot.textContent : "";
    bar.querySelector('[data-c="reject"]').textContent = tr("reject");
    bar.querySelector('[data-c="accept"]').textContent = tr("accept");
  }

  function open() {
    style();
    if (!bar) {
      bar = document.createElement("section");
      bar.className = "ads-bar"; bar.setAttribute("role", "region");
      bar.innerHTML = '<p><strong></strong><span class="ads-txt"></span><a class="ads-priv"></a></p>' +
        '<div class="ads-act"><button type="button" class="btn btn-glass" data-c="reject"></button>' +
        '<button type="button" class="btn btn-glass" data-c="accept"></button></div>';
      bar.addEventListener("click", function (e) {
        var c = e.target.closest && e.target.closest("[data-c]"); if (!c) return;
        var yes = c.getAttribute("data-c") === "accept";
        save(yes); close();
        if (!yes) { document.cookie = "_ttp=; Max-Age=0; Path=/"; document.cookie = "_ttp=; Max-Age=0; Path=/" + domain;
          try { sessionStorage.removeItem("planet-ttclid"); } catch (err) {} }
        if (yes) load(); else if (loaded) location.reload(); /* recusar depois de aceitar: recarrega sem o pixel */
      });
      /* A política fica no aplicativo (o domínio da página não tem /privacidade). */
      var app = (window.PLANET_CONFIG || {}).appUrl || "";
      var priv = bar.querySelector(".ads-priv");
      priv.href = (location.origin === app ? "" : app) + "/privacidade";
      if (location.origin !== app) { priv.target = "_blank"; priv.rel = "noopener"; }
      document.body.appendChild(bar);
    }
    render(); bar.hidden = false;
  }
  function close() { if (bar) bar.hidden = true; }

  var link = document.getElementById("foot-ads");
  if (link) {
    link.hidden = false;
    link.addEventListener("click", function (e) { e.preventDefault(); open(); });
  }
  function relabel() { if (link) link.textContent = tr("link"); render(); }
  new MutationObserver(relabel).observe(root, { attributes: true, attributeFilter: ["lang"] });
  relabel();

  var choice = read();
  if (choice === true) load(); else if (choice === null) open();
}());
