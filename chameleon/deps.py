"""Reads compiled Source 2 resources out of the game's VPKs and follows their references."""
import re
from typing import Dict, List, Optional, Set, Tuple

from .common import *
from .vpk_io import VPKReader
from .kv3bin import KV3Error, resource_references

# Every external reference type that can appear inside a compiled resource (RERL block / KV3 text).
# `.vsnap` (particle snapshots used by models for finger/weapon effects) was missing before, which is
# one reason some items had no effects when dependencies were packed.
REF_EXTS = ("vpcf", "vmdl", "vmat", "vtex", "vanim", "vagrp", "vseq", "vsnap", "vmesh", "vphys",
            "vmorf", "vsndevts", "vsnd", "vpost", "vsndstck", "vsurf", "vcompmat", "vrman", "vxml", "vcss",
            "vjs", "vsvg")
_REF_RE = re.compile(rb"([A-Za-z0-9_\-./]{4,}?\.(?:" + "|".join(REF_EXTS).encode() + rb"))(?:_c)?(?![A-Za-z0-9_])")

JUNK_SEGMENTS = ("/test/", "/_test/", "/debug/", "/_debug/", "/temp/", "/_temp/", "/wip/", "/_wip/")


class BaseIndex:
    """path -> reader over all game VPKs (first reader wins, like the game's own search order)."""

    def __init__(self, readers: List[VPKReader]):
        self.readers = readers

    def _reader(self, path: str) -> Optional[VPKReader]:
        return next((reader for reader in self.readers if path in reader.files), None)

    def resolve(self, path: str) -> Optional[str]:
        """Real path inside the VPKs for a logical path (`.vpcf` -> `.vpcf_c`), or None."""
        p = path.lower().replace("\\", "/").lstrip("/")
        if self._reader(p) is not None:
            return p
        if not p.endswith("_c") and self._reader(p + "_c") is not None:
            return p + "_c"
        return None

    def read(self, path: str) -> Optional[Tuple[str, bytes]]:
        real = self.resolve(path)
        if not real:
            return None
        reader = self._reader(real)
        data = reader.extract_to_bytes(real) if reader else None
        return (real, data) if data else None


def scan_refs(data: bytes) -> Set[str]:
    # RERL stores real paths, including spaces, non-ASCII and extensions
    # outside the heuristic list. Retain the scan for embedded KV3 strings.
    try:
        refs = {p.replace("\\", "/").lower() for p in resource_references(data) if p}
    except KV3Error:
        refs = set()
    if refs:
        # Compressed DATA contains fragments that resemble real paths. A
        # populated external reference list takes precedence over that scan.
        return refs
    for m in _REF_RE.finditer(data):
        s = m.group(1).decode("ascii", "ignore").lower()
        if "/" in s and s[0].isalnum():
            refs.add(s)
    return refs


def walk(index: BaseIndex, roots, max_depth: int = 40, max_files: int = 4000, *, max_bytes=None) -> Tuple[Dict[str, bytes], Set[str]]:
    """Compiled files reachable from `roots` (logical paths). Returns (files, unresolved_refs)."""
    files: Dict[str, bytes] = {}
    missing: Set[str] = set()
    seen: Set[str] = set()
    stack = [(r, 0) for r in roots]
    remaining = max_bytes
    while stack and len(files) < max_files:
        path, depth = stack.pop()
        if path in seen or depth > max_depth:
            continue
        seen.add(path)
        if any(j in path for j in JUNK_SEGMENTS):
            continue
        got = index.read(path)
        if not got:
            missing.add(path)
            continue
        real, data = got
        if real in files:
            continue
        if remaining is not None:
            remaining -= len(data)
            if remaining < 0:
                raise RuntimeError("Resource dependencies exceed the pack limit. Use minimal mode.")
        files[real] = data
        if real.endswith("_c"):
            for ref in scan_refs(data):
                if ref not in seen:
                    stack.append((ref, depth + 1))
    missing.update(path for path, _ in stack if path not in seen)
    return files, missing
