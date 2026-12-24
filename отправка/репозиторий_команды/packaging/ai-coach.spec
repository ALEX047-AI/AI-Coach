# Сборка: pyinstaller packaging/ai-coach.spec --noconfirm
# Получается каталог dist/AI-Coach с двумя программами: оконной AI-Coach и консольной ai-coach-cli.
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT / "src"))
VERSION = re.search(r'__version__ = "([\d.]+)"', (ROOT / "src/ai_coach/__init__.py").read_text(encoding="utf-8")).group(1)
WINDOWS = sys.platform == "win32"

datas = collect_data_files("ai_coach", includes=["resources/**"])
datas += collect_data_files("mediapipe", excludes=["**/*.tflite", "**/*.binarypb"])
datas += [(str(ROOT / "LICENSE"), "."), (str(ROOT / "THIRD_PARTY_NOTICES.md"), "."),
          (str(ROOT / "packaging" / "ai-coach.png"), ".")]
hidden = ["keyring.backends.Windows", "keyring.backends.SecretService", "keyring.backends.kwallet", "ai_coach.ui.app",
          "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets"]  # pyqtgraph загружает эти модули по имени
binaries = collect_dynamic_libs("mediapipe")
for dist in ("PySide6-Essentials", "pyqtgraph", "mediapipe", "opencv-contrib-python", "numpy", "pydantic", "httpx",
             "keyring", "psutil", "platformdirs"):
    datas += copy_metadata(dist, recursive=True)  # версии для диагностики и тексты лицензий всех зависимостей

version_file = None
if WINDOWS:
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
    )

    numbers = (*map(int, VERSION.split(".")), 0)
    fields = {
        "CompanyName": "Сухарев Александр Алексеевич",
        "FileDescription": "AI-Coach",
        "FileVersion": VERSION,
        "InternalName": "AI-Coach",
        "LegalCopyright": "© 2026 Сухарев Александр Алексеевич, Платонов Артём Ильич",
        "OriginalFilename": "AI-Coach.exe",
        "ProductName": "AI-Coach",
        "ProductVersion": VERSION,
    }
    version_file = VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            StringFileInfo([StringTable("041904B0", [StringStruct(k, v) for k, v in fields.items()])]),
            VarFileInfo([VarStruct("Translation", [0x0419, 1200])]),
        ],
    )

EXCLUDES = ["mypy", "tkinter", "pytest", "PIL.ImageTk", "IPython", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtNetwork"]


def analysis(script):
    return Analysis(
        [str(ROOT / "packaging" / script)],
        pathex=[str(ROOT / "src")],
        binaries=binaries,
        datas=datas,
        hiddenimports=hidden,
        excludes=EXCLUDES,
        noarchive=False,
    )


gui, cli = analysis("entry_gui.py"), analysis("entry_cli.py")
icon = str(ROOT / "packaging" / "ai-coach.ico")
exe_gui = EXE(PYZ(gui.pure), gui.scripts, exclude_binaries=True, name="AI-Coach", console=False, icon=icon,
              version=version_file, upx=False)
exe_cli = EXE(PYZ(cli.pure), cli.scripts, exclude_binaries=True, name="ai-coach-cli", console=True, icon=icon,
              version=version_file, upx=False)
COLLECT(exe_gui, gui.binaries, gui.datas, exe_cli, cli.binaries, cli.datas, name="AI-Coach", upx=False)
