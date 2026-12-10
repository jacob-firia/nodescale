# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Every console page, loaded in a browser on a network with no route out.

    python no_egress_browser.py <console URL> <out dir>

Run by test_no_egress.sh, in Playwright's image on the test's internal network. It waits for the
gateway, signs in as the user the test wrote, starts the mock fleet and waits for its first node,
then visits the console's pages: the routes below and every same-origin link they show, up to
MAX_PAGES. It records every request and WebSocket the pages open, and fails on any to a host other
than the console's. It also fails when Rajdhani, the bundled face of the console's table headers,
loaded on no page, or when the site map drew a tile. Writes <out dir>/no-egress.json.
"""

import json
import sys
import time
import urllib.parse

from playwright.sync_api import Error, sync_playwright

BASE, OUT = sys.argv[1].rstrip("/"), sys.argv[2]
HOST = urllib.parse.urlsplit(BASE).netloc
USER, PASSWORD = "tester", "test-pass-1"
NODE = "node-tst_node-1"
ROUTES = ["/", "/devices", "/devices/map", "/devices/%s" % NODE, "/firmware", "/tags", "/settings"]
MAX_PAGES = 40
SETTLE_MS = 3000


def offsite(url: str) -> bool:
    parts = urllib.parse.urlsplit(url)
    return parts.scheme in ("http", "https", "ws", "wss") and parts.netloc != HOST


def wait_for_gateway(request) -> None:
    deadline = time.time() + 300
    while True:
        try:
            if request.get(BASE + "/api/health").status == 200:
                return
        except Error:
            pass
        if time.time() > deadline:
            sys.exit("FAILED: the gateway at %s did not answer /api/health" % BASE)
        time.sleep(2)


def start_fleet(request) -> None:
    """Sign in, start the mock fleet, and wait until its first node is listed."""
    r = request.post(BASE + "/api/v1/auth/login", data={"username": USER, "password": PASSWORD})
    if r.status != 200:
        sys.exit("FAILED: sign-in refused: HTTP %d %s" % (r.status, r.text()[:200]))
    request.post(BASE + "/api/v1/dev/mocknet/toggle", data={"enabled": True})
    deadline = time.time() + 90
    while request.get(BASE + "/api/v1/nodes/%s" % NODE).status != 200:
        if time.time() > deadline:
            sys.exit("FAILED: %s was never listed" % NODE)
        request.post(BASE + "/api/v1/dev/advertise")
        time.sleep(0.5)
        request.post(BASE + "/api/v1/dev/poll")
        time.sleep(0.5)


def main() -> int:
    requests: list[str] = []
    pages: dict[str, int | None] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context()
        context.on("request", lambda r: requests.append(r.url))
        page = context.new_page()
        page.on("websocket", lambda ws: requests.append(ws.url))
        wait_for_gateway(context.request)

        # Signed out first: the sign-in page is a page too.
        response = page.goto(BASE + "/login", wait_until="load")
        page.wait_for_timeout(SETTLE_MS)
        pages["/login"] = response.status if response else None

        start_fleet(context.request)
        queue = list(ROUTES)
        fonts: list[str] = []
        map_tiles = map_drawn = None
        while queue and len(pages) < MAX_PAGES:
            path = queue.pop(0)
            if path in pages:
                continue
            response = page.goto(BASE + path, wait_until="load")
            page.wait_for_timeout(SETTLE_MS)
            pages[path] = response.status if response else None
            fonts += page.evaluate(
                "document.fonts.ready.then(() => [...document.fonts]"
                ".filter(f => f.status === 'loaded').map(f => `${f.family} ${f.weight}`))")
            if path == "/devices/map":
                try:
                    page.wait_for_selector(".leaflet-container", timeout=15000)
                    map_drawn = True
                except Error:
                    map_drawn = False
                map_tiles = page.locator(".leaflet-tile").count()
            for href in page.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))"):
                link = urllib.parse.urlsplit(urllib.parse.urljoin(BASE + path, href))
                if link.netloc == HOST and link.path not in pages and link.path not in queue:
                    queue.append(link.path)
        browser.close()

    off = sorted({u for u in requests if offsite(u)})
    failures = []
    if off:
        failures.append("%d request(s) to another host" % len(off))
    bad = {k: v for k, v in pages.items() if v is None or v >= 400}
    if bad:
        failures.append("pages that did not load: %s" % bad)
    if not any(f.strip('"').startswith("Rajdhani") for f in fonts):
        failures.append("the bundled table-header face (Rajdhani) loaded on no page: %s" % sorted(set(fonts)))
    if not map_drawn:
        failures.append("the site map did not draw")
    if map_tiles:
        failures.append("the site map drew %d tile(s)" % map_tiles)
    report = {
        "console": BASE, "pages": pages, "requests": len(requests), "offsite": off,
        "fonts_loaded": sorted(set(fonts)), "map_drawn": map_drawn, "map_tiles": map_tiles,
        "failures": failures,
    }
    with open(OUT + "/no-egress.json", "w") as f:
        json.dump(report, f, indent=2)
    print("no-egress: %d page(s), %d request(s), %d to another host; fonts %s; map drawn %s with %s tile(s)"
          % (len(pages), len(requests), len(off), sorted(set(fonts)), map_drawn, map_tiles))
    for u in off:
        print("  offsite: %s" % u)
    for line in failures:
        print("FAIL %s" % line)
    print("PASS" if not failures else "FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
