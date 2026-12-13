"""读取加密的 .pak 动画资源（与 tools/pack_assets.py 对称）。

对外只暴露：
    load_animation(state) -> (QMovie 可用的临时 gif 路径 或 None, thumb_png_bytes 或 None)

密钥来自环境变量 YUKINO_ASSET_KEY。若没有 .pak 或没有密钥，返回 (None, None)，
调用方应回退到 assets/gifs 明文（开发期）。
"""
import os
import sys
import json
import base64
import hashlib
import struct
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _pack_dir():
    from src.utils import res_path
    return res_path('assets', 'pack')


PACK_DIR = None  # 兼容旧引用；实际请用 _pack_dir()


# 内置资源解密密钥（发行版用；环境变量 YUKINO_ASSET_KEY 优先，便于开发期覆盖）。
# 与 tools/pack_assets.py 构建时使用的密钥必须一致。
_BUILTIN_ASSET_KEY = 'YukiNobody-2026-2253da7bea77104e7b71314517678f4b'


def _derive_key():
    k = os.environ.get('YUKINO_ASSET_KEY', '').strip()
    if not k:
        k = _BUILTIN_ASSET_KEY
    if not k:
        return None
    return hashlib.sha256(k.encode('utf-8')).digest()


def _stream_xor(key, nonce, data):
    out = bytearray(len(data))
    i = 0
    counter = 0
    while i < len(data):
        block = hashlib.sha256(key + nonce + struct.pack('<Q', counter)).digest()
        n = min(32, len(data) - i)
        for j in range(n):
            out[i + j] = data[i + j] ^ block[j]
        i += n
        counter += 1
    return bytes(out)


def _decrypt(key, blob):
    if not blob:
        return None
    nlen = blob[0]
    nonce = blob[1:1 + nlen]
    ct = blob[1 + nlen:]
    return _stream_xor(key, nonce, ct)


def _load_imports():
    p = os.path.join(_pack_dir(), 'imports.py')
    if not os.path.exists(p):
        return {}
    ns = {}
    try:
        exec(open(p, encoding='utf-8').read(), ns)
        return ns.get('ANIM_PACKS', {})
    except Exception:
        return {}


_cache = {}


def load_animation(state):
    """返回 (gif_temp_path | None, thumb_png_bytes | None)。"""
    if state in _cache:
        return _cache[state]
    key = _derive_key()
    packs = _load_imports()
    name = packs.get(state)
    result = (None, None)
    if key and name:
        fp = os.path.join(_pack_dir(), name)
        if os.path.exists(fp):
            try:
                plain = _decrypt(key, open(fp, 'rb').read())
                obj = json.loads(plain.decode('utf-8'))
                gif_bytes = base64.b64decode(obj['gif'])
                thumb = base64.b64decode(obj.get('thumb', '')) if obj.get('thumb') else None
                # 显式落到系统临时目录下的专用子目录，绝不污染 exe 同级根目录
                tmpdir = os.path.join(tempfile.gettempdir(), 'YukinowwPet_gifs')
                os.makedirs(tmpdir, exist_ok=True)
                fd, tmp = tempfile.mkstemp(suffix='.gif', prefix='yukino_', dir=tmpdir)
                os.write(fd, gif_bytes)
                os.close(fd)
                result = (tmp, thumb)
            except Exception:
                result = (None, None)
    _cache[state] = result
    return result


def cleanup():
    """退出时删除临时解密出来的 gif。"""
    for gif, _ in _cache.values():
        try:
            if gif and os.path.exists(gif):
                os.remove(gif)
        except Exception:
            pass
    _cache.clear()


def purge_leftover():
    """启动时清理上次异常退出残留的临时 gif 目录。"""
    try:
        import shutil
        tmpdir = os.path.join(tempfile.gettempdir(), 'YukinowwPet_gifs')
        if os.path.isdir(tmpdir):
            shutil.rmtree(tmpdir, ignore_errors=True)
    except Exception:
        pass


def load_persona_text(name='system_prompt.txt'):
    """返回人设文本；优先读加密 .pak，回退明文 assets/persona/。"""
    key = _derive_key()
    packs = _load_imports().get('PERSONA_PACKS', {})
    pname = packs.get(name)
    if key and pname:
        fp = os.path.join(_pack_dir(), pname)
        if os.path.exists(fp):
            try:
                plain = _decrypt(key, open(fp, 'rb').read())
                obj = json.loads(plain.decode('utf-8'))
                return base64.b64decode(obj['text']).decode('utf-8')
            except Exception:
                pass
    # 回退明文
    p = os.path.join(ROOT, 'assets', 'persona', name)
    if os.path.exists(p):
        return open(p, encoding='utf-8').read()
    return ''
