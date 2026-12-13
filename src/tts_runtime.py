"""本地 TTS 运行时管理：首启动解压加密运行时 + 拉起 GPT-SoVITS 子进程 + 等待就绪。

设计：
- 运行时（便携 python + venv + GPT-SoVITS 仓库 + v2ProPlus 权重 + 19 条情绪 ref）
  以 AES-256 加密 7z 随包发布，落在 _internal/tts_runtime.7z。
- 首启动解压到 %LOCALAPPDATA%\\雪乃桌宠\\tts\\（用户目录，不占程序目录）。
- 解密密码硬编码于此（防小白误删/直接翻看，不防高手——已知取舍）。
- 解压后从运行时里找 python.exe，拉起 tools/tts/yukino_tts_server.py，
  绑 127.0.0.1:<free port>，令牌用随机值，仅本进程可用。
- 通过 /health 轮询 ready 再返回。
"""
import os
import sys
import json
import time
import socket
import subprocess
import tempfile
import shutil

from src.utils import ROOT, BUNDLE, logger, get

# ---------------- 常量 ----------------
# 运行时压缩包名（放在 _internal 里，由打包脚本生成）
RUNTIME_ARCHIVE = 'tts_runtime.7z'
# 硬编码密码（打包与解包必须一致；改了要同时改 tools/pack_tts_runtime.py 的 PASSWORD）
RUNTIME_PASSWORD = 'YukinoTTS-2024-#runtime-aes'

# 运行时里各关键件相对路径
PY_EXE_REL = os.path.join('Python312', 'python.exe')
SERVER_REL = os.path.join('tools', 'tts', 'yukino_tts_server.py')
MARKER = '.runtime_ok'   # 解压完成后写，表示完整


def _exe_dir():
    """程序根目录（exe 所在 / 源码项目根）。"""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return ROOT


def _archive_path():
    """加密运行时压缩包路径：优先 _internal（PyInstaller onefile/onedir），其次 exe 同级。"""
    cands = []
    if getattr(sys, 'frozen', False):
        meipass = getattr(sys, '_MEIPASS', None)
        if meipass:
            cands.append(os.path.join(meipass, RUNTIME_ARCHIVE))
        cands.append(os.path.join(_exe_dir(), '_internal', RUNTIME_ARCHIVE))
        cands.append(os.path.join(_exe_dir(), RUNTIME_ARCHIVE))
    else:
        cands.append(os.path.join(ROOT, 'build_runtime', RUNTIME_ARCHIVE))
        cands.append(os.path.join(ROOT, RUNTIME_ARCHIVE))
    for c in cands:
        if os.path.exists(c):
            return c
    return None


def runtime_dir():
    """运行时解压目标目录：%LOCALAPPDATA%\\雪乃桌宠\\tts。

    可用环境变量 YUKINOWW_APP_DIR 覆盖根目录（便携/测试用）。
    """
    override = os.environ.get('YUKINOWW_APP_DIR')
    if override:
        return os.path.join(override, 'tts')
    base = os.environ.get('LOCALAPPDATA') or os.path.join(os.path.expanduser('~'), 'AppData', 'Local')
    return os.path.join(base, '雪乃桌宠', 'tts')


def runtime_ready():
    """运行时是否已完整解压。"""
    d = runtime_dir()
    return os.path.exists(os.path.join(d, MARKER)) and os.path.exists(os.path.join(d, PY_EXE_REL))


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


