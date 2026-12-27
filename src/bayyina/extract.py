"""Raw Arabic material -> full claim record, field by field, each field
traced to its locator (page/line in PDF, line in OCR text, JSON path).
The caller supplies only the source URL; publisher, publication date,
period, value, qualifier and unit are read from the document itself.
Missing fields stay missing and the claim is rejected/review — never invented."""
import re, shutil, subprocess, unicodedata, zlib
from pathlib import Path
from .models import Claim
from .normalize import parse_number, parse_period, unit_of, to_western, MONTHS
from .compiler import audit_claim

NUM = r"[-+]?[٠-٩0-9][٠-٩0-9٬,٫.]*\s*(?:ألف|الف|آلاف|مليون|ملايين|مليار)?"
QUAL = r"(?:أكثر من|اكثر من|ما يزيد عن|يزيد عن|تجاوزت|تجاوز|أقل من|لا يتجاوز|حوالي|نحو|تقريباً|تقريبا|قرابة)?"
UNIT_WORDS = (r"(?:شاحنة|شاحنات|حركة عبور|حركات|حركة|مسافراً|مسافرين|مسافر|طناً|أطنان|طن|"
              r"ليرة جديدة|ليرة قديمة|ليرة سورية|ليرات|ليرة|دولارات|دولار|يورو|بالمئة|بالمائة|٪|%|"
              r"سفينة|سفن|رحلات|رحلة|برميل|أسرة|شخص|نسمة)")
CLAIM_RE = re.compile(rf"(?P<qual>{QUAL})\s*(?P<num>{NUM})\s*(?P<unit>{UNIT_WORDS})")

PUBLISHER_HINTS = [
    (r"برنامج الأغذية العالمي|WFP", "World Food Programme (WFP)"),
    (r"المركز السوري لبحوث السياسات|SCPR", "Syrian Center for Policy Research (SCPR)"),
    (r"الهيئة العامة للمنافذ|هيئة المنافذ والمعابر", "الهيئة العامة للمنافذ والمعابر"),
    (r"سانا|SANA", "وكالة سانا (SANA)"),
    (r"البنك الدولي|World Bank", "World Bank"),
    (r"صندوق النقد الدولي|IMF", "IMF"),
    (r"المكتب المركزي للإحصاء", "المكتب المركزي للإحصاء"),
    (r"وزارة الاقتصاد", "وزارة الاقتصاد"),
]
DATE_RE = re.compile(r"(20\d{2})[-/](\d{1,2})[-/](\d{1,2})|(\d{1,2})[-/](\d{1,2})[-/](20\d{2})")

def normalize_text(s: str) -> str:
    """PDF Arabic arrives as presentation forms + bidi controls; NFKC folds
    ﺍﻟﻤﺮﻛﺰ -> المركز so publisher/period hints can match. Numbers untouched."""
    s = unicodedata.normalize("NFKC", s)
    return re.sub(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", s)

def _doc_date(lines):
    for i, line in enumerate(lines[:40]):
        m = DATE_RE.search(to_western(line))
        if m:
            g = m.groups()
            y, mo, d = (g[0], g[1], g[2]) if g[0] else (g[5], g[4], g[3])
            return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}", i
        for name, num in MONTHS.items():
            if name in line:
                y = re.search(r"20\d{2}", to_western(line))
                if y: return f"{y.group()}-{num:02d}-01", i
    return "", -1

def _doc_publisher(lines):
    head = "\n".join(lines[:40])
    for pat, name in PUBLISHER_HINTS:
        m = re.search(pat, head)
        if m:
            line_no = head[:m.start()].count("\n")
            return name, line_no, lines[line_no].strip()
    return "", -1, ""

