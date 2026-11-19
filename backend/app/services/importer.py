"""Bulk import of items from an Excel template.

Flow: download_template -> fill in -> parse (read the file) -> validate_rows (check every row) -> create_all (save).
The server keeps nothing between steps: the page holds the rows and sends them back each time, and every step checks them again.

The template has no Purchase project (or cost / purchase date) column. The person picks one project for the whole file on the Import page
(or leaves it blank and an admin sets it later), and the header row of every sheet is locked so it cannot be changed by accident.
"""
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill, Protection
from openpyxl.utils import get_column_letter
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ServiceError
from app.models import Item, MasterRow, User
from app.repositories import audit
from app.services import items, masters
from app.services.rules import CATEGORIES, CREATE_STATUSES, LIMITS, REQUIRED_IMPORT, is_na

MAX_ROWS = 1000
MAX_BYTES = 5 * 1024 * 1024
SHEETS = {"Asset": "Assets", "License": "Software Licenses", "Spare": "Spares"}
PLURAL = {"Asset": "assets", "License": "licenses", "Spare": "spares"}
# column kind -> Master data list it is checked against
MASTER_KIND = {"project": "projects", "vendor": "vendors", "dept": "departments", "site": "sites", "subsys": "subsystems", "lta": "lta_refs"}
MASTER_NAME = {"project": "Projects", "vendor": "Vendors", "dept": "Departments", "site": "Sites", "subsys": "Sub systems", "lta": "LTA reference numbers"}
# Lists sheet: column kind -> (heading, Master data kind or None for the fixed status list)
LIST_SHEET = [("vendor", "Vendors"), ("site", "Sites"), ("subsys", "Sub systems"), ("lta", "LTA reference numbers"), ("status", "Status")]


@dataclass(frozen=True)
class Col:
    key: str
    header: str
    kind: str  # text | na | int | money | date | status | project | vendor | site | subsys | lta | dept
    help: str
    width: int = 18
    tpl: bool = True  # false: not a column of the Excel template (it is filled in some other way)


def _c(key, header, kind, help, width=18, tpl=True):
    return Col(key, header, kind, help, width, tpl)


