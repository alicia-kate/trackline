"""Vendor contracts and their documents.

A vendor can have many contracts (a service contract, a maintenance contract, an amendment ...) and each contract can hold several documents.
Contracts are commercial records, so only admins and inventory managers see or change them; deleting a document is admin only.
"""
from datetime import date, datetime, timezone
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import storage
from app.core.errors import ServiceError
from app.core.timefmt import fmt
from app.models import ContractDocument, MasterRow, User, VendorContract
from app.repositories import audit

# What people pick  ->  folder name on disk
DOC_TYPES = {"Contract": "Contract", "Amendment": "Amendment", "SLA": "SLA", "Quotation": "Quotation", "Other": "Other"}


def _iso(d: date | None) -> str:
    return d.isoformat() if d else ""


def _date(v: str, label: str) -> date | None:
    v = (v or "").strip()
    if not v:
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise ServiceError(422, "BAD_DATE", f"{label} must be a date.") from None


def _vendor(db: Session, vendor_id: int) -> MasterRow:
    v = db.get(MasterRow, vendor_id)
    if v is None or v.kind != "vendors":
        raise ServiceError(404, "NOT_FOUND", "Vendor not found.")
    return v


def _contract(db: Session, contract_id: int) -> VendorContract:
    c = db.get(VendorContract, contract_id)
    if c is None:
        raise ServiceError(404, "NOT_FOUND", "Contract not found.")
    return c


def _doc_out(d: ContractDocument) -> dict:
    return {"id": d.id, "docType": d.doc_type, "name": d.original_name, "type": d.content_type, "size": d.size_bytes, "by": d.uploaded_by, "at": fmt(d.uploaded_at)}


def _out(c: VendorContract, docs: list[ContractDocument]) -> dict:
    return {"id": c.id, "vendorId": c.vendor_id, "ref": c.ref_no, "title": c.title or "", "start": _iso(c.start_date), "end": _iso(c.end_date),
            "remarks": c.remarks or "", "active": c.active, "by": c.created_by, "docs": [_doc_out(d) for d in docs]}


def _clean(data: dict) -> dict:
    ref = str(data.get("ref", "")).strip()
    if not ref:
        raise ServiceError(422, "MISSING", "Contract reference is required.")
    title, remarks = str(data.get("title", "")).strip(), str(data.get("remarks", "")).strip()
    if len(ref) > 100 or len(title) > 200 or len(remarks) > 1000:
        raise ServiceError(422, "TOO_LONG", "Reference can be up to 100 characters, title 200 and remarks 1000.")
    start, end = _date(data.get("start", ""), "Start date"), _date(data.get("end", ""), "End date")
    if start and end and end < start:
        raise ServiceError(422, "BAD_DATES", "The end date cannot be before the start date.")
    return {"ref_no": ref, "title": title or None, "start_date": start, "end_date": end, "remarks": remarks or None}


def list_for_vendor(db: Session, vendor_id: int) -> list[dict]:
    _vendor(db, vendor_id)
    contracts = list(db.scalars(select(VendorContract).where(VendorContract.vendor_id == vendor_id).order_by(VendorContract.active.desc(), VendorContract.end_date.desc().nulls_last(), VendorContract.id.desc())))
    docs: dict[int, list[ContractDocument]] = {c.id: [] for c in contracts}
    if contracts:
        for d in db.scalars(select(ContractDocument).where(ContractDocument.contract_id.in_(list(docs)), ContractDocument.status == "active").order_by(ContractDocument.id)):
            docs[d.contract_id].append(d)
    return [_out(c, docs[c.id]) for c in contracts]


def _one(db: Session, c: VendorContract) -> dict:
    docs = db.scalars(select(ContractDocument).where(ContractDocument.contract_id == c.id, ContractDocument.status == "active").order_by(ContractDocument.id))
    return _out(c, list(docs))


