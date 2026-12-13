# -*- mode: python ; coding: utf-8 -*-
"""雪乃桌宠 PyInstaller 打包配置（文件夹版 onedir）。
运行根目录 = exe 所在目录；assets/ models/ config.yaml 作为外部可编辑资源一并拷出。
"""
import os
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = os.path.abspath('.')

# 打进包内：加密资源包 + 导入表 + 托盘图标（跟随 exe，不放外部，防被随手看到）
datas = [
    ('assets/pack', 'assets/pack'),
    ('assets/tray.ico', 'assets'),
    ('src', 'src'),
    ('config.yaml', '.'),   # 内置兜底；打包后另会拷一份到 exe 同级供用户编辑
]

# 内置 TTS 运行时（AES-256 加密 7z）：有就打进 _internal，没有（仅做 pet.exe 不合运行时）就跳过
_rt = os.path.join(ROOT, 'build_runtime', 'tts_runtime.7z')
if os.path.exists(_rt):
    datas.append((_rt, '.'))

# 7z 解密运行时依赖：libs 里是纯 py 模块，PyInstaller 从 libs 收集不全，直接整目录拷进 _internal
_LIBS = os.path.join(ROOT, 'libs')
for _pkg in ('py7zr', 'multivolumefile', 'pyzstd', 'pyppmd', 'inflate64',
             'backports', 'Cryptodome'):
    _p = os.path.join(_LIBS, _pkg)
    if os.path.isdir(_p):
        datas.append((_p, _pkg))
# 单文件模块
for _mod in ('texttable.py',):
    _p = os.path.join(_LIBS, _mod)
    if os.path.isfile(_p):
        datas.append((_p, '.'))

hiddenimports = [
    'yaml', 'PIL', 'PIL.Image', 'PIL.ImageQt', 'PIL._imaging',
    'PyQt5.QtMultimedia',
    # 本工程 src 各子模块（动态 import，PyInstaller 分析可能漏）
    'src.asset_loader', 'src.core', 'src.parse', 'src.tts_runtime',
    'src.ollama_runtime', 'src.ui', 'src.utils',
    # 7z 解密运行时依赖
    'py7zr', 'pyzstd', 'pybcj', 'inflate64', 'multivolumefile',
    'pycryptodomex', 'texttable', 'pyppmd', 'brotli', 'backports',
    'backports.zstd', 'Cryptodome', '_bcj',
]

a = Analysis(
    ['main.py'],
    pathex=[ROOT, os.path.join(ROOT, 'libs')],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'tkinter', 'unittest', 'pydoc_data', 'test',
        'matplotlib', 'scipy', 'pandas', 'numpy',
        'PyQt5.QtWebEngineWidgets', 'PyQt5.QtQml', 'PyQt5.QtQuick',
        'PyQt5.QtQuickWidgets', 'PyQt5.Qt3DCore',
        # Python 3.12 已移除 imp；setuptools 9.x 的 pkg_resources 仍依赖会崩，全部排除
        'setuptools', 'pkg_resources', 'distutils', '_distutils_hack',
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='雪乃桌宠',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,          # 无控制台窗口
    icon='assets/tray.ico',
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='雪乃桌宠',
)
