# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Усиление свойств самого предмета: число, что получает герой, больше брошенного.

Усиливают двое. Строка самоцвета «50% усиление эффекта свойств-префиксов» («Густая жидкая свирепость») — все свойства той
стороны: обычные, расколотые и очернённые. Качество катализатора («Качество (свойства защиты): +13%») — свойства своего вида.
Проценты складываются: число = бросок × (1 + сумма / 100), дробь отброшена у числа игры (itemstats.share_line). Сверено на
самоцветах пяти героев лестницы: «31% увеличение энергощита» — это 18 при 60% строки и 13% качества.

Где какие числа стоят. Простая копия (Ctrl+C) пишет уже усиленные. Подробная (Ctrl+Alt+C) — броски с их пределами, а сумму
процентов — в заголовке свойства: «{ Префикс "Мерцающий" (Уровень: 1) — Энергетический щит — 73% увеличение }». Поэтому числа
подробной копии пересчитываются (settle), и дальше у программы числа одни — те, что у героя.

Поля свойства предмета: up — на сколько процентов оно усилено, raw — его броски (values и lines — уже усиленные, ranges — пределы
броска), fixed — строки, которых игра не усиливает (пометка « — Неизменяемое значение»), lifts — [сторона, процент] у самой
усиливающей строки, seat — строка утерянного самоцвета о его гнезде: радиус или эффект узлов в нём (jewelradius)."""
import re

import itemstats

LIFTS = itemstats.LIFTS
# свойства самоцвета о нём самом (его радиус, эффект его узлов, само усиление) игра не усиливает: Stats.IsScalable
OWN = ('local_jewel_', 'local_non_unique_item_explicit_')
# последняя часть заголовка с процентом: « — 20% Increased», «— %20 Artırılmış», «- 20%増加» (строка игры AlternateQualityModIncreaseText)
RE_UP = re.compile(r'\s*[—–-]\s*[^—–-]*?(?:(\d+(?:[.,]\d+)?)\s*%|%\s*(\d+(?:[.,]\d+)?))[^—–-]*$')


def head(inner):
    """Заголовок свойства из подробной копии: (он без пометки усиления, сколько в ней процентов или None)."""
    m = RE_UP.search(inner)
    return (inner[:m.start()], float((m.group(1) or m.group(2)).replace(',', '.'))) if m else (inner, None)


def lift_of(rec):
    """Что усиливает свойство игры rec (запись каталога: st): сторона или None."""
    return next((LIFTS[x[0]] for x in rec.get('st') or () if x[0] in LIFTS), None)


def seat_of(rec):
    """Свойство игры rec (запись каталога: st) — о гнезде самоцвета: его радиусе или эффекте узлов в нём."""
    return any(x[0] in itemstats.SEAT for x in rec.get('st') or ())


def stirs(m):
    """Меняет ли строка m остальные строки предмета или сами узлы вокруг гнезда: по её собственным статам о ней не судят."""
    return 'lifts' in m or 'seat' in m


def _seat(cat, item, m):
    """Строка m предмета — о гнезде (seat_of)."""
    return m.get('kind') == 'explicit' and any(
        gid in itemstats.SEAT for shape, values in zip(m.get('shapes') or (), m.get('values') or ())
        for gid in (itemstats.read_line(cat, item.get('lang'), shape, values) or ('',))[0].split())


def _lift(cat, item, m):
    """[сторона, процент] усиливающей строки m предмета; другая — None."""
    if m.get('kind') != 'explicit':
        return None
    for shape, values in zip(m.get('shapes') or (), m.get('values') or ()):
        got = itemstats.read_line(cat, item.get('lang'), shape, values)
        for gid, v in zip(got[0].split(), got[1]) if got else ():
            if gid in LIFTS and v:
                return [LIFTS[gid], float(v)]
    return None


def _wide(m):
    """Стоит ли у свойства число вне предела своего броска: оно уже усилено."""
    return any(len(spans) == len(vals) and any(not min(s) <= v <= max(s) for v, s in zip(vals, spans))
               for vals, spans in zip(m.get('values') or (), m.get('ranges') or ()))


def _strong(cat, lang, m, up):
    """Свойство m, усиленное на up процентов (0 — его броски): новой записью, прежняя не меняется."""
    raw, fam = m.get('raw') or m['values'], (cat.get('mods') or {}).get(m.get('fam')) or {}
    out = {k: v for k, v in m.items() if k not in ('raw', 'up')}
    out['values'], out['lines'] = [list(x) for x in raw], list(m['lines'])
    if up:
        out.update(raw=[list(x) for x in raw], up=up)
    for i, (shape, vals) in enumerate(zip(m['shapes'], raw)):
        if any(part in (m.get('fixed') or ()) for part in m['lines'][i].split('\n')):
            continue
        got = itemstats.read_line(cat, lang, shape, vals, fam.get('lines')) if up else None
        keys, spots = (got[0].split(), itemstats.places(cat, lang, got[0], shape)) if got else ((), ())
        if any(k.startswith(OWN) for k in keys):
            continue
        of = {spot: k for k, spot in zip(keys, spots) if isinstance(spot, int)}
        now = [itemstats.share_line(cat, itemstats.unwrap(of.get(n)), v, 1 + up / 100.0) for n, v in enumerate(vals)] if up else list(vals)
        out['values'][i] = [float(x) for x in now]
        text = shape
        for x in now:
            text = text.replace('#', '%g' % x, 1)
        out['lines'][i] = text
    return out


def settle(cat, item):
    """Подробная копия предмета (itemcopy.identify) — числами, какие получает герой. Процента в заголовках нет, а усиливающая
    строка на предмете есть, — её процент (и у записи, сделанной до того, как программа читала заголовок): но только когда копия
    показывает броски — числа с их пределами. Без пределов чисел не отличить от усиленных, и они остаются как есть. Второй раз — то
    же самое."""
    mods, jewel = [m for m in item.get('mods') or () if isinstance(m, dict)], item.get('cls_id') in ((cat.get('jewels') or {}).get('classes') or ())
    sides, sum_of = [m for m in mods if m.get('kind') == 'explicit' and m.get('gen')], {}
    for m in mods:
        got = _lift(cat, item, m) if jewel and m in sides else None
        if got:
            m['lifts'] = got
            sum_of[got[0]] = sum_of.get(got[0], 0) + got[1]
        else:
            m.pop('lifts', None)
        if jewel and m in sides and _seat(cat, item, m):
            m['seat'] = True
        else:
            m.pop('seat', None)
    told = any(m.get('up') for m in mods)
    grown = [m for m in sides if sum_of.get(m['gen'])] if not told else []
    if any(_wide(m) for m in grown) or not any(spans for m in grown for spans in m.get('ranges') or ()):
        grown = []                  # числа копии уже усилены: пределы броска им малы — или пределов нет вовсе
    for m in mods:
        up = m.get('up') if told else sum_of[m['gen']] if any(m is x for x in grown) else None
        if up and 'raw' not in m:
            new = _strong(cat, item.get('lang'), m, up)
            m.clear()
            m.update(new)


def after(cat, item, mods, m, sign, memo=None):
    """Строки предмета mods, когда строка m пришла (sign 1; она уже среди них) или ушла (-1): усиливающая меняет все
    свойства своей стороны, а прочая ложится на усиленную сторону уже усиленной. memo — где помнить усиленные строки
    (предметы счёта делят строки между собой: одна и та же — один объект)."""
    if 'lifts' not in m and (sign < 0 or not any('lifts' in x for x in mods)):
        return mods

    def more(x, by):
        k = (id(x), 'up', by)
        got = memo.get(k) if memo is not None else None
        if got is None or got[0] is not x:
            got = (x, item, _strong(cat, item.get('lang'), x, max(0, (x.get('up') or 0) + by)))
            if memo is not None:
                memo[k] = got
        return got[2]
    if 'lifts' in m:
        side, by = m['lifts']
        return [more(x, sign * by) if x is not m and x.get('kind') == 'explicit' and x.get('gen') == side else x for x in mods]
    by = sum(x['lifts'][1] for x in mods if 'lifts' in x and x['lifts'][0] == m.get('gen')) if m.get('kind') == 'explicit' else 0
    return [more(x, by) if x is m else x for x in mods] if by else mods
