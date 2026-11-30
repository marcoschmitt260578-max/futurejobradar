"""Build the static Future Job Radar site into docs/.

- docs/index.html      the magazine page (scripts/page_body.html wrapped in a full HTML document)
- docs/jobs/<id>/      one full, crawlable article per job (+ Open Graph card, schema.org JSON-LD)
- docs/jobs/           index of all jobs; docs/<sector>/ and docs/for/<profession>/ landing pages
- docs/llms.txt, llms-full.txt   plain-text guide for AI assistants and answer engines
- docs/og/<id>.png     1200x630 share image per job, plus og/home.png
- docs/sitemap.xml, robots.txt, CNAME

Run: python scripts/build_site.py
"""
import html, json, os, re, shutil
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
FONTS = ROOT / "scripts" / "fonts"
SITE = os.environ.get("SITE_URL", "https://futurejobradar.com").rstrip("/")
DOMAIN = SITE.split("//")[-1]

SECTOR = {
    "ai": ("AI & Agents", "#8f9bff"), "finance": ("Finance", "#e6ecff"), "robotics": ("Robotics", "#5ee6ff"),
    "mobility": ("Mobility", "#4dffb8"), "built": ("Built World", "#ffd166"), "energy": ("Energy & Climate", "#ff8a4d"),
    "food": ("Food & Farming", "#b5e853"), "space": ("Space", "#c08bff"), "health": ("Health & Bio", "#ff6b7f"),
    "care": ("Care", "#ff9de2"), "events": ("Events & Exhibitions", "#ff4fd8"),
}
BG, PAPER, GOLD, MUTE = "#0d1226", "#f3eee3", "#f2c14e", "#a9afc6"
BASE_YEAR = 2026
e = html.escape
CONFIG = json.loads((ROOT / "scripts" / "site_config.json").read_text())

# Web fonts are self-hosted (no request to Google), files come from Fontsource (OFL licence).
WEB_FONTS = [
    ("Big Shoulders Display", "normal", 600, "big-shoulders-display@5/files/big-shoulders-display-latin-600-normal.woff2"),
    ("Big Shoulders Display", "normal", 800, "big-shoulders-display@5/files/big-shoulders-display-latin-800-normal.woff2"),
    ("Big Shoulders Display", "normal", 900, "big-shoulders-display@5/files/big-shoulders-display-latin-900-normal.woff2"),
    ("Newsreader", "normal", 400, "newsreader@5/files/newsreader-latin-400-normal.woff2"),
    ("Newsreader", "normal", 600, "newsreader@5/files/newsreader-latin-600-normal.woff2"),
    ("Newsreader", "italic", 400, "newsreader@5/files/newsreader-latin-400-italic.woff2"),
    ("JetBrains Mono", "normal", 400, "jetbrains-mono@5/files/jetbrains-mono-latin-400-normal.woff2"),
    ("JetBrains Mono", "normal", 600, "jetbrains-mono@5/files/jetbrains-mono-latin-600-normal.woff2"),
]


def web_fonts_css(prefix):
    """Download the woff2 files into docs/fonts/ and return @font-face rules. Empty string if offline."""
    import urllib.request
    out = DOCS / "fonts"
    out.mkdir(exist_ok=True)
    rules = []
    for fam, style, weight, src in WEB_FONTS:
        name = src.rsplit("/", 1)[-1]
        if not (out / name).exists():
            try:
                (out / name).write_bytes(urllib.request.urlopen("https://cdn.jsdelivr.net/npm/@fontsource/" + src, timeout=60).read())
            except Exception as ex:
                print("WARNING: font download failed, falling back to Google Fonts:", ex)
                return ""
        rules.append(f"@font-face{{font-family:'{fam}';font-style:{style};font-weight:{weight};font-display:swap;src:url({prefix}fonts/{name}) format('woff2')}}")
    return "<style>" + "".join(rules) + "</style>\n"


