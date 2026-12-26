#!/usr/bin/env python3
"""Finance Career Hub - daily research run.

1. Reads permitted public sources: RSS feeds, Telegram public previews, Google News RSS,
   Eventbrite public event pages (JSON-LD).
2. Filters for finance relevance, extracts location/deadline/funding facts, verifies each
   link with a real HTTP request, removes duplicates.
3. Merges the hand-verified records in research/curated.json.
4. Writes data.json and data.js (the file the app loads) plus research/last-run.json.

No login walls, CAPTCHAs, paywalls or blocked platforms are bypassed.
Run: python3 research/run.py
"""
import urllib.request, re, json, os, hashlib, html, datetime
import xml.etree.ElementTree as ET

UA = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36',
      'Accept-Language': 'en,ar;q=0.8'}
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE) if os.path.basename(HERE) == 'research' else HERE
CURATED = os.path.join(HERE, 'curated.json') if os.path.exists(os.path.join(HERE, 'curated.json')) else os.path.join(ROOT, 'curated.json')
NOW = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
NOW_ISO = NOW.isoformat()

SOURCES = [
  ("careergypt", "CareerGypt", "https://www.careergypt.com/feeds/posts/default?alt=rss&max-results=40", "rss", "Egypt jobs, internships, courses (Blogger feed)"),
  ("tadrebk", "Tadrebk", "https://www.tadrebk.com/feeds/posts/default?alt=rss&max-results=40", "rss", "Egypt internships and training (Blogger feed)"),
  ("egyincs", "Egyincs (Telegram)", "https://t.me/s/egyincs", "telegram", "Public Telegram preview of internships/opportunities"),
  ("egyterns", "EgyTerns (Telegram)", "https://t.me/s/egyterns", "telegram", "Public Telegram preview of internships"),
  ("opportunitydesk", "Opportunity Desk", "https://opportunitydesk.org/feed/", "rss", "Scholarships, fellowships, conferences"),
  ("opportunitiesforafricans", "Opportunities For Africans", "https://www.opportunitiesforafricans.com/feed/", "rss", "Scholarships and programs open to Africans"),
  ("opportunitiescircle", "Opportunities Circle", "https://opportunitiescircle.com/feed/", "rss", "Fully funded scholarships and fellowships"),
  ("opportunitiescorners", "Opportunities Corners", "https://opportunitiescorners.com/feed/", "rss", "Scholarships and internships"),
  ("scholars4dev", "Scholars4Dev", "https://www.scholars4dev.com/feed/", "rss", "International scholarships for developing countries"),
  ("gnews_scholarships", "Google News RSS - funded scholarships", "https://news.google.com/rss/search?q=(scholarship+OR+fellowship)+%22fully+funded%22+Egyptians+when:30d&hl=en-US&gl=US&ceid=US:en", "rss", "News index of funded programs open to Egyptians"),
  ("gnews_events", "Google News RSS - finance events", "https://news.google.com/rss/search?q=(finance+OR+banking+OR+investment)+(workshop+OR+event+OR+conference)+Egypt+when:30d&hl=en-US&gl=US&ceid=US:en", "rss", "News index of finance events in Egypt"),
]
EVENTBRITE = ["https://www.eventbrite.com/d/egypt--alexandria/business/",
              "https://www.eventbrite.com/d/egypt--alexandria/all-events/",
              "https://www.eventbrite.com/d/online/finance/"]

FINANCE_KW = ["finance","financial","accounting","accountant","banking","bank","investment","audit","treasury","fp&a","fpa",
  "valuation","credit","analyst","analysis","bookkeeping","tax","مالية","مالي","محاسب","محاسبة","بنك","استثمار","تدقيق","تحليل","تمويل","ميزانية"]
SENIOR_KW = ["senior","lead","head of","manager","director","chief","principal","مدير","رئيس قسم"]
EGYPT_KW = ["egypt","cairo","alexandria","giza","مصر","القاهرة","الإسكندرية","الاسكندرية","الجيزة"]
REMOTE_KW = ["remote","work from home","wfh","عن بعد","من المنزل","أونلاين","اونلاين"]
SCHOL_KW = ["scholarship","fellowship","fully funded","tuition","bursary","exchange program","summer school","منحة","منح","زمالة","ممولة"]
EVENT_KW = ["event","workshop","conference","summit","webinar","bootcamp","course","meetup","forum","فعالية","ورشة","مؤتمر","تدريب","دورة","ندوة"]
EV_KEEP = ["financial plan","financial planning","fp&a","finance","budgeting","accounting","investment","economic","market outlook","funding"]
EV_DROP = ["aged care","theatre","retirement","nonprofit"]

def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read().decode('utf-8', 'ignore')

def clean(t):
    if not t: return ""
    t = re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>', ' ', t)
    t = re.sub(r'(?s)<[^>]+>', ' ', t)
    return re.sub(r'\s+', ' ', html.unescape(t)).strip()

def has(text, kws):
    low = text.lower()
    return any(k.lower() in low for k in kws)

