import os, re, json, time, html, datetime as dt
import requests
from zoneinfo import ZoneInfo

TG_TOKEN = os.environ["TG_TOKEN"]; TG_CHAT = os.environ["TG_CHAT"]
GKEY = os.environ.get("GEMINI_API_KEY", "")
MODEL = os.environ.get("GEMINI_MODEL", "gemini-flash-latest")
TZ = ZoneInfo(os.environ.get("TZ_NAME", "Asia/Riyadh"))
COUNTRIES = os.environ.get("COUNTRIES", "USD").split(",")
IMPACTS = {"High", "Medium"}
STATE_FILE = "state.json"
FEEDS = ["https://www.financialjuice.com/feed.ashx?xy=rss", "https://www.fxstreet.com/rss/news",
         "https://www.coindesk.com/arc/outboundfeeds/rss/", "https://feeds.marketwatch.com/marketwatch/topstories",
         "https://www.investing.com/rss/news.rss"]
CAL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
KEYWORDS = ["fed", "fomc", "powell", "cpi", "inflation", "ppi", "payroll", "nfp", "jobs", "unemployment", "rate cut", "rate hike",
            "interest rate", "treasury", "dollar", "dxy", "gold", "xau", "bitcoin", "btc", "etf", "sec ", "tariff", "gdp", "war", "sanction"]
HIGH_KEYWORDS = ["fomc", "powell", "fed chair", "rate decision", "rate cut", "rate hike", "cpi", "nfp", "payroll", "war", "sanction", "tariff", "etf", "sec ", "hack", "ban"]
TIERS = [240, 60, 30, 10, 2]
STYLE = ("Write for a busy trader with no finance jargon: plain English, short sentences. "
         "Explain the effect on XAU (gold) and BTC separately: bullish, bearish or neutral, with a one-line reason each.")

state = json.load(open(STATE_FILE)) if os.path.exists(STATE_FILE) else {"sent": [], "news": []}
state.setdefault("seeded", [])
def save(): json.dump({"sent": state["sent"][-800:], "news": state["news"][-1500:], "seeded": state["seeded"]}, open(STATE_FILE, "w"))

def tg(text):
    requests.post(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                  json={"chat_id": TG_CHAT, "text": text[:4000], "parse_mode": "HTML", "disable_web_page_preview": True}, timeout=20)

def gemini(prompt, search=False):
    if not GKEY: return {}
    body = {"contents": [{"parts": [{"text": prompt}]}]}
    if search: body["tools"] = [{"google_search": {}}]
    for model in [MODEL, "gemini-3.8-flash", "gemini-3.5-flash-lite"]:
        for attempt in range(3):
            try:
                r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                  headers={"x-goog-api-key": GKEY}, json=body, timeout=90)
                if r.status_code in (429, 500, 503):
                    time.sleep(5 * (attempt + 1)); continue
                if r.status_code == 404: break
                r.raise_for_status()
                text = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"])
                m = re.search(r"\{.*\}", text, re.S)
                return json.loads(m.group(0)) if m else {}
            except Exception as ex:
                print("gemini fail:", model, ex); break
    return {}

def e(s): return html.escape(str(s))
def local(t): return t.astimezone(TZ).strftime("%a %H:%M")
def icon(i): return "🔴" if i == "High" else "🟠"
def nums(x): return f'Forecast: {e(x.get("forecast") or "-")} | Previous: {e(x.get("previous") or "-")}'

def calendar():
    evs = requests.get(CAL, timeout=30, headers={"User-Agent": "Mozilla/5.0"}).json()
    out = []
    for x in evs:
        if x["impact"] in IMPACTS and x["country"] in COUNTRIES:
            x["t"] = dt.datetime.fromisoformat(x["date"]).astimezone(dt.timezone.utc)
            x["id"] = f'{x["title"]}|{x["date"]}|{x["country"]}'
            out.append(x)
    return sorted(out, key=lambda v: v["t"])

