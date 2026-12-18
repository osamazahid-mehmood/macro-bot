import os, re, json, time, html, datetime as dt
import requests
from zoneinfo import ZoneInfo

TG_TOKEN = os.environ["TG_TOKEN"]; TG_CHAT = os.environ["TG_CHAT"]
TZ = ZoneInfo(os.environ.get("TZ_NAME", "Asia/Riyadh"))
COUNTRIES = os.environ.get("COUNTRIES", "USD").split(",")
IMPACTS = {"High", "Medium"}
STATE_FILE = "state.json"
FEEDS = ["https://www.fxstreet.com/rss/news", "https://www.coindesk.com/arc/outboundfeeds/rss/"]
CAL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
KEYWORDS = ["fed", "fomc", "powell", "cpi", "inflation", "ppi", "payroll", "nfp", "jobs", "unemployment", "rate cut", "rate hike",
            "interest rate", "treasury", "dollar", "dxy", "gold", "xau", "bitcoin", "btc", "etf", "sec ", "tariff", "gdp", "war", "sanction"]

state = json.load(open(STATE_FILE)) if os.path.exists(STATE_FILE) else {"sent": [], "news": []}
def save(): json.dump({"sent": state["sent"][-800:], "news": state["news"][-800:]}, open(STATE_FILE, "w"))

def tg(text):
    requests.post(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                  json={"chat_id": TG_CHAT, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}, timeout=20)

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

def run_events():
    for x in calendar():
        now = dt.datetime.now(dt.timezone.utc)
        d = (x["t"] - now).total_seconds() / 60
        if 0 < d <= 10 and f'p10|{x["id"]}' not in state["sent"]:
            tg(f'{icon(x["impact"])} <b>{e(x["title"])}</b> in ~{max(1,int(d))} min ({local(x["t"])})\n{nums(x)}')
            state["sent"] += [f'p10|{x["id"]}', f'p60|{x["id"]}']; save()
        elif 10 < d <= 62 and f'p60|{x["id"]}' not in state["sent"]:
            tg(f'{icon(x["impact"])} <b>{e(x["title"])}</b> in ~{int(d)} min ({local(x["t"])})\n{nums(x)}')
            state["sent"].append(f'p60|{x["id"]}'); save()
        now = dt.datetime.now(dt.timezone.utc); s = (x["t"] - now).total_seconds()
        if 0 < s <= 540 and f'rel|{x["id"]}' not in state["sent"]:
            time.sleep(s)  # wait so the alert lands at release time
            now = dt.datetime.now(dt.timezone.utc)
        if -20 <= (x["t"] - now).total_seconds() / 60 <= 0 and f'rel|{x["id"]}' not in state["sent"]:
            tg(f'{icon(x["impact"])} <b>{e(x["title"])} IS OUT NOW</b>\n{nums(x)}\nCheck the actual number: forexfactory.com/calendar')
            state["sent"].append(f'rel|{x["id"]}'); save()

def run_news():
    items = []
    for f in FEEDS:
        try:
            txt = requests.get(f, timeout=20, headers={"User-Agent": "Mozilla/5.0"}).text
            for it in re.findall(r"<item>(.*?)</item>", txt, re.S)[:20]:
                g = lambda t: html.unescape(re.sub(r"<!\[CDATA\[|\]\]>|<[^>]+>", "", (re.search(f"<{t}>(.*?)</{t}>", it, re.S) or [0, ""])[1])).strip()
                items.append({"title": g("title"), "link": g("link")})
        except Exception as ex: print("feed fail", f, ex)
    new = [i for i in items if i["link"] and i["link"] not in state["news"]]
    first_run = not state["news"]
    state["news"] += [i["link"] for i in new]; save()
    if first_run: return
    hits = [i for i in new if any(k in i["title"].lower() for k in KEYWORDS)][:5]
    for i in hits:
        tg(f'📰 <b>{e(i["title"])}</b>\n<a href="{e(i["link"])}">read</a>')

if __name__ == "__main__":
    if os.environ.get("TEST"): tg("✅ Macro bot connected."); raise SystemExit
    run_news(); run_events()
