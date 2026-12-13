import requests, re, sys
h = {'User-Agent': 'Mozilla/5.0'}
r = requests.get('https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=20', headers=h, timeout=30)
print('releases status', r.status_code)
if r.ok:
    for rel in r.json():
        tag = rel.get('tag_name')
        assets = [(a['name'], a['browser_download_url']) for a in rel.get('assets', [])]
        wins = [a for a in assets if 'win' in a[0].lower() and a[0].lower().endswith('.zip')]
        if wins:
            print('TAG', tag)
            for n, u in wins[:5]: print(' ', n, u)
            break