def run_daily():
    nl = dt.datetime.now(TZ); key = f"daily|{nl.date()}"
    if nl.hour < 8 or key in state["sent"]: return
    state["sent"].append(key); save()
    if nl.weekday() >= 5: return
    now = dt.datetime.now(dt.timezone.utc)
    today = [x for x in calendar() if x["t"].astimezone(TZ).date() == nl.date() and x["t"] >= now]
    if not today:
        tg("📅 <b>Day plan</b>\nNo High/Medium USD events today. Quiet calendar, so price likely follows news and technicals."); return
    lines = "\n".join(f'- {x["title"]} at {local(x["t"])[-5:]} ({x["impact"]}), forecast {x.get("forecast") or "n/a"}, previous {x.get("previous") or "n/a"}' for x in today)
    r = gemini(f"Today's US economic events (times in {TZ.key}):\n{lines}\n\nWrite a morning plan for a gold/BTC trader. {STYLE} "
               'Return JSON: {"overview":"2 sentences: what kind of day to expect","notes":["one short line per event, same order: what it is and what result is bullish/bearish for XAU/BTC"],"bias":"1 line: overall XAU and BTC stance today"}')
    notes = r.get("notes", [])
    out = ["📅 <b>Day plan</b>"]
    if r.get("overview"): out.append(e(r["overview"]))
    out.append("")
    for n, x in enumerate(today):
        out.append(f'{icon(x["impact"])} <b>{local(x["t"])[-5:]} {e(x["title"])}</b>\n{nums(x)}')
        if n < len(notes): out.append(f'↳ {e(notes[n])}')
    if r.get("bias"): out.append(f'\n🎯 {e(r["bias"])}')
    tg("\n".join(out))

def release(x):
    base = (f'Find the ACTUAL released figure for "{x["title"]}" ({x["country"]}) published today around {x["t"].isoformat()}. '
            f'Forecast was {x.get("forecast")}, previous {x.get("previous")}. If it is not published yet, set actual to null. Never guess. {STYLE} '
            'Return JSON: {"actual":"...","verdict":"beat/miss/in line","summary":"2 sentences max","xau":"...","btc":"..."}')
    for n in range(4):
        r = gemini(base, True)
        if r.get("actual"):
            tg(f'{icon(x["impact"])} <b>{e(x["title"])} IS OUT</b>\nActual: <b>{e(r["actual"])}</b> | {nums(x)} ({e(r.get("verdict",""))})\n\n'
               f'{e(r.get("summary",""))}\n\n🥇 XAU: {e(r.get("xau",""))}\n₿ BTC: {e(r.get("btc",""))}')
            return
        if not GKEY: break
        time.sleep(45)
    tg(f'{icon(x["impact"])} <b>{e(x["title"])} IS OUT NOW</b>\n{nums(x)}\nCouldn\'t fetch the actual yet: forexfactory.com/calendar')

def run_events():
    for x in calendar():
        now = dt.datetime.now(dt.timezone.utc)
        d = (x["t"] - now).total_seconds() / 60
        if d > 0:
            due = [t for t in TIERS if d <= t]
            if due:
                cur = min(due)
                if f'p{cur}|{x["id"]}' not in state["sent"]:
                    msg = f'{icon(x["impact"])} <b>{e(x["title"])}</b> in ~{max(1,int(d))} min ({local(x["t"])})\n{nums(x)}'
                    if cur == 60:
                        a = gemini(f'Economic event: {x["title"]} ({x["country"]}). Forecast {x.get("forecast")}, previous {x.get("previous")}. {STYLE} '
                                   'Return JSON: {"what":"1 sentence: what this data is","watch":"1-2 sentences: what result is bullish vs bearish for XAU and BTC"}')
                        if a: msg += f'\n\n{e(a.get("what",""))}\n👀 {e(a.get("watch",""))}'
                    tg(msg)
                    state["sent"] += [f'p{t}|{x["id"]}' for t in TIERS if t >= cur]; save()
        now = dt.datetime.now(dt.timezone.utc); s = (x["t"] - now).total_seconds()
        if 0 < s <= 540 and f'rel|{x["id"]}' not in state["sent"]:
            time.sleep(s)
            now = dt.datetime.now(dt.timezone.utc)
        if -20 <= (x["t"] - now).total_seconds() / 60 <= 0 and f'rel|{x["id"]}' not in state["sent"]:
            state["sent"].append(f'rel|{x["id"]}'); save()
            release(x)