def ensure_runtime(progress=None):
    """确保运行时已解压；没有则从加密 7z 解开。progress(frac, text) 回调。

    返回运行时目录；失败抛异常。
    """
    d = runtime_dir()
    if runtime_ready():
        logger.info(f'TTS 运行时已就绪: {d}')
        return d

    arc = _archive_path()
    if not arc:
        raise FileNotFoundError(
            f'找不到 TTS 运行时压缩包 {RUNTIME_ARCHIVE}（应在程序目录 _internal 下）。')

    logger.info(f'首次运行，解压 TTS 运行时 → {d}')
    os.makedirs(d, exist_ok=True)
    if progress:
        progress(0.0, '正在解压语音运行时（首次运行，请稍候）…')

    # 先解到临时同级目录，成功后整体改名，避免半成品被当成 ready
    tmp = d + '.tmp'
    if os.path.exists(tmp):
        shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)

    try:
        import py7zr

        with py7zr.SevenZipFile(arc, 'r', password=RUNTIME_PASSWORD) as z:
            names = z.getnames()
            total = len(names) or 1
            # py7zr 没有逐文件进度回调，分批 extract 模拟进度
            # 简化：一次性解压，解前/解后各报一次，中途按 chunks 报
            if progress:
                progress(0.1, '正在解压语音运行时（首次运行，请稍候）…')
            z.extractall(path=tmp)
        if progress:
            progress(0.95, '正在校验运行时…')

        # 校验关键文件
        if not os.path.exists(os.path.join(tmp, PY_EXE_REL)):
            raise RuntimeError('运行时解压后缺少 python.exe，压缩包可能损坏。')

        # 写完成标记
        with open(os.path.join(tmp, MARKER), 'w', encoding='utf-8') as f:
            f.write(str(int(time.time())))

        # 原子替换
        if os.path.exists(d):
            shutil.rmtree(d, ignore_errors=True)
        os.rename(tmp, d)
        if progress:
            progress(1.0, '语音运行时准备完成')
        logger.info(f'TTS 运行时解压完成: {d}')
        return d
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise


class TtsService:
    """管理一个本地 GPT-SoVITS 子进程。"""

    def __init__(self):
        self.proc = None
        self.port = None
        self.token = None
        self._log_fh = None

    @property
    def url(self):
        return f'http://127.0.0.1:{self.port}/tts' if self.port else None

    def start(self, wait_ready=True, timeout=180, on_status=None):
        """拉起子进程并（可选）等待 ready。返回 self。"""
        d = runtime_dir()
        py = os.path.join(d, PY_EXE_REL)
        server = os.path.join(d, SERVER_REL)
        if not (os.path.exists(py) and os.path.exists(server)):
            raise FileNotFoundError('TTS 运行时文件缺失，无法启动。')

        self.port = _free_port()
        self.token = os.urandom(18).hex()

        env = dict(os.environ)
        env['YUKINO_TTS_PORT'] = str(self.port)
        env['YUKINO_TTS_TOKEN'] = self.token
        env['PYTHONUNBUFFERED'] = '1'
        # 运行时自带的 venv 依赖 base python，路径由 pyvenv.cfg 指好，无需 PYTHONPATH
        env.pop('PYTHONPATH', None)

        logs_dir = os.path.join(d, 'logs')
        os.makedirs(logs_dir, exist_ok=True)
        log_path = os.path.join(logs_dir, 'pet_tts.log')
        self._log_fh = open(log_path, 'a', encoding='utf-8', errors='ignore')
        self._log_fh.write(f'\n===== {time.strftime("%Y-%m-%d %H:%M:%S")} 启动 TTS port={self.port} =====\n')
        self._log_fh.flush()

        creationflags = 0
        if os.name == 'nt':
            creationflags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) | \
                            getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)

        logger.info(f'启动本地 TTS 子进程 port={self.port}')
        self.proc = subprocess.Popen(
            [py, server],
            cwd=d,
            env=env,
            stdout=self._log_fh,
            stderr=subprocess.STDOUT,
            creationflags=creationflags,
        )

        if wait_ready:
            ok = self._wait_ready(timeout, on_status)
            if not ok:
                # 没就绪也先留着进程，调用方可视情况处理
                raise TimeoutError(f'TTS 在 {timeout}s 内未就绪（端口 {self.port}）。')
        return self

    def _wait_ready(self, timeout, on_status=None):
        import urllib.request
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            if self.proc and self.proc.poll() is not None:
                # 子进程已退出
                raise RuntimeError(f'TTS 子进程提前退出，code={self.proc.returncode}，看日志 logs/pet_tts.log')
            try:
                req = urllib.request.Request(
                    f'http://127.0.0.1:{self.port}/health',
                    headers={'x-tts-token': self.token})
                with urllib.request.urlopen(req, timeout=3) as r:
                    h = json.loads(r.read().decode('utf-8'))
                if h.get('ready'):
                    logger.info(f'TTS 就绪 (tone={h.get("tone")}, refs={h.get("refCount")})')
                    if on_status:
                        on_status('语音服务已就绪')
                    return True
                if on_status:
                    on_status('语音模型加载中…')
            except Exception as e:
                last = e
            time.sleep(2)
        logger.error(f'TTS 就绪等待超时: {last}')
        return False

    def stop(self):
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
            except Exception:
                pass
        self.proc = None
        if self._log_fh:
            try:
                self._log_fh.close()
            except Exception:
                pass
            self._log_fh = None

    def is_alive(self):
        return self.proc is not None and self.proc.poll() is None