_PROJECT = _c("project", "Purchase project", "project", "Chosen on the Import page for the whole file.", tpl=False)
_REMARKS = _c("remarks", "Remarks", "text", "Anything else worth knowing.", 30)
_OIC = _c("oic", "MSI OIC", "text", "Name of the person responsible for the item.")
_LOC = _c("loc", "Location", "text", "The room, rack or shelf inside the site, e.g. Server room B, Rack 4.", 26)
_SITE = _c("site", "Site", "site", "Pick from the list. Sites can be added in Master data.")
_LTA = _c("lta", "LTA Reference number", "lta", "Pick from the list. LTA reference numbers can be added in Master data.", 22)
_SUB = _c("sub", "Sub system", "subsys", "Pick from the list. Sub systems can be added in Master data.")
_VENDOR = _c("vendor", "Vendor / supplier", "vendor", "Who supplied it. Pick from the list (Master data).")
_NA = "Required. If the item has none, write NA."
COLS: dict[str, list[Col]] = {
    "Asset": [
        _c("desc", "Item name", "text", "Name of the item, e.g. Dell Latitude 7440 laptop.", 28), _c("make", "Brand/Make", "text", "Brand, e.g. Dell."),
        _c("model", "Model", "text", "Model name or number."), _c("part", "Part number", "na", _NA), _c("sn", "Serial number", "na", _NA + " Must be unique among assets, except NA."),
        _c("use", "Description", "text", "What it is used for, e.g. Field laptop for the site engineering team.", 34), _SUB,
        _c("wstart", "Warranty / support start date", "date", "Format 2026-11-10 (or 10/11/2026, day first)."),
        _c("wdue", "Warranty / support end date", "date", "The date the warranty or support ends. It drives the warranty alert. Format 2026-11-10."),
        _c("winfo", "Warranty / support terms", "text", "The terms in words, e.g. 3-year onsite next business day, contract WS-1234 (up to 300 characters).", 30),
        _c("status", "Status", "status", "Available, Assigned or In Use. Blank means Available."), _SITE, _LOC, _OIC, _LTA,
        _c("mg", "MG No", "text", "Your internal MG number. Must be unique across all items."), _VENDOR,
        _c("svendor", "Warranty / support vendor", "vendor", "Only if a different company gives the warranty or support. Pick from the list (Master data).", 24),
        _REMARKS, _PROJECT,
    ],
    "License": [
        _c("desc", "Item name", "text", "Name of the software or subscription, e.g. Microsoft 365 Business.", 28), _c("make", "Publisher", "text", "Who makes it, e.g. Microsoft."),
        _c("model", "Version / edition", "text", "e.g. Business Premium, 2024."),
        _c("lkey", "License key", "text", "The key or subscription ID, if you hold one. Only admins and inventory managers can see it.", 26),
        _c("qty", "Seats", "int", "Number of seats or licenses (1 or more)."), _c("use", "Description", "text", "What it is used for, e.g. Email and documents for the project office.", 34), _SUB,
        _c("due", "Next renewal / expiry date", "date", "Format 2026-11-10."), _c("winfo", "Support terms", "text", "Support terms or contract number (up to 300 characters).", 30),
        _c("status", "Status", "status", "Available, Assigned or In Use. Blank means Available."), _SITE, _LOC, _OIC, _LTA, _VENDOR,
        _c("svendor", "Support vendor", "vendor", "Only if a different company gives the support. Pick from the list (Master data)."), _REMARKS, _PROJECT,
    ],
    "Spare": [
        _c("desc", "Item name", "text", "Name of the spare or consumable, e.g. HDMI cable 2 m.", 28), _c("make", "Brand/Make", "text", "Brand, e.g. Belkin."),
        _c("model", "Model", "text", "Model name or number, if it has one."), _c("part", "Part number", "na", _NA),
        _c("qty", "Opening balance", "int", "How many you hold now (0 or more)."),
        _c("min", "Reorder level", "int", "A low-stock alert shows when the balance falls to this number or lower."),
        _c("use", "Description", "text", "What it is used for, e.g. Spare for meeting-room displays.", 34), _SUB, _SITE, _LOC, _OIC, _LTA, _VENDOR, _REMARKS, _PROJECT,
    ],
}


def is_required(cat: str, key: str) -> bool:
    return key in REQUIRED_IMPORT[cat]


def header_text(cat: str, c: Col) -> str:
    return c.header + (" *" if is_required(cat, c.key) else "")


def template_cols(cat: str) -> list[Col]:
    return [c for c in COLS[cat] if c.tpl]


def columns_payload() -> dict:
    return {cat: [{"k": c.key, "h": header_text(cat, c), "kind": c.kind, "req": is_required(cat, c.key), "help": c.help} for c in cols if c.tpl] for cat, cols in COLS.items()}


# ---------------------------------------------------------------- template

def _masters(db: Session) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {k: [] for k in MASTER_KIND.values()}
    for r in db.scalars(select(MasterRow).where(MasterRow.active.is_(True)).order_by(MasterRow.name)):
        if r.kind in out:
            out[r.kind].append(r.name)
    return out


