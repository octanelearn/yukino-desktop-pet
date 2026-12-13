import os, requests, zipfile, io
root = os.path.dirname(os.path.abspath(__file__))
url = 'https://github.com/ggml-org/llama.cpp/releases/download/b13171/llama-b13171-bin-win-vulkan-x64.zip'
out = os.path.join(root, 'tools', 'llama-vulkan.zip')
os.makedirs(os.path.dirname(out), exist_ok=True)
print('downloading', url, flush=True)
r = requests.get(url, timeout=300)
r.raise_for_status()
open(out, 'wb').write(r.content)
print('saved', out, len(r.content), flush=True)
d = os.path.join(root, 'tools', 'llama-vulkan')
with zipfile.ZipFile(out) as z:
    z.extractall(d)
print('extracted to', d, flush=True)
for f in sorted(os.listdir(d)):
    print(' ', f, flush=True)
