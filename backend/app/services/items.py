from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import Integer, cast, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ServiceError
from app.core.timefmt import fmt
from app.models import Item, ItemHistory, ItemProject, StockMovement, User
from app.repositories import audit
from app.services import access
from app.models import MasterRow
from app.services.rules import (ACTIONS, BASE, CATEGORIES, CREATE_STATUSES, LICENSE_STATUSES, CURRENCIES, DATE_FIELDS, LABEL, LIMITS, LIST_FIELDS, NA_FIELDS, NUM_FIELDS, PREFIX, REQUIRED,
                                REQUIRED_IMPORT, STAFF_ONLY, TEXT_FIELDS, can_do, is_na)

# frontend field name -> model attribute
ATTR = {"desc": "description", "make": "make", "model": "model", "sn": "serial_no", "part": "part_no", "lkey": "license_key", "mg": "mg_no",
        "vendor": "vendor", "svendor": "support_vendor", "sub": "sub_system", "site": "site", "lta": "lta_ref", "loc": "location",
        "oic": "oic", "user": "used_by", "dept": "department", "remarks": "remarks", "qty": "qty", "min": "min_qty", "cost": "cost", "cur": "currency",
        "date": "purchase_date", "due": "expiry_date", "wstart": "support_start", "wdue": "warranty_expiry", "winfo": "warranty_info", "use": "purpose"}


def _iso(d: date | None) -> str:
    return d.isoformat() if d else ""


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _num(v: Decimal | int | None) -> int | float | str:
    if v is None:
        return ""
    return int(v) if v == int(v) else float(v)


def sees_secrets(user: User | None) -> bool:
    """Only admins and inventory managers may read Grant Numbers."""
    return user is not None and user.role in ("admin", "manager")


def to_out(i: Item, hist: list[ItemHistory], staff: bool = False) -> dict:
    """The JSON shape the frontend already understands. `staff` controls Grant Number visibility."""
    return {
        "id": i.id, "c": i.category, "desc": i.description, "make": i.make or "", "model": i.model or "", "sn": i.serial_no or "", "part": i.part_no or "",
        "lkey": (i.license_key or "") if staff else "", "mg": i.mg_no or "",
        "qty": i.qty, "min": i.min_qty, "date": _iso(i.purchase_date), "cost": _num(i.cost), "cur": i.currency or "SGD", "projects": i.projects, "vendor": i.vendor or "",
        "svendor": i.support_vendor or "", "sub": i.sub_system or "", "site": i.site or "", "lta": i.lta_ref or "",
        "due": _iso(i.expiry_date), "wstart": _iso(i.support_start), "wdue": _iso(i.warranty_expiry), "winfo": i.warranty_info or "", "use": i.purpose or "", "status": i.status,
        "loc": i.location or "", "oic": i.oic or "", "user": i.used_by or "", "dept": i.department or "",
        "remarks": i.remarks or "", "active": i.active,
        "hist": [{"t": fmt(h.at), "a": h.action, "n": h.note or "", "by": h.by or ""} for h in hist],
    }


def _history(db: Session, item_id: str, action: str, note: str, by: str) -> None:
    db.add(ItemHistory(item_id=item_id, action=action[:40], note=note[:500], by=by[:120]))


def expire_licenses(db: Session) -> None:
    rows = db.scalars(select(Item).where(Item.category == "License", Item.active.is_(True), Item.status == "Active",
                                         Item.expiry_date < _today())).all()
    for i in rows:
        i.status = "Inactive"
        _history(db, i.id, "Expired", "Passed expiry date", "System")
    if rows:
        db.commit()