# The Instructions sheet. **double stars** mark text that is shown in bold (the "do nots"). "req" / "opt" rows are the colour key.
INSTRUCTIONS = [
    ("Trackline bulk import template", "t"),
    ("", ""),
    ("1. Use the sheet that matches what is being added: Assets, Software Licenses or Spares. One, two or all three sheets can be filled in.", ""),
    ("2. Enter one item per row, starting on row 2. The colour of a header shows whether the column is needed (see the colour key below).", ""),
    ("3. Part number and Serial number **cannot be left blank**. If the item does not have one, write NA.", ""),
    ("4. Sub system, Site, LTA Reference number, Vendor / supplier, Warranty / support vendor and Status have a drop-down filled from Master data (see the 'Lists' sheet). "
     "A new value can simply be typed: after the upload, Trackline offers to add it to Master data or to switch those rows to an existing value.", ""),
    ("5. Dates can be typed in any usual way, such as 10 Nov 2026, 10/11/2026 or 2026-11-10. Excel converts them and shows them as yyyy-mm-dd. "
     "A date with slashes follows the regional settings of the computer. A cell that does not accept a date was not recognised: retype it as 2026-11-10.", ""),
    ("6. **Do not** rename the sheets, move or add columns, change the header row or edit the 'Lists' sheet. The header row is locked to prevent accidents.", ""),
    ("7. **Do not** type Item IDs. AST-, LIC- and SPR- numbers are created automatically.", ""),
    ("8. Serial numbers must be unique (NA is the only value that may repeat). An MG number can only be used once across all items.", ""),
    ("9. Item name is what the item is called. Description is optional and says what it is used for.", ""),
    ("10. Site is the building, picked from the list. Location is the room, rack or shelf inside it, for example Server room B, Rack 4.", ""),
    ("11. Vendor / supplier is who sold the item. Warranty / support vendor is only needed when a different company provides the warranty or support.", ""),
    ("12. Warranty / support end date is the date itself and drives the warranty alert. Warranty / support terms is the wording, such as a contract number.", ""),
    ("13. Assets always count as 1. Licenses use Seats. Spares use Opening balance and Reorder level.", ""),
    ("14. Status can be Available, Assigned or In Use. A blank status means Available.", ""),
    ("15. The License key is only visible to admins and inventory managers. **Do not** enter it if you are an OIC/User: it is ignored.", ""),
    ("16. The project is not in this file. It is chosen on the Import page and applies to every row.", ""),
    ("17. Up to 1,000 rows per file. Only new items are imported; existing items are not changed. Documents such as invoices cannot be imported: attach them to each item afterwards.", ""),
    ("", ""),
    ("Colour key for the column headers", "t"),
    ("Orange header with a red *  =  required. It must be filled in.", "req"),
    ("Blue header  =  optional. Leave it blank if the information is not available.", "opt"),
]


def _rich(text: str, bold_all: bool = False):
    """Turns **bold** markers into an Excel rich-text cell value."""
    if "**" not in text:
        return text
    parts = text.split("**")
    return CellRichText(*[TextBlock(InlineFont(b=True), t) if i % 2 else t for i, t in enumerate(parts) if t])


def _header_value(text: str):
    """Header text with the required-field asterisk in red."""
    if not text.endswith(" *"):
        return text
    return CellRichText(TextBlock(InlineFont(b=True), text[:-1]), TextBlock(InlineFont(b=True, color="FFFF0000"), "*"))


