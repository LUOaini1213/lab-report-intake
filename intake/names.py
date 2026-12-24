"""项目名对照：单子上的各种叫法，对应到词表里的一个标准项目。"""
import json
import pathlib
import re
from functools import lru_cache

from .parse import clean

ITEMS = json.loads((pathlib.Path(__file__).parent / 'items.json').read_text(encoding='utf-8'))
BY_CODE = {i['code']: i for i in ITEMS}
# 同一个叫法要看单位才知道是哪一项
BY_UNIT = {'红细胞分布宽度': {'%': 'RDW-CV', 'fL': 'RDW-SD'}, 'RDW': {'%': 'RDW-CV', 'fL': 'RDW-SD'}}
for zh, code in [('中性粒细胞', 'NEUT'), ('淋巴细胞', 'LYMPH'), ('单核细胞', 'MONO'), ('嗜酸性粒细胞', 'EO'), ('嗜碱性粒细胞', 'BASO'),
                 ('嗜酸粒细胞', 'EO'), ('嗜碱粒细胞', 'BASO')]:
    for word in (zh, code):
        BY_UNIT[word] = {'%': code + '%', '10^9/L': code + '#'}


def key(text):
    """比对用的写法：去掉空格和修饰符，英文大写，O 和 0、I 和 1 和 L 不区分（识别时常混）。"""
    s = clean(text).upper().replace('Γ', 'γ')
    s = re.sub(r'[\s()\[\]{}:;,.*★☆▲△◆●·、"\']', '', s).replace('—', '-').replace('–', '-')
    return s.translate(str.maketrans({'0': 'O', '1': 'L', 'I': 'L', '|': 'L', '=': '#'}))


ALIAS = {}
for _i in ITEMS:
    for _a in _i['aliases'] + _i['abbrs']:
        ALIAS[key(_a)] = _i['code']
UNIT_ALIAS = {key(k): v for k, v in BY_UNIT.items() if key(k) not in ALIAS}
_LONGEST = sorted(ALIAS, key=len, reverse=True)


def _near(a, b):
    """两个词是不是只差一个字（多一个、少一个、换一个）。"""
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    if len(a) > len(b):
        a, b = b, a
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), len(a))
    return a[i:] == b[i + 1:]


@lru_cache(maxsize=4096)
def look_up(text):
    """返回 (代号, 'exact' 或 'close' 或 'conflict') 或 (None, None)。不看单位。"""
    k = key(text)
    if not k:
        return None, None
    if k in ALIAS:
        return ALIAS[k], 'exact'
    # 中文名和英文缩写连在一起：拆成两半，各自都要认得
    pairs = {(ALIAS[k[:i]], ALIAS[k[i:]]) for i in range(1, len(k)) if k[:i] in ALIAS and k[i:] in ALIAS}
    same = {a for a, b in pairs if a == b}
    if len(same) == 1:
        return same.pop(), 'exact'
    if pairs:
        return sorted(pairs)[0][0], 'conflict'
    # 一半认得、另一半不认得，或者只差一个字：给个候选，但没把握
    half = {ALIAS[a] for a in _LONGEST if len(a) >= 3 and (k.startswith(a) or k.endswith(a))}
    best = next((ALIAS[a] for a in _LONGEST if len(a) >= 3 and (k.startswith(a) or k.endswith(a))), None)
    if best and len(half) <= 2:
        return best, 'close'
    if len(k) >= 4:
        near = {ALIAS[a] for a in _LONGEST if len(a) >= 4 and _near(a, k)}
        if len(near) == 1:
            return near.pop(), 'close'
    return None, None


def resolve(texts, unit):
    """一行里和名字有关的几段文字（中文名、缩写……）合起来定是哪一项。返回 (代号, 是否有把握, 说明)。"""
    found = []
    for t in texts:
        k = key(t)
        if k in UNIT_ALIAS:
            code = UNIT_ALIAS[k].get(unit)
            found.append((code, 'exact' if code else None))
        else:
            found.append(look_up(t))
    if len(texts) > 1:
        found.append(look_up(''.join(texts)))
    exact = {c for c, how in found if how == 'exact'}
    close = {c for c, how in found if how == 'close'}
    if any(how == 'conflict' for _, how in found) or len(exact) > 1:
        return sorted(exact | {c for c, _ in found if c})[0], False, 'conflict'
    leftover = any(how is None and len(re.findall('[一-鿿]', t)) >= 2 for t, (_, how) in zip(texts, found))
    if exact and leftover:  # 名字里还有几个不认识的汉字，可能是另一个项目（白蛋白 和 白蛋白/肌酐）
        return exact.pop(), False, 'close'
    if exact:
        code = exact.pop()
        # 有一段像别的项目：两种说法打架，交给人
        return (code, True, '') if not (close - {code}) else (code, False, 'conflict')
    if len(close) == 1:
        return close.pop(), False, 'close'
    return None, False, 'unknown'


def starts_with_name(text):
    """这段文字开头是不是某个项目名；是就返回名字占了几个字，不是返回 0。"""
    s = clean(text)
    for n in range(len(s), 1, -1):
        if key(s[:n]) in ALIAS and not (s[n:n + 1].isalpha() and s[n - 1].isascii() and s[n].isascii()):
            return n
    return 0
