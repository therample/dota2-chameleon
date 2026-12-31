from .common import *
from io import BytesIO

# ==============================================================================
# KEYVALUES PARSER / WRITER
#
# Valve KeyValues allow the SAME key many times in one block - and items_game relies on it:
#
#     "visuals"
#     {
#         "asset_modifier" { "type" "particle_create" "modifier" "particles/a.vpcf" }
#         "asset_modifier" { "type" "particle_create" "modifier" "particles/b.vpcf" }
#     }
#
# A plain dict keeps only the LAST of those, which silently dropped every effect but one.
# Repeated keys are therefore stored as  "asset_modifier", "asset_modifier\x01 1", "asset_modifier\x01 2" ...
# (first one keeps its plain name). Iterating .items() still yields every entry in file order, the writer
# emits the original key again, and kv_base() / kv_children() give the original name back.
# ==============================================================================

DUP_SEP = "\x01"


def kv_base(key: str) -> str:
    """Original key name (strips the duplicate suffix)."""
    return key.split(DUP_SEP, 1)[0] if isinstance(key, str) and DUP_SEP in key else key


def kv_children(block, name: str) -> list:
    """All values stored under `name` in `block` (including repeated keys), in file order."""
    if not isinstance(block, dict):
        return []
    return [v for k, v in block.items() if kv_base(k) == name]


def kv_set_unique(block: dict, key: str, value) -> str:
    """Add `value` under `key`, using a duplicate-suffix key if `key` is already present. Returns the real key."""
    if key not in block:
        block[key] = value
        return key
    n = 1
    while f"{key}{DUP_SEP}{n}" in block:
        n += 1
    real = f"{key}{DUP_SEP}{n}"
    block[real] = value
    return real


# The tokenizer master pattern. One compiled scan of the whole text replaces the old
# character-by-character loop (49 MB items_game.txt: the loop alone spent ~2/3 of the
# whole parse). Alternatives, in order:
#   1 skip   - the whitespace the Valve format knows (space/tab/CR/LF/BOM) and both comment
#              forms; an UNTERMINATED /* runs to the end of the file, exactly like the old loop
#   2 pair   - a whole "key" "value" line in ONE match (this alone is ~40% of
#              the whole parse on a 49 MB items_game - the three tokens key/whitespace/value
#              used to be three matches and three Python iterations). Only tried where a
#              quoted token is followed by nothing but whitespace and ANOTHER quoted token,
#              which in Valve KeyValues is always a key with its value: a block header is
#              always followed by '{', never by a quote, so a header can never pair with the
#              next key. When the pair does not fit (a header, a lone key, an unbalanced
#              quote at the end of the file), alternative 3 reads the single token exactly
#              as the old loop did.
#              An EMPTY quoted value ('""') is legal Valve KeyValues (dota_english.txt is full
#              of them): q2 then matches "" and must NOT stall the parse.
#   3 q      - a quoted string's CONTENT. The closing quote is required unless the file ends
#              first (the old loop read to the next '"' or the end of the file, too), and
#              \" and \\ are consumed as escapes inside.
#   4 bare   - an unquoted token: everything up to whitespace, a brace or a quote. '/' is a
#              normal bare character ("models/..."), so a comment is only a comment where a
#              token starts - same as the old _skip_ws, which ran BETWEEN tokens only.
#   5 brace  - block open / close
# Match ordinary text in runs, entering the escape branch only at a backslash.
# Disjoint alternatives keep long quoted strings cheap to scan.
_TOKEN = re.compile(r'''
    (?P<skip>[\t\r\n \ufeff]+|//[^\n]*|/\*(?:[^*]|\*(?!/))*(?:\*/|\Z))
  | "(?P<q1>[^"\\]*(?:\\.[^"\\]*)*)(?:"|\Z)[\t\r\n ]*"(?P<q2>[^"\\]*(?:\\.[^"\\]*)*)(?:"|\Z)
  | "(?P<q>[^"\\]*(?:\\.[^"\\]*)*)(?:"|\Z)
  | (?P<bare>[^\t\r\n {}"]+)
  | (?P<brace>[{}])
''', re.VERBOSE | re.DOTALL)


def _unescape(raw: str) -> str:
    return raw.replace('\\"', '"').replace('\\\\', '\\') if '\\' in raw else raw


_WS = frozenset(' \t\r\n')


