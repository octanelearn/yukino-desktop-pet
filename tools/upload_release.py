import os, sys, json, mimetypes, urllib.request, urllib.error

TOK = open(r'G:\Coding\Yukinoww\.gh_token', encoding='utf-8').read().strip()
OWNER, REPO = 'octanelearn', 'yukino-desktop-pet'
TAG = 'v1.0.0'
API = 'https://api.github.com'
REL_DIR = r'G:\Coding\Yukinoww\release'

def req(method, url, data=None, headers=None, raw=False):
    h = {'Authorization': 'token ' + TOK, 'User-Agent': 'yukino-upload',
         'Accept': 'application/vnd.github+json'}
    if headers: h.update(headers)
    body = None
    if data is not None:
        if isinstance(data, (dict, list)):
            body = json.dumps(data).encode('utf-8'); h['Content-Type'] = 'application/json'
        else:
            body = data
    r = urllib.request.Request(url, data=body, headers=h, method=method)
    try:
        resp = urllib.request.urlopen(r, timeout=1800)
        b = resp.read()
        return resp.status, (json.loads(b) if (b and not raw) else b)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')[:500]

# 1) 建/取 release
rel_body = {
    'tag_name': TAG,
    'target_commitish': 'main',
    'name': '雪乃桌宠 v1.0.0（Windows x64）',
    'body': open(r'G:\Coding\Yukinoww\release\_release_body.md', encoding='utf-8').read(),
    'draft': False, 'prerelease': False,
}
st, rel = req('POST', f'{API}/repos/{OWNER}/{REPO}/releases', rel_body)
if st not in (200, 201):
    print('create release failed', st, rel); sys.exit(1)
rel_id = rel['id']; upload_url = rel['upload_url']
print('release created id=', rel_id, 'upload_url base=', upload_url.split('{')[0])

files = ['雪乃桌宠-v1.0.0-win-x64.zip.001', '雪乃桌宠-v1.0.0-win-x64.zip.002',
         '雪乃桌宠-v1.0.0-win-x64.zip.003', '雪乃桌宠-v1.0.0-win-x64.zip.004',
         'SHA256SUMS.txt', 'README-使用说明.txt']
for fn in files:
    path = os.path.join(REL_DIR, fn)
    size = os.path.getsize(path)
    name = urllib.parse.quote(fn)
    up = upload_url.split('{')[0] + '?name=' + name
    print(f'uploading {fn} ({size/1024/1024:.0f}MB)...', flush=True)
    with open(path, 'rb') as f:
        data = f.read()
    st, r = req('POST', up, data=data,
                headers={'Content-Type': 'application/octet-stream'})
    if st in (200, 201):
        print(f'  OK {fn} -> {r.get("browser_download_url")}')
    else:
        print(f'  FAIL {fn}', st, r); sys.exit(2)
print('ALL DONE')