def template_bytes(db: Session) -> bytes:
    m = _masters(db)
    wb = Workbook()
    ins = wb.active
    ins.title = "Instructions"
    for i, (text, style) in enumerate(INSTRUCTIONS, start=1):
        c = ins.cell(row=i, column=1, value=_rich(text))
        c.alignment = Alignment(wrap_text=True, vertical="top")
        if style == "t":
            c.font = Font(bold=True, size=13)
        elif style in ("req", "opt"):
            c.fill = PatternFill("solid", fgColor="FCE9B8" if style == "req" else "E8EEFC")
    ins.column_dimensions["A"].width = 120

    lst = wb.create_sheet("Lists")
    list_col: dict[str, int] = {}
    list_len: dict[str, int] = {}
    for ci, (kind, heading) in enumerate(LIST_SHEET, start=1):
        vals = list(CREATE_STATUSES) if kind == "status" else m[MASTER_KIND[kind]]
        list_col[kind], list_len[kind] = ci, len(vals)
        lst.cell(row=1, column=ci, value=heading).font = Font(bold=True)
        for ri, v in enumerate(vals, start=2):
            lst.cell(row=ri, column=ci, value=v)
        lst.column_dimensions[get_column_letter(ci)].width = 26
    lst.cell(row=1, column=len(LIST_SHEET) + 2, value="Do not edit this sheet. It is refreshed every time you download the template.").font = Font(italic=True, color="888888")

    req_fill, opt_fill = PatternFill("solid", fgColor="FCE9B8"), PatternFill("solid", fgColor="E8EEFC")
    last = MAX_ROWS + 1
    unlocked = Protection(locked=False)
    for cat in CATEGORIES:
        ws = wb.create_sheet(SHEETS[cat])
        for ci, c in enumerate(template_cols(cat), start=1):
            cell = ws.cell(row=1, column=ci, value=_header_value(header_text(cat, c)))
            cell.font = Font(bold=True)
            cell.fill = req_fill if is_required(cat, c.key) else opt_fill
            cell.alignment = Alignment(wrap_text=True, vertical="center")
            cell.comment = Comment(c.help, "Trackline", width=260, height=70)
            ws.column_dimensions[get_column_letter(ci)].width = max(c.width, len(header_text(cat, c)) + 2)
            L = get_column_letter(ci)
            if c.kind in list_col:
                n = max(list_len[c.kind], 1)
                dv = DataValidation(type="list", formula1=f"=Lists!${get_column_letter(list_col[c.kind])}$2:${get_column_letter(list_col[c.kind])}${n + 1}", allow_blank=True)
                dv.error, dv.errorTitle, dv.showErrorMessage = "This is not in the list yet. You can keep it: Trackline will offer to add it to the list when you upload.", "Not in the list", True
                dv.errorStyle = "warning"
                ws.add_data_validation(dv)
                dv.add(f"{L}2:{L}{last}")
            elif c.kind == "date":
                dv = DataValidation(type="date", operator="greaterThan", formula1="36526", allow_blank=True)  # any real date after 1 Jan 2000: Excel converts typed dates and rejects text
                dv.error, dv.errorTitle, dv.showErrorMessage = "Excel did not recognise this as a date. Try 2026-11-10 or 10 Nov 2026.", "Not a date", True
                ws.add_data_validation(dv)
                dv.add(f"{L}2:{L}{last}")
            elif c.kind in ("int", "money"):
                dv = DataValidation(type="whole" if c.kind == "int" else "decimal", operator="greaterThanOrEqual", formula1="0", allow_blank=True)
                dv.error, dv.errorTitle, dv.showErrorMessage = "Enter a number of 0 or more.", "Not a valid number", True
                ws.add_data_validation(dv)
                dv.add(f"{L}2:{L}{last}")
            for r in range(2, last + 1):  # the data cells stay editable; everything else on the sheet is locked
                dc = ws.cell(row=r, column=ci)
                dc.protection = unlocked
                if c.kind == "date":
                    dc.number_format = "yyyy-mm-dd"
                elif c.kind in ("text", "na"):
                    dc.number_format = "@"  # keeps serial numbers like 00123 exactly as typed
        ws.row_dimensions[1].height = 32
        ws.freeze_panes = "B2"
    wb.move_sheet("Lists", offset=len(wb.sheetnames) - 1 - wb.sheetnames.index("Lists"))  # the lists sheet goes last
    for ws in wb.worksheets:
        # Locks the header row (and the Instructions and Lists sheets). There is no password, so it stops accidents, not people:
        # Review > Unprotect Sheet turns it off. Column widths and row heights can still be changed.
        ws.protection.sheet = True
        ws.protection.formatColumns = False
        ws.protection.formatRows = False
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- reading the file

def _cell_text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else format(Decimal(repr(v)), "f")
    if isinstance(v, (int, Decimal)):
        return format(v, "f") if isinstance(v, Decimal) else str(v)
    return re.sub(r"[\x00-\x08\x0b-\x1f]", "", str(v)).strip()


def _head_key(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("*", "")).strip().lower()


