import urllib.request, re, html as htmlmod
h = urllib.request.urlopen('https://mirrors.aliyun.com/pypi/simple/pillow/', timeout=20).read().decode('utf-8', 'ignore')
print('bytes', len(h))
# 用 html.parser 解析更稳
import html.parser

class P(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []
    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            for k, v in attrs:
                if k == 'href':
                    self.hrefs.append(v)

p = P(); p.feed(h)
withopen = None
print('hrefs', len(p.hrefs))
whl = [x for x in p.hrefs if x.endswith('.whl')]
print('whl', len(whl))
win = [x for x in whl if 'win_amd64' in x and 'cp312' in x]
print('win cp312', len(win))
for x in win[-3:]:
    print(repr(x))
