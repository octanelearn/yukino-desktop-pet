import os, time, urllib.request, html.parser

DEST = r'G:\Coding\Yukinoww\_wheels'
BASE = 'https://mirrors.aliyun.com'


class P(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.h = []
    def handle_starttag(self, t, a):
        if t == 'a':
            for k, v in a:
                if k == 'href':
                    self.h.append(v)


def hrefs(pkg):
    html = urllib.request.urlopen(f'{BASE}/pypi/simple/{pkg}/', timeout=30).read().decode('utf-8', 'ignore')
    p = P(); p.feed(html)
    return p.h


def want(pkg, name):
    for h in hrefs(pkg):
        fn = h.split('#')[0].rstrip('/').split('/')[-1]
        if fn.lower() == name.lower():
            return fn, f'{BASE}/pypi/simple/{pkg}/' + h.split('#')[0]
    return None


jobs = [
    ('pyqt5', 'PyQt5-5.15.11-cp38-abi3-win_amd64.whl'),
    ('pyqt5-qt5', 'PyQt5_Qt5-5.15.2-py3-none-win_amd64.whl'),
]

for pkg, name in jobs:
    r = want(pkg, name)
    if not r:
        print(pkg, name, 'NOT FOUND'); continue
    fn, url = r
    out = os.path.join(DEST, fn)
    if os.path.exists(out) and os.path.getsize(out) > 1000:
        print('exists', fn, os.path.getsize(out)); continue
    t = time.time()
    data = urllib.request.urlopen(url, timeout=600).read()
    open(out, 'wb').write(data)
    print('OK', fn, len(data), 'sec', round(time.time() - t, 1), flush=True)
print('DONE')
