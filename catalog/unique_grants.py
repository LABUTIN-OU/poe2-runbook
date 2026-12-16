# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Какие умения даёт уникальный предмет — выжимка карточек poe2db, которые раздел сайта «Уникальные предметы» уже
прочёл (work/site/src/uniques/poe2db.json, work/site/tools/uniques/fetch.py): строки «Grants Skill: [Level N] <умение>»
английских карточек. В таблицах самой игры связи «уникальный предмет — его умение» нет (свойства уникальных вроде
UniqueGrantsHeartOfIce1 несут только dummy_stat_display_nothing), поэтому источник — карточки.

Запуск (ничего не скачивает):
    python -I -X utf8 catalog/unique_grants.py <poe2db.json раздела> <файл выжимки>
Файл выжимки кладут в папку источников каталога (catalog/sources/<версия>/uniques-grants.json) и пишут о нём строку в
SOURCE.txt; сборщик (build.add_unique_grants) дописывает умения к уникальным каталога: uniques[имя].grants.

Выжимка: {read — когда прочтены карточки, address — откуда, grants: {английское имя уникального: [{skill — английское
имя умения, level — уровень, если карточка его пишет (своё умение предмета: «Level 7 Raise Husk»), иначе None — умение
базы, его уровень по уровню предмета}]}, cards: {английское имя: {base — база по карточке, art — рисунок}} — у всех
карточек: по рисунку сборщик узнаёт уникальный, которого poe2db зовёт иначе, чем игра («Vow of Noama» — в игре «Vow of
Naoma»), а базу берёт, когда её не знает таблица Exiled Exchange 2 (новые в версии игры)}. Порядок умений — как в
карточке."""
import json
import re
import sys
from pathlib import Path

RE_GRANT = re.compile(r'^Grants Skill: (?:Level (\d+) )?(.+?)\s*$')


def grants_of(card):
    """Умения одной английской карточки: [{skill, level}] — из строк собственных свойств (implicit: [текст, страница
    умения]) и обычных строк; одно умение — один раз."""
    out, seen = [], set()
    texts = [x[0] if isinstance(x, (list, tuple)) and x else x for x in card.get('implicit') or ()]
    texts += list(card.get('lines') or ())
    for text in texts:
        m = RE_GRANT.match(text if isinstance(text, str) else '')
        if m and m.group(2) not in seen:
            seen.add(m.group(2))
            out.append({'skill': m.group(2), 'level': int(m.group(1)) if m.group(1) else None})
    return out


def digest(cards_file):
    """Выжимка из файла карточек раздела (poe2db.json: {read, address, langs: {en: [карточка]}})."""
    data = json.loads(Path(cards_file).read_text(encoding='utf-8'))
    grants, cards = {}, {}
    for card in (data.get('langs') or {}).get('en') or ():
        if not card.get('name'):
            continue
        cards.setdefault(card['name'], {'base': card.get('base') or None, 'art': card.get('art') or None})
        got = grants_of(card)
        if got:
            grants.setdefault(card['name'], got)
    return {'read': data.get('read'), 'address': data.get('address'), 'grants': {k: grants[k] for k in sorted(grants)},
            'cards': {k: cards[k] for k in sorted(cards)}}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print(__doc__)
        return 2
    out = digest(argv[0])
    Path(argv[1]).write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('уникальных с умениями: %d, умений: %d' % (len(out['grants']), sum(len(v) for v in out['grants'].values())))
    return 0


if __name__ == '__main__':
    sys.exit(main())
