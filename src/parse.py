"""解析模型输出 -> (情绪短语, 台词)。稳健处理各种不规范输出。"""
import re

RE_EMO = re.compile(r'^(?:情绪标签\s*[：:]\s*)?【(.+?)】\s*$')
RE_ANS = re.compile(r'^(?:回答\s*[：:]\s*)(.*)$')


def parse_reply(text):
    raw = text.strip()
    # 去掉可能的 markdown 粗体/引号
    raw = raw.replace('**', '').replace('「', '【').replace('」', '】')

    lines = [l.strip() for l in raw.splitlines() if l.strip()]

    emotion = ''
    spoken_parts = []
    for line in lines:
        m = RE_EMO.match(line)
        if m and not emotion:
            emotion = m.group(1).strip()
            continue
        m2 = RE_ANS.match(line)
        if m2:
            spoken_parts.append(m2.group(1).strip())
            continue
        spoken_parts.append(line)

    # 兜底：第一个字是「情」但没有【】的畸形输出，如「情平静淡然 台词…」
    if not emotion and lines:
        first = lines[0]
        if first.startswith('情'):
            rest = first[1:]
            # 情绪短语一般 2~8 字，后面接空格或直接台词
            m3 = re.match(r'^([\u4e00-\u9fa5]{2,8})(?:\s+|$)(.*)$', rest)
            if m3:
                emotion = m3.group(1)
                if m3.group(2):
                    spoken_parts = [m3.group(2)] + spoken_parts[1:]
                else:
                    spoken_parts = spoken_parts[1:]

    spoken = ' '.join(p for p in spoken_parts if p).strip()
    if not spoken:
        spoken = raw
    # 清理台词前缀残留
    spoken = re.sub(r'^回答\s*[：:]\s*', '', spoken).strip()
    return emotion, spoken


EMOTION_MAP = [
    (('睡', '困', '打盹', '倦', '迷糊'), 'sleepy'),
    (('怒', '生气', '抓狂', '不耐烦', '责备', '冷眼', '白眼', '哼'), 'angry'),
    (('笑', '扬', '喜', '柔', '温', '害羞', '红', '心', '释然', '松'), 'love'),
    (('惊', '睁眸', '难以置信', '诧异'), 'peek'),
    (('疑惑', '侧头', '歪头', '不解', '审视', '挑眉', '凝'), 'thinking'),
    (('失落', '垂眸', '沮丧', '寂寞', '无力', '哽咽', '叹'), 'idle'),
]


def emotion_to_state(emotion, fallback='talking'):
    for keys, state in EMOTION_MAP:
        if any(k in emotion for k in keys):
            return state
    return fallback
