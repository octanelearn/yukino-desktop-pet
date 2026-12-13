import os, subprocess, requests, zipfile, io

root = os.path.dirname(os.path.abspath(__file__))
tools = os.path.join(root, 'tools', 'llama-vulkan')
os.makedirs(tools, exist_ok=True)

# 下载 llama.cpp vulkan zip（含 llama-gguf-split.exe + DLL）
url = 'https://github.com/ggml-org/llama.cpp/releases/download/b13171/llama-b13171-bin-win-vulkan-x64.zip'
zpath = os.path.join(root, 'tools', 'llama-vulkan.zip')
if not os.path.exists(zpath):
    print('downloading tools zip...', flush=True)
    r = requests.get(url, timeout=300)
    r.raise_for_status()
    open(zpath, 'wb').write(r.content)
    print('downloaded', len(r.content), flush=True)

with zipfile.ZipFile(zpath) as z:
    names = z.namelist()
    print('zip has', len(names), 'files', flush=True)
    z.extractall(tools)

split_exe = None
for dirpath, _, files in os.walk(tools):
    for f in files:
        if f.lower() == 'llama-gguf-split.exe':
            split_exe = os.path.join(dirpath, f)
print('split_exe', split_exe, flush=True)
if not split_exe:
    print('NO SPLIT TOOL', flush=True)
    raise SystemExit(1)

llm = os.path.join(root, 'models', 'llm')
first = os.path.join(llm, 'qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf')
merged = os.path.join(llm, 'qwen2.5-7b-instruct-q4_k_m.gguf')
if not os.path.exists(merged):
    print('merging...', flush=True)
    cp = subprocess.run([split_exe, '--merge', first, merged], capture_output=True, text=True, timeout=600)
    print('merge rc', cp.returncode, flush=True)
    print(cp.stdout[-2000:], flush=True)
    print(cp.stderr[-2000:], flush=True)
print('MERGED_SIZE', os.path.getsize(merged) if os.path.exists(merged) else 'MISSING', flush=True)
