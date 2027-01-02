# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Направления свойств игры — у каких герою лучше меньшее число («#% уменьшение используемого количества зарядов флакона»).

Запись — catalog/extra/stat-ways.json, по коду свойства игры:
  less — «меньше — лучше»: {код: что становится меньше на пользу герою};
  more — «больше — лучше»: коды свойств, чью строку прочитали; минус у такого свойства — цена («длительность яда на 20% меньше»);
  why  — почему в more то, что с виду наоборот или зависит от билда: {код: причина}.
Направление — по смыслу строки игры, а не по знаку числа, поэтому считать его нечему: новое свойство читает человек. Сборщик
(catalog/build.py) кладёт less в часть stats каталога (lessBetter), программа по нему держит число размером уменьшения
(planner/gamedata.less_better, turn). Свойство без записи называют сборщик, отчёт о новой версии (catalog/refresh.py) и проверка
(catalog/check_game.py) — молчаливого «больше — лучше» нет (lost)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'planner'))
import gamedata  # noqa: E402

FILE = 'stat-ways.json'


def read(folder=None):
    """Запись направлений из папки folder (catalog/extra): {less, more, why}; файла нет или он битый — {}."""
    try:
        got = json.loads((Path(folder or HERE / 'extra') / FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def lost(cat, ways):
    """Чего в направлениях (ways — read) не хватает каталогу cat (gamedata.load или сборщика) — словами: [текст] по коду
    свойства. Свойство строк аффиксов (gamedata.affix_lines), которого нет ни в less, ни в more: его строку никто не прочитал,
    и программа считает «больше — лучше», — со строкой игры и числами, как их держит игра. И «меньше — лучше» у множителя
    («#% less …», gamedata.is_more): числа свойства программа складывает, а уменьшения перемножаются — считать их она не умеет."""
    if not cat:
        return []
    less, more = set((ways or {}).get('less') or ()), set((ways or {}).get('more') or ())
    lines, spans = {}, {}
    for key, ids in gamedata.affix_lines(cat).items():
        for gid in ids:
            lines.setdefault(gid, key)
    none = {gid for gid in lines if gid not in less and gid not in more}
    rows = [(s, v) for fam in (cat.get('mods') or {}).values() for m in fam.get('mods') or ()
            for s, v in zip(fam.get('stats') or (), m.get('vals') or ())]
    rows += [(x[0], x[1:]) for page in ((cat.get('craft') or {}).get('pages') or {}).values()
             for m in (page or {}).get('desecrated') or () if not m.get('rad') for x in m.get('st') or ()]
    for gid, v in rows:
        if gid in none and len(v) == 2 and all(isinstance(x, (int, float)) for x in v):
            a, b = spans.get(gid) or v
            spans[gid] = (min(a, v[0]), max(b, v[1]))
    out = []
    for gid in sorted(none):
        nums = ' (числа от %g до %g)' % spans[gid] if gid in spans else ''
        out.append('%s — «%s»%s: нет направления' % (gid, gamedata.line_text(cat, lines[gid], 'en'), nums))
    out += ['%s — «%s»: «меньше — лучше» у множителя программа не считает' % (gid, gamedata.line_text(cat, lines[gid], 'en'))
            for gid in sorted(less & set(lines)) if gamedata.is_more(gid)]
    return out
