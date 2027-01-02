# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Строка руки в окне сравнения: каким списком судить предмет и что останется в руках после «Надеть».

Список слота меняется вместе с этапом плана, а предметы в руках — когда найдутся: план уже ждёт копьё, а в правой руке
скипетр, или копьё нашлось раньше срока. Правила одни для любого плана:

  список (judged) — предмет судит тот список, по которому план такой предмет выбирает: этого слота, пока он ждёт класса
      нового или надетого; иначе — другой руки, если такой класс сейчас ждёт она; иначе — этого же слота в ближайшем
      периоде, где его носят. Скипетр против скипетра меряют как скипетры, хотя в правой руке план ждёт уже копьё.
  что уходит (judged) — чего в этом списке нет, а герой с заменой теряет: предмет, который план сейчас ждёт в другой руке,
      судит и её список, а у предмета, которого план больше не ждёт, в счёт идёт его защита (DEFENCE). Щит снимают ради
      двуручного — окно говорит, что герой станет слабее; урон прежнего билда ему уже не нужен.
  переезд (Rows.moving) — копьё встаёт в правую руку, а скипетр из неё — в левую: рядом их держат только так
      (hands.Rules.shifts). Уходит тогда не скипетр, а то, что было в левой: с ним новый предмет и сравнивают. Так — когда план
      ждёт скипетр в левой руке или терять там нечего: она пуста, или с копьём то, что в ней, не носят.
