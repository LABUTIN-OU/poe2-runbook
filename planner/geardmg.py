# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""«Урон героя» — одна строка сравнения вещей вместо отдельных свойств урона (плоский урон, скорость атаки, крит, уровни
умений): сколько урона у героя с одной вещью и сколько с другой.

Сколько стоит свойство урона, решает герой: +10 физического урона к атакам — это 8% его урона или ничего. Сложить такие
свойства долями лучшего аффикса нельзя, поэтому сравнение (herostats.compare) меряет их вместе. Сам урон считает Path of Building
(pobcount.Count). Здесь — только чем он отвечает сравнению:

  * какие свойства вещи меняют урон этого героя (Meter.live, Meter.told): отдельной строкой и второй раз они не идут;
  * урон героя с той и с другой вещью (Meter.dps) и строка о нём (Meter.line);
  * из чего разница: что герою давала каждая строка той и другой вещи (Meter.shares);
  * мера строки: доля лучшего ОДНОГО аффикса урона, какой бывает на базах этого слота (Meter.unit), — как у остальных
    статов. Список слота урона не ищет — целым аффиксом считается прибавка, которой хватает на invest.BEST зон: монстры
    через столько зон крепче как раз на неё. Доли считаются степенями: два аффикса подряд стоят как два, снять аффикс —
    минус столько, сколько прибавит такой же.

Окну нужен ответ об одной вещи — она считается целиком. «Крафт» перебирает сотни вещей, каких ещё нет, — их урон берётся из
таблицы цен свойств этого места (pobcount.Prices). Настоящая вещь — надетая, скопированная, на «Верстаке» — и там считается
целиком (pin): об одной вещи окно и «Крафт» говорят одно.

Оружие, которым бьёт главное умение героя (Meter.wields), меряют так же: его собственный урон, скорость и крит — уже в уроне героя, а в
«Крафте» цены берутся из таблицы оружия (pobcount.Arms). Чем герой не бьёт — лук у кинжальщика, — с тем у него урона нет, и это решает.
Только оружие, которого план в этой руке ждёт вместо надетого, судят «Уроном оружия» (weapondmg) и своими свойствами: с ним сменятся и умения
(Meter.judges).
Так же — всё оружие при прежнем счёте урона.