def fill(text):
    return (text.replace("%%NL_ACTION%%", e(CONFIG.get("newsletter_form_url", "")))
                .replace("%%LINKEDIN%%", e(CONFIG.get("linkedin_url", "")))
                .replace("%%EMAIL%%", e(CONFIG.get("contact_email", ""))))


FONT_SOURCES = {
    "BigShoulders-900.ttf": "big-shoulders-display@5/files/big-shoulders-display-latin-900-normal.woff",
    "BigShoulders-800.ttf": "big-shoulders-display@5/files/big-shoulders-display-latin-800-normal.woff",
    "Newsreader-Italic.ttf": "newsreader@5/files/newsreader-latin-400-italic.woff",
    "JetBrainsMono-600.ttf": "jetbrains-mono@5/files/jetbrains-mono-latin-600-normal.woff",
}


def ensure_fonts():
    """Download the open-source fonts (OFL, via Fontsource on jsDelivr) once and convert them to TTF."""
    import io, urllib.request
    from fontTools.ttLib import TTFont
    FONTS.mkdir(parents=True, exist_ok=True)
    for name, src in FONT_SOURCES.items():
        if (FONTS / name).exists():
            continue
        raw = urllib.request.urlopen("https://cdn.jsdelivr.net/npm/@fontsource/" + src, timeout=60).read()
        f = TTFont(io.BytesIO(raw))
        f.flavor = None
        f.save(str(FONTS / name))


def font(name, size):
    return ImageFont.truetype(str(FONTS / name), size)


def wrap(draw, text, fnt, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=fnt) <= width:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def fit_title(draw, text, width, max_lines=3, start=128, floor=64):
    size = start
    while size >= floor:
        f = font("BigShoulders-900.ttf", size)
        lines = wrap(draw, text.upper(), f, width)
        if len(lines) <= max_lines and len(lines) * size * 0.92 <= 300 and all(draw.textlength(l, font=f) <= width for l in lines):
            return f, lines
        size -= 6
    f = font("BigShoulders-900.ttf", floor)
    return f, wrap(draw, text.upper(), f, width)[:max_lines]


def rings(draw, cx, cy):
    for i, r in enumerate(range(60, 520, 58)):
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(242, 193, 78, 26 if i % 2 else 40), width=2)


def og_image(path, kicker, title, sub, year, color):
    img = Image.new("RGBA", (1200, 630), BG)
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    rings(d, 1080, 120)
    img = Image.alpha_composite(img, ov)
    d = ImageDraw.Draw(img)
    x = 72
    d.ellipse([x, 76, x + 14, 90], fill=color)
    d.text((x + 26, 70), kicker.upper(), font=font("JetBrainsMono-600.ttf", 24), fill=GOLD)
    fy = font("BigShoulders-900.ttf", 150)
    yw = d.textlength(year, font=fy) if year else 0
    f, lines = fit_title(d, title, 1200 - 2 * x - (yw + 40 if year else 0))
    y = 122
    for l in lines:
        d.text((x, y), l, font=f, fill=PAPER)
        y += int(f.size * 0.92)
    if sub:
        y += 22
        fs = font("Newsreader-Italic.ttf", 34)
        sl = wrap(d, sub, fs, 1200 - 2 * x)
        if len(sl) > 2:
            sl = sl[:2]
            while d.textlength(sl[1] + "…", font=fs) > 1200 - 2 * x:
                sl[1] = sl[1].rsplit(" ", 1)[0]
            sl[1] += "…"
        for l in sl:
            y += 6
            d.text((x, y + 10), l, font=fs, fill=MUTE)
            y += 42
    if year:
        d.text((1200 - x - yw, 92), year, font=fy, fill=GOLD)
        fl = font("JetBrainsMono-600.ttf", 20)
        d.text((1200 - x - d.textlength("ARRIVES", font=fl), 70), "ARRIVES", font=fl, fill=MUTE)
    d.line([x, 548, 1200 - x, 548], fill=(243, 238, 227, 60), width=2)
    fb = font("BigShoulders-900.ttf", 40)
    d.text((x, 562), "FUTURE JOB", font=fb, fill=PAPER)
    d.text((x + d.textlength("FUTURE JOB ", font=fb), 562), "RADAR", font=fb, fill=GOLD)
    fm = font("JetBrainsMono-600.ttf", 22)
    d.text((1200 - x - d.textlength(DOMAIN.upper(), font=fm), 576), DOMAIN.upper(), font=fm, fill=MUTE)
    img.convert("RGB").save(path, "PNG", optimize=True)


