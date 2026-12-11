const billingLocale = document.documentElement.lang;
for (const node of document.querySelectorAll("[data-money][data-currency]")) {
    node.textContent = new Intl.NumberFormat(billingLocale, {
        style: "currency", currency: node.dataset.currency,
    }).format(Number(node.dataset.money));
}
for (const node of document.querySelectorAll("time.billing-date")) {
    node.textContent = new Intl.DateTimeFormat(billingLocale, {dateStyle: "medium"}).format(new Date(node.dateTime));
}
for (const node of document.querySelectorAll("[data-percent]")) {
    node.textContent = new Intl.NumberFormat(billingLocale, {
        style: "percent", maximumFractionDigits: 1,
    }).format(Number(node.dataset.percent));
}
// Pricing market: the server reads the browser's time zone from this cookie.
// When it was missing and the zone points to another market, reload once.
(() => {
    const auto = document.querySelector("[data-market-auto]");
    let zone = "";
    try { zone = Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch (_) { return; }
    if (!/^[A-Za-z_]+(\/[A-Za-z_+-]+){0,2}$/.test(zone)) return;
    const had = document.cookie.split("; ").some((item) => item === "planet_tz=" + zone);
    if (had) return;
    document.cookie = "planet_tz=" + zone + "; path=/; max-age=31536000; samesite=lax"
        + (location.protocol === "https:" ? "; secure" : "");
    const brazil = /^(America\/(Araguaina|Bahia|Belem|Boa_Vista|Campo_Grande|Cuiaba|Eirunepe|Fortaleza|Maceio|Manaus|Noronha|Porto_Velho|Recife|Rio_Branco|Santarem|Sao_Paulo)|Brazil\/(Acre|DeNoronha|East|West))$/.test(zone);
    if (auto && auto.dataset.marketAuto !== (brazil ? "BR" : "INTL")
            && document.cookie.includes("planet_tz=") && !sessionStorage.getItem("planet_market_reload")) {
        sessionStorage.setItem("planet_market_reload", "1");
        location.reload();
    }
})();
