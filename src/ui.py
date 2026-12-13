"""透明置顶桌宠窗口：GIF 动画 + 输入框 + 异步聊天 + 语音播放 + 设置。"""
import os
import tempfile

from PyQt5.QtCore import Qt, QPoint, QThread, pyqtSignal, QUrl, QTimer, QEvent
from PyQt5.QtGui import QMovie, QIcon, QPixmap
from PyQt5.QtWidgets import (QWidget, QLabel, QVBoxLayout, QHBoxLayout, QTextEdit,
                             QPushButton, QApplication, QSlider, QDialog, QFormLayout,
                             QSpinBox, QCheckBox, QComboBox, QDialogButtonBox,
                             QSystemTrayIcon, QMenu, QAction, QTabWidget, QLineEdit,
                             QProgressBar)
from PyQt5.QtMultimedia import QSoundEffect

from src.utils import CFG, ROOT, BUNDLE, res_path, get, logger, ensure_dirs, save_config
from src.core import ChatCore
from src.parse import parse_reply, emotion_to_state
from src import asset_loader
from src import tts_runtime
from src import ollama_runtime


def _ollama_ready():
    """快速判断内/外置推理是否已就绪（用于决定是否弹首启动进度窗）。"""
    try:
        import urllib.request
        base = (CFG.get('llm', {}) or {}).get('base_url', '') or 'http://127.0.0.1:11434'
        with urllib.request.urlopen(base.rstrip('/') + '/api/tags', timeout=1.5) as r:
            if r.status == 200:
                return True
    except Exception:
        pass
    return False


class BootstrapThread(QThread):
    """后台引导：拉起本地 TTS 子进程（可选）+ 本地 Ollama 推理，不阻塞 UI。

    done 信号：ok, tts_url, tts_token, llm_base, llm_ok
    """
    progress = pyqtSignal(float, str)          # frac, text
    done = pyqtSignal(bool, str, str, str, bool)  # ok, tts_url, tts_token, llm_base, llm_ok

    def __init__(self, want_tts=True, want_llm=False, parent=None):
        super().__init__(parent)
        self.want_tts = want_tts
        self.want_llm = want_llm

    def run(self):
        def _prog(frac, text):
            self.progress.emit(float(frac), text)

        tts_ok, tts_url, tts_token = False, '', ''
        llm_ok, llm_base = False, ''

        # ---- LLM（Ollama）----
        if self.want_llm:
            try:
                from src import ollama_runtime
                exe = ollama_runtime.ensure_runtime(progress=_prog)
                self.progress.emit(0.6, '正在启动推理服务…')
                osvc = ollama_runtime.OllamaService()
                osvc.start(model=CFG.get('llm', {}).get('model', 'yukino'),
                           wait_ready=True, timeout=120,
                           on_status=lambda s: self.progress.emit(0.9, s),
                           preferred_port=11434)
                self._ollama_svc = osvc
                llm_ok = True
                llm_base = osvc.base_url
                # 同步到配置，供 ChatCore 使用
                CFG.setdefault('llm', {})['base_url'] = llm_base
                logger.info(f'内置推理服务已就绪: {llm_base}')
            except Exception as e:
                logger.error(f'推理服务引导失败: {e}', exc_info=True)
                self.progress.emit(0.9, f'推理引擎未就绪：{e}')

        # ---- TTS ----
        if self.want_tts:
            try:
                self.progress.emit(0.0, '正在准备语音运行时…')
                tts_runtime.ensure_runtime(progress=lambda f, t: self.progress.emit(0.3 + 0.6 * f, t))
                self.progress.emit(0.95, '正在启动语音服务…')
                svc = tts_runtime.TtsService()
                svc.start(wait_ready=True, timeout=240,
                          on_status=lambda s: self.progress.emit(1.0, s))
                self._tts_svc = svc
                tts_ok, tts_url, tts_token = True, svc.url, svc.token
            except Exception as e:
                logger.error(f'语音运行时引导失败: {e}', exc_info=True)

        self.done.emit(tts_ok or llm_ok, tts_url, tts_token, llm_base, llm_ok)