class KeyValueParser:
    def __init__(self, text: str):
        self.text = text
        self.pos = 0
        self.len = len(text)

    def parse(self, *, strict=False) -> dict:
        self.pos = 0
        # A local pool shares repeated field names across tens of thousands of items.
        # Avoid process-global interning of strings from arbitrary game data.
        names: dict[str, str] = {}
        root: dict = {}
        stack = [root]
        current_key = None
        # The match is classified by its first character instead of .lastindex/.group() calls:
        # what the regex can produce there is unambiguous ('//' or '/*' is always the comment
        # alternative - a bare token never starts with a comment), and one m[0] per match is
        # several C calls fewer on each of the millions of tokens.
        for m in _TOKEN.finditer(self.text):
            m0 = m[0]
            c = m0[0]
            if strict:
                if m.start() != self.pos or len(stack) > 256:
                    raise ValueError(f"Invalid KV at offset {self.pos}")
                self.pos = m.end()
                if self.pos == self.len and c == '"' and (m.end("q2") == self.len or m.end("q") == self.len):
                    raise ValueError("Unterminated KV string")
                if c == '/' and m0.startswith("/*") and (len(m0) < 4 or not m0.endswith("*/")):
                    raise ValueError("Unterminated KV comment")
            if c == '"':                       # quoted token(s) - strip the quotes, unescape only
                k = m["q1"]
                if k is not None:
                    v = _unescape(m["q2"])
                    block = stack[-1]
                    if current_key is None:
                        # a whole key-value pair in one match: the common line of the whole file
                        if '\\' in k:
                            k = _unescape(k)
                        if k in block:             # repeated key - the Valve duplicate-suffix path
                            kv_set_unique(block, k, v)
                        else:
                            block[names.setdefault(k, k)] = v
                        continue
                    # Degenerate shape the Valve files never write (a BARE key with a quoted
                    # value: baseitem "1"): the pair ate this value AND the next quoted token.
                    # That restores the old parser's exact order - the value goes to the
                    # pending key, and the eaten token (a key of its own) becomes the pending
                    # one; the next '{' / lone quote then lands exactly where it used to.
                    if current_key in block:
                        kv_set_unique(block, current_key, _unescape(k))
                    else:
                        block[current_key] = _unescape(k)
                    current_key = v
                    continue
                token = _unescape(m["q"])          # single quoted token (m["q"] is its content,
                # unterminated included - the old m0[1:-1] / m0[1:] slicing gave exactly this)
            elif c == '{' or c == '}':         # block open / close
                if strict and ((c == '{' and current_key is None)
                               or (c == '}' and (len(stack) == 1 or current_key is not None))):
                    raise ValueError(f"Unexpected KV brace at offset {m.start()}")
                if c == '{':
                    new_dict: dict = {}
                    block = stack[-1]
                    if current_key is not None:
                        if current_key in block:   # repeated key - duplicate-suffix path
                            kv_set_unique(block, current_key, new_dict)
                        else:
                            block[current_key] = new_dict
                    else:
                        kv_set_unique(block, str(len(block)), new_dict)
                    stack.append(new_dict)
                elif len(stack) > 1:
                    stack.pop()
                current_key = None
                continue
            elif c in _WS or c == '\ufeff':
                continue                       # whitespace run
            elif c == '/' and len(m0) > 1 and m0[1] in ('/', '*'):
                continue                       # // line comment or /* block comment
            else:                              # bare token
                token = m0
            if current_key is None:
                current_key = names.setdefault(token, token)
            else:
                block = stack[-1]
                if current_key in block:       # repeated key - the Valve duplicate-suffix path
                    kv_set_unique(block, current_key, token)
                else:
                    block[current_key] = token
                current_key = None
        # the whole text has been consumed - the .pos contract of the old loop (and the
        # regression test that guards it: an empty '""' value must never stall the parse)
        if strict and (len(stack) != 1 or current_key is not None or self.pos != self.len):
            raise ValueError("Incomplete KV document")
        self.pos = self.len
        return root


class KeyValueWriter:
    @staticmethod
    def _emit(data: dict, tab: str, batch: list[str], output: BytesIO) -> None:
        # Keep a single batch across blocks. Yielding each line through every
        # parent generator is costly on the deeply nested items_game tree.
        for key, value in data.items():
            if len(batch) >= 2048:
                output.write("\n".join(batch).encode("utf-8"))
                output.write(b"\n")
                batch.clear()
            key = str(key)
            if DUP_SEP in key:
                key = kv_base(key)
            if '\\' in key or '"' in key:
                key = key.replace('\\', '\\\\').replace('"', '\\"')
            if isinstance(value, dict):
                batch.append(f'{tab}"{key}"')
                batch.append(f"{tab}{{")
                KeyValueWriter._emit(value, tab + "\t", batch, output)
                batch.append(f"{tab}}}")
            else:
                v = str(value)
                if '\\' in v or '"' in v:
                    v = v.replace('\\', '\\\\').replace('"', '\\"')
                batch.append(f'{tab}"{key}"\t\t"{v}"')

    @staticmethod
    def write_bytes(data: dict, indent=0) -> bytes:
        # Bound intermediate Unicode strings even when one label needs four-byte characters.
        with BytesIO() as output:
            batch: list[str] = []
            KeyValueWriter._emit(data, "\t" * indent, batch, output)
            output.write("\n".join(batch).encode("utf-8"))
            return output.getvalue()

    @staticmethod
    def write(data: dict, indent=0) -> str:
        return KeyValueWriter.write_bytes(data, indent).decode("utf-8")
