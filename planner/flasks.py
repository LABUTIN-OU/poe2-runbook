# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Флаконы и обереги: числа подсказки предмета — как их пишет игра (база × качество × свои строки).

Работа «Флаконы и обереги», задание 1 (данные и чтение копии). Копию читает itemcopy (parse + identify): числа, которые
написала сама игра, — в item['flask'], строки свойств — в mods. Каталог даёт базу (bases[…].flask: восстановление за
глоток, время, заряды, что даёт оберег), семейства свойств раздела игры flask и правила класса (часть flasks, rules:
качество). Здесь — только счёт; мест, окна и страниц нет (задание 2).

ДОГОВОР для задания 2:
  numbers(cat, item)                  -> числа предмета из копии (None — не флакон и не оберег или базы нет в каталоге);
  of_base(cat, base, stats, quality)  -> те же числа для базы и строк, данных словарём {свойство игры: число} (цель плана,
                                         предмет до крафта); base — запись базы каталога или её английское название.
Ответ — словарь (поля, которых у вида нет, не пишутся):
  kind      'life' | 'mana' | 'charm' (класс игры LifeFlask, ManaFlask, UtilityFlask — KINDS)
  base      английское название базы; quality — качество, %
  флакон    recover — восстановление за глоток (здоровья или маны); instant — сколько из него сразу (всё — при «Мгновенное
            восстановление»); secs — за сколько секунд остальное (0 — всё сразу); perSec — восстановление в секунду
            ((recover − instant) / secs); low — на сколько % больше при малом здоровье / мане (условие игры, в recover не
            входит); cost — сколько % восстановленного флакон забирает из другого запаса; minions — сколько %
            восстановленного здоровья получают приспешники
  оберег    secs — сколько длится; guard — оборона; life / mana — сколько восстанавливает при срабатывании; gives — что даёт
            ({stats: {свойство игры: число}, flags: [свойства-признаки]}); when — ключ строки «когда срабатывает»
  оба       charges — зарядов всего; use — расход за глоток (срабатывание); uses — сколько глотков из полного запаса
            (charges // use); gain — % увеличения получаемых зарядов; onKill — % шанса заряда за убийство; chargesPerSec —
            зарядов в секунду (строка «Получает зарядов в секунду: 0.25»)
  unknown   ключи строк предмета, которые счёт не знает (свойства уникальных: «Восстанавливает #% здоровья при
            использовании» …) — числа выше даны без них
  shown     что написала сама игра в копии (item['flask'] — itemcopy.FLASK_FIELDS): life / mana, secs (every), lasts, use,
            charges, now, guard
  same      совпали ли посчитанные числа с написанными игрой там, где есть оба: True / False; нечего сверять — None
Узлов дерева героя, наград и оберегов-соседей здесь нет: это числа ПРЕДМЕТА, как в подсказке игры. Как игра округляет —
ROUND; правило качества — из каталога (flasks.rules: qualityFlask, qualityCharm), сверено по копиям (тесты).
"""
import math

import itemstats

KINDS = {'LifeFlask': 'life', 'ManaFlask': 'mana', 'UtilityFlask': 'charm'}
# свойства игры, которые меняют числа подсказки (строки самого флакона или оберега)
AMOUNT = {'life': ('local_flask_amount_to_recover_+%', 'local_flask_life_to_recover_+%'),
          'mana': ('local_flask_amount_to_recover_+%', 'local_flask_mana_to_recover_+%')}
SPEED = 'local_flask_recovery_speed_+%'
INSTANT_PART = 'local_flask_recovery_amount_%_to_recover_instantly'
INSTANT_ALL = 'local_flask_recovers_instantly'
LOW = {'life': 'local_flask_amount_to_recover_+%_when_on_low_life', 'mana': 'local_flask_amount_to_recover_+%_when_on_low_mana'}
COST = {'life': 'local_flask_removes_%_of_life_recovery_from_mana_on_use',
        'mana': 'local_flask_removes_%_of_mana_recovery_from_life_on_use'}
MINIONS = 'local_flask_minion_heal_%'
CHARGES_INC = 'local_max_charges_+%'
CHARGES_FLAT = 'local_extra_max_charges'
USED_INC = 'local_charges_used_+%'
GAIN_INC = 'local_charges_added_+%'
ON_KILL = 'local_%_chance_to_gain_flask_charge_on_kill'
PER_MINUTE = 'local_flask_gain_X_charges_every_minute'      # игра пишет его в секунду: «Получает зарядов в секунду: 0.25»
DURATION = 'local_charm_duration_+%'
GUARD = 'charm_gain_X_guard_for_duration'
CHARM_LIFE = 'charm_recover_X_life_when_used'
CHARM_MANA = 'charm_recover_X_mana_when_used'
KNOWN = ({SPEED, INSTANT_PART, INSTANT_ALL, MINIONS, CHARGES_INC, CHARGES_FLAT, USED_INC, GAIN_INC, ON_KILL, PER_MINUTE,
          DURATION, GUARD, CHARM_LIFE, CHARM_MANA}
         | {s for v in AMOUNT.values() for s in v} | set(LOW.values()) | set(COST.values()))
# Как игра округляет числа подсказки: floor — вниз до целого, round — до ближайшего целого (половина — вверх), None — не
# округляет (время пишется с долями). Сверено по копиям из клиента (тесты planner/test_flasks.py) — см. там же, что
# не сверено.
ROUND = {'recover': 'floor', 'charges': 'floor', 'use': 'floor'}
# Правило качества, если в каталоге его нет (старый каталог): флакон — на 1% больше восстановления за процент, оберег —
# +1% длительности за процент (poe2db, раздел «Quality»; каталог: flasks.rules).
QUALITY = {'qualityFlask': {'more': 1, 'of': 'recovery'}, 'qualityCharm': {'inc': 1, 'of': 'duration'}}


def _round(x, how):
    if how == 'floor':
        return int(math.floor(x + 1e-9))
    if how == 'round':
        return int(math.floor(x + 0.5 + 1e-9))
    return x


def _num(x):
    if isinstance(x, float):
        x = round(x, 4)
        return int(x) if x == int(x) else x
    return x


def kind_of(cls_id):
    """Вид по классу игры: 'life' | 'mana' | 'charm'; не флакон и не оберег — None."""
    return KINDS.get(cls_id)


def find_base(cat, base):
    """Запись базы каталога: запись как есть, или по английскому названию. Нет — None."""
    if isinstance(base, dict):
        return base
    return next((b for b in ((cat or {}).get('bases') or {}).values() if b.get('name') == base), None)


def rule(cat, key):
    """Правило класса из каталога (flasks.rules[key].value); нет — QUALITY по умолчанию."""
    got = ((((cat or {}).get('flasks') or {}).get('rules') or {}).get(key) or {}).get('value')
    return got if isinstance(got, dict) else QUALITY.get(key) or {}


def item_stats(cat, item):
    """Свойства игры на предмете из строк его свойств: ({свойство игры: число}, [ключ строки], ключ строки «когда
    срабатывает» или None). Строка находит свой ключ по слою языка клиента (itemstats.line_index; у опознанного семейства —
    его строки); написание «уменьшение» даёт число с минусом; строка без числа («Мгновенное восстановление») — 1.
    «Получает зарядов в секунду: 0.25» — свойство игры в минуту: число × 60."""
    idx = itemstats.line_index(cat, item.get('lang'))
    out, keys, when = {}, [], None
    for m in item.get('mods') or ():
        fam = ((cat.get('mods') or {}).get(m.get('fam')) or {}) if m.get('fam') else {}
        allowed = set(fam.get('lines') or ()) or None
        for shape, values in zip(m.get('shapes') or (), m.get('values') or ()):
            cands = idx.get(itemstats.norm(shape))
            if not cands:
                continue
            key, sign = itemstats._pick(cands, allowed, {}, set())
            if itemstats.RE_MINUS.match(shape):
                sign = -sign
            keys.append(key)
            if m.get('kind') == 'implicit' and when is None:
                when = key
            ids = key.split()
            for n, sid in enumerate(ids):
                v = values[n] if n < len(values) else (1 if not values else 0)
                v = sign * v if values else v
                if sid == PER_MINUTE and values:
                    v = v * 60
                out[sid] = _num(out.get(sid, 0) + v)
    return out, keys, when


def numbers(cat, item):
    """Числа подсказки флакона или оберега из копии (itemcopy.parse + identify) — ДОГОВОР модуля (см. вверху). Не флакон и
    не оберег, базы нет в каталоге — None."""
    if not cat or not item or kind_of(item.get('cls_id')) is None:
        return None
    base = find_base(cat, item.get('base_en'))
    if not base or not base.get('flask'):
        return None
    stats, keys, when = item_stats(cat, item)
    props = itemstats._props((cat.get('lang') or {}).get(item.get('lang')) or {}, item.get('plain'))[0]
    out = of_base(cat, base, stats, props.get('quality') or 0, keys=keys, when=when)
    shown = dict(item.get('flask') or {})
    if shown:
        out['shown'] = shown
        out['same'] = agrees(out, shown)
    return out


def of_base(cat, base, stats=None, quality=0, keys=None, when=None):
    """Числа подсказки для базы и строк (stats — {свойство игры: число}), качество quality, % — ДОГОВОР модуля. keys —
    ключи строк предмета (для unknown; без них — свойства stats, которых счёт не знает), when — ключ строки «когда
    срабатывает» (без него — собственное свойство базы оберега). Не флакон и не оберег — None."""
    b = find_base(cat, base)
    kind = kind_of((b or {}).get('class'))
    own = (b or {}).get('flask') or {}
    if kind is None or not own:
        return None
    st = dict(stats or {})
    q = quality or 0
    get = lambda sid: st.get(sid) or 0      # noqa: E731
    out = {'kind': kind, 'base': b.get('name'), 'quality': q}
    if kind in ('life', 'mana'):
        inc = sum(get(s) for s in AMOUNT[kind])
        qr = rule(cat, 'qualityFlask')
        if qr.get('more'):
            amount = own.get(kind, 0) * (1 + inc / 100.0) * (1 + q * qr['more'] / 100.0)
        else:
            amount = own.get(kind, 0) * (1 + (inc + q * (qr.get('inc') or 0)) / 100.0)
        recover = _round(amount, ROUND['recover'])
        out['recover'] = recover
        if get(INSTANT_ALL):
            out['instant'], out['secs'] = recover, 0
        else:
            part = get(INSTANT_PART)
            out['instant'] = _round(recover * part / 100.0, ROUND['recover']) if part else 0
            out['secs'] = _num((own.get('secs') or 0) / (1 + get(SPEED) / 100.0))
        if out['secs']:
            out['perSec'] = _num(round((recover - out['instant']) / out['secs'], 2))
        for name, sid in (('low', LOW[kind]), ('cost', COST[kind]), ('minions', MINIONS)):
            if get(sid):
                out[name] = get(sid)
    else:
        qr = rule(cat, 'qualityCharm')
        dur = get(DURATION) + q * (qr.get('inc') or 0)
        secs = (own.get('secs') or 0) * (1 + dur / 100.0)
        if qr.get('more'):
            secs *= 1 + q * qr['more'] / 100.0
        out['secs'] = _num(round(secs, 2))
        for name, sid in (('guard', GUARD), ('life', CHARM_LIFE), ('mana', CHARM_MANA)):
            if get(sid):
                out[name] = get(sid)
        if own.get('buff'):
            out['gives'] = {'stats': dict(own['buff'].get('stats') or {}), 'flags': list(own['buff'].get('flags') or ())}
        imp = next(iter(b.get('implicits') or ()), None)
        line = ((((cat.get('implicits') or {}).get(imp) or {}).get('lines')) or [None])[0] if imp else None
        if when or line:
            out['when'] = when or line
    charges = _round(((own.get('charges') or 0) + get(CHARGES_FLAT)) * (1 + get(CHARGES_INC) / 100.0), ROUND['charges'])
    use = _round((own.get('use') or 0) * (1 + get(USED_INC) / 100.0), ROUND['use'])
    out['charges'], out['use'] = charges, use
    out['uses'] = charges // use if use > 0 else None
    for name, sid in (('gain', GAIN_INC), ('onKill', ON_KILL)):
        if get(sid):
            out[name] = get(sid)
    if get(PER_MINUTE):
        out['chargesPerSec'] = _num(round(get(PER_MINUTE) / 60.0, 2))
    lost = [k for k in (keys if keys is not None else ()) if not set(k.split()) & KNOWN and k != when]
    if keys is None:
        lost = sorted(s for s in st if s not in KNOWN)
    if lost:
        out['unknown'] = lost
    return out


def agrees(calc, shown):
    """Совпали ли числа счёта с написанными игрой: восстановление, время, длительность, расход, заряды, оборона — там, где
    есть оба (время — с точностью до сотой). Нечего сверять — None."""
    pairs = []
    if calc.get('kind') in ('life', 'mana'):
        if 'life' in shown or 'mana' in shown:
            pairs.append((calc.get('recover'), shown.get('life', shown.get('mana'))))
        if 'secs' in shown:
            pairs.append((calc.get('secs'), shown['secs']))
    else:
        if 'lasts' in shown:
            pairs.append((calc.get('secs'), shown['lasts']))
        if 'guard' in shown:
            pairs.append((calc.get('guard'), shown['guard']))
    for f in ('use', 'charges'):
        if f in shown:
            pairs.append((calc.get(f), shown[f]))
    if not pairs:
        return None
    return all(a is not None and b is not None and abs(float(a) - float(b)) < 0.006 for a, b in pairs)
