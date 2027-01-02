# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Предел стата: сколько его нужно. Один механизм для всех статов, у которых есть «сколько нужно».

Откуда предел — говорит таблица статов каталога: у сопротивлений это cap (75 и прибавки к нему — его считает
heromodel), у остальных поле limit:

  reserve — дух: сколько его занимают умения, которые на шаге в ходу (окно умения в плане: от «Надеть» до «Снять»), и их
            камни поддержки, которые сами занимают дух;
  require — атрибуты: сколько их требуют вещи и камни шага. Каждая вещь и каждый камень требует атрибута не меньше своего
            числа, поэтому предел — наибольшее из требований, а не их сумма.

Два предела на шаге (их решение 2026-11-30):
  * для ОЦЕНКИ вещей (herostats.compare, slot_item) — наибольшая потребность от этого шага до конца этапа (Prep.ahead): план
    готовится к умениям, которые придут в том же этапе (снайпер с «Охотничьих угодий» — скипетр с духом на «Берегу реки»
    уже нужен). Умения шага впереди занимают дух у героя, который к нему дошёл: с камнем не ниже запланированного и с узлами, которые
    он по плану к нему возьмёт (Prep.coming). «Этапы» показывают то же для первого шага этапа (Prep.stages), но по плану и с деревом этапа
    целиком;
  * для ПРЕДУПРЕЖДЕНИЯ «умениям не хватит» (herostats.shortfall) — то, что в ходу на самом шаге (Prep.at).

На шаге, где план одно снимает («Снять»), а другое ставит, старое и новое вместе не бывают: в ходу сначала одно, потом другое. Предел
такого шага — больший из двух наборов, а не их сумма (Prep.turns): и дух умений, и место камней поддержки.

Что программа с пределом делает, — только понижает: часть стата до предела считается в группе стата из действующего списка
слота, излишек сверх предела — в «если остальное равно». Предел не известен — стат считается как обычно, без предела.

Цена духа умения (Prep.cost):
  * игра знает число (каталог: камень, spirit — по уровням камня или одно на все уровни) — на уровне камня шага: у героя
    по забегу, если программа его знает (levels — отмеченная ступень «уровень N»), иначе запланированном (наибольшая
    ступень «уровень N» со сроком не позже шага, иначе стартовый уровень камня); на шагах впереди — не ниже
    запланированного на том шаге (герой к нему придёт);
  * постоянных приспешников у умения, где каждый занимает свою цену (метка игры MultipleReservation), столько, сколько
    выбрано в меню умения игры: автор называет число полем minions («Сколько»), не назвал — как ставит игра
    (skill_desired_initial_amount, иначе один: reserve.count); первые reserve.free из них не занимают ничего (скелеты-воины
    скипетра: два бесплатных из двух — poe2db, история версий 0.2.0);
  * «эффективность резерва» с дерева: занято = (цена + дух камней поддержки) × множители резерва / (1 + сумма эффективности / 100)
    (poe2wiki Reservation; какое свойство игры к какому умению относится — rules.reservation каталога); «на N% меньше
    эффективности» умножает саму эффективность: «50% less Reservation Efficiency» — занято вдвое больше. Узлы — версия
    дерева этапа (план), на забеге — взятые героем, на шагах впереди — и следующие по плану. Эффективность от качества камня (у
    одиннадцати умений) план не знает: без неё занято больше. До целого — whole;
  * приручённый зверь («Companion: Plague Harvester») занимает не число, а долю всего духа героя: 42,3% / (1 + эффективность
    удержания) — сколько бы духа у героя ни было. Доли знает игра (reserve.share каталога, beast), число автора (spiritCost) при
    известной доле не в счёт. У героя с духом T зверь занимает T × доля; духа хватает, когда T ≥ прочие умения + T × доли зверей, то
    есть предел — прочие / (1 − доли) (whole);
  * игра числа не знает (призрак, чью цену задаёт связанный монстр; зверь, чьей доли нет в каталоге; джинн, когда план не знает его узла восхождения;
    умение, которого в данных нет) — джинн узла восхождения героя (fromNode) дух не занимает (Prep.game) —
    цену вписывает автор, поле spiritCost умения: столько занимает умение — или один его приспешник, если их у умения
    несколько (MultipleReservation), — как пишет игра у умения. Не вписана у умения, которое по данным игры дух занимает, —
    цена не известна, а с ней и предел духа на шагах, где оно в ходу.
Камень поддержки, который сам занимает дух (у камня в данных spirit), прибавляет своё число, пока вставлен, а камень с
множителем удержания (reserveMult) увеличивает всё, что удерживает его умение (held); из камней одного гнезда (part) в ходу
последний вставленный. «Богохульство» занимает дух за каждое проклятие в своих гнёздах
(reserve.perCurse каталога: «Reserves 60 Spirit per socketed Curse»): столько, сколько камней умений в его гнёздах
вставлено к шагу (Prep.socketed_at); нет ни одного — дух не занимает.
Тем же счётом (Prep.counted) программа решает, хватит ли герою духа на умение, которого у него ещё нет, и на камень поддержки, который сам
занимает дух: ответ F2 о неогранённом камне — по умениям и камням, что у героя стоят (Prep.joins), «нужно N духа» у цели — цена самого
умения (Prep.price). Новому умению с несколькими приспешниками нужен дух на первого (Prep.fresh); у тех, что стоят, в счёте все,
кого ждёт план, пока их вмещает дух героя (Prep.standing).

Требование атрибута: камни умений в ходу — на уровне камня шага (как у духа; доли атрибутов — attrneed.gem_weights,
числа по уровню — правило gemAttr), камни умений в гнёздах мета-умений — так же, на уровне «как можно выше», названные базы вещей периодов слотов на шаге (attrneed.sources), на забеге — и
надетые вещи (worn); «на N% меньше требований» дерева шага снижает каждое (attrneed.tree_gives: ease). Умение, которое
даёт вещь, требует столько же, сколько вещь, — отдельно не считается. Оружие требует с правилами игры: «Кровь гиганта (Giant's
Blood)» утраивает его требования, а с «Вертексом (The Vertex)» камни умений или снаряжение не требуют ничего (attrneed.WeaponRules).

