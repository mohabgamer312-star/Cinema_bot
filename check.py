import requests, json, os, re, sys
from datetime import date
from urllib.parse import urljoin, urlparse, parse_qs
from bs4 import BeautifulSoup

BASE = "https://egy.voxcinemas.com"
PAGES = [f"{BASE}/movies/whatson", f"{BASE}/movies/comingsoon", BASE]
KEYWORD = "doomsday"
TOKEN = os.environ["TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
FILE = "seen.json"
HEADERS = {"User-Agent": "Mozilla/5.0"}

MONTHS = {m: i for i, m in enumerate(
    ["jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"], 1)}


def get_soup(url):
    r = requests.get(url, timeout=20, headers=HEADERS)
    r.raise_for_status()
    return BeautifulSoup(r.text, "html.parser")


def notify(text):
    requests.get(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                 params={"chat_id": CHAT_ID, "text": text}, timeout=20)


def norm_date(s):
    """Turn '2026-12-24', '24 Dec', 'Thu 24 Dec 2026' into 'YYYY-MM-DD'."""
    s = s.strip().lower()
    m = re.search(r"(20\d\d)-(\d\d)-(\d\d)", s)
    if m:
        return m.group(0)
    m = re.search(r"(\d{1,2})\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s*(20\d\d)?", s)
    if m:
        day, mon, yr = int(m.group(1)), MONTHS[m.group(2)], m.group(3)
        year = int(yr) if yr else date.today().year
        if not yr and mon < date.today().month - 6:  # Jan seen in December -> next year
            year += 1
        return f"{year}-{mon:02d}-{day:02d}"
    return None


def extract_dates(soup):
    found = set()
    # data attributes on date tabs/buttons
    for el in soup.select("[data-date],[data-day],[data-showdate]"):
        for attr in ("data-date", "data-day", "data-showdate"):
            if el.get(attr) and (d := norm_date(el[attr])):
                found.add(d)
    # links carrying a date in the URL (?date=..., /2026-12-24/ ...)
    for a in soup.select("a[href]"):
        qs = parse_qs(urlparse(a["href"]).query)
        for key in ("date", "dt", "showdate", "d"):
            for v in qs.get(key, []):
                if d := norm_date(v):
                    found.add(d)
    # fallback: text of elements whose class mentions date/day/tab
    for el in soup.select('[class*="date"],[class*="day"],[class*="tab"]'):
        t = el.get_text(" ", strip=True)
        if len(t) < 25 and (d := norm_date(t)):
            found.add(d)
    return found


# 1) find the Doomsday listings
listings = {}
for page in PAGES:
    try:
        soup = get_soup(page)
    except Exception as e:
        print("failed", page, e)
        continue
    for a in soup.select('a[href*="/movies/"]'):
        name = a.get("title") or a.get_text(" ", strip=True)
        if KEYWORD in (name + a["href"]).lower():
            listings[urljoin(BASE, a["href"])] = name or "Avengers: Doomsday"

print("found", len(listings), "listing(s)")
if not listings:
    sys.exit("no Doomsday listing found yet")

# 2) compare available dates with last run
state = json.load(open(FILE)) if os.path.exists(FILE) else {}

for url, name in listings.items():
    try:
        dates = extract_dates(get_soup(url))
    except Exception as e:
        print("failed", url, e)
        continue

    old = set(state.get(url, []))
    new = sorted(dates - old)
    print(name, "| dates:", sorted(dates))

    if new:
        if old:   # normal run: tell me about the new days
            notify(f"🎟️ New booking dates for {name}:\n" + "\n".join(new) + f"\n{url}")
        else:     # first run: just a baseline message
            notify(f"👀 Tracking {name}. Currently bookable: {sorted(dates)[0]} → {sorted(dates)[-1]}\n{url}")
    state[url] = sorted(old | dates)

json.dump(state, open(FILE, "w"), ensure_ascii=False)
