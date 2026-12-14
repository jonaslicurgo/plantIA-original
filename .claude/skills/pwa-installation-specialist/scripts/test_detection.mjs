// Checks pwa-install.js platform detection and invitation policy with real user agents.
// Usage: node test_detection.mjs path/to/pwa-install.js
import { createRequire } from "node:module";
import assert from "node:assert/strict";
import path from "node:path";

const require = createRequire(import.meta.url);
const { detect, inviteAllowed, dismissed } = require(path.resolve(process.argv[2] || "../assets/pwa-install.js"));

const phone = (userAgent, extra = {}) => ({ userAgent, platform: "Linux armv8l", maxTouchPoints: 5, standalone: false, ...extra });
const cases = [
  ["Android Chrome", phone("Mozilla/5.0 (Linux; Android 14; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"), "android-chrome", null],
  ["Samsung Internet", phone("Mozilla/5.0 (Linux; Android 14; SAMSUNG SM-S921B) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/26.0 Chrome/122.0.0.0 Mobile Safari/537.36"), "android-samsung", null],
  ["Android Firefox", phone("Mozilla/5.0 (Android 14; Mobile; rv:133.0) Gecko/133.0 Firefox/133.0"), "android-firefox", null],
  ["Android Edge", phone("Mozilla/5.0 (Linux; Android 14; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36 EdgA/131.0.2903.87"), "android-other", null],
  ["Android Opera", phone("Mozilla/5.0 (Linux; Android 14; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36 OPR/86.0.0.0"), "android-other", null],
  ["Instagram Android", phone("Mozilla/5.0 (Linux; Android 14; SM-A546B Build/UP1A.231005.007; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0.6778.39 Mobile Safari/537.36 Instagram 357.0.0.25.101 Android (34/14; 450dpi; 1080x2340; samsung; SM-A546B; a54x; s5e8835; pt_BR; 657305478)"), "inapp-android", "Instagram"],
  ["Facebook Android", phone("Mozilla/5.0 (Linux; Android 14; Pixel 8 Build/AP2A; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0.6778.39 Mobile Safari/537.36 [FB_IAB/FB4A;FBAV/490.0.0.48.82;]"), "inapp-android", "Facebook"],
  ["TikTok Android", phone("Mozilla/5.0 (Linux; Android 14; SM-G991B Build/UP1A; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0.6778.39 Mobile Safari/537.36 musical_ly_2023709030 JsSdk/1.0 NetType/WIFI Channel/googleplay AppName/musical_ly app_version/37.9.3 ByteLocale/pt-BR"), "inapp-android", "TikTok"],
  ["WhatsApp Android", phone("Mozilla/5.0 (Linux; Android 14; K; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0.0.0 Mobile Safari/537.36 WhatsApp/2.24.25.79"), "inapp-android", "WhatsApp"],
  ["Android WebView", phone("Mozilla/5.0 (Linux; Android 13; K; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/120.0.0.0 Mobile Safari/537.36"), "inapp-android", "webview"],
  ["iPhone Safari 17", phone("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1", { platform: "iPhone" }), "ios-safari", null],
  ["iPhone Safari 26 (frozen OS 18_6)", phone("Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Mobile/15E148 Safari/604.1", { platform: "iPhone" }), "ios-safari-26", null],
  ["iPad desktop-class Safari", phone("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Safari/605.1.15", { platform: "MacIntel" }), "ios-safari", null],
  ["iPhone Chrome 17", phone("Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/124.0.6367.88 Mobile/15E148 Safari/604.1", { platform: "iPhone" }), "ios-browser", null],
  ["iPhone Firefox 16.4", phone("Mozilla/5.0 (iPhone; CPU iPhone OS 16_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) FxiOS/120.0 Mobile/15E148 Safari/605.1.15", { platform: "iPhone" }), "ios-browser", null],
  ["iPhone Chrome 15", phone("Mozilla/5.0 (iPhone; CPU iPhone OS 15_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/118.0 Mobile/15E148 Safari/604.1", { platform: "iPhone" }), "ios-open-safari", null],
  ["Instagram iPhone", phone("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 Instagram 330.0.0.40.92 (iPhone14,5; iOS 17_5; pt_BR; pt; scale=3.00; 1170x2532; 593385234)", { platform: "iPhone" }), "inapp-ios", "Instagram"],
  ["Facebook iPhone", phone("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 [FBAN/FBIOS;FBAV/470.0.0.40.108;FBBV/600000000;FBDV/iPhone14,5;FBMD/iPhone;FBSN/iOS;FBSV/17.5;FBSS/3;FBLC/pt_BR]", { platform: "iPhone" }), "inapp-ios", "Facebook"],
  ["TikTok iPhone", phone("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 musical_ly_35.1.0 JsSdk/2.0 NetType/WIFI Channel/App Store ByteLocale/pt Region/BR", { platform: "iPhone" }), "inapp-ios", "TikTok"],
  ["WeChat iPhone (not Messenger)", phone("Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 MicroMessenger/8.0.50(0x18003237) NetType/WIFI Language/zh_CN", { platform: "iPhone" }), "inapp-ios", "WeChat"],
  ["WeChat Android", phone("Mozilla/5.0 (Linux; Android 15; K; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0 Mobile Safari/537.36 XWEB/1300 MMWEBSDK/20240301 MicroMessenger/8.0.49.2600(0x2800313D) WeChat/arm64 Weixin"), "inapp-android", "WeChat"],
  ["Messenger iPhone", phone("Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 [FBAN/MessengerForiOS;FBAV/480.0]", { platform: "iPhone" }), "inapp-ios", "Messenger"],
  ["Threads iPhone", phone("Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 Barcelona 360.0.0.20.86 (iPhone16,2; iOS 18_6; pt_BR)", { platform: "iPhone" }), "inapp-ios", "Threads"],
  ["Pinterest iPhone", phone("Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 [Pinterest/iOS]", { platform: "iPhone" }), "inapp-ios", "Pinterest"],
  ["KakaoTalk iPhone", phone("Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 KAKAOTALK 10.9.0", { platform: "iPhone" }), "inapp-ios", "KakaoTalk"],
  ["NAVER iPhone", phone("Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 NAVER(inapp; search; 2000; 12.10.1)", { platform: "iPhone" }), "inapp-ios", "NAVER"],
  ["X iPhone", phone("Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 Twitter for iPhone/10.70", { platform: "iPhone" }), "inapp-ios", "X"],
  ["Search app iPhone", phone("Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) GSA/350.0.698229795 Mobile/15E148 Safari/604.1", { platform: "iPhone" }), "inapp-ios", "webview"],
  ["Unknown iPhone app viewer", phone("Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 SomeApp/1.0", { platform: "iPhone" }), "inapp-ios", "webview"],
  ["Installed Android", phone("Mozilla/5.0 (Linux; Android 14; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36", { standalone: true }), "installed", null],
  ["Installed iPhone", phone("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148", { platform: "iPhone", standalone: true }), "installed", null],
  ["Mac Safari", { userAgent: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Safari/605.1.15", platform: "MacIntel", maxTouchPoints: 0 }, "desktop-safari", null],
  ["Windows Edge", { userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0", platform: "Win32", maxTouchPoints: 0 }, "desktop-chromium", null],
  ["Old Mac Safari 16", { userAgent: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Safari/605.1.15", platform: "MacIntel", maxTouchPoints: 0 }, "desktop", null],
  ["Windows Firefox", { userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0", platform: "Win32", maxTouchPoints: 0 }, "desktop", null],
  ["Windows Chrome", { userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36", platform: "Win32", maxTouchPoints: 0 }, "desktop-chromium", null],
];

let failures = 0;
for (const [name, env, guide, inApp] of cases) {
  const result = detect(env);
  try {
    assert.equal(result.guide, guide);
    assert.equal(result.inApp, inApp);
    console.log(`ok   ${name}: ${result.guide} (${result.os} ${result.osVersion || ""} ${result.browser})`);
  } catch (error) {
    failures += 1;
    console.log(`FAIL ${name}: expected ${guide}/${inApp}, got ${result.guide}/${result.inApp}`);
  }
}

// Invitation: shown at first, waits 14 then 28 days after "not now", never after the third time.
const day = 86400000;
let state = null;
assert.equal(inviteAllowed(state, 0), true);
state = dismissed(state, 0);
assert.equal(inviteAllowed(state, 13 * day), false);
assert.equal(inviteAllowed(state, 14 * day), true);
state = dismissed(state, 14 * day);
assert.equal(inviteAllowed(state, 41 * day), false);
assert.equal(inviteAllowed(state, 42 * day), true);
state = dismissed(state, 42 * day);
assert.equal(inviteAllowed(state, 10000 * day), false);
console.log("ok   invitation policy");

process.exit(failures ? 1 : 0);
