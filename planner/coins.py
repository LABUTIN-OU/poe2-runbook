# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Монеты Просперо Убийцы (Assassin) — место плана (работа «Монеты Просперо», 2026-12-19; макет принят автором: «Да,
строить»).

Узел восхождения Убийцы «Клинок Просперо (Prospero's Blade)» даёт две ячейки для монет (правило каталога coinCells —
catalog/extra/game.json, с источником). Монета — волшебная, всегда осквернённая: один префикс (обычный стат) и один
суффикс — уменьшенная копия узла другого восхождения; имя монеты в игре — имя её суффикса («Prospero's Coin - Harmony
Within»), одно имя бывает у разных свойств («Шедевр кузнеца»: броня, уклонение или энергощит нательного доспеха).

  Место    — «Монеты» (класс игры AssassinCoin), как «Обереги»: место с ячейками, его не заводят. Есть у плана, в версии
             восхождения которого есть узел (wanted), или у которого есть цели-монеты (проверка скажет, что без узла их не
             надеть). Ячеек 2 (правило каталога); открыты с шага, к концу которого план берёт узел (ascendancy.first_at), у
             героя — когда узел взят по журналу.
  Память   — «coins/<N>» (cell_key), по монете на ячейку, как обереги («charms/<N>»): копия предмета и «Надеть».
  Цель     — монета по СУФФИКСУ: поле fam — ключ семейства каталога («…|suffix|…|40»), title — имя игры парой «Русское
             (English)» (title). Периоды и «не позже» — как у оберегов: цели периода носят вместе, каждая в своей ячейке.
  Мера     — список места (общий или свой: «Этапы» → «по слотам»), herostats.compare: префиксы и числа суффиксов — статы
             героя (у монеты нет «своих» чисел, как у самоцвета); строка без числа («Удары наносят урон по площади») мерой
             не взвешивается — её ведёт цель по суффиксу.

