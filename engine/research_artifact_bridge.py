"""Host-side bridge registering authorized research reports via actual runtime19.register_deliverable_bytes().

Actual runtime19 contract:
  register_deliverable_bytes(project_id, task_id, name, content_b64)

Security boundaries:
  - Accepts files ONLY inside explicitly authorized directories.
  - Rejects symlinks, `..` traversal, path escapes, and secret/env filenames.
  - Never scans arbitrary CLI brain directories or private session data.
  - Preserves original bytes, task ownership, version history, and SHA-256 via runtime19.
"""
from __future__ import annotations

import base64
import hashlib
import re
from pathlib import Path

_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.md$")
_DENIED_SUBSTRS = (".env", "secret", "credential", "token", "private", "id_rsa")
_EXPLICIT_MD_LINK_RE = re.compile(r"\((?:file://)?(/[^\s)]+\.md)\)")


def _check_safe_path(cand: Path, allowed_dirs: tuple[Path, ...]) -> Path:
    if cand.is_symlink():
        raise PermissionError(f"symlink rejected: {cand}")
    resolved = cand.resolve()
    low = resolved.name.lower()
    if any(tok in low for tok in _DENIED_SUBSTRS):
        raise PermissionError(f"denied sensitive filename: {resolved.name!r}")
    if not _SAFE_NAME_RE.fullmatch(resolved.name):
        raise ValueError(f"invalid markdown filename: {resolved.name!r}")
    if not any(resolved != base and base in resolved.parents for base in allowed_dirs):
        raise PermissionError(f"path outside authorized directories: {resolved}")
    if not resolved.is_file():
        raise FileNotFoundError(f"file not found: {resolved}")
    return resolved


def resolve_authorized_receipt(receipts_dir: str | Path, filename: str) -> Path:
    """Resolve a markdown receipt strictly inside receipts_dir; reject escapes and symlinks."""
    name = str(filename or "").strip()
    if not name or ".." in name or "/" in name or "\\" in name or not _SAFE_NAME_RE.fullmatch(name):
        raise ValueError(f"invalid receipt filename: {name!r}")
    base = Path(receipts_dir).expanduser().resolve()
    return _check_safe_path(base / name, (base,))


def extract_explicit_artifact_path(receipt_path: str | Path, allowed_artifact_dirs: list[str | Path] | tuple[str | Path, ...]) -> Path | None:
    """Extract an explicitly linked markdown artifact inside a receipt ONLY if within allowed_artifact_dirs.

    Never scans or enumerates arbitrary agent brain directories.
    """
    rp = Path(receipt_path)
    text = rp.read_text(encoding="utf-8", errors="replace")
    allowed = tuple(Path(d).expanduser().resolve() for d in allowed_artifact_dirs)
    for m in _EXPLICIT_MD_LINK_RE.finditer(text):
        cand = Path(m.group(1))
        if not cand.exists() or not allowed:
            continue
        return _check_safe_path(cand, allowed)
    return None


def register_receipt_as_deliverable(
    runtime_mod,
    *,
    project_id: str,
    task_id: str,
    receipts_dir: str | Path,
    filename: str,
    deliverable_name: str | None = None,
    allowed_artifact_dirs: list[str | Path] | tuple[str | Path, ...] = (),
) -> dict:
    """Register an authorized research artifact (or linked full report) via real runtime19 contract.

    Calls: runtime_mod.register_deliverable_bytes(project_id, task_id, name, content_b64)
    """
    rpath = resolve_authorized_receipt(receipts_dir, filename)
    linked = extract_explicit_artifact_path(rpath, allowed_artifact_dirs) if allowed_artifact_dirs else None
    target = linked if linked is not None else rpath
    source_kind = "linked_full_report" if linked is not None else "execution_receipt"
    raw = target.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    reg_name = str(deliverable_name or filename).strip()
    if not _SAFE_NAME_RE.fullmatch(reg_name):
        raise ValueError(f"invalid deliverable name: {reg_name!r}")
    b64 = base64.b64encode(raw).decode("ascii")
    meta = runtime_mod.register_deliverable_bytes(project_id, task_id, reg_name, b64)
    return {
        "ok": True,
        "source_kind": source_kind,
        "source_path": str(target),
        "filename": reg_name,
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
