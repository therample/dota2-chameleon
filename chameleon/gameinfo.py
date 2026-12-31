from .common import *
from .atomic import atomic_write
from .signatures import SignatureManager

MARKER = "Chameleon"          # written beside every line we add so it can be found and removed again
_TAG = f"// {MARKER}"
_BEGIN = "// Chameleon SearchPaths begin"
_END = "// Chameleon SearchPaths end"


_GI_TOKENS = re.compile(r'//[^\n]*|/\*.*?(?:\*/|\Z)|"(?:\\.|[^"\\])*(?:"|\Z)|[{}]|[^\s{}"]+', re.S)


def _find_block(text: str, keyword: str) -> Tuple[int, int]:
    """Keep offsets in the original byte-preserving text, ignoring quoted braces and comments."""
    previous = None
    depth = 0
    found = (-1, -1)
    start = -1
    for token in _GI_TOKENS.finditer(text):
        value = token[0]
        if value.startswith(("//", "/*")):
            if value.startswith("/*") and not value.endswith("*/"):
                raise ValueError("Unterminated gameinfo comment")
            continue
        if value.startswith('"') and (len(value) < 2 or not value.endswith('"')):
            raise ValueError("Unterminated gameinfo string")
        if value == "{":
            if previous is not None and previous[0].strip('"').lower() == keyword.lower():
                if start >= 0 or found[0] >= 0:
                    raise ValueError(f"Ambiguous {keyword} block")
                start = previous.start()
            if start >= 0:
                depth += 1
        elif value == "}" and start >= 0:
            depth -= 1
            if depth == 0:
                found = (start, token.end())
                start = -1
        previous = token
    if start >= 0:
        raise ValueError(f"Unclosed {keyword} block")
    return found


def search_paths_block(gameinfo_text: str) -> str:
    a, b = _find_block(gameinfo_text, "SearchPaths")
    if a < 0:
        raise ValueError("gameinfo.gi: SearchPaths block not found")
    return gameinfo_text[a:b]


def with_mod_folder(block: str, folder: str) -> str:
    """Add `folder` before the first `Game dota` and the first `Mod dota` line."""
    out, added_game, added_mod = [], False, False
    for line in block.splitlines():
        g = re.match(r'^(\s*)"?Game"?(\s+)"?dota"?\s*(?://.*)?$', line, re.I)
        if g and not added_game:
            out.append(f"{g.group(1)}Game{g.group(2)}{folder}\t\t{_TAG}")
            added_game = True
        m = re.match(r'^(\s*)"?Mod"?(\s+)"?dota"?\s*(?://.*)?$', line, re.I)
        if m and not added_mod:
            out.append(f"{m.group(1)}Mod{m.group(2)}{folder}\t\t{_TAG}")
            added_mod = True
        out.append(line)
    if not (added_game and added_mod):
        raise ValueError("gameinfo.gi: `Game dota` / `Mod dota` lines not found")
    return "\r\n".join(out)


def strip_patch(text: str) -> str:
    """Remove our SearchPaths block (and nothing else) from a branchspecific file."""
    if _BEGIN in text or _END in text:
        if text.count(_BEGIN) != 1 or text.count(_END) != 1 or text.index(_BEGIN) > text.index(_END):
            raise ValueError("Incomplete Chameleon registration. Check gameinfo before retrying.")
        start = text.index(_BEGIN)
        end = text.index(_END) + len(_END)
        # The newline and indentation after the end marker are ours.
        suffix = text[end:]
        text = text[:start] + re.sub(r"^\r?\n\t", "", suffix, count=1)
    for _ in range(8):
        if _TAG not in text:
            break
        mark = text.index(_TAG)
        kw = text.rfind("SearchPaths", 0, mark)
        if kw == -1:
            break
        a, b = _find_block(text[kw:], "SearchPaths")
        if a < 0 or not kw <= mark < kw + b or MOD_FOLDER_NAME not in text[kw:kw + b]:
            break
        start, end = kw, kw + b
        while start > 0 and text[start - 1] in " \t\r\n":
            start -= 1
        while end < len(text) and text[end] in " \t\r\n":
            end += 1
        joiner = "\r\n\t" if text[end:end + 1] == "}" else "\r\n"
        text = text[:start] + joiner + text[end:]
    return text


