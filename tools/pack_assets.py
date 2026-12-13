"""打包资源：把 assets/gifs 里的一手 GIF 加密成 assets/pack/ 下的 .pak。

为什么加密：GIF 是珍贵一手资源，不能让用户直接打开就看到、更不能随手复制。
打包进 .pak 后，普通用户看到的就是一堆没法直接播放的二进制；只有本程序能解出来渲染。

加密方案（零第三方依赖）：
    keystream = SHA256(key || nonce || counter) 反复拼接，与明文 XOR。
    文件格式 = [4字节 nonce长度][nonce][密文]。
密钥来自环境变量 YUKINO_ASSET_KEY（构建与运行期必须一致），不进公开仓库。

生成的 assets/pack/imports.py 是「导入表」：文件名 -> 状态键，普通文本随程序走，不含密钥。
"""
import os
import sys
import json
import base64
import hashlib
import io
import struct

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'libs'))

from PIL import Image  # noqa: E402

SRC = os.path.join(ROOT, 'assets', 'gifs')
OUT = os.path.join(ROOT, 'assets', 'pack')
THUMB = 48

STATE_OF = {
    'Yukino_无聊.gif': 'idle',
    'yukino_思考.gif': 'thinking',
    'yukino_探头.gif': 'peek',
    'Yukino_睡觉.gif': 'sleepy',
    'yukino_抓狂.gif': 'angry',
    'yukino_宕机.gif': 'error',
    'yukino_开心点赞.gif': 'happy',
    'vip皮肤yukino_微笑.gif': 'talking',
    'yukino_比心.gif': 'love',
}


def derive_key():
    k = os.environ.get('YUKINO_ASSET_KEY', '').strip()
    if not k:
        raise SystemExit('缺少 YUKINO_ASSET_KEY 环境变量（构建与运行必须一致）。')
    return hashlib.sha256(k.encode('utf-8')).digest()


def stream_xor(key, nonce, data):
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


def encrypt(key, data):
    nonce = os.urandom(12)
    ct = stream_xor(key, nonce, data)
    return struct.pack('<B', len(nonce)) + nonce + ct


def _thumb_from_gif(path):
    im = Image.open(path)
    im.seek(0)
    fr = im.convert('RGBA')
    bbox = fr.getbbox()
    if bbox:
        fr = fr.crop(bbox)
    s = min(fr.size)
    fr = fr.crop(((fr.width - s) // 2, (fr.height - s) // 2,
                  (fr.width + s) // 2, (fr.height + s) // 2))
    fr = fr.resize((THUMB, THUMB), Image.LANCZOS)
    buf = io.BytesIO()
    fr.save(buf, format='PNG')
    return buf.getvalue()


def main():
    key = derive_key()
    os.makedirs(OUT, exist_ok=True)
    mapping = {}
    for fname, state in STATE_OF.items():
        p = os.path.join(SRC, fname)
        if not os.path.exists(p):
            print('MISS', fname)
            continue
        raw = open(p, 'rb').read()
        thumb = _thumb_from_gif(p)
        blob = json.dumps({'gif': base64.b64encode(raw).decode(),
                           'thumb': base64.b64encode(thumb).decode()}).encode('utf-8')
        out = encrypt(key, blob)
        out_name = state + '.pak'
        open(os.path.join(OUT, out_name), 'wb').write(out)
        mapping[state] = out_name
        print('PACK', fname, '->', out_name, len(out), 'bytes')

    # 人设文本（一手资源，同样不能明文裸露）
    persona_dir = os.path.join(ROOT, 'assets', 'persona')
    persona_map = {}
    for txt in ('system_prompt.txt', '雪乃人设.txt'):
        p = os.path.join(persona_dir, txt)
        if not os.path.exists(p):
            continue
        raw = open(p, 'rb').read()
        blob = json.dumps({'text': base64.b64encode(raw).decode()}).encode('utf-8')
        out = encrypt(key, blob)
        out_name = txt.replace('.txt', '') + '.pak'
        open(os.path.join(OUT, out_name), 'wb').write(out)
        persona_map[txt] = out_name
        print('PACK persona', txt, '->', out_name, len(out), 'bytes')

    lines = ['"""自动生成：状态 -> 打包文件名。请勿手改。"""', 'ANIM_PACKS = {']
    for state, name in mapping.items():
        lines.append(f"    {state!r}: {name!r},")
    lines.append('}')
    lines.append('')
    lines.append('PERSONA_PACKS = {')
    for txt, name in persona_map.items():
        lines.append(f"    {txt!r}: {name!r},")
    lines.append('}')
    open(os.path.join(OUT, 'imports.py'), 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    print('WROTE imports.py =>', len(mapping), 'anim,', len(persona_map), 'persona')


if __name__ == '__main__':
    main()
