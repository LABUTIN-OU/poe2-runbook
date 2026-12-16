# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Умения, которые даёт не камень, а источник вне решения игрока: база предмета плана (Гремящий скипетр —
«Приспешник скелет-воин») и взятый узел восхождения («Бария Келари» — «Келари»).

Их слова (2026-12-15): «умения с оружия или с восхождения можно выбрать через добавить, думаю они должна сами появляться
когда в плане добавлен предмет или взята нода на дереве дающая это. самому выбрать можно только то что получается из
камней, что является решением игрока»; «когда надеть и снять отображать для справки у таких умений, но не позволять
менять … игрок в игре не может отключить его, он может им не пользоваться, но по сути внешний источник этим управляет,
а не игрок».

Поэтому программа выводит их из плана сама:
  * умение предмета (камня такого умения нет — уровень камня 0, не восхождение, а дают его базы) — пока план наверняка
    носит предмет, который его даёт: названа сама база или все базы названия дают это умение. «Надеть» — первый шаг, к
    концу которого такой предмет по плану надет; «Снять» — первый шаг после него, где такого предмета уже нет. Что и
    когда надето, говорят места игры и их периоды (places, slotwear), вторая рука — по правилам рук (places.free_hand);
  * умение узла восхождения героя — пока план берёт узел (ascendancy.taken_at): «Надеть» — шаг, к концу которого узел
    взят; «Снять» — первый шаг после, где версия восхождения его уже не берёт. Часть умения (команда джинна) своей цели не
    получает: камни поддержки у неё общие с умением головы грозди.

