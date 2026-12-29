#!/usr/bin/env python3
"""Re-apply GitHub Pages PWA files after replacing index.html with a fresh export.

The single-file export inlines the manifest/icons and registers the service
worker from a data: URL, which cannot control the page on GitHub Pages.
This script writes real manifest.json / sw.js / icon files at the site root
and points index.html at them.
"""
import hashlib
import json
import pathlib
import re

from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parent.parent
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def make_icon(size: int, path: pathlib.Path) -> None:
    img = Image.new("RGB", (size, size))
    px = img.load()
    top, bottom = (79, 70, 229), (14, 165, 233)  # indigo -> sky
    for y in range(size):
        t = y / max(size - 1, 1)
        color = tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        for x in range(size):
            px[x, y] = color
    d = ImageDraw.Draw(img)
    # small yellow stars/dots
    for cx, cy, r in [(0.18, 0.20, 0.035), (0.84, 0.16, 0.028), (0.80, 0.84, 0.035), (0.16, 0.82, 0.026)]:
        d.ellipse([size*(cx-r), size*(cy-r), size*(cx+r), size*(cy+r)], fill=(250, 204, 21))
    # white circle in the maskable safe zone
    m = size * 0.20
    d.ellipse([m, m, size - m, size - m], fill=(255, 255, 255))
    font = ImageFont.truetype(FONT, int(size * 0.46))
    d.text((size / 2, size / 2), "?", font=font, fill=(79, 70, 229), anchor="mm")
    img.save(path)


def main() -> None:
    index = ROOT / "index.html"
    html = index.read_text(encoding="utf-8")

    html = re.sub(r'<link[^>]*rel="manifest"[^>]*>',
                  '<link rel="manifest" href="manifest.json" />', html, count=1)
    html = re.sub(r'<link[^>]*rel="apple-touch-icon"[^>]*>',
                  '<link rel="apple-touch-icon" sizes="180x180" href="apple-touch-icon.png" />', html, count=1)
    html = re.sub(r'<link[^>]*rel="icon"[^>]*>',
                  '<link rel="icon" type="image/png" sizes="192x192" href="icon-192.png" />', html, count=1)
    # Root-level service worker so its scope covers the whole app.
    html, n = re.subn(r'serviceWorker\.register\("data:[^"]*"',
                      'serviceWorker.register("sw.js"', html)
    if 'serviceWorker.register("sw.js"' not in html:
        raise SystemExit("service worker registration not found to patch")
    extras = ""
    if 'name="mobile-web-app-capable"' not in html:
        extras += '<meta name="mobile-web-app-capable" content="yes" />\n'
    if 'name="apple-mobile-web-app-capable"' not in html:
        extras += '<meta name="apple-mobile-web-app-capable" content="yes" />\n'
    if 'name="apple-mobile-web-app-title"' not in html:
        extras += '<meta name="apple-mobile-web-app-title" content="五教科クイズ" />\n'
    if extras:
        html = html.replace("</head>", extras + "</head>", 1)
    index.write_text(html, encoding="utf-8")

    make_icon(192, ROOT / "icon-192.png")
    make_icon(512, ROOT / "icon-512.png")
    make_icon(512, ROOT / "icon-maskable-512.png")
    make_icon(180, ROOT / "apple-touch-icon.png")

    manifest = {
        "name": "五教科＋都道府県クイズ",
        "short_name": "五教科クイズ",
        "description": "小学4年生向け。国語・算数・理科・社会・英語・都道府県から選んで15問に挑戦。",
        "lang": "ja",
        "start_url": ".",
        "scope": ".",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": "#eaf4ff",
        "theme_color": "#4f46e5",
        "icons": [
            {"src": "icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    (ROOT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    version = hashlib.sha256(html.encode("utf-8")).hexdigest()[:10]
    sw = f'''"use strict";
const CACHE = "gokyo-quiz-{version}";
const PRECACHE = ["./", "index.html", "manifest.json", "icon-192.png",
  "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png"];

self.addEventListener("install", (event) => {{
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(PRECACHE)).then(() => self.skipWaiting())
  );
}});

self.addEventListener("activate", (event) => {{
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
}});

self.addEventListener("message", (event) => {{
  if (event.data && event.data.type === "SKIP_WAITING") self.skipWaiting();
}});

self.addEventListener("fetch", (event) => {{
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (req.mode === "navigate") {{
    // Network first so updates arrive immediately; cache fallback offline.
    event.respondWith(
      fetch(req)
        .then((res) => {{
          const copy = res.clone();
          caches.open(CACHE).then((cache) => cache.put("index.html", copy));
          return res;
        }})
        .catch(() => caches.match("index.html"))
    );
    return;
  }}
  if (url.origin === self.location.origin ||
      url.hostname === "fonts.googleapis.com" ||
      url.hostname === "fonts.gstatic.com") {{
    event.respondWith(
      caches.match(req).then((hit) => {{
        const network = fetch(req).then((res) => {{
          if (res && (res.ok || res.type === "opaque")) {{
            const copy = res.clone();
            caches.open(CACHE).then((cache) => cache.put(req, copy));
          }}
          return res;
        }}).catch(() => hit);
        return hit || network;
      }})
    );
  }}
}});
'''
    (ROOT / "sw.js").write_text(sw, encoding="utf-8")
    print(f"patched index.html (sw registrations: {n}), cache version {version}")


if __name__ == "__main__":
    main()
