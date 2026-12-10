---
name: pwa-installation-specialist
description: Make a web app installable on Android and iOS phones with the fewest taps, without Google Play or the App Store. Use when adding or fixing an "install the app" button, a PWA install prompt (beforeinstallprompt), iPhone/iPad "Add to Home Screen" instructions, in-app browser (Instagram, Facebook, TikTok, WhatsApp) escape guidance, a web app manifest, service worker, app icons, apple-touch-icon or splash screens, or when auditing whether a site is installable.
---

# PWA installation specialist

Goal: anyone can put the app on their phone's home screen in as few steps as the platform allows,
with no store, no account and no payment. The skill is app-agnostic: names, colours and texts come
from the project.

## Ground rules (never break these)

- **No forbidden or fake mechanisms.** No silent or automatic installation, no fake "system" dialogs,
  no UA tricks to bypass a browser. The native prompt opens only from a user tap, using the browser's own
  `beforeinstallprompt` event. iOS has no install API: the user adds the app from the Share menu, so we
  give illustrated steps. Android `intent://` links to open a real browser are a documented system feature.
- **Install never requires sign-up, login or payment.** The help page and the button work for visitors.
- **Do not nag.** The invitation is dismissible; it waits 14 days, then 28, then never returns.
  It never covers forms, checkout or login screens.
- **Hide everything once installed** (`display-mode: standalone`, `navigator.standalone`).
- **Do not touch** authentication, camera, payment or subscription code. The service worker must not
  cache private pages or intercept OAuth callbacks and payment pages.
- Work on the development branch, test, publish to staging only; production needs the owner's go-ahead.

## Files this skill provides

| File | Use |
|---|---|
| `assets/pwa-install.js` | Drop-in installer: detection, native prompt, guides dialog, invitation, copy link, open-in-browser. No framework; all text comes from the page. Copy it unchanged into the app (a test should compare the copies). |
| `assets/pwa-install.css` | Styles for the button, invitation, dialog and help page; uses the app's CSS variables with fallbacks. |
| `scripts/test_detection.mjs` | `node scripts/test_detection.mjs assets/pwa-install.js`: real user agents → expected guide, plus the invitation policy. Extend it when adding a browser. |
| `scripts/make_icons.py` | Builds 192/512 "any", 512 maskable, 180 apple-touch-icon, 48 favicon and 11 iOS splash screens from one brand image (`--crop` cuts a symbol out of a logo, `--source-background` removes a flat background). Prints the splash `<link>` tags. |
| `scripts/check_pwa.py` | Read-only audit of a deployed URL: HTTPS, manifest, icon sizes read from the PNG, maskable, apple-touch-icon opaque 180×180, service worker type/scope, help page, `--forbid` old brand names. Run it on staging and production. |

## Definitive flow (approved on a real iPhone and a Samsung Galaxy S25 Ultra)

Fewest taps the platform allows; nothing else on the page.

1. **One button, one label on every device** ("Install APP"), right under the page's main call to action.
   No second install section, no invitation banner on sales pages, no address or "copy link" on the page.
2. **Native prompt first.** Chrome, Edge and Samsung Internet (Android and computers): the tap calls the
   browser's own `beforeinstallprompt` → system "Install" dialog. Two taps in total.