def run_news():
    items = []
    for f in FEEDS:
        got = []
        try:
            txt = requests.get(f, timeout=20, headers={"User-Agent": "Mozilla/5.0"}).text
            for it in re.findall(r"<item>(.*?)</item>", txt, re.S)[:40]:
                g = lambda t: html.unescape(re.sub(r"<!\[CDATA\[|\]\]>|<[^>]+>", "", (re.search(f"<{t}>(.*?)</{t}>", it, re.S) or [0, ""])[1])).strip()
                got.append({"title": re.sub(r"^FinancialJuice:\s*", "", g("title")), "link": g("link") or g("guid")})
        except Exception as ex:
            print("feed fail", f, ex); continue
        if f not in state["seeded"]:
            state["seeded"].append(f); state["news"] += [i["link"] for i in got]; continue
        items += got
    seen, new = set(), []
    for i in items:
        if i["link"] and i["link"] not in state["news"] and i["link"] not in seen:
            seen.add(i["link"]); new.append(i)
    state["news"] += [i["link"] for i in new]; save()
    new = new[:60]
    if not new: return
    r = gemini("You filter market news for a gold (XAU) and Bitcoin trader. From the numbered headlines pick at most 5 that are HIGH impact only, meaning big enough to move gold or Bitcoin within minutes or hours: "
               "central bank speakers and decisions, inflation/jobs/growth data, rates, the US dollar, geopolitics or war, tariffs or sanctions, "
               "major crypto regulation/ETF/exchange news, big oil or bond-yield moves. Skip anything medium or low impact, opinion, duplicates (keep one), small-company news and minor items. When in doubt, skip it. "
               'Return JSON: {"picks":[{"i":index,"impact":"High|Medium"}]} (empty list if nothing is high impact)\n'
               + "\n".join(f'{n}. {i["title"]}' for n, i in enumerate(new)))
    if "picks" not in r:   # Gemini failed: fall back to keyword filter
        for i in [i for i in new if any(k in i["title"].lower() for k in HIGH_KEYWORDS)][:3]:
            tg(f'📰 <b>{e(i["title"])}</b>\n<a href="{e(i["link"])}">read</a>')
        return
    chosen = []
    for p in r["picks"][:5]:
        if p.get("impact") != "High": continue
        try: chosen.append((new[p["i"]], "High"))
        except Exception: pass
    if not chosen: return
    p2 = (f"For each headline, explain it for a busy trader who has 2 minutes. {STYLE} Use web search for context if needed. "
          'Return JSON: {"items":[{"i":position,"summary":"3-4 short sentences: what happened, why it matters, what to watch next","xau":"1-2 sentences","btc":"1-2 sentences"}]}\n'
          + "\n".join(f'{n}. {i["title"]}' for n, (i, _) in enumerate(chosen)))
    s2 = gemini(p2, True)
    if not s2.get("items"): s2 = gemini(p2)   # retry without Google Search
    by = {k.get("i"): k for k in s2.get("items", []) if isinstance(k, dict)}
    for n, (i, imp) in enumerate(chosen):
        k = by.get(n)
        if k:
            tg(f'{icon(imp)} <b>{e(i["title"])}</b>\n{e(k.get("summary",""))}\n\n🥇 XAU: {e(k.get("xau",""))}\n₿ BTC: {e(k.get("btc",""))}\n<a href="{e(i["link"])}">source</a>')
        else:
            tg(f'{icon(imp)} <b>{e(i["title"])}</b>\n<a href="{e(i["link"])}">read</a>')

if __name__ == "__main__":
    if os.environ.get("TEST"):
        tg("✅ Macro bot connected." + (" Gemini key found." if GKEY else " No Gemini key (plain mode)."))
        if GKEY: tg("🧪 Gemini test: " + str(gemini('Return JSON: {"ok":"yes"}')))
        raise SystemExit
    run_news(); run_daily(); run_events()
