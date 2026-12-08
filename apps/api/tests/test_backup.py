"""Workspace backup download (Settings -> Backup)."""

import io
import json
import zipfile

from conftest import PASSWORD, register


def _upload(s, pid, name, data, mime):
    r = s.post(f"/api/properties/{pid}/documents", files={"file": (name, data, mime)}, data={"doc_type": "other"})
    assert r.status_code == 201, r.text
    return r.json()


def test_owner_downloads_complete_backup(owner, prop):
    pid = prop["id"]
    csv = b"unit,rent\n101,1500\n102,1600\n"
    doc = _upload(owner, pid, "rent roll.csv", csv, "text/csv")
    other = register(owner.c, org="Someone Else")
    other.post("/api/properties", json={"name": "Not mine", "property_type": "office", "purchase_price": 1_000_000,
                                         "hold_period_years": 5, "rentable_sf": 10_000})

    r = owner.get("/api/org/backup")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/zip"
    assert "axiom-backup-" in r.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(z.namelist())
    assert {"manifest.json", "README.txt", "workspace.json", "tables/members.json", "tables/properties.json",
            "tables/scenarios.json", "tables/underwriting_results.json", "files/index.json"} <= names

    props = json.loads(z.read("tables/properties.json"))
    assert [p["name"] for p in props] == ["Test Apartments"]  # never another workspace's deals
    files = json.loads(z.read("files/index.json"))
    assert len(files) == 1 and z.read(files[0]["path"]) == csv
    assert files[0]["document_id"] == doc["id"]
    members = json.loads(z.read("tables/members.json"))
    assert members[0]["email"] == owner.email and members[0]["role"] == "owner"

    blob = r.content.decode("latin-1")
    for secret in ("password_hash", "token_hash", "key_hash", "secret_encrypted"):
        assert secret not in blob
    assert "invitations" not in json.loads(z.read("manifest.json"))["excluded"]  # sanity: manifest is readable

    events = owner.get("/api/org/audit").json()
    events = events.get("events", events) if isinstance(events, dict) else events
    assert any(e["action"] == "workspace.backup" for e in events)


def test_backup_is_owner_only(client, owner):
    token = owner.post("/api/org/invitations", json={"email": "admin-backup@example.com", "role": "admin"}).json()["token"]
    r = client.post("/api/invitations/accept", json={"token": token, "password": PASSWORD, "name": "Ad Min"})
    assert r.status_code in (200, 201), r.text
    from conftest import Session

    admin = Session(client, r.json()["access_token"])
    admin.org_id = owner.org_id
    assert admin.get("/api/org/backup").status_code == 403
