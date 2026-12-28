/* Medição de publicidade: só é carregado depois do consentimento (decidido no servidor).
   Plataformas: TikTok (data-pixel) e Meta (data-meta), cada uma só se estiver ligada no servidor.
   Visita (page / PageView), planos (ViewContent, só Meta), cadastro (CompleteRegistration) e
   início de checkout (InitiateCheckout). O mesmo event_id é usado pelo servidor, para que a
   plataforma descarte duplicatas. A compra (Purchase) NUNCA é enviada daqui: só o servidor,
   depois da confirmação do pagamento. */
(function () {
  "use strict";
  var tag = document.currentScript;
  var id = tag && tag.getAttribute("data-pixel");
  var metaId = tag && tag.getAttribute("data-meta");
  if (!id && !metaId) return;
  if (metaId && !/^\d{15,16}$/.test(metaId)) metaId = "";
  if (!id && !metaId) return;
  var events = [];
  try { events = JSON.parse(tag.getAttribute("data-events") || "[]"); } catch (e) { events = []; }

  if (id) {
    /* Código-base oficial do pixel (fila local até o SDK carregar). */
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
      ttq.load(id);
      ttq.page();
    }(window, document, "ttq");
  }

  if (metaId) {
    /* Código-base oficial do Pixel da Meta, sem a tag noscript (ela dispararia PageView sem consentimento).
       autoConfig desligado: sem eventos automáticos de clique em botão nem leitura de microdados. */
    !function (f, b, e, v, n, t, s) {
      if (f.fbq) return; n = f.fbq = function () { n.callMethod ? n.callMethod.apply(n, arguments) : n.queue.push(arguments); };
      if (!f._fbq) f._fbq = n; n.push = n; n.loaded = !0; n.version = "2.0"; n.queue = [];
      t = b.createElement(e); t.async = !0; t.src = v; s = b.getElementsByTagName(e)[0]; s.parentNode.insertBefore(t, s);
    }(window, document, "script", "https://connect.facebook.net/en_US/fbevents.js");
    window.fbq("set", "autoConfig", false, metaId);
    window.fbq("init", metaId);
    window.fbq("track", "PageView");
  }

  function track(name, props, eventId) {
    if (id && window.ttq) window.ttq.track(name, props, { event_id: eventId });
    if (metaId && window.fbq) window.fbq("track", name, props, { eventID: eventId });
  }

  events.forEach(function (ev) {
    if (!ev || !ev.name || !ev.event_id) return;
    if (!ev.custom) track(ev.name, {}, ev.event_id);
    else if (metaId && window.fbq) window.fbq("trackCustom", ev.name, {}, { eventID: ev.event_id });
  });

  /* ViewContent (Meta): ao ver os planos, uma vez por visita. O valor só entra se a página mostra um
     único valor e moeda (nada é inventado). */
  if (metaId && location.pathname === "/assinatura") {
    var seen = false;
    try { seen = sessionStorage.getItem("planet_meta_vc") === "1"; sessionStorage.setItem("planet_meta_vc", "1"); } catch (e) {}
    if (!seen) {
      var props = { content_type: "product", content_ids: ["planos"], content_name: "Planos" };
      var forms = document.querySelectorAll("form[data-ads-value]"), pairs = {}, count = 0, one = null;
      for (var i = 0; i < forms.length; i++) {
        var v = parseFloat(forms[i].getAttribute("data-ads-value")), c = forms[i].getAttribute("data-ads-currency") || "";
        if (isNaN(v) || !/^[A-Za-z]{3}$/.test(c)) continue;
        var k = v + c; if (!pairs[k]) { pairs[k] = 1; count++; one = { value: v, currency: c.toUpperCase() }; }
      }
      if (count === 1) { props.value = one.value; props.currency = one.currency; }
      window.fbq("track", "ViewContent", props);
    }
  }

  function newId() {
    if (window.crypto && crypto.getRandomValues) {
      var b = new Uint8Array(12); crypto.getRandomValues(b);
      return "chk-" + Array.prototype.map.call(b, function (x) { return ("0" + x.toString(16)).slice(-2); }).join("");
    }
    return "chk-" + Date.now().toString(16) + Math.random().toString(16).slice(2, 10);
  }

  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (!form || !form.getAttribute) return;
    var action = form.getAttribute("action") || "";
    if (action !== "/assinatura/checkout" && action !== "/assinatura/pix") return;
    var eventId = newId();
    var secure = location.protocol === "https:" ? "; Secure" : "";
    document.cookie = "planet_ads_checkout=" + eventId + "; Max-Age=900; Path=/; SameSite=Lax" + secure;
    var value = parseFloat(form.getAttribute("data-ads-value"));
    var props = { content_type: "product" };
    if (!isNaN(value)) { props.value = value; props.currency = form.getAttribute("data-ads-currency") || undefined; }
    track("InitiateCheckout", props, eventId);
  }, true);
}());
