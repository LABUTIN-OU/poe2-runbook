# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""«Ищем»: свойство, ради которого место существует, — слово автора плана, и стоит оно выше расчёта.

Программа сравнивает вещи итогом героя, а автор знает то, чего она не посчитает: на шлеме ему нужен уровень приспешников, на поясе — все три
сопротивления. Он называет эти свойства у места, и вещь, на которой их больше, лучше, что бы ни вышло по расчёту; поровну — решает расчёт
(herostats.hero_word). Пустое поле — ищет программа.

В файле билда — раздел seek, запись — одно место на одном его периоде:

    "seek": [{"slot": "helmet", "stats": ["minion_level"]},
             {"slot": "boots", "from": "maps-11", "stats": ["res_fire", "res_cold", "res_lightning"]},
             {"slot": "hero", "stats": ["es"]}]

  slot   — место игры (places), самоцветы (jewels.ID) или HERO — весь билд: он действует там, где о месте своей записи нет;
  from   — шаг, с которого начинается период места (как from у wear и use у цели); нет поля — период «с начала забега». Период места
           заводит и одна такая запись, без предметов (places.derive). У самоцветов и героя периодов нет: действует последняя запись;
  stats  — id свойств: статы программы, свои статы билда, свойства игры; у HERO — ещё и половина итога героя целиком (AIMS): урон или выживаемость.

У места на ходу программы то же лежит в его периоде (wear: seek), а билд на шаге (herostats.at_step) несёт готовое: seek — {место: (свойства)}.