def list_all(db: Session, user: User | None = None) -> list[dict]:
    """Every item, or for an OIC/User only the items in their assigned projects."""
    expire_licenses(db)
    q = select(Item).order_by(Item.id)
    if user is not None and user.role == "oic":
        q = q.where(Item.project_rows.any(func.lower(func.trim(ItemProject.project)).in_(sorted(access.assigned(user)) or [""])))
    rows = db.scalars(q).all()
    hq = select(ItemHistory).order_by(ItemHistory.at.desc(), ItemHistory.id.desc())
    if user is not None and user.role == "oic":
        hq = hq.where(ItemHistory.item_id.in_([i.id for i in rows] or [""]))
    hist: dict[str, list[ItemHistory]] = {}
    for h in db.scalars(hq):
        hist.setdefault(h.item_id, []).append(h)
    staff = sees_secrets(user)
    return [to_out(i, hist.get(i.id, []), staff) for i in rows]


def get_model(db: Session, item_id: str) -> Item:
    i = db.get(Item, item_id)
    if i is None:
        raise ServiceError(404, "NOT_FOUND", "Item not found.")
    return i


def get_out(db: Session, item_id: str, user: User | None = None) -> dict:
    i = get_model(db, item_id)
    if user is not None:
        access.require_visible(user, i)
    h = db.scalars(select(ItemHistory).where(ItemHistory.item_id == item_id).order_by(ItemHistory.at.desc(), ItemHistory.id.desc())).all()
    return to_out(i, list(h), sees_secrets(user))


def movements(db: Session, user: User, item_id: str) -> list[dict]:
    """The stock in / stock out log of one spare, newest first."""
    i = get_model(db, item_id)
    access.require_visible(user, i)
    rows = db.scalars(select(StockMovement).where(StockMovement.item_id == item_id).order_by(StockMovement.at.desc(), StockMovement.id.desc())).all()
    return [{"id": m.id, "at": fmt(m.at), "dir": m.direction, "qty": m.qty, "balance": m.balance_after, "why": m.reason or "", "to": m.issued_to or "",
             "note": m.remarks or "", "by": m.by or ""} for m in rows]


# ---------- cleaning input ----------

def _clean_projects(v) -> list[str]:
    """A list of project names (or one name, or nothing). Duplicates are dropped."""
    names = [] if v in (None, "") else (list(v) if isinstance(v, (list, tuple)) else [v])
    out: list[str] = []
    for n in names:
        n = str(n).strip()
        if not n:
            continue
        if len(n) > 100:
            raise ServiceError(422, "TOO_LONG", "A project name can be up to 100 characters.")
        if n.lower() not in {x.lower() for x in out}:
            out.append(n)
    if len(out) > 30:
        raise ServiceError(422, "TOO_MANY", "An item can be in up to 30 projects.")
    return out


def _set_projects(item: Item, names: list[str]) -> None:
    keep = {n.lower(): n for n in names}
    for r in list(item.project_rows):
        if r.project.lower() not in keep:
            item.project_rows.remove(r)
    have = {r.project.lower() for r in item.project_rows}
    for n in names:
        if n.lower() not in have:
            item.project_rows.append(ItemProject(project=n))


