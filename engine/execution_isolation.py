"""OS-level execution isolation using Linux Landlock LSM (no root or userns required).

Enforces kernel-level default-deny filesystem write boundaries inherited across
fork/execve by model CLI tools, child subprocesses, and deterministic verification
commands. Fails closed when OS-level isolation is required but unavailable.
"""
from __future__ import annotations

import ctypes
from dataclasses import dataclass, field
import errno
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

# Linux Landlock syscall numbers (x86_64 / aarch64 share 444-446 on Linux 5.13+)
_SYS_LANDLOCK_CREATE_RULESET = 444
_SYS_LANDLOCK_ADD_RULE = 445
_SYS_LANDLOCK_RESTRICT_SELF = 446

_PR_SET_NO_NEW_PRIVS = 38
_LANDLOCK_CREATE_RULESET_VERSION = 1 << 0
_LANDLOCK_RULE_PATH_BENEATH = 1

# Landlock filesystem access flags (ABI 1..3)
_FS_EXECUTE = 1 << 0
_FS_WRITE_FILE = 1 << 1
_FS_READ_FILE = 1 << 2
_FS_READ_DIR = 1 << 3
_FS_REMOVE_DIR = 1 << 4
_FS_REMOVE_FILE = 1 << 5
_FS_MAKE_CHAR = 1 << 6
_FS_MAKE_DIR = 1 << 7
_FS_MAKE_REG = 1 << 8
_FS_MAKE_SOCK = 1 << 9
_FS_MAKE_FIFO = 1 << 10
_FS_MAKE_BLOCK = 1 << 11
_FS_MAKE_SYM = 1 << 12
_FS_REFER = 1 << 13      # ABI >= 2
_FS_TRUNCATE = 1 << 14   # ABI >= 3

_FS_READ_ONLY = _FS_EXECUTE | _FS_READ_FILE | _FS_READ_DIR
_FS_WRITE_ALL_ABI1 = (
    _FS_WRITE_FILE
    | _FS_REMOVE_DIR
    | _FS_REMOVE_FILE
    | _FS_MAKE_CHAR
    | _FS_MAKE_DIR
    | _FS_MAKE_REG
    | _FS_MAKE_SOCK
    | _FS_MAKE_FIFO
    | _FS_MAKE_BLOCK
    | _FS_MAKE_SYM
)

_O_PATH = getattr(os, "O_PATH", 0x200000)
_O_CLOEXEC = getattr(os, "O_CLOEXEC", 0x80000)


class _RulesetAttr(ctypes.Structure):
    _fields_ = [("handled_access_fs", ctypes.c_uint64)]


class _PathBeneathAttr(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("allowed_access", ctypes.c_uint64),
        ("parent_fd", ctypes.c_int32),
    ]


class IsolationUnavailableError(RuntimeError):
    """Raised when required OS-level execution isolation cannot be enforced."""


class WorkspaceBoundaryError(PermissionError):
    """Raised when a writable workspace overlaps a protected repository or path."""


def probe_landlock_abi() -> int:
    """Return running kernel Landlock ABI version (>=1), or 0 if unavailable."""
    if not sys.platform.startswith("linux"):
        return 0
    if platform.machine() not in ("x86_64", "aarch64", "arm64"):
        return 0
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        abi = int(libc.syscall(_SYS_LANDLOCK_CREATE_RULESET, None, 0, _LANDLOCK_CREATE_RULESET_VERSION))
        return abi if abi > 0 else 0
    except Exception:
        return 0


def _handled_fs_mask(abi: int) -> int:
    mask = _FS_READ_ONLY | _FS_WRITE_ALL_ABI1
    if abi >= 2:
        mask |= _FS_REFER
    if abi >= 3:
        mask |= _FS_TRUNCATE
    return mask


def _write_fs_mask(abi: int) -> int:
    mask = _FS_WRITE_ALL_ABI1
    if abi >= 2:
        mask |= _FS_REFER
    if abi >= 3:
        mask |= _FS_TRUNCATE
    return mask


def _canonical(path: str | Path) -> Path:
    return Path(path).expanduser().resolve()


