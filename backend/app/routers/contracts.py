from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import client_ip, get_db, require_role
from app.core.errors import ServiceError
from app.models import User
from app.schemas import ContractIn
from app.services import contracts

router = APIRouter(prefix="/api", tags=["vendor contracts"])
staff = require_role("admin", "manager")  # contracts are only for admins and inventory managers
INLINE = {"application/pdf", "image/png", "image/jpeg"}  # shown in the browser; everything else downloads


@router.get("/vendors/{vendor_id}/contracts")
def list_contracts(vendor_id: int, user: User = Depends(staff), db: Session = Depends(get_db)):
    return contracts.list_for_vendor(db, vendor_id)


@router.post("/vendors/{vendor_id}/contracts", status_code=201)
def create_contract(vendor_id: int, body: ContractIn, request: Request, user: User = Depends(staff), db: Session = Depends(get_db)):
    return contracts.create(db, user, vendor_id, body.model_dump(), client_ip(request))


@router.patch("/contracts/{contract_id}")
def update_contract(contract_id: int, body: ContractIn, request: Request, user: User = Depends(staff), db: Session = Depends(get_db)):
    return contracts.update(db, user, contract_id, body.model_dump(), body.active, client_ip(request))


@router.post("/contracts/{contract_id}/documents", status_code=201)
def upload_contract_document(contract_id: int, request: Request, doc_type: str = Form(...), file: UploadFile = File(...),
                             user: User = Depends(staff), db: Session = Depends(get_db)):
    declared = request.headers.get("content-length")  # reject obviously oversized uploads before reading them
    if declared and declared.isdigit() and int(declared) > (settings.max_upload_mb + 1) * 1024 * 1024:
        raise ServiceError(413, "TOO_BIG", f"Files can be up to {settings.max_upload_mb} MB.")
    return contracts.upload(db, user, contract_id, doc_type, file.filename or "document", file.file, client_ip(request))


@router.get("/contract-documents/{doc_id}/file")
def get_contract_document(doc_id: int, download: bool = False, user: User = Depends(staff), db: Session = Depends(get_db)):
    d, path = contracts.get_file(db, doc_id)
    inline = not download and d.content_type in INLINE
    resp = FileResponse(path, media_type=d.content_type, filename=d.original_name, content_disposition_type="inline" if inline else "attachment")
    resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    return resp


@router.delete("/contract-documents/{doc_id}", status_code=204)
def delete_contract_document(doc_id: int, request: Request, admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    contracts.delete_doc(db, admin, doc_id, client_ip(request))


@router.delete("/contracts/{contract_id}", status_code=204)
def delete_contract(contract_id: int, request: Request, admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    contracts.delete(db, admin, contract_id, client_ip(request))
