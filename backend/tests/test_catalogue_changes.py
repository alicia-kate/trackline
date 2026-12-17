import io
from itertools import count

import pytest
from openpyxl import load_workbook

from app.db.session import SessionLocal
from app.services import importer

_n = count(1)
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def asset(**kw):
    n = next(_n)
    f = {"desc": f"Switch {n}", "make": "Cisco", "model": "C9200", "part": "NA", "sn": f"SN-{n}", "mg": f"MG-{n}", "sub": "Network", "site": "HQ",
         "loc": "Room 1, Rack 2", "oic": "Sam", "project": "P1"}
    f.update(kw)
    return f


def add(client, category="Asset", **kw):
    return client.post("/api/items", json={"category": category, "fields": kw.pop("fields", None) or asset(**kw)})


def create_license(client, **kw):
    f = {"desc": f"Office {next(_n)}", "make": "Microsoft", "qty": "5", "sub": "Network", "loc": "Cabinet", "oic": "Sam", "project": "P1", "due": "2030-01-31", "lkey": "KEY-AAAA-BBBB"}
    f.update(kw)
    return add(client, "License", fields=f)


# ---- part number / serial number must be filled in, NA allowed ----

def test_blank_serial_and_part_are_refused_with_a_hint(manager):
    r = add(manager, sn="", part="")
    assert r.status_code == 422
    assert "Write NA" in r.text


def test_na_serial_may_repeat_but_real_serial_may_not(manager):
    assert add(manager, sn="NA").status_code == 201
    assert add(manager, sn="n/a").status_code == 201  # n/a is stored as NA
    first = add(manager, sn="REAL-123")
    assert first.status_code == 201
    assert add(manager, sn="REAL-123").status_code == 409


def test_new_assets_require_sub_system_and_contract_reference(manager):
    assert add(manager, sub="").status_code == 422
    assert add(manager, mg="").status_code == 422


def test_license_quantity_must_be_at_least_one(manager):
    r = create_license(manager, qty="0")
    assert r.status_code == 422 and "quantity of at least 1" in r.text


# ---- Sub system / Site / Client Reference Number use managed lists ----

def test_unknown_sub_system_is_refused(manager):
    r = add(manager, sub="Not a real list value")
    assert r.status_code == 422 and "not in the list" in r.text


def test_list_value_is_stored_with_master_data_spelling(manager):
    r = add(manager, sub="network", site="hq", lta="lta-1")
    assert r.status_code == 201
    item = manager.get(f"/api/items/{r.json()['id']}").json()
    assert (item["sub"], item["site"], item["lta"]) == ("Network", "HQ", "LTA-1")


# ---- currency ----

def test_currency_defaults_to_sgd_and_must_be_known(manager):
    r = add(manager)
    assert manager.get(f"/api/items/{r.json()['id']}").json()["cur"] == "SGD"
    assert add(manager, cost="10", cur="USD").status_code == 201
    assert add(manager, cost="10", cur="XXX").status_code == 422


# ---- Grant Numbers: only admin and inventory manager ----

def test_grant_number_is_hidden_from_oic_and_viewer(manager, admin, oic, viewer):
    lid = create_license(manager).json()["id"]
    assert manager.get(f"/api/items/{lid}").json()["lkey"] == "KEY-AAAA-BBBB"
    assert admin.get(f"/api/items/{lid}").json()["lkey"] == "KEY-AAAA-BBBB"
    for who in (oic, viewer):
        assert who.get(f"/api/items/{lid}").json()["lkey"] == ""
        assert "KEY-AAAA-BBBB" not in who.get("/api/items").text


def test_oic_edit_cannot_erase_or_set_a_grant_number(manager, oic):
    lid = create_license(manager).json()["id"]
    r = oic.patch(f"/api/items/{lid}", json={"fields": {"lkey": "", "remarks": "checked"}})
    assert r.status_code == 200  # queued for approval: the key part is dropped
    assert manager.get(f"/api/items/{lid}").json()["lkey"] == "KEY-AAAA-BBBB"
    q = oic.post("/api/items", json={"category": "License", "fields": {"desc": "X", "make": "M", "qty": "1", "sub": "Network", "loc": "L", "oic": "S", "project": "P1", "due": "2030-01-01", "lkey": "SECRET"}})
    assert q.status_code in (200, 201)
    pending = manager.get("/api/requests").text
    assert "SECRET" not in pending


# ---- attachments are hidden from viewers ----

