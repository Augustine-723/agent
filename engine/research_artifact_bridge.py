"""Host-side bridge registering authorized research receipts via existing runtime19.register_deliverable_bytes().

Security boundaries:
  - Accepts files ONLY inside the explicit authorized `receipts_dir`.
  - Rejects symlinks, `..` traversal, path escapes, and secret/env filenames.
  - Never scans or exposes arbitrary CLI brain directories or session data.
  - Preserves original bytes, task ownership, provenance, version history, and SHA-256 via runtime19.
"""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.md$")
_DENIED_SUBSTRS = (".env", "secret", "credential", "token", "private", "id_rsa")


def resolve_authorized_receipt(receipts_dir: str | Path, filename: str) -> Path:
    """Resolve a markdown receipt strictly inside receipts_dir; reject escapes and symlinks."""
    name = str(filename or "").strip()
    low = name.lower()
    if not name or ".." in name or "/" in name or "\\" in name or not _SAFE_NAME_RE.fullmatch(name):
        raise ValueError(f"invalid receipt filename: {name!r}")
    if any(tok in low for tok in _DENIED_SUBSTRS):
        raise PermissionError(f"denied sensitive filename: {name!r}")
    base = Path(receipts_dir).expanduser().resolve()
    cand = base / name
    if cand.is_symlink():
        raise PermissionError(f"symlink receipt rejected: {name!r}")
    resolved = cand.resolve()
    if resolved == base or base not in resolved.parents:
        raise PermissionError(f"receipt path escape rejected: {name!r}")
    if not resolved.is_file():
        raise FileNotFoundError(f"receipt not found: {resolved}")
    return resolved


def register_receipt_as_deliverable(
    runtime_mod,
    db,
    *,
    project_id: str,
    task_id: str,
    receipts_dir: str | Path,
    filename: str,
) -> dict:
    """Register an authorized research receipt markdown file into runtime19 with SHA-256 integrity."""
    rpath = resolve_authorized_receipt(receipts_dir, filename)
    raw = rpath.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    meta = runtime_mod.register_deliverable_bytes(
        db,
        project_id,
        filename,
        raw,
        task_id=task_id,
    )
    return {
        "ok": True,
        "filename": filename,
        "task_id": task_id,
        "project_id": project_id,
        "bytes": len(raw),
        "sha256": sha,
        "deliverable": meta,
    }


def list_recent_authorized_receipts(receipts_dir: str | Path, *, limit: int = 5) -> list[dict]:
    """Return newest authorized markdown receipts strictly inside receipts_dir (no symlinks)."""
    base = Path(receipts_dir).expanduser().resolve()
    if not base.is_dir():
        return []
    entries = []
    for p in base.iterdir():
        if p.is_symlink() or not p.is_file():
            continue
        if not _SAFE_NAME_RE.fullmatch(p.name):
            continue
        low = p.name.lower()
        if any(tok in low for tok in _DENIED_SUBSTRS):
            continue
        st = p.stat()
        entries.append((st.st_mtime, p.name, st.st_size))
    entries.sort(reverse=True)
    return [
        {"filename": name, "mtime": round(mt, 2), "bytes": sz}
        for mt, name, sz in entries[: max(1, int(limit))]
    ]
