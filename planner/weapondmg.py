# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Урон оружия: сколько урона оно даёт за секунду ударов — одним числом.

Что даёт кинжал герою, по одним его свойствам не видно: «83% увеличение физического урона» на слабой базе меньше, чем 40%
на сильной, а скорость атаки множит и то и другое. Поэтому статы, что меняют само оружие (физический урон процентом и
числом, урон стихий и хаосом, скорость атаки), сравнение и «Крафт» меряют вместе: средний урон удара × атак в секунду.
Базовый урон входит в это число целиком.

Числа — из подсказки предмета: «Физический урон: 15-38», «Урон от холода: 1-3», «Атак в секунду: 1.84» (на любом языке
клиента: слой языка каталога, props). Белые числа базы — из таблицы игры (каталог: bases.json, weapon). Игра считает:

    физический урон = (база + числа) × (1 + проценты) × (1 + качество)      — каждая граница до целого
    урон стихий и хаосом = база + числа
    атак в секунду = база × (1 + проценты)

Проценты свойств и вставок складываются между собой, качество умножает (poe2wiki, Quality). Скрытое свойство базы («25%
урона базы — холодом», Нож карги) уже в белых числах каталога. Шанс критического удара и перезарядка самострела в число
не входят.

Какие виды урона считать, говорит план: те, что названы в списке статов слота (measured). Список «физический урон,
скорость атаки» — стихии на оружии в счёт не идут и остаются в «не в счёт». Список слота правит только сравнение и
«Крафт»: карточки «Игры», цели и редактор читают план как есть.