# ---------------- 可选：GPU（CUDA）加速安装 ----------------
# 给运行时 venv 换成 CUDA 版 torch，让 GPT-SoVITS 推理走显卡。
CUDA_TORCH_INDEX = 'https://download.pytorch.org/whl/cu121'
CUDA_WHEELS = ['torch==2.3.1', 'torchaudio==2.3.1']
CUDA_MARKER = '.cuda_ok'


def cuda_installed():
    return os.path.exists(os.path.join(runtime_dir(), CUDA_MARKER))


def install_cuda_torch(progress=None, timeout=1800):
    """在运行时 venv 里安装 CUDA 版 torch/torchaudio（约 2–3GB）。返回 (ok, msg)。

    纯可选：失败不影响 CPU 语音。用运行时自带 python -m pip 安装，走官方 CUDA 索引。
    """
    d = runtime_dir()
    py = os.path.join(d, PY_EXE_REL)
    if not os.path.exists(py):
        return False, '语音运行时未就绪，无法安装 GPU 加速（请先完成首次启动）。'
    if cuda_installed():
        return True, 'CUDA 版 torch 已安装。'

    def _run(cmd, desc):
        logger.info(f'[GPU] {desc}: {" ".join(cmd)}')
        if progress:
            progress(0.1, desc)
        p = subprocess.run(cmd, cwd=d, capture_output=True, text=True,
                           encoding='utf-8', errors='ignore')
        if p.returncode != 0:
            raise RuntimeError(f'{desc}失败: {(p.stderr or p.stdout or "")[-500:]}')

    try:
        _run([py, '-m', 'pip', 'install', '--upgrade', '--no-cache-dir',
              '--index-url', CUDA_TORCH_INDEX, *CUDA_WHEELS], '安装 CUDA 版 torch')
        # 验证能 import 且 cuda 可用
        chk = subprocess.run([py, '-c', 'import torch;print(torch.cuda.is_available())'],
                             cwd=d, capture_output=True, text=True,
                             encoding='utf-8', errors='ignore')
        avail = (chk.stdout or '').strip().lower() == 'true'
        with open(os.path.join(d, CUDA_MARKER), 'w', encoding='utf-8') as f:
            f.write('cuda' if avail else 'installed-no-device')
        if progress:
            progress(1.0, 'CUDA 加速安装完成')
        if avail:
            return True, 'CUDA 加速已启用。重启桌宠后语音将使用 GPU。'
        return True, 'CUDA 版 torch 已安装，但未检测到可用 CUDA 设备（将回落 CPU）。'
    except Exception as e:  # noqa: BLE001
        logger.error(f'[GPU] 安装失败: {e}')
        return False, f'安装失败：{e}'