Шаги «Надеть» и «Снять» такого умения — всегда от источника: что когда-то записал автор, не берётся. Умение, которого
в целях плана нет, добавляется целью с пометкой given.auto: в файл его пишет редактор, только когда у умения появится
что-то от автора (камни поддержки, место в списке умений). Умение предмета или узла, источника которого в плане нет,
остаётся без шагов — о нём говорит проверка билда (buildcheck).
"""
import re

import ascendancy
import core
import gamedata
import places
import slotwear

RE_SLUG = re.compile(r'[^a-z0-9]+')


def _steps(raw):
    return [s for s in (raw or {}).get('steps') or [] if isinstance(s, dict) and s.get('id')]


def _goals(raw):
    return [g for g in (raw or {}).get('goals') or [] if isinstance(g, dict) and g.get('id')]


def item_only(facts, en):
    """Умение, которое даёт только предмет: камня такого умения нет (уровень 0), это не умение восхождения, и его дают
    базы предметов (запись справки игры с ключами камня). None — не такое."""
    rec = (facts.get('gems') or {}).get(en)
    if not rec or rec.get('level', 0) >= 1 or rec.get('ascendancy'):
        return None
    return rec


def _skills_by_key(facts):
    """Ключ камня -> английские имена умений, которые даёт только предмет."""
    out = {}
    for en, rec in (facts.get('gems') or {}).items():
        if item_only(facts, en) is not None:
            for k in rec.get('keys') or ():
                out.setdefault(k, set()).add(en)
    return out


def _sure(cat, by_key, goal, slot, memo):
    """Умения, которые предмет цели goal в месте slot даёт наверняка: каждая база, которую называет цель, даёт его сама;
    уникальный предмет — свои умения (карточки poe2db: каталог uniques[имя].grants; их заметка 2026-12-16). «Любой» и
    название не из игры не дают ничего."""
    if goal.get('any'):
        return frozenset()
    key = (goal.get('title'), slot.get('id'))
    unique = gamedata.unique_named(cat, goal.get('title')) if key not in memo else None
    if unique:
        facts = gamedata.fact_index(cat)
        memo[key] = frozenset(x['skill'] for x in unique[1].get('grants') or ()
                              if isinstance(x, dict) and item_only(facts, x.get('skill')) is not None)
    if key not in memo:
        _, recs = gamedata.named_bases(cat, goal.get('title'), gamedata.slot_classes(slot))
        sets = [set().union(*[by_key.get(t, set()) for t in b.get('grants') or ()]) for b in recs]
        memo[key] = frozenset(set.intersection(*sets)) if sets else frozenset()
    return memo[key]


def item_windows(cat, raw):
    """Умения предметов, которые план носит: {английское имя: {need — номер шага «Надеть», until — номер шага «Снять»
    или None, by — название предмета плана, который даёт умение первым}}. На шаге надет тот предмет периода, чей срок
    наступил последним (предмет без срока — с начала периода)."""
    steps = _steps(raw)
    if not steps or not cat:
        return {}
    facts = gamedata.fact_index(cat)
    by_key = _skills_by_key(facts)
    if not by_key:
        return {}
    idx = slotwear.step_index(steps)
    last = len(steps) - 1
    goals = _goals(raw)
    slots = [s for s in (places.apply(cat, raw).get('slots') or []) if isinstance(s, dict) and s.get('id')]
    memo = {}
    worn = [[] for _ in steps]          # на шаге: [(предмет плана, умения, которые он даёт наверняка)]
    for s in slots:
        for p in slotwear.periods(s, goals, idx):
            lo = idx[p['from']] if p.get('from') in idx else 0
            hi = idx[p['ends']] if p.get('ends') in idx else last
            rungs = []
            for n, g in enumerate(goals):
                if g.get('slot') == s['id'] and not g.get('part') and (g.get('use') or None) == p.get('from'):
                    rungs.append((max(lo, idx[g['need']]) if g.get('need') in idx else lo, n, g))
            for k in range(lo, hi + 1):
                due = [r for r in rungs if r[0] <= k]
                if due:
                    g = max(due, key=lambda r: (r[0], r[1]))[2]
                    worn[k].append((g, _sure(cat, by_key, g, s, memo)))
    out = {}
    for en in sorted(set().union(*[sk for row in worn for _, sk in row] or [set()])):
        have = [any(en in sk for _, sk in row) for row in worn]
        need = have.index(True)
        until = next((k for k in range(need + 1, len(steps)) if not have[k]), None)
        by = next(g for g, sk in worn[need] if en in sk)
        out[en] = {'need': need, 'until': until, 'by': by.get('title') or by['id']}
    return out


def node_windows(cat, raw, geo):
    """Умения узлов восхождения героя, которые план берёт: {id узла: {skill — английское имя, need, until — номера шагов,
    by — название узла (i18n.NodeName, как у ascendancy.mark)}}. Часть умения (команда джинна) — не умение со своими
    камнями: её нет."""
    one = ascendancy.tree_of(raw, geo)
    steps = _steps(raw)
    if one is None or not steps or not one.get('grants'):
        return {}
    each = ascendancy.points_each(cat)
    asc = ascendancy.ascensions(raw)
    taken = [set(ascendancy.taken_at(raw, k, each, asc)) for k in range(len(steps))]
    names = (ascendancy.mark(dict(raw, goals=[]), geo, cat).get('ascGrants') or {})
    out = {}
    for nid, en in one['grants'].items():
        if nid in (one.get('parents') or {}):
            continue
        have = [nid in t for t in taken]
        if True not in have:
            continue
        need = have.index(True)
        until = next((k for k in range(need + 1, len(steps)) if not have[k]), None)
        rec = names.get(nid) or {}
        out[nid] = {'skill': en, 'title': rec.get('title') or en, 'need': need, 'until': until, 'by': rec.get('node') or nid}
    return out


def _slug(en):
    return RE_SLUG.sub('-', en.split(', ', 1)[0].lower()).strip('-')[:50] or 'skill'


def add(cat, raw, geo=None):
    """План, в котором умения предметов и узлов восхождения стоят так, как их даёт источник (см. начало модуля): у
    такого умения шаги «Надеть» (need) и «Снять» (until) — от источника, пометка given — {kind: 'item' / 'node', by —
    что его даёт (None — источника в плане нет: шагов у умения нет), node — id узла, auto — цели в файле нет}; умения,
    которого среди целей плана нет, добавляется цель — после последнего умения плана. Каталога или шагов нет — план как
    был."""
    if not isinstance(raw, dict) or not cat or not _steps(raw):
        return raw
    facts = gamedata.fact_index(cat)
    steps = _steps(raw)
    items = item_windows(cat, raw)
    nodes = node_windows(cat, raw, geo)
    one = ascendancy.tree_of(raw, geo)
    index = ascendancy.skill_index(one) if one is not None else {}
    sid = lambda k: steps[k]['id'] if k is not None else None   # noqa: E731
    goals, seen_items, seen_nodes = [], set(), set()
    for g in raw.get('goals') or []:
        if not isinstance(g, dict) or g.get('kind') != 'skill' or g.get('for'):
            goals.append(g)
            continue
        en = core.english_name(g.get('title'))
        nid = index.get(en)
        rec = facts['gems'].get(en)
        if nid is not None and (rec is None or rec.get('ascendancy') or rec.get('level', 0) < 1):
            # умение узла восхождения героя: шаги — от узла (ascendancy.mark узнаёт его по тому же имени)
            seen_nodes.add(nid)
            w = nodes.get(nid)
            g = {k: v for k, v in g.items() if k not in ('need', 'until', 'given')}
            g['given'] = {'kind': 'node', 'by': None, 'node': nid}       # by нет — план узла не берёт (buildcheck)
            if w is not None:
                g.update({k: v for k, v in (('need', sid(w['need'])), ('until', sid(w['until']))) if v})
                g['given']['by'] = w['by']
        elif rec is not None and item_only(facts, en) is not None and any(
                b.get('grants') and set(b['grants']) & rec['keys'] for recs in facts['bases'].values() for b in recs):
            key = next((k for k in items if facts['gems'].get(k) is rec), en)
            seen_items.add(key)
            w = items.get(key)
            g = {k: v for k, v in g.items() if k not in ('need', 'until', 'given')}
            g['given'] = {'kind': 'item', 'by': None}          # by нет — такого предмета в плане нет (buildcheck)
            if w is not None:
                g.update({k: v for k, v in (('need', sid(w['need'])), ('until', sid(w['until']))) if v})
                g['given']['by'] = w['by']
        goals.append(g)
    # умения, которых в плане нет, — целями после последнего умения плана (по шагу «Надеть», потом по имени)
    ids = {g['id'] for g in goals if isinstance(g, dict) and g.get('id')}
    group = next((g.get('group') for g in reversed(goals) if isinstance(g, dict) and g.get('kind') == 'skill'
                  and g.get('group')), None)
    new = []
    for en, w in items.items():
        if en not in seen_items:
            new.append((w['need'], en, gamedata.skill_title(cat, en), {'kind': 'item', 'by': w['by'], 'auto': True}, w))
    for nid, w in nodes.items():
        if nid not in seen_nodes:
            new.append((w['need'], w['skill'], w['title'], {'kind': 'node', 'by': w['by'], 'node': nid, 'auto': True}, w))
    if not new:
        return dict(raw, goals=goals)
    add_at = max([n + 1 for n, g in enumerate(goals) if isinstance(g, dict) and g.get('kind') == 'skill'] or [len(goals)])
    made = []
    for _, en, title, given, w in sorted(new, key=lambda x: (x[0], x[1])):
        base = 'skill-' + _slug(en)
        gid, n = base, 2
        while gid in ids:
            gid, n = '%s-%d' % (base, n), n + 1
        ids.add(gid)
        g = {'id': gid, 'kind': 'skill', 'title': title}
        if group:
            g['group'] = group
        g.update({k: v for k, v in (('need', sid(w['need'])), ('until', sid(w['until']))) if v})
        g['given'] = given
        made.append(g)
    return dict(raw, goals=goals[:add_at] + made + goals[add_at:])


def view(plan):
    """Для редактора: умения предметов и узлов восхождения, как их видит программа, — {id цели: {kind, by, need,
    until, auto, title, group}}. По ним редактор показывает шаги «Надеть» и «Снять» справкой, а умение, которого в
    файле нет, — в его группе, пока у него нет ничего от автора."""
    out = {}
    for g in (plan or {}).get('goals') or []:
        if isinstance(g, dict) and g.get('kind') == 'skill' and isinstance(g.get('given'), dict):
            given = g['given']
            out[g['id']] = {'kind': given.get('kind'), 'by': given.get('by'), 'need': g.get('need'),
                            'until': g.get('until'), 'auto': bool(given.get('auto')), 'title': g.get('title'),
                            'group': g.get('group')}
    return out
