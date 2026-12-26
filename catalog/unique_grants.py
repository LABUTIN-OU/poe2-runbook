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
Naoma»), а базу берёт, когда её не знает таблица Exiled Exchange 2 (новые в версии игры), cells: {английское имя: ячейки
оберегов — только числа (cells_of)}, rules: {английское имя: [строки карточки без чисел]} (rules_of)}. Порядок умений —
как в карточке.

Ячейки оберегов (работа «Флаконы и обереги», задание 2, дополнение 1): в таблицах игры свойств уникальных с ячейками нет
связи «уникальный — его свойства», поэтому числа — тоже из карточек: «Has (1—3) Charm Slots» (неявное свойство каждого
уникального пояса), «Has +2 Charm Slots» (свои ячейки предмета, «Цацконосец»), «+(1—3) Charm Slots» (ячейки героя,
«Прагматизм»).

Строки без чисел — правила предмета: ключевой узел дерева («Giant's Blood» у «Древохватов») или что с ним можно и
нельзя («You can wield Two-Handed Axes, Maces and Swords in one hand» у «Несущего дождь»). По ним сборщик узнаёт
уникальные, которые меняют правило рук (build.add_unique_hands)."""
import json
import re
import sys
from pathlib import Path

RE_GRANT = re.compile(r'^Grants Skill: (?:Level (\d+) )?(.+?)\s*$')
# строка ячеек оберегов карточки: «Has (1—3) Charm Slots», «Has +2 Charm Slots», «+(1—3) Charm Slots», «+1 Charm Slot»
RE_CELLS = re.compile(r'^(Has )?(\+)?(?:\((\d+)\s*[—–-]\s*(\d+)\)|(\d+)) Charm Slots?\s*$')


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


def cells_of(card):
    """Ячейки оберегов одной английской карточки — только числа: {implicit — неявное свойство («Has (1—3) Charm Slots»,
    у каждого уникального пояса), local — свои ячейки предмета («Has +2 Charm Slots»), global — ячейки героя
    («+(1—3) Charm Slots»): [от, до]; top — верх: сумма верхних чисел}. Строк о ячейках нет — None."""
    texts = [x[0] if isinstance(x, (list, tuple)) and x else x for x in card.get('implicit') or ()]
    texts += list(card.get('lines') or ())
    out = {}
    for text in texts:
        m = RE_CELLS.match(text if isinstance(text, str) else '')
        if not m:
            continue
        lo, hi = (int(m.group(3)), int(m.group(4))) if m.group(3) else (int(m.group(5)), int(m.group(5)))
        kind = ('local' if m.group(2) else 'implicit') if m.group(1) else 'global'
        if kind not in out:
            out[kind] = [lo, hi]
    if not out:
        return None
    out['top'] = sum(v[1] for v in out.values())
    return out


def rules_of(card):
    """Строки одной английской карточки без чисел — правила предмета, как их пишет карточка; строки умений — не здесь
    (grants_of)."""
    texts = [x[0] if isinstance(x, (list, tuple)) and x else x for x in card.get('implicit') or ()]
    texts += list(card.get('lines') or ())
    out = []
    for text in texts:
        line = ' '.join(text.split()) if isinstance(text, str) else ''
        if line and not RE_GRANT.match(line) and not any(c.isdigit() for c in line) and line not in out:
            out.append(line)
    return out


def digest(cards_file):
    """Выжимка из файла карточек раздела (poe2db.json: {read, address, langs: {en: [карточка]}})."""
    data = json.loads(Path(cards_file).read_text(encoding='utf-8'))
    grants, cards, cells, rules = {}, {}, {}, {}
    for card in (data.get('langs') or {}).get('en') or ():
        if not card.get('name'):
            continue
        cards.setdefault(card['name'], {'base': card.get('base') or None, 'art': card.get('art') or None})
        got = grants_of(card)
        if got:
            grants.setdefault(card['name'], got)
        own = cells_of(card)
        if own:
            cells.setdefault(card['name'], own)
        said = rules_of(card)
        if said:
            rules.setdefault(card['name'], said)
    return {'read': data.get('read'), 'address': data.get('address'), 'grants': {k: grants[k] for k in sorted(grants)},
            'cards': {k: cards[k] for k in sorted(cards)}, 'cells': {k: cells[k] for k in sorted(cells)},
            'rules': {k: rules[k] for k in sorted(rules)}}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print(__doc__)
        return 2
    out = digest(argv[0])
    Path(argv[1]).write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('уникальных с умениями: %d, умений: %d; с ячейками оберегов: %d; со строками без чисел: %d' % (
        len(out['grants']), sum(len(v) for v in out['grants'].values()), len(out['cells']), len(out['rules'])))
    return 0


if __name__ == '__main__':
    sys.exit(main())
