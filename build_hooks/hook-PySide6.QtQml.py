"""Widgets/WebEngine need the native Qt libraries, but no QML import tree."""
from PyInstaller.utils.hooks.qt import add_qt6_dependencies

hiddenimports, binaries, datas = add_qt6_dependencies(__file__)
