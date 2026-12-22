# PyInstaller: folder dist/Digger z Digger.exe. Budowanie (z katalogu repo, po `npm run build`):
#   pyinstaller --noconfirm packaging/digger.spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = Path(SPECPATH).parent

a = Analysis(
    [str(root / "packaging" / "launcher.py")],
    pathex=[str(root / "backend")],
    datas=[
        (str(root / "frontend" / "dist"), "frontend"),
        (str(root / "backend" / "digger" / "schema.sql"), "digger"),
        # librosa ładuje podmoduły leniwie na podstawie plików .pyi
        *collect_data_files("librosa"),
    ],
    # uvicorn i librosa importują moduły po nazwie, więc analiza kodu ich nie widzi
    hiddenimports=[*collect_submodules("uvicorn"), *collect_submodules("librosa")],
    excludes=["tkinter", "matplotlib", "pytest", "IPython"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Digger", console=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Digger", upx=False)
