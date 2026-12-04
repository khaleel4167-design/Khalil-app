"""التاريخ الهجري (تقويم أم القرى) والميلادي بالعربي."""
from dataclasses import dataclass
from datetime import date, timedelta

from hijridate import Gregorian

HIJRI_MONTHS = [
    "محرم", "صفر", "ربيع الأول", "ربيع الآخر", "جمادى الأولى", "جمادى الآخرة",
    "رجب", "شعبان", "رمضان", "شوال", "ذو القعدة", "ذو الحجة",
]
GREG_MONTHS = [
    "يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
    "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر",
]
# date.weekday(): الاثنين = 0
DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]


@dataclass
class DayInfo:
    day_name: str
    hijri_day: int
    hijri_month: str
    hijri_year: int
    greg_day: int
    greg_month: str
    greg_year: int
    key: str


def today(adjust: int = 0, now: date | None = None) -> DayInfo:
    g = now or date.today()
    hd = g + timedelta(days=adjust)  # التصحيح يمشي على الهجري بس
    h = Gregorian(hd.year, hd.month, hd.day).to_hijri()
    return DayInfo(
        day_name=DAYS[g.weekday()],
        hijri_day=h.day,
        hijri_month=HIJRI_MONTHS[h.month - 1],
        hijri_year=h.year,
        greg_day=g.day,
        greg_month=GREG_MONTHS[g.month - 1],
        greg_year=g.year,
        key=f"{g.isoformat()}/{adjust}",
    )


def digits(n: int, arabic: bool) -> str:
    s = str(n)
    if not arabic:
        return s
    return "".join(chr(0x660 + int(ch)) if ch.isdigit() else ch for ch in s)
