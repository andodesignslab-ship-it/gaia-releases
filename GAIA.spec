# -*- mode: python ; coding: utf-8 -*-
#
# PyInstaller spec for GAIA — open-source single-computer build.
#
# Build command (run from the repo root with the venv active):
#   pyinstaller GAIA_GO.spec
#
# Output: dist\GAIA\GAIA.exe  (+ support files in the same folder)
# Distribute: zip the entire dist\GAIA\ folder.

from PyInstaller.utils.hooks import collect_all, collect_data_files

# ── Collect PySide6 (Qt plugins, translations, DLLs) ─────────────────────────
pyside6_datas, pyside6_binaries, pyside6_hidden = collect_all("PySide6")

# ── Collect shiboken6 (PySide6 binding engine) ────────────────────────────────
shib_datas, shib_binaries, shib_hidden = collect_all("shiboken6")

# ── Collect matplotlib mpl-data (fonts, style sheets, etc.) ──────────────────
mpl_datas = collect_data_files("matplotlib")

# ── Collect reportlab fonts and data ─────────────────────────────────────────
rl_datas = collect_data_files("reportlab")

# ── Combined ──────────────────────────────────────────────────────────────────
app_datas    = [("assets", "assets")]
all_datas    = pyside6_datas + shib_datas + mpl_datas + rl_datas + app_datas
all_binaries = pyside6_binaries + shib_binaries
all_hidden   = pyside6_hidden + shib_hidden + [
    # Matplotlib backends
    "matplotlib.backends.backend_agg",
    "matplotlib.backends.backend_pdf",
    # ReportLab PDF engine internals
    "reportlab.graphics.barcode.common",
    "reportlab.graphics.barcode.code128",
    "reportlab.pdfbase.cidfonts",
    "reportlab.pdfbase.ttfonts",
    # Encoding support
    "encodings",
]

a = Analysis(
    ["run_gaia.py"],
    pathex=["."],
    binaries=all_binaries,
    datas=all_datas,
    hiddenimports=all_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Trim unused packages to keep build lean
        "tkinter",
        "IPython",
        "jupyter",
        "sphinx",
        "pytest",
        "test",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,      # onedir: DLLs live beside the exe
    name="GAIA",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                  # UPX can break Qt DLLs — keep off
    console=False,              # no black console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=r"assets\gaia.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="GAIA",                # output: dist\GAIA\
)
