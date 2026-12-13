"""本地 Ollama 运行时管理：首启动下载/解压 Ollama + 拉起 serve + 等待就绪。

设计（与 tts_runtime 同思路）：
- 若系统已装 ollama 并可从 PATH 找到，直接复用，不下载。
- 否则首启动从官方 GitHub Release 下载 ollama-windows-amd64.zip（支持镜像源），
  解压到 %LOCALAPPDATA%\\雪乃桌宠\\ollama\\runtime\\（不占程序目录、可离线复用）。
- 模型库固定为本包自带 models\\ollama\\（预置 yukino 模型），通过 OLLAMA_MODELS 注入。
- 拉起 `ollama serve` 绑 127.0.0.1:11434（若被占用则选空闲端口），用 /api/tags 轮询就绪，
  并校验目标模型名已存在。

本模块只在打包/运行时被调用；网络不可用时会抛出明确错误，绝不假装成功。
"""
import os
import sys
import json
import time
import socket
import zipfile
import subprocess

from src.utils import ROOT, BUNDLE, logger, get

# ---------------- 常量 ----------------
OLLAMA_EXE = 'ollama.exe'
DOWNLOAD_URLS = [
    # 官方（GitHub Release 固定命名，amdgpu 版缺失时用此通用 zip）
    'https://github.com/ollama/ollama/releases/latest/download/ollama-windows-amd64.zip',
    # 国内镜像（GitHub 加速，前缀可换成用户自有镜像）
    'https://ghproxy.com/https://github.com/ollama/ollama/releases/latest/download/ollama-windows-amd64.zip',
    'https://mirror.ghproxy.com/https://github.com/ollama/ollama/releases/latest/download/ollama-windows-amd64.zip',
]


def _exe_dir():
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return ROOT


def runtime_dir():
    """Ollama 运行时解压目标：%LOCALAPPDATA%\\雪乃桌宠\\ollama\\runtime。"""
    base = os.environ.get('LOCALAPPDATA') or os.path.join(os.path.expanduser('~'), 'AppData', 'Local')
    return os.path.join(base, '雪乃桌宠', 'ollama', 'runtime')


def models_dir():
    """模型库目录：优先包内 models/ollama（预置模型），否则用户数据目录。"""
    cands = []
    if getattr(sys, 'frozen', False):
        cands.append(os.path.join(_exe_dir(), 'models', 'ollama'))
        meipass = getattr(sys, '_MEIPASS', None)
        if meipass:
            cands.append(os.path.join(meipass, 'models', 'ollama'))
    else:
        cands.append(os.path.join(ROOT, 'models', 'ollama'))
    for c in cands:
        if os.path.isdir(c) and os.listdir(c):
            return c
    # 没有预置库就落到用户目录（首次 pull 会写这里）
    base = os.environ.get('LOCALAPPDATA') or os.path.join(os.path.expanduser('~'), 'AppData', 'Local')
    return os.path.join(base, '雪乃桌宠', 'ollama', 'models')


def _is_ascii(s):
    try:
        s.encode('ascii')
        return True
    except (UnicodeEncodeError, AttributeError):
        return False


def _short_path(p):
    """用 Win32 GetShortPathNameW 取 8.3 短路径；失败返回 None（非 Windows/不支持8.3）。"""
    if os.name != 'nt':
        return None
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL('kernel32', use_last_error=True)
        GetShortPathNameW = k32.GetShortPathNameW
        GetShortPathNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
        GetShortPathNameW.restype = wintypes.DWORD
        buf = ctypes.create_unicode_buffer(32768)
        n = GetShortPathNameW(p, buf, 32768)
        if n and n < 32768:
            sp = buf.value
            if sp and _is_ascii(sp) and os.path.isdir(sp):
                return sp
    except Exception:
        return None
    return None


