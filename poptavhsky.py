#!/usr/bin/env python3
"""Poptavhsky – hlídač poptávek a nabídek pro VHS / OSVČ remote.

Projde veřejné stránky (Jobs.cz, Prace.cz, Freelancer.cz, freelancermap.de,
dasauge.de), vyfiltruje relevantní položky podle config.json a zapíše je do
docs/items.json (paměť) a docs/data.js (data pro webové rozhraní docs/index.html).

Použití:   python poptavhsky.py
Závislosti: pip install -r requirements.txt
"""
import json, re, sys, time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote_plus, urljoin

import requests
from bs4 import BeautifulSoup

HERE = Path(__file__).parent
DOCS = HERE / "docs"
DOCS.mkdir(exist_ok=True)
CFG = json.loads((HERE / "config.json").read_text(encoding="utf8"))
STORE = DOCS / "items.json"
REJ = DOCS / "rejected.json"
KEEP_DAYS = 30  # jak dlouho držet položku, která zmizela z webu
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36",
      "Accept-Language": "cs,de;q=0.8,en;q=0.7"}
REMOTE_RE = re.compile(r"z domova|z domu|na živnosť|home ?office|remote|na ičo|\bičo\b|freelanc|externí", re.I)
PARTIAL_RE = re.compile(r"teil-?home ?office|hybrid|částečně z domova|občas z domova", re.I)


def is_remote(text):
    return bool(REMOTE_RE.search(PARTIAL_RE.sub(" ", text)))


def get(url):
    try:
        r = requests.get(url, headers=UA, timeout=25)
        r.raise_for_status()
        time.sleep(1.0)  # buď k webům slušný
        return BeautifulSoup(r.text, "html.parser")
    except Exception as e:  # jeden spadlý zdroj nesmí shodit zbytek
        print(f"  ! {url}: {e}", file=sys.stderr)
        return None


def clean(t):
    return re.sub(r"\s+", " ", t or "").strip()


def snippet(title, text):
    """Detail bez opakování titulku na začátku."""
    return clean(clean(text).replace(title, " ", 1))[:260]


# ---------- zdroje ----------
def jobs_cz(q):
    s = get(f"https://www.jobs.cz/prace/?q%5B%5D={quote_plus(q)}")
    for a in (s.select("article.SearchResultCard") if s else []):
        link = a.select_one("a[data-link='jd-detail']")
        if link:
            t = clean(link.get_text())
            yield dict(source="Jobs.cz", title=t, url=link["href"].split("?")[0],
                       detail=snippet(t, a.get_text(" ")))


def prace_cz(q):
    s = get(f"https://www.prace.cz/hledat/?q={quote_plus(q)}")
    seen = set()
    for a in (s.select("a[href*='/nabidka/']") if s else []):
        href = urljoin("https://www.prace.cz", a["href"]).split("?")[0]
        t = clean(a.get_text())
        if href in seen or len(t) < 4:
            continue
        seen.add(href)
        box = a.find_parent("article") or a.find_parent("li") or a
        yield dict(source="Prace.cz", title=t, url=href, detail=snippet(t, box.get_text(" ")))


def freelancer_cz(cat):
    s = get(f"https://www.freelancer.cz/jobs/{cat}/")
    seen = set()
    for a in (s.select("a[href*='/projects/']") if s else []):
        href = urljoin("https://www.freelancer.cz", a["href"]).split("?")[0]
        t = clean(a.get_text())
        if href in seen or len(t) < 6 or "Zveřejnit" in t or href.count("/") < 5:
            continue
        seen.add(href)
        box = a.find_parent("div", class_=re.compile("JobSearchCard|card", re.I)) or a.parent
        yield dict(source="Freelancer.cz", title=t, url=href, detail=snippet(t, box.get_text(" ")))


