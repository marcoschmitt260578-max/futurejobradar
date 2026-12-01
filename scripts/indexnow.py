"""IndexNow: tell Bing (and through it ChatGPT search, Copilot, Yandex, Seznam ...) which pages changed.

  python scripts/indexnow.py --write-key   # build job: put the key file into docs/ before upload
  python scripts/indexnow.py               # deploy job, after the site is live: submit changed URLs

Submits URLs whose <lastmod> is on or after the last scan date, plus the hub pages that change
with every scan. With INDEXNOW_ALL=true (set for pushes, i.e. code changes) it submits every URL.
The key is public by design: IndexNow checks it against https://<host>/<key>.txt.
"""
import json, os, re, sys, time, urllib.request, urllib.error
from pathlib import Path

KEY = "44ae6a9a9b9bfea9fcbc1c656ccd9453"
SITE = (os.environ.get("SITE_URL") or "https://futurejobradar.com").rstrip("/")
HOST = SITE.split("://", 1)[1]
DOCS = Path(__file__).resolve().parent.parent / "docs"
HUBS = {"/", "/jobs/", "/llms.txt", "/llms-full.txt"}


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "future-job-radar-indexnow"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8")


def main():
    if "--write-key" in sys.argv:
        DOCS.mkdir(exist_ok=True)
        (DOCS / f"{KEY}.txt").write_text(KEY)
        print("IndexNow key file written")
        return

    key_url = f"{SITE}/{KEY}.txt"
    for attempt in range(10):  # Pages needs a moment after deploy
        try:
            if get(key_url).strip() == KEY:
                break
        except Exception as ex:
            print("key file not live yet:", ex)
        time.sleep(30)
    else:
        sys.exit("IndexNow key file is not reachable; nothing submitted")

    sitemap = get(f"{SITE}/sitemap.xml")
    entries = re.findall(r"<loc>(.*?)</loc>(?:<lastmod>(.*?)</lastmod>)?", sitemap)
    last_scan = json.loads(get(f"{SITE}/jobs.json"))["meta"].get("lastScan", "")
    full = os.environ.get("INDEXNOW_ALL", "").lower() == "true"
    urls = []
    for loc, mod in entries:
        path = loc[len(SITE):] or "/"
        sector_or_profession = path.count("/") == 2 and not path.startswith("/jobs/")
        if full or path in HUBS or path.startswith("/for/") or sector_or_profession or (mod and mod >= last_scan):
            urls.append(loc)
    urls += [f"{SITE}/llms.txt", f"{SITE}/llms-full.txt"]
    urls = list(dict.fromkeys(urls))[:10000]

    body = json.dumps({"host": HOST, "key": KEY, "keyLocation": key_url, "urlList": urls}).encode()
    req = urllib.request.Request("https://api.indexnow.org/indexnow", data=body, method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print(f"IndexNow: {len(urls)} URLs submitted, HTTP {r.status}")
    except urllib.error.HTTPError as ex:
        # 200/202 = accepted; 422 = URLs don't match host; 429 = too many requests. Never fail the deploy for this.
        print(f"IndexNow answered HTTP {ex.code}: {ex.read()[:300]!r}")


if __name__ == "__main__":
    main()