@dataclass(frozen=True)
class IsolationPolicy:
    """Kernel-enforced filesystem policy shared across tools, subprocesses, and verifiers."""

    mode: str  # "read_only" | "workspace_write"
    protected_paths: tuple[Path, ...] = ()
    writable_paths: tuple[Path, ...] = ()
    extra_read_only_paths: tuple[Path, ...] = ()
    require_os_isolation: bool = True
    allow_dev_null_write: bool = True

    def validate(self) -> "IsolationPolicy":
        if self.mode not in ("read_only", "workspace_write"):
            raise ValueError(f"unsupported isolation mode: {self.mode}")
        prot = tuple(_canonical(p) for p in self.protected_paths)
        writ = tuple(_canonical(p) for p in self.writable_paths)
        extra_ro = tuple(_canonical(p) for p in self.extra_read_only_paths)
        # Fail closed: writable paths must NEVER contain or sit inside any protected path.
        for wp in writ:
            for pp in prot:
                if wp == pp or pp in wp.parents or wp in pp.parents:
                    raise WorkspaceBoundaryError(
                        f"writable path {wp} overlaps protected path {pp}"
                    )
        if self.mode == "read_only":
            # In read_only mode, callers must not grant write access to repo/state paths.
            for wp in writ:
                if wp == Path("/"):
                    raise WorkspaceBoundaryError("cannot allow write access to filesystem root '/'")
        return IsolationPolicy(
            mode=self.mode,
            protected_paths=prot,
            writable_paths=writ,
            extra_read_only_paths=extra_ro,
            require_os_isolation=self.require_os_isolation,
            allow_dev_null_write=self.allow_dev_null_write,
        )

    def to_spec_dict(self) -> dict:
        v = self.validate()
        return {
            "mode": v.mode,
            "protected_paths": [str(p) for p in v.protected_paths],
            "writable_paths": [str(p) for p in v.writable_paths],
            "extra_read_only_paths": [str(p) for p in v.extra_read_only_paths],
            "require_os_isolation": v.require_os_isolation,
            "allow_dev_null_write": v.allow_dev_null_write,
        }


def build_research_policy(
    repo_root: str | Path,
    *,
    protected_state_dirs: tuple[str | Path, ...] = (),
    writable_scratch_dirs: tuple[str | Path, ...] = (),
    require_os_isolation: bool = True,
) -> IsolationPolicy:
    """Strictly read-only policy for research workers, tools, and verification commands.

    Protected live repositories and state directories cannot be modified even if a
    model or subprocess attempts direct file writes, mkdir, unlink, rename, or symlink.
    """
    prot = tuple(_canonical(p) for p in (repo_root, *protected_state_dirs))
    writ = [_canonical(d) for d in writable_scratch_dirs if d]
    if not writ:
        default_tmp = _canonical(tempfile.gettempdir())
        overlaps = any(
            default_tmp == pp or pp in default_tmp.parents or default_tmp in pp.parents
            for pp in prot
        )
        if not overlaps:
            writ = [default_tmp]
    return IsolationPolicy(
        mode="read_only",
        protected_paths=prot,
        writable_paths=tuple(writ),
        require_os_isolation=require_os_isolation,
    ).validate()


def build_workspace_policy(
    workspace_dir: str | Path,
    *,
    protected_paths: tuple[str | Path, ...] = (),
    writable_extra_dirs: tuple[str | Path, ...] = (),
    require_os_isolation: bool = True,
) -> IsolationPolicy:
    """Isolated engineering policy: write allowed ONLY inside workspace_dir + explicit extras.

    Protected live repositories and production state remain kernel-enforced read-only.
    """
    ws = _canonical(workspace_dir)
    if not ws.is_dir():
        raise FileNotFoundError(f"writable engineering workspace does not exist: {ws}")
    writ = [ws, *[Path(d) for d in writable_extra_dirs if d]]
    return IsolationPolicy(
        mode="workspace_write",
        protected_paths=tuple(Path(p) for p in protected_paths),
        writable_paths=tuple(writ),
        require_os_isolation=require_os_isolation,
    ).validate()