def test_viewer_cannot_see_attachments(manager, viewer):
    iid = add(manager).json()["id"]
    up = manager.post(f"/api/items/{iid}/attachments", data={"doc_type": "Invoice"}, files={"file": ("inv.pdf", io.BytesIO(PDF), "application/pdf")})
    assert up.status_code == 201, up.text
    att = up.json()["attachment"]["id"]
    assert manager.get(f"/api/attachments/{att}/file").status_code == 200
    assert viewer.get(f"/api/items/{iid}/attachments").status_code == 403
    assert viewer.get(f"/api/attachments/{att}/file").status_code == 403
    assert viewer.get("/api/attachments").status_code == 403


# ---- vendor status + contracts ----

def vendor_id(client, name):
    return next(v["id"] for v in client.get("/api/masters").json()["vendors"] if v["name"] == name)


def test_vendor_can_have_many_contracts_each_with_documents(manager, admin, oic, viewer):
    vid = vendor_id(manager, "Acme")
    c1 = manager.post(f"/api/vendors/{vid}/contracts", json={"ref": "SVC-001", "title": "Support", "start": "2026-01-01", "end": "2026-12-31"})
    c2 = manager.post(f"/api/vendors/{vid}/contracts", json={"ref": "SVC-002", "title": "Maintenance"})
    assert c1.status_code == 201 and c2.status_code == 201
    assert manager.post(f"/api/vendors/{vid}/contracts", json={"ref": "svc-001"}).status_code == 409
    assert manager.post(f"/api/vendors/{vid}/contracts", json={"ref": "X", "start": "2026-05-01", "end": "2026-01-01"}).status_code == 422
    d = manager.post(f"/api/contracts/{c1.json()['id']}/documents", data={"doc_type": "Contract"}, files={"file": ("c.pdf", io.BytesIO(PDF), "application/pdf")})
    assert d.status_code == 201, d.text
    listing = manager.get(f"/api/vendors/{vid}/contracts").json()
    assert {c["ref"] for c in listing} == {"SVC-001", "SVC-002"}
    assert next(c for c in listing if c["ref"] == "SVC-001")["docs"][0]["name"] == "c.pdf"
    assert manager.get(f"/api/contract-documents/{d.json()['id']}/file").status_code == 200
    for who in (oic, viewer):  # contracts are for admins and inventory managers only
        assert who.get(f"/api/vendors/{vid}/contracts").status_code == 403
        assert who.get(f"/api/contract-documents/{d.json()['id']}/file").status_code == 403
        assert who.post(f"/api/vendors/{vid}/contracts", json={"ref": "NOPE"}).status_code == 403
    assert manager.delete(f"/api/contract-documents/{d.json()['id']}").status_code == 403  # only admin deletes
    assert admin.delete(f"/api/contract-documents/{d.json()['id']}").status_code == 204
    assert manager.get(f"/api/contract-documents/{d.json()['id']}/file").status_code == 404


def test_contract_can_be_taken_out_of_use(manager):
    vid = vendor_id(manager, "Globex")
    c = manager.post(f"/api/vendors/{vid}/contracts", json={"ref": "OLD-1"}).json()
    r = manager.patch(f"/api/contracts/{c['id']}", json={"ref": "OLD-1", "active": False})
    assert r.status_code == 200 and r.json()["active"] is False


def test_only_admin_can_remove_a_contract(manager, admin):
    vid = vendor_id(manager, "Globex")
    c = manager.post(f"/api/vendors/{vid}/contracts", json={"ref": "DEL-1"}).json()
    assert manager.delete(f"/api/contracts/{c['id']}").status_code == 403
    assert admin.delete(f"/api/contracts/{c['id']}").status_code == 204
    assert all(x["ref"] != "DEL-1" for x in manager.get(f"/api/vendors/{vid}/contracts").json())


# ---- the import template ----

def sheet_rows(ws):
    return [[c.value for c in row] for row in ws.iter_rows(min_row=1, max_row=1)]


def test_template_has_the_new_columns_locked_header_and_unlocked_data():
    with SessionLocal() as db:
        wb = load_workbook(io.BytesIO(importer.template_bytes(db)))
    assert wb.sheetnames == ["Instructions", "Assets", "Software Licenses", "Spares", "Lists"]
    assets = [c.value for c in wb["Assets"][1]]
    assert assets == ["Item name *", "Brand/Make *", "Model *", "Part number *", "Serial number *", "Description", "Sub system *", "Warranty / support start date",
                      "Warranty / support end date", "Warranty / support terms", "Status", "Site", "Location (e.g. rack number) *", "MSI OIC *",
                      "Client Reference Number", "MSI Contract Reference *", "Asset Owner/Custodian", "Vendor / supplier", "Warranty / support vendor", "Remarks"]
    for ws in wb.worksheets:
        assert ws.protection.sheet is True
    ws = wb["Assets"]
    assert ws["A1"].protection.locked is True and ws["A2"].protection.locked is False and ws["S1001"].protection.locked is False
    lists = {c.value: [r[0].value for r in wb["Lists"].iter_rows(min_row=2, min_col=i + 1, max_col=i + 1) if r[0].value] for i, c in enumerate(wb["Lists"][1][:6])}
    assert lists["Sub systems"] == ["Network", "Servers"] and lists["Sites"] == ["HQ", "West"] and lists["Client Reference Numbers"] == ["LTA-1"]
    assert lists["Asset Status"] == ["Available", "Assigned", "In Use"] and lists["License Status"] == ["Active", "Inactive"]
    assert "Cost" not in " ".join(str(c.value) for c in ws[1]) and "Project" not in " ".join(str(c.value) for c in ws[1])
    text = "\n".join(str(r[0].value or "") for r in wb["Instructions"].iter_rows())
    assert "Good to know" not in text and "press Check" not in text and "open Import" not in text and "Colour key" in text
    assert "Grant Number is only visible to admins and inventory managers" in text
    assert [line.split(".", 1)[0] + "." for line in text.splitlines() if line.split(".", 1)[0].isdigit()] == [f"{i}." for i in range(1, 9)]


