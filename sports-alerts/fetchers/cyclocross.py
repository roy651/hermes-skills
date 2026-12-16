from __future__ import annotations
from datetime import datetime, date, time
from zoneinfo import ZoneInfo
import re
import requests
from bs4 import BeautifulSoup
from .base import Event, Fetcher

WIKI_API = "https://en.wikipedia.org/w/api.php"
WIKI_HEADERS = {"User-Agent": "sports-alerts/1.0 (personal use)"}

# The calendar carries dates only. Elite races start at fairly stable local
# times, so these are defaults — override per category in config.yaml.
TZ_RACE = ZoneInfo("Europe/Brussels")
DEFAULT_TIMES = {"women": "13:30", "men": "15:00"}
CATEGORY_HE = {"women": "נשים", "men": "גברים"}


def _season_page(d: date) -> str:
    """The season runs autumn → January, e.g. '2026–27' for both Dec 2026 and Jan 2027."""
    first = d.year if d.month >= 7 else d.year - 1
    return f"{first}–{str(first + 1)[2:]}_UCI_Cyclo-cross_World_Cup"


def _race_date(cell_text: str) -> date | None:
    m = re.search(r"\(\s*(\d{4})-(\d{2})-(\d{2})\s*\)", cell_text)
    if m:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    try:
        return datetime.strptime(" ".join(cell_text.split()), "%d %B %Y").date()
    except ValueError:
        return None


class CyclocrossFetcher(Fetcher):
    def fetch_week(self, start: datetime, end: datetime) -> list[Event]:
        has_reminder = self.cfg.get("reminder", False)
        categories = self.cfg.get("categories", ["women", "men"])
        times = {**DEFAULT_TIMES, **self.cfg.get("start_times", {})}

        pages = {_season_page(start.date()), _season_page(end.date())}
        races: dict[date, str] = {}
        for page in pages:
            try:
                r = requests.get(
                    WIKI_API,
                    params={"action": "parse", "page": page, "format": "json", "prop": "text"},
                    headers=WIKI_HEADERS,
                    timeout=15,
                )
                r.raise_for_status()
                data = r.json()
                if "error" in data:
                    print(f"[cyclocross] {page}: {data['error'].get('info')}")
                    continue
                html = data["parse"]["text"]["*"]
            except Exception as e:
                print(f"[cyclocross] fetch error: {e}")
                continue

            soup = BeautifulSoup(html, "html.parser")
            for table in soup.find_all("table", class_="wikitable"):
                header = [c.get_text(strip=True) for c in table.find("tr").find_all(["th", "td"])]
                if "Date" not in header or "Race" not in header:
                    continue
                i_date, i_race = header.index("Date"), header.index("Race")
                for row in table.find_all("tr")[1:]:
                    cells = row.find_all(["td", "th"])
                    if len(cells) <= max(i_date, i_race):
                        continue
                    d = _race_date(cells[i_date].get_text(" ", strip=True))
                    if d:
                        races[d] = cells[i_race].get_text(" ", strip=True)
                break

        events: list[Event] = []
        for d, race in sorted(races.items()):
            if not (start.date() <= d < end.date()):
                continue
            for cat in categories:
                hh, mm = (int(x) for x in times[cat].split(":"))
                dt = datetime.combine(d, time(hh, mm), tzinfo=TZ_RACE)
                eid = f"cx-{d.strftime('%Y%m%d')}-{cat}"
                title = f"גביע העולם בסייקלוקרוס: {race} — {CATEGORY_HE[cat]} (שעה משוערת)"
                events.append(Event(id=eid, sport="cyclocross", title=title,
                                    time_utc=dt.astimezone(ZoneInfo("UTC")),
                                    has_reminder=has_reminder))
        return events
