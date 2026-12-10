#!/usr/bin/env python3
"""Audit whether a deployed site can be installed as a PWA on Android and iOS.

Usage:
    python check_pwa.py https://example.com [--name "MY-APP"] [--forbid "OldName"] [--page /install]

Checks: HTTPS, <link rel="manifest">, manifest fields (name, short_name, id, start_url, scope,
display standalone, theme/background colours), 192 and 512 icons plus a maskable icon (sizes read
from the PNG itself), apple-touch-icon (180x180, opaque), service worker reachable as JavaScript
and in scope, the install help page, and optionally that the app name is right and an old brand
name does not appear in the manifest or page head. Standard library only; read-only requests.
Exit code 1 when any check fails.
"""
import argparse
import json
import re
import struct
import sys
import urllib.request
from urllib.parse import urljoin, urlsplit

UA = "Mozilla/5.0 (Linux; Android 14; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
results = []


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.status, response.headers, response.read()


def check(ok, label, detail=""):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))
    return ok


def png_info(data):
    """(width, height, has_alpha) from a PNG header, or None."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    width, height, _, colour = struct.unpack(">IIBB", data[16:26])
    return width, height, colour in (4, 6) or b"tRNS" in data[:4096]


def attr(tag, name):
    found = re.search(name + r'\s*=\s*"([^"]*)"', tag)
    return found.group(1) if found else None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("url")
    parser.add_argument("--name", help="expected manifest name")
    parser.add_argument("--forbid", action="append", default=[], help="old brand text that must not appear")
    parser.add_argument("--page", default=None, help="path of the install help page to check")
    parser.add_argument("--sw", default=None, help="service worker path when it is not found in the page")
    args = parser.parse_args()

    base = args.url.rstrip("/") + "/"
    check(urlsplit(base).scheme == "https", "HTTPS origin", base)
    status, _, body = fetch(base)
    html = body.decode("utf-8", "replace")
    check(status == 200, "home page answers", str(status))
    head = html.split("</head>")[0]

    link = next((tag for tag in re.findall(r"<link[^>]+>", head) if attr(tag, "rel") == "manifest"), None)
    if not check(bool(link), "manifest linked in <head>"):
        return finish()
    manifest_url = urljoin(base, attr(link, "href"))
    _, headers, raw = fetch(manifest_url)
    manifest = json.loads(raw)
    check("json" in headers.get("Content-Type", ""), "manifest served as JSON", headers.get("Content-Type"))
    for field in ("name", "short_name", "start_url", "display", "icons"):
        check(field in manifest, f"manifest has {field}")
    check(bool(manifest.get("id")), "manifest has a fixed id (keeps installs when start_url changes)")
    check(manifest.get("display") in {"standalone", "fullscreen", "minimal-ui"}, "display is app-like", manifest.get("display"))
    check(bool(manifest.get("theme_color") and manifest.get("background_color")), "theme and background colours")
    if args.name:
        check(manifest.get("name") == args.name, "manifest name", manifest.get("name"))
    start = urljoin(manifest_url, manifest.get("start_url", "/"))
    scope = urljoin(manifest_url, manifest.get("scope", "./"))
    check(start.startswith(scope), "start_url inside scope", f"{start} in {scope}")
    check(manifest.get("prefer_related_applications") is not True, "browser install not redirected to a store")

    sizes = {}
    for icon in manifest.get("icons", []):
        url = urljoin(manifest_url, icon["src"])
        try:
            code, _, data = fetch(url)
        except Exception as error:  # noqa: BLE001 - report and continue
            check(False, "icon reachable", f"{url}: {error}")
            continue
        info = png_info(data)
        declared = icon.get("sizes", "")
        real = f"{info[0]}x{info[1]}" if info else "not PNG"
        check(code == 200 and real == declared, f"icon {icon.get('purpose', 'any')} {declared}", real)
        for purpose in icon.get("purpose", "any").split():
            sizes.setdefault(purpose, set()).add(real)
    check({"192x192", "512x512"} <= sizes.get("any", set()), "192 and 512 'any' icons")
    check(bool(sizes.get("maskable")), "maskable icon (Android adaptive shape)")

    apple = next((tag for tag in re.findall(r"<link[^>]+>", head) if attr(tag, "rel") == "apple-touch-icon"), None)
    if check(bool(apple), "apple-touch-icon linked"):
        _, _, data = fetch(urljoin(base, attr(apple, "href")))
        info = png_info(data)
        check(bool(info) and info[:2] == (180, 180), "apple-touch-icon is 180x180", str(info and info[:2]))
        check(bool(info) and not info[2], "apple-touch-icon is opaque (iOS shows black behind transparency)")
    title = re.search(r'<meta name="apple-mobile-web-app-title" content="([^"]*)"', head)
    check(bool(title), "apple-mobile-web-app-title", title and title.group(1))

    sw_path = args.sw
    if not sw_path:
        found = re.findall(r'serviceWorker\.register\(\s*"([^"]+)"', html)
        for script in re.findall(r'<script[^>]+src="([^"]+)"', html) if not found else []:
            try:
                found += re.findall(r'serviceWorker\.register\(\s*"([^"]+)"', fetch(urljoin(base, script))[2].decode("utf-8", "replace"))
            except Exception:  # noqa: BLE001
                pass
        sw_path = found[0] if found else None
    if check(bool(sw_path), "service worker registered", sw_path):
        sw_url = urljoin(base, sw_path)
        code, headers, _ = fetch(sw_url)
        check(code == 200 and "javascript" in headers.get("Content-Type", ""), "service worker served as JavaScript",
              headers.get("Content-Type"))
        check(scope.startswith(sw_url.rsplit("/", 1)[0] + "/") or headers.get("Service-Worker-Allowed"),
              "service worker can control the manifest scope")

    if args.page:
        code, _, page = fetch(urljoin(base, args.page.lstrip("/")))
        check(code == 200, "install help page is public", args.page)
    for text in args.forbid:
        check(text not in json.dumps(manifest) and text not in head, f"old brand '{text}' absent from manifest and <head>")
    return finish()


def finish():
    failed = results.count(False)
    print(f"\n{len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
