"""Use pinned Google Fonts subsets from the second launch, never swap a live face."""
from __future__ import annotations

import base64
import hashlib
import logging
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("Chameleon")

# Common UI text uses these small variable faces. Keep the bundled full fonts
# available for extended alphabets, symbols, and a completely offline first run.
_RANGES = {
    "latin": "U+0000-00FF,U+0131,U+0152-0153,U+20AC,U+2122",
    "cyrillic": "U+0301,U+0400-045F,U+0490-0491,U+04B0-04B1,U+2116",
}


@dataclass(frozen=True)
class _Face:
    family: str
    subset: str
    resource: str
    size: int
    digest: str

    @property
    def filename(self) -> str:
        return f"{self.family}-{self.subset}.woff2"

    def valid(self, data: bytes) -> bool:
        return len(data) == self.size and hashlib.sha256(data).hexdigest() == self.digest

    def style(self, data: bytes) -> str:
        encoded = base64.b64encode(data).decode("ascii")
        weight = 800 if self.family == "Manrope" else 900
        return (
            f"@font-face{{font-family:{self.family};font-style:normal;font-weight:200 {weight};"
            f"font-display:block;unicode-range:{_RANGES[self.subset]};"
            f'src:url("data:font/woff2;base64,{encoded}") format("woff2")}}'
        )


# Manrope 4.505 and Unbounded 1.701, matching the bundled Google Fonts editions.
_FACES = (
    _Face("Manrope", "latin", "manrope/v23/xn7gYHE41ni1AdIRggexSg.woff2", 24532,
          "8c2def024c1bf31aacf3624ae3c4d701269b4ec3dc765c04830839f0d36b2d9e"),
    _Face("Manrope", "cyrillic", "manrope/v23/xn7gYHE41ni1AdIRggOxSuXd.woff2", 14352,
          "447c49583b1b735cc6f566151db1d24354cec41076c55dd98455cfbde9e806c1"),
    _Face("Unbounded", "latin", "unbounded/v12/Yq6W-LOTXCb04q32xlpwu8Zf.woff2", 50904,
          "22f9b928aa3928a896340422b54d690fbb5875c30eae4c106f029c61f2289fd6"),
    _Face("Unbounded", "cyrillic", "unbounded/v12/Yq6W-LOTXCb04q32xlpwv8ZfrxE.woff2", 31424,
          "e30bf6a6063b6a47232bbd657e24c7cf4fdaf76fc2c50d92d9ee63e2ad2087cf"),
)


def _download(directory: Path, missing: list[_Face]) -> None:
    try:
        import requests
    except ImportError:
        return
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with requests.Session() as session:
            for face in missing:
                url = "https://fonts.gstatic.com/s/" + face.resource
                with session.get(url, timeout=(3, 5), allow_redirects=False, stream=True) as response:
                    if response.status_code != 200:
                        log.debug("Using bundled %s (HTTP %s)", face.filename, response.status_code)
                        return
                    data = bytearray()
                    for chunk in response.iter_content(16384):
                        data.extend(chunk)
                        if len(data) > face.size:
                            break
                if not face.valid(bytes(data)):
                    log.warning("Rejected unexpected font data for %s", face.filename)
                    return
                temp = tempfile.NamedTemporaryFile(dir=directory, delete=False)
                path = Path(temp.name)
                try:
                    with temp:
                        temp.write(data)
                    path.replace(directory / face.filename)
                finally:
                    path.unlink(missing_ok=True)
    except (OSError, requests.RequestException) as exc:
        log.debug("Using bundled interface fonts (%s)", exc)


def session_styles(directory: Path) -> str:
    """Choose one complete revision for this window. A miss never waits on the network."""
    styles = []
    missing = []
    for face in _FACES:
        try:
            with (directory / face.filename).open("rb") as file:
                data = file.read(face.size + 1)
        except OSError:
            data = b""
        if face.valid(data):
            styles.append(face.style(data))
        else:
            missing.append(face)
    if missing:
        threading.Thread(target=_download, args=(directory, missing), daemon=True, name="webfonts").start()
        return ""
    return "\n".join(styles)