def patched_branch(branch_text: str, block: str) -> str:
    a, b = _find_block(branch_text, "FileSystem")
    if a < 0:
        raise ValueError("gameinfo_branchspecific.gi: FileSystem block not found")
    close = b - 1
    head = branch_text[:close]
    indented = "\r\n".join(("\t\t" + l.strip()) if l.strip() else l for l in block.splitlines())
    return head + _BEGIN + "\r\n" + indented + "\r\n\t" + _END + "\r\n\t" + branch_text[close:]


class GameInfoManager:
    """
    Registers the mod folder as an extra content search path.

    Differences from the old version:
      * the SearchPaths block is derived from the CURRENT gameinfo.gi (a Valve change is carried over,
        nothing is hard-coded);
      * the original branchspecific file is backed up exactly once, and never from an already-patched file;
      * restore() strips only our own lines, so a file changed by Valve or another tool is left intact.

    The optional legacy signatures setting defaults to off. Use Restore and
    verify the game files in Steam if the client reports an integrity error.
    """
    BRANCH = "gameinfo_branchspecific.gi"
    MAIN = "gameinfo.gi"

    def __init__(self, dota_path: Path, sign: bool = False, folder: str = MOD_FOLDER_NAME):
        self.folder = folder
        self.sign = sign
        self.dota_path = Path(dota_path)
        self.signatures = SignatureManager(self.dota_path, BACKUP_DIR)
        self.game_dir = self.dota_path / "game" / "dota"
        self.branch_path = self.game_dir / self.BRANCH
        self.main_path = self.game_dir / self.MAIN
        self.backup_path = BACKUP_DIR / f"{self.BRANCH}.orig"
        # kept for backward compatibility with the old attribute name
        self.gameinfo_path = self.branch_path

    @staticmethod
    def _read(p: Path) -> str:
        return p.read_bytes().decode("latin1")

    @staticmethod
    def _write(p: Path, text: str):
        atomic_write(p, text.encode("latin1"))

    def is_injected(self) -> bool:
        return self.branch_path.exists() and _TAG in self._read(self.branch_path)

    def backup(self):
        """Back up the pristine file once. Never overwrite a good backup with a patched file."""
        if not self.branch_path.exists() or self.backup_path.exists():
            return
        text = self._read(self.branch_path)
        self.backup_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(self.backup_path, strip_patch(text).encode("latin1"))

    def inject_vpk(self) -> bool:
        if not self.main_path.exists() or not self.branch_path.exists():
            log.error("gameinfo files not found under %s", self.game_dir)
            return False
        self.backup()
        current = strip_patch(self._read(self.branch_path))
        if _find_block(current, "SearchPaths")[0] >= 0:
            raise ValueError("Another SearchPaths block is active in gameinfo_branchspecific.gi")
        block = with_mod_folder(search_paths_block(self._read(self.main_path)), self.folder)
        patched = patched_branch(current, block)
        if strip_patch(patched) != current or _find_block(patched, "SearchPaths")[0] < 0:
            raise ValueError("Could not verify the gameinfo registration")
        self._write(self.branch_path, patched)
        if self.sign:
            self.signatures.patch(self.branch_path.read_bytes())      # keep the client's integrity check consistent
        return True

    def remove_vpk(self) -> bool:
        if not self.branch_path.exists():
            return True
        text = self._read(self.branch_path)
        if _TAG in text:
            self._write(self.branch_path, strip_patch(text))
        self.signatures.restore()
        return True

    def restore(self) -> bool:
        return self.remove_vpk()
