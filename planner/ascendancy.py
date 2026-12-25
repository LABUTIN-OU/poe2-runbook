# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Восхождение — третье дерево билда (2026-12-02, их четвёртая задача).

Факты игры (проверено 2026-12-02):
  * у каждого восхождения своё маленькое дерево (данные GGG: узлы с ascendancyId, старт — isAscendancyStart) и свои очки:
    по 2 за каждое из четырёх восхождений, всего 8 (rules.ascendPoints каталога; руководства maxroll, poe2wiki);
  * вариант узла выбора («Традиции боя» Мастера оружия, «Искательница путей» Следопыта) и узел, который игра называет
    бесплатным, очка не стоят (free дерева; сверено с героями 1.0.1 25.12.2026: девять узлов на восемь очков); сам узел
    выбора очко стоит;
  * какое восхождение у героя, называет билд (hero.ascendancy) — план его не меняет;
  * узел может давать умение (grantedSkill выгрузки GGG: у «Ученицы Варашты» — три джинна и по три команды каждому):
    умение есть у героя, пока узел взят; его уровень и гнёзда — от уровня героя (poe2wiki «List of passive skills
    granting skills»), камнем его не делают;
  * взятый и снятый узел восхождения игра пишет в лог (Successfully allocated / unallocated passive skill id:
    Ascendancy…), как узел дерева героя.

План: раздел ascendancy файла билда — версии (как у атласа), этап называет версию. Порядок версии — порядок, в каком
узлы берут: первые два — на первом восхождении плана, следующие два — на втором и так далее (восхождения плана —
записи справочника вида ascension на шагах маршрута, номер считает core.norm_plan); бесплатный узел — сверх двух, на том
же восхождении, что узел перед ним (core.asc_numbers).

