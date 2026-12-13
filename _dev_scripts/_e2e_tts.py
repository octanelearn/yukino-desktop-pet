import os, sys, time
os.environ['LOCALAPPDATA']=r"G:\Coding\Yukinoww\_e2e"
sys.path.insert(0,'G:\\Coding\\Yukinoww')
sys.path.insert(0,'G:\\Coding\\Yukinoww\\libs')
from src import tts_runtime
print('ready:', tts_runtime.runtime_ready())
svc = tts_runtime.TtsService()
t0=time.time()
svc.start(wait_ready=True, timeout=240, on_status=lambda s: print('  status:', s))
print('service up in', round(time.time()-t0),'s url=', svc.url)
# 合成
import urllib.request, json
body=json.dumps({'text':'你好，我是雪之下雪乃。今天过得怎么样？','tone':'strong'},ensure_ascii=False).encode()
req=urllib.request.Request(svc.url, data=body, headers={'x-tts-token':svc.token,'Content-Type':'application/json'})
d=urllib.request.urlopen(req,timeout=180).read()
open(r"G:\Coding\Yukinoww\_e2e_out.wav",'wb').write(d)
print('TTS OK', len(d),'bytes')
svc.stop()
print('stopped, alive=', svc.is_alive())