Здесь — чистые функции над каталогом, планом и памятью надетого; окно, «Надеть» и «Игра» — server.py."""
import itertools
import re

import i18n
from i18n import tr

ID = 'coins'                   # место плана (places): его свой список на этапе — slotStats[ID]
CLASS = 'AssassinCoin'         # класс предметов игры
CELL = ID + '/'                # память монеты: «coins/<N>»
NAME = 'Монеты'                # название места — слово клиента (класс игры «Монеты»); на другие языки — слой plan
NODE = 'AscendancyShadow1Notable5'      # «Клинок Просперо»: без правила каталога (данные 0.5) — этот узел
NODE_EN = "Prospero's Blade"      # имя узла в английском клиенте: пара «Клинок Просперо (Prospero's Blade)»
CELLS = 2
RE_PAIR = re.compile(r'^(?P<ru>.*?)\s*\((?P<en>[^()]*)\)\s*$')


def rule(cat):
    """Правило каталога: {class, node, name — имя узла в английском клиенте, cells} (rules.coinCells); без каталога — узел и
    число ячеек по умолчанию."""
    r = (((cat or {}).get('rules') or {}).get('coinCells')) or {}
    return {'class': r.get('class') or CLASS, 'node': r.get('node') or NODE, 'name': r.get('name') or NODE_EN,
            'cells': r.get('cells') if isinstance(r.get('cells'), int) and r['cells'] > 0 else CELLS}


def cell_key(n):
    """Память монеты в ячейке n (с 1)."""
    return '%s%d' % (CELL, n)


def cell_of(key):
    """Номер ячейки памяти монеты; не ячейка монеты — None."""
    if not isinstance(key, str) or not key.startswith(CELL):
        return None
    tail = key[len(CELL):]
    return int(tail) if tail.isdigit() and 1 <= int(tail) <= 9 else None


def worn_cells(worn):
    """Монеты в ячейках по памяти надетого: {N: запись} по номеру."""
    out = {}
    for key, entry in (worn or {}).items():
        n = cell_of(key)
        if n is not None and isinstance(entry, dict) and entry.get('item'):
            out[n] = entry
    return dict(sorted(out.items()))


def is_coin(item):
    """Предмет — монета Просперо (класс игры AssassinCoin)."""
    return isinstance(item, dict) and item.get('cls_id') == CLASS


def is_place(sid):
    return sid == ID


def is_goal(g):
    """Цель-монета: цель места «Монеты», не стат и не часть."""
    return isinstance(g, dict) and g.get('slot') == ID and not g.get('part') and not g.get('stat')


def fam_of(item):
    """Семейство суффикса монеты (ключ каталога) или None."""
    for m in (item or {}).get('mods') or ():
        if isinstance(m, dict) and m.get('gen') == 'suffix' and m.get('fam'):
            return m['fam']
    return None


def sides(cat, item):
    """Монета из простой копии (Ctrl+C) — со сторонами свойств, как у подробной. Сторон в такой копии нет, но у монеты всегда
    один префикс и один суффикс, и который суффикс, видно по строкам: его семейство на монете бывает только суффиксом.
    Суффикс из двух строк — одно свойство; строка, что бывает и той и другой стороной, — по порядку: суффикс игра пишет
    последним. Суффикса каталог не узнал — монета как была."""
    import itemcopy
    mods = [m for m in item.get('mods') or () if isinstance(m, dict) and m.get('kind') == 'explicit']
    for n in range(len(mods), 0, -1):
        for group in reversed(list(itertools.combinations(mods, n))):
            one = dict(group[0], gen='suffix', **{f: [x for m in group for x in m[f]] for f in itemcopy.LINE_FIELDS})
            if itemcopy.family_of(cat, item['lang'], one, item.get('tags') or []):
                rest = [m for m in mods if not any(m is x for x in group)]
                for m in rest if len(rest) == 1 else ():
                    m['gen'] = 'prefix'
                item['mods'] = [m for m in item['mods'] if not any(m is x for x in mods)] + rest + [one]
                return


def fits(goal, item):
    """Отвечает ли монета цели-монете: суффикс того же семейства (fam). Цель без fam («любая») — любая монета."""
    if not is_coin(item):
        return False
    want = (goal or {}).get('fam')
    if not want:
        return bool((goal or {}).get('any'))
    return fam_of(item) == want


# --- план -------------------------------------------------------------------------------------------------------------

def plan_node(plan, cat=None):
    """Берёт ли план узел ячеек монет в какой-нибудь версии восхождения."""
    node = rule(cat)['node']
    for ph in ((plan or {}).get('ascendancy') or {}).get('phases') or ():
        if isinstance(ph, dict) and any(isinstance(n, dict) and n.get('id') == node for n in ph.get('nodes') or ()):
            return True
    return False


def wanted(plan, cat=None):
    """Нужно ли плану место «Монеты»: в его восхождении есть узел ячеек, или у него есть цели-монеты."""
    return plan_node(plan, cat) or any(is_goal(g) for g in (plan or {}).get('goals') or ())


def open_at(plan, cat=None):
    """Шаг (номер), к концу которого план берёт узел ячеек; не берёт — None."""
    import ascendancy      # здесь: ascendancy -> core -> places -> coins
    try:
        return ascendancy.first_at(plan, rule(cat)['node'], each=ascendancy.points_each(cat))
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def plan_cells(plan, pos, cat=None):
    """Ячеек у плана на шаге pos: правило каталога, если к концу этого шага план узел берёт, иначе 0."""
    at = open_at(plan, cat)
    return rule(cat)['cells'] if at is not None and (pos or 0) >= at else 0


def hero_cells(taken, cat=None):
    """Ячеек у героя: правило каталога, если узел среди взятых по журналу (taken — id узлов восхождения), иначе 0."""
    return rule(cat)['cells'] if rule(cat)['node'] in set(taken or ()) else 0


def period_goals(plan, pos, steps_idx=None):
    """Цели-монеты периода, что на шаге pos в ходу (период — с какого шага монеты носят: use; позже начавшийся сменяет
    прежний): [цель] по порядку плана."""
    idx = steps_idx if steps_idx is not None else {s.get('id'): i for i, s in enumerate(plan.get('steps') or [])
                                                  if isinstance(s, dict)}
    mine = [g for g in plan.get('goals') or () if is_goal(g)]
    p = pos if isinstance(pos, int) else 0
    starts = sorted({idx[g['use']] if g.get('use') in idx else -1 for g in mine})
    live = [s for s in starts if s <= p]
    if not live:
        return []
    return [g for g in mine if (idx[g['use']] if g.get('use') in idx else -1) == live[-1]]


def periods(plan, steps_idx=None):
    """Периоды «Монет»: [(номер шага начала или -1, [цели])] по порядку."""
    idx = steps_idx if steps_idx is not None else {s.get('id'): i for i, s in enumerate(plan.get('steps') or [])
                                                  if isinstance(s, dict)}
    out = {}
    for g in plan.get('goals') or ():
        if is_goal(g):
            out.setdefault(idx[g['use']] if g.get('use') in idx else -1, []).append(g)
    return sorted(out.items())


def assign(goals, cells):
    """Какая монета в ячейке закрывает какую цель: {id цели: N} — наибольшее паросочетание, как у оберегов
    (flaskplaces.assign), по суффиксу (fits)."""
    import flaskplaces
    return flaskplaces.assign(goals, cells, fits)


# --- имена ------------------------------------------------------------------------------------------------------------

def family(cat, fam):
    """Семейство каталога по ключу или None (не монеты — None)."""
    f = ((cat or {}).get('mods') or {}).get(fam) if isinstance(fam, str) else None
    return f if isinstance(f, dict) and fam.endswith('|' + str(((cat or {}).get('coins') or {}).get('domain') or '40')) else None


def goal_family(cat, fam):
    """Семейство, которым цель-монета называет монету (поле fam цели): суффикс монет каталога — из тех, что предлагает
    выбор (options), — или None (префикс монеты, свойство не монеты, ключа в каталоге нет). Одно правило для записи цели
    со страницы (buildplan.check_goals) и для «Проверки» (buildcheck.coin_findings)."""
    f = family(cat, fam)
    return f if f and f.get('gen') == 'suffix' else None


def name(cat, fam, lang='ru'):
    """Имя монеты с этим суффиксом на языке lang — имя игры (часть coins каталога: dat/Mods), «- » снят; языка нет —
    английское; нет имени — None."""
    by = ((((cat or {}).get('coins') or {}).get('names') or {}).get(fam)) or {}
    if not by:
        f = family(cat, fam)
        en = ((f or {}).get('mods') or [{}])[0].get('name') if f else None
        en = re.sub(r'^\s*-\s*', '', en or '').strip()
        return en or None
    return by.get(lang) or by.get('en')


def title(cat, fam):
    """Название цели-монеты парой, как пишет план («Русское (English)»): русское имя и английское в скобках; одинаковы
    (русский клиент пишет английское) — одно английское."""
    ru, en = name(cat, fam, 'ru'), name(cat, fam, 'en')
    if not en:
        return ru or ''
    return en if not ru or ru == en else '%s (%s)' % (ru, en)


def title_parts(text):
    """«Чрезвычайная токсичность (Overwhelming Toxicity)» -> (русское, английское); без скобок — (текст, текст)."""
    m = RE_PAIR.match(text or '')
    return (m.group('ru'), m.group('en')) if m and m.group('ru') else (text or '', text or '')


def goal_now(cat, g):
    """Цель-монета словами этой версии игры: семейство суффикса — нынешнее (gamedata.family_now), название — как монету
    зовёт клиент теперь («Stone Skin» до 1.0.1 — «Каменная кожа (Stone Skin)»). Название, записанное своими словами,
    остаётся; менять нечего — та же цель."""
    import gamedata
    fam = gamedata.family_now(cat, g.get('fam'))
    if not goal_family(cat, fam):
        return g
    now = title(cat, fam) if title_parts(g.get('title'))[1] == name(cat, fam, 'en') else g.get('title')
    return g if (fam, now) == (g.get('fam'), g.get('title')) else dict(g, fam=fam, title=now)


def level(cat, fam):
    """С какого уровня предмета монета с этим суффиксом бывает вообще — уровень её первой ступени (у 18 суффиксов 1.0.0.5
    это 75–79: catalog/build.py, coin_families); нет семейства — None."""
    f = family(cat, fam)
    lv = [m.get('level') or 1 for m in (f or {}).get('mods') or ()]
    return min(lv) if lv else None


def lines(cat, fam, lang='ru'):
    """Строки свойства с числами всех ступеней словами клиента языка lang («8–10% увеличение силы накладываемого вами яда
    за каждую имеющуюся у вас тень»): [текст]. Фраза и места чисел в ней — itemstats.game_phrase: числа самого текста («раз
    в 6 секунд») уже стоят в ней. Число со знаком «+», если игра его так пишет (fmt семейства); отрицательное — фразой
    «меньше», если она есть. Строки без текста в данных — нет."""
    import gamedata
    import itemstats
    f = family(cat, fam)
    if not f:
        return []
    out = []
    for key, fmt in zip(f.get('lines') or (), f.get('fmt') or [None] * len(f.get('lines') or ())):
        nums = []
        for sid in key.split():
            k = f['stats'].index(sid) if sid in f['stats'] else None
            nums.append(None if k is None else gamedata.said_span(
                cat, sid, min(m['vals'][k][0] for m in f['mods']), max(m['vals'][k][1] for m in f['mods'])))
        told = [x for x in nums if x]
        got = itemstats.game_phrase(cat, key, lang, bool(told) and all(hi < 0 for _lo, hi in told), nums)
        if not got:
            continue
        phrase, spots, less = got
        says = {}
        for spot, num in zip(spots, nums):
            if not num or not isinstance(spot, int):
                continue                        # число сказано словами или не названо вовсе
            a, b = (abs(num[1]), abs(num[0])) if less else num
            says[spot] = ('%g' % a) if a == b else '%g–%g' % (a, b)
            if not less and a > 0 and str(fmt or '').startswith('+') and not phrase.lstrip().startswith('+'):
                says[spot] = '+' + says[spot]
        first, *rest = phrase.split('#')
        out.append(first + ''.join(says.get(n, '#') + piece for n, piece in enumerate(rest)))
    return out


def options(cat, lang='ru'):
    """Суффиксы монет для выбора цели (поле названия цели «Монеты»): [{fam, title — пара для плана, name — имя на языке
    страницы, level — с какого уровня предмета бывает (1 — с любого)}] по имени. Одно имя у разных свойств — разные строки
    (цель хранит семейство)."""
    co = (cat or {}).get('coins') or {}
    dom = str(co.get('domain') or '40')
    out = []
    for fam, f in ((cat or {}).get('mods') or {}).items():
        if not fam.endswith('|' + dom) or f.get('gen') != 'suffix':
            continue
        nm = name(cat, fam, lang)
        if not nm:
            continue
        out.append({'fam': fam, 'title': title(cat, fam), 'name': nm, 'level': level(cat, fam) or 1})
    out.sort(key=lambda r: (r['name'].lower(), r['fam']))
    return out


def strip(at_plan):
    """Билд на шаге без места «Монеты» и его списка — для того, что монет не знает («Крафт»: монета осквернена, изменить её
    нельзя). Надетые монеты — по-прежнему вещи героя (coinCells: herostats.hero_keys), как у окна сравнения. Сам билд не
    меняется."""
    if not isinstance(at_plan, dict) or not any(isinstance(s, dict) and s.get('id') == ID for s in at_plan.get('slots') or ()):
        return at_plan
    out = dict(at_plan, coinCells=True)
    out['slots'] = [s for s in at_plan.get('slots') or [] if not (isinstance(s, dict) and s.get('id') == ID)]
    if isinstance(at_plan.get('keys'), dict):
        out['keys'] = {k: v for k, v in at_plan['keys'].items() if k != ID}
    if isinstance(at_plan.get('lists'), dict):
        out['lists'] = {k: v for k, v in at_plan['lists'].items() if k != ID}
    return out
