# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Узлы деревьев, которых в этой версии игры нет: в плане — узлами, что их заменили, в забеге — невзятыми.

Обновление игры соединяет узлы: в 1.0.1 «Несущая зиму (Shaper of Winter)» Ткача бурь вошла в «Несущую бурю (Shaper of
Storms)», и дорога от «Обильного снегопада (Heavy Snows)» ведёт теперь к ней. Какой прежний узел каким заменён — правило
каталога nodesBefore (catalog/extra/game.json, там и источник).
  - План, записанный раньше, читается сам: upgrade ставит в версиях дерева героя, атласа и восхождения узел-замену на
    место прежнего. Замена в версии уже есть — второй раз её не пишут: у игрока становится на очко больше. Файл плана
    ради этого не переписывается: замена встаёт в него, когда автор сам запишет дерево.
  - В забеге прежний узел взят строкой лога, а о том, что его больше нет, игра в лог не пишет: она сняла его сама и
    вернула очко. Поэтому взятым он не считается (gone: ascendancy.mark -> core.derive).
Правило действует, только когда прежнего узла в дереве нет, а замена есть: с данными прежней версии план идёт как есть.
Узел, который исчез без замены, остаётся как записан: о нём скажет проверка дерева (treeplan), решать автору.
"""
import treeplan

RULE = 'nodesBefore'                                # правило каталога (часть rules): {id прежнего узла: id замены}
SECTIONS = ('tree', 'atlas', 'ascendancy')          # разделы билда с версиями узлов


def _rule(cat):
    rule = ((cat or {}).get('rules') or {}).get(RULE)
    return rule if isinstance(rule, dict) else {}


def table(cat, geo):
    """{id прежнего узла: id узла, что его заменил} у дерева geo (treeplan.load_geo); {} — заменять нечего."""
    kind = (geo or {}).get('kind') or {}
    return {old: new for old, new in _rule(cat).items() if isinstance(new, str) and old not in kind and new in kind}


def gone(cat, geo):
    """Прежние узлы, которых в дереве geo больше нет, — списком по порядку id."""
    return sorted(table(cat, geo))


def _id(n):
    nid = n.get('id') if isinstance(n, dict) else None
    return nid if isinstance(nid, str) else None


def _version(ph, swap, geo):
    """Версия дерева узлами этой версии игры; заменять нечего — та же ph."""
    nodes = ph.get('nodes') if isinstance(ph, dict) else None
    if not isinstance(nodes, list):
        return ph
    mine = {swap[_id(n)] for n in nodes if _id(n) in swap}        # узлы, что встают вместо прежних
    if not mine:
        return ph
    out, seen = [], set()
    for n in nodes:
        if _id(n) in swap:
            n = treeplan.records([{'id': swap[_id(n)]}], {}, geo)[0]
        if _id(n) in mine:
            if _id(n) in seen:
                continue
            seen.add(_id(n))
        out.append(n)
    return dict(ph, nodes=out)


def upgrade(cat, build, geo_of):
    """Билд (или весь план) узлами этой версии игры. geo_of(раздел) — данные его дерева (server.tree_geo). Заменять
    нечего — тот же build."""
    if not isinstance(build, dict) or not _rule(cat):
        return build
    out = build
    for key in SECTIONS:
        sec = build.get(key)
        phases = sec.get('phases') if isinstance(sec, dict) else None
        if not isinstance(phases, list):
            continue
        geo = geo_of(key)
        swap = table(cat, geo)
        new = [_version(ph, swap, geo) for ph in phases] if swap else phases
        if any(a is not b for a, b in zip(new, phases)):
            out = dict(out, **{key: dict(sec, phases=new)})
    return out
