# PyInstaller: turns the Python code into a folder with ARGON.exe that needs no Python.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, copy_metadata

root = Path(SPECPATH).parent
sys.path.insert(0, str(root))
from assistant import APP_NAME  # noqa: E402

a = Analysis(
    [str(root / "assistant" / "__main__.py")],
    pathex=[str(root)],
    datas=collect_data_files("onnx_asr") + copy_metadata("keyring") + copy_metadata("onnx-asr"),
    hiddenimports=["keyring.backends.Windows", "comtypes.stream"],
    excludes=["tkinter", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtSql", "PySide6.QtTest"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name=APP_NAME, console=False, icon=str(root / "build" / "app.ico"),
          version=str(root / "build" / "version.txt"))
COLLECT(exe, a.binaries, a.datas, name=APP_NAME)