def fl_info(url):
    """Z detailu zakázky na Freelancer.cz vytáhne zemi klienta, rozpočet a počet nabídek.
    Vrací dict, nebo None když se to nepodaří (pak položku raději nevyřazujeme)."""
    try:
        r = requests.get(url, headers=UA, timeout=25)
        r.raise_for_status()
        time.sleep(1.0)
        h = r.text
        i = h.find('"budget":{"min"')
        if i < 0:
            return None
        seg = h[i:i + 1500]
        pre = h[max(0, i - 3000):i]
        bmin, bmax = (float(x) for x in re.search(r'"budget":\{"min":([\d.]+),"max":([\d.]+)', seg).groups())
        code = re.search(r'"currencyDetails":\{[^}]*?"code":"(\w+)"', seg)
        rate = re.search(r'"currencyDetails":\{[^}]*?"exchangeRate":([\d.]+)', seg)
        cc = re.search(r'"client":\{.*?"country":"([^"]*)","countryCode":"(\w+)"', seg, re.S)
        bids = re.search(r'"bidCount":(\d+)', pre[-400:])
        hourly = bool(re.search(r'"type":"hourly"', pre[-3000:]))
        rate = float(rate.group(1)) if rate else 1.0
        return dict(country=cc.group(1) if cc else "", cc=cc.group(2).upper() if cc else "",
                    cur=code.group(1) if code else "", bmin=bmin, bmax=bmax,
                    usd_max=bmax * rate, bids=int(bids.group(1)) if bids else 0, hourly=hourly)
    except Exception as e:
        print(f"  ! detail {url}: {e}", file=sys.stderr)
        return None


def fl_ok(info, flt):
    """True = zakázka projde sítem (země, rozpočet, počet nabídek)."""
    allow = set(flt.get("countries_allow", []))
    if allow and info["cc"] and info["cc"] not in allow:
        return False
    if not info["hourly"] and info["usd_max"] < flt.get("min_budget_usd", 0):
        return False
    if info["bids"] > flt.get("max_bids", 10**9):
        return False
    return True


def freelancermap_de(path):
    # path: kategorie ("grafikdesign-und-kreativdienste") nebo hledání ("?query=video")
    sep = "" if path.startswith("?") else "/"
    s = get(f"https://www.freelancermap.de/projekte{sep}{path}")
    seen = set()
    for a in (s.select("a[href^='/projekt/']") if s else []):
        h = a["href"].split("?")[0]
        t = clean(a.get_text())
        if h in seen or len(t) < 6:
            continue
        seen.add(h)
        box = a.find_parent("div", class_="project-card") or a.parent
        yield dict(source="freelancermap.de", title=t,
                   url="https://www.freelancermap.de" + h, detail=snippet(t, box.get_text(" ")))


def webtrh_cz(path):
    # path: kategorie poptávek na Webtrh.cz, např. "poptavky-designu-fotografovani-a-videa"
    s = get(f"https://www.webtrh.cz/poptavky/{path}/")
    seen = set()
    for a in (s.select("a[href*='/poptavka/']") if s else []):
        href = a["href"].split("?")[0]
        t = clean(a.get_text())
        if href in seen or len(t) < 6:
            continue
        seen.add(href)
        title = clean(re.split(r"\s+(?:Redakční poptávka|Rozpočet:|Kategorie:)", t)[0])
        yield dict(source="Webtrh.cz", title=title, url=href, detail=snippet(title, t))


def shoptet_cz():
    # aktivní poptávky partnerského programu Shoptetu (všechny kategorie, stránkované)
    seen = set()
    for page in range(1, 6):
        suffix = "" if page == 1 else f"strana/{page}/"
        s = get(f"https://partneri.shoptet.cz/poptavky/{suffix}?filterby=active")
        new = 0
        for a in (s.select("a.request-thumbnail") if s else []):
            href = a["href"].split("?")[0]
            if href in seen:
                continue
            seen.add(href)
            new += 1
            title = clean((a.select_one(".request-thumbnail-title") or a).get_text())
            cats = clean((a.select_one(".request-thumbnail-meta li") or a).get_text())
            body = clean((a.select_one(".request-thumbnail-content") or a).get_text())
            yield dict(source="Shoptet.cz", title=title, url=href,
                       detail=clean(f"{cats}. {body}")[:260])
        if not new:
            break


