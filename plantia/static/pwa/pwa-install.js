/*
 * pwa-install.js: install a PWA with as few steps as each platform allows.
 * Reusable: no framework, no build step, no app names; all text comes from the page.
 *
 * Page hooks (all optional):
 *   [data-pwa-install]        button or link (keep href="/install-help" for no-JS). Hidden only inside the
 *                             installed app; in the browser it always stays and opens the native prompt or,
 *                             when there is none, the illustrated guide (a past install cannot be confirmed:
 *                             the app may have been removed). A <button> without href also opens the desktop guide.
 *                             data-pwa-label-open: text put in its [data-pwa-label] child when the browser
 *                             confirms the app is already installed (getInstalledRelatedApps); a tap then shows
 *                             the "open-desktop" or "open-phone" guide (a site cannot launch its app by itself).
 *   #pwa-install-dialog       <dialog> holding one [data-pwa-guide="<key>"] section per guide.
 *   [data-pwa-guide="<key>"]  instructions; keys: android-chrome, android-samsung, android-firefox,
 *                             android-other, ios-safari, ios-safari-26, ios-browser, ios-open-safari,
 *                             inapp-android, inapp-ios, desktop-chromium, desktop-safari, desktop.
 *   [data-pwa-invite]         dismissible invitation, shown on phones only, with [data-pwa-dismiss] inside.
 *   [data-pwa-installed]      shown only when the app is already installed.
 *   [data-pwa-browser-only]   hidden when the app runs installed.
 *   [data-pwa-copy-link]      copies data-url (or this page) and shows its data-copied text.
 *   [data-pwa-open-browser]   on Android in-app browsers, becomes an intent:// link to a real browser.
 *   [data-pwa-app-name]       filled with the detected in-app browser name (Instagram, Facebook...).
 *   [data-pwa-help-page]      on a help page: opens the detected guide and marks it with .pwa-current.
 *   [data-pwa-inline]         shows only the visitor's guide (or "native" when the browser's own prompt
 *                             is ready); hidden in the installed app. For a sales or landing page.
 *   [data-pwa-installed-now]  shown when the browser reports the install (Chromium "appinstalled").
 *   [data-pwa-welcome]        shown once, on the first launch of the installed app (the only install
 *                             signal iOS gives). Both hide again after a few seconds.
 *
 * Platform rules respected: the native prompt only opens from a user tap on the browser's own
 * beforeinstallprompt event; iOS has no install API, so it gets illustrated Share-menu steps.
 */
