"""Business rules for inventory items. Mirrors what used to live in frontend/src/lib/rules.ts; the server is now the authority."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ActionDef:
    title: str
    fields: tuple[str, ...]  # form fields the action accepts
    required: tuple[str, ...] = ()
    cats: tuple[str, ...] | None = None
    frm: tuple[str, ...] | None = None  # statuses the action can start from
    to: str | None = None


AL = ("Asset", "License")
ACTIONS: dict[str, ActionDef] = {
    "assign": ActionDef("Assign", ("who", "dept", "loc", "rem"), ("who",), AL, ("Available",), "Assigned"),
    "use": ActionDef("Mark in use", ("rem",), (), AL, ("Assigned",), "In Use"),
    "transfer": ActionDef("Transfer", ("who", "dept", "loc", "rem"), ("who",), AL, ("Assigned", "In Use")),
    "return": ActionDef("Return", ("loc", "rem"), (), AL, ("Assigned", "In Use"), "Available"),
    "repair": ActionDef("Send for repair", ("rem",), (), ("Asset",), ("Available", "Assigned", "In Use"), "Under Repair"),
    "fixed": ActionDef("Repair completed", ("loc", "rem"), (), ("Asset",), ("Under Repair",), "Available"),
    "renew": ActionDef("Record renewal", ("due", "cost", "cur", "rem"), ("due",), ("License",), ("Available", "Assigned", "In Use", "Expired")),
    "in": ActionDef("Stock in", ("q", "why", "rem"), ("q", "why"), ("Spare",), ("Available",)),
    "out": ActionDef("Stock out", ("q", "why", "user", "rem"), ("q", "why"), ("Spare",), ("Available",)),
    "dispose": ActionDef("Dispose", ("rem",), ("rem",), AL, ("Available", "Under Repair", "Expired"), "Disposed"),
    "off": ActionDef("Deactivate", ("rem",)),
    "on": ActionDef("Reactivate", ("rem",)),
}

CATEGORIES = ("Asset", "License", "Spare")
PREFIX = {"Asset": "AST", "License": "LIC", "Spare": "SPR"}
BASE = {"Asset": 1000, "License": 200, "Spare": 300}
CREATE_STATUSES = ("Available", "Assigned", "In Use")
LICENSE_STATUSES = ("Active", "Inactive")

# Fields people may send when adding or editing an item (keys are the names the frontend uses).
TEXT_FIELDS = ("desc", "make", "model", "sn", "part", "lkey", "mg", "vendor", "svendor", "sub", "site", "lta", "loc", "oic", "user", "dept", "remarks", "winfo", "use", "cur")
NUM_FIELDS = ("qty", "min", "cost")
DATE_FIELDS = ("date", "due", "wstart", "wdue")

# Required on create, by category. Part number and serial number must be filled in too: NA means "it has none".
REQUIRED = {
    "Asset": ("desc", "make", "model", "part", "sn", "sub", "mg", "loc", "oic"),
    "License": ("desc", "make", "qty", "sub", "oic", "due"),
    "Spare": ("desc", "make", "part", "qty", "min", "sub", "loc", "oic"),
}
# A project is optional: an item can belong to several projects or none. A bulk import has no project column: the person picks one project for the whole file (or none).
REQUIRED_IMPORT = {c: tuple(k for k in v if k != "project") for c, v in REQUIRED.items()}
LABEL = {"desc": "Item name", "make": "Brand / make", "model": "Model", "part": "Part number", "sn": "Serial number", "sub": "Sub system", "mg": "MSI Contract Reference",
         "project": "Project", "loc": "Location (e.g. rack number)", "oic": "MSI OIC", "qty": "Quantity", "min": "Threshold", "due": "Expiry",
         "site": "Site", "lta": "Client Reference Number", "lkey": "Grant Number", "cur": "Currency"}

# Fields whose value must be one of the names in a Master data list (the lists can be extended in the app).
LIST_FIELDS = {"sub": "subsystems", "site": "sites", "lta": "lta_refs"}
NA_FIELDS = ("sn", "part")  # NA ("none") is the only way to leave these empty
STAFF_ONLY = ("lkey",)  # only admins and inventory managers may read or write these
CURRENCIES = ("SGD", "USD", "EUR", "GBP", "AUD", "NZD", "MYR", "IDR", "THB", "VND", "PHP", "INR", "CNY", "HKD", "JPY", "KRW", "TWD", "CAD", "CHF", "AED")
LIMITS = {"desc": 200, "use": 500, "make": 100, "model": 100, "sn": 120, "part": 120, "lkey": 200, "mg": 50, "winfo": 300, "oic": 100, "user": 100, "project": 100,
          "vendor": 100, "svendor": 100, "sub": 100, "site": 100, "lta": 100, "loc": 100, "dept": 100, "remarks": 1000, "cur": 3}


def is_na(v: object) -> bool:
    return str(v or "").strip().lower() in ("na", "n/a", "n.a.", "n.a")


def can_do(category: str, status: str, active: bool, action: str) -> bool:
    a = ACTIONS[action]
    if action == "on":
        return not active
    if not active or (a.cats is not None and category not in a.cats):
        return False
    if category == "License":
        if action in ("assign", "use", "transfer", "return"):
            return status == "Active"
        if action in ("renew", "dispose"):
            return status in LICENSE_STATUSES
        return a.frm is None or status in a.frm
    return a.frm is None or status in a.frm