def parse_rss(xml):
    out = []
    try:
        root = ET.fromstring(xml.encode('utf-8'))
    except Exception:
        return out
    for it in root.iter():
        if it.tag.split('}')[-1] not in ('item', 'entry'):
            continue
        rec = {"title": "", "link": "", "date": "", "body": ""}
        for ch in it:
            ct = ch.tag.split('}')[-1]
            if ct == 'title': rec["title"] = clean(ch.text or "")
            elif ct == 'link': rec["link"] = (ch.text or "").strip() or ch.attrib.get('href', '')
            elif ct in ('pubDate', 'published', 'updated', 'date'): rec["date"] = (ch.text or '').strip()
            elif ct in ('description', 'summary', 'content', 'encoded'): rec["body"] = ch.text or ''
        rec["body"] = clean(rec["body"])[:4000]
        if rec["title"] and rec["link"]:
            out.append(rec)
    return out

def parse_telegram(htm):
    out = []
    for m in re.finditer(r'(?s)<div class="tgme_widget_message_wrap.*?</div>\s*</div>\s*</div>', htm):
        blk = m.group(0)
        txt = clean(blk)
        lm = re.search(r'data-post="([^"]+)"', blk)
        if not txt or not lm: continue
        dm = re.search(r'datetime="([^"]+)"', blk)
        out.append({"title": txt[:180], "link": "https://t.me/" + lm.group(1), "date": dm.group(1) if dm else "", "body": txt[:3000]})
    return out