def year_of(j):
    return "2036+" if j["horizon"] > 10 else str(BASE_YEAR + j["horizon"])


def head(title, desc, url, image):
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="site-url" content="{SITE}">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Future Job Radar">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{image}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="author" content="Marco Schmitt">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' fill='%230d1226'/%3E%3Ccircle cx='32' cy='32' r='22' fill='none' stroke='%23f2c14e' stroke-width='3'/%3E%3Ccircle cx='32' cy='32' r='12' fill='none' stroke='%23f2c14e' stroke-width='3' opacity='.6'/%3E%3Ccircle cx='44' cy='22' r='5' fill='%23f3eee3'/%3E%3C/svg%3E">
<style>html,body{{margin:0;background:#0d1226}}[hidden]{{display:none!important}}img{{max-width:100%}}</style>
"""


ARTICLE_CSS = """<style>
body{font-family:Newsreader,Georgia,serif;color:#f3eee3;font-size:19px;line-height:1.6}
a{color:#f2c14e}
.top{border-bottom:1px solid rgba(243,238,227,.14)}
.top .in,.art,.foot2 .in{max-width:760px;margin:0 auto;padding:0 18px}
.top .in{display:flex;justify-content:space-between;align-items:center;height:60px}
.brand{font-family:'Big Shoulders Display',Impact,sans-serif;font-weight:900;font-size:26px;text-transform:uppercase;letter-spacing:.02em;color:#f3eee3;text-decoration:none}
.brand b{color:#f2c14e}
.top nav a{font-family:'JetBrains Mono',monospace;font-size:12px;letter-spacing:.12em;text-transform:uppercase;color:#a9afc6;text-decoration:none;margin-left:16px}
.art{padding-top:36px;padding-bottom:64px}
.kick{font-family:'JetBrains Mono',monospace;font-size:13px;letter-spacing:.14em;text-transform:uppercase;color:#a9afc6}
.kick i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:8px;vertical-align:middle}
h1{font-family:'Big Shoulders Display',Impact,sans-serif;font-weight:900;text-transform:uppercase;font-size:clamp(46px,9vw,84px);line-height:.92;margin:14px 0 14px}
h2{font-family:'Big Shoulders Display',Impact,sans-serif;font-weight:800;text-transform:uppercase;font-size:28px;letter-spacing:.02em;color:#f2c14e;margin:40px 0 8px}
.dek{font-style:italic;font-size:24px;line-height:1.4;color:#d9d4c8;margin:0 0 18px}
.facts{display:flex;flex-wrap:wrap;gap:10px 22px;font-family:'JetBrains Mono',monospace;font-size:13px;letter-spacing:.06em;color:#a9afc6;border-top:1px solid rgba(243,238,227,.14);border-bottom:1px solid rgba(243,238,227,.14);padding:12px 0;margin:22px 0}
.facts b{color:#f3eee3;font-weight:600}
ul.src{padding-left:20px}ul.src li{margin-bottom:10px}
.who{font-family:'JetBrains Mono',monospace;font-size:13px;color:#a9afc6}
.cta{display:inline-block;margin-top:30px;padding:14px 22px;border:1px solid #f2c14e;color:#0d1226;background:#f2c14e;text-decoration:none;font-family:'JetBrains Mono',monospace;font-size:13px;letter-spacing:.12em;text-transform:uppercase}
.list{list-style:none;padding:0}.list li{padding:14px 0;border-bottom:1px solid rgba(243,238,227,.1)}
.list a{font-family:'Big Shoulders Display',Impact,sans-serif;font-weight:800;font-size:26px;text-transform:uppercase;text-decoration:none;color:#f3eee3}
.list span{display:block;color:#a9afc6;font-size:17px}
.tags a{display:inline-block;margin:0 8px 8px 0;padding:4px 10px;border:1px solid rgba(243,238,227,.28);text-decoration:none;font-family:'JetBrains Mono',monospace;font-size:12px;color:#d9d4c8}
.note{font-size:15px;color:#a9afc6;margin-top:40px}
.top nav a{white-space:nowrap}
@media(max-width:520px){.brand{font-size:20px}.top nav a{margin-left:10px;font-size:11px}}
.foot2{border-top:1px solid rgba(243,238,227,.14);font-size:14px;color:#a9afc6;padding:18px 0 40px}
</style>
"""


def jsonld(obj):
    return '<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False).replace("</", "<\\/") + "</script>\n"


PERSON = {"@type": "Person", "name": "Marco Schmitt", "url": "https://www.eventm.com",
          "jobTitle": "Senior International Events Project Lead"}


def article_page(title, desc, url, image, body, ld, nav_extra=""):
    return (head(title, desc, url, image) + (web_fonts_css("/") or "") + ARTICLE_CSS + "".join(jsonld(x) for x in ld)
            + f"""</head>
<body>
<header class="top"><div class="in"><a class="brand" href="/">Future Job <b>Radar</b></a>
<nav><a href="/jobs/">All jobs</a><a href="/#radar-sec">Radar</a>{nav_extra}</nav></div></header>
<main class="art">
{body}
</main>
<footer class="foot2"><div class="in">Future Job Radar · Made with optimism by <a href="https://www.eventm.com">Marco Schmitt</a> ·
Jobs that don't exist yet, built from real signals, science fiction and creative thinking. Not career advice. ·
<a href="/privacy/">Privacy &amp; imprint</a></div></footer>
</body>
</html>
""")


def breadcrumbs(*items):
    return {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(items)]}


def job_li(j):
    return (f'<li><a href="/jobs/{j["id"]}/">{e(j["title"])}</a>'
            f'<span>~{year_of(j)} · {e(SECTOR.get(j["sector"], (j["sector"],))[0])} · {e(j["trigger"])}</span></li>')


def main():
    ensure_fonts()
    data = json.loads((DOCS / "jobs.json").read_text())
    jobs = data["jobs"]
    (DOCS / "og").mkdir(exist_ok=True)
    jobs_dir = DOCS / "jobs"
    if jobs_dir.exists():
        shutil.rmtree(jobs_dir)
    jobs_dir.mkdir()

    # home
    desc = "Jobs that don't exist yet. A weekly radar of future jobs, built from real signals, science fiction and creative thinking."
    og_image(DOCS / "og" / "home.png", f"{len(jobs)} future jobs · updated weekly", "Jobs that don't exist yet.",
             "Part fact. Part fiction. All imagination.", "", GOLD)
    body = fill((ROOT / "scripts" / "page_body.html").read_text())
    body = re.sub(r"<title>.*?</title>\s*", "", body, count=1)
    links = re.findall(r"<link [^>]+>\s*", body[:2000])
    for l in links:
        body = body.replace(l, "", 1)
    fonts = web_fonts_css("")
    font_head = fonts if fonts else "".join(l.strip() + "\n" for l in links)
    profs = data["meta"].get("professions", [])
    browse = ('<section class="band" id="browse"><div class="wrap"><div class="shead"><h2>Browse the radar</h2>'
              f'<p>All {len(jobs)} future jobs as plain pages, by sector and by today\'s profession. <a href="jobs/">See the full list</a>.</p></div>'
              '<p class="browse">' + " · ".join(f'<a href="{sid}/">{e(n)}</a>' for sid, (n, _) in SECTOR.items()
                                                if any(j["sector"] == sid for j in jobs)) + '</p>'
              '<p class="browse">What does your job become? ' + " · ".join(f'<a href="for/{p["id"]}/">{e(p["label"])}</a>' for p in profs) + '</p>'
              '</div></section>\n'
              '<style>.browse{line-height:2}.browse a{color:var(--paper,#f3eee3)}</style>\n')
    body = body.replace("<footer>", browse + "<footer>", 1)
    home_ld = [
        {"@context": "https://schema.org", "@type": "WebSite", "name": "Future Job Radar", "alternateName": "Jobs that don't exist yet",
         "url": SITE + "/", "description": desc, "inLanguage": "en", "author": PERSON, "publisher": PERSON},
        {"@context": "https://schema.org", "@type": "Dataset", "name": "Future Job Radar: jobs that don't exist yet",
         "description": f"{len(jobs)} speculative future jobs expected within 2 to 10 years, each with a sector, an arrival year, "
                        "real sourced signals from analysts, scientists and entrepreneurs, and a science-fiction reference. Updated weekly.",
         "url": SITE + "/", "creator": PERSON, "dateModified": data["meta"].get("lastScan", ""),
         "license": "https://creativecommons.org/licenses/by/4.0/", "isAccessibleForFree": True,
         "distribution": [{"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": SITE + "/jobs.json"}]},
    ]
    page = (head("Future Job Radar · Jobs that don't exist yet", desc, SITE + "/", SITE + "/og/home.png")
            + font_head + "".join(jsonld(x) for x in home_ld) + "</head>\n<body>\n" + body + "\n</body>\n</html>\n")
    (DOCS / "index.html").write_text(page)

    # privacy & imprint
    import datetime
    addr = CONFIG.get("imprint_address", "").strip()
    legal = fill((ROOT / "scripts" / "privacy.html").read_text())
    legal = legal.replace("%%ADDRESS%%", "<br>".join(e(x.strip()) for x in addr.split(",")) + "<br>" if addr else "")
    legal = legal.replace("%%UPDATED%%", datetime.date.today().strftime("%d %B %Y"))
    (DOCS / "privacy").mkdir(exist_ok=True)
    (DOCS / "privacy" / "index.html").write_text(
        head("Privacy & imprint · Future Job Radar", "Privacy policy and imprint of the Future Job Radar.", SITE + "/privacy/", SITE + "/og/home.png")
        + (web_fonts_css("../") or "")
        + """<style>body{font-family:Newsreader,Georgia,serif;color:#f3eee3;font-size:18px;line-height:1.6}
.legal{max-width:720px;margin:0 auto;padding:48px 16px 80px}.legal a{color:#f2c14e}
.legal h1{font-family:'Big Shoulders Display',Impact,sans-serif;font-weight:900;text-transform:uppercase;font-size:clamp(44px,8vw,72px);line-height:.95;margin:12px 0 6px}
.legal h2{font-family:'Big Shoulders Display',Impact,sans-serif;font-weight:800;text-transform:uppercase;font-size:28px;margin:36px 0 8px;color:#f2c14e}
.kicker,.upd{font-family:'JetBrains Mono',monospace;font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:#a9afc6}
.kicker a{color:#a9afc6;text-decoration:none}li{margin-bottom:8px}</style>
</head>
<body>
""" + legal + "\n</body>\n</html>\n")

    # one full article per job (crawlable without JavaScript)
    urls = [(SITE + "/", data["meta"].get("lastScan", "")), (SITE + "/privacy/", ""), (SITE + "/jobs/", data["meta"].get("lastScan", ""))]
    prof_of = {}
    for p in profs:
        for jid in p["jobs"]:
            prof_of.setdefault(jid, []).append(p)
    for j in jobs:
        name, color = SECTOR.get(j["sector"], (j["sector"], GOLD))
        og_image(DOCS / "og" / f"{j['id']}.png", name, j["title"], j["trigger"], year_of(j), color)
        url = f"{SITE}/jobs/{j['id']}/"
        lastmod = max([h.get("date", "") for h in j.get("history", [])] + [j.get("reviewed", ""), j.get("added", "")])
        urls.append((url, lastmod))
        title = f"{j['title']}: a future job arriving ~{year_of(j)} · Future Job Radar"
        desc = f"{j['title']} ({name}, expected around {year_of(j)}): {j['what']}"
        sig = "".join(f'<li>{e(s["claim"])} <span class="who">— {e(s["who"])}'
                      + (f' · <a href="{e(s["url"])}" rel="nofollow noopener" target="_blank">source</a>' if s.get("url") else "")
                      + "</span></li>" for s in j.get("signals", []))
        fic = "".join(f'<li><b>{e(f["title"])}</b>' + (f' ({f["year"]}, {e(f.get("kind", ""))})' if f.get("year") else "")
                      + f': {e(f["echo"])}</li>' for f in j.get("scifi", []))
        skills = "".join(f"<li>{e(x)}</li>" for x in j.get("skills", []))
        grows = prof_of.get(j["id"], [])
        related = [r for r in jobs if r["sector"] == j["sector"] and r["id"] != j["id"]]
        related = sorted(related, key=lambda r: abs(r["horizon"] - j["horizon"]))[:5]
        body = f"""<p class="kick"><i style="background:{color}"></i><a href="/{j['sector']}/" style="color:inherit;text-decoration:none">{e(name)}</a> · Future job</p>
<h1>{e(j['title'])}</h1>
<p class="dek">{e(j['trigger'])}</p>
<div class="facts"><span>Arrives <b>~{year_of(j)}</b></span><span>Horizon <b>{j['horizon']} years</b></span><span>Sector <b>{e(name)}</b></span><span>On the radar since <b>{e(j.get('added', ''))}</b></span></div>
<h2>What the job is</h2>
<p>{e(j['what'])}</p>
<h2>A day on the job</h2>
<p>{e(j['day'])}</p>
{f'<h2>Skills you would need</h2><ul>{skills}</ul>' if skills else ''}
<h2>Real signals behind it</h2>
<ul class="src">{sig}</ul>
{f'<h2>Science fiction saw it first</h2><ul>{fic}</ul>' if fic else ''}
{('<h2>Grows out of today&#39;s jobs</h2><p class="tags">' + ''.join(f'<a href="/for/{p["id"]}/">{e(p["label"])}</a>' for p in grows) + '</p>') if grows else ''}
{('<h2>More future jobs in ' + e(name) + '</h2><ul class="list">' + ''.join(job_li(r) for r in related) + '</ul>') if related else ''}
<a class="cta" href="/#{j['id']}">See it on the live radar</a>
<p class="note">How this job was made: real signals from analysts, scientists and entrepreneurs, combined with science fiction and creative thinking. A plausible job, not a prediction and not career advice.</p>"""
        ld = [{"@context": "https://schema.org", "@type": "Occupation", "name": j["title"], "description": j["what"],
               "occupationalCategory": name, "skills": ", ".join(j.get("skills", [])), "url": url,
               "responsibilities": j["day"],
               "mainEntityOfPage": {"@type": "WebPage", "@id": url, "datePublished": j.get("added", ""), "dateModified": lastmod,
                                    "author": PERSON, "isPartOf": {"@type": "WebSite", "name": "Future Job Radar", "url": SITE + "/"}},
               "estimatedSalary": None},
              breadcrumbs(("Future Job Radar", SITE + "/"), (name, f"{SITE}/{j['sector']}/"), (j["title"], url))]
        ld[0].pop("estimatedSalary")
        d = jobs_dir / j["id"]
        d.mkdir()
        (d / "index.html").write_text(article_page(title, desc, url, f"{SITE}/og/{j['id']}.png", body, ld))

    # index of all jobs, grouped by sector
    groups = ""
    for sid, (sname, scol) in SECTOR.items():
        sj = sorted([j for j in jobs if j["sector"] == sid], key=lambda j: (j["horizon"], j["title"]))
        if sj:
            groups += f'<h2 id="{sid}"><a href="/{sid}/" style="color:inherit;text-decoration:none">{e(sname)}</a> <span class="who">({len(sj)})</span></h2><ul class="list">' + "".join(job_li(j) for j in sj) + "</ul>"
    (jobs_dir / "index.html").write_text(article_page(
        f"All {len(jobs)} future jobs that don't exist yet · Future Job Radar",
        f"The complete list of {len(jobs)} future jobs on the Future Job Radar, by sector and arrival year: jobs technology could create in the next 2 to 10 years.",
        SITE + "/jobs/", SITE + "/og/home.png",
        f'<p class="kick">The complete index · updated {e(data["meta"].get("lastScan", ""))}</p><h1>All {len(jobs)} future jobs</h1>'
        f'<p class="dek">Jobs that don&#39;t exist yet, sorted by sector and by how soon they could arrive.</p>{groups}',
        [{"@context": "https://schema.org", "@type": "ItemList", "name": "Future jobs that don't exist yet", "numberOfItems": len(jobs),
          "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": j["title"], "url": f"{SITE}/jobs/{j['id']}/"} for i, j in enumerate(jobs)]}]))

    # one landing page per sector, e.g. /events/
    for sid, (sname, scol) in SECTOR.items():
        sjobs = sorted([j for j in jobs if j["sector"] == sid], key=lambda j: (j["horizon"], j["title"]))
        if not sjobs:
            continue
        og_image(DOCS / "og" / f"sector-{sid}.png", "Future Job Radar", sname,
                 f"{len(sjobs)} jobs that don't exist yet. Part fact, part fiction, all imagination.", "", scol)
        url = f"{SITE}/{sid}/"
        urls.append((url, data["meta"].get("lastScan", "")))
        sd = DOCS / sid
        if sd.exists():
            shutil.rmtree(sd)
        sd.mkdir()
        (sd / "index.html").write_text(article_page(
            f"Future jobs in {sname}: {len(sjobs)} jobs that don't exist yet · Future Job Radar",
            f"{len(sjobs)} future jobs in {sname} expected within 2 to 10 years, including " + ", ".join(j["title"] for j in sjobs[:5]) + ".",
            url, f"{SITE}/og/sector-{sid}.png",
            f'<p class="kick"><i style="background:{scol}"></i>Sector</p><h1>Future jobs in {e(sname)}</h1>'
            f'<p class="dek">{len(sjobs)} jobs that don&#39;t exist yet, from the nearest to the most far-out.</p>'
            f'<ul class="list">{"".join(job_li(j) for j in sjobs)}</ul><a class="cta" href="/#{sid}">Open this sector on the radar</a>',
            [{"@context": "https://schema.org", "@type": "ItemList", "name": f"Future jobs in {sname}", "numberOfItems": len(sjobs),
              "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": j["title"], "url": f"{SITE}/jobs/{j['id']}/"} for i, j in enumerate(sjobs)]},
             breadcrumbs(("Future Job Radar", SITE + "/"), (sname, url))]))

    # one landing page per profession: "what does my job become?"
    byid = {j["id"]: j for j in jobs}
    for_dir = DOCS / "for"
    if for_dir.exists():
        shutil.rmtree(for_dir)
    for p in profs:
        pj = sorted([byid[x] for x in p["jobs"] if x in byid], key=lambda j: (j["horizon"], j["title"]))
        if not pj:
            continue
        url = f"{SITE}/for/{p['id']}/"
        urls.append((url, data["meta"].get("lastScan", "")))
        label = p["label"]
        (for_dir / p["id"]).mkdir(parents=True)
        (for_dir / p["id"] / "index.html").write_text(article_page(
            f"{label}: {len(pj)} future jobs your work could grow into · Future Job Radar",
            f"Your job today: {label}. These {len(pj)} jobs that don't exist yet could grow out of your profession in the next 2 to 10 years: "
            + ", ".join(j["title"] for j in pj[:4]) + ".",
            url, SITE + "/og/home.png",
            f'<p class="kick">What does your job become?</p><h1>{e(label)}: what your job becomes</h1>'
            f'<p class="dek">{len(pj)} jobs that don&#39;t exist yet, and could grow out of what you already do.</p>'
            f'<ul class="list">{"".join(job_li(j) for j in pj)}</ul><a class="cta" href="/#yours">Try it on the radar</a>',
            [{"@context": "https://schema.org", "@type": "ItemList", "name": f"Future jobs for {label}", "numberOfItems": len(pj),
              "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": j["title"], "url": f"{SITE}/jobs/{j['id']}/"} for i, j in enumerate(pj)]},
             breadcrumbs(("Future Job Radar", SITE + "/"), (label, url))]))

    # plain-text guides for AI assistants (llms.txt convention)
    meta = data["meta"]
    intro = (f"# Future Job Radar\n\n> A public, weekly-updated radar of {len(jobs)} jobs that don't exist yet: jobs technology could create "
             f"in the next 2 to 10 years. Each job combines real, sourced signals (analysts, scientists, entrepreneurs, market data) "
             f"with a science-fiction reference. Created by Marco Schmitt (eventm.com). Last update: {meta.get('lastScan', '')}, scan #{meta.get('scanNumber', '')}.\n\n"
             f"Thesis: {meta.get('thesis', '')}\nArrival years are estimates from base year {BASE_YEAR}, not predictions or career advice.\n\n")
    llms = intro + "## Main pages\n\n" + f"- [All future jobs]({SITE}/jobs/): complete index by sector\n- [Raw data]({SITE}/jobs.json): JSON with every job, signal and source\n- [Full text for AI]({SITE}/llms-full.txt)\n\n## Sectors\n\n"
    llms += "".join(f"- [{n}]({SITE}/{sid}/)\n" for sid, (n, _) in SECTOR.items() if any(j["sector"] == sid for j in jobs))
    llms += "\n## Future jobs by today's profession\n\n" + "".join(f"- [{p['label']}]({SITE}/for/{p['id']}/)\n" for p in profs)
    llms += "\n## Jobs\n\n" + "".join(f"- [{j['title']}]({SITE}/jobs/{j['id']}/): ~{year_of(j)}, {SECTOR.get(j['sector'], (j['sector'],))[0]}. {j['trigger']}\n" for j in jobs)
    (DOCS / "llms.txt").write_text(llms)
    full = intro
    for j in sorted(jobs, key=lambda j: (j["sector"], j["horizon"])):
        full += (f"## {j['title']}\n\nURL: {SITE}/jobs/{j['id']}/\nSector: {SECTOR.get(j['sector'], (j['sector'],))[0]} · Arrives ~{year_of(j)}\n\n"
                 f"{j['trigger']} {j['what']}\n\nA day on the job: {j['day']}\n\n"
                 + ("Skills: " + ", ".join(j.get("skills", [])) + "\n\n" if j.get("skills") else "")
                 + "Signals:\n" + "".join(f"- {s['claim']} ({s['who']}{', ' + s['url'] if s.get('url') else ''})\n" for s in j.get("signals", []))
                 + ("Science fiction: " + "; ".join(f"{f['title']}: {f['echo']}" for f in j.get("scifi", [])) + "\n" if j.get("scifi") else "") + "\n")
    (DOCS / "llms-full.txt").write_text(full)

    (DOCS / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                      + "".join(f"<url><loc>{u}</loc>" + (f"<lastmod>{m}</lastmod>" if m else "") + "</url>\n" for u, m in urls) + "</urlset>\n")
    ai_bots = ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot", "Claude-User", "PerplexityBot",
               "Perplexity-User", "Google-Extended", "Applebot-Extended", "CCBot", "Bingbot"]
    (DOCS / "robots.txt").write_text("# Search engines and AI assistants are welcome here.\n"
                                     + "".join(f"User-agent: {b}\nAllow: /\n\n" for b in ai_bots)
                                     + f"User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\n")
    (DOCS / "CNAME").write_text(DOMAIN + "\n")
    (DOCS / ".nojekyll").write_text("")
    print(f"Built {len(jobs)} job pages for {SITE}")


if __name__ == "__main__":
    main()