def _ascii_models_dir(src):
    """ollama serve 子进程对含中文的 OLLAMA_MODELS 路径存在编码损坏（会把 '雪乃' 变成
    乱码导致加载失败）。此函数保证返回一个纯 ASCII 的等价路径：
      1) 原路径本身是 ASCII -> 原样返回；
      2) 8.3 短路径可用且 ASCII -> 用短路径；
      3) 否则在 %LOCALAPPDATA% 下建一个纯 ASCII 的目录联接(junction)/软链指向 src。
    失败时退回 src（至少行为与旧版一致）。"""
    if _is_ascii(src):
        return src
    sp = _short_path(src)
    if sp:
        logger.info(f'模型库中文路径 -> 短路径: {sp}')
        return sp
    # 兜底：在若干纯 ASCII 目录下尝试建目录联接(junction)/软链指向 src。
    # 依次尝试 TEMP / LOCALAPPDATA / USERPROFILE，任一成功后立即返回。
    cand_bases = []
    try:
        import tempfile as _tf
        cand_bases.append(_tf.gettempdir())
    except Exception:
        pass
    _la = os.environ.get('LOCALAPPDATA') or os.path.join(os.path.expanduser('~'), 'AppData', 'Local')
    cand_bases.append(_la)
    cand_bases.append(os.path.expanduser('~'))
    cand_bases.append(os.path.dirname(src))
    seen = set()
    for base in cand_bases:
        if not base or not _is_ascii(base):
            continue
        link = os.path.join(base, 'Yukinoww', 'ollama_models')
        key = os.path.normcase(link)
        if key in seen:
            continue
        seen.add(key)
        try:
            os.makedirs(os.path.dirname(link), exist_ok=True)
            if os.path.islink(link) or os.path.exists(link):
                try:
                    real = os.path.realpath(link)
                    if os.path.normcase(real) == os.path.normcase(os.path.realpath(src)):
                        return link
                except Exception:
                    pass
                try:
                    os.rmdir(link)
                except Exception:
                    pass
            if not os.path.exists(link):
                try:
                    os.symlink(src, link, target_is_directory=True)
                except (OSError, NotImplementedError, AttributeError):
                    import subprocess
                    subprocess.run(['cmd', '/c', 'mklink', '/J', link, src],
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if os.path.isdir(link) and _is_ascii(link):
                logger.info(f'模型库中文路径 -> 联接: {link}')
                return link
        except Exception as e:
            logger.warning(f'建立 ASCII 模型库联接失败({base}): {e}')
            continue
    logger.warning('所有 ASCII 模型库联接尝试失败，退回中文原路径（ollama 可能无法加载模型）')
    return src


def _system_ollama():
    """从 PATH / 常见安装位置找系统 ollama.exe。"""
    import shutil as _sh
    p = _sh.which('ollama')
    if p and os.path.exists(p):
        return p
    for c in (os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs', 'Ollama', 'ollama.exe'),
              r'C:\Program Files\Ollama\ollama.exe'):
        if os.path.exists(c):
            return c
    return None


def find_ollama_exe():
    """返回可用 ollama.exe 路径：先本地运行时，再系统安装。"""
    local = os.path.join(runtime_dir(), OLLAMA_EXE)
    if os.path.exists(local):
        return local
    return _system_ollama()


def runtime_ready():
    return os.path.exists(os.path.join(runtime_dir(), OLLAMA_EXE))


def _free_port(preferred=11434):
    """优先用 11434；被占用则让系统分一个空闲端口。"""
    for p in (preferred,):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(('127.0.0.1', p))
            s.close()
            return p
        except OSError:
            s.close()
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _download(urls, dest, progress=None):
    """顺序尝试每个 URL，成功写 dest。用 urllib（不额外依赖 requests）。"""
    import urllib.request
    last = None
    for i, u in enumerate(urls):
        try:
            if progress:
                progress(0.0, f'正在下载推理引擎（线路 {i + 1}）…')
            req = urllib.request.Request(u, headers={'User-Agent': 'YukinowwPet'})
            with urllib.request.urlopen(req, timeout=60) as r, open(dest, 'wb') as f:
                total = int(r.headers.get('Content-Length', 0)) or 0
                read = 0
                while True:
                    chunk = r.read(1024 * 256)
                    if not chunk:
                        break
                    f.write(chunk)
                    read += len(chunk)
                    if progress and total:
                        progress(min(0.9, 0.9 * read / total),
                                 f'正在下载推理引擎 {read // (1024 * 1024)}/{total // (1024 * 1024)} MB')
            if os.path.getsize(dest) > 1024 * 1024:
                return True
        except Exception as e:
            last = e
            logger.warning(f'下载失败（{u}）: {e}')
            try:
                if os.path.exists(dest):
                    os.remove(dest)
            except Exception:
                pass
    raise RuntimeError(f'推理引擎下载失败（所有线路均不可用）: {last}')


def ensure_runtime(progress=None, allow_download=True):
    """确保有可用的 ollama.exe。优先系统安装；否则（可下载时）下载解压。失败抛异常。"""
    sys_exe = _system_ollama()
    if sys_exe:
        logger.info(f'检测到系统已安装 Ollama，直接复用: {sys_exe}')
        if progress:
            progress(1.0, '已复用系统 Ollama')
        return sys_exe
    if runtime_ready():
        logger.info(f'Ollama 运行时已就绪: {runtime_dir()}')
        return os.path.join(runtime_dir(), OLLAMA_EXE)
    if not allow_download:
        raise FileNotFoundError('未找到 Ollama，且当前不允许下载。')

    d = runtime_dir()
    os.makedirs(d, exist_ok=True)
    zpath = os.path.join(d, '_ollama.zip')
    logger.info(f'首次运行，下载 Ollama → {d}')
    _download(DOWNLOAD_URLS, zpath, progress)
    if progress:
        progress(0.92, '正在解压推理引擎…')
    with zipfile.ZipFile(zpath, 'r') as z:
        z.extractall(d)
    try:
        os.remove(zpath)
    except Exception:
        pass
    if not os.path.exists(os.path.join(d, OLLAMA_EXE)):
        raise RuntimeError('Ollama 解压后未找到 ollama.exe，压缩包可能损坏。')
    if progress:
        progress(1.0, '推理引擎准备完成')
    logger.info(f'Ollama 运行时解压完成: {d}')
    return os.path.join(d, OLLAMA_EXE)


class OllamaService:
    """管理一个本地 ollama serve 子进程。"""

    def __init__(self):
        self.proc = None
        self.port = None
        self.model = None
        self._log_fh = None

    @property
    def base_url(self):
        return f'http://127.0.0.1:{self.port}' if self.port else None

    def start(self, model=None, wait_ready=True, timeout=120, on_status=None,
              preferred_port=11434):
        """拉起 serve 并（可选）等待就绪 + 校验模型存在。返回 self。"""
        exe = find_ollama_exe()
        if not exe:
            raise FileNotFoundError('未找到 ollama.exe，无法启动推理服务。')
        self.model = model or get('llm.model', 'yukino')
        self.port = _free_port(preferred_port)

        env = dict(os.environ)
        env['OLLAMA_MODELS'] = _ascii_models_dir(models_dir())
        env['OLLAMA_HOST'] = f'127.0.0.1:{self.port}'
        env['OLLAMA_KEEP_ALIVE'] = '30m'
        env.pop('PYTHONPATH', None)

        logs_dir = os.path.join(exe and runtime_dir() or runtime_dir(), 'logs')
        try:
            os.makedirs(logs_dir, exist_ok=True)
            self._log_fh = open(os.path.join(logs_dir, 'ollama.log'), 'a',
                                encoding='utf-8', errors='ignore')
        except Exception:
            self._log_fh = None

        creationflags = 0
        if os.name == 'nt':
            creationflags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

        logger.info(f'启动本地 ollama serve port={self.port} models={env["OLLAMA_MODELS"]}')
        self.proc = subprocess.Popen(
            [exe, 'serve'],
            cwd=os.path.dirname(exe),
            env=env,
            stdout=self._log_fh or subprocess.DEVNULL,
            stderr=subprocess.STDOUT if self._log_fh else subprocess.DEVNULL,
            creationflags=creationflags,
        )
        if wait_ready:
            ok = self._wait_ready(timeout, on_status)
            if not ok:
                raise TimeoutError(f'Ollama 在 {timeout}s 内未就绪（端口 {self.port}）。')
        return self

    def _wait_ready(self, timeout, on_status=None):
        import urllib.request
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            if self.proc and self.proc.poll() is not None:
                raise RuntimeError(
                    f'Ollama 子进程提前退出，code={self.proc.returncode}，看日志 ollama.log')
            try:
                with urllib.request.urlopen(self.base_url + '/api/tags', timeout=3) as r:
                    data = json.loads(r.read().decode('utf-8'))
                names = [m.get('name', '') for m in data.get('models', [])]
                if on_status:
                    on_status('推理服务已就绪')
                # 校验目标模型存在（名字可能带 :latest）
                want = self.model
                hit = any(n == want or n.startswith(want + ':') for n in names)
                if hit:
                    logger.info(f'Ollama 就绪，模型 {want} 可用（共 {len(names)} 个）')
                    return True
                logger.warning(f'Ollama 已起，但未找到模型 {want}；现有: {names}')
                if on_status:
                    on_status(f'未找到模型 {want}（请检查 models/ollama）')
                return True   # 服务可用即算就绪，模型缺失由上层提示
            except Exception as e:
                last = e
            time.sleep(2)
        logger.error(f'Ollama 就绪等待超时: {last}')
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