Урона героя программа не знает — счёта (Meter) нет, и сравнение прежнее. Названий умений, мест и предметов здесь нет."""
import copy
import hashlib
import itertools
import json
import math

import gamedata
import hands
import herodamage
import heroinput
import herostats
import i18n
import invest
import itemstats
import pobcount
import weapondmg
from i18n import tr

LIMIT = 20000           # записей в памяти одного счёта: больше — заново
ITEMS = 4000            # вещей в ней (запись держит и саму вещь; страница «Крафт» перебирает их тысячами)
FAR = 20.0              # во сколько раз урон меняется самое большее (вещь дала или забрала единственное умение)
SAME = 1e-9
SEEN = 0.01             # какую долю урона героя строка вещи меняет заметно: меньшую расшифровка не показывает (shares)
CLOSE = 0.01            # на какую долю таблица цен вправе разойтись со счётом на настоящей вещи: больше — ей не верят
ARM_CLOSE = 0.05        # у оружия — больше: игра округляет его урон до целого, а таблица одна на все базы класса
AROUND = 5              # зон в каждую сторону, по которым берётся средний рост монстров: на 70-м, 75-м и 80-м уровнях он рывком


def known(cat, code):
    """Знает ли счёт урона свойство игры code: таблица herodamage, уровни умений, плоский урон к атакам, меткость, усиление
    бонусов других вещей и то, что считает сам invest."""
    return (code in herodamage.MODS or code in heroinput.GEM_LEVEL or code == heroinput.ELEMENTAL_LEVEL
            or code in (invest.ACCURACY, invest.ACCURACY_PCT) or bool(invest.RE_FLAT.match(code)) or invest.added(code)
            or code in hands.bonus_rules(cat))


def touches(cat, item):
    """Меняет ли вещь item урон хоть какого-то героя: это оружие, или на ней есть свойство, что знает счёт урона."""
    return item.get('cls_id') in weapons(cat) or any(known(cat, code) for code in heroinput.item_stats(cat, item)[0])


def codes(table):
    """Свойства игры всех статов таблицы table, кроме свойств самой вещи: о них сравнение и спросит счёт (Keeper.get)."""
    return sorted({c for st in table.values() for c in itemstats.game_ids(st) if not c.startswith('local_')})


def named(skills, numbers, more=()):
    """Умения numbers из skills (heroinput: skills_of) и за ними more — короткими названиями, какими их зовёт план: «Компаньон: Чумная жнейка»."""
    titles = dict.fromkeys([skills[n]['title'] for n in numbers] + list(more))
    return [i18n.ItemName(t.split(' (')[0], heroinput.english(t), gem=True) for t in titles]


def main_skill(dmg):
    """Чем герой бьёт больше всего — по прежнему счёту dmg (invest.Damage): (камень, 'attack' — оружием, 'spell' — чарами, 'minion' —
    приспешниками, что дерутся сами, или 'command' — приспешниками по приказу). Есть приспешники, каких он не видит (Damage.unseen:
    приручённый зверь, призрак — их выбирает игрок), — вместо второго None: это скажет новый счёт (pobcount.Model). Урона не видит
    вовсе — (None, None)."""
    if not dmg.damage0 > 0:
        return None, None
    mods, skills, kinds = herodamage.merge(dmg.hin['tree'], dmg.hin['gear']), dmg.skills(dmg.hin['gear']), {}
    for s in dmg.sources(skills, dmg.hands(), dmg.flat(mods, skills), mods):
        kinds.setdefault(s.get('gem'), set()).add('attack' if s.get('weapon') else 'spell' if s['holder'] == 'hero' else
                                                  'command' if s.get('mode') == 'command' else 'minion')
    best = max(sorted(kinds), key=lambda gem: dmg.damage(gem=gem))
    return best, None if dmg.unseen() else next(k for k in ('attack', 'minion', 'command', 'spell') if k in kinds[best])


def weapons(cat):
    """Классы оружия — того, что держат в главной руке (метки баз игры onehand и twohand; у щита, фокуса и колчана их нет)."""
    got = cat.get('_weapons_held')
    if got is None:
        got = cat['_weapons_held'] = frozenset(b.get('class') for b in (cat.get('bases') or {}).values()
                                               if not {'onehand', 'twohand'}.isdisjoint(b.get('tags') or ()))
    return got


def own_codes(cat):
    """Свойства самого оружия, какие бывают на нём аффиксом или строкой уникального (крит прибавкой): раз на каталог."""
    got = cat.get('_own_codes')
    if got is None:
        tags = {tuple(b.get('tags') or ()) for b in (cat.get('bases') or {}).values() if b.get('class') in weapondmg.classes(cat)}
        mine = ((fam, {c for c in fam.get('stats') or () if c.startswith('local_')}) for fam in (cat.get('mods') or {}).values())
        got = cat['_own_codes'] = frozenset({weapondmg.CRIT_ADD}.union(
            *(codes for fam, codes in mine if codes and any(gamedata.fits(m, t) for m in fam.get('mods') or () for t in tags))))
    return got


class Own:
    """Прежний счёт программы (invest.Damage) — теми же вопросами, что у pobcount.Count: свойства он читает по своему списку
    (known), таблицы цен у него нет — вещь он считает быстро."""

    whole = False

    def __init__(self, dmg):
        self.dmg, self._ways, self._sign, self._aim = dmg, {}, None, None

    def __getattr__(self, name):
        return getattr(self.dmg, name)

    @property
    def sign(self):
        if self._sign is None:
            d = self.dmg
            blob = json.dumps([d.hin, d.zone, d.dex, sorted(d.types)], sort_keys=True, ensure_ascii=False,
                              default=lambda x: sorted(map(str, x)) if isinstance(x, (set, frozenset)) else str(x))
            self._sign = hashlib.md5(blob.encode('utf-8')).hexdigest()
        return self._sign

    @property
    def aims(self):
        """Меняет ли урон ловкость (меткость): у героя, чьи удары попадают всегда, — нет."""
        if self._aim is None:
            d = self.dmg
            self._aim = any(abs(d.damage(dex=x) - d.damage0) > SAME * d.damage0 for x in (0, 2 * d.dex + 100))
        return self._aim

    @property
    def without(self):
        """Без чьего урона это число (как pobcount.Count.without): монстров, которых выбирает игрок, прежний счёт не видит."""
        return tuple(n for n, s in enumerate(self.dmg.hin['skills']) if 'monster' in s)

    def knows(self, code):
        return known(self.dmg.cat, code)

    def moves(self, codes):
        codes = tuple(sorted(codes))
        if codes not in self._ways:
            d = self.dmg
            step = lambda c: 1 if heroinput.RE_LEVEL.search(c) else 10      # noqa: E731
            changed = lambda plus: abs(d.damage(plus=plus) - d.damage0) > SAME * d.damage0      # noqa: E731
            self._ways[codes] = (0 if not codes else 1 if changed({c: step(c) for c in codes}) else
                                 -1 if changed({c: -max(step(c), d.hin['gear'].get(c) or 0) for c in codes}) else 0)
        return self._ways[codes]

    def beside_others(self, codes):
        return False

    def times(self, asks):
        return [self.dmg.damage(plus=sums) / self.dmg.damage0 for sums in asks]

    def same(self, key, item):
        return item is self.dmg.item_at(key)

    def odd(self, item, texts):
        return []

    unknown = without

    def told(self, loose, hits):
        return []

    guess = None


class Meter:
    """Счёт урона героя для сравнения вещей. dmg — кто считает: pobcount.Count нынешнего героя или прежний invest.Damage; apart —
    места (слоты памяти надетого), чьих строк он не знает (флаконы, обереги). Живёт, пока герой тот же: что посчитал, помнит."""

    def __init__(self, dmg, apart=()):
        self.dmg = dmg if hasattr(dmg, 'knows') else Own(dmg)
        self.cat, self.apart, self.table = dmg.cat, frozenset(apart), dmg.table
        self._line, self._items, self._own, self._dps = {}, {}, {}, {}      # строки вещей и урон с ними
        self._know, self._ways, self._one, self._best = {}, {}, {}, {}      # что меняет урон и чем его мерить
        self._codes, self._part, self._seeing, self._notes = {}, {}, {}, {}     # _seeing — он же для других таблиц статов (seeing)
        self._sign = self._all = self._places = self._held = None
        self._pins, self._fixes, self._table = {}, {}, {}       # настоящие вещи (pin), поправки таблицы цен по ним (_fix) и её ответы

    def __str__(self):
        """Подпись счёта — для памяти «Крафта» (craftdesk.Desk.memo_sig): всё, от чего зависит урон, кроме самих вещей."""
        if self._sign is None:
            self._sign = 'geardmg:%s:%s' % (self.dmg.sign, ','.join(sorted(self.apart)))
        return self._sign

    __repr__ = __str__

    def on(self, key, classes=()):
        """Меряют ли уроном героя вещи классов classes на месте key: место не из apart, надетое на нём счёт урона видит, а с оружием такого
        класса герой бьёт (wields)."""
        return self._open(key) and all(self.wields(key, cls) for cls in weapons(self.cat).intersection(classes))

    def judges(self, key, was, new, waited=()):
        """Меряют ли уроном героя вещь класса new вместо надетой класса was (None — пусто) на месте key. С was герой бьёт (on); не бьёт с new —
        урона с ней нет, так строка и скажет. Только когда план в этой руке ждёт уже new, а не was (waited — кого ждёт), нынешним умением
        новую вещь не судят: с ней сменится и оно."""
        ahead = new in waited and was not in waited and self._in_hands(key)
        return self.on(key, (was,)) and (not ahead or self.wields(key, new))

    def _at(self, key, what, rest):
        """Где вещь what (или оружие такого класса) места key и остальное, что надето не так, как у счёта (rest), — на деле:
        (место, остальное). Там же, где их видит сравнение; у переложенного (Moved) — нет."""
        return key, rest

    def seeing(self, cat):
        """Он же для списка статов каталога cat (weapondmg.measured: у списка свой «Урон оружия»): считает тот же, а статы — его."""
        table = cat['stats']['stats']
        if table is self.table:
            return self
        got = self._seeing.get(id(table))
        if got is None:
            got = copy.copy(self)
            got.table, got._codes, got._part, got._all, got._seeing = table, {}, {}, None, {}
            got._ways = {k: x for k, x in self._ways.items() if isinstance(k, tuple)}       # что помнится статами — своё
            self._seeing[id(table)] = got
        got._pins = self._pins
        return got

    def _open(self, key):
        d, rows = self.dmg, self.dmg.hin.get('rows')
        return (d.damage0 > 0 and str(key).split('/', 1)[0] not in self.apart
                and (rows is None or key in rows or key not in d.worn))

    def wields(self, key, cls):
        """Бьёт ли главное умение героя с оружием класса cls на месте key (считает Path of Building). У оружия без своего урона (скипетр рядом с
        копьём) в счёт идут одни строки. С надетым не бьёт — предметы этого места судят «Уроном оружия» (weapondmg) и его свойствами."""
        key, rest = self._at(key, cls, {})
        return self.dmg.whole and self._fights(key, cls, rest)

    def _fights(self, key, cls, rest):
        """wields: место key и остальное rest — те, что у счёта на деле."""
        return self.dmg.arms_at(key, cls, rest).wields() if self._arms(cls) else self.dmg.bears(key, cls, rest)

    def _arms(self, cls):
        """Оружие ли это, чей урон — в уроне героя (wields): его собственные свойства — тоже свойства урона."""
        return self.dmg.whole and cls in weapondmg.classes(self.cat)

    def _counts(self, cls):
        """Идут ли строки вещи класса cls в урон героя: не оружия — да, оружия — когда герой бьёт с ним хоть в одной руке (wields)."""
        if cls not in weapons(self.cat):
            return True
        if ('counts', cls) not in self._ways:
            rules = hands.Rules(self.cat)
            spots = [self.dmg.keys.get(slot) for slot, hand in (('weapon', hands.MAIN), ('offhand', hands.OFF)) if cls in rules.classes_in(hand)]
            self._ways[('counts', cls)] = any(self.wields(key, cls) for key in spots if key and self._open(key))
        return self._ways[('counts', cls)]

    def arm(self, item):
        return bool(item) and self._arms(item.get('cls_id'))

    def spots(self):
        """Места, чьи вещи меряют уроном героя и делают в «Крафте», с метками надетой на них базы: [(место, метки, класс оружия или None)] —
        Keeper.warm. Бьёт ли герой с таким оружием, проверит он сам: это вопрос счёту."""
        got, pages = [(k, (e or {}).get('item')) for k, e in sorted(self.dmg.worn.items())], (self.cat.get('craft') or {}).get('pages') or {}
        made, held = {p.get('class') for p in pages.values()}, weapons(self.cat)
        return [(k, self._tags(it), it['cls_id'] if it['cls_id'] in held else None) for k, it in got
                if it and it.get('cls_id') in made and self._open(k) and (self.dmg.whole or it['cls_id'] not in held)]

    def pin(self, items):
        """Настоящие вещи (надетые, скопированная, на «Верстаке»): в переборе «Крафта» таблица цен сверяется со счётом по той из
        них, из которой вещь сделана (_fix), — и о самой настоящей «Крафт» говорит то же, что окно."""
        pins = {id(it): it for it in items if it} if self.dmg.guess else {}
        if pins.keys() != self._pins.keys():
            self._pins = pins

    def ahead(self, key, was, item, stats):
        """О чём сравнение спросит счёт, меряя item против was на месте key, — вопросами Count.many: обе вещи без вставок, со вставками —
        когда они есть, одними базами — когда новая проще надетой, и те статы списка stats, что меняют урон только разницей двух
        вещей (sunk). Это подсказка: чего здесь нет, сравнение спросит само."""
        pair, rank = [it for it in (item, was) if it], herostats.INVESTED
        runes = any(row[0] == 'rune' for it in pair for row in self.lines(it))
        plain = was and (rank.get(item.get('rarity')) or 0) < (rank.get(was.get('rarity')) or 0)
        cuts = ['bare'] + [None] * runes
        on = lambda it, cut: (lambda at, rest: dict(rest, **{at: self.cut(it, cut)}))(*self._at(key, it, {}))      # noqa: E731
        asks = [(on(it, cut), None, None) for it in pair for cut in cuts + ['base'] * bool(plain)]
        for cut in cuts:
            had, got = self.codes(was, cut), self.codes(item, cut)
            for sid in stats:
                if self._part.get(sid, 0) < 0:
                    plus = {c: got.get(c, 0) - had.get(c, 0) for c in self._hero_codes(sid) if got.get(c, 0) != had.get(c, 0)}
                    asks += [(on(it, cut), {c: v * k for c, v in plus.items()}, None) for it, k in ((was, 1), (item, -1)) if plus]
        return asks

    def strange(self, item):
        """Строки вещи, которых каталог не держит свойствами: о них счёт спрашивают отдельно (Count.odd)."""
        return item, [text for _kind, text, _st, whole in self.lines(item) if not whole]

    def _mark(self, item):
        """Строки вещи, что могут изменить урон героя (_loud): вещи, которые разнятся остальным, для таблицы цен — одна. Встроенные строки
        оружия — не в счёт: его базу таблица знает сама (_blade)."""
        near = self._seen(item)[2]
        if 'mark' not in near:
            arm = self.arm(item)
            near['mark'] = frozenset(row[:2] for row in self.lines(item) if not (arm and row[0] == 'implicit') and self._loud(item, *row[1:]))
        return near['mark']

    def _real(self, key, item, cut):
        """Настоящая вещь, по которой таблицу цен поправляют для item на месте key: того же класса, общих строк урона (_mark) с ней больше
        всего; из равных — оружие той же базы, а там — та, у которой лишних меньше. Вещи такого класса нет — надетая на этом месте. У оружия
        общая строка нужна хоть одна: у другого ножа и ошибка таблицы своя. Вещь, которой таблицы мало (_priced), о таблице ничего не говорит.
        None — поправлять не по чему."""
        near = self._seen(item)[2]
        got = near.get(('real', key, cut))
        if got is None or got[0] is not self._pins:
            arm, mine, best = self.arm(item), self._mark(item), None
            for it in self._pins.values():
                if it.get('cls_id') == item.get('cls_id') and self._priced(it, cut):
                    rows = self._mark(it)
                    like = (len(rows & mine), arm and self._blade(it, cut)[0] is self._blade(item, cut)[0], -len(rows))
                    if (like[0] or not arm) and (best is None or like > best[0]):
                        best = (like, it)
            real = best[1] if best else None if arm else self.dmg.item_at(key)
            got = near[('real', key, cut)] = (self._pins, real if real and self._priced(real, cut) else None)
        return got[1]

    def _fix(self, key, item, cut, rest):
        """Поправка таблицы цен на месте key — по настоящей вещи item: во сколько раз урон с ней по счёту больше, чем по таблице.
        Разошлись сильно (урон даёт то, чего в её строках нет) — None: таблице не верить."""
        sign = (key, id(item), cut, tuple(sorted((k, id(x)) for k, x in rest.items())))
        got = self._fixes.get(sign)
        if got is None or got[0] is not item:
            real, guess = self._dealt(key, item, cut, rest), self._guess(key, item, cut, rest)
            fix = real / guess if real and guess else 0.0
            if len(self._fixes) > LIMIT:
                self._fixes.clear()
            got = self._fixes[sign] = (item, fix if abs(fix - 1) <= (ARM_CLOSE if self.arm(item) else CLOSE) else None, rest)
        return got[1]

    def _guess(self, key, item, cut, rest, plus=None):
        """Урон героя с вещью item на месте key по таблице цен (pobcount.Prices, у оружия — Arms); plus — ещё свойства ({код: число})."""
        (sums, said), plus = self._sums(item, cut), plus or {}
        sign = (key, said, self._gives(item), tuple(sorted(plus.items())), tuple(sorted((k, id(x)) for k, x in rest.items())))
        got = self._table.get(sign)
        if got is None:
            if plus:
                sums = {c: sums.get(c, 0) + plus.get(c, 0) for c in {**sums, **plus}}
            if self.arm(item):
                base, quality, own = self._blade(item, cut)
                got = self.dmg.arms_at(key, item['cls_id'], rest).worth(base, quality, sums, own) if base else 0.0
            else:
                got = self.dmg.guess(key, sums, rest, item)
            if len(self._table) > LIMIT:
                self._table.clear()
            got = self._table[sign] = (got, rest)
        return got[0]

    @staticmethod
    def _gives(item):
        """Умения, которые даёт сама вещь, — для памяти таблицы цен (_guess): у двух белых посохов строк нет, а чары разные. У белой базы уровень умения
        не записан — он по уровню предмета."""
        got = tuple((g.get('skill'), g.get('level')) for g in item.get('grants') or () if isinstance(g, dict))
        return got and (item.get('ilvl'), *got)

    def _blade(self, item, cut):
        """Чем таблица цен знает само оружие item: (база, качество, встроенные строки, каких каталог не держит свойствами, — словами
        счёта). Белая база ('base') — без качества."""
        near = self._seen(item)[2]
        if ('blade', cut) not in near:
            pack = (self.cat.get('lang') or {}).get(item.get('lang')) or {}
            quality = 0 if cut == 'base' else itemstats._props(pack, item.get('plain'))[0].get('quality') or 0
            odd = {text for kind, text, _st, _whole in self.lines(item) if kind == 'implicit'}.intersection(self._odd(item, cut))
            near[('blade', cut)] = (herostats.item_base(self.cat, item), 1 + quality / 100.0,
                                    tuple(t for _kind, text, ours in (self.dmg.speech.lines(item) if odd else ()) if text in odd for t in ours))
        return near[('blade', cut)]

    def knows(self, code):
        got = self._know.get(code)
        if got is None:
            got = self._know[code] = bool((self.dmg.whole or not code.startswith('local_')) and self.dmg.knows(code))
        return got

    # --- строки вещи -------------------------------------------------------------------------------------------------

    def _whose(self, item):
        """Что решает, как читать строки вещи, кроме них самих: язык, класс, что у неё своё (itemstats.whose: «10% повышение
        скорости атаки» перчаток — скорость героя) и сколько узлов вокруг самоцвета (itemstats.in_radius). Раз на блок её свойств
        (строки plain): у вещей «Крафта» он один и тот же."""
        near = item.get('around')
        sign = (item.get('lang'), item.get('cls_id'), tuple(p.get('text') for p in item.get('plain') or ()))
        got = self._own.get(sign)
        if got is None:
            if len(self._own) > LIMIT:
                self._own.clear()
            nums = itemstats.whose(self.cat, item)
            got = self._own[sign] = sign[:2] + (frozenset(nums['have']), nums['arm'], nums['worn'])
        return got if near is None else got + (repr(near),)

    def _read(self, item, shape, text, values, fam, own):
        """Одна строка вещи кодами игры (heroinput.item_stats): ({код: число} — что счёт урона знает, все ли коды он знает; у строки,
        что меняет саму вещь (её броню), кодов героя нет, и незнакомого в ней тоже, а у оружия (_arms) и такие — урон героя. own — _whose
        этой вещи."""
        sign = (own, fam, shape, tuple(values or ()))
        got = self._line.get(sign)
        if got is None:
            one = dict(item, mods=[{'fam': fam, 'shapes': [shape], 'lines': [text], 'values': [values]}])
            if (item.get('around') or {}).get('nodes'):
                one['around'] = dict(item['around'], nodes=())      # разница в самих узлах — не этой строки: _sums
            st = heroinput.item_stats(self.cat, one, own=True)[0]
            arms = self._arms(own[1])
            hero = {c: v for c, v in st.items() if arms or not c.startswith('local_')}
            mine = {c: v for c, v in hero.items() if self.knows(c)}
            if len(self._line) > LIMIT:
                self._line.clear()
            got = self._line[sign] = (mine, bool(st) and len(mine) == len(hero))
        return got

    def _seen(self, item):
        """Запись вещи в памяти счёта — раз на вещь: (сама вещь, её строки — lines, их суммы — _sums)."""
        got = self._items.get(id(item))
        if got is not None and got[0] is item:
            return got
        out, own = [], self._whose(item)
        for m in item.get('mods') or ():
            for shape, text, values in zip(m.get('shapes') or (), m.get('lines') or (), m.get('values') or ()):
                out.append((m.get('kind'), text) + self._read(item, shape, text, values, m.get('fam'), own))
        if len(self._items) > ITEMS:
            self._items.clear()
        got = self._items[id(item)] = (item, out, {})
        return got

    def _loud(self, item, text, codes, whole):
        """Может ли строка вещи (_read) изменить урон героя: сама, рядом с другими («увеличение урона от огня» — с огнём на той же
        вещи) или словами, которых каталог не держит свойством. Прежний счёт складывает всё, что знает, — любая такая."""
        if not self.dmg.whole:
            return bool(codes)
        return (any(self.moves((c,)) or self.dmg.beside_others((c,)) for c in codes)
                or not whole and bool(self.dmg.odd(item, [text])))

    def hears(self, item, m):
        """Может ли строка m предмета item изменить урон этого героя — хоть в чём-то (_loud): «Крафту» — какие строки предмета
        сравнение не слышит."""
        if not self._counts(item.get('cls_id')):
            return False
        own = self._whose(item)
        return any(self._loud(item, text, *self._read(item, shape, text, values, m.get('fam'), own))
                   for shape, text, values in zip(m.get('shapes') or (), m.get('lines') or (), m.get('values') or ()))

    def lines(self, item):
        """Строки вещи: [(вид, текст, коды, все ли знакомы)]."""
        return self._seen(item)[1]

    @staticmethod
    def _kept(kind, cut):
        """Идёт ли строка такого вида в счёт: cut 'bare' — вещь без вставок в гнёздах, 'base' — одна её база, None — как есть."""
        return kind == 'implicit' if cut == 'base' else kind != 'rune' if cut == 'bare' else True

    def _sums(self, item, cut):
        """Что вещь даёт урону: ({код игры: сумма}, подпись — они же, строки, которых счёт не знает свойствами, и у оружия — база с
        качеством) — раз на вещь."""
        if not item:
            return {}, ()
        _item, rows, near = self._seen(item)
        if cut not in near:
            out, odd = {}, []
            for kind, text, st, whole in rows:
                if self._kept(kind, cut):
                    for c, v in st.items():
                        out[c] = out.get(c, 0) + v
                    if not whole:
                        odd.append(text)
            # самоцвет в гнезде меняет сами узлы вокруг него (jewelradius.seated): таблица цен меряет место от пустого гнезда
            for c, v in ((item.get('around') or {}).get('alone' if self.dmg.whole else 'nodes') or ()) if cut != 'base' else ():
                if self.knows(c):
                    out[c] = out.get(c, 0) + v
            blade = ()
            if self.arm(item):
                base, quality, _own = self._blade(item, cut)
                blade = (id(base), quality),        # запись каталога: одним названием зовут и две разные базы
            near[cut] = out, tuple(sorted(out.items())) + tuple(sorted(odd)) + blade
        return near[cut]

    def _odd(self, item, cut=None):
        """Строки вещи, которых каталог не держит свойствами урона, а урон они меняют (у уникальных вещей). Раз на вещь."""
        near = self._seen(item)[2]
        got = near.get(('odd', cut))
        if got is None:
            texts = [text for kind, text, _st, whole in self.lines(item) if not whole and self._kept(kind, cut)]
            got = near[('odd', cut)] = self.dmg.odd(item, texts) if texts else []
        return got

    def codes(self, item, cut=None):
        """Что вещь даёт урону: {код игры: сумма}."""
        return self._sums(item, cut)[0]

    def cut(self, item, cut):
        """Сама вещь без вставок ('bare') или одной базой ('base'; белое оружие — и без качества); строк, что уходят, нет — она же. Раз на
        вещь."""
        if not item or cut is None:
            return item
        near = self._seen(item)[2]
        if ('item', cut) not in near:
            mods = [m for m in item.get('mods') or () if self._kept(m.get('kind'), cut)]
            got = item if len(mods) == len(item.get('mods') or ()) else dict(item, mods=mods)
            if cut == 'base' and self.arm(item):
                got = pobcount.Made((k, v) for k, v in self.dmg.said(got).items() if k != 'quality')
            near[('item', cut)] = got
        return near[('item', cut)]

    # --- урон героя --------------------------------------------------------------------------------------------------

    def _in_hands(self, key):
        return key in (self.dmg.keys.get('weapon'), self.dmg.keys.get('offhand'))

    def dps(self, key, item, cut=None, rest=None, dex=None, plus=None, quick=False):
        """Урон героя в секунду с вещью item на месте key: rest — {место: вещь} там, где надето не то, что у счёта (второй
        руки нет при двуручном, мир «Крафта»), dex — ловкость героя, plus — ещё строки ({код: число}). quick — вещь из перебора
        «Крафта»: хватит таблицы цен с поправкой настоящей вещи. None — такой вещи счёт не знает."""
        key, rest = self._at(key, item, rest or {})
        return self._dealt(key, item, cut, rest, dex, plus, quick)

    def _dealt(self, key, item, cut, rest, dex=None, plus=None, quick=False):
        """dps: место key и остальное rest — те, что у счёта на деле."""
        d, plus = self.dmg, plus or {}
        if quick and item and d.guess and item.get('cls_id') in weapons(self.cat) and not self._fights(key, item['cls_id'], rest):
            return 0.0                          # что на таком оружии ни сделай, умение героя с ним не работает
        if quick and item and d.guess and self._priced(item, cut) and not d.owns(item):
            real, arm = self._real(key, item, cut), self.arm(item)
            fix = self._fix(key, real, cut, rest) if real else 1.0
            guess = self._guess(key, item, cut, rest, plus) if arm or fix is not None else None
            if arm and not guess:               # такой базы счёт не знает
                return None
            if fix is not None:
                return d.still(fix * guess, {key, *rest})
        dex = dex if dex is not None and d.aims else None
        # прежний счёт читает у вещи одни её свойства — вещи с теми же свойствами для него одна; Path of Building — всю вещь
        mine = (id(item) if d.whole else (self._sums(item, cut)[1], item.get('cls_id'),
                                          repr(herostats.signature(item)) if self._in_hands(key) else None)) if item else None
        sign = (key, mine, cut, dex, tuple(sorted((k, id(x)) for k, x in rest.items())), tuple(sorted(plus.items())))
        got = self._dps.get(sign)
        if got is None or d.whole and got[1] is not item:
            if len(self._dps) > LIMIT:
                self._dps.clear()
            # вещи — в записи: их id, пока они живы, никому другому не достанется
            got = self._dps[sign] = (d.damage(swap=dict(rest, **{key: self.cut(item, cut)}), dex=dex, plus=plus), item, rest)
        return got[0]

    def _priced(self, item, cut):
        """Хватит ли вещи таблицы цен: урон дают одни её свойства, а не строки, которых каталог свойствами не держит (у оружия такие,
        встроенные в базу, таблица знает: _blade)."""
        odd = self._odd(item, cut)
        return not odd or self.arm(item) and not {text for kind, text, _st, _whole in self.lines(item) if kind != 'implicit'}.intersection(odd)

    def rest(self, key, worn, places, gone=()):
        """Где надетое в этом сравнении (worn — память надетого, places — места плана) не то, что у счёта: ({место: вещь}
        до замены, то же после неё — без вещей gone, что уходят вместе с вещью слота)."""
        out = {}
        if self._places is None:
            self._places = tuple(k for k in self.dmg.worn if self.on(k))
        for k in self._places:
            if k == key or not (k in worn or k in places):
                continue
            it = (worn.get(k) or {}).get('item')
            if it is not self.dmg.item_at(k) and not self.dmg.same(k, it):
                out[k] = it
        return out, dict(out, **{k: None for k in gone if k in self.dmg.worn}) if gone else out

    # --- что в него входит --------------------------------------------------------------------------------------------

    def _codes_of(self, sid):
        """Коды игры стата таблицы (свойства самой вещи — только те, что бывают на оружии), когда счёт урона знает их все; иначе — ()."""
        out = self._codes.get(sid)
        if out is None:
            got = [c for c in itemstats.game_ids(self.table.get(sid) or {}) if not c.startswith('local_') or c in own_codes(self.cat) and self.knows(c)]
            out = self._codes[sid] = tuple(sorted(got)) if got and all(self.knows(c) for c in got) else ()
        return out

    def _hero_codes(self, sid):
        """Из них те, что можно дать самому герою строкой, а не оружию."""
        return [c for c in self._codes_of(sid) if not c.startswith('local_')]

    def moves(self, codes):
        """Меняют ли урон этого героя свойства игры codes: 1 — прибавка меняет; -1 — только убыль (меткость, которой уже
        с запасом); 0 — нет. Собственное свойство оружия — на том, что у героя в руках."""
        mine = [c for c in codes if not c.startswith('local_')]
        if len(mine) < len(codes) and any(self._sharpens(c) for c in codes if c.startswith('local_')):
            return 1
        return self.dmg.moves(mine) if mine else 0

    def _sharpens(self, code):
        """Меняет ли урон героя собственное свойство оружия code — хоть на одном из надетых."""
        got = self._ways.get((code,))
        if got is None:
            if self._held is None:
                worn = [(k, (e or {}).get('item')) for k, e in sorted(self.dmg.worn.items())]
                self._held = [(k, it['cls_id']) for k, it in worn if self.arm(it) and self.on(k, (it['cls_id'],))]
            got = self._ways[(code,)] = any(self.dmg.arms_at(k, cls, {}).moves(weapondmg.number_of(code)) for k, cls in self._held)
        return got

    def deals(self, codes, cls=None):
        """Прибавит ли урона этому герою хоть одно из свойств игры codes (строка предмета или запись страницы весов) на вещи класса
        cls (None — любого). Собственные свойства — только у оружия со своим уроном; прежний счёт оружия не меряет."""
        arms = self.dmg.whole if cls is None else self._arms(cls)
        return self._counts(cls) and any(self.moves((c,)) > 0 for c in codes if (arms or not c.startswith('local_')) and self.knows(c))

    def ids(self, item, m):
        """Свойства игры строки m предмета item, что счёт урона знает."""
        own = self._whose(item)
        return {c for shape, text, values in zip(m.get('shapes') or (), m.get('lines') or (), m.get('values') or ())
                for c in self._read(item, shape, text, values, m.get('fam'), own)[0]}

    def deals_on(self, item, m):
        """Меняет ли урон этого героя строка m предмета item — прибавкой или своей убылью (меткость, которой хватает)."""
        return self._counts(item.get('cls_id')) and any(self.moves((c,)) for c in self.ids(item, m))

    def live(self, sid):
        """Меняет ли урон этого героя стат таблицы sid (moves)."""
        got = self._ways.get(sid)
        if got is None:
            got = self._ways[sid] = self.moves(self._codes_of(sid))
        return got

    def part(self, sid):
        """Как стат таблицы sid входит в урон героя: 1 — его прибавка урон меняет, 0 — нет, -1 — решает разница двух вещей (sunk)."""
        way = self._part.get(sid)
        if way is None:
            way = self.live(sid)
            way = self._part[sid] = -1 if not way and self.dmg.beside_others(self._codes_of(sid)) else way
        return way

    def idle(self, sid):
        """Стат таблицы sid нужен одному урону, а урона этому герою не прибавит: меткость, которой ему хватает, «увеличение урона от огня» без
        огня, урон оружия у того, кто бьёт щитом."""
        got = self._codes_of(sid)
        return bool(got) and self.live(sid) <= 0 and all(self._harms(c) for c in got)

    def _harms(self, code):
        """Нужно ли свойство игры code одному урону. Собственное свойство оружия — если это число его удара, скорости или крита
        (weapondmg.number_of) либо такое же свойство героя."""
        if not code.startswith('local_'):
            return known(self.cat, code)
        return weapondmg.number_of(code) != code or known(self.cat, code[len('local_'):])

    def level(self, sid):
        """Уровень ли умений стат таблицы sid («+# к уровню всех умений приспешников», «Уровень дарованного умения»). Он даёт не один
        урон: порогом плана он решает сам (herostats.compare), а поставленный в «решают по порядку» — когда он alone."""
        got = self._codes_of(sid)
        return self._given(sid) or bool(got) and all(heroinput.RE_LEVEL.search(c) for c in got)

    def _given(self, sid):
        """Уровень умения, которое дарует сам предмет (стат granted): строкой игры герою его не дать."""
        return bool((self.table.get(sid) or {}).get('granted'))

    def _lifts(self, key, pair, cut, rest, dex=None):
        """Меняет ли урон героя уровень умения, которое дарует предмет пары pair на месте key. Счёт берёт его с самого предмета,
        поэтому меряют тот же предмет с уровнем другого, а у другого умения с уровнем нет — без умения. Помнится на пару
        уровней: остальные строки предмета ответа не меняют."""
        if not self.dmg.whole:
            return False
        have = [sorted(gamedata.grants_now(self.cat, it)) for it in pair]
        if have[0] == have[1]:
            return False
        others = tuple(sorted((k, (x or {}).get('cls_id') or '') for k, x in (rest or {}).items()))
        sign = ('lifts', str(self), key, tuple(have[0]), tuple(have[1]), others)
        got = self._ways.get(sign)
        if got is None:
            got = False
            for it, mine, other in zip(pair, have, reversed(have)):
                if mine and not got:
                    near, top = dict(other), max((n for _skill, n in other), default=None)
                    twin = dict(it, grants=[{'skill': skill, 'level': near.get(skill, top)} for skill, _n in mine] if other else [])
                    got = not self._even(*(self.dps(key, x, cut, rest, dex) for x in (it, twin)))
            self._ways[sign] = got
        return got

    def alone(self, sid):
        """Решает ли уровень умений sid своей строкой, когда план поставил его в «решают по порядку» (herostats.by_level). У героя, чей
        урон — приспешники, — нет: первым план назвал его ради их урона, и решает этот урон, как у крита и скорости (ahead)."""
        return self.level(sid) and not (getattr(self.dmg, 'by', None) in ('minion', 'command') and (self._given(sid) or self.live(sid) > 0))

    def stats(self, key=None):
        """Все статы таблицы, прибавка которых меняет урон этого героя; key — на вещи этого места: урон самого оружия — только в руках."""
        if self._all is None:
            self._all = frozenset(sid for sid in self.table if self.live(sid) > 0)
        return self._all if key is None or self._in_hands(key) else frozenset(sid for sid in self._all if self._hero_codes(sid))

    def sunk(self, stats, key, pair, cut, rest=None, dex=None, quick=False):
        """Статы из stats, что в этом сравнении уже внутри урона героя: прибавка каждого его меняет или его меняет сама разница
        двух вещей pair — меткость, которой с новой вещью перестанет хватать; «увеличение урона от огня» рядом с огнём той же
        вещи."""
        out, was, then = set(), None, None
        for sid in stats:
            way = self._lifts(key, pair, cut, rest, dex) if self._given(sid) else self.part(sid)
            if way < 0:
                was, then = was if was is not None else self.codes(pair[0], cut), then if then is not None else self.codes(pair[1], cut)
                plus = {c: then.get(c, 0) - was.get(c, 0) for c in self._hero_codes(sid) if then.get(c, 0) != was.get(c, 0)}
                way = bool(plus) and any(
                    not self._even(self.dps(key, it, cut, rest, dex, {c: v * k for c, v in plus.items()}, quick), self.dps(key, it, cut, rest, dex, None, quick))
                    for it, k in ((pair[0], 1), (pair[1], -1)))
            if way:
                out.add(sid)
        return out

    @staticmethod
    def _even(a, b):
        return a == b or a is not None and b is not None and abs(a - b) <= SAME * max(abs(a), abs(b))

    def share(self, stats, key, pair, cut, rest, dex, unit, quick=False):
        """Какую часть разницы урона двух вещей pair дают одни статы stats — долей лучшего аффикса (unit), как d строки. None — всю:
        среди статов — урон самого оружия."""
        if any((self.table.get(sid) or {}).get(weapondmg.KEY) for sid in stats) and any(map(self.arm, pair)):
            return None
        was, then = self.codes(pair[0], cut), self.codes(pair[1], cut)
        plus = {c: then.get(c, 0) - was.get(c, 0) for sid in stats for c in self._codes_of(sid) if then.get(c, 0) != was.get(c, 0)}
        if any(c.startswith('local_') for c in plus):       # свойства самого оружия героем не добавить — только таблицей
            at, near = self._at(key, pair[0], rest)
            now, new = (self._guess(at, pair[0], cut, near, x) if self.arm(pair[0]) else None for x in (None, plus))
        else:
            now = self.dps(key, pair[0], cut, rest, dex, None, quick)
            new = self.dps(key, pair[0], cut, rest, dex, plus, quick) if plus else now
        return self.degree(now, new, unit) if plus and now and new else 0.0

    def told(self, items):
        """Что в этих вещах уже внутри урона героя — окну, чтобы не звать «не в счёт»: {stats — статы таблицы, lines — строки
        текстом}. items — [(вещь, какие её строки в счёте (cut), место, что ещё надето не так, как у счёта)]."""
        got = [self._inside(*x) for x in items]
        return {'stats': sorted(self.stats().union(*(st for _lines, st in got))), 'lines': sorted(set().union(*(lines for lines, _st in got)))}

    def _inside(self, item, cut, key, rest):
        """(Строки вещи item, что внутри урона героя с ней на месте key, статы). Одни строки меняют урон и нынешнему герою (moves). Другие
        работают только вместе с самой вещью: урон и скорость копья у того, кто сейчас бьёт не оружием, урон приспешников на скипетре,
        который их и дарует, «увеличение урона от огня» с огнём той же вещи, — без такой строки урон с вещью другой. Стат — уровень
        умения, которое вещь дарует, когда без этого умения урон с нею другой: скелеты скипетра бьют."""
        (key, rest), near = self._at(key, item, rest or {}), self._seen(item)[2]
        sign = ('inside', cut, key, tuple(sorted((k, id(x)) for k, x in rest.items())))
        if sign not in near:
            rows, odd = [row[1:] for row in self.lines(item) if self._kept(row[0], cut)], self._odd(item, cut)
            got = {text for text, st, whole in rows if text in odd or whole and any(self.moves((c,)) > 0 for c in st)}
            doubt = [text for text, _st, _whole in rows if text not in got]
            full, one = self._dealt(key, item, cut, rest), {text: self._less(item, (text,)) for text in doubt}
            other = lambda less: not self._even(full, self._dealt(key, less, cut, rest))         # noqa: E731
            if doubt and other(self._less(item, doubt)):
                if self.dmg.whole:          # порознь — одним вопросом: ответы счёт помнит
                    self.dmg.many([(dict(rest, **{key: self.cut(less, cut)}), None, None) for less in one.values()])
                got.update(text for text, less in one.items() if other(less))
            lent = self.dmg.whole and gamedata.grants_now(self.cat, item) and other(dict(item, grants=[]))
            # вещи rest — в записи: их id, пока она жива, никому другому не достанется
            near[sign] = got, {sid for sid in self.table if self._given(sid)} if lent else set(), rest
        return near[sign][:2]

    @staticmethod
    def _less(item, texts):
        """Вещь без строк texts."""
        mods = []
        for m in item.get('mods') or ():
            keep = [n for n, text in enumerate(m.get('lines') or ()) if text not in texts]
            mods.append(dict(m, **{f: [m[f][n] for n in keep] for f in ('lines', 'shapes', 'values') if f in m}))
        return dict(item, mods=mods)

    # --- из чего он складывается --------------------------------------------------------------------------------------

    def _giving(self, item):
        """Строки вещи, что могут дать урону героя своё, — кроме вставок: их ставят заново у обеих сторон (runeset). {(чем строка узнаётся
        на другой вещи — её свойства игры, нет их — она сама; какая она такая по счёту): (номер свойства, номер строки в нём, текст, числа)}.
        Раз на вещь."""
        if not item:
            return {}
        near = self._seen(item)[2]
        if 'giving' not in near:
            got, rows = {}, iter(self.lines(item))
            for n, m in enumerate(item.get('mods') or ()):
                for i in range(min(len(m.get(f) or ()) for f in ('shapes', 'lines', 'values'))):
                    kind, text, st, whole = next(rows)
                    if kind == 'rune' or not (any(self.moves((c,)) or self.dmg.beside_others((c,)) for c in st) or self.dmg.whole and not whole):
                        continue
                    mark = tuple(sorted(st)) if whole and st else text
                    got[(mark, next(k for k in itertools.count() if (mark, k) not in got))] = n, i, text, st
            near['giving'] = got
        return near['giving']

    @staticmethod
    def _swapped(item, seat, other=None):
        """Вещь item без строки seat (_giving), а с other — (вещь, её строка) — с этой строкой вместо неё."""
        def part(it, at, only):         # свойство, где стоит строка at: она одна или все, кроме неё
            m = it['mods'][at[0]]
            return dict(m, **{f: [x for i, x in enumerate(m[f]) if (i == at[1]) == only] for f in ('lines', 'shapes', 'values') if f in m})
        mods = [part(item, seat, False) if n == seat[0] else m for n, m in enumerate(item['mods'])]
        return dict(item, mods=mods + ([part(*other, True)] if other else []))

    def _frames(self, key, was, new, gone):
        """То же о самом оружии, без его строк: чужие в нём одна база или одно качество. Вместо одноручного и второй руки (gone) встаёт
        двуручное — меряют на нём, с базой прежнего: с двуручной базой второй руки не держат."""
        side, full, other = (1, new, was) if gone else (0, was, new)
        mine, its = self.dmg.said(full), self.dmg.said(other)
        level = lambda it: self.dmg.said(it).get('quality') or 0                # noqa: E731
        for keys, whose in ((('base', 'id'), {'base': (was, new)}), (('quality',), {'quality': (level(was), level(new))})):
            if any(mine.get(k) != its.get(k) for k in keys):
                twin = pobcount.Twin({k: x for k, x in mine.items() if k not in keys})
                twin.update((k, its[k]) for k in keys if k in its)
                yield side, key, full, twin, whose

    def _tries(self, key, pair, rest, gone):
        """Чем меряют доли строк (shares): [(чья это сторона: 0 — надетого, 1 — новой вещи; место; вещь; она же без строки; чьи это строки —
        [(вещь, текст)], (умение, уровень до, уровень после), у оружия ещё {base: (вещь, вещь)} и {quality: (было, стало)})]. Раз на пару вещей."""
        (was, new), near = pair, self._seen(pair[1])[2]
        sign = ('tries', key, id(was), tuple(tuple(sorted((k, id(x)) for k, x in r.items())) for r in rest), tuple(gone))
        if sign not in near:
            had, got, out = self._giving(was), self._giving(new), []
            for mark, seat in had.items():
                to = got.get(mark)
                if to is None:
                    out.append((0, key, was, self._swapped(was, seat), [(was, seat[2])]))
                elif to[3] != seat[3]:          # свойство есть на обеих: одна строка — сколько меняет другое число
                    out.append((0, key, was, self._swapped(was, seat, (new, to)), [(was, seat[2]), (new, to[2])]))
            out += [(1, key, new, self._swapped(new, seat), [(new, seat[2])]) for mark, seat in got.items() if mark not in had]
            for k in gone:                      # с надетой уходит и вещь другой руки
                it = rest[0][k] if k in rest[0] else self.dmg.item_at(k)
                out += [(0, k, it, self._swapped(it, seat), [(it, seat[2])]) for seat in self._giving(it).values()]
                gives = gamedata.grants_now(self.cat, it) if it and self.dmg.whole else ()
                out += [(0, k, it, dict(it, grants=[{'skill': s, 'level': x} for s, x in gives if s != skill]), (skill, n, None)) for skill, n in gives]
            gives = [gamedata.grants_now(self.cat, it) if it and self.dmg.whole else [] for it in pair]
            for side, it in enumerate(pair):
                there = dict(gives[1 - side])
                for skill, n in gives[side]:
                    to = there.get(skill)
                    if to == n or side and to is not None:
                        continue
                    twin = [{'skill': s, 'level': to if s == skill else x} for s, x in gives[side] if s != skill or to is not None]
                    out.append((side, key, it, dict(it, grants=twin), (skill, *((None, n) if side else (n, to)))))
            if self.arm(was) and self.arm(new):
                out += self._frames(key, was, new, gone)
            near[sign] = out, was, rest         # их id, пока запись жива, никому другому не достанется
        return near[sign][0]

    def share_asks(self, key, pair, rest, gone=()):
        """О чём shares спросит счёт — вопросами Count.many. Прежний счёт отвечает сразу — пусто."""
        tries = self._tries(key, pair, rest, gone) if self.dmg.whole else ()
        seats = [(*self._at(k, full, rest[side]), full, less) for side, k, full, less, _whose in tries]
        return [(dict(near, **{k: it}), None, None) for k, near, *both in seats for it in both]

    def shares(self, key, pair, rest, gone=()):
        """Из чего разница «Урона героя» вещей pair (надетая и новая; None — пусто) на месте key: что герою даёт каждая их строка. У надетой —
        сколько он без строки теряет, у новой — сколько с нею получает, а свойство, что есть на обеих, — сколько меняет его другое число; у
        оружия — ещё сколько меняют его база и качество («расшифровка обязана объяснять число»: ведущая, 2026-12-30). Вещи —
        как есть, со своими вставками: с ними герой и потеряет. Доли перемножаются, их сумма — не вся разница. rest — что ещё надето иначе до
        замены и после неё (Meter.rest), gone — места, чьи вещи уходят с надетой.

        [(доля — −0.25; None — без строки урона нет вовсе: такие последними; чьи строки — _tries)], большие первыми, от SEEN. С одной из вещей урона нет — главное
        умение с нею не работает, и дело не в строках: пусто. Счёт ещё не ответил (share_asks) — None: ждать его здесь не станут."""
        if self.dmg.whole and not self.dmg.has(self.share_asks(key, pair, rest, gone)):
            return None
        out = []
        for side, k, full, less, whose in self._tries(key, pair, rest, gone):
            at, near = self._at(k, full, rest[side])
            a, b = (self._dealt(at, it, None, near) for it in (full, less))
            if not a:
                return []
            if b is None:
                continue
            share = b / a - 1 if not side else a / b - 1 if b > 0 else None
            if share is None or abs(share) >= SEEN:
                out.append((share, whose))
        return sorted(out, key=lambda x: -abs(x[0] or 0))

    @staticmethod
    def words(cat):
        """Каталог cat для слов: у каждого свойства игры, что бывает на вещах аффиксом, есть имя — строка игры. План знает не все: без
        имени строка «#% повышение шанса критического удара» звалась бы «уроном героя», а «+#% к максимальному сопротивлению огню»
        (она лишь поднимает предел, capUp) — «сопротивлением огню». Раз на каталог; считают прежним."""
        got = cat.get('_damage_words')
        if got is None:
            table = (cat.get('stats') or {}).get('stats') or {}
            have = set().union(*(itemstats.game_ids(st) - set(st.get('capUp') or ()) for st in table.values()))
            more = [pid for pid, key in sorted(gamedata.prop_ids(cat).items()) if have.isdisjoint(key.split())]
            got = cat['_damage_words'] = gamedata.with_stats(cat, None, more)[0]
        return got

    # --- мера --------------------------------------------------------------------------------------------------------

    def _families(self):
        """Семейства аффиксов со свойствами героя или самого оружия: [(семейство, [(номер числа, код)])] — раз на каталог."""
        got = self.cat.get('_damage_mods')
        if got is None:
            rows = ((fam, [(j, c) for j, c in enumerate(fam.get('stats') or ()) if not c.startswith('local_') or c in own_codes(self.cat)])
                    for fam in (self.cat.get('mods') or {}).values())
            got = self.cat['_damage_mods'] = [(fam, mine) for fam, mine in rows if mine]
        return got

    def _tags(self, item):
        """Метки базы вещи — по ним игра решает, каким аффиксам на ней быть."""
        return tuple((herostats.item_base(self.cat, item) or {}).get('tags') or item.get('tags') or ())

    def best(self, tags, ilvl=None):
        """Во сколько раз больше урона у героя с лучшим ОДНИМ аффиксом урона, какой бывает на базе с такими метками (верх ступени
        на вещи уровня ilvl). 1.0 — таких аффиксов на ней нет."""
        if (tags, ilvl) not in self._best:
            self._best[(tags, ilvl)] = max(self._with(self._tops(tags, ilvl)) + [1.0])
        return self._best[(tags, ilvl)]

    def _tops(self, tags, ilvl, arms=False):
        """Лучшие аффиксы урона на базе с метками tags: [(коды, числа верха ступени на вещи уровня ilvl)]; arms — и урона самого оружия."""
        tops = {}
        for fam, mine in self._families():
            got = gamedata.tiers(fam, list(tags))
            ok = [t for t in got if ilvl is None or (t.get('level') or 0) <= ilvl] or got[:1]
            mine = [(j, c) for j, c in mine if (arms or not c.startswith('local_')) and self.knows(c) and self.moves((c,)) > 0] if ok else ()
            if mine:
                top = tops.setdefault(tuple(c for _j, c in mine), [0] * len(mine))
                for n, (j, _c) in enumerate(mine):
                    top[n] = max(top[n], ok[-1]['vals'][j][1] or 0)
        return [(cs, tuple(top)) for cs, top in tops.items()]

    def _best_arm(self, key, item, ilvl, gone=()):
        """То же для оружия item на месте key: во сколько раз больше урона с лучшим ОДНИМ аффиксом на белом оружии его базы. gone — места,
        чьи вещи уходят с ним: рядом со второй булавой, которую двуручная снимет, её аффикс прибавил бы меньше."""
        base = herostats.item_base(self.cat, item)
        key, rest = self._at(key, item, {k: None for k in gone if k in self.dmg.worn})
        sign = (key, id(base), ilvl, tuple(sorted((k, id(x)) for k, x in rest.items())))
        if sign not in self._best:
            table, asks = self.dmg.arms_at(key, item['cls_id'], rest), [dict(zip(*x)) for x in self._tops(self._tags(item), ilvl, True)]
            white = table.worth(base, 1.0, {}) if base else 0
            if white:
                table.prepare([table.rows(base, 1.0, x) for x in asks])
            self._best[sign] = max([table.worth(base, 1.0, x) / white for x in asks if white] + [1.0])
        return self._best[sign]

    def _with(self, asks):
        """Во сколько раз больше урона у героя с прибавкой values свойств codes — на каждую из asks: [(codes, values)]."""
        new = [x for x in dict.fromkeys(asks) if x not in self._one]
        self._one.update(zip(new, self.dmg.times([dict(zip(*x)) for x in new]) if new else ()))
        return [self._one[x] for x in asks]

    def unit(self, items, specs=None, ilvl=None, key=None, gone=()):
        """Мера «одного аффикса» для урона героя — во сколько раз он вырастет. specs — базы, каких план ждёт в слоте (описания из
        плана), когда список слота урон ищет: с лучшим аффиксом урона на них и на базах самих вещей items, но не меньше
        herostats.ARM_NOTED процентов: аффикс слабее — не целый. None — список урона не ищет: чтобы хватило на invest.BEST зон. Оружие
        (key — его место) — лучшим аффиксом на базах самих вещей; items — надетая и новая, gone — места, чьи вещи уходят с новой."""
        if specs is not None and any(map(self.arm, items)):
            return max([1 + herostats.ARM_NOTED / 100.0]
                       + [self._best_arm(key, it, ilvl, gone if n else ()) for n, it in enumerate(items) if self.arm(it)])
        if specs is not None:
            plan = ('plan', tuple(specs), ilvl)
            if plan not in self._best:
                self._best[plan] = max([self.best(tuple(t), ilvl) for x in specs for t in gamedata.tag_sets(self.cat, x)]
                                       + [1 + herostats.ARM_NOTED / 100.0])
            return max([self._best[plan]] + [self.best(self._tags(it), ilvl) for it in items if it])
        life, zone = self.dmg.levels.get('life') or (), self.dmg.zone
        lo, hi = max(1, zone - AROUND), min(len(life), zone + AROUND)
        grow = life[hi - 1] / float(life[lo - 1]) if hi > lo and life[lo - 1] else 1.0
        return grow ** (invest.BEST / (hi - lo)) if grow > 1 else 1.1

    def without(self, names=None):
        """Без чьего урона «Урон героя» — подписью его строки: «без «Компаньон: Роа-альбинос»»; names — чары, что срабатывают сами и в числа этой
        строки не вошли (Count.told), None — о нынешнем герое. Весь — пусто."""
        names = names if names is None else tuple(names)
        if names not in self._notes:
            lost = named(self.dmg.hin['skills'], self.dmg.without if names is None else self.dmg.unknown, names or ())
            self._notes[names] = tr('без %s') % i18n.quoted(lost) if lost else ''
        return self._notes[names]

    note = property(without)

    @staticmethod
    def sure(now, new):
        """Урон с той и с другой вещью, когда одна из них даёт чары, что срабатывают сами (pobcount.Dealt.loose): как часто — счёт не знает.
        Прибавку меряют против наибольшего урона с прежней, убыль — наибольшим с новой: (было, стало, каких таких чар в этих числах нет).
        None — больше урона или меньше, зависит от того, как часто они сработают."""
        had, got = (getattr(x, 'loose', None) or {} for x in (now, new))
        was, will = now + sum(v for k, v in had.items() if k not in got), new + sum(v for k, v in got.items() if k not in had)
        return (was, new, got) if was <= new else (now, will, had) if will <= now else None

    @staticmethod
    def times(now, new):
        """Во сколько раз урон другой — не больше чем в FAR."""
        return min(FAR, max(1 / FAR, new / now if now > 0 else FAR if new > 0 else 1.0))

    def degree(self, now, new, unit):
        """Разница урона в долях лучшего аффикса unit (во сколько раз урон с ним больше): степенью."""
        return math.log(self.times(now, new)) / math.log(unit)

    def line(self, now, new, unit, loose=None):
        """Строка «Урон героя»: now и new — урон с той и с другой вещью, rel — на сколько процентов он другой, worth — то же
        без округления (логарифм, как у живучести: toughness.worth), d — доля лучшего аффикса (unit). Разницы, которую видно (десятая процента), нет — delta 0.
        stops — с одной из вещей урона нет вовсе: главное умение с ней не работает (herostats.tally). loose — чары, каких в этих
        числах нет (sure)."""
        a, b = weapondmg.seen(now), weapondmg.seen(new)
        rel = 100.0 * ((new / now if now > 0 else self.times(now, new)) - 1)
        rel = int(round(rel)) if abs(rel) >= 1 else round(rel, 1)
        if not rel or a == b:
            a, rel = b, 0
        name, stops, sub = tr('Урон героя'), {'stops': True} if (now > 0) != (new > 0) else {}, self.without(self.dmg.told(loose or {}, max(now, new)))
        return {'id': herostats.DAMAGE, 'now': a, 'new': b, 'unit': '', 'cap': None, 'arm': True, 'rel': rel, 'name': name, 'short': name,
                **({'sub': sub} if sub else {}),
                'worth': round(math.log(self.times(now, new)), 4) if rel else 0, 'd': round(self.degree(now, new, unit), 2) if rel else 0,
                'delta': (rel > 0) - (rel < 0), **stops}


class Moved(Meter):
    """Счёт урона, когда надетое на месте main перекладывают на место off, а на main встаёт другая вещь: копьё — в основную руку,
    скипетр — во вторую. Сравнение видит в этом обычную замену: на main — то, что уходит (вещь второй руки had), на off — item,
    что остаётся. Где вещи на деле, знает он: рядом с item во второй руке (beside: класс или вещь -> встанет ли) щит держат там
    же, где держали, — и тогда item в основной; а копьё — в основной, и тогда item во второй."""

    def __init__(self, meter, main, off, item, had, beside):
        self.__dict__.update(meter.__dict__)
        self.meter, self.main, self.off, self.item, self.had, self.beside = meter, main, off, item, had, beside
        self._sign, self._places = str(meter) + ':moved', None

    @property
    def _pins(self):
        return self.meter._pins         # настоящие вещи меняются, а он живёт, пока герой тот же

    @_pins.setter
    def _pins(self, _pins):
        pass

    def _open(self, key):
        return all(Meter._open(self, k) for k in ((self.main, self.off) if key in (self.main, self.off) else (key,)))

    def _counts(self, cls):
        return self.meter._counts(cls)

    def _sharpens(self, code):
        return self.meter._sharpens(code)

    def _at(self, key, what, rest):
        near = {k: x for k, x in rest.items() if k not in (self.main, self.off)}
        one = what if key == self.main else rest.get(self.main, self.had)
        two = what if key == self.off else rest.get(self.off, self.item)
        places = (self.off, self.main) if one is None or self.beside(one) else (self.main, self.off)
        near.update((k, x) for k, x, seat in zip(places, (one, two), (self.main, self.off))
                    if seat != key and x is not self.dmg.item_at(k))
        return places[0] if key == self.main else places[1] if key == self.off else key, near