def _clean(fields: dict, category: str) -> dict:
    """Returns {frontend key: python value}. Blank text becomes None. Unknown keys are ignored."""
    out: dict = {}
    for k in TEXT_FIELDS:
        if k in fields:
            v = fields[k]
            v = None if v is None else str(v).strip()
            if k in NA_FIELDS and v and is_na(v):
                v = "NA"  # NA, n/a, N.A. all mean "none"
            if v and len(v) > LIMITS[k]:
                names = {"winfo": "Warranty / support terms", "use": "Description"}
                raise ServiceError(422, "TOO_LONG", f"{names.get(k, LABEL.get(k, k.title()))} can be up to {LIMITS[k]} characters.")
            if k == "cur":
                v = v.upper() if v else None
                if not v:
                    continue  # blank keeps the current currency (SGD for a new item)
                if v not in CURRENCIES:
                    raise ServiceError(422, "BAD_CURRENCY", "Choose a currency from the list.")
            out[k] = v or None
    if "project" in fields:
        out["project"] = _clean_projects(fields["project"])
    for k in NUM_FIELDS:
        if k in fields:
            v = fields[k]
            if v in (None, ""):
                out[k] = None
                continue
            try:
                n = Decimal(str(v))
            except InvalidOperation:
                raise ServiceError(422, "BAD_NUMBER", f"{LABEL.get(k, k.title())} must be a number.")
            if n < 0:
                raise ServiceError(422, "BAD_NUMBER", f"{LABEL.get(k, k.title())} cannot be negative.")
            if k in ("qty", "min"):
                if n != n.to_integral_value():
                    raise ServiceError(422, "BAD_NUMBER", f"{LABEL.get(k)} must be a whole number.")
                n = int(n)
                if k == "qty" and category == "License" and n < 1:
                    raise ServiceError(422, "BAD_NUMBER", "A license needs a quantity of at least 1.")
            out[k] = n
    for k in DATE_FIELDS:
        if k in fields:
            v = fields[k]
            if v in (None, ""):
                out[k] = None
                continue
            try:
                out[k] = date.fromisoformat(str(v))
            except ValueError:
                raise ServiceError(422, "BAD_DATE", "Dates must look like 2026-11-10.")
    if "status" in fields and fields["status"] not in (None, ""):
        statuses = LICENSE_STATUSES if category == "License" else CREATE_STATUSES
        if fields["status"] in statuses:
            out["status"] = fields["status"]
        elif category == "License":
            raise ServiceError(422, "BAD_STATUS", "License status must be Active or Inactive.")
    return out


def _check_duplicates(db: Session, category: str, o: dict, self_id: str | None) -> None:
    if o.get("mg"):
        q = select(Item.id).where(Item.mg_no == o["mg"])
        if self_id:
            q = q.where(Item.id != self_id)
        if db.scalar(q.limit(1)):
            raise ServiceError(409, "DUPLICATE", "That MSI Contract Reference already exists.")
    if category == "Asset" and o.get("sn") and not is_na(o["sn"]):  # NA means "no serial number": it may repeat
        q = select(Item.id).where(Item.category == "Asset", Item.serial_no == o["sn"])
        if self_id:
            q = q.where(Item.id != self_id)
        if db.scalar(q.limit(1)):
            raise ServiceError(409, "DUPLICATE", "That serial number already exists.")


# Which categories a field belongs to (A = Asset, L = License, S = Spare). A field sent for another category is ignored.
APPLIES = {"sn": "A", "part": "AS", "lkey": "L", "svendor": "AL", "wstart": "A"}


def _applicable(category: str, o: dict) -> dict:
    for k, cats in APPLIES.items():
        if k in o and category[0] not in cats:
            del o[k]
    return o


def _check_lists(db: Session, o: dict, current: Item | None = None) -> dict:
    """Sub system, Site and Client Reference Number must use Master data values."""
    for k, kind in LIST_FIELDS.items():
        v = o.get(k)
        if not v:
            continue
        have = getattr(current, ATTR[k], None) if current is not None else None
        if have and have.lower() == v.lower():
            o[k] = have
            continue
        row = db.scalar(select(MasterRow).where(MasterRow.kind == kind, func.lower(MasterRow.name) == v.lower()))
        if row is None or not row.active:
            raise ServiceError(422, "NOT_IN_LIST", f"{LABEL[k]} '{v}' is not in the list. An admin or inventory manager can add it under Master data.")
        o[k] = row.name
    return o


def _missing_text(keys: list[str]) -> str:
    text_ = ", ".join(LABEL[k] for k in keys)
    return f"Fill in: {text_}" + (". Write NA for a part or serial number the item does not have." if any(k in NA_FIELDS for k in keys) else "")


def validate_create(db: Session, category: str, fields: dict, importing: bool = False) -> dict:
    """`importing` is a bulk import (no project column; the project is picked on the Import page)."""
    if category not in CATEGORIES:
        raise ServiceError(422, "BAD_CATEGORY", "Category must be Asset, License or Spare.")
    o = _applicable(category, _clean(fields, category))
    missing = [k for k in (REQUIRED_IMPORT if importing else REQUIRED)[category] if o.get(k) in (None, "")]
    if missing:
        raise ServiceError(422, "MISSING", _missing_text(missing))
    _check_lists(db, o)
    _check_duplicates(db, category, o, None)
    return o


