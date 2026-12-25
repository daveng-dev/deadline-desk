"""Deterministic tools: find dates in pasted text, convert them, count down."""
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
M = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
TIME = r"(?:,?\s*(?:at\s+|by\s+)?(?P<h>\d{1,2})(?::(?P<min>\d\d))?\s*(?P<ap>[AaPp]\.?[Mm]\.?)?\s*(?P<tz>UTC|GMT|PST|PDT|PT|EST|EDT|ET|CET|CEST|AEDT|AEST|IST)\b)?"
PATTERNS = [
    re.compile(rf"\b(?P<mon>{M})\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y>\d{{4}}){TIME}"),
    re.compile(rf"\b(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<mon>{M}),?\s+(?P<y>\d{{4}}){TIME}"),
]
# Abbreviations that name a fixed offset stay fixed; PT and ET follow daylight saving.
FIXED = {"UTC": 0, "GMT": 0, "PST": -8, "PDT": -7, "EST": -5, "EDT": -4,
         "CET": 1, "CEST": 2, "AEDT": 11, "AEST": 10, "IST": 5.5}
NAMED = {"PT": "America/Los_Angeles", "ET": "America/New_York"}


def find_dates(text):
    found = []
    for pattern in PATTERNS:
        for m in pattern.finditer(text):
            g = m.groupdict()
            hour, minute, tz = g.get("h"), int(g.get("min") or 0), g.get("tz")
            if hour is None:
                hour, minute, tz, assumed = 23, 59, "UTC", True
            else:
                hour, assumed = int(hour), False
                if g.get("ap"):
                    hour = hour % 12 + (12 if g["ap"][0] in "Pp" else 0)
            zone = ZoneInfo(NAMED[tz]) if tz in NAMED else timezone(timedelta(hours=FIXED[tz]))
            try:
                when = datetime(int(g["y"]), MONTHS.index(g["mon"][:3].lower()) + 1,
                                int(g["d"]), hour, minute, tzinfo=zone)
            except ValueError:
                continue
            # The clause is the sentence fragment around the date.
            start = max(text.rfind(c, 0, m.start()) for c in ".;\n") + 1
            ends = [i for i in (text.find(c, m.end()) for c in ".;\n") if i >= 0]
            clause = text[start:min(ends) if ends else len(text)].strip()
            found.append({"pos": m.start(), "text": m.group(0), "iso": when.isoformat(),
                          "time_assumed": assumed, "clause": clause})
    found.sort(key=lambda f: f["pos"])
    for i, f in enumerate(found, 1):
        f["id"] = f"d{i}"
        del f["pos"]
    return found


def convert_time(iso, to_zone):
    local = datetime.fromisoformat(iso).astimezone(ZoneInfo(to_zone))
    return local.strftime("%A %d %B %Y, %H:%M %Z")


def time_left(iso, now):
    delta = datetime.fromisoformat(iso) - datetime.fromisoformat(now)
    if delta.total_seconds() < 0:
        return "already passed"
    return f"{delta.days} days {delta.seconds // 3600} hours left"


DEADLINE_WORDS = r"close|due|deadline|submit|by\b|no later|before|end|last|must|cannot enter"


def rule_pick(dates):
    """Keyword rules, no model: the date whose clause has the most deadline words."""
    scores = {d["id"]: len(re.findall(DEADLINE_WORDS, d["clause"], re.I)) for d in dates}
    return max(dates, key=lambda d: scores[d["id"]])["id"]
