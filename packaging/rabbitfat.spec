# PyInstaller build of the viewer as a double-click app.
# Build from the project root (it must run on each target OS: no cross-compilation):
#     uv run pyinstaller packaging/rabbitfat.spec --noconfirm
# Output: dist/RabbitFatCT/ (Windows / Linux folder with the executable), dist/RabbitFatCT.app (macOS).
import os
import sys

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))  # SPECPATH = folder of this file (set by PyInstaller)
SRC = os.path.join(ROOT, "src")
NAME = "RabbitFatCT"
ASSETS = os.path.join(ROOT, "assets")
# Icon of the executable / app: .ico for Windows, .icns for macOS (ignored on Linux)
ICON = os.path.join(ASSETS, "icon.icns" if sys.platform == "darwin" else "icon.ico")

a = Analysis(
    [os.path.join(SRC, "viewer.py")],
    pathex=[SRC],  # the modules import each other flat (from roi import ...)
    datas=[(os.path.join(ROOT, "config.yaml"), "."),         # default config, found by viewer.find_config
           (os.path.join(ASSETS, "icon.png"), "assets")],   # window icon, loaded in viewer.main
    hiddenimports=[],
    excludes=[
        # only one Qt binding may end up in the package: pyqtgraph would otherwise pick up any installed one
        "PyQt5", "PySide2", "PySide6",
        # not used, large
        "tkinter", "pandas", "IPython", "matplotlib.backends.backend_tkagg",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,  # "onedir": starts fast; "onefile" would unpack ~200 MB to a temp folder at every launch
    name=NAME,
    console=False,  # no terminal window; errors are shown in dialogs (viewer.install_error_dialog)
    icon=ICON,
    upx=False,
)

coll = COLLECT(exe, a.binaries, a.datas, name=NAME, upx=False)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name=f"{NAME}.app",
        icon=ICON,
        bundle_identifier="org.rabbitfat.ct",
        info_plist={"NSHighResolutionCapable": True},
    )
