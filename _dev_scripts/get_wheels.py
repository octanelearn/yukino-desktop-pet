import os, time, urllib.request, html.parser

DEST = r'G:\Coding\Yukinoww\_wheels'
os.makedirs(DEST, exist_ok=True)
BASE = 'https://mirrors.aliyun.com'


class P(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []
    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            for k, v in attrs:
                if k == 'href':
                    self.hrefs.append(v)


def index_hrefs(pkg):
    h = urllib.request.urlopen(f'{BASE}/pypi/simple/{pkg}/', timeout=30).read().decode('utf-8', 'ignore')
    p = P(); p.feed(h)
    return p.hrefs


def norm(pkg, path):
    # 链接是相对 index 页的 ../../packages/...，必须相对 base 页拼接
    path = path.split('#')[0]
    if path.startswith('http'):
        return path
    return f'{BASE}/pypi/simple/{pkg}/' + path


def pick(pkg, tag='cp312', plat='win_amd64', allow_pure=False):
    hrefs = index_hrefs(pkg)
    cands = []
    for h in hrefs:
        fn = h.split('#')[0].rstrip('/').split('/')[-1]
        low = fn.lower()
        if not low.endswith('.whl'):
            continue
        if tag in low and plat in low:
            cands.append((fn, h))
        elif allow_pure and ('py3-none-any' in low or 'py2.py3-none-any' in low):
            cands.append((fn, h))
    if not cands:
        return None
    cands.sort(key=lambda x: x[0])
    fn, h = cands[-1]
    return fn, norm(pkg, h)


def download(fn, url):
    out = os.path.join(DEST, fn)
    if os.path.exists(out) and os.path.getsize(out) > 1000:
        print('exists', fn, os.path.getsize(out), flush=True)
        return
    t = time.time()
    data = urllib.request.urlopen(url, timeout=300).read()
    open(out, 'wb').write(data)
    print('OK', fn, len(data), 'sec', round(time.time() - t, 1), flush=True)


def main():
    for pkg, tag, plat, pure in [
        ('pillow', 'cp312', 'win_amd64', False),
        ('pyyaml', 'cp312', 'win_amd64', False),
        ('pyqt5-sip', 'cp312', 'win_amd64', False),
        ('pyqt5-qt5', 'cp312', 'win_amd64', False),
        ('pyqt5', 'cp312', 'win_amd64', True),
        ('requests', 'cp312', 'win_amd64', True),
        ('urllib3', 'cp312', 'win_amd64', True),
        ('idna', 'cp312', 'win_amd64', True),
        ('charset-normalizer', 'cp312', 'win_amd64', True),
        ('certifi', 'cp312', 'win_amd64', True),
    ]:
        try:
            r = pick(pkg, tag, plat, pure)
            if not r:
                print(pkg, 'NO WHEEL', flush=True); continue
            download(*r)
        except Exception as e:
            print(pkg, 'ERR', type(e).__name__, str(e)[:120], flush=True)
    print('DONE')


if __name__ == '__main__':
    main()
