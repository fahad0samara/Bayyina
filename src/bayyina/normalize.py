"""Arabic/English numeral, unit, qualifier and period normalization.
Deterministic, stdlib only, no LLM trusted with arithmetic."""
import re
from datetime import date

AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
MULTIPLIERS = {"ألف": 1_000, "الف": 1_000, "آلاف": 1_000, "مليون": 1_000_000,
               "ملايين": 1_000_000, "مليار": 1_000_000_000, "thousand": 1_000,
               "million": 1_000_000, "billion": 1_000_000_000}
AT_LEAST = ("أكثر من", "اكثر من", "ما يزيد عن", "يزيد عن", "تجاوزت", "تجاوز", "فوق", "more than", "over ")
AT_MOST = ("أقل من", "اقل من", "لا يتجاوز", "حتى", "less than", "under ")
APPROX = ("حوالي", "نحو", "تقريباً", "تقريبا", "قرابة", "about", "around", "approximately", "~")

# canonical unit <- Arabic/English surface forms (longest first when matching)
UNITS = {
    "trucks": ["شاحنة", "شاحنات", "الشاحنات", "trucks", "truck"],
    "movements": ["حركة عبور", "حركات عبور", "حركة", "حركات", "movements"],
    "passengers": ["مسافر", "مسافرين", "مسافراً", "ركاب", "passengers"],
    "people": ["شخص", "أشخاص", "نسمة", "people", "persons"],
    "tonnes": ["طن", "أطنان", "طنا", "طناً", "tonnes", "tons"],
    "SYP_new": ["ليرة جديدة", "ليرات جديدة"],
    "SYP_old": ["ليرة قديمة", "ليرات قديمة"],
    "SYP": ["ليرة سورية", "ليرة", "ليرات", "SYP"],
    "USD": ["دولار", "دولارات", "USD", "$"],
    "EUR": ["يورو", "EUR", "€"],
    "percent": ["بالمئة", "بالمائة", "في المئة", "٪", "%", "percent"],
    "portcalls": ["نداء ميناء", "نداءات", "سفينة", "سفن", "portcalls", "calls"],
    "flights": ["رحلة", "رحلات", "flights"],
    "workdays": ["يوم عمل", "أيام عمل", "workdays"],
    "barrels": ["برميل", "براميل", "barrels"],
    "households": ["أسرة", "أسر", "households"],
    "count": [],
}
_UNIT_INDEX = sorted(((form, canon) for canon, forms in UNITS.items() for form in forms),
                     key=lambda p: -len(p[0]))

MONTHS = {"كانون الثاني": 1, "يناير": 1, "شباط": 2, "فبراير": 2, "آذار": 3, "مارس": 3,
          "نيسان": 4, "أبريل": 4, "أيار": 5, "مايو": 5, "حزيران": 6, "يونيو": 6,
          "تموز": 7, "يوليو": 7, "آب": 8, "أغسطس": 8, "أيلول": 9, "سبتمبر": 9,
          "تشرين الأول": 10, "أكتوبر": 10, "تشرين الثاني": 11, "نوفمبر": 11,
          "كانون الأول": 12, "ديسمبر": 12}

def to_western(s: str) -> str:
    return str(s).translate(AR_DIGITS)

def qualifier_of(text: str) -> str:
    t = " " + text.strip() + " "
    if any(a in t for a in AT_LEAST): return "at_least"
    if any(a in t for a in AT_MOST): return "at_most"
    if any(a in t for a in APPROX): return "approx"
    return "exact"

def parse_number(text: str):
    """(value, qualifier) or (None, 'exact'). 'أكثر من ١٢ ألف' -> (12000, 'at_least')."""
    raw = str(text)
    qual = qualifier_of(raw)
    t = to_western(raw).strip()
    mult = 1
    for word, m in MULTIPLIERS.items():
        if word in t:
            mult = m; t = t.replace(word, " "); break
    t = t.replace("٬", "").replace(" ", "")
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+", t): t = t.replace(".", "")
    elif re.fullmatch(r"-?\d+,\d{1,2}", t): t = t.replace(",", ".")
    else: t = t.replace(",", "")
    t = t.replace("٫", ".").replace("٪", "").replace("%", "")
    m = re.search(r"-?\d+(?:\.\d+)?", t)
    if not m: return None, qual
    return float(m.group()) * mult, qual