def test_licenses_and_spares_follow_the_same_pattern():
    with SessionLocal() as db:
        wb = load_workbook(io.BytesIO(importer.template_bytes(db)))
    lic = [c.value for c in wb["Software Licenses"][1]]
    assert "Grant Number" in lic and "Quantity *" in lic and "Sub system *" in lic and "Site/Location" in lic and "Expiry date *" in lic
    assert wb["Software Licenses"]["I1"].comment is None
    spare = [c.value for c in wb["Spares"][1]]
    assert "Part number *" in spare and "Opening balance *" in spare and "Threshold *" in spare and "Sub system *" in spare and "Serial number *" not in spare


def build_file(rows_by_sheet):
    with SessionLocal() as db:
        wb = load_workbook(io.BytesIO(importer.template_bytes(db)))
    for sheet, rows in rows_by_sheet.items():
        ws = wb[sheet]
        heads = {str(c.value).replace(" *", "").strip(): c.column for c in ws[1]}
        for r, row in enumerate(rows, start=2):
            for k, v in row.items():
                ws.cell(row=r, column=heads[k], value=v)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_import_applies_project_na_rule_and_lists(manager):
    data = build_file({"Assets": [
        {"Item name": "Router A", "Brand/Make": "Cisco", "Model": "R1", "Part number": "NA", "Serial number": "IMP-1", "Sub system": "Network", "Location (e.g. rack number)": "Rack 9", "MSI OIC": "Sam", "MSI Contract Reference": "IMPMG-1", "Asset Owner/Custodian": "Alex", "Site": "HQ"},
        {"Item name": "Router B", "Brand/Make": "Cisco", "Model": "R1", "Part number": "", "Serial number": "", "Sub system": "Network", "Location (e.g. rack number)": "Rack 9", "MSI OIC": "Sam", "MSI Contract Reference": "IMPMG-2"},
        {"Item name": "Router C", "Brand/Make": "Cisco", "Model": "R1", "Part number": "n/a", "Serial number": "NA", "Sub system": "Nope", "Location (e.g. rack number)": "Rack 9", "MSI OIC": "Sam", "MSI Contract Reference": "IMPMG-3"},
    ]})
    r = manager.post("/api/import/check", files={"file": ("t.xlsx", io.BytesIO(data), "application/octet-stream")}, data={"project": "P1"})
    assert r.status_code == 200, r.text
    rows = {x["f"]["desc"]: x for x in r.json()["rows"]}
    assert rows["Router A"]["e"] == {}
    assert "part" in rows["Router B"]["e"] and "sn" in rows["Router B"]["e"] and "NA" in rows["Router B"]["e"]["sn"]
    assert "sub" in rows["Router C"]["e"] and rows["Router C"]["f"]["part"] == "NA"
    good = [x for x in r.json()["rows"] if not x["e"]]
    c = manager.post("/api/import/commit", json={"rows": [{"key": x["key"], "c": x["c"], "n": x["n"], "f": x["f"]} for x in good], "project": "P1"})
    assert c.status_code == 200, c.text
    iid = c.json()["ids"]["assets"][0]
    item = manager.get(f"/api/items/{iid}").json()
    assert item["projects"] == ["P1"] and item["user"] == "Alex"


