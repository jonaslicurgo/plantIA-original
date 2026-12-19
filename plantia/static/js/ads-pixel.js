/* Medição de publicidade: só é carregado depois do consentimento (decidido no servidor).
   Visita (page), cadastro (CompleteRegistration) e início de checkout (InitiateCheckout).
   O mesmo event_id é usado pelo servidor, para que a plataforma descarte duplicatas. */
(function () {
  "use strict";
  var tag = document.currentScript;
  var id = tag && tag.getAttribute("data-pixel");
  if (!id) return;
  var events = [];
  try { events = JSON.parse(tag.getAttribute("data-events") || "[]"); } catch (e) { events = []; }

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

  events.forEach(function (ev) {
    if (ev && ev.name && ev.event_id) window.ttq.track(ev.name, {}, { event_id: ev.event_id });
  });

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
    window.ttq.track("InitiateCheckout", props, { event_id: eventId });
  }, true);
}());
