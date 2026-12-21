"""Reading a checked-out repository: what files exist, which are worth showing a model, and their text."""

from __future__ import annotations

import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

SKIP_DIRS = frozenset(
    {".git", "node_modules", "vendor", "third_party", "dist", "build", ".venv", "venv", "__pycache__", ".next", "target"}
)
LOCK_FILES = frozenset(
    {
        "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb", "poetry.lock", "uv.lock",
        "Pipfile.lock", "Cargo.lock", "go.sum", "composer.lock", "Gemfile.lock",
    }
)
CODE_SUFFIXES = frozenset(
    {".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".java", ".kt", ".scala", ".c", ".cc", ".cpp", ".h",
     ".hpp", ".cs", ".rb", ".swift", ".php", ".ex", ".exs", ".jl", ".lua", ".sh"}
)  # fmt: skip
_SNIFF = 2048
_COUNT_LINES_UP_TO = 1_000_000


@dataclass(frozen=True)
class FileInfo:
    path: str  # relative, with forward slashes
    size: int
    lines: int | None  # None for binary or very large files
    binary: bool

    @property
    def readable(self) -> bool:
        return not self.binary and PurePosixPath(self.path).name not in LOCK_FILES


def inventory(root: Path) -> list[FileInfo]:
    """Every regular file under `root`, skipping git data and dependency folders.
    Files that cannot be opened (for example paths too long for this system) are left out."""
    found: list[FileInfo] = []
    for folder, subfolders, names in os.walk(root):
        subfolders[:] = sorted(name for name in subfolders if name not in SKIP_DIRS)
        for name in sorted(names):
            full = Path(folder) / name
            try:
                if full.is_symlink() or not full.is_file():
                    continue
                size = full.stat().st_size
                with full.open("rb") as handle:
                    binary = b"\0" in handle.read(_SNIFF)
                    lines = None
                    if not binary and size <= _COUNT_LINES_UP_TO:
                        handle.seek(0)
                        lines = sum(chunk.count(b"\n") for chunk in iter(lambda: handle.read(65536), b""))
            except OSError:
                continue
            found.append(FileInfo(full.relative_to(root).as_posix(), size, lines, binary))
    return found


def normalise(path: str) -> str:
    """Bring a path a model wrote into the form used by the inventory."""
    cleaned = path.strip().strip("`'\"").replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned.strip("/")


def folders(files: Iterable[FileInfo]) -> set[str]:
    """Every folder that contains at least one inventoried file."""
    found: set[str] = set()
    for info in files:
        for parent in PurePosixPath(info.path).parents:
            if str(parent) != ".":
                found.add(str(parent))
    return found


def listing(files: Sequence[FileInfo], limit: int = 1500) -> str:
    """A file list for a prompt. When the repository has more than `limit` readable files,
    the shallowest ones are kept so the overall structure stays visible."""
    # File names are untrusted too: one that contains markup or a line break is left out, so it
    # cannot close the block the list is placed in or pose as a separate line.
    readable = [info for info in files if info.readable and not set(info.path) & set("<>\r\n")]
    kept = sorted(readable, key=lambda info: (info.path.count("/"), info.path))[:limit]
    rows = [
        f"{info.path} ({info.lines} lines)" if info.lines is not None else f"{info.path} (large file)"
        for info in sorted(kept, key=lambda info: info.path)
    ]
    if len(readable) > len(kept):
        rows.append(f"[{len(readable) - len(kept)} more files in deeper folders are not listed]")
    hidden = len(files) - len(readable)
    if hidden:
        rows.append(f"[{hidden} binary, lock or oddly named files are not listed]")
    return "\n".join(rows)


_LFS_POINTER = b"version https://git-lfs.github.com/spec/v1"


def uses_lfs(root: Path, files: Sequence[FileInfo]) -> bool:
    """True when the checkout holds Git LFS pointer files in place of real content.
    A .gitattributes rule alone does not count: it may match no file."""
    for info in files:
        if info.binary or info.size > 1024:  # a pointer is three short lines of text
            continue
        try:
            with (root / info.path).open("rb") as handle:
                if handle.read(len(_LFS_POINTER)) == _LFS_POINTER:
                    return True
        except OSError:
            continue
    return False


def fallback_files(files: Sequence[FileInfo], count: int) -> list[str]:
    """A plain choice of files to read when no better plan exists: the largest source files outside tests."""
    def is_source(info: FileInfo) -> bool:
        path = PurePosixPath(info.path)
        in_tests = any(part.lower() in ("test", "tests", "__tests__", "examples", "docs") for part in path.parts[:-1])
        return info.readable and path.suffix.lower() in CODE_SUFFIXES and not in_tests

    source = sorted((info for info in files if is_source(info)), key=lambda info: (-info.size, info.path))
    return [info.path for info in source[:count]]


def read_files(root: Path, paths: Iterable[str], per_file: int, total: int) -> list[tuple[str, str]]:
    """Text of the given files, each cut to `per_file` characters and all together to `total`."""
    texts: list[tuple[str, str]] = []
    used = 0
    for path in paths:
        if used >= total:
            break
        try:
            text = (root / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        budget = min(per_file, total - used)
        if len(text) > budget:
            text = text[:budget].rstrip() + "\n[file cut here]"
        texts.append((path, text))
        used += len(text)
    return texts
