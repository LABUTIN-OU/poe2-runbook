# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Обычные руны в гнёздах брони: у обеих сторон сравнения они стоят так, как герою лучше всего.

Руну меняют на другую в любую минуту, а вещь так не поменяешь. Кольцо с огнём, который герою сейчас держат руны, стоит столько, сколько даст та же
руна другой стихии, — а не ноль, как выходит, если руны не трогать. Поэтому сравнение (herostats.compare) меряет не нынешнего героя, а двух лучших:
с надетой вещью и с новой, у каждого своя расстановка рун. Слово окна тогда не зависит от того, что стоит в гнёздах: до вставки рун и после неё
оно одно (слова автора 30.12.2026: «я не вставляю, потому что если я хочу закрыть другими методами, то программа должна видеть как раз без рун на
сопротивления»).

Свободно гнездо брони (шлем, перчатки, ботинки, доспех, щит, фокус), в котором стоит руна сопротивления стихии, железа или здоровья, и пустое. В нём
может стоять огонь, холод, молния, железо или здоровье той же ступени; у пустого ступень — младшая из тех, что стоят у героя. Руна здоровья падает
позже остальных: пока своя ступень герою не падает, она младшая, а в первых зонах её нет (lives). Остальное, что бывает в гнёздах, — сердцевины душ,
идолы — стоит, как стояло. Гнёзд у новой вещи столько же, сколько у надетой: недостающие добавит сфера.