def validate_update(db: Session, item_id: str, fields: dict) -> dict:
    i = get_model(db, item_id)
    o = _applicable(i.category, _clean(fields, i.category))
    if i.category != "License":
        o.pop("status", None)
        o.pop("qty", None)  # assets are always 1; spare balances move through stock in / out
    for k in REQUIRED[i.category]:
        if k in o and o[k] in (None, "", []):
            raise ServiceError(422, "MISSING", f"{LABEL[k]} is required." + (" Write NA if the item has none." if k in NA_FIELDS else ""))
    _check_lists(db, o, i)
    _check_duplicates(db, i.category, o, item_id)
    return o


# ---------- create / update ----------

def _next_id(db: Session, category: str) -> str:
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext('trackline-item-id'))"))
    p = PREFIX[category]
    top = db.scalar(select(func.max(cast(func.substr(Item.id, 5), Integer))).where(Item.category == category)) or 0
    return f"{p}-{max(BASE[category], top) + 1:04d}"


def create(db: Session, actor_name: str, actor: User | None, category: str, o: dict, ip: str | None, by: str | None = None,
           note: str = "Added to the register", log_audit: bool = True) -> str:
    item_id = _next_id(db, category)
    default_status = "Active" if category == "License" else "Available"
    item = Item(id=item_id, category=category, status=o.get("status", default_status), active=True, qty=o.get("qty") if o.get("qty") is not None else 1,
                min_qty=o.get("min") or 0, updated_at=func.now())
    for k, attr in ATTR.items():
        if k in o and k not in ("qty", "min"):
            setattr(item, attr, o[k])
    if category == "Asset":
        item.qty = 1
    _set_projects(item, o.get("project") or [])
    try:
        db.add(item)
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ServiceError(409, "DUPLICATE", "That serial number or MSI Contract Reference already exists.")
    _history(db, item_id, "Created", note, by or actor_name)
    if log_audit:  # a bulk import writes one audit line for the whole file instead
        audit.add(db, actor_id=actor.id if actor else None, actor=actor_name, action="item_created", target=item_id, detail=(o.get("desc") or "")[:200], ip=ip)
    return item_id


def _same(a, b) -> bool:
    if a in (None, "") and b in (None, ""):
        return True
    if isinstance(a, (int, float, Decimal)) and isinstance(b, (int, float, Decimal)):
        return Decimal(str(a)) == Decimal(str(b))
    return str(a if a is not None else "") == str(b if b is not None else "")


def update(db: Session, actor_name: str, actor: User | None, item_id: str, o: dict, ip: str | None, by: str | None = None) -> str:
    i = get_model(db, item_id)
    before = to_out(i, [], staff=True)
    changed = []
    for k, v in o.items():
        if k == "project":
            if sorted(x.lower() for x in v) != sorted(x.lower() for x in i.projects):
                changed.append(k)
            _set_projects(i, v)
            continue
        attr = ATTR[k]
        cur = getattr(i, attr)
        cur_cmp = before[k] if k in before else cur
        new_cmp = v.isoformat() if isinstance(v, date) else v
        if not _same(cur_cmp, new_cmp):
            changed.append(k)
        setattr(i, attr, v)
    if changed:
        i.updated_at = func.now()
        _history(db, item_id, "Edited", "Changed: " + ", ".join(changed), by or actor_name)
        audit.add(db, actor_id=actor.id if actor else None, actor=actor_name, action="item_updated", target=item_id, detail=", ".join(changed), ip=ip)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ServiceError(409, "DUPLICATE", "That serial number or MSI Contract Reference already exists.")
    return item_id


# ---------- actions ----------

def _clean_action(action: str, data: dict) -> dict[str, str]:
    a = ACTIONS[action]
    d = {k: str(data[k]).strip() for k in a.fields if k in data and data[k] is not None}
    missing = [k for k in a.required if not d.get(k)]
    if missing:
        raise ServiceError(422, "MISSING", "Fill in all required fields.")
    return d


