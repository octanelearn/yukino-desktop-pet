"""最小依赖：配置 + 日志。不引入 colorlog/RotatingFileHandler 之外的东西。"""
import os
import sys
import logging
from logging.handlers import RotatingFileHandler
import yaml

# 运行根目录（assets/ models/ config.yaml logs/ 所在处）：
# - 源码运行：src/ 的上一级
# - PyInstaller 打包：exe 所在目录（外部可编辑资源）
if getattr(sys, 'frozen', False):
    ROOT = os.path.dirname(sys.executable)
    # 打包资源（assets/pack、tray.ico）在 _internal 里
    BUNDLE = getattr(sys, '_MEIPASS', os.path.join(ROOT, '_internal'))
else:
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    BUNDLE = ROOT


def res_path(*parts):
    """优先从打包内部取只读资源，取不到再退回运行根目录。"""
    p = os.path.join(BUNDLE, *parts)
    if os.path.exists(p):
        return p
    return os.path.join(ROOT, *parts)


def load_config(path=None):
    if path is None:
        # 优先 exe 同级的用户可编辑 config.yaml；缺失时用打包内置(_internal)兜底，避免启动即崩
        for cand in (os.path.join(ROOT, 'config.yaml'),
                     os.path.join(BUNDLE, 'config.yaml')):
            if os.path.exists(cand):
                path = cand
                break
        else:
            path = os.path.join(ROOT, 'config.yaml')
    with open(path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


CFG = load_config()


def get(key_path, default=None):
    v = CFG
    for k in key_path.split('.'):
        if not isinstance(v, dict) or k not in v:
            return default
        v = v[k]
    return v


class Logger:
    def __init__(self, name='YukinowwPet'):
        self.logger = logging.getLogger(name)
        if self.logger.handlers:
            return
        self.logger.setLevel(getattr(logging, get('logging.level', 'INFO')))
        fmt = logging.Formatter('[%(asctime)s] [%(levelname)s] %(message)s', '%H:%M:%S')
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        self.logger.addHandler(sh)
        log_file = os.path.join(ROOT, get('logging.file', 'logs/app.log'))
        os.makedirs(os.path.dirname(log_file), exist_ok=True)
        fh = RotatingFileHandler(log_file, maxBytes=2_000_000, backupCount=3, encoding='utf-8')
        fh.setFormatter(fmt)
        self.logger.addHandler(fh)

    def info(self, m): self.logger.info(m)
    def debug(self, m): self.logger.debug(m)
    def warning(self, m): self.logger.warning(m)
    def error(self, m): self.logger.error(m)
    def critical(self, m): self.logger.critical(m)


logger = Logger()


def ensure_dirs():
    for d in ('logs', 'data', 'assets/persona', 'models/llm'):
        os.makedirs(os.path.join(ROOT, d), exist_ok=True)


def save_config(cfg, path=None):
    path = path or os.path.join(ROOT, 'config.yaml')
    try:
        with open(path, 'w', encoding='utf-8') as f:
            yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)
        return True
    except Exception as e:
        logger.error(f'保存配置失败: {e}')
        return False
