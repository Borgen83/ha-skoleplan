"""Klient til SkolePlan (SkoleIT): login og hentning af elevskema."""
from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import aiohttp

LOGIN_PATH = "/Login.aspx"
SKEMA_PATH = "/FSkema.aspx"
SCHEDULER = "ctl00$FSiteContent$ElevSkema$RadScheduler1"
USER_FIELD = "ctl00$OfflineContent1$tbBrugernavn"
PASS_FIELD = "ctl00$OfflineContent1$tbPassword"
LOGIN_BTN = "ctl00$OfflineContent1$btnLogin"
USER_STATE = "ctl00_OfflineContent1_tbBrugernavn_ClientState"
PASS_STATE = "ctl00_OfflineContent1_tbPassword_ClientState"

_INPUT_RE = re.compile(r"<input\b[^>]*>", re.IGNORECASE)
_ATTR_RE = re.compile(r'(\w[\w:-]*)\s*=\s*"([^"]*)"')
_APPTS_RE = re.compile(r'"appointments":"((?:[^"\\]|\\.)*)"')
_RANGE_RE = re.compile(r"(\d{2})-(\d{2})-(\d{4}) - (\d{2})-(\d{2})-(\d{4})")


class SkolePlanError(Exception):
    """Generel fejl."""


class SkolePlanAuthError(SkolePlanError):
    """Login afvist."""


@dataclass
class Lesson:
    """En post i skemaet."""

    uid: str
    summary: str
    enhed: str
    start: datetime | date
    end: datetime | date
    all_day: bool
    kategori: str = ""
    gruppe: str = ""
    detail: str = ""


# Kategorier, som brugeren kan vælge imellem. Rækkefølgen er visningsrækkefølgen.
CATEGORIES = ["lektion", "begivenhed", "moede", "maaltid", "rengoering", "stilletid", "aften", "aarsplan", "ferie"]

# Nøgleord i titlen (små bogstaver). Første match vinder, i denne rækkefølge.
_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("aften", ("nattero", "lyset er slukket", "egen gang", "eget værelse", "fællesområder forlades", "godnat", "sengetid")),
    ("stilletid", ("stilletid", "lektiecafé", "lektiecafe", "lektietid")),
    ("maaltid", ("morgenmad", "frokost", "aftensmad", "mokost", "brunch", "aftensservering", "eftermiddagsmad", "middag", "spisning", "kaffe")),
    ("rengoering", ("rengøring", "værelsestjek", "oprydning", "tjans")),
    ("moede", ("møde", "samling", "kontaktgruppe", "kontaktlærer", "samtale", "fællestime")),
]


def classify(enhed: str, summary: str) -> str:
    """Kategori ud fra SkolePlans type (Enhed) og titlen."""
    if enhed == "Lektion":
        low = summary.lower()
        return "moede" if low.startswith("fællestime") else "lektion"
    if enhed == "Datooplysninger":
        return "begivenhed"
    low = summary.lower()
    for kat, words in _KEYWORDS:
        if any(w in low for w in words):
            return kat
    return "aften" if enhed == "Dagsprogram" else "begivenhed"


def hidden_fields(page: str) -> dict[str, str]:
    """Alle skjulte formularfelter (ASP.NET viewstate m.m.)."""
    out: dict[str, str] = {}
    for tag in _INPUT_RE.findall(page):
        attrs = {k.lower(): v for k, v in _ATTR_RE.findall(tag)}
        if attrs.get("type", "").lower() == "hidden" and attrs.get("name"):
            out[attrs["name"]] = html.unescape(attrs.get("value", ""))
    return out


def week_range(page: str) -> tuple[date, date] | None:
    """Ugen der vises, fx '30-11-2026 - 06-12-2026'."""
    m = _RANGE_RE.search(page)
    if not m:
        return None
    d1, m1, y1, d2, m2, y2 = (int(x) for x in m.groups())
    return date(y1, m1, d1), date(y2, m2, d2)


def _dt(value: str) -> datetime:
    return datetime.strptime(value, "%Y/%m/%d %H:%M")


