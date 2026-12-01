# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for AI Kinz Video & Image Editor
# Run from the video_editor/ directory: pyinstaller build/ai_kinz_editor.spec

import os
import sys
import glob

APP_DIR  = os.path.abspath('.')          # video_editor/
BUILD_DIR = os.path.join(APP_DIR, 'build')

# ── Locate bundled FFmpeg binary ──────────────────────────────
import imageio_ffmpeg
FFMPEG_BIN = imageio_ffmpeg.get_ffmpeg_exe()

# ── OpenCV haarcascade data ───────────────────────────────────
import cv2
CV2_DATA = os.path.join(os.path.dirname(cv2.__file__), 'data')

# ── onnxruntime: collect DLLs ─────────────────────────────────
try:
    import onnxruntime as ort
    ORT_DIR  = os.path.dirname(ort.__file__)
    ORT_DLLS = glob.glob(os.path.join(ORT_DIR, '*.dll'))
except ImportError:
    ORT_DIR  = None
    ORT_DLLS = []

# ── rembg: bundled session data ──────────────────────────────
try:
    import rembg
    REMBG_DIR = os.path.dirname(rembg.__file__)
except ImportError:
    REMBG_DIR = None

# ─────────────────────────────────────────────────────────────

block_cipher = None

extra_binaries = [
    (FFMPEG_BIN, '.'),          # FFmpeg exe → root of bundle
]
for dll in ORT_DLLS:
    extra_binaries.append((dll, '.'))

extra_datas = [
    (CV2_DATA, 'cv2/data'),     # haarcascades for face detection
]
if ORT_DIR and os.path.exists(ORT_DIR):
    extra_datas.append((ORT_DIR, 'onnxruntime'))
if REMBG_DIR and os.path.exists(REMBG_DIR):
    extra_datas.append((REMBG_DIR, 'rembg'))

a = Analysis(
    [os.path.join(APP_DIR, 'main.py')],
    pathex=[APP_DIR],
    binaries=extra_binaries,
    datas=extra_datas,
    hiddenimports=[
        # imageio-ffmpeg
        'imageio_ffmpeg',
        # rembg
        'rembg',
        'rembg.bg',
        'rembg.session_factory',
        'rembg.sessions',
        'rembg.sessions.u2net',
        'rembg.sessions.u2netp',
        'rembg.sessions.u2net_human_seg',
        # onnxruntime
        'onnxruntime',
        'onnxruntime.capi',
        'onnxruntime.capi._pybind_state',
        # OpenCV
        'cv2',
        # Pillow
        'PIL',
        'PIL._imaging',
        'PIL.Image',
        'PIL.ImageFilter',
        'PIL.ImageEnhance',
        # Numpy / Scipy
        'numpy',
        'numpy.core._multiarray_umath',
        'scipy',
        'scipy.special._cdflib',
        'scipy.special.cython_special',
        # Audio
        'pydub',
        # Networking (rembg model download)
        'pooch',
        'tqdm',
        'requests',
        # PyQt6
        'PyQt6.QtCore',
        'PyQt6.QtGui',
        'PyQt6.QtWidgets',
        'PyQt6.sip',
        # Our modules
        'engine',
        'processors',
        'generator',
        'preset_manager',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'tkinter',
        'matplotlib',
        'pandas',
        'jupyter',
        'IPython',
        'notebook',
        'torch',          # only needed if user installs SD locally
        'diffusers',
        'whisper',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

# Splash screen (loading overlay shown while Python initialises)
splash = Splash(
    os.path.join(BUILD_DIR, 'splash.png'),
    binaries=a.binaries,
    datas=a.datas,
    text_pos=(200, 361),
    text_size=12,
    text_color='#8b949e',
    minify_script=True,
    always_on_top=True,
)

exe = EXE(
    pyz,
    a.scripts,
    splash,
    splash.binaries,
    [],
    exclude_binaries=True,
    name='AIKinzEditor',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,                      # No console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(BUILD_DIR, 'icon.ico'),
    version=os.path.join(BUILD_DIR, 'version_info.txt'),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=['vcruntime140.dll', 'python3*.dll', 'Qt6*.dll'],
    name='AIKinzEditor',
)
