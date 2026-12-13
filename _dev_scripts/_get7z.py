import requests, re, os
BASE='https://mirrors.aliyun.com'
pkgs=['py7zr','pyzstd','pybcj','multivolumefile','inflate64','pycryptodomex','texttable','psutil']
# py7zr 依赖（从 metadata 看）：pyzstd, pybcj, multivolumefile, inflate64, pycryptodomex, texttable; brotli/brotlicffi
out=r'G:\Coding\Yukinoww\_wheels'
os.makedirs(out,exist_ok=True)
def latest_whl(pkg):
    html=requests.get(f'{BASE}/pypi/simple/{pkg}/',timeout=30).text
    links=re.findall(r'href="([^"]+)"',html)
    whls=[l for l in links if l.endswith('.whl') and ('cp312' in l or 'py3-none' in l or 'abi3' in l or 'py2.py3' in l)]
    if not whls: whls=[l for l in links if l.endswith('.whl')]
    # 取最后几个（通常新版本在后）
    return [l for l in whls if 'win_amd64' in l or 'none-any' in l][-3:]
for pkg in pkgs:
    for l in latest_whl(pkg):
        url = l if l.startswith('http') else f'{BASE}/pypi/simple/{pkg}/'+l
        fn=url.split('/')[-1].split('#')[0]
        try:
            r=requests.get(url,timeout=60)
            open(os.path.join(out,fn),'wb').write(r.content)
            print('OK',fn,len(r.content))
        except Exception as e: print('FAIL',pkg,e)