def parse_appointments(page: str) -> list[Lesson]:
    """Læs skemaets poster fra RadScheduler-data i siden."""
    m = _APPTS_RE.search(page)
    if not m:
        raise SkolePlanError("Fandt ingen skemadata på siden")
    raw = json.loads(json.loads('"' + m.group(1) + '"'))
    out: list[Lesson] = []
    for a in raw:
        attrs = a.get("attributes") or {}
        enhed = str(attrs.get("Enhed", ""))
        summary = " ".join(str(a.get("description") or "").split())
        try:
            start, end = _dt(a["start"]), _dt(a["end"])
        except (KeyError, ValueError):
            continue
        uid = f"{attrs.get('DpId', '')}-{enhed}-{a['start']}"
        heldag = enhed.startswith("X")
        if heldag:
            enhed = enhed[1:]
        kat = classify(enhed, summary)
        gruppe = f"{enhed}:{attrs.get('DelType') or summary}"
        if heldag:
            s = start.date()
            e = end.date() if end.date() > s else s + timedelta(days=1)
            out.append(Lesson(uid, summary, enhed, s, e, True, kat, gruppe))
        else:
            out.append(Lesson(uid, summary, enhed, start, end, False, kat, gruppe))
    return out


def group_labels(items: list[Lesson]) -> dict[str, str]:
    """Navn pr. hold/fag: de ord, alle titler i gruppen starter med (fx 'Engelsk 9A Lokale 2')."""
    words: dict[str, list[list[str]]] = {}
    for x in items:
        if x.kategori == "lektion":
            words.setdefault(x.gruppe, []).append(x.summary.split())
    out: dict[str, str] = {}
    for g, lists in words.items():
        common = lists[0]
        for w in lists[1:]:
            n = 0
            while n < min(len(common), len(w)) and common[n] == w[n]:
                n += 1
            common = common[:n]
        out[g] = " ".join(common) or min((" ".join(w) for w in lists), key=len)
    return out


class SkolePlanClient:
    """Logger ind og henter uger. Bruger sin egen cookie-session."""

    def __init__(self, session: aiohttp.ClientSession, url: str, username: str, password: str) -> None:
        self._s = session
        self._base = url.rstrip("/")
        self._user = username
        self._pw = password

    async def _get(self, path: str) -> tuple[str, str]:
        async with self._s.get(self._base + path, allow_redirects=True) as r:
            r.raise_for_status()
            return str(r.url), await r.text()

    async def _post(self, path: str, data: dict[str, str]) -> tuple[str, str]:
        async with self._s.post(self._base + path, data=data, allow_redirects=True) as r:
            r.raise_for_status()
            return str(r.url), await r.text()

    async def login(self) -> None:
        _, page = await self._get(LOGIN_PATH)
        data = hidden_fields(page)
        # Øvrige tekstfelter på siden (fx sprogvalg) sendes med, som browseren gør.
        for tag in _INPUT_RE.findall(page):
            attrs = {k.lower(): v for k, v in _ATTR_RE.findall(tag)}
            if attrs.get("type", "").lower() == "text" and attrs.get("name") and attrs["name"] not in (USER_FIELD, PASS_FIELD):
                data.setdefault(attrs["name"], html.unescape(attrs.get("value", "")))

        def state(value: str, empty: str) -> str:
            # Telerik-tekstfelterne læses fra ClientState på serveren. Browseren udfylder det ved indtastning.
            return json.dumps({
                "enabled": True, "emptyMessage": empty, "validationText": value,
                "valueAsString": value, "lastSetTextBoxValue": value,
            }, separators=(",", ":"))

        data.update({
            "__EVENTTARGET": "", "__EVENTARGUMENT": "", "__LASTFOCUS": "",
            USER_FIELD: self._user,
            USER_STATE: state(self._user, ""),
            PASS_FIELD: self._pw,
            PASS_STATE: state(self._pw, "Password"),
            LOGIN_BTN: "Log ind",
        })
        url, out = await self._post(LOGIN_PATH, data)
        if "login.aspx" in url.lower() and PASS_FIELD in out:
            raise SkolePlanAuthError("Login afvist")

    async def _skema(self) -> str:
        url, page = await self._get(SKEMA_PATH)
        if "login" in url.lower() or "logoff" in url.lower() or not _APPTS_RE.search(page):
            await self.login()
            url, page = await self._get(SKEMA_PATH)
            if "login" in url.lower() or "logoff" in url.lower():
                raise SkolePlanAuthError("Ingen adgang til skemaet efter login")
        return page

    async def _nav(self, page: str, command: str) -> str:
        data = hidden_fields(page)
        data["__EVENTTARGET"] = SCHEDULER
        data["__EVENTARGUMENT"] = json.dumps({"Command": command})
        url, out = await self._post(SKEMA_PATH, data)
        if "login" in url.lower() or "logoff" in url.lower():
            raise SkolePlanAuthError("Sessionen udløb")
        return out

    async def fetch_aarsplan(self, today: date) -> list[Lesson]:
        """Hent begge halvår af årsplanen og sæt siden tilbage, som den var."""

        def bad(url: str) -> bool:
            return "login" in url.lower() or "logoff" in url.lower()

        url, page = await self._get(AARSPLAN_PATH)
        if bad(url) or not _GRID_RE.search(page):
            await self.login()
            url, page = await self._get(AARSPLAN_PATH)
            if bad(url):
                raise SkolePlanAuthError("Ingen adgang til årsplanen efter login")
        days = parse_aarsplan(page, today)
        data = hidden_fields(page)
        data["__EVENTTARGET"] = HALVAAR_BTN
        data["__EVENTARGUMENT"] = ""
        url, other = await self._post(AARSPLAN_PATH, data)
        if not bad(url) and _GRID_RE.search(other):
            days += parse_aarsplan(other, today)
            back = hidden_fields(other)
            back["__EVENTTARGET"] = HALVAAR_BTN
            back["__EVENTARGUMENT"] = ""
            try:
                await self._post(AARSPLAN_PATH, back)
            except aiohttp.ClientError:
                pass
        return aarsplan_events(days)

    async def fetch(self, weeks: int, today: date) -> tuple[list[Lesson], date, date]:
        """Hent denne uge og de næste (weeks i alt). Returnerer poster og dækket periode."""
        page = await self._skema()
        rng = week_range(page)
        # Serveren husker sidst viste uge: gå tilbage til ugen med i dag.
        for _ in range(10):
            if not rng or rng[0] <= today:
                break
            page = await self._nav(page, "NavigateToPreviousPeriod")
            rng = week_range(page)
        for _ in range(60):
            if not rng or rng[1] >= today:
                break
            page = await self._nav(page, "NavigateToNextPeriod")
            rng = week_range(page)
        if not rng:
            raise SkolePlanError("Kunne ikke læse ugen på siden")
        first = rng[0]
        items = parse_appointments(page)
        last = rng[1]
        for _ in range(max(0, weeks - 1)):
            page = await self._nav(page, "NavigateToNextPeriod")
            r2 = week_range(page)
            items += parse_appointments(page)
            if r2:
                last = r2[1]
        # Efterlad serveren på indeværende uge, som i browseren.
        for _ in range(max(0, weeks - 1)):
            try:
                page = await self._nav(page, "NavigateToPreviousPeriod")
            except SkolePlanError:
                break
        seen: set[str] = set()
        uniq = [x for x in items if not (x.uid in seen or seen.add(x.uid))]
        return uniq, first, last


