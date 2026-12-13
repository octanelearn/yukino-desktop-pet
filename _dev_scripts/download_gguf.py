import os, sys, time, requests

BASE = "https://www.modelscope.cn/models/qwen/Qwen2.5-7B-Instruct-GGUF/resolve/master/"
FILES = [
    ("qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf", 3993201344),
    ("qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf", 689872288),
]
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "llm")
os.makedirs(OUT, exist_ok=True)

def dl(name, size):
    path = os.path.join(OUT, name)
    tmp = path + ".part"
    off = os.path.getsize(tmp) if os.path.exists(tmp) else 0
    print(f"[{name}] start offset={off}/{size}", flush=True)
    while off < size:
        try:
            headers = {"Range": f"bytes={off}-"} if off else {}
            with requests.get(BASE + name, headers=headers, stream=True, timeout=60) as r:
                r.raise_for_status()
                cr = r.headers.get("Content-Range", "")
                total = r.headers.get("Content-Length")
                # 服务器若忽略 Range 返回 200，则从头覆盖写
                mode = "ab" if r.status_code == 206 else "wb"
                if mode == "wb":
                    off = 0
                print(f"[{name}] HTTP {r.status_code} range={cr} len={total} mode={mode}", flush=True)
                with open(tmp, mode) as f:
                    for chunk in r.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            f.write(chunk)
                            off += len(chunk)
                # 一轮流结束，看来是否写完
                if off >= size:
                    break
        except Exception as e:
            print(f"[{name}] retry after error: {e}; done={off}", flush=True)
            time.sleep(3)
    real = os.path.getsize(tmp)
    print(f"[{name}] stream done size={real}", flush=True)
    if real != size:
        print(f"[{name}] SIZE MISMATCH expected={size} got={real}", flush=True)
        return False
    os.replace(tmp, path)
    print(f"[{name}] OK -> {path}", flush=True)
    return True

ok = True
for n, s in FILES:
    ok = dl(n, s) and ok
print("ALL_DONE" if ok else "HAS_ERROR", flush=True)