Одной строкой это число судит оружие, пока урона героя с ним не посчитать (geardmg.Meter.wields). Считают — оно внутри «Урона героя», а
таблице оружия (pobcount.Arms) отсюда идут его собственные числа (numbers).
"""
import math

import i18n
from i18n import tr

TYPES = ('phys', 'fire', 'cold', 'lightning', 'chaos')
ELEMENTS = ('fire', 'cold', 'lightning')
KEY = 'weapon'                  # запись урона оружия: у паспорта вещи, среди прибавок свойства, поле prop стата
STAT = 'weapon_damage'          # id стата «Урон оружия» на физическом уроне; с другими видами — с их словами через «_»
# строка подсказки (каталог: PROP_STRINGS) -> вид урона; elem — одна строка на все стихии разом
LINES = {'phys_damage': 'phys', 'fire_damage': 'fire', 'cold_damage': 'cold', 'lightning_damage': 'lightning',
         'chaos_damage': 'chaos', 'elem_damage': 'elem'}
SPEED_LINE, CRIT_LINE = 'attacks_per_second', 'crit_chance'
PROPS = frozenset(LINES) | {SPEED_LINE, CRIT_LINE}
WORD = {'phys': 'physical', 'fire': 'fire', 'cold': 'cold', 'lightning': 'lightning', 'chaos': 'chaos'}
PCT, SPEED = 'local_physical_damage_+%', 'local_attack_speed_+%'
BIG = 10000                     # с этого числа урон пишется коротко («148k»: brief)
# свойство игры -> что оно меняет: процент физического урона, процент скорости атаки или границу урона вида (0 — «от»)
CHANNELS = dict({PCT: ('pct',), SPEED: ('speed',)},
                **{'local_%s_added_%s_damage' % (side, w): ('flat', t, n)
                   for t, w in WORD.items() for n, side in enumerate(('minimum', 'maximum'))})

# шанс крита самого оружия: процентом и прибавкой («+8% к шансу критического удара» уникальных) — в «Урон оружия» он не входит
CRIT, CRIT_ADD = 'local_critical_strike_chance_+%', 'local_critical_strike_chance'


# --- прибавки -----------------------------------------------------------------------------------------------------

def nothing():
    """Прибавки, которых нет: {pct — процент физического урона, speed — процент скорости атаки, flat — {вид: [от, до]}}."""
    return {'pct': 0, 'speed': 0, 'flat': {}}


def take(add, gid, v):
    """Число v свойства игры gid — к прибавкам add. False — свойство урона оружия не меняет."""
    ch = CHANNELS.get(gid)
    if ch is None:
        return False
    if ch[0] == 'flat':
        add['flat'].setdefault(ch[1], [0, 0])[ch[2]] += v
    else:
        add[ch[0]] += v
    return True


def some(add):
    """Есть ли среди прибавок хоть одна."""
    return bool(add) and bool(add['pct'] or add['speed'] or any(x or y for x, y in add['flat'].values()))


def plus(a, b, sign=1):
    """Прибавки a и b вместе (sign −1 — a без b)."""
    a, b = a or nothing(), b or nothing()
    flat = {t: list(v) for t, v in a['flat'].items()}
    for t, v in b['flat'].items():
        have = flat.setdefault(t, [0, 0])
        have[0] += sign * v[0]
        have[1] += sign * v[1]
    return {'pct': a['pct'] + sign * b['pct'], 'speed': a['speed'] + sign * b['speed'], 'flat': flat}


# --- числа оружия --------------------------------------------------------------------------------------------------

def classes(cat):
    """Классы предметов, у баз которых есть урон (каталог: weapon). Пусто — данных об оружии в каталоге нет."""
    if not isinstance(cat, dict):
        return frozenset()
    got = cat.get('_weapon_classes')
    if got is None:
        got = cat['_weapon_classes'] = frozenset(b.get('class') for b in (cat.get('bases') or {}).values() if b.get('weapon'))
    return got


def white_of(base):
    """Белые числа базы из каталога: {dmg: {вид: [от, до]}, aps}; None — у базы их нет."""
    w = (base or {}).get('weapon')
    return {'dmg': {t: list(v) for t, v in w['dmg'].items()}, 'aps': w['aps']} if w and w.get('aps') else None


def printed(names, plain):
    """Числа оружия из строк подсказки: {dmg: {вид: [от, до]}, aps}; None — предмет таких строк не несёт. names — слова
    подсказки на языке клиента (слой языка каталога, props)."""
    import itemstats
    dmg, aps = {}, None
    for p in plain or ():
        cut = itemstats.cut_line(p.get('text'))
        what = names.get(cut[0].strip()) if len(cut) == 2 else None
        vals = p.get('values') or ()
        if what in LINES and vals:
            have = dmg.setdefault(LINES[what], [0, 0])
            for n in range(0, len(vals), 2):        # «Урон от стихий: 5-9, 1-30» — пары по стихиям, одной строкой
                have[0] += vals[n]
                have[1] += vals[n + 1] if n + 1 < len(vals) else vals[n]
        elif what == SPEED_LINE and vals:
            aps = vals[0]
    return {'dmg': dmg, 'aps': aps} if aps else None


def half_up(x):
    """До целого, половина — вверх: так игра пишет границы урона."""
    return int(math.floor(x + 0.5))


def count(white, add, quality=1.0):
    """Числа оружия по белой базе white и прибавкам add — как у игры; границы урона — целые."""
    out = {}
    for t in list(TYPES) + ['elem']:
        lo, hi = white['dmg'].get(t) or (0, 0)
        a, b = add['flat'].get(t) or (0, 0)
        k = (1 + add['pct'] / 100.0) * quality if t == 'phys' else 1.0
        got = [half_up(max(0.0, (lo + a) * k)), half_up(max(0.0, (hi + b) * k))]
        if got[1] > 0:
            out[t] = got
    return {'dmg': out, 'aps': white['aps'] * max(0.0, 1 + add['speed'] / 100.0)}


def numbers(base, sums, quality=1.0):
    """Собственные числа оружия базы base со свойствами sums ({код игры: сумма}), от которых зависит урон героя: {вид урона: середина
    удара, speed — атак в секунду, crit — шанс крита, код игры: число} — прочие свойства самого оружия (меткость, скорость перезарядки)
    стоят своим кодом. None — у базы чисел оружия нет."""
    white = white_of(base)
    if white is None:
        return None
    add = nothing()
    for gid, v in sums.items():
        take(add, gid, v)
    now = count(white, add, quality)
    out = {t: sum(now['dmg'].get(t) or (0, 0)) / 2.0 for t in TYPES}
    out.update(speed=now['aps'], crit=((base['weapon'].get('crit') or 0) + sums.get(CRIT_ADD, 0)) * max(0.0, 1 + sums.get(CRIT, 0) / 100.0))
    out.update({gid: v for gid, v in sums.items() if gid.startswith('local_') and number_of(gid) == gid})
    return out


def number_of(gid):
    """Какое из собственных чисел оружия (numbers) меняет его свойство игры gid."""
    ch = CHANNELS.get(gid)
    if ch is None:
        return 'crit' if gid in (CRIT, CRIT_ADD) else gid
    return {'pct': 'phys', 'speed': 'speed'}.get(ch[0]) or ch[1]


def back(have, add, quality=1.0):
    """Белые числа оружия обратным счётом: из чисел подсказки have снять прибавки add."""
    out = {}
    for t, (lo, hi) in have['dmg'].items():
        a, b = add['flat'].get(t) or (0, 0)
        if t == 'elem':         # одна строка на все стихии: снять прибавки всех
            a, b = (a + sum((add['flat'].get(e) or (0, 0))[n] for e in ELEMENTS)
                    for n, a in enumerate((a, b)))
        k = max(0.01, 1 + add['pct'] / 100.0) * quality if t == 'phys' else 1.0
        got = [max(0.0, lo / k - a), max(0.0, hi / k - b)]
        if got[1] > 0:
            out[t] = got
    return {'dmg': out, 'aps': have['aps'] / max(0.01, 1 + add['speed'] / 100.0)}


def close(a, b):
    """Одни ли это числа — с точностью до округления игры: границы урона до единицы, скорость до сотой."""
    if abs(a['aps'] - b['aps']) > 0.0151:
        return False
    return all(abs(x - y) <= 1.0 for t in set(a['dmg']) | set(b['dmg'])
               for x, y in zip(a['dmg'].get(t) or (0, 0), b['dmg'].get(t) or (0, 0)))


def record(have, add, rune, white=None, quality=1.0):
    """Запись урона оружия в паспорте вещи: {dmg, aps — как в подсказке; add — прибавки свойств; rune — прибавки вставок;
    q — множитель качества; white — белые числа: базы каталога, а не сошлись они с подсказкой (строка, которой программа не
    знает) или базы нет — обратным счётом}."""
    both = plus(add, rune)
    if white is None or not close(count(white, both, quality), have):
        white = back(have, both, quality)
    return {'dmg': have['dmg'], 'aps': have['aps'], 'add': add, 'rune': rune, 'q': quality, 'white': white}


def changed(rec, add=None, rune=None):
    """Та же запись с другими прибавками свойств add и вставок rune (None — прежние)."""
    add, rune = rec['add'] if add is None else add, rec['rune'] if rune is None else rune
    now = count(rec['white'], plus(add, rune), rec['q'])
    return dict(rec, dmg=now['dmg'], aps=now['aps'], add=add, rune=rune)


def bare(rec):
    """Запись без вставок в гнёздах; None — вставок, что меняют оружие, на нём нет (или это не оружие)."""
    return changed(rec, rune=nothing()) if rec and rec.get('dmg') is not None and some(rec['rune']) else None


def number(x, types, exact=False):
    """Урон оружия числом: средний урон удара видов types × атак в секунду. x — запись паспорта или белые числа. Строка на
    все стихии разом идёт в счёт, когда считается хоть одна. Атаки в секунду — до сотых, как их пишет подсказка: число,
    что посчитала программа, и число с предмета тогда одно; exact — как есть (мера одной строки, gain)."""
    if not x:
        return 0
    types = set(types)
    if types & set(ELEMENTS):
        types.add('elem')
    return (sum((lo + hi) / 2.0 for t, (lo, hi) in x['dmg'].items() if t in types)
            * (x['aps'] if exact else round(x['aps'], 2)))


def shown(x, types):
    """Урон оружия, как его хранит паспорт: до сотых."""
    v = round(number(x, types), 2)
    return int(v) if v == int(v) else v


def whole(v):
    """Урон оружия в словах «Крафта»: целым; у слабого оружия (меньше 10) — до десятых."""
    v = round(v or 0, 1 if abs(v or 0) < 10 else 0)
    return int(v) if v == int(v) else v


def seen(v):
    """Урон оружия в строке сравнения: до 100 — с десятыми, дальше целым. Процент у края строки считается от этих же чисел: у
    «32 → 34» он вышел бы 6%, а не 9%, как на самом деле у 31,5 → 34,2 — в кампании урон маленький, и разница видна."""
    v = round(v or 0, 1 if abs(v or 0) < 100 else 0)
    return int(v) if v == int(v) else v


def _point(whole, frac):
    """Целое или с дробью frac — её знак по языку страницы («31,5», «31.5»)."""
    return tr('{0},{1}##д').format(whole, frac) if frac else '%s' % whole


def _plain(x):
    whole, frac = ('%.1f' % x).split('.')
    return _point(whole, frac.strip('0'))


def _cut(x, digits):
    """Число от тысячи — digits цифрами: 147556 → «148k», «147,6k»; 1475560 → «1,48M»."""
    if x < 1000:
        return _plain(x)
    step = 10 ** max(0, len(str(int(x))) - digits)
    v = (int(x) + step // 2) // step * step
    unit, name = (10 ** 6, 'M') if v >= 10 ** 6 else (1000, 'k')
    room = max(0, digits - len(str(v // unit)))
    return i18n.join('', [_point(v // unit, '%0*d' % (room, v % unit * 10 ** room // unit) if room else ''), name])


def brief(*values):
    """Числа урона словами, одно к одному. Большие — коротко, как их пишет poe.ninja (слова автора 2026-12-29: «6 значные
    числа, это читать не очень комфортно, может быть сокращать до К»): с 10 000 — «148k», с миллиона — «1,48M», тремя
    цифрами; разные числа от этого стали одинаковыми — цифр больше: «147,6k → 148,2k». Порог — по большему из чисел: рядом они
    одного вида («9,86k → 10,4k»). Числа самой игры (здоровье, щит, уклонение) так не пишут: их сверяют с окном
    персонажа. На странице это же правило — brief в static/index.html."""
    if max(values) < BIG:
        return [_plain(x) for x in values]
    for digits in (3, 4, 5):
        said = [_cut(x, digits) for x in values]
        if len(set(said)) == len(set(values)):
            break
    return said


def gain(white, add, types):
    """Сколько урона прибавляют белой базе эти прибавки одни — ими меряют одно свойство оружия против другого."""
    exact = {'dmg': {t: [(lo + a) * k, (hi + b) * k]
                     for t in set(white['dmg']) | set(add['flat'])
                     for lo, hi in [white['dmg'].get(t) or (0, 0)] for a, b in [add['flat'].get(t) or (0, 0)]
                     for k in [1 + add['pct'] / 100.0 if t == 'phys' else 1.0]},
             'aps': white['aps'] * (1 + add['speed'] / 100.0)}
    return number(exact, types, True) - number(white, types, True)


def of_item(cat, item, names, add, rune, quality=None):
    """Запись урона оружия для паспорта предмета item: names — слова подсказки на языке клиента, add и rune — прибавки его
    свойств и вставок, quality — качество в процентах. У предмета без строк урона (строки, взятые отдельно) — одни
    прибавки. stats — статы таблицы, что меряют урон оружия (measured): {стат: виды урона}. None — сказать нечего."""
    import herostats
    import itemstats
    have = printed(names, item.get('plain'))
    if have is None and not some(add) and not some(rune):
        return None
    stats = dict(itemstats.table_index(cat)['arm'])
    if have is None:
        return {'dmg': None, 'aps': None, 'add': add, 'rune': rune, 'stats': stats}
    white = white_of(herostats.item_base(cat, item))
    return dict(record(have, add, rune, white, 1 + (quality or 0) / 100.0), stats=stats)


def values(cat, item, rec):
    """{стат урона оружия: (урон предмета, сколько прибавляют белой базе его свойства, сколько — вставки)}. Строки, взятые
    отдельно, урона предмета не дают (0), а прибавка их меряется на белой базе этого предмета."""
    import herostats
    white = white_of(herostats.item_base(cat, item)) or rec.get('white')
    out = {}
    for sid, types in rec['stats'].items():
        out[sid] = (shown(rec, types) if rec['dmg'] is not None else 0,
                    round(gain(white, rec['add'], types), 2) if white and some(rec['add']) else 0,
                    round(gain(white, rec['rune'], types), 2) if white and some(rec['rune']) else 0)
    return out


# --- строки подсказки ----------------------------------------------------------------------------------------------

def lines(names, white):
    """Строки урона и скорости атаки белой базы white, как их пишет подсказка: «Физический урон: 6-14», «Атак в секунду:
    1.90». Пусто — урона у базы нет."""
    if not white:
        return []
    word = {}
    for w, k in (names or {}).items():
        word.setdefault(k, w)
    line_of = {t: k for k, t in LINES.items()}
    out = ['%s: %d-%d' % (word[line_of[t]], half_up(v[0]), half_up(v[1])) for t, v in white['dmg'].items()
           if v[1] > 0 and line_of[t] in word]
    return out + (['%s: %.2f' % (word[SPEED_LINE], white['aps'])] if SPEED_LINE in word else [])


def write(names, item, now):
    """Строки подсказки предмета item — новыми числами now ({dmg, aps}): есть строка — число в ней, вида урона больше нет —
    строка уходит, появился — встаёт за последней строкой урона (или перед скоростью атаки)."""
    import itemcopy
    import itemstats
    word = {}
    for w, k in (names or {}).items():
        word.setdefault(k, w)
    line_of = {t: k for k, t in LINES.items()}
    plain, left, at = [], {t: v for t, v in now['dmg'].items() if v[1] > 0}, None
    for p in item.get('plain') or ():
        cut = itemstats.cut_line(p.get('text'))
        name = cut[0].strip() if len(cut) == 2 else None
        what = names.get(name) if name else None
        if what in LINES and p.get('values'):
            got = left.pop(LINES[what], None)
            if got is None:
                at = len(plain) if at is None else at
                continue
            p = dict(p, values=[float(got[0]), float(got[1])], text='%s: %d-%d' % (name, got[0], got[1]))
            at = len(plain) + 1
        elif what == SPEED_LINE and p.get('values'):
            at = len(plain) if at is None else at
            p = dict(p, values=[round(now['aps'], 4)], text='%s: %.2f' % (name, now['aps']))
        plain.append(p)
    for t, v in left.items():
        name = word.get(line_of.get(t))
        if name is None:
            continue
        rec = itemcopy.stat_line('%s: %d-%d' % (name, v[0], v[1]))
        if at is None:
            at = len(plain)
        like = plain[at - 1] if 0 < at <= len(plain) else None
        if like is not None and 'sec' in like:
            rec['sec'] = like['sec']
        plain.insert(at, rec)
        at += 1
    item['plain'] = plain
    return item


def respell(cat, rec, item, delta):
    """Числа оружия в подсказке заново, когда его свойства меняются: rec — запись урона до перемены (record), item — предмет после,
    delta — {add, rune}: прибавки, что пришли (со знаком: ушедшие — отрицательные). Новая запись; None — чисел урона у предмета нет."""
    if not rec or rec.get('dmg') is None:
        return None
    now = changed(rec, plus(rec['add'], (delta or {}).get('add')), plus(rec['rune'], (delta or {}).get('rune')))
    write(((cat.get('lang') or {}).get(item.get('lang')) or {}).get('props') or {}, item, now)
    return now


# --- мера ----------------------------------------------------------------------------------------------------------

def unit(cat, st, items, ilvl=None):
    """Мера «одного аффикса» для урона оружия: сколько прибавит белой базе лучший ОДИН аффикс — процент физического урона,
    число урона или скорость атаки, верхом ступени, какая бывает на предмете уровня ilvl. items — предметы, которые
    сравнивают: берётся большая мера, оба измерены одной линейкой. None — меры нет."""
    import gamedata
    import herostats
    import itemstats
    cache = cat.setdefault('_own_units', {})
    best = 0
    for it in items:
        base = herostats.item_base(cat, it)
        white = white_of(base) or ((itemstats.passport(cat, it) or {}).get(KEY) or {}).get('white')
        if not white:
            continue
        tags = tuple((base or {}).get('tags') or it.get('tags') or ())
        key = (KEY, tuple(st['weapon']), tags, ilvl, repr(white))
        if key not in cache:
            top = 0
            for fam in (cat.get('mods') or {}).values():
                if not any(gid in CHANNELS for gid in fam.get('stats') or ()):
                    continue
                got = gamedata.tiers(fam, list(tags))
                ok = [t for t in got if ilvl is None or (t.get('level') or 0) <= ilvl] or got[:1]
                if ok:
                    add = nothing()
                    for gid, vals in zip(fam['stats'], ok[-1]['vals']):
                        take(add, gid, vals[1] or 0)
                    top = max(top, gain(white, add, st['weapon']))
            cache[key] = top
        best = max(best, cache[key])
    return best or None


# --- план: статы оружия одним числом -------------------------------------------------------------------------------

def part_of(st):
    """Чем стат таблицы меняет оружие: (виды урона, есть ли скорость атаки) — когда все его строки меняют само оружие;
    иначе None."""
    ids = tuple(st.get('ids') or ()) if isinstance(st, dict) else ()
    if not ids or st.get(KEY) or not all(i in CHANNELS for i in ids):
        return None
    chans = [CHANNELS[i] for i in ids]
    return {'phys' if c[0] == 'pct' else c[1] for c in chans if c[0] != 'speed'}, any(c[0] == 'speed' for c in chans)


def stat_id(types):
    """id стата «Урон оружия» на этих видах урона."""
    return '_'.join([STAT] + [t for t in TYPES if t in types and tuple(types) != ('phys',)])


def _names(cat, code, types):
    """Название стата на языке code: (полное, короткое). Полное — словами подсказки игры: «Урон оружия: физический урон ×
    атак в секунду»."""
    props = ((cat.get('lang') or {}).get(code) or {}).get('props') or {}
    word = {}
    for w, k in props.items():
        word.setdefault(k, w)
    line_of = {t: k for k, t in LINES.items()}
    short = i18n.to(tr('Урон оружия'), code)
    parts = [word.get(line_of[t]) for t in types]
    speed = word.get(SPEED_LINE)
    if not all(parts) or not speed:
        return [short, short]
    low = lambda w: i18n.low(w, code)       # noqa: E731
    return ['%s: %s × %s' % (short, ' + '.join(low(w) for w in parts), low(speed)), short]


def _of_types(gid, types):
    """Меняет ли свойство игры урон этих видов (скорость атаки — любой)."""
    ch = CHANNELS.get(gid)
    return ch is not None and (ch[0] == 'speed' or ('phys' if ch[0] == 'pct' else ch[1]) in types)


def _with_stat(cat, stats):
    """Каталог, в таблице статов которого есть статы урона оружия stats: {id: (виды урона, статы плана, что в него
    вошли)}. Исходный каталог не меняется; один набор — один и тот же каталог (его кэши живут). Свойства, что меняют этот
    урон, а планом не названы (план назвал процент, а число — нет), — в таблице своими строками игры
    (gamedata.with_stats): мера считает и их, а «Крафт» называет каждую строку её словами (part_for)."""
    import gamedata
    memo = cat.setdefault('_weapon_cats', {})
    sign = tuple(sorted((sid, tuple(types), tuple(parts)) for sid, (types, parts) in stats.items()))
    if sign in memo:
        return memo[sign]
    src = cat
    every = set().union(*(types for types, _ in stats.values()))
    known = {i for st in (cat['stats'].get('stats') or {}).values() if part_of(st) for i in st['ids']}
    more = [pid for pid, key in gamedata.prop_ids(cat).items()
            if all(_of_types(i, every) for i in key.split()) and not set(key.split()) <= known]
    if more:
        cat = gamedata.with_stats(cat, None, more)[0]
    table = dict(cat['stats'].get('stats') or {})
    order = list(cat['stats'].get('order') or table)
    lang = {code: dict(pack, statNames=dict(pack.get('statNames') or {})) for code, pack in (cat.get('lang') or {}).items()}
    for sid, (types, parts) in stats.items():
        local = [i for i in CHANNELS if _of_types(i, types)]
        parts = list(parts) + [x for x in more if x in table and x not in parts
                               and all(_of_types(i, types) for i in table[x].get('ids') or ())]
        # кортежи, а не списки: списками в записи стата идут только свойства игры
        table[sid] = {'ids': [], 'local': local, 'prop': KEY, KEY: tuple(types), 'parts': tuple(parts)}
        at = min([order.index(p) for p in parts if p in order] or [len(order)])
        order.insert(at, sid)
        for code, pack in lang.items():
            pack['statNames'][sid] = _names(cat, code, types)
    out = {k: v for k, v in cat.items() if k not in ('_stat_index', '_layer_index', '_stat_feeds', '_carriers', '_kinds',
                                                     '_own_units', '_kind_stats', '_weapon_cats', '_guard')}
    out['stats'] = dict(cat['stats'], stats=table, order=order)
    out['lang'] = lang
    out['_before'] = src            # где какой прежний стат бывает, посчитано и для него (herostats.carriers)
    src['_weapon_cats'][sign] = out
    return out


def measured(cat, at):
    """Каталог и билд на шаге (herostats.at_step) для сравнения вещей и «Крафта»: у слота, где носят оружие, статы, что
    меняют само оружие, стоят одним статом «Урон оружия» — на месте первого из них. Виды урона — те, что список слота
    назвал; не назвал ни одного (одна скорость атаки) — список как был. Пороги автора на эти статы («физический урон от
    80%») в сравнении не решают: решает урон; сама цель остаётся в плане. Нечего сводить — те же каталог и билд."""
    lists = (at or {}).get('lists')
    arms = classes(cat)
    if not arms or not isinstance(lists, dict):
        return cat, at
    import gamedata
    table = cat['stats'].get('stats') or {}
    parts = {sid: got for sid, got in ((sid, part_of(st)) for sid, st in table.items()) if got}
    worn_as = {}
    for s in at.get('slots') or ():
        worn_as[s['id']] = {gamedata.spec_parts(x)[0] for x in (s.get('specs') or [s.get('gear')]) if x}
    new, stats, floors = {}, {}, dict(at.get('floors') or {})
    for slot, groups in lists.items():
        if not worn_as.get(slot) or not worn_as[slot] & arms:
            continue
        named = [x['id'] for g in ('order', 'sum', 'tie') for x in groups.get(g) or () if x['id'] in parts]
        types = [t for t in TYPES if any(t in parts[sid][0] for sid in named)]
        if not types:
            continue
        sid = stat_id(types)
        have = stats.setdefault(sid, (types, []))[1]
        have += [x for x in named if x not in have]
        out, put = dict(groups), False
        for g in ('order', 'sum', 'tie'):
            row = []
            for x in groups.get(g) or ():
                if x['id'] not in parts:
                    row.append(x)
                elif not put:
                    put = True
                    row.append({'id': sid})
            out[g] = row
        new[slot] = out
        place = (at.get('keys') or {}).get(slot)
        if place in floors:
            floors[place] = [f for f in floors[place] if f.get('stat') not in parts]
    if not new:
        return cat, at
    return _with_stat(cat, stats), dict(at, lists=dict(lists, **new), floors=floors)


def part_for(cat, sid, gids):
    """Статом какого своего свойства зовётся в тексте строка со свойствами игры gids, что идёт в «Урон оружия» sid:
    «Увеличение физического урона», «Скорость атаки». Сам sid — это не урон оружия или своего имени у строки нет."""
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    parts = (table.get(sid) or {}).get('parts') or ()
    for gid in gids:
        if gid in CHANNELS:
            got = next((p for p in parts if gid in ((table.get(p) or {}).get('ids') or ())), None)
            if got is not None:
                return got
    return sid


def is_stat(cat, sid):
    """Стат сравнения — урон оружия (measured), а не стат таблицы игры."""
    return bool(((((cat or {}).get('stats') or {}).get('stats') or {}).get(sid) or {}).get(KEY))


def part_in(cat, sid, stats):
    """То же, что part_for, когда известны статы строки (stats), а не её свойства игры."""
    parts = ((((cat or {}).get('stats') or {}).get('stats') or {}).get(sid) or {}).get('parts') or ()
    return next((p for p in parts if p in stats), sid)


def parts_shown(cat, ids):
    """Статы плана, что уже внутри показанного «Урона оружия»: ids — статы показанных строк."""
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    return {p for sid in ids for p in (table.get(sid) or {}).get('parts') or ()}
