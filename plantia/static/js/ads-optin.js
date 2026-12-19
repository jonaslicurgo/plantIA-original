/* Cadastro: a caixa facultativa de medição de anúncios também vale para "Continuar com o Google".
   Desmarcada (padrão), o link segue sem alteração e nada é medido. */
(function () {
  "use strict";
  var box = document.querySelector("[data-ads-optin]");
  var google = document.querySelector("[data-ads-google]");
  if (!box || !google) return;
  var base = google.getAttribute("href"), ids = {};
  try { ids = JSON.parse(google.getAttribute("data-ads-google") || "{}"); } catch (e) {}
  function sync() {
    var u = new URL(base, location.href);
    if (box.checked) {
      u.searchParams.set("publicidade", "1");
      Object.keys(ids).forEach(function (k) { if (k === "ttclid" || k === "ttp") u.searchParams.set(k, ids[k]); });
    }
    google.setAttribute("href", u.origin === location.origin ? u.pathname + u.search : u.href);
  }
  box.addEventListener("change", sync);
  sync();
}());