def parse(data: bytes) -> tuple[list[dict], list[str]]:
    """Reads the uploaded workbook into rows. Returns (rows, warnings). Nothing is checked beyond the shape of the file."""
    if len(data) > MAX_BYTES:
        raise ServiceError(413, "TOO_BIG", f"The file can be up to {MAX_BYTES // 1024 // 1024} MB.")
    if not data.startswith(b"PK\x03\x04"):
        raise ServiceError(415, "BAD_CONTENT", "That is not an Excel (.xlsx) file.")
    try:
        with zipfile.ZipFile(BytesIO(data)) as z:
            info = z.infolist()
            if "xl/workbook.xml" not in z.namelist():
                raise ServiceError(415, "BAD_CONTENT", "That is not an Excel (.xlsx) file.")
            if len(info) > 300 or sum(i.file_size for i in info) > 100 * 1024 * 1024:
                raise ServiceError(413, "TOO_BIG", "That file is too large to read safely.")
    except zipfile.BadZipFile:
        raise ServiceError(415, "BAD_CONTENT", "That is not an Excel (.xlsx) file.")
    try:
        wb = load_workbook(BytesIO(data), read_only=True, data_only=True)  # values only: formulas are never run
    except Exception:
        raise ServiceError(422, "BAD_FILE", "The file could not be read. Download a fresh template and try again.")
    rows: list[dict] = []
    warnings: list[str] = []
    found = False
    for cat in CATEGORIES:
        name = SHEETS[cat]
        if name not in wb.sheetnames:
            continue
        found = True
        ws = wb[name]
        it = ws.iter_rows(min_row=1, max_row=MAX_ROWS + 500, values_only=True)
        head = next(it, None) or ()
        by_head = {_head_key(header_text(cat, c)): c for c in template_cols(cat)}
        pos: dict[int, Col] = {}
        for idx, h in enumerate(head):
            t = _cell_text(h)
            if not t:
                continue
            col = by_head.get(_head_key(t))
            if col is None:
                warnings.append(f"Sheet '{name}': the column '{t}' is not part of the template and was ignored.")
            else:
                pos[idx] = col
        missing = [header_text(cat, c) for c in template_cols(cat) if is_required(cat, c.key) and c not in pos.values()]
        if missing:
            raise ServiceError(422, "BAD_TEMPLATE", f"Sheet '{name}' has no '{missing[0]}' column. Download a fresh template and copy your data into it.")
        for n, row in enumerate(it, start=2):
            f = {c.key: _cell_text(row[i]) if i < len(row) else "" for i, c in pos.items()}
            if not any(f.values()):
                continue
            f = {k: _date_text(v) if _kind(cat, k) == "date" else v for k, v in f.items()}
            rows.append({"key": f"{cat}-{n}", "c": cat, "n": n, "f": f})
            if len(rows) > MAX_ROWS:
                raise ServiceError(422, "TOO_MANY", f"A file can have up to {MAX_ROWS:,} rows. Split it into smaller files.")
    wb.close()
    if not found:
        raise ServiceError(422, "BAD_TEMPLATE", "This does not look like the Trackline template. Download the template and use its sheets.")
    if not rows:
        raise ServiceError(422, "EMPTY", "No rows were found. Fill in the template starting on row 2.")
    return rows, warnings


def _kind(cat: str, key: str) -> str:
    return next((c.kind for c in COLS[cat] if c.key == key), "text")


