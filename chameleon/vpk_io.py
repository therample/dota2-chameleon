from .common import *
import hashlib
from array import array
from collections.abc import Mapping
from .atomic import atomic_output
# ==============================================================================
# VPK READER
# ==============================================================================
# Source 2 VPK v1/v2 reader.
#
# Important VPK v2 entry layout:
#   uint32 crc
#   uint16 preload_bytes
#   uint16 archive_index
#   uint32 offset
#   uint32 length
#   uint16 terminator (0xFFFF)
#   uint8  preload[preload_bytes]
#
# The previous implementation read only 16 bytes and consumed the terminator
# afterwards. That is unsafe because the preload length belongs to the same
# 18-byte record. The reader below follows the same record layout as the
# reference implementation used by dota2-mod-manager.
# ==============================================================================

_ENTRY = struct.Struct("<IHHIIH")


class _Directory(Mapping[str, dict]):
    """Packed filenames and entry data, indexed in archive order by 32-bit offsets.

    Hashes only choose a starting slot. Compare the entire normalized filename
    on each probe, including its length, so collisions cannot alias resources.
    """

    def __init__(self, tree_size: int):
        # The estimate is a hint only. Grow for archives with unusually short names.
        self._slots = array("I", [0]) * (1 << max(3, (tree_size // 30).bit_length()))
        self._names = bytearray()
        self._ends = array("I", [0])
        self._records = bytearray()
        self._offsets = array("I")

    def __len__(self):
        return len(self._offsets)

    def __iter__(self):
        # Decode a bounded batch at once for callers that scan the entire index.
        for start in range(0, len(self), 1024):
            end = min(start + 1024, len(self))
            block = self._names[self._ends[start]:self._ends[end] - 1]
            yield from block.decode("utf-8").split("\0")

    def _slot(self, key: bytes) -> int:
        mask = len(self._slots) - 1
        slot = hash(key) & mask
        while index := self._slots[slot]:
            start = self._ends[index - 1]
            if self._ends[index] - start == len(key) + 1 and self._names.startswith(key, start):
                break
            slot = (slot + 1) & mask
        return slot

    def add(self, key: bytes, metadata: bytes):
        if len(self) * 3 >= len(self._slots) * 2:
            self._slots = array("I", [0]) * (2 * len(self._slots))
            for i, name in enumerate(self, 1):
                self._slots[self._slot(name.encode("utf-8"))] = i
        slot = self._slot(key)
        index = self._slots[slot]
        if index:
            self._offsets[index - 1] = len(self._records)
        else:
            self._names.extend(key)
            self._names.append(0)
            self._ends.append(len(self._names))
            self._offsets.append(len(self._records))
            self._slots[slot] = len(self._offsets)
        self._records.extend(metadata)

    def __contains__(self, path):
        return isinstance(path, str) and bool(self._slots[self._slot(path.encode("utf-8"))])

    def __getitem__(self, path):
        if not isinstance(path, str):
            raise KeyError(path)
        index = self._slots[self._slot(path.encode("utf-8"))]
        if not index:
            raise KeyError(path)
        pos = self._offsets[index - 1]
        crc, size, archive, offset, length, _ = _ENTRY.unpack_from(self._records, pos)
        pos += _ENTRY.size
        return {"crc": crc, "archive_index": archive, "offset": offset, "length": length,
                "preload": bytes(self._records[pos:pos + size])}


class VPKReader:
    VPK_SIGNATURE = 0x55AA1234
    VPK_VERSION = 2
    INLINE_ARCHIVE = 0x7FFF

    def __init__(self, vpk_path: Path):
        self.path = Path(vpk_path)
        self.files: Mapping[str, dict] = {}
        self.version = 0
        self.tree_size = 0
        self.header_size = 12
        self.file_data_size = 0
        self.data_section_offset = 0
        self._parse()

    @staticmethod
    def _normalize_path(path: str) -> str:
        path = str(path).replace("\\", "/").strip("/")
        while "//" in path:
            path = path.replace("//", "/")
        return path.lower()

    def _parse(self):
        if not self.path.exists():
            return

        try:
            # the whole tree is read into memory ONCE and parsed by index scanning
            # (find + slice). The old reader pulled the tree byte-by-byte through f.read(1),
            # which was by far the slowest part of every start: ~200k entries x ~30 chars of
            # per-character reads for Dota's pak01_dir.vpk alone.
            with open(self.path, "rb") as f:
                header = f.read(12)
                if len(header) != 12:
                    return

                sig, version, tree_size = struct.unpack("<III", header)

                if sig != self.VPK_SIGNATURE:
                    log.error("Invalid VPK signature: %s", self.path)
                    return

                if version not in (1, 2):
                    log.error("Unsupported VPK version %s: %s", version, self.path)
                    return

                self.version = version
                self.tree_size = tree_size

                if version == 2:
                    extra = f.read(16)
                    if len(extra) != 16:
                        return

                    (
                        self.file_data_size,
                        _archive_md5_size,
                        _other_md5_size,
                        _signature_size,
                    ) = struct.unpack("<IIII", extra)

                    self.header_size = 28
                else:
                    self.header_size = 12

                self.data_section_offset = self.header_size + self.tree_size
                file_size = os.fstat(f.fileno()).st_size
                if self.data_section_offset > file_size or not self.tree_size:
                    raise ValueError("Invalid directory size")
                if version == 2:
                    end = (self.data_section_offset + self.file_data_size + _archive_md5_size
                           + _other_md5_size + _signature_size)
                    if end > file_size:
                        raise ValueError("Truncated VPK sections")
                else:
                    self.file_data_size = file_size - self.data_section_offset
                tree = f.read(self.tree_size)

            if len(tree) != self.tree_size:
                raise ValueError(f"Truncated VPK tree in {self.path}")

            files = _Directory(len(tree))  # Only publish a complete directory.
            n = self.tree_size
            pos = 0

            while True:
                z = tree.find(b"\x00", pos)
                if z < 0:
                    raise ValueError("Unterminated VPK tree string")
                ext = tree[pos:z]
                pos = z + 1
                if not ext:
                    break                                # end of extensions

                while True:
                    z = tree.find(b"\x00", pos)
                    if z < 0:
                        raise ValueError("Unterminated VPK tree string")
                    directory = tree[pos:z]
                    pos = z + 1
                    if not directory:
                        break                            # end of directories for this extension

                    prefix = b"" if directory == b" " else directory + b"/"
                    suffix = b"" if ext == b" " else b"." + ext
                    while True:
                        z = tree.find(b"\x00", pos)
                        if z < 0:
                            raise ValueError("Unterminated VPK tree string")
                        filename = tree[pos:z]
                        pos = z + 1
                        if not filename:
                            break                        # end of filenames for this directory

                        record = pos
                        if pos + _ENTRY.size > n:
                            raise ValueError(f"Truncated VPK entry in {self.path}")
                        _, preload_size, archive_index, offset, length, terminator = _ENTRY.unpack_from(tree, pos)
                        pos += _ENTRY.size + preload_size
                        if terminator != 0xFFFF or pos > n:
                            raise ValueError(f"Invalid VPK entry or preload in {self.path}")

                        path = prefix + filename + suffix
                        if not path.isascii() or b"\\" in path or b"//" in path:
                            path = self._normalize_path(path.decode("utf-8", "replace")).encode("utf-8")
                        else:
                            path = path.strip(b"/").lower()
                        if archive_index == self.INLINE_ARCHIVE and length and offset + length > self.file_data_size:
                            raise ValueError(f"VPK entry outside data section: {path!r}")
                        files.add(path, tree[record:pos])

            if tree[pos:].strip(b"\0"):
                raise ValueError("Unexpected data after VPK directory")
            self.files = files
            log.info(
                "VPK %s: %d files",
                self.path.name,
                len(self.files),
            )

        except Exception as e:
            log.error("VPK parse error %s: %s", self.path, e)

    def _resolve_archive(self, archive_index: int) -> Optional[Path]:
        if archive_index == self.INLINE_ARCHIVE:
            return self.path

        name = self.path.name

        if name.lower().endswith("_dir.vpk"):
            stem = name[:-8]
        else:
            stem = self.path.stem

        candidates = (
            self.path.parent / f"{stem}_{archive_index:03d}.vpk",
            self.path.parent / f"{stem}_{archive_index}.vpk",
        )

        for candidate in candidates:
            if candidate.exists():
                return candidate

        return None

    def _read_entry_data(self, entry: dict, output=None) -> Optional[bytes]:
        """Validate the same bounds and CRC for both streaming and in-memory reads."""
        try:
            preload = entry.get("preload", b"")
            archive_index = entry["archive_index"]
            offset = entry["offset"]
            length = entry["length"]
            crc = zlib.crc32(preload)
            if output is not None:
                output.write(preload)
            result = preload
            if length:
                source: Optional[Path]
                if archive_index == self.INLINE_ARCHIVE:
                    source = self.path
                    offset += self.data_section_offset
                else:
                    source = self._resolve_archive(archive_index)
                    if source is None:
                        return None
                with open(source, "rb") as f:
                    if offset + length > os.fstat(f.fileno()).st_size:
                        return None
                    f.seek(offset)
                    while length:
                        chunk = f.read(min(length, 1024 * 1024) if output is not None else length)
                        if not chunk:
                            return None
                        crc = zlib.crc32(chunk, crc)
                        if output is None:
                            result += chunk
                        else:
                            output.write(chunk)
                        length -= len(chunk)
            if crc != entry["crc"]:
                log.warning("VPK checksum mismatch in %s at offset %s", self.path.name, offset)
                return None
            return result
        except (OSError, ValueError, KeyError) as exc:
            log.warning("VPK read or write failed: %s", exc)
            return None

    def extract_file(self, filepath: str, output: Path) -> bool:
        entry = self.files.get(self._normalize_path(filepath))
        if entry is None:
            return False
        try:
            output.parent.mkdir(parents=True, exist_ok=True)
            with atomic_output(output) as out:
                if self._read_entry_data(entry, out) is None:
                    raise ValueError("Incomplete VPK extraction")
            return True
        except (OSError, ValueError) as exc:
            log.warning("Cannot extract %s: %s", filepath, exc)
            return False

    def extract_to_bytes(self, filepath: str) -> Optional[bytes]:
        filepath = self._normalize_path(filepath)
        entry = self.files.get(filepath)

        if entry is None:
            return None

        return self._read_entry_data(entry)

    def verify_standalone(self) -> None:
        """Check our inline v2 output in one sequential pass before publication.

        Incoming Valve archives can have other section layouts. Only use this
        stricter contract for files produced by build_standalone.
        """
        with self.path.open("rb") as stream:
            header = stream.read(28)
            if len(header) != 28 or not self.files:
                raise ValueError("Empty or invalid staged VPK")
            sig, version, tree_len, total, archives, other, signature = struct.unpack("<7I", header)
            if ((sig, version, archives, other, signature) != (0x55AA1234, 2, 0, 48, 0)
                    or tree_len != self.tree_size or total != self.file_data_size
                    or 28 + tree_len + total + 48 != os.fstat(stream.fileno()).st_size):
                raise ValueError("Invalid standalone VPK sections")
            tree = stream.read(tree_len)
            whole = hashlib.md5(header)
            whole.update(tree)
            pos = 0
            for name in sorted(self.files):
                entry = self.files[name]
                if entry["archive_index"] != self.INLINE_ARCHIVE or entry["offset"] != pos:
                    raise ValueError(f"Unexpected standalone entry: {name}")
                crc = zlib.crc32(entry["preload"])
                left = entry["length"]
                while left:
                    chunk = stream.read(min(left, 1024 * 1024))
                    if not chunk:
                        raise ValueError(f"Incomplete standalone file: {name}")
                    crc = zlib.crc32(chunk, crc)
                    whole.update(chunk)
                    pos += len(chunk)
                    left -= len(chunk)
                if crc != entry["crc"]:
                    raise ValueError(f"Invalid staged CRC: {name}")
            digests = hashlib.md5(tree).digest() + hashlib.md5(b"").digest()
            whole.update(digests)
            if pos != total or stream.read(49) != digests + whole.digest():
                raise ValueError("Invalid staged VPK checksums")

    def find_file(self, name_part: str) -> Optional[str]:
        name_lower = self._normalize_path(name_part)

        # Exact path is always preferred.
        if name_lower in self.files:
            return name_lower

        # Suffix matching is deliberately conservative. It is only used by
        # callers that explicitly request a fallback.
        matches = [
            path for path in self.files
            if path.endswith("/" + name_lower) or path == name_lower
        ]

        if len(matches) == 1:
            return matches[0]

        return None

    def has_file(self, filepath: str) -> bool:
        return self._normalize_path(filepath) in self.files


# ==============================================================================
# VPK BUILDER
# ==============================================================================

class VPKBuilder:
    VPK_SIGNATURE = 0x55AA1234
    VPK_VERSION = 2
    INLINE_ARCHIVE = 0x7FFF
    CHAMELEON_MARKER = b"CHAMELEON_VPK_V13"

    def __init__(self, *, max_bytes=None):
        # Path, not CRC, is the identity of a VPK entry.
        # Two different paths may legitimately contain identical bytes.
        self._path_index: Dict[str, dict] = {}
        self.max_bytes = max_bytes
        self.total_bytes = 0

    @property
    def entries(self) -> List[dict]:
        return list(self._path_index.values())

    @staticmethod
    def _normalize_path(path: str) -> str:
        path = str(path).replace("\\", "/").strip("/")
        while "//" in path:
            path = path.replace("//", "/")
        return path.lower()

    def contains(self, vpk_path: str) -> bool:
        return self._normalize_path(vpk_path) in self._path_index

    def add_file(
        self,
        source: Path,
        vpk_path: str,
        *,
        preload: bytes = b"",
    ):
        data = Path(source).read_bytes()
        self.add_data(data, vpk_path, preload=preload)

    def add_data(
        self,
        data: bytes,
        vpk_path: str,
        *,
        preload: bytes = b"",
    ):
        if data is None:
            return

        if not isinstance(data, bytes):
            data = bytes(data)

        if not data and not preload:
            log.warning("Skipping empty data for VPK: %s", vpk_path)
            return

        if not isinstance(preload, bytes):
            preload = bytes(preload)

        path = self._normalize_path(vpk_path)
        if (not path or "\0" in path or ":" in path or path.endswith(".")
                or any(part in (".", "..", " ") for part in path.split("/"))):
            raise ValueError(f"Invalid VPK path: {vpk_path!r}")

        if len(preload) > 0xFFFF:
            raise ValueError("VPK preload is larger than uint16")

        # If the same path is added again, replace it. This makes the builder
        # deterministic and lets a later style/resource override an earlier
        # candidate without creating duplicate tree entries.
        old = self._path_index.get(path)
        total = self.total_bytes + len(data) + len(preload)
        if old is not None:
            total -= len(old["data"]) + len(old["preload"])
        if self.max_bytes is not None and total > self.max_bytes:
            raise RuntimeError("Mod exceeds the pack limit. Use minimal mode or fewer picks.")
        entry: dict = {
            "path": path,
            "data": data,
            "preload": preload,
            "crc": zlib.crc32(data, zlib.crc32(preload)) & 0xFFFFFFFF,
        }

        self._path_index[path] = entry
        self.total_bytes = total

    def build_standalone(self, output_path: Path):
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        sorted_entries = sorted(
            self._path_index.values(),
            key=lambda e: e["path"],
        )

        # We intentionally keep data in the main data section. It avoids the
        # previous "every small file becomes preload" behavior and means the
        # offsets are unambiguous. The VPK reader still fully supports preload
        # for Valve archives and external tools.
        file_data_size = 0
        offset_map: Dict[str, Tuple[int, int]] = {}

        for entry in sorted_entries:
            data = entry["data"]

            offset_map[entry["path"]] = (file_data_size, len(data))
            file_data_size += len(data)
            if file_data_size > 0xFFFFFFFF:
                raise ValueError("Standalone VPK exceeds its 32-bit file data limit")

        by_ext: Dict[str, Dict[str, List[dict]]] = {}

        for entry in sorted_entries:
            path = entry["path"]
            filename = path.rsplit("/", 1)[-1]

            if "." in filename[1:]:
                ext = filename.rsplit(".", 1)[1]
            else:
                ext = " "

            directory = path.rsplit("/", 1)[0] if "/" in path else " "

            by_ext.setdefault(ext, {}).setdefault(directory, []).append(entry)

        tree_data = bytearray()

        def write_cstring(value: str):
            tree_data.extend(value.encode("utf-8"))
            tree_data.append(0)

        for ext in sorted(by_ext):
            write_cstring(ext)

            for directory in sorted(by_ext[ext]):
                write_cstring(directory)

                for entry in sorted(
                    by_ext[ext][directory],
                    key=lambda e: e["path"],
                ):
                    path = entry["path"]
                    filename = path.rsplit("/", 1)[-1]

                    if ext != " " and "." in filename:
                        filename = filename.rsplit(".", 1)[0]

                    write_cstring(filename)

                    offset, length = offset_map[path]
                    preload = entry["preload"]

                    # Exact 18-byte VPK entry metadata.
                    tree_data.extend(
                        struct.pack(
                            "<IHHIIH",
                            entry["crc"],
                            len(preload),
                            self.INLINE_ARCHIVE,
                            offset,
                            length,
                            0xFFFF,
                        )
                    )

                    if preload:
                        tree_data.extend(preload)

                # End of filenames in this directory.
                tree_data.append(0)

            # End of directories for this extension.
            tree_data.append(0)

        # End of extensions.
        tree_data.append(0)

        # VPK v2 layout:
        #   header(28) | tree | file data | archive-MD5 entries (none: single embedded archive)
        #   | other-MD5 section (48 bytes: tree MD5, archive-MD5-section MD5, whole-file MD5) | signature (none)
        tree_md5 = hashlib.md5(tree_data).digest()
        archive_md5_section = b""
        archive_section_md5 = hashlib.md5(archive_md5_section).digest()
        header = struct.pack(
            "<IIIIIII",
            self.VPK_SIGNATURE, self.VPK_VERSION,
            len(tree_data), file_data_size,
            len(archive_md5_section), 48, 0,
        )
        # Feed the exact on-disk order into the VPK checksum. A full build can
        # be hundreds of MB, so never concatenate a second copy of its assets.
        whole = hashlib.md5()
        with atomic_output(output_path) as f:
            def emit(chunk):
                whole.update(chunk)
                f.write(chunk)

            emit(header)
            emit(tree_data)
            for entry in sorted_entries:
                emit(entry["data"])
            emit(archive_md5_section)
            emit(tree_md5)
            emit(archive_section_md5)
            f.write(whole.digest())

        log.info(
            "VPK built: %s (%d files, %d bytes data)",
            output_path.name,
            len(sorted_entries),
            file_data_size,
        )

        return output_path


