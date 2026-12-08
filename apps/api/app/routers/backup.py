"""Workspace backup: one ZIP with every record the workspace owns, plus its uploaded files.

Owners download it from Settings -> Backup so they always hold a copy of their data
outside the hosting provider. Secrets (password, token and key hashes, webhook
signing secrets) are never included, and neither are other members' private
preferences or notifications. Each download is recorded in the audit log.
"""

from __future__ import annotations

import base64
import json
import re
import tempfile
import uuid
import zipfile
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from ..db import Base
from ..deps import OrgContext, owner
from ..models import Document, OrganizationMember, User, utcnow
from ..services import branding as br
from ..services.storage import get_storage

router = APIRouter(tags=["backup"])

BACKUP_FORMAT = 1
# Never exported: credentials, or data private to another member.
SKIP_TABLES = {"users", "refresh_tokens", "stored_objects", "notifications", "organizations",
               "organization_members"}
SECRET_COLUMNS = {"password_hash", "token_hash", "key_hash", "secret_encrypted"}
MAX_FILE_BYTES = 750 * 1024 * 1024  # stop adding files beyond this (the records are always complete)


def _jsonable(v: Any) -> Any:
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, bytes):
        return base64.b64encode(v).decode()
    return v


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._ -]+", "_", name).strip()[:120] or "file"


def org_tables() -> list[Any]:
    """Every table that belongs to a workspace (has an ``org_id``), in dependency order."""
    return [t for t in Base.metadata.sorted_tables if "org_id" in t.c and t.name not in SKIP_TABLES]


def build_backup(ctx: OrgContext, fh: Any) -> dict[str, Any]:
    org = ctx.org
    counts: dict[str, int] = {}
    skipped_files: list[str] = []
    with zipfile.ZipFile(fh, "w", zipfile.ZIP_DEFLATED) as z:
        def put_json(path: str, data: Any) -> None:
            z.writestr(path, json.dumps(data, default=_jsonable, indent=1))

        put_json("workspace.json", {
            "id": org.id, "name": org.name, "slug": org.slug, "plan": org.plan, "settings": org.settings or {},
            "created_at": org.created_at})
        members = ctx.db.execute(
            select(OrganizationMember, User.name, User.email).join(User, User.id == OrganizationMember.user_id)
            .where(OrganizationMember.org_id == org.id).order_by(OrganizationMember.joined_at)).all()
        put_json("tables/members.json", [
            {"user_id": m.user_id, "name": name, "email": email, "role": m.role, "joined_at": m.joined_at}
            for m, name, email in members])
        counts["members"] = len(members)

        for t in org_tables():
            cols = [c for c in t.c if c.name not in SECRET_COLUMNS]
            rows = ctx.db.execute(select(*cols).where(t.c.org_id == org.id)).mappings().all()
            put_json(f"tables/{t.name}.json", [dict(r) for r in rows])
            counts[t.name] = len(rows)

        storage = get_storage()
        total = 0
        files: list[dict[str, Any]] = []
        docs = ctx.db.scalars(select(Document).where(Document.org_id == org.id, Document.deleted_at.is_(None))
                              .order_by(Document.created_at)).all()
        for d in docs:
            path = f"files/{d.id}-{_safe(d.name)}"
            if total + d.size_bytes > MAX_FILE_BYTES:
                skipped_files.append(d.name)
                continue
            try:
                data = storage.get(d.file_url)
            except Exception:  # a missing object must not break the rest of the backup
                skipped_files.append(d.name)
                continue
            z.writestr(path, data)
            total += len(data)
            files.append({"document_id": d.id, "property_id": d.property_id, "name": d.name, "path": path,
                          "sha256": d.sha256})
        try:
            z.writestr("files/branding-logo.png", storage.get(br.logo_key(org.id)))
        except Exception:
            pass  # no logo uploaded
        put_json("files/index.json", files)

        manifest = {"format": BACKUP_FORMAT, "product": "Axiom", "workspace": org.name,
                    "created_at": utcnow(), "created_by": ctx.user.email, "record_counts": counts,
                    "files": len(files), "files_skipped": skipped_files,
                    "excluded": "Passwords, login tokens, API key hashes, webhook secrets, and each member's "
                                "private preferences and notifications."}
        put_json("manifest.json", manifest)
        z.writestr("README.txt", (
            f"Axiom workspace backup: {org.name}\n"
            f"Created {manifest['created_at']:%Y-%m-%d %H:%M} UTC by {ctx.user.email}\n\n"
            "tables/   one JSON file per kind of record (deals, documents, scenarios, results...)\n"
            "files/    the original uploaded documents (see files/index.json)\n"
            "manifest.json  what is inside and how many records of each kind\n\n"
            "Keep this file somewhere safe: it contains your workspace's confidential deal data.\n"))
    return manifest


@router.get("/org/backup")
def download_backup(ctx: OrgContext = Depends(owner)):
    """Owner-only: the whole workspace as a ZIP. Recorded in the audit log."""
    if ctx.api_key_id is not None:
        raise HTTPException(403, "API keys cannot download workspace backups")
    fh = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)
    manifest = build_backup(ctx, fh)
    size = fh.tell()
    ctx.audit("workspace.backup", "organization", ctx.org.id, size_bytes=size, files=manifest["files"],
              records=sum(manifest["record_counts"].values()))
    ctx.db.commit()
    fh.seek(0)

    def stream():
        try:
            while chunk := fh.read(1024 * 1024):
                yield chunk
        finally:
            fh.close()

    name = f"axiom-backup-{_safe(ctx.org.slug)}-{utcnow():%Y%m%d-%H%M}.zip"
    return StreamingResponse(stream(), media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{name}"',
                                      "Content-Length": str(size)})