def unit_of(text: str) -> str:
    """Canonical unit from surface text; 'count' only when nothing matches.
    '16,825 ليرة' -> SYP (never count); old/new lira stay distinct."""
    t = str(text)
    for form, canon in _UNIT_INDEX:
        if form and form in t: return canon
    return "count"

def _month_end(y, mo):
    return [31, 29 if y % 4 == 0 and (y % 100 != 0 or y % 400 == 0) else 28,
            31, 30, 31, 30, 31, 31, 30, 31, 30, 31][mo - 1]

def parse_period(text: str):
    """'2025' | '2026-07' | ISO range | 'تموز 2026' | 'كانون الثاني–أيار 2026'
    | 'النصف الأول من 2026' | 'الربع الأول 2026' -> (start, end) ISO or (None, None)."""
    t = to_western(str(text)).strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})/(\d{4})-(\d{2})-(\d{2})", t)
    if m: return f"{m.group(1)}-{m.group(2)}-{m.group(3)}", f"{m.group(4)}-{m.group(5)}-{m.group(6)}"
    m = re.fullmatch(r"(\d{4})-(\d{2})", t)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        return f"{y:04d}-{mo:02d}-01", f"{y:04d}-{mo:02d}-{_month_end(y, mo):02d}"
    m = re.fullmatch(r"(\d{4})", t)
    if m: return f"{m.group(1)}-01-01", f"{m.group(1)}-12-31"
    year = re.search(r"(20\d{2})", t)
    if not year: return None, None
    y = int(year.group(1))
    # single day: 25 كانون الأول 2026
    for name, num in sorted(MONTHS.items(), key=lambda kv: -len(kv[0])):
        dm = re.search(rf"(\d{{1,2}})\s+{re.escape(name)}\s+{y}", to_western(t))
        if dm:
            d = f"{y}-{num:02d}-{int(dm.group(1)):02d}"
            return d, d
    if "النصف الأول" in t: return f"{y}-01-01", f"{y}-06-30"
    if "النصف الثاني" in t: return f"{y}-07-01", f"{y}-12-31"
    q = re.search(r"الربع (الأول|الثاني|الثالث|الرابع)", t) or re.search(r"ربع (الأول|الثاني|الثالث|الرابع)", t)
    if q:
        qi = {"الأول": 1, "الثاني": 2, "الثالث": 3, "الرابع": 4}[q.group(1)]
        sm = (qi - 1) * 3 + 1
        return f"{y}-{sm:02d}-01", f"{y}-{sm+2:02d}-{_month_end(y, sm+2):02d}"
    found = [(name, num) for name, num in MONTHS.items() if name in t]
    # drop shorter names contained in a longer matched name (تشرين الأول vs ...)
    found = [(n, v) for n, v in found if not any(n != o and n in o for o, _ in found)]
    if len(found) == 1:
        mo = found[0][1]
        return f"{y}-{mo:02d}-01", f"{y}-{mo:02d}-{_month_end(y, mo):02d}"
    if len(found) >= 2:
        nums = sorted(v for _, v in found)
        return f"{y}-{nums[0]:02d}-01", f"{y}-{nums[-1]:02d}-{_month_end(y, nums[-1]):02d}"
    if "عام" in t or "سنة" in t or "خلال" in t or re.search(rf"(?:في|لعام|عام)\s*{y}\b", t) or t.strip().endswith(str(y)):
        return f"{y}-01-01", f"{y}-12-31"
    return None, None

def period_days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days + 1

def redact_pii(text: str) -> str:
    text = re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "[email]", text)
    text = re.sub(r"\+\d[\d\s-]{7,}\d", "[phone]", text)
    return text
