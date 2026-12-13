# -*- coding: utf-8 -*-
"""Таблица вики → файлы раздела «Уникальные предметы»: wiki-uniques-<дата>.txt и wiki-bases-<дата>.txt.
Ничего не качает: читает ответы вики, сохранённые как есть.

    python -I -X utf8 work/site/tools/uniques/wiki.py <проект> <дата> <ответ.json> [<ответ.json> …]

Скриптам вики не отвечает, поэтому таблица читается в браузере приложения, а ответы сохраняются в файлы. Запросы
(Cargo, таблица items; по 500 строк, следующая страница — offset=500, 1000 …):
    …/w/api.php?action=cargoquery&format=json&tables=items&where=rarity_id="unique"&limit=500&offset=0&fields=name,
        class_id,base_item,base_item_id,drop_level,drop_enabled,is_drop_restricted,drop_text,release_version,
        removal_version,is_in_game
    …/w/api.php?action=cargoquery&format=json&tables=items&where=rarity_id="normal"&limit=500&offset=0&fields=name,
        class_id,metadata_id,drop_level,drop_enabled,is_drop_restricted,drop_text,release_version,removal_version,
        is_in_game
Ответы обоих запросов подаются вместе, в любом порядке: что уникальное, что белое — видно по полям строки. Ответ
можно сжать прямо на странице (так меньше нести): {"fields": [...], "rows": [[...]]} — те же поля по порядку; у белых —
{"bases": {"fields", "rows"}} с полными строками нужных баз (metadata_id можно без «Metadata/Items/»).

wiki-uniques — все уникальные: name|хвост пути базы (или ?класс:база, если вики пути не знает)|уровень|ограничен
источником|падает|версия|убран с|в игре|текст «откуда»; одинаковые строки вариантов одного предмета — один раз.
wiki-bases — белые предметы, на которых стоят уникальные и которых нет в каталоге игры (обереги, флаконы, плитки,
реликвии): хвост|падает|ограничен|уровень|название|текст. Падает ли белой база оружия, брони и украшений — в каталоге
(bases.json, поле drop), её здесь нет.
Текст «откуда» у вики хранится с разметкой: всплывающая карточка предмета (c-item-hoverbox__display) выбрасывается
целиком, от ссылки остаётся её текст, остальная разметка снимается. Чего разбор не понял, называется в конце."""
import html
import html.parser
import json
import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
SRC = ROOT / 'work' / 'site' / 'src' / 'uniques'
HEAD_U = ('# poe2wiki, таблица Cargo «items», rarity_id="unique" — ВСЕ уникальные предметы; прочитано {date} в браузере\n'
          '# приложения (скриптам вики не отвечает; запросы — в work/site/tools/uniques/wiki.py, файл пишет он же).\n'
          '# Одинаковые строки вариантов одного предмета записаны один раз.\n'
          '# name|base id (хвост) или ?класс:база|drop level|is drop restricted|drop enabled|release|removal|is in game|drop text\n')
HEAD_B = ('# poe2wiki, таблица Cargo «items», rarity_id="normal": белые предметы, на которых стоят уникальные и которых нет в\n'
          '# каталоге игры (обереги, флаконы, самоцветы, плитки, реликвии). Прочитано {date} в браузере приложения.\n'
          '# Падает ли белой база оружия, брони и украшений — в каталоге (catalog/data/<версия>/bases.json, поле drop).\n'
          '# base id (хвост)|drop enabled|is drop restricted|drop level|name|drop text\n')