def profesia_sk(q):
    s = get(f"https://www.profesia.sk/praca/?search_anywhere={quote_plus(q)}")
    for r in (s.select("li.list-row") if s else []):
        a = r.select_one("h2 a")
        if not a:
            continue
        t = clean(a.get_text())
        emp = r.select_one(".employer")
        loc = r.select_one(".job-location")
        sal = r.select_one(".label-group")
        detail = clean(" ".join(clean(x.get_text()) + "." for x in (emp, loc, sal) if x))
        yield dict(source="Profesia.sk", title=t,
                   url="https://www.profesia.sk" + a["href"].split("?")[0], detail=detail[:260])


def dasauge_de():
    s = get("https://dasauge.de/jobs")
    seen = set()
    for a in (s.select("a[href^='/jobs/']") if s else []):
        h = a["href"].split("?")[0]
        t = clean(a.get_text())
        if h in seen or h in ("/jobs/faq", "/jobs/feed") or len(t) < 6:
            continue
        seen.add(h)
        box = a.find_parent("div", class_="group") or a.find_parent("article") or a.parent
        yield dict(source="dasauge.de", title=t, url="https://dasauge.de" + h,
                   detail=snippet(t, box.get_text(" ")))


# ---------- strukturované údaje ----------
SALARY_RE = re.compile(r"\d[\d\s\u00a0\u200d\u200b–\-]*\d\s*(?:Kč|€|EUR|CZK)(?:\s*/\s*(?:měsíc|hodinu|hodina|h))?")
LABEL_RE = {
    "location": re.compile(r"Lokalita\s*:\s*(.+?)\s+(?=Název firmy|Typ úvazku|Plat\b|$)"),
    "company": re.compile(r"Název firmy\s*:\s*(.+?)\s+(?=Typ úvazku|Plat\b|\d+ hodnocení|$)"),
}


def extract_fields(detail):
    """Vytáhne z textu karty lokalitu, firmu a plat (co jde)."""
    out = {}
    for key, rx in LABEL_RE.items():
        m = rx.search(detail + " ")
        if m:
            out[key] = clean(m.group(1))
    m = SALARY_RE.search(re.sub(r"[\u200d\u200b]", "", detail))
    if m:
        out["salary"] = clean(m.group(0))
    return out


# ---------- filtr a skóre ----------
REQUEST_SOURCES = {"Webtrh.cz", "Shoptet.cz", "Freelancer.cz"}  # poptávky, ne pracovní inzeráty


def has_word(w, text):
    """Krátké výrazy (do 3 znaků: 3d, seo, ui, sap…) jen jako celé slovo, delší jako podřetězec."""
    w = w.strip()
    if len(w) <= 3:
        return re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", text) is not None
    return w in text


def evaluate(item, prof):
    """Vrátí skóre (0 = nezajímavé)."""
    title, text = item["title"].lower(), (item["title"] + " " + item["detail"]).lower()
    if any(has_word(w.lower(), text) for w in prof.get("exclude", []) + CFG.get("global_exclude", [])):
        return 0
    # musí jít o tvůrčí obor: u inzerátů v titulku, u poptávek kdekoliv v textu
    terms = CFG.get("relevant_terms", [])
    if terms:
        where = text if item["source"] in REQUEST_SOURCES else title
        if not any(has_word(w.lower(), where) for w in terms):
            return 0
    score = 0
    for w in prof["include"]:
        w = w.lower()
        if has_word(w, title):
            score += 3
        elif has_word(w, text):
            score += 1
    if score and is_remote(text):
        score += 2
    return score


def fmt_budget(i):
    if not i:
        return ""
    unit = " / h" if i["hourly"] else ""
    return f"{i['bmin']:g}–{i['bmax']:g} {i['cur']}{unit} (~${i['usd_max']:.0f})"