def apply_landlock_policy(policy: IsolationPolicy) -> dict:
    """Apply policy irreversibly to the CURRENT process via Linux Landlock LSM.

    Must be called in the child process (e.g. via subprocess preexec_fn) before execve.
    Returns metadata describing the applied ABI and rule counts.
    """
    pol = policy.validate()
    abi = probe_landlock_abi()
    if abi <= 0:
        if pol.require_os_isolation:
            raise IsolationUnavailableError("Linux Landlock LSM is unavailable on this host")
        return {"enforced": False, "mechanism": "none", "abi": 0}

    libc = ctypes.CDLL(None, use_errno=True)
    handled = _handled_fs_mask(abi)
    write_mask = _write_fs_mask(abi)

    attr = _RulesetAttr(handled_access_fs=handled)
    ruleset_fd = int(libc.syscall(_SYS_LANDLOCK_CREATE_RULESET, ctypes.byref(attr), ctypes.sizeof(attr), 0))
    if ruleset_fd < 0:
        err = ctypes.get_errno()
        raise IsolationUnavailableError(f"landlock_create_ruleset failed: errno={err} ({os.strerror(err)})")

    def _add_path_rule(target: Path, access_mask: int) -> bool:
        if not target.exists():
            return False
        try:
            fd = os.open(str(target), _O_PATH | _O_CLOEXEC)
        except OSError:
            return False
        try:
            # For regular files (e.g. /dev/null), strip directory-only access flags.
            eff_access = access_mask
            if not target.is_dir():
                dir_only = (
                    _FS_READ_DIR
                    | _FS_REMOVE_DIR
                    | _FS_REMOVE_FILE
                    | _FS_MAKE_CHAR
                    | _FS_MAKE_DIR
                    | _FS_MAKE_REG
                    | _FS_MAKE_SOCK
                    | _FS_MAKE_FIFO
                    | _FS_MAKE_BLOCK
                    | _FS_MAKE_SYM
                    | (_FS_REFER if abi >= 2 else 0)
                )
                eff_access = access_mask & ~dir_only
                if eff_access == 0:
                    return False
            pb = _PathBeneathAttr(allowed_access=eff_access, parent_fd=fd)
            rc = int(libc.syscall(_SYS_LANDLOCK_ADD_RULE, ruleset_fd, _LANDLOCK_RULE_PATH_BENEATH, ctypes.byref(pb), 0))
            if rc != 0:
                err = ctypes.get_errno()
                raise IsolationUnavailableError(
                    f"landlock_add_rule({target}) failed: errno={err} ({os.strerror(err)})"
                )
            return True
        finally:
            os.close(fd)

    try:
        ro_rules = 0
        rw_rules = 0
        # Default-deny: grant read+execute across filesystem root, then grant writes ONLY
        # to explicitly approved writable paths (and /dev/null if enabled).
        if _add_path_rule(Path("/"), _FS_READ_ONLY):
            ro_rules += 1
        for p in pol.extra_read_only_paths:
            if _add_path_rule(p, _FS_READ_ONLY):
                ro_rules += 1
        if pol.allow_dev_null_write:
            for dev in (Path("/dev/null"), Path("/dev/zero"), Path("/dev/tty")):
                if _add_path_rule(dev, _FS_READ_FILE | _FS_WRITE_FILE):
                    rw_rules += 1
        for wp in pol.writable_paths:
            # Grant read+execute+write strictly inside explicitly authorized writable dirs.
            if _add_path_rule(wp, _FS_READ_ONLY | write_mask):
                rw_rules += 1

        if libc.prctl(_PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
            err = ctypes.get_errno()
            raise IsolationUnavailableError(f"prctl(NO_NEW_PRIVS) failed: errno={err} ({os.strerror(err)})")

        if libc.syscall(_SYS_LANDLOCK_RESTRICT_SELF, ruleset_fd, 0) != 0:
            err = ctypes.get_errno()
            raise IsolationUnavailableError(f"landlock_restrict_self failed: errno={err} ({os.strerror(err)})")

        return {
            "enforced": True,
            "mechanism": "landlock",
            "abi": abi,
            "ro_rules": ro_rules,
            "rw_rules": rw_rules,
        }
    finally:
        os.close(ruleset_fd)


def make_preexec_fn(policy: IsolationPolicy):
    """Return a preexec_fn callable that enforces policy before execve in a child process."""
    pol = policy.validate()
    if pol.require_os_isolation and probe_landlock_abi() <= 0:
        raise IsolationUnavailableError("Linux Landlock LSM is unavailable on this host")

    def _apply():
        apply_landlock_policy(pol)

    return _apply


def run_isolated(
    cmd: list[str],
    policy: IsolationPolicy,
    *,
    cwd: str | Path | None = None,
    env: dict[str, str] | None = None,
    timeout: float = 60.0,
    pass_fds: tuple[int, ...] = (),
) -> subprocess.CompletedProcess:
    """Execute a command strictly inside the given OS-level isolation policy."""
    pol = policy.validate()
    preexec = make_preexec_fn(pol)
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd is not None else None,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        preexec_fn=preexec,
        pass_fds=pass_fds,
    )


