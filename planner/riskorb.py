# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Блок «Рискнуть» страницы «Крафт»: чем для героя кончится «Божественная сфера (Divine Orb)» или «Сфера ваал (Vaal Orb)» на надетой вещи, в которой
больше нечего делать (слова автора 31.12.2026: «в крафте говорить когда уже все готова как предупреждение что ваал даст вот такой негативный эффект или
такой положительный»; «хочется точно такого же понимания влияния» — как у сравнения вещей). В окне F2 блока нет.

Мера — итог героя: выживаемость (Desk.alive) и урон (geardmg.Meter) с вещью, какой она станет, против нынешней; вставки — какие стоят. Чего в этих
числах нет, весит как у окна F2: скорость бега и дух — мерой herostats.WORTH, ячейки, нужные надетым оберегам, и дух, которого не хватает, решают сами; перестанет
работать камень или другая вещь (Desk.costs) — стало хуже, что бы ни вышло по расчёту. Доли «лучше» и «хуже» — по всему этому вместе, а числа строк —
проценты одной выживаемости или одного урона.

«Божественная сфера» бросает заново все числа строк, у которых есть пределы броска, — своих и встроенных, кроме расколотых; каждое — равновероятно и
само по себе.

«Сфера ваал» — один из четырёх исходов, поровну (https://www.poe2wiki.net/wiki/Corrupted; записи проекта — work/craft/research_notes/Крафт PoE2 роли
слотов и доводка/finishing_an_item.md; сами разработчики шансов не называли):
  * ничего; ядро души, с которым «порча всегда меняет предмет» (SURE), этот исход убирает;
  * уникальной вещи — числа её строк ×0,78–1,22, одним множителем; прочим — до трёх нерасколотых свойств сменятся случайными;
  * зачарование порчи: craft.json → corrupted, без усиленных (up) — их делают Сферы жертвоприношения;
  * гнездо сверх предела — классу, у которого гнёзда бывают; бижутерии этот исход — ещё одно «ничего».
«Лучше» и «хуже» у неё — доли исходов, где итог другой хоть на SEEN.

