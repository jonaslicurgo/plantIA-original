"""PWA installation: public help in every language, installable manifest, PLANET-IA icons."""

import json
import re
import shutil
import subprocess
import unittest
from html import unescape
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

import test_regression as fixture
from plantia.i18n import catalog

ROOT = Path(__file__).resolve().parent.parent
PWA = ROOT / "plantia/static/pwa"
SKILL = ROOT / ".claude/skills/pwa-installation-specialist"
GUIDES = ["android-chrome", "android-samsung", "android-firefox", "android-other", "ios-safari-26", "ios-safari",
          "ios-browser", "ios-open-safari", "inapp-android", "inapp-ios", "desktop-chromium", "desktop-safari", "desktop"]
OPEN_GUIDES = ["open-desktop", "open-phone"]


class PWAInstall(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(fixture.app, base_url="https://testserver")

    def test_help_page_is_public_and_complete_in_all_twelve_languages(self):
        keys = {key for key in catalog("pt-BR") if key.startswith("install.")}
        self.assertGreater(len(keys), 60)
        for locale in fixture.LANGUAGES:
            messages = catalog(locale)
            with self.subTest(locale=locale):
                self.assertEqual(keys - set(messages), set(), "missing installation texts")
                for key in keys:
                    self.assertTrue(messages[key].strip(), key)
                    self.assertNotIn("PlantIA", messages[key])
                response = self.client.get("/instalar", headers={"Accept-Language": locale}, follow_redirects=False)
                self.assertEqual(response.status_code, 200)
                body = unescape(response.text)
                for key in ("install.page_title", "install.cta", "install.faq.free.a", "install.ios_safari_26.s3",
                            "install.step.chrome_install", "install.step.inapp_ios_menu", "install.ios_confirm"):
                    self.assertIn(messages[key], body)
                for guide in GUIDES:
                    # Once on the page, once in the dialog that every page carries.
                    self.assertEqual(response.text.count(f'data-pwa-guide="{guide}"'), 2, guide)
                self.assertNotIn("{app}", body)
                self.assertIn('href="/instalar" data-pwa-install', response.text)

    def test_install_offer_on_public_pages_without_account(self):
        home = self.client.get("/", headers={"Accept-Language": "pt-BR"})
        self.assertEqual(home.status_code, 200)
        self.assertIn(unescape(catalog("pt-BR")["install.cta"]), unescape(home.text))
        self.assertIn('id="pwa-install-dialog"', home.text)
        # Right below "Identify a plant for free", before anything else.
        hero = home.text[home.text.index('class="landing-primary"'):]
        self.assertLess(hero.index("data-pwa-install"), hero.index('class="landing-free"'))
        script = (PWA / "pwa-install.js").read_text(encoding="utf-8")
        # Links opened from WhatsApp or Gmail carry this referrer: it must not hide the button.
        self.assertNotIn('indexOf("android-app://")', script)
        self.assertIn('el.hidden = info.standalone; });', script)
        dialog = home.text[home.text.index('id="pwa-install-dialog"'):]
        for guide in OPEN_GUIDES:
            self.assertEqual(dialog.count(f'data-pwa-guide="{guide}"'), 1, guide)
        self.assertNotIn("<a ", dialog[:dialog.index("</dialog>")].replace('<a class="pwa-install-button" data-pwa-open-browser', ""))
        manifest = json.loads((PWA / "manifest.webmanifest").read_text(encoding="utf-8"))
        self.assertIn({"platform": "webapp", "url": "/static/pwa/manifest.webmanifest"}, manifest["related_applications"])
        # The sales page offers one install button only; instructions live in the dialog it opens.
        for locale in fixture.LANGUAGES:
            with self.subTest(locale=locale):
                messages = catalog(locale)
                page = self.client.get("/", headers={"Accept-Language": locale}).text
                main = page[:page.index('id="pwa-install-dialog"')]
                self.assertEqual(main.count("data-pwa-install "), 1)
                self.assertNotIn('href="/instalar" data-pwa-browser-only', page)
                self.assertNotIn("data-pwa-invite", main)
                self.assertNotIn("data-pwa-inline", main)
                self.assertNotIn("data-pwa-copy-link", main)
                self.assertNotIn("pwa-url", main)
                self.assertIn('data-pwa-label-open="%s"' % messages["install.open_app"], unescape(main))
                self.assertNotIn("/instalar\">" + messages.get("install.help_link", "-"), page)
        for path in ("/", "/privacidade", "/instalar", "/conta/entrar"):
            with self.subTest(path=path):
                page = self.client.get(path).text
                self.assertIn('<link rel="manifest" href="/static/pwa/manifest.webmanifest">', page)
                self.assertIn('<link rel="apple-touch-icon" href="/static/pwa/planet-ia-apple-180.png">', page)
                self.assertIn('<meta name="apple-mobile-web-app-title" content="PLANET-IA">', page)
                self.assertIn('src="/static/pwa/pwa-install.js"', page)
                self.assertIn('href="/instalar"', page)
                for href in re.findall(r'href="(/static/pwa/[^"]+)"', page):
                    self.assertTrue((ROOT / "plantia" / href.lstrip("/")).is_file(), href)

    def test_signed_in_home_keeps_camera_and_one_install_offer(self):
        email = "pwa-install@example.com"
        api = TestClient(fixture.app, base_url="https://testserver")
        api.post("/api/auth/register", data={"email": email, "password": fixture.PASSWORD})
        browser = TestClient(fixture.app, base_url="https://testserver")
        signed = browser.post("/conta/entrar", data={"email": email, "password": fixture.PASSWORD}, follow_redirects=False)
        self.assertEqual(signed.status_code, 303, signed.text)
        page = browser.get("/").text
        self.assertIn('id="upload-form"', page)
        self.assertIn('id="camera-btn"', page)
        main = page[:page.index('id="pwa-install-dialog"')]
        # One install offer per page: the heading button, no invitation card, no footer link.
        self.assertEqual(len(re.findall(r"data-pwa-install[\s>]", main)), 1)
        self.assertNotIn("data-pwa-invite", page)
        self.assertNotIn('href="/instalar" data-pwa-browser-only', main)
        self.assertEqual(browser.get("/instalar").status_code, 200)
        # Elsewhere the footer link goes through the same installer (native prompt first).
        other = browser.get("/suporte").text
        self.assertIn('<a href="/instalar" data-pwa-browser-only data-pwa-install>', other)

    def test_admin_panel_installs_as_a_separate_staff_app(self):
        page = self.client.get("https://admin.testserver/admin/entrar").text
        # Own manifest and icons, never the subscribers' app.
        self.assertIn('href="/static/pwa/admin.webmanifest"', page)
        self.assertNotIn("manifest.webmanifest\"", page.replace("admin.webmanifest\"", ""))
        self.assertIn("planet-ia-admin-apple-180.png", page)
        self.assertNotIn("planet-ia-splash", page)
        self.assertNotIn("/instalar", page)
        self.assertNotIn("data-pwa-invite", page)
        self.assertIn('data-url="https://admin.testserver/"', page)
        # The install button is for signed-in staff only.
        self.assertNotIn("nav-install-admin", page)
        self.assertEqual(self.client.get("https://admin.testserver/instalar").status_code, 404)
        self.assertEqual(self.client.get("https://admin.testserver/static/pwa/admin.webmanifest").status_code, 200)
        worker = self.client.get("https://admin.testserver/sw.js")
        self.assertEqual(worker.status_code, 200)
        self.assertEqual(worker.headers["cache-control"], "no-cache")
        # Visitors who are not staff land on the sign-in page, as before.
        start = self.client.get("https://admin.testserver/", follow_redirects=False)
        self.assertEqual((start.status_code, start.headers["location"]), (303, "/admin/entrar"))
        manifest = json.loads((PWA / "admin.webmanifest").read_text(encoding="utf-8"))
        public = json.loads((PWA / "manifest.webmanifest").read_text(encoding="utf-8"))
        self.assertNotEqual(manifest["id"], public["id"])
        self.assertEqual((manifest["start_url"], manifest["scope"], manifest["display"]), ("/", "/", "standalone"))
        for icon in manifest["icons"]:
            path = ROOT / "plantia" / icon["src"].lstrip("/")
            self.assertIn("planet-ia-admin", path.name)
            with Image.open(path) as image:
                self.assertEqual(f"{image.width}x{image.height}", icon["sizes"])
        public_page = self.client.get("/instalar").text
        self.assertNotIn("admin.webmanifest", public_page)
        self.assertNotIn("planet-ia-admin", public_page)

    def test_manifest_and_icons_carry_the_planet_ia_identity(self):
        manifest = json.loads((PWA / "manifest.webmanifest").read_text(encoding="utf-8"))
        self.assertEqual((manifest["name"], manifest["short_name"]), ("PLANET-IA", "PLANET-IA"))
        self.assertEqual((manifest["id"], manifest["start_url"], manifest["scope"]), ("/", "/", "/"))
        self.assertEqual(manifest["display"], "standalone")
        self.assertFalse(manifest["prefer_related_applications"])
        purposes = {}
        for icon in manifest["icons"]:
            path = ROOT / "plantia" / icon["src"].lstrip("/")
            self.assertTrue(path.is_file(), icon["src"])
            self.assertIn("planet-ia", path.name)
            with Image.open(path) as image:
                self.assertEqual(f"{image.width}x{image.height}", icon["sizes"])
                self.assertEqual(image.mode, "RGB", "icons must be opaque")
            purposes.setdefault(icon["purpose"], set()).add(icon["sizes"])
        self.assertEqual(purposes, {"any": {"192x192", "512x512"}, "maskable": {"512x512"}})
        with Image.open(PWA / "planet-ia-apple-180.png") as apple:
            self.assertEqual((apple.size, apple.mode), ((180, 180), "RGB"))
        old = {"icon-192.png", "icon-512.png", "maskable-512.png", "apple-180.png"}
        self.assertEqual(old & {path.name for path in PWA.iterdir()}, set(), "old PlantIA icons must be gone")
        template = (ROOT / "plantia/templates/base.html").read_text(encoding="utf-8")
        self.assertNotIn("/static/img/logo.png\" type=\"image/png\"", template)
        for splash in re.findall(r'apple-touch-startup-image" href="/static/pwa/([^"]+)"', template):
            self.assertTrue((PWA / splash).is_file(), splash)
            self.assertTrue(splash.startswith("planet-ia-splash-"))

    def test_service_worker_is_served_from_the_root_scope(self):
        response = self.client.get("/sw.js")
        self.assertEqual(response.status_code, 200)
        self.assertIn("javascript", response.headers["content-type"])
        self.assertIn('register("/sw.js", { scope: "/" })', (PWA / "install.js").read_text(encoding="utf-8"))

    def test_install_button_says_install_app_in_all_twelve_languages(self):
        # Approved by the owner on 16/12: one main button, "Instalar aplicativo", translated; the
        # in-app browser step repeats the same label so the customer finds the same button.
        expected = {"pt-BR": "Instalar aplicativo", "en": "Install app", "es": "Instalar aplicación",
                    "fr": "Installer l’application", "de": "App installieren", "it": "Installa l’app",
                    "hi": "ऐप इंस्टॉल करें", "id": "Instal aplikasi", "ar": "تثبيت التطبيق",
                    "ja": "アプリをインストール", "ko": "앱 설치", "zh-Hans": "安装应用"}
        for lang, label in expected.items():
            with self.subTest(lang=lang):
                cat = catalog(lang)
                self.assertEqual(cat["install.cta"], label)
                self.assertIn(label, cat["install.step.inapp_then"])

    def test_help_page_has_one_install_button(self):
        page = self.client.get("/instalar").text
        main = page[:page.index('id="pwa-install-dialog"')]
        self.assertEqual(len(re.findall(r"data-pwa-install[\s>]", main)), 1)

    def test_tap_waits_for_the_native_prompt_before_the_guide(self):
        script = (PWA / "pwa-install.js").read_text(encoding="utf-8")
        self.assertIn("NATIVE_WAIT = 3000", script)
        body = script[script.index("function install("):script.index("var NATIVE_WAIT")]
        # Native prompt first; the guide only once the wait is over without it.
        self.assertLess(body.index("if (deferredPrompt)"), body.index("nativeExpected(info)"))
        self.assertLess(body.index("nativeExpected(info)"), body.index("fallback(info, trigger)"))

    def test_install_progress_panel_in_all_twelve_languages(self):
        pt = catalog("pt-BR")
        self.assertEqual(pt["install.progress.title"], "Instalando o PLANET-IA")
        self.assertEqual(pt["install.progress.text"], "Aguarde alguns segundos enquanto preparamos seu aplicativo.")
        self.assertEqual(pt["install.progress.keep"], "Não feche esta tela.")
        for locale in fixture.LANGUAGES:
            with self.subTest(locale=locale):
                messages = catalog(locale)
                page = unescape(self.client.get("/", headers={"Accept-Language": locale}).text)
                panel = page[page.index("data-pwa-progress"):]
                for key in ("title", "text", "keep", "cancelled", "failed", "unconfirmed"):
                    self.assertTrue(messages.get("install.progress." + key), key)
                    self.assertIn(messages["install.progress." + key], panel)
                self.assertNotIn("%", messages["install.progress.text"])  # no simulated percentage

    def test_install_progress_follows_the_browser_events(self):
        script = (PWA / "pwa-install.js").read_text(encoding="utf-8")
        install = script[script.index("function install("):]
        self.assertTrue(install.startswith("function install(event, trigger) {\n        if (busy) {"))
        # The panel appears only after the person accepts in the browser's own window.
        self.assertNotIn("startProgress", script)
        self.assertIn('if (choice.outcome === "accepted") return showPanel();', script)
        lock = script[script.index("function lock()"):script.index("function showPanel()")]
        self.assertNotIn("data-pwa-progress", lock)
        self.assertIn('endProgress("cancelled")', script)   # userChoice "dismissed"
        self.assertIn('endProgress("failed")', script)      # prompt() or userChoice rejected
        self.assertIn('endProgress("unconfirmed")', script) # no answer from the browser
        appinstalled = script[script.index('addEventListener("appinstalled"'):]
        self.assertIn("endProgress();", appinstalled[:200])
        # "Installed" is announced only from the browser's own appinstalled event.
        self.assertEqual(script.count('announce("[data-pwa-installed-now]")'), 1)

    def test_iphone_guides_are_the_compact_three_steps_approved_on_09_12(self):
        approved = {"ios-safari": ["install.ios_safari.s1", "install.ios_safari.s2", "install.ios_confirm"],
                    "ios-safari-26": ["install.ios_safari_26.s1", "install.ios_safari_26.s2", "install.ios_safari_26.s3"],
                    "ios-browser": ["install.ios_browser.s1", "install.ios_browser.s2", "install.ios_confirm"]}
        self.assertIn("Abrir como App Web", catalog("pt-BR")["install.ios_safari_26.s3"])
        for locale in fixture.LANGUAGES:
            with self.subTest(locale=locale):
                messages = catalog(locale)
                page = unescape(self.client.get("/", headers={"Accept-Language": locale}).text)
                dialog = page[page.index('id="pwa-install-dialog"'):page.index("</dialog>")]
                for guide, keys in approved.items():
                    section = dialog[dialog.index(f'data-pwa-guide="{guide}"'):]
                    section = section[:section.index("</section>")]
                    self.assertIn('class="pwa-steps pwa-steps--compact"', section)
                    self.assertEqual(section.count("<li>"), 3)
                    self.assertNotIn("pwa-shot", section)  # no screen drawings
                    for key in keys:
                        self.assertIn(messages[key], section)
                # Android keeps its approved illustrated steps.
                android = dialog[dialog.index('data-pwa-guide="android-chrome"'):]
                self.assertIn("pwa-shot", android[:android.index("</section>")])

    def test_app_uses_the_skill_installer_unchanged(self):
        self.assertEqual((PWA / "pwa-install.js").read_bytes(), (SKILL / "assets/pwa-install.js").read_bytes())
        self.assertTrue((SKILL / "SKILL.md").is_file())

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_platform_detection(self):
        script = SKILL / "scripts/test_detection.mjs"
        result = subprocess.run(["node", str(script), str(SKILL / "assets/pwa-install.js")],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