def main():
    today = datetime.now().strftime("%Y-%m-%d")
    store = json.loads(STORE.read_text(encoding="utf8")) if STORE.exists() else {}
    rejected = json.loads(REJ.read_text(encoding="utf8")) if REJ.exists() else {}
    flt = CFG.get("freelancer_filter", {})
    fetched = 0
    # uložené položky, které už nesplňují pravidla relevance, zahodíme
    for u in list(store):
        ok = [p for p in store[u]["profiles"] if p in CFG["profiles"] and evaluate(store[u], CFG["profiles"][p])]
        if ok:
            store[u]["profiles"] = ok
        else:
            del store[u]
    if flt:  # starší záznamy z Freelancer.cz, které neprošly kontrolou detailu, zahodíme
        store = {u: r for u, r in store.items() if r["source"] != "Freelancer.cz" or r.get("checked")}

    for name, prof in CFG["profiles"].items():
        print(f"== {name}")
        items = []
        for q in prof.get("job_queries", []):
            items += list(jobs_cz(q)) + list(prace_cz(q))
        if prof.get("profesia_sk"):
            for q in prof.get("job_queries", []):
                items += list(profesia_sk(q))
        for cat in prof.get("freelancer_categories", []):
            items += list(freelancer_cz(cat))
        for path in prof.get("freelancermap_de", []):
            items += list(freelancermap_de(path))
        for q in prof.get("freelancermap_queries", []):
            items += list(freelancermap_de("?query=" + quote_plus(q)))
        for path in prof.get("webtrh_cz", []):
            items += list(webtrh_cz(path))
        if prof.get("shoptet_cz"):
            items += list(shoptet_cz())
        if prof.get("dasauge"):
            items += list(dasauge_de())
        for it in items:
            sc = evaluate(it, prof)
            if not sc:
                continue
            rec = store.get(it["url"])
            info = None
            if it["source"] == "Freelancer.cz" and flt and (not rec or not rec.get("checked")):
                if it["url"] in rejected:
                    continue
                if fetched < flt.get("max_detail_fetches", 120):
                    fetched += 1
                    info = fl_info(it["url"])
                    if info and not fl_ok(info, flt):
                        rejected[it["url"]] = today
                        store.pop(it["url"], None)
                        continue
            if rec:  # už známe – jen obnovíme
                rec.update(last_seen=today, score=max(rec["score"], sc), **extract_fields(it["detail"]))
                if info:
                    rec.update(country=info["country"], budget=fmt_budget(info), checked=True)
                if name not in rec["profiles"]:
                    rec["profiles"].append(name)
            else:
                store[it["url"]] = dict(
                    url=it["url"], title=it["title"], source=it["source"], detail=it["detail"],
                    profiles=[name], score=sc, first_seen=today, last_seen=today,
                    remote=is_remote(it["title"] + " " + it["detail"]),
                    country=info["country"] if info else "", budget=fmt_budget(info) if info else "",
                    checked=bool(info), **extract_fields(it["detail"]))

    limit = (datetime.now() - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    store = {u: r for u, r in store.items() if r["last_seen"] >= limit}
    rlimit = (datetime.now() - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    REJ.write_text(json.dumps({u: d for u, d in rejected.items() if d >= rlimit}), encoding="utf8")
    STORE.write_text(json.dumps(store, ensure_ascii=False, indent=1), encoding="utf8")

    out = dict(updated=datetime.now().strftime("%Y-%m-%d %H:%M"),
               profiles=list(CFG["profiles"]), items=list(store.values()))
    (DOCS / "data.js").write_text("window.POPTAVHSKY = " + json.dumps(out, ensure_ascii=False) + ";",
                                  encoding="utf8")
    new = sum(1 for r in store.values() if r["first_seen"] == today)
    print(f"Celkem {len(store)} položek, dnes nových: {new}.")


if __name__ == "__main__":
    main()