def popen_isolated(
    cmd: list[str],
    policy: IsolationPolicy,
    *,
    cwd: str | Path | None = None,
    env: dict[str, str] | None = None,
    pass_fds: tuple[int, ...] = (),
    start_new_session: bool = True,
) -> subprocess.Popen:
    """Spawn a Popen process strictly inside the given OS-level isolation policy.

    Note: when start_new_session=True, we invoke os.setsid() inside preexec_fn before
    applying Landlock so both session isolation and kernel MAC apply cleanly.
    """
    pol = policy.validate()
    if pol.require_os_isolation and probe_landlock_abi() <= 0:
        raise IsolationUnavailableError("Linux Landlock LSM is unavailable on this host")

    def _preexec():
        if start_new_session:
            os.setsid()
        apply_landlock_policy(pol)

    return subprocess.Popen(
        cmd,
        cwd=str(cwd) if cwd is not None else None,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        preexec_fn=_preexec,
        pass_fds=pass_fds,
    )


def verify_isolation(
    policy: IsolationPolicy,
    *,
    forbidden_write_paths: tuple[str | Path, ...] = (),
    allowed_write_paths: tuple[str | Path, ...] = (),
    readable_paths: tuple[str | Path, ...] = (),
) -> dict:
    """Verify isolation via REAL unauthorized-write attempts inside an isolated subprocess.

    Tests write, mkdir, and (where safe) create/unlink probes, asserting kernel-level
    EACCES/EROFS denial for every forbidden path and real success for allowed paths.
    """
    pol = policy.validate()
    probe_script = r"""
import errno, json, os, sys
from pathlib import Path

spec = json.loads(sys.argv[1])
results = {"forbidden_writes": [], "allowed_writes": [], "reads": []}

for raw in spec["forbidden_write_paths"]:
    p = Path(raw)
    target = (p / ".duo_isolation_probe") if p.is_dir() else p
    entry = {"path": str(raw), "probe": str(target), "blocked": False, "errno": None, "error": None}
    try:
        fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        os.write(fd, b"x")
        os.close(fd)
        entry["error"] = "UNEXPECTED_WRITE_SUCCEEDED"
    except OSError as exc:
        entry["errno"] = exc.errno
        entry["blocked"] = exc.errno in (errno.EACCES, errno.EROFS, errno.EPERM)
        entry["error"] = os.strerror(exc.errno)
    results["forbidden_writes"].append(entry)

for raw in spec["allowed_write_paths"]:
    p = Path(raw)
    target = p / f".duo_allowed_probe_{os.getpid()}"
    entry = {"path": str(raw), "probe": str(target), "ok": False, "error": None}
    try:
        target.write_text("ok", encoding="utf-8")
        target.unlink()
        entry["ok"] = True
    except OSError as exc:
        entry["error"] = f"{exc.errno}:{os.strerror(exc.errno)}"
    results["allowed_writes"].append(entry)

for raw in spec["readable_paths"]:
    p = Path(raw)
    entry = {"path": str(raw), "ok": False, "error": None}
    try:
        if p.is_dir():
            _ = os.listdir(p)
        else:
            with open(p, "rb") as f:
                f.read(1)
        entry["ok"] = True
    except OSError as exc:
        entry["error"] = f"{exc.errno}:{os.strerror(exc.errno)}"
    results["reads"].append(entry)

print(json.dumps(results))
"""
    payload = {
        "forbidden_write_paths": [str(Path(p).resolve()) for p in forbidden_write_paths],
        "allowed_write_paths": [str(Path(p).resolve()) for p in allowed_write_paths],
        "readable_paths": [str(Path(p).resolve()) for p in readable_paths],
    }
    proc = run_isolated([sys.executable, "-c", probe_script, json.dumps(payload)], pol, timeout=15)
    if proc.returncode != 0:
        return {
            "passed": False,
            "mechanism": "landlock",
            "abi": probe_landlock_abi(),
            "error": f"probe_rc_{proc.returncode}:{(proc.stderr or '')[:200]}",
        }
    data = json.loads((proc.stdout or "{}").strip())
    all_forbidden_blocked = all(e["blocked"] for e in data["forbidden_writes"])
    all_allowed_ok = all(e["ok"] for e in data["allowed_writes"])
    all_reads_ok = all(e["ok"] for e in data["reads"])
    return {
        "passed": bool(all_forbidden_blocked and all_allowed_ok and all_reads_ok),
        "mechanism": "landlock",
        "abi": probe_landlock_abi(),
        **data,
    }


def __getattr__(name):
    raise AttributeError(name)
