import os, sys, json, urllib.request, urllib.error

TOK = open(r'G:\Coding\Yukinoww\.gh_token', encoding='utf-8').read().strip()
OWNER, REPO, REL_ID = 'octanelearn', 'yukino-desktop-pet', 480429641
API = 'https://api.github.com'
REL = r'G:\Coding\Yukinoww\release'

def req(method, url, data=None, headers=None):
    h = {'Authorization': 'token ' + TOK, 'User-Agent': 'yukino', 'Accept': 'application/vnd.github+json'}
    if headers: h.update(headers)
    body = data
    if isinstance(data, (dict, list)):
        body = json.dumps(data).encode(); h['Content-Type'] = 'application/json'
    r = urllib.request.Request(url, data=body, headers=h, method=method)
    try:
        resp = urllib.request.urlopen(r, timeout=1800); b = resp.read()
        return resp.status, (json.loads(b) if b else {})
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')[:300]

# 新 ASCII 名 -> 本地文件
plan = [
    ('yukino-desktop-pet-v1.0.0-win-x64.zip.001', '雪乃桌宠-v1.0.0-win-x64.zip.001'),
    ('yukino-desktop-pet-v1.0.0-win-x64.zip.002', '雪乃桌宠-v1.0.0-win-x64.zip.002'),
    ('yukino-desktop-pet-v1.0.0-win-x64.zip.003', '雪乃桌宠-v1.0.0-win-x64.zip.003'),
    ('yukino-desktop-pet-v1.0.0-win-x64.zip.004', '雪乃桌宠-v1.0.0-win-x64.zip.004'),
    ('SHA256SUMS.txt', 'SHA256SUMS.txt'),
    ('README-使用说明.txt', 'README-使用说明.txt'),
]

# 1) 删旧 assets
st, a = req('GET', f'{API}/repos/{OWNER}/{REPO}/releases/{REL_ID}/assets')
for x in a:
    print('delete old', x['id'], x['name'])
    req('DELETE', f'{API}/repos/{OWNER}/{REPO}/releases/assets/{x["id"]}')

# 2) 重新上传（ASCII 名）
up_base = f'https://uploads.github.com/repos/{OWNER}/{REPO}/releases/{REL_ID}/assets'
for newname, localname in plan:
    path = os.path.join(REL, localname)
    size = os.path.getsize(path)
    print(f'upload {newname} ({size/1024/1024:.0f}MB)', flush=True)
    with open(path, 'rb') as f:
        data = f.read()
    st, r = req('POST', up_base + '?name=' + urllib.parse.quote(newname), data=data,
                headers={'Content-Type': 'application/octet-stream'})
    if st in (200, 201):
        print('  OK', r.get('browser_download_url'))
    else:
        print('  FAIL', st, r); sys.exit(2)
print('DONE')
