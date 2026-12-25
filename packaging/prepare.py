"""Makes the icon and the version file from the names in assistant/__init__.py."""

import os
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from assistant import APP_NAME, VERSION  # noqa: E402
from assistant.ui.look import mark  # noqa: E402

qt = QApplication([])
out = root / "build"
out.mkdir(exist_ok=True)
mark(256).save(str(out / "icon.png"))
from PIL import Image  # noqa: E402

Image.open(out / "icon.png").save(out / "app.ico", sizes=[(s, s) for s in (16, 20, 24, 32, 48, 64, 128, 256)])
numbers = ", ".join([*VERSION.split("."), "0"])
(out / "version.txt").write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers=({numbers}), prodvers=({numbers}), mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0),
  kids=[StringFileInfo([StringTable('040904B0', [
      StringStruct('FileDescription', '{APP_NAME}'), StringStruct('ProductName', '{APP_NAME}'),
      StringStruct('FileVersion', '{VERSION}'), StringStruct('ProductVersion', '{VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])])
""", "utf-8")
(out / "names.iss").write_text(f'#define AppName "{APP_NAME}"\n#define AppVersion "{VERSION}"\n', "utf-8")
print(APP_NAME, VERSION)