def create(db: Session, user: User, vendor_id: int, data: dict, ip: str | None) -> dict:
    v = _vendor(db, vendor_id)
    o = _clean(data)
    exists = db.scalar(select(VendorContract.id).where(VendorContract.vendor_id == vendor_id, func.lower(VendorContract.ref_no) == o["ref_no"].lower()))
    if exists:
        raise ServiceError(409, "DUPLICATE", f"{v.name} already has a contract with that reference.")
    c = VendorContract(vendor_id=vendor_id, created_by=user.username, **o)
    db.add(c)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ServiceError(409, "DUPLICATE", f"{v.name} already has a contract with that reference.") from None
    audit.add(db, actor_id=user.id, actor=user.username, action="contract_created", target=v.name, detail=o["ref_no"], ip=ip)
    db.commit()
    return _one(db, c)


def update(db: Session, user: User, contract_id: int, data: dict, active: bool | None, ip: str | None) -> dict:
    c = _contract(db, contract_id)
    o = _clean(data)
    other = db.scalar(select(VendorContract.id).where(VendorContract.vendor_id == c.vendor_id, VendorContract.id != c.id, func.lower(VendorContract.ref_no) == o["ref_no"].lower()))
    if other:
        raise ServiceError(409, "DUPLICATE", "This vendor already has another contract with that reference.")
    for k, v in o.items():
        setattr(c, k, v)
    if active is not None:
        c.active = active
    audit.add(db, actor_id=user.id, actor=user.username, action="contract_updated", target=_vendor(db, c.vendor_id).name, detail=c.ref_no, ip=ip)
    db.commit()
    return _one(db, c)


def upload(db: Session, user: User, contract_id: int, doc_type: str, filename: str, stream: BinaryIO, ip: str | None) -> dict:
    c = _contract(db, contract_id)
    if doc_type not in DOC_TYPES:
        raise ServiceError(422, "BAD_DOC_TYPE", "Choose a document type.")
    original = Path(filename.replace("\\", "/")).name.strip()[:255] or "document"
    rel, ctype, size, sha = storage.save(stream, original, f"Vendors/{c.vendor_id}/Contract-{c.id}/{DOC_TYPES[doc_type]}")
    d = ContractDocument(contract_id=c.id, doc_type=doc_type, original_name=original, stored_path=rel, content_type=ctype, size_bytes=size, sha256=sha, uploaded_by=user.username)
    db.add(d)
    audit.add(db, actor_id=user.id, actor=user.username, action="contract_document_uploaded", target=_vendor(db, c.vendor_id).name, detail=f"{c.ref_no}: {original} ({doc_type})", ip=ip)
    db.commit()
    return _doc_out(d)


def _active_doc(db: Session, doc_id: int) -> ContractDocument:
    d = db.get(ContractDocument, doc_id)
    if d is None or d.status != "active":
        raise ServiceError(404, "NOT_FOUND", "Document not found.")
    return d


def get_file(db: Session, doc_id: int) -> tuple[ContractDocument, Path]:
    d = _active_doc(db, doc_id)
    p = storage.resolve(d.stored_path)
    if not p.is_file():
        raise ServiceError(404, "FILE_MISSING", "The file is missing from the storage folder. Ask an admin to check the storage folder.")
    return d, p


def delete_doc(db: Session, admin: User, doc_id: int, ip: str | None) -> None:
    d = _active_doc(db, doc_id)
    c = _contract(db, d.contract_id)
    d.status, d.deleted_by, d.deleted_at = "deleted", admin.username, datetime.now(timezone.utc)
    audit.add(db, actor_id=admin.id, actor=admin.username, action="contract_document_deleted", target=_vendor(db, c.vendor_id).name, detail=f"{c.ref_no}: {d.original_name}", ip=ip)
    db.commit()


def delete(db: Session, admin: User, contract_id: int, ip: str | None) -> None:
    """Removes a contract and its document records. The files themselves stay in the storage folder."""
    c = _contract(db, contract_id)
    name = _vendor(db, c.vendor_id).name
    audit.add(db, actor_id=admin.id, actor=admin.username, action="contract_deleted", target=name, detail=c.ref_no, ip=ip)
    db.delete(c)
    db.commit()