3. **Manual only when unavoidable**, shown in the dialog only after the tap, only the detected guide,
   one short instruction per step with a drawing and arrow; no titles, no versions, no links:
   - iPhone/iPad Safari ≤18: Share → Add to Home Screen → Add (Apple's mandatory steps).
   - iOS 26 Safari: ••• → Share → Add to Home Screen → Add.
   - Chrome/Edge/Firefox on iOS ≥16.4: Share → Add to Home Screen → Add.
   - In-app browsers: Android gets one "Open in browser" button (`intent://`); iPhone gets two steps.
   - Mac Safari 17+: File → Add to Dock → Add. Chrome/Edge without the event: address-bar icon → Install.
   - Computer browsers that cannot install (Firefox, old Safari): no button.
4. **Already installed:** list the app in its own manifest (`related_applications: [{"platform": "webapp",
   "url": "<manifest path>"}]`, keep `prefer_related_applications: false`). Where
   `navigator.getInstalledRelatedApps()` confirms it (Chromium), the button reads "Open APP"
   (`data-pwa-label-open`) and its tap shows one line: computer → "Open in APP" in the address bar;
   phone → tap the icon on the home screen. A page cannot launch its installed app by itself; never fake it.
5. **Inside the installed app** the button is hidden; the first launch shows a one-time welcome.
6. Never hide the button in the browser because of a stored flag or an `android-app://` referrer.

## Procedure

1. **Audit first.** `python scripts/check_pwa.py https://site --name "APP" --page /install --forbid "OldName"`.
   Also open each icon: an old logo or old name inside the image is not caught by the audit.
2. **Icons.** If any icon shows an outdated identity, regenerate with `make_icons.py` from the official
   brand asset. Use new file names (browsers cache icons), keep icons opaque (iOS fills transparency with
   black), keep the maskable mark inside ~60% of the canvas. If no official asset exists, crop the brand
   symbol without the old wordmark and tell the owner the files can be swapped later.
3. **Manifest** (`id`, `name`, `short_name`, `start_url`, `scope`, `display: standalone`, colours, icons,
   `prefer_related_applications: false`). Keep `id` stable forever: changing it creates a second app on
   devices that already installed it. Link it in `<head>` on public pages only (not on an admin domain).
4. **Head tags**: `apple-touch-icon`, `apple-mobile-web-app-title`, `apple-mobile-web-app-capable`,
   `mobile-web-app-capable`, `theme-color`, splash `apple-touch-startup-image` links.
5. **Service worker** served from the root (or with `Service-Worker-Allowed`) as JavaScript, `no-cache`.
   An offline fallback page is enough; installability does not need caching of app pages.
6. **Markup hooks** (see the header of `pwa-install.js`):
   - main button: `<a href="/install-help" data-pwa-install>Install APP for free</a>` (works without JS);
   - one `<dialog id="pwa-install-dialog">` per page with a `[data-pwa-guide=KEY]` section per guide and a
     `[data-pwa-close]` button;
   - invitation `<aside data-pwa-invite hidden>` with `[data-pwa-dismiss]`, only on home/dashboard pages;
   - permanent help page with every guide as `<details data-pwa-guide=KEY>` inside `[data-pwa-help-page]`;
     the script opens and marks the visitor's guide;
   - `[data-pwa-installed]`, `[data-pwa-browser-only]`, `[data-pwa-copy-link]`, `[data-pwa-open-browser]`,
     `[data-pwa-app-name]`.
7. **Texts in every supported language**, using the names the OS shows in that language
   (for example "Adicionar à Tela de Início", "Zum Home-Bildschirm", "ホーム画面に追加").
   Put brand names in the project texts, never in `pwa-install.js`.
8. **Accessibility**: real `<button>`/`<a>`, 44–48 px targets, visible focus, `<dialog>` with
   `aria-labelledby`, focus returned on close, Esc closes, `role="status"` for confirmations, icons
   `aria-hidden`, RTL safe, works from 320 px wide, reduced motion respected.
9. **Tests**: help page public and complete in every language; no placeholder left; manifest and
   icon sizes; old icons gone; admin site not installable; signed-in pages keep camera/forms; the
   installer copy equals the skill asset; `test_detection.mjs` passes.
10. **Browser check** with Playwright mobile emulation (Pixel, iPhone, Instagram UA): button visible,
    dialog shows the right guide, invitation dismiss persists, standalone hides everything.
    Then publish to staging and run `check_pwa.py` against it.
11. **Report the physical-device checks** that emulation cannot prove (list below).

## Staff or admin panel as a separate app

When the admin panel runs on its own origin, give it its own installed app instead of hiding install:
a separate manifest (`id` different from the public one, `start_url` "/" so visitors still land on the
sign-in page), icons with a visibly different background, its own `apple-mobile-web-app-title`, no splash
screens, no invitation and no link to the public help page. Show the install button only to signed-in
staff, and point the guides' copy/open links to the admin origin. The service worker may be shared if it
never caches pages (navigations go to the network with `no-store`). Sign-in and second-factor rules stay
exactly as they were: installing creates a shortcut, never a session.

## Hiding the button: only inside the installed app

Hide `[data-pwa-install]` only in standalone mode. In the browser, keep it even after an install:
a past install cannot be confirmed (Samsung Internet may never fire `beforeinstallprompt` again after the
app is removed), and a missing button leaves people stuck. Without a native prompt it opens the guide.
Never treat `document.referrer` "android-app://" as installed: Android sets it for every link opened
from another app (WhatsApp, Gmail, Messages), which hid the button for visitors arriving from a chat.

## Guides anyone can follow (older and first-time users)

- One instruction per step, large text (about 1.2rem), plain words, numbered.
- Under each step, a drawing of the real screen region (address bar, menu, share sheet, confirm dialog)
  built in HTML/CSS with the browser's own labels translated per language; the spot to tap is highlighted
  and an orange arrow points at it. Drawings are `aria-hidden`; the text alone must be enough.
- On the sales/landing page put `[data-pwa-inline]` with every guide plus a `native` guide: the script
  shows only the visitor's guide, and the one-tap native steps when `beforeinstallprompt` is ready.
- Confirm installs where possible: `[data-pwa-installed-now]` on `appinstalled` (Chromium) and
  `[data-pwa-welcome]` once on the first launch of the installed app (the only signal on iOS).
- On a computer, label the button for the computer (`data-pwa-label-desktop`) and offer it only where the
  browser can install (Chrome, Edge, Safari 17+ on Mac); Firefox and older Safari get no button.
- Watch pages that set `overflow-wrap: anywhere`: it splits words inside the drawings; reset it on the guides.

## Guide keys and platform facts

| Key | When | What the user does |
|---|---|---|
| (native prompt) | `beforeinstallprompt` fired: Chrome, Edge, Samsung Internet (Android, desktop) | Tap our button → system dialog → Install |
| `android-chrome` | Chrome without the event yet (engagement heuristics, already dismissed) | ⋮ → Install app / Add to Home screen |
| `android-samsung` | Samsung Internet without the event | ≡ → Add page to → Home screen (or install icon in the address bar) |
| `android-firefox` | Firefox Android (no event) | ⋮ → Install / Add to Home screen |
| `android-other` | Edge, Opera, others | menu → Install app / Add to phone; else open in Chrome |
| `ios-safari` | Safari, iOS/iPadOS ≤ 18 | Share → Add to Home Screen → Add |
| `ios-safari-26` | Safari, iOS/iPadOS 26+ (UA freezes `OS 18_6`; real version in `Version/`) | ••• → Share → Add to Home Screen → keep "Open as Web App" on → Add |
| `ios-browser` | Chrome/Edge/Firefox on iOS ≥ 16.4 | Share → Add to Home Screen |
| `ios-open-safari` | other iOS browsers below 16.4 | copy link, open in Safari |
| `inapp-android` / `inapp-ios` | Instagram, Facebook, Messenger, TikTok, WhatsApp, Snapchat, LinkedIn, Line, Telegram, Android `wv` | open in the real browser (menu or `intent://` on Android), copy link |
| `desktop-chromium` | Chrome, Edge on a computer without the event | install icon at the end of the address bar → Install |
| `desktop-safari` | Safari 17+ on Mac | File → Add to Dock → Add |
| `desktop` | other computer browsers (Firefox, older Safari) | no button on sales pages; help page says to open the address on the phone |

iPadOS reports a Mac user agent; detect it with `platform === "MacIntel" && maxTouchPoints > 1`.
On iPhone the installed app keeps its own storage: users may need to sign in again (say so in the FAQ).

## Physical-device checks to request (cannot be emulated)

- Android Chrome and Samsung Internet: native dialog opens from the button, icon and name on the
  launcher, app opens standalone, maskable icon not cropped, button and invitation disappear in the app.
- Android Firefox and Edge: menu steps match the current browser version.
- iPhone Safari on iOS 17/18 and on iOS 26: steps match, icon is the new one, splash screen shows,
  app opens standalone, sign-in works inside the app.
- iPhone Chrome (iOS ≥ 16.4): Share → Add to Home Screen works.
- Links opened from Instagram, Facebook, TikTok and WhatsApp on both systems: the guide appears,
  "Open in browser" (Android) and "Copy link" work.
- Inside the installed app: camera permission and capture, login/logout, checkout (card and Pix) still work.
- Existing installs pick up the new icon (Android updates within about a day; iOS needs remove + re-add).