Мера вещи (sought) — сумма по свойствам: сколько на ней / сколько даёт лучшая строка этого свойства на этом месте (best, units). Предел
сопротивлений не режет: ради избытка автор их сюда и ставит. Функция чистая — от паспорта вещи и меры места: счёт пути зовёт её на тысячах вещей.
"""
import math

from i18n import tr

HERO = 'hero'       # место записи о билде целиком
LINE = 'seek'       # id строки сравнения, что решает по этой мере (herostats.compare)
EVEN = 0.2          # разница меньше пятой части лучшей строки — поровну: решает расчёт
# Терять искомое программа не предлагает никогда, а сколько силы герой отдаст за прибавку, соразмерно тому, сколько искомого вещь несёт (price): за
# всё сразу — и половину, за треть — пятую часть этого. Одна «+8% к сопротивлению огню» из трёх искомых сопротивлений не сменит сапоги, с
# которыми герой крепче на 17%
PRICE = math.log(2)
STEEP = 1.5
LINES = 3           # столько искомых строк умещается на вещи: приставок или суффиксов у неё три
# Главным у всего билда автор может назвать половину итога героя: атакующий — урон, защитный — выживаемость. id — их строк в сравнении
# (herostats.DAMAGE, SURVIVAL). SHARE процентов такой половины весят как лучшая строка: поровну — меньше двух
AIMS = {'hero_damage': tr('Урон героя'), 'hero_survival': tr('Выживаемость героя')}
AIM = 'seek_aim'    # id служебной строки сравнения, что несёт главное билда до слова (herostats.hero_word); игроку её не показывают
SHARE = 10.0
MAX = 12            # свойств у одного места (planguard.SEEK)
# где ищут — словами: «ищем на шлеме», «на шлеме ищем уровень умений приспешников: +2 → нет»
WHERE = {'weapon': tr('в оружии'), 'offhand': tr('во второй руке'), 'helmet': tr('на шлеме'), 'body': tr('на нательном доспехе'), 'gloves': tr('на перчатках'),
         'boots': tr('на сапогах'), 'belt': tr('на поясе'), 'amulet': tr('на амулете'), 'ring1': tr('на кольце 1'), 'ring2': tr('на кольце 2'),
         'flask-life': tr('на флаконе жизни'), 'charms': tr('на оберегах'), 'flask-mana': tr('на флаконе маны'), 'coins': tr('на монетах'),
         'jewels': tr('на самоцветах'), HERO: tr('в билде')}


def called(slot):
    """Как место зовётся в замечаниях к плану."""
    import places        # places сам зовёт этот модуль
    return places.NAMES.get(slot) or {HERO: tr('Герой'), 'jewels': tr('Самоцветы')}.get(slot) or slot


def rows(raw):
    """Записи раздела seek (raw — билд или план), какие программа умеет прочесть: [{slot, from?, stats}] по порядку файла. Свойство в записи — один
    раз; вторая запись о том же месте с того же шага не в счёт; пустая остаётся: «отсюда ищет программа» (самоцветы, герой)."""
    out, seen = [], set()
    for r in (raw or {}).get('seek') or () if isinstance((raw or {}).get('seek'), list) else ():
        if not isinstance(r, dict) or not isinstance(r.get('slot'), str) or not isinstance(r.get('stats'), list):
            continue
        start = r['from'] if isinstance(r.get('from'), str) and r['from'] else None
        if (r['slot'], start) not in seen:
            seen.add((r['slot'], start))
            out.append(dict({'slot': r['slot']}, **({'from': start} if start else {}), stats=[x for x in dict.fromkeys(r['stats']) if isinstance(x, str)]))
    return out


def of_slot(raw, slot):
    """Записи одного места: {шаг начала периода или None: [свойства]}."""
    return {r.get('from'): r['stats'] for r in rows(raw) if r['slot'] == slot}


def last(raw, slot, idx, pos):
    """Свойства места без периодов (самоцветы, герой) на шаге pos: запись с самым поздним началом. idx — {id шага: номер}."""
    got = [(idx.get(start, -1) if start else -1, stats) for start, stats in of_slot(raw, slot).items() if not start or start in idx]
    return tuple(max((x for x in got if x[0] <= (pos or 0)), key=lambda x: x[0], default=(0, ()))[1])


def at_step(raw, idx, pos, lines, rest=()):
    """Что ищут на местах на шаге pos: {место: (свойства)} — только места, о которых автор сказал. lines — {место: шаг начала периода, что
    в ходу}, rest — места без периодов (самоцветы). HERO — запись о билде целиком."""
    out = {slot: tuple(of_slot(raw, slot).get(start) or ()) for slot, start in lines.items()}
    out.update({slot: last(raw, slot, idx, pos) for slot in (*rest, HERO)})
    return {slot: stats for slot, stats in out.items() if stats}


def stats_of(at, slot):
    """(Свойства, ради которых существует место slot, — своё ли это слово о нём). at — билд на шаге (herostats.at_step). Своего нет — слово о билде
    целиком (HERO); нет и его — пусто: ищет программа."""
    said = at.get('seek') if isinstance(at.get('seek'), dict) else {}
    return (said[slot], True) if said.get(slot) else (tuple(x for x in said.get(HERO) or () if x not in AIMS), False)


def aims(at, slot):
    """Какая половина итога героя главная у всего билда — для места slot: (id из AIMS,) или (). Место со своим словом её не слушает; названы обе —
    они поровну, как без слова."""
    said = at.get('seek') if isinstance(at.get('seek'), dict) else {}
    got = tuple(x for x in said.get(HERO) or () if x in AIMS) if not said.get(slot) else ()
    return got if len(got) == 1 else ()


def aimed(aim, life, dealt):
    """Сколько главного билда (aims) прибавила вещь — долей лучшей строки, как sought у свойств. life и dealt — на сколько процентов другие
    выживаемость и урон героя."""
    return sum({'hero_survival': life, 'hero_damage': dealt}[x] for x in aim) / SHARE


def _where(cat, at, slot):
    """Где какой стат бывает на месте slot (herostats.carriers) — на базах любого рода тех классов, что план в нём носит: автор ищет энергощит на
    сапогах — нужны сапоги с энергощитом, хоть «Защита» этапа и уклонение. Самоцветов в списке мест нет — их место приклеивается."""
    import herostats        # herostats сам зовёт этот модуль
    import jewels
    import slotwear
    if slot == jewels.ID:
        return herostats.carriers(cat, jewels.with_slot(at))
    s = next((s for s in at.get('slots') or () if s.get('id') == slot), None) or {}
    classes = tuple(dict.fromkeys(slotwear.spec_parts(x)[0] for x in s.get('specs') or [s.get('gear')] if x))
    return herostats._slot_carriers(cat, slot, classes) if classes else {}


def best(cat, at, slot, sid, ilvl=None, where=None):
    """Сколько свойства sid даёт лучшая строка на месте slot у вещи уровня ilvl (None — любого): аффикс, а нет таких — собственное свойство базы, а
    нет и его — строка, что меняет саму вещь (дух скипетра); свойство без числа — 1. None — на этом месте свойства не бывает. Число вещи
    (броня, энергощит, урон оружия) меряют от её базы — units. where — _where, когда она уже есть."""
    import herostats
    where = where if where is not None else _where(cat, at, slot)
    found = (where.get(sid) or {}).get(slot)
    if not found or not herostats.is_source_at(slot, found):
        return None
    own = [v[-1] if isinstance(v, (list, tuple)) else v for v in (x.get('vals') for x in found.get('implicit') or ())]
    own += [v for _lv, v in found.get('prop') or ()]
    inner = [x[2] for a in found.get('affix') or () if a['local'] for x in a['steps']]
    return (herostats.unit_of(where, sid, slot, ilvl, own=True, more=True) or max([v or 0 for v in own] or [0])
            or herostats.inc_unit(where, sid, slot, ilvl) or max([v or 0 for v in inner] or [0]) or 1)


def price(new, old, measure):
    """Сколько силы героя (логарифмом, как итог) можно отдать за то, что искомого на вещи new, а не old (sought — мера measure): доля искомого
    в степени STEEP. Полнота важна: два больших сопротивления из трёх ценнее, чем вдвое одно."""
    whole = min(len(measure), LINES) or 1
    far = lambda x: math.copysign(PRICE * (abs(x) / whole) ** STEEP, x)       # noqa: E731
    return abs(far(new) - far(old))


ALWAYS = ('inc', 'more', 'capUp')        # строки, что меняют стат процентами без условий: «увеличение», «больше», «+1% к максимуму сопротивления»


def percents(p, sid):
    """Сколько процентов стату sid дают строки вещи (паспорт p): {слой: число}. Строки с условием («от щита в руках») — не в счёт: мера героя не знает."""
    out = {}
    for x in (p or {}).get('layered') or ():
        if x['stat'] == sid and x['layer'] in ALWAYS:
            out[x['layer']] = out.get(x['layer'], 0) + x['v']
    return out


def _tops(where, slot, sid, ilvl):
    """Лучшая строка каждого такого слоя на месте: {слой: число}."""
    import herostats
    out = {'inc': herostats.inc_unit(where, sid, slot, ilvl)}
    for a in ((where.get(sid) or {}).get(slot) or {}).get('layer') or ():
        if a.get('as') and a['steps']:
            fit = [x for x in a['steps'] if ilvl is None or x[0] <= ilvl] or a['steps'][:1]
            out[a['as']] = max(out.get(a['as']) or 0, fit[-1][2] or 0)
    return {k: v for k, v in out.items() if v}


def units(cat, at, slot, items, ilvl=None):
    """Мера места для вещей items (надетая и новая — одна на обе): {свойство: (лучшая строка, лучшие проценты — _tops)}. Свойства,
    которых на месте не бывает, нет; несёт его сама вещь (уникальная, осквернённая) — мера с того места, где строка крупнее всего. У свойства, где
    меньше — лучше (less), мера со знаком минус. Крафт спрашивает её раз на место и базу."""
    import herostats
    import itemstats
    ids, table, out = stats_of(at, slot)[0], ((cat or {}).get('stats') or {}).get('stats') or {}, {}
    if not ids:
        return out
    where = _where(cat, at, slot)
    for sid in ids:
        st = table.get(sid) or {}
        top = (herostats.own_unit(cat, sid, [x for x in items if x], ilvl) if st.get('prop') else None) or best(cat, at, slot, sid, ilvl, where)
        if not top:
            has = max((abs(((itemstats.passport(cat, x) or {}).get('stats') or {}).get(sid) or 0) for x in items if x), default=0)
            top = has and (herostats.unit_of(herostats.carriers(cat, at), sid, slot, ilvl, more=True) or has)
        if top:
            out[sid] = -top if st.get('less') else top, _tops(where, slot, sid, ilvl)
    return out


def sought(p, measure):
    """Сколько на вещи того, что ищут: сумма долей лучшей строки. p — паспорт вещи без вставок (itemstats.bare), measure — units. Чистая функция."""
    total = 0.0
    for sid, (top, tops) in measure.items():
        total += (p['stats'].get(sid) or 0) / top
        if tops:
            total += sum(v / tops[k] for k, v in percents(p, sid).items() if k in tops) * (1 if top > 0 else -1)
    return total
