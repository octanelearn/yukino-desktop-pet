"""把已就绪的 TTS 运行时目录打包成 AES-256 加密 7z。

用法:
    python tools/pack_tts_runtime.py <源运行时目录> [输出7z]
    例: python tools/pack_tts_runtime.py G:\\Coding\\Yukinoww\\_ttstest build_runtime/tts_runtime.7z

密码必须与 src/tts_runtime.py 的 RUNTIME_PASSWORD 一致。
"""
import os
import sys

# 本地 libs 依赖（py7zr 等）
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_LIBS = os.path.join(_ROOT, 'libs')
if os.path.isdir(_LIBS) and _LIBS not in sys.path:
    sys.path.insert(0, _LIBS)

PASSWORD = 'YukinoTTS-2024-#runtime-aes'

# 打包时排除的目录/文件（相对源根）
EXCLUDE_DIRS = {'__pycache__', '.git', '.adapt', 'logs', 'temp'}
EXCLUDE_FILES = {'tts-token.txt', '.runtime_ok'}
EXCLUDE_EXT = {'.pyc', '.pyo'}


def should_skip(rel_parts, name):
    for p in rel_parts:
        if p in EXCLUDE_DIRS:
            return True
    if name in EXCLUDE_FILES:
        return True
    if os.path.splitext(name)[1].lower() in EXCLUDE_EXT:
        return True
    return False


def main():
    if len(sys.argv) < 2:
        print('用法: python tools/pack_tts_runtime.py <源运行时目录> [输出7z]')
        sys.exit(1)
    src = os.path.abspath(sys.argv[1])
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(_ROOT, 'build_runtime', 'tts_runtime.7z')
    if not os.path.isdir(src):
        print(f'源目录不存在: {src}')
        sys.exit(1)

    import py7zr
    # 压缩档：运行时多是已压缩的二进制（torch dll / onnx / 权重），
    # LZMA 收益低但极慢（3GB 要几十分钟）。默认用 LZMA2 preset=1（快），
    # 环境变量 PACK_7Z_STORE=1 时用 COPY（仅存储，秒级）+ AES 加密。
    store = os.environ.get('PACK_7Z_STORE', '') == '1'
    if store:
        filters = [{'id': py7zr.FILTER_COPY},
                   {'id': py7zr.FILTER_CRYPTO_AES256_SHA256}]
        print('  压缩档: COPY（存储）+ AES-256')
    else:
        filters = [{'id': py7zr.FILTER_LZMA2, 'preset': 1},
                   {'id': py7zr.FILTER_CRYPTO_AES256_SHA256}]
        print('  压缩档: LZMA2 preset=1 + AES-256')

    os.makedirs(os.path.dirname(out), exist_ok=True)
    if os.path.exists(out):
        os.remove(out)

    total = 0
    added = 0
    print(f'打包 {src}\n  → {out}')
    with py7zr.SevenZipFile(out, 'w', password=PASSWORD) as z:
        z.filters = filters
        for dirpath, dirnames, filenames in os.walk(src):
            rel = os.path.relpath(dirpath, src)
            rel_parts = [] if rel == '.' else rel.split(os.sep)
            # 原地剪枝
            dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
            for fn in filenames:
                if should_skip(rel_parts, fn):
                    continue
                full = os.path.join(dirpath, fn)
                arcn = os.path.relpath(full, src).replace(os.sep, '/')
                z.write(full, arcn)
                added += 1
                total += os.path.getsize(full)
    sz = os.path.getsize(out)
    print(f'完成：{added} 个文件，原始 {total/1024/1024:.1f} MB → 压缩 {sz/1024/1024:.1f} MB')


if __name__ == '__main__':
    main()