def test_import_without_a_project_is_allowed_for_managers_but_not_oic(manager, oic):
    data = build_file({"Spares": [{"Item name": "Cable", "Brand/Make": "Belkin", "Part number": "NA", "Opening balance": 5, "Threshold": 2, "Sub system": "Network", "Location (e.g. rack number)": "Bin", "MSI OIC": "Sam"}]})
    files = {"file": ("t.xlsx", io.BytesIO(data), "application/octet-stream")}
    assert manager.post("/api/import/check", files=files).json()["rows"][0]["e"] == {}
    files = {"file": ("t.xlsx", io.BytesIO(data), "application/octet-stream")}
    bad = oic.post("/api/import/check", files=files).json()["rows"][0]["e"]
    assert "project" in bad
    files = {"file": ("t.xlsx", io.BytesIO(data), "application/octet-stream")}
    assert oic.post("/api/import/check", files=files, data={"project": "P1"}).json()["rows"][0]["e"] == {}
    files = {"file": ("t.xlsx", io.BytesIO(data), "application/octet-stream")}
    assert "project" in oic.post("/api/import/check", files=files, data={"project": "P2"}).json()["rows"][0]["e"]


def test_oic_import_drops_grant_numbers(oic):
    data = build_file({"Software Licenses": [{"Item name": "Tool", "OEM": "Acme", "Grant Number": "TOPSECRET", "Quantity": 3, "Sub system": "Network", "Expiry date": "2030-05-05", "Site/Location": "HQ / Building 2", "Status": "Inactive", "MSI OIC": "Sam"}]})
    r = oic.post("/api/import/check", files={"file": ("t.xlsx", io.BytesIO(data), "application/octet-stream")}, data={"project": "P1"})
    assert r.json()["rows"][0]["f"]["lkey"] == "" and r.json()["rows"][0]["f"]["status"] == "Inactive"
    assert r.json()["rows"][0]["f"]["loc"] == "HQ / Building 2" and not r.json()["rows"][0]["e"]
    assert "TOPSECRET" not in r.text


def test_license_import_uses_active_status_and_optional_combined_location(manager):
    data = build_file({"Software Licenses": [{
        "Item name": "Optional-location software", "OEM": "Acme", "Quantity": 3, "Sub system": "Network",
        "Expiry date": "2030-05-05", "MSI OIC": "Sam", "Status": "Inactive",
    }]})
    checked = manager.post("/api/import/check", files={"file": ("t.xlsx", io.BytesIO(data), "application/octet-stream")})
    assert checked.status_code == 200 and checked.json()["rows"][0]["e"] == {}
    row = checked.json()["rows"][0]
    saved = manager.post("/api/import/commit", json={"rows": [{"key": row["key"], "c": row["c"], "n": row["n"], "f": row["f"]}]})
    assert saved.status_code == 200, saved.text
    item = manager.get(f"/api/items/{saved.json()['ids']['licenses'][0]}").json()
    assert item["status"] == "Inactive" and item["site"] == "" and item["loc"] == ""


def test_expired_license_uses_inactive_status(manager):
    created = manager.post("/api/items", json={"category": "License", "fields": {
        "desc": "Expired software", "make": "Acme", "qty": 2, "sub": "Network", "oic": "Sam", "due": "2020-01-01",
    }})
    assert created.status_code == 201, created.text
    items = manager.get("/api/items").json()
    assert next(i for i in items if i["id"] == created.json()["id"])["status"] == "Inactive"


def test_old_template_without_new_columns_is_refused(manager):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Assets"
    ws.append(["Item name *", "Make *", "Model *", "Location / site *"])
    ws.append(["a", "b", "c", "d"])
    buf = io.BytesIO()
    wb.save(buf)
    r = manager.post("/api/import/check", files={"file": ("old.xlsx", io.BytesIO(buf.getvalue()), "application/octet-stream")})
    assert r.status_code == 422 and "Download a fresh template" in r.text


def test_item_can_have_several_projects_or_none(manager, oic):
    base = {"desc": "Multi", "make": "M", "model": "X", "part": "NA", "sn": "MP-1", "sub": "Network", "mg": "MG-MP-1", "loc": "R1", "oic": "Sam"}
    none = manager.post("/api/items", json={"category": "Asset", "fields": base})
    assert none.status_code == 201, none.text
    assert manager.get(f"/api/items/{none.json()['id']}").json()["projects"] == []
    two = manager.post("/api/items", json={"category": "Asset", "fields": {**base, "sn": "MP-2", "mg": "MG-MP-2", "project": ["P1", "P2"]}})
    iid = two.json()["id"]
    assert manager.get(f"/api/items/{iid}").json()["projects"] == ["P1", "P2"]
    # an OIC assigned to P1 sees it because one of its projects is theirs
    assert any(i["id"] == iid for i in oic.get("/api/items").json())
    manager.patch(f"/api/items/{iid}", json={"fields": {"project": ["P2"]}})
    assert not any(i["id"] == iid for i in oic.get("/api/items").json())
    manager.patch(f"/api/items/{iid}", json={"fields": {"project": []}})
    assert manager.get(f"/api/items/{iid}").json()["projects"] == []
