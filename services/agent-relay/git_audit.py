"""Complete, bounded Git working-tree snapshots for independent review."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Any


DEFAULT_MAX_FILE_BYTES = 10 * 1024 * 1024
DEFAULT_INLINE_BYTES = 64 * 1024
EXCLUDED_PARTS = {
    ".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    ".tox", ".venv", "venv", "node_modules", "dist", "build", "coverage",
    "cache", "tmp",
}
SENSITIVE_NAMES = {
    ".env", ".git-credentials", ".netrc", ".npmrc", ".pypirc",
    "auth.json", "credentials.json", "secrets.json",
}
SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".kdbx"}
SAFE_ENV_TEMPLATES = {".env.example", ".env.sample", ".env.template"}
IGNORED_FILES_POLICY = {
    "policy_version": 1,
    "content_policy": (
        "Git-ignored files are enumerated with metadata and hashes; content "
        "is never inlined."
    ),
    "safe_omission": (
        "Files under explicit cache, build, dependency, coverage, Python "
        "bytecode, temporary, and virtual-environment directories may be "
        "omitted from PASS blocking only when listed in ignored_files."
    ),
    "blocking_omission": (
        "Every other Git-ignored file blocks audit_complete, even when its "
        "content is intentionally omitted."
    ),
    "scope": (
        "Ignored files are observable only when they exist in the disposable "
        "checkout at audit time. A clone does not copy ignored source files."
    ),
}


def git_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env.update({"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"})
    if extra:
        env.update(extra)
    return env


def run_git(
    repo: Path,
    args: list[str],
    *,
    env: dict[str, str] | None = None,
    timeout: int = 120,
    check: bool = True,
) -> subprocess.CompletedProcess[bytes]:
    result = subprocess.run(
        ["git", *args], cwd=str(repo), stdin=subprocess.DEVNULL,
        capture_output=True, timeout=timeout, check=False, shell=False,
        env=git_env(env),
    )
    if check and result.returncode != 0:
        raise RuntimeError(
            f"git {' '.join(args)} failed ({result.returncode}): "
            f"{result.stderr.decode('utf-8', errors='replace')[-4000:]}"
        )
    return result


def text(raw: bytes) -> str:
    return raw.decode("utf-8", errors="replace").strip()


def repository_state(repo: Path) -> dict[str, Any]:
    repo = repo.resolve()
    top = Path(text(run_git(repo, ["rev-parse", "--show-toplevel"]).stdout))
    head = text(run_git(top, ["rev-parse", "HEAD"]).stdout)
    branch = text(run_git(top, ["rev-parse", "--abbrev-ref", "HEAD"]).stdout)
    status = run_git(
        top, ["status", "--porcelain=v1", "-z", "--untracked-files=all"]
    ).stdout
    remote_result = run_git(
        top, ["config", "--get", "remote.origin.url"], check=False
    )
    return {
        "top_level": str(top),
        "head": head,
        "branch": branch,
        "remote": text(remote_result.stdout) if remote_result.returncode == 0 else "",
        "clean": not bool(status),
        "status_sha256": hashlib.sha256(status).hexdigest(),
        "status_porcelain": status.decode("utf-8", errors="replace"),
    }


def path_exclusion(path: str) -> str | None:
    parts = {part.lower() for part in Path(path).parts}
    if parts & EXCLUDED_PARTS:
        return "cache_or_build_artifact"
    name = Path(path).name.lower()
    if (
        name in SENSITIVE_NAMES
        or (name.startswith(".env.") and name not in SAFE_ENV_TEMPLATES)
        or name == ".env"
    ):
        return "credential_or_secret_pattern"
    if Path(path).suffix.lower() in SENSITIVE_SUFFIXES:
        return "credential_or_secret_pattern"
    return None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_control_fingerprint(repo: Path) -> dict[str, Any]:
    """Hash security-sensitive Git control files without volatile objects/index."""

    git_dir = Path(text(run_git(repo, ["rev-parse", "--absolute-git-dir"]).stdout))
    candidates: list[Path] = [
        git_dir / "HEAD",
        git_dir / "config",
        git_dir / "packed-refs",
    ]
    for relative in ("hooks", "info", "refs"):
        base = git_dir / relative
        if base.exists():
            candidates.extend(
                path
                for path in base.rglob("*")
                if path.is_file() or path.is_symlink()
            )
    digest = hashlib.sha256()
    files = []
    for path in sorted(set(candidates)):
        if not path.exists() and not path.is_symlink():
            continue
        relative = path.relative_to(git_dir).as_posix()
        if path.is_symlink():
            value = os.fsencode(os.readlink(path))
            file_hash = hashlib.sha256(value).hexdigest()
        else:
            file_hash = sha256_file(path)
        files.append({"path": relative, "sha256": file_hash})
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(file_hash.encode("ascii"))
        digest.update(b"\0")
    return {"sha256": digest.hexdigest(), "files": files, "git_dir": str(git_dir)}


def classify_file(path: Path) -> tuple[str, str | None, bool, int]:
    lstat = path.lstat()
    if path.is_symlink():
        target = os.readlink(path)
        return "symlink", hashlib.sha256(os.fsencode(target)).hexdigest(), False, len(
            os.fsencode(target)
        )
    if not path.is_file():
        return "special", None, False, int(lstat.st_size)
    with path.open("rb") as handle:
        sample = handle.read(8192)
    binary = b"\x00" in sample
    try:
        sample.decode("utf-8")
    except UnicodeDecodeError:
        binary = True
    return "binary" if binary else "text", sha256_file(path), binary, int(
        lstat.st_size
    )


def ignored_file_entry(repo: Path, relative: str) -> dict[str, Any]:
    """Describe an ignored file without exposing its content."""

    absolute = repo / relative
    reason = path_exclusion(relative)
    entry: dict[str, Any] = {
        "path": relative,
        "reason": reason or "gitignored_unexpected_content",
        "content_included": False,
        "sha256": None,
        "size": None,
        "kind": "missing_or_unreadable",
        "blocks_audit": reason != "cache_or_build_artifact",
    }
    try:
        kind, digest, binary, size = classify_file(absolute)
    except OSError as error:
        entry["kind"] = "unreadable"
        entry["error"] = type(error).__name__
        entry["blocks_audit"] = True
        return entry
    entry.update(
        {
            "kind": kind,
            "binary": binary,
            "size": size,
            "sha256": digest,
        }
    )
    if kind == "symlink":
        entry["link_target"] = os.readlink(absolute)
    return entry


def _parse_raw_diff(raw: bytes) -> list[dict[str, Any]]:
    chunks = raw.split(b"\0")
    index = 0
    changes: list[dict[str, Any]] = []
    while index < len(chunks):
        header = chunks[index]
        index += 1
        if not header or not header.startswith(b":"):
            continue
        fields = header[1:].split()
        if len(fields) < 5:
            continue
        old_mode, new_mode, old_sha, new_sha, status_raw = fields[:5]
        status = status_raw.decode("ascii", errors="replace")
        old_path = chunks[index].decode("utf-8", errors="replace") if index < len(chunks) else ""
        index += 1
        new_path = old_path
        if status.startswith(("R", "C")):
            new_path = chunks[index].decode("utf-8", errors="replace") if index < len(chunks) else old_path
            index += 1
        changes.append(
            {
                "status": status,
                "old_mode": old_mode.decode("ascii"),
                "new_mode": new_mode.decode("ascii"),
                "old_blob": old_sha.decode("ascii"),
                "new_blob": new_sha.decode("ascii"),
                "old_path": old_path,
                "path": new_path,
            }
        )
    return changes


def build_audit_bundle(
    repo: Path,
    *,
    task_id: str,
    base_commit: str,
    output_dir: Path,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
    inline_bytes: int = DEFAULT_INLINE_BYTES,
    expected_git_control_sha256: str | None = None,
) -> dict[str, Any]:
    repo = repo.resolve()
    head = text(run_git(repo, ["rev-parse", "HEAD"]).stdout)
    stash = run_git(repo, ["stash", "list", "--format=%H"]).stdout
    control = git_control_fingerprint(repo)
    output_dir.mkdir(parents=True, exist_ok=True)
    temp_index = output_dir / f"audit-index-{task_id}-{os.getpid()}.idx"
    index_env = {"GIT_INDEX_FILE": str(temp_index)}
    run_git(repo, ["read-tree", base_commit], env=index_env)
    run_git(repo, ["add", "-A", "--", "."], env=index_env)
    combined_diff = run_git(
        repo,
        ["diff", "--cached", "--binary", "--full-index", "--find-renames", base_commit, "--"],
        env=index_env,
    ).stdout
    changes = _parse_raw_diff(
        run_git(
            repo,
            ["diff", "--cached", "--raw", "-z", "--find-renames", base_commit, "--"],
            env=index_env,
        ).stdout
    )
    current_paths = run_git(
        repo, ["ls-files", "-co", "--exclude-standard", "-z"], env=index_env
    ).stdout.split(b"\0")
    paths = sorted(
        {item.decode("utf-8", errors="replace") for item in current_paths if item}
    )
    ignored_paths = run_git(
        repo,
        ["ls-files", "--others", "--ignored", "--exclude-standard", "-z"],
    ).stdout.split(b"\0")
    ignored_files = [
        ignored_file_entry(repo, item.decode("utf-8", errors="replace"))
        for item in sorted(set(ignored_paths))
        if item
    ]
    blocking_ignored_files = [
        item for item in ignored_files if item.get("blocks_audit")
    ]
    manifest: list[dict[str, Any]] = []
    exclusions: list[dict[str, Any]] = []
    for relative in paths:
        absolute = repo / relative
        reason = path_exclusion(relative)
        if reason:
            exclusions.append(
                {"path": relative, "reason": reason, "content_included": False, "sha256": None}
            )
            continue
        try:
            kind, digest, binary, size = classify_file(absolute)
        except OSError as error:
            exclusions.append(
                {
                    "path": relative,
                    "reason": f"unreadable:{type(error).__name__}",
                    "content_included": False,
                    "sha256": None,
                }
            )
            continue
        entry: dict[str, Any] = {
            "path": relative, "kind": kind, "binary": binary, "size": size,
            "sha256": digest, "content_included": False,
        }
        if kind == "symlink":
            entry["link_target"] = os.readlink(absolute)
        elif kind == "text" and size <= inline_bytes:
            entry["text"] = absolute.read_text(encoding="utf-8", errors="replace")
            entry["content_included"] = True
        elif kind == "binary" and size <= inline_bytes:
            entry["content_base64"] = base64.b64encode(absolute.read_bytes()).decode("ascii")
            entry["content_included"] = True
        manifest.append(entry)
    manifest_digest = hashlib.sha256(
        json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    changed_paths = {item["path"] for item in changes} | {
        item["old_path"] for item in changes
    }
    changed_exclusions = [item for item in exclusions if item["path"] in changed_paths]
    blocking_exclusions = [
        item
        for item in changed_exclusions
        if item["reason"] != "cache_or_build_artifact"
    ]
    oversized_changes = [
        item["path"]
        for item in manifest
        if item["path"] in changed_paths and item["size"] > max_file_bytes
    ]
    deleted_details = []
    for change in changes:
        if not change["status"].startswith("D"):
            continue
        old_path = change["old_path"]
        detail = {
            "path": old_path, "status": "D", "size": None, "sha256": None,
            "content_included": False,
        }
        if path_exclusion(old_path):
            detail["omission_reason"] = path_exclusion(old_path)
        else:
            blob = run_git(repo, ["cat-file", "blob", change["old_blob"]]).stdout
            detail["size"] = len(blob)
            detail["sha256"] = hashlib.sha256(blob).hexdigest()
            try:
                detail["text"] = blob.decode("utf-8")
                detail["binary"] = False
                if len(blob) <= inline_bytes:
                    detail["content_included"] = True
            except UnicodeDecodeError:
                detail["binary"] = True
            if len(blob) > max_file_bytes:
                detail["omission_reason"] = "file_size_limit"
        deleted_details.append(detail)
    omissions = list(exclusions)
    omissions.extend(
        {"path": path, "reason": "file_size_limit", "content_included": False, "sha256": None}
        for path in oversized_changes
    )
    omissions.extend(ignored_files)
    existing_patches = sorted(output_dir.glob("patch-iter-*.diff"))
    iteration_hint = len(existing_patches)
    patch_path = output_dir / f"patch-iter-{iteration_hint}.diff"
    patch_path.write_bytes(combined_diff)
    manifest_path = output_dir / "FILE_MANIFEST.json"
    manifest_path.write_text(
        json.dumps(
            {
                "schema": "agent_relay.file_manifest.v1",
                "repository": str(repo),
                "base_commit": base_commit,
                "files": manifest,
                "excluded_files": exclusions,
                "ignored_files": ignored_files,
                "ignored_files_policy": IGNORED_FILES_POLICY,
                "deleted_files": deleted_details,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    return {
        "schema": "agent_relay.audit_snapshot.v1",
        "task_id": task_id,
        "base_commit": base_commit,
        "worktree_head": head,
        "head_pinned": head == base_commit,
        "stash_entries": len(stash.splitlines()),
        "git_control_sha256": control["sha256"],
        "git_control_unchanged": (
            expected_git_control_sha256 is None
            or control["sha256"] == expected_git_control_sha256
        ),
        "worktree_status": repository_state(repo)["status_porcelain"],
        "changed_files": changes,
        "deleted_files": deleted_details,
        "changed_file_manifest": [
            item for item in manifest if item["path"] in changed_paths
        ],
        "ignored_files": ignored_files,
        "blocking_ignored_files": blocking_ignored_files,
        "file_manifest_ref": str(manifest_path),
        "file_manifest_sha256": manifest_digest,
        "patch_ref": str(patch_path),
        "patch_sha256": hashlib.sha256(combined_diff).hexdigest(),
        "audit_complete": (
            not blocking_exclusions
            and not oversized_changes
            and not blocking_ignored_files
            and head == base_commit
            and not stash.strip()
            and (
                expected_git_control_sha256 is None
                or control["sha256"] == expected_git_control_sha256
            )
        ),
        "omissions": omissions,
        "max_file_bytes": max_file_bytes,
    }