# ---------------------------------------------------------------- Årsplan
AARSPLAN_PATH = "/FAarsplan.aspx"
HALVAAR_BTN = "ctl00$FSiteContentHeader$BtnHalvaar"
_MONTHS = {m: i + 1 for i, m in enumerate(
    ["januar", "februar", "marts", "april", "maj", "juni", "juli", "august", "september", "oktober", "november", "december"])}
_WEEKDAYS = {d: i for i, d in enumerate(["mandag", "tirsdag", "onsdag", "torsdag", "fredag", "lørdag", "søndag"])}
_GRID_RE = re.compile(r'<table[^>]*id="[^"]*RadGrid1[^"]*"[^>]*>(.*?)</table>', re.S | re.I)
_TH_RE = re.compile(r"<th\b[^>]*>(.*?)</th>", re.S | re.I)
_TR_RE = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
_TD_RE = re.compile(r"<td\b([^>]*)>(.*?)</td>", re.S | re.I)
_BR_RE = re.compile(r"<br\s*/?>", re.I)
_TAG_RE = re.compile(r"<[^>]+>")
_TITLE_RE = re.compile(r'title="Uge\s+\d+\s+(\w+)"', re.I)
_TIME_RE = re.compile(r"kl\.?\s*(\d{1,2})(?:[.:](\d{2}))?\s*-\s*(\d{1,2})(?:[.:](\d{2}))?", re.I)
_DETAIL_WORDS = ("hjemkomst", "afrejse", "afgang")
_FERIE_WORDS = ("ferie", "juleaften", "juledag", "nytårs", "påske", "pinse", "himmelfart", "langfredag",
                "skærtorsdag", "undervisningsfri", "grundlovsdag", "helligdag")