MONTHS = {m: i + 1 for i, m in enumerate(["january","february","march","april","may","june","july","august","september","october","november","december"])}
def pick_deadline(text):
    found = []
    for m in re.finditer(r'(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})', text, re.I):
        try: found.append(datetime.date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1))))
        except Exception: pass
    for m in re.finditer(r'(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),?\s+(\d{4})', text, re.I):
        try: found.append(datetime.date(int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2))))
        except Exception: pass
    for m in re.finditer(r'(\d{4})-(\d{2})-(\d{2})', text):
        try: found.append(datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
        except Exception: pass
    future = [d for d in found if d >= NOW.date()]
    return min(future).isoformat() if future else None

def location_of(text):
    low = text.lower()
    if has(low, REMOTE_KW): return "Remote", "remote"
    if "alexandria" in low or "الإسكندرية" in low or "الاسكندرية" in low: return "Alexandria, Egypt", "alexandria"
    if "cairo" in low or "القاهرة" in low or "giza" in low or "الجيزة" in low: return "Cairo / Giza, Egypt", "cairo"
    if has(low, EGYPT_KW): return "Egypt", "egypt"
    return "Not stated", "unknown"

FUND_PATTERNS = [
  (r'fully funded|full funding|all expenses (?:are )?covered', "1"),
  (r'(?:tuition|participation) fees? (?:are )?(?:covered|waived|free)|fee waiver', "3"),
  (r'partial(?:ly)? (?:funded|scholarship)|partial funding', "4"),
]
def funding_of(text):
    low = text.lower()
    for pat, cls in FUND_PATTERNS:
        m = re.search(pat, low)
        if m:
            return cls, text[max(0, m.start() - 120):m.end() + 160].strip()
    if re.search(r'air ?fare|accommodation|stipend|tuition', low):
        return "5", "Mentions some costs but no official statement that all necessary costs are covered."
    return "5", "No funding statement found in the source text."

def classify(text):
    t = text.lower()
    if has(t, SCHOL_KW) and not has(t, ["job vacancy", "وظيفة"]): return "scholarship"
    if has(t, EVENT_KW) and not has(t, ["vacancy", "hiring", "توظيف"]): return "event"
    return "job"

def slug(s):
    return (re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-') or "item")[:60]

def verify(url):
    try:
        st, _ = fetch(url, timeout=20)
        return st == 200, st
    except Exception as e:
        return False, str(e)[:80]

def collect():
    sources_status, log, raw = [], [], []
    for sid, name, url, kind, hint in SOURCES:
        entry = {"id": sid, "name": name, "url": url, "hint": hint, "status": "failed", "http": None,
                 "items": 0, "error": None, "checked_at": NOW_ISO}
        try:
            st, body = fetch(url)
            entry["http"] = st
            items = parse_rss(body) if kind == "rss" else parse_telegram(body)
            entry["items"] = len(items)
            entry["status"] = "ok"
            for it in items: raw.append((name, it))
        except Exception as e:
            entry["error"] = "%s: %s" % (type(e).__name__, str(e)[:120])
        sources_status.append(entry)
        log.append({"run_at": NOW_ISO, "source": sid, "status": entry["status"], "items": entry["items"], "error": entry["error"]})
        print("[%s] %s: %d items %s" % (entry["status"], sid, entry["items"], entry["error"] or ""))

    records, seen_url, seen_title = [], set(), set()
    for sname, it in raw:
        blob = it["title"] + " " + it["body"]
        if not has(blob, FINANCE_KW): continue
        cat = classify(blob)
        if cat == "job" and has(it["title"].lower(), SENIOR_KW): continue
        canon = re.sub(r'[?#].*$', '', it["link"])
        key_t = re.sub(r'[^a-z0-9\u0600-\u06FF ]', '', it["title"].lower())[:70]
        if canon in seen_url or key_t in seen_title: continue
        seen_url.add(canon); seen_title.add(key_t)
        loc, lk = location_of(blob)
        ok, vinfo = verify(it["link"])
        fclass, fev = funding_of(blob)
        records.append({"id": slug(it["title"]) + "-" + hashlib.md5(canon.encode()).hexdigest()[:6], "type": cat,
            "title": it["title"], "org": sname, "location": loc, "location_key": lk, "deadline": pick_deadline(blob),
            "apply_url": it["link"], "source_name": sname, "source_url": it["link"], "verified_at": NOW_ISO,
            "verification": "link_check_only", "status": "unknown", "url_ok": ok, "verify_info": vinfo,
            "summary": it["body"][:300], "funding_class": fclass, "funding_evidence": fev,
            "skills": [k for k in ["excel","financial modeling","valuation","accounting","ifrs","python","sql","power bi","sap","audit","tax","budgeting","forecasting","cfa","analysis","reporting"] if k in blob.lower()],
            "experience": "Entry level / student" if re.search(r'intern|student|fresh|graduate|entry|تدريب|طالب|خريج', blob, re.I) else "Not stated"})

    events = []
    for u in EVENTBRITE:
        try:
            st, body = fetch(u)
        except Exception as e:
            log.append({"run_at": NOW_ISO, "source": "eventbrite", "status": "failed", "items": 0, "error": str(e)[:120]})
            continue
        for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', body, re.S):
            try: d = json.loads(m.group(1))
            except Exception: continue
            if not (isinstance(d, dict) and d.get('@type') == 'ItemList'): continue
            for item in d.get('itemListElement', []):
                ev = item.get('item', {})
                if ev.get('@type') != 'Event': continue
                t = (ev.get('name') or '').lower()
                if not any(k in t for k in EV_KEEP) or any(k in t for k in EV_DROP): continue
                loc = (ev.get('location') or {}).get('address', {}) or {}
                events.append({"id": "eb-" + re.sub(r'[^a-z0-9]+', '-', t)[:40], "type": "event",
                    "title": ev.get('name'), "org": (ev.get('location') or {}).get('name') or "Eventbrite organiser",
                    "location": loc.get('addressLocality') or "Online",
                    "location_key": "international" if loc.get('addressLocality') else "remote",
                    "mode": "On-site" if loc.get('addressLocality') else "Online",
                    "start": (ev.get('startDate') or '')[:10], "end": (ev.get('endDate') or '')[:10],
                    "fee": "See registration page", "deadline": None,
                    "eligibility": "Open registration on Eventbrite; check the event page for audience and fee.",
                    "description": clean(ev.get('description') or '')[:400],
                    "apply_url": ev.get('url'), "source_name": "Eventbrite", "source_url": ev.get('url'),
                    "verified_at": NOW_ISO, "verification": "source_page", "status": "open"})
    seen = set(); events = [e for e in events if e.get('apply_url') and not (e['apply_url'] in seen or seen.add(e['apply_url']))]
    return records, events, sources_status, log

def main():
    records, events, sources_status, log = collect()
    curated = json.load(open(CURATED, encoding='utf-8'))
    jobs = curated['jobs']; sch = curated['scholarships']; curated_events = curated.get('events', [])
    curated_urls = set(r.get('source_url') for r in jobs + sch)
    discovered = [r for r in records if r['url_ok'] and r['source_url'] not in curated_urls and 'Google News' not in r['source_name']][:60]
    data = {"meta": {"generated_at": NOW_ISO, "curated_at": "2026-12-27T01:45:00+02:00",
            "generator": "Finance Career Hub research pipeline v1", "sources_count": len(SOURCES),
            "curated_count": len(jobs) + len(sch) + len(events), "discovered_count": len(discovered)},
            "opportunities": jobs, "events": curated_events + events, "scholarships": sch, "discovered": discovered,
            "sources": sources_status, "research_log": log}
    json.dump(data, open(os.path.join(ROOT, 'data.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    with open(os.path.join(ROOT, 'data.js'), 'w', encoding='utf-8') as f:
        f.write("window.FCH_DATA=" + json.dumps(data, ensure_ascii=False, separators=(',', ':')) + ";\n")
    json.dump({"run_at": NOW_ISO, "sources_ok": sum(1 for s in sources_status if s['status'] == 'ok'),
               "sources_total": len(sources_status), "curated": len(jobs) + len(sch) + len(events),
               "discovered": len(discovered)}, open(os.path.join(HERE, 'last-run.json'), 'w'), indent=1)
    print("done: curated=%d events=%d discovered=%d" % (len(jobs) + len(sch), len(events), len(discovered)))

if __name__ == '__main__':
    main()