_DMY = re.compile(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$")


def _date_text(v: str) -> str:
    m = _DMY.match(v)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()  # day first
        except ValueError:
            return v
    return v


# ---------------------------------------------------------------- checking rows

@dataclass
class Context:
    masters: dict[str, dict[str, tuple[str, bool]]]  # kind -> lower name -> (name, active)
    mg_taken: dict[str, str]  # value -> item id that already has it
    serial_taken: dict[str, str]
    accepted: dict[str, dict[str, str]] = field(default_factory=dict)  # kind -> lower name -> name: new Master data the person agreed to add


def clean_new(new: dict | None) -> dict[str, list[str]]:
    """Tidies the names a person agreed to add to Master data: known kinds only, trimmed, no blanks or repeats."""
    out: dict[str, list[str]] = {}
    for kind, names in (new or {}).items():
        if kind not in set(MASTER_KIND.values()):
            continue
        seen: dict[str, str] = {}
        for n in names[:200]:
            t = re.sub(r"\s+", " ", str(n)).strip()
            if t and len(t) <= 100:
                seen.setdefault(t.lower(), t)
        if seen:
            out[kind] = list(seen.values())
    return out


def load_context(db: Session, rows: list[dict], new: dict[str, list[str]] | None = None) -> Context:
    masters_: dict[str, dict[str, tuple[str, bool]]] = {k: {} for k in MASTER_KIND.values()}
    for r in db.scalars(select(MasterRow)):
        if r.kind in masters_:
            masters_[r.kind][r.name.strip().lower()] = (r.name, r.active)
    mgs = {str(r["f"].get("mg", "")).strip() for r in rows} - {""}
    sns = {str(r["f"].get("sn", "")).strip() for r in rows if r["c"] == "Asset" and not is_na(r["f"].get("sn"))} - {""}
    mg_taken = {m: i for i, m in db.execute(select(Item.id, Item.mg_no).where(Item.mg_no.in_(mgs))).all()} if mgs else {}
    sn_taken = {s: i for i, s in db.execute(select(Item.id, Item.serial_no).where(Item.category == "Asset", Item.serial_no.in_(sns))).all()} if sns else {}
    return Context(masters_, mg_taken, sn_taken, {k: {n.lower(): n for n in v} for k, v in clean_new(new).items()})


def _check_value(cat: str, c: Col, raw: str, ctx: Context) -> tuple[str, str | None, bool]:
    """Returns (cleaned value, problem or None, whether the value is simply missing from Master data)."""
    v = (raw or "").strip()
    if not v:
        if is_required(cat, c.key):
            return "", ("Required. Write NA if there is none" if c.kind == "na" else "Required"), False
        return "", None, False
    k = c.kind
    if k == "na":
        if is_na(v):
            return "NA", None, False  # NA, n/a, N.A. all mean "none"
        k = "text"
    if k == "text":
        lim = LIMITS.get(c.key, 100)
        return (v, f"Too long (up to {lim} characters)", False) if len(v) > lim else (v, None, False)
    if k in MASTER_KIND:
        hit = ctx.masters[MASTER_KIND[k]].get(v.lower())
        if hit is None:
            added = ctx.accepted.get(MASTER_KIND[k], {}).get(v.lower())
            if added:
                return added, None, False  # the person agreed to add it to Master data
            return v, f"'{v}' is not in Master data ({MASTER_NAME[k]})", True
        if not hit[1]:
            return v, f"'{hit[0]}' is deactivated in Master data", False
        return hit[0], None, False  # use the exact spelling from Master data
    if k == "status":
        hit = next((s for s in CREATE_STATUSES if s.lower() == v.lower()), None)
        return (hit, None, False) if hit else (v, "Use Available, Assigned or In Use", False)
    if k == "date":
        try:
            d = date.fromisoformat(v)
        except ValueError:
            return v, "Use the format 2026-11-10", False
        if not 1990 <= d.year <= 2100:
            return v, "Check the year", False
        return d.isoformat(), None, False
    if k == "int":
        try:
            n = Decimal(v.replace(",", "").replace(" ", ""))
        except InvalidOperation:
            return v, "Must be a whole number", False
        if n != n.to_integral_value() or n < 0 or n > 1_000_000:
            return v, "Must be a whole number from 0 to 1,000,000", False
        if c.key == "qty" and cat == "License" and n < 1:
            return v, "A license needs at least 1 seat", False
        return str(int(n)), None, False
    if k == "money":
        try:
            n = Decimal(v.replace(",", "").replace(" ", ""))
        except InvalidOperation:
            return v, "Must be a number", False
        if n < 0 or n >= Decimal(10) ** 12:
            return v, "Must be 0 or more", False
        if n != n.quantize(Decimal("0.01")):
            return v, "Use at most 2 decimals", False
        return format(n.quantize(Decimal("0.01")), "f"), None, False
    return v, None, False


def validate_rows(rows: list[dict], ctx: Context, project: str = "") -> list[dict]:
    """Checks every row. Returns the rows with `f` tidied up and `e` = {field: problem}. A row with an empty `e` is ready to import.
    `project` is the one project picked on the Import page; it is applied to every row (rows that already carry one, from an approval, keep theirs)."""
    out: list[dict] = []
    seen_mg: dict[str, str] = {}
    seen_sn: dict[str, str] = {}
    for r in rows:
        cat = r["c"]
        f_in = r.get("f", {})
        f: dict[str, str] = {}
        e: dict[str, str] = {}
        u: list[str] = []  # fields whose value is just not in Master data yet
        for c in COLS[cat]:
            raw = (project or str(f_in.get("project", "") or "")) if c.key == "project" else str(f_in.get(c.key, "") or "")
            v, problem, unknown = _check_value(cat, c, raw, ctx)
            f[c.key] = v
            if problem:
                e[c.key] = problem
            if unknown:
                u.append(c.key)
        where = f"row {r['n']} on '{SHEETS[cat]}'"
        if f.get("mg") and "mg" not in e:
            if f["mg"] in ctx.mg_taken:
                e["mg"] = f"Already used by {ctx.mg_taken[f['mg']]}"
            elif f["mg"] in seen_mg:
                e["mg"] = f"Same MG No as {seen_mg[f['mg']]}"
            else:
                seen_mg[f["mg"]] = where
        if cat == "Asset" and f.get("sn") and not is_na(f["sn"]) and "sn" not in e:  # NA means "no serial number": it may repeat
            if f["sn"] in ctx.serial_taken:
                e["sn"] = f"Already used by {ctx.serial_taken[f['sn']]}"
            elif f["sn"] in seen_sn:
                e["sn"] = f"Same serial number as {seen_sn[f['sn']]}"
            else:
                seen_sn[f["sn"]] = where
        out.append({"key": r["key"], "c": cat, "n": r["n"], "f": f, "e": e, "u": u})
    return out


def restrict_projects(results: list[dict], allowed: set[str]) -> list[dict]:
    """For an OIC/User: a row must use a project they are assigned to (so they can see it afterwards), and they cannot enter license keys."""
    for r in results:
        v = (r["f"].get("project") or "").strip()
        if not v:
            r["e"].setdefault("project", "Choose one of your projects on the Import page")
        elif v.lower() not in allowed and "project" not in r["e"]:
            r["e"]["project"] = "Not one of your assigned projects"
        r["f"]["lkey"] = ""
    return results


# ---------------------------------------------------------------- saving

def summary_counts(rows: list[dict]) -> dict[str, int]:
    return {PLURAL[c]: sum(1 for r in rows if r["c"] == c) for c in CATEGORIES}


def summary_text(rows: list[dict], new: dict[str, list[str]] | None = None) -> str:
    n = summary_counts(rows)
    extra = sum(len(v) for v in (new or {}).values())
    return f"Import {len(rows)} items from Excel ({n['assets']} assets, {n['licenses']} licenses, {n['spares']} spares)" + (f" and add {extra} new Master data entr{'y' if extra == 1 else 'ies'}" if extra else "")


def used_new(rows: list[dict], ctx: Context) -> dict[str, list[str]]:
    """Of the Master data the person agreed to add, only what the given (valid) rows actually use."""
    used: dict[str, dict[str, str]] = {}
    for r in rows:
        for c in COLS[r["c"]]:
            if c.kind not in MASTER_KIND:
                continue
            kind, v = MASTER_KIND[c.kind], (r["f"].get(c.key) or "")
            if v and v.lower() not in ctx.masters[kind] and v.lower() in ctx.accepted.get(kind, {}):
                used.setdefault(kind, {})[v.lower()] = v
    return {k: sorted(v.values(), key=str.lower) for k, v in used.items()}


def create_all(db: Session, actor_name: str, actor: User | None, rows: list[dict], ip: str | None, by: str | None = None, summary: str | None = None,
               new: dict[str, list[str]] | None = None) -> dict:
    """Saves already-checked rows in the caller's transaction (the caller commits). All or nothing.
    `new` is Master data to add first (names the person agreed to create); it is created in the same transaction."""
    for kind, names in (new or {}).items():
        for n in names:
            masters.create(db, actor, kind, n, {}, ip, commit=False, actor_name=actor_name)
    order = {c: i for i, c in enumerate(CATEGORIES)}
    ids: dict[str, list[str]] = {c: [] for c in CATEGORIES}
    for r in sorted(rows, key=lambda x: (order[x["c"]], x["n"])):
        o = items.validate_create(db, r["c"], r["f"], importing=True)  # the same rules as the Add item form (the project may be left for later)
        ids[r["c"]].append(items.create(db, actor_name, actor, r["c"], o, ip, by=by, note="Imported from Excel", log_audit=False))
    flat = [i for c in CATEGORIES for i in ids[c]]
    audit.add(db, actor_id=actor.id if actor else None, actor=actor_name, action="items_imported", target=None,
              detail=((summary or f"Imported {len(flat)} items from Excel") + (f" · {flat[0]} to {flat[-1]}" if flat else ""))[:200], ip=ip)
    return {"created": len(flat), "ids": {PLURAL[c]: ids[c] for c in CATEGORIES}, "masters_created": new or {}}
