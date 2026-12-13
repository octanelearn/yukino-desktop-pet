"""雪乃桌宠 启动入口。

依赖安装在工作区 libs/ 目录（离线 wheel 解压），这里先把它注入 sys.path。
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_LIBS = os.path.join(_HERE, 'libs')
if os.path.isdir(_LIBS) and _LIBS not in sys.path:
    sys.path.insert(0, _LIBS)

from src.utils import logger  # noqa: E402
from src import ui  # noqa: E402

if __name__ == '__main__':
    try:
        logger.info('=' * 50)
        logger.info('雪乃桌宠 启动中…')
        ui.run_app()
    except Exception:
        logger.critical('启动失败', exc_info=True)
        sys.exit(1)
