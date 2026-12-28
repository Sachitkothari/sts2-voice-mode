# Builds dist/Jarvis/Jarvis.exe. Run packaging/build.ps1 rather than calling PyInstaller directly.
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

root = Path(SPECPATH).parent
a = Analysis(
    [str(root / "packaging" / "launch.py")],
    pathex=[str(root)],
    datas=[
        (str(root / "build" / "models" / "openwakeword"), "openwakeword/resources/models"),
        (str(root / "build" / "models" / "whisper"), "whisper"),
        (str(root / "build" / "mod"), "mod"),
        (str(root / "packaging" / "THIRD_PARTY.txt"), "."),
    ] + collect_data_files("faster_whisper"),
    hiddenimports=["win32com.client", "pythoncom"],
    # Only needed for features Jarvis doesn't use; see _skip_unused_libraries in jarvis/app.py.
    excludes=["av", "sklearn", "scipy", "openwakeword.custom_verifier_model", "tkinter", "pytest", "hf_xet"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="Jarvis", console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Jarvis", upx=False)
