"""雪乃桌宠 启动入口。

依赖安装在工作区 libs/ 目录（离线 wheel 解压），这里先把它注入 sys.path。
"""
import os
import sys


def _crash_dir():
    """崩溃日志目录：优先 %LOCALAPPDATA%\\雪乃桌宠\\logs，失败则回退 exe 同级 logs。"""
    base = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    for cand in (os.path.join(base, '雪乃桌宠', 'logs'),
                 os.path.join(os.path.dirname(os.path.abspath(sys.executable)), 'logs')):
        try:
            os.makedirs(cand, exist_ok=True)
            t = os.path.join(cand, '.w')
            with open(t, 'w') as f:
                f.write('x')
            os.remove(t)
            return cand
        except Exception:
            continue
    return os.getcwd()


def _install_excepthook():
    """全局未捕获异常兜底：写崩溃日志 + 尽量弹窗，避免 windowed 模式无声崩溃。"""
    import traceback
    from datetime import datetime

    def _hook(exc_type, exc_value, exc_tb):
        text = ''.join(traceback.format_exception(exc_type, exc_value, exc_tb))
        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        crash_path = None
        try:
            d = _crash_dir()
            crash_path = os.path.join(d, f'crash_{ts}.log')
            with open(crash_path, 'w', encoding='utf-8') as f:
                f.write('雪乃桌宠 崩溃报告\n')
                f.write(f'时间: {datetime.now()}\n')
                f.write(f'Python: {sys.version}\n')
                f.write(f'平台: {sys.platform}\n\n')
                f.write(text)
            try:
                from src.utils import logger
                logger.critical('未捕获异常:\n' + text)
            except Exception:
                pass
        except Exception:
            pass
        # 尽量给用户一个可读的提示（若 Qt 还活着）
        try:
            from PyQt5.QtWidgets import QApplication, QMessageBox
            if QApplication.instance() is not None:
                QMessageBox.critical(
                    None, '雪乃桌宠 出错',
                    f'雪乃遇到了一个错误，需要关闭 ಥ_ಥ\n\n'
                    f'错误类型: {exc_type.__name__}\n'
                    f'信息: {exc_value}\n\n'
                    + (f'日志已保存:\n{crash_path}\n\n' if crash_path else '')
                    + '可把该日志提交到 GitHub Issues 反馈。')
        except Exception:
            pass
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _hook


_HERE = os.path.dirname(os.path.abspath(__file__))
_LIBS = os.path.join(_HERE, 'libs')
if os.path.isdir(_LIBS) and _LIBS not in sys.path:
    sys.path.insert(0, _LIBS)

_install_excepthook()

if __name__ == '__main__':
    from src.utils import logger  # noqa: E402
    from src import ui  # noqa: E402
    try:
        logger.info('=' * 50)
        logger.info('雪乃桌宠 启动中…')
        ui.run_app()
    except Exception:
        logger.critical('启动失败', exc_info=True)
        sys.exit(1)