Чистые функции: на входе каталог и план (уже со справкой игры: gamedata.with_facts, core.norm_plan), на выходе числа.
"""
import math
import re
from fractions import Fraction

import ascendancy
import attrneed
import buildstage
import core
import flaskplaces
import gamedata
import hands
import heroinput
import logtext
import places

KINDS = ('reserve', 'require', 'charms')
QUEST_POINTS = 2                    # сколько очков пассивных умений даёт задание (все двенадцать кампании 1.0: knowledge/landmarks.json)
MANY = 'MultipleReservation'        # метка игры: каждый приспешник умения занимает свою цену


def kinds(cat):
    """Статы с пределом из таблицы статов каталога: {стат: reserve | require}."""
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    return {sid: s['limit'] for sid, s in table.items() if s.get('limit') in KINDS}


def gem_of(cat, title):
    """Камень умения из данных игры по названию цели («Русское (English)»): запись справки игры (gamedata.fact_index:
    level, keys, spirit?, reserve?, ascendancy?). Имя камня-заготовки («Spectre: {0}») подходит к любому такому имени, whom — чьё
    имя в него подставлено («Companion: Plague Harvester» — Plague Harvester). None — такого камня в данных нет."""
    gems = gamedata.fact_index(cat)['gems']
    name = attrneed.english(title)
    if name in gems:
        return gems[name]
    for own, rec in gems.items():
        if '{0}' in own and re.fullmatch(re.escape(own).replace(r'\{0\}', '.+'), name):
            return dict(rec, whom=heroinput.chosen({'name': own}, name))
    return None


def beast(gem, whom):
    """Какую долю всего духа героя удерживает приручённый зверь whom (имя монстра) по данным игры (reserve.share записи камня gem): 0,474 у
    «Mighty Silverfist». None — камень не зверя, зверь не назван, или его доли каталог не знает."""
    x = (((gem or {}).get('reserve') or {}).get('share') or {}).get(whom)
    return None if x is None else Fraction(str(x)) / 100


def stone(gem):
    """Что камень поддержки (запись каталога) меняет в удержании умения: {own — сколько духа занимает сам (в данных — одно число),
    times — во сколько раз больше удерживает умение с ним (reserveMult), life — умение с ним удерживает здоровье вместо духа
    (lifeForSpirit)}."""
    return {'own': (gem.get('spirit') or [0])[0], 'times': Fraction(gem.get('reserveMult') or 100, 100), 'life': bool(gem.get('lifeForSpirit'))}


def _support(cat, title):
    """stone камня поддержки по названию цели; None — удержания он не меняет."""
    name = attrneed.english(title)
    for g in ((cat or {}).get('gems') or {}).values():
        if g.get('type') == 'support' and g.get('name') == name and any(g.get(k) for k in ('spirit', 'reserveMult', 'lifeForSpirit')):
            return stone(g)
    return None


def efficiency(rule, values, types, nodes):
    """«Эффективность резерва» узлов nodes для умения с метками types: (на сколько процентов она больше обычной,
    множитель резерва). rule — правило reservation каталога, values — числа узлов (treevalues.json). Метка с «!» в правиле —
    умениям без этой метки."""
    inc, more, mult = 0, Fraction(1), Fraction(1)
    fits = lambda tags: tags is not None and all((t[1:] not in types) if t[0] == '!' else t in types for t in tags)      # noqa: E731
    for nid in nodes or ():
        for gid, v in (values or {}).get(nid) or ():
            if fits((rule.get('efficiency') or {}).get(gid)):
                inc += v
            for n, tags in (rule.get('moreEfficiency') or {}).get(gid) or ():
                if fits(tags):
                    more *= Fraction(100 + n, 100)
            if fits((rule.get('more') or {}).get(gid)):
                mult *= Fraction(100 + v, 100)
    if more != 1:
        inc = (100 + inc) * more - 100
        inc = int(inc) if inc == int(inc) else round(float(inc), 1)
    return inc, mult


def divisor(inc):
    """На что эффективность удержания (efficiency) делит цену: 1,1 — «повышение на 10%». Ноль и меньше — эффективности не осталось."""
    return 1 + Fraction(inc).limit_denominator(10) / 100


def dearer(inc, mult):
    """Во сколько раз с такой эффективностью (efficiency) удержание дороже обычного; дешевле или как обычно — 1."""
    return max(Fraction(1), mult / divisor(inc)) if divisor(inc) > 0 else Fraction(1)


def held(price, stones, k=1, own=1):
    """Сколько духа удерживает умение вместе с камнями поддержки, точными числами: [само умение, прибавка каждого камня порядком
    stones]. price — цена умения по данным игры, stones — его камни (stone), k и own — во сколько раз дерево меняет цену умения и
    дух самих камней. Множитель камня (times) увеличивает всё, что удерживает умение с камнями, и это прибавка самого камня. Меньше
    обычного он только у цены умения: действует ли он и на дух других камней, у героев лестницы не видно, а «хватит» при нехватке
    хуже лишних единиц."""
    for s in stones:
        k *= min(1, s['times'])
    out = [price * k] + [s['own'] * own for s in stones]
    total = sum(out)
    for n, s in enumerate(stones, 1):
        more = total * (max(1, s['times']) - 1)
        out[n] += more
        total += more
    return out


def whole(groups, shares=None, spirit=None):
    """Дух умений целым числом: groups — [(сколько раз платят, [точная цена каждой части])] по умениям -> (всего, [[целое каждой
    части]]). Как округляет игра, она не говорит. У героев лестницы, чей дух занят впритык (26.12.2026), сходятся два способа — всю
    сумму вверх и каждое умение до ближайшего; «каждое вверх» у троих просит больше, чем у них есть. Берём большее из двух. Целые
    частей в сумме дают ровно это число: каждая округлена вниз или вверх, вверх — те, у кого дробь больше.

    shares — [[какую долю ВСЕГО духа героя берёт часть сверх своей цены]] в том же порядке (приручённые звери; None — долей нет): вместе они
    округляются один раз, вверх. spirit — сколько у героя духа. None — берём наименьший, при котором его хватает всем (T ≥ цены + T × доли,
    то есть цены / (1 − доли)): это и есть «всего», больше — тоже хватит. Доли вместе берут весь дух — такого нет: «всего» — None, целые —
    без долей."""
    shares = shares or [[0] * len(xs) for _times, xs in groups]
    part = sum(times * sum(ys) for (times, _xs), ys in zip(groups, shares))
    least = [sum(times * sum(xs) for times, xs in groups), sum(times * math.floor(sum(xs) + Fraction(1, 2)) for times, xs in groups)]
    never = spirit is None and part >= 1
    if spirit is None:
        spirit = 0 if never else math.ceil(max(least) / (1 - part))
    units = [(x + y * spirit, n, m) for n, ((times, xs), ys) in enumerate(zip(groups, shares)) for _ in range(times)
             for m, (x, y) in enumerate(zip(xs, ys))]
    total = max(math.ceil(least[0] + part * spirit), least[1] + math.ceil(part * spirit))
    out = [[0] * len(xs) for _times, xs in groups]
    for x, n, m in units:
        out[n][m] += math.floor(x)
    up = sorted(units, key=lambda u: math.floor(u[0]) - u[0])
    for k in range(total - sum(map(sum, out))):
        _x, n, m = up[k % len(up)]
        out[n][m] += 1
    return None if never else total, out


def _int(x):
    return core.is_int(x) and not isinstance(x, bool)


def _rank(lim):
    """Какой из пределов больше: не известный — больше любого числа."""
    return lim['value'] is None, lim['value'] or 0


def _codes(reward):
    """Коды награды цели маршрута (поле reward: один или список) списком."""
    return [reward] if isinstance(reward, str) else reward or []


class Prep:
    """Всё, что о пределах на любом шаге можно знать заранее, — считается один раз на план: умения, их камни и цены,
    ступени уровня камня, камни поддержки, требования вещей. at — пределы на шаге, ahead — для оценки (до конца этапа)."""

    def __init__(self, cat, plan, tree_lines=None, tree_values=None):
        self.cat, self.plan = cat, plan
        self.lines, self.values = tree_lines or {}, tree_values or {}
        self.kinds = kinds(cat)
        self.rule = ((cat or {}).get('rules') or {}).get('reservation') or {}
        self.gem_rule = (cat or {}).get('rules') or {}
        steps = plan.get('steps') or []
        self.steps = [s['id'] for s in steps]
        self.idx = {s['id']: i for i, s in enumerate(steps)}
        self.last = len(steps) - 1
        self.by = buildstage.per_step(plan)
        goals = [g for g in plan.get('goals') or [] if isinstance(g, dict) and g.get('id')]
        by_id = {g['id']: g for g in goals}
        self.skills = [g for g in goals if g.get('kind') == 'skill']
        self.gem = {g['id']: gem_of(cat, g.get('title')) for g in self.skills} if cat else {}
        self.by_row = {'skill:%s' % g['id']: g for g in self.skills}       # строка вида «Игра» -> её умение
        # умение, которое даёт вещь плана (поле grantedBy — цель-предмет слота): его уровень и требования — у вещи
        self.by_item = {g['id'] for g in self.skills if (by_id.get(g.get('grantedBy')) or {}).get('slot')}
        self.weights = {}
        for g in self.skills:
            if g['id'] not in self.by_item and cat:
                w = attrneed.gem_weights(cat, g.get('title'))
                if w:
                    self.weights[g['id']] = w
        # ступени уровня камня, записанные автором со сроком: умение -> [(шаг, уровень)]
        self.rungs = {}
        for g in goals:
            if g.get('kind') == 'gem' and g.get('part') == 'level' and str(g.get('title')).isdigit() \
                    and g.get('need') in self.idx and g.get('for') in by_id:
                self.rungs.setdefault(g['for'], []).append((self.idx[g['need']], int(g['title'])))
        # камни поддержки умения и что каждый меняет в удержании духа: умение -> [(цель, _support)]. Камень без срока (план камней по
        # порядку) — с шага, с которого его можно вставить (attrneed.support_soonest); на этом маршруте нельзя — не в счёт
        soon = attrneed.support_soonest(cat, plan) if cat else {}
        self.sups = {}
        for g in goals:
            if g.get('kind') == 'support' and g.get('for') in by_id and cat:
                at = soon.get(g['id'], 0)
                if at is not None:
                    self.sups.setdefault(g['for'], []).append((dict(g, need=self.steps[at]) if at else g, _support(cat, g.get('title'))))
        # шаг -> id умений и камней поддержки, которые план на нём снимает («Снять») и ставит; камень, вставленный в умение, которое на
        # этом же шаге снимают, — не новый: без того умения его нет
        self.leave, self.enter = {}, {}
        for field, steps_of in (('until', self.leave), ('need', self.enter)):
            for g in goals:
                at = self.idx.get(g.get(field)) if g.get('kind') in ('skill', 'support') and not g.get('slot') else None
                if at is not None and not (field == 'need' and {g['id'], g.get('for')} & self.leave.get(at, set())):
                    steps_of.setdefault(at, set()).add(g['id'])
        # требования названных баз вещей слотов: [(первый шаг, последний, что это, {атрибут: число}, held — attrneed.sources)]
        # камни поддержки плана, вставленные на шагах: вместимость (attrneed.supports_in_use); умения, которые даёт только
        # предмет, и уровень зон к шагу — по нему уровень предмета (а с ним и умения) по плану
        self.sup_use = attrneed.supports_in_use(cat, plan, self.idx) if cat else []
        # Камни умений в гнёздах мета-умения (skillGem — gamedata.with_facts: «Путы времени» в «Богохульстве»): в ходу, как
        # камень поддержки без срока, — с шага, с которого его можно вставить (support_soonest), до «Снять» мета-умения;
        # в гнезде (part) его вынимает следующий камень этого гнезда — и поддержка тоже: мета-умение -> [(цель, доли
        # атрибутов)]; parts — (мета-умение, гнездо) -> [первый шаг каждого камня гнезда]
        self.socketed, self.parts = {}, {}
        for g in goals:
            if g.get('kind') != 'support' or g.get('for') not in by_id or not cat:
                continue
            at = soon.get(g['id'], 0)
            if at is None:
                continue
            row = dict(g, need=self.steps[at]) if at else dict(g)
            row['until'] = g.get('until') or by_id[g['for']].get('until')
            self.parts.setdefault((g['for'], g.get('part') or '#' + g['id']), []).append(self.span(row)[0])
            if _int(g.get('skillGem')):
                self.socketed.setdefault(g['for'], []).append((row, attrneed.gem_weights(cat, g.get('title')) or {}))
        self.still = places.silent(cat, plan) if cat else {}
        self.from_item = [g for g in self.skills if g.get('fromItem')]
        self.reach = gamedata._step_reach(cat, steps) if cat else {}
        # уровень зон к каждому шагу (с картами) и род камня умения (камень духа делают из своих неогранённых камней) —
        # для уровня камня «как можно выше» (reachable)
        self.zone = attrneed.zone_reach(cat, steps) if cat else []
        kinds_by_name = {r.get('name'): r.get('type') for r in ((cat or {}).get('gems') or {}).values()
                         if isinstance(r, dict) and r.get('type') != 'support'}
        self.gem_kind = {g['id']: kinds_by_name.get(attrneed.english(g.get('title'))) for g in self.skills}
        self.items = []
        if cat and steps:
            rows, _ = attrneed.sources(cat, plan)
            self.items = [(r['at'], r['until'], r['what'], r['need'], r.get('held')) for r in rows if r['tab'] == 'items']
        self.weapons = attrneed.WeaponRules(cat, plan, self.lines) if self.items or self.weights or self.socketed else None
        self._eff, self._ease, self._asc = {}, {}, {}
        # задания маршрута, которые дают очки пассивных умений: шаги, к которым план их делает
        self.quests = [self.idx[g['need']] for g in goals if g.get('need') in self.idx and logtext.POINTS in _codes(g.get('reward'))]

    # --- окна и уровни ---------------------------------------------------------------------------------

    def span(self, g):
        """Шаги, на которых цель в ходу: от «Надеть» (need; у камня поддержки — «вставить») до «Снять» (until)
        включительно. Нет шага — с начала или до конца маршрута."""
        first = self.idx.get(g.get('need'), 0) if g.get('need') else 0
        last = self.idx.get(g.get('until'), self.last) if g.get('until') else self.last
        return first, last

    def in_use(self, g, pos, off=None):
        """В ходу ли умение g на шаге: его срок и ничто его не выключает — предмет плана (places.silent), а у самого героя (off — id умений,
        core: barred) — то, что на нём надето."""
        first, last = self.span(g)
        return first <= pos <= last and (pos not in self.still.get(g['id'], ()) if off is None else g['id'] not in off)

    def turns(self, pos):
        """Наборы того, что на шаге в ходу вместе: [{id умений и камней поддержки, которых в наборе нет}]. План на шаге одно снимает, другое
        ставит — сначала в ходу старое без нового, потом новое без старого; иначе набор один, и в нём всё."""
        old, new = self.leave.get(pos), self.enter.get(pos)
        return (new, old) if old and new else (set(),)

    def planned(self, g, pos):
        """Запланированный уровень камня умения на шаге: наибольшая ступень «уровень N» со сроком не позже шага, иначе
        стартовый (gemFrom). Ступеней в плане нет (уровень камня поднимают, как только можно: их решение 2026-12-15) —
        тот уровень, до которого камень можно поднять к шагу (reachable), но не ниже стартового. None — не известен."""
        due = [lv for at, lv in self.rungs.get(g['id'], ()) if at <= pos]
        if _int(g.get('gemFrom')):
            due.append(g['gemFrom'])
            top = self.reachable(g, pos) if g['id'] not in self.rungs else None
            if top:
                due.append(top)
        return max(due) if due else None

    def reachable(self, g, pos):
        """До какого уровня камень умения можно поднять к шагу pos: не выше того, что герою по уровню (таблица gemLevels
        плана; уровень героя по плану — уровень зон к шагу: attrneed.zone_reach), и того, что уже падает (неогранённые
        камни умения, у камня духа — свои: правило uncut). None — не известно."""
        z = self.zone[pos] if 0 <= pos < len(self.zone) else None
        if not _int(z):
            return None
        wear = max((n for n, need in enumerate(self.plan.get('gemLevels') or (), 1) if _int(need) and need <= z), default=None)
        kind = 'spirit' if self.gem_kind.get(g['id']) == 'spirit' else 'skill'
        drops = ((self.gem_rule.get('uncut') or {}).get(kind)) or {}
        drop = max((int(n) for n, at in drops.items() if str(n).isdigit() and _int(at) and at <= z), default=None)
        # с зон карт старшие камни падают не все сразу (правило mapGems: с такого уровня зоны — от и до такого уровня)
        top = None
        for row in self.gem_rule.get('mapGems') or ():
            if isinstance(row, (list, tuple)) and len(row) == 3 and _int(row[0]) and _int(row[2]) and z >= row[0]:
                top = row[2]
        if drop and top:
            drop = min(drop, top)
        return min(wear, drop) if wear and drop else None

    def level(self, g, pos, levels=None, future=False):
        """Уровень камня умения на шаге: у героя по забегу (levels), иначе запланированный; на шаге впереди (future) — не
        ниже запланированного на нём: герой к нему придёт. (уровень, откуда: run | plan) или (None, None)."""
        plan = self.planned(g, pos)
        if levels and _int(levels.get(g['id'])):
            run = levels[g['id']]
            if future and plan is not None and plan > run:
                return plan, 'plan'
            return run, 'run'
        return (plan, 'plan') if plan is not None else (None, None)

    def socketed_at(self, mid, pos):
        """Камни умений, которые к шагу pos стоят в гнёздах мета-умения mid: [(цель, доли атрибутов)] — в ходу и ещё не
        вынуты следующим камнем своего гнезда."""
        out = []
        for row, w in self.socketed.get(mid, ()):
            first, last = self.span(row)
            nxt = [f for f in self.parts.get((mid, row.get('part') or '#' + row['id']), ()) if first < f <= pos]
            if first <= pos <= last and not nxt:
                out.append((row, w))
        return out

    def supports_at(self, g, pos, gone=()):
        """Камни поддержки умения g, которые на шаге pos меняют удержание духа: [(цель, stone)]. В гнезде (part) — последний вставленный
        к шагу, каким бы он ни был: на его место встал обычный камень — прежний больше ничего не меняет. gone — камни, которых в наборе
        шага нет (turns)."""
        live = {}
        for s, x in self.sups.get(g['id'], ()):
            first, last = self.span(dict(s, until=s.get('until') or g.get('until')))
            if first <= pos <= last and s['id'] not in gone:
                key = s.get('part') or '#' + s['id']
                if key not in live or first >= live[key][0]:
                    live[key] = (first, s, x)
        return [(s, x) for _first, s, x in live.values() if x]

    def socket_level(self, row, pos):
        """Уровень камня умения в гнезде мета-умения на шаге: «как можно выше» (reachable), но не ниже того, с какого его
        огранивают (skillGem)."""
        top = self.reachable(row, pos)
        return max(row['skillGem'], top) if top else row['skillGem']

    def top_level(self, g):
        """Самый высокий уровень камня, какой план называет у умения (ступени и стартовый) — для справки «Из игры»."""
        found = [lv for _, lv in self.rungs.get(g['id'], ())] + ([g['gemFrom']] if _int(g.get('gemFrom')) else [])
        return max(found) if found else None

    # --- цена духа ---------------------------------------------------------------------------------------

    def game(self, g):
        """Что игра знает о цене духа умения: {known — умение есть в данных, reserves — занимает ли дух (None — не
        известно: умения в данных нет), costs — цена по уровням камня (одно число — на все уровни) или None — числа нет,
        share — у приручённого зверя вместо числа: какую долю всего духа он занимает (beast),
        free, count — сколько приспешников по умолчанию игры, many — каждый приспешник занимает свою цену, types}."""
        gem = self.gem.get(g['id'])
        if gem is None:
            return {'known': False, 'reserves': None, 'costs': None, 'share': None, 'free': 0, 'count': 1, 'many': False, 'types': set(),
                    'perCurse': None}
        res = gem.get('reserve') or {}
        # Умение, которое даёт узел восхождения героя (fromNode — ascendancy.mark), а в данных игры у него только метка типа
        # HasReservation без числа резерва, дух не занимает: у камня, который занимает, игра пишет «Reservation: N Spirit»
        # (poe2db, 2026-12-02: у «Скелета-снайпера» есть; у джиннов «Ученицы Варашты», «Призыва адской гончей», «Временного
        # разлома» — нет; их игрок: «это умение не потребляет дух»)
        if g.get('fromNode') and res.get('unknown') and not gem.get('spirit'):
            res = {}
        costs = list(gem['spirit']) if gem.get('spirit') and not res.get('unknown') else None
        types = set(res.get('types') or ())
        return {'known': True, 'reserves': bool(res) or bool(gem.get('spirit')), 'costs': costs, 'share': beast(gem, gem.get('whom')),
                'free': res.get('free') or 0, 'count': res.get('count') or 1, 'many': MANY in types, 'types': types,
                'perCurse': res.get('perCurse') if _int(res.get('perCurse')) else None}

    def count(self, g, info=None):
        """Сколько приспешников умение призывает: у умения, где каждый занимает свою цену, — число автора (minions), иначе
        как ставит игра; у остального — как ставит игра."""
        info = info or self.game(g)
        own = g.get('minions')
        if info['many'] and _int(own) and own >= 1:
            return own
        return info['count']

    def efficiency(self, types, nodes):
        """efficiency для умения с метками types и узлов nodes — посчитанное помнится."""
        key = (frozenset(types), tuple(nodes or ()))
        if key not in self._eff:
            self._eff[key] = efficiency(self.rule, self.values, types, nodes)
        return self._eff[key]

    def cost(self, g, pos, nodes, levels=None, future=False, real=None):
        """Цена умения g на шаге pos — или у самого героя (real: (уровень камня, сколько проклятий в гнёздах, сколько приспешников —
        None: сколько ждёт план)): {goal, what, by — game | author, level, base — цена одного приспешника по данным игры, paid —
        сколько приспешников её платят, eff — эффективность резерва; price и times — что и сколько раз платят (counted забирает их и
        ставит spirit — сколько духа занято); share — у приручённого зверя вместо цены: доля всего духа по данным игры} — или {…, unknown: True}: умение дух занимает, а цены не знают ни игра, ни автор. None —
        умение дух не занимает (или цена — ноль: все его приспешники бесплатны)."""
        info = self.game(g)
        own = g.get('spiritCost') if _int(g.get('spiritCost')) and g['spiritCost'] >= 0 else None
        paid = max(0, (real and real[2] or self.count(g, info)) - info['free'])
        rec = {'goal': g['id'], 'what': g.get('title') or g['id']}

        def game(**more):
            # цена по данным игры — и чем её меняет дерево; эффективности удержания не осталось — цена не известна
            inc, mult = self.efficiency(info['types'], nodes)
            if divisor(inc) <= 0:
                return dict(rec, unknown=True)
            return dict(rec, by='game', **more, **({'eff': inc} if inc else {}), **({'mult': float(mult)} if mult != 1 else {}))
        if info['perCurse']:
            # «Богохульство»: за каждое проклятие в гнёздах — по данным игры; проклятий нет — дух не занимает
            n = real[1] if real else len(self.socketed_at(g['id'], pos))
            return game(base=info['perCurse'], paid=n, price=info['perCurse'] * n, times=1, perCurse=True) if n else None
        if info['share'] is not None:
            return game(share=info['share'], paid=1, price=0, times=1)

        def author():
            # цена автора — как пишет игра у умения: у умения с несколькими приспешниками — за одного; и ноль виден
            return dict(rec, by='author', price=own, times=paid if info['many'] else 1, **({'paid': paid} if info['many'] else {}))
        if info['costs'] is None:
            # умение, которое по данным игры дух не занимает (у умения восхождения нет числа резерва): ноль автора — то же
            # самое, строкой «— 0 (вписано у умения)» в составе предела он не идёт (поля «Дух» у такого умения нет)
            if own == 0 and info['known'] and not info['reserves']:
                return None
            if own is not None:
                return author()
            return dict(rec, unknown=True) if info['reserves'] else None
        if not paid:
            return None
        lv, src = (None, None) if len(info['costs']) == 1 else (real[0], 'run') if real else self.level(g, pos, levels, future)
        if not real and g['id'] in self.by_item and len(info['costs']) > 1:
            lv, src = None, None            # уровень умения вещи — у самой вещи: план его не знает
        if len(info['costs']) > 1 and lv is None:
            return dict(rec, unknown=True) if own is None else author()
        base = info['costs'][min(lv, len(info['costs'])) - 1] if lv else info['costs'][0]
        return game(base=base, paid=paid, price=base, times=paid, **({'level': lv, 'levelBy': src} if lv else {}))

    def reserve(self, pos, nodes, levels=None, future=False, off=None):
        """Предел духа на шаге: {value — сколько его нужно герою (None — не известно, или приручённые звери занимают его весь: сколько ни дай,
        не хватит), parts — умения и камни поддержки с ценой (в сумме — value), unknown — умения без цены}. Наборов на шаге два (turns) —
        тот, которому нужно больше."""
        best = None
        for gone in self.turns(pos):
            total, parts, unknown = self.counted([(g, self.supports_at(g, pos, gone), self.cost(g, pos, nodes, levels, future))
                                                  for g in self.skills if self.in_use(g, pos, off) and g['id'] not in gone], nodes)
            lim = {'value': None if unknown else total, 'parts': parts, 'unknown': unknown}
            if best is None or _rank(lim) >= _rank(best):
                best = lim
        return best

    def counted(self, rows, nodes, spirit=None):
        """Сколько духа занимают умения rows — [(умение, его камни поддержки (supports_at), его цена (cost))]: (всего — без умений, чьей цены
        не знает никто; части; умения без цены). Другого счёта духа в программе нет. spirit — сколько духа у героя: от него зависит, сколько
        занимает приручённый зверь; None — наименьший, при котором хватает всем (whole). share части — сколько процентов всего духа
        занимает зверь (с эффективностью удержания) или прибавляет к нему камень поддержки."""
        groups, shares, unknown = [], [], []            # умения: (сколько раз платят, точные цены частей, сами части); доли всего духа
        for g, live, c in rows:
            c, stones = c and dict(c), [x for _s, x in live]
            if any(x['life'] for x in stones):
                continue
            recs = [{'goal': s['id'], 'what': s.get('title') or s['id'], 'by': 'support', 'for': g['id']} for s, _x in live]
            inc, mult = self.efficiency(self.game(g)['types'], nodes)
            if c and c.get('unknown'):
                unknown.append({'goal': c['goal'], 'what': c['what']})
                c = None
            price, times, share = (c.pop('price'), c.pop('times'), c.pop('share', 0)) if c else (0, 1, 0)
            if c and c['by'] == 'author':
                # цена автора — число из окна умения в игре: эффективность и множители камней в нём уже есть
                groups.append((times, [price], [c]))
                shares.append([0])
                times, xs = 1, [x['own'] * dearer(inc, mult) for x in stones]
                ys = [0] * len(xs)
            else:
                # Эффективность удержания делит и дух самих камней поддержки: без этого пятеро героев лестницы занимали бы больше духа,
                # чем у них есть (26.12.2026). Действует ли на него и «удерживают на N% меньше», ни у кого из них не видно — не считаем.
                # Эффективности не осталось — цена умения не известна (cost), а камень занимает своё число
                rate = 1 / divisor(inc) if divisor(inc) > 0 else 1
                xs = held(price, stones, mult * rate, max(1, mult) * rate)
                # доля зверя растёт от камней поддержки так же, как цена, а дух самих камней — число
                ys = held(share, [dict(x, own=0) for x in stones], mult * rate)
                recs = [dict(r, eff=inc) if inc else r for r in recs]
                xs, ys, recs = (xs, ys, [c] + recs) if c else (xs[1:], ys[1:], recs)
            rows = [(x, y, dict(r, share=round(float(y * 100), 1)) if y else r) for x, y, r in zip(xs, ys, recs) if x or y or r is c]
            groups.append((times, [x for x, _y, _r in rows], [r for _x, _y, r in rows]))
            shares.append([y for _x, y, _r in rows])
        total, ints = whole([(times, xs) for times, xs, _recs in groups], shares, spirit)
        return total, [dict(r, spirit=n) for (_times, _xs, recs), ns in zip(groups, ints) for r, n in zip(recs, ns)], unknown

    # --- дух самого героя --------------------------------------------------------------------------------

    def fresh(self, g, level, nodes):
        """Строка counted умения g, которого у героя ещё нет: камень уровня level, камней поддержки пока нет. «Богохульство» — с одним
        проклятием: пока его нет, духа оно не занимает, но и не делает ничего. Приспешник — один: с ним умение уже работает, а
        остальных, которых ждёт план, ставят, когда хватит духа. Уровень умения от предмета — у предмета."""
        return g, (), self.cost(g, None, nodes, real=(None if g.get('fromItem') or g['id'] in self.by_item else level, 1, 1))

    def price(self, g, level, nodes, spirit=None):
        """Сколько духа нужно умению g, которого у героя ещё нет, камнем уровня level (fresh). 0 — не займёт, или его цены не знает никто.
        spirit — сколько духа у героя: без него о приручённом звере числа нет (0), его доля — share."""
        return self.counted([self.fresh(g, level, nodes)], nodes, spirit)[0]

    def share(self, g, nodes):
        """Сколько процентов всего духа займёт приручённый зверь умения g, которого у героя ещё нет, — с узлами nodes; не зверь — None."""
        return next((p['share'] for p in self.counted([self.fresh(g, 1, nodes)], nodes)[1] if p.get('share')), None)

    def standing(self, view, nodes, spirit=None):
        """Строки counted умений, которые у героя стоят (вид страницы «Игра»), — с отмеченным уровнем камня и вставленными камнями. Умение,
        которое план на этом шаге снимает (drop), уступает место: оно не в счёт. Цену умения с монстром задаёт монстр; её нет ни в
        данных, ни у автора — считаем начальную цену шаблона. Приспешников — сколько ждёт план; spirit — сколько духа у героя: на
        сколько его не хватает, столько ещё и не стоит (последнее умение уступает первым), но один у каждого есть."""
        out = []
        for r in (view or {}).get('holders') or ():
            g, have = self.by_row.get(r.get('id')), (r.get('base') or {}).get('have')
            if not g or not have or r.get('drop'):
                continue
            gem, curses = self.gem.get(g['id']) or {}, {row['id'] for row, _w in self.socketed.get(g['id'], ())}
            stones = [p['have'] for p in r.get('parts') or () if (p.get('have') or {}).get('title')]
            level = next((int(x['title']) for x in stones if x.get('part') == 'level' and str(x['title']).isdecimal()), None)
            real = level or have.get('itemLevel') or gem.get('level') or 1, sum(x['id'] in curses for x in stones), None
            c = self.cost(g, None, nodes, real=real)
            if c and c.get('unknown') and gem.get('spirit'):
                c = self.cost(dict(g, spiritCost=gem['spirit'][0]), None, nodes, real=real)
            live = [(x, _support(self.cat, x['title'])) for x in stones]
            out.append((g, [(x, s) for x, s in live if s], c))
        for _g, _live, c in reversed(out) if spirit is not None else ():
            while c and c.get('times', 0) > 1 and self.counted(out, nodes, spirit)[0] > spirit:
                c['times'] -= 1
        return out

    def joins(self, nodes, view, row, level, spirit, stone=None):
        """Встанет ли у героя, чей дух — spirit, умение строки row вида «Игра», которого у него ещё нет, камнем уровня level: 0 — встанет
        вместе со всеми, что стоят (standing), или духа не занимает; не встанет — сколько духа ему нужно. Приручённому зверю —
        сколько он займёт, когда духа хватит всем: доля нынешнего духа меньше того, чего герою не хватает. stone — (камень
        поддержки, который вставляют, и тот, на чьё место, — или None; ячейки плитки): тогда умение у героя уже стоит, а
        вопрос — о нём вместе с этим камнем."""
        g, rows, was = self.by_row.get(row['id']), self.standing(view, nodes, spirit), 0
        if stone:
            new, old = stone
            at = next((n for n, r in enumerate(rows) if r[0] is g), None)
            takes = _support(self.cat, new.get('title'))
            if at is None or not takes:
                return 0
            was = self.counted(rows, nodes, spirit)[0]          # счёт программы мог насчитать больше, чем у героя есть
            mine = rows[at] = g, [(x, y) for x, y in rows[at][1] if x is not old] + [(new, takes)], rows[at][2]
        else:
            mine = self.fresh(g, level, nodes)
            rows.append(mine)
        if self.counted(rows, nodes, spirit)[0] <= max(was, spirit):
            return 0
        enough = self.counted(rows, nodes)[0]
        return self.counted([mine], nodes, spirit if enough is None else enough)[0]

    # --- требования атрибутов ---------------------------------------------------------------------------

    def require(self, pos, nodes, levels=None, worn=(), future=False, sockets=None, granted=None, rules=None, planned=False, off=None):
        """Пределы атрибутов на шаге: {атрибут: {value — наибольшее требование (0 — ничто не требует), parts — что
        требует, по убыванию: [{what, need, by — gem | item | worn | support | granted, goal?, times? — во сколько раз правило
        игры увеличило требования этого оружия, arms? — на сколько процентов узлы дерева снизили их сверх ease}]}}. Требования
        камней и вещей снижены на «на N% меньше требований» дерева (nodes); у надетого (worn: [(название, {атрибут: число},
        посчитано ли число целиком)]) — если это не сделано раньше (wearcheck.worn_needs). rules — правила требований снаряжения и камней
        умений, которые герою дают надетые предметы и узлы ({id}), planned — nodes не героя, а плана: когда правило узла точно
        действует, говорит план (attrneed.WeaponRules). Вместимость камней поддержки (support: один камень на каждые
        5 очков атрибута, по всем умениям) — по вставленным у героя (sockets: {атрибут: сколько}), иначе по плану на шаге;
        умение от предмета (granted) — по уровню от надетого предмета (granted: [(название, уровень)]), иначе по уровню
        предмета зоны шага; эти два не снижаются (вместимость — запас атрибута, а не требование; у умения от предмета —
        не известно: берём большее)."""
        key = tuple(nodes or ())
        if key not in self._ease:
            gives = attrneed.tree_gives([{'id': n} for n in nodes or ()], self.lines, cat=self.cat)
            self._ease[key] = gives['ease'], gives['arms'], set(self.weapons.given(key)) if self.weapons else set()
        ease, arms, on = self._ease[key]
        cut = lambda n: attrneed.eased(n, ease)     # noqa: E731
        found = {a: [] for a in attrneed.ATTRS}
        rule = lambda held: self.weapons.at(held, pos, None if planned else on | set(rules or ()), sure=True)     # noqa: E731
        free = rule((hands.GEMS, False))[1] if self.weapons else ()         # чего камни умений не требуют
        for g in self.skills:
            if not self.in_use(g, pos, off):
                continue
            # камни умений в гнёздах мета-умения — как камень умения, на уровне «как можно выше»
            for row, w in self.socketed_at(g['id'], pos):
                lv = self.socket_level(row, pos)
                for a, n in (attrneed.gem_need(self.gem_rule, w, lv) or {}).items():
                    if n and a not in free:
                        found[a].append({'what': row.get('title') or row['id'], 'goal': row['id'], 'level': lv, 'by': 'gem',
                                         'need': cut(n)})
            if g['id'] not in self.weights:
                continue
            lv, _ = self.level(g, pos, levels, future)
            need = attrneed.gem_need(self.gem_rule, self.weights[g['id']], lv) if lv else None
            for a, n in (need or {}).items():
                if n and a not in free:
                    found[a].append({'what': g.get('title') or g['id'], 'goal': g['id'], 'level': lv, 'by': 'gem', 'need': cut(n)})
        for first, last, what, need, held in self.items:
            if first <= pos <= last:
                times, none = rule(held) if held else (1, ())
                less = arms if held and hands.tagged(self.cat, held[0]) else 0
                for a, n in need.items():
                    if a in found and n and a not in none:
                        found[a].append(dict({'what': what, 'by': 'item', 'need': attrneed.eased(n * times, ease + less)},
                                             **({'times': times} if times > 1 else {}), **({'arms': less} if less else {})))
        for what, need, *whole in worn or ():
            for a, n in (need or {}).items():
                if a in found and n:
                    found[a].append({'what': what, 'by': 'worn', 'need': n if whole and whole[0] else cut(n)})
        counts = dict(sockets) if sockets is not None else {}
        for gone in self.turns(pos) if sockets is None else ():
            live = [a for g, a, lo, hi in self.sup_use if lo <= pos <= hi and g['id'] not in gone and g['for'] not in gone]
            counts.update({a: max(counts.get(a, 0), live.count(a)) for a in set(live)})
        for a, n in counts.items():
            need = attrneed.support_need(self.gem_rule, n)
            if a in found and need:
                found[a].append({'what': '', 'n': n, 'by': 'support', 'need': need})
        if granted is not None:
            have = [(t, lv) for t, lv in granted]
        else:
            ilvl = self.reach.get(self.steps[pos]) if 0 <= pos < len(self.steps) else None
            lv = attrneed.item_skill_level(self.gem_rule, ilvl)
            have = [(g.get('title'), lv) for g in self.from_item if self.in_use(g, pos, off)] if lv else []
        for title, lv in have:
            need = attrneed.gem_need(self.gem_rule, attrneed.gem_weights(self.cat, title), lv) if lv else None
            for a, n in (need or {}).items():
                if a in found and n:
                    found[a].append({'what': title, 'level': lv, 'by': 'granted', 'need': n})
        out = {}
        for a, parts in found.items():
            parts.sort(key=lambda p: -p['need'])
            out[a] = {'value': parts[0]['need'] if parts else 0, 'parts': parts}
            if ease:
                out[a]['ease'] = ease
        return out

    # --- шаг и этап ------------------------------------------------------------------------------------

    def plan_nodes(self, pos):
        """Узлы дерева, которые план даёт на шаге: версия дерева этапа целиком и узлы, которые она берёт с предметов
        (зачарование амулета)."""
        ph = buildstage.version(self.plan, 'tree', pos) or {}
        return [n['id'] for n in (ph.get('nodes') or []) + attrneed.with_items(ph) if n.get('id')] + self.asc_nodes(pos)

    def asc_nodes(self, pos):
        """Узлы восхождения, которые план к этому шагу берёт (ascendancy.taken_at) — посчитанное помнится."""
        if pos not in self._asc:
            self._asc[pos] = ascendancy.taken_at(self.plan, pos, self.plan.get('ascPoints') or ascendancy.POINTS)
        return self._asc[pos]

    def points(self, pos):
        """Сколько узлов дерева у героя к шагу по плану: очко за уровень (уровень героя — уровень зон к шагу) и очки заданий маршрута. На
        забеге автора 29.12.2026 этот счёт и взятые узлы расходятся не больше чем на восемь."""
        return (self.zone[pos] or 1) - 1 + QUEST_POINTS * sum(at <= pos for at in self.quests) if 0 <= pos < len(self.zone) else 0

    def coming(self, pos, nodes, now):
        """Узлы, с которыми герой придёт на шаг впереди pos, когда сейчас (на шаге now) у него nodes: ещё столько следующих узлов версии
        дерева этапа, сколько очков прибавится по дороге, и узлы восхождения, которые план к шагу берёт. От них зависит, сколько духа
        займут умения того шага: второго приручённого зверя план зовёт уже с «Верным товариществом (Trusted Kinship)», и без него предел
        просил бы дух на двух зверей по полной доле. Дерево этапа целиком — тоже не то: это же «Верное товарищество» остальным умениям
        духа прибавляет, а возьмут его к середине кампании."""
        mine = set(nodes)
        tree = [n['id'] for n in (buildstage.version(self.plan, 'tree', pos) or {}).get('nodes') or () if n.get('id') and n['id'] not in mine]
        return [*nodes, *tree[:max(0, self.points(pos) - self.points(now))], *(n for n in self.asc_nodes(pos) if n not in mine)]

    def at(self, pos, nodes=None, levels=None, worn=(), future=False, sockets=None, granted=None, rules=None, grown=None, off=None):
        """Пределы статов на шаге pos — что в ходу на самом шаге: {стат: {kind — reserve | require, value — число или None
        (не известен), parts, unknown?, ease?}}. nodes — узлы дерева героя (None — по плану: версия дерева этапа шага),
        levels — уровни камней умений, известные по забегу ({id умения: уровень}), worn и rules — надетые вещи, их требования и
        правила, которые они дают (require); future — шаг впереди (уровень камня — не ниже запланированного на нём), grown — узлы, с
        которыми герой к нему придёт (coming): с ними — дух умений; off — id умений, которые выключило надетое (core: barred)."""
        if not self.kinds or pos is None:
            return {}
        planned, nodes = nodes is None, self.plan_nodes(pos) if nodes is None else nodes
        out = {}
        need = None
        for sid, kind in self.kinds.items():
            if kind == 'charms':
                # ячейки оберегов: сколько оберегов план хочет носить сразу на шаге (цели «Оберегов» периода в ходу)
                out[sid] = {'kind': kind, 'value': len(flaskplaces.period_goals(self.plan, pos, self.idx)), 'parts': []}
            elif kind == 'reserve':
                out[sid] = dict(self.reserve(pos, nodes if grown is None else grown, levels, future, off), kind=kind)
            elif kind == 'require' and sid in attrneed.ATTRS:
                if need is None:
                    need = self.require(pos, nodes, levels, worn, future, sockets, granted, rules, planned, off)
                out[sid] = dict(need[sid], kind=kind)
        return out

    def stage_end(self, pos):
        """Последний шаг этапа, на котором стоит шаг pos."""
        last = pos
        while self.by and last + 1 < len(self.by) and self.by[last + 1] == self.by[pos]:
            last += 1
        return last

    def ahead(self, pos, nodes=None, levels=None, worn=(), sockets=None, granted=None, rules=None, off=None):
        """Пределы для оценки вещей на шаге pos — наибольшая потребность от этого шага до конца его этапа: {стат: {kind,
        value — больше всего по этим шагам (None — не известен хоть на одном), step — id шага, где так, parts, unknown?,
        ease?}}. Шаги впереди — с уровнем камня не ниже запланированного на них (future) и с деревом, с которым герой к ним придёт
        (coming)."""
        if not self.kinds or pos is None or not self.steps:
            return {}
        pos = min(max(pos, 0), self.last)
        best = {}
        for p in range(pos, self.stage_end(pos) + 1):
            # то, что вставлено и надето у героя, — на самом шаге; на шагах впереди — по плану
            here = p == pos
            for sid, lim in self.at(p, nodes, levels, worn, future=p > pos, sockets=sockets if here else None,
                                    granted=granted if here else None, rules=rules if here else None, off=off if here else None,
                                    grown=None if here or nodes is None else self.coming(p, nodes, pos)).items():
                if sid not in best or _rank(lim) > _rank(best[sid]):
                    best[sid] = dict(lim, step=self.steps[p])
        return best

    def stages(self):
        """Пределы статов по этапам — для редактора («Этапы»): {id этапа: {стат: …}} — у первого шага этапа то, что даёт
        ahead (больше всего по шагам этапа; None — не известен хоть на одном), по плану: уровни камней — запланированные,
        дерево — версия этапа."""
        out = {}
        for n, st in enumerate(self.plan.get('stages') or []):
            mine = [i for i, m in enumerate(self.by) if m == n]
            if mine:
                best = self.ahead(mine[0])
                if best:
                    out[st['id']] = best
        return out


def at_step(cat, plan, pos, tree_lines=None, tree_values=None, nodes=None, levels=None, worn=()):
    """Пределы статов на шаге pos (Prep.at) — одним вызовом."""
    return Prep(cat, plan, tree_lines, tree_values).at(pos, nodes, levels, worn)


def value(limits, sid):
    """Предел стата из пределов шага (at, ahead): число или None — предела нет или он не известен."""
    x = (limits or {}).get(sid)
    v = x.get('value') if isinstance(x, dict) else None
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def skills(cat, plan):
    """Цена духа умений плана для редактора («Умения»): {id умения: {game — цены по уровням камня из данных игры (одно
    число — на все уровни) или None, level — самый высокий уровень камня, какой план называет, at — цена на нём (одно
    число — она же; у умения с несколькими приспешниками — за одного), free — сколько первых приспешников без духа, many —
    каждый приспешник занимает свою цену (поле «Сколько»), count — сколько приспешников ставит игра, paid — сколько
    приспешников платят (с числом автора), field — показать поле «Дух»: цены в данных нет (умение дух занимает, а числа нет,
    или умения в данных нет вовсе), need — умение дух занимает, а цены нет ни в данных, ни у автора; share — у приручённого зверя: сколько
    процентов всего духа он занимает по данным игры (game — None, поля нет); perCurse — цена за
    каждое проклятие в гнёздах («Богохульство»), curses — сколько их по плану стоит сразу больше всего (at — цена с ними и с
    множителями камней поддержки: наибольшая по шагам)}}.
    У умения, которое дух не занимает, записи нет."""
    p = Prep(cat, plan)
    out = {}
    for g in p.skills:
        info = p.game(g)
        own = _int(g.get('spiritCost')) and g['spiritCost'] >= 0
        paid = max(0, p.count(g, info) - info['free'])
        rec = {}
        if info['perCurse']:
            at = [(len(p.socketed_at(g['id'], pos)), [dict(x, own=0) for _s, x in p.supports_at(g, pos)]) for pos in range(len(p.steps))]
            n = max((many for many, _stones in at), default=0)
            rec = {'game': info['perCurse'], 'perCurse': info['perCurse'], 'curses': n}
            if n:
                rec['at'] = max(math.ceil(sum(held(info['perCurse'] * many, stones))) for many, stones in at)
        elif info['costs'] is not None:
            lv = None if len(info['costs']) == 1 else (None if g['id'] in p.by_item else p.top_level(g))
            rec = {'game': info['costs'] if len(info['costs']) > 1 else info['costs'][0]}
            if lv:
                rec.update(level=lv, at=info['costs'][min(lv, len(info['costs'])) - 1])
            elif len(info['costs']) == 1:
                rec['at'] = info['costs'][0]
            if info['free']:
                rec['free'] = info['free']
            rec['paid'] = paid
            # цена по уровням, а уровень умения вещи план не знает — числа на деле нет: поле автора, если платят
            if len(info['costs']) > 1 and not lv and paid:
                rec.update(field=True, need=not own)
        elif info['share'] is not None:
            rec = {'game': None, 'share': float(info['share'] * 100)}
        elif info['reserves'] or not info['known']:
            rec = {'game': None, 'field': True, 'need': bool(info['reserves']) and not own}
        if rec and info['many']:
            rec.update(many=True, count=info['count'])
        if rec:
            out[g['id']] = rec
    return out
