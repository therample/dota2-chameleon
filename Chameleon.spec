# Windows x64, PyInstaller one-file distribution. Run from the repository root.
from importlib.metadata import distribution
from pathlib import Path
import re
import sys
import tomllib

from PyInstaller.utils.win32.versioninfo import (
    VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable, StringStruct, VarFileInfo, VarStruct,
)

root = Path(SPECPATH)
version = (root / "version").read_text(encoding="utf-8").strip()
manifest = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
core = (root / "chameleon/common.py").read_text(encoding="utf-8")
if (not re.fullmatch(r"\d+\.\d+\.\d+", version)
        or version != manifest["project"]["version"] or f'APP_VERSION = "{version}"' not in core):
    raise ValueError("Inconsistent Chameleon release version")
name = f"Chameleon-{version}-win-x64"
digits = tuple(map(int, version.split("."))) + (0,)
metadata = {
    "CompanyName": "Chameleon contributors", "InternalName": "Chameleon",
    "FileDescription": "Chameleon for Dota 2", "ProductName": "Chameleon",
    "FileVersion": version, "ProductVersion": version, "OriginalFilename": name + ".exe",
    "LegalCopyright": "Chameleon contributors, GPL-3.0-or-later",
}
info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=digits, prodvers=digits, mask=0x3f, flags=0,
                      OS=0x40004, fileType=1, subtype=0, date=(0, 0)),
    kids=[StringFileInfo([StringTable("040904B0", [StringStruct(k, v) for k, v in metadata.items()])]),
          VarFileInfo([VarStruct("Translation", [1033, 1200])])],
)

# Collect redistributable notices from the exact wheels being packaged.
texts = [(root / f).read_text(encoding="utf-8") for f in (
    "THIRD_PARTY.md", "LICENSE", "docs/Lucide-LICENSE.txt", "chameleon/ui/fonts/Manrope-OFL.txt",
    "chameleon/ui/fonts/Unbounded-OFL.txt")]
texts.append((Path(sys.base_prefix) / "LICENSE.txt").read_text(encoding="utf-8"))
for package in ("numpy", "pillow", "zstandard", "requests", "urllib3", "charset-normalizer",
                "idna", "certifi", "pypresence", "typing_extensions", "packaging", "setuptools", "pyinstaller"):
    wheel = distribution(package)
    for path in sorted(wheel.files):
        if ".dist-info/licenses/" in path.as_posix():
            texts.append(f"{wheel.name} {wheel.version} / {path.as_posix()}\n\n" + path.read_text(encoding="utf-8"))
notices = Path(workpath) / "OPEN-SOURCE-LICENSES.txt"
notices.write_text("\n\n" + ("\n\n" + "-" * 72 + "\n\n").join(texts), encoding="utf-8-sig")
ui = root / "chameleon" / "ui"
assets = [(str(f), "chameleon/ui") for pattern in ("index.html", "*.css", "*.js") for f in sorted(ui.glob(pattern))]
assets += [(str(f), "chameleon/ui/fonts") for f in sorted((ui / "fonts").glob("*.woff2"))]
assets += [(str(f), ".") for f in (root / "version", root / "changer.ico", notices)]
a = Analysis([str(root / "run.py")], pathex=[str(root)], binaries=[], datas=assets,
             hookspath=[str(root / "build_hooks")], hiddenimports=[], excludes=["mypy", "ruff", "vpk", "pytest", "tkinter", "unittest.mock", "IPython"],
             noarchive=False)
# Only Pillow's core BCN decoder is used. Menus and web icons go through Qt.
# Qt6Pdf is pulled in solely by the PDF image plugin, never used by our image filters.
def runtime_file(entry):
    path = entry[0].lower().replace(chr(92), "/")
    if path.startswith(("pil/_avif.", "pil/_webp.", "pil/_imagingtk.", "pil/_imagingcms.")):
        return False
    if path in ("pyside6/qt6pdf.dll", "pyside6/plugins/imageformats/qpdf.dll"):
        return False
    return not ("/qmltooling/" in path or "/qml/" in path or "_multiarray_tests." in path
                or path.endswith((".debug.pak", ".debug.bin", ".pdb", "qtwebengine_devtools_resources.pak")))


a.datas = [item for item in a.datas if runtime_file(item)]
a.binaries = [item for item in a.binaries if runtime_file(item)]
pyz = PYZ(a.pure)
# Windows scanners can briefly lock a newly assembled one-file archive.
# Allow the stock checksum operation to finish after the handle is released.
class WindowsRelease(EXE):
    @staticmethod
    def _retry_operation(func, *args, **kwargs):
        import time
        for attempt in range(4):
            try:
                return EXE._retry_operation(func, *args, **kwargs)
            except RuntimeError as error:
                if attempt == 3 or not isinstance(error.__cause__, PermissionError):
                    raise
                time.sleep(5)


exe = WindowsRelease(pyz, a.scripts, a.binaries, a.datas, [], name=name, debug=False, strip=False,
          upx=False, console=False, icon=str(root / "changer.ico"), version=info)