Чего никто не писал и что здесь допущено: одно, два и три свойства сменятся одинаково часто; новое ложится на сторону ушедшего.
"""
import collections
import math

import craftcore
import craftdesk
import craftplan
import gamedata
import geardmg
import herostats
import i18n
import itemcopy
import itemstats
import modeffect
import sockets
import weapondmg
from i18n import tr

DIVINE, VAAL = 'Divine Orb', 'Vaal Orb'
HALVES = {'survival': tr('Выживаемость героя'), 'damage': tr('Урон героя')}
TIMES = tuple(n / 100.0 for n in range(78, 123))        # во сколько раз станут другими числа уникальной вещи
CHANGED = 3             # столько свойств прочей вещи «Сфера ваал» меняет самое большее
SEEN = 0.005            # на столько другой итог героя «Сфера ваал» считает переменой
EVEN = 0.0005           # итог, другой меньше чем на столько, — тот же
SURE = 'soul_core_cannot_roll_no_outcome_with_corruption'
KNOTS = 9               # в скольких числах броска меряют героя; между ними — по прямой
GRAIN, COARSE = 0.0002, 0.001        # с такой точностью складывают прибавки бросков; свойств, что лягут вместо ушедших
TIERS = 4               # со скольких ступеней одного свойства урон средних берут по прямой между крайними
ROLLED = ('unique', 'explicit', 'implicit')
NEEDED = (*craftdesk.ATTRS, 'spirit')       # чего просят камни, умения и прочее надетое
SOCKETS = (tr('Ещё одно гнездо'), tr('Второе гнездо'), tr('Третье гнездо'), tr('Четвёртое гнездо'))
LOST = (tr('Одно свойство сменится случайным'), tr('До двух свойств сменятся случайными'), tr('До трёх свойств сменятся случайными'))
WAIT = object()         # ответ known: ещё не посчитано
LIMIT = 64
_MEM = {}               # (подпись Desk.memo_sig, место, предмет) -> ответ rows: живёт между состояниями, пока подпись та же


class Gain(collections.namedtuple('Gain', 'survival damage more lead')):
    """На сколько другим стал герой — логарифмами: выживаемость, урон и чего в них нет (herostats.APART); lead — решило ли что-то само: 1 — к
    лучшему, -1 — к худшему."""
    __slots__ = ()

    @property
    def total(self):
        return self.survival + self.damage + self.more

    def moves(self, half):
        """Двигает ли эта перемена половину итога half — хоть на десятую процента."""
        return percent(getattr(self, half)) != 0


SAME = Gain(0.0, 0.0, 0.0, 0)


def rows(desk, key, item, said=None):
    """Блок «Рискнуть» надетой вещи item места key или None — блока нет: не карты, крафт вещи не кончен (done), осквернена, самоцвет или итога героя
    программа не знает. said — ответ окна о ней, если он уже посчитан (Desk.answer). Ответ:

    {divine: {name, icon, better, worse, totals, rolls: [{text, now, lo, hi, unit, of, relLo, relHi, diff}]} или None — менять ей нечего или она не падает,
     vaal: {name, icon, better, worse, totals, rows: [{text, of, relLo, relHi, tip}], note} или None}

    better и worse — доли исходов, целыми процентами; totals — [{id — survival | damage, name, now, lo, hi, relLo, relHi}]: число героя сейчас, при худшем и
    при лучшем исходе и та же разница процентами. Строка стоит под итогом of, который двигает (двигает оба — двумя записями); of None — ни одного: diff —
    [от, до] на столько другим станет само число, когда оно весит само (скорость, дух, ячейки оберегов), None — на итог не влияет. now None — числа уже
    внутри text. tip — что даёт край: строка игры, руна, уходящие свойства."""
    got = known(desk, key, item, said)
    return count(desk, key, item) if got is WAIT else got


def count(desk, key, item):
    """Посчитать блок и запомнить; нужен ли он вещи, уже решено (known) — может быть, и другим Desk того же состояния. Счёт сорвался — блока у вещи нет, и
    больше его не просят."""
    at = sign(desk, key, item)
    if at in _MEM:
        return _MEM[at]
    if len(_MEM) >= LIMIT:
        _MEM.clear()
    try:
        case = Case(desk, desk.slot_of_key(key), key, item)
        got = {'divine': case.divine(), 'vaal': case.vaal()} if case.known and case.spoilt else {}
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError):
        _MEM[at] = None
        raise
    _MEM[at] = got if any(got.values()) else None
    return _MEM[at]


def known(desk, key, item, said=None):
    """Готовый ответ rows — без счёта; WAIT — его ещё считать (count)."""
    slot = desk.slot_of_key(key)
    if (not slot or not item or (desk.ilvl or 0) < craftplan.MAPS_FROM or item.get('corrupted') or not item.get('identified', True)
            or slot in desk.slot_places or not desk.weighs() or not done(desk, slot, key, item, said)):
        return None
    return _MEM.get(sign(desk, key, item), WAIT)


def sign(desk, key, item):
    # мера окна — со своей подписью: нужна ли поясу ячейка, решают надетые обереги (Desk.scale)
    return desk.memo_sig(), (desk.scale(desk.slot_of_key(key), key) or {}).get('sig'), key, craftcore.sig(item)


def done(desk, slot, key, item, said=None):
    """Кончен ли крафт надетой вещи: окно о ней говорит «готово» или зовёт одни вставки — их меняют когда угодно, и после «Сферы ваал» тоже."""
    said = said or desk.answer(slot, key, item, 'worn') or {}
    if said.get('replace') or said.get('kind') not in (None, 'done', 'next') or desk.quality_step(slot, key, item) is not None:
        return False
    first = (desk.worn_order(slot, key, item) or (None,))[0]
    if first is not None and first.get('act') != 'rune':
        return False
    if item.get('rarity') == 'unique':
        return True             # свойств ей не делают; ответа нет (None) — сказать нечего: её и ждал план
    return (desk.worn_core(key).answer(slot, key, desk.world_item(key, item)) or {}).get('kind') == 'done'


# --- числа -----------------------------------------------------------------------------------------------------------------


def percent(x):
    """Разница итога героя (логарифм) процентами, с одним знаком."""
    return round(100.0 * (math.exp(x) - 1), 1) + 0.0


def whole(p):
    """Доля целым процентом: что бывает, нулём не зовут, а что не всегда — сотней."""
    n = int(math.floor(100.0 * p + 0.5))
    return max(n, 1) if p > 1e-9 and n < 1 else min(n, 99) if p < 1 - 1e-9 and n > 99 else n


def near(x, like):
    """Число x такой же дробности, как like: «3,2» — с одним знаком, целое — целым (половину игра округляет вверх)."""
    n = len(('%g' % like).partition('.')[2])
    return math.floor(x * 10 ** n + 0.5 + 1e-9) / 10.0 ** n


def steps(lo, hi):
    """Все числа броска от lo до hi, по возрастанию: шаг — последний знак пределов."""
    n = 10 ** max(len(('%g' % x).partition('.')[2]) for x in (lo, hi))
    count = int(round((hi - lo) * n))
    thin = max(1, count // 200)             # длинный бросок («от 1 до 1200») — через равные промежутки, концы — всегда
    return [lo + k / float(n) for k in range(0, count, thin)] + [hi]


def middles(rec):
    """Середина свойства игры rec целыми числами: их одно или два соседних («22 и 23» у «20–25»); у свойства с дробными пределами середина одна. Дробного
    числа у целой строки не бывает, и счёт урона его не читает."""
    ends = [(lo, hi) for _s, lo, hi in rec['st']]
    if any(x != int(x) for lo, hi in ends for x in (lo, hi)):
        return [[(lo + hi) / 2.0 for lo, hi in ends]]
    out = [[f((lo + hi) / 2.0) for lo, hi in ends] for f in (math.floor, math.ceil)]
    return out[:1] if out[0] == out[1] else out


def nearest(x, knots):
    return min(knots, key=lambda k: abs(k - x))


def between(xs, knots, gains):
    """Герой в точках xs по измеренному в knots: числа — по прямой между соседними, что решает само — как в ближайшей."""
    out, k = [], 0
    for x in xs:
        while k < len(knots) - 2 and x > knots[k + 1]:
            k += 1
        a, b = k, min(k + 1, len(knots) - 1)
        t = (x - knots[a]) / (knots[b] - knots[a]) if a != b else 0.0
        out.append(Gain(*(u + (v - u) * t for u, v in zip(gains[a][:3], gains[b][:3])), gains[knots.index(nearest(x, knots))].lead))
    return out


def together(parts, grain=GRAIN):
    """Сумма независимых прибавок: parts — [[(доля, прибавка)]]; ответ — {прибавка: доля}, с точностью до grain."""
    out = {0: 1.0}
    for part in parts:
        mine, new = {}, {}
        for p, x in part:
            n = int(round(x / grain))
            mine[n] = mine.get(n, 0.0) + p
        for a, p in out.items():
            for b, q in mine.items():
                new[a + b] = new.get(a + b, 0.0) + p * q
        out = new
    return {n * grain: p for n, p in out.items()}


def subsets(xs, k):
    """Все наборы из k разных xs."""
    return [()] if k == 0 else [(x,) + rest for n, x in enumerate(xs) for rest in subsets(xs[n + 1:], k - 1)]


def weight(rec, item):
    """Вес зачарования rec на базе вещи item: решает первая его метка, что есть у базы (gamedata.fits)."""
    have = set(item.get('tags') or ())
    return next((w for tag, w in rec['on'] if tag in have), 0)


class Case:
    """Надетая вещь item места key и герой с ней. Меряет, каким он станет, когда она изменится (gain), и складывает исходы двух сфер."""

    def __init__(self, desk, slot, key, item):
        self.d, self.cat, self.slot, self.key, self.item = desk, desk.cat, slot, key, item
        self.meter = (desk.hero or {}).get('meter')
        self.life, self.hits, self.rest = desk.alive(), None, None
        if self.meter is not None:
            self.rest = self.meter.rest(key, desk.worn, desk.keys.values())[0]
            self.hits = self.meter.dps(key, item, rest=self.rest)
        self.seen = desk.scale(slot, key)
        self.halts = desk.costs(slot, key, item)        # чему-то на герое уже не хватает: чья в том вина, по вещи не сказать
        # зачарования порчи, что бывают на этой базе
        self.spoilt = [r for r in (self.cat.get('craft') or {}).get('corrupted') or () if not r.get('up') and gamedata.fits(r, item.get('tags') or ())]

    @property
    def known(self):
        """Знает ли программа, что станет с героем от этой вещи: выживаемость, а у оружия — и урон, которым герой бьёт."""
        cls = self.item.get('cls_id')
        if self.life is None or self.meter is None:
            return self.life is not None and cls not in geardmg.weapons(self.cat)
        return bool(self.hits) and self.meter.on(self.key, (cls,))

    # --- герой с другой вещью ------------------------------------------------------------------------------------------

    def gain(self, new, moved=None, quick=False):
        """Каким станет герой, когда на месте вещи — new (Gain). moved — [(предмет, строка)], которыми они разнятся: урона и того, чего в итоге нет,
        строки не касаются — о них и не спрашивают. quick — урона по таблице цен довольно."""
        for wait in (getattr(self.d, 'pause', None), getattr(craftdesk._TICK, 'call', None)):
            if wait:
                wait()          # счёт идёт рядом с окном: ему и уступает (craftdesk.ticking)
        alive = self.d.alive({self.key: new})
        if alive is None:
            return Gain(-math.inf, 0.0, 0.0, -1)
        hits, more, lead = 0.0, 0.0, 0
        touched = None if moved is None else set().union(*(self.d._touched(x, m) for x, m in moved))
        if self.meter is not None and (moved is None or any(self.meter.hears(x, m) for x, m in moved)):
            was = self.meter.dps(self.key, self.item, rest=self.rest, quick=True) if quick else self.hits
            got = self.meter.dps(self.key, new, rest=self.rest, quick=quick)
            pair = self.meter.sure(was, got) if got is not None else None
            hits = math.log(self.meter.times(*pair[:2])) if pair else 0.0
        if self.seen and (touched is None or touched.intersection(herostats.APART)):
            more, lead = self.apart(new)
        if not self.halts and (touched is None or touched.intersection(NEEDED)) and self.d.costs(self.slot, self.key, new):
            lead = -1
        return Gain(alive - self.life, hits, more, lead)

    def apart(self, new):
        """Чего нет в выживаемости и уроне (herostats.APART) — мерой окна F2: (прибавка к итогу, решило ли само)."""
        got = (self.d.core.cmp(self.slot, self.key, new, self.item, seen=self.seen, only=frozenset(herostats.APART)) or {}).get('_raw') or {}
        lines = [ln for sid in herostats.APART for _group, ln in [(got.get('lines') or {}).get(sid) or (None, None)] if ln and herostats.speaks(ln, False)]
        if any(ln.get('left') is not None for ln in lines):
            # ячеек меньше, а нужны ли они надетым оберегам, знает только целое сравнение (herostats.cells_told)
            whole = (self.d.core.cmp(self.slot, self.key, new, self.item, seen=self.seen) or {}).get('lines') or ()
            lines = [ln for ln in whole if ln['id'] in herostats.APART and herostats.speaks(ln, False)]
        loud = herostats.leading(lines, False)
        lead = (loud[0]['delta'] if loud[0]['cls'] == 'floor' else herostats.by_order(loud[0])) if loud else 0
        return sum(ln['d'] or 0 for ln in lines if ln not in loud) * herostats.WORTH, (lead > 0) - (lead < 0)

    # --- вещь с другими строками ---------------------------------------------------------------------------------------

    def respelt(self, new, pairs):
        """Предмет new (вещь, у которой строки уже другие) с её числами заново: pairs — [(прежняя строка или None, новая)]."""
        delta, arms = {}, []
        for was, now in pairs:
            for by, m in ((-1, was), (1, now)):
                loc, arm = craftdesk._own_adds(self.cat, self.item, [m]) if m else ({}, None)
                arms.append((by, arm))
                for sid, x in loc.items():
                    d = delta.setdefault(sid, {'pct': 0, 'flat': 0})
                    d['pct'] += by * x.get('pct', 0)
                    d['flat'] += by * x.get('flat', 0)
        return craftdesk._respell(self.cat, self.item, new, {s: d for s, d in delta.items() if d['pct'] or d['flat']}, arms, self.d)

    def spun(self, nums):
        """Вещь с другими числами: nums — {(свойство, строка): [числа броска]}; (предмет, чем он разнится — moved)."""
        new, pairs = craftdesk.dup(self.item), []
        for n in sorted({n for n, _j in nums}):
            m = self.item['mods'][n]
            raw = [nums.get((n, j), x) for j, x in enumerate(m.get('raw') or m['values'])]
            if m.get('up') and 'raw' in m:      # число усилено (катализатор, строка самоцвета): бросок — под усилением
                got = modeffect._strong(self.cat, self.item.get('lang'), dict(m, raw=raw), m['up'])
            else:
                got = dict(m, values=[[float(v) for v in x] for x in raw], lines=[
                    self.spelt(m['shapes'][j], raw[j]) if (n, j) in nums else text for j, text in enumerate(m['lines'])])
            new['mods'][n] = got
            pairs.append((m, got))
        return self.respelt(new, pairs), [(self.item, x) for p in pairs for x in p]

    @staticmethod
    def spelt(shape, nums):
        """Строка игры shape с числами nums."""
        for x in nums:
            shape = shape.replace('#', '%g' % x, 1)
        return shape

    def spoiled(self, rec, nums):
        """Вещь с зачарованием порчи rec, чьи числа — nums: (предмет, moved). None — строку на языке предмета не написать."""
        said = itemstats.write_line(self.cat, ' '.join(x[0] for x in rec['st']), nums, self.item.get('lang'), own=True)
        if said is None:
            return None
        m = {'kind': 'enchant', 'gen': None, 'name': None, 'tier': None, 'tags': [], 'lines': [said[0]], 'shapes': [said[1]], 'values': [said[2]],
             'ranges': [[]], 'fam': None}
        new = craftdesk.dup(self.item)
        new['mods'].insert(0, m)
        return self.respelt(new, [(None, m)]), [(self.item, m)]

    # --- слова ---------------------------------------------------------------------------------------------------------

    def head(self, name):
        """Название сферы на языке страницы и её картинка."""
        return {'name': self.d.game.name(name), 'icon': self.d.res_icon(name)}

    def total(self, half, lo, hi):
        """Строка итога half: число героя сейчас, при худшем (lo — логарифм) и при лучшем исходе и та же разница процентами."""
        now = math.exp(self.life) if half == 'survival' else float(self.hits)
        told = (lambda x: int(round(x))) if half == 'survival' else weapondmg.seen
        return {'id': half, 'name': HALVES[half], 'now': told(now), 'lo': told(now * math.exp(lo)), 'hi': told(now * math.exp(hi)),
                'relLo': percent(lo), 'relHi': percent(hi)}

    def line(self, n, j):
        """Строка j свойства n на языке страницы, без пределов броска."""
        return craftplan.RANGE.sub('', itemcopy.lines_on(self.cat, self.item, self.d.game.lang)(self.item['mods'][n]['lines'][j]))

    def named(self, n, j):
        """Строка j свойства n именем статов, что она даёт: «Броня и уклонение». None — коротких имён у них нет: её зовут строкой игры."""
        m = self.item['mods'][n]
        one = dict(m, **{f: [m[f][j]] for f in ('lines', 'shapes', 'values', 'ranges', 'raw') if m.get(f)})
        ids = self.d._touched(self.item, one)
        ids = [s for s in self.d.order if s in ids and not self.d.own(s) and not (self.d.table.get(s) or {}).get(weapondmg.KEY)]
        if not ids:
            return None
        first, *rest = [self.d.stat_name(ids[0], True)] + [self.d.say(s, True) for s in ids[1:]]
        return tr('%s и %s') % (i18n.join(', ', [first, *rest[:-1]]), rest[-1]) if rest else first

    def idle_of(self, n, j):
        """Почему строка ничего не даёт: она берёт долю стата, которого у героя нет («+40% брони также применяется к урону хаосом», а «Затонувшее
        судно» сделало всю броню уклонением), — «броня героя: 0». None — причина не в этом. Вопрос автора 31.12.2026: «разве это не влияет на
        выживаемость вовсе?»"""
        m = self.item['mods'][n]
        got = itemstats.read_line(self.d.cat, self.item.get('lang'), m['shapes'][j], m['values'][j])
        of = ((((self.d.cat.get('stats') or {}).get('taken')) or {}).get(got[0]) or {}).get('of') if got else None
        if not of or of not in self.d.table or self.d.totals()[0].get(of):
            return None
        return tr('{0} героя: 0').format(self.d.game.low(self.d.stat_name(of, short=True)))

    def told(self, live):
        """Броски live строками блока: [{text, now, lo, hi, unit, of, relLo, relHi, diff}] — под своим итогом по размаху, больший первым; что итога не
        двигает — последними. Одна и та же строка дважды — своя у базы и свойством («+27% к сопротивлению молнии» и «+28%») — герою одно число."""
        lines, same = {}, {}
        for (n, j, i, lo, hi), _xs, gains in live:
            k = same.setdefault(self.item['mods'][n]['shapes'][j], (n, j)) if len(self.row_of(n, j)) == 1 else (n, j)
            lines.setdefault(k, []).append(((n, j, i, self.row_of(n, j)[i], lo, hi), gains))
        out = []
        for (n, j), rolls in lines.items():
            shape, name = self.item['mods'][n]['shapes'][j], self.named(n, j)
            now, lo, hi = ([r[k] for r, _g in rolls] for k in (3, 4, 5))
            if name is not None and len(self.row_of(n, j)) == 1:
                row = {'text': name, 'now': sum(now), 'lo': sum(lo), 'hi': sum(hi), 'unit': '%' if '#%' in shape or '%#' in shape else ''}
            else:                       # числа — на своих местах: «12 → 10–20% увеличение радиуса обзора»
                text = self.line(n, j)
                for k, v in enumerate(now):
                    text = text.replace('%g' % v, '\x00%d\x00' % k, 1)
                text = ''.join('%g → %g–%g' % (now[int(x)], lo[int(x)], hi[int(x)]) if k % 2 else x for k, x in enumerate(text.split('\x00')))
                row = {'text': text if name is None else i18n.join(' · ', [name, text]), 'now': None, 'lo': None, 'hi': None, 'unit': ''}
            ends = {h: tuple(sum(pick(getattr(g, h) for g in gains) for _r, gains in rolls) for pick in (min, max)) for h in HALVES}
            mine = [h for h in HALVES if percent(ends[h][0]) or percent(ends[h][1])]
            for h in mine:
                out.append((ends[h][0] - ends[h][1], dict(row, of=h, relLo=percent(ends[h][0]), relHi=percent(ends[h][1]), diff=None)))
            if not mine:
                own = any(g.lead or percent(g.more) for _r, gains in rolls for g in gains)
                out.append((0.0 if own else 1.0, dict(row, of=None, relLo=None, relHi=None, diff=[sum(lo) - sum(now), sum(hi) - sum(now)] if own else None,
                                                     idle=None if own else self.idle_of(n, j))))
        order = {h: n for n, h in enumerate(HALVES)}
        return [row for _s, row in sorted(out, key=lambda x: (order.get(x[1]['of'], len(order)), x[0]))]

    # --- «Божественная сфера» ------------------------------------------------------------------------------------------

    def rolls(self):
        """Числа вещи, что «Божественная сфера» бросит заново: [(свойство, строка, номер числа, от, до)]."""
        out = []
        for n, m in enumerate(self.item.get('mods') or ()):
            if m.get('kind') not in ROLLED or m.get('how') == 'fractured':
                continue
            for j, (vals, spans) in enumerate(zip(m.get('raw') or m.get('values') or (), m.get('ranges') or ())):
                out += [(n, j, i, min(s), max(s)) for i, s in enumerate(spans) if len(spans) == len(vals) and max(s) > min(s)]
        return out

    def row_of(self, n, j):
        """Числа броска строки j свойства n, какие стоят."""
        m = self.item['mods'][n]
        return list((m.get('raw') or m['values'])[j])

    def curve(self, roll):
        """Как герой зависит от одного броска: (все его числа, Gain на каждое)."""
        n, j, i, lo, hi = roll
        xs, nums = steps(lo, hi), self.row_of(n, j)
        now, m = nums[i], self.item['mods'][n]
        most = 3 if self.meter is not None and self.meter.hears(self.item, m) else KNOTS
        if self.d._touched(self.item, m).intersection(herostats.APART + NEEDED):
            most = max(most, 16)            # что решает само, решает порогом: по прямой его не провести
        knots = xs if len(xs) <= most else sorted({xs[round(k * (len(xs) - 1) / (most - 1.0))] for k in range(most)} | {x for x in (now,) if lo <= x <= hi})
        return xs, between(xs, knots, [self.gain(*self.spun({(n, j): nums[:i] + [x] + nums[i + 1:]})) if x != now else SAME for x in knots])

    def end(self, live, by, pick):
        """Герой, когда каждый из бросков live выпал худшим (pick — min) или лучшим (max) по мере by, — вещь целиком: по отдельности прибавки
        складываются не совсем так."""
        nums = {}
        for (n, j, i, _lo, _hi), xs, gains in live:
            nums.setdefault((n, j), self.row_of(n, j))[i] = xs[gains.index(pick(gains, key=by))]
        return self.gain(*self.spun(nums))

    def divine(self):
        """«Божественная сфера»: доли исходов, где герой станет сильнее и слабее, его крайние числа и броски, что их решают."""
        rolls = [(r, *self.curve(r)) for r in self.rolls()] if self.d.falls(DIVINE) else ()
        live = [x for x in rolls if any(g.lead or abs(g.total) >= EVEN or abs(g.survival) >= EVEN or abs(g.damage) >= EVEN for g in x[2])]
        if not live:
            return None
        totals = []
        for half in HALVES:
            if any(g.moves(half) for _r, _xs, gains in live for g in gains):
                lo, hi = (getattr(self.end(live, lambda g, half=half: getattr(g, half), pick), half) for pick in (min, max))
                totals.append(self.total(half, min(lo, 0.0), max(hi, 0.0)))
        ends = [self.end(live, lambda g: (g.lead, g.total), pick).total for pick in (min, max)]
        sums = [sum(pick(g.total for g in gains) for _r, _xs, gains in live) for pick in (min, max)]
        real = [end / by if abs(by) > EVEN and end * by > 0 else 1.0 for end, by in zip(ends, sums)]
        # сначала — то, что решает само (ячейка оберега): лучше или хуже вещь с ним, что бы ни вышло у остальных
        better, worse, same = 0.0, 0.0, 1.0
        for _r, xs, gains in live:
            better += same * sum(g.lead > 0 for g in gains) / len(xs)
            worse += same * sum(g.lead < 0 for g in gains) / len(xs)
            same *= sum(not g.lead for g in gains) / float(len(xs))
        calm = [[g.total for g in gains if not g.lead] for _r, _xs, gains in live]
        for x, p in together([[(1.0 / len(part), x) for x in part] for part in calm]).items() if same else ():
            x *= real[x > 0]
            better += same * p * (x > EVEN)
            worse += same * p * (x < -EVEN)
        return dict(self.head(DIVINE), better=whole(better), worse=whole(worse), totals=totals, rolls=self.told(rolls))

    # --- «Сфера ваал» --------------------------------------------------------------------------------------------------

    def vaal(self):
        """«Сфера ваал»: исходы поровну, у каждого — крайние числа героя; «лучше» и «хуже» — доли всех исходов вместе."""
        if not self.d.falls(VAAL):
            return None
        unique, room = self.item.get('rarity') == 'unique', sockets.limit(self.cat, self.item) > 0
        # исход: вес, [(доля, прибавка к итогу, решило ли само)], {text, ends: {половина: (худший, лучший)}, tips: {половина: что даёт край}}
        outs = [(self.quiet() + (not room), [(1.0, 0.0, 0)], {'text': tr('Ничего не изменится')}), (1, *(self.times() if unique else self.others())),
                (1, *self.enchants())] + ([(1, *self.socket())] if room else [])
        outs = [x for x in outs if x[0]]
        total = float(sum(w for w, _outs, _row in outs))
        share = lambda good: sum(w / total * sum(p for p, x, lead in mine if good(lead, x)) for w, mine, _row in outs)        # noqa: E731
        better = share(lambda lead, x: lead > 0 or not lead and x >= math.log(1 + SEEN))
        worse = share(lambda lead, x: lead < 0 or not lead and x <= math.log(1 - SEEN))
        ends = {h: [row['ends'][h] for _w, _o, row in outs if any(map(percent, row.get('ends', {}).get(h, ())))] for h in HALVES}
        halves = [h for h in HALVES if ends[h]]
        said = []
        for half in halves or [None]:
            for _w, _mine, row in outs:
                lo, hi = row.get('ends', {}).get(half) or (0.0, 0.0)
                mine = [h for h in halves if any(map(percent, row.get('ends', {}).get(h, ())))]
                if half in mine or not mine and half == (halves or [None])[0]:       # что не двигает ничего — под первым итогом, один раз
                    said.append({'text': row['text'], 'of': half, 'relLo': percent(lo), 'relHi': percent(hi), 'tip': row.get('tips', {}).get(half)})
        note = (tr('потом вещь не изменить') if not room else tr('потом числа и качество не изменить, руны — можно') if unique
                else tr('потом свойства и качество не изменить, руны — можно'))
        return dict(self.head(VAAL), better=whole(better), worse=whole(worse), rows=said, note=note, totals=[
            self.total(h, min(0.0, *(lo for lo, _hi in ends[h])), max(0.0, *(hi for _lo, hi in ends[h]))) for h in halves])

    def quiet(self):
        """Бывает ли исход «ничего»: ядро души в гнезде вещи его убирает."""
        for m in self.item.get('mods') or ():
            for shape, values in zip(m.get('shapes') or (), m.get('values') or ()):
                got = itemstats.read_line(self.cat, self.item.get('lang'), shape, values) if m.get('kind') == 'rune' else None
                if got and SURE in got[0].split():
                    return 0
        return 1

    def times(self):
        """Уникальная вещь: все числа её строк станут другими в одно и то же число раз (TIMES)."""
        at = [(n, j) for n, m in enumerate(self.item['mods']) if m.get('kind') == 'unique' for j, vals in enumerate(m.get('values') or ()) if vals]
        heard = self.meter is not None and any(self.meter.hears(self.item, self.item['mods'][n]) for n, _j in at)
        knots = sorted({k for k in TIMES if round(100 * k) % (11 if heard else 4) == (1 if heard else 2)} | {1.0})
        gains = between(TIMES, knots, [SAME if k == 1.0 or not at else self.gain(*self.spun(
            {(n, j): [near(v * k, v) for v in self.row_of(n, j)] for n, j in at})) for k in knots])
        return [(1.0 / len(TIMES), g.total, g.lead) for g in gains], {
            'text': tr('Все числа вещи ×0,78–1,22'), 'ends': {h: tuple(pick(getattr(g, h) for g in gains) for pick in (min, max)) for h in HALVES}}

    def enchants(self):
        """Зачарование порчи — серединой каждого, что бывает на этой базе."""
        lang, got = self.d.game.lang, []
        for r in self.spoilt:
            mine = [self.gain(*x) for x in (self.spoiled(r, nums) for nums in middles(r)) if x is not None] or [SAME]
            got.append((weight(r, self.item), Gain(*(sum(g[k] for g in mine) / len(mine) for k in range(3)), mine[0].lead), r))
        total, ends, tips = float(sum(w for w, _g, _r in got)), {}, {}
        for h in HALVES:
            best = max(got, key=lambda x: getattr(x[1], h))
            ends[h] = min(0.0, *(getattr(g, h) for _w, g, _r in got)), max(0.0, getattr(best[1], h))
            if best[1].moves(h):
                tips[h] = itemstats.game_line(self.cat, ' '.join(x[0] for x in best[2]['st']), [x[1:] for x in best[2]['st']], lang)
        return [(w / total, g.total, g.lead) for w, g, _r in got], {'text': tr('Особое свойство'), 'ends': ends, 'tips': tips}

    def socket(self):
        """Гнездо сверх предела: в него встанет лучшая из вставок, что падают герою."""
        d, new = self.d, sockets.with_socket(self.cat, self.item)
        names = [a['name'] for a in (self.cat.get('augments') or {}).values() if a.get('name') and (a.get('level') or 0) <= (d.level or math.inf)
                 and d.insert_falls(a['name']) and d._rune_body(a['name'], self.item)] if new is not None else []
        tries = []
        for name in dict.fromkeys(names):
            x = d.with_rune(new, name)
            if x is not None:
                tries.append((self.gain(x, [(x, x['mods'][-1])], quick=True), name, x))
        rank = lambda g: (g.lead, g.total)      # noqa: E731 — урон лучших считают целиком: таблица цен только выбирает
        best = [(self.gain(x, [(x, x['mods'][-1])]), name) for _g, name, x in sorted(tries, key=lambda t: rank(t[0]), reverse=True)[:2]]
        g, name = max(best, key=lambda t: rank(t[0]), default=(SAME, None))
        g = g if g.total >= EVEN or g.lead > 0 else SAME
        more = sockets.count(self.cat, self.item)[0] + 1
        return [(1.0, g.total, g.lead)], {'text': SOCKETS[more - 1] if 1 < more <= len(SOCKETS) else SOCKETS[0], 'ends': {h: (getattr(g, h),) * 2 for h in HALVES},
                                          'tips': {h: d.game.name(name) for h in HALVES if g.moves(h)}}

    def others(self):
        """Не уникальная вещь: одно, два или три нерасколотых свойства уйдут, вместо них лягут случайные той же стороны. Худший конец — уходят самые
        ценные, и взамен — ничего полезного."""
        mods = self.item.get('mods') or ()
        loose = [n for n, m in enumerate(mods) if m.get('kind') == 'explicit' and m.get('how') != 'fractured']
        if not loose:
            return [(1.0, 0.0, 0)], {'text': LOST[-1]}
        bare = {n: craftdesk.without(self.cat, self.item, n) for n in loose}
        lost, memo = {n: self.gain(bare[n], [(self.item, mods[n])]) for n in loose}, {}
        fresh = {n: self.fresh(mods[n], bare[n], memo) for n in loose}
        most = min(CHANGED, len(loose))
        sets = [(1.0 / most / len(some), xs) for some in (subsets(loose, k) for k in range(1, most + 1)) for xs in some]

        def mixed(by):
            """Все исходы мерой by: [(доля, прибавка, решило ли само)]."""
            return [(share * p, sum(by(lost[n]) for n in xs) + x, next((lost[n].lead for n in xs if lost[n].lead), 0))
                    for share, xs in sets for x, p in together([[(w, by(g)) for w, g in fresh[n]] for n in xs], COARSE).items()]
        new, dear = self.item, sorted(loose, key=lambda n: (lost[n].lead, lost[n].total))[:CHANGED]
        for n in sorted(dear, reverse=True):
            new = craftdesk.without(self.cat, new, n)
        worst, ends = self.gain(new), {}
        for h in HALVES:
            if any(g.moves(h) for g in (worst, *lost.values(), *(g for xs in fresh.values() for _w, g in xs))):
                left = SEEN             # верх — то, что бывает хоть раз из двухсот: «сменятся три, и лягут три лучших» никто не увидит
                for p, x, _lead in sorted(mixed(lambda g: getattr(g, h)), key=lambda t: t[1], reverse=True):
                    left -= p
                    if left <= 0:
                        ends[h] = min(getattr(worst, h), 0.0), max(x, 0.0)
                        break
        tip = i18n.join(' · ', [i18n.join(' / ', [self.line(n, j) for j in range(len(mods[n]['lines']))]) for n in dear])
        return mixed(lambda g: g.total), {'text': LOST[most - 1], 'ends': ends, 'tips': {h: tip for h in ends if percent(ends[h][0])}}

    def fresh(self, gone, bare, memo):
        """Что случайно ляжет вместо свойства gone (bare — вещь без него): [(доля, прибавка против bare)]. memo — {свойство: прибавка}: одно и то же
        меряют раз."""
        core, parts, side = self.d.core, self.d.core.parts(bare), 'S' if gone.get('gen') == 'suffix' else 'P'
        pool = craftplan.pool(parts[1], core.ilvl_of(parts[0]), side, parts[2]['taken']) if parts else ()
        base, kinds, cls = self.gain(bare, [(self.item, gone)], quick=True), {}, self.item.get('cls_id')
        for r in pool:
            if r['id'] not in memo:
                kinds.setdefault((tuple(r.get('fams') or ()), tuple(x[0] for x in r.get('st') or ())), []).append(r)
        for (_fams, ids), recs in kinds.items():
            told = [r for r in recs if not core.early(self.item, r)] if core.reaches(set(ids), cls) else []
            memo.update((r['id'], SAME) for r in recs)
            if len(told) < TIERS or not core.deals(set(ids), cls):
                memo.update((r['id'], self.laid(r, gone, bare, base)) for r in told)
                continue
            # об уроне каждой ступени спрашивают целого героя: меряют крайние, прочие лежат на прямой между ними
            told = sorted((sum(map(sum, middles(r))) / len(middles(r)), n, r) for n, r in enumerate(told))
            knots = [told[0][0], told[-1][0]]
            ends = [self.laid(r, gone, bare, base) for r in (told[0][2], told[-1][2])]
            memo.update((r['id'], g) for (_x, _n, r), g in zip(told, between([x for x, _n, _r in told], knots, ends)))
        total = float(sum(r['w'] for r in pool))
        return [(r['w'] / total, memo[r['id']]) for r in pool] or [(1.0, SAME)]

    def laid(self, rec, gone, bare, base):
        """Прибавка свойства rec на вещи bare (без свойства gone; base — герой с ней)."""
        nums = middles(rec)[0] if rec.get('st') and all(None not in x[1:] for x in rec['st']) else None
        new = craftdesk.with_rec(self.cat, bare, dict(rec, st=[[x[0], v, v] for x, v in zip(rec['st'], nums)]) if nums else rec)
        if new is None:
            return SAME
        got = self.gain(new, [(self.item, gone), (new, new['mods'][-1])], quick=True)
        return Gain(*(a - b for a, b in zip(got[:3], base[:3])), 0)