def check_action(db: Session, item_id: str, action: str, data: dict) -> dict[str, str]:
    """Validates without changing anything. Returns the cleaned data."""
    if action not in ACTIONS:
        raise ServiceError(422, "BAD_ACTION", "Unknown action.")
    i = get_model(db, item_id)
    if not can_do(i.category, i.status, i.active, action):
        raise ServiceError(409, "NOT_ALLOWED", "This action is not allowed for the item in its current state.")
    d = _clean_action(action, data)
    if action in ("in", "out"):
        try:
            q = Decimal(d["q"])
        except InvalidOperation:
            q = Decimal(0)
        if q <= 0 or q != q.to_integral_value():
            raise ServiceError(422, "BAD_NUMBER", "Quantity must be a whole number above zero.")
        q = int(q)
        d["q"] = str(q)
        if action == "out" and q > i.qty:
            raise ServiceError(409, "NOT_ENOUGH", f"Only {i.qty} units on hand.")
    if action == "renew":
        try:
            new = date.fromisoformat(d["due"])
        except ValueError:
            raise ServiceError(422, "BAD_DATE", "Dates must look like 2026-11-10.")
        if i.expiry_date and new <= i.expiry_date:
            raise ServiceError(409, "BAD_DATE", f"New expiry must be later than {i.expiry_date.isoformat()}.")
    if d.get("cost"):
        try:
            if Decimal(d["cost"]) < 0:
                raise ValueError
        except (InvalidOperation, ValueError):
            raise ServiceError(422, "BAD_NUMBER", "Renewal cost must be a positive number.")
    if d.get("cur"):
        d["cur"] = d["cur"].upper()
        if d["cur"] not in CURRENCIES:
            raise ServiceError(422, "BAD_CURRENCY", "Choose a currency from the list.")
    return d


def run_action(db: Session, actor_name: str, actor: User | None, item_id: str, action: str, data: dict, ip: str | None, by: str | None = None) -> str:
    d = check_action(db, item_id, action, data)
    i = get_model(db, item_id)
    a = ACTIONS[action]
    n = " · ".join(x for x in [
        d.get("who") and f"To {d['who']}{' / ' + d['dept'] if d.get('dept') else ''}",
        d.get("user") and f"To {d['user']}",
        d.get("loc") and f"Location: {d['loc']}",
        d.get("why") and f"Reason: {d['why']}",
        d.get("cost") and f"Cost: {d.get('cur') or 'SGD'} {d['cost']}",
        d.get("rem"),
    ] if x)
    if "who" in d:
        i.used_by = d["who"]
        i.department = d.get("dept") or None
    if action == "return":
        i.used_by = None
        i.department = None
    if d.get("loc"):
        i.location = d["loc"]
    if action == "renew":
        i.expiry_date = date.fromisoformat(d["due"])
        n = f"New expiry {d['due']}" + (f" · {n}" if n else "")
        i.status = "Active"
    if action in ("in", "out"):
        q = int(d["q"]) * (1 if action == "in" else -1)
        i.qty += q
        db.add(StockMovement(item_id=item_id, direction=action, qty=abs(q), balance_after=i.qty, reason=(d.get("why") or None) and d["why"][:200],
                             issued_to=(d.get("user") or None) and d["user"][:100], remarks=(d.get("rem") or None) and d["rem"][:500], by=(by or actor_name)[:120]))
        n = f"{'+' if q > 0 else '−'}{abs(q)} · Balance {i.qty}" + (f" · {n}" if n else "")
    if action == "dispose" and i.category == "License":
        i.status = "Inactive"
    elif a.to and i.category != "License":
        i.status = a.to
    if action == "off":
        i.active = False
    if action == "on":
        i.active = True
    i.updated_at = func.now()
    _history(db, item_id, a.title, n, by or actor_name)
    audit.add(db, actor_id=actor.id if actor else None, actor=actor_name, action="item_action", target=item_id, detail=action, ip=ip)
    return item_id
