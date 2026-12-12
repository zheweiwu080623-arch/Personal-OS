"""FilesystemAdapter —— 只读**注册过的路径 / 目录**（默认绝不全盘扫描）。

scope 形如：
    {"paths": ["C:\\...\\README.md", "C:\\...\\docs\\*.md"],   # 单个文件或 glob
     "dirs":  ["[PIGEON_SOURCE_ROOT]"],                                  # 显式注册的目录（会遍历）
     "include": ["*.py", "*.md"], "exclude": ["**/.git/**"],   # 目录遍历时的过滤
     "max_files": 400,
     "emit_modified": true, "modified_within_hours": 72}

产出（构建指令 §3）：
  * 文件在     → line=file_exists   （MEDIUM，可以做判据的证据）
  * 文件不在   → file_missing       （反向证据，会让判据 UNSATISFIED）
  * 目录快照   → dir_snapshot       （**中性**：只说明"这个目录现在长这样"）
  * 近期改动   → file_modified      （**中性**：改过 ≠ 做完，除非判据点名它）

**文件变化永远不直接产生 Task DONE** —— 它只产生证据，能不能算完成由 completion criteria 决定。
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import pathlib
import time
import uuid

from ...store import now_iso
from ..model import Evidence
from .base import AdapterUnavailable, SourceAdapter


def _fingerprint(path: pathlib.Path, *, max_hash_bytes: int = 65536) -> str:
    """有界文件指纹：metadata + 头尾样本哈希，不读取或复制整份文件。"""
    try:
        st = path.stat()
        limit = max(1024, min(int(max_hash_bytes or 65536), 1024 * 1024))
        with path.open("rb") as fh:
            head = fh.read(limit)
            if st.st_size > limit:
                fh.seek(max(0, st.st_size - limit))
                tail = fh.read(limit)
            else:
                tail = b""
        h = hashlib.sha256(head + b"\0" + tail).hexdigest()[:16]
        return f"{st.st_size}-{int(st.st_mtime)}-{h}"
    except OSError:
        return "unreadable"


class FilesystemAdapter(SourceAdapter):
    source_type = "FILESYSTEM"
    name = "filesystem"

    def discover(self) -> dict:
        paths = self.scope.get("paths") or []
        dirs = self.scope.get("dirs") or []
        if not paths and not dirs:
            return {"available": False,
                    "detail": "scope.paths 与 scope.dirs 都是空的 —— 必须显式声明要看什么"}
        missing = []
        # Explicit file paths may legitimately disappear; pull() emits a
        # source-owned file_missing negative evidence for those.  A registered
        # *directory root* is different: if the root itself is gone, the source
        # must be unavailable rather than reporting a successful empty scan.
        for raw in dirs:
            root = pathlib.Path(os.path.expandvars(os.path.expanduser(str(raw))))
            if not root.is_dir():
                missing.append(f"目录不存在：{root}")
        if missing:
            return {
                "available": False,
                "detail": "；".join(missing[:5]) + (
                    f"（另有 {len(missing) - 5} 条）" if len(missing) > 5 else ""),
                "missing": missing,
                "scope": self.scope,
            }
        return {"available": True,
                "detail": f"注册的 {len(paths)} 条路径规则、{len(dirs)} 个目录均存在",
                "scope": self.scope}

    # ---- 目录遍历（有上限、有过滤、不越界、不跟符号链接） ----
    def _walk_dirs(self) -> list[pathlib.Path]:
        import fnmatch
        include = self.scope.get("include") or ["*"]
        exclude = self.scope.get("exclude") or [".git", "node_modules", "__pycache__",
                                                ".scratch", ".venv", "outbox", "tmp", "cache",
                                                "~*", "*.tmp", "*.swp", "*.swo", ".#*",
                                                "*.bak-*", ".DS_Store", "Thumbs.db"]
        cap = int(self.scope.get("max_files") or 400)
        out: list[pathlib.Path] = []
        for raw in (self.scope.get("dirs") or []):
            root = pathlib.Path(os.path.expandvars(os.path.expanduser(str(raw))))
            if not root.is_dir():
                continue
            for path in sorted(root.rglob("*")):
                if len(out) >= cap:
                    raise AdapterUnavailable(
                        f"目录扫描达到 max_files={cap}；为避免漏删误判，保留旧快照。"
                        "请缩小来源目录或提高明确配置的上限。")
                if path.is_symlink():
                    continue
                if not path.is_file():
                    continue
                # 排除规则只看**相对注册目录**的那几段 —— 否则"注册的目录恰好位于一个叫
                # cache / tmp / .scratch 的父目录下"就会整目录静默取不到东西
                # （这个 bug 被 tests/test_real_sources.py 抓到过一次）。
                try:
                    rel = path.relative_to(root)
                except ValueError:
                    continue
                rel_text = rel.as_posix().lower()
                name = path.name.lower()
                if any(fnmatch.fnmatch(rel_text, str(ex).lower())
                       or fnmatch.fnmatch(name, str(ex).lower())
                       or str(ex).lower().strip("*") in {p.lower() for p in rel.parts}
                       for ex in exclude):
                    continue
                if not any(fnmatch.fnmatch(name, str(pat).lower()) for pat in include):
                    continue
                out.append(path)
        return out

    def _expand(self) -> list[pathlib.Path]:
        out: list[pathlib.Path] = []
        for pattern in (self.scope.get("paths") or []):
            expanded = os.path.expandvars(os.path.expanduser(str(pattern)))
            if any(ch in expanded for ch in "*?["):
                out.extend(pathlib.Path(p) for p in sorted(glob.glob(expanded, recursive=True)))
            else:
                out.append(pathlib.Path(expanded))
        # 去重且保持稳定顺序
        seen, uniq = set(), []
        for p in out:
            key = str(p).lower()
            if key not in seen:
                seen.add(key)
                uniq.append(p)
        return uniq

    def _snapshot_path(self) -> pathlib.Path:
        data_dir = pathlib.Path((self.context or {}).get("data_dir") or ".")
        key = hashlib.sha256(
            json.dumps({"id": self.source_id, "scope": self.scope},
                       ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()[:20]
        return data_dir / "store" / "filesystem_snapshots" / f"{key}.json"

    def _load_snapshot(self) -> dict[str, dict]:
        path = self._snapshot_path()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            rows = data.get("files") if isinstance(data, dict) else data
            return {str(r["path"]): r for r in (rows or [])
                    if isinstance(r, dict) and r.get("path")}
        except (FileNotFoundError, OSError, ValueError, TypeError):
            return {}

    def _save_snapshot(self, files: dict[str, dict]) -> None:
        path = self._snapshot_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
        payload = {
            "schema": "uos.filesystem_snapshot.v1",
            "source": self.source_id,
            "saved_at": now_iso(),
            "files": sorted(files.values(), key=lambda r: str(r.get("path") or "")),
        }
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        last_error = None
        for attempt in range(6):
            try:
                os.replace(tmp, path)
                return
            except PermissionError as exc:
                last_error = exc
                if attempt < 5:
                    time.sleep(0.05 * (attempt + 1))
        try:
            tmp.unlink()
        except OSError:
            pass
        raise last_error

    def after_commit(self, committed: list[dict]) -> dict:
        """只在证据都成功入库后推进 filesystem cursor（目录快照）。"""
        snapshot = getattr(self, "_pending_snapshot", None)
        if snapshot is None:
            return {"consumed": {}}
        self._save_snapshot(snapshot)
        self._pending_snapshot = None
        return {"consumed": {"filesystem_snapshot": len(snapshot)}}

    def _record_for(self, path: pathlib.Path, *, max_hash_bytes: int) -> dict | None:
        try:
            if path.is_symlink() or not path.is_file():
                return None
            st = path.stat()
            fp = _fingerprint(path, max_hash_bytes=max_hash_bytes)
            return {
                "path": str(path),
                "size": int(st.st_size),
                "mtime": int(st.st_mtime),
                "fingerprint": fp,
            }
        except (OSError, PermissionError):
            return None

    def pull(self) -> list[dict]:
        """Bounded reconciliation: created/modified/deleted/moved from one stable snapshot."""
        facts: list[dict] = []
        max_hash_bytes = int(self.scope.get("max_hash_bytes") or 65536)
        debounce = max(0.0, float(self.scope.get("debounce_seconds", 1.5)))
        now = time.time()
        snapshot = self._load_snapshot()
        baseline = not bool(snapshot)
        next_snapshot: dict[str, dict] = dict(snapshot)
        current: dict[str, dict] = {}
        seen_paths: set[str] = set()

        for pattern in (self.scope.get("paths") or []):
            expanded = os.path.expandvars(os.path.expanduser(str(pattern)))
            if any(ch in expanded for ch in "*?["):
                continue
            path = pathlib.Path(expanded)
            if not path.exists() or not path.is_file():
                facts.append({
                    "subject": str(path), "event": "file_missing",
                    "data": {"path": str(path), "change_kind": "missing"},
                    "token": "missing", "timestamp": now_iso(),
                })

        for path in list(self._expand()) + self._walk_dirs():
            record = self._record_for(path, max_hash_bytes=max_hash_bytes)
            if record is None:
                continue
            key = str(path)
            seen_paths.add(key)
            old = snapshot.get(key)
            changing = bool(old and old.get("fingerprint") != record["fingerprint"])
            fresh_write = (now - float(record.get("mtime") or 0)) < debounce
            if changing and debounce and fresh_write:
                # Not settled yet: keep the previous stable version so a move/delete
                # decision cannot be made from a half-written file.
                next_snapshot[key] = old
                continue
            current[key] = record
            if not old:
                facts.append({
                    "subject": key, "event": "file_exists",
                    "data": {"path": key, "size": record["size"],
                             "mtime": record["mtime"], "mtime_iso": _iso(record["mtime"]),
                             "fingerprint": record["fingerprint"],
                             "change_kind": "baseline" if baseline else "created"},
                    "token": f"created:{record['fingerprint']}",
                    "timestamp": _iso(record["mtime"]),
                })
            elif old.get("fingerprint") != record["fingerprint"]:
                facts.append({
                    "subject": key, "event": "file_modified",
                    "data": {"path": key, "size": record["size"],
                             "mtime": record["mtime"], "mtime_iso": _iso(record["mtime"]),
                             "fingerprint": record["fingerprint"],
                             "previous_fingerprint": old.get("fingerprint"),
                             "change_kind": "modified"},
                    "token": f"modified:{old.get('fingerprint')}:{record['fingerprint']}",
                    "timestamp": _iso(record["mtime"]),
                })

        removed = [key for key in snapshot if key not in seen_paths]
        created = [key for key in current if key not in snapshot]
        removed_by_fp: dict[str, list[str]] = {}
        created_by_fp: dict[str, list[str]] = {}
        for key in removed:
            fp = str((snapshot.get(key) or {}).get("fingerprint") or "")
            if fp:
                removed_by_fp.setdefault(fp, []).append(key)
        for key in created:
            fp = str((current.get(key) or {}).get("fingerprint") or "")
            if fp:
                created_by_fp.setdefault(fp, []).append(key)
        moved_from = set()
        moved_to = set()
        for fp, targets in created_by_fp.items():
            sources = removed_by_fp.get(fp) or []
            if len(sources) != 1 or len(targets) != 1:
                continue
            src, dst = sources[0], targets[0]
            moved_from.add(src)
            moved_to.add(dst)
            record = current[dst]
            facts = [f for f in facts
                     if not (f.get("subject") == dst and f.get("data", {}).get("change_kind") == "created")]
            facts.append({
                "subject": dst, "event": "file_moved",
                "data": {"path": dst, "from_path": src, "size": record["size"],
                         "mtime": record["mtime"], "mtime_iso": _iso(record["mtime"]),
                         "fingerprint": record["fingerprint"], "change_kind": "moved"},
                "token": f"moved:{src}:{dst}:{record['fingerprint']}",
                "timestamp": _iso(record["mtime"]),
            })
            next_snapshot.pop(src, None)
        for key in removed:
            if key in moved_from:
                continue
            old = snapshot.get(key) or {}
            facts.append({
                "subject": key, "event": "file_missing",
                "data": {"path": key, "previous_fingerprint": old.get("fingerprint"),
                         "change_kind": "deleted"},
                "token": f"deleted:{old.get('fingerprint') or 'unknown'}",
                "timestamp": now_iso(),
            })
            next_snapshot.pop(key, None)
        for key in current:
            if key in moved_to:
                next_snapshot[key] = current[key]
            else:
                next_snapshot[key] = current[key]
        self._pending_snapshot = next_snapshot
        return facts

    def normalize(self, raw: dict) -> Evidence:
        return Evidence(
            source=self.source_id, source_type=self.source_type,
            subject=raw["subject"], event=raw["event"], data=raw.get("data") or {},
            timestamp=raw.get("timestamp") or now_iso(),
            provenance={"adapter": self.name, "token": raw.get("token"), "path": raw.get("subject")},
            **self.default_links(raw),
        )


def _iso(ts: float) -> str:
    import datetime as dt
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).replace(microsecond=0).isoformat()