Железо растит собственные числа вещи (броню, уклонение, энергощит), и прибавка его — от базы: в доспехе её больше, чем в перчатках. Героя она
меняет через его увеличения (heromodel.own_mult) и через узлы, что делают один стат из другого (rates).
"""
import collections
import itertools
import math

import gamedata
import heromodel
import itemstats
import toughness

ELEMENTS = toughness.RES[:3]
IRON, LIFE = 'iron', 'life'
KINDS, RES = ELEMENTS + (IRON, LIFE), toughness.RES
OWN = (toughness.ARMOUR, toughness.EVASION, 'es')       # числа вещи, что растит железо
WATCH = toughness.POOL + (toughness.EVASION, toughness.ARMOUR) + toughness.RES       # статы героя, которые руны могут сменить
PROBE = 1000            # какой прибавкой меряют, во что узлы героя превращают его стат (rates)
SAME = 1e-9             # расстановки одинаковы
NEAR = 0.0025           # расстановка на столько слабее лучшей (логарифмом: четверть процента) — та же
CALL = math.log(1.01)   # ради меньшего руну в надетом менять не зовут (nearest, craftdesk.Desk.fewer): старая при замене пропадает, а игрок видит
                        # целые проценты (решено 30.12.2026)

# гнездо: place — место вещи в памяти надетого, now — что в нём стоит (стихия, IRON, LIFE; None — пусто), res и iron — сколько процентов даёт руна
# этой ступени, life — сколько здоровья (0 — руны здоровья герою ещё не падают)
Socket = collections.namedtuple('Socket', 'place now res iron life', defaults=(0,))
# вещь героя, в чьих гнёздах переставляют руны: sockets — они (Socket), cls — её класс, core — собственные числа (cores), stands — есть ли в итогах
# героя то, что в гнёздах стоит (вещь слота сравнивают без вставок)
Part = collections.namedtuple('Part', 'sockets cls core stands')


def ranks(cat):
    """Ступени обычных рун брони по возрастанию: [{level, res, iron, life, falls, names: {что: название}}] — из данных гнёзд каталога. Ступень — уровень
    руны, на каждой свои огонь, холод, молния и железо; здоровья на ней нет — life 0. falls — с какого уровня зон падает её руна здоровья."""
    got = cat.get('_rune_ranks')
    if got is None:
        by_id, found, drops = itemstats.stat_index(cat), {}, (cat.get('craft') or {}).get('drops') or {}
        for a in (cat.get('augments') or {}).values():
            body = (a.get('on') or {}).get('Armour') or {}
            if a.get('type') != 'Rune' or not a.get('name') or len(body.get('stats') or ()) != 1 or not body.get('vals'):
                continue
            kind = _gives(by_id.get(body['stats'][0]) or ())
            if kind is not None:
                found.setdefault(a.get('level') or 0, {}).setdefault(kind, (body['vals'][0], a['name']))
        got = [{'level': level, 'res': row[ELEMENTS[0]][0], 'iron': row[IRON][0], 'life': row.get(LIFE, (0,))[0],
                'falls': drops.get(row.get(LIFE, (0, None))[1], level), 'names': {k: v[1] for k, v in row.items()}}
               for level, row in sorted(found.items()) if row.keys() >= {*ELEMENTS, IRON}]
        cat['_rune_ranks'] = got
    return got


def number(rank, kind):
    """Сколько даёт руна вида kind ступени rank (ranks): процентов, а руна здоровья — здоровья."""
    return rank[kind if kind in (IRON, LIFE) else 'res']


def lives(table, at, level):
    """Сколько здоровья даёт руна здоровья в гнезде ступени at (table — ranks). Она падает позже остальных той же ступени: пока герою уровня level своя
    не падает, это младшая ступень; 0 — не падает никакая. level неизвестен — своя."""
    return next((r['life'] for r in reversed(table[:at + 1]) if level is None or r['falls'] <= level), 0)


def _gives(rows):
    """Что даёт свойство игры, чьи статы — rows (itemstats.stat_index): стихия, IRON, LIFE или None — ничего из этого."""
    if len(rows) == 1 and rows[0][0] in ELEMENTS + (LIFE,) and rows[0][1] == 'ids':
        return rows[0][0]
    return IRON if {s for s, field in rows if field == 'local'} >= set(OWN) else None


def _kind(cat, item, part):
    """(что за руна, сколько она даёт — number) — вставка part (itemstats.rune_parts); None — не сопротивление стихии, не железо и не здоровье."""
    name = part.get('name')
    for r in ranks(cat):
        for kind, known in r['names'].items():
            if known == name:
                return kind, number(r, kind)
    if name is not None:
        return None
    # строку данные игры не объясняют (руна прошлой версии): судят по тому, что она даёт
    m = item['mods'][part['mod']]
    got = itemstats.read_line(cat, item.get('lang'), m['shapes'][part['line']], m['values'][part['line']])
    kind = _gives(itemstats.stat_index(cat).get(got[0]) or ()) if got and got[1] and got[1][0] else None
    return (kind, got[1][0]) if kind else None


def takes(cat, item):
    """Вставляют ли в предмет руны брони."""
    return bool(item) and gamedata.augment_fits('Armour', item.get('cls_id'), item.get('tags'))


def free(cat, worn, level=None):
    """{место: (свободные гнёзда)} брони: worn — {место: предмет}, что герой носит. Ступень пустого гнезда — младшая из тех, что стоят у героя, а не стоит ничего —
    на одну ниже лучшей, какую позволяет уровень героя level: лучшие ещё надо найти."""
    table, out, empty = ranks(cat), {}, {}
    if not table:
        return {}

    def socket(place, kind, n):
        # у прочих рун ступени — их числа; n не из таблицы — во столько же раз
        i = min(range(len(table)), key=lambda i: abs(number(table[i], kind) - n))
        k = n / float(number(table[i], kind))
        return Socket(place, kind, table[i]['res'] * k, table[i]['iron'] * k, n if kind == LIFE else lives(table, i, level) * k)
    for place, item in worn.items():
        if not takes(cat, item):
            continue
        parts = itemstats.rune_parts(cat, item)
        out[place] = [socket(place, *x) for x in (_kind(cat, item, p) for p in parts) if x is not None]
        empty[place] = max(0, ((itemstats.passport(cat, item) or {}).get('sockets') or 0) - len(parts))
    at = max(0, max((n for n, r in enumerate(table) if r['level'] <= (level or 0)), default=0) - 1)
    low = min((s[2:] for ss in out.values() for s in ss), default=(table[at]['res'], table[at]['iron'], lives(table, at, level)))
    for place, n in empty.items():
        out[place] += [Socket(place, None, *low)] * n
    return {place: tuple(ss) for place, ss in out.items() if ss}


def cores(p, bare=False):
    """((стат, собственное число вещи, на которое ложится процент железа), …) — по паспорту p; bare — паспорт без вставок (itemstats.bare)."""
    out = []
    for sid in OWN:
        v = sum(x['v'] for x in ((p or {}).get('parts') or {}).get(sid) or () if x['src'] == 'property')
        if v:
            loc = (p.get('local') or {}).get(sid) or {}
            out.append((sid, v / (1 + (loc.get('pct', 0) + (0 if bare else loc.get('rune_pct', 0))) / 100.0)))
    return tuple(out)


def shared(cat, sockets, share):
    """Гнёзда вещи, чьи бонусы герой получает долей share (hands.shares: фокус при посохе); доли нет (None) — они же. Доля железа — уже в
    собственных числах вещи (cores)."""
    if not share:
        return tuple(sockets)
    return tuple(s._replace(**{k: itemstats.share_number(cat, sid, getattr(s, k), share[0], share[1]) for k, sid in (('res', ELEMENTS[0]), (LIFE, LIFE))})
                 for s in sockets)


def part(cat, sockets, cls, p, share=None, bare=False):
    """Вещь героя с гнёздами sockets (Part): p — её паспорт, уже с долей share; bare — паспорт без вставок."""
    return Part(shared(cat, sockets, share), cls, cores(p, bare), not bare)


def aside(gives, mine):
    """Что вещи дают вставки, кроме рун, которые переставляют: gives — всё, что они дают (itemstats.inserts), mine — она сама (part)."""
    out = dict(gives)
    for s in mine.sockets:
        for sid, n in ({x: v * s.iron / 100.0 for x, v in mine.core} if s.now == IRON else {s.now: s.life if s.now == LIFE else s.res} if s.now else {}).items():
            out[sid] = out.get(sid, 0) - n
    # собственное число вещи игра пишет целым: разница меньше полутора — округление
    return {sid: v for sid, v in out.items() if abs(v) >= (1.5 if sid in OWN else 0.5)}


class Links:
    """Статы героя, что у него становятся другими (узел «Преобразует броню в уклонение») или заданы узлом («Maximum Life is 1»): прибавку руны к
    такому считают пробой — насколько меняются плоские суммы героя от единицы стата на предмете класса."""

    def __init__(self, cat, hero, items, fed, turned):
        """items — надетое, с которым считать; fed и turned — heromodel.feeds и turned этого набора."""
        self.cat, self.hero, self.items, self._rates, self._base = cat, hero, items, {}, None
        self.seen = {}          # ways: {множители героя: {вещь с гнёздами: что в них даёт руна}}
        self.dead = {*((hero or {}).get('becomes') or ()), *((hero or {}).get('voided') or ())}
        mine = OWN + ELEMENTS + (LIFE,)
        self.odd = {x for s in WATCH for x in heromodel.sources(s, fed, turned) if x != s and x in mine} if fed or turned else set()

    def of(self, cls, sid):
        """{стат героя: (сколько его плоской суммы даёт единица стата sid вещи класса cls, сколько из этой единицы стало его числом на
        вещи — turns)}; None — ничего, кроме его самого."""
        if sid not in self.odd:
            return None
        got = self._rates.get((cls, sid))
        if got is None:
            if self._base is None:
                self._base = heromodel.totals(self.cat, self.hero, self.items, False)
            probe = {'stats': {sid: PROBE}, 'parts': {sid: [{'v': PROBE, 'src': 'property' if sid in OWN else 'rune'}]}}
            with_ = heromodel.totals(self.cat, self.hero, self.items + [(probe, cls)], False)
            got = self._rates[cls, sid] = {}
            for s in WATCH:
                if s in with_ and with_[s]['flat'] != self._base[s]['flat']:
                    k, one = (with_[s]['flat'] - self._base[s]['flat']) / float(PROBE), self._base[s]['fromMore'].get(cls, 1) or 1
                    own = sum(x.get('turns', {}).get(cls, 0) * way for x, way in ((with_[s], 1), (self._base[s], -1))) / float(PROBE)
                    got[s] = (k / one, 0) if s == sid else (k - own * one, own)
        return got

    def lift(self, tot, cls, gives):
        """Сколько герою с итогами tot дают числа вещи класса cls gives — {стат: прибавка итога}."""
        out = {}
        for sid, n in gives.items():
            for s, (k, own) in (self.of(cls, sid) or {sid: (1.0, 0)}).items():
                t = tot.get(s)
                if t is None or t.get('total') is None or s in self.dead or not n:
                    continue
                if s == sid and sid in OWN:
                    # увеличение одного предмета (from) ложится на всё его число, даже превращённое
                    k = heromodel.own_mult(t, cls) + (k - 1) * t['fromMore'].get(cls, 1) * t['mult']
                    out[s] = out.get(s, 0.0) + n * k
                else:
                    out[s] = out.get(s, 0.0) + n * k * t['mult'] + (n * own * heromodel.own_mult(t, cls) if own else 0)
        return out


def ways(tot, parts, links):
    """(Гнёзда вещей parts — [(гнездо, {что в нём: {стат героя: прибавка}})], сколько герою дают те из рун, что уже в его итогах, со знаком минус, память
    счёта у героя с такими множителями) — раз на множители и вещь: у сравнений «Крафта» меняется одна вещь слота."""
    near = links.seen.setdefault(tuple(x for s in OWN if s in tot for t in (tot[s],) for x in (
        s, t['mult'], t['inc'], t['more'], *t['from'].items(), *t['fromMore'].items())) + tuple(tot[e]['mult'] for e in ELEMENTS + (LIFE,) if e in tot), {})
    rows, lone = [], {}
    for part in parts:
        got = near.get(part)
        if got is None:
            same = {s[2:]: dict({e: links.lift(tot, part.cls, {e: s.res}) for e in ELEMENTS},
                                **{IRON: links.lift(tot, part.cls, {x: v * s.iron / 100.0 for x, v in part.core}), LIFE: links.lift(tot, part.cls, {LIFE: s.life})})
                    for s in part.sockets}
            mine = [(s, same[s[2:]]) for s in part.sockets]
            got = near[part] = mine, _sum(mine, [s.now for s in part.sockets]) if part.stands else {}
        rows += got[0]
        for sid, n in got[1].items():
            lone[sid] = lone.get(sid, 0.0) - n
    return rows, lone, near.setdefault('best', {})


def raised(tot, add):
    """Итоги героя с прибавками add — без округления: им кончают (Side.wearing)."""
    if not add:
        return tot
    out = dict(tot)
    for s, n in add.items():
        t = tot[s]
        # итог до округления: у героя с рунами и без них складываются одни и те же дроби
        now = t['whole'] if s not in RES and abs(t['whole'] - t['total']) <= 0.5 + SAME else t['total']
        out[s] = dict(t, total=now + n, whole=t['whole'] + n, flat=t['flat'] + (n / t['mult'] if t['mult'] else 0))
    return out


def _sum(rows, picks):
    """Прибавка героя от того, что стоит в гнёздах rows: picks — что в каждом."""
    out = {}
    for (_s, way), kind in zip(rows, picks):
        if kind is not None:
            for sid, n in way[kind].items():
                out[sid] = out.get(sid, 0.0) + n
    return out


_SPLITS = {}            # ступени рун сопротивлений ((сколько даёт руна, сколько рун), …) -> [(огонь, холод, молния, сколько каких у каждой)]


def splits(tiers):
    """Все раскладки рун сопротивлений по стихиям: tiers — ((сколько процентов даёт руна, сколько таких рун), …)."""
    got = _SPLITS.get(tiers)
    if got is None:
        if len(_SPLITS) > 500:
            _SPLITS.clear()
        each = [[(a, b, n - a - b) for a in range(n, -1, -1) for b in range(n - a, -1, -1)] for _res, n in tiers]
        got = _SPLITS[tiers] = [(*(sum(res * w[e] for (res, _n), w in zip(tiers, pick)) for e in range(3)), pick) for pick in itertools.product(*each)]
    return got


class Place:
    """Место, предметы которого сравнивают: mates — остальные вещи героя с гнёздами (Part), sockets — гнёзда самого места (у новой вещи их столько
    же, сколько у надетой), links — что у героя с этим набором делается из чего (Links)."""

    def __init__(self, mates, sockets, links):
        self.mates, self.sockets, self.links = tuple(mates), tuple(sockets), links

    def side(self, firm, tot, traits, cls, core):
        """Герой с вещью этого места: tot — его итоги без её вставок, cls — её класс, core — её собственные числа (cores)."""
        mine = (Part(self.sockets, cls, core, False),) if self.sockets else ()
        return Side(firm, tot, traits, self.mates + mine, self.links)


class Side:
    """Герой одной стороны сравнения: итоги tot (heromodel.totals), черты traits, вещи с гнёздами parts (Part)."""

    def __init__(self, firm, tot, traits, parts, links):
        self.firm, self.tot, self.traits, self.parts, self.picks = firm, tot, traits, parts, None
        self.rows, lone, self.known = ways(tot, parts, links)
        self.now = tuple(s.now for s, _way in self.rows)
        self.fresh = tuple(not part.stands for part in parts for _s in part.sockets)      # гнёзда самой вещи места: руны в находку вставляют новые
        self.bare = raised(tot, lone)       # герой, в чьих гнёздах пусто

    def fit(self):
        """(Итоги героя с лучшими рунами, они же числами живучести — toughness.state). Гнёзд или запаса у героя нет — какие есть."""
        self.picks = self.best() if self.rows else None
        tot = self.wearing(self.picks) if self.picks else self.tot
        return tot, self.firm.state(tot, self.traits)

    def wearing(self, picks):
        """Итоги героя, в чьих гнёздах стоят picks: runes у стата — сколько ему дали они."""
        add = _sum(self.rows, picks)
        tot = raised(self.bare, add)
        out = dict(tot)
        for s in self.sids:
            t = tot[s]
            v = t['total']
            out[s] = dict(t, total=itemstats._number(round(v, 6)) if s in RES else int(math.floor(v + 0.5 + SAME)), runes=add.get(s, 0))
        return out

    @property
    def sids(self):
        """Статы, которые руны этих гнёзд могут сменить."""
        return {s for _s, way in self.rows for gain in way.values() for s in gain}

    def worth(self, picks):
        """Его живучесть с такими рунами — логарифмом; None — запаса у героя нет."""
        at = self.firm.state(self.wearing(picks), self.traits)
        return None if at is None else self.firm.worth(at)

    def best(self):
        """Лучшая расстановка: что в каждом гнезде. None — запаса у героя нет. Раз на такие числа героя: предметы, которые сравнивает «Крафт», часто
        разнятся не защитой."""
        base = self.firm.state(self.bare, self.traits)
        if base is None:
            return None
        bare = tuple(self.bare[e]['total'] or 0 if e in self.bare else 0 for e in ELEMENTS)
        k = (self.parts, bare, *(base[s] for s in toughness.STATS), base.get(toughness.SKIN), base.get(toughness.BLOCKED), base.get(toughness.NEAR),
             *(base[toughness.CAPS][e[4:]] for e in ELEMENTS))
        got = self.known.get(k)
        if got is None:
            if len(self.known) > 20000:
                self.known.clear()
            got = self.known[k] = self._best(base, bare)
        return got

    def _best(self, base, bare):
        """best — перебором: пробуют все числа рун железа и здоровья каждой ступени — железо стоит там, где его больше (gains), сопротивления в прочих гнёздах —
        лучшей из всех раскладок (fill). Расстановку, что слабее найденной при любой раскладке (most), не раскладывают. base и bare — герой с пустыми
        гнёздами: числа живучести и его сопротивления, не срезанные пределом."""
        race, irons, lifes = self.firm.race(base), *([way[k] for _s, way in self.rows] for k in (IRON, LIFE))
        eased = self.firm.eased(self.traits) if all(sid in OWN or sid == LIFE for way in irons + lifes for sid in way) else None
        first = base[toughness.EVASION], base[toughness.ARMOUR], base['es'], base['life'] + base['ward']

        def numbers(add):
            # уклонение, броня, щит, прочий запас героя с прибавкой add
            if not add:
                return first
            if eased is not None:
                return (first[0] + add.get(toughness.EVASION, 0), first[1] + add.get(toughness.ARMOUR, 0) * eased[0],
                        first[2] + add.get('es', 0) * eased[1], first[3] + add.get(LIFE, 0) * eased[2])
            at = self.firm.state(raised(self.bare, add), self.traits)
            return at[toughness.EVASION], at[toughness.ARMOUR], at['es'], at['life'] + at['ward']
        caps = [base[toughness.CAPS][e[4:]] for e in ELEMENTS]
        lack = [c - h if c > h else 0 for c, h in zip(caps, bare)]
        plain, groups = all(way[e] == {e: s.res} for s, way in self.rows for e in ELEMENTS), {}
        low = [c - x for c, x in zip(caps, lack)]
        gain = self.gains(irons, race, numbers, low)
        for i in sorted(range(len(irons)), key=lambda i: (gain[i], i)):
            groups.setdefault((self.rows[i][0].res, self.rows[i][0].life), []).append(i)
        tiers, tries = sorted(groups), []
        # в гнёздах ступени: k рун сопротивлений, потом m рун здоровья, остальное — железо
        for ks in itertools.product(*([(k, m) for k in range(n + 1) for m in range(n - k + 1 if t[1] else 1)] for t in tiers for n in (len(groups[t]),))):
            add = {}
            for t, (k, m) in zip(tiers, ks):
                for ways_, ids in ((lifes, groups[t][k:k + m]), (irons, groups[t][k + m:])):
                    for i in ids:
                        for sid, x in ways_[i].items():
                            add[sid] = add.get(sid, 0.0) + x
            worth, have = race(*numbers(add)), bare if plain else [h + add.get(e, 0) for h, e in zip(bare, ELEMENTS)]
            most = self.most(worth, low, lack, sum(t[0] * k for t, (k, _m) in zip(tiers, ks))) if plain else worth(*caps)
            tries.append((-most, ks, worth, have))
        top = None
        for most, ks, worth, have in sorted(tries, key=lambda x: x[:2]):
            if top is not None and -most <= top[0] * (1 + SAME):
                break
            got = self.fill(worth, have, caps, [(t[0], groups[t][:k]) for t, (k, _m) in zip(tiers, ks) if k], plain)
            if got is not None and (top is None or got[0] > top[0] * (1 + SAME)):
                top = got[0], got[1], [i for t, (k, m) in zip(tiers, ks) for i in groups[t][k:k + m]]
        return tuple(LIFE if i in top[2] else top[1].get(i, IRON) for i in range(len(irons)))

    @staticmethod
    def most(worth, low, lack, all_):
        """Больше этого живучести руны, что вместе дают all_ процентов сопротивлений, не прибавят: как бы ни делились проценты между стихиями, лучше всего
        отдать их одной, остаток — другой (живучесть от них выпукла). lack — сколько до пределов недостаёт."""
        (f, c, z), (a, b, d) = low, lack
        if all_ >= a + b + d:
            return worth(f + a, c + b, z + d)
        top = 0
        for one, two in ((0, 1), (0, 2), (1, 0), (1, 2), (2, 0), (2, 1)):
            got = [0, 0, 0]
            got[one] = x = min(lack[one], all_)
            got[two] = y = min(lack[two], all_ - x)
            got[3 - one - two] = all_ - x - y
            v = worth(f + got[0], c + got[1], z + got[2])
            if v > top:
                top = v
        return top

    @staticmethod
    def gains(irons, race, numbers, have):
        """Сколько живучести даёт железо каждого гнезда. Железо растит разные статы (уклонение и щит) — каждый весит столько, сколько прибавляет
        живучести герою с сопротивлениями have."""
        full = {}
        for way in irons:
            for sid, x in way.items():
                full[sid] = full.get(sid, 0.0) + x
        each = {sid: 1.0 for sid, x in full.items() if x}
        if len(each) > 1:
            now = race(*numbers({}))(*have)
            each = {sid: math.log(race(*numbers({sid: full[sid]}))(*have) / now) / full[sid] for sid in each}
        return [sum(x * each.get(sid, 0) for sid, x in way.items()) for way in irons]

    def fill(self, worth, have, caps, tiers, plain):
        """Лучшие руны сопротивлений: (мера, {гнездо: стихия}). worth — мера сопротивлений (toughness.race), have — сопротивления героя без этих рун,
        caps — их пределы, tiers — [(сколько процентов даёт руна, гнёзда)], plain — руна стихии даёт её одну. None — при любой раскладке хоть
        одна из рун лишняя: на её месте железо не хуже."""
        (F, C, Z), (f, c, z), best, small = caps, have, None, tiers[0][0] if tiers else 0
        spare = F - f + small, C - c + small, Z - z + small         # с такой прибавкой к стихии самая малая из рун в ней уже лишняя
        for a, b, d, pick in splits(tuple((res, len(ids)) for res, ids in tiers)):
            if plain:
                if a and a >= spare[0] or b and b >= spare[1] or d and d >= spare[2]:
                    continue
                x, y, w = f + a, c + b, z + d
            else:
                x, y, w = have
                for (_res, ids), ns in zip(tiers, pick):
                    way = self.rows[ids[0]][1]
                    for e, n in zip(ELEMENTS, ns):
                        got = way[e]
                        x, y, w = x + n * got.get(ELEMENTS[0], 0), y + n * got.get(ELEMENTS[1], 0), w + n * got.get(ELEMENTS[2], 0)
            v = worth(x if x < F else F, y if y < C else C, w if w < Z else Z)
            if best is None or v > best[0]:
                best = v, pick
        if best is None:
            return None
        return best[0], {i: e for (_res, ids), ns in zip(tiers, best[1]) for i, e in zip(ids, itertools.chain(*([e] * n for e, n in zip(ELEMENTS, ns))))}

    def kept(self, picks):
        """Та же расстановка, где руны, что уже на месте, остаются: одинаковые гнёзда равны."""
        out, same = list(picks), {}
        for i, (s, way) in enumerate(self.rows):
            same.setdefault((*s[2:], tuple(sorted(way[IRON].items()))), []).append(i)
        for ids in same.values():
            need = collections.Counter(picks[i] for i in ids)
            rest = []
            for i in ids:
                if need[self.now[i]] > 0:
                    out[i] = self.now[i]
                    need[self.now[i]] -= 1
                else:
                    rest.append(i)
            for i, kind in zip(rest, sorted(need.elements(), key=KINDS.index)):
                out[i] = kind
        return tuple(out)

    def nearest(self, near=CALL):
        """Расстановка слабее лучшей не больше чем на near, ради которой меняют меньше всего рун. Меняют по одной, каждую — туда, где живучести прибавится больше.
        Дороже всего руна в надетом: старую она уничтожит, а в находку руны вставляют новые и так, — поэтому идут и от нынешних рун, и от них же
        с лучшими в находке (fresh), а потом возвращают в надетое всё, без чего можно (spared)."""
        best = self.kept(self.picks)
        goal, got = self.worth(best) - near, []
        far = lambda picks: (sum(a != b for a, b, new in zip(picks, self.now, self.fresh) if not new), sum(a != b for a, b in zip(picks, self.now)))      # noqa: E731
        for at in dict.fromkeys((self.now, tuple(b if new else a for a, b, new in zip(self.now, best, self.fresh)))):
            while self.worth(at) < goal:
                if far(at)[1] + 1 >= far(best)[1]:
                    at = best
                    break
                at = max((at[:i] + (kind,) + at[i + 1:] for i in range(len(at)) if at[i] == self.now[i] for kind in self.may(i) if kind != at[i]), key=self.worth)
            got.append(self.spared(at, goal))
        return min(got, key=far)

    def spared(self, at, goal):
        """Расстановка at не слабее goal, где в надетом меняют меньше рун: руну надетого оставляют, а нужную ставят в находку (fresh)."""
        mine = [i for i, new in enumerate(self.fresh) if new]
        while mine:
            less = []
            for i in (i for i, new in enumerate(self.fresh) if not new and at[i] != self.now[i]):
                back = at[:i] + (self.now[i],) + at[i + 1:]
                less += [q for q in [back] + [back[:j] + (kind,) + back[j + 1:] for j in mine for kind in self.may(j) if kind != back[j]] if self.worth(q) >= goal]
            if not less:
                break
            at = max(less, key=self.worth)
        return at

    def may(self, i):
        """Какие руны встанут в гнездо i: здоровье — когда герою она уже падает."""
        return KINDS if self.rows[i][0].life else KINDS[:-1]

    def shifted(self):
        """Статы героя, которые с лучшими рунами не такие, как с нынешними."""
        if not self.picks or self.kept(self.picks) == self.now:
            return set()
        best, stand = self.wearing(self.picks), self.wearing(self.now)
        return {s for s in self.sids if best[s]['total'] != stand[s]['total']}

    def changes(self):
        """Какие руны сменить, чтобы герой стал таким, каким его меряют, — без мелочей (nearest): [(что стоит — вид руны или None, что поставить,
        [места])]."""
        out = {}
        for (s, _way), now, kind in zip(self.rows, self.now, self.nearest() if self.picks else self.now):
            if now != kind:
                places = out.setdefault((now, kind), [])
                if s.place not in places:
                    places.append(s.place)
        return [(now, kind, places) for (now, kind), places in out.items()]


def every(side):
    """Все расстановки стороны, лучшая первой: [(живучесть, что в гнёздах)] — для проверки best."""
    got = [(side.worth(picks), picks) for picks in itertools.product(*(side.may(i) for i in range(len(side.rows))))]
    return sorted((x for x in got if x[0] is not None), key=lambda x: -x[0])
