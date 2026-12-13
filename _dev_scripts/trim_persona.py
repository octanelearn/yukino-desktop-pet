import os
root = os.path.dirname(os.path.abspath(__file__))
p = os.path.join(root, 'assets', 'persona', '雪乃人设.txt')
text = open(p, encoding='utf-8').read()
marker = '再强调一次：每次回复第一个字必须是「情」，整段只有两行，全部是中文。'
if marker in text:
    text = text.split(marker)[0] + marker
print('chars', len(text))
open(os.path.join(root, 'assets', 'persona', 'system_prompt.txt'), 'w', encoding='utf-8').write(text)