class Text(html.parser.HTMLParser):
    """Текст разметки без всплывающих карточек предметов."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        cls = dict(attrs).get('class') or ''
        if self.skip or '__display' in cls:
            if tag not in ('br', 'img', 'hr', 'wbr'):
                self.skip += 1
        elif tag == 'br':
            self.out.append(' ')

    def handle_endtag(self, tag):
        if self.skip and tag not in ('br', 'img', 'hr', 'wbr'):
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def plain(value):
    """Текст поля вики: без разметки, ссылки — их текстом, пробелы схлопнуты. Вики отдаёт разметку экранированной
    (&lt;span …&gt;) — сначала она раскрывается; картинки-ссылки [[File:…]] выбрасываются, у [[страница|текст]] остаётся
    текст."""
    text = html.unescape(value or '')
    text = re.sub(r'\[\[(?:File|Image):[^\]]*\]\]', '', text, flags=re.I)
    text = re.sub(r'\[\[([^\]]*)\]\]', lambda m: m.group(1).split('|')[-1], text)
    text = re.sub(r"'{2,}", '', text)
    parser = Text()
    parser.feed(text)
    parser.close()
    return re.sub(r'\s+', ' ', ''.join(parser.out)).strip()


def rows_of(paths):
    """Строки ответов: ответ вики как есть ({"cargoquery": [{"title": {…}}]}) или сжатый на странице."""
    out = []
    for path in paths:
        answer = json.loads(Path(path).read_text(encoding='utf-8'))
        for item in answer.get('cargoquery') or []:
            out.append({k.replace(' ', '_'): (v if v is not None else '') for k, v in (item.get('title') or {}).items()})
        for part in (answer, answer.get('bases') or {}):
            if part.get('fields') and part.get('rows'):
                out.extend(dict(zip(part['fields'], row)) for row in part['rows'])
    return out


def flag(value):
    return '1' if str(value).strip().lower() in ('1', 'yes', 'true') else '0' if str(value).strip() != '' else ''


def main():
    date = sys.argv[2]
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', date):
        raise SystemExit('дата — ГГГГ-ММ-ДД (день, когда таблица прочитана)')
    rows = rows_of(sys.argv[3:])
    odd = []
    uniques = [r for r in rows if 'base_item_id' in r or 'base_item' in r]
    normal = [r for r in rows if 'metadata_id' in r]
    lines, seen = [], set()
    for r in uniques:
        tail = (r.get('base_item_id') or '').rsplit('/', 1)[-1]
        if not tail:
            tail = '?%s:%s' % (r.get('class_id') or '', plain(r.get('base_item')))
        text = plain(r.get('drop_text'))
        if re.search(r'[\[\]{}<>]', text):
            odd.append('%s: %s' % (r.get('name'), text[:120]))
        line = '|'.join([plain(r.get('name')), tail, str(r.get('drop_level') or '').strip(), flag(r.get('is_drop_restricted')),
                         flag(r.get('drop_enabled')), str(r.get('release_version') or '').strip(), str(r.get('removal_version') or '').strip(),
                         flag(r.get('is_in_game')), text])
        if line not in seen:
            seen.add(line)
            lines.append(line)
    lines.sort(key=lambda l: l.split('|', 1)[0].casefold())
    # базы вне каталога: те хвосты строк уникальных, которых нет в bases.json каталога
    cat = ROOT / 'catalog' / 'data'
    version = (cat / 'current.txt').read_text(encoding='utf-8').strip()
    known = {key.rsplit('/', 1)[-1] for key in json.loads((cat / version / 'bases.json').read_text(encoding='utf-8'))}
    wanted = {l.split('|', 2)[1] for l in lines} - known
    bases, have = [], set()
    for r in normal:
        tail = (r.get('metadata_id') or '').rsplit('/', 1)[-1]
        if tail not in wanted or tail in have:
            continue
        have.add(tail)
        bases.append('|'.join([tail, flag(r.get('drop_enabled')), flag(r.get('is_drop_restricted')), str(r.get('drop_level') or '').strip(),
                               plain(r.get('name')), plain(r.get('drop_text'))]))
    order = {t: n for n, t in enumerate(sorted(have))}
    bases.sort(key=lambda b: order[b.split('|', 1)[0]])
    if uniques:
        path = SRC / ('wiki-uniques-%s.txt' % date)
        path.write_text(HEAD_U.format(date=date) + '\n'.join(lines) + '\n', encoding='utf-8', newline='\n')
        print('уникальных строк в ответах %d, записано %d → %s' % (len(uniques), len(lines), path))
    if normal:
        path = SRC / ('wiki-bases-%s.txt' % date)
        path.write_text(HEAD_B.format(date=date) + '\n'.join(bases) + '\n', encoding='utf-8', newline='\n')
        lost = sorted(t for t in wanted - have if not t.startswith('?'))
        print('белых строк в ответах %d, баз вне каталога записано %d → %s%s' % (
            len(normal), len(bases), path, '; нет в ответах: ' + ', '.join(lost) if lost else ''))
    for line in odd:
        print('  ! разметка осталась: ' + line)


if __name__ == '__main__':
    main()
