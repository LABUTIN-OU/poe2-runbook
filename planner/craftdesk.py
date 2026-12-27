# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Режим «Крафт» (адрес /craft) и строка о крафте в окне сравнения скопированного предмета.

Цель крафта — лучше надетого. Число автора плана со сроком — тревога «Игры», здесь его нет вовсе; планка — надетый
предмет (herostats.compare — одна мера на всё); потолок — лучшее, что слот держит на этом уровне предмета: им меряют запас.

Что важно — говорит билд: статы этапа по порядку, редкий стат слота первым (herostats). Как крафтить — общее, из таблиц
игры (craftplan: веса и шансы, правила валюты catalog/extra/craft.json). Какой ответ дать о предмете, решает ядро
(craftcore: одна мера, порядок важности 1–2–3, планка, места, шаги); здесь — слова, строки страницы и «Нужды».

Нужда — стат с пределом ниже предела: её закрывают наверняка — руна в гнездо, сущность на синий, руна на место руны,
новый предмет с сущностью; надёжного способа нет — так и сказано. «Слоты» и ответ надетому считают героем после этих
средств (мир after_core). Рост — всё остальное: шаг предлагается предмету, который того стоит, инструментом его класса;
предмет в работе не «готов», пока на свободное место может лечь полезная строка.

Шесть мест предмета: нужное, мусор (ничего не даёт билду), свободно, «не оценено» (строку мера не знает — мусором её не
зовут). Чего программа не знает и не пишет: что лежит у игрока, сколько баз падает за час, веса вариантов очернения
(допущение craft.json); веса свойств — оценка poe2db. Тексты программы — tr, названия игры — на языке страницы.
"""
import bisect
import contextlib
import copy
import hashlib
import json
import math
import re
import threading

import basepick
import coins
import craftcore
import craftplan
import gamedata
import hands
import heromodel
import herostats
import i18n
import itemcopy
import itemstats
import jewelradius
import jewels
import limits as steplimits
import sockets
import weapondmg
from i18n import tr

SIDES = ('P', 'S')
ATTRS = ('str', 'dex', 'int')   # атрибуты: на них держатся требования надетого и камней — мусором их не называют
EPS = 1e-9
# ступень синей сферы (задание 25, слова автора 04.12): старшая из падающих герою ступеней — дорогая, остальные — дешёвые;
# на ступень выше — только если она сокращает попытки на удачу (1 / шанс) не меньше чем на GRADE_SAVES и не меньше чем на
# долю GRADE_CUT; дорогой ещё нужен шанс от DEAR_FLOOR (число автора: «если порог может быть фиксирован, то пусть будет 20»)
GRADE_SAVES = 1.0
GRADE_CUT = 0.25
DEAR_FLOOR = 0.20
RAISED = 1.5            # правило игрока: голая база против предмета без аффиксов на защиту — «как минимум в 1,5»
# средство «посильнее» для строки «позже»: удач больше в столько раз или промахов во столько раз меньше (порог помощника)
STRONGER = 1.25
RANGE = itemcopy.RE_RANGE     # диапазон броска в строке копии: «52(51-55)%»
CHARM_SLOTS = 'local_charm_slots'       # свойство игры: ячейки оберегов пояса (его неявное свойство)
_NOT_OWN = lambda x: x['src'] not in ('property', 'base')      # noqa: E731 — строки свойств, не число самой вещи и её базы


# --- предмет без свойства и со свойством -------------------------------------------------------------------------

def _props_line(cat, item, prop, value):
    """Строка блока свойств предмета («Энергетический щит: 71») с новым числом. False — такой строки нет."""
    names = ((cat.get('lang') or {}).get(item.get('lang')) or {}).get('props') or {}
    for n, pl in enumerate(item.get('plain') or ()):
        cut = itemstats.cut_line(pl.get('text'))
        if len(cut) == 2 and names.get(cut[0].strip()) == prop and pl.get('values'):
            # строка — новой записью: предметы счёта делят строки между собой (relined)
            item['plain'][n] = dict(pl, values=[value] + list(pl['values'][1:]), text='%s: %s' % (cut[0].strip(), value))
            return True
    return False


def _printed(cat, item):
    """Какие свойства предмет пишет числом («Рунический барьер: 56»). Одна и та же строка игры — «+15 к максимуму рунического
    барьера» — на таком предмете меняет его число, на прочем идёт герою."""
    names = ((cat.get('lang') or {}).get(item.get('lang')) or {}).get('props') or {}
    cuts = [itemstats.cut_line(pl.get('text'))[0].strip() for pl in item.get('plain') or ()]
    return tuple(sorted({names[x] for x in cuts if x in names}))


_LOCAL = {}


def _own_adds(cat, item, mods):
    """Прибавки к собственным числам предмета от этих свойств: (стат -> {pct, flat} — itemstats.passport: local; у оружия —
    прибавки к его урону и скорости атаки, weapondmg, иначе None). Паспорт без блока свойств: ответ зависит только от
    языка, самих строк, базы оружия и — у строк без семейства (руна) — от того, какие числа предмет пишет (_printed);
    раз на строки (задание 16, скорость)."""
    arm = item.get('cls_id') in weapondmg.classes(cat)
    own = _printed(cat, item) if any(not m.get('fam') for m in mods) else ()
    key = (item.get('lang'), item.get('rarity') == 'unique', own,
           (item.get('cls_id'), item.get('base_en'), item.get('base_id')) if arm else None,
           tuple((m.get('kind'), m.get('gen'), m.get('fam'), tuple(m.get('shapes') or ()), repr(m.get('values')))
                 for m in mods))
    got = _LOCAL.get(key)
    if got is None or got[0] is not cat:
        if len(_LOCAL) > 20000:
            _LOCAL.clear()
        p = itemstats.passport(cat, dict(item, mods=list(mods), plain=[]), printed=own)
        got = _LOCAL[key] = (cat, (p or {}).get('local') or {}, (p or {}).get(weapondmg.KEY))
    return got[1], got[2]


def _local_of(cat, item, mods):
    """Прибавки к собственному числу предмета от этих свойств: стат -> {pct, flat} (_own_adds)."""
    return _own_adds(cat, item, mods)[0]


def _respell(cat, before, item, delta, arms=(), look=None):
    """Собственные числа предмета (броня, энергощит, дух) заново, когда его свойства меняются: before — до перемены
    (по нему база), item — после, delta — стат -> {pct, flat} (отрицательное — снято). Игра: (база + числа) ×
    (1 + проценты) × (1 + качество). arms — у оружия: [(знак, прибавки свойства — _own_adds)], его урон и скорость атаки
    пишет weapondmg.respell. look — откуда взять паспорт предмета «до» (Desk.passport: он там уже посчитан)."""
    arms = [(sign, x) for sign, x in arms if x]
    if not delta and not arms:
        return item             # собственные числа не меняются: паспорт «до» не нужен
    table = ((cat.get('stats') or {}).get('stats') or {})
    full = look(before) if look is not None else itemstats.passport(cat, before)
    if not full:
        return item
    if arms:
        change = {'add': weapondmg.nothing(), 'rune': weapondmg.nothing()}
        for sign, x in arms:
            change = {k: weapondmg.plus(change[k], x[k], sign) for k in change}
        weapondmg.respell(cat, full, item, change)
    q = 1 + (full.get('props') or {}).get('quality', 0) / 100.0
    for sid, d in delta.items():
        prop = (table.get(sid) or {}).get('prop')
        v = (full.get('props') or {}).get(prop) if prop else None
        if not v:
            continue
        loc = (full.get('local') or {}).get(sid) or {}
        pct = loc.get('pct', 0) + loc.get('rune_pct', 0)
        core = v / ((1 + pct / 100.0) * q)
        then = (core + d.get('flat', 0)) * (1 + (pct + d.get('pct', 0)) / 100.0) * q
        _props_line(cat, item, prop, int(round(max(0.0, then))))
    return item


_PLAIN = (str, int, float, bool, type(None))


def dup(x):
    """Копия предмета — то же, что copy.deepcopy, в несколько раз быстрее: предмет из разбора копии — словари, списки,
    кортежи, строки и числа без общих ссылок внутри; иной тип — copy.deepcopy. Ядро крафта копирует предмет на каждый
    исход шага (поправка 5 ведущей, заход 2)."""
    t = type(x)
    if t is dict:
        return {k: dup(v) for k, v in x.items()}
    if t is list:
        return [dup(v) for v in x]
    if t in _PLAIN:
        return x
    if t is tuple:
        return tuple(dup(v) for v in x)
    return copy.deepcopy(x)


def without(cat, item, idx):
    """Предмет без свойства номер idx (в списке mods): строка уходит, собственное число предмета считается заново."""
    new = dup(item)
    gone = new['mods'].pop(idx)
    loc, arm = _own_adds(cat, item, [gone])
    return _respell(cat, item, new, {sid: {'pct': -x.get('pct', 0), 'flat': -x.get('flat', 0)} for sid, x in loc.items()},
                    [(-1, arm)])


def with_rec(cat, item, rec, how=None, low=False, val=None):
    """Предмет со свойством rec (запись страницы весов): строка — line_of, собственные числа предмета — заново. None — строку
    свойства на языке предмета не написать."""
    mod = line_of(cat, item.get('lang'), rec, how, low, val)
    if mod is None:
        return None
    new = dup(item)
    new.setdefault('mods', []).append(mod)
    loc, arm = _own_adds(cat, item, [mod])
    return _respell(cat, item, new, {sid: {'pct': x.get('pct', 0), 'flat': x.get('flat', 0)} for sid, x in loc.items()},
                    [(1, arm)])


def relined(cat, item, mods, m, sign, desk):
    """Предмет item со строками mods — то же, что with_rec и without, для счёта, где предметов тысячи (Core.put, off): m —
    строка, что пришла (sign 1) или ушла (-1); остальные строки и подсказка — общие с item: у предметов счёта их не меняют.
    desk — чей счёт: паспорта предметов и прибавки строк в нём уже посчитаны."""
    new = dict(item, mods=mods)
    if item.get('plain') is not None:
        new['plain'] = list(item['plain'])
    loc, arm = desk.own_adds(item, m)
    return _respell(cat, item, new, {sid: {'pct': sign * x.get('pct', 0), 'flat': sign * x.get('flat', 0)} for sid, x in loc.items()},
                    [(sign, arm)], desk.passport)


def line_of(cat, lang, rec, how=None, low=False, val=None):
    """Свойство rec (запись страницы весов) строкой предмета — число посередине ступени (low — нижнее: меньшее по величине,
    как исход шага на удачу у поправки 5 ведущей); диапазон ступени — настоящий; строка — словами клиента предмета (lang).
    val — число свойства с одним числом (порог «Поиска» и дешёвого пути, задание 24): число своё, диапазон — по-прежнему
    ступени («23(20-29)»): строку с диапазоном (23-23) программа не узнаёт (craftplan._tier — по диапазонам), считает
    ремесленной — и сущности на такой предмет нет. None — строку свойства на языке предмета не написать."""
    vals = {s: (lo, hi) for s, lo, hi in rec.get('st') or () if lo is not None and hi is not None}
    shapes, values, ranges, lines = [], [], [], []
    for key in rec.get('lines') or ():
        ids = [s for s in key.split() if s in vals]
        nums = [vals[s] for s in ids]
        mids = [float(lo if abs(lo) <= abs(hi) else hi) if low else (lo + hi) / 2.0 for lo, hi in nums]
        if val is not None and len(vals) == 1 and len(nums) == 1:
            mids = [float(val)]
        said = gamedata.worded(cat, lang, key, [(s, x, x) for s, x in zip(ids, mids)])
        if said is None:
            return None
        spell, mids = said[0], [x for x, _x in said[1]]
        nums = gamedata.worded(cat, lang, key, [(s,) + vals[s] for s in ids])[1]
        shapes.append(spell)
        values.append(mids)
        ranges.append([[lo, hi] for lo, hi in nums])
        text = spell
        for x in mids:
            text = text.replace('#', '%g' % x, 1)
        lines.append(text)
    if not shapes:
        return None
    return {'kind': 'explicit', 'gen': 'prefix' if rec.get('side') == 'P' else 'suffix', 'name': '', 'tier': None, 'tags': [],
            'lines': lines, 'shapes': shapes, 'values': values, 'ranges': ranges, 'fam': _family_of(cat, rec), 'how': how}


def _part_mod(item, part):
    """Одна вставка предмета (itemstats.rune_parts) отдельным свойством — как если бы она стояла в гнезде одна."""
    mod, j = item['mods'][part['mod']], part['line']
    vals = [float(abs(x)) for x in part['vals']]
    text = mod['shapes'][j]
    for x in vals:
        text = text.replace('#', '%g' % x, 1)
    return dict(mod, lines=[text], shapes=[mod['shapes'][j]], values=[vals], ranges=[[]])


def rune_mod(cat, item, body):
    """Строка вставки body (запись вставки для этого предмета в данных игры: {stats, vals, lines}) словами клиента
    предмета — какой её напишет игра: уменьшение — уменьшением (itemstats.write_line). None — на языке предмета не
    написать."""
    shapes, values, lines, pos = [], [], [], 0
    for key in body.get('lines') or ():
        n = len(key.split())
        nums = (body.get('vals') or [])[pos:pos + n]
        pos += n
        said = itemstats.write_line(cat, key, nums, item.get('lang'), own=True) if len(nums) == n else None
        if said is None:
            return None
        lines.append(said[0])
        shapes.append(said[1])
        values.append(said[2])
    if not shapes:
        return None
    return {'kind': 'rune', 'gen': None, 'name': None, 'tier': None, 'tags': [], 'lines': lines, 'shapes': shapes,
            'values': values, 'ranges': [[] for _ in lines], 'fam': None}


def rune_swap(cat, item, part, body):
    """Предмет, где вставку part (itemstats.rune_parts) сменила вставка body (запись данных игры); part None —
    свободное гнездо. Прежняя вставка уничтожается (poe2wiki, Augment), её строка теряет её числа; собственные числа
    предмета — заново. None — не написать."""
    add = rune_mod(cat, item, body)
    if add is None:
        return None
    new = copy.deepcopy(item)
    gone = _part_mod(item, part) if part is not None else None
    if part is not None:
        mod, j = new['mods'][part['mod']], part['line']
        left = [a - abs(b) for a, b in zip(mod['values'][j], part['vals'])]
        if any(x > 1e-6 for x in left):
            text = mod['shapes'][j]
            for x in left:
                text = text.replace('#', '%g' % x, 1)
            mod['values'] = list(mod['values'][:j]) + [left] + list(mod['values'][j + 1:])
            mod['lines'] = list(mod['lines'][:j]) + [text] + list(mod['lines'][j + 1:])
            # какие вставки стояли за строкой, точно не узнать (34% — это 14 + 20 или 16 + 18): остаток зовут по роду
            mod['vague'] = bool(mod.get('vague')) or not part.get('exact')
        else:
            for field in ('lines', 'shapes', 'values', 'ranges'):
                if mod.get(field) is not None:
                    mod[field] = list(mod[field][:j]) + list(mod[field][j + 1:])
            if not mod['lines']:
                new['mods'].pop(part['mod'])
    new['mods'].append(add)
    delta, arms = {}, []
    for sign, m in ((-1, gone), (1, add)):
        loc, arm = _own_adds(cat, item, [m]) if m else ({}, None)
        arms.append((sign, arm))
        for sid, x in loc.items():
            d = delta.setdefault(sid, {'pct': 0, 'flat': 0})
            d['pct'] += sign * (x.get('pct', 0) + x.get('rune_pct', 0))
            d['flat'] += sign * (x.get('flat', 0) + x.get('rune_flat', 0))
    return _respell(cat, item, new, delta, arms)


def _family_of(cat, rec):
    """Семейство свойства в каталоге: по id ступени, а у свойства сущности (его ступеней в семействах нет) — семейство той
    же стороны с теми же строками: по нему паспорт предмета читает строку как свойство самой вещи, а не героя."""
    cache = cat.setdefault('_fam_of_mod', {})
    if not cache:
        for fk, fam in (cat.get('mods') or {}).items():
            for m in fam.get('mods') or ():
                cache[m['id']] = fk
    if rec.get('id') in cache:
        return cache[rec['id']]
    gen = 'prefix' if rec.get('side') == 'P' else 'suffix'
    lines = set(rec.get('lines') or ())
    return next((fk for fk, fam in (cat.get('mods') or {}).items()
                 if fam.get('gen') == gen and lines and lines <= set(fam.get('lines') or ())), None)


# --- слова -------------------------------------------------------------------------------------------------------

def ratio_words(r):
    """Отношение словами: «в 2,4 раза выше», «в 2 раза выше», «в 1,5 раза ниже». None — почти равно."""
    if not r or r <= 0:
        return None
    up = r >= 1
    x = r if up else 1.0 / r
    x = round(x, 1)
    if abs(x - 1.0) < 0.05:
        return None
    whole, frac = int(x), int(round((x - int(x)) * 10))
    if frac == 10:
        whole, frac = whole + 1, 0
    if frac == 0:
        return (tr('в %d %s выше') if up else tr('в %d %s ниже')) % (whole, i18n.plural(whole, 'раз|раза|раз'))
    return (tr('в {0},{1} раза выше') if up else tr('в {0},{1} раза ниже')).format(whole, frac)


N_TOKEN = re.compile(r'(?<![A-Za-z])N(?![A-Za-z])')        # «N» вместо числа в строке игры («+N к броне»)


def merged(names):
    """Названия с общим первым словом — оно один раз, у первого («сопротивление огню», «холоду»); с общим последним — у
    последнего («fire», «cold resistance»); иначе — целиком («Feuerwiderstand», «Kältewiderstand»). Строка игры из
    нескольких строк («… / …») и свой стат автора (в кавычках) — всегда целиком, как и остальные: их общее слово — слово
    одной части, без потери его не вынести (задание 12, поправка 3)."""
    if any(type(n) is not str or ' / ' in n for n in names):      # текст программы (своё имя в кавычках) — tr, не str
        return list(names)
    if len(set(names)) < len(names):        # тот же стат дважды (плоская и процентная строки, задание 14, Г2) — целиком
        return list(names)
    parts = [str(n).split(' ') for n in names]
    if len(names) > 1 and all(len(x) > 1 for x in parts) and len({x[0] for x in parts}) == 1:
        return [names[0]] + [' '.join(x[1:]) for x in parts[1:]]
    if len(names) > 1 and all(len(x) > 1 for x in parts) and len({x[-1] for x in parts}) == 1:
        return [' '.join(x[:-1]) for x in parts[:-1]] + [names[-1]]
    return list(names)


# чем уступает долгий счёт шанса (Desk.odds) в этом потоке: вызов перед каждым новым сравнением исхода (ticking)
_TICK = threading.local()


@contextlib.contextmanager
def ticking(tick):
    """Счёт шансов этого потока внутри зовёт tick перед каждым новым сравнением (Desk.odds): там он уступает окнам или
    прерывает счёт своим исключением — недосчитанное в памяти не остаётся. Так прогрев строк «под крафт» отдаёт поток
    пути копии (App._warm_line)."""
    _TICK.call = tick
    try:
        yield
    finally:
        _TICK.call = None


# белые базы «Поиска» (задание 22): (id каталога, база, уровень предметов) -> предмет; каталог не меняется
_WHITES = {}
# дешёвый путь предмета в руках (задание 24, поправка К1): (подпись того, от чего зависит ответ, слот, место, уходящие места,
# подпись предмета с числами, уровень набора, занятая сторона, её роды) -> счёт odds; живёт между состояниями — строка лога
# подписи не меняет (Desk.memo_sig)
_CHEAP = {}
_CHEAP_N = {'hit': 0, 'miss': 0}
# первый шаг предмета в работе у «оставить» (задание 30 — Сфера усиления синего, задание 29, К3 — раскрытие жёлтого;
# keep_first): (подпись того, от чего зависит ответ — memo_sig, слот, место, уходящие места, подпись предмета с числами) ->
# шаг или None; живёт между состояниями, как _CHEAP
_KEEP_FIRST = {}
# редкий шаг найденного предмета (задание 29, Desk.dear): та же подпись -> шаг или None; живёт между состояниями, как _CHEAP
_DEAR = {}
# метка «в памяти нет» (задание 34, шаг 2): у памятей выше значение None законное, а читать их нужно одной операцией —
# счёт пути идёт в своём потоке, память чистят и другие потоки (gctune.after_copy, предел самой памяти)
_NONE = object()


def top_rolls(rec):
    """Ступень верхними бросками: у каждой строки число — верхнее (как слова строки «Поиска» её видят)."""
    return dict(rec, st=[[s, hi, hi] if isinstance(hi, (int, float)) else [s, lo, hi] for s, lo, hi in rec.get('st') or ()])


def either_words(names, lows=None):
    """Статы цели одной строкой через «или», общее слово — один раз: «сопротивление огню, холоду или молнии». lows — нижний
    тир каждого (задание 12, пункт 5): разный — у каждого свой («сопротивление огню от 6% или всем стихиям от 3%»),
    одинаковый — один раз в конце."""
    keep = [i for i, n in enumerate(names) if n]
    names = merged([names[i] for i in keep])
    lows = [lows[i] for i in keep] if lows else None
    if lows and any(lows):
        # порог рядом с названием свойства игры — на месте его числа (gamedata.from_value, задание 2 stat-props); есть среди
        # имён свойство — общего порога в хвосте нет, у каждого имени свой: в хвосте он читался бы порогом одного
        # свойства (поправка П3 ведущего)
        prop = any(isinstance(n, i18n.PropName) for n in names)
        if len(names) > 1 and len(set(lows)) == 1 and len(set(map(str, names))) == len(names) and not prop:
            names = names[:-1] + [tr('%s от %s') % (names[-1], lows[-1])]
        else:
            # тот же стат с другим видом числа сразу за ним — без повтора имени: «энергетический щит от +12 или от 15%»
            names = [tr('от %s') % lo if k and lo and str(n) == str(names[k - 1]) else gamedata.from_value(n, lo) if lo else n
                     for k, (n, lo) in enumerate(zip(names, lows))]
    if len(names) < 2:
        return names[0] if names else ''
    return tr('%s или %s') % (i18n.join(', ', names[:-1]), names[-1])


def _dec(whole, frac):
    """Процент с одним знаком на языке страницы: «1,4%»."""
    return tr('{0},{1}%##д').format(whole, frac)


def pct_words(p):
    """Шанс процентом (слова автора, заход 5, В): от 10% — целым («37%»), ниже — с одним знаком («1,4%»), ниже 0,1%
    — «меньше 0,1%». None — так не выпадет."""
    if p is None or p <= EPS:
        return None
    v = p * 100.0
    if v < 0.1 - 1e-9:
        return tr('меньше %s') % _dec('0', '1')
    if round(v, 1) < 10:
        whole, frac = ('%.1f' % v).split('.')
        return _dec(whole, frac)
    return '%d%%' % _half_up(v)


def shown(p):
    """Шанс, каким его читает игрок (pct_words — то же округление): места с одними и теми же словами — места с равным
    шансом."""
    if p is None or p <= EPS:
        return 0.0
    if p >= 1 - EPS:
        return 1.0
    v = p * 100.0
    if v < 0.1 - 1e-9:
        return 0.0005
    if round(v, 1) < 10:
        return round(v, 1) / 100.0
    return _half_up(v) / 100.0


def odds_words(p):
    """Шанс шага словами: наверняка — «наверняка», иначе процентом (pct_words). None — так не выпадет."""
    if p is None or p <= EPS:
        return None
    if p >= 1 - EPS:
        return tr('наверняка')
    return pct_words(p)


# шанс на удачу — верх 99%: «наверняка» — только средства, верные по правилам игры (SURE_ACTS); шанс 1 у кости,
# возвышения, усиления, ловли — только по модели весов poe2db (допущение)
LUCK_TOP = 0.99


def luck_words(p):
    """Шанс шага на удачу словами: процентом, но не «наверняка» — верх 99%."""
    return odds_words(min(p, LUCK_TOP) if p is not None else None)


def try_words(h):
    """Шанс «Попробовать N%» (окно, блок о крафте): шанс шага на удачу (luck_words); у редкого шага, чей исход известен
    точно (кость с предзнаменованием владыки, certain: строк владыки не больше, чем вариантов), — «100%» (задание 33, В:
    слово остаётся «попробовать» — предзнаменование владыки редкое, это не верный шаг)."""
    if ((h.get('dear') or {}).get('step') or {}).get('certain'):
        return pct_words(1.0)
    return estimated(luck_words(h.get('p')), h.get('est'))


def unseen(worn=False):
    """Почему о крафте предмета из простой копии сказать нечего (itemcopy.short) и чем это поправить. worn — такая копия у
    надетого."""
    return (tr('у надетого не видно префиксов и суффиксов — скопируйте его через Ctrl+Alt+C') if worn else
            tr('не видно префиксов и суффиксов — скопируйте через Ctrl+Alt+C'))


def _whole(x):
    """Число героя в строке «что брать»: бросок посередине ступени даёт дробь («хаос 13 → 34.5»), игра пишет целое —
    от 10 и выше целым, меньшее — как есть (до десятых)."""
    if x is None:
        return '?'
    return '%d' % _half_up(x) if abs(x) >= 10 else '%g' % round(x, 1)


def _num(x):
    """Число без лишнего «.0»: 61.0 → 61, 61.5 → 61.5."""
    if isinstance(x, float) and x == int(x):
        return int(x)
    return round(x, 1) if isinstance(x, float) else x


def _half_up(x):
    """Целое, половина — вверх (34,5 → 35): так читают середину ступени, а не «к чётному», как round."""
    return int(math.floor(x + 0.5))


def at_least(words, flag):
    """Шанс «не меньше»: у кости на стороне, где один из вариантов — свойство владыки (его веса нет, в шанс оно не входит)."""
    return tr('не меньше %s') % words if flag and words else words


def estimated(words, flag):
    """Шанс-оценка: веса страницы — допущение «свойства вида равновероятны» (самоцветы, page.equal; решение автора
    2026-12-07, «Да, с пометкой»): «оценка · N%» — словом у процента, подпись серым, число жирно (страница — val, окно —
    cxOdds). Верное по правилам игры («наверняка») — не оценка."""
    if not flag or not words or str(words) == str(tr('наверняка')):
        return words
    return tr('оценка · %s') % words


# --- место ловли: одно, по имени ------------------------------------------------------------------------------------

def tier_of(cat, level):
    """Тир путевого камня, зона которого этого уровня. None — уровень ниже карт."""
    return craftplan._tier_of(cat, level) if level and level >= craftplan.MAPS_FROM else None


def tier_runs(tiers, keep=None):
    """Тиры карт словами серой строки — подряд идущие одной группой: [1, 2, 3, 5] -> ['T1–T3', 'T5']; keep — только
    группа, в которой этот тир."""
    runs = []
    for t in sorted(set(tiers)):
        if runs and t == runs[-1][-1] + 1:
            runs[-1].append(t)
        else:
            runs.append([t])
    if keep is not None:
        runs = [r for r in runs if keep in r]
    return ['T%d' % r[0] if len(r) == 1 else 'T%d–T%d' % (r[0], r[-1]) for r in runs]


def zone_name(cat, code, lang):
    """Зона словами клиента на языке страницы и по-английски — пара «Ледниковое озеро (Glacial Tarn)»."""
    en = str(((cat.get('areas') or {}).get(code) or {}).get('name') or code).strip()
    local = (((cat.get('lang') or {}).get(lang) or {}).get('areas') or {}).get(code)
    return i18n.game_name(local, en, lang) if lang != 'en' else en


class Desk:
    """Всё, из чего режим «Крафт» считает. cat — каталог; plan — план; at — билд на шаге (herostats.at_step); worn —
    надетое {место: {item, at}}; hero — модель героя (heromodel.context) или None; extra — herostats.rest; ilvl — уровень
    того, что падает сейчас (gamedata.drop_level); level — уровень героя; levels — код зоны -> уровень по логу; pos —
    номер шага; tree_lines — что дают узлы; lang — язык; icons — картинки в папке; holders — строки слотов «Игры»."""

    def __init__(self, cat, plan, at, worn, hero, extra, ilvl, level, levels=None, pos=None, tree_lines=None,
                 lang=i18n.SOURCE, icons=None, holders=None, grow=None, taken=None, played=None, hands=None, no_return=None,
                 weigh=None, window=None, near=None, asks=None, spirit=None, plain=None):
        self.icons = set(icons or ())
        # хватит ли духа на умение, которого ещё нет (server: limits.Prep.joins): (вид, строка умения, уровень камня, дух героя) -> 0 или
        # сколько духа ему нужно; None — не посчитано
        self.spirit = spirit
        # мера ответа F2 о ресурсе для советов надетому (server: App._weigh): Desk -> invest.measure; None — советы её порога не
        # держат (на картах — тоже: порог для кампании)
        self.weigh, self._measure = weigh, None
        # взятые узлы вокруг гнёзд самоцветов (server: near_sockets): {гнездо: …} — seated; None — не знаем
        self.near = near
        # зоны без возврата (server: knowledge/no-return.json) — не места ловли (задание 17, правило Г)
        self.no_return = frozenset(no_return or ())
        self.holders = dict(holders or {})
        # чем меряет окно сравнения (server: _copy_ctx) — {plan, worn, extra, limits}; gauge — мера окна у копии Desk для
        # найденного предмета (for_found), копии — по их мерам
        self.window, self.gauge, self._gauges = window, None, {}
        self._rows = {}
        # пороги автора («от N» со сроком) — тревоги «Игры», в меру крафта не идут (задание 9); окно решает с ними само
        self.cat, self.plan, self.at, self.worn, self.hero = cat, plan or {}, dict(at, floors={}), worn or {}, hero
        self._floored = set(at.get('floors') or {})
        self.extra = extra or {}
        self.ilvl = ilvl or 1
        self.level = level
        self.levels = levels or {}
        # уровни зон сыгранного забега того же плана на той же версии игры (server: App.played_levels; задание 11): код ->
        # уровень; None — такого забега нет
        self.played = played
        # правило рук и закрытых мест (server: App.hand_takes): (слот, класс или сам предмет) -> встанет ли он туда при том, что
        # надето; None — не проверять
        self.hands = hands
        # места, где по взятому узлу носят предмет одной редкости (hands.Rules.plain): {слот: (редкость, почему)} — волшебных и
        # редких для них не ищут и не делают
        self.plain = dict(plain or {})
        # требования предмета у этого героя (server: wearcheck.asker): (место, предмет, числа подсказки) -> числа; None — как в подсказке
        self.asks = asks
        self.pos = pos
        self.tree_lines = tree_lines or {}
        self.lang = lang
        self.game = craftplan.Game(cat, lang)
        self.table = ((cat.get('stats') or {}).get('stats') or {})
        self.order = (cat.get('stats') or {}).get('order') or list(self.table)
        # монеты Просперо: надетые в ячейках «coins/<N>» — вещи героя (их статы в итогах, как на «Игре»), места крафта у них
        # нет (в билде крафта нет слота «Монеты», server: coins.strip) — ключ «coins:<N>» только у надетых, для items()
        self.keys = {s: k for s, k in herostats.hero_keys(at).items() if coins.cell_of(k) is None}
        for k in worn or ():
            n = coins.cell_of(k)
            if n:
                self.keys['%s:%d' % (coins.ID, n)] = k
        # места слота, у которого их несколько (кусок 3 «Самоцветы»): у слота самоцветов — взятые героем гнёзда
        # (at['jewels'].spots: «jewels/<узел>»), у прочих слотов место одно — keys (метод spots — места ловли, не это)
        jw = at.get('jewels') if isinstance(at.get('jewels'), dict) else None
        self.slot_places = {jewels.ID: [sp['key'] for sp in jw['spots']]} if jw and jw.get('spots') else {}
        self.where = herostats.carriers(cat, at)
        # статы, которых надетое герою не даёт (узел: «Вы не можете получать дух от снаряжения»; модель героя его чисел с
        # вещей не берёт): на предметах их не ищут
        self.no_gear = frozenset((hero or {}).get('notFromGear') or ())
        self.names = herostats._names(cat, lang)
        # имена статов каталога в винительном, где он другой (слой языка каталога; задание 12, поправка 1): goal_name
        self.acc = ((cat.get('lang') or {}).get(lang) or {}).get('statNamesAcc') or {}
        # правило задания 14, Б: слот -> шанс новой базы, когда он не ниже шанса редкого шага надетого (строка «Слотов»
        # и ответ надетому решают одним числом)
        self._replace = {}
        self.guard = herostats.guard_stats(cat)
        self.rule = craftplan.rules(cat)
        self._tot = None
        # память одного счёта (Desk живёт одно состояние сервера): паспорта предметов, они же без вставок, итоги модели
        # героя на набор паспортов — их же подаёт herostats.compare (prep): сотни сравнений за ответ
        self._pp, self._bare, self._htot, self._mpp = {}, {}, {}, {}
        self._kin = {}          # предмет -> чем от него зависит паспорт одной его строки (kin)
        self._hlast = {}        # остальное надетое -> последний посчитанный набор с ним (hero_totals: пересчёт разницы)
        self._six = {}          # паспорт -> его строки по статам (stat_index: частичные итоги героя)
        self.prep = {'passport': self.passport, 'bare': self.bare, 'totals': self.hero_totals}
        # ядро (craftcore): ответы режима — из него; стат, что план отменяет узлом, снят, только когда узел взял герой
        # (taken); grow — кэш на состояние программы (окно и страница «Крафт» считают из одного)
        self.core = craftcore.Core(self, taken, memo=grow)
        for slot in self.slot_places:
            # с чем меряют находку слота с несколькими местами — пустое место или самый слабый вставленный (ref_place)
            self.keys[slot] = self.ref_place(slot)
        # мир после средств «Нужд» (раздел 10, поправка 1): им меряют «Слоты» и ответ надетому — after_core
        self._memo, self._taken, self._world, self._core_after = grow, taken, None, None
        # места, что «Нужды» отдали новому предмету (world_of), и ядра ответа надетому на них — без нового предмета (worn_core)
        self._world_new, self._core_kept = set(), {}
        self._msig = None       # подпись того, от чего зависит ответ дешёвого пути (memo_sig)
        # места, чьи вещи уходят вместе с предметом (строка руки swap — поправка 5 ведущей): у копии Desk.for_gone; копии —
        # по набору мест
        self.gone, self._gone = (), {}
        # уровень героя для ступеней случайных свойств (Core.early), когда он не нынешний, и счета с ним по уровням (for_level)
        self.grade_at, self._elder = None, {}
        self.want = self.core.want
        # зоны испытаний Восхождения: уровень у них — по герою, базы там не ловят
        self.trials = {z for g in self.plan.get('goals') or [] if isinstance(g, dict) and g.get('kind') == 'ascension'
                       for z in g.get('zones') or ()}
        # комнаты испытания (Sanctum_1_Foyer_1…) — свои коды с тем же именем зоны: «Trial of the Sekhemas»
        self.trial_names = {str(a['name']) for a in ((cat.get('areas') or {}).get(z) for z in self.trials) if a and a.get('name')}
        self._needs = None
        self._rest = {}         # нужды, оставшиеся после надёжных средств: стат -> нехватка
        self._need_of = {}      # слот -> нужды, которые «Нужды» отдали ему («закроет новый предмет: …»)
        self._after = {}        # нужда -> что станет после всех надёжных средств (нижним значением)
        self._ways = {}         # нужда -> слоты, где её закроет новый предмет (new_item_ways)
        self._pre = {}          # место надетого -> шаги надёжных средств «Нужд» на нём (руна, сущность)
        self._orb_off = None    # задание 38: места, чей надетый ядро до «Нужд» называет «на замену», — без Сферы астромантии
        self._zone = None       # задание 38, 2а: зонные вставки и вставки с ограничением числа (insert_falls)
        self._grown = {}        # К2(38): место надетого -> его руна роста (grow_fix): одна, числа — от нынешнего героя
        self._order = {}        # задание 6: место надетого -> (подпись предмета, первый шаг не ядра, шаг с гнездом «потом»)
        # задание 34, шаг 2 (ступень пути): найденные предметы, которым путь нужен, а готового ответа модуля пути нет, —
        # (слот, место, подпись предмета) -> задание счёта {slot, key, item, bar, fail}; path_failed — ключи, чей счёт
        # упал (общий набор сервера на все Desk): (подпись состояния, слот, место, подпись предмета) — слово без ступени
        self.path_due = {}
        self.path_failed = set()
        self._find_sure = {}    # К4: слот -> «наверняка» строки «Поиска» (find_sure)
        # задание 47: условия 2–3 ступени пути — (слот, место, подпись предмета) -> надетый (планка) или None; база шапки
        # «Поиска» — слот -> запись; белый предмет этой базы под крафт — слот -> (место, предмет, база) или None;
        # его слово без пути (лёгкий режим) — слот -> слово
        self._gates = {}
        self._find_best = {}
        self._craft_gates = {}
        self._craft_ahead = {}      # слот -> видно ли до счёта, что строка «под крафт» будет (craft_ahead)
        self._craft_words = {}
        self._craft_laters = {}     # задание 48: слот -> серая строка «позже» строки «под крафт» (craft_later) или None
        # К2(121): (слот, место, подпись предмета) -> шанс пути, что не больше точного шанса синих сфер (у окна — их слово)
        self._beaten = {}
        self._extra = {}        # стат -> сколько прибавят надёжные средства «Нужд» на надетом (руна, сущность)
        self._new = []          # сущности «Нужд» на новые предметы: [(слот, нужда, прибавка к итогу нижним значением)]
        self._erec = {}         # (предмет, сущность) -> её запись страницы весов
        self._reach = None
        self._catch = {}
        self._reach_all = None  # свойства игры, которые таблица статов знает (мера их ценит)
        self._kinds = None      # средство -> род вставки (таблица вставок: type)
        # отмечены надетыми, а программа их не видела (server._stats_view: blind) — числа героя без них
        self.blind = {slot for slot, h in self.holders.items()
                      if self.keys.get(slot) not in self.worn and ((h or {}).get('base') or {}).get('have')}

    # --- герой -----------------------------------------------------------------------------------------------------

    def items(self, swap=None):
        """Надетое по местам: [(место, предмет)]; swap — что надеть вместо: (место, предмет) или {место: предмет}."""
        swap = swap if isinstance(swap, dict) else ({swap[0]: swap[1]} if swap else {})
        out = []
        for key in dict.fromkeys(self.keys.values()):
            item = swap[key] if key in swap else (self.worn.get(key) or {}).get('item')
            if item:
                out.append((key, item))
        return out

    def pair(self, key, item):
        """Предмет места key для модели героя: (паспорт, класс); класс помнит место (hands.held: левое и правое кольцо)."""
        return self.passport(item) or herostats.EMPTY, hands.held(self.cat, item.get('cls_id'), key)

    def pairs(self, swap=None):
        """Надетое для модели героя: [(паспорт, класс)] (pair) — по местам items."""
        return [self.pair(key, it) for key, it in self.items(swap)]

    def share(self, key, cls, swap=None):
        """Доля бонусов, с которой герой получит предмет класса cls на месте key, когда остальное надето как сейчас (swap — что
        надеть вместо): hands.shares; None — целиком, (0, …) — бонусы не герою («Талисман некроманта»). Число строки предмета,
        которого ещё нет, числом героя — hands.number, обратно — hands.number_for."""
        swap = swap if isinstance(swap, dict) else ({swap[0]: swap[1]} if swap else {})
        rest = self.pairs({**swap, key: None})
        return hands.shares(self.cat, [c for _p, c in rest] + [hands.held(self.cat, cls, key)], self.hero, [p for p, _c in rest])[-1]

    def hero_value(self, key, item, sid):
        """Сколько стата sid предмет item на месте key даёт герою: число его паспорта с долей бонусов (share)."""
        p = hands.take(self.cat, self.passport(item), self.share(key, item.get('cls_id')), self.hero) if item else None
        return ((p or {}).get('stats') or {}).get(sid, 0)

    def totals(self, swap=None):
        """Статы героя: {стат: число} и {стат: предел} — моделью героя (как окно игры), без неё — суммой вещей и extra. Среди
        чисел бывают ключи idle — кортеж статов, что в запас не идут (heromodel.totals: рунический барьер, который урон обходит или
        герой тратит сам), — и traits — черты героя для счёта удара по нему (heromodel.traits: урон мимо энергощита, занятое
        здоровье, «принимается как …»)."""
        if swap is None and self._tot is not None:
            return self._tot
        if self.hero is not None:
            pairs = self.pairs(swap)
            tot, traits = self.hero_totals(pairs), heromodel.traits(self.cat, self.hero, pairs)
            out = ({sid: (t.get('total') if t.get('total') is not None else None) for sid, t in tot.items()},
                   {sid: t.get('cap') for sid, t in tot.items() if t.get('cap') is not None})
            idle = tuple(sorted(sid for sid, t in tot.items() if t.get('idle') or t.get('spent')))
            if idle:
                out[0]['idle'] = idle
            if traits:
                out[0]['traits'] = traits
        else:
            pairs = self.items(swap)
            sums = herostats.gear_sums(self.cat, [it for _, it in pairs], [k for k, _ in pairs])
            out = ({sid: sums.get(sid, 0) + self.extra.get(sid, 0) for sid in self.table},
                   {sid: s['cap'] for sid, s in self.table.items() if s.get('cap') is not None})
        # предел «по умениям» (дух — сколько занимают умения, что в ходу на шаге) — как предел сопротивлений (задание 10)
        out[1].update(self.reserve())
        if swap is None:
            self._tot = out
        return out

    def reserve(self, lims=None):
        """Пределы «по умениям» (limits.py, reserve: дух — сколько занимают умения): {стат: число}. lims — пределы шага;
        без них — то, что в ходу на самом шаге (limitsNow): им меряют «Нужды» и дыры замены."""
        lims = self.at.get('limitsNow') if lims is None else lims
        return {sid: v for sid, x in (lims or {}).items() if isinstance(x, dict) and x.get('kind') == 'reserve'
                and sid in self.table for v in [steplimits.value(lims, sid)] if v is not None}

    def passport(self, it):
        """Паспорт предмета (itemstats.passport) — раз на предмет: итоги героя считаются сотни раз за ответ."""
        got = self._pp.get(id(it))
        if got is None or got[0] is not it:
            got = self._pp[id(it)] = (it, itemstats.passport(self.cat, it))
        return got[1]

    def kin(self, item):
        """Чем от предмета зависит, что даёт одна его строка (mod_passport без чисел самого предмета, own_adds): язык, класс и
        база, уникальный ли он, какие свойства пишет подсказка и её строки без чисел (простая копия: свойства в них). None —
        и чем-то ещё: флакон и оберег, самоцвет со своими узлами вокруг, оружие, чьей базы каталог не знает."""
        got = self._kin.get(id(item))
        if got is None or got[0] is not item:
            cls, key = item.get('cls_id'), None
            if not (item.get('around') or cls in itemstats.FLASK_CLASSES
                    or cls in weapondmg.classes(self.cat) and not weapondmg.white_of(herostats.item_base(self.cat, item))):
                key = (item.get('lang'), cls, item.get('base'), item.get('base_en'), item.get('base_id'), tuple(item.get('tags') or ()),
                       item.get('rarity') == 'unique', *(itemstats.cut_line(p.get('text'))[0] for p in item.get('plain') or ()))
            got = self._kin[id(item)] = (item, key)
        return got[1]

    def mod_passport(self, item, m):
        """Паспорт одной строки m предмета (itemstats.passport предмета только с ней) — раз на строку и вид предмета (kin) этого
        счёта: предметы счёта делят строки, а о каждой ядро спрашивает на каждый исход шага. Числа самого предмета в нём —
        того, о чьей строке спросили первым: их здесь не читают."""
        kin = self.kin(item)
        k = (id(m), id(item) if kin is None else kin)
        got = self._mpp.get(k)
        if got is None or got[0] is not m or kin is None and got[1] is not item:
            got = self._mpp[k] = (m, item, itemstats.passport(self.cat, dict(item, mods=[m])))
        return got[2]

    def own_adds(self, item, m):
        """Прибавки строки m к собственным числам предмета (_own_adds) — раз на строку и вид предмета, как mod_passport."""
        kin = self.kin(item)
        if kin is None:
            return _own_adds(self.cat, item, [m])
        k = (id(m), kin, 'own')
        got = self._mpp.get(k)
        if got is None or got[0] is not m:
            got = self._mpp[k] = (m, item, _own_adds(self.cat, item, [m]))
        return got[2]

    def mod_value(self, item, m, sid):
        """Число стата sid на одной строке m предмета — то же, что _mod_value предмета с одной этой строкой."""
        if m.get('kind') not in ('explicit', 'implicit', 'unique'):
            return 0
        p = self.mod_passport(item, m)
        got = itemstats.number(p, sid, _NOT_OWN)        # строка «больше» стата с «больше» — её число
        loc = ((p or {}).get('local') or {}).get(sid) or {}
        return max(0, got, loc.get('pct', 0), loc.get('flat', 0))

    def bare(self, p):
        """Паспорт без вставок (itemstats.bare) — раз на паспорт этого счёта. У предмета без вставок — он сам (тот же
        паспорт: снимать нечего): итоги героя с ним, посчитанные сравнением, ядро берёт из кэша счёта (Core.tot)."""
        got = self._bare.get(id(p))
        if got is None or got[0] is not p:
            plain = bool(p) and not (
                any(x.get('src') == 'rune' for ps in (p.get('parts') or {}).values() for x in ps)
                or any(x.get('src') == 'rune' for x in p.get('layered') or ())
                or any(x.get('rune_pct') or x.get('rune_flat') for x in (p.get('local') or {}).values()))
            got = self._bare[id(p)] = (p, p if plain else itemstats.bare(p))
        return got[1]

    def hero_totals(self, pairs):
        """Итоги модели героя (heromodel.totals) на пары (паспорт, класс предмета) — раз на набор паспортов этого счёта.
        Без разбивки parts: её не читают ни сравнение (herostats.judge), ни totals, а ответ исходам шага (поправка 5
        ведущей) — тысячи наборов за состояние; память счёта меньше, полная сборка мусора реже."""
        sign = tuple((id(p), c, getattr(c, 'place', None)) for p, c in pairs)
        got = self._htot.get(sign)
        if got is None or any(x is not p for x, (p, _c) in zip(got[0], pairs)):
            tot = self._totals_from_last(pairs)
            got = self._htot[sign] = ([p for p, _c in pairs], tot)
        return got[1]

    def stat_index(self, p):
        """Строки паспорта по статам: (слои {стат: [запись]}, части {стат: [часть]}, какие статы предмет связывает —
        heromodel.tied) — раз на паспорт (heromodel.totals: частичные итоги)."""
        got = self._six.get(id(p))
        if got is None or got[0] is not p:
            lay = {}
            for x in (p or {}).get('layered') or ():
                lay.setdefault(x['stat'], []).append(x)
            got = self._six[id(p)] = (p, (lay, (p or {}).get('parts') or {}, heromodel.tied(self.cat, p)))
        return got[1]

    def _totals_from_last(self, pairs):
        """Итоги на пары от последнего посчитанного набора с тем же остальным (все пары, кроме последней) и другим
        последним предметом того же класса: пересчёт только статов, где вклад двух последних предметов разный
        (stat_changes; и статов, которые герой получает от чисел этого предмета — heromodel.feeds) и связанных с ними;
        остальные статы те же (задание 16, скорость). Нет такого набора, превращение статов на самом предмете — целиком."""
        if not pairs:
            return heromodel.totals(self.cat, self.hero, pairs, detail=False)
        rest, (p_new, c_new) = pairs[:-1], pairs[-1]
        at = getattr(c_new, 'place', None)
        pre = tuple((id(p), c, getattr(c, 'place', None)) for p, c in rest)
        last = self._hlast.get(pre)
        tot = None
        if (last is not None and last[1] == c_new and getattr(last[1], 'place', None) == at
                and all(x is p for x, (p, _c) in zip(last[3], rest))):
            diff = herostats.stat_changes(last[0], p_new, heromodel.feeds(self.cat, self.hero, pairs), c_new)
            if diff is not None:
                tot = dict(last[2])
                tot.update(heromodel.totals(self.cat, self.hero, pairs, detail=False, only=diff, index=self.stat_index))
        if tot is None:
            tot = heromodel.totals(self.cat, self.hero, pairs, detail=False)
        self._hlast[pre] = (p_new, c_new, tot, [p for p, _c in rest])
        return tot

    def stat_name(self, sid, short=False):
        pair = self.names.get(sid) or (sid, sid)
        return pair[1] if short else pair[0]

    def own(self, sid):
        """Свой стат автора (statDefs), а не стат каталога."""
        return bool((self.table.get(sid) or {}).get('own'))

    def said(self, sid, short=False):
        """Поле say для факта или ряда, чьё имя страница ставит внутрь своей фразы («у белого {0} …», «после всех шагов:
        {0} …»): только у своего стата — {say: имя в кавычках}; у стата каталога поля нет, страница пишет имя со строчной."""
        return {'say': self.say(sid, short)} if self.own(sid) else {}

    def say(self, sid, short=False):
        """Имя стата внутри фразы крафта: свой стат автора (statDefs) — как написал автор, в кавычках языка страницы
        («держит: «Увеличение урона от чар» 35%»; задание 13 — тот же текст, что после «поймать», задание 12); стат
        каталога — со строчной («огонь 61 из 75»). Подпись ряда или столбца («Дух» в «Нуждах») — stat_name, без кавычек."""
        if self.own(sid):
            quoted = tr('«%s»##свой стат') % self.stat_name(sid, short)
            # свойство игры с одним местом числа: там, где к имени приклеивают значение, оно встанет на место числа со
            # знаком этой строки в игре (i18n.with_value — задание 2 stat-props, поправка П2); без значения — как было
            if gamedata.prop_one(self.cat, sid):
                return i18n.PropName(self.stat_name(sid, short), quoted, gamedata.prop_plus(self.cat, sid))
            return quoted
        return self.game.low(self.stat_name(sid, short))

    def falls(self, name):
        """Падает ли средство там, куда герой ходит: уровень выпадения не выше ilvl, а средство своих зон (dropZones:
        ядра душ — Испытание хаоса) — только если герой там был."""
        if not craftplan.falls(self.cat, name, self.ilvl):
            return False
        zones = self.rule.get('dropZones') or {}
        if zones and isinstance(name, str):
            if self._kinds is None:
                self._kinds = {a.get('name'): a.get('type') for a in (self.cat.get('augments') or {}).values() if a.get('name')}
            kind = self._kinds.get(name)
            if kind in zones and not set(zones[kind]) & set(self.levels):
                return False
        return True

    # --- шесть мест --------------------------------------------------------------------------------------------------

    def _touched(self, item, m):
        """Какие статы таблицы трогает свойство m предмета (кроме числа самой базы): set; пусто — строку таблица не знает."""
        p = self.mod_passport(item, m)
        if not p:
            return set()
        out = {sid for sid, ps in (p.get('parts') or {}).items() if any(x['src'] not in ('property', 'base') for x in ps)}
        out |= {x['stat'] for x in p.get('layered') or ()}
        out |= set(p.get('local') or ())
        return out

    def asked(self, key, item, req):
        """Чего предмет места key требует у этого героя: числа подсказки req с узлами дерева («на N% меньше требований»), а у оружия —
        и с правилами игры («Кровь гиганта» утраивает)."""
        return self.asks(key, item, req) if self.asks is not None else req

    def _attr_kind(self, key, item, m, attrs, worn=None):
        """Клетка свойства с атрибутом, который мера не ценит: «нужное», если на нём держится требование другого
        надетого; иначе «не оценено» (требования камней не проверить — мусором атрибут не зовут). worn — не надет:
        проверить нельзя."""
        if worn is not None:
            return 'unknown'
        tot = self.totals()[0]
        part = self.mod_passport(item, m) or {}
        need = {}
        for other, it in self.items():
            if other != key:
                req = self.asked(other, it, (itemstats.passport(self.cat, it) or {}).get('req') or {})
                for a in attrs:
                    need[a] = max(need.get(a, 0), req.get(a) or 0)
        for a in attrs:
            have = tot.get(a)
            give = sum(x['v'] for x in (part.get('parts') or {}).get(a) or () if x['src'] not in ('property', 'base'))
            if have is None or not need.get(a) or have < need[a]:
                continue
            # без этой строки: с долей бонусов предмета и повышением дерева — как считает героя окно (herostats.hero_attr)
            give = hands.number(self.cat, a, give, self.share(key, item.get('cls_id')))
            then = herostats.hero_attr(self.hero, a, give)
            if (have - give if then is None else then) < need[a]:
                return 'need'
        return 'unknown'

    # --- нужды -------------------------------------------------------------------------------------------------------

    def moot(self):
        """Статы, которые узел дерева уже отменил: узел — в версии дерева плана (на этом шаге или дальше), и герой его взял
        («не закрывать»). {стат: {id, name}}."""
        return self.core.voided

    def carried(self, sid, slot):
        """Откуда на предмете слота берётся стат sid (herostats.carriers: affix, prop, implicit…). Пусто — слот его не несёт или
        надетое его герою не даёт (no_gear)."""
        return {} if sid in self.no_gear else (self.where.get(sid) or {}).get(slot) or {}

    def _runes(self, sid, cls, tags):
        """Что в гнездо даёт стат наверняка: [(название, число, уровень героя)] — руны, без них ядра душ; только то,
        что падает (insert_falls: зонная вставка, без ограничения числа — задание 38, 2а)."""
        if sid in self.no_gear:
            return []
        ids = set((self.table.get(sid) or {}).get('ids') or ())
        found = {'Rune': [], 'SoulCore': []}
        for a in (self.cat.get('augments') or {}).values():
            if a.get('type') not in found or not a.get('name') or not self.insert_falls(a['name']):
                continue
            for category, body in (a.get('on') or {}).items():
                st, vals = body.get('stats') or [], body.get('vals')
                if len(st) == 1 and st[0] in ids and vals and len(vals) == 1 and gamedata.augment_fits(
                        category, cls, tags, a.get('on')):
                    found[a['type']].append((a['name'], vals[0], a.get('level') or 0))
        return found['Rune'] or found['SoulCore']

    def _rune_cands(self, sid, item, key, swap=None):
        """Чем закрыть стат sid в гнезде предмета места key (_runes; по уровню героя годное): [(название, сколько получит герой —
        с долей бонусов предмета (share), уровень героя)]."""
        s = self.share(key, item.get('cls_id'), swap)
        return [(c[0], hands.number(self.cat, sid, c[1], s), c[2]) for c in self._runes(sid, item.get('cls_id'), item.get('tags'))
                if (self.level is None or c[2] <= self.level) and (not s or s[0])]

    def insert_falls(self, name):
        """Задание 38, раздел 2а, пункт 4 (данные — задание 46 каталога): вставка в гнездо «падает» — её имя среди зонных
        (craft.json → sockets.zone), уровень выпадения проходит (falls: drops, dropCeiling) и у неё нет ограничения числа
        (sockets.limit: «Limited to: N» — сколько таких уже стоит у героя, правило не считает; не советуется). Ключей нет
        (старый каталог) — как прежде: falls."""
        if self._zone is None:
            part = (self.cat.get('craft') or {}).get('sockets') or {}
            zone, limit = part.get('zone'), part.get('limit')
            self._zone = (frozenset(zone) if isinstance(zone, list) else None,
                          frozenset(limit) if isinstance(limit, dict) else frozenset())
        zone, limit = self._zone
        if (zone is not None and name not in zone) or name in limit:
            return False
        return self.falls(name)

    def _rune_parts(self, item):
        """Вставки в гнёздах предмета, по одной (itemstats.rune_parts)."""
        return itemstats.rune_parts(self.cat, item)

    def _sockets(self, swap=None):
        """Свободные гнёзда надетого: [(место, предмет, сколько)]. Занятые считаются вставками, а не строками (две
        руны железа игра пишет одной строкой). Осквернённый предмет вставку принимает (poe2wiki, Augment)."""
        out = []
        for key, item in self.items(swap):
            p = itemstats.passport(self.cat, item)
            free = ((p or {}).get('sockets') or 0) - len(self._rune_parts(item))
            if free > 0:
                out.append((key, item, free))
        return out

    def _orb_sockets(self, swap=None):
        """Задание 38: гнёзда, которые можно добавить надетому Сферой астромантии: [(место, предмет, сколько)] — предел
        класса минус гнёзда предмета (sockets.can_add; осквернённому, бижутерии — 0), только если сфера падает герою; месту,
        чей надетый ядро до «Нужд» называет «на замену», — нет (orb_off; надеваемый на его место (swap) — не он)."""
        orb = sockets.orb(self.cat)
        if not orb or not self.falls(orb):
            return []
        off = self.orb_off()
        out = []
        for key, item in self.items(swap):
            n = sockets.can_add(self.cat, item)
            if n > 0 and not (key in off and key not in (swap or {})):
                out.append((key, item, n))
        return out

    def grow_fix(self, key, item):
        """Задание 38, раздел 2а, с поправками К1–К3(38): руна роста надетому месту key — одна: в первое гнездо, что «Нужды»
        не взяли (свободное, иначе добавляемое Сферой астромантии); следующая — когда игрок сделает эту и скопирует предмет
        снова. Стат и руна — в мире после «Нужд» (grow_rune_of: их средства — раньше); числа шага — от НЫНЕШНЕГО стата
        героя к стату после этого одного шага (К2: игрок сверяет с окном персонажа). Месту со средствами «Нужд» (они —
        первыми) и отданному «Нуждами» новому предмету — нет (К3); «на замену» до «Нужд» — без сферы (_orb_sockets).
        {what rune, grow, tool, orb?, key, stat, lo — стат героя сейчас, hi — после шага} или None."""
        worn = (self.worn.get(key) or {}).get('item')
        if worn is None or item is None or herostats.signature(worn) != herostats.signature(item):
            return None
        if key in self._grown:
            return self._grown[key]
        self.needs()
        got = None
        slot = self.slot_of_key(key)
        if not self._pre.get(key) and not (slot and (self.need_slots().get(slot) or self.find_sure(slot))):
            cur = self._world or {}
            holes = [None for k, _it, n in self._sockets() if k == key and n > 0]
            holes += [sockets.orb(self.cat) for k, _it, n in self._orb_sockets() if k == key and n > 0]
            for ob in holes:
                it, now = cur.get(key) or worn, worn
                if ob:
                    it, now = sockets.with_socket(self.cat, it), sockets.with_socket(self.cat, now)
                    if it is None or now is None:
                        continue
                pick = self.grow_rune_of(key, it, cur)
                new = self.with_rune(now, pick[1]) if pick else None
                if new is None:
                    continue
                sid = pick[0]
                lo, hi = self.totals()[0].get(sid) or 0, self.totals({key: new})[0].get(sid) or 0
                if weapondmg.is_stat(self.cat, sid):
                    # урон — самого оружия, как в его подсказке: суммы по двум рукам игрок нигде не видит
                    lo, hi = weapondmg.whole(self._value(worn, self.cat, sid)), weapondmg.whole(self._value(new, self.cat, sid))
                got = dict({'what': 'rune', 'grow': True, 'tool': pick[1], 'key': key, 'stat': sid,
                            'lo': itemstats._number(lo), 'hi': itemstats._number(hi)}, **({'orb': ob} if ob else {}))
                break
        self._grown[key] = got
        return got

    def grow_first(self, slot, key, item, a=None):
        """Руна роста надетого первым шагом (К1(38) с правилом задания 6): только когда ядро a (ответ в мире после «Нужд»)
        шага не называет — вместо «Готово на сейчас» / «Пока нечем»; когда называет (на удачу, верный, раскрытие), она —
        шаг «потом» после его строк (answer: then_rows); «Не вкладывать» и «на замену» её не называют (К3: руна — тоже
        вложение). Шаг руны или None."""
        if a is None:
            a = self.worn_core(key).answer(slot, key, self.world_item(key, item))
        if not a or a.get('kind') not in ('done', 'wait'):
            return None
        return self.grow_step(key, item, a)

    def grow_step(self, key, item, a):
        """Руна роста надетого (grow_fix) шагом (fix_step) — по её прежним условиям: ядро a в мире после «Нужд» называет шаг
        или «Готово на сейчас» / «Пока нечем»; «Не вкладывать» и «на замену» (ядро: change) её не называют (К3). Где она в
        ответе — решает answer (задание 6). None — нет."""
        if not a or a.get('kind') not in ('next', 'yes', 'done', 'wait'):
            return None
        f = self.grow_fix(key, item)
        return self.fix_step(f) if f else None

    def worn_order(self, slot, key, item):
        """Задание 6: порядок шагов ответа надетому месту key — (first, then): first — шаг не ядра первым (средство «Нужд»,
        что меняет свойства; шаг с гнездом, когда ядро шага не называет) или None — первым шаг ядра; then — шаг с гнездом
        «потом» или None. Решает ответ окна (answer) — по нему «Верстак» и «Улучшение надетого» называют то же. None — ответ
        порядка шагов не решал (не надетый; осквернён, уникальный, на слоте ничего не ищут)."""
        sig = herostats.signature(item) if item else None
        got = self._order.get(key)
        if got is None or got[0] != sig:
            self.answer(slot, key, item, 'worn')
            got = self._order.get(key)
        return tuple(got[1:]) if got and got[0] == sig else None

    def grow_rune_of(self, key, item, cur):
        """Задание 38, 2а: руна роста в гнездо предмета item места key (мир cur): вставка, что падает (insert_falls), по
        уровню годится и этому классу встаёт (тот же перебор, что Core.rune_above / grow_rune), и поднимает стат списка
        слота, которому руна ещё нужна (ответ ведущей 05.12): без предела — всегда, с пределом — пока ниже предела; не
        отменённый планом и не нужда с низшим приоритетом. Выбор — по списку слота: сначала место стата выше (levels);
        статы одного места («складываются») решает общий счёт — польза вставки мерой сравнения (Core.gain, как
        rune_above), а не их порядок; равный счёт — порядок списка. Стат руны — её стат на этом месте с наибольшим
        приростом (у стата с пределом — до предела). (стат, руна, предмет с ней, стат героя до, после) или None."""
        core = self.core
        slot = self.slot_of_key(key)
        levels = core.levels(slot) if core.lists else {s: 0 for s in core.want_of(slot)}
        order = {s: n for n, s in enumerate(levels)}
        t0, caps = self.totals(cur)
        moot = self.moot()
        grow = [s for s in levels if s not in core.late and s not in moot
                and (caps.get(s) is None or (t0.get(s) or 0) < caps[s] - EPS)]
        if not grow:
            return None
        judge = self.worn_core(key)
        base = judge.with_inserts(item)
        best = None
        for a in (self.cat.get('augments') or {}).values():
            if a.get('type') not in ('Rune', 'SoulCore') or not a.get('name') or not self.insert_falls(a['name']):
                continue
            if self.level is not None and (a.get('level') or 0) > self.level:
                continue
            body = self._rune_body(a['name'], item)
            if not body:
                continue
            hits = [s for s in grow if set(body.get('stats') or ()) & core.ids_on(s, item.get('cls_id'))]
            if not hits:
                continue
            new = rune_swap(self.cat, item, None, body)
            if new is None:
                continue
            t1 = self.totals(dict(cur, **{key: new}))[0]
            got = []
            for s in hits:
                a0, a1 = t0.get(s) or 0, t1.get(s) or 0
                d = min(a1, caps[s]) - min(a0, caps[s]) if caps.get(s) is not None else a1 - a0
                if d > EPS:
                    got.append((levels[s], -d, order[s], s))
            if not got:
                continue
            lv = min(g[0] for g in got)
            _lv, _d, n, s = min(g for g in got if g[0] == lv)
            g = judge.gain(slot, key, judge.with_inserts(new), base)
            rank = (lv, craftcore.Core.order_key(g), n)
            if best is None or rank < best[0]:
                best = (rank, s, a['name'], new, itemstats._number(t0.get(s) or 0), itemstats._number(t1.get(s) or 0))
        return best[1:] if best else None

    def find_sure(self, slot):
        """К4: «наверняка» строки «Поиска» слота (find_of: state sure) — без её счёта: белый предмет базы, что «Поиск»
        перебирает (названная планом или защитой — она одна; иначе — базы класса, что падают герою), как есть лучше
        надетого как есть (Core.versus — та же мера, что у odds: начало само удача). Один признак «на замену наверняка»
        у «Поиска» и у окна: сфере и руне роста слот не годится, редкий шаг надетому уступает «на замену». Раз на Desk."""
        got = self._find_sure.get(slot)
        if got is None:
            got = self._find_sure[slot] = self._sure_of(slot)
        return got

    def _sure_of(self, slot):
        key = self.keys.get(slot)
        worn = (self.worn.get(key) or {}).get('item')
        if worn is None or self.nothing_sought(slot) or worn.get('rarity') == 'unique':
            return False
        sb = self.slot_base(slot)
        if not sb or not sb.get('base'):
            return False
        for base in self.sought(sb):
            white = self.find_white(base, worn)
            if white is not None and self.for_found(slot, key, white).core.versus(slot, key, white, worn) == 'better':
                return True
        return False

    def orb_off(self):
        """Задание 38, правило 2.3: места, чей надетый ядро называет «на замену» до «Нужд» (чистая база слота после верных
        шагов лучше надетого наверняка — Core.answer kind change; сравнение без вставок): Сферу астромантии они не получают
        (руну в уже пустое гнездо — как было). Множество мест."""
        if self._orb_off is None:
            out = set()
            for key, item in self.items():
                slot = self.slot_of_key(key)
                # К4: и слот, которому «Поиск» говорит «наверняка» (find_sure)
                if slot and ((self.core.answer(slot, key, item) or {}).get('kind') == 'change'
                             or self.find_sure(slot)):
                    out.add(key)
            self._orb_off = out
        return self._orb_off

    def _rune_body(self, name, item):
        """Запись вставки name для этого предмета в данных игры: {stats, vals, lines} её категории. None — не годится."""
        for a in (self.cat.get('augments') or {}).values():
            if a.get('name') == name:
                for category, body in (a.get('on') or {}).items():
                    if body.get('vals') and gamedata.augment_fits(category, item.get('cls_id'), item.get('tags'), a.get('on')):
                        return body
        return None

    def price_words(self, lost):
        """Цена средства словами: что герой теряет в статах билда — «энергощит 1389 → 1351» (до двух, по важности у
        билда). None — в статах билда не теряет ничего. Сокращение прописными (японское «ES») остаётся как есть."""
        names = [self.say(s, True) if self.own(s) else self.stat_name(s, short=True) for s, _a, _b in (lost or ())[:2]]
        # у свойства игры «было → стало» — на месте его числа (i18n.beside, задание 2 stat-props)
        out = [i18n.beside(name if self.own(s) or name.isupper() else self.game.low(name), '%g → %g' % (a, b))
               for name, (s, a, b) in zip(names, lost or ())]
        return i18n.join(' · ', out) if out else None

    def _best_swap(self, sid, rest, cur, given, free=False):
        """Руна на место руны для нужды sid (нехватка rest): гнездо надетого и что это даст; cur — назначенные
        замены, given — прибавки других средств. Годится гнездо, чья потеря не открывает дыру и не углубляет чужую нужду
        (счёт holes); вставку, которую данные не объясняют, не трогают. Порядок: одна руна закрывает → меньше потеря →
        порядок слотов; free — только без потерь. {fix, key, item} или None."""
        tot0, caps = self.totals(cur or None)
        moot = self.moot()
        best = None
        for n, (key, item) in enumerate(self.items(cur or None)):
            seen = set()
            for part in self._rune_parts(item):
                if not part['name'] or not part['sure'] or (part['mod'], part['line']) in seen:
                    continue
                seen.add((part['mod'], part['line']))           # одинаковые вставки одной строки равны
                if self._blocked('swap', key, item, sid, part):
                    continue
                own = self._value(dict(item, mods=[_part_mod(item, part)], plain=[]), self.cat, sid)
                cands = [c for c in self._runes(sid, item.get('cls_id'), item.get('tags'))
                         if (self.level is None or c[2] <= self.level) and c[1] > own]
                got = self.senior(cands)
                body = self._rune_body(got[0], item) if got else None
                new = rune_swap(self.cat, item, part, body) if body else None
                if new is None:
                    continue
                tot1, _ = self.totals(dict(cur, **{key: new}))
                gain = itemstats._number((tot1.get(sid) or 0) - (tot0.get(sid) or 0))
                if gain <= 0:
                    continue
                also, fits = {}, True
                for s, cap in caps.items():
                    if s in moot or s == sid:
                        continue
                    a, b = (tot0.get(s) or 0) + given.get(s, 0), (tot1.get(s) or 0) + given.get(s, 0)
                    if min(a, cap) - min(b, cap) > 0 and b < cap:
                        fits = False
                        break
                    if b != a:
                        also[s] = b - a
                if not fits:
                    continue
                lost = [(s, tot0.get(s) or 0, tot1.get(s) or 0) for s in self.core.want_of(self.slot_of_key(key))
                        if s not in caps and (tot1.get(s) or 0) < (tot0.get(s) or 0)]
                if free and lost:
                    continue
                rank = (gain < rest, len(lost), max([(a - b) / float(a) for _s, a, b in lost if a] or [0]), -gain, n)
                if best is None or rank < best[0]:
                    known = part['exact'] and not item['mods'][part['mod']].get('vague')
                    fix = {'what': 'swap', 'tool': got[0], 'key': key, 'stat': sid, 'lo': gain, 'hi': gain,
                           'out': part['name'] if known else part['kin'], 'lost': lost, 'also': also}
                    best = (rank, {'fix': fix, 'key': key, 'item': new})
        return best[1] if best else None

    def _essences(self, sid, item):
        """Сущности на синий, что дают стат наверняка: [(название, от, до, уровень свойства)]. Требование уровня
        героя — 0,8 × уровень свойства (heroLevel); уровня предмета сущность не требует (в игре не проверено)."""
        if item.get('rarity') != 'magic' or item.get('corrupted') or sid in self.no_gear:
            return []
        thing = craftplan.copied_item(self.cat, item)
        base = self.game.base_of(thing)
        page = craftplan.page_of(self.cat, base) if base else None
        if not thing or not page:
            return []
        return self._surely(sid, item, page, craftplan.state(self.game, thing, page)['taken'])

    def _surely(self, sid, item, page, taken=frozenset()):
        """Сущности страницы page для синего предмета item, что дают стат sid наверняка (_essences); taken — роды свойств,
        которые на нём уже стоят."""
        k = self.rule.get('heroLevel') or 0.8
        out = []
        for x in craftplan.sure_essences(page, taken):
            if x.get('removes') or x.get('alloy') or not self.falls(x.get('essence')):
                continue
            r = self.game.span(x, sid)
            if not r or r[0] is None:
                continue
            if self.level and int(x['lvl'] * k) > self.level:
                continue
            self._erec[(id(item), x['essence'])] = x
            out.append((x['essence'], r[0], r[1], x['lvl']))
        return out

    def _essence_cands(self, sid, item, key, swap=None):
        """Чем закрыть стат sid на синем предмете места key (_essences): от и до — сколько получит герой, с долей бонусов
        предмета (share)."""
        s = self.share(key, item.get('cls_id'), swap)
        return [(name, hands.number(self.cat, sid, lo, s), hands.number(self.cat, sid, hi, s), lvl)
                for name, lo, hi, lvl in self._essences(sid, item) if not s or s[0]]

    def by_build(self, stats):
        """Статы по важности у билда: порядок статов этапа (что важно — говорит билд), чего в нём нет — потом, по порядку
        таблицы статов."""
        rank = {sid: n for n, sid in enumerate(self.want)}
        rank.update({sid: len(self.want) + n for n, sid in enumerate(self.order) if sid not in rank})
        for sid in self.want:           # свойства, из которых собран «Урон оружия», — на его месте, по порядку плана
            parts = (self.table.get(sid) or {}).get('parts') or ()
            rank.update({p: rank[sid] + (n + 1) / (len(parts) + 1.0) for n, p in enumerate(parts) if p not in self.want})
        return sorted(stats, key=lambda s: rank.get(s, len(rank)))

    def worded(self, sid, rec):
        """Каким статом назвать в тексте то, что строка rec (запись страницы весов) даёт стату sid. «Урон оружия» собран из
        нескольких свойств вещи (weapondmg.measured): меряют им, а строку зовут её свойством — «скорость атаки от 5%», а не
        «урон оружия от 5%». Стат, что приходит герою через другой стат предмета (Core.sources), — тем, что в строке:
        «энергетический щит от +30», а не «уклонение». Остальные — сам стат."""
        ids = [x[0] for x in (rec or {}).get('st') or ()]
        part = weapondmg.part_for(self.cat, sid, ids)
        return part if part != sid else self.core.carrier(sid, ids)

    def worded_all(self, sids, rec):
        return list(dict.fromkeys(self.worded(sid, rec) for sid in sids))

    def solve(self, lacks, swap=None):
        """Чем закрыть нужды lacks ({стат: нехватка}) наверняка; swap — надеть другой предмет. {стат: [{what — rune |
        essence | swap, tool, key, lo, hi}]}: гнездо и синий — одной нужде, первой важнейшей билду; руна раньше
        сущности; нет ни того, ни другого — руна на место руны (_best_swap: out, lost, also)."""
        swap = swap if isinstance(swap, dict) else ({swap[0]: swap[1]} if swap else {})
        # гнёзда: свободные — раньше сущностей; что можно добавить Сферой астромантии, — после них (задание 38: «меньше
        # сфер», как в точном переборе «Нужд»): [место, предмет, сколько, сфера или None]
        orb = sockets.orb(self.cat)
        holes = [[key, item, n, None] for key, item, n in self._sockets(swap)]
        holes += [[key, sockets.with_socket(self.cat, item), n, orb] for key, item, n in self._orb_sockets(swap)]
        holes = [h for h in holes if h[1] is not None]
        magic = {key: item for key, item in self.items(swap) if item.get('rarity') == 'magic' and not item.get('corrupted')}
        cur, given = dict(swap), {}         # предметы с назначенными заменами рун; прибавки остальных средств
        out = {}
        for sid in self.by_build(lacks):
            rest, fixes = lacks[sid], []
            def fill(rest, orbs, sid=sid, fixes=fixes):
                for h in holes:
                    if rest <= 0:
                        break
                    key, item, n, ob = h
                    if bool(ob) != orbs or n <= 0 or self._blocked('rune', key, item, sid):
                        continue
                    while n > 0 and rest > 0:
                        got = self.senior(self._rune_cands(sid, item, key, swap))
                        if not got:
                            break
                        fixes.append(dict({'what': 'rune', 'tool': got[0], 'key': key, 'stat': sid, 'lo': got[1],
                                           'hi': got[1]}, **({'orb': ob} if ob else {})))
                        given[sid] = given.get(sid, 0) + got[1]
                        rest -= got[1]
                        n -= 1
                    h[2] = n
                return rest
            rest = fill(rest, False)
            for key in list(magic):
                if rest <= 0:
                    break
                if self._blocked('essence', key, magic[key], sid):
                    continue
                got = self.senior(self._essence_cands(sid, magic[key], key, swap))
                if got:
                    fixes.append({'what': 'essence', 'tool': got[0], 'key': key, 'stat': sid, 'lo': got[1], 'hi': got[2],
                                  'rec': self._erec.get((id(magic[key]), got[0]))})
                    given[sid] = given.get(sid, 0) + got[1]
                    rest -= got[1]
                    magic.pop(key)
            rest = fill(rest, True)         # задание 38: гнёзда Сферы астромантии — после сущностей
            # руна на место руны. Заменой, за которую герой платит ростом, нужду закрывают, а не «подтягивают»: не
            # закрылась — остаются только замены без цены (руна того же стата посильнее, ненужная вставка)
            before = (dict(cur), rest)
            for free in (False, True):
                took = []
                for _ in range(6):
                    got = self._best_swap(sid, rest, cur, given, free) if rest > 0 else None
                    if not got:
                        break
                    took.append(got['fix'])
                    cur[got['key']] = got['item']
                    rest -= got['fix']['lo']
                if rest <= 0 or not any(f['lost'] for f in took):
                    break
                cur.clear()
                cur.update(before[0])
                rest = before[1]
            fixes += took
            out[sid] = fixes
        return out

    def _blocked(self, kind, key, item, sid, part=None):
        """Задание 10: средство места key (руна в гнездо, сущность на синий, руна на место руны part) нужде sid не отдают —
        стата нет в списке слота или средство нужно стату выше по нему (Core.above). У плана без списков — False."""
        if not self.core.lists:
            return False
        if kind == 'essence':
            cands = self._essence_cands(sid, item, key)
        else:
            cands = [(c[0], c[1], c[1], c[2]) for c in self._rune_cands(sid, item, key)]
        r = {'kind': kind, 'key': key, 'item': item, 'part': part, 'opts': {sid: {'cands': cands}}}
        return self.core.above(r, sid)

    def res_icon(self, name):
        """Картинка ресурса — сферы, сущности, руны и другой вставки, предзнаменования, кости — по английскому названию:
        имя файла (каталог: craft.icons; качает catalog/fetch_icons.py, вид currency), только если файл есть. None — нет."""
        rec = ((self.cat.get('craft') or {}).get('icons') or {}).get(name) if isinstance(name, str) else None
        icon = (rec or {}).get('icon')
        return icon if icon and icon in self.icons else None

    def icons_of(self, names):
        """Значки ресурсов, названных к трате: [{name — название клиента, icon}] — только у тех, чья картинка есть;
        страница ставит значок перед названием, строка без значков — как была."""
        out = []
        for x in names or ():
            icon = self.res_icon(x)
            if icon:
                out.append({'name': self.game.name(x), 'icon': icon})
        return out

    def next_icons(self, steps):
        """Значки ресурсов строки «дальше: …» — по шагам, как их называет tool (без предзнаменований)."""
        omens = self.omen_names()
        out = []
        for s in steps or ():
            uses = [x for x in s.get('uses') or () if x]
            if s['act'] not in ('catch', 'clear'):
                uses = [x for x in uses if x not in omens] or uses
            out += [x for x in self.icons_of(uses) if x['icon'] not in {y['icon'] for y in out}]
        return out

    def base_icon(self, base):
        """Картинка базы (art-…) по её записи каталога — только если файл есть. None — нет."""
        icon = (base or {}).get('icon')
        return icon if icon and icon in self.icons else None

    def fix_row(self, f):
        """Средство «Нужд» строкой страницы: {what, tool, where, key, stat, lo, hi, icons}; у руны на место руны —
        out и price; on — надетый предмет, на который средство встаёт: {name — база (у уникального — имя), icon}
        (задание 21, Б: куда — рисунком и названием предмета, а не словом слота)."""
        row = {k: v for k, v in f.items() if k not in ('rec', 'lost', 'also', 'orb')}
        # задание 38: в добавляемое гнездо — два средства, Сфера астромантии и руна («Сфера астромантии + Большая руна …»)
        names = [f['orb'], f['tool']] if f.get('orb') else [f['tool']]
        row.update(where=self.slot_name(self.slot_of_key(f['key'])),
                   tool=i18n.join(' + ', [self.game.name(x) for x in names]) if f.get('orb') else self.game.name(f['tool']),
                   icons=self.icons_of(names))
        if f['what'] == 'swap':
            row.update(out=self.game.name(f['out']), price=self.price_words(f.get('lost')))
        item = (self.worn.get(f['key']) or {}).get('item')
        if item is not None:
            row['on'] = {'name': self.worn_base(item), 'icon': gamedata.item_icon(self.cat, item, self.icons)}
        return row

    def slot_of_key(self, key):
        """Слот места key; место гнезда самоцвета («jewels/<узел>») — слот самоцветов: мест у него столько, сколько у героя
        взято гнёзд (slot_places)."""
        for slot, places in self.slot_places.items():
            if key in places:
                return slot
        return next((s for s, k in self.keys.items() if k == key), None)

    def ref_place(self, slot):
        """Место, с которым меряют находку слота с несколькими местами (самоцветы — кусок 3): пустое гнездо (меньший
        номер), иначе самый слабый вставленный — тот, без которого герой теряет меньше всего (Core.gain против пустого
        места, порядок важности Core.order_key; при равных — больший номер). Так же выбирает гнездо окно сравнения
        (server._jewel_rows: пустое, иначе то, где находка даёт больше всего)."""
        places = self.slot_places.get(slot) or []
        empty = [k for k in places if not (self.worn.get(k) or {}).get('item')]
        if empty or not places:
            return empty[0] if empty else self.keys.get(slot)
        rank = [(craftcore.Core.order_key(self.core.gain(slot, k, self.worn[k]['item'], None)), n, k) for n, k in enumerate(places)]
        return max(rank, key=lambda x: (x[0], x[1]))[2]

    def row_key(self, r):
        """Место строки окна: у слота с несколькими местами (гнёзда самоцветов) — место строки (r.key), у прочих — место
        слота (keys), как было."""
        return r.get('key') if r.get('slot') in self.slot_places and r.get('key') else self.keys.get(r.get('slot'))

    def place_name(self, slot, key):
        """Имя места для строки: у слота с одним местом — имя слота, у гнезда самоцвета — «Гнездо N» (номер на весь план)."""
        if key in (self.slot_places.get(slot) or ()):
            n = next((sp['n'] for sp in (self.at.get('jewels') or {}).get('spots') or () if sp['key'] == key), None)
            if n is not None:
                return tr('Гнездо %d') % n
        return self.slot_name(slot)

    def slot_name(self, slot):
        return next((s.get('name') or s['id'] for s in self.at.get('slots') or [] if s['id'] == slot), slot)

    # --- раздача надёжных средств (заход 7, Б) --------------------------------------------------------------------------

    def _swap_opt(self, key, item, part, sid, tot, caps, moot, lacks):
        """Руна стата sid на место вставки part надетого места key — вариант для assign или None: сильнейшая руна,
        что встанет, её прибавка, потеря у статов с пределом (loss) и у билда (цена). Вставку, чья потеря углубит
        другую нужду или которую данные не объясняют, не трогают."""
        own = self._value(dict(item, mods=[_part_mod(item, part)], plain=[]), self.cat, sid)
        cands = [c for c in self._runes(sid, item.get('cls_id'), item.get('tags'))
                 if (self.level is None or c[2] <= self.level) and c[1] > own]
        if not cands:
            return None
        top = max(cands, key=lambda c: (c[1], -c[2]))
        body = self._rune_body(top[0], item)
        new = rune_swap(self.cat, item, part, body) if body else None
        if new is None:
            return None
        tot1, _ = self.totals({key: new})
        gain = itemstats._number((tot1.get(sid) or 0) - (tot.get(sid) or 0))
        if gain <= 0:
            return None
        loss = {}
        for s in caps:
            d = (tot.get(s) or 0) - (tot1.get(s) or 0)
            if s == sid or s in moot or d <= EPS:
                continue
            if s in lacks:
                return None
            loss[s] = d
        lost = [(s, tot.get(s) or 0, tot1.get(s) or 0) for s in self.core.want_of(self.slot_of_key(key))
                if s not in caps and (tot1.get(s) or 0) < (tot.get(s) or 0)]
        return {'gain': gain, 'hi': gain, 'loss': loss, 'room': {}, 'priced': bool(lost),
                'cands': [(c[0], c[1] - own, c[1] - own, c[2]) for c in cands]}

    def _new_opts(self, sid, tot, caps, moot):
        """Новый предмет под нужду sid наверняка — у слотов без своей цели (кольцо, пояс): та же база со своим
        свойством (нижняя граница броска: like_for_like) или любая; Сфера превращения → сильнейшая сущность стата, что
        падает и по уровню годится. [{slot, name, n, key, gain — прибавка за вычетом надетого, hi, loss, room — границы
        своего свойства, priced / lost — цена в статах билда, ess, page, worn, base, span, share}]. Прибавка, потери и границы —
        числами героя, с долей бонусов предмета (share); ess и span — числами самого предмета."""
        out = []
        for n, s in enumerate(self.at.get('slots') or []):
            slot = s['id']
            found = self.carried(sid, slot)
            sb = self.slot_base(slot) if (found.get('affix') or found.get('implicit')) else None
            if not sb or not herostats.may_carry(self.where, sid, slot, sb['cls']):
                continue
            k = self.key_of(slot, sb['cls'], sb['page'], sb['item'], self.ilvl)
            if sb['fact'] or (k and k['can']):
                continue
            like, same, span = self.like_for_like(sb['item'], slot)
            page = (craftplan.page_of(self.cat, basepick.of_item(self.cat, sb['item'])) if same else None) or sb['page']
            ess = self.essence_for(page, sid, float('-inf'), strongest=True)
            if not ess:
                continue
            key = self.keys.get(slot)
            part = self.share(key, sb['cls'])
            if part and not part[0]:
                continue                    # бонусы предмета этого места — не герою
            give = lambda x, v, part=part: hands.number(self.cat, x, v, part)      # noqa: E731
            then, _ = self.totals((key, like))
            d = (then.get(sid) or 0) - (tot.get(sid) or 0)
            gain = itemstats._number(give(sid, ess[1]) + d)
            if gain <= 0:
                continue
            low, top, _w = span.get(sid) or (0, 0, 0)
            loss = {x: (tot.get(x) or 0) - (then.get(x) or 0) for x in caps
                    if x != sid and x not in moot and (then.get(x) or 0) < (tot.get(x) or 0) - EPS}
            # цена — что герой теряет в статах билда со снятым надетым сверх того, что вернёт новая та же база (слот пуст,
            # надетое не запомнено, на снятом нужного билду нет — цены нет; решение ведущей, заход 7)
            lost = [(x, tot.get(x) or 0, then.get(x) or 0) for x in self.core.want_of(slot)
                    if x not in caps and (then.get(x) or 0) < (tot.get(x) or 0) - EPS]
            out.append({'slot': slot, 'name': s.get('name') or slot, 'n': n, 'key': key, 'gain': gain,
                        'hi': itemstats._number(give(sid, ess[2]) + d + (give(sid, top) - give(sid, low))), 'loss': loss,
                        'room': {x: (give(x, lo), give(x, hi)) for x, (lo, hi, _v) in span.items() if hi > lo and x in caps},
                        'priced': bool(lost), 'lost': lost, 'ess': ess, 'page': page, 'worn': itemstats._number(-d),
                        'span': span, 'share': part,
                        'base': self.game.item_base(sb['item']) if same and sb['item'].get('base_en') else None})
        return out

    def _res_needs(self, lacks):
        """Надёжные средства под нужды lacks по одному: гнездо (руна), синий надетый (сущность), вставка (руна на
        место руны), слот (новый предмет). [{kind, key, slot, part, group — одинаковые средства подряд, opts — {стат:
        {gain, hi, loss, room, priced, cands}}}]; порядок — гнёзда, сущности, замены, новые, внутри — порядок слотов."""
        tot, caps = self.totals()
        moot = self.moot()
        needs = self.by_build(list(lacks))
        out = []
        for key, item, n in self._sockets():
            opts = {}
            for sid in needs:
                cands = self._rune_cands(sid, item, key)
                if cands:
                    top = max(cands, key=lambda c: (c[1], -c[2]))
                    opts[sid] = {'gain': top[1], 'hi': top[1], 'loss': {}, 'room': {}, 'priced': False,
                                 'cands': [(c[0], c[1], c[1], c[2]) for c in cands]}
            if opts:
                out += [{'kind': 'rune', 'key': key, 'group': ('rune', key), 'opts': opts} for _ in range(n)]
        # задание 38: гнёзда, что можно добавить Сферой астромантии, — то же свободное гнездо с ценой одной сферы, после
        # свободных (правило 2.2); предмет с новым гнездом (item) — для Core.above
        orb = sockets.orb(self.cat)
        for key, item, n in self._orb_sockets():
            new = sockets.with_socket(self.cat, item)
            if new is None:
                continue
            opts = {}
            for sid in needs:
                cands = self._rune_cands(sid, item, key)
                if cands:
                    top = max(cands, key=lambda c: (c[1], -c[2]))
                    opts[sid] = {'gain': top[1], 'hi': top[1], 'loss': {}, 'room': {}, 'priced': False,
                                 'cands': [(c[0], c[1], c[1], c[2]) for c in cands]}
            if opts:
                out += [{'kind': 'rune', 'key': key, 'orb': orb, 'item': new, 'group': ('orb', key), 'opts': opts}
                        for _ in range(n)]
        for key, item in self.items():
            if item.get('rarity') != 'magic' or item.get('corrupted'):
                continue
            opts = {}
            for sid in needs:
                cands = self._essence_cands(sid, item, key)
                if cands:
                    top = max(cands, key=lambda c: (c[1], c[2], c[3]))
                    opts[sid] = {'gain': top[1], 'hi': top[2], 'loss': {}, 'room': {}, 'priced': False,
                                 'cands': [(c[0], c[1], c[2], c[3]) for c in cands]}
            if opts:
                out.append({'kind': 'essence', 'key': key, 'group': ('essence', key), 'opts': opts})
        for key, item in self.items():
            groups = {}
            for part in self._rune_parts(item):
                if part['name'] and part['sure']:
                    groups.setdefault((part['mod'], part['line'], part['name'], tuple(part['vals'])), []).append(part)
            for g, parts in groups.items():
                opts = {}
                for sid in needs:
                    got = self._swap_opt(key, item, parts[0], sid, tot, caps, moot, lacks)
                    if got:
                        opts[sid] = got
                if opts:
                    out += [{'kind': 'swap', 'key': key, 'part': p, 'group': ('swap', key) + g, 'opts': opts} for p in parts]
        news = {}
        for sid in needs:
            for w in self._new_opts(sid, tot, caps, moot):
                news.setdefault(w['slot'], {})[sid] = w
        for s in self.at.get('slots') or []:
            if s['id'] in news:
                out.append({'kind': 'new', 'key': self.keys.get(s['id']), 'slot': s['id'], 'group': ('new', s['id']),
                            'opts': news[s['id']]})
        if self.core.lists:
            # «нужды раньше порядка» убраны (задание 10): средство — нужде, чей стат есть в списке слота средства, и только
            # если оно не нужно стату выше по этому списку (Core.above)
            keep = []
            for r in out:
                r['opts'] = {sid: o for sid, o in r['opts'].items() if not self.core.above(r, sid)}
                if r['opts']:
                    keep.append(r)
            out = keep
        return out

    def assign(self, lacks):
        """Раздача надёжных средств нуждам lacks — точный перебор ядра (Core.split): больше закрыто → меньше потерь →
        меньше гнёзд → меньше средств; средство с ценой — только закрытой нужде; нужде с низшим приоритетом — остатки
        без цены. {fixes, news, left — нехватка после всех, drop, plan, cur — замены рун по очереди}."""
        tot, caps = self.totals()
        moot = self.moot()
        needs = self.by_build(list(lacks))
        late = {s: v for s, v in lacks.items() if s in self.late()}
        main = {s: v for s, v in lacks.items() if s not in late}
        res = self._res_needs(lacks)
        n = len(res)
        plan = [None] * n
        if main:
            got, _after, _key = self.core.split(res, main)
            for s, idx in got.items():
                for i in idx:
                    plan[i] = s
        if late:
            free = {i for i in range(n) if plan[i] is None and not self.core.higher_use(res[i])}
            got, _after, _key = self.core.split(res, late, allowed=free)
            for s, idx in got.items():
                for i in idx:
                    plan[i] = s

        def spare(s, more=0):
            return max(0, (tot.get(s) or 0) + more - caps[s])

        mine = {s: [res[i] for i in range(n) if plan[i] == s] for s in needs}
        lost, head = {}, {}
        for i, r in enumerate(res):
            if plan[i] is not None:
                for x, v in r['opts'][plan[i]]['loss'].items():
                    lost[x] = lost.get(x, 0) + v
                for x, (lo, hi) in r['opts'][plan[i]]['room'].items():
                    head[x] = head.get(x, 0) + hi - lo
        # средства на надетом: сорт — старший из падающих; замены рун — по очереди, на предмете после прежних замен
        fixes, cur = {}, {}
        for s in [x for x in self.order if x in mine]:
            for r in mine[s]:
                if r['kind'] == 'new':
                    continue
                c = self.senior(r['opts'][s]['cands'])
                item = (self.worn.get(r['key']) or {}).get('item')
                if r['kind'] == 'rune':
                    fixes.setdefault(s, []).append(dict({'what': 'rune', 'tool': c[0], 'key': r['key'], 'stat': s, 'lo': c[1],
                                                         'hi': c[1]}, **({'orb': r['orb']} if r.get('orb') else {})))
                elif r['kind'] == 'essence':
                    fixes.setdefault(s, []).append({'what': 'essence', 'tool': c[0], 'key': r['key'], 'stat': s, 'lo': c[1],
                                                    'hi': c[2], 'rec': self._erec.get((id(item), c[0]))})
                elif r['kind'] == 'swap':
                    f = self._swap_fix(r, s, c, cur, caps, moot)
                    if f:
                        fixes.setdefault(s, []).append(f)
        # новые предметы: порог броска собственного свойства, что покрывает потерю сверх запаса над пределом; потом — бросок
        # повыше у стата самой нужды, если без него она не закрыта («огонь от 26%»)
        gave = {s: sum(f['lo'] for f in fixes.get(s) or ()) + sum(r['opts'][s]['gain'] for r in mine[s] if r['kind'] == 'new')
                for s in needs}
        cover = {x: v - spare(x, gave.get(x, 0)) for x, v in lost.items() if v - spare(x, gave.get(x, 0)) > EPS}
        drop = {x: v - cover.get(x, 0) for x, v in lost.items() if x in lacks}
        news, floors = {}, {}
        for i, r in enumerate(res):
            s = plan[i]
            if s is None or r['kind'] != 'new':
                continue
            f = floors.setdefault(id(r), {})
            for x, (lo, hi) in r['opts'][s]['room'].items():
                use = min(cover.get(x, 0), hi - lo)
                if use > EPS:
                    f[x] = lo + use
                    cover[x] -= use
        left = {}
        for s in needs:
            have = gave[s]
            rest = lacks[s] - have
            for r in mine[s]:
                if r['kind'] != 'new':
                    continue
                o = r['opts'][s]
                more = 0
                if rest > EPS and s in o['room']:
                    lo, hi = o['room'][s]
                    now = floors[id(r)].get(s, lo)
                    more = min(rest, hi - now)
                    if more > EPS:
                        floors[id(r)][s] = now + more
                        rest -= more
                news.setdefault(s, []).append(self._new_way(o, s, floors[id(r)], more, lacks[s] - have + o['gain']))
            if rest > EPS:
                left[s] = itemstats._number(rest)
        return {'fixes': fixes, 'news': news, 'left': left, 'res': res, 'plan': plan, 'cur': cur,
                'drop': {x: itemstats._number(v) for x, v in drop.items() if v > EPS}}

    def _swap_fix(self, r, sid, c, cur, caps, moot):
        """Руна c на место вставки ресурса r — на предмете после прежних замен (cur дополняется): прибавка, цена и
        что меняется у других статов с пределом. Средство «Нужд» (what: swap) или None."""
        key = r['key']
        item = cur.get(key) or (self.worn.get(key) or {}).get('item')
        parts = [p for p in self._rune_parts(item) if p['name'] == r['part']['name'] and p['sure']]
        part = next((p for p in parts if tuple(p['vals']) == tuple(r['part']['vals'])), parts[0] if parts else None)
        body = self._rune_body(c[0], item) if part else None
        new = rune_swap(self.cat, item, part, body) if body else None
        if new is None:
            return None
        tot0, _ = self.totals(dict(cur) or None)
        cur[key] = new
        tot1, _ = self.totals(dict(cur))
        gain = itemstats._number((tot1.get(sid) or 0) - (tot0.get(sid) or 0))
        lost = [(s, tot0.get(s) or 0, tot1.get(s) or 0) for s in self.core.want_of(self.slot_of_key(key))
                if s not in caps and (tot1.get(s) or 0) < (tot0.get(s) or 0)]
        also = {s: (tot1.get(s) or 0) - (tot0.get(s) or 0) for s in caps
                if s != sid and s not in moot and abs((tot1.get(s) or 0) - (tot0.get(s) or 0)) > EPS}
        known = part['exact'] and not item['mods'][part['mod']].get('vague')
        return {'what': 'swap', 'tool': c[0], 'key': key, 'stat': sid, 'lo': gain, 'hi': gain,
                'out': part['name'] if known else part['kin'], 'lost': lost, 'also': also}

    def _new_way(self, o, sid, floors, more, lack):
        """Новый предмет, назначенный нужде sid (вариант _new_opts), — в виде new_item_ways (+ lack — сколько ему
        закрыть)."""
        span = o['span']            # пороги floors — числами героя, «ждать от N» — числом самого предмета
        own_need = [{'stat': x, 'min': itemstats._number(hands.number_for(floors[x], o['share'])), 'lo': span[x][0],
                     'hi': span[x][1], 'worn': span[x][2]} for x in self.by_build(list(floors))]
        share = 1.0
        for x in own_need:
            share *= (x['hi'] - x['min'] + 1) / float(x['hi'] - x['lo'] + 1)
        floor, _top = self.need_floor(o['page'], sid, self.ilvl, o['worn'], lack, o['share'])
        lo = itemstats._number(o['gain'] + more)
        return {'slot': o['slot'], 'name': o['name'], 'key': o['key'], 'essence': o['ess'], 'floor': floor, 'worn': o['worn'],
                'base': o['base'], 'page': o['page'], 'lo': lo, 'hi': max(lo, o['hi']), 'gain': lo, 'own': False,
                'ownNeed': own_need, 'share': share, 'n': o['n'], 'lack': itemstats._number(lack), 'lost': o.get('lost') or []}

    def needs(self):
        """Блок «Нужды»: строка на стат с пределом, порядком таблицы статов: {id, name, total, cap, state — open | closed
        | moot, lack | over, fixes — средства сильнейшим первым, after — {lo, hi} после всех, rest / restText, alts,
        node}. Средства делит assign; мир после них — world_of."""
        if self._needs is not None:
            return self._needs
        self._pre = {}
        tot, caps = self.totals()
        moot = self.moot()
        rows, lacks = [], {}
        reserve = self.reserve()
        for sid in self.order:
            cap = caps.get(sid)
            if cap is None or sid not in self.table:
                continue
            total = tot.get(sid) or 0
            if sid in reserve and total >= cap:
                continue        # дух — строкой, только когда умениям на шаге его не хватает («Дух 250 из 300»)
            row = dict({'id': sid, 'name': self.stat_name(sid, short=True), 'total': total, 'cap': cap,
                        'unit': (self.table.get(sid) or {}).get('unit') or ''}, **self.said(sid, True))
            if sid in moot:
                row.update(state='moot', node=moot[sid]['name'])
            elif total < cap:
                row.update(state='open', lack=cap - total)
                lacks[sid] = cap - total
                if sid in self.late():
                    row['late'] = self.late()[sid]['name']
            else:
                row.update(state='closed', over=total - cap)
            rows.append(row)
        plan = self.assign(lacks)
        self._world = self.world_of(plan)
        by_id = {r['id']: r for r in rows}
        self._extra, self._new, self._after = {}, [], {}
        hosts, used, taken = set(), set(), set()
        need_of, ways_of = {}, {}
        for row in rows:
            if row['state'] != 'open':
                continue
            sid = row['id']
            got = plan['fixes'].get(sid) or []
            fixes = [self.fix_row(f) for f in got]
            for f in got:
                self._pre.setdefault(f['key'], []).append(self.fix_step(f))
                self._extra[sid] = self._extra.get(sid, 0) + f['lo']
                # руна на место руны меняет и другие статы с пределом (сняли руну огня, пока огонь сверх предела) — в счёт
                for s, dv in (f.get('also') or {}).items():
                    self._extra[s] = self._extra.get(s, 0) + dv
                hosts.add(self.slot_of_key(f['key']))
            for w in plan['news'].get(sid) or ():
                name = w['essence'][0]
                # цена нового предмета — в его строке, как у руны на место руны («здоровье 1101 → 1033»)
                fixes.append({'what': 'new', 'tool': self.game.name(name), 'where': w['name'], 'base': w['base'],
                              'own': self.own_words(w['ownNeed']), 'key': w['key'], 'stat': sid,
                              'icons': self.icons_of([name]), 'lo': w['lo'], 'hi': w['hi'],
                              'price': self.price_words(w.get('lost'))})
                self._new.append((w['slot'], sid, w['lo']))
                used.add(w['slot'])
                need_of.setdefault(w['slot'], []).append(sid)
                ways_of.setdefault(sid, []).append(w)
            # сильнейшее средство — первым (Б.1: «сильнейшее, потом следующее»)
            fixes.sort(key=lambda f: -f['lo'])
            row['fixes'] = fixes
            drop = plan['drop'].get(sid, 0)
            lo = row['total'] + sum(f['lo'] for f in fixes) - drop
            if fixes:
                row['after'] = {'lo': lo, 'hi': row['total'] + sum(f['hi'] for f in fixes) - drop}
            self._after[sid] = lo
            row['rest'], row['restText'], row['alts'], row['others'] = [], '', [], []
        # остаток после надёжных средств закроет на удачу новый предмет слота без назначенного средства, чья замена не
        # откроет дыру; остальные годные слоты (и свободные под ту же сущность) — серой строкой
        extra = dict(self._extra)
        for _slot, s, lo in self._new:
            extra[s] = extra.get(s, 0) + lo
        left = plan['left']
        for sid in self.by_build([r['id'] for r in rows if r['state'] == 'open']):
            row = by_id[sid]
            alts = []
            if sid in left and sid not in self.late():
                ways = [dict(w, lack=left[sid]) for w in
                        self.new_item_ways(sid, left[sid], exclude=hosts | used | taken, extra=extra) if not w['essence']]
                ways_of.setdefault(sid, []).extend(ways)
                if ways:
                    taken.add(ways[0]['slot'])
                    row['rest'] = [ways[0]['name']]
                    row['restText'] = i18n.join(tr(' или '), row['rest'])
                    need_of.setdefault(ways[0]['slot'], []).append(sid)
                    alts = ways[1:]
            if plan['news'].get(sid):
                alts = self._spare_ways(plan, sid, lacks, hosts | used | taken)
                ways_of.setdefault(sid, []).extend(alts)
            row['others'] = [w['name'] for w in alts]
            row['alts'] = [{'where': w['name'], 'base': w['base'], 'own': self.own_words(w['ownNeed']),
                            'lo': w['lo'], 'hi': w['hi']} for w in alts]
        self._rest = dict(left)
        self._need_of, self._ways = need_of, ways_of
        self._needs = rows
        return rows

    def _spare_ways(self, plan, sid, lacks, busy):
        """Свободные слоты, где новый предмет с той же сущностью закрыл бы то же, что назначенный нужде sid, —
        серой строкой «или: …»; замена не углубляет другую нужду и не открывает дыру."""
        tot, caps = self.totals()
        lack = plan['news'][sid][0]['lack']
        out = []
        for r in plan['res']:
            o = r['opts'].get(sid)
            if r['kind'] != 'new' or not o or r['slot'] in busy:
                continue
            floors, ok = {}, True
            for x, v in o['loss'].items():
                need = v - (0 if x in lacks else max(0, (tot.get(x) or 0) - caps[x]))
                if need <= EPS:
                    continue
                lo, hi = o['room'].get(x) or (0, 0)
                if hi - lo + EPS < need:
                    ok = False
                    break
                floors[x] = lo + need
            if ok:
                out.append(self._new_way(o, sid, floors, 0, lack))
        return out

    def blind_words(self):
        """Слоты, где предмет отмечен надетым, а программа его не видела, — одной строкой над «Нуждами» («Кольцо 1
        и Кольцо 2 не запомнены — числа без них»). None — нет."""
        names = [self.slot_name(s['id']) for s in self.at.get('slots') or [] if s['id'] in self.blind]
        if not names:
            return None
        if len(names) == 1:
            return tr('%s: надетое не запомнено — числа без него') % names[0]
        return tr('%s не запомнены — числа без них') % (tr('%s и %s') % (i18n.join(', ', names[:-1]), names[-1]))

    def fix_step(self, f):
        """Шаг надёжного средства «Нужд» на надетом предмете — тем же инструментом и числом: руна в гнездо
        (стат +N), сущность на синий (её свойство)."""
        sid = f['stat']
        if f['what'] == 'essence' and f.get('rec'):
            return {'act': 'essence', 'stat': sid, 'side': f['rec']['side'], 'p': 1.0, 'uses': [f['tool']], 'mod': f['rec'],
                    'how': 'crafted', 'sure': True}
        unit = (self.table.get(sid) or {}).get('unit') or ''
        step = {'act': 'rune', 'stat': sid, 'side': None, 'p': 1.0, 'uses': [f['orb'], f['tool']] if f.get('orb') else [f['tool']],
                'sure': True,
                'label': i18n.beside(self.say(sid), '+%s%s' % (f['lo'], unit))}
        if f.get('grow'):
            # задание 38, 2а: руна роста — стат героя до и после, как цена замены руны («энергощит 3845 → 3919»)
            name = self.say(sid, True) if self.own(sid) else self.game.low(self.stat_name(sid, short=True))
            step.update(grow=True, label=i18n.beside(name, '%g → %g' % (f['lo'], f['hi'])))
        if f['what'] == 'swap':
            step.update(over=f['out'], price=self.price_words(f.get('lost')))
        return step

    def pre_step(self, item, s):
        """Шаг средства «Нужд» для строк ответа: верный; у сущности — старшая того же рода, что ещё не падает («позже»)."""
        return {'act': s['act'], 'sure': s['sure'], 'p': s['p'], 'label': s.get('label'), 'note': s.get('note'),
                'later': self.core.essence_later(item, s.get('mod')) if s['act'] == 'essence' else None}

    def worn_pre(self, key, item):
        """Шаги средств, которые «Нужды» назначили надетому месту key, — если item и есть он (первыми). [] —
        нет."""
        worn = (self.worn.get(key) or {}).get('item')
        if not worn or not item or herostats.signature(worn) != herostats.signature(item):
            return []
        self.needs()
        orb = sockets.orb(self.cat)
        # задание 38, правило 2.2: у одного места — сначала гнёзда, что уже есть, потом добавляемые Сферой астромантии
        return sorted(self._pre.get(key) or (), key=lambda s: bool(orb) and s.get('act') == 'rune' and orb in (s.get('uses') or ()))

    @staticmethod
    def _own_data(recs, vals):
        """Границы строки собственного свойства из данных игры, когда на предмете их нет: запись из одной строки,
        в чьи границы ложатся числа надетого (знак — словами, число без минуса). [] — нет."""
        for r in recs:
            spans = [tuple(v) for v in r.get('vals') or ()]
            if len(r.get('lines') or ()) != 1 or len(spans) != len(vals) or any(len(s) != 2 for s in spans):
                continue
            if any(v >= 0 and (s[0] < 0 or s[1] < 0) for v, s in zip(vals, spans)):
                spans = [(abs(s[0]), abs(s[1])) for s in spans]
            if all(min(s) <= v <= max(s) for v, s in zip(vals, spans)):
                return spans
        return []

    def own_range(self, item):
        """Собственное свойство базы у предмета, которого ещё нет: (предмет с числами у одного края броска, у
        другого) — только собственные свойства. Границы — со строки надетого («+29(20-30)%»), иначе из данных игры
        (_own_data), иначе — число надетого."""
        base = basepick.of_item(self.cat, item)
        recs = [r for r in ((self.cat.get('implicits') or {}).get(mid) for mid in (base or {}).get('implicits') or ()) if r]
        one, two = dup(item), dup(item)
        one['mods'], two['mods'] = [], []
        for m in item.get('mods') or ():
            if m.get('kind') != 'implicit':
                continue
            a, b = dup(m), dup(m)
            for i, vals in enumerate(m.get('values') or ()):
                spans = [tuple(s) for s in (list(m.get('ranges') or ())[i:i + 1] or [()])[0]]
                if len(spans) != len(vals) or any(len(s) != 2 for s in spans):
                    spans = self._own_data(recs, vals)
                if spans:
                    a['values'][i] = [float(s[0]) for s in spans]
                    b['values'][i] = [float(s[1]) for s in spans]
            one['mods'].append(a)
            two['mods'].append(b)
        return one, two

    def like_for_like(self, item, slot=None):
        """Новый предмет слота без своей цели — та же база без свойств; её собственное свойство остаётся, но
        число выпадет своё (own_range): считается НИЖНЯЯ граница, сверх неё — порог («холод от 21%»). (предмет, та же ли
        база, {стат: (нижнее, верхнее, на надетом)}); «та же» — только когда свойство даёт стат билда (из списка слота
        slot), иначе None."""
        if not item:
            return None, False, {}
        want = self.core.want_of(slot) if slot is not None else self.want
        same = copy.deepcopy(item)
        same['mods'] = [m for m in same.get('mods') or () if m.get('kind') == 'implicit']
        got = (itemstats.passport(self.cat, same) or {}).get('stats') or {}
        if not any(got.get(sid) for sid in want):
            return None, False, {}
        low, top = self.own_range(same)
        lo = (itemstats.passport(self.cat, low) or {}).get('stats') or {}
        hi = (itemstats.passport(self.cat, top) or {}).get('stats') or {}
        if sum(lo.get(s) or 0 for s in want) > sum(hi.get(s) or 0 for s in want):
            low, lo, hi = top, hi, lo
        span = {sid: (lo.get(sid) or 0, max(lo.get(sid) or 0, hi.get(sid) or 0), got.get(sid) or 0)
                for sid in set(lo) | set(hi) | set(got)}
        return low, True, span

    def own_words(self, own_need):
        """Чего ждать от собственного свойства новой базы — словами нужд: «холод от 21%» (несколько — через «·»).
        None — годится любой бросок."""
        out = []
        for o in own_need or ():
            unit = (self.table.get(o['stat']) or {}).get('unit') or ''
            num = ('%g%%' % o['min']) if unit == '%' else '+%g' % o['min']
            out.append(gamedata.from_value(self.say(o['stat'], True), num))
        return i18n.join(' · ', out) if out else None

    def new_item_ways(self, sid, lack, exclude=(), extra=None):
        """Слоты, где нужду sid закроет новый предмет, — чья замена не откроет дыру в другом стате с пределом
        (счёт hole вместе с назначенными средствами extra). Слот без своей цели — подобное на подобное (like_for_like),
        со своей — его же путём; exclude — слоты, которые закрывающими не бывают. [{slot, name, base — та же база или
        None, essence — (название, от, до, запись) наверняка или None, floor — порог ловли (need_floor), worn, lo, hi,
        own, ownNeed — порог броска своего свойства [{stat, min, lo, hi, worn}], share — доля годных бросков, n}]; lo, hi, worn,
        gain — числами героя, с долей бонусов предмета (Desk.share), essence, floor и ownNeed — числами самого предмета —
        наверняка первым, потом больше годных бросков, больше прибавка, порядок слотов. Дыры — с НИЖНЕЙ границей броска;
        дыру в стате самого свойства закрывает бросок повыше (он и есть порог), дыра в другом стате — слот не годен."""
        out = []
        for n, s in enumerate(self.at.get('slots') or []):
            slot = s['id']
            found = self.carried(sid, slot)
            sb = self.slot_base(slot) if slot not in exclude and (found.get('affix') or found.get('implicit')) else None
            if not sb or not herostats.may_carry(self.where, sid, slot, sb['cls']):
                continue
            # задание 10: нужду закрывает слот, в списке которого её стат есть и чей надетый не держит стат выше
            if self.core.lists and (sid not in self.core.levels(slot)
                                    or self.core.holds_above(slot, self.keys.get(slot), sid)):
                continue
            k = self.key_of(slot, sb['cls'], sb['page'], sb['item'], self.ilvl)
            own = bool(sb['fact']) or bool(k and k['can'])
            key = self.keys.get(slot)
            part = self.share(key, sb['cls'])
            if part and not part[0]:
                continue                    # бонусы предмета этого места — не герою
            give = lambda x, v, part=part: hands.number(self.cat, x, v, part)      # noqa: E731
            like, same, span = (None, False, {}) if own else self.like_for_like(sb['item'], slot)
            floors, fits = {}, True         # пороги броска — числами героя
            for hs, _a, _b, loss in self.holes(key, like, skip=sid, extra=extra):
                low, top = (give(hs, v) for v in (span.get(hs) or (0, 0, 0))[:2])
                if top - low >= loss:
                    floors[hs] = low + loss
                else:
                    fits = False
            if not fits:
                continue
            # уходит с заменой всё, что давал надетый, кроме своего свойства той же базы (нижней границей броска)
            gone = self.hero_value(key, sb['item'], sid) - self.hero_value(key, like, sid)
            page = (craftplan.page_of(self.cat, basepick.of_item(self.cat, sb['item'])) if same else None) or sb['page']
            # «база → Сфера превращения → сущность» — только слоту без своей цели (кольцо, пояс); сущность — сильнейшая,
            # если закрывает: нижнее значение не меньше нехватки + того, что уходит
            ess = None if own or self.core.essence_above(slot, key, sid) else \
                self.essence_for(page, sid, lack + gone, strongest=True, part=part)
            low, top = (give(sid, v) for v in (span.get(sid) or (0, 0, 0))[:2])
            if ess is None and not own and top > low and not self.core.essence_above(slot, key, sid):
                # собственное свойство базы даёт сам стат нужды: с нижней границей броска сущность не закрывает —
                # закроет с броском повыше, его и называют
                best = self.essence_for(page, sid, lack + gone - (top - low), strongest=True, part=part)
                if best:
                    ess, floors[sid] = best, low + (lack + gone - give(sid, best[1]))
            floor, _top = self.need_floor(page, sid, self.ilvl, gone, lack, part)
            if ess is None and floor is None:
                continue
            more = floors.get(sid, low) - low        # что порог броска даёт стату нужды сверх нижней границы
            # «где прибавка к итогу больше»: сущность (или лучшая ступень) за вычетом того, что уходит с заменой
            spans = [r[0] for m in page['normal'] if m['lvl'] <= self.ilvl for r in [self.game.span(m, sid)] if r and r[0] is not None]
            gain = give(sid, ess[1] if ess else max(spans or [floor or 0])) - gone + more
            own_need = [{'stat': x, 'min': hands.number_for(floors[x], part), 'lo': span[x][0], 'hi': span[x][1], 'worn': span[x][2]}
                        for x in self.by_build(list(floors))]
            share = 1.0
            for o in own_need:
                share *= (o['hi'] - o['min'] + 1) / float(o['hi'] - o['lo'] + 1)
            out.append({'slot': slot, 'name': s.get('name') or slot, 'essence': ess, 'floor': floor, 'worn': gone,
                        'base': self.game.item_base(sb['item']) if same and sb['item'].get('base_en') else None,
                        'page': page, 'lo': give(sid, ess[1]) - gone + more if ess else None,
                        'hi': give(sid, ess[2]) - gone + (top - low) if ess else None,
                        'gain': gain, 'own': own, 'ownNeed': own_need, 'share': share, 'n': n})
        return sorted(out, key=lambda w: (w['essence'] is None, -w['share'], -w['gain'], w['n']))

    def essence_for(self, page, sid, need, strongest=False, part=None):
        """Сущность на синий этого класса, что даёт sid нижним значением не меньше need: самая простая
        (strongest — самая сильная), по уровню героя годная (heroLevel). (название, от, до, запись) или None; от и до — числом
        строки. need — числом героя: part — доля бонусов предмета (share)."""
        k = self.rule.get('heroLevel') or 0.8
        best = None
        for x in craftplan.sure_essences(page):
            r = self.game.span(x, sid) if not (x.get('removes') or x.get('alloy')) and self.falls(x.get('essence')) else None
            if not r or r[0] is None or hands.number(self.cat, sid, r[0], part) < need or (self.level and int(x['lvl'] * k) > self.level):
                continue
            rank = (-r[0], -x['lvl']) if strongest else (x['lvl'], r[0])
            if best is None or rank < best[0]:
                best = (rank, (x['essence'], r[0], r[1], x))
        return best[1] if best else None

    def rest_lacks(self):
        """Нехватка, которая останется после надёжных средств: {стат: сколько}."""
        self.needs()
        return self._rest

    def need_slots(self):
        """Слот -> нужды, которые «Нужды» отдали ему («закроет новый предмет: …»), по важности у билда."""
        self.needs()
        return self._need_of

    def slot_base(self, slot, chain=()):
        """Какую базу слот ищет и её страница весов — одна на строку слота и на нужды: {cls, kind, bases, fact (голая
        база против надетого), base, page, named (база названа планом), item (надетое)}. None — базы или весов нет."""
        key = self.keys.get(slot)
        item = (self.worn.get(key) or {}).get('item')
        cand = self.candidates(slot, chain, (item or {}).get('cls_id'))
        if not cand:
            return None
        cls, kind, bases = cand
        fact = self.base_fact(slot, item, cls, kind, bases, self.ilvl)
        if fact:
            base = self.game.base(fact['base'], fact.get('base_id'))
        else:
            ok = [b for b in bases if (b.get('level') or 1) <= self.ilvl] or bases
            base = min(ok, key=lambda b: ((b.get('level') or 1), b['name'])) if ok else None
        # страница слота (задание 4 работы «Возможные свойства»): у базы, которую строка называет по защите, — её; иначе
        # годится любая база набора — ступени, что бывают хоть на одной из них (base — лишь одна из многих)
        page = craftplan.page_of(self.cat, base, None if fact else bases) if base else None
        if not page:
            return None
        # базу называет план (у слота мало баз); у слота самоцветов вид — не поле автора (кусок 2: программа сама называет
        # вид) — базы слота не названы, «Поиск» выбирает лучший вид по шансу
        return {'cls': cls, 'kind': kind, 'bases': bases, 'fact': fact, 'base': base, 'page': page, 'item': item,
                'named': len({b['name'] for b in bases}) <= 3 and not self.slot_desc(slot).get('jewel')}

    def slot_desc(self, slot):
        """Описание слота в билде на шаге (at['slots']); нет — {}."""
        return next((x for x in self.at.get('slots') or () if x.get('id') == slot), None) or {}

    # --- слоты: что искать, где ловить --------------------------------------------------------------------------------

    def candidates(self, slot, chain=(), cls=None):
        """Базы, какие слот носит: (класс, род, базы). Названная планом база — подсказка рода (у класса без
        защиты — она сама); cls — класс надетого из нескольких классов периода. None — и у места, где носят только обычный
        предмет (plain): искать под крафт нечего."""
        if slot in self.plain:
            return None
        cands = craftplan._period(self.cat, self.at, slot, chain, self.at.get('goals'))
        # в руку — только то, что встанет при надетом в другой: скипетр во вторую руку при скипетре в основной не ищут
        if self.hands is not None:
            cands = [c for c in cands if self.hands(slot, c[0])]
        if not cands:
            return None
        pick = next((c for c in cands if c[0] == cls), cands[0])
        c_cls, kind, bases, family = pick
        if self.slot_desc(slot).get('jewel'):
            # слот самоцветов (кусок 2): описание базы — по одному на вид («Jewel intjewel»), вид выбирает программа — слот
            # ищет среди баз всех видов класса
            seen, bases = set(), []
            for c in cands:
                for b in c[2] if c[0] == c_cls else ():
                    if id(b) not in seen:
                        seen.add(id(b))
                        bases.append(b)
            return c_cls, None, self.searchable(bases)
        if bases and len(bases) <= 3 and kind is None:
            kind = herostats.kind_of(self.cat, bases[0].get('tags'))
        if kind and herostats.kind_stats(self.cat, [kind]):
            bases = [b for b in self.cat['bases'].values() if b.get('class') == c_cls and b.get('name')
                     and kind in (b.get('tags') or ()) and not {'demigods', 'runeforged'} & set(b.get('tags') or ())]
        return c_cls, kind, self.searchable(bases)

    def searchable(self, bases):
        """Какие базы слот ищет — ОДНО место для всего, что называет базу «что искать» (лучшая база, любая база, новая
        база, белая база слота, новый предмет «Нужд», перебор «Поиска»): только те, что падают обычным предметом —
        признак каталога drop «n» (catalog/extra/drops.json: poe2wiki, Cargo «items», 03.12.2026). Особым путём (r), не
        падает (d: база только уникальных предметов или не выпущена), записи нет (-) — не ищется: «Тиара волшебника» на
        65-м уровне не падает — ищется «Тиара небес» с тем же энергощитом. Ни одна база не падает (род «сила, ловкость и
        интеллект», невыпущенные классы оружия) — искать нечего: слот без базы. Каталог без признака (учебный, прежней
        версии) — как было: без баз, что бывают только уникальным предметом (путь «…Unique1»), а не осталось ни одной —
        все. Надетый предмет на базе, что не падает, меряется как раньше — правило только о том, что искать."""
        has = self.cat.get('_drops')
        if has is None:
            has = self.cat['_drops'] = any('drop' in b for b in (self.cat.get('bases') or {}).values())
        if has:
            return [b for b in bases if b.get('drop') == 'n']
        only = {id(b) for key, b in (self.cat.get('bases') or {}).items() if re.search(r'Unique\d*$', str(key))}
        return [b for b in bases if id(b) not in only] or bases

    def guard_of(self, kind, slot=None):
        """Статы защиты, которые билд на этом шаге ведёт (у слота slot — его список) и которые база такого рода несёт
        своим числом."""
        want = self.core.want_of(slot) if slot is not None else self.want
        return [sid for sid in herostats.kind_stats(self.cat, [kind]) if sid in want] if kind else []

    @staticmethod
    def _value(item, cat, sid):
        """Число стата на предмете (паспорт): у свойства самой вещи — её число («Энергетический щит: 71»)."""
        p = itemstats.passport(cat, item) if item else None
        return ((p or {}).get('stats') or {}).get(sid, 0)

    def _defence_affix(self, item):
        """Есть ли на предмете аффикс на его защиту (меняет его собственное число)."""
        for m in (item or {}).get('mods') or []:
            if m.get('kind') == 'explicit' and set(_local_of(self.cat, item, [m])) & self.guard:
                return True
        return False

    def best_base(self, bases, sid, level):
        """Лучшая по защите sid белая база из bases, какая падает на уровне level: (база, число). Равные — по
        английскому названию (одна, а не выбор из нескольких)."""
        prop = (self.table.get(sid) or {}).get('prop')
        ok = [b for b in bases if (b.get('level') or 1) <= level and ((b.get('props') or {}).get(prop) or 0) > 0]
        if not ok:
            return None, 0
        best = max(ok, key=lambda b: ((b.get('props') or {}).get(prop) or 0, -(b.get('level') or 1)))
        top = (best.get('props') or {}).get(prop) or 0
        same = sorted((b for b in ok if (b.get('props') or {}).get(prop) == top), key=lambda b: ((b.get('level') or 1), b['name']))
        return same[0], top

    def base_fact(self, slot, worn_item, cls, kind, bases, level=None, base=None):
        """Голая база против надетого (правило игрока: выше надетого с его аффиксами, у надетого без аффиксов на
        защиту — в 1,5 раза): {stat, base, new, worn, ratio, need, ok}; base — эта база, иначе лучшая, что падает.
        None — защиты, которую ведёт билд, у слота нет."""
        guard = self.guard_of(kind, slot)
        if not guard:
            return None
        sid = guard[0]
        prop = (self.table.get(sid) or {}).get('prop')
        if base is None:
            base, top = self.best_base(bases, sid, level or self.ilvl)
        else:
            top = (base.get('props') or {}).get(prop) or 0
        if not base or not top:
            return None
        worn = self._value(worn_item, self.cat, sid) if worn_item else 0
        need = 1.0 if (worn_item and self._defence_affix(worn_item)) else RAISED
        ratio = top / float(worn) if worn else None
        ok = worn <= 0 or (top > worn if need <= 1.0 else top >= RAISED * worn - EPS)
        out = dict({'stat': sid, 'name': self.stat_name(sid, short=True), 'base': base['name'], 'new': top, 'worn': worn,
                    'ratio': ratio, 'need': need, 'ok': bool(ok), 'words': ratio_words(ratio) if ratio else None},
                   **basepick.tag(self.cat, base), **self.said(sid, True))
        if worn_item is not None and not self.same_kinds(base.get('tags'), worn_item.get('tags')):
            # поправка 2 ведущей (01.12): составы защит баз разные — энергощит с бронёй впрямую не сравнивают; факт о базе —
            # близость рода к плановому («база ближе к плановой: AR/ES · на надетом ES»), равная — о базе молчим
            d, text, row = self.kind_fact(slot, base.get('tags'), worn_item.get('tags'))
            out.update(mixed=True, dir=d, kindText=text, kindRow=row, words=None, ok=d > 0)
        return out

    def same_kinds(self, tags_a, tags_b):
        """Один ли состав защит у двух баз (виды защиты рода — herostats.kind_stats). Рода нет у одной — да (сравнивать
        не с чем)."""
        a, b = set(herostats.kind_stats(self.cat, tags_a)), set(herostats.kind_stats(self.cat, tags_b))
        return not a or not b or a == b

    def planned_kind(self, slot):
        """Род базы, который план ждёт в слоте на этом шаге (описание слота «Gloves str_int_armour»). None — нет."""
        spec = next((s.get('gear') for s in self.at.get('slots') or () if s.get('id') == slot), None)
        return gamedata.spec_parts(spec)[1] if spec else None

    def kind_fact(self, slot, tags_new, tags_worn):
        """Близость рода базы к плановому против надетой (herostats.base_near): (1 — ближе, -1 — дальше, 0 — равна или
        плана нет; слова; слова строки «на базе» — без слова «база»). Слова — те же, что у строки «База» в шапке окна."""
        import buildplan
        planned = self.planned_kind(slot)
        if not planned:
            return 0, None, None
        a, b = herostats.base_near(self.cat, planned, tags_worn), herostats.base_near(self.cat, planned, tags_new)
        if abs(b - a) < EPS:
            return 0, None, None
        name = lambda tags: buildplan.kind_short(self.cat, herostats.kind_of(self.cat, tags), self.lang) or '—'      # noqa: E731
        names = (name(tags_new), name(tags_worn))
        if b > a:
            return 1, tr('база ближе к плановой: %s · на надетом %s') % names, tr('ближе к плановой: %s · на надетом %s') % names
        return -1, tr('база дальше от плановой: %s · на надетом %s') % names, tr('дальше от плановой: %s · на надетом %s') % names

    def target(self, page, sid, level, worn):
        """Цель по стату на этом уровне предмета: (порог, потолок). Потолок — верх старшей ступени; порог — «к
        максимуму» (правило good: нижнее значение не ниже 0,8 лучшего) и не ниже надетого («дух от 47»). (None, None) —
        стата нет; порог None — лучше надетого не бывает."""
        spans = [r for m in page['normal'] if m['lvl'] <= level for r in [self.game.span(m, sid)] if r and r[0] is not None]
        if not spans:
            return None, None
        top = max(hi for _lo, hi in spans)
        bar = craftplan.best_bar(self.cat, self.game, page, sid, level) or 0
        floor = max(bar, worn or 0)
        los = sorted(lo for lo, _hi in spans if lo >= floor and (not worn or lo > worn or floor > worn))
        return (los[0] if los else None), top

    def key_of(self, slot, cls, page, worn_item, level):
        """Ключ слота — первый стат верхней группы его списка («решают по порядку»), какой этот класс несёт (у плана без
        списков — первый редкий стат билда): {stat, min — порог (target), top — потолок, worn — число надетого, can — лучше
        надетого бывает}. None — нет."""
        rare = [sid for sid in self.core.want_of(slot) if sid not in self.no_gear and herostats.may_carry(self.where, sid, slot, cls)
                and herostats.is_rare(self.where, sid, slot)
                and any(self.game.gives(m, sid) for m in page['normal'])]
        if not rare:
            return None
        sid = rare[0]
        worn = self._mod_value(worn_item, sid) if worn_item else 0
        floor, top = self.target(page, sid, level, worn)
        return {'stat': sid, 'min': floor, 'top': top, 'worn': worn, 'can': floor is not None}

    def tier_from(self, page, sid, lo=None, hi=None):
        """С какого уровня предмета ложится ступень стата sid, что даёт «от lo» (нижнее число ступени не ниже lo) или
        «до hi» (верхнее не ниже hi): младший уровень свойства таких ступеней на странице весов (задание 17, правило Б).
        None — такой ступени нет."""
        lv = [m['lvl'] for m in page['normal'] for r in [self.game.span(m, sid)]
              if r and (lo is None or (r[0] is not None and r[0] >= lo)) and (hi is None or (r[1] is not None and r[1] >= hi))]
        return min(lv) if lv else None

    def charm_slots(self, item):
        """Сколько ячеек оберегов у предмета — по неявному свойству пояса («Имеет 2 ячейки для оберегов»), на любом языке
        клиента: строка узнаётся текстами свойств каталога. None — такого свойства нет."""
        idx = itemstats.line_index(self.cat, (item or {}).get('lang'))
        lines = [(s, v) for m in (item or {}).get('mods') or () for s, v in zip(m.get('shapes') or (), m.get('values') or ())]
        lines += [(p.get('shape'), p.get('values')) for p in (item or {}).get('plain') or ()]
        for shape, values in lines:
            if values and any(k == CHARM_SLOTS for k, _sign in idx.get(itemstats.norm(shape)) or ()):
                return int(values[0])
        return None

    def charm_name(self):
        """Ячейки оберегов словами игры на языке страницы: строка свойства «# ячейки для оберегов» (стат игры
        num_charm_slots — те же слова, что на поясе «Имеет # ячейки для оберегов», без глагола) без числа и его счётного
        слова («호신부 슬롯 #개» — «호신부 슬롯»). Из двух вариантов строки — для числа больше одного: он длиннее («Charm
        Slots», «Phiolen-Plätze»), при равных — первый («ячейки», не «ячейка»). Своей строки у клиента нет (в слое она
        английская, gameEnglish) — его подпись свойства пояса (ItemDisplayBeltCharmSlots, слой copy.flask.slots): так
        у турецкого клиента игры 1.0 — «Tılsım Boşlukları», не «Charm Slots» (flaskplaces.own_cell_label — то же
        правило). None — строки нет."""
        layer = (self.cat.get('lang') or {}).get(self.lang) or {}
        stats = layer.get('stats') or {}
        key = 'num_charm_slots' if stats.get('num_charm_slots') else 'local_additional_charm_slots'
        if key in set(layer.get('gameEnglish') or ()):
            own = [s.strip() for s in ((layer.get('copy') or {}).get('flask') or {}).get('slots') or ()
                   if isinstance(s, str) and s.strip()]
            if own:
                return own[0]
        shapes = [s for s in stats.get(key) or () if isinstance(s, str) and '#' in s]
        if not shapes:
            return None
        head, _sep, tail = max(shapes, key=len).partition('#')
        return (head if head.strip() else tail).strip() or None

    def charm_from(self, n):
        """С какого уровня предмета у пояса бывает n ячеек оберегов (правила игры: beltCharmSlots — poe2wiki, Belt;
        задание 17, правило Д). None — данных нет."""
        table = (self.cat.get('rules') or {}).get('beltCharmSlots') or {}
        got = [int(lv) for k, lv in table.items() if str(k).isdigit() and int(k) >= n]
        return min(got) if got else None

    def _mod_value(self, item, sid):
        """Число стата на одном свойстве предмета — лучшее из его свойств (с ним сравнивают ступени): у свойства, которое
        меняет саму вещь, — его процент или число, иначе — сколько стата оно даёт герою."""
        best = 0
        for m in (item or {}).get('mods') or []:
            if m.get('kind') not in ('explicit', 'implicit', 'unique'):
                continue
            p = itemstats.passport(self.cat, dict(item, mods=[m]))
            got = itemstats.number(p, sid, _NOT_OWN)    # строка «больше» стата с «больше» — её число
            loc = ((p or {}).get('local') or {}).get(sid) or {}
            best = max(best, got, loc.get('pct', 0), loc.get('flat', 0))
        return best

    def slot_classes(self, slot):
        """Классы предметов, которые слот носит на этом шаге по плану (описания базы слота: «Helmet int_armour» —
        «Helmet»). Пусто — план классов не называет."""
        s = next((x for x in self.at.get('slots') or [] if x.get('id') == slot), None) or {}
        specs = [x for x in (s.get('specs') or [s.get('gear')]) if x]
        return {c for c, _kind in (gamedata.spec_parts(x) for x in specs) if c}

    def omen_names(self):
        """Английские названия всех предзнаменований из правил крафта (таблица omens)."""
        out = set()
        for v in (self.rule.get('omens') or {}).values():
            out |= {x for x in (v.values() if isinstance(v, dict) else [v]) if isinstance(x, str)}
        return out

    def tool(self, s):
        """Чем делают шаг — названиями игры, без предзнаменований (на «На столе» они строками «＋»); снятие промаха
        называет Предзнаменование света всегда: без него Сфера отмены снимает случайное свойство."""
        if s['act'] in ('catch', 'clear'):
            return craftplan._tool(self.game, s)
        omens = self.omen_names()
        main = [x for x in s.get('uses') or () if x and x not in omens]
        return i18n.join(' + ', [self.game.name(x) for x in main]) if main else craftplan._tool(self.game, s)

    def step_row(self, s, bare=False):
        """Шаг словами: чем, на что, шанс (верхнего класса цели); инструмент — с предзнаменованием, с которым
        посчитан шанс; bare — без них («На столе»). Шаг «Нужд» (fix_step) — его же словами."""
        if 'uses' in s:
            tool = self.tool(s) if bare else craftplan._tool(self.game, s)
            if s.get('over'):
                tool = tr('{0} на место «{1}»').format(tool, self.game.name(s['over']))
            uses = [x for x in s.get('uses') or () if x]
            # «наверняка» — только у средства, верного по правилам игры; шаг на удачу — не выше 99%
            # шаг меры ответа F2 о ресурсе (label): что заметного он не даст, говорит число, а не пустое место
            luck = luck_words(s.get('p') or 0.0) or ('0%' if s.get('label') else None)
            odds = odds_words(1.0) if s.get('sure') else estimated(at_least(luck, s.get('atleast')), s.get('est'))
            return {'act': s['act'], 'tool': tool, 'aim': craftplan._aim(self.game, s), 'odds': odds, 'uses': uses,
                    'cell': s.get('cell'), 'side': s.get('side'), 'price': s.get('price'), 'icons': self.icons_of(uses)}
        s = self.quiet(s)
        names = [x for x in s.get('tool') or () if x]
        omens = self.omen_names()
        if s['act'] == 'catch':
            tool, uses = craftplan._tool(self.game, {'act': 'catch', 'uses': names}), names[:1]
        elif s['act'] == 'clear':
            # снятие промаха называет Предзнаменование света всегда: без него Сфера отмены снимает случайное свойство
            tool, uses = i18n.join(' + ', [self.game.name(x) for x in names]), names
        elif s.get('reveal'):
            # раскрытие (задание 27): место и кнопка игры; предзнаменование отголосков — своей строкой (omens)
            tool, uses = self.reveal_words(), []
        else:
            # у кости с предзнаменованием владыки все предзнаменования — в названии шага: без них шанса нет
            uses = ([x for x in names if x not in omens] or names) if bare and not s.get('lord') else names
            tool = i18n.join(' + ', [self.game.name(x) for x in uses])
        odds = odds_words(1.0) if s.get('sure') else self.luck_of(s, s.get('pTop', s['p']))
        if s['act'] == 'catch' and s.get('bySide'):
            odds = self.catch_sides(s)[0][2]        # шанс главной стороны — у её цели
        return {'act': s['act'], 'tool': tool, 'aim': self.aim_of(s), 'odds': odds, 'cell': self.aim_of(s, cell=True),
                'uses': uses, 'side': s.get('side'), 'price': s.get('price'), 'icons': self.icons_of(uses)}

    def reveal_words(self):
        """Где и чем раскрыть очернённое свойство (задание 27) — словами игры (каталог, ui): «Колодец душ (The Well of
        Souls) — кнопка «Раскрыть»»."""
        local, en = self.game.ui('well')
        return tr('{0} — кнопка «{1}»').format(i18n.game_name(local, en, self.lang) or '', self.game.ui('reveal')[0] or '')

    def catch_at(self, page, pred, side, level):
        """Шанс на белую базу этого уровня — старшей ступенью сфер, что падает там и что-то кладёт: где герой
        ходит сейчас или в самом месте, если оно выше. None — не ловится."""
        # условие храним вместе с шансом: пока запись жива, id условия не займёт условие другого слота (функцию-условие
        # строят заново на каждый слот, и после сборки мусора её id мог достаться другой — с чужим шансом)
        key = (id(page), id(pred), side, level)
        got = self._catch.get(key)
        if got is None or got[0] is not pred:
            rows = craftplan.catch(self.cat, page, level, pred, side, max(self.ilvl, level))
            # старшая пара сфер, которой на предмет этого уровня что-то ляжет
            best = next((r for r in reversed(rows) if r[4] > EPS), None)
            got = self._catch[key] = (pred, best[4] if best else None)
        return got[1]

    def reach(self):
        """Куда герой может войти сейчас (остаться или вернуться, не вперёд): (коды зон шагов до героя и из лога;
        старший тир карт, где он был, по уровню того, что падает — ilvl, или None)."""
        if self._reach is None:
            codes = set(self.levels)
            if self.pos is not None:
                for s in (self.plan.get('steps') or [])[:self.pos + 1]:
                    codes.update(c for c in [s.get('zone')] + list(s.get('also') or []) if c)
            top = self.ilvl if self.ilvl and self.ilvl >= craftplan.MAPS_FROM else None
            self._reach = (codes, tier_of(self.cat, top) if top else None)
        return self._reach

    def spots(self, page, pred, side, low):
        """Места по маршруту, где база падает (уровень не ниже low): [{kind — zone | maps, code | tier, level, order,
        p, ok — можно войти сейчас}]. Уровень зоны — по логу, иначе данные игры; одно имя — одно место; города,
        испытания, зоны без возврата (правило Г задания 17) и убежище, которое отвоёвывают один раз (gamedata.CAMPAIGN_MAPS), —
        не места; вошедшему в карты кампания не место. pred None —
        ловить нечего (p = 1)."""
        areas = self.cat.get('areas') or {}
        codes, top_tier = self.reach()
        out, by_name = [], {}
        for n, s in enumerate(self.plan.get('steps') or [] if top_tier is None else []):
            for code in [s.get('zone')] + list(s.get('also') or []):
                a = areas.get(code) or {}
                if not code or not a or a.get('town') or code in self.trials or str(a.get('name')) in self.trial_names \
                        or code in self.no_return or code in gamedata.CAMPAIGN_MAPS:
                    continue
                lv = self.zone_level(code, a)
                if not lv or lv >= craftplan.MAPS_FROM or lv < low:
                    continue
                name = str(a.get('name') or code)
                if name in by_name:
                    by_name[name]['ok'] = by_name[name]['ok'] or code in codes
                    continue
                by_name[name] = {'kind': 'zone', 'code': code, 'level': lv, 'order': n, 'ok': code in codes,
                                 'p': (self.catch_at(page, pred, side, lv) or 0.0) if pred else 1.0}
                out.append(by_name[name])
        tiers = (self.cat.get('waystones') or {}).get('tiers') or {}
        for t in sorted(int(x) for x in tiers):
            area = (tiers.get(str(t)) or {}).get('area') or (64 + t)
            if area < max(low, craftplan.MAPS_FROM):
                continue
            out.append({'kind': 'maps', 'tier': t, 'level': area, 'order': 10 ** 6 + t,
                        'ok': top_tier is not None and t <= top_tier,
                        'p': (self.catch_at(page, pred, side, area) or 0.0) if pred else 1.0})
        return out

    def later(self, page, sid, floor, like=None):
        """Ступень выше той, что падает сейчас (like — строка игры, о которой речь: сравнивают с ней только строки того же
        вида, число — в её виде), — серой строкой с местом, откуда она начинается: «позже: от +4 — с
        карт T14»; в кампании — первая зона маршрута её уровня впереди героя (zone_ahead). None — выше нет или места нет."""
        if floor is None:
            return None
        ups = sorted((m['lvl'], r[0]) for m in self.same_kind(page, sid, like) if m['lvl'] > self.ilvl
                     for r in [self.game.span(m, sid)] if r and r[0] is not None and r[0] > floor)
        if not ups:
            return None
        lvl, lo = ups[0]
        num = ('%g%%' if self.is_pct(like, sid) else '+%g') % lo
        if lvl < craftplan.MAPS_FROM:
            code = self.zone_ahead(lvl)
            if code:
                return tr('позже: от {0} — с зоны «{1}»').format(num, zone_name(self.cat, code, self.lang))
            if self.played is None:
                # сыгранного забега того же маршрута нет: у зон интерлюдий данные игры знают только младший уровень —
                # «с карт» могло бы быть неправдой
                return tr('позже: от {0} — с зон {1}-го уровня').format(num, lvl)
        t = tier_of(self.cat, max(lvl, craftplan.MAPS_FROM))
        return tr('позже: от {0} — с карт T{1}').format(num, t) if t else None

    def is_pct(self, rec, sid):
        """Число стата в строке игры rec — процент; строки нет — по единице стата."""
        if rec is None:
            return (self.table.get(sid) or {}).get('unit') == '%'
        ids, fmts = self.game.ids(sid), [str(f) for f in rec.get('fmt') or ()]
        j = next((i for i, x in enumerate(rec.get('st') or ()) if x[0] in ids), 0)
        return '%' in (fmts[j] if j < len(fmts) else (fmts[0] if fmts else ''))

    def same_kind(self, page, sid, like):
        """Обычные свойства страницы весов, дающие стат числом того же вида, что строка like: «+16 к энергетическому щиту» и
        «24% увеличение энергетического щита» — один стат, но сравнивать их числа нельзя. like нет — все."""
        return [m for m in page['normal'] if self.game.gives(m, sid) and (like is None or self.is_pct(m, sid) == self.is_pct(like, sid))]

    def spot_name(self, c, grey=False):
        """Место словами: зона — именем клиента, карты — тиром («карты T1»; в серой строке — «T1»)."""
        if c['kind'] == 'zone':
            return zone_name(self.cat, c['code'], self.lang)
        return ('T%d' % c['tier']) if grey else tr('карты T%d') % c['tier']

    def here(self):
        """Где герой сейчас: на картах — тир, предметы которого падают сейчас (зон кампании «здесь» тогда нет: шаг
        маршрута может отставать от лога), иначе — зоны его шага маршрута. (тир или None, зоны)."""
        tier = tier_of(self.cat, self.ilvl) if self.ilvl and self.ilvl >= craftplan.MAPS_FROM else None
        if tier is not None:
            return tier, set()
        steps = self.plan.get('steps') or []
        step = steps[self.pos] if self.pos is not None and 0 <= self.pos < len(steps) else {}
        return None, {c for c in [step.get('zone')] + list(step.get('also') or []) if c}

    def place(self, page, pred, side, low, with_p=False):
        """Одно место ловли по имени среди тех, куда герой может войти сейчас и где падает то, что строка называет
        (уровень не ниже low — правила А, Б, Д задания 17): где герой играет сейчас — зона его шага, на картах — его тир;
        там не падает (город, база или ступень там не ложится) — старшее по уровню доступное место, при равных — ближе к
        герою по маршруту (правила В и Ж: ниже по уровню шанс выше редко и ненамного, а потолок предмета и прочий дроп —
        ниже). {kind — zone | maps | none, name, odds, lo}; доступного нет — «—», lo — уровень места впереди, где
        падает то, что строка называет. У строки с условием ловли (pred) шанс — этого места; pred None — шанса нет."""
        cands = [c for c in self.spots(page, pred, side, low) if c['p'] > EPS]
        tier_now, zones_now = self.here()
        at = lambda c: (c['kind'] == 'maps' and c['tier'] == tier_now) or (c['kind'] == 'zone' and c['code'] in zones_now)  # noqa: E731
        near = self.pos if self.pos is not None else 0
        pick = lambda c: (not at(c), -c['level'], abs(c['order'] - near), c['order'])           # noqa: E731
        ok = [c for c in cands if c['ok']]
        first = min(ok, key=pick) if ok else None
        if first is None:
            # доступного места нет — уровень места впереди, где база падает (у ловли — где шанс лучший); тиров карт выше
            # старшего, где герой был, нет (заход 2: герою на T1 называлось «карты T7»)
            ahead = sorted((c for c in cands if not c['ok'] and c['kind'] == 'zone'),
                           key=lambda c: (-shown(c['p']), c['level'], c['order']))
            return {'kind': 'none', 'name': '—', 'odds': None, 'lo': ahead[0]['level'] if ahead else None}
        spot = {'kind': first['kind'], 'name': self.spot_name(first), 'odds': luck_words(first['p']) if pred else None,
                'lo': first['level'],
                ('level' if first['kind'] == 'zone' else 'tier'): first['level'] if first['kind'] == 'zone' else first['tier']}
        if spot['odds']:
            # процент назван тем, что он значит (задание 17, правило Е): шанс, что новая база станет лучше надетого
            # любой подходящей строкой, а не шанс ключа строки (строка «искать» окна и «Верстака»)
            spot['odds'] = i18n.join(' · ', [tr('лучше надетого'), spot['odds']])
        if with_p and pred:
            spot['p'] = first['p']          # шанс числом — только для правила задания 14, Б (в строку не идёт)
        return spot

    def slot_row(self, s, holder=None):
        """Строка слота в «Слотах»: group — откуда придёт улучшение (разделы 9 и 10): свой шаг РОСТА надетого в
        мире после «Нужд» — «Держать» (next — первый шаг, средство «Нужд» — первым); нет, а новая база может стать
        лучше — «Менять»; ни того, ни другого — «Держать · Готово на сейчас». facts — что искать и зачем."""
        slot = s['id']
        key = self.keys.get(slot)
        item = (self.worn.get(key) or {}).get('item')
        chain = ((holder or {}).get('base') or {}).get('chain') or ()
        row = {'slot': slot, 'name': s.get('name') or slot, 'cells': None,
               'worn': (dict(zip(('name', 'base'), gamedata.item_words(self.cat, item)), ilvl=item.get('ilvl'),
                             rarity=item.get('rarity')) if item else None),
               'group': 'keep', 'facts': [], 'base': None, 'where': None, 'steps': [],
               'next': None, 'blind': slot in self.blind,
               'unique': bool(item and item.get('rarity') == 'unique'), 'corrupted': bool(item and item.get('corrupted'))}
        if self.nothing_sought(slot):
            row['done'] = {'answer': tr('Не вкладывать'), 'why': tr('на этом слоте ничего не ищем')}
            row['none'] = True
            return row
        if slot in self.plain:
            return self.plain_row(row, slot, key, item)
        sb = self.slot_base(slot, chain)
        if not sb:
            return row
        cls, fact, base, page, named = sb['cls'], sb['fact'], sb['base'], sb['page'], sb['named']
        level = self.ilvl
        key_ = self.key_of(slot, cls, page, item, level)
        needs = self.need_facts(slot)
        sure_need = bool(needs) and needs[0].get('how') == 'essence' and not (key_ and key_['can'])
        facts = [dict(fact, kind='base')] if fact else []
        if key_ and key_['can']:
            facts.append({'kind': 'key', 'stat': key_['stat'], 'name': self.stat_name(key_['stat']), 'top': key_['top'],
                          'min': key_['min'], 'worn': key_['worn'], 'aim': self.aim(page, key_['stat'], key_['min']),
                          'text': self._top_words(page, key_['stat'], level),
                          'wornText': self._in_form(page, key_['stat'], key_['worn'])})
        if sure_need:
            way = next((x for x in self._ways.get(needs[0]['stat']) or () if x['slot'] == slot), None) or {}
            words = self.own_words(way.get('ownNeed'))
            if words:
                one = way['ownNeed'][0] if len(way['ownNeed']) == 1 else None
                facts.append({'kind': 'own', 'text': words, 'worn': one['worn'] if one else None,
                              'unit': ((self.table.get(one['stat']) or {}).get('unit') or '') if one else ''})
        facts += needs
        # откуда придёт улучшение (раздел 10, поправка 1): шаг РОСТА самого предмета в мире после «Нужд» (их средство
        # своим шагом не считается — оно первой строкой) или новая база — тем же миром
        core = self.after_core()
        item_a = self.planned_item(key, item) if item else None
        own = a = None
        if item and not item.get('corrupted') and item.get('rarity') in ('normal', 'magic', 'rare'):
            a = core.answer(slot, key, item_a)
            if a and a['kind'] == 'next' and a.get('step'):
                own = self.step_row(a['step'])
        nb = self.new_base(slot, key, item_a, core) if not (item and item.get('rarity') == 'unique') else None
        if item is not None and nb and nb['sure'] and not needs:
            # замена наверняка (чистая база слота после верных шагов лучше надетого): что она даёт — её сущность
            got = self.sure_fact(nb)
            if got:
                facts.append(got)
        way = (next((x for x in self._ways.get(needs[0]['stat']) or () if x['slot'] == slot), None) or {}) if sure_need else {}
        # базу новой вещи наверняка строка называет, только когда годится не всякая база класса (дополнение 3, поправка 5);
        # строку, чью базу называет план, защита или путь «Нужд», это не касается — там и не меряется
        nb_named = bool(nb and nb['sure'] and item is not None)
        if nb_named and not (fact or named) and not way.get('base'):
            nb_named = not self.any_base(slot, key, item_a, core, sb, (nb.get('essence') or {}).get('rec'))
        low, _charms = self.place_low(sb, item, nb if nb_named else None, facts, bool(way.get('base')))
        catch, catch_p = None, None
        if nb and not nb['sure'] and nb['pred']:
            catch = self.place(page, nb['pred'], nb['side'], low, with_p=True)
            catch_p = catch.pop('p', None)
            if catch.get('kind') == 'none':
                catch, catch_p = None, None
        # задание 14, Б: редкий шаг надетого — только если его шанс не меньше чем в полтора раза выше шанса новой базы там,
        # где герой играет (мерка автора, задание 17, дополнение 3)
        # К4: «Поиск» говорит слоту «наверняка» — та же мерка с шансом новой базы 1 (редкий шаг уступает «на замену»)
        sure_find = item is not None and self.find_sure(slot)
        if own is not None and (nb is not None or sure_find) and not needs:
            rep = self.over_step(core, slot, key, item_a, a, 1.0 if sure_find or nb['sure'] else catch_p)
            if rep is not None:
                own = None
                # К4: «наверняка» говорит только «Поиск» — его строкой «искать» (как в 119), без строки факта
                self._replace[slot] = None if sure_find and not (nb is not None and nb['sure']) else rep
        change = bool(needs) or not item or (own is None and (bool(nb and nb['sure']) or catch is not None
                                                              or slot in self._replace))
        if item and not fact and not (key_ and key_['can']) and not needs and not any(f['kind'] == 'sure' for f in facts):
            held = self.holds(slot, item) if not change else None
            if held:
                facts.append({'kind': 'holds', 'text': tr('держит: %s') % i18n.join(' · ', held), 'held': i18n.join(' · ', held)})
            elif change:
                grow = self.grow_fact(slot, cls, page, item, level)
                if grow:
                    facts.append(grow)
        row['facts'] = facts
        row['group'] = 'change' if change else 'keep'
        if fact or named:
            row['base'] = self.game.base_name(base)
        elif change and nb_named:
            row['base'] = self.game.base_name(nb['base'])
        # «до N» строки (рост слота) — тоже ступень, что строка называет (задание 17, правило Б): место — где она ложится
        grow = next((f for f in facts if f['kind'] == 'grow'), None)
        up = self.tier_from(page, grow['stat'], hi=grow['top']) if grow else None
        if up and up > low:
            low = up
            if catch is not None:
                catch = self.place(page, nb['pred'], nb['side'], low)
                if catch.get('kind') == 'none':
                    catch = None
        if sure_need:
            w = next(x for x in self._ways[needs[0]['stat']] if x['slot'] == slot)
            if w['base'] and item:
                row['base'] = w['base']
            row['where'] = self.place(page, None, None, low)
        elif catch is not None:
            row['where'] = catch
        elif change:
            row['where'] = self.place(page, None, None, low)
        pre = self.worn_pre(key, item) if item is not None and not change else []
        # задание 6 (порядок ответа окна, answer): средство «Нужд», что меняет свойства, — первым; шаг с гнездом (средство
        # «Нужд» или руна роста) — вторым после шага ядра, первым — только когда шага ядра у строки нет (руна роста — вместо
        # «Готово на сейчас» / «Пока нечем», К1(38))
        first = next((x for x in pre if x.get('act') != 'rune'), None)
        sock = next((x for x in pre if x.get('act') == 'rune'), None)
        if item is not None and not change and not pre and a:
            sock = self.grow_step(key, item, a) if own is not None else self.grow_first(slot, key, item, a)
        if first is None and own is None and sock is not None:
            first, sock = sock, None
        shown = self.step_row(first) if first is not None else own
        if shown is not None and not change:
            row['steps'] = [dict(shown, n=1)] + ([dict(self.step_row(sock), n=2)] if sock is not None else [])
            row['next'] = row['steps'][0]
        elif not change and a and a['kind'] in ('done', 'wait', 'keep', 'no'):
            # «Держать» без своего шага: «Готово на сейчас», «Пока нечем» (или «Не вкладывать») всегда с фактом
            row['done'] = ({'answer': tr('Готово на сейчас'), 'why': self.done_words(a, slot, key, item_a, core)} if a['kind'] == 'done' else
                           {'answer': tr('Пока нечем'), 'why': self.wait_words(a)} if a['kind'] == 'wait' else
                           {'answer': tr('Не вкладывать'), 'why': self.reason(slot, key, item_a, a)})
        return row

    def plain_row(self, row, slot, key, item):
        """Строка места, где носят только обычный предмет (plain): свойств ему не делают и нового под крафт не ищут — строка
        говорит почему. У надетого обычного остаются руны: средство «Нужд» или руна роста — его шагом."""
        a = self.after_core().answer(slot, key, self.planned_item(key, item)) if item else None
        first = next(iter(self.worn_pre(key, item)), None) or self.grow_first(slot, key, item, a) if a else None
        if first is not None:
            row['steps'] = [dict(self.step_row(first), n=1)]
            row['next'] = row['steps'][0]
            return row
        done = bool(a and a['kind'] == 'done')
        row['done'] = {'answer': tr('Готово на сейчас') if done else tr('Не вкладывать'), 'why': tr('пока: %s') % self.plain[slot][1]}
        row['none'] = not done
        return row

    def any_base(self, slot, key, item, core, sb, rec=None):
        """Годится ли любая база класса, что падает герою сейчас (задание 17, дополнение 3): каждая белая база набора слота
        (уровень выпадения не выше того, что падает) после верных шагов лучше надетого после его верных шагов — тогда строка
        новой вещи наверняка говорит «любая база», без рисунка: назови одну — игрок пропустит остальные (пояс героя 59-го:
        все 15 баз). Хоть одна не годится — базу строка называет (кольцо с рубином: годятся 5 из 17). rec — сущность
        верного пути названной базы: сначала база мерится с ней (страница сущностей у класса одна); не прошла — своим
        верным путём (core.sure), как у названной. Свой путь ставит лучшую по пользе сущность — с ней база не хуже."""
        worn = core.sure(slot, key, item)[0] if item is not None else None
        if worn is None:
            return False
        # белая база уровня ilvl — одна и та же на весь каталог: собранную помнит каталог (как _line_index), отдаётся копия
        whites = self.cat.setdefault('_any_whites', {})
        every = sorted(self.drops_at(sb['bases'], self.ilvl), key=lambda b: b.get('level') or 1)
        for b in every:
            k = (basepick.key(self.cat, b), self.ilvl)
            if k not in whites:
                whites[k] = core.white(b, self.ilvl)
            white = copy.deepcopy(whites[k])
            if white is None:
                return False
            quick = core.after_essence(white, rec) if rec is not None else None
            if quick is not None and core.versus(slot, key, quick, worn) == 'better':
                continue
            if core.versus(slot, key, core.sure(slot, key, white)[0], worn) != 'better':
                return False
        return bool(every)

    def place_low(self, sb, item, nb, facts, worn_base=False):
        """Ниже какого уровня зона или тир — не место строки слота (задание 17: место должно давать то, что строка
        называет): (уровень, сколько ячеек оберегов у надетого пояса — или None).
          А — уровень выпадения базы, которую строка называет: надетой, когда её называет путь «Нужд» (worn_base), базы
              плана или лучшей по защите (sb fact / named), новой базы наверняка (nb sure); младший уровень набора баз —
              только у строки «любая база»;
          Б — уровень свойства младшей ступени, что даёт названное «от N» (ключ, порог нужды на удачу); «до N» роста —
              в slot_row, когда строка его называет;
          Д — у пояса: уровень предмета, с которого у новой базы бывает столько ячеек оберегов, сколько на надетом."""
        page = sb['page']
        called = (basepick.of_item(self.cat, item) if worn_base else None) or (
            sb['base'] if (sb.get('fact') or sb.get('named')) else nb['base'] if (nb and nb['sure'] and item is not None) else None)
        low = (called.get('level') or 1) if called else min((b.get('level') or 1) for b in sb['bases'])
        for f in facts:
            if f['kind'] == 'key' or (f['kind'] == 'need' and f.get('how') != 'essence' and f.get('min') is not None):
                low = max(low, self.tier_from(page, f['stat'], lo=f['min']) or low)
        charms = self.charm_slots(item) if item is not None and sb.get('cls') == 'Belt' else None
        if charms and charms > 1:
            low = max(low, self.charm_from(charms) or low)
        return low, charms

    def nothing_sought(self, slot):
        """Свой список статов слота на этом этапе пуст (задание 10): на слоте ничего не ищут — крафт о нём молчит."""
        lst = herostats.slot_list(self.at, slot)
        return bool(lst is not None and lst.get('own') and not self.core.want_of(slot))

    def sure_fact(self, nb):
        """Что чистая база слота даёт наверняка — её сущность: {kind: sure, how: essence, stat, name, tool, range}.
        None — сущности нет или её стат герою в мире строки не прибавится (нужда закрыта средствами «Нужд»)."""
        x = nb.get('essence')
        if not x:
            return None
        g = x.get('gain') or {}
        stats = [s for s in self.by_build(g.get('stats') or []) if s in (nb.get('gains') or ())]
        if not stats:
            return None
        sid = self.worded(stats[0], x['rec'])
        r = self.game.span(x['rec'], sid)
        unit = (self.table.get(sid) or {}).get('unit') or ''
        rng = (('%s–%s' % (r[0], r[1]) if r[0] != r[1] else str(r[0])) + unit) if r and r[0] is not None else ''
        return dict({'kind': 'sure', 'how': 'essence', 'stat': sid, 'name': self.stat_name(sid, short=True),
                     'tool': self.game.name(x['name']), 'range': rng}, **self.said(sid, True))

    def aim(self, page, sid, low):
        """На что ловят, коротко: «дух от 47», «уровень умений приспешников от +3», «сопротивление холоду от 31%» —
        число в виде свойства игры (знак и процент — по его строке)."""
        if low is None:
            return self.say(sid)
        # процент без знака, число со знаком
        unit = (self.table.get(sid) or {}).get('unit')
        return gamedata.from_value(self.say(sid), ('%s%%' % low) if unit == '%' else '+%s' % low)

    def _in_form(self, page, sid, x):
        """Число в виде свойства игры: «+2», «36», «30%» — по строке свойства стата на странице весов."""
        rec = next((m for m in page['normal'] if self.game.gives(m, sid)), None)
        return craftplan._num(rec, '%g' % x) if rec and x else ('%g' % x if x else '0')

    def _top_words(self, page, sid, level):
        """Лучшее свойство стата на этом уровне предмета словами игры: «+54–56 к духу»."""
        recs = [m for m in page['normal'] if m['lvl'] <= level and self.game.gives(m, sid)]
        if not recs:
            return None
        best = max(recs, key=lambda m: ((self.game.span(m, sid) or (0, 0))[1] or 0, m['lvl']))
        return self.game.text(best)

    def need_floor(self, page, sid, level, worn_val, lack=None, part=None):
        """Порог нужды для нового предмета слота — нужду закрывают, а не доводят до максимума: нехватка (lack;
        иначе остаток после надёжных средств) + что даёт надетый (worn_val), нижним значением ступени, что закрывает
        наверняка. (порог, потолок) — числом строки; порог None — ни одна ступень сама не закрывает. lack и worn_val — числом
        героя: part — доля бонусов предмета (share)."""
        lack = self.rest_lacks().get(sid) if lack is None else lack
        spans = [r for m in page['normal'] if m['lvl'] <= level for r in [self.game.span(m, sid)] if r and r[0] is not None]
        if lack is None or not spans:
            return None, None
        closing = sorted(lo for lo, _hi in spans if hands.number(self.cat, sid, lo, part) >= lack + (worn_val or 0))
        return (closing[0] if closing else None), max(hi for _lo, hi in spans)

    def need_facts(self, slot):
        """Нужды, которые «Нужды» отдали этому слоту: [{kind: need, stat, name, lack, worn, unit; наверняка — how:
        essence, tool, min / top, range; на удачу — min (need_floor), aim, short}]."""
        out, essence = [], False
        for sid in self.need_slots().get(slot) or ():
            w = next((w for w in self._ways.get(sid) or () if w['slot'] == slot), None)
            if w is None:
                continue
            unit = (self.table.get(sid) or {}).get('unit') or ''
            name = self.stat_name(sid, short=True)
            fact = dict({'kind': 'need', 'stat': sid, 'name': name, 'lack': w.get('lack', self._rest.get(sid)), 'worn': w['worn'],
                         'unit': unit}, **self.said(sid, True))
            if w['essence'] and not essence:
                # сущность на предмете одна: наверняка — только первая нужда слота, остальные — порогом ловли
                essence = True
                tool, lo, hi, _rec = w['essence']
                fact.update(how='essence', tool=self.game.name(tool), min=lo, top=hi, base=w['base'],
                            range=('%s–%s' % (lo, hi) if lo != hi else str(lo)) + unit)
            elif w['floor'] is None:
                continue
            else:
                page = w['page']
                num = ('%s%%' % w['floor']) if unit == '%' else '+%s' % w['floor']
                fact.update(min=w['floor'], aim=self.aim(page, sid, w['floor']),
                            short=gamedata.from_value(self.say(sid, True), num))
            out.append(fact)
        return out

    def holds(self, slot, item):
        """Что нужного держит надетый предмет — словами шести мест ядра: [«молния 17%», «огонь 20%»] — места rare / need,
        у каждого — его стат и его число (собственное свойство базы — не место: оно остаётся и у новой той же базы)."""
        out, seen = [], set()
        for side in SIDES:
            for pl in (self.core.places(slot, self.keys.get(slot), item, None) or {}).get(side) or ():
                sid = pl.get('word') or pl.get('stat')
                if pl['state'] != 'line' or pl['kind'] not in ('rare', 'need') or not sid or sid in seen:
                    continue
                part = itemstats.passport(self.cat, dict(item, mods=[item['mods'][pl['index']]])) or {}
                v = itemstats.number(part, sid, _NOT_OWN)
                if v:
                    seen.add(sid)
                    out.append(i18n.beside(self.say(sid, True), '%g%s' % (v, (self.table.get(sid) or {}).get('unit') or '')))
        return out

    def grow_fact(self, slot, cls, page, item, level):
        """Рост слота без своей цели, когда надетое ничего нужного не держит: первый стат билда, который класс
        несёт, — потолок против надетого («сопротивление огню до 35% · на надетом нет»). None — расти некуда."""
        for sid in self.core.want_of(slot):
            found = self.carried(sid, slot)
            spans = [r for m in page['normal'] if m['lvl'] <= level for r in [self.game.span(m, sid)] if r and r[1] is not None]
            if not found.get('affix') or not herostats.may_carry(self.where, sid, slot, cls) or not spans:
                continue
            top, worn = max(hi for _lo, hi in spans), self._value(item, self.cat, sid)
            arm = weapondmg.is_stat(self.cat, sid)
            if arm:             # урон оружия: белая база с лучшим аффиксом против надетого
                base = herostats.base_value(self.cat, sid, item) if item else None
                top = weapondmg.whole((base or 0) + (herostats.own_unit(self.cat, sid, [item], level) or 0)) if base else 0
                worn = weapondmg.whole(worn)
            if top > worn:
                unit = (self.table.get(sid) or {}).get('unit') or ''
                name, top_text = self.say(sid, arm), '%g%s' % (top, unit)
                text = (tr('%s до %s · на надетом %s') % (name, top_text, '%g%s' % (worn, unit)) if worn
                        else tr('%s до %s · на надетом нет') % (name, top_text))
                if isinstance(name, i18n.PropName):
                    # свойство игры: потолок — на месте его числа, своим ключом перевода (поправка П1), «на надетом» —
                    # как было, отдельно (задание 2 stat-props)
                    head = i18n.with_value(name, gamedata.inline_up_to(top_text), text)
                    text = (tr('%s · на надетом %s') % (head, '%g%s' % (worn, unit)) if worn
                            else tr('%s · на надетом нет') % head)
                # line — для страницы «Крафт» (задание 20): без сравнения с надетым — оно в окне
                return {'kind': 'grow', 'stat': sid, 'top': top, 'worn': worn, 'text': text}
        return None

    # --- «Поиск экипировки»: найденный предмет целиком (задание 22) ------------------------------------------------

    # Пауза счёта «Поиска» (задание 22, п. Б): сервер считает его вне замка, но интерпретатор у потоков один — окно
    # сравнения не должно ждать его дольше своей мерки. Вызов сервера (App._find_pause) ждёт, пока замок держит другой
    # поток; зовётся между слотами и между группами баз слота. None — без пауз (тесты, пробы, окно).
    pause = None

    @staticmethod
    def drops_at(bases, level):
        """Базы набора, что падают на уровне level, по алфавиту. Одним названием игра зовёт и разные базы: «Турнирный доспех» —
        три, с сопротивлением огню, холоду или молнии, — здесь каждая, первой та, у которой защита выше."""
        return sorted((b for b in bases or () if (b.get('level') or 1) <= level),
                      key=lambda b: (b['name'], -sum((b.get('props') or {}).values())))

    def sought(self, sb):
        """Базы, что перебирает «Поиск» слота sb (slot_base): названная планом или защитой и те, что падают под тем же
        названием; иначе — все базы класса, что падают герою."""
        every = self.drops_at(sb['bases'], self.ilvl or 0)
        if not (sb['fact'] or sb['named']):
            return every
        return [sb['base']] + [b for b in every if b['name'] == sb['base']['name'] and b is not sb['base']]

    def white_of(self, base, ilvl=None, cells=None):
        """Белая база base (запись каталога или английское название) уровня ilvl (по умолчанию — уровня предметов, что падают герою; Core.white: собственное
        свойство — нижним числом), из памяти на всё время работы: тот же каталог и уровень — тот же предмет. None — текста
        базы не написать."""
        ilvl = ilvl or self.ilvl
        base = self.game.base(base) if isinstance(base, str) else base
        if base is None:
            return None
        k = (id(self.cat), basepick.key(self.cat, base), ilvl, cells)
        got = _WHITES.get(k, _NONE)         # одной операцией (задание 34, шаг 2: память чистят и другие потоки)
        if got is _NONE:
            if len(_WHITES) > 4096:
                _WHITES.clear()
            got = _WHITES[k] = self.core.white(base, ilvl, cells=cells)
        return got

    def find_white(self, base, worn):
        """Белая база base, какой её ищут против надетого worn (white_of): пояс — с ячейками надетого: меньше «Поиск» не зовёт
        (строка charms), а окно их считает."""
        return self.white_of(base, cells=self.charm_slots(worn) or None if worn is not None else None)

    def found(self, slot, key, worn, white, page):
        """Найденный синий предмет базы (задание 22, п. 3.1–3.3): белая база (собственное свойство нижним числом), один
        префикс и один суффикс из обычного набора уровня по весам страницы — против надетого worn ответом сравнения
        программы (Core.versus ядром Desk.core; «Поиск» зовёт её у Desk с порогами автора — for_found). Общий счёт odds с
        проверкой «как есть»."""
        return self.odds(slot, key, worn, white, page)

    def odds(self, slot, key, worn, start, page, sides=SIDES, taken=frozenset(), ok=None, skip=None, ilvl=None, keep=None,
             lvl=0):
        """Шанс, что случайные строки сделают предмет удачей, — один счёт «Поиска» (задание 22, п. 3.1–3.3) и дешёвого пути
        окна (задание 24, часть А). start — начало: белый (стороны sides — обе) или синий с занятой стороной (sides —
        свободная, taken — роды занятой строки); строки — из обычного набора уровня ilvl (по умолчанию — того, что падает
        герою) по весам страницы (craftplan.pool), нижними числами; доля пары — произведение долей сторон (порядок сфер на
        итог не влияет). ok(предмет) — удача (по умолчанию — лучше надетого worn как есть, «Поиск»; дешёвый путь —
        cheap_ok). Удача: начало само (белый лучше как есть; синий — «оставить») — шанс 1; свойство само по себе (у свойства
        с одним числом — порогом по ЧИСЛУ: доля бросков не ниже порога; у гибрида — ступенями, годна ступень, что проходит
        нижними числами); пара (ни одно нижним числом само не проходит, оба — проходят). Общий шанс = 1 − (1 − A)(1 − B) +
        доля пар. Сокращения, что ответа не меняют (ответ монотонен по числу и ступени — сверено полным перебором на девяти
        состояниях): вид свойства (семейства, свойства игры), чья старшая ступень не меняет ни итогов героя, ни статов этапа
        в паспорте предмета, — вне счёта; порог — делением пополам среди чисел, что игра может выбросить (бросков ступеней
        вида), ступенью, в чей бросок число входит (with_rec val: предмет с числом между ступенями или с ложным диапазоном
        программа не узнаёт — сущности на него нет, мерка «оставить» на нём ломается; у «Поиска» порог тот же, что прежде:
        наименьший бросок, что проходит); пары — по парам видов: «старшая × старшая» не проходит — пусто, иначе лесенка
        обходом от угла; skip(старшая ступень префикса, [старшие ступени видов суффикса]) — пар с этим видом префикса нет
        (отсечение дешёвого пути одним сравнением). keep — у дешёвого пути {asis, fams}: свойство, что проходит само только
        через «оставить», засчитано при любой второй строке, а вторая строка может занять род его верной сущности (fams) —
        такие пары проверяются лесенкой; не прошедшие (нижними числами) вычитаются из шанса и из доли свойства (поправка 4
        ведущей к заданию 24). lvl — порог уровня свойства ступени сферы (задание 25: craftplan.pool min_lvl; у строки свойства,
        целиком ниже порога, остаётся высшая ступень); «Поиск» — 0. {white — начало само удача, total, a, b, extra, singles —
        [(доля, сторона, ступени вида по
        возрастанию, порог числом | None, первая годная ступень)], ladders — [(ступени префикса, ступени суффикса, jmin —
        для каждой ступени префикса наименьшая годная ступень суффикса)], q — {id ступени: её доля, что сама не проходит},
        cells — {(id ступени префикса, id ступени суффикса): доля} пар поправки, что не прошли}."""
        core, cat = self.core, self.cat
        ilvl = ilvl or self.ilvl
        test = ok or (lambda it: core.versus(slot, key, it, worn) == 'better')
        memo, tick = {}, getattr(_TICK, 'call', None)

        def vs(it):
            if it is None:
                return False
            sign = craftcore.sig(it)
            if sign not in memo:
                if tick is not None:
                    tick()
                memo[sign] = test(it)
            return memo[sign]

        def mk(item, rec, val=None):
            return core.put(item, rec, None, low=True, val=val)

        if vs(start):
            return {'white': True, 'total': 1.0, 'a': 0.0, 'b': 0.0, 'extra': 0.0, 'singles': [], 'ladders': [], 'q': {},
                    'cells': {}}
        blue = core.turn(start, 'magic', False)
        # строка, что не меняет ни итогов героя, ни статов этапа в паспорте предмета (их мера читает и мимо итогов: сила
        # колец героев кампании), — вне счёта (поправка ведущей А, 03.12)
        stage = lambda it: tuple(sorted((k, x) for k, x in ((self.passport(it) or {}).get('stats') or {}).items()   # noqa: E731
                                        if k in core.want and x))
        tot0, pp0 = core.tot(key, blue), stage(blue)
        one = {}

        def with1(m):
            if m['id'] not in one:
                one[m['id']] = mk(blue, m)
            return one[m['id']]

        weight, kinds, early = {}, {}, {}
        for side in sides:
            pool = craftplan.pool(page, ilvl, side, taken, lvl)
            weight[side] = float(sum(m['w'] for m in pool))
            # ступень, до которой герой не дорос (Core.early), выпасть может — в весе она есть, — но удачи с ней нет
            fit = [m for m in pool if not core.early(start, m)]
            early[side] = sum(m['w'] for m in pool) - sum(m['w'] for m in fit)
            groups = {}
            for m in fit:
                groups.setdefault((tuple(m.get('fams') or ()), tuple(x[0] for x in m.get('st') or ())), []).append(m)
            for g in groups.values():
                g.sort(key=lambda m: (m.get('lvl') or 0, ((m.get('st') or [[None, 0]])[0][1] or 0)))
            kinds[side] = list(groups.values())
        # белый: на другую сторону легла ступень не по уровню — удачное свойство поможет, только если выпало первым
        # (Сферой превращения, по весам обеих сторон): дальше игрок сферу не тратит. Доля удачи свойства, что остаётся
        whole = sum(weight.values())
        safe = {x: 1.0 - (early[craftplan.other_side(x)] / weight[craftplan.other_side(x)] * (1.0 - weight[x] / whole)
                          if len(sides) == 2 and early[craftplan.other_side(x)] > 0 else 0.0) for x in sides}
        frac, singles, rest, mass = {}, [], {x: [] for x in sides}, {x: 0.0 for x in sides}
        for side in sides:
            w = weight[side]
            for g in kinds[side]:
                top = with1(g[-1])
                if top is None or core.dumb(top) or (core.tot(key, top) == tot0 and stage(top) == pp0):
                    continue
                thr, first = None, len(g)
                if all(len(m.get('st') or ()) == 1 and all(isinstance(x, (int, float)) for x in m['st'][0][1:3]) for m in g):
                    # порог — только среди бросков игры (числа ступеней вида), ступенью, в чей бросок число входит: число
                    # между ступенями игра не выбрасывает (заметка автора: «от 14%» у скорости передвижения со ступенями
                    # 10, 15, 20 …)
                    steps = {m['id']: gamedata.rolls(cat, *m['st'][0][:3]) for m in g}
                    rolls = sorted({v for s in steps.values() for v in s})
                    rec_of = lambda v, g=g, s=steps: next(m for m in g if v in s[m['id']])   # noqa: E731
                    if rolls and vs(mk(blue, rec_of(rolls[-1]), rolls[-1])):
                        a_, b_ = 0, len(rolls) - 1
                        while a_ < b_:
                            mid = (a_ + b_) // 2
                            if vs(mk(blue, rec_of(rolls[mid]), rolls[mid])):
                                b_ = mid
                            else:
                                a_ = mid + 1
                        thr = rolls[a_]
                    for m in g:
                        s = steps[m['id']]
                        frac[m['id']] = (len(s) - bisect.bisect_left(s, thr)) / float(len(s)) if thr is not None and s else 0.0
                    first = next((n for n, m in enumerate(g) if frac[m['id']] > 0), len(g))
                    left = [m for m in g if frac[m['id']] < 1.0]
                else:
                    if vs(top):
                        a_, b_ = 0, len(g) - 1
                        while a_ < b_:
                            mid = (a_ + b_) // 2
                            if vs(with1(g[mid])):
                                b_ = mid
                            else:
                                a_ = mid + 1
                        first = a_
                    for n, m in enumerate(g):
                        frac[m['id']] = 1.0 if n >= first else 0.0
                    left = g[:first]
                share = sum(m['w'] / w * frac[m['id']] for m in g) if w else 0.0
                mass[side] += share
                if share > 0:
                    singles.append((share * safe[side], side, g, thr, first))
                if left:
                    rest[side].append(left)
        q = {m['id']: m['w'] / weight[side] * (1.0 - frac.get(m['id'], 0.0)) for side in sides for left in rest[side] for m in left}
        ladders, extra, cells = [], 0.0, {}
        if len(sides) == 2:
            for gp in rest['P']:
                top = with1(gp[-1])
                if top is None or (skip is not None and skip(top, [gs[-1] for gs in rest['S']])):
                    continue
                for gs in rest['S']:
                    if not vs(mk(top, gs[-1])):
                        continue
                    j, jmin = len(gs), []
                    for p in gp:
                        ip = with1(p)
                        if ip is not None:
                            while j > 0 and vs(mk(ip, gs[j - 1])):
                                j -= 1
                        jmin.append(j if ip is not None else len(gs))
                        extra += q[p['id']] * sum(q[x['id']] for x in gs[jmin[-1]:])
                    ladders.append((gp, gs, jmin))
            if keep is not None:
                for n_s, (share, side, g, thr, first) in enumerate(singles):
                    other = 'S' if side == 'P' else 'P'
                    tiers = []
                    for m in g:
                        fr = frac.get(m['id'], 0.0)
                        if fr <= 0:
                            continue
                        x = mk(blue, m, max(m['st'][0][1], thr)) if thr is not None else with1(m)
                        if x is None or keep['asis'](x):
                            break           # как есть — удача при любой второй строке (ответ монотонен), и выше — тоже
                        tiers.append((m, fr, x))
                    fams = frozenset().union(*(keep['fams'](x) for _m, _fr, x in tiers)) if tiers else frozenset()
                    # задание 26: удача через свободные места — вторая строка любого вида может занять место
                    roomy = bool(tiers) and 'room' in keep and any(keep['room'](x) for _m, _fr, x in tiers)
                    lost = 0.0
                    for h in kinds[other] if (fams or roomy) else ():
                        if not roomy and not fams & set(h[0].get('fams') or ()):
                            continue
                        j = len(h)
                        for m, fr, x in tiers:
                            while j > 0 and vs(mk(x, h[j - 1])):
                                j -= 1
                            for t in h[:j]:
                                cell = (m['id'], t['id']) if side == 'P' else (t['id'], m['id'])
                                got = m['w'] / weight[side] * fr * t['w'] / weight[other]
                                if got > cells.get(cell, 0.0):
                                    lost += got - cells.get(cell, 0.0)
                                    cells[cell] = got
                    if lost:
                        singles[n_s] = (share - lost, side, g, thr, first)
            a, b = mass['P'], mass['S']
            total = a * safe['P'] + b * safe['S'] - a * b + extra - sum(cells.values())
        else:
            a, b = (mass['P'], 0.0) if sides[0] == 'P' else (0.0, mass['S'])
            total = mass[sides[0]]
        return {'white': False, 'total': max(0.0, total), 'a': a, 'b': b, 'extra': extra, 'singles': singles,
                'ladders': ladders, 'q': q, 'cells': cells}

    @staticmethod
    def pair_lines(r):
        """Удачные пары найденного предмета (Desk.found) строками-условиями (задание 22, п. 4.4): углы лесенки каждой
        пары видов, раздача жадно по доле — строка берёт все ещё не розданные удачные пары своего прямоугольника («оба
        свойства не слабее названных»), каждая удачная пара — ровно в одной строке. [(доля, (пара видов, ступень
        префикса, ступень суффикса), [клетки])] в порядке раздачи."""
        left, corners = {}, []
        for n, (gp, gs, jmin) in enumerate(r['ladders']):
            last = None
            for i, j in enumerate(jmin):
                for jj in range(j, len(gs)):
                    left[(n, i, jj)] = r['q'][gp[i]['id']] * r['q'][gs[jj]['id']]
                if j < len(gs) and (last is None or j < last):
                    corners.append((n, i, j))
                    last = j
        out = []
        while left and corners:
            best, best_m, cells = None, 0.0, None
            for c in corners:
                n, i0, j0 = c
                got = [x for x in left if x[0] == n and x[1] >= i0 and x[2] >= j0]
                m = sum(left[x] for x in got)
                if m > best_m:
                    best, best_m, cells = c, m, got
            if best is None:
                break
            for x in cells:
                del left[x]
            corners.remove(best)
            out.append((best_m, best, cells))
        return out

    def merge_pairs(self, slot, page, r, pairs):
        """Строки-пары словами (п. 4.3 с поправкой ведущей): строки с одним именем свойства по одну сторону и тем же углом
        (вид и ступень) по другую — одной строкой с меньшим числом, если условие после сведения остаётся ВЕРНЫМ: ни у одного
        сводимого вида нет ступени слабее его угла, но не слабее общего числа (скипетр автора: «дух» дают чистый вид от
        20% и гибрид с маной от 10%, у чистого ступеней ниже 20% нет — «дух от 10% и уровень умений приспешников от +2»);
        иначе строки порознь. Сводятся только свойства с одним числом одного вида числа. [{p, a, b — [(имя, число)]}]"""
        rows = []
        for m, (n, i0, j0), _cells in pairs:
            gp, gs, _jm = r['ladders'][n]
            rows.append({'p': m, 'gp': gp, 'gs': gs, 'i0': i0, 'j0': j0,
                         'a': self.find_parts(slot, page, gp[i0]), 'b': self.find_parts(slot, page, gs[j0])})

        def one(parts):
            # (имя, число, процент ли) строки словами программы с одним именем и числом — или None (у гибрида число —
            # того стата, которым программа строку называет)
            if len(parts) != 1 or parts[0][1] is None:
                return None
            lo = str(parts[0][1])
            try:
                return str(parts[0][0]), float(lo.strip('+%').replace(',', '.')), lo.endswith('%')
            except ValueError:
                return None

        for side in ('a', 'b'):
            tiers, corner = ('gp', 'i0') if side == 'a' else ('gs', 'j0')
            far, far_i = ('gs', 'j0') if side == 'a' else ('gp', 'i0')
            groups = {}
            for x in rows:
                got = one(x[side])
                if got is not None:
                    groups.setdefault((id(x[far]), x[far_i], got[0], got[2]), []).append((x, got[1]))
            for (_f, _i, name, pct), group in groups.items():
                if len(group) < 2:
                    continue
                low = min(v for _x, v in group)
                # верно ли «от low»: у каждого вида нет ступени ниже его угла, где бросок с тем же именем не слабее
                # low (ступень меряется нижними числами — её бросок выше в счёт не идёт, а под слова попадает)
                weak = [one(self.find_parts(slot, page, top_rolls(t))) for x, _v in group for t in x[tiers][:x[corner]]]
                if any(w is not None and w[0] == name and w[2] == pct and w[1] >= low for w in weak):
                    continue
                keep = min(group, key=lambda xv: xv[1])[0]
                for x, _v in group:
                    if x is not keep:
                        keep['p'] += x['p']
                        rows.remove(x)
        return rows

    @staticmethod
    def part_number(part):
        """(число, процент ли) части свойства («+16», «43%»); None — части без числа (гибрид словами целиком)."""
        lo = part[1]
        if lo is None:
            return None
        lo = str(lo)
        try:
            return float(lo.strip('+%').replace(',', '.')), lo.endswith('%')
        except ValueError:
            return None

    def merge_singles(self, slot, page, kinds):
        """Строки-свойства «Поиска» (п. 4.3 с поправкой ведущей): виды с одним именем — одной строкой («энергетический щит
        от +21 или от 27%»), если условие после сведения остаётся ВЕРНЫМ: у вида нет броска с тем же именем и видом
        числа, что слабее его порога, но не слабее общего числа строки (у свойства с одним числом — броска ступеней
        вида, у многочисленного — ступени ниже первой проходящей); такой вид — своей строкой. Гибрид (часть без
        числа) — всегда своей строкой. kinds — [{parts, p, rec, thr, g, first}] по порядку; [{parts, p, rec, thr}]."""
        groups = {}
        for x in kinds:
            one = len(x['parts']) == 1 and self.part_number(x['parts'][0]) is not None
            groups.setdefault(str(x['parts'][0][0]) if one else ('#', id(x)), []).append(x)
        out = []
        for name, group in groups.items():
            low = {}
            for x in group:
                v = self.part_number(x['parts'][0])
                if v is not None and (v[1] not in low or v[0] < low[v[1]]):
                    low[v[1]] = v[0]
            keep, alone = [], []
            for x in group:
                v = self.part_number(x['parts'][0])
                weak = len(group) > 1 and v is not None and self.weak_rolls(slot, page, x, name, v, low[v[1]])
                (alone if weak else keep).append(x)
            if keep:
                out.append({'parts': [q for x in keep for q in x['parts']], 'p': sum(x['p'] for x in keep),
                            'rec': keep[0]['rec'], 'thr': keep[0]['thr']})
            out += [{'parts': x['parts'], 'p': x['p'], 'rec': x['rec'], 'thr': x['thr']} for x in alone]
        return out

    def weak_rolls(self, slot, page, x, name, v, low):
        """Есть ли у вида x бросок с именем name и видом числа v, что слабее его порога v, но не слабее low: у свойства с
        одним числом — в ступенях вида, у многочисленного — ступень ниже первой проходящей с таким числом."""
        own, pct = v
        if own <= low:
            return False
        if x['thr'] is not None:
            return any(isinstance(m['st'][0][1], (int, float)) and max(m['st'][0][1], low) < own and max(m['st'][0][1], low) <= m['st'][0][2]
                       for m in x['g'] if m.get('st'))
        # многочисленное: ступень ниже первой проходящей, чей верхний бросок с тем же именем не слабее low
        for t in x['g'][:x['first']]:
            parts = self.find_parts(slot, page, top_rolls(t))
            w = self.part_number(parts[0]) if len(parts) == 1 else None
            if w is not None and str(parts[0][0]) == name and w[1] == pct and w[0] >= low:
                return True
        return False

    def find_parts(self, slot, page, rec, val=None):
        """Свойство словами программы (задание 22, п. 4.3–4.4) — [(имя, нижнее число)]. Каждая строка игры, что идёт в
        меру (статы героя и этапа; здоровье, что модель героя превращает в энергощит, — своим статом): имя стата в
        именительном («сила», «броня» — «поймать силу» пишут цели, не «Поиск»); у строки в несколько статов — её своё имя
        в программе, как на всей странице («сопротивление всем стихиям», Desk.line_name), а нет своего — имена статов
        вместе («энергетический щит и броня»); число — нижнее число строки (val —
        порог свойства с одним числом) в виде свойства («+16», «43%»). Свойство из нескольких таких строк (гибрид) —
        одна часть без числа: все строки с числами через «и» («энергетический щит от 6% и здоровье от +7») — так его не
        свести с другим видом и не прочесть как вид с одной строкой: условие строки верно, как написано. Строки, что в
        меру не идут (мана гибрида у билда без маны), не называются; [] — в меру не идёт ни одна."""
        st = rec.get('st') or ()
        if val is not None and len(st) == 1:
            st = [[st[0][0], val, val]]
        want = list(self.core.want_of(slot) or ()) + [x for x in self.core.want if x not in self.core.want_of(slot)]
        owner, reach = self.stat_owner(), self.core.reach_on((page or {}).get('class'))
        fmts = [str(f) for f in rec.get('fmt') or ()]
        parts = []
        for j, (line, lo, _hi) in enumerate(st):
            sids = [x for x in want if x in owner.get(line, ())]
            if not sids and line in reach:
                sids = [x for x in self.table if x in owner.get(line, ())]
            if not sids or not isinstance(lo, (int, float)):
                continue
            sids = self.worded_all(sids, {'st': [[line]]})
            # строка игры, среди статов которой есть она сама свойством (план держит её в списке свойством рядом со
            # связкой автора, что её тоже считает), называется этим свойством — одна, без имён остальных статов: это и
            # есть её своё имя в программе; порядок списка на вид не влияет (поправка П3 ведущего к заданию 2)
            prop = next((x for x in sids if (self.table.get(x) or {}).get('line') == line), None)
            names = [self.say(prop)] if prop else merged([self.say(x) for x in sids])
            if len(names) == 1:
                name = names[0]
            else:
                name = self.line_name(page, rec, line, sids) or tr('%s и %s') % (i18n.join(', ', names[:-1]), names[-1])
            pct = '%' in (fmts[j] if j < len(fmts) else (fmts[0] if fmts else ''))
            parts.append((name, ('%g%%' % lo) if pct else '+%g' % lo))
        if len(parts) < 2:
            return parts
        # строки одного имени — рядом, имя один раз: «энергетический щит от 6% и от +5»
        first = {}
        for n, _lo in parts:
            first.setdefault(str(n), len(first))
        parts.sort(key=lambda x: first[str(x[0])])
        # у свойства игры порог — на месте его числа (gamedata.from_value; у остальных — «имя от N», как было)
        words = [tr('от %s') % lo if k and str(n) == str(parts[k - 1][0]) else gamedata.from_value(n, lo)
                 for k, (n, lo) in enumerate(parts)]
        return [(tr('%s и %s') % (i18n.join(', ', words[:-1]), words[-1]), None)]

    def line_name(self, page, rec, line, sids):
        """Своё имя строки игры line записи rec, что идёт в несколько статов sids (поправка ведущей к заданию 22): то,
        что даёт ей kind_names (задание 20 — так её называют «Улучшение надетого» и окно) в паре со строкой одного стата
        той же головы: «сопротивление всем стихиям», «сопротивление огню и холоду». Пары с той же головой нет (у
        «повышения брони и энергетического щита» имя стата не совпадает с хвостом строки игры) — None: тогда «Поиск»
        называет её именами статов вместе. Помнится на Desk."""
        cache = self.__dict__.setdefault('_line_names', {})
        k = (id(page), line, tuple(sids))
        if k in cache:
            return cache[k]
        got = None
        keys = [x for x in rec.get('lines') or () if line in str(x).split()]
        st = [x for x in rec.get('st') or () if x[0] == line]
        if keys and st:
            j = list(rec.get('lines') or ()).index(keys[0])
            own = dict(rec, lines=keys[:1], st=st[:1], fmt=list(rec.get('fmt') or ())[j:j + 1])
            owner = self.stat_owner()
            for sid in sids:
                for m in (page or {}).get('normal') or ():
                    if len(m.get('st') or ()) != 1 or len(m.get('lines') or ()) != 1:
                        continue
                    if [x for x in self.table if x in owner.get(m['st'][0][0], ())] != [sid]:
                        continue
                    names = self.kind_names([(m, [sid]), (own, list(sids))])
                    if (len(names) == 2 and str(names[0]).lower() == str(self.goal_name(sid)).lower()
                            and 'N' not in str(names[1]).replace('%', ' ').split()):
                        got = names[1]
                        break
                if got is not None:
                    break
        cache[k] = got
        return got

    def find_words(self, parts):
        """[(имя, число)] одной строкой: «энергетический щит от +21 или от 27%» (задание 20, one_name)."""
        return either_words(*self.one_name([x[0] for x in parts], [x[1] for x in parts])) if parts else ''

    def implicit_words(self, base):
        """Собственное свойство базы словами игры на языке страницы, с диапазоном броска: «+20–30% к сопротивлению огню»;
        несколько строк — через « · ». '' — свойства нет или его не написать."""
        out = []
        for mid in (base or {}).get('implicits') or ():
            rec = (self.cat.get('implicits') or {}).get(mid) or {}
            vals = dict(zip(rec.get('stats') or (), rec.get('vals') or ()))
            for key in rec.get('lines') or ():
                text = itemstats.game_line(self.cat, key, [vals.get(s) or (0, 0) for s in key.split()], self.game.lang)
                if text:
                    out.append(text)
        return ' · '.join(out)

    def odds_lines(self, slot, page, r):
        """Строки шанса словами «Поиска» (задание 22, п. 4.3–4.4; задание 24 — те же у дешёвого пути окна, «если
        выпадет»): свойства (merge_singles) по доле; пары (pair_lines, merge_pairs) — первые четыре от 0,1%; остаток пар —
        «другие сочетания». ([{kind: cond, text, odds, p} | {kind: pair, a, b, odds, p} | {kind: rest, odds, p}], conds —
        свойства по убыванию доли: {parts, p, rec, thr})."""
        est = craftplan.guessed(page)           # веса страницы — допущение, каждый шанс — «оценка»
        kinds = []
        for share, _side, g, thr, first in r['singles']:
            rec = g[-1] if thr is not None else g[min(first, len(g) - 1)]
            parts = self.find_parts(slot, page, rec, thr)
            if parts:
                kinds.append({'parts': list(parts), 'p': share, 'rec': rec, 'thr': thr, 'g': g, 'first': first})
        conds = sorted(self.merge_singles(slot, page, kinds), key=lambda x: -x['p'])
        lines = [{'kind': 'cond', 'text': self.find_words(c['parts']), 'odds': estimated(luck_words(c['p']), est), 'p': c['p']}
                 for c in conds]
        pairs = sorted(self.merge_pairs(slot, page, r, self.pair_lines(r)), key=lambda x: -x['p'])
        shown_m = 0.0
        for x in pairs[:4]:
            if x['p'] < 0.001:
                continue
            lines.append({'kind': 'pair', 'a': self.find_words(x['a']), 'b': self.find_words(x['b']),
                          'odds': estimated(luck_words(x['p']), est), 'p': x['p']})
            shown_m += x['p']
        if r['extra'] - shown_m >= 0.001:
            lines.append({'kind': 'rest', 'odds': estimated(luck_words(r['extra'] - shown_m), est), 'p': r['extra'] - shown_m})
        return lines, conds

    def told(self, slot, r):
        """Исход r (found) — тем, что строка «Поиска» о нём говорит: у одноимённых баз с одним ответом строка одна."""
        lines = () if r['white'] else self.odds_lines(slot, r['page'], r)[0]
        return (r['white'], str(luck_words(r['total']))) + tuple(
            tuple(str(x.get(k)) for k in ('kind', 'text', 'a', 'b', 'odds')) for x in lines)

    def twin_words(self, bases, rest):
        """Чем базы bases отличаются от rest, которые игра зовёт так же: ('own', слова) — собственным свойством («+20–25% к
        сопротивлению холоду»), ('fact', слова) — при том же свойстве защитой («уклонение базы 148»). None — нечем."""
        own = list(dict.fromkeys(self.implicit_words(b) for b in bases))
        if all(own) and not set(own) & {self.implicit_words(b) for b in rest}:
            return 'own', either_words(own)
        for sid, st in self.table.items():
            num = [(b.get('props') or {}).get(st.get('prop')) or 0 for b in bases]
            if num[0] and len(set(num)) == 1 and num[0] not in [(b.get('props') or {}).get(st['prop']) for b in rest]:
                return 'fact', self._fact_words(dict({'kind': 'base', 'ok': True, 'new': num[0],
                                                      'name': self.stat_name(sid, short=True)}, **self.said(sid, True)))
        return None

    def find_at(self):
        """Место строки заголовка «Поиска» (задание 22, п. 4.9): где падают предметы того уровня, что падают герою сейчас
        (как place называет его). None — места нет."""
        spot = self.place(None, None, None, 1)
        return spot.get('name') if spot and spot.get('kind') in ('zone', 'maps') else None

    def find_of(self, slot, row=None):
        """«Поиск экипировки» строки слота (задание 22): {state — sure | odds | nothing | none | unique, empty — слот пуст
        или надетое не запомнено (blind), base, icon — что искать (None — «любая база»), p — общий шанс показанной базы
        (порядок списка), own — чем названная база отличается от одноимённых, чей ответ другой (twin_words), — нет таких,
        нет и поля, lines — справа по порядку: {kind: head — «лучше надетого, если на нём», odds} | {kind: cond,
        text, odds, p} | {kind: pair, a, b, odds, p} | {kind: rest — «другие сочетания», odds} | {kind: sure}, grey — серым:
        {kind: own | fact | later | top | charms, text} | {kind: other, names, more, odds | sure} | {kind: any, odds}}.
        Считается раз на Desk (на состояние). Окно читает его только у надетого: строка «искать» (seek_row, задание 33, А)."""
        cache = self.__dict__.setdefault('_finds', {})
        if slot not in cache:
            cache[slot] = self._find(slot, row or {})
            n = self.place_n(slot, self.keys.get(slot))
            if n is not None and isinstance(cache[slot], dict):
                # кусок 3: место, с которым сравнивает строка самоцветов, — номер гнезда (пустое или самый слабый вставленный)
                cache[slot] = dict(cache[slot], place=n)
        return cache[slot]

    def _find(self, slot, row):
        key = self.keys.get(slot)
        worn = (self.worn.get(key) or {}).get('item')
        if row.get('none') or self.nothing_sought(slot):
            return {'state': 'none', 'base': self.worn_base(worn) if worn is not None else None,
                    'icon': gamedata.item_icon(self.cat, worn, self.icons) if worn is not None else None}
        if worn is not None and worn.get('rarity') == 'unique':
            return {'state': 'unique', 'base': self.worn_base(worn), 'icon': gamedata.item_icon(self.cat, worn, self.icons)}
        sb = self.slot_base(slot)
        if not sb or not sb.get('base'):
            return {'state': 'none'}
        named = bool(sb['fact'] or sb['named'])
        # got — (название, ответ) -> (исход, базы): одноимённые базы с одним ответом — одна строка, с разными — каждая своя
        memo, got, sought = {}, {}, self.sought(sb)
        names = [b['name'] for b in sought]
        for base in sought:
            white = self.find_white(base, worn)
            if white is None:
                continue
            page = craftplan.page_of(self.cat, base) or sb['page']
            blue = dict(white, rarity='magic')
            # шанс обещает то, что окно скажет о находке: её меряет Desk с мерой окна (for_found: пороги автора, ячейки пояса).
            # Базы, которую план зовёт по имени, в этой мере нет: с ней «наверняка» сменило бы окну слово о надетом (К4)
            seen = self.for_found(slot, key, white)
            # одна группа — один счёт: та же мера, страница весов, свойства базы, итоги героя и статы этапа в паспорте белой
            # базы (сила янтарного амулета итогов не меняет, но мера её читает)
            sign = ((seen.gauge or {}).get('sig'), id(page),
                    tuple(sorted((k, round(x, 6) if isinstance(x, float) else x) for k, x in self.core.tot(key, blue).items())),
                    tuple(sorted((base.get('props') or {}).items())), base.get('class'),
                    tuple(sorted((k, x) for k, x in ((self.passport(blue) or {}).get('stats') or {}).items() if k in self.core.want and x)))
            if sign not in memo:
                if self.pause is not None:
                    self.pause()
                memo[sign] = dict(seen.found(slot, key, worn, white, page), page=page)
            r = memo[sign]
            got.setdefault((base['name'], self.told(slot, r) if names.count(base['name']) > 1 else None), (r, []))[1].append(base)
        out = {'empty': worn is None, 'blind': slot in self.blind, 'base': None, 'icon': None}
        if not got:
            return dict(out, state='nothing')
        worn_base = (worn or {}).get('base_en')
        order = sorted(got, key=lambda k: (-round(got[k][0]['total'], 6), k[0] != worn_base, k[0]))

        def differ(keys):
            """Чем базы строк keys, одного названия, отличаются от остальных с этим названием (twin_words). None — других нет."""
            rest = [b for k in order if k[0] == keys[0][0] and k not in keys for b in got[k][1]]
            return self.twin_words([b for k in keys for b in got[k][1]], rest) if rest else None

        r, bases = got[order[0]]
        base = bases[0]
        self._find_best[slot] = base        # задание 47: база шапки «Поиска» — белая база строки «под крафт»
        same = not named and all(abs(got[k][0]['total'] - r['total']) < 1e-9 for k in order)
        twin = None
        if named or not same:
            twin = differ(order[:1])
            out.update({'own': twin[1]} if twin else {}, base=self.game.base_name(base), icon=self.base_icon(base))
        if not r['white'] and r['total'] < 0.001:
            # искать нечего: строка — о том, что надето (база и рисунок надетого), как было
            return dict(out, state='nothing', p=r['total'], base=self.worn_base(worn) if worn is not None else None,
                        icon=gamedata.item_icon(self.cat, worn, self.icons) if worn is not None else None)
        lines, grey = [], []
        if r['white']:
            lines.append({'kind': 'sure'})
            # чем база отличается от одноимённых, сказано у её названия (own) — второй раз не говорится
            words = None if twin and twin[0] == 'own' else either_words(list(dict.fromkeys(self.implicit_words(b) for b in bases)))
            if words:
                grey.append({'kind': 'own', 'text': tr('собственное свойство: %s') % words})
            if sb['fact'] and any(b is sb['base'] for b in bases) and not (twin and twin[0] == 'fact'):
                fw = self._fact_words(dict(sb['fact'], kind='base'))
                if fw:
                    grey.append({'kind': 'fact', 'text': fw})
        else:
            lines.append({'kind': 'head', 'odds': estimated(luck_words(r['total']), craftplan.guessed(r.get('page')))})
            more, conds = self.odds_lines(slot, r['page'], r)
            lines += more
        # другие базы — только у строки, что назвала лучшую базу из многих (базы с одним процентом — одной строкой)
        if not named and not same:
            groups = []
            for b in order[1:]:
                t = got[b][0]
                word = tr('наверняка') if t['white'] else estimated(luck_words(t['total']), craftplan.guessed(t.get('page')))
                if groups and str(groups[-1]['word']) == str(word):
                    groups[-1]['bases'].append(b)
                else:
                    groups.append({'word': word, 'bases': [b], 'p': t['total'], 'sure': t['white']})
            groups = [g for g in groups if g['sure'] or g['p'] >= 0.001]
            for n, g in enumerate(groups):
                names_ = []
                for name in dict.fromkeys(k[0] for k in g['bases']):
                    keys = [k for k in g['bases'] if k[0] == name]
                    x, name = differ(keys), self.game.base_name(got[keys[0]][1][0])
                    names_.append(i18n.join(', ', [name, x[1]]) if x else name)
                if n == len(groups) - 1 and order[-1] in g['bases'] and len(order) - 1 - sum(len(x['bases']) for x in groups[:-1]) == len(g['bases']):
                    grey.append(dict({'kind': 'any'}, **({'sure': True} if g['sure'] else {'odds': g['word']})))
                else:
                    grey.append(dict({'kind': 'other', 'names': names_[:3], 'more': max(0, len(names_) - 3)},
                                     **({'sure': True} if g['sure'] else {'odds': g['word']})))
        if not r['white']:
            first = next((c for c in (conds if not r['white'] else ())), None)
            sid = None
            if first is not None and first['thr'] is not None:
                ids = [x[0] for x in first['rec'].get('st') or ()]
                sid = next((s for s in (self.core.carrier(x, ids) for x in self.core.want_of(slot) or self.core.want)
                            if self.game.gives(first['rec'], s)), None)
            if sid is not None:
                page = r['page']
                low = first['thr']
                rng = self.game.span(dict(first['rec'], st=[[first['rec']['st'][0][0], low, low]]), sid)
                floor = rng[0] if rng and rng[0] is not None else low
                later = self.later(page, sid, floor, first['rec'])
                same = self.same_kind(page, sid, first['rec'])
                ups = [m for m in same if (m.get('lvl') or 0) > (self.ilvl or 0)
                       for x in [self.game.span(m, sid)] if x and x[0] is not None and x[0] > floor]
                if later:
                    grey.append({'kind': 'later', 'text': later})
                elif not ups:
                    tops = [x[1] for m in same for x in [self.game.span(m, sid)] if x and x[1] is not None]
                    if tops:
                        grey.append({'kind': 'top', 'text': tr('выше {0} в игре нет').format(
                            ('%g%%' if self.is_pct(first['rec'], sid) else '+%g') % max(tops))})
            _low, charms = self.place_low(sb, worn, None, [], False)
            name = self.charm_name() if charms and charms > 1 else None
            if name:
                grey.append({'kind': 'charms', 'text': tr('%s от %s') % (name, charms)})
        return dict(out, state='sure' if r['white'] else 'odds', p=r['total'], lines=lines, grey=grey)

    def slots(self, holders=()):
        """Строки слотов: {change: [строка], keep: [строка]} — внутри групп порядок слотов страницы «Игра». Страница «Крафт»
        раскладывает их на два списка (задание 18): «Поиск экипировки» — каждая строка, только о новой базе (seek — что о
        ней, для порядка и правой ячейки); «Улучшение надетого» — строки с upgrade: шаг, который окно называет надетому. unseen — надетое записано простой копией, и шага его
        не назвать (unseen_worn)."""
        by = {h.get('slot'): h for h in holders or () if h.get('slot')}
        rows = []
        for s in self.at.get('slots') or []:
            if by and s['id'] not in by and s['id'] not in self.slot_places:
                continue
            if s['id'] not in self._rows or by.get(s['id']) != self.holders.get(s['id']):
                if self.pause is not None:
                    self.pause()
                self._rows[s['id']] = self.slot_row(s, by.get(s['id']))
            rows.append(self._rows[s['id']])
            # слот с несколькими местами (самоцветы): строка слота — только «Поиск» (место ref_place); каждый вставленный —
            # своей строкой «Улучшения надетого» (upOnly: в «Поиск» не идёт), имя места — «Гнездо N»
            if s['id'] in self.slot_places:
                self._rows[s['id']]['upgrade'] = None
                for k in self.slot_places[s['id']]:
                    if (self.worn.get(k) or {}).get('item'):
                        rows.append({'slot': s['id'], 'key': k, 'name': self.place_name(s['id'], k), 'upOnly': True,
                                     'group': 'keep', 'find': None})
        for n, r in enumerate(rows):
            if self.pause is not None and not ('upgrade' in r and 'find' in r):
                self.pause()             # пауза между слотами (задание 22, п. Б)
            r['n'] = n                   # место слота в порядке «Игры»: при равных шансах списки идут им
            if 'upgrade' not in r:
                r['upgrade'] = self.upgrade_of(r['slot'], r.get('key'))
                r['unseen'] = self.unseen_worn(r['slot'], r.get('key'))
            if 'find' not in r:
                r['find'] = self.find_of(r['slot'], r)      # «Поиск экипировки» (задание 22) — только страница
                if self.craft_gate(r['slot']) is not None:  # задание 47: белая база шапки «Поиска» под крафт
                    self.craft_ahead(r['slot'])             # будет ли у неё строка — видно ли это до счёта слова
                    self.craft_later(r['slot'])             # задание 48: её серая строка «позже» — тем же счётом
        return {'change': [r for r in rows if r['group'] == 'change'], 'keep': [r for r in rows if r['group'] == 'keep']}

    def unseen_worn(self, slot, key=None):
        """Записано ли надетое этого слота простой копией (itemcopy.short), а крафт о нём сказал бы: шага его в «Улучшении
        надетого» и сущности на нём в «Нуждах» нет — страница называет слот и просит подробную копию."""
        key = key or self.keys.get(slot)
        item = (self.worn.get(key) or {}).get('item')
        return itemcopy.short(item) and (self.answer(slot, key, item, 'worn') or {}).get('kind') == 'short'

    def unseen_essence(self, needs, gone=None):
        """Синее надетое из простой копии, на котором одну из нужд needs (статы) дала бы сущность: стоит ли на нём уже свойство
        её рода, не видно, и средством она не названа. «Шлем · не видно префиксов и суффиксов — скопируйте через Ctrl+Alt+C»;
        None — такого нет. gone — место, чей предмет снимают."""
        names = []
        for key, item in self.items():
            if key == gone or not itemcopy.short(item) or item.get('rarity') != 'magic' or item.get('corrupted'):
                continue
            base = basepick.of_item(self.cat, item)
            page = craftplan.page_of(self.cat, base) if base else None
            if page and any(sid not in self.no_gear and self._surely(sid, item, page) for sid in needs):
                names.append(self.place_name(self.slot_of_key(key), key))
        return i18n.join(' · ', [i18n.join(', ', names), unseen()]) if names else None

    def unseen_words(self):
        """«Нужды», строка под заголовком рядом с blind_words: на каком надетом простая копия скрыла средство для нужды, которую
        названные средства не закрывают (unseen_essence). None — сказать нечего."""
        rows = [r for r in self.needs() if r['state'] == 'open']
        return self.unseen_essence([r['id'] for r in rows if self._after[r['id']] < r['cap']])

    def upgrade_of(self, slot, key=None):
        """«Улучшение надетого» (задание 18): шаг, который окно называет надетому этого слота (тот же ответ — answer;
        средство «Нужд» на нём — первым) — {tool, aim, odds, icons — шаг окна; then — шаг, ради которого подготовительный
        (Сфера царей, превращения, снятие): {tool, aim, odds, icons} — словами строки «потом» окна (дополнение 2, А); or —
        остальные ступени цели, строки «или» окна: [{text, odds}] (Б); p — место в списке: шанс на экране (наверняка — 1),
        у подготовительного — шанс шага с целью, у шага со ступенями — шанс шага целиком (любая цель); base — база
        надетого, icon — его рисунок}. None — шага нет: «Готово на сейчас», «Пока нечем», «Не вкладывать: на замену»,
        уникальный, осквернённый, слот пуст. «Проще» и «позже» окна сюда не идут.
        Задание 20: lines — исходы строками [{text, odds}], один стат на строку со своим шансом (stat_lines): первая —
        «поймать …», дальше — «или …»; у подготовительного — верхняя ступень шага, ради которого он (нижних ступеней у него
        и раньше не было); у верного шага — его итог и «наверняка». Задание 33, А.5: строки шага — те же, что у окна
        надетого (outcome_lines — одна функция с why_rows): подпись окна — глаголом в тексте («поймать …», у верного —
        «даёт …»), ступени ниже верхней — mut (приглушённо). swap — руна на место руны: {tool — руна, out — та, что
        уйдёт}: фразу клеит страница («на место «…»» — серым хвостом). key — место (у слота с несколькими местами —
        гнездо самоцвета; по умолчанию — место слота). Задание 6: after — шаг с гнездом «потом» после строк шага (after_of;
        ключа нет — шага «потом» нет). small — почему средство шага не стоит тратить (weighed): строка приглушена и внизу."""
        key = key or self.keys.get(slot)
        item = (self.worn.get(key) or {}).get('item')
        if item is None:
            return None
        a = self.answer(slot, key, item, 'worn') or {}
        st = a.get('step')
        if not isinstance(st, dict) or a.get('kind') not in ('next', 'yes'):
            return None
        then, alts, lines, swap = None, [], [], None
        # первым — тот же шаг, что у окна (worn_order): шаг не ядра — как средство «Нужд» (верный шаг не ядра; руна роста
        # первой — К1(38)), иначе шаг ядра; шаг с гнездом «потом» — после строк (задание 6)
        first, sock = self.worn_order(slot, key, item) or (None, None)
        pre = [first] if first is not None else []
        if pre:
            p = 1.0 if pre[0].get('sure') else (pre[0].get('p') or 0.0)
            if pre[0].get('over'):
                swap = {'tool': craftplan._tool(self.game, pre[0]), 'out': self.game.name(pre[0]['over'])}
            # задание 33, А.5: строки — те же, что у окна надетого (why_rows средства «Нужд»): у верного — «даёт …»
            lines = self.page_lines(self.outcome_lines(st, self.pre_step(item, pre[0])))
        else:
            used = self.world_item(key, item)
            s = (self.worn_core(key).answer(slot, key, used) or {}).get('step') or {}
            p = 1.0 if s.get('sure') else (s.get('pTop', s.get('p')) or 0.0)
            ctx = self.then_ctx(slot, key, item, s, self.worn_core(key), used) if s.get('act') else None
            nxt = ctx[0] if ctx else None
            if nxt:
                later = self.step_row(nxt)
                then = {'tool': later['tool'], 'aim': later['aim'], 'odds': later['odds'], 'icons': later.get('icons') or []}
                p = 1.0 if nxt.get('sure') else (nxt.get('pTop', nxt.get('p')) or 0.0)
                if ctx[2] is not None:
                    lines = self.said_lines([x for x in self.stat_lines(nxt, slot, key, ctx[2], ctx[1]) if x['top']])
            elif s.get('act'):
                alts = [{'text': x['text'], 'odds': x['odds']} for x in self.lower_rows(s, verb=False)]
                if alts and not s.get('sure') and s.get('p') is not None:
                    p = max(p, s['p'])
                # задание 33, А.5: строки — те же, что у окна надетого (why_rows): у верного шага — «даёт …» и
                # «наверняка», ступени ниже верхней — приглушённо (mut)
                lines = self.page_lines(self.outcome_lines(st, s, self.stat_lines(s, slot, key, used, self.worn_core(key))))
        if not lines:
            lines = [{'text': (then or st).get('aim'), 'odds': (then or st).get('odds')}]
        return {'tool': st.get('tool'), 'aim': st.get('aim'), 'odds': st.get('odds'), 'icons': st.get('icons') or [],
                'then': then, 'or': alts, 'lines': lines, 'swap': swap, 'p': shown(p), 'base': self.worn_base(item),
                'icon': gamedata.item_icon(self.cat, item, self.icons), 'small': a.get('small'),
                **({'after': self.after_of(item, sock)} if sock is not None else {})}

    def after_of(self, item, s):
        """«Улучшение надетого», задание 6: шаг с гнездом s «потом» после строк шага — {tool, icons, swap — у руны на место
        руны {tool — руна, out — та, что уйдёт} (фразу клеит страница, как у шага первым), lines — что даёт и «наверняка»
        [{text, odds}]}: те же слова, что у строк «потом» окна (then_rows); цены у шага списка нет и первым."""
        row = self.step_row(s)
        swap = {'tool': craftplan._tool(self.game, s), 'out': self.game.name(s['over'])} if s.get('over') else None
        return {'tool': row['tool'], 'icons': row['icons'] or [], 'swap': swap,
                'lines': [{'text': self.then_gives(item, s, row), 'odds': odds_words(1.0)}]}

    def then_step(self, slot, key, item, s):
        """Шаг, ради которого подготовительный (Сфера царей, превращения, снятие), — строка «потом» окна и «Улучшения
        надетого». None — шаг не подготовительный."""
        if s.get('act') not in ('regal', 'transmute', 'clear'):
            return None
        return s.get('then') or (self.core.path(slot, key, item, s, 1) or [None])[0]

    def worn_base(self, item):
        """База надетого словами игры (у синего и жёлтого — база, не имя предмета: «Лунный амулет», а не «Кобальтовый
        Лунный амулет шторма»); уникальный — его имя на языке страницы (задание 19: копия пишет его на языке клиента —
        «Ремень Мегинорда» на английской странице); уникального, которого нет в каталоге, — как в копии."""
        if item.get('rarity') == 'unique':
            found = gamedata.find_unique(self.cat, item.get('lang'), item.get('name'), item.get('base_en'))
            if found:
                return self.unique_name(found[0])
            return item.get('name') or item.get('base')
        return (self.game.item_base(item) if item.get('base_en') else None) or item.get('base')

    def unique_name(self, en):
        """Имя уникального на языке страницы — «Местное (English)», как у баз (i18n.game_name); местного имени в слое
        языка каталога нет — английское."""
        index = self.cat.setdefault('_unique_local', {})
        if self.lang not in index:
            back = {}
            for local, ens in (((self.cat.get('lang') or {}).get(self.lang) or {}).get('uniques') or {}).items():
                for e in ([ens] if isinstance(ens, str) else ens):
                    back.setdefault(e, local)
            index[self.lang] = back
        return i18n.game_name(index[self.lang].get(en), en, self.lang)

    # --- предмет на столе и строка окна сравнения --------------------------------------------------------------------

    def holes(self, key, item, skip=None, extra=None):
        """Дыры от замены предмета места key на item (None — место пустеет): статы с пределом ниже предела.
        [(стат, было, станет, потеря)] от большей потери; skip — стат, который замена сама закрывает; extra — прибавки
        назначенных средств «Нужд»."""
        now, caps = self.totals()
        # вещь другой руки уходит вместе с предметом (строка руки swap, поправка 5 ведущей): после замены — без неё
        then, _ = self.totals(dict({k: None for k in self.gone if k != key}, **{key: item}) if self.gone else (key, item))
        extra = extra or {}
        out = []
        moot = self.moot()
        for sid, cap in caps.items():
            if sid in moot or sid == skip:
                continue                # стат, который план делает ненужным, дырой не бывает
            a, b = (now.get(sid) or 0) + extra.get(sid, 0), (then.get(sid) or 0) + extra.get(sid, 0)
            loss = min(a, cap) - min(b, cap)
            if loss > 0 and b < cap:
                out.append((sid, a, b, loss))
        return sorted(out, key=lambda h: -h[3])

    def hole(self, key, item, skip=None, extra=None):
        """Самая большая из дыр замены (holes): (стат, было, станет, потеря). None — дыры нет."""
        found = self.holes(key, item, skip, extra)
        return found[0] if found else None

    def omens(self, s):
        """Предзнаменования шага («Верстак», окно, карточка слота): [{name, does, odds, odds0, icon}] — сторона у возвышения и
        кости, отголоски Бездны у кости и раскрытия (второй набор). Шанс с ним и без него — шага: верхней ступени его цели
        (К2 ведущей к заданию 28: предзнаменование действует на весь бросок, игрок читает строку как шанс шага); «позже» —
        о цели первой строки исходов, как было (own_of). Задание 41 (слова автора 05.12): у отголосков — только название и
        шанс с ним (does нет, odds0 — None)."""
        s = self.quiet(s)
        out = []
        omens = self.rule.get('omens') or {}
        kind = {'exalt': 'exalt', 'bone': 'bone'}.get(s['act'])
        side = s.get('side')
        if kind and side and s.get('p0') is not None and (omens.get(kind) or {}).get(side) in s['tool']:
            out.append({'name': (omens.get(kind) or {}).get(side), 'does': tr('только префикс') if side == 'P' else tr('только суффикс'),
                        'p': s.get('pTop'), 'p0': s['p0']})
        if s['act'] == 'bone' and s.get('echo') and s.get('p2') is not None:
            out.append({'name': s['echo'], 'p': s['p2']})
        return [dict(o, odds=estimated(at_least(luck_words(o['p']), s.get('atleast')), s.get('est')),
                     odds0=estimated(at_least(luck_words(o['p0']), s.get('atleast')), s.get('est')) if 'p0' in o else None,
                     name=self.game.name(o['name']), icon=self.res_icon(o['name'])) for o in out]

    def become(self, slot, key, s, thing, item):
        """Что станет после удачного шага с порогом, против надетого («энергощит станет около 297 против 71 на
        надетом»); у шага роста — нет (это говорит «что брать»). None — нечего."""
        rec = s.get('mod')
        if not rec or not item or s.get('role') == 'grow' or slot in self.blind:
            return None
        new = with_rec(self.cat, item, rec, s.get('how'))
        if new is None:
            return None
        worn = (self.worn.get(key) or {}).get('item')
        sid = s.get('stat')
        loc = _local_of(self.cat, new, [new['mods'][-1]])
        if sid in loc or set(loc) & self.guard:
            g = sid if sid in loc else sorted(set(loc) & self.guard)[0]
            a = self._value(new, self.cat, g)
            b = self._value(worn, self.cat, g) if worn else 0
            if weapondmg.is_stat(self.cat, g):
                a, b = weapondmg.whole(a), weapondmg.whole(b)
            return tr('%s станет около %s против %s на надетом') % (self.say(g, weapondmg.is_stat(self.cat, g)), a, b) if a else None
        return None

    def reach_all(self):
        """Свойства игры, которые таблица статов знает (ids, local, слои модели героя): строку с ними мера сравнения ценит;
        строку без них — нет (её не оценивают)."""
        if self._reach_all is None:
            self._reach_all = set().union(*(itemstats.game_ids(st) for st in self.table.values()))
        return self._reach_all

    def pick_list(self, slot, key, s, item, core=None):
        """Что брать — у шага на удачу «На столе»: строки цели по типам, сверху лучший тип порядком важности,
        внутри — все ступени средства с результатом (свойство предмета — числом предмета, прочее — числом героя: «огонь
        53 → 86»); запас и то, что план позже отменит, — помечены; строки владык, что мера ценит, — в самом списке, о прочих
        ни слова (часть Д задания 28). {head, rows: [{text, tiers}]} или None."""
        if s.get('sure') or s['act'] not in ('bone', 'exalt', 'augment') or not s.get('aim'):
            return None
        core = core or self.core
        p = core.parts(item)
        if not p:
            return None
        thing, page, st = p
        recs = list(s['aim'])
        lords = self.valued_lords(s, slot, key, item, core)
        valued = [m for m, _g in lords]
        # кость ради строки владыки: она уже в цели
        recs += [(m, g) for m, g in lords if not any(m is r for r, _g in recs)]
        caps = self.totals()[1]
        types = []
        lich = {id(m) for m in valued}
        for rec, g in sorted(recs, key=lambda x: (core.order_key(x[1]), -(x[0].get('lvl') or 0))):
            new = g['new']
            loc = _local_of(self.cat, new, [new['mods'][-1]])
            want = core.want_of(slot)
            lines = [ln for ln in (g.get('res') or {}).get('lines') or ()
                     if (ln.get('delta') or 0) > 0 and ln.get('id') in want]
            sids = [x for x in g['stats'] if x in want] or [ln['id'] for ln in lines][:1]
            res = []
            tot0, tot1 = self.core.tot(key, item), self.core.tot(key, new)
            for sid in sids[:2]:
                if sid in loc:
                    res.append((sid, None, _half_up(self._value(new, self.cat, sid))))
                else:
                    res.append((sid, tot0.get(sid) or 0, tot1.get(sid) or 0))
            if not res:
                continue
            kind = (tuple(rec.get('fams') or ()), rec.get('side'), tuple(x[0] for x in rec.get('st') or ()), id(rec) in lich)
            got = next((x for x in types if x['kind'] == kind), None)
            if got is None:
                got = {'kind': kind, 'cls': g['cls'], 'rec': rec, 'res': res, 'steps': []}
                types.append(got)
            num = ('%s' % (_whole(res[0][2]) if res[0][1] is not None else res[0][2])) if len(res) == 1 else \
                i18n.join(', ', [i18n.beside(self.say(x, True), '%s' % (_whole(b) if a is not None else b)) for x, a, b in res])
            got['steps'].append(i18n.join(' → ', [self.game.first_num(rec), num]))
        if not types:
            return None
        rows = []
        for x in types:
            text = self.game.shape(x['rec'])
            hero = [(sid, a) for sid, a, _b in x['res'] if a is not None]
            if hero:
                now = '%s' % _whole(hero[0][1]) if len(x['res']) == 1 else i18n.join(', ', [i18n.beside(
                    self.say(sid, True), '%s' % _whole(a)) for sid, a in hero])
                # «(сейчас 53)» — слово программы на языке страницы (строка «%» сделала бы его русским)
                text = i18n.join('', [text, ' (', tr('сейчас'), ' ', now, ')'])
            # что важнее, говорит порядок строк (задание 12, пункт 4): слов программы у строки нет
            rows.append({'text': text, 'tiers': x['steps']})
        return {'head': tr('Что брать из трёх — сверху лучший тип') if s['act'] == 'bone' else tr('Что из выпавшего полезно — сверху лучшее'),
                'rows': rows}

    def valued_lords(self, s, slot, key, item, core=None):
        """Строки владык на стороне шага кости или раскрытия, которые мера ценит (одна выборка — «Что брать из трёх» и исходы
        шага, задание 28, Б): [(запись, исход)]. У шага не кости, с предзнаменованием владыки, без стороны, на стороне без
        свойств владык — []."""
        side = s.get('side')
        if s.get('act') != 'bone' or not side or s.get('lord'):
            return []
        core = core or self.core
        p = core.parts(item)
        if not p:
            return []
        thing, page, st = p
        level = thing.get('ilvl') or self.ilvl
        if not craftplan.liege_side(page, level, side):
            return []
        reach = self.reach_all()
        valued = []
        for m in page.get('desecrated') or ():
            if m.get('side') != side or (m.get('lvl') or 0) > level or st['taken'] & set(m.get('fams') or ()):
                continue
            g = core.line(slot, key, item, m) if {x[0] for x in m.get('st') or ()} & reach else None
            if g and g['cls'] and g.get('new') is not None:
                valued.append((m, g))
        return valued

    def stat_owner(self):
        """Свойство игры -> статы таблицы, в которые оно идёт (ids, local, слои модели героя)."""
        if getattr(self, '_owner', None) is None:
            out = {}
            for sid, st in self.table.items():
                for i in itemstats.game_ids(st):
                    out.setdefault(i, set()).add(sid)
            self._owner = out
        return self._owner

    def later_of(self, s, own=None):
        """Средство посильнее, которое герою ещё не падает: {name, where — «с карт T11» / «с зон 61-го уровня»,
        odds, icons} — только когда оно заметно сильнее (STRONGER). None — нет. own — шаг о цели первой строки исходов
        (own_of; имён в верхней ступени несколько): и число, и «заметно сильнее» — о той же цели, что первая строка: p —
        её шанс нынешним средством, q — она же старшим (поправки ведущей 1 и 3); без own — шаг, как было."""
        x = s.get('later')
        if not x:
            return None
        o = own if own is not None and own is not s and own.get('later') else None
        if o is not None:
            p, q = o.get('pTop', o.get('p')) or 0.0, o['later'].get('p') or 0.0
        else:
            p, q = s.get('p') or 0.0, x.get('p') or 0.0
        # у сущности свойство старше — она сильнее по определению, шанса у неё нет (верное средство)
        if not (x.get('more') or q >= p * STRONGER + EPS or (1 - q) <= (1 - p) / STRONGER - EPS):
            return None
        return {'name': self.grade_name(s, x['name']), 'where': self.drop_where(x.get('drop')),
                'odds': None if x.get('more') else estimated(at_least(luck_words(q), s.get('atleast')), s.get('est')),
                'icons': self.icons_of([self.grade_tool(s, x['name'])])}

    def drop_where(self, lv):
        """Где средство начнёт падать — в единицах игрока: на картах «с карт TN» (уровень зоны не пишут); в кампании — зона
        маршрута впереди героя, с которой оно падает («с зоны «…»», задание 11, пункт 2). Такой зоны на маршруте нет: есть
        сыгранный забег того же маршрута (played) — «с карт TN»; нет — «с зон N-го уровня» (у зон, чей уровень растёт с
        порядком прохождения, данные игры знают только младший, и «с карт» могло бы быть неправдой)."""
        lv = lv or 1
        t = tier_of(self.cat, lv)
        if t:
            return tr('с карт T{0}').format(t)
        code = self.zone_ahead(lv)
        if code:
            return tr('с зоны «{0}»').format(zone_name(self.cat, code, self.lang))
        t = tier_of(self.cat, craftplan.MAPS_FROM) if self.played is not None else None
        return tr('с карт T{0}').format(t) if t else tr('с зон {0}-го уровня').format(lv)

    def zone_ahead(self, lvl):
        """Первая боевая зона маршрута впереди героя (с его шага), чей уровень (zone_level) не ниже lvl: код или None.
        Города, испытания Восхождения и убежище, которое отвоёвывают один раз (gamedata.CAMPAIGN_MAPS), не в счёт."""
        areas = self.cat.get('areas') or {}
        steps = self.plan.get('steps') or []
        start = min(max(self.pos, 0), len(steps)) if self.pos is not None else 0
        for s in steps[start:]:
            for code in [s.get('zone')] + list(s.get('also') or []):
                a = areas.get(code) or {}
                if not code or not a or a.get('town') or code in self.trials or str(a.get('name')) in self.trial_names \
                        or code in gamedata.CAMPAIGN_MAPS:
                    continue
                if (self.zone_level(code, a) or 0) >= lvl:
                    return code
        return None

    def zone_level(self, code, a=None):
        """Уровень зоны — один источник на весь крафт (задание 11, правка 3): настоящий из лога этого героя → сыгранный
        забег того же плана на той же версии игры (played) → данные игры (у зон, чей уровень растёт с порядком
        прохождения, там младший)."""
        a = a if a is not None else ((self.cat.get('areas') or {}).get(code) or {})
        return self.levels.get(code) or (self.played or {}).get(code) or a.get('level')

    def grade_name(self, s, name):
        """Ступень средства шага по имени: у ловли — Сфера превращения той же ступени, как в строке шага (задание 12,
        пункт 1: одна сфера — та, что жмут сейчас)."""
        return self.game.name(self.grade_tool(s, name))

    def grade_tool(self, s, name):
        """Средство ступени name: у ловли ступени ядра — сферы усиления, а жмут сейчас сферу превращения той же ступени
        (уровни выпадения у них одни)."""
        grades = self.rule.get('grades') or {}
        augs = [n for n, _l in grades.get('augment') or ()]
        ts = [n for n, _l in grades.get('transmute') or ()]
        at = augs.index(name) if s.get('act') == 'catch' and name in augs else -1
        return ts[at] if 0 <= at < len(ts) else name

    def later_words(self, s, own=None):
        x = self.later_of(s, own)
        if not x:
            return None
        return i18n.join(' · ', [tr('позже: {0} — {1}').format(x['name'], x['where'])] + ([x['odds']] if x['odds'] else []))

    def aim_lines(self, s, row):
        """Что ловит шаг — строками блока «КРАФТ», без глагола (он — подпись строки, задание 12): верхний класс цели из
        нескольких типов строк — по типу на строку, вторая и дальше — со словом «или» (исходы одного места, а не сумма);
        общее слово названий — один раз; у каждого — нижний тир. Ловля — цель главной стороны (вторая — серой строкой
        ниже, lower_rows)."""
        if s.get('sure'):
            return [row['aim']]
        top, tier = self.top_band(s)
        if top == 2 or s['act'] == 'catch' or s.get('side') not in SIDES:
            return [self.aim_of(s, verb=False)]
        kinds = self.aim_kinds(s, top, tier=tier)
        names, lows = self.kind_names_lows(kinds, self.band_lines(s, top, tier=tier))
        single = {st[0] for _r, st in kinds if len(st) == 1}
        if len(names) < 2 or (s.get('base') and len(single) == 1 and all(len(st) == 1 for _r, st in kinds)):
            return [self.aim_of(s, verb=False)]
        names = merged(names)
        # у свойства игры порог — на месте его числа (gamedata.from_value; у остальных — «имя от N», как было)
        names = [gamedata.from_value(n, lo) if lo else n for n, lo in zip(names, lows)]
        return [names[0]] + [tr('или %s') % n for n in names[1:]]

    def outcome_lines(self, row, s, lines=None):
        """Исходы шага — строки блока «КРАФТ» окна (why_rows) и «Улучшения надетого» (upgrade_of, задание 33, А.5): у шага
        на удачу — по одному стату со своим шансом (stat_lines): первая — «поймать», дальше «или …», ниже верхней ступени —
        приглушённо; у верного шага и шага без строк по стату — что он даёт или ловит (aim_lines; у верного — «даёт» и шанс
        «наверняка»), ступени ниже — приглушённо (lower_rows); шаг на удачу мерой ответа F2 о ресурсе (invest.Measure) — своей
        одной строкой. [(verb — catch | give | None, text, odds, mut)]"""
        if s.get('label') and not s.get('sure'):
            return [(None, row['aim'], row['odds'], False)]
        if lines and not s.get('sure'):
            return [('catch' if x['word'] == 'first' else None, tr('или %s') % x['text'] if x['word'] == 'or' else x['text'],
                     x['odds'], not x['top']) for x in lines]
        verb = 'give' if s.get('sure') else 'catch'
        out = [(verb if n == 0 else None, text, row['odds'] if n == 0 else None, False)
               for n, text in enumerate(self.aim_lines(s, row))]
        return out + [(None, x['text'], x['odds'], True) for x in self.lower_rows(s, verb=False)]

    @staticmethod
    def page_lines(outs):
        """Исходы окна (outcome_lines) строками «Улучшения надетого»: подпись окна — глаголом в тексте («поймать …»,
        «даёт …»), приглушённые — mut. [{text, odds, mut?}]"""
        out = []
        for verb, text, odds, mut in outs:
            x = {'text': tr('поймать %s') % text if verb == 'catch' else tr('даёт %s') % text if verb == 'give' else text,
                 'odds': odds}
            if mut:
                x['mut'] = True
            out.append(x)
        return out

    def why_rows(self, row, s, base=None, hole=None, nxt=None, tool=False, lines=None, then_lines=None):
        """Блок «КРАФТ» окна — строками с подписью: средство (tool — когда его нет в заголовке); что ловим / даёт
        и шанс; строки «или» ниже верхнего класса; «потом» — следующий шаг (Сфера царей, превращения, снятие); цена или
        «хуже не станет»; на базе; если надеть; «позже» — серой. lines — исходы шага по одному стату со своим шансом
        (stat_lines, задание 20: те же строки, что в «Улучшении надетого»; ниже верхней ступени — серой); then_lines — так
        же верхняя ступень шага «потом»: первая — в строке «потом», остальные — строками «или» под ней. Задание 39: строки
        «проще» (младшая ступень средства со своим шансом) нет — шаг показывает один рецепт."""
        out = [{'label': tr('чем'), 'text': row['tool']}] if tool else []
        sure = bool(s.get('sure'))
        own = self.own_of(s, lines) if lines and not sure else None
        for verb, text, odds, mut in self.outcome_lines(row, s, lines):
            r = {'label': tr('поймать') if verb == 'catch' else tr('даёт') if verb == 'give' else '', 'text': text, 'odds': odds}
            if mut:
                r['mut'] = True
            out.append(r)
        if s.get('act') == 'bone' and not sure and s.get('echo'):
            # задание 28, В: предзнаменование отголосков Бездны — строкой «＋» (omens: только когда оно падает герою и шанс
            # с ним читается иначе — quiet); задание 41 (слова автора 05.12): только название и шанс с ним, значок — icons
            # (страница рисует строку ингредиентом: «＋ [значок] название»)
            echo = str(self.game.name(s['echo']))
            out += [{'label': '＋', 'text': o['name'], 'odds': o['odds'], 'icons': self.icons_of([s['echo']])}
                    for o in self.omens(s) if str(o['name']) == echo]
        if nxt:
            later = self.step_row(nxt)
            said = self.said_lines(then_lines or [])
            if len(said) > 1:
                out.append({'label': tr('потом'), 'text': i18n.join(' → ', [later['tool'], said[0]['text']]), 'odds': said[0]['odds']})
                out += [{'label': '', 'text': x['text'], 'odds': x['odds']} for x in said[1:]]
            else:
                out.append({'label': tr('потом'), 'text': i18n.join(' → ', [later['tool'], later['aim']]), 'odds': later['odds']})
        if row.get('price'):
            out.append({'label': tr('цена'), 'text': row['price']})
        elif sure and s['act'] != 'regal' and not s.get('note'):
            out.append({'label': '', 'text': tr('хуже не станет'), 'mut': True})
        if s.get('note'):
            out.append({'label': '', 'text': s['note'], 'mut': True})
        if base:
            out.append({'label': tr('на базе'), 'text': base})
        if hole:
            out.append({'label': tr('если надеть'), 'text': self.short_words(hole)})
        x = self.later_of(s, own)
        if x:
            out.append({'label': tr('позже'), 'text': i18n.join(' — ', [x['name'], x['where']]), 'odds': x['odds'], 'mut': True})
        return out

    def order_note(self, s, thing):
        """Шаг, которого на этом предмете потом не сделать, — одним фактом (заход 5, Д)."""
        if s['act'] == 'essence' and thing.get('rarity') == 'magic':
            return tr('эта сущность применяется только к синему предмету')
        return None

    def over_step(self, core, slot, key, item, a, p_new):
        """Правило задания 14, Б (граница — мерка автора, задание 17, дополнение 3): редкий шаг надетого (класс цены once /
        dear) называют, только если его шанс не меньше чем в полтора раза (RAISED, правило игрока: «я принимаю решение,
        когда стат или в 1,5 круче или в 1,5 раза дешевле (надежнее)») выше шанса новой базы слота, что падает там, где
        герой играет (p_new — шанс, что она станет лучше надетого; 1 — наверняка); иначе — «на замену». Оба шанса — как их
        читает игрок (shown); ровно в полтора раза — шаг. У Сферы царей и снятия — шанс шага, ради которого они нужны.
        Шанс неизвестен — шаг остаётся. -> p_new (на замену) или None."""
        s = (a or {}).get('step')
        if p_new is None or not s or s.get('stage') not in ('once', 'dear') or s.get('reveal'):
            # раскрытие (задание 27) ничего не стоит: кость уже брошена — правило редкого шага его не касается
            return None
        goal = s
        if s['act'] in ('regal', 'clear'):
            goal = s.get('then') or (core.path(slot, key, item, s, 1) or [None])[0] or s
        if goal.get('unknown') or goal.get('p') is None:
            return None
        step, new = shown(goal['p']), shown(p_new)
        return p_new if step < RAISED * new - EPS else None

    def replace_answer(self, slot, p):
        """Надетый — «Не вкладывать: на замену» (задание 33, А): новая база лучше надетого наверняка (p — 1) — строкой
        факта; что искать — строкой «Поиска» (seek_row). Шанс новой базы (ловля сферами; p меньше 1 или None — «Нужды»)
        словами не говорится: место факта у строки «искать». Нет ни «наверняка», ни строки «Поиска» — None: ответа «на
        замену» нет, ответ тот, что был бы без него (шаг или «Готово»)."""
        seek = self.seek_row(slot, change=False)
        sure = p is not None and p >= 1 - EPS
        if not sure and not seek:
            return None
        fact = tr('новая база лучше надетого')
        rows = [{'label': '', 'text': fact, 'odds': tr('наверняка')}] if sure else []
        words = [fact, tr('наверняка')] if sure else []
        if seek:
            rows.append(seek)
            words += [tr('искать: %s') % seek['text'], seek['odds']]
        return {'kind': 'keep', 'replace': True, 'tag': tr('Крафт'), 'answer': tr('Не вкладывать: на замену'),
                'why': i18n.join(' · ', words), 'rows': rows}

    @staticmethod
    def asks_hold(is_worn, verdict):
        """Задание 14, А: блок отвечает «оставить или продать» — не надетому, чья шапка окна не «ЛУЧШЕ»."""
        return not is_worn and verdict in ('worse', 'same')

    @staticmethod
    def sell(kind, why):
        """«Продать» и одна причина-факт."""
        return {'kind': kind, 'hold': 'sell', 'tag': tr('Крафт'), 'answer': tr('Продать'), 'why': why}

    def for_found(self, slot, key, item, base=None, verdict=None):
        """Тот же счёт для найденного предмета, когда окно меряет его против надетого не так, как крафт: у окна — пороги автора
        этого места, «Ячейки для оберегов» пояса и база, которую план зовёт по имени (base — строка окна, itemcopy.compare), а
        крафт надетого их не знает: порог — не цель (задание 9), ячеек и базы крафт не меняет. Копия Desk (as_found), чьё
        ядро говорит «лучше» сравнением окна (craftcore.Core._judge): «ОСТАВИТЬ», «ПОПРОБОВАТЬ N%» и шанс пути обещают то, что
        окно потом подтвердит. Мера та же или это надетый предмет — сам Desk. verdict — ответ окна о предмете, как он есть:
        разошёлся с ответом крафта — мера окна, какой бы ни была причина; None — окно его ещё не спрашивали."""
        w = self.window
        worn = (self.worn.get(key) or {}).get('item')
        if self.gauge or not w or worn is None or not item or herostats.signature(worn) == herostats.signature(item):
            return self
        plan = jewels.with_slot(w['plan']) if slot in self.slot_places else w['plan']
        floors = (plan.get('floors') or {}).get(key) or []
        base = base if (base or {}).get('delta') else None
        seq = herostats.slot_seq(plan, slot)
        mine = {x['id'] for x, _g in herostats.slot_seq(self.at, slot)}
        a, b = (self.bare(self.passport(x) or herostats.EMPTY)['stats'] for x in (item, worn))
        got = {'slot': slot, 'key': key, 'plan': plan, 'worn': w['worn'], 'extra': w['extra'], 'limits': w['limits'], 'base': base}
        if not (floors or base or any(a.get(x['id'], 0) != b.get(x['id'], 0) for x, _g in seq if x['id'] not in mine)):
            said = verdict or (self.core.cmp(slot, key, item, worn, seen=got) or {}).get('verdict')
            if said not in ('better', 'same', 'worse') or self.core.versus(slot, key, item, worn) == said:
                return self
        blob = json.dumps([slot, key, seq, floors, w['extra'], w['limits'], base and [base.get(x) for x in ('now', 'new', 'delta')]],
                          sort_keys=True, default=str, ensure_ascii=False)
        return self.as_found(dict(got, sig=hashlib.md5(blob.encode('utf-8')).hexdigest()))

    def for_white(self, slot, key, white):
        """Desk, которым окно ответит о белой базе white слота, когда герой её найдёт: шанс строки «под крафт» и слово окна о
        найденной базе — одни (craft_line)."""
        base = itemcopy.base_row((self.holders.get(slot) or {}).get('base'), self.plan.get('goals'), white)
        return self.for_found(slot, key, white, base)

    def as_found(self, found):
        """Копия Desk с мерой окна found (for_found): ядро, памяти и подпись — свои (ответы зависят от меры), паспорта и итоги
        героя — общие. Счёт пути строит её в своём потоке по мере из задания (path_rung): ключ ответа — тот же."""
        k = (self.memo_sig(), self.gone, found['sig'])      # против пары (for_gone) — своя копия
        got = self._gauges.get(k)
        if got is None:
            got = copy.copy(self)
            got.gauge, got._msig = found, (self.memo_sig(), found['sig'])
            for name in ('_rows', '_grown', '_order', '_gone', '_gauges', '_elder', '_gates', '_beaten'):
                if hasattr(got, name):
                    setattr(got, name, {})         # ответы и копии этих памятей — другой меры
            got.prep = {'passport': got.passport, 'bare': got.bare, 'totals': got.hero_totals}
            got._memo = self._memo.setdefault(('found', found['sig']) + self.gone, {}) if self._memo is not None else None
            got.core = craftcore.Core(got, self._taken, memo=got._memo, gone=self.gone)
            self._gauges[k] = got
        got.pause = self.pause          # копия живёт дольше задания счёта: уступает она нынешнему
        return got

    def for_gone(self, gone):
        """Тот же счёт, когда вместе с предметом слота уходит вещь другой руки (строка руки swap: двуручное в основную;
        поправка 5 ведущей): копия Desk, чьё ядро меряет предмет против ПАРЫ (craftcore.Core gone), и дыры — без ушедшего.
        У каждого набора мест — своя память ядра (ответы от него зависят); копия живёт состояние, как сам Desk."""
        gone = tuple(sorted(set(gone or ())))
        if not gone or self.gone:
            return self
        got = self._gone.get(gone)
        if got is None:
            got = copy.copy(self)
            got.gone, got._rows, got._grown, got._order, got._elder = gone, {}, {}, {}, {}
            memo = self._memo.setdefault(('gone',) + gone, {}) if self._memo is not None else None
            got.core = craftcore.Core(got, self._taken, memo=memo, gone=gone)
            self._gone[gone] = got
        return got

    def for_level(self, level):
        """Тот же счёт, когда герой дорастёт до ступеней случайных свойств уровня level (Core.early): надетое, средства и
        сущности — нынешние. Сравнения предметов и верные шаги от этих ступеней не зависят — их память общая с этим счётом."""
        got = self._elder.get(level)
        if got is None:
            got = copy.copy(self)
            got.grade_at, got._msig, got._elder, got._gone = level, '%s@%d' % (self.memo_sig(), level), {}, {}
            got._rows, got._grown, got._order, got._gates, got._beaten, got.path_due, got._memo = {}, {}, {}, {}, {}, {}, None
            same = {k: getattr(self.core, '_' + k) for k in ('gain', 'tot', 'vs', 'clear', 'pres', 'sure', 'ess', 'bar', 'made')}
            got.core = craftcore.Core(got, self._taken, memo={'core': same}, gone=self.gone)
            self._elder[level] = got
        return got

    def ripe(self, slot, key, item, h):
        """Слово «продать» (h) — только из-за уровня героя? Вещь прошлого, более высокого героя даёт ступени, до которых
        нынешний не дорос (Core.early): сейчас тратить на неё нечего, но уровень — не довод продавать (правило автора:
        «когда-то же я дойду»). Наименьший уровень героя, с которого та же мера с этими ступенями скажет «оставить» или
        «попробовать» с шансом от DEAR_FLOOR (не будет такого — с любым): слово тогда — «оставить», причина — того ответа, by —
        с какого уровня. None — не поможет и с ними."""
        need = self.core.ripens(item) if h['kind'] == 'sell' and h['got'].get('weak') is None else None
        if not need:
            return None
        word = lambda n: self.for_level(need[n]).plain_word(slot, key, item, light=True)      # noqa: E731
        good = lambda w: w['kind'] == 'keep' or w.get('dear') or (w['p'] or 0.0) >= DEAR_FLOOR - EPS     # noqa: E731
        top = word(-1)
        if top['kind'] == 'sell':
            return None
        fits = good if good(top) else lambda w: w['kind'] != 'sell'
        lo, hi = 0, len(need) - 1       # чем выше герой, тем больше ступеней ему по уровню: ответ с уровнем не хуже
        while lo < hi:
            mid = (lo + hi) // 2
            lo, hi = (lo, mid) if fits(word(mid)) else (mid + 1, hi)
        return dict(h, kind='keep', ripe=need[hi], why=word(hi)['why'], part=None,
                    by=tr('с %d уровня героя (сейчас %d)') % (need[hi], self.level))

    def keep_answer(self, kind, why, rows):
        """«Оставить»: первой строкой — зачем, дальше — строки шага."""
        return {'kind': kind, 'hold': 'keep', 'tag': tr('Крафт'), 'answer': tr('Оставить'), 'why': why,
                'rows': [{'label': tr('зачем'), 'text': why}] + rows}

    def keep_word(self, slot, key, item, room=True):
        """Мерка «оставить» (задание 23, слова автора: «нужно сравнивать улучшение с улучшением»): найденный предмет
        после своего верного шага против надетого после его верного шага — той же функцией (Core.sure: белый — Сфера
        превращения и сущность, синий — сущность, жёлтый — он сам); строки сущности — нижним числом. Шаги на удачу
        (сферы) слова «оставить» не дают. Одна мера — у слова окна сравнения и у ответа «Оставить / Продать» (answer:
        «Верстак», блок карточки слота). База предмета слабее той, что падает сейчас (Core.base_weak, задание 16: тратить
        сущность на такую базу программа не советует), — «оставить» нет (поправка К1 ведущей к заданию 23); такой предмет —
        «продать» со словами о базе (sell_why). Задание 26 (слова автора: «по сути они равны, но у этого предмета с обоих
        сторон есть свободные слоты и он лучше желтого»): предмет после своего шага (жёлтый и предмет без шага — сам) «так
        же», как надетое после своего, а полезных свободных мест (room_of) у него больше — тоже «оставить»; места решают
        последними, после всех прежних правил равенства меры. Задание 44: после сущности «оставить» — только когда предмет
        ЯВНО лучше (Core.clearly: выигрыш не меньше MIXED × потери); места решают, только когда среди верных шагов нет
        сущности. {keep — оставить ли, after — предмет после своего шага (None —
        шага нет), steps — его верные шаги, weak — чистая база слота, что падает сейчас и сильнее его базы (None — база не
        слабее), room — решили места: {was — у надетого после шага, now — у предмета, sides — места предмета по сторонам}
        или None}; unseen — решили бы места, но у надетого их не видно: оно записано простой копией (itemcopy.short).
        room=False — мера по одним свойствам (нужная строка занятой стороны, как в 111). Слот с несколькими
        местами (самоцветы, кусок 3): место — пустое гнездо — мерка «пустое место» (надетого нет); жидкая эмоция (верный
        шаг жёлтого самоцвета, Core.sure_emotion; решение автора «Да, под эмоцию») — «оставить», только когда КАЖДЫЙ её исход
        явно лучше надетого после его шага (самого слабого вставленного) или гнездо пусто."""
        worn = (self.worn.get(key) or {}).get('item')
        empty = worn is None and key in (self.slot_places.get(slot) or ())
        if ((worn is None and not empty) or not item or item.get('rarity') not in ('normal', 'magic', 'rare')
                or not self.held(slot, item) or craftplan.copied_item(self.cat, item) is None):
            return {'keep': False, 'after': None, 'steps': [], 'weak': None, 'room': None}
        after, steps = self.core.sure(slot, key, item)
        weak = self.core.base_weak(slot, key, item, after, self.core.bar(slot, key, item)) if after is not None else None
        if weak is not None or after is None:
            return {'keep': False, 'after': None, 'steps': list(steps or ()), 'weak': weak, 'room': None}
        mine = (self.core.sure(slot, key, worn)[0] or worn) if worn is not None else None
        vs = self.core.versus(slot, key, after, mine)
        # задание 44: сущность — только за явное улучшение (Core.clearly); места решают без сущности
        ess = any(s.get('act') == 'essence' for s in steps or ())
        emo = any(s.get('act') == 'emotion' for s in steps or ())
        if emo:
            # жидкая эмоция: каждый исход, не один худший, — явно лучше (у пустого гнезда — лучше пустого места)
            outs = (self.core.sure_emotion(slot, key, item) or {}).get('outs') or [after]
            if all(self.core.clearly(slot, key, o, mine) for o in outs):
                return {'keep': True, 'after': after, 'steps': list(steps), 'weak': None, 'room': None}
            return {'keep': False, 'after': None, 'steps': list(steps), 'weak': None, 'room': None}
        if steps and vs == 'better' and (not ess or self.core.clearly(slot, key, after, mine)):
            return {'keep': True, 'after': after, 'steps': list(steps), 'weak': None, 'room': None}
        if vs == 'same' and room and not ess and mine is not None:
            rf, rw = self.room_of(slot, key, after), self.room_of(slot, key, mine)
            if itemcopy.short(mine):
                # мест надетого по простой копии не видно: больше ли их у предмета, не сказать (unseen)
                return {'keep': False, 'after': None, 'steps': list(steps), 'weak': None, 'room': None, 'unseen': rf[0] > 0}
            if rf[0] > rw[0]:
                return {'keep': True, 'after': after if steps else None, 'steps': list(steps), 'weak': None,
                        'room': {'was': rw[0], 'now': rf[0], 'sides': rf[1]}}
        return {'keep': False, 'after': None, 'steps': list(steps), 'weak': None, 'room': None}

    def room_of(self, slot, key, item):
        """Полезные свободные места предмета (задание 26): по сторонам — места жёлтого (правило slots) минус занятые
        (белый и синий станут жёлтыми после своего верного шага), только если на эту сторону ещё может лечь нужная строка
        (Core.worthy: сторона с «мусором» в счёт не идёт). (всего, (префикс, суффикс))."""
        p = self.core.parts(item)
        if not p:
            return 0, (0, 0)
        st = p[2]
        # места жёлтого по классу (craftplan.free_of: вещи — 3 на сторону, самоцвет — 2; строки «+1 допустимых свойств»)
        free = craftplan.free_of(self.cat, p[1], 'rare', st)
        as_rare = self.core.turn(item, 'rare', False)
        got = tuple(free[s] if free[s] > 0 and self.core.worthy(slot, key, as_rare, s) else 0 for s in SIDES)
        return sum(got), got

    def room_line(self, room):
        """Строка «Свободные места» в строках о герое (задание 26): было — у надетого после его шага, стало — у предмета,
        разница со знаком; мелко — какие стороны у предмета. Решила ответ — окно её обводит (dec 'room')."""
        sides = [s for s, n in zip(SIDES, room['sides']) if n]
        sub = tr('префикс и суффикс') if len(sides) == 2 else tr('префикс') if sides == ['P'] else tr('суффикс')
        return {'id': 'room', 'name': tr('Свободные места'), 'short': tr('Свободные места'), 'hero': room['was'],
                'heroNew': room['now'], 'unit': '', 'delta': 1, 'd': 0.0, 'cls': 'room', 'minor': False, 'sub': sub}

    def sell_why(self, slot, item, got):
        """Причина «Продать» по мерке keep_word (got): база слабее той, что падает сейчас, — «не лучше надетого» и слова о
        базе прежние (weak_words: мерка голой базы, близость рода к плановому или «слабее базы, что падает сейчас»); иначе —
        sell_words."""
        if got.get('weak') is not None:
            return i18n.join(' · ', [tr('не лучше надетого'), self.weak_words(slot, item, got['weak'])])
        return self.sell_words(got.get('steps'))

    # --- дешёвый путь: синие сферы до броска (задание 24, часть А) -------------------------------------------------------

    def memo_sig(self):
        """Подпись того, от чего зависит ответ дешёвого пути (пункт 1 ответа ведущей к заданию 24): этап (at), надетое,
        герой (дерево, уровень, награды), остальное (extra), уровень героя и того, что падает (сущности и чистая база слота),
        взятые узлы, слоты «вслепую», язык. Память дешёвого пути (_CHEAP) живёт между состояниями, пока подпись та же:
        строка лога её не меняет. Найденное меряет окно (for_found) — в подписи и пороги автора, и базы, что план зовёт
        по имени. У копии с мерой окна (as_found) — пара: подпись Desk и подпись меры."""
        if self._msig is None:
            worn = sorted((k, herostats.signature(x.get('item')) if x.get('item') else None) for k, x in self.worn.items())
            bases = [(s, h['base'].get('chain'), (h['base'].get('have') or h['base'].get('bag') or {}).get('id'))
                     for s, h in sorted(self.holders.items()) if h.get('base')]
            found = [((self.window or {}).get('plan') or {}).get('floors'), bases]
            blob = json.dumps([self.at, worn, self.hero, self.extra, self.level, self.ilvl, sorted(self._taken or ()),
                               sorted(self.blind), self.lang, found], sort_keys=True, default=str, ensure_ascii=False)
            self._msig = hashlib.md5(blob.encode('utf-8')).hexdigest()
        return self._msig

    def cheap_ok(self, slot, key, worn, room=True):
        """Удача дешёвого пути (задание 24): исход лучше надетого как есть ИЛИ «оставить» (keep_word: после своей верной
        сущности лучше надетого после его верного шага, база не слабее падающей). Отсечения одним сравнением (верны, пока
        лишние свойства не ухудшают ответ сравнения; сверено равенством шансов с точным счётом на трёх состояниях): исход со
        ВСЕМИ своими сущностями не лучше надетого после его шага — keep_word не зовётся; вид префикса со старшими ступенями
        всех видов суффикса и всеми сущностями голого предмета с этим префиксом не лучше ни как есть, ни после шага — пар с
        ним нет. (ok, skip, keep) — для odds; keep: {asis — лучше как есть, fams — роды верной сущности предмета}."""
        core = self.core
        mine = (core.sure(slot, key, worn)[0] or worn) if worn is not None else None
        room_w = []

        def all_ess(it, src=None):
            src = it if src is None else src
            p = core.parts(src)
            if not p:
                return None
            cur = bare = core.bared(slot, key, it)
            for x in core.essences(src, p[1], p[2]):
                if {q[0] for q in x.get('st') or ()} & core.reach_on(src.get('cls_id')):
                    cur = core.after_essence(cur, x) or cur
            return cur if cur is not bare else None

        def may_keep(it, src=None):
            # «оставить» возможно: исход со всеми своими сущностями (без сущностей — сам) лучше надетого после его шага или
            # «так же», а мест у голого предмета (src или сам; строки места только занимают) больше, чем у надетого
            # (задание 26)
            if mine is None:
                return False
            u = all_ess(it, src)
            v = core.versus(slot, key, u if u is not None else it, mine)
            if v == 'better':
                return u is not None
            if v != 'same' or not room or u is not None:
                return False        # задание 44, В: после сущности равенство — не причина оставлять
            if not room_w:
                room_w.append(self.room_of(slot, key, mine)[0])
            return self.room_of(slot, key, it if src is None else src)[0] > room_w[0]

        def asis(it):
            return core.versus(slot, key, it, worn) == 'better'

        def ok(it):
            return asis(it) or (may_keep(it) and self.keep_word(slot, key, it, room)['keep'])

        def skip(top, tops):
            sup = top
            for rec in tops:
                sup = core.put(sup, rec, None, low=True) or sup
            return not asis(sup) and not may_keep(sup, top)

        def fams(it):
            return frozenset(f for st in core.sure(slot, key, it)[1] if st.get('act') == 'essence'
                             for f in st['rec'].get('fams') or ())

        def roomy(it):
            return self.keep_word(slot, key, it).get('room') is not None

        return ok, skip, dict({'asis': asis, 'fams': fams}, **({'room': roomy} if room else {}))

    def start_odds(self, slot, key, worn, start, page, ilvl, side=None, taken=frozenset(), lvl=0, room=True):
        """Дешёвый путь от предмета в руках (задание 24; поправка К1 ведущей: счёт — по предмету как скопирован: его
        собственное свойство, защита и качество, у синего — его строка своими числами; случайные строки — нижними числами,
        как у «Поиска»). side None — белый: обе стороны, отсечения и поправка пункта 4 (cheap_ok); иначе — синий с занятой
        стороной side: свободная — другая, taken — роды его строки. Из памяти между состояниями (_CHEAP: подпись memo_sig,
        слот, место, уходящие места, подпись предмета с числами — craftcore.sig, уровень набора, занятая сторона и её
        роды, порог ступени сферы lvl — задание 25; room — удача с правилом мест, задание 26): тот же предмет при той же
        подписи считается раз. Счёт odds."""
        k = (self.memo_sig(), slot, key, self.gone, craftcore.sig(start), ilvl, side, taken, lvl, room)
        got = _CHEAP.get(k)
        if got is not None:
            _CHEAP_N['hit'] += 1
            return got
        _CHEAP_N['miss'] += 1
        ok, skip, keep = self.cheap_ok(slot, key, worn, room)
        if side is None:
            got = self.odds(slot, key, worn, start, page, SIDES, frozenset(), ok, skip, ilvl, keep, lvl)
        else:
            got = self.odds(slot, key, worn, start, page, (craftplan.other_side(side),), taken, ok, None, ilvl, None, lvl)
        if len(_CHEAP) > 512:
            _CHEAP.clear()
        _CHEAP[k] = got
        return got

    def grade_odds(self, slot, key, worn, item, page, ilvl, side=None, taken=frozenset(), light=False):
        """Ступень синей сферы (задание 25, раздел 2 брифа): ступени, что падают герою (белый — пары Сферы превращения и
        Сферы усиления одной ступени, Core.catch_pairs; синий — Сфера усиления, Core.senior), по возрастанию; старшая из
        падающих — дорогая, остальные — дешёвые. Ступень с порогом выше уровня предмета не считается (игра отказывает —
        «уровень предмета слишком маленький», задание 45). p(g) — шанс дешёвого пути набором с порогом ступени
        (start_odds lvl). От младшей вверх: ступень выше берётся, если против выбранной сокращает попытки на удачу (1 / p)
        не меньше чем на GRADE_SAVES и не меньше чем на долю GRADE_CUT; дорогой ещё нужен шанс от DEAR_FLOOR.
        {r — счёт выбранной ступени, p, tool — имя её сферы, lvl, dear — выбрана дорогая, low — дешёвых нет, а шанс дорогой
        больше нуля и ниже DEAR_FLOOR («ПРОДАТЬ», шанс в причине), grades — [(имя, порог, p)]}."""
        cands, dear = self.grade_drops(side, ilvl)

        def count(n, lv):
            r = self.start_odds(slot, key, worn, item, page, ilvl, side, taken, lv)
            return (n, lv, 1.0 if r['white'] else r['total'], r)

        def mass(lv):
            # вес набора ступени по сторонам счёта (odds: доля пары — произведение долей сторон)
            out = 1.0
            tk = frozenset() if side is None else taken
            for s in (SIDES if side is None else (craftplan.other_side(side),)):
                out *= float(sum(m['w'] for m in craftplan.pool(page, ilvl, s, tk, lv)))
            return out
        got = [count(*cands[0])]
        sel = last = 0
        for i in range(1, len(cands)):
            n, lv = cands[i]
            if light:
                # лёгкий режим (задание 34, шаг 2): набор старшей ступени — часть набора младшей с теми же
                # весами, удачные исходы те же или меньше, так что шанс старшей не выше шанса посчитанной
                # младшей, умноженного на отношение весов их наборов; ступень, которую и с этой границей
                # выбрать нельзя, не считается — выбор тот же
                hi = mass(lv)
                bound = min(1.0, got[last][2] * mass(got[last][1]) / hi) if hi > 0 else 0.0
                if not self.grade_wins(got[sel][2], bound, n == dear):
                    got.append((n, lv, None, None))
                    continue
            got.append(count(n, lv))
            last = i
            if self.grade_wins(got[sel][2], got[i][2], n == dear):
                sel = i
        n, lv, p, r = got[sel]
        return {'r': r, 'p': p, 'tool': n, 'lvl': lv, 'dear': n == dear,
                'low': n == dear and len(got) == 1 and 0 < p < DEAR_FLOOR - EPS, 'grades': [g[:3] for g in got]}

    def grade_drops(self, side, ilvl):
        """Ступени синей сферы для предмета уровня ilvl (grade_odds): (что падают герою и порогом не выше уровня предмета —
        [(имя, порог)] по возрастанию, имя дорогой — старшей из падающих). side None — белый: пары Сферы превращения."""
        if side is None:
            drop = [t for t, _a in self.core.catch_pairs()] or [('Orb of Transmutation', 0)]
        else:
            drop = list(self.core.senior('augment')) or [('Orb of Augmentation', 0)]
        return [g for g in drop if g[1] <= ilvl] or drop[:1], drop[-1][0]

    @staticmethod
    def grade_wins(p0, p1, dear):
        """Берётся ли ступень выше выбранной (grade_odds): шанс p1 больше нуля, против выбранной (шанс p0)
        сокращает попытки на удачу не меньше чем на GRADE_SAVES и не меньше чем на долю GRADE_CUT; дорогой (dear) —
        ещё шанс от DEAR_FLOOR. Ответ не убывает с p1: ступень, что не берётся с верхней границей шанса, не берётся
        и с самим шансом."""
        if p1 is None or p1 <= 0:
            return False
        saves = 1.0 / p0 - 1.0 / p1 if p0 > 0 else float('inf')
        return (saves >= GRADE_SAVES - EPS and p1 >= p0 / (1.0 - GRADE_CUT) - EPS
                and (not dear or p1 >= DEAR_FLOOR - EPS))

    def bare_of(self, item):
        """Синий с одной строкой без неё — белый предмет в руках: его собственное свойство, защита и качество (поправка К1,
        пункт 3: нужная строка занятой стороны — от него). None — строка не одна."""
        idx = [n for n, m in enumerate(item.get('mods') or ()) if m.get('kind') == 'explicit']
        if len(idx) != 1:
            return None
        return dict(without(self.cat, item, idx[0]), rarity='normal')

    def transmute_odds(self, slot, key, item, page, ilvl):
        """Белый, что «оставить» (keep_word: Сфера превращения и верная сущность), — шанс, что строка Сферы превращения не
        отнимет у него верный путь (пункт 5 ответа ведущей к заданию 24: «оставить» у белого — только при 100%). Отнять
        может лишь строка рода верной сущности: синий с ней проходит (как есть или «оставить» другой сущностью) с первой
        годной ступени (ответ монотонен по ступени; ступени — нижними числами), ниже — нет; остальные строки сущности не
        мешают. Доля строки — её вес в обоих наборах: Сфера превращения кладёт префикс или суффикс по весам."""
        worn = (self.worn.get(key) or {}).get('item')
        steps = self.core.sure(slot, key, item)[1]
        fams = {f for st in steps if st.get('act') == 'essence' for f in st['rec'].get('fams') or ()}
        if worn is None or not (fams or self.core.early_share(item) > EPS):
            return 1.0
        ok = self.cheap_ok(slot, key, worn)[0]
        blue = self.core.turn(item, 'magic', False)
        total = lost = 0.0
        for side in SIDES:
            pool = craftplan.pool(page, ilvl, side, frozenset(), 0)
            total += sum(m['w'] for m in pool)
            groups = {}
            for m in pool:
                if self.core.early(item, m):
                    lost += m['w']          # с этой строкой предмет герою не по уровню — и сущность не поможет
                elif fams & set(m.get('fams') or ()):
                    groups.setdefault((tuple(m.get('fams') or ()), tuple(x[0] for x in m.get('st') or ())), []).append(m)
            for g in groups.values():
                g.sort(key=lambda m: (m.get('lvl') or 0, ((m.get('st') or [[None, 0]])[0][1] or 0)))
                a_, b_ = 0, len(g)
                while a_ < b_:
                    mid = (a_ + b_) // 2
                    x = self.core.put(blue, g[mid], None, low=True)
                    if x is not None and ok(x):
                        b_ = mid
                    else:
                        a_ = mid + 1
                lost += sum(m['w'] for m in g[:a_])
        return 1.0 - lost / total if total else 1.0

    def kind_label(self, slot, page, rec):
        """Имя вида свойства без чисел («скорость передвижения»; гибрид — имена его статов через «и») — для причины
        «префикс занят — … здесь не появится» (задание 24). None — в меру не идёт."""
        parts = self.find_parts(slot, page, rec)
        if len(parts) == 1 and parts[0][1] is not None:
            return parts[0][0]
        want = list(self.core.want_of(slot) or ()) + [x for x in self.core.want if x not in self.core.want_of(slot)]
        owner = self.stat_owner()
        names = []
        for line, _lo, _hi in rec.get('st') or ():
            for n in merged([self.say(x) for x in self.worded_all([x for x in want if x in owner.get(line, ())], {'st': [[line]]})]):
                if str(n) not in [str(y) for y in names]:
                    names.append(n)
        if not names:
            return None
        return names[0] if len(names) == 1 else tr('%s и %s') % (i18n.join(', ', names[:-1]), names[-1])

    def need_names(self, slot, page, r, side):
        """Нужная строка занятой стороны (пункт 6 ответа ведущей к заданию 24): у белого предмета — того же, что в руках, без
        его строки (поправка К1) — виды стороны side по доле
        удачных исходов, где без них нельзя (свойство само по себе — его доля; пара — её прошедшие клетки), первые два — их
        имена без чисел. [] — на этой стороне удачи нет."""
        mass = {}

        def add(g, got):
            k = (tuple(g[-1].get('fams') or ()), tuple(x[0] for x in g[-1].get('st') or ()))
            mass[k] = (mass.get(k, (0.0, g))[0] + got, g)

        for share, x, g, _thr, _first in r['singles']:
            if x == side and share > 0:
                add(g, share)
        for gp, gs, jmin in r['ladders']:
            got = sum(r['q'][gp[i]['id']] * sum(r['q'][t['id']] for t in gs[j:]) for i, j in enumerate(jmin))
            if got > 0:
                add(gp if side == 'P' else gs, got)
        names = []
        for _m, g in sorted(mass.values(), key=lambda x: -x[0]):
            n = self.kind_label(slot, page, g[-1])
            if n is not None and str(n) not in [str(y) for y in names]:
                names.append(n)
            if len(names) == 2:
                break
        return names

    def cheap(self, slot, key, item, light=False):
        """Дешёвый путь найденного предмета (задание 24, часть А): Сфера превращения и Сфера усиления (белый) или Сфера
        усиления (синий с одной строкой) — шанс, что предмет станет удачей (cheap_ok), строки «если выпадет» (odds_lines),
        а когда шанса нет — нужная строка занятой стороны (need_names). Счёт — от самого предмета (start_odds, поправка К1
        ведущей): его собственное свойство, защита, качество и строка — своими числами, уровень набора — его; нужная строка —
        от того же предмета без его строки (bare_of). Ступень сферы — grade_odds (задание 25); средство — одна следующая
        сфера: у белого — Сфера превращения выбранной ступени, у синего — Сфера усиления. {p, white, tools — [имя
        средства], lines, side — занятая сторона синего, need, grade — выбор ступени} или None — пути нет (жёлтый, синий с
        двумя строками, осквернённый, базы нет в данных)."""
        thing = craftplan.copied_item(self.cat, item)
        worn = (self.worn.get(key) or {}).get('item')
        # пустое гнездо слота с несколькими местами (самоцветы, кусок 3) — мерка «пустое место»; у прочих слотов надетого нет —
        # пути нет, как было
        empty = worn is None and key in (self.slot_places.get(slot) or ())
        if thing is None or (worn is None and not empty) or thing.get('corrupted') or thing['rarity'] not in ('normal', 'magic'):
            return None
        base = self.game.base_of(thing)
        page = craftplan.page_of(self.cat, base) if base else None
        if page is None:
            return None
        ilvl = thing.get('ilvl') or self.ilvl
        if thing['rarity'] == 'normal':
            g = self.grade_odds(slot, key, worn, item, page, ilvl, light=light)
            return {'p': g['p'], 'white': True, 'r': g['r'], 'page': page, 'side': None, 'need': [], 'tools': [g['tool']],
                    'grade': g}
        st = craftplan.state(self.game, thing, page)
        if len(st['mods']) != 1:
            return None
        rec = st['mods'][0]
        side = rec['side']
        g = self.grade_odds(slot, key, worn, item, page, ilvl, side, frozenset(rec.get('fams') or ()), light=light)
        r, p = g['r'], g['p']
        need = []
        if p <= 0 and not light:
            # нужная строка — тоже в памяти, по подписи самого синего: повторный показ не пересобирает его без строки
            kn = (self.memo_sig(), slot, key, self.gone, craftcore.sig(item), ilvl, side, 'need')
            need = _CHEAP.get(kn)
            if need is None:
                bare = self.bare_of(item)
                # нужная строка — по свойствам (без правила мест, задание 26): какие строки этой стороны сделали бы его
                # лучше
                wr = self.start_odds(slot, key, worn, bare, page, ilvl, room=False) if bare is not None else None
                need = self.need_names(slot, page, wr, side) if wr is not None and not wr['white'] else []
                _CHEAP[kn] = need
        # имя вида строки, что стоит на занятой стороне (задание 28, Г): то же, что у нужной, — причина иная
        have = self.kind_label(slot, page, rec) if need else None
        return {'p': p, 'white': False, 'r': r, 'page': page, 'side': side, 'need': need, 'tools': [g['tool']], 'grade': g,
                'have': have}

    def cheap_lines(self, slot, cheap):
        """Строки «если выпадет» дешёвого пути — грамматикой «Поиска» (odds_lines): [{text, odds}]."""
        r = cheap['r']
        if r['white']:
            return []
        out = []
        for ln in self.odds_lines(slot, cheap['page'], r)[0]:
            if ln['kind'] == 'cond':
                out.append({'text': ln['text'], 'odds': ln['odds']})
            elif ln['kind'] == 'pair':
                out.append({'text': tr('%s и %s') % (ln['a'], ln['b']), 'odds': ln['odds']})
            else:
                out.append({'text': tr('другие сочетания'), 'odds': ln['odds']})
        return out

    def tool_rows(self, names):
        """Средства по имени игры — [{tool, icons}] (имя на языке страницы и картинка)."""
        return [{'tool': self.game.name(n), 'icons': self.icons_of([n])} for n in names]

    def cheap_why(self, slot, item, got, cheap):
        """Причина «Продать» по таблице 1.2 задания 24: синий, чья нужная сторона занята, — «не лучше надетого · префикс
        занят — <нужная строка> здесь не появится» (два вида — через «или»); стороны свободны или нужной строки нет, а
        удачных исходов нет — «не лучше надетого · синими сферами лучше не станет»; пути нет (синий с двумя строками,
        жёлтый) — прежняя (sell_why). Вид с тем же именем, что у строки, что стоит на занятой стороне, не называется (задание
        28, Г, и К1 ведущей): совпали все — «синими сферами лучше не станет». (причина, вторая часть причины — для окна с
        двумя слотами | None)."""
        if cheap is None:
            return self.sell_why(slot, item, got), None
        if (cheap.get('grade') or {}).get('low'):
            # задание 25, правило 5: дешёвых ступеней нет (кампания), шанс дорогой ниже DEAR_FLOOR — сказан числом
            part = (tr('шанс синими сферами по оценке %s') if self.est_item(item) else
                    tr('шанс синими сферами %s')) % luck_words(cheap['p'])
            return i18n.join(' · ', [tr('не лучше надетого'), part]), part
        names = cheap.get('need') or ()
        if cheap.get('have') is not None:
            # задание 28, Г (и К1 ведущей): вид с тем же именем, что у строки, что там стоит, не называется («у предмета с
            # энергощитом энергощит не появится» — так игрок это прочтёт), остальные — называются: игрок видит, чего
            # предмету не хватает; совпали все — причина, что синими сферами лучше не станет
            names = [n for n in names if str(n) != str(cheap['have'])]
        if cheap.get('side') and names:
            what = names[0] if len(names) == 1 else i18n.join(' ', [names[0], tr('или %s') % names[1]])
            part = (tr('префикс занят — %s здесь не появится') if cheap['side'] == 'P'
                    else tr('суффикс занят — %s здесь не появится')) % what
        else:
            part = tr('синими сферами лучше не станет')
        return i18n.join(' · ', [tr('не лучше надетого'), part]), part

    def hold_word(self, slot, key, item, h=None):
        """Слово найденного предмета, что не лучше надетого как есть: слово окна без ступени пути (plain_word). «Продать» —
        только из-за уровня героя — «оставить» до уровня (ripe; раньше пути: сферы сейчас на вещь не тратят). Иначе —
        ступень пути (задание 34, шаг 2: path_rung) — «ПОПРОБОВАТЬ P%» полным крафтом. Готового ответа модуля пути
        нет — слово без ступени с отметкой wait (задание счёта — в path_due): окно говорит «СЧИТАЮ», пока путь
        считается (сервер)."""
        h = h or self.plain_word(slot, key, item)
        h = self.ripe(slot, key, item, h) or self.path_rung(slot, key, item, h) or h
        if h.get('p') is not None and self.est_item(item):
            h = dict(h, est=True)
        if slot in self.slot_places and h.get('why'):
            h = dict(h, why=self.jewel_why(slot, key, h['why'], item))
        return h

    def place_n(self, slot, key):
        """Номер гнезда самоцвета (на весь план) или None — у слота одно место."""
        if key not in (self.slot_places.get(slot) or ()):
            return None
        return next((sp['n'] for sp in (self.at.get('jewels') or {}).get('spots') or () if sp['key'] == key), None)

    def emotion_inserts(self, slot, key, item):
        """Скажет ли окно «ВСТАВИТЬ» самоцвету после его верной эмоции (поправка 3 ведущей): хоть один исход (строка эмоции
        нижним броском, Core.sure_emotion) лучше хоть одного вставленного как есть, или гнездо пусто. Нет верной эмоции — нет."""
        outs = (self.core.sure_emotion(slot, key, item) or {}).get('outs') or () if item is not None else ()
        for k in self.slot_places.get(slot) or ():
            w = (self.worn.get(k) or {}).get('item')
            if outs and (w is None or any(self.core.versus(slot, k, o, w) == 'better' for o in outs)):
                return True
        return False

    def seated(self, key, item):
        """Самоцвет item, каким он был бы в гнезде key: утерянному узлы вокруг каждого гнезда дают своё (jewelradius.seated).
        Нужен там, где сравнивают вставленные в разные гнёзда: шагов крафта у утерянных самоцветов нет (страниц весов их баз нет)."""
        return item if self.near is None else jewelradius.seated(self.cat, item, self.near.get(jewels.node_of(key)))

    def jewel_why(self, slot, key, why, item=None):
        """Причина у самоцвета (кусок 3, фаза Б) — словами гнезда, продолжая формы окна куска 2: гнездо пусто — «нет
        ничего из списка» (мерка пустого места), в гнезде самоцвет — «не лучше вставленного», а у самого слабого из
        нескольких, когда копия сейчас не лучше ни одного из них, — «ни одного из вставленных»; верный шаг жёлтого самоцвета — жидкая эмоция
        (сущностей у самоцветов нет), очернение — «Сохранившийся череп» (Preserved Cranium). Причины вещей, каких у
        самоцвета не бывает (сущность), не меняются."""
        if not why or slot not in self.slot_places:
            return why
        empty = not (self.worn.get(key) or {}).get('item')
        n = self.place_n(slot, key)
        filled = [k for k in self.slot_places[slot] if (self.worn.get(k) or {}).get('item')]
        # «ни одного из вставленных» — копия сейчас не лучше ни одного вставленного, каждый — в своём гнезде (окно выбирает гнездо
        # своей мерой)
        weakest = (not empty and len(filled) > 1 and item is not None and
                   all(self.core.versus(slot, k, self.seated(k, item), self.worn[k]['item']) != 'better' for k in filled))
        now = (tr('сейчас нет ничего из списка') if empty else
               tr('сейчас не лучше ни одного из вставленных') if weakest else tr('сейчас не лучше вставленного'))
        keep = (tr('с эмоцией — в пустое гнездо %d') % n if empty else tr('с эмоцией — лучше, чем в гнезде %d') % n) \
            if n is not None else tr('с эмоцией — лучше')
        whole = (
            (tr('сейчас не лучше надетого · с сущностью — лучше'), keep),
            (tr('сейчас не лучше надетого · синими сферами и сущностью может стать лучше'),
             tr('синими сферами может стать лучше')),
            (tr('сейчас не лучше надетого · полным крафтом может стать лучше'), tr('полным крафтом может стать лучше')),
            (tr('сейчас не лучше надетого · после раскрытия может стать лучше'), tr('после раскрытия может стать лучше')),
            (tr('сейчас не лучше надетого · Сферой царей и костью может стать лучше'),
             tr('Сферой царей и черепом может стать лучше')),
            (tr('сейчас не лучше надетого · Сферой царей и Сферой возвышения может стать лучше'),
             tr('Сферой царей и Сферой возвышения может стать лучше')),
            (tr('сейчас не лучше надетого · костью может стать лучше'), tr('черепом может стать лучше')),
            (tr('сейчас не лучше надетого · Сферой возвышения может стать лучше'), tr('Сферой возвышения может стать лучше')),
        )
        s = str(why)
        for old, tail in whole:
            if s == str(old):
                return i18n.join(' · ', [now, tail])
        if s == str(tr('по свойствам как надетое')):
            return tr('по свойствам как вставленный')
        if s == str(tr('не лучше надетого — ни сейчас, ни с эмоцией')):
            if empty or self.emotion_inserts(slot, key, item):
                # поправка 3 ведущей: после эмоции окно само скажет «ВСТАВИТЬ» (исход лучше вставленного как есть) — «ни с
                # эмоцией» было бы неправдой; «Продать» остаётся (вставленные сами берут ту же верную эмоцию)
                return (tr('в нём нет ничего из списка самоцветов') if empty else
                        tr('не лучше ни одного из вставленных') if weakest else tr('не лучше вставленного'))
            return (tr('не лучше ни одного из вставленных — ни сейчас, ни с эмоцией') if weakest else
                    tr('не лучше вставленного — ни сейчас, ни с эмоцией'))
        head = str(tr('не лучше надетого'))
        if s == head or s.startswith(head + ' · '):
            new = (tr('в нём нет ничего из списка самоцветов') if empty else
                   tr('не лучше ни одного из вставленных') if weakest else tr('не лучше вставленного'))
            return str(new) + s[len(head):]
        return why

    def est_item(self, item):
        """Шансы предмета — оценка: веса его страницы — допущение (craftplan.guessed)."""
        p = self.core.parts(item) if item is not None else None
        return bool(p and craftplan.guessed(p[1]))

    def plain_word(self, slot, key, item, light=False):
        """Слово окна без ступени пути (задание 34, шаг 2; его же зовёт модуль пути на каждом состоянии пути).
        light — лёгкий режим модуля: то же слово, вид следующего шага и средство (ступень сферы) — без причин
        словами, без нужной строки занятой стороны и без шанса ступеней сферы, что выбраны быть не могут
        (grade_odds).
        Слово найденного предмета, что не лучше надетого как есть (задание 24; одна мера у окна сравнения, «Верстака» и
        блока карточки слота): keep — верный путь (keep_word; у белого — только когда строка Сферы превращения при любом
        броске оставляет верный путь: transmute_odds = 100%, пункт 5 ответа ведущей); try — шанс больше нуля (cheap; у
        белого, что «оставить» не наверняка, — шанс Сферы превращения, шаги — его верного пути); sell — ни того, ни другого.
        {kind, got — keep_word, why, part — вторая часть причины «Продать» (для окна с двумя слотами), p, cheap, white — у
        try: белый, что «оставить» не наверняка, slot, key, by}. Шаг Сферой усиления синего, которому «оставить», — у
        шагов ответа (keep_first: задание 30; раскрытие жёлтого — задание 29, К3)."""
        if self.pause is not None:
            self.pause()        # задание 34, шаг 2: слово в счёте пути уступает интерпретатор окнам (App._path_yield)
        got = self.keep_word(slot, key, item)
        out = {'kind': 'sell', 'got': got, 'why': None, 'part': None, 'p': None, 'cheap': None, 'white': False,
               'slot': slot, 'key': key, 'by': None}
        if got['weak'] is not None:
            out['why'] = None if light else self.sell_why(slot, item, got)
            return out
        thing = craftplan.copied_item(self.cat, item)
        if got['keep']:
            if thing is not None and thing['rarity'] == 'normal':
                base = self.game.base_of(thing)
                page = craftplan.page_of(self.cat, base) if base else None
                c1 = self.transmute_odds(slot, key, item, page, thing.get('ilvl') or self.ilvl) if page else 1.0
                if c1 < DEAR_FLOOR - EPS and len(self.core.catch_pairs()) < 2:
                    # ступени, что герою рано, оставили от верного пути меньше порога редкой сферы — как у дешёвого пути
                    # (grade_odds: low): сейчас сферу не тратят
                    part = tr('шанс синими сферами %s') % luck_words(c1)
                    out.update(why=i18n.join(' · ', [tr('не лучше надетого'), part]), part=part)
                    return out
                if c1 < 1.0 - EPS:
                    out.update(kind='try', p=c1, white=True,
                               why=tr('сейчас не лучше надетого · синими сферами и сущностью может стать лучше'))
                    return out
            if got.get('room'):
                # задание 26: по свойствам равны, решают свободные места — тем, что решило, как в части Б задания 24. Сущности
                # среди верных шагов здесь нет (keep_word): у белого шаг — одна Сфера превращения
                out.update(kind='keep', why=tr('по свойствам как надетое'),
                           by=tr('решают свободные места: {0} → {1}').format(got['room']['was'], got['room']['now']))
                return out
            out.update(kind='keep', why=tr('сейчас не лучше надетого · с сущностью — лучше'))
            return out
        cheap = self.cheap(slot, key, item, light)
        out['cheap'] = cheap
        if cheap is not None and cheap['p'] > 0 and not cheap['grade']['low']:
            out.update(kind='try', p=cheap['p'], why=tr('сейчас не лучше надетого · синими сферами и сущностью может стать лучше'))
            return out
        # задание 29: синий или жёлтый в одном редком шаге от «лучше надетого» — «Попробовать N%» шагом ядра
        dear = self.dear(slot, key, item, light)
        if dear is not None:
            out.update(kind='try', p=dear['p'], dear=dear, why=dear['why'])
            return out
        if not light:
            out['why'], out['part'] = self.cheap_why(slot, item, got, cheap)
        return out

    def path_rung(self, slot, key, item, h):
        """Ступень пути (задание 34, шаг 2; бриф, разделы 1 и 1б): найденному предмету, чьё слово без неё —
        «ПРОДАТЬ» или «ПОПРОБОВАТЬ» синими сферами ниже DEAR_FLOOR (условие 1), когда надетому этого слота после его
        верного шага некуда расти (условие 2: полезных свободных мест нет — room_of; мест не узнать — пути нет), у
        предмета нет строки без пользы на стоящей стороне (junk_sides; строка цели слабее той же у надетого путь не
        останавливает), база не слабее падающей и он не осквернён (условие 3), — шанс всего пути модулем
        craftpath; планка — надетое КАК ЕСТЬ (раздел 1б). Под замком — только готовый ответ (craftpath.known); нет
        его — задание в path_due и слово без ступени с отметкой wait. Раздел 1в брифа: «ПОПРОБОВАТЬ P%» при любом P
        больше нуля, у любого первого шага (ворота — в модуле); P = 0 — ступени нет. Счёт упал (path_failed) — тоже.
        К2(121): у «попробовать» синими сферами (точный шанс p) ступень встаёт, только когда шанс пути больше p (оценка по
        400 путям бывает ниже точного p) — иначе слово синих сфер целиком (_beaten). Слово пути (h: kind try, p, path,
        why), h с wait или None — ступени нет."""
        strong = h['kind'] == 'try' and (h.get('dear') or (h.get('p') or 0.0) >= DEAR_FLOOR - EPS)
        if h['kind'] == 'keep' or strong or self.gone:
            return None         # self.gone — мерка против пары (строка руки swap): путь против пары не считается
        import craftpath        # craftpath сам импортирует craftdesk: ссылка — здесь, при первом обращении
        known = getattr(craftpath, 'known', None)
        if known is None:
            return None         # модуль без ответа из памяти (сборка до 4) — ступени нет
        core = self.core
        sig = craftcore.sig(item)
        worn = self._gates.get((slot, key, sig), _NONE)
        if worn is _NONE:
            worn = self._gates[(slot, key, sig)] = self.path_gate(slot, key, item)
        if worn is None:
            return None         # условия 2–3 не выполнены
        # у меры окна (for_found) первой — подпись самого Desk: по ней сервер знает, живо ли задание
        fail = ((self._msig[0], slot, key, (sig, self._msig[1])) if self.gauge else (self.memo_sig(), slot, key, sig))
        if fail in self.path_failed:
            return None         # счёт упал — слово без ступени (сервер записал строку в журнал)
        got = known(core, slot, key, item, worn)
        if got is None:
            self.path_due[(slot, key, craftcore.sig(item))] = {'slot': slot, 'key': key, 'item': item, 'bar': worn,
                                                                 'fail': fail, 'gauge': self.gauge}
            return dict(h, wait=True)
        p = got.get('p') or 0.0
        if h['kind'] == 'try' and p <= (h.get('p') or 0.0) + EPS:
            self._beaten[(slot, key, craftcore.sig(item))] = p
            return None         # К2(121), К4(122): путь не больше точного шанса синих сфер (и 0) — их слово целиком
        if p <= EPS or got.get('first') is None:
            # раздел 1в: порога на P нет — число видно, решает игрок; P = 0 — «ПРОДАТЬ». Пути без первого шага не советуют:
            # предмет, что лучше планки как есть, сюда не приходит — его окно назвало «ЛУЧШЕ»
            return None
        return dict(h, kind='try', p=p, path=got, dear=None, white=False,
                    why=tr('сейчас не лучше надетого · полным крафтом может стать лучше'))

    def worn_full(self, slot, key):
        """Условие 2 ступени пути: надетому после его верного шага некуда расти (room_of; мест не узнать — пути нет).
        Надетый — планка счёта, как есть — или None."""
        worn = (self.worn.get(key) or {}).get('item')
        if worn is None:
            return None
        w2 = self.core.sure(slot, key, worn)[0] or worn
        if not self.core.parts(w2) or self.room_of(slot, key, w2)[0] > 0:
            return None
        return worn

    def path_gate(self, slot, key, item):
        """Условия 2–3 ступени пути (path_rung) у предмета item места key: надетому некуда расти (worn_full), у предмета
        нет строки без пользы на стоящей стороне (junk_sides), база не слабее падающей, он не осквернён. Раз на Desk и
        предмет (path_rung, память _gates). Надетый — планка счёта, как есть — или None."""
        if slot in self.plain:
            return None         # носят только обычный предмет: полного крафта у места нет
        core = self.core
        thing = craftplan.copied_item(self.cat, item)
        if thing is None or thing.get('corrupted') or thing['rarity'] not in ('normal', 'magic', 'rare'):
            return None
        worn = self.worn_full(slot, key)
        if worn is None:
            return None         # условие 2: надетому есть куда расти (или мест не узнать)
        bar = core.bar(slot, key, item)
        after = core.sure(slot, key, item)[0] or item
        if core.junk_sides(slot, key, item) or core.base_weak(slot, key, item, after, bar) is not None:
            return None         # условие 3: строка без пользы на стоящей стороне, база слабее падающей
        return worn

    def craft_gate(self, slot):
        """Задание 47: белый предмет под крафт — базы, что стоит в шапке строки «Поиска» слота (у слота с базой по плану
        или защите — slot_base; без названной базы — лучшая по шансу, что «Поиск» выбрал), уровнем выпадения героя
        (white_of: без качества и гнёзд). Нужна строка «Поиска» с шансом или «лучше надетого сейчас не найти» (odds, nothing;
        у «ничего не ищем», «уникальный предмет», «наверняка» — строки нет), и сам он не лучше надетого: о таком окно
        скажет «НАДЕТЬ». Есть ли строка, решает слово окна о нём (craft_line); видно ли это до счёта — craft_ahead. Раз на
        Desk (_craft_gates; Desk.slots считает его вместе со строками «Поиска»: под замком — только память). Модуль пути без
        ответа из памяти (сборка до 4) — строки нет. (место, предмет, база) или None."""
        got = self._craft_gates.get(slot, _NONE)
        if got is not _NONE:
            return got
        import craftpath        # craftpath сам импортирует craftdesk: ссылка — здесь, при первом обращении
        got = None
        key = self.keys.get(slot) if getattr(craftpath, 'known', None) is not None else None
        worn = (self.worn.get(key) or {}).get('item')
        if worn is not None and worn.get('rarity') in ('normal', 'magic', 'rare') and not self.nothing_sought(slot):
            f = self.find_of(slot, self.row_of(slot)) or {}
            base = self._find_best.get(slot)
            if f.get('state') in ('odds', 'nothing') and base:
                white = self.find_white(base, worn)
                if white is not None and self.for_white(slot, key, white).core.versus(slot, key, white, worn) != 'better':
                    got = (key, white, base)
        self._craft_gates[slot] = got
        return got

    def craft_ahead(self, slot):
        """Будет ли у белой базы слота (craft_gate) строка «под крафт» — видно ли это до слова окна (его считает прогрев):
        ступень пути возможна (path_gate), или хватает шанса самой находки — у дешёвого пути удач не меньше (cheap_ok: и
        «лучше надетого», и «оставить»), а порог дорогой сферы тот же (grade_odds: low). Не видно — строка придёт вместе со
        словом. Раз на Desk, вместе с craft_gate."""
        got = self._craft_ahead.get(slot)
        if got is None:
            g, got = self.craft_gate(slot), False
            if g is not None:
                key, white, _base = g
                p = (self.find_of(slot) or {}).get('p') or 0.0
                drop, dear = self.grade_drops(None, white.get('ilvl') or self.ilvl)
                floor = DEAR_FLOOR - EPS if len(drop) == 1 and drop[0][0] == dear else 0.0
                got = p > 0 and p >= floor or (self.worn_full(slot, key) is not None
                                               and self.for_white(slot, key, white).path_gate(slot, key, white) is not None)
            self._craft_ahead[slot] = got
        return got

    def craft_pending(self, slot, stood=False):
        """Задание 47: строка «под крафт», пока её счёт не готов — {base, icon, pending: True}: видно, что она будет
        (craft_ahead), или она стояла до смены состояния (stood — App._warm_was): место строки не прыгает. Иначе None. Под
        замком — только память (craft_gate и craft_ahead посчитаны вместе со строками «Поиска»). Задание 48: и с серой
        строкой later (with_later), когда она есть."""
        g = self.craft_gate(slot)
        if g is None or not (stood or self.craft_ahead(slot)):
            return None
        return self.with_later(slot, {'base': self.craft_name(slot, g[2]), 'icon': self.base_icon(g[2]), 'pending': True})

    def take_search(self, other):
        """«Поиск» и белые базы под крафт, что другой Desk того же состояния (memo_sig одна) уже посчитал: прогрев берёт их
        у страницы (App._warm_page), второй раз они не считаются."""
        for name in ('_finds', '_find_best', '_craft_gates', '_craft_ahead', '_craft_laters'):
            mine = self.__dict__.setdefault(name, {})
            for slot, x in list(other.__dict__.get(name, {}).items()):
                mine.setdefault(slot, x)

    def craft_name(self, slot, base):
        """Название базы строки «под крафт». Чем она отличается от одноимённых, говорит шапка «Поиска»; шапка о другом («лучше
        надетого сейчас не найти») — говорит само название."""
        f = self.find_of(slot) or {}
        name = self.game.base_name(base)
        return i18n.join(', ', [name, f['own']]) if f.get('own') and f.get('state') == 'nothing' else name

    def craft_line(self, slot):
        """Задание 47: строка «под крафт» слота — то, что окно скажет о найденной белой базе шапки «Поиска» (craft_gate; его
        слово — hold_word его же мерой: for_white). «ПОПРОБОВАТЬ N%» — {base, icon, odds, p, first, firstIcons}: его число
        и первое средство (hold_step); «ОСТАВИТЬ» — «наверняка» (p 1.0); {base, icon, pending: True} — ответа модуля пути
        ещё нет (задание — в path_due: его считает прогрев). Окну нечего советовать («ПРОДАТЬ») или вещь станет полезной
        только с другого уровня героя (ripe) — None, строки нет. Слово без пути — раз на Desk (_craft_words). Задание 48: у
        готовой и у знака счёта — серая строка later (with_later), когда она есть."""
        g = self.craft_gate(slot)
        if g is None:
            return None
        key, white, base = g
        d = self.for_white(slot, key, white)
        h = self._craft_words.get(slot)
        if h is None:
            h = self._craft_words[slot] = d.plain_word(slot, key, white)
        h = d.hold_word(slot, key, white, h)
        line = {'base': self.craft_name(slot, base), 'icon': self.base_icon(base)}
        if h.get('wait'):
            return self.with_later(slot, dict(line, pending=True))
        if h['kind'] not in ('keep', 'try') or h.get('ripe'):
            return None
        t = (d.hold_step(white, h).get('tools') or [{}])[0]
        sure = h['kind'] == 'keep'
        return self.with_later(slot, dict(line, odds=tr('наверняка') if sure else try_words(h), p=1.0 if sure else h['p'],
                                          first=t.get('tool'), firstIcons=t.get('icons') or []))

    def with_later(self, slot, line):
        """Задание 48: строка «под крафт» (craft_line, craft_pending) с её серой строкой — полем later (craft_later);
        серой строки нет — поля нет. Чисел в ней нет: от счёта пути не зависит, есть и у знака счёта."""
        later = self.craft_later(slot)
        return dict(line, later=later) if later is not None else line

    def craft_later(self, slot):
        """Задание 48: серая строка под строкой «белая база под крафт» — ближайшее место впереди, с которого рецепт строки
        получает что-то сильнее. Событие «база» — у слота, чья база выбрана по защите из рода (guard_of; не названа планом —
        slot_base): наименьший уровень выпадения выше ilvl, на котором лучшая по защите база слота (best_base) даёт число
        защиты строго больше нынешнего, — имя этой базы. Событие «сфера» — ближайшая ступень Сферы превращения (первое
        средство белой базы; rule.grades), что герою ещё не падает: уровень её выпадения (drop_of) выше ilvl. Строка — о
        событии с меньшим уровнем, при равном — о базе: «позже: {имя} — {место}» (место — drop_where). Событий нет, а база
        выбрана по защите из рода — «сильнее базы в игре нет»; у базы не по защите или названной планом — None. Только
        данные каталога. Раз на Desk (_craft_laters; Desk.slots считает её вместе с craft_gate — под замком только
        память)."""
        got = self._craft_laters.get(slot, _NONE)
        if got is not _NONE:
            return got
        lv0 = self.ilvl or 0
        events = []
        sb = self.slot_base(slot)
        guard = self.guard_of(sb['kind'], slot) if sb else []
        by_guard = bool(guard) and not sb['named']
        if by_guard:
            sid = guard[0]
            top = self.best_base(sb['bases'], sid, lv0)[1]
            for lv in sorted({b.get('level') or 1 for b in sb['bases'] if (b.get('level') or 1) > lv0}):
                b, t = self.best_base(sb['bases'], sid, lv)
                if b is not None and t > top:
                    events.append((lv, 0, b['name']))
                    break
        orbs = [(craftplan.drop_of(self.cat, n), 1, n) for n, _need in (self.rule.get('grades') or {}).get('transmute') or ()]
        orbs = [e for e in orbs if e[0] > lv0]
        if orbs:
            events.append(min(orbs))
        if events:
            lv, _kind, name = min(events)       # меньший уровень; при равном — база (0) раньше сферы (1)
            got = tr('позже: {0} — {1}').format(self.game.name(name), self.drop_where(lv))
        else:
            got = tr('сильнее базы в игре нет') if by_guard else None
        self._craft_laters[slot] = got
        return got

    def dear(self, slot, key, item, light=False):
        """Задание 29: редкий шаг найденного синего или жёлтого, что не лучше надетого как есть, которому не «оставить» и
        синие сферы шанса не дают. Правила ядра — первыми (core.sells — «продать»: потери, база слабее падающей, шага нет);
        предмет после своих верных шагов — как у ядра (синий — сущность; нет полезной — Сфера царей, когда падает), жёлтым;
        база не слабее падающей (base_weak); шаги ядра не в работе (Core.steps) к «лучше» надетого после его верного шага,
        цель — по правилу «улучшение против улучшения» (host, Core.host_aim): кость и Сфера возвышения с известным шансом,
        без предзнаменования владыки и без раскрытия, шансом не ниже DEAR_FLOOR; из них шаг называет ядро (Core.pick).
        Шанс шага — один, верхней ступени цели (pTop: К1 ведущей), как число шага у надетого (step_row, omens): по нему и
        порог, и шанс ответа. У жёлтого с нераскрытым очернённым свойством первым — шаг раскрытия (К3 ведущей: цель без host,
        порога нет — шаг бесплатный). «Продать» ядра шаг не отменяет, когда на стороне выбранного шага нет мусорной строки
        (задание 32, Б: Core.junk_sides, lost_apart); база слабее падающей — «продать». {p — шанс шага (pTop), step — шаг ядра (detail), item — предмет после верных шагов, sure —
        верные шаги, regal — Сфера царей вместо сущности | None, why} или None. Память — в модуле, по подписи состояния
        (memo_sig)."""
        k = (self.memo_sig(), slot, key, self.gone, craftcore.sig(item), light)
        got = _DEAR.get(k, _NONE)           # одной операцией: память чистят gctune и счёт пути (задание 34, шаг 2)
        if got is _NONE:
            got = _DEAR[k] = self._dear(slot, key, item, light)
        return got

    def _dear(self, slot, key, item, light=False):
        """Редкий шаг находки (dear). light — лёгкий режим (задание 34, шаг 2): шаги ядра — только те, что могут пройти
        DEAR_FLOOR (Core.steps floor), «продать» ядра и мусорные стороны — только когда шаг выбран; ответ тот же."""
        core = self.core
        thing = craftplan.copied_item(self.cat, item)
        worn = (self.worn.get(key) or {}).get('item')
        if thing is None or worn is None or thing.get('corrupted') or thing['rarity'] not in ('magic', 'rare'):
            return None
        lost = None

        def lost_now():
            return core.junk_sides(slot, key, item) if core.sells(slot, key, item) else None
        if not light and core.sells(slot, key, item):
            # задание 32, Б: «продать» ядра (мусорная строка, синий без места без своего шага на удачу) — не приговор
            # редкому шагу, когда на стороне выбранного шага мусора нет (проверка — ниже, у шага; Core.junk_sides); база
            # слабее падающей — «продать», как прежде (base_weak ниже)
            lost = core.junk_sides(slot, key, item)
        after, sure = core.sure(slot, key, item)
        x = after if (sure and after is not None) else item
        regal = None
        if x.get('rarity') != 'rare':
            regal = (self.rule.get('items') or {}).get('regal')
            if not regal or not self.falls(regal):
                return None
            x = core.turn(x, 'rare')
        if core.base_weak(slot, key, item, x, core.bar(slot, key, item)) is not None:
            return None
        w2 = core.sure(slot, key, worn)[0] or worn
        # случайное свойство Сферы царей — до шага: ступень не по уровню герою (Core.early) отнимает у предмета и удачу шага
        kept = 1.0 - core.early_share(x) if regal else 1.0
        # К3 ведущей: нераскрытое очернённое свойство — первым шаг раскрытия ядра. Кость уже в предмете: цель без host
        # (надетому та же строка стоила бы своей кости), планка — надетое после его верного шага; шаг бесплатный — порога
        # нет: любой известный шанс больше нуля (Core.reveal_step; строки владык без шанса — не шаг)
        rev = core.reveal_step(slot, key, x, w2, False)
        if rev is not None:
            s = core.detail(dict(rev), slot, key, x)
            if (s.get('pTop', s.get('p')) or 0.0) > EPS:
                lost = lost_now() if light else lost
                if lost and not self.lost_apart(lost, s):
                    return None
                return {'p': s.get('pTop', s['p']), 'step': s, 'item': x, 'sure': list(sure or ()), 'regal': None,
                        'why': tr('сейчас не лучше надетого · после раскрытия может стать лучше'), 'slot': slot, 'key': key}
        # задание 33, В: кость с предзнаменованием владыки — только точная (certain: вариантами будут все строки владыки
        # на стороне), цель — по правилу host (Core._liege_steps); шаги с неизвестным шансом — нет
        def passed(steps):
            # К1 ведущей: число шага — верхняя ступень (pTop ≤ p): сначала порог по p, потом сведения шага (detail) и порог
            # по pTop
            got = [s for s in steps
                   if s['act'] in ('bone', 'exalt') and not s.get('unknown') and (not s.get('lord') or s.get('certain'))
                   and not s.get('reveal') and (s.get('p') or 0.0) * kept >= DEAR_FLOOR]
            return [q for q in (core.detail(dict(s), slot, key, x) for s in got)
                    if (q.get('pTop', q.get('p')) or 0.0) * kept >= DEAR_FLOOR]
        floor = DEAR_FLOOR if light else None
        if light and (kept <= 0 or core.out_of_reach(slot, key, x, w2, (DEAR_FLOOR - EPS) / kept)):
            return None         # порога не пройдёт ни один шаг: ясно без отбора целей
        steps = core.steps(slot, key, x, w2, False, host=w2, floor=floor)
        cands = passed(steps)
        if (any(s['act'] == 'exalt' and s.get('side') is None for s in steps)
                and not any(q['act'] == 'exalt' and q.get('side') is None for q in cands)):
            # К1(43): Сфера возвышения на обе стороны (без предзнаменования стороны) порога не прошла — находке шаг с
            # предзнаменованием стороны, как было в 119, если он порог проходит
            cands += passed([s for s in core.steps(slot, key, x, w2, False, host=w2, split=True, floor=floor)
                             if s['act'] == 'exalt'])
        # из оставшихся шаг называет ядро
        if not cands:
            return None
        s = core.pick(cands, 'rare')
        lost = lost_now() if light else lost
        if lost and not self.lost_apart(lost, s):
            return None
        ess = any(q.get('act') == 'essence' for q in sure or ())
        bone = s['act'] == 'bone'
        why = (tr('сейчас не лучше надетого · сущностью и костью может стать лучше') if ess and bone else
               tr('сейчас не лучше надетого · сущностью и Сферой возвышения может стать лучше') if ess else
               tr('сейчас не лучше надетого · Сферой царей и костью может стать лучше') if regal and bone else
               tr('сейчас не лучше надетого · Сферой царей и Сферой возвышения может стать лучше') if regal else
               tr('сейчас не лучше надетого · костью может стать лучше') if bone else
               tr('сейчас не лучше надетого · Сферой возвышения может стать лучше'))
        return {'p': s.get('pTop', s['p']) * kept, 'step': s, 'item': x, 'sure': [] if regal else list(sure or ()), 'regal': regal,
                'why': why,
                'slot': slot, 'key': key}

    def step_lines(self, s, slot, key, item, core):
        """Исходы шага на удачу строками средства (задания 29 и 30: шаг Сферы усиления у «оставить», редкий шаг у
        «попробовать»): по одному стату словами «Улучшения надетого» («поймать …», «или …», ниже верхней ступени —
        приглушены), строка предзнаменования отголосков Бездны у кости (название и шанс с ним, значок — icons: задание 41). Задание 39: строки
        «проще» нет — шаг показывает один рецепт. [{text, odds, mut}]"""
        lines = self.stat_lines(s, slot, key, item, core)
        rows = [dict(y, mut=not x['top']) for x, y in zip(lines, self.said_lines(lines))]
        if s.get('act') == 'bone' and s.get('echo'):
            echo = str(self.game.name(s['echo']))
            rows += [{'text': i18n.join(' ', ['＋', o['name']]), 'odds': o['odds'], 'mut': False,
                      'icons': self.icons_of([s['echo']])} for o in self.omens(s) if str(o['name']) == echo]
        return rows

    @staticmethod
    def lost_apart(lost, s):
        """Задание 32, Б: мусорные строки (lost — стороны, Core.junk_sides) — только на стороне, противоположной стороне
        шага s; у шага без стороны — нет."""
        return s.get('side') in SIDES and s['side'] not in lost

    def orb_first(self, item, dear):
        """Задание 32, А: у «Попробовать» редким шагом найденного синего с одной строкой первым — шаг ядра augment
        предмета в работе на свободную сторону со своими исходами (keep_first, задание 30), когда у шага есть цель и у
        редкого шага есть сторона — не свободная (сфера не займёт место или группу, в которые целит кость); раскрытие — нет.
        {tool, icons, lines} или None."""
        s = dear['step']
        if s.get('reveal') or s.get('side') not in SIDES:
            return None
        p = self.core.parts(item) if item is not None else None
        if not p or p[0]['rarity'] != 'magic' or len(p[2]['mods']) != 1:
            return None
        if s['side'] in [x for x in SIDES if not p[2]['used'][x]]:
            return None
        return self.keep_first(dear['slot'], dear['key'], item)

    def dear_tools(self, item, dear):
        """Шаги «Попробовать» редким шагом (задание 29), с номерами от двух шагов: верные — как у «ОСТАВИТЬ» (сущность и что она даёт,
        «наверняка»; Сфера царей — жёлтый предмет со случайным свойством), строкой под средством; шаг на удачу — средство с
        предзнаменованием стороны и его исходы (step_lines); раскрытие — место игры и его исходы. У синего с одной строкой
        первым — Сфера усиления на свободную сторону (orb_first, задание 32, А). [{tool, icons, n, lines}]"""
        tools = []
        orb = self.orb_first(item, dear)
        if orb:
            tools.append(orb)
        if dear['regal']:
            t = self.tool_rows([dear['regal']])[0]
            text = (self.regal_aim(dear.get('step')) if dear.get('slot') in self.slot_places
                    else tr('жёлтый предмет со случайным свойством'))
            tools.append(dict(t, lines=[{'text': text, 'odds': odds_words(1.0), 'mut': False}]))
        else:
            got, out = self.sure_rows(dear['sure'], item)
            for n, t in enumerate(got):
                tools.append(dict(t, lines=[dict(out, mut=False)] if out and n == len(got) - 1 else []))
        s = dear['step']
        row = self.step_row(s)
        tools.append({'tool': row['tool'], 'icons': row['icons'],
                      'lines': self.step_lines(s, dear['slot'], dear['key'], dear['item'], self.core)})
        if len(tools) > 1:
            # номера — от двух шагов (как у «оставить», задание 30); шаг один — без номера, как в окне надетого
            for n, t in enumerate(tools, 1):
                t['n'] = n
        return tools

    def path_tools(self, item, h):
        """Шаг ступени пути (задание 34, шаг 2; бриф, раздел 2) — ОДНО средство: первый шаг пути, как его называет
        модуль. Дешёвый ({act, tool, lvl, cheap}) — средством, без строк «если выпадет» (любая строка, после которой
        окно ведёт дальше, — продолжение пути); редкий — шаг ядра со своими исходами (step_row, step_lines), как у
        «попробовать» редким шагом. Последней строкой средства, приглушённо, без числа справа: «шагов на удачу в пути:
        около K» (K — luck пути, округлённое; меньше 2 — строки нет). [{tool, icons, lines}]"""
        path = h['path']
        s = path.get('first') or {}
        if not s:
            return []
        if s.get('cheap'):
            names = s['tool'] if isinstance(s.get('tool'), (list, tuple)) else [s.get('tool')]
            t = dict(self.tool_rows([x for x in names if x][:1])[0], lines=[])
        else:
            row = self.step_row(s)
            t = {'tool': row['tool'], 'icons': row['icons'],
                 'lines': list(self.step_lines(s, h['slot'], h['key'], item, self.core))}
        k = int(round(path.get('luck') or 0.0))
        if k >= 2:
            t['lines'].append({'text': tr('шагов на удачу в пути: около %s') % k, 'odds': None, 'mut': True})
        return [t]

    def hold_step(self, item, h):
        """Шаг ответа найденного предмета (окно сравнения, блок о крафте): {tools — [{tool, icons, n, lines}], out — исход
        сущности {text, odds} | None, lines — «если выпадет» [{text, odds}]}. keep — верный шаг (sure_rows); у синего с одной
        строкой первым — шаг ядра Сферой усиления, у жёлтого с нераскрытым свойством — раскрытие, у жёлтого, оставленного
        по местам, — шаг ядра на свободное место, со своими исходами (keep_first: задание 30, задание 29 К3, задание 40), шаги
        с номерами; try —
        средства дешёвого пути и строки шанса; у белого, что «оставить» не наверняка, — его верный путь."""
        if h['kind'] == 'try' and h.get('path'):
            return {'tools': self.path_tools(item, h), 'out': None, 'lines': []}               # задание 34, шаг 2
        if h['kind'] == 'try' and h.get('dear'):
            return {'tools': self.dear_tools(item, h['dear']), 'out': None, 'lines': []}       # задание 29
        if h['kind'] == 'keep' or (h['kind'] == 'try' and h['white']):
            tools, out = self.sure_rows(h['got']['steps'], item)
            first = self.keep_first(h['slot'], h['key'], item) if h['kind'] == 'keep' else None
            if first:
                tools = [first] + list(tools)
                if len(tools) > 1:
                    # номера — от двух шагов; шаг один — без номера, как в окне надетого (задание 29, К3)
                    for n, t in enumerate(tools, 1):
                        t['n'] = n
            return {'tools': list(tools), 'out': out, 'lines': []}
        cheap = h['cheap']
        return {'tools': self.tool_rows(cheap['tools']), 'out': None, 'lines': self.cheap_lines(h['slot'], cheap)}

    def keep_first(self, slot, key, item):
        """Первый шаг предмета в работе у «оставить» (найденный предмет, которому сказано «оставить», — в работе: его шаги
        путь ядра), когда у шага есть цель: у синего с одной строкой — шаг ядра augment на свободную сторону (задание 30:
        Core.steps, in_work; сторона любая — и та, куда ляжет сущность); у жёлтого с нераскрытым очернённым свойством —
        раскрытие (задание 29, К3 ведущей: Core.reveal_step); у жёлтого, оставленного по свободным местам (задание 26), —
        шаг ядра на свободное место, кость или Сфера возвышения (задание 40: Core.pick, порога нет). {tool, icons — средство
        и ступень, как называет ядро (у
        раскрытия — место игры), lines — исходы по одному стату словами «Улучшения надетого» [{text, odds, mut — ниже
        верхней ступени}], строка отголосков Бездны у раскрытия}. None — предмет не такой или цели нет."""
        got = self._first_of(slot, key, item)
        return {x: y for x, y in got.items() if x != 'step'} if got else None

    def keep_first_step(self, slot, key, item):
        """Шаг ядра первого шага предмета в работе (keep_first) — для данных «Верстака» (задание 31). Шаг или None."""
        return (self._first_of(slot, key, item) or {}).get('step')

    def _first_of(self, slot, key, item):
        """Память keep_first (_KEEP_FIRST) — одной операцией: её чистят gctune и счёт пути (задание 34, шаг 2)."""
        k = (self.memo_sig(), slot, key, self.gone, craftcore.sig(item))
        got = _KEEP_FIRST.get(k, _NONE)
        if got is _NONE:
            got = _KEEP_FIRST[k] = self._keep_first(slot, key, item)
        return got

    def _keep_first(self, slot, key, item):
        core = self.core
        p = core.parts(item) if item is not None else None
        if not p:
            return None
        if p[0]['rarity'] == 'magic' and len(p[2]['mods']) == 1:
            bar = core.bar(slot, key, item)['item']
            s = next((x for x in core.steps(slot, key, item, bar, True) if x['act'] == 'augment'), None)
        elif p[0]['rarity'] == 'rare' and craftcore.veiled_at(item)[0] is not None:
            s = core.reveal_step(slot, key, item, core.bar(slot, key, item)['item'], True)
        elif p[0]['rarity'] == 'rare' and core.sure_emotion(slot, key, item):
            # кусок 3: жёлтый самоцвет «оставить» ради верной эмоции — первый шаг она сама (верный шаг ответа), а не шаг
            # на удачу на свободное место: редкое средство на удачу не советуется (решение автора 2026-12-07)
            s = None
        elif p[0]['rarity'] == 'rare':
            # задание 40: жёлтый, которому «оставить» по свободным местам (задание 26), — шаг ядра предмету в работе на
            # свободное место: кость со своими предзнаменованиями или Сфера возвышения, выбор — Core.pick; порога 20% нет
            # (слово уже «оставить»); ядро шага не называет (места есть, класть нечего) — шага нет
            bar = core.bar(slot, key, item)['item']
            got = [x for x in core.steps(slot, key, item, bar, True) if x['act'] in ('bone', 'exalt')]
            s = core.pick(got, 'rare') if got else None
        else:
            s = None
        if s is None:
            return None
        s = core.detail(dict(s), slot, key, item)
        row = self.step_row(s)
        return {'tool': row['tool'], 'icons': row['icons'], 'lines': self.step_lines(s, slot, key, item, core), 'step': s}

    def answer_steps(self, slot, key, item, h):
        """Задание 31: шаги ответа найденного предмета — шаги ядра по порядку, те, что окно рисует (hold_step): у
        «оставить» — первый шаг предмета в работе (keep_first) и верные шаги; у «попробовать» редким шагом — Сфера усиления
        первой (orb_first), сущность и редкий шаг (Сфера царей шагом ядра здесь не считается: цели у неё нет); у белого —
        его верный путь. Дешёвый путь (синие сферы) — счёт стола, не шаги ядра: шагов нет. [(шаг, предмет перед шагом)]"""
        out = []
        if not h:
            return out
        if h['kind'] == 'keep':
            out.append((self.keep_first_step(slot, key, item), item))
            out += [(s, item) for s in h['got'].get('steps') or ()]
        elif h['kind'] == 'try' and h.get('dear'):
            dear = h['dear']
            if self.orb_first(item, dear):
                out.append((self.keep_first_step(slot, key, item), item))
            out += [(s, item) for s in dear.get('sure') or ()]
            out.append((dear['step'], dear['item']))
        elif h['kind'] == 'try' and h.get('white'):
            out += [(s, item) for s in h['got'].get('steps') or ()]
        elif h['kind'] == 'try' and h.get('path'):
            # задание 34, шаг 2: редкий первый шаг пути — шаг ответа; дешёвый (синие сферы) — счёт стола, шагов ядра нет
            first = h['path'].get('first') or {}
            if first and not first.get('cheap'):
                out.append((first, item))
        return [(s, y) for s, y in out if s]

    def found_card(self, out, slot, key, item, found):
        """Задание 31 (договор данных «Верстака», бриф, раздел 2в): данные найденного предмета от шагов ответа — pick («Что
        из выпавшего полезно») и later (серые строки «позже: …» [{text, odds}]) первого шага на удачу; next / nextIcons
        («дальше: …») — путь ядра ПОСЛЕ шагов ответа (каждый — как удавшийся), без их повторения; подсказки свободных
        клеток — из шагов ответа. У «надеть» шагов ответа нет — путь ядра от самого предмета; у «продать», «нельзя» и
        дешёвого пути (синие сферы: шаги стола, не ядра) — ничего."""
        kind = found.get('kind')
        if kind not in ('wear', 'keep', 'try') or found.get('ripe'):
            return                      # ripe: вещь не по уровню герою — сейчас с ней ничего не делают
        h = self.hold_word(slot, key, item) if kind in ('keep', 'try') and found.get('step') else None
        if h is not None and h['kind'] == 'try' and not h.get('dear') and not h.get('white'):
            return
        core = self.core
        steps = self.answer_steps(slot, key, item, h)
        luck = next(((s, y) for s, y in steps if not s.get('sure')), None)
        if luck:
            s, y = luck
            s = s if 'by' in s else core.detail(dict(s), slot, key, y)
            out['pick'] = self.pick_list(slot, key, s, y, core)
            x = self.later_of(s, self.own_of(s, self.stat_lines(s, slot, key, y, core)))
            out['later'] = [{'text': tr('позже: {0} — {1}').format(x['name'], x['where']), 'odds': x['odds']}] if x else []
        nxt = self.after_answer(slot, key, item, steps, h)[:3]
        out['next'] = [self.tool_of(q) for q in nxt]
        out['nextIcons'] = self.icons_of([n for q in nxt for n in (q.get('tool') or [])[:1]])
        self.found_cells(out.get('cells'), steps)

    def after_answer(self, slot, key, item, steps, h):
        """Путь ядра после шагов ответа (задание 31, строка «дальше» «Верстака»), без их повторения. У редкого шага — от
        предмета после его верных шагов и самого шага, как удавшегося (Core.after_item): шаг ядра тому, что выйдет, и его
        путь. У «надеть» шагов нет — путь от самого предмета. У прочих — путь ядра от первого шага ответа (Core.path, как
        прежний «Верстак»), без шагов ответа и без верных шагов того же рода (другой сущности, чем в ответе, нет). [шаг]"""
        core = self.core
        if h is not None and h['kind'] == 'try' and h.get('dear'):
            cur = h['dear']['item']
            # К1 ведущей к данным 31: каждый шаг ответа — как удавшийся: строка сферы первой (orb_first) — на предмете перед
            # редким шагом; редкость — как у предмета после верных шагов (Core.after_item сферы ставит «синий»)
            for s, _y in steps:
                if s is not h['dear']['step'] and s.get('act') == 'augment':
                    put = core.after_item(cur, s)
                    if put is not None:
                        cur = dict(put, rarity=cur.get('rarity'))
            cur = core.after_item(cur, h['dear']['step'])
            first = (core.answer(slot, key, cur) or {}).get('step') if cur is not None else None
            return [first] + core.path(slot, key, cur, first, 2) if first else []
        if not steps:
            first = (core.answer(slot, key, item) or {}).get('step')
            return [first] + core.path(slot, key, item, first, 2) if first else []
        s0, y0 = steps[0]
        sure = {s['act'] for s, _y in steps if s.get('sure')}
        mine = {(s['act'], s.get('side'), (s.get('tool') or [None])[0]) for s, _y in steps}
        return [q for q in core.path(slot, key, y0, s0, 3 + len(steps))
                if q['act'] not in sure and (q['act'], q.get('side'), (q.get('tool') or [None])[0]) not in mine]

    def found_cells(self, cells, steps):
        """Подсказки свободных клеток «Верстака» найденного предмета — из шагов ответа (задание 31, часть Г, пункт 2):
        первый шаг на удачу — «→ цель · шанс» в первой свободной клетке своей стороны (now), прочие шаги — «свободно ·
        дальше: … · шанс» (next); у верного шага — его исход словами окна (sure_rows: «сопротивление огню +31–35% ·
        наверняка»); шаги без места (Сфера царей, превращения, раскрытие) клеток не получают."""
        if not cells:
            return
        first = True
        for s, y in steps:
            side = s.get('side') if s.get('side') in SIDES else (s.get('rec') or {}).get('side')
            if side not in SIDES or s['act'] in ('regal', 'transmute') or s.get('reveal'):
                continue
            row = self.step_row(s, bare=True)
            text, odds = row['cell'] or row['aim'], row['odds']
            if s.get('sure'):
                out = self.sure_rows([s], y)[1]
                if out:
                    text, odds = out['text'], out['odds']
            kind = 'now' if first and not s.get('sure') else 'next'
            for c in cells.get(side) or ():
                if c['kind'] == 'free':
                    c.update(kind=kind, text=text, odds=odds)
                    break
            if not s.get('sure'):
                first = False

    def try_answer(self, item, h):
        """«Попробовать N%» (блок о крафте карточки слота, «Верстак»): зачем, средства, строки «если выпадет» с шансом —
        прежней грамматикой блока; вид блока — как у шага (kind next)."""
        s = self.hold_step(item, h)
        rows = [{'label': tr('зачем'), 'text': h['why']}]
        for n, t in enumerate(s['tools']):
            rows.append({'label': tr('дальше') if not n else tr('потом'), 'text': t['tool']})
            # у средства — свои строки (задание 29: что даёт верный шаг, исходы шага на удачу)
            rows += [dict({'label': '', 'text': x['text'], 'odds': x['odds']}, **({'mut': True} if x.get('mut') else {}),
                          **({'icons': x['icons']} if x.get('icons') else {}))
                     for x in t.get('lines') or ()]
        if s['out']:
            rows.append({'label': tr('даёт'), 'text': s['out']['text'], 'odds': s['out']['odds']})
        for ln in s['lines']:
            rows.append({'label': tr('если выпадет'), 'text': ln['text'], 'odds': ln['odds']})
        return {'kind': 'next', 'hold': 'try', 'tag': tr('Крафт'), 'answer': i18n.join(' ', [tr('Попробовать'), try_words(h)]),
                'why': h['why'], 'rows': rows}

    @staticmethod
    def sell_words(steps):
        """Причина «Продать» по мерке keep_word: есть верная сущность — «ни сейчас, ни с сущностью»; нет — коротко."""
        if any(s.get('act') == 'essence' for s in steps or ()):
            return tr('не лучше надетого — ни сейчас, ни с сущностью')
        if any(s.get('act') == 'emotion' for s in steps or ()):
            return tr('не лучше надетого — ни сейчас, ни с эмоцией')        # верная эмоция бывает только у самоцвета
        return tr('не лучше надетого')

    def sure_rows(self, steps, item=None):
        """Верный шаг словами «Улучшения надетого» (задание 23): строки средств по порядку (у белого — Сфера
        превращения, потом сущность) — [{tool, icons}] — и строка исхода сущности {text, odds} (нижним числом,
        «наверняка»; None — сущности нет). Ступень Сферы превращения — та же, что у верного шага ядра (Core.steps):
        старшая из тех, что падают и что на этом предмете (item) что-то кладут."""
        tools, out = [], None
        for st in steps or ():
            if st.get('act') == 'transmute':
                p = self.core.parts(item) if item is not None else None
                names = [n for n, lv in self.core.senior('transmute', ilvl=self.core.ilvl_of(p[0]) if p else None)
                         if p is None or craftplan.pool(p[1], self.core.ilvl_of(p[0]), None, frozenset(), lv)]
                if names:
                    tools.append({'tool': self.game.name(names[-1]), 'icons': self.icons_of(names[-1:])})
            elif st.get('act') == 'essence':
                g = st.get('gain') or {}
                sid = (self.worded_all(self.by_build(list(g.get('stats') or ())), st['rec']) or [None])[0]
                row = self.step_row({'act': 'essence', 'stat': sid, 'side': st['rec'].get('side'), 'p': 1.0,
                                     'uses': [st['name']], 'mod': st['rec'], 'how': 'crafted', 'sure': True})
                tools.append({'tool': row['tool'], 'icons': row['icons']})
                out = {'text': row['aim'], 'odds': row['odds']}
            elif st.get('act') == 'emotion':
                # жидкая эмоция (кусок 3): средство — эмоция, исход — её строка нижним числом, «наверняка»
                row = self.step_row(st)
                tools.append({'tool': row['tool'], 'icons': row['icons']})
                out = {'text': row['aim'], 'odds': row['odds']}
        return tools, out

    def keep_rows(self, slot, key, item, got):
        """Строки ответа «Оставить» (блок о крафте карточки слота, «Верстак») — шаги прежней грамматикой блока: «дальше» —
        первое средство, «потом» — следующие, сущность и что она даёт (у белого), «даёт» — исход сущности (у синего); у
        синего с одной строкой первым — шаг ядра Сферой усиления, у жёлтого с нераскрытым свойством — раскрытие, у жёлтого,
        оставленного по местам, — шаг ядра на свободное место, со своими исходами (keep_first: задание 30, задание 29 К3,
        задание 40 — та же функция, что у окна); дыра после шага (раздел 10, поправка 8: стат с пределом сейчас у предела, а после шага —
        ниже) — «если надеть»."""
        tools, out = self.sure_rows(got['steps'], item)
        first = self.keep_first(slot, key, item)
        tools = ([first] if first else []) + list(tools)
        rows = []
        for n, t in enumerate(tools):
            last = n == len(tools) - 1
            if n and last and out:
                rows.append({'label': tr('потом'), 'text': i18n.join(' → ', [t['tool'], out['text']]), 'odds': out['odds']})
                out = None
            else:
                rows.append({'label': tr('дальше') if not n else tr('потом'), 'text': t['tool']})
            rows += [dict({'label': '', 'text': x['text'], 'odds': x['odds']}, **({'mut': True} if x.get('mut') else {}),
                          **({'icons': x['icons']} if x.get('icons') else {}))
                     for x in t.get('lines') or ()]
        if out:
            rows.append({'label': tr('даёт'), 'text': out['text'], 'odds': out['odds']})
        caps = self.totals()[1]
        for sid, was, then, loss in self.holes(key, got['after']) if got.get('after') is not None else ():
            if caps.get(sid) is not None and was >= caps[sid]:
                rows.append({'label': tr('если надеть'), 'text': self.short_words((sid, was, then, loss, caps[sid]))})
                break
        return rows

    def answer(self, slot, key, item, verdict=None, unwearable=False, gone=()):
        """Ответ о крафте (окно и «На столе») — из ядра: {kind — next | hole | yes | no | keep | done | stop | short, tag,
        answer, why, step, rows}; short — предмет или надетое, с которым он равен, из простой копии: мест не видно, ответа по
        ней нет (unseen). Надетый — героем после средств «Нужд»: первым — средство «Нужд» на нём; без своего
        шага в слоте «Менять» — что искать. Не надетый, чья шапка окна не «ЛУЧШЕ», — ответ на вопрос игрока «оставить или
        продать» (задание 14, А: hold keep | sell). unwearable — строка руки «нельзя» (hands: в эту руку предмет не встанет
        при том, что в другой, — щит при двуручном): надеть нельзя, вопрос тот же — оставить или продать (задание 16,
        дополнение 1); мерка — прежняя. gone — места, чьи вещи уйдут вместе с предметом (строка руки swap: вторая рука
        при двуручном): мерка — против ПАРЫ, как шапка окна (поправка 5 ведущей). None — сказать нечего."""
        if gone and not self.gone:
            return self.for_gone(gone).answer(slot, key, item, verdict, unwearable)
        if not item or item.get('rarity') not in ('normal', 'magic', 'rare') or not self.held(slot, item):
            return None
        thing, short = craftplan.copied_item(self.cat, item), itemcopy.short(item)
        if thing is None and not short:
            return None
        worn = (self.worn.get(key) or {}).get('item')
        is_worn = worn is not None and herostats.signature(worn) == herostats.signature(item)
        hold = self.asks_hold(is_worn, verdict) or (bool(unwearable) and not is_worn)
        # пустое гнездо слота с несколькими местами (самоцветы, кусок 3) — мерка «пустое место», не «мерить не с чем»
        if hold and worn is None and key not in (self.slot_places.get(slot) or ()):
            # задание 23: надеть нельзя (правило рук), а в слоте ничего нет — мерить «оставить» не с чем (keep_word): ответа
            # нет; окно сравнения говорит «НЕ НАДЕТЬ» и правило рук
            return None
        if item.get('corrupted'):
            if hold:
                return self.sell('stop', tr('осквернён — изменить нельзя'))
            return {'kind': 'stop', 'tag': tr('Крафт'), 'answer': tr('Не меняется'), 'why': tr('осквернён — изменить нельзя')}
        if self.nothing_sought(slot):
            if hold:
                return self.sell('keep', tr('на этом слоте ничего не ищем'))
            return {'kind': 'keep', 'tag': tr('Крафт'), 'answer': tr('Не вкладывать'),
                    'why': tr('на этом слоте ничего не ищем')}
        if short:
            return {'kind': 'short', 'tag': tr('Крафт'), 'answer': tr('Нужна подробная копия'), 'why': unseen()}
        if hold:
            # задание 23: «Оставить / Продать» — та же мера, что у слова окна сравнения (keep_word): улучшение против
            # улучшения; задание 24: шанс синих сфер — «Попробовать N%» (hold_word — одна функция с окном)
            h = self.hold_word(slot, key, item)
            if h['kind'] == 'keep':
                return self.keep_answer('next', i18n.join(' · ', [h['why'], h['by']]) if h.get('by') else h['why'],
                                        self.keep_rows(slot, key, item, h['got']) if not h.get('ripe') else [])
            if h['kind'] == 'try':
                return self.try_answer(item, h)
            if h['got'].get('unseen'):
                return {'kind': 'short', 'tag': tr('Крафт'), 'answer': tr('Нужна подробная копия'), 'why': unseen(worn=True)}
            return self.sell('no', h['why'])
        # надетый предмет, которому «Нужды» назначили надёжное средство. Задание 6 (слова автора 16.12: «100% вариант, который
        # не сгорит после шага с вероятностью, лучше применить в конце»): средство, что меняет свойства (сущность), — первым
        # шагом, теми же словами; шаг с гнездом (руна в гнездо, Сфера астромантии + руна, руна на место руны) раньше шага
        # ядра не стоит — он «потом» после всех его строк; первым он — только когда ядро шага не называет (как было)
        pre = self.worn_pre(key, item)
        first = next((x for x in pre if x.get('act') != 'rune'), None)
        sock = next((x for x in pre if x.get('act') == 'rune'), None)
        sig = herostats.signature(item) if is_worn else None
        if first is not None:
            return self.weighed(slot, key, item, sig, first, sock, None, None)
        got, a, own = self._reply(slot, key, item, verdict, thing, worn, is_worn)
        if not is_worn:
            return got
        if sock is None:
            # руна роста — по прежним условиям (grow_step: К2, К3, find_sure, место без средств «Нужд»): «потом» после шага
            # ядра, первым — вместо «Готово на сейчас» / «Пока нечем»; «на замену» и «Не вкладывать» её не называют (К3)
            sock = self.grow_step(key, item, a)
            if sock is not None and not own and a['kind'] not in ('done', 'wait'):
                sock = None
        return self.weighed(slot, key, item, sig, None, sock, got, a if own else None)

    def weighed(self, slot, key, item, sig, first, sock, got, a):
        """Ответ надетому, который держит порог ответа F2 о ресурсе (invest.Measure). first — шаг не ядра первым, без него got —
        ответ _reply (a — ответ ядра, когда в got его шаг, иначе None); sock — шаг с гнездом. Шаг, что своего не стоит, уступает
        гнезду, а оно — лучшему из того, что падает сейчас; не стоит ничего — называют самое сильное и почему его мало (small), а
        вещи, которую любая новая база лучше, — «на замену». «Готово» и «Пока нечем» — тоже только когда вложить нечего. Рядом с
        годным шагом малое гнездо не называют."""
        say, own = (got or {}).get('kind'), a is not None
        row = self.step_row(first) if first is not None else got['step'] if own else None
        # белая вещь: одной Сферой превращения не кончают — судят её вместе с сущностью, которую ядро зовёт «потом»
        then = (a['step'].get('then') or {}).get('tool') if own and a['step'].get('act') == 'transmute' else None
        small = self.ask_measure('small', key, *row['uses'], then=then and then[0]) if row else None
        weak = self.ask_measure('small', key, *self.step_row(sock)['uses']) if sock is not None else None
        if row and not small:
            sock = None if weak else sock
        elif sock is not None and not weak:
            first, sock, small = sock, None, None
        else:
            # белой вещи без шага ядра («Не вкладывать» без причины) — тоже: лучшее или почему его мало
            best = self.ask_measure('best', key) if row or say in ('done', 'wait', 'no') else None
            if best and (row or sock is not None or best[1] is None or say == 'no'):
                first, small = best
            elif not row and sock is not None and say != 'keep':
                first, small = sock, weak
            sock = None
            rep = self.give_way(slot, None if self.find_sure(slot) else 1.0) if small and key in self.orb_off() else None
            if rep is not None:
                self._order[key] = (sig, None, None)
                return rep
        self._order[key] = (sig, first, sock)
        if first is not None:
            return dict(self.pre_answer(slot, item, first, then=sock), small=small)
        if own and sock is not None:
            got['rows'] = list(got.get('rows') or []) + self.then_rows(item, sock)
        return dict(got, small=small) if own else got

    def give_way(self, slot, p):
        """«На замену» вместо шага надетого (p — replace_answer). К4: «наверняка» говорит только «Поиск» — его строкой «искать»;
        строки нет — «наверняка» строкой факта. None — опоры нет ни у того, ни у другого."""
        rep = self.replace_answer(slot, p)
        return self.replace_answer(slot, 1.0) if rep is None and self.find_sure(slot) else rep

    def ask_measure(self, what, *args, **more):
        """Спросить меру ответа F2 о ресурсе (invest.Measure: small, best). Меры нет или не посчиталось — None: совет прежний."""
        if self.weigh is None:
            return None
        try:
            if self._measure is None:
                self._measure = self.weigh(self) or False
            return getattr(self._measure, what)(*args, **more) if self._measure else None
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError) as e:
            i18n.say(tr('Ресурс не посчитан: %s') % e, flush=True)
            return None

    def going(self, key):
        """Говорит ли окно надетому места key «на замену»: вложенное уйдёт вместе с ним."""
        item, slot = (self.worn.get(key) or {}).get('item'), self.slot_of_key(key)
        return bool(item and slot and (self.answer(slot, key, item, 'worn') or {}).get('replace'))

    def calls(self, key):
        """Что зовёт окно надетому места key: средства его шагов по порядку, английскими названиями ([первый, «потом»])."""
        item, slot = (self.worn.get(key) or {}).get('item'), self.slot_of_key(key)
        a = self.answer(slot, key, item, 'worn') if item and slot else None
        first = list(((a or {}).get('step') or {}).get('uses') or ())
        then = (self.worn_order(slot, key, item) or (None, None))[1] if first else None
        return [x for x in (first, list(self.step_row(then)['uses']) if then else None) if x]

    def _reply(self, slot, key, item, verdict, thing, worn, is_worn):
        """Ответ о крафте без шага не ядра (answer: средства «Нужд» и руна роста — там): (ответ или None, ответ ядра a или
        None, own — ответ и есть шаг ядра «Дальше: средство»)."""
        if is_worn:
            self.row_of(slot)       # строка слота: её счёт решает и «на замену» вместо редкого шага (self._replace)
        if is_worn and self.need_slots().get(slot):
            # «Нужды» отдали слот новому предмету: «на замену» — со строкой «Поиска» (задание 33, А); «Поиск» говорит
            # «ничего» — опоры нет: ответ тот, что был бы без него
            rep = self.replace_answer(slot, None)
            if rep is not None:
                return rep, None, False
        a = (self.worn_core(key).answer(slot, key, self.world_item(key, item)) if is_worn
             else self.core.answer(slot, key, item))
        if a is None:
            return None, None, False
        kind = a['kind']
        if kind == 'change':
            return self.replace_answer(slot, 1.0), a, False
        if is_worn and kind == 'next' and slot in self._replace:
            rep = self.give_way(slot, self._replace[slot])
            if rep is not None:
                return rep, a, False
        seek = self.seek_row(slot) if is_worn else None
        if kind in ('keep', 'no'):
            return self.with_seek({'kind': kind, 'tag': tr('Крафт'), 'answer': tr('Не вкладывать'),
                                   'why': self.reason(slot, key, item, a)}, seek), a, False
        if verdict in ('better', 'same', 'worse') and key in self._floored:      # ответ окна решал и порог автора
            verdict = self.core.versus(slot, key, item, worn)
        h = self.hole(key, item) if not is_worn and verdict == 'better' else None
        if kind in ('done', 'wait'):
            if h:
                return self.hole_answer(h, key, item), a, False
            if kind == 'wait':
                return self.with_seek({'kind': 'wait', 'tag': tr('Крафт'), 'answer': tr('Пока нечем'),
                                       'why': self.wait_words(a)}, seek), a, False
            mine = (self.world_item(key, item), self.worn_core(key)) if is_worn else (item, self.core)
            return self.with_seek({'kind': 'done', 'tag': tr('Крафт'), 'answer': tr('Готово на сейчас'),
                                   'why': self.done_words(a, slot, key, *mine)}, seek), a, False
        h = h or (None if is_worn else self.path_hole(key, a))
        s = a['step']
        row = self.step_row(s)
        # исходы по одному стату (задание 20) — тем ядром и на том предмете, что посчитали шаг
        core, used = (self.worn_core(key), self.world_item(key, item)) if is_worn else (self.core, item)
        ctx = self.then_ctx(slot, key, item, s, core, used)
        nxt = ctx[0] if ctx else None
        if s['act'] == 'regal' and slot in self.slot_places:
            row = dict(row, aim=self.regal_aim(nxt))
        lines = self.stat_lines(s, slot, key, used, core)
        then_lines = ([x for x in self.stat_lines(nxt, slot, key, ctx[2], ctx[1]) if x['top']]
                      if nxt and ctx[2] is not None else [])
        base = self.base_words(slot, key, item) if thing['rarity'] == 'normal' else (self.asset_words(a, item, slot) if s.get('base') else None)
        on_base = self.base_words(slot, key, item, row=True) if thing['rarity'] == 'normal' else base      # строка «на базе»
        rows = self.why_rows(row, s, base=on_base, hole=h, nxt=nxt, tool=False, lines=lines, then_lines=then_lines)
        why = i18n.join(' · ', [x for x in (row['aim'], row['odds'], base, self.hole_fact(h)) if x])
        # один словарь во всём режиме (поправка 4): шаг — «Дальше: средство», и у белой базы под «ЛУЧШЕ» (вид ответа —
        # прежний: цвет блока тот же)
        return {'kind': 'yes' if kind == 'yes' else 'next', 'tag': tr('Крафт'), 'answer': tr('Дальше: %s') % row['tool'],
                'why': why, 'step': row, 'rows': rows}, a, True

    def pre_answer(self, slot, item, s, then=None):
        """Ответ надетому шагом не ядра — средством «Нужд» на нём, руной роста (К1(38)) или лучшим по мере ответа F2 о ресурсе
        (invest.Measure; он бывает и на удачу): «Дальше: средство», «даёт … · наверняка · хуже не станет» (или цена замены),
        строки — why_rows, строка «Поиска» — последней. then — шаг с гнездом «потом» после строк средства, что меняет свойства
        (задание 6, правило 4): then_rows."""
        row = self.step_row(s)
        seek = self.seek_row(slot)
        rows = self.why_rows(row, self.pre_step(item, s), nxt=None)
        if then is not None:
            rows += self.then_rows(item, then)
        return {'kind': 'next', 'tag': tr('Крафт'), 'answer': tr('Дальше: %s') % row['tool'],
                'why': i18n.join(' · ', [x for x in (row['aim'], row['odds'], row['price'] or (tr('хуже не станет') if s['sure'] else None))
                                         if x]), 'step': row,
                'rows': rows + ([seek] if seek else [])}

    def then_rows(self, item, s):
        """Задание 6, правило 6: шаг с гнездом s «потом» — строками ответа после строк шага, что первым: «потом» и средство
        (means: страница пишет его строкой на ингредиент со значком — icons, тот же вид, что «потом» в «Улучшении надетого»);
        под ним — что он даёт (then_gives) и «наверняка»; строки «хуже не станет» нет, у руны на место руны — цена прежними
        словами. Новых слов нет."""
        row = self.step_row(s)
        out = [{'label': tr('потом'), 'text': row['tool'], 'icons': row['icons'], 'means': True},
               {'label': '', 'text': self.then_gives(item, s, row), 'odds': odds_words(1.0)}]
        if row.get('price'):
            out.append({'label': tr('цена'), 'text': row['price']})
        return out

    def then_gives(self, item, s, row):
        """Что даёт шаг с гнездом «потом» (задание 6, правило 6): руна роста — строкой игры самой руны на этом предмете, на
        языке страницы (rune_said: после шага со свойствами число героя будет другим — «стат N → M» здесь не годится);
        средство «Нужд» — прежними словами его исхода (aim: «сопротивление холоду +14%»)."""
        if s.get('grow'):
            uses = [x for x in s.get('uses') or () if x]
            said = self.rune_said(uses[-1], item) if uses else None
            if said:
                return said
        return row['aim']

    def then_note(self, item, s):
        """Шаг с гнездом «потом» строкой «Сейчас» «Верстака» (блока окна нет): «потом · средство → что даёт · наверняка» —
        как «потом» подготовительного шага там же; у руны на место руны — и цена прежними словами."""
        row = self.step_row(s)
        return i18n.join(' · ', [tr('потом'), i18n.join(' → ', [row['tool'], self.then_gives(item, s, row)]), odds_words(1.0)] +
                         ([row['price']] if row.get('price') else []))

    def rune_said(self, name, item):
        """Строка игры руны name на предмете item, на языке страницы («50% увеличение урона от чар»): строки её записи для
        класса предмета (_rune_body) с её числами — как их пишет игра (itemstats.game_line). None — записи нет или строку не
        написать ни на языке страницы, ни по-английски."""
        body = self._rune_body(name, item) if item is not None else None
        if not body:
            return None
        vals, pos, out = list(body.get('vals') or ()), 0, []
        for key in body.get('lines') or ():
            n = len(key.split())
            got = vals[pos:pos + n]
            pos += n
            line = itemstats.game_line(self.cat, key, got, self.lang) if len(got) == n else None
            if not line:
                return None
            out.append(line)
        return i18n.join(' · ', out) if out else None

    # --- ответ словами игрока --------------------------------------------------------------------------------------------

    def short_words(self, h):
        """Нехватка словами (задание 10): «не хватит: огонь 61 из 75» — стат, сколько станет и предел."""
        cap = h[4] if len(h) > 4 else self.totals()[1].get(h[0])
        return tr('не хватит: %s %s из %s') % (self.say(h[0], True), _num(h[2]), _num(cap))

    def hole_fact(self, h):
        """Нехватка фактом при шаге: «если надеть сейчас — не хватит: огонь 53 из 75» (h — hole); после пути — «если
        надеть — не хватит: холод 74 из 75» (h — path_hole). None — нехватки нет."""
        if not h:
            return None
        return (tr('если надеть — %s') if len(h) > 4 else tr('если надеть сейчас — %s')) % self.short_words(h)

    def base_worst(self, s):
        """Строка исхода шага на «На столе»: у верного — «хуже не станет», у Сферы царей — «случайное свойство займёт
        место». Что делать при неудаче, карточка не говорит. None — строки нет."""
        if s.get('sure') and s['act'] != 'regal':
            return tr('хуже не станет')
        if s['act'] == 'regal':
            return tr('случайное свойство займёт место')
        return None

    def mod_tier(self, item, m):
        """Тир свойства на предмете, как его пишет игра (T1 — лучший): по диапазонам чисел копии (craftplan._tier), иначе
        по «(Уровень: N)». None — не узнать."""
        fam = (self.cat.get('mods') or {}).get(m.get('fam')) if m.get('fam') else None
        got = craftplan._tier(fam, m, item.get('tags')) if fam else None
        return (got or {}).get('tier') or m.get('tier')

    def row_of(self, slot):
        """Строка слота — та же, из которой страница строит «Улучшение надетого» и «Поиск экипировки» (holder — из строк
        слотов «Игры»). None — слота в билде нет."""
        if slot not in self._rows:
            s = next((x for x in self.at.get('slots') or [] if x.get('id') == slot), None)
            self._rows[slot] = self.slot_row(s, self.holders.get(slot)) if s else None
        return self._rows[slot]

    def _fact_words(self, f):
        """Факт строки слота словами — для «искать» окна (прежние слова строки «Слотов»; страница «Поиск экипировки» пишет
        сравнение баз с обеими сторонами — index.html: fact)."""
        k = f.get('kind')
        if k == 'base':
            if f.get('mixed'):
                return f.get('kindText')        # составы защит разные: близость к плановому, без чисел (поправка 2)
            if f.get('ok'):
                # сравнение называет обе стороны — те же слова, что у строки «Поиска экипировки» (задание 18, дополнение 2)
                name = f.get('say') or self.game.low(f['name'])
                if f.get('words'):
                    return tr('{0} базы {1} надетого').format(name, f['words'])
                return tr('{0} базы {1}').format(name, _num(f['new'])) if f.get('new') else name
            return None
        if k in ('need', 'sure') and f.get('how') == 'essence':
            return i18n.join(' · ', [i18n.join(' → ', [f['tool'], i18n.join(' ', [f.get('say') or self.game.low(f['name']), f['range']])]),
                                     tr('наверняка')])
        if k in ('holds', 'grow', 'own'):
            return f.get('text')
        return (f.get('short') if k == 'need' else None) or f.get('aim')

    def _plus(self, f, sid):
        unit = (self.table.get(sid) or {}).get('unit') or ''
        return ('+%s%s' % (f['lo'], unit)) if f['lo'] == f['hi'] else ('+%s–%s%s' % (f['lo'], f['hi'], unit))

    def table_card(self, item, rows, view_rows=None, found=None, own=None):
        """Блок «Верстак» (был «На столе»): последний скопированный предмет — в слоте, где он надет, иначе где ответ — шаг,
        иначе в первом (задание 31: у найденного предмета — строка окна; found — её ответ: тогда step нет, а pick, later,
        next — от шагов ответа, found_card). {name, base, rarity, ilvl, at, slot, slotName, worn, icon, verdict, cells, answer, found, step — {tool, aim,
        odds, icons, omens, later, become, keep, pick, worst, hole, price, order, notes}, next, nextIcons}. Задание 35:
        у надетого own — ответ окна о нём (тот же объект): тогда step нет, pick — шага блока, next — путь после «потом»."""
        if not item or not rows:
            return None
        thing = craftplan.copied_item(self.cat, item)
        pick = None
        for r in rows:
            w = (self.worn.get(self.row_key(r)) or {}).get('item')
            if w is not None and herostats.signature(w) == herostats.signature(item):
                pick = r
                break
        if pick is None and thing and not thing.get('corrupted'):
            pick = next((r for r in rows if self.held(r['slot'], item) and
                         (self.core.answer(r['slot'], self.row_key(r), item) or {}).get('kind') in ('next', 'yes')), None)
        pick = pick or rows[0]
        hand = pick.get('hand') or {}
        if hand.get('state') == 'swap' and hand.get('gone') and not self.gone:
            # двуручное в основную — вещь второй руки уйдёт: карточка меряет против пары, как шапка окна (поправка 5)
            return self.for_gone([self.keys.get(hand['gone']) or herostats.worn_key(hand['gone'])]).table_card(item, [pick], view_rows,
                                                                                                                found, own)
        slot = pick['slot']
        key = self.row_key(pick)
        worn = (self.worn.get(key) or {}).get('item')
        is_worn = worn is not None and herostats.signature(worn) == herostats.signature(item)
        d = self.for_found(slot, key, item, pick.get('base'), pick.get('verdict'))
        if d is not self:
            return d.table_card(item, [pick], view_rows, found, own)        # мера окна — и у «Верстака» найденного предмета
        name, base = gamedata.item_words(self.cat, item)
        out = {'name': name, 'base': base, 'rarity': item.get('rarity'), 'ilvl': item.get('ilvl'),
               'at': item.get('at'), 'slot': slot, 'slotName': self.place_name(slot, key), 'worn': is_worn,
               'icon': gamedata.item_icon(self.cat, item, self.icons), **({'jewel': True} if slot in self.slot_places else {})}
        no = hand.get('state') == 'no'
        # в эту руку не встанет (правило рук): как в окне — сравнения нет, «НЕ НАДЕТЬ» и почему (поправка 4 ведущей); у
        # строки swap — против пары (что уходит — gone)
        # гнездо самоцвета (слот с несколькими местами): ответ сравнения — строки окна (пустое гнездо лучше только самоцвет
        # со статом списка — server._jewel_rows), не «пустой слот — лучше»
        many = slot in self.slot_places and pick.get('verdict') in ('better', 'same', 'worse', 'worn')
        verdict = pick['verdict'] if many else 'unknown' if no else 'worn' if is_worn else 'better' if worn is None and not self.gone else (
            self.core.versus(slot, key, item, worn) if self.gauge else
            (herostats.compare(self.cat, self.at, slot, key, item, self.worn, self.extra, self.ilvl, self.lang,
                               hero=self.hero, limits=self.at.get('limits'), prep=self.prep,
                               **({'gone': list(self.gone)} if self.gone else {})) or {}).get('verdict'))
        out['verdict'] = verdict
        if hand.get('state') in ('no', 'swap'):
            out['hand'] = {'state': hand['state'], 'why': hand.get('why'), 'line': hand.get('line')}
        core = self.worn_core(key) if is_worn else self.core
        item_c = self.world_item(key, item) if is_worn else item
        a = core.answer(slot, key, item_c) if thing and self.held(slot, item) else None
        # строка руки «нельзя» (щит при двуручном) — как в окне: «оставить или продать»
        said = (self.answer(slot, key, item, verdict, unwearable=True) if no
                else self.answer(slot, key, item, verdict))
        # задание 6: шаг блока — тот же первый шаг, что у окна (worn_order): шаг не ядра (средство «Нужд»; шаг с гнездом,
        # когда ядро шага не называет) — с остальными средствами «Нужд» места в «дальше», кроме шага «потом» (он — строкой
        # ответа); первым шаг ядра — его клетки, «Что брать из трёх» и путь, как у предмета без средств «Нужд»
        order = self.worn_order(slot, key, item) if is_worn else None
        if order is None:
            pre = self.worn_pre(key, item) if is_worn else []
            sock = None
        else:
            first, sock = order
            # «дальше» — только то, что стоит своего (weighed)
            pre = [first] + [x for x in self.worn_pre(key, item) if x is not first and x is not sock and
                             not self.ask_measure('small', key, *self.step_row(x)['uses'])] if first is not None else []
        # клетки — предмет как есть: средство «Нужд» на нём ещё не сделано (оно — шаг «Сейчас»)
        out['cells'] = self.cells(self.core.answer(slot, key, item) if pre and a else a, item if pre else item_c)
        out['answer'] = said
        if own is not None and is_worn:
            # задание 35 (договор данных, раздел 3): надетый — блок окна надетого (тот же объект, что у окна: kind, tool,
            # lines, text, textIcons); «Сейчас» у него нет — это шаг блока
            out['own'] = own
        if found is not None and not is_worn:
            # задание 31 (договор данных «Верстака», бриф, раздел 2в): найденный предмет — ответ окна (row.answer строки,
            # что выбрало окно, той же функцией) и данные от его шагов (found_card); шага «Сейчас» (step) у него нет
            out['found'] = found
            if thing and not thing.get('corrupted'):
                self.found_card(out, slot, key, item, found)
            return out
        if not thing or thing.get('corrupted') or not a:
            return out
        if pre:
            s = pre[0]
            row = self.step_row(s, bare=True)
            seek = self.seek_row(slot)
            row.update(omens=[], worst=None if row['price'] or not s['sure'] else tr('хуже не станет'), order=self.order_note(s, thing),
                       keep=False, become=self.become(slot, key, s, thing, item) if s['act'] == 'essence' else None,
                       later=self.later_words(self.pre_step(item, s)),
                       notes=([self.then_note(item, sock)] if sock is not None else []) +
                       ([i18n.join(' · ', [seek['label'], seek['text']] + ([seek['odds']] if seek.get('odds') else []))]
                        if seek else []))
            if 'own' not in out:
                out['step'] = row
            out['next'] = [self.tool(x) for x in pre[1:]][:3]
            out['nextIcons'] = self.next_icons(pre[1:3])
            return out
        s = a.get('step')
        # «Попробовать N%» (задание 24): средства и строки шанса — в самом ответе; шаг ядра (старшей сферой, со своим
        # шансом) рядом не называется — у одной карточки один шанс
        if not s or (out['answer'] or {}).get('kind') in ('keep', 'no', 'stop', 'done', 'hole') or (out['answer'] or {}).get('hold') == 'try':
            return out
        row = self.step_row(s, bare=True)
        # исходы шага — по одному стату со своим шансом, как в окне и «Улучшении надетого» (поправка ведущей 2): lines —
        # [{text, odds, top}], первая — «поймать …»; клетки шести мест берут прежние aim / odds шага
        lines = self.stat_lines(s, slot, key, item_c, core)
        own = self.own_of(s, lines)
        # дыра: у предмета лучше надетого — как есть; у любого — после верных шагов пути (раздел 10, поправка 8)
        h = None if is_worn else (self.hole(key, item) if verdict == 'better' else None) or self.path_hole(key, a)
        rec = s.get('rec')
        nxt = s.get('then') or (core.path(slot, key, item_c, s, 1) or [None])[0] if s['act'] in ('regal', 'transmute', 'clear') else None
        then = self.step_row(nxt) if nxt else None
        if s['act'] == 'regal' and slot in self.slot_places:
            row['aim'] = row['cell'] = self.regal_aim(nxt)
        row.update(omens=self.omens(s), worst=self.base_worst(s), order=self.order_note(s, thing),
                   notes=([i18n.join(' · ', [tr('потом'), i18n.join(' → ', [then['tool'], then['aim']])] + ([then['odds']] if then['odds'] else []))]
                          if then else []) + ([self.then_note(item, sock)] if sock is not None else []),
                   become=self.become(slot, key, dict(s, mod=rec, stat=(s['aim'][0][1]['stats'] or [None])[0]), thing, item)
                   if rec else None,
                   keep=s['act'] in ('augment', 'essence', 'regal', 'exalt', 'bone'), hole=self.hole_fact(h),
                   lower=self.lower_rows(s), later=self.later_words(s, own),
                   lines=[dict(y, top=x['top']) for x, y in zip(lines, self.said_lines(lines))],
                   pick=self.pick_list(slot, key, s, item_c, core))
        later = core.path(slot, key, item_c, s, 3)
        if 'own' in out:
            # задание 35: блок окна вместо «Сейчас»; «что брать» — шага блока; «дальше» — путь ядра после «потом» блока,
            # без его повтора (у подготовительного шага первый шаг пути — сам «потом»)
            if row.get('pick'):
                out['pick'] = row['pick']
            same = lambda q: (q.get('act'), q.get('side'), (q.get('tool') or [None])[0])     # noqa: E731
            after = core.path(slot, key, item_c, s, 4)
            if nxt is not None and after and same(after[0]) == same(nxt):
                after = after[1:]
            out['next'] = [self.tool_of(x) for x in after[:3]]
            out['nextIcons'] = self.icons_of([n for x in after[:3] for n in (x.get('tool') or [])[:1]])
        else:
            out['step'] = row
            out['next'] = [self.tool_of(x) for x in later[:3]]
            out['nextIcons'] = self.icons_of([n for x in later[:3] for n in (x.get('tool') or [])[:1]])
        cells = out['cells']
        if cells and s['act'] == 'catch':
            # ловля (задание 12, пункт 2): синий предмет держит по свойству на сторону — первое свободное место каждой
            # стороны со своей целью и шансом; шаг пути за ловлей (усиление) места не получает: оно уже отмечено
            for side, words, odds in self.catch_sides(s):
                for c in cells.get(side) or ():
                    if c['kind'] == 'free':
                        c.update(kind='now', text=words, odds=odds)
                        break
        elif cells and s.get('side') in SIDES and s['act'] not in ('regal', 'transmute') and not s.get('reveal'):
            # раскрытие (задание 27) места не занимает: его место — «ждёт раскрытия»
            for c in cells[s['side']]:
                if c['kind'] == 'free':
                    c.update(kind='now', text=row['cell'] or row['aim'], odds=row['odds'])
                    break
        if cells and later and s['act'] != 'catch' and later[0].get('side') in SIDES and \
                later[0]['act'] not in ('regal', 'transmute'):
            nxt = self.step_row(later[0], bare=True)
            for c in cells[later[0]['side']]:
                if c['kind'] == 'free':
                    c.update(kind='next', text=nxt['cell'] or nxt['aim'], odds=nxt['odds'])
                    break
        return out

    def late(self):
        """Статы, которые план отменит узлом позже, а герой узел ещё не взял: нужда с низшим приоритетом (решение автора
        29.11: «Да, пока не взят… но с максимально нижним приоритетом»). {стат: {id, name}}."""
        return self.core.late

    @staticmethod
    def senior(cands):
        """Старший из сортов одного средства (сильнейший; при равенстве — старшего уровня). None — сортов нет."""
        return max(cands, key=lambda c: (c[1], c[-1])) if cands else None

    def held(self, slot, item):
        """Носит ли слот предмет такого класса: по плану или как то, что на нём надето сейчас (задание 28, А: надетое — факт
        игры, ему всегда отвечают; фокус во второй руке, когда план носит там щит). Класс ни плана, ни надетого (скипетр в
        ряду щита) — нет: ответа о крафте у этой строки нет."""
        held = self.slot_classes(slot)
        cls = self.class_of(item)
        if not held or cls in held:
            return True
        worn = (self.worn.get(self.keys.get(slot)) or {}).get('item')
        return cls is not None and worn is not None and self.class_of(worn) == cls

    def class_of(self, item):
        """Класс предмета в данных игры по его базе («Focus»); базы нет в данных — None."""
        if itemcopy.short(item):
            return item.get('cls_id')
        thing = craftplan.copied_item(self.cat, item) if item else None
        return (self.game.base_of(thing) or {}).get('class')

    @staticmethod
    def regal_aim(nxt):
        """Сфера царей у самоцвета словами (п. 6 приёмки фазы А куска 3): что наверняка — «станет жёлтым» — и зачем: под
        шаг за ней (nxt): очернение «Сохранившимся черепом» (только у жёлтого самоцвета), Сферу возвышения, жидкую эмоцию."""
        act = (nxt or {}).get('act')
        if act == 'bone':
            return tr('станет жёлтым — под череп')
        if act == 'exalt':
            return tr('станет жёлтым — под Сферу возвышения')
        if act == 'emotion':
            return tr('станет жёлтым — под эмоцию')
        return tr('станет жёлтым')

    def aim_of(self, s, cell=False, verb=True):
        """Цель шага словами: сущность — её строка, Сфера превращения — «синий предмет», Сфера царей — её итог; на удачу
        (ловля, усиление, возвышение, кость) — «поймать …» (задание 12, пункт 3; verb=False — без глагола: в окне он —
        подпись строки): типы строк верхнего класса, что могут лечь, с нижним тиром у шанса («уровень умений
        приспешников от +1», пункт 5); у ловли — цель главной стороны (catch_sides). Сторона словом — только у кости или
        возвышения без предзнаменования стороны: одно средство кладёт строку на любую сторону. cell — клетка «На
        столе»."""
        if s['act'] == 'essence':
            g = s['aim'][0][1] if s.get('aim') else {}
            sid = self.worded(self.by_build(g['stats'])[0], s.get('rec')) if g.get('stats') else None
            return craftplan._aim(self.game, {'mod': s.get('rec'), 'stat': sid})
        if s['act'] == 'transmute':
            return tr('синий предмет')
        if s['act'] == 'regal':
            return tr('жёлтый предмет со случайным свойством')
        if s['act'] == 'clear':
            return tr('снять «%s»') % s.get('remove')
        if s.get('label'):
            return s['label']
        say = (lambda w: tr('поймать %s') % w) if verb and not s.get('sure') else (lambda w: w)      # noqa: E731
        if s['act'] == 'catch' and s.get('bySide'):
            return say(self.catch_sides(s, verb=False)[0][1])
        top, tier = self.top_band(s)
        if s.get('side') not in SIDES and not cell and s['act'] != 'catch':
            # кость или возвышение без предзнаменования стороны: сторону выбирает случай — цель обеих сторон, каждая
            # своим словом
            per = {side: self.aim_kinds(s, top, side, tier) for side in SIDES}
            if all(per.values()):
                words = [(tr('префикс: %s') if side == 'P' else tr('суффикс: %s')) %
                         self.kind_text(per[side], self.band_lines(s, top, side, tier)) for side in SIDES]
                return say(tr('%s или %s') % (words[0], words[1]))
        # что важнее, говорит порядок строк (задание 12, пункт 4); место — клетка «На столе» или средство окна (пункт 3)
        return say(self.kind_text(self.aim_kinds(s, top, tier=tier), self.band_lines(s, top, tier=tier)))

    def catch_sides(self, s, verb=True):
        """Ловля на белой базе (задание 12, пункты 2–3): синий предмет держит по одному свойству на сторону — цель каждой
        стороны со своим шансом (ядро: bySide), главная первой (верхний класс и место в списке слота, при равных — больший
        шанс): [(сторона, «поймать …», шанс словами)]."""
        rows = []
        for side, x in (s.get('bySide') or {}).items():
            cls, p = x[0], x[2]
            tier = x[3] if len(x) > 3 else 0
            words = self.kind_text(self.aim_kinds(s, cls, side, tier), self.band_lines(s, cls, side, tier))
            rows.append(((cls, tier, -(p or 0.0)), side, (tr('поймать %s') % words) if verb else words, self.luck_of(s, p)))
        rows.sort(key=lambda r: r[0])
        return [(side, w, o) for _k, side, w, o in rows]

    def band_lines(self, s, cls, side=None, tier=None):
        """Все строки цели шага ступени (класс cls, место в списке слота tier; None — любое) на стороне side — те, что
        считает шанс: [(запись, исход)]."""
        return [x for x in s.get('aim') or () if x[1].get('cls') == cls and (side is None or x[0].get('side') == side)
                and (tier is None or (x[1].get('tier') or 0) == tier)]

    def low_of(self, lines, sid, key=None):
        """Нижний тир у шанса (задание 12, пункт 5): наименьшее число стата sid среди строк цели lines (того же типа key —
        (семейства, свойства), если дан) — в виде свойства игры: процент без знака, число со знаком («10%», «+1»).
        None — числа нет."""
        best = None
        for rec, _g in lines or ():
            if key is not None and (tuple(rec.get('fams') or ()), tuple(x[0] for x in rec.get('st') or ())) != key:
                continue
            r = self.game.span(rec, sid)
            if r and r[0] is not None and (best is None or r[0] < best[0]):
                best = (r[0], rec)
        if best is None:
            return None
        low, rec = best
        return ('%g%%' if self.is_pct(rec, sid) else '+%g') % low

    def quiet(self, s):
        """Предзнаменование, с которым шанс читается так же, как без него, не называют (заход 6): шаг — копией без
        него."""
        if s.get('sure') or s['act'] not in ('bone', 'exalt'):
            return s
        words = lambda p: (str(estimated(at_least(luck_words(p), s.get('atleast')), s.get('est')))     # noqa: E731
                           if p is not None else None)
        out = s
        if s.get('p0') is not None and len([t for t in s['tool'] if t]) > 1 and words(s.get('pTop')) == words(s['p0']):
            out = dict(out, tool=[s['tool'][0]], p0=None)
        if s.get('echo') and s.get('p2') is not None and words(s['p2']) == words(s.get('pTop')):
            out = dict(out, echo=None, p2=None)
        return out

    @staticmethod
    def luck_of(s, p):
        """Шанс шага на удачу словами (p — шанс строк цели): у кости с предзнаменованием владыки — «100%» (вариантами будут
        все его строки) или «шанс неизвестен» (строк больше, чем вариантов, весов у них нет); иначе — процентом, не выше
        99%, «не меньше» на стороне с владыками."""
        if s.get('unknown'):
            return tr('шанс неизвестен')
        if s.get('certain'):
            return tr('наверняка')          # одно слово для верного исхода во всём режиме (решение ведущей, 01.12)
        return estimated(at_least(luck_words(p), s.get('atleast')), s.get('est'))

    @staticmethod
    def top_band(s):
        """Верхняя ступень цели шага: (класс, место в списке слота — у плана со списками; иначе 0)."""
        by = s.get('by') or [(None, [], None)]
        return by[0][0], (by[0][3] if len(by[0]) > 3 else 0)

    def lower_rows(self, s, verb=True):
        """Строки цели ниже верхней ступени — каждая своей строкой «или» со своим шансом (исходы одного места), с нижним
        тиром; слов программы нет — что важнее, говорит порядок строк (задание 12, пункт 4). У ловли — цель другой
        стороны, без «или»: «поймать …» (verb=False — без глагола, в окне). [{text, odds}]."""
        if s['act'] == 'catch' and s.get('bySide'):
            return [{'text': w, 'odds': o} for _side, w, o in self.catch_sides(s, verb)[1:]]
        out = []
        for x in (s.get('by') or [])[1:]:
            cls, p = x[0], x[2]
            tier = x[3] if len(x) > 3 else None
            words = self.kind_text(self.aim_kinds(s, cls, tier=tier), self.band_lines(s, cls, tier=tier))
            out.append({'text': tr('или %s') % words, 'odds': self.luck_of(s, p)})
        return out

    def stat_lines(self, s, slot, key, item, core):
        """Исходы шага на удачу — один стат на строку со своим шансом (задание 20, Б): ступени по порядку (у ловли — верхняя
        ступень каждой стороны, стороны по порядку catch_sides), внутри ступени — имена, как в тексте ступени (kind_entries;
        тот же стат с двумя видами числа — одна строка: «энергетический щит от +10 или от 14%»). Шанс строки — тем же
        расчётом ядра (Core.detail на core и item — те, что посчитали шаг) над строками цели, что дают это имя; имя одно на
        ступень — шанс ступени. У кости сумма строк ступени больше шанса ступени (вариантов три) — так и есть, суммы нет.
        [{text — без глагола, odds, p, top — строка верхней ступени (у ловли — главной стороны), word — first («поймать»),
        or («или») или bare (вторая сторона ловли — без слова, как lower_rows), own — у первой строки, когда имён в верхней
        ступени несколько: шаг ядра над её строками цели (его later, p0, p2 — числа «позже» и предзнаменований о той же
        цели, что первая строка; поправка ведущей 1)}]; [] — шаг верный или без ступеней."""
        if s.get('sure') or not s.get('aim') or not s.get('by'):
            return []
        keyed = lambda rec: (tuple(rec.get('fams') or ()), tuple(x[0] for x in rec.get('st') or ()))       # noqa: E731
        if s['act'] == 'catch' and s.get('bySide'):
            order = sorted(((x[0], x[3] if len(x) > 3 else 0, -(x[2] or 0.0)), side) for side, x in s['bySide'].items())
            bands = [(side, s['bySide'][side]) for _k, side in order]
        else:
            bands = [(None, b) for b in s['by']]
        out = []
        found = [(n, side, b) + self.band_groups(s, b[0], b[3] if len(b) > 3 else 0, side) for n, (side, b) in enumerate(bands)]
        # поправка 2 ведущей (кусок 3): одна строка стата — одно число. Строка одного текста (имя и порог) в нескольких
        # ступенях (двойка свойств: «энергетический щит от 5%» — и в ступени урона приспешников, и в своей) — одной строкой
        # на месте верхней; шанс — расчётом ядра над её строками цели из всех ступеней (одной ступенью: шанс, что выпадет
        # любая из них); вторая часть двойки не называется. Тот же стат с другим порогом («сопротивление всем стихиям от 6%»
        # и ниже «от 3%») — другое утверждение, строки остаются. Стороны ловли (bySide) — свои строки
        said = lambda nm, lo: str(either_words(*self.one_name(nm, lo)))       # noqa: E731
        many = {}
        if not (s['act'] == 'catch' and s.get('bySide')):
            for _n, _side, _b, lines, groups in found:
                for nm, lo, want in groups:
                    many.setdefault(said(nm, lo), []).append((lines, nm, lo, want))
        done = set()
        for n, side, b, lines, groups in found:
            cls, p, tier = b[0], b[2], (b[3] if len(b) > 3 else 0)
            for k, (nm, lo, want) in enumerate(groups):
                q, own = p, None
                text = said(nm, lo)
                same = many.get(text) or []
                if text in done:
                    continue
                if len(same) > 1 and all(None not in w for _l, _nm, _lo, w in same):
                    done.add(text)
                    s2 = {x: y for x, y in s.items() if x not in ('by', 'pTop', 'p0', 'p2', 'bySide', 'simpler', 'later')}
                    s2['aim'] = [(r, dict(g, cls=cls, tier=tier)) for ls, _nm, _lo, w in same for r, g in ls if keyed(r) in w]
                    core.detail(s2, slot, key, item)
                    q = s2['by'][0][2] if s2.get('by') else 0.0
                    own = s2 if not out else None
                    nm = [x for _l, n2, _lo, _w in same for x in n2]
                    lo = [y for _l, _nm, l2, _w in same for y in l2]
                elif len(groups) > 1 and None not in want:
                    s2 = {x: y for x, y in s.items() if x not in ('by', 'pTop', 'p0', 'p2', 'bySide', 'simpler', 'later')}
                    s2['aim'] = [x for x in lines if keyed(x[0]) in want]
                    core.detail(s2, slot, key, item)
                    q = s2['by'][0][2] if s2.get('by') else 0.0
                    own = s2 if not out else None
                word = 'first' if not out else 'bare' if side is not None and k == 0 else 'or'
                out.append({'text': either_words(*self.one_name(nm, lo)), 'odds': self.luck_of(s, q), 'p': q, 'top': n == 0,
                            'word': word, 'own': own, 'band': (cls, tier)})
        return self.with_lords(s, slot, key, item, core, out)

    def with_lords(self, s, slot, key, item, core, out):
        """Исходы шага кости и раскрытия со строками владык, которые мера ценит (задание 28, Б; valued_lords): строка — на своём
        месте по важности (ступень — класс и место в списке слота), при равной — после строк с известным шансом; имя — вида
        строки (kind_label: гибрид — обоими статами, «сопротивление огню и хаосу», поправка ведущей), число — нижнее у стата,
        что ценит мера; строки одного имени — одна, с меньшим числом; шанс — «шанс неизвестен» (весов у свойств владык нет),
        общий шанс шага — прежний. Строка не приглушена, когда она не ниже верхней ступени шага. Первая строка — «поймать»,
        остальные — «или»."""
        lords = [(m, g) for m, g in self.valued_lords(s, slot, key, item, core)
                 if not any(m is r for r, _g in s.get('aim') or ())]
        if not lords or not out or s['act'] == 'catch':
            return out
        page = core.parts(item)[1]
        top = out[0]['band']
        bands = {}
        for m, g in lords:
            bands.setdefault(core.band(g), []).append((m, g))
        for band in sorted(bands):
            names = {}
            for m, g in bands[band]:
                name = self.kind_label(slot, page, m)
                if name is None:
                    continue
                low = self.low_of([(m, g)], self.worded(core.by_slot(slot, g['stats'])[0], m)) if g.get('stats') else None
                k = str(name)
                if k not in names:
                    names[k] = [name, low]
                elif low is not None and (names[k][1] is None or float(str(low).strip('+%')) < float(str(names[k][1]).strip('+%'))):
                    names[k][1] = low
            rows = [{'text': either_words([name], [low]), 'odds': tr('шанс неизвестен'), 'p': None, 'top': band <= top,
                     'word': 'or', 'own': None, 'band': band, 'lord': True} for name, low in names.values()]
            at = next((i for i, x in enumerate(out) if x['band'] > band), len(out))
            out[at:at] = rows
        for i, x in enumerate(out):
            x['word'] = 'first' if i == 0 else 'or'
        return out

    @staticmethod
    def own_of(s, lines):
        """Шаг о той же цели, что первая строка исходов с известным шансом (stat_lines; строка владыки — без шанса, задание
        28): её own — или сам шаг (имя верхней ступени одно)."""
        first = next((x for x in lines or () if not x.get('lord')), None)
        return (first.get('own') if first else None) or s

    def band_groups(self, s, cls, tier, side=None):
        """Имена ступени для строк по одному стату: (строки цели ступени, [(названия, тиры, ключи строк цели имени)]) — в
        порядке строк. Ступень одной стороны (у ловли — side) — имена, как в тексте ступени (kind_entries; соседние записи
        одного имени — одна строка). Шаг без предзнаменования стороны, ступень на обеих сторонах (ответ ведущей 1, 03.12):
        имена — по стороне, как их называет текст стороны («сопротивление всем стихиям» — своим именем); одно имя на обеих
        сторонах — одна строка, шанс — по строкам цели обеих сторон вместе; порядок — по важности (order_key лучшей
        строки цели имени), а не «сначала префикс»."""
        keyed = lambda rec: (tuple(rec.get('fams') or ()), tuple(x[0] for x in rec.get('st') or ()))       # noqa: E731
        lines = self.band_lines(s, cls, side, tier)
        both = side is None and s.get('side') not in SIDES and len({r.get('side') for r, _g in lines}) > 1
        entries = []            # (название, тир, ключи строк цели, ранг)
        for sd in (SIDES if both else (side,)):
            kinds = self.aim_kinds(s, cls, sd, tier)
            own = self.band_lines(s, cls, sd, tier) if both else lines
            if not kinds:
                continue
            names, lows, src = self.kind_entries(kinds, own)
            keys = [keyed(rec) if rec is not None else None for rec, _st in kinds]
            for x, lo, sr in zip(names, lows, src):
                want = {keys[i] for i in sr}
                rank = min((self.core.order_key(g) for r, g in own if keyed(r) in want), default=(True, 9, ())) if both else 0
                entries.append((x, lo, want, rank))
        if both:
            entries.sort(key=lambda e: e[3])          # устойчиво: при равной важности — порядок текста стороны
        groups = []
        for x, lo, want, _rank in entries:
            if both:
                g = next((g for g in groups if str(g[0][0]) == str(x)), None)
            else:
                g = groups[-1] if groups and str(groups[-1][0][-1]) == str(x) else None
            if g is None:
                groups.append(([x], [lo], set(want)))
            else:
                g[0].append(x)
                g[1].append(lo)
                g[2].update(want)
        return lines, groups

    @staticmethod
    def one_name(names, lows):
        """Записи одного имени (тот же стат с двух сторон или с двумя видами числа): каждый вид числа — один раз, с меньшим
        числом («энергетический щит от +10 или от 14%»). (названия, тиры)"""
        out = []
        for x, lo in zip(names, lows):
            pct = lo is not None and str(lo).endswith('%')
            k = next((i for i, (_m, w) in enumerate(out)
                      if (w is None) == (lo is None) and (w is not None and str(w).endswith('%')) == pct), None)
            if k is None:
                out.append((x, lo))
            elif lo is not None and float(str(lo).strip('+%')) < float(str(out[k][1]).strip('+%')):
                out[k] = (x, lo)
        return [x for x, _lo in out], [lo for _x, lo in out]

    @staticmethod
    def said_lines(lines):
        """Строки исходов словами страницы: первая — «поймать …», дальше — «или …» (у второй стороны ловли — без слова).
        [{text, odds}]"""
        return [{'text': tr('поймать %s') % x['text'] if x['word'] == 'first' else tr('или %s') % x['text']
                 if x['word'] == 'or' else x['text'], 'odds': x['odds']} for x in lines]

    def then_ctx(self, slot, key, item, s, core, used):
        """Шаг, ради которого подготовительный (then_step), с ядром и предметом, на которых он посчитан: s['then'] — тем же
        ядром core, что дало s, на предмете после шага (used — предмет, на котором посчитан s); иначе путь основного ядра
        на item после шага. (шаг, ядро, предмет) или None."""
        if s.get('act') not in ('regal', 'transmute', 'clear'):
            return None
        if s.get('then'):
            cur = core.after_item(used, s) if s['act'] == 'transmute' else None
            if s['act'] == 'clear':
                i = next((k for k, m in enumerate(used.get('mods') or ()) if m.get('how') == 'desecrated'), None)
                cur = without(self.cat, used, i) if i is not None else None
            return s['then'], core, cur          # cur None — шаг тот же, строк по одному стату нет
        nxt = (self.core.path(slot, key, item, s, 1) or [None])[0]
        return (nxt, self.core, self.core.after_item(item, s)) if nxt is not None else None

    def place_words(self, pl, page, slot=None):
        """Место предмета против планки словами: «дух 52% · T3 против T7 на надетом», «дух 20% против 21% на
        надетом», «…, на надетом тоже T5», «… · на надетом нет». None — у места нет стата."""
        sid = pl.get('stat')
        if not sid:
            return None
        t = pl.get('tiers') or {}
        v = t.get('v') if t.get('v') is not None else None
        by_damage = pl.get('word') and t.get('by') == 'number'
        if by_damage:           # разные свойства, что дают урон оружия: сравнивает их урон, что прибавляет каждое
            form = lambda x: '+%g' % weapondmg.whole(x)      # noqa: E731
        else:
            if pl.get('word'):
                sid, v = pl['word'], pl.get('wordV')
            form = lambda x: self._in_form(page, sid, x)      # noqa: E731
        num = i18n.beside(self.say(sid, True), form(v)) if v else self.say(sid, True)
        if not v:
            # число стата мера не считает (у строки другой вид числа: «28% увеличение максимума энергетического щита»
            # против «+21» надетого) — число строки, когда оно в ней одно (самопроверка задания 14)
            nums = re.findall(r'[+-]?\d+(?:[.,]\d+)?%?', RANGE.sub('', str(pl.get('text') or '')))
            if len(nums) == 1:
                num = i18n.beside(self.say(sid, True), nums[0])
        if slot is not None and slot in self.blind:
            return num
        if pl.get('vs') == 'absent':
            return tr('%s · на надетом нет') % num
        if t.get('by') == 'tier':
            here, there = i18n.join(' · ', [num, 'T%d' % t['tier']]), 'T%d' % t['barTier']
        else:
            here, there = num, form(t.get('barV') or 0)
        return tr('%s, на надетом тоже %s') % (here, there) if pl.get('vs') == 'same' else tr('%s против %s на надетом') % (here, there)

    def base_words(self, slot, key, item, up=False, down=False, row=False):
        """Мерка автора для белой базы (основное задание, §3): защита голой базы против надетого и отношение словами
        («энергощит голой базы 171 против 71 на надетом · в 2,4 раза выше»). None — у слота нет защиты, которую ведёт билд."""
        thing = craftplan.copied_item(self.cat, item)
        base = self.game.base_of(thing)
        if not base:
            return None
        kind = herostats.kind_of(self.cat, base.get('tags'))
        worn = (self.worn.get(key) or {}).get('item')
        fact = self.base_fact(slot, worn, item.get('cls_id'), kind, [base], base=base)
        if not fact or worn is None:
            return None
        if fact.get('mixed'):
            # составы защит разные: чисел не сравниваем — о базе говорит близость рода к плановому (поправка 2)
            if not fact.get('dir') or (up and fact['dir'] < 0) or (down and fact['dir'] > 0):
                return None
            return fact['kindRow'] if row else fact['kindText']     # row — строка «на базе»: подпись уже говорит «база»
        if up and (fact.get('new') or 0) < (fact.get('worn') or 0):
            return None                 # up — только мерка в пользу базы (зачем у «Оставить»)
        if down and (fact.get('new') or 0) >= (fact.get('worn') or 0):
            return None                 # down — только мерка против базы (причина «Продать»)
        return i18n.join(' · ', [tr('%s голой базы %s против %s на надетом') % (self.say(fact['stat'], True), fact['new'], fact['worn'])]
                         + ([fact['words']] if fact['words'] else []))

    def reason(self, slot, key, item, a):
        """Причина «Не вкладывать» / «Продать» — одна, фактом: первая потеря по важности; хуже чистой базы —
        мерка голой базы; иначе — что мешает поднять предмет выше надетого, или «хуже надетого»."""
        p = self.core.parts(item)
        page = p[1] if p else None
        for pl in a.get('losses') or ():
            if pl.get('cls'):
                return tr('%s — тир на месте не поднять') % self.place_words(pl, page, slot)
            return tr('лишнее: «%s»') % RANGE.sub('', pl['text'])
        if a.get('weak') is not None:
            # база слабее чистой базы слота, что падает сейчас: мерка той базы, что решила (задание 16, правило 5)
            return self.weak_words(slot, item, a['weak'])
        # шага, после которого ответ не «Продать», нет (поправка 1): мерка базы, если она против предмета
        return self.base_words(slot, key, item, down=True) or tr('хуже надетого')

    def weak_words(self, slot, item, weak):
        """Причина у базы слабее чистой базы слота, что падает сейчас (weak — она после своих верных шагов): у баз разных
        составов защит — близость рода к плановому словами строки «База» («база дальше от плановой: ES · по плану AR/ES»,
        поправка 6 ведущей; ближе или так же — без факта); у баз одного состава — защита голой базы против той, когда та
        выше; иначе — «слабее базы, что падает сейчас»."""
        thing = craftplan.copied_item(self.cat, item)
        base, other = self.game.base_of(thing), basepick.of_item(self.cat, weak)
        if base and other and not self.same_kinds(base.get('tags'), other.get('tags')):
            # составы защит разные — числа одной защиты не сравниваются (поправка 2): близость рода к плановому
            return self.far_words(slot, base.get('tags'), other.get('tags')) or tr('слабее базы, что падает сейчас')
        guard = self.guard_of(herostats.kind_of(self.cat, base.get('tags')), slot) if base and other else []
        if guard:
            prop = (self.table.get(guard[0]) or {}).get('prop')
            mine, theirs = (base.get('props') or {}).get(prop) or 0, (other.get('props') or {}).get(prop) or 0
            if theirs > mine:
                return tr('%s голой базы %s против %s у базы, что падает сейчас') % (self.say(guard[0], True), mine, theirs)
        return tr('слабее базы, что падает сейчас')

    def far_words(self, slot, tags_mine, tags_theirs):
        """База предмета дальше от плановой, чем та, что падает сейчас (herostats.base_near): «база дальше от плановой:
        ES · по плану AR/ES» — словами строки «База» окна (поправка 6 ведущей). Ближе, так же или плана нет — None."""
        import buildplan
        planned = self.planned_kind(slot)
        if not planned:
            return None
        if herostats.base_near(self.cat, planned, tags_mine) >= herostats.base_near(self.cat, planned, tags_theirs) - EPS:
            return None
        name = lambda kind: buildplan.kind_short(self.cat, kind, self.lang) or '—'      # noqa: E731
        return tr('база дальше от плановой: %s · по плану %s') % (name(herostats.kind_of(self.cat, tags_mine)), name(planned))

    def done_words(self, a, slot=None, key=None, item=None, core=None):
        """«Готово на сейчас» — всегда с фактом (задание 8, 3.1а, п. 4; задание 11, пункт 1): все места заняты, или факт о
        стороне со свободными местами — «на префиксах для героя ничего нет», и там, где лечь могут только свойства владык,
        а мера ни одно не ценит (часть Д задания 28, слова автора: «если есть что улучшать мы получаем подсказку, если
        нечего, то нечего»); ценит что-то из них, а шага к ним нет, — «на суффиксах для героя — только свойства владык»
        (lich_side: предмет item, как его мерило ядро core). У места, где носят только обычный предмет, факт — это правило."""
        if a.get('plain'):
            return tr('пока: %s') % a['plain']
        places = a.get('places') or {}
        free = [s for s in SIDES if any(pl.get('state') == 'free' for pl in places.get(s) or ())]
        if not free:
            return tr('все места заняты')
        # сторона, где лечь могут только свойства владык, которых мера не ценит ('blind'), — те же слова, что без них
        lich = {s: (self.lich_side(slot, key, item, s, core) if item is not None else None) for s in free}
        lich = {s: None if v == 'blind' else v for s, v in lich.items()}
        parts = []
        for what in (None, 'valued'):
            sides = [s for s in free if lich[s] == what]
            if not sides:
                continue
            where = (tr('на префиксах и суффиксах') if len(sides) == 2 else tr('на префиксах') if sides[0] == 'P'
                     else tr('на суффиксах'))
            parts.append(tr('{0} для героя ничего нет').format(where) if what is None else
                         tr('{0} для героя — только свойства владык').format(where))
        return i18n.join(' · ', parts)

    def lich_side(self, slot, key, item, side, core=None):
        """Свойства владык на свободном месте стороны side: 'blind' — лечь могут только они, и мера не ценит ни одно;
        'valued' — что-то из них мера ценит (стат списка слота); None — их там не бывает (предмет ниже их уровня, на нём
        уже есть очернённое свойство, у класса нет кости, их группы заняты)."""
        core = core or self.core
        p = core.parts(item) if item else None
        if not p:
            return None
        thing, page, st = p
        if st['desecrated'] or not core.bone_of(thing)[1]:
            return None
        level = core.ilvl_of(thing)
        seen = None
        for m in page.get('desecrated') or ():
            if m.get('side') != side or (m.get('lvl') or 0) > level or st['taken'] & set(m.get('fams') or ()):
                continue
            seen = 'blind'
            g = core.line(slot, key, item, m)
            if g and g['cls']:
                return 'valued'
        return seen

    @staticmethod
    def free_text(free):
        """Свободные места словами: («свободны 2 префикса и 1 суффикс», одно ли место)."""
        word = lambda side, n: (i18n.plural(n, 'префикс|префикса|префиксов') if side == 'P'      # noqa: E731
                                else i18n.plural(n, 'суффикс|суффикса|суффиксов'))
        sides = [s for s in SIDES if free[s]]
        if len(sides) == 2:
            return tr('свободны %d %s и %d %s') % (free['P'], word('P', free['P']), free['S'], word('S', free['S'])), False
        n = free[sides[0]]
        return (tr('свободен %d %s') if n == 1 else tr('свободны %d %s')) % (n, word(sides[0], n)), n == 1

    def wait_words(self, a):
        """«Пока нечем» (задание 10, пункт 7) — с фактом: свободные стоящие места и средство, которое начнёт падать («свободны 3
        суффикса · позже: Сфера возвышения — с зон 12-го уровня»)."""
        places = a.get('places') or {}
        lich = set(a.get('lichSides') or ())            # стороны, где ценится строка владыки (Core.liege_wait)
        free = {s: sum(1 for pl in places.get(s) or () if pl.get('state') == 'free' and (pl.get('worthy') or s in lich))
                for s in SIDES}
        text = self.free_text(free)[0] if any(free.values()) else None
        x = a.get('later')
        if x:
            later = tr('позже: {0} — {1}').format(self.game.name(x['name']), self.drop_where(x.get('drop')))
        else:
            later = tr('средство сейчас не падает')
        return i18n.join(' · ', [w for w in (text, later) if w])

    def asset_words(self, a, item, slot=None):
        """Факт о базе, на котором стоит её шаг: что на ней уже стоит сильнее надетого (место против планки) — «дух 52%
        против 21% на надетом»; у белой — мерка голой базы. None — сказать нечего."""
        p = self.core.parts(item)
        page = p[1] if p else None
        for side in SIDES:
            for pl in (a.get('places') or {}).get(side) or ():
                if pl.get('state') == 'line' and pl.get('verdict') in ('asset', 'neutral') and pl.get('stat'):
                    return self.place_words(pl, page, slot)
        return None

    def hole_answer(self, h, key, item):
        """Предмет лучше надетого, шага нет, а надеть — стату с пределом не хватит: «Не хватит: огонь 53 из 75» и чем
        закрыть наверняка (средство на надетом; иначе новый предмет слота, чья замена не откроет другой дыры)."""
        sid, a, b, _ = h
        icons = []
        cap = self.totals()[1].get(sid) or 75
        fixes = self.solve({sid: cap - b}, (key, item)).get(sid) or []
        if fixes:
            f = fixes[0]
            names = [f['orb'], f['tool']] if f.get('orb') else [f['tool']]     # задание 38: в добавляемое гнездо — со сферой
            word = tr('%s в гнездо') % i18n.join(' + ', [self.game.name(x) for x in names]) if f['what'] == 'rune' else \
                tr('{0} на место «{1}»').format(self.game.name(f['tool']), self.game.name(f['out'])) if f['what'] == 'swap' else \
                tr('%s на синий предмет') % self.game.name(f['tool'])
            left = [tr('станет %s из %s') % (b + f['lo'], cap)] if b + f['lo'] < cap else []
            cost = [x for x in [self.price_words(f.get('lost'))] if x]
            why = i18n.join(' · ', [tr('закрыть: %s') % word, self._plus(f, sid), tr('наверняка')] + cost + left)
            icons = self.icons_of(names)
        else:
            slot = self.slot_of_key(key)
            ways = [w for w in self.new_item_ways(sid, cap - b) if w['slot'] != slot]
            if ways and ways[0]['essence']:
                w = ways[0]
                tool = self.game.name(w['essence'][0])
                where = (tr('%s → %s на место «%s»') % (tool, w['base'], w['name']) if w['base']
                         else tr('%s → новый предмет: %s') % (tool, w['name']))
                why = i18n.join(' · ', [x for x in (tr('закрыть: %s') % where, self.own_words(w['ownNeed']),
                                                    self._plus(w, sid), tr('наверняка')) if x])
                icons = self.icons_of([w['essence'][0]])
            else:
                why = (tr('надёжного способа нет — закроет новый предмет: %s') % ways[0]['name'] if ways
                       else tr('надёжного способа нет'))
                why = i18n.join(' · ', [x for x in (why, self.unseen_essence([sid], key)) if x])
        return {'kind': 'hole', 'tag': tr('Набор'),
                'answer': tr('Не хватит: %s %s из %s') % (self.say(sid, True), _num(b), _num(cap)),
                'why': why, 'whyIcons': icons}

    def tool_of(self, s):
        """Чем делают шаг ядра — названиями игры, без предзнаменований («дальше: …»)."""
        if 'uses' in s:
            return self.tool(s)
        omens = self.omen_names()
        names = [x for x in s.get('tool') or () if x]
        if s['act'] in ('clear', 'catch'):
            return craftplan._tool(self.game, {'act': s['act'], 'uses': names})
        return i18n.join(' + ', [self.game.name(x) for x in ([x for x in names if x not in omens] or names)])

    def cells(self, a, item):
        """Шесть мест предмета на «На столе» — из ядра (места против планки): нужное (редкий стат слота — rare), мусор,
        «не оценено», свободно. None — мест нет (уникальный; обычный там, где только его и носят)."""
        if (a or {}).get('plain'):
            return None
        if not a or not a.get('places'):
            if (item or {}).get('rarity') != 'normal':
                return None
            # мест на сторону — у жёлтого этого класса (craftplan.room: вещи — 3, самоцвет — 2)
            p = self.core.parts(item)
            n = craftplan.room(self.cat, p[1] if p else None, 'rare')
            return {side: [{'kind': 'free'} for _ in range(n)] for side in SIDES}
        out = {}
        for side in SIDES:
            out[side] = []
            for pl in a['places'][side]:
                if pl['state'] == 'free':
                    out[side].append({'kind': 'free'})
                    continue
                kind = 'rare' if pl['kind'] == 'rare' else 'need' if pl['cls'] else pl['kind']
                out[side].append({'kind': kind, 'text': pl['text'], 'how': pl.get('how'),
                                  'stats': [pl['stat']] if pl.get('stat') else [], 'n': pl.get('n') if kind == 'rare' else None})
        return out

    def new_base(self, slot, key, item, core=None):
        """Чем новая база слота может стать лучше надетого — в мире core: {sure — чистая база после верных шагов
        лучше надетого после его, gains — ради каких статов, page, pred — условие ловли, side, base, sb, essence}. None —
        базы нет."""
        core = core or self.core
        sb = self.slot_base(slot)
        if not sb or not sb.get('base'):
            return None
        white = core.slot_white(slot, key)
        if white is None:
            return None
        worn_sure = core.sure(slot, key, item)[0] if item else None
        clean, path = core.sure(slot, key, white)
        sure = item is None or core.versus(slot, key, clean, worn_sure) == 'better'
        ids, sides = set(), set()
        if not sure and item is not None:
            ess = core.essence(slot, key, white)
            for side in SIDES:
                for rec in core.lifting(slot, key, white, side, worn_sure, ess[0] if ess else None):
                    ids.add(rec['id'])
                    sides.add(side)
        pred = (lambda m, ids=frozenset(ids): m['id'] in ids) if ids else None
        ess = next((x for x in path if x['act'] == 'essence'), None)
        gains = core.gain(slot, key, clean, worn_sure)['stats'] if sure and item is not None else []
        return {'sure': sure, 'page': sb['page'], 'pred': pred, 'side': sides.pop() if len(sides) == 1 else None,
                'base': basepick.of_item(self.cat, white) or sb['base'], 'sb': sb, 'essence': ess, 'gains': gains}

    def world_item(self, key, item):
        """Надетый предмет места key после средств «Нужд» (руна в гнездо, замена руны, сущность) — или он сам. Место,
        которое «Нужды» отдали новому предмету, — сам надетый: новый предмет — другая вещь, не он после шагов."""
        self.needs()
        if key in self._world_new:
            return item
        return (self._world or {}).get(key) or item

    def planned_item(self, key, item):
        """Что будет на месте key после средств «Нужд»: надетый после их шагов или новый предмет, которому «Нужды» отдали
        место (строка «Слотов» говорит о слоте — и о вещи, что встанет на него), — или сам надетый."""
        self.needs()
        return (self._world or {}).get(key) or item

    def worn_core(self, key):
        """Ядро ответа надетому месту key: мир после средств «Нужд» (after_core). Место, которое «Нужды» отдали новому
        предмету, — в том же мире, но на нём надетое: иначе ядро сочло бы надетым новый предмет и мерило бы шаги на нём."""
        self.needs()
        if key not in self._world_new:
            return self.after_core()
        if key not in self._core_kept:
            world = {k: v for k, v in (self._world or {}).items() if k != key}
            self._core_kept[key] = craftcore.Core(self, self._taken, world=world) if world else self.core
        return self._core_kept[key]

    def after_core(self):
        """Ядро в мире после средств «Нужд» (задание 8, раздел 10, поправка 1; основное задание, §3: «Слоты» и шаги считают
        нужды, оставшиеся после надёжных средств): им меряют строки «Слотов» и ответ надетому."""
        if self._core_after is None:
            self.needs()
            memo = self._memo.setdefault('after', {}) if self._memo is not None else None
            self._core_after = craftcore.Core(self, self._taken, memo=memo, world=self._world) if self._world else self.core
        return self._core_after

    def world_of(self, plan):
        """Надетое после надёжных средств «Нужд»: {место: предмет} — замены рун (по очереди, cur раздачи), руны в свободные
        гнёзда, сущности на синие, новые предметы «Нужд» на своих местах."""
        out = dict(plan.get('cur') or {})
        for f in (f for fixes in plan['fixes'].values() for f in fixes):
            item = out.get(f['key']) or (self.worn.get(f['key']) or {}).get('item')
            if item is not None and f['what'] == 'rune' and f.get('orb'):
                item = sockets.with_socket(self.cat, item)       # задание 38: сначала гнездо Сферой астромантии
            new = None if item is None else (self.with_rune(item, f['tool']) if f['what'] == 'rune' else
                                             self.essenced(item, f.get('rec')) if f['what'] == 'essence' else None)
            if new is not None:
                out[f['key']] = new
        self._world_new = set()
        for w in (w for ways in plan['news'].values() for w in ways):
            new = self.new_item(w)
            if new is not None and w.get('key'):
                out[w['key']] = new
                self._world_new.add(w['key'])
        return out

    def essenced(self, item, rec):
        """Предмет с сущностью rec — жёлтый (сущность на синий делает его жёлтым), строка — нижним числом ступени: каким
        его получит игрок (задание 16, правило 1 — то же, что Core.after_essence; «Нужды» пишут «станет» нижним числом).
        None — нет."""
        new = with_rec(self.cat, item, rec, 'crafted', low=True) if item is not None and rec else None
        if new is not None:
            new['rarity'] = 'rare'
        return new

    def with_rune(self, item, name):
        """Предмет с руной name в свободном гнезде. None — не вставить."""
        body = self._rune_body(name, item)
        return rune_swap(self.cat, item, None, body) if body else None

    def new_item(self, w):
        """Новый предмет «Нужд» (путь w): та же база, что надета (своё свойство — нижней границей броска), иначе база слота,
        с сущностью нужды. None — не собрать."""
        worn = (self.worn.get(w.get('key')) or {}).get('item')
        like = self.like_for_like(worn, w['slot'])[0] if worn is not None else None
        if like is None:
            sb = self.slot_base(w['slot'])
            like = self.core.white(sb['base'], self.ilvl) if sb and sb.get('base') else None
        return self.essenced(like, (w.get('essence') or (None, None, None, None))[3])

    def path_hole(self, key, a):
        """Дыра после пути (раздел 10, поправка 8; задание 4, Б): стат с пределом сейчас у предела, а после верных шагов
        предмета — ниже. (стат, было, станет, потеря, предел) или None."""
        x = (a or {}).get('sure')
        if x is None:
            return None
        caps = self.totals()[1]
        for sid, was, then, loss in self.holes(key, x):
            if caps.get(sid) is not None and was >= caps[sid]:
                return (sid, was, then, loss, caps[sid])
        return None

    def seek_row(self, slot, change=True):
        """Строка «искать» у надетого (задание 33, А) — словами и числом «Поиска» того же слота (find_of): база и первая
        строка условия («X от N», у пары — «A и B»), шанс — шапки «Поиска» («один из N найденных», не шанс сфер); база, что
        сама лучше надетого, — «любой предмет этой базы · наверняка». «Поиск» без базы (годится любая) — одно условие.
        Стоит там же, где стояла: у слота «Менять» (строка слота: group change, есть где ловить — раздел 10, поправка 4); у
        «на замену» слот уже решён — change=False. «Поиск» говорит «ничего» (nothing, none, unique) — None: строки нет."""
        row = self.row_of(slot) if slot else None
        if not slot or (change and (not row or row.get('group') != 'change' or not row.get('where'))):
            return None
        f = self.find_of(slot, row)
        if not f:
            return None
        # одноимённая база отвечает иначе — за названием то, чем эта отличается
        base = i18n.join(' · ', [f['base'], f['own']]) if f.get('own') else f.get('base')
        if f.get('state') == 'sure':
            return {'label': tr('искать'), 'text': i18n.join(' · ', [x for x in (base, tr('любой предмет этой базы')) if x]),
                    'odds': tr('наверняка')}
        if f.get('state') != 'odds':
            return None
        lines = f.get('lines') or ()
        head = next((x for x in lines if x['kind'] == 'head'), None)
        conds = [x for x in lines if x['kind'] in ('cond', 'pair', 'rest')]
        first = next((x for x in conds if x['kind'] in ('cond', 'pair')), None)
        what = (first['text'] if first['kind'] == 'cond' else tr('%s и %s') % (first['a'], first['b'])) if first else None
        if head is None or not (base or what):
            return None
        # К1(33): каждое число строки — на странице «Поиск» рядом с теми же словами
        if len(conds) == 1 and first is not None:
            words, odds = [base, what], head['odds']        # одно условие (пара): его шанс и есть шанс шапки
        elif base:
            words, odds = [base], head['odds']              # условий несколько: база и шанс шапки, без условия
        elif first is not None:
            words, odds = [what], first['odds']             # без базы, условий несколько: первое условие с его шансом
        else:
            return None
        return {'label': tr('искать'), 'text': i18n.join(' · ', [x for x in words if x]), 'odds': odds}

    def with_seek(self, ans, seek):
        """Ответ без шага и строка «искать» под ним: в окне — строками, в строке причины — через точку."""
        if not seek:
            return ans
        ans['rows'] = [{'label': '', 'text': ans['why']}, seek]
        ans['why'] = i18n.join(' · ', [ans['why'], tr('искать: %s') % seek['text']] + ([seek['odds']] if seek.get('odds') else []))
        return ans

    def kind_names(self, kinds):
        """Названия типов цели (раздел 10, поправка 6): у типов одного стата — имена статов (goal_name); тип нескольких
        статов (все стихии) — хвост своей строки игры после общего начала с головой имени стата, чей хвост тот же
        («сопротивление» + «всем стихиям»), без такой пары — строки игры с общим началом один раз. Есть строка игры из
        нескольких строк («… / …») — все строки целиком: её общее начало — слово одной её части, без потери его не вынести
        (задание 12, поправка 3)."""
        if all(len(st) == 1 for _r, st in kinds):
            return [self.goal_name(x) for x in self.by_build(list(dict.fromkeys(st[0] for _r, st in kinds)))]
        shapes = [str(self.game.shape(rec)) for rec, _st in kinds]
        if any(' / ' in x for x in shapes):
            return shapes
        tokens = [x.split(' ') for x in shapes]
        n = 0
        while all(len(t) > n + 1 for t in tokens) and len({t[n] for t in tokens}) == 1:
            n += 1
        for (_r, st), tail in ((k, x[n:]) for k, x in zip(kinds, tokens)):
            if len(st) != 1 or (self.table.get(st[0]) or {}).get('own'):
                continue
            name = str(self.game.low(self.stat_name(st[0]))).split(' ')
            if len(name) >= len(tail) and [w.lower() for w in name[len(name) - len(tail):]] == [w.lower() for w in tail]:
                head = str(self.goal_name(st[0])).split(' ')[:len(name) - len(tail)]
                return [' '.join(head + x[n:]) for x in tokens]
        return [shapes[0]] + [' '.join(x[n:]) for x in tokens[1:]]

    def goal_name(self, sid):
        """Имя стата в цели шага — того, что ловят («поймать …», в окне — под подписью «поймать» / «даёт»): стат каталога —
        со строчной, в винительном, где он другой (слой языка каталога statNamesAcc: «поймать броню», «ману», «силу»;
        задание 12, поправка 1); свой стат автора (statDefs) — как написал автор, в кавычках языка страницы, не
        склоняется («поймать «К уровню всех камней умений чар хаоса» от +1», поправка 2)."""
        if self.own(sid):
            return self.say(sid)
        return str(self.game.low((self.acc.get(sid) or [self.stat_name(sid)])[0]))

    def kind_text(self, kinds, lines=None):
        """Типы цели одной строкой: «сопротивление огню, холоду или молнии», «сопротивление огню или всем стихиям»; lines —
        строки цели, что считает шанс: у каждого типа — нижний тир (задание 12, пункт 5)."""
        if lines is None:
            return either_words(self.kind_names(kinds))
        return either_words(*self.kind_names_lows(kinds, lines))

    def stat_low(self, rec, sid):
        """(число, процентное ли) стата sid в строке rec: число того свойства строки, что идёт в стат (ids, local, слои
        модели героя — stat_owner: «N% увеличение максимума энергетического щита» — энергощит). None — числа нет."""
        st = rec.get('st') or ()
        owner = self.stat_owner()
        j = next((i for i, x in enumerate(st) if sid in owner.get(x[0], ())), None)
        if j is None or st[j][1] is None:
            return None
        fmts = [str(f) for f in rec.get('fmt') or ()]
        return st[j][1], '%' in (fmts[j] if j < len(fmts) else (fmts[0] if fmts else ''))

    def stat_groups(self, wanted, lines):
        """Цель по статам (задание 14, Г): wanted — [(стат, строки, где он ловится)] по порядку; у каждого (стат, вид
        числа) — имя стата (goal_name) и наименьшее число среди этих строк: плоская и процентная строки — две записи
        («энергетический щит от +12», «… от 15%»). (названия, тиры)"""
        order, low = [], {}
        for sid, recs in wanted:
            got = {}
            for rec in recs:
                v = self.stat_low(rec, sid)
                if v is not None and (v[1] not in got or v[0] < got[v[1]]):
                    got[v[1]] = v[0]
            for pct in sorted(got) or [None]:
                k = (sid, pct)
                if k not in low:
                    order.append(k)
                    low[k] = got.get(pct)
                elif pct is not None and (low[k] is None or got[pct] < low[k]):
                    low[k] = got[pct]
        names = [self.goal_name(sid) for sid, _p in order]
        lows = [None if low[(sid, p)] is None else ('%g%%' % low[(sid, p)]) if p else '+%g' % low[(sid, p)] for sid, p in order]
        return names, lows

    def kind_names_lows(self, kinds, lines):
        """Названия типов цели (kind_names) и нижний тир каждого (low_of): у типов одного стата — наименьшее число стата
        среди всех строк цели с ним; у типа нескольких статов — среди строк этого типа; тип, названный строкой игры с N
        («+N к броне / +N к максимуму энергетического щита»), — без нижней границы. (названия, тиры)"""
        names, lows, _src = self.kind_entries(kinds, lines)
        return names, lows

    def kind_entries(self, kinds, lines):
        """kind_names_lows и источник каждой записи — номера типов kinds, чьи строки её дают (задание 20: строка исхода
        по одному стату берёт имя из текста ступени, шанс — над строками этих типов). (названия, тиры, [{номер типа}])"""
        names = self.kind_names(kinds)
        keyed = lambda rec: (tuple(rec.get('fams') or ()), tuple(x[0] for x in rec.get('st') or ()))       # noqa: E731
        if all(len(st) == 1 for _r, st in kinds):
            sids = self.by_build(list(dict.fromkeys(st[0] for _r, st in kinds)))
            of = lambda sid: {i for i, (_r, st) in enumerate(kinds) if st[0] == sid}           # noqa: E731
            if any(r is None for r, _st in kinds):           # шаг без строк цели (проверки): по статам, как было
                return names, [self.low_of(lines, sid) for sid in sids], [of(sid) for sid in sids]
            out, lows = self.stat_groups([(sid, [r for r, _g in lines if sid in self.worded_all(_g.get('stats') or (), r)])
                                          for sid in sids], lines)
            by_name = {str(self.goal_name(sid)): sid for sid in sids}
            return out, lows, [of(by_name.get(str(x))) for x in out]
        # строка игры с «N» не печатается (задание 14, Г1): у неё — стат списка слота, который она даёт (первый по билду),
        # с нижним числом; имя без «N» (общая голова: «сопротивление всем стихиям») — как было
        out, lows, src = [], [], []
        for i, ((rec, st), name) in enumerate(zip(kinds, names)):
            if rec is not None and st and N_TOKEN.search(str(name)):
                sid = self.by_build(list(st))[0]
                recs = [r for r, _g in lines if keyed(r) == keyed(rec)] or [rec]
                n, lo = self.stat_groups([(sid, recs)], lines)
                for x, y in zip(n, lo):
                    k = next((j for j, (m, w) in enumerate(zip(out, lows)) if str(m) == str(x) and
                              (w is None) == (y is None) and (w or '').endswith('%') == (y or '').endswith('%')), None)
                    if k is None:
                        out.append(x)
                        lows.append(y)
                        src.append({i})
                    else:
                        src[k].add(i)
                        if y is not None and lows[k] is not None and float(y.strip('+%')) < float(lows[k].strip('+%')):
                            lows[k] = y
                continue
            out.append(name)
            lows.append(None if not st else self.low_of(lines, st[0], keyed(rec) if rec else None))
            src.append({i})
        # тот же стат с другим видом числа — рядом: «энергетический щит от +12 или от 15%»
        trip = list(zip(out, lows, src))
        first = {}
        for i, (n, _l, _s) in enumerate(trip):
            first.setdefault(str(n), i)
        trip.sort(key=lambda p: first[str(p[0])])
        return [p[0] for p in trip], [p[1] for p in trip], [p[2] for p in trip]

    def aim_kinds(self, s, cls, side=None, tier=None):
        """Типы строк цели шага класса cls (и места в списке слота tier; None — любого) на стороне side, которые могут лечь
        (как в «Что брать») — все, что считает шанс, по важности: [(запись, статы этапа)]; без строк цели — по статам
        класса (шаг в тестах)."""
        seen, got = set(), []
        for rec, g in sorted((x for x in s.get('aim') or () if x[1].get('cls') == cls
                              and (side is None or x[0].get('side') == side) and (tier is None or (x[1].get('tier') or 0) == tier)),
                             key=lambda x: self.core.order_key(x[1])):
            k = (tuple(rec.get('fams') or ()), tuple(x[0] for x in rec.get('st') or ()))
            if k not in seen:
                seen.add(k)
                got.append((rec, self.worded_all([x for x in g.get('stats') or () if x in self.want] or list(g.get('stats') or ()), rec)))
        if got or side is not None:
            return got
        stats = next((x[1] for x in s.get('by') or ()
                      if x[0] == cls and (tier is None or (x[3] if len(x) > 3 else 0) == tier)), [])
        return [(None, [x]) for x in stats]
