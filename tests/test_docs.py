"""文档和程序说的要一致；公开的文字里没有不该有的东西。"""
import pathlib
import re
import subprocess

from intake import roles

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_permission_table_matches_the_code():
    text = (ROOT / 'docs/permissions.md').read_text(encoding='utf-8')
    assert roles.table() in text
    for name, who in roles.ACTIONS.values():
        row = next(line for line in text.splitlines() if line.startswith(f'| {name} |'))
        assert [c.strip() == '能' for c in row.split('|')[2:5]] == [r in who for r in roles.ROLES]


def test_no_font_files_and_no_local_data():
    files = subprocess.run(['git', 'ls-files'], cwd=ROOT, capture_output=True, text=True, encoding='utf-8').stdout.splitlines()
    assert not [f for f in files if re.search(r'\.(ttf|ttc|otf|sqlite3|key)$', f)]
    assert not [f for f in files if f.startswith(('local_data/', '_work/'))]


def test_plain_words_in_the_readme():
    """说明写给外行看：不用箭头代替文字，英文缩写要有中文解释。"""
    text = (ROOT / 'README.md').read_text(encoding='utf-8')
    chinese = re.sub('<!--.*?-->', '', text.split('## English summary')[0])
    assert not re.findall('[→⇒➜]', chinese)
    assert 'OCR' not in chinese
    for short in ('FHIR', 'HAPI', 'SQLite', 'Ollama'):
        first = chinese.index(short)
        assert re.search('[一-鿿]{4}', chinese[max(0, first - 20):first + 40]), short     # 旁边要有中文说明
