# -*- coding: utf-8 -*-
"""Названия уникальных предметов, как их пишет игра, → src/uniques/game-names.json. Ничего не качает.

    python -I -X utf8 work/site/tools/uniques/names.py <проект>
    python -I -X utf8 work/site/tools/uniques/names.py <проект> <таблица Words на языках> [<таблицы игры>]

Без путей: Words на десяти языках — из источников каталога (catalog/sources/<версия каталога>/dat/Words.json.gz, его
кладёт catalog/dat_fetch.py; версия игры — поле patch), остальные таблицы — work/dat/<эта версия игры> (английские
таблицы клиента: Words, UniqueStashLayout, UniqueStashTypes). Можно дать и свои: файл того же вида или папку вида
<папка>/Words.json.gz и <папка>/lang/<Russian|German|…>/Words.json.gz (так кладёт work/dat/tools/steam_tables.mjs).
Английская Words обоих источников должна совпасть — иначе они от разных версий игры, и запись не делается.

Название, которое показывает игра, — столбец Text2 таблицы Words; Text — внутреннее слово (у 12 уникальных 1.0 оно
другое: «Kingsguard» показывается как «The Biting Gale»). В файл идут уникальные из списка игры (UniqueStashLayout —
вкладка уникальных в тайнике), те, что названы в таблице вики (плитки, реликвии в этот список не входят), и те, у кого есть
карточка poe2db (src/uniques/poe2db.json): в 1.0.1 начал падать Goldshaper, а в свой список игра его не внесла и таблица вики
старше, — у таких отметка card. Английское название → внутреннее слово, вкладка тайника и названия на языках клиента. Файл нужен data.py и check.py там, где
таблиц игры нет (открытый репозиторий)."""
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
SRC = ROOT / 'work' / 'site' / 'src' / 'uniques'
LANGS = {'ru': 'Russian', 'de': 'German', 'es': 'Spanish', 'fr': 'French', 'ja': 'Japanese', 'ko': 'Korean', 'pt': 'Portuguese', 'th': 'Thai', 'tr': 'Turkish'}


def table(path):
    return json.loads(gzip.open(path, 'rt', encoding='utf-8').read())


def localized(path):
    """(версия игры или None, строки [(Wordlist, Text, Text2 английский)], {язык: [Text2]}) из файла каталога (столбцы,
    Text2 по языкам) или из папки steam_tables.mjs (английская и lang/<язык>/)."""
    path = Path(path)
    if path.is_file():
        packed = table(path)
        cols = packed['columns']
        rows = list(zip(cols['Wordlist'], cols['Text'], cols['Text2']['en']))
        return packed.get('patch'), rows, {code: cols['Text2'][code] for code in LANGS}
    english = table(path / 'Words.json.gz')
    rows = [(w['Wordlist'], w['Text'], w['Text2']) for w in english]
    return None, rows, {code: [w['Text2'] for w in table(path / 'lang' / name / 'Words.json.gz')] for code, name in LANGS.items()}


def main():
    if len(sys.argv) > 2:
        source = Path(sys.argv[2])
    else:
        sources = ROOT / 'catalog' / 'sources'
        source = sources / (sources / 'current.txt').read_text(encoding='utf-8').strip() / 'dat' / 'Words.json.gz'
    version, rows, local = localized(source)
    dat = Path(sys.argv[3]) if len(sys.argv) > 3 else ROOT / 'work' / 'dat' / (version or '')
    if not version:
        version = dat.name
    words = table(dat / 'Words.json.gz')
    if [(a['Wordlist'], a['Text'], a['Text2']) for a in words] != rows:
        raise SystemExit('таблица Words из %s не та, что в %s: они от разных версий игры' % (source, dat))
    words = [{'Wordlist': w, 'Text': x, 'Text2': y} for w, x, y in rows]
    local = {code: [{'Text2': name} for name in names] for code, names in local.items()}
    stash_types = table(dat / 'UniqueStashTypes.json.gz')
    stash = {}
    for row in table(dat / 'UniqueStashLayout.json.gz'):
        stash.setdefault(row['WordsKey'], stash_types[row['UniqueStashTypesKey']]['Id'])
    wiki = sorted(SRC.glob('wiki-uniques-*.txt'))
    named = set()
    if wiki:
        for line in wiki[-1].read_text(encoding='utf-8').splitlines():
            if line.strip() and not line.startswith('#'):
                named.add(line.split('|', 1)[0])
    cards = SRC / 'poe2db.json'
    shown = {c['name'] for c in json.loads(cards.read_text(encoding='utf-8'))['langs']['en']} if cards.is_file() else set()
    out = {}
    for n, word in enumerate(words):
        listed = n in stash or word['Text'] in named or word['Text2'] in named
        if word['Wordlist'] != 6 or not (listed or word['Text2'] in shown):
            continue
        english = word['Text2']
        rec = out.setdefault(english, {'text': word['Text'], 'stash': stash.get(n, ''),
                                       'names': {code: local[code][n]['Text2'] for code in LANGS}})
        if n in stash and not rec['stash']:
            rec['stash'] = stash[n]
        if not listed:
            rec['card'] = True
    text = json.dumps({'about': 'Названия уникальных предметов, как их пишет игра (таблица Words, столбец Text2 — то, что видно в '
                                'клиенте; text — внутреннее слово), вкладка тайника (stash; пусто — предмета нет во вкладке '
                                'уникальных), card — предмета нет ни там, ни в вики, есть карточка poe2db, и названия на языках '
                                'клиента. Пишет work/site/tools/uniques/names.py; руками не править.',
                       'version': version, 'uniques': dict(sorted(out.items()))}, ensure_ascii=False, indent=1)
    (SRC / 'game-names.json').write_text(text, encoding='utf-8', newline='\n')
    print('уникальных %d (во вкладке тайника %d, только в вики %d, только на карточке poe2db %d); внутреннее слово другое у %d → %s' % (
        len(out), sum(1 for r in out.values() if r['stash']), sum(1 for r in out.values() if not r['stash'] and not r.get('card')),
        sum(1 for r in out.values() if r.get('card')),
        sum(1 for k, r in out.items() if r['text'] != k), SRC / 'game-names.json'))


if __name__ == '__main__':
    main()