Умение, которое даёт узел, — цель-умение «по старинке»; программа узнаёт его по имени (mark) и дальше ведёт само:
в игре оно есть, когда узел взят (core.derive), проверка плана (buildcheck.ascendancy_findings) говорит, если к
шагу умения план узла ещё не даёт.
"""
import buildstage
import core
import gamedata
import i18n
import oldnodes
import treeplan

POINTS = 2           # очков за одно восхождение, если в каталоге правила нет


def points_each(cat):
    """Очков восхождения за одно восхождение (rules.ascendPoints каталога; нет — 2)."""
    n = ((cat or {}).get('rules') or {}).get('ascendPoints')
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else POINTS


def tree_of(plan, geo):
    """Данные дерева восхождения героя (treeplan.one_tree) или None: восхождение не названо или его нет в данных."""
    asc = ((plan or {}).get('hero') or {}).get('ascendancy')
    return treeplan.one_tree(geo, asc) if geo and asc else None


def _head(name):
    """Имя умения до запятой: «Kelari, the Tainted Sands» план зовёт коротко — «Kelari»."""
    return name.split(', ', 1)[0]


def skill_index(one):
    """{английское имя умения: id узла, который его даёт} у дерева одного восхождения; короткое имя (до запятой) —
    тоже, если оно одно такое."""
    out, heads = {}, {}
    for nid, skill in (one or {}).get('grants', {}).items():
        out[skill] = nid
        if _head(skill) != skill:
            heads.setdefault(_head(skill), []).append(nid)
    for head, nids in heads.items():
        if len(nids) == 1 and head not in out:
            out[head] = nids[0]
    return out


def mark(raw, geo, cat=None):
    """План, в котором умение, которое даёт узел восхождения героя, знает этот узел: у цели-умения fromNode — id узла,
    grantNode — название узла словами клиента; у плана ascGrants — {id узла: {skill — английское имя умения, title —
    «Русское (English)», node — название узла}} всех узлов дерева, которые дают умения (по ним «Игра» показывает умение
    взятого узла, которого нет в плане). Название узла помнит его id (i18n.NodeName): в расчёте это название на языке
    кода (таблицы игры, names-<язык>; нет — английское), а на страницу оно выходит по id на её языке. Автор этого
    не пишет — это справка игры. Восхождение не названо или данных нет — план как был."""
    if not isinstance(raw, dict):
        return raw
    # Узлы восхождения, что дают обычное очко дерева героя («Очко пассивных умений» Оракула, Следопыта, Мастера оружия):
    # правило игры для любого плана — чьё восхождение у героя, говорит лог, а не план. Строки об этом очке в логе нет,
    # счёт свободных очков берёт его от взятого узла (core.derive).
    # (всегда из данных игры: план своей таблицы не подсунет)
    raw = dict(raw, ascTreePoints={k: v for k, v in ((geo or {}).get('points') or {}).items() if core.is_int(v) and v > 0},
               ascFree=list((geo or {}).get('free') or ()),        # узлы, которые очка восхождения не стоят
               # узлы, которых в этой версии игры больше нет: взятые раньше, они сняты самой игрой (oldnodes)
               ascGone=oldnodes.gone(cat, geo))
    one = tree_of(raw, geo)
    if one is None:
        return raw
    pack = gamedata.names_pack(cat, i18n.SOURCE) if cat else None
    words = (pack or {}).get('names') or {}
    nodes = (pack or {}).get('nodes') or {}

    def node_name(nid):
        en = core.clean_markup(one['en'].get(nid) or nid)
        return i18n.NodeName(nodes.get(nid) or en, nid, en)

    grants = {}
    for nid, skill in one['grants'].items():
        local = words.get(skill)
        grants[nid] = {'skill': skill, 'title': '%s (%s)' % (local, skill) if local and local != skill else skill,
                       'node': node_name(nid)}
    # часть умения (команда джинна): в игре у неё нет своего набора камней поддержки — он у умения головы грозди
    for nid, head in (one.get('parents') or {}).items():
        if nid in grants and head in grants:
            grants[nid]['parent'] = head
    index = skill_index(one)
    goals = []
    for g in raw.get('goals') or []:
        if isinstance(g, dict) and g.get('kind') == 'skill' and not g.get('fromItem'):
            nid = index.get(core.english_name(g.get('title')))
            if nid:
                g = dict(g, fromNode=nid, grantNode=node_name(nid))
                head = grants[nid].get('parent')
                if head:
                    g['partOf'] = grants[head]['title']       # часть умения: своих камней поддержки у неё нет
        goals.append(g)
    return dict(raw, goals=goals, ascGrants=grants, ascPoints=points_each(cat))


def ascensions(plan):
    """Восхождения плана по порядку: [позиция шага] — номер восхождения = место в списке + 1 (core.norm_plan считает
    номер сам, по порядку маршрута)."""
    idx = {s['id']: i for i, s in enumerate(plan.get('steps') or []) if isinstance(s, dict) and s.get('id')}
    return sorted(idx[g['need']] for g in plan.get('goals') or []
                  if isinstance(g, dict) and g.get('kind') == 'ascension' and g.get('need') in idx)


def taken_at(plan, pos, each=POINTS, asc=None, free=None):
    """Узлы восхождения, которые план берёт к концу шага pos: узлы версии этапа этого шага, чьё восхождение
    (core.asc_numbers: по each платных узлов, бесплатные — сверх них) не позже K-го, где K — восхождений плана не позже шага
    (asc — ascensions(plan), чтобы не считать заново). Порядок — как в версии. free — бесплатные узлы: None — из справки
    плана (mark); план без справки называет их сам."""
    ver = buildstage.version(plan, 'ascendancy', pos)
    if ver is None:
        return []
    k = sum(1 for p in (ascensions(plan) if asc is None else asc) if p <= pos)
    ids = [n['id'] for n in ver.get('nodes') or [] if isinstance(n, dict) and n.get('id')]
    free = (plan.get('ascFree') or ()) if free is None else free
    return [nid for nid, no in zip(ids, core.asc_numbers(ids, free, each)) if no <= k]


def first_at(plan, nid, start=0, each=POINTS):
    """Первый шаг не раньше start, к концу которого план берёт узел nid, или None."""
    asc = ascensions(plan)
    for pos in range(start, len(plan.get('steps') or [])):
        if nid in taken_at(plan, pos, each, asc):
            return pos
    return None