def _clean(s: str) -> str:
    return " ".join(html.unescape(_TAG_RE.sub("", s)).replace("\xa0", " ").split())


def _norm(s: str) -> str:
    return s.lower().strip(" .")


def _is_detail(prev: str, line: str) -> bool:
    """Er linjen en detalje til linjen før (fx 'kl.19-21' efter 'Ankomstdag')?"""
    low = line.lower()
    if low.startswith("kl") or low.split(" ")[0].strip("-,.") in _DETAIL_WORDS:
        return True
    a, b = prev.split(" ")[0].lower(), low.split(" ")[0]
    n = 0
    while n < min(len(a), len(b)) and a[n] == b[n]:
        n += 1
    return n >= 5


def aarsplan_kategori(title: str) -> str:
    low = title.lower()
    return "ferie" if any(w in low for w in _FERIE_WORDS) else "aarsplan"


def parse_aarsplan(page: str, today: date) -> list[tuple[date, str, list[str]]]:
    """Gitteret (måneder som kolonner, dage som rækker) -> (dato, titel, detaljer) pr. begivenhed."""
    m = _GRID_RE.search(page)
    if not m:
        raise SkolePlanError("Fandt ikke årsplanen på siden")
    grid = m.group(1)
    months = [_MONTHS[t] for t in (_clean(x).lower() for x in _TH_RE.findall(grid)) if t in _MONTHS]
    out: list[tuple[date, str, list[str]]] = []
    for row in _TR_RE.findall(grid):
        cells = _TD_RE.findall(row)
        for k in range(0, len(cells) - 1, 3):
            attrs, daytxt = cells[k]
            wd = _TITLE_RE.search(attrs)
            if not wd or k // 3 >= len(months) or not _clean(daytxt).isdigit():
                continue
            month, day, wday = months[k // 3], int(_clean(daytxt)), _WEEKDAYS.get(wd.group(1).lower())
            # Året står ikke på siden: vælg det år nær i dag, hvor ugedagen passer.
            when = None
            for y in (today.year, today.year + 1, today.year - 1):
                try:
                    d = date(y, month, day)
                except ValueError:
                    continue
                if wday is None or d.weekday() == wday:
                    when = d
                    break
            if when is None:
                continue
            lines = [x for x in (_clean(p) for p in _BR_RE.split(cells[k + 1][1])) if x]
            for i, line in enumerate(lines):
                if i and out and out[-1][0] == when and _is_detail(out[-1][1], line):
                    out[-1][2].append(line)
                else:
                    out.append((when, line, []))
    return out


def _hm(h: str, m: str | None) -> tuple[int, int]:
    return int(h), int(m or 0)


def aarsplan_events(days: list[tuple[date, str, list[str]]]) -> list[Lesson]:
    """Saml ens titler på dage i træk til én begivenhed. 'kl.17-20' i titlen giver et tidspunkt."""
    days = sorted(days, key=lambda x: (x[0], x[1]))
    out: list[Lesson] = []
    open_: dict[str, Lesson] = {}
    details: dict[str, list[str]] = {}
    for when, title, det in days:
        kat = aarsplan_kategori(title)
        t = _TIME_RE.search(title)
        if t:
            h1, m1 = _hm(t.group(1), t.group(2))
            h2, m2 = _hm(t.group(3), t.group(4))
            if 0 <= h1 < 24 and 0 <= h2 < 24 and (h2, m2) > (h1, m1):
                s = datetime(when.year, when.month, when.day, h1, m1)
                e = datetime(when.year, when.month, when.day, h2, m2)
                out.append(Lesson(f"aarsplan-{when}-{_norm(title)}", title, "Årsplan", s, e, False, kat, "Årsplan", " · ".join(det)))
                continue
        key = _norm(title)
        cur = open_.get(key)
        if cur and cur.end == when:
            cur.end = when + timedelta(days=1)
        else:
            cur = Lesson(f"aarsplan-{when}-{key}", title, "Årsplan", when, when + timedelta(days=1), True, kat, "Årsplan")
            open_[key] = cur
            out.append(cur)
            details[cur.uid] = []
        for d in det:
            if d not in details[cur.uid]:
                details[cur.uid].append(d)
    for x in out:
        if x.all_day and details.get(x.uid):
            x.detail = " · ".join(details[x.uid])
    return out