"""
import functools
import hashlib
import json

import buildstage
import geardmg
import hands
import herostats
import slotwear
import toughness
import wearcheck
import weapondmg

DEFENCE = frozenset(toughness.STATS)


def periods(plan, slot):
    """Периоды слота номерами шагов: [(первый, последний, классы)] — без тех, о которых план молчит (slotwear.silent)."""
    idx, goals = slotwear.step_index(plan.get('steps')), plan.get('goals') or []
    s = next((x for x in plan.get('slots') or () if x.get('id') == slot), None)
    rows, out = slotwear.periods(s, goals, idx) if s else [], []
    for p, after in zip(rows, rows[1:] + [None]):
        ends = [len(idx) - 1] + ([idx[p['ends']]] if p['ends'] else []) + ([idx[after['from']] - 1] if after and after['from'] else [])
        if not slotwear.silent(s, goals, idx, p['from']):
            out.append((idx[p['from']] if p['from'] else 0, min(ends), frozenset(p['classes'])))
    return out


def expected(rows, pos):
    """Классы, каких слот (rows — periods) ждёт на шаге pos; пусто — план о нём молчит."""
    return next((classes for a, b, classes in rows if a <= pos <= b), frozenset())


def nearest(rows, pos, cls):
    """Шаг ближайшего к pos периода, где носят класс cls: последний у прошедшего, первый у будущего; равно близки —
    прошедший. None — такого периода нет или он идёт сейчас."""
    near = [(a - pos, 1, a) if a > pos else (pos - b, 0, b) for a, b, classes in rows if cls in classes and not a <= pos <= b]
    return min(near)[2] if near else None


def judged(plan, at, pos, slot, other, cls, had, left, step):
    """Билд шага at (herostats.at_step), чей список слота руки slot судит предмет класса cls против надетого там класса had (None —
    пусто); left — класс предмета другой руки (её слот — other), который уйдёт вместе с ним, или None; step(n) — билд шага n.
    Судит всё тот же список — сам at."""
    lists = at.get('lists')
    if not isinstance(lists, dict) or slot not in lists:
        return at                       # этап прежнего вида: список один на весь билд
    pos = pos or 0
    mine, its = periods(plan, slot), periods(plan, other) if other in lists else []
    want, there = expected(mine, pos), expected(its, pos)
    lead, sid, known = at, slot, want or {cls, had}
    if want and not want & {cls, had}:
        for c in (cls, had):
            q = None if c is None or c in there else nearest(mine, pos, c)
            if c in there or q is not None:
                lead, sid, known = (at, other, there) if c in there else (step(q), slot, expected(mine, q))
                break
    floors_at = lambda b, s: list((b.get('floors') or {}).get(herostats.hero_keys(b).get(s)) or ())      # noqa: E731
    base = (lead.get('lists') or {}).get(sid) or {}
    out, floors = {g: list(base.get(g) or ()) for g in buildstage.GROUPS}, floors_at(lead, sid)
    named = {x['id'] for g in buildstage.GROUPS for x in out[g]}
    size = len(named)

    def add(group, x):
        if x['id'] not in named:
            named.add(x['id'])
            out[group].append(x)
    for c, rows, home in ((cls, (), None), (had, mine, slot), (left, its, other)):
        if c is None or c in known:
            continue
        if c in there:
            for g in buildstage.GROUPS:
                for x in lists[other].get(g) or ():
                    add(g, x)
            floors += [f for f in floors_at(at, other) if f not in floors]
            continue
        q = nearest(rows, pos, c)
        was = (step(q).get('lists') or {}).get(home) or {} if q is not None else {}
        for g in buildstage.GROUPS:
            for x in was.get(g) or ():
                if x['id'] in DEFENCE:
                    add('tie' if g == 'tie' else 'sum', x)
    if lead is at and sid == slot and len(named) == size and floors == floors_at(at, slot):
        return at
    slots = at.get('slots') or []
    if lead is not at or sid != slot:
        # какие базы судить (мера лучшего аффикса, род базы) — у того же слота и периода, что и список
        seat = next((s for s in lead.get('slots') or () if s.get('id') == sid), {})
        kinds = {k: seat[k] for k in ('gear', 'specs') if k in seat}
        slots = [dict({k: v for k, v in s.items() if k not in ('gear', 'specs')}, **kinds) if s.get('id') == slot else s for s in slots]
    return dict(at, lists=dict(lists, **{slot: dict(base, **out)}), slots=slots,
                floors=dict(at.get('floors') or {}, **{herostats.hero_keys(at).get(slot): floors}))


class Rows:
    """Строки рук одного состояния героя: чем окно меряет предмет в каждой — свой счёт (own) того же вида, что общий
    (server._copy_ctx: cat, plan, worn, hero, state…), и ещё sig — подпись, rules, bench(own) — из чего Desk «Крафта» с этим счётом, moved —
    у переезда: {item — что перекладывают, slot — куда, key — место там, left — уйдёт ли оттуда предмет}.

    cat, at — каталог и билд шага pos до «Урона оружия» (weapondmg.measured); plan — файл плана; step(n) — билд шага n; places —
    {слот: место памяти надетого}; rules — правила рук; meter — счёт урона героя; closed — слоты, куда ничего не встанет или где
    надетого программа не видела; worth(билд) — сколько урона даёт стат оружия (server._arm_worth); bench(own) — Desk счёта own."""

    def __init__(self, cat, at, plan, pos, step, worn, places, rules, meter, closed=(), worth=None, bench=None):
        roles = plan.get('hands') or {}
        self.cat, self.at, self.plan, self.pos, self.worn = cat, at, plan, pos, worn
        self.step = functools.lru_cache(maxsize=None)(step)
        self.rules, self.meter, self.closed, self.worth, self.bench = rules, meter, closed, worth, bench
        self.main, self.off = (roles.get(h) for h in (hands.MAIN, hands.OFF))
        self.keys = {s: places.get(s) for s in (self.main, self.off) if s}
        # общий счёт окна (без этих строк: друг друга они держали бы в памяти и после перерисовки) и свои — строк, что его взяли
        # (server._copy_rows)
        self.ctx, self.taken = None, {}

    def at_hand(self, slot):
        """Надетое в слоте руки: (место памяти, предмет или None)."""
        key = self.keys.get(slot)
        return key, (self.worn.get(key) or {}).get('item')

    def own(self, slot, item, gone=()):
        """Счёт строки руки slot, когда item встаёт вместо надетого там, а с ним уходят вещи мест gone. None — общий."""
        if slot not in self.keys or not self.at_hand(slot)[0]:
            return None
        moving = self.moving(item) if slot == self.main else None
        if moving:
            return self._own(slot, self.off, item, None, moving[1], moving)
        other = self.off if slot == self.main else self.main
        key, two = self.at_hand(other)
        left = two if two and key in gone and not hands.same_item(two, item) else None
        return self._own(slot, other, item, self.at_hand(slot)[1], left)

    def moving(self, item):
        """Переезд ради item в основной руке: (что перекладывают во вторую, что оттуда уйдёт или None). None — его нет: рядом с
        item надетое держат и так, во вторую руку ничего не положить, или план его там не ждёт, а рядом с тем, что в ней, item
        встанет и сам."""
        (key, one), (spot, two) = (self.at_hand(s) if s else (None, None) for s in (self.main, self.off))
        if (not key or not spot or one is None or self.off in self.closed or hands.same_item(two, item)
                or not self.rules.shifts(item, {hands.MAIN: one, hands.OFF: two})):
            return None
        waits = one.get('cls_id') in expected(periods(self.plan, self.off), self.pos or 0)
        return (one, two) if waits or two is None or not self.rules.pair(item, two)[0] else None

    def moved_meter(self, moving, meter=None):
        """Счёт урона героя с этим переездом (geardmg.Moved)."""
        one, two = moving
        return geardmg.Moved(meter or self.meter, self.keys[self.main], self.keys[self.off], one, two,
                             lambda x: self.rules.pair(one, x)[0])

    def _own(self, slot, other, item, had, left, moving=None):
        """Счёт строки: у переезда на месте основной руки — то, что уходит, на месте второй — то, что переложили."""
        cls = lambda it: (it or {}).get('cls_id')       # noqa: E731
        at = judged(self.plan, self.at, self.pos, slot, other, cls(item), cls(had), cls(left), self.step)
        if at is self.at and not moving:
            return None
        cat, plan = weapondmg.measured(self.cat, at)
        ctx = self.ctx
        hero, worn, state = ctx['hero'], self.worn, ctx['state']
        if hero is not None:
            hero = {k: v for k, v in hero.items() if k != 'worth'}
            if self.worth is not None and cat is not self.cat:
                hero['worth'] = self.worth(plan)
            if self.meter is not None:
                hero['meter'] = self.meter.seeing(cat)
        moved = None
        if moving:
            here, there = self.keys[self.main], self.keys[self.off]
            to = {here: there, there: here}
            worn = {to.get(k, k): e for k, e in worn.items()}
            if hero is not None and self.meter is not None:
                hero['meter'] = self.moved_meter(moving, hero['meter'])
            state = wearcheck.swapped(state, here, there) if state is not None else None
            moved = {'item': moving[0], 'slot': self.off, 'key': there, 'left': moving[1] is not None}
        seat = next((s for s in plan['slots'] if s.get('id') == slot), {})
        blob = json.dumps([slot, (plan.get('lists') or {}).get(slot), plan.get('floors'), seat.get('gear'), seat.get('specs'), bool(moving)],
                          sort_keys=True, default=str, ensure_ascii=False)
        return dict(ctx, cat=cat, plan=plan, worn=worn, hero=hero, state=state, slot=slot, moved=moved, rules=self.rules, bench=self.bench,
                    sig=hashlib.md5(blob.encode('utf-8')).hexdigest())
