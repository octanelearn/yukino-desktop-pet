"""聊天核心：Ollama HTTP（走 GGUF 自带 chat template）+ GPT-SoVITS HTTP，均不阻塞主线程。"""
import os
import json

import requests

from src.utils import ROOT, get, logger


def _read_token():
    """TTS 令牌：环境变量优先，其次 token 文件。"""
    env = os.environ.get('YUKINO_TTS_TOKEN', '').strip()
    if env:
        return env
    # 配置里可给 token_file（绝对路径，只读）
    tf = get('tts.token_file')
    if tf and os.path.exists(tf):
        try:
            return open(tf, encoding='utf-8').read().strip()
        except Exception as e:
            logger.error(f'读取 TTS 令牌失败: {e}')
    return ''


class ChatCore:
    def __init__(self):
        from src import asset_loader
        self.system = asset_loader.load_persona_text('system_prompt.txt').strip()
        if not self.system:
            sp = os.path.join(ROOT, get('llm.system_prompt_file'))
            if os.path.exists(sp):
                self.system = open(sp, encoding='utf-8').read().strip()
        self.base = get('llm.base_url')
        self.model = get('llm.model')
        self.tts_token = _read_token()
        # 运行时可覆盖（内置本地 TTS 子进程启动后由 ui 调用 set_tts_endpoint 指向它）
        self.tts_url_override = None
        self.tts_token_override = None
        self.history = []
        self._load_history()

    def set_tts_endpoint(self, url, token=None):
        """由本地 TTS 运行时子进程接管：指向它的端口与随机 token。"""
        self.tts_url_override = url
        if token is not None:
            self.tts_token_override = token
        logger.info(f'TTS 端点切换为本地运行时: {url}')

    def _load_history(self):
        if not get('chat.save_history', True):
            return
        p = os.path.join(ROOT, get('chat.history_file'))
        if os.path.exists(p):
            try:
                self.history = json.load(open(p, encoding='utf-8'))[-get('chat.max_history', 12) * 2:]
            except Exception as e:
                logger.error(f"读取历史失败: {e}")

    def _save_history(self):
        if not get('chat.save_history', True):
            return
        p = os.path.join(ROOT, get('chat.history_file'))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        json.dump(self.history, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)

    def clear_history(self):
        self.history.clear()
        self._save_history()

    def _build_messages(self):
        return [{'role': 'system', 'content': self.system}] + \
               [{'role': m['role'], 'content': m['content']} for m in self.history[-get('chat.max_history', 12) * 2:]]

    def ask_llm(self, user_text):
        """返回助手文本。两行格式由系统提示词约束。"""
        self.history.append({'role': 'user', 'content': user_text})
        payload = {
            'model': self.model,
            'stream': False,
            'messages': self._build_messages(),
            'options': {
                'temperature': get('llm.temperature', 0.7),
                'top_p': get('llm.top_p', 0.9),
                'num_ctx': get('llm.num_ctx', 4096),
            },
        }
        try:
            r = requests.post(self.base + '/api/chat', json=payload, timeout=300)
            r.raise_for_status()
            text = r.json()['message']['content'].strip()
        except Exception as e:
            logger.error(f"Ollama 调用失败: {e}")
            self.history.pop()
            return "【宕机】Ollama 没连上，先检查服务有没有启动。"
        self.history.append({'role': 'assistant', 'content': text})
        self._save_history()
        logger.info(f"LLM: {text[:80]}")
        return text

    def tts(self, text, tone=None):
        """返回 wav 字节；失败返回 None。"""
        if not getattr(self, 'tts_enabled', get('tts.enabled', True)):
            return None
        if tone is None:
            tone = get('tts.tone', 'strong')
        headers = {}
        token = self.tts_token_override if self.tts_token_override is not None else self.tts_token
        if token:
            headers['x-tts-token'] = token
        url = self.tts_url_override or get('tts.url')
        try:
            r = requests.post(url, json={'text': text, 'tone': tone},
                              headers=headers, timeout=120)
            r.raise_for_status()
            return r.content
        except Exception as e:
            logger.error(f"TTS 失败: {e}")
            return None