def extract_from_lines(lines, source_url, source_kind="text", page_of=None):
    """lines: list[str]; page_of: optional list[int] page per line.
    Returns list[Claim] fully audited, with field_provenance locators."""
    lines = [normalize_text(l) for l in lines]
    publisher, pub_line, pub_excerpt = _doc_publisher(lines)
    published, date_line = _doc_date(lines)
    # document period from cover (e.g. العدد (8) آب 2026) as declared fallback
    doc_period, doc_period_line = (None, None), -1
    for j, l in enumerate(lines[:40]):
        s, e = parse_period(l)
        if s and any(m in l for m in MONTHS): doc_period, doc_period_line = (s, e), j; break
    # a base-year note elsewhere in the document is NOT every percent's
    # denominator; only a same-line denominator statement counts (below)
    denom_note = ""
    claims = []
    for i, line in enumerate(lines):
        for m in CLAIM_RE.finditer(line):
            value, qual = parse_number(f"{m.group('qual')} {m.group('num')}")
            if qual == "exact":  # qualifier may precede the noun: تجاوزت الشاحنات 79 ألف
                from .normalize import qualifier_of
                qual = qualifier_of(line[max(0, m.start() - 40):m.start()])
            if value is None: continue
            unit = unit_of(m.group("unit"))
            # period: same line first, then nearest preceding heading line
            period_text, period_line = "", -1
            for j in range(i, max(-1, i - 6), -1):
                s, e = parse_period(lines[j])
                if s: period_text, period_line = lines[j].strip(), j; break
            start, end = parse_period(period_text) if period_text else (None, None)
            period_from_cover = (period_line == doc_period_line and i != doc_period_line)
            if not start and doc_period[0]:
                start, end = doc_period; period_from_cover = True
                period_text, period_line = lines[doc_period_line].strip(), doc_period_line
            loc = f"p.{page_of[i]} line {i+1}" if page_of else f"line {i+1}"
            prov = {
                "value": {"locator": loc, "excerpt": m.group(0).strip()},
                "unit": {"locator": loc, "excerpt": m.group("unit")},
                "qualifier": {"locator": loc, "excerpt": (m.group("qual") or "exact (no qualifier in text)")},
            }
            if period_text:
                ploc = f"p.{page_of[period_line]} line {period_line+1}" if page_of else f"line {period_line+1}"
                prov["period"] = {"locator": ploc, "excerpt": period_text}
            if publisher:
                prov["publisher"] = {"locator": f"line {pub_line+1}", "excerpt": pub_excerpt}
            if published:
                prov["published_date"] = {"locator": f"line {date_line+1}", "excerpt": lines[date_line].strip()}
            prov["source_url"] = {"locator": "document origin", "excerpt": source_url}
            label = f"extracted {unit} figure ({loc})"  # no verbatim label
            flags = []
            # compound numbers ("مليونين و700 ألف طن" = 2.7M) are split by the
            # regex into a wrong component (700k); force review, never usable
            if re.search(r"(?:مليونين|مليونني|مليون|مليار)\s*و\s*$",
                         line[max(0, m.start() - 30):m.start()]):
                flags.append("compound_number_component_suspect")
            # cumulative-to-date figures ("استلام ... حتى تاريخه") do not belong
            # to the cover month; period would be wrong, force review
            if "حتى تاريخه" in line or "حتى تاريخها" in line:
                flags.append("cumulative_to_date_period_suspect")
            # cover month is the bulletin's date, not necessarily the
            # figure's period (e.g. cumulative wheat receipts announced
            # 5 Aug): never usable on a borrowed period
            if period_from_cover:
                flags.append("period_from_document_cover_unverified")
            if value < 20 and re.match(r"^\d", m.group(0)) and " " not in m.group(0).strip():
                flags.append("glued_small_count_suspect_footnote")
            if unit == "percent" and len(CLAIM_RE.findall(line)) >= 3:
                flags.append("chart_axis_tick_suspect")
            c = Claim(label=label, value=value, unit=unit,
                      period_start=start or "", period_end=end or "",
                      publisher=publisher or "غير مذكور في النص", source_url=source_url,
                      # no verbatim source text in the record (SCPR is
                      # CC BY-NC-ND): locators in field_provenance point
                      # back to the document instead of copying it
                      definition=("extracted figure as published in the source document; "
                                  "verbatim excerpt withheld (source licence), see "
                                  "field_provenance locators"
                                  + ("; denominator: base-year index stated on the same "
                                     "line" if unit == "percent" and any(
                                         k in line for k in ("سنة أساس", "سنة الأساس",
                                                             "100 = 2021", "100= 2021"))
                                     else "")),
                      confidence="documented" if publisher and start else "unaudited",
                      published_date=published, source_kind=source_kind,
                      raw_excerpt="", qualifier=qual, flags=flags, field_provenance=prov)
            claims.append(audit_claim(c))
    return claims

def pdf_lines(path):
    """(lines, page_of). pdftotext -layout when present; else stdlib FlateDecode
    text-showing operators (works for simple PDFs, declared limitation)."""
    path = Path(path)
    if shutil.which("pdftotext"):
        out = subprocess.run(["pdftotext", "-layout", str(path), "-"],
                             capture_output=True, text=True, timeout=60)
        if out.returncode == 0 and out.stdout.strip():
            lines, page_of, page = [], [], 1
            for raw in out.stdout.split("\n"):
                if "\f" in raw:
                    page += raw.count("\f"); raw = raw.replace("\f", "")
                lines.append(raw); page_of.append(page)
            return lines, page_of
    data = path.read_bytes(); lines, page_of, page = [], [], 0
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        try: chunk = zlib.decompress(m.group(1))
        except zlib.error: continue
        page += 1
        for t in re.findall(rb"\((?:[^()\\]|\\.)*\)\s*Tj", chunk):
            txt = t[1:t.rindex(b")")].decode("utf-8", "replace")
            lines.append(txt); page_of.append(page)
    if not lines:
        raise RuntimeError("PDF text extraction failed: no pdftotext and no readable text streams; recorded as gap")
    return lines, page_of

def image_lines(path):
    """OCR via tesseract (ara+eng) when installed. Absence is a loud gap,
    never a fabricated transcript."""
    if not shutil.which("tesseract"):
        raise RuntimeError("tesseract not installed; image OCR unavailable — recorded as gap, not faked")
    out = subprocess.run(["tesseract", str(path), "stdout", "-l", "ara+eng"],
                         capture_output=True, text=True, timeout=120)
    if out.returncode != 0:
        raise RuntimeError(f"tesseract failed: {out.stderr.strip()[:200]}")
    return out.stdout.split("\n"), None

def extract_file(path, source_url):
    suffix = Path(path).suffix.lower()
    if suffix == ".pdf":
        lines, page_of = pdf_lines(path); kind = "pdf"
    elif suffix in (".png", ".jpg", ".jpeg", ".webp"):
        lines, page_of = image_lines(path); kind = "image_ocr"
    else:
        lines, page_of, kind = Path(path).read_text(encoding="utf-8").split("\n"), None, "text"
    return extract_from_lines(lines, source_url, source_kind=kind, page_of=page_of)