(function (root) {
    "use strict";

    // Order matters: the first match names the app ("MicroMessenger" is WeChat, not Messenger).
    var IN_APP = [
        ["WeChat", /MicroMessenger/i], ["Messenger", /MessengerForiOS|FB_IAB\/MESSENGER|\bMessenger\b|Orca-Android/],
        ["Instagram", /Instagram/i], ["Threads", /\bBarcelona\b/], ["Facebook", /FBAN|FBAV|FB_IAB|FB4A|FBIOS/],
        ["TikTok", /musical_ly|TikTok|BytedanceWebview|Bytedance|trill_/i], ["WhatsApp", /WhatsApp/i],
        ["Snapchat", /Snapchat/i], ["LinkedIn", /LinkedInApp/i], ["Pinterest", /Pinterest/i], ["X", /Twitter for iPhone|TwitterAndroid/],
        ["KakaoTalk", /KAKAOTALK/i], ["NAVER", /NAVER\(inapp/i], ["Line", /\bLine\//], ["Telegram", /Telegram/i],
        ["webview", /\bGSA\//],  // search app's own viewer: no install menu; its name is not shown
    ];

    function version(match) {
        return match ? parseFloat(match[1] + "." + (match[2] || "0")) : 0;
    }

    // Pure: everything comes from the arguments, so it can be tested outside a browser.
    function detect(env) {
        var ua = env.userAgent || "";
        var ipadDesktop = env.platform === "MacIntel" && env.maxTouchPoints > 1;
        var ios = /iPhone|iPad|iPod/.test(ua) || ipadDesktop;
        var android = !ios && /Android/i.test(ua);
        var result = {os: ios ? "ios" : android ? "android" : "desktop", osVersion: 0, browser: "other",
                      inApp: null, standalone: !!env.standalone, guide: null};

        for (var i = 0; i < IN_APP.length; i++) {
            if (IN_APP[i][1].test(ua)) { result.inApp = IN_APP[i][0]; break; }
        }
        if (!result.inApp && android && /; wv\)/.test(ua)) result.inApp = "webview";
        // Every iOS browser (Safari, Chrome, Firefox, Edge...) carries "Safari/"; an app's own viewer does not.
        if (!result.inApp && ios && !result.standalone && !/Safari\//.test(ua)) result.inApp = "webview";

        if (/SamsungBrowser/.test(ua)) result.browser = "samsung";
        else if (/EdgA|EdgiOS|Edg\//.test(ua)) result.browser = "edge";
        else if (/OPR\/|OPiOS|OPT\//.test(ua)) result.browser = "opera";
        else if (/Firefox|FxiOS/.test(ua)) result.browser = "firefox";
        else if (/CriOS|Chrome\//.test(ua)) result.browser = "chrome";
        else if (/Safari\//.test(ua) && /Version\//.test(ua)) result.browser = "safari";

        if (ios) {
            // Since iOS 26 Safari freezes "OS 18_6" in the user agent and reports the real one in Version/.
            var os = version(ua.match(/OS (\d+)_(\d+)/));
            var safari = result.browser === "safari" ? version(ua.match(/Version\/(\d+)\.?(\d+)?/)) : 0;
            result.osVersion = Math.max(os, safari);
        } else if (android) {
            result.osVersion = version(ua.match(/Android (\d+)\.?(\d+)?/));
        } else if (result.browser === "safari") {
            result.osVersion = version(ua.match(/Version\/(\d+)\.?(\d+)?/));
        }

        if (result.standalone) result.guide = "installed";
        else if (result.inApp) result.guide = ios ? "inapp-ios" : android ? "inapp-android" : "desktop";
        else if (ios) {
            if (result.browser === "safari") result.guide = result.osVersion >= 26 ? "ios-safari-26" : "ios-safari";
            // Other iOS browsers can add to the Home Screen since iOS 16.4.
            else result.guide = result.osVersion >= 16.4 ? "ios-browser" : "ios-open-safari";
        } else if (android) {
            result.guide = {chrome: "android-chrome", samsung: "android-samsung", firefox: "android-firefox"}[result.browser] || "android-other";
        } else if (result.browser === "chrome" || result.browser === "edge") result.guide = "desktop-chromium";
        // Safari 17 (macOS Sonoma) adds web apps to the Dock.
        else if (result.browser === "safari" && result.osVersion >= 17) result.guide = "desktop-safari";
        else result.guide = "desktop";  // this computer's browser cannot install: send people to the phone
        return result;
    }

    // Dismissing waits 14 days, then 28; after the third time the invitation is not shown again.
    function inviteAllowed(state, now) {
        if (!state) return true;
        if (state.count >= 3) return false;
        return now >= (state.until || 0);
    }

    function dismissed(state, now) {
        var count = ((state && state.count) || 0) + 1;
        return {count: count, until: now + count * 14 * 86400000};
    }

    var api = {detect: detect, inviteAllowed: inviteAllowed, dismissed: dismissed};
    if (typeof module === "object" && module.exports) module.exports = api;
    if (typeof document === "undefined") return;
    root.PWAInstall = api;

    var KEY = "pwa-install";
    var deferredPrompt = null;
    var appInstalled = false;  // only when the browser itself confirms it

    function storage(name, value) {
        try {
            if (value === undefined) return JSON.parse(localStorage.getItem(KEY + ":" + name) || "null");
            localStorage.setItem(KEY + ":" + name, JSON.stringify(value));
        } catch (error) { return null; }
    }

    function standalone() {
        return ["standalone", "fullscreen", "minimal-ui", "window-controls-overlay"].some(function (mode) {
            return root.matchMedia && root.matchMedia("(display-mode: " + mode + ")").matches;
        }) || root.navigator.standalone === true;
        // Not document.referrer "android-app://": Android sets it for any link opened from another app
        // (WhatsApp, Gmail, Messages), so it does not mean the app is installed.
    }

    function current() {
        return detect({userAgent: navigator.userAgent, platform: navigator.platform,
                       maxTouchPoints: navigator.maxTouchPoints || 0, standalone: standalone()});
    }

    function all(selector) { return Array.prototype.slice.call(document.querySelectorAll(selector)); }

    function render() {
        var info = current();
        var installed = info.standalone || !!storage("installed");
        document.documentElement.setAttribute("data-pwa-os", info.os);
        var computer = info.os === "desktop";
        all("[data-pwa-install]").forEach(function (el) {
            // On a computer the button is offered only where the browser can install (or has its own prompt).
            el.hidden = info.standalone || (computer && info.guide === "desktop" && !deferredPrompt && !appInstalled &&
                !el.closest("[data-pwa-help-page]"));
            var label = el.querySelector("[data-pwa-label]");
            if (label) {
                if (!label.hasAttribute("data-pwa-label-install")) label.setAttribute("data-pwa-label-install", label.textContent);
                var open = appInstalled && !deferredPrompt && el.getAttribute("data-pwa-label-open");
                label.textContent = open || label.getAttribute("data-pwa-label-install");
            }
        });
        all("[data-pwa-browser-only]").forEach(function (el) { el.hidden = info.standalone; });
        all("[data-pwa-installed]").forEach(function (el) { el.hidden = !info.standalone; });
        all("[data-pwa-app-name]").forEach(function (el) {
            if (info.inApp && info.inApp !== "webview") el.textContent = info.inApp;
        });
        all("[data-pwa-open-browser]").forEach(function (el) {
            // Android hands an intent:// link to the system, which opens it in a real browser.
            var target = el.getAttribute("data-url") || location.href;
            var url = new URL(target, location.href);
            el.hidden = info.os !== "android";
            el.href = "intent://" + url.host + url.pathname + url.search + "#Intent;scheme=https;action=android.intent.action.VIEW;S.browser_fallback_url=" +
                encodeURIComponent(url.href) + ";end";
        });
        var invite = document.querySelector("[data-pwa-invite]");
        if (invite) {
            invite.hidden = installed || info.os === "desktop" || !inviteAllowed(storage("dismissed"), Date.now());
        }
        var shown = deferredPrompt ? "native" : info.guide;
        all("[data-pwa-inline]").forEach(function (box) {
            box.hidden = info.standalone;
            Array.prototype.forEach.call(box.querySelectorAll("[data-pwa-guide]"), function (el) {
                el.hidden = el.getAttribute("data-pwa-guide") !== shown;
            });
        });
        if (info.standalone && !storage("welcomed")) {
            storage("welcomed", Date.now());
            announce("[data-pwa-welcome]");
        }
        var help = document.querySelector("[data-pwa-help-page]");
        if (help && info.guide !== "installed") {
            var section = help.querySelector('[data-pwa-guide="' + info.guide + '"]');
            if (section) {
                section.classList.add("pwa-current");
                if (section.tagName === "DETAILS") section.open = true;
                var parent = section.closest("details");
                if (parent) parent.open = true;
            }
        }
        return info;
    }

    function announce(selector) {
        all(selector).forEach(function (el) {
            el.hidden = false;
            setTimeout(function () { el.hidden = true; }, 12000);
        });
    }

    function openDialog(guide) {
        var dialog = document.getElementById("pwa-install-dialog");
        if (!dialog) return false;
        var found = false;
        all("#pwa-install-dialog [data-pwa-guide]").forEach(function (el) {
            el.hidden = el.getAttribute("data-pwa-guide") !== guide;
            found = found || !el.hidden;
        });
        if (!found) return false;
        root.__pwaLastFocus = document.activeElement;
        if (typeof dialog.showModal === "function") dialog.showModal();
        else dialog.setAttribute("open", "");
        var close = dialog.querySelector("[data-pwa-close]");
        if (close) close.focus();
        return true;
    }

    function closeDialog() {
        var dialog = document.getElementById("pwa-install-dialog");
        if (!dialog) return;
        if (typeof dialog.close === "function" && dialog.open) dialog.close();
        else dialog.removeAttribute("open");
        if (root.__pwaLastFocus && root.__pwaLastFocus.focus) root.__pwaLastFocus.focus();
    }

    function install(event, trigger) {
        if (busy) { event.preventDefault(); return; }  // one install at a time: repeated taps do nothing
        var info = current();
        if (appInstalled && !deferredPrompt) {
            // Already installed: one instruction to open it (browsers do not let a page launch its app).
            if (openDialog(info.os === "desktop" ? "open-desktop" : "open-phone")) event.preventDefault();
            return;
        }
        if (deferredPrompt) {
            event.preventDefault();
            lock();
            promptNow();
            return;
        }
        if (info.guide === "installed") return;
        if (nativeExpected(info)) {
            // On a first visit the browser may release its own prompt a moment after the tap
            // (it checks the page and its engagement first). Wait briefly so the native install wins.
            event.preventDefault();
            lock();
            var waited = 0;
            var timer = setInterval(function () {
                waited += 150;
                if (!deferredPrompt && waited < NATIVE_WAIT) return;
                clearInterval(timer);
                if (deferredPrompt) return promptNow();
                endProgress();
                fallback(info, trigger);
            }, 150);
            return;
        }
        if (info.guide === "desktop" && trigger.hasAttribute("href")) return;  // follow the link to the help page
        // Instructions only when the browser has no install prompt of its own and the person asked for it.
        if (openDialog(info.guide)) event.preventDefault();
    }

    var NATIVE_WAIT = 3000;  // inside the few seconds a tap still counts as the user's own gesture

    // Browsers that offer their own one-tap install prompt (beforeinstallprompt).
    function nativeExpected(info) {
        if (info.inApp || info.standalone) return false;
        if (info.os === "android") return ["chrome", "samsung", "edge", "opera"].indexOf(info.browser) >= 0;
        return info.guide === "desktop-chromium";
    }

    function promptNow() {
        var prompt = deferredPrompt;
        deferredPrompt = null;  // the browser allows each event to prompt once
        var failed = function () { endProgress("failed"); };
        try {
            var shown = prompt.prompt();
            if (shown && typeof shown.catch === "function") shown.catch(failed);
        } catch (error) { return failed(); }
        prompt.userChoice.then(function (choice) {
            // Accepted in the browser's own window: only now the install really runs, so show the panel
            // (unless "appinstalled" already arrived) and keep it until the browser confirms.
            if (choice.outcome === "accepted") return showPanel();
            storage("dismissed", dismissed(storage("dismissed"), Date.now()));
            endProgress("cancelled");
        }).catch(failed);
    }

    // Sequence: tap -> the browser's own confirmation -> accepted -> progress panel -> "appinstalled".
    // Cancelling in the browser's window never shows the panel.
    var busy = false;
    var progressTimer = null;
    var CONFIRM_WAIT = 60000;  // the browser never answered: give the screen back

    // From the tap on: repeated taps do nothing; no panel yet (the person has not accepted anything).
    function lock() {
        busy = true;
        all("[data-pwa-install]").forEach(function (el) {
            el.setAttribute("aria-busy", "true");
            el.setAttribute("aria-disabled", "true");
            if (el.tagName === "BUTTON") el.disabled = true;
        });
        clearTimeout(progressTimer);
        progressTimer = setTimeout(function () { endProgress(); }, CONFIRM_WAIT);
    }

    function showPanel() {
        if (!busy) return;  // already confirmed (or given back): nothing to wait for
        all("[data-pwa-progress]").forEach(function (el) { el.hidden = false; });
        clearTimeout(progressTimer);
        progressTimer = setTimeout(function () { endProgress("unconfirmed"); }, CONFIRM_WAIT);
    }

    // outcome: "cancelled", "failed", "unconfirmed" or nothing (installed, or the guide takes over).
    function endProgress(outcome) {
        if (!busy) return;
        busy = false;
        clearTimeout(progressTimer);
        all("[data-pwa-install]").forEach(function (el) {
            el.removeAttribute("aria-busy");
            el.removeAttribute("aria-disabled");
            if (el.tagName === "BUTTON") el.disabled = false;
        });
        all("[data-pwa-progress]").forEach(function (el) { el.hidden = true; });
        if (outcome) announce("[data-pwa-install-" + outcome + "]");
    }

    // The native prompt really is unavailable: the illustrated steps, or the help page without them.
    function fallback(info, trigger) {
        if (openDialog(info.guide)) return;
        var href = trigger.getAttribute("href");
        if (href) location.href = href;
    }

    root.addEventListener("beforeinstallprompt", function (event) {
        // Keep the browser's own prompt for our button, which the visitor taps when they want it.
        event.preventDefault();
        deferredPrompt = event;
        document.documentElement.setAttribute("data-pwa-prompt", "ready");
        // The browser offers the install again, so the app is not (or no longer) installed.
        if (storage("installed")) storage("installed", null);
        render();  // the guides on the page switch to the one-tap "native" steps
    });

    root.addEventListener("appinstalled", function () {
        endProgress();  // confirmed by the browser: the "installed" message below replaces the panel
        deferredPrompt = null;
        appInstalled = true;
        storage("installed", Date.now());
        document.documentElement.removeAttribute("data-pwa-prompt");
        closeDialog();
        all("[data-pwa-invite]").forEach(function (el) { el.hidden = true; });
        all("[data-pwa-inline]").forEach(function (el) { el.hidden = true; });
        announce("[data-pwa-installed-now]");
    });

    function ready() {
        render();
        // Chromium (Android and computers) can tell a page that its own web app is installed, when the
        // manifest lists itself in related_applications with platform "webapp".
        if (navigator.getInstalledRelatedApps) {
            navigator.getInstalledRelatedApps().then(function (apps) {
                appInstalled = apps.some(function (app) { return app.platform === "webapp"; });
                if (appInstalled) render();
            }).catch(function () {});
        }
        document.addEventListener("click", function (event) {
            var target = event.target.closest ? event.target : event.target.parentElement;
            if (!target) return;
            var trigger = target.closest("[data-pwa-install]");
            if (trigger) return install(event, trigger);
            if (target.closest("[data-pwa-close]")) return closeDialog();
            var dismiss = target.closest("[data-pwa-dismiss]");
            if (dismiss) {
                storage("dismissed", dismissed(storage("dismissed"), Date.now()));
                var invite = dismiss.closest("[data-pwa-invite]");
                if (invite) invite.hidden = true;
                return;
            }
            var copy = target.closest("[data-pwa-copy-link]");
            if (copy) {
                var url = new URL(copy.getAttribute("data-url") || location.href, location.href).href;
                var done = function () {
                    var status = copy.parentElement && copy.parentElement.querySelector("[data-pwa-copy-status]");
                    if (status) status.textContent = copy.getAttribute("data-copied") || "";
                };
                if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(url).then(done, function () { root.prompt("", url); });
                else { root.prompt("", url); done(); }
            }
        });
        var dialog = document.getElementById("pwa-install-dialog");
        if (dialog) {
            dialog.addEventListener("click", function (event) { if (event.target === dialog) closeDialog(); });
            dialog.addEventListener("cancel", function () { setTimeout(function () {
                if (root.__pwaLastFocus && root.__pwaLastFocus.focus) root.__pwaLastFocus.focus();
            }); });
        }
        if (root.matchMedia) {
            var media = root.matchMedia("(display-mode: standalone)");
            if (media.addEventListener) media.addEventListener("change", render);
        }
    }

    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", ready);
    else ready();
})(typeof window !== "undefined" ? window : this);