class SplashDialog(QDialog):
    """首启动解压/启动进度窗。"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('雪乃桌宠 · 首次运行')
        self.setFixedWidth(360)
        self.setWindowFlags(Qt.Dialog | Qt.WindowStaysOnTopHint)
        lay = QVBoxLayout(self)
        self.tip = QLabel('正在准备语音运行时（首次运行，约 1–2 分钟）…')
        self.tip.setWordWrap(True)
        lay.addWidget(self.tip)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        lay.addWidget(self.bar)

    def on_progress(self, frac, text):
        self.bar.setValue(int(max(0.0, min(1.0, frac)) * 1000))
        if text:
            self.tip.setText(text)



class ChatWorker(QThread):
    done = pyqtSignal(str, str, bytes)  # emotion, spoken, wav_bytes

    def __init__(self, core, user_text, parent=None):
        super().__init__(parent)
        self.core = core
        self.user_text = user_text

    def run(self):
        reply = self.core.ask_llm(self.user_text)
        emotion, spoken = parse_reply(reply)
        wav = self.core.tts(spoken) if spoken else None
        self.done.emit(emotion, spoken, wav)


class SettingsDialog(QDialog):
    """设置：立绘尺寸/穿透/固定/自启/朗读/帧率 + 模型选择页。"""
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.setWindowTitle('雪乃桌宠 · 设置')
        self.setMinimumWidth(420)
        self.setMinimumHeight(360)
        root = QVBoxLayout(self)
        tabs = QTabWidget()
        root.addWidget(tabs)

        # ---------- 页1：外观与行为 ----------
        page1 = QWidget()
        form = QFormLayout(page1)

        row_size = QHBoxLayout()
        self.size_spin = QSpinBox()
        self.size_spin.setRange(120, 800)
        self.size_spin.setSingleStep(20)
        self.size_spin.setValue(window.pet_size)
        row_size.addWidget(self.size_spin)
        tip = QLabel('（也可直接拖拽窗口右下角缩放）')
        tip.setStyleSheet('color:#888;font-size:11px;')
        row_size.addWidget(tip)
        form.addRow('立绘大小(px)', row_size)

        self.passthrough_check = QCheckBox('鼠标穿透（点击穿透到桌面，托盘可关）')
        self.passthrough_check.setChecked(get('window.click_through', False))
        form.addRow('', self.passthrough_check)

        self.lock_check = QCheckBox('固定位置（锁定后拖不动）')
        self.lock_check.setChecked(get('window.locked', False))
        form.addRow('', self.lock_check)

        self.autostart_check = QCheckBox('开机自启动')
        self.autostart_check.setChecked(window.is_autostart())
        form.addRow('', self.autostart_check)

        self.top_check = QCheckBox('窗口置顶')
        self.top_check.setChecked(window.always_on_top)
        form.addRow('', self.top_check)

        self.speak_check = QCheckBox('回复时自动朗读')
        self.speak_check.setChecked(get('tts.enabled', True))
        form.addRow('', self.speak_check)

        self.tone_combo = QComboBox()
        self.tone_combo.addItems(['strong', 'soft'])
        self.tone_combo.setCurrentText(get('tts.tone', 'strong'))
        form.addRow('音色强度', self.tone_combo)

        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(5, 60)
        self.fps_spin.setValue(get('animation.default_fps', 30))
        form.addRow('动画帧率', self.fps_spin)
        tabs.addTab(page1, '外观与行为')

        # ---------- 页2：模型 ----------
        page2 = QWidget()
        f2 = QFormLayout(page2)
        self.model_edit = QLineEdit(get('llm.model', 'yukino'))
        f2.addRow('当前模型名', self.model_edit)
        self.base_edit = QLineEdit(get('llm.base_url', 'http://127.0.0.1:11434'))
        f2.addRow('Ollama 地址', self.base_edit)

        # GPU 加速按钮（可选：给 TTS 运行时换成 CUDA 版 torch）
        self.gpu_btn = QPushButton('启用 GPU 加速语音（可选，需 NVIDIA 显卡）')
        self.gpu_btn.clicked.connect(self._on_gpu_accel)
        f2.addRow(self.gpu_btn)
        self.gpu_tip = QLabel('')
        self.gpu_tip.setWordWrap(True)
        self.gpu_tip.setStyleSheet('color:#888;font-size:11px;')
        f2.addRow(self.gpu_tip)

        links = QLabel(
            '<b>模型说明：</b><br>'
            '本包已内置本地聊天模型（Ollama + yukino 模型库），首启动自动拉起，无需联网。<br>'
            '如需换模型：在 <code>models/llm/</code> 放 GGUF，或用 Ollama 拉取后在设置里改「当前模型名」。'
        )
        links.setWordWrap(True)
        links.setOpenExternalLinks(True)
        links.setTextInteractionFlags(Qt.TextBrowserInteraction)
        f2.addRow(links)
        tabs.addTab(page2, '模型')

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.apply)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

    def apply(self):
        self.window.set_pet_size(self.size_spin.value())
        self.window.set_always_on_top(self.top_check.isChecked())
        self.window.set_click_through(self.passthrough_check.isChecked())
        self.window.set_locked(self.lock_check.isChecked())
        self.window.set_autostart(self.autostart_check.isChecked())
        CFG.setdefault('tts', {})['enabled'] = self.speak_check.isChecked()
        CFG['tts']['tone'] = self.tone_combo.currentText()
        CFG.setdefault('animation', {})['default_fps'] = self.fps_spin.value()
        CFG.setdefault('llm', {})['model'] = self.model_edit.text().strip() or 'yukino'
        CFG['llm']['base_url'] = self.base_edit.text().strip() or 'http://127.0.0.1:11434'
        save_config(CFG)
        self.window.core.tts_enabled = self.speak_check.isChecked()
        self.accept()

    def _on_gpu_accel(self):
        """给 TTS 运行时按需安装 CUDA 版 torch（可选，后台线程，不阻塞）。"""
        from PyQt5.QtWidgets import QMessageBox
        if not tts_runtime.runtime_ready():
            QMessageBox.information(self, '提示',
                                    '请先首次启动完成（语音运行时解压后）再启用 GPU 加速。')
            return
        ret = QMessageBox.question(
            self, '启用 GPU 加速',
            '将为语音运行时安装 CUDA 版 PyTorch（约 2–3 GB 下载，需 NVIDIA 显卡 + 已装驱动）。\n'
            '确定开始？此过程可能需要数分钟。')
        if ret != QMessageBox.Yes:
            return
        self.gpu_btn.setEnabled(False)
        self.gpu_tip.setText('正在后台安装 CUDA 版 torch…（可关闭设置窗，完成后日志会提示）')

        class _GpuThread(QThread):
            ok = pyqtSignal(bool, str)

            def run(self):
                try:
                    ok, msg = tts_runtime.install_cuda_torch(
                        progress=lambda f, t: None)
                    self.ok.emit(ok, msg)
                except Exception as e:  # noqa: BLE001
                    self.ok.emit(False, str(e))

        self._gpu_thread = _GpuThread(self)

        def _fin(ok, msg):
            self.gpu_btn.setEnabled(True)
            self.gpu_tip.setText(('✓ ' if ok else '✗ ') + msg)
            logger.info(f'GPU 加速安装结果: ok={ok} {msg}')

        self._gpu_thread.ok.connect(_fin)
        self._gpu_thread.start()


class PetWindow(QWidget):
    EDGE = 12  # 边缘拖拽热区像素

    def __init__(self):
        super().__init__()
        ensure_dirs()
        self.core = ChatCore()
        self.movies = {}
        self.current_state = None
        self.drag_pos = QPoint()
        self.tmp_wav = None
        self.sound = QSoundEffect()
        self.worker = None
        self.pet_size = get('window.pet_size', 200)
        self.always_on_top = get('window.always_on_top', True)
        self.click_through = get('window.click_through', False)
        self.locked = get('window.locked', False)
        self._resizing = False
        self._resize_start = None   # (global_pos, geom)
        self.tts_svc = None         # 本地 TTS 子进程（打包模式）
        self._bootstrap = None
        self.setMouseTracking(True)
        self._init_ui()
        self._init_animations()
        self._init_tray()
        self._set_state('idle')
        self.setMinimumSize(120, 120)
        if self.click_through:
            self._apply_click_through(True)
        self._maybe_start_tts()

    # ---------- 本地运行时引导（TTS + LLM）----------
    def _maybe_start_tts(self):
        """打包模式：首启动引导内置 TTS（如需）+ 本地 Ollama 推理；源码模式不干预。"""
        frozen = getattr(__import__('sys'), 'frozen', False)
        if not frozen:
            logger.info('源码模式：沿用配置里的外部服务，不启动内置运行时。')
            return

        want_tts = bool(get('tts.enabled', True)) and bool(tts_runtime._archive_path())
        # 仅当配置指向本机 ollama 时才自动拉起（外部 Ollama 地址交给用户自理）
        base_url = get('llm.base_url', '') or ''
        want_llm = ('127.0.0.1' in base_url) or ('localhost' in base_url) or (base_url == '')
        if not want_tts and not want_llm:
            return

        first_run = (want_tts and not tts_runtime.runtime_ready()) or \
                    (want_llm and not _ollama_ready())
        splash = None
        if first_run:
            splash = SplashDialog()
            splash.tip.setText('正在准备本地运行环境（首次运行，请稍候）…')
            splash.show()

        self._bootstrap = BootstrapThread(want_tts=want_tts, want_llm=want_llm, parent=self)
        if splash:
            self._bootstrap.progress.connect(splash.on_progress)

        def _on_done(ok, url, token, llm_base, llm_ok):
            if splash:
                splash.close()
            if url:
                self.tts_svc = getattr(self._bootstrap, '_tts_svc', None)
                self.core.set_tts_endpoint(url, self.tts_svc.token if self.tts_svc else None)
                logger.info(f'内置语音服务已就绪: {url}')
            elif want_tts:
                logger.warning('内置语音服务未就绪，回退外部 TTS')
            if llm_base and llm_ok:
                self.core.base = llm_base
                logger.info(f'内置推理服务已就绪: {llm_base}')

        self._bootstrap.done.connect(_on_done)
        self._bootstrap.start()

    def _init_ui(self):
        self.setWindowTitle(get('app.name', '雪乃桌宠'))
        w = get('window', {})
        chat_h = 62  # 输入条大致高度
        self.setGeometry(w.get('start_x', 200), w.get('start_y', 150),
                         self.pet_size, self.pet_size + chat_h)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)

        self.pet_label = QLabel(self)
        self.pet_label.setAlignment(Qt.AlignCenter)
        self.pet_label.setScaledContents(True)
        self.pet_label.setMinimumHeight(60)
        lay.addWidget(self.pet_label, 1)

        self.reply_label = QLabel('')
        self.reply_label.setWordWrap(True)
        self.reply_label.setAlignment(Qt.AlignCenter)
        self.reply_label.setStyleSheet(
            'color:#333;background:rgba(255,255,255,200);border-radius:10px;'
            'padding:6px;font-size:12px;')
        self.reply_label.hide()
        lay.addWidget(self.reply_label)

        self.chat_widget = QWidget(self)
        bl = QHBoxLayout(self.chat_widget)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(4)
        self.input = QTextEdit()
        self.input.setPlaceholderText('输入…')
        self.input.setMaximumHeight(48)
        self.input.setStyleSheet(
            'background:rgba(255,255,255,220);border-radius:8px;padding:4px;font-size:13px;')
        self.input.installEventFilter(self)
        bl.addWidget(self.input, 1)
        self.send_btn = QPushButton('发送')
        self.send_btn.setFixedWidth(48)
        self.send_btn.clicked.connect(self.on_send)
        bl.addWidget(self.send_btn)
        lay.addWidget(self.chat_widget)

        self.setStyleSheet('QPushButton{background:#c2185b;color:white;border:none;'
                           'border-radius:6px;padding:4px 8px;}'
                           'QPushButton:hover{background:#e91e63;}')
        self._apply_window_flags()

    def _apply_window_flags(self):
        flags = Qt.Window
        if self.always_on_top:
            flags |= Qt.WindowStaysOnTopHint
        if get('window.frameless', True):
            flags |= Qt.FramelessWindowHint
        self.setWindowFlags(flags)
        if get('window.transparent', True):
            self.setAttribute(Qt.WA_TranslucentBackground)
        self.show()
        self.raise_()
        self.activateWindow()

    def set_pet_size(self, px):
        self.pet_size = px
        CFG.setdefault('window', {})['pet_size'] = px
        self.resize(px, px + 62)
        self.show()

    def set_always_on_top(self, on):
        self.always_on_top = on
        self._apply_window_flags()
        CFG.setdefault('window', {})['always_on_top'] = on

    # ---------- 托盘 ----------
    def _init_tray(self):
        # 托盘图标：优先 assets/tray.ico；没有就用 idle 缩略图
        icon = QIcon()
        tray_ico = res_path('assets', 'tray.ico')
        if os.path.exists(tray_ico):
            icon = QIcon(tray_ico)
        else:
            _, thumb = asset_loader.load_animation('idle')
            if thumb:
                pm = QPixmap()
                pm.loadFromData(thumb)
                icon = QIcon(pm)
        if icon.isNull():
            icon = self.style().standardIcon(self.style().SP_ComputerIcon)
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip('雪乃桌宠')
        menu = QMenu()
        self.act_show = QAction('显示 / 隐藏', self)
        self.act_show.triggered.connect(self.toggle_visible)
        menu.addAction(self.act_show)
        act_chat = QAction('聊天框', self)
        act_chat.triggered.connect(lambda: self.chat_widget.setVisible(not self.chat_widget.isVisible()))
        menu.addAction(act_chat)
        menu.addSeparator()
        act_set = QAction('设置…', self)
        act_set.triggered.connect(self.open_settings)
        menu.addAction(act_set)
        self.act_lock = QAction('固定位置', self, checkable=True)
        self.act_lock.setChecked(self.locked)
        self.act_lock.triggered.connect(self.set_locked)
        menu.addAction(self.act_lock)
        self.act_passthrough = QAction('鼠标穿透', self, checkable=True)
        self.act_passthrough.setChecked(self.click_through)
        self.act_passthrough.triggered.connect(self.set_click_through)
        menu.addAction(self.act_passthrough)
        self.act_autostart = QAction('开机自启', self, checkable=True)
        self.act_autostart.setChecked(self.is_autostart())
        self.act_autostart.triggered.connect(self.set_autostart)
        menu.addAction(self.act_autostart)
        menu.addSeparator()
        act_quit = QAction('退出', self)
        act_quit.triggered.connect(self.quit_app)
        menu.addAction(act_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:  # 左键单击
            self.toggle_visible()
        elif reason == QSystemTrayIcon.DoubleClick:
            self.chat_widget.setVisible(not self.chat_widget.isVisible())
            self.show()

    def toggle_visible(self):
        if self.isVisible():
            self.hide()
        else:
            self.show()
            self.raise_()

    def quit_app(self):
        try:
            if self.tmp_wav and os.path.exists(self.tmp_wav):
                os.remove(self.tmp_wav)
        except Exception:
            pass
        # 停掉内置 TTS 子进程
        try:
            if getattr(self, 'tts_svc', None):
                self.tts_svc.stop()
        except Exception:
            pass
        self.tray.hide()
        QApplication.quit()

    # ---------- 鼠标穿透 ----------
    def set_click_through(self, on):
        self.click_through = bool(on)
        CFG.setdefault('window', {})['click_through'] = self.click_through
        if hasattr(self, 'act_passthrough'):
            self.act_passthrough.setChecked(self.click_through)
        self._apply_click_through(self.click_through)
        save_config(CFG)

    def _apply_click_through(self, on):
        # WA_TransparentForMouseEvents 会连自己的输入框一起穿透，
        # 因此穿透时同时隐藏窗口、让托盘接管；关闭穿透时恢复。
        if on:
            self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            self.setWindowFlag(Qt.WindowTransparentForInput, True)
        else:
            self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
            self.setWindowFlag(Qt.WindowTransparentForInput, False)
        self.show()

    # ---------- 固定位置 ----------
    def set_locked(self, on):
        self.locked = bool(on)
        CFG.setdefault('window', {})['locked'] = self.locked
        if hasattr(self, 'act_lock'):
            self.act_lock.setChecked(self.locked)
        save_config(CFG)

    # ---------- 开机自启 ----------
    _RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
    _APP_NAME = 'YukinoDesktopPet'

    def is_autostart(self):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self._RUN_KEY) as k:
                winreg.QueryValueEx(k, self._APP_NAME)
                return True
        except Exception:
            return False

    def set_autostart(self, on):
        try:
            import winreg, sys
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self._RUN_KEY, 0,
                                winreg.KEY_SET_VALUE) as k:
                if on:
                    exe = sys.executable
                    script = os.path.join(ROOT, 'main.py')
                    cmd = f'"{exe}" "{script}"'
                    # 无窗口 pythonw
                    exe_w = exe.replace('python.exe', 'pythonw.exe')
                    if os.path.exists(exe_w):
                        cmd = f'"{exe_w}" "{script}"'
                    winreg.SetValueEx(k, self._APP_NAME, 0, winreg.REG_SZ, cmd)
                else:
                    try:
                        winreg.DeleteValue(k, self._APP_NAME)
                    except FileNotFoundError:
                        pass
            if hasattr(self, 'act_autostart'):
                self.act_autostart.setChecked(bool(on))
            CFG.setdefault('app', {})['autostart'] = bool(on)
            save_config(CFG)
            return True
        except Exception as e:
            logger.error(f'设置开机自启失败: {e}')
            return False

    def open_settings(self):
        dlg = SettingsDialog(self)
        dlg.exec_()

    def _init_animations(self):
        anim = get('animation', {})
        self._fps = get('animation.default_fps', 30)
        # 优先用加密 .pak；缺失或未配置密钥时回退明文 assets/gifs（开发期）
        for state in anim:
            if state in ('default_fps', 'peek') or not isinstance(anim[state], str):
                continue
            gif_path, _ = asset_loader.load_animation(state)
            if not gif_path:
                fname = anim[state]
                cand = os.path.join(ROOT, 'assets', 'gifs', fname)
                if os.path.exists(cand):
                    gif_path = cand
            if gif_path and os.path.exists(gif_path):
                mv = QMovie(gif_path)
                mv.setSpeed(int(self._fps / 30 * 100))
                self.movies[state] = mv
                logger.info(f'加载动画 {state}')
            else:
                logger.warning(f'动画缺失 {state}')

    def _set_state(self, state):
        if state not in self.movies:
            state = 'idle' if 'idle' in self.movies else (
                list(self.movies)[0] if self.movies else None)
        if not state:
            return
        self.pet_label.setMovie(self.movies[state])
        self.movies[state].start()
        self.current_state = state

    def on_send(self):
        text = self.input.toPlainText().strip()
        if not text or (self.worker and self.worker.isRunning()):
            return
        self.input.clear()
        self.reply_label.setText('（思考中…）')
        self.reply_label.show()
        self._set_state('thinking')
        self.worker = ChatWorker(self.core, text, self)
        self.worker.done.connect(self.on_done)
        self.worker.start()

    def on_done(self, emotion, spoken, wav):
        self.reply_label.setText(spoken)
        self.reply_label.show()
        self._set_state(emotion_to_state(emotion, 'talking') if emotion else 'talking')
        if wav:
            self._play_wav(wav)
            QTimer.singleShot(4000, lambda: self._set_state('idle'))
        else:
            QTimer.singleShot(2500, lambda: self._set_state('idle'))

    def _play_wav(self, data):
        try:
            if self.tmp_wav and os.path.exists(self.tmp_wav):
                os.remove(self.tmp_wav)
            fd, self.tmp_wav = tempfile.mkstemp(suffix='.wav')
            os.write(fd, data)
            os.close(fd)
            self.sound.setSource(QUrl.fromLocalFile(self.tmp_wav))
            self.sound.play()
        except Exception as e:
            logger.error(f'播放语音失败: {e}')

    # ---- 拖拽 / 回车 ----
    def eventFilter(self, obj, ev):
        if obj is getattr(self, 'input', None) and ev.type() == QEvent.KeyPress:
            if ev.key() in (Qt.Key_Return, Qt.Key_Enter) and not (ev.modifiers() & Qt.ShiftModifier):
                self.on_send()
                return True
        return super().eventFilter(obj, ev)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            if self._near_bottom_right(e.pos()) and not self.locked:
                self._resizing = True
                self._resize_start = (e.globalPos(), self.geometry())
            elif not self.locked:
                self._resizing = False
                self.drag_pos = e.globalPos() - self.frameGeometry().topLeft()
            else:
                self._resizing = False
            e.accept()

    def mouseMoveEvent(self, e):
        if self._resizing and self._resize_start:
            g0, geom = self._resize_start
            dx = e.globalPos().x() - g0.x()
            dy = e.globalPos().y() - g0.y()
            w = max(120, geom.width() + dx)
            h = max(120, geom.height() + dy)
            self.resize(w, h)
            e.accept()
            return
        if e.buttons() == Qt.LeftButton and not self.locked:
            self.move(e.globalPos() - self.drag_pos)
            e.accept()
            return
        # 光标提示
        if self._near_bottom_right(e.pos()):
            self.setCursor(Qt.SizeFDiagCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    def mouseReleaseEvent(self, e):
        if self._resizing:
            self._resizing = False
            self._resize_start = None
            CFG.setdefault('window', {})['pet_size'] = self.width()
            save_config(CFG)
            e.accept()

    def _near_bottom_right(self, pos):
        e = self.EDGE
        return pos.x() >= self.width() - e and pos.y() >= self.height() - e

    def mouseDoubleClickEvent(self, e):
        self.chat_widget.setVisible(not self.chat_widget.isVisible())
        e.accept()


def run_app():
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)  # 关窗口不退出，靠托盘常驻
    try:
        asset_loader.purge_leftover()  # 清上次异常退出的临时 gif
    except Exception:
        pass
    ic = res_path('assets', 'tray.ico')
    if os.path.exists(ic):
        app.setWindowIcon(QIcon(ic))
    # 单实例：已有实例在跑就不再开第二个
    from PyQt5.QtCore import QSharedMemory
    global _SINGLE
    _SINGLE = QSharedMemory('YukinoDesktopPetSingleInstance')
    if _SINGLE.attach():
        _SINGLE.detach()
    if not _SINGLE.create(1):
        logger.warning('已有一个雪乃桌宠在运行，退出本次启动。')
        return
    w = PetWindow()
    w.show()
    logger.info('雪乃桌宠已启动；托盘图标单击显示/隐藏，右键菜单设置。')
    # 退出时清理临时解密出来的 gif，避免残留
    try:
        app.aboutToQuit.connect(asset_loader.cleanup)
    except Exception:
        pass
    app.exec_()
    try:
        asset_loader.cleanup()
    except Exception:
        pass


if __name__ == '__main__':
    run_app()
