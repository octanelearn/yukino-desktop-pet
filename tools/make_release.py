"""把 dist 目录打成交付给用户的分发包（zip，可分卷）。

用法：
    python tools/make_release.py                     # 打包 dist/雪乃桌宠 → release/
    python tools/make_release.py --zip-only          # 只压 zip，不清理
    python tools/make_release.py --portable          # 生成便携版说明 + 配置

产物：
    release/雪乃桌宠-v1.0.0-win-x64.zip          （整包，约 6GB，含模型与语音运行时）
    或分卷：雪乃桌宠-v1.0.0-win-x64.zip.001/002…（--split 800 单位 MB）

设计取舍：
- 模型（models/ollama ~4.5GB）与语音运行时（_internal/tts_runtime.7z ~1.6GB）都随包，
  用户解压即用、无需联网下载，符合“开箱即用的桌宠”定位。
- 若只想发布轻量壳（用户自备模型），用 --no-models。
"""
import os
import sys
import shutil
import zipfile
import argparse

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
DIST = os.path.join(_ROOT, 'dist', '雪乃桌宠')
OUT = os.path.join(_ROOT, 'release')
VERSION = '1.0.0'


def _size_mb(p):
    if os.path.isfile(p):
        return os.path.getsize(p) / (1024 * 1024)
    t = 0
    for r, _, fs in os.walk(p):
        for f in fs:
            try:
                t += os.path.getsize(os.path.join(r, f))
            except OSError:
                pass
    return t / (1024 * 1024)


def _iter_files(base, exclude_dirs=(), exclude_names=()):
    for r, ds, fs in os.walk(base):
        ds[:] = [d for d in ds if d not in exclude_dirs]
        for f in fs:
            if f in exclude_names:
                continue
            full = os.path.join(r, f)
            yield full, os.path.relpath(full, base)


def build_zip(tag, exclude_dirs=(), exclude_names=(), split_mb=0):
    os.makedirs(OUT, exist_ok=True)
    name = f'雪乃桌宠-v{VERSION}-{tag}.zip'
    zpath = os.path.join(OUT, name)
    if os.path.exists(zpath):
        os.remove(zpath)
    files = list(_iter_files(DIST, exclude_dirs, exclude_names))
    total = len(files)
    print(f'打包 {total} 个文件 → {zpath}')
    with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        for i, (full, rel) in enumerate(files, 1):
            # 统一用正斜杠，保持“雪乃桌宠/…”根目录
            arc = os.path.join('雪乃桌宠', rel).replace(os.sep, '/')
            z.write(full, arc)
            if i % 200 == 0 or i == total:
                print(f'  {i}/{total}  ({_size_mb(zpath):.0f} MB)', flush=True)
    mb = _size_mb(zpath)
    print(f'✓ 完成: {zpath}  ({mb:.0f} MB)')

    if split_mb and mb > split_mb:
        print(f'分卷：每卷 {split_mb}MB')
        with open(zpath, 'rb') as f:
            idx = 1
            while True:
                chunk = f.read(split_mb * 1024 * 1024)
                if not chunk:
                    break
                part = f'{zpath}.{idx:03d}'
                with open(part, 'wb') as pf:
                    pf.write(chunk)
                print(f'  卷 {part}  ({len(chunk)/1024/1024:.0f} MB)')
                idx += 1
        os.remove(zpath)
        print(f'✓ 已分 {idx-1} 卷，原 zip 已删除')
        _write_sha256([f'{zpath}.{i:03d}' for i in range(1, idx)])
    else:
        _write_sha256([zpath])
    return zpath


def _write_sha256(paths):
    """为发布产物生成 SHA256SUMS.txt（放 release/ 根）。"""
    import hashlib
    lines = []
    for p in paths:
        if not os.path.exists(p):
            continue
        h = hashlib.sha256()
        with open(p, 'rb') as f:
            for chunk in iter(lambda: f.read(1024 * 1024 * 8), b''):
                h.update(chunk)
        lines.append(f'{h.hexdigest()}  {os.path.basename(p)}')
    if not lines:
        return
    out = os.path.join(OUT, 'SHA256SUMS.txt')
    with open(out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    print(f'✓ 校验文件: {out}')
    for ln in lines:
        print('   ' + ln)


def write_readme(no_models=False):
    """生成用户版说明 README.txt 放进包根（打包后再补不便，故同时输出到 release/）。"""
    txt = f'''雪乃桌宠 v{VERSION}（Windows x64）
================================

一个本地运行的 AI 桌面宠物：透明置顶的雪乃立绘 + GIF 动画，
聊天用本机大模型（离线），回复用本地语音合成（离线）。
首次运行会自动准备运行环境，无需联网。

【运行要求】
- Windows 10/11 64 位
- 内存 ≥ 8GB（推荐 16GB）
- 磁盘 ≥ 15GB 可用
- 显卡不限（有 NVIDIA 显卡可在设置里开 GPU 加速语音）

{"【注意】本包不含 AI 模型，需自备：" + chr(10) + "  - 把 ollama 模型库放到 模型/ollama/，或安装 Ollama 后自行拉取。" if no_models else "【本包已内置全部模型与语音运行时，解压即用。】"}

【怎么用】
1. 解压整个“雪乃桌宠”文件夹到任意位置（不要只解压 exe）。
2. 双击“雪乃桌宠.exe”。
3. 首次启动：
   - 会显示全屏进度条，自动解压语音运行时（约 1–3 分钟）并启动推理服务。
   - 完成后桌面上出现雪乃立绘。
4. 单击托盘图标显示/隐藏；右键托盘 →“设置…”可调节。
5. 双击立绘切换聊天输入框；输入后回车或点“发送”即可聊天（带语音）。

【托盘右键菜单】
- 显示/隐藏、聊天框
- 设置…（立绘大小/穿透/固定/开机自启/朗读/帧率/模型/GPU 加速）
- 固定位置、鼠标穿透
- 退出

【常见问题】
- 杀毒软件误报：PyInstaller 打包常见误报，请添加信任。
- 首次启动慢：要解压约 1.6GB 语音运行时，属正常。
- 没有声音：确认设置里“回复时自动朗读”已勾选；或首次启动尚未完成。
- 模型加载失败：检查“模型\\ollama”目录是否完整（应有 manifests 与 blobs 子目录）。
- 想换电脑：整个“雪乃桌宠”文件夹拷走即可（运行环境在 %LOCALAPPDATA%\\雪乃桌宠，可删了重生成）。

【隐私】
本软件完全离线运行，不收集、不上传任何数据；所有对话与语音都在本机处理。

祝你玩得开心~
'''
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, 'README-使用说明.txt')
    with open(p, 'w', encoding='utf-8-sig') as f:
        f.write(txt)
    print(f'✓ 说明文件: {p}')
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-models', action='store_true', help='不含模型（轻量壳，用户自备）')
    ap.add_argument('--split', type=int, default=0, help='分卷大小(MB)，0=不分卷')
    ap.add_argument('--zip-only', action='store_true', help='仅打包')
    args = ap.parse_args()

    if not os.path.isdir(DIST):
        print(f'✗ 找不到 dist: {DIST}（先运行 PyInstaller pet.spec）')
        return 1

    exclude_dirs = {'logs', 'data'}
    exclude_names = set()
    if args.no_models:
        exclude_dirs |= {'ollama'}
        tag = 'lite-win-x64'
    else:
        tag = 'win-x64'

    write_readme(no_models=args.no_models)
    build_zip(tag, exclude_dirs=exclude_dirs, exclude_names=exclude_names,
              split_mb=args.split)
    return 0


if __name__ == '__main__':
    sys.exit(main())
