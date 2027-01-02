# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверка гайда целиком — раздел «Проверка билда» на вкладке «Билд» редактора плана.

Собирает в один список всё, что в плане не сходится, по тому плану, какой сейчас на странице (со всеми
несохранёнными правками): так автор видит, что не так, ещё до записи. Замечание — {kind, level, text,
detail?, tab?, goal?, step?, what?, where?}:

  kind   — о чём оно: plan — план записан не так (то, что помешает его сохранить или прочитать; камни поддержки одной
           категории сразу в двух гнёздах умения — support_findings; один и тот же камень поддержки в двух умениях, когда второй
           такой игра не вставит, — copy_findings);
           route — шаг маршрута, который не наступит сам (зона повторяется в соседних шагах);
           hero — класс и вознесение; tree — дерево; attr — не хватает атрибута камню или вещи (attrneed);
           game — шаг цели раньше, чем игра вообще может это дать (камень нужного уровня, база ещё не падают;
           порог стата на предмете, которого к сроку не бывает — stat_findings; свойство «Ищем», которого на месте не
           бывает вовсе — seek_findings; ступень восхождения), и
           восхождение сверх четырёх или не на испытании. Как часто что-то выпадает к сроку, проверка не судит:
           норму выпадения игра не открывает и меняет без обновления — срок на совести автора (2026-12-02);
           data — в данных игры нет того, что нужно для проверки, и камень поддержки, чьего названия игра не знает
           (name_findings);
           choice — несделанный выбор: этап чего-то не назвал, награде не выбран вариант, у умения, которое занимает
           дух, не названо, сколько (spirit_findings);
           hands — что вместе не надеть: периоды рук, у которых пары нет вовсе, и цели, которых план к шагу ждёт в
           обеих руках (hand_findings; классы периода носят по очереди — их пары не судим), и место, которое закрыл
           уникальный предмет или узел дерева (closed_findings: «Несущий дождь (The Bringer of Rain)» и нагрудник);
           asc — восхождение (ascendancy_findings): версия больше очков игры, умение узла раньше, чем план его берёт;
  level  — bad: надо править — всё, что в плане исправит автор, и неточность плана («может дать»); note — к
           сведению: чего не знает программа (уровень зоны, где герои не были, данные камня, текст узла) и черновики —
           в число замечаний не входит;
  tab    — вкладка страницы, где это правят (класс и вознесение — «Билд», узлы дерева — «Дерево», какая
           версия на каком этапе — «Этапы»); goal — цель, о которой речь (страница покажет замечание и прямо у неё); what — что
           это за цель; where — к концу какого шага или с какого этапа; step — шаг, о котором речь (у замечаний маршрута
           страница покажет замечание под самим шагом).

Чего здесь нет: забега. Проверяется план — то, что автор написал, а не то, что надето на герое сейчас
(это дело страницы маршрута: wearcheck).
"""
import re

import ascendancy
import attrneed
import basepick
import buildstage
import coins
import core
import craftplan
import flaskplaces
import gamedata
import granted
import hands
import herostats
import i18n
import itemstats
import jewels
import ladders
import limits
import places
import seek
import slotwear
import treeplan
from i18n import tr

MAX_SHOWN = 6       # сколько названий перечислять в одном замечании
RE_RANK = re.compile(r' [IVX]+$')      # ступень камня поддержки в английском имени: «Chain II»


def _list(names):
    names = list(names)
    return i18n.quoted(names[:MAX_SHOWN]) + (tr(' и ещё %d') % (len(names) - MAX_SHOWN) if len(names) > MAX_SHOWN else '')


def _step_words(g, name):
    """Шаг цели — тем словом, каким его поле названо в редакторе: умение «надеть», камень поддержки «вставить»
    (раньше своего шага их не ждут); у остального «не позже» — его ищут и раньше шага."""
    kind = (g or {}).get('kind')
    if kind == 'skill':
        return tr('надеть «%s»') % name
    if kind == 'support':
        return tr('вставить «%s»') % name
    return tr('не позже «%s»') % name


def hero_findings(plan, geo, names=None):
    """Класс и вознесение героя: назван ли класс, есть ли такие в данных дерева. names — названия классов
    и вознесений на языке страницы ({имя из данных: название})."""
    classes = (geo or {}).get('classes') or {}
    hero = plan.get('hero') or {}
    cls, asc = hero.get('class'), hero.get('ascendancy')
    own = lambda x: (names or {}).get(x) or x   # noqa: E731
    out = []
    if not cls:
        out.append({'kind': 'hero', 'level': 'bad', 'tab': 'build',
                    'text': tr('Класс героя не назван — стартовые атрибуты взяты по узлу старта, от которого растёт дерево')})
    elif classes and cls not in classes:
        out.append({'kind': 'hero', 'level': 'bad', 'tab': 'build', 'text': tr('Класса героя «%s» нет в данных дерева') % cls})
    if asc and not cls:
        out.append({'kind': 'hero', 'level': 'bad', 'tab': 'build', 'text': tr('Восхождение названо, а класс героя — нет')})
    elif asc and cls in classes and asc not in [a['name'] for a in classes[cls].get('ascendancies') or []]:
        out.append({'kind': 'hero', 'level': 'bad', 'tab': 'build',
                    'text': tr('У класса «%s» нет восхождения «%s»') % (own(cls), own(asc))})
    return out


def _taken_before(plan, acts):
    """Узлы дерева, с которыми герой приходит к этапам версии: их держит версия прежнего этапа. acts — на чьих этапах версия действует."""
    stages = plan.get('stages') or []
    turns = [buildstage.effective(stages, n).get('tree') for n in range(len(stages))]
    first = next((n for n, vid in enumerate(turns) if vid in acts), 0)
    last = next((vid for vid in reversed(turns[:first]) if vid), None)
    return {n.get('id') for ph in (plan.get('tree') or {}).get('phases') or () if last and ph.get('id') == last
            for n in ph.get('nodes') or () if isinstance(n, dict)}


def locked_findings(plan, ph, acts, geo, cat=None, heroes=None, first=None):
    """Узлы версии дерева ph, которых игра взять не даст: у узла есть условие, и к нему нет нужного (treeplan.locked). Нужен узел этого же
    дерева — замечание на каждый узел: после чего его берут. Нужен узел восхождения — одно на все узлы, что он открывает: план берёт его на
    своём шаге (ascendancy.first_at), и до конца этапов версии он должен быть взят (acts — версии, на чьих шагах она действует: сама и те, чьё
    место держит как запасная). Узел, который даёт предмет, в счёт идёт: засчитывает ли его игра, не проверено, а судим только то, чего точно
    не бывает. Узел, с которым герой пришёл из прежней версии (_taken_before), уже взят: путь к нужному ему сняли, и нужный держится через
    него — говорить не о чем, пока все нужные в версии целы. heroes — названия восхождений на языке страницы, first — {узел
    восхождения: его шаг}, чтобы не искать его заново для каждой версии."""
    first = {} if first is None else first
    openers, name, tab = (geo or {}).get('openers') or {}, ph.get('name') or ph['id'], 'tree:tree:' + ph['id']
    ids, gifts = ([n['id'] for n in ph.get(k) or () if isinstance(n, dict) and n.get('id')] for k in ('nodes', 'items'))
    out, opened, lacks = [], {}, treeplan.locked(ids, geo or {}, gifts)
    was = _taken_before(plan, acts) & {nid for nid, lack in lacks.items() if set(lack) - set(openers) <= set(ids)} if lacks else ()
    for nid, lack in lacks.items():
        after = [attrneed.node_name(cat, geo, x) for x in lack if x not in openers]
        if after and nid not in was:
            out.append({'kind': 'tree', 'level': 'bad', 'tab': tab,
                        'text': tr('Дерево «%s»: узел «%s» игра даёт взять только после %s') % (name, attrneed.node_name(cat, geo, nid), i18n.quoted(after))})
        for x in lack:
            if x in openers:
                opened.setdefault(x, []).append(nid)
    by = buildstage.per_step(plan) if opened else []
    trees = {n: buildstage.effective(plan['stages'], n).get('tree') for n in set(by) if n is not None}
    last = max((p for p, n in enumerate(by) if trees.get(n) in acts), default=len(by))      # последний шаг этой версии
    for x, nids in opened.items():
        if x not in first:
            first[x] = ascendancy.first_at(plan, x)
        if first[x] is not None and first[x] <= last:
            continue
        en, asc = openers[x]
        big = [attrneed.node_name(cat, geo, nid) for nid in nids if geo['kind'].get(nid) in (treeplan.NOTABLE, treeplan.KEYSTONE)]
        out.append(dict({'kind': 'tree', 'level': 'bad', 'tab': tab,
                         'text': tr('Дерево «%s»: узлов, которые открывает узел восхождения «%s» (%s), — %d, а на этапах этой версии он не взят')
                                 % (name, gamedata.node_name(cat, x, None, en), (heroes or {}).get(asc) or asc, len(nids))},
                        **({'detail': _list(big)} if big else {})))
    return out


def tree_findings(plan, tree_lines, geo, atlas=None, cat=None, heroes=None):
    """Дерево героя: растёт ли каждая версия, названная этапом, от старта класса билда; узлы
    «Характеристика» без назначенного атрибута; узлы, которые расчёт атрибутов не понимает (название узла и его строка —
    на языке страницы: attrneed.tree_gives; cat — каталог, по нему узел назван по-русски); версии,
    которые не назвал ни один этап; этап без дерева; узлы, которых в игре нет (lost версии — oldnodes.real) и которых она не даст без
    других узлов (locked_findings). Атлас (atlas — его данные, treeplan.load_geo): узлы с выбором
    без выбранного варианта в версии, которую назвал этап, — несделанный выбор. tab замечания о версии —
    «tree:<tree или atlas>:<id версии>»: страница откроет вкладку «Дерево» на этой версии."""
    classes = (geo or {}).get('classes') or {}
    cls = (plan.get('hero') or {}).get('class')
    want = (classes.get(cls) or {}).get('start')
    phases = (plan.get('tree') or {}).get('phases') or []
    used = set(buildstage.users(plan, 'tree'))
    # запасная версия (without) действует вместо той, что назвал этап, пока узла с амулета нет — она тоже в ходу
    by_id, acts = {ph.get('id'): ph for ph in phases}, {vid: {vid} for vid in used}      # acts — на чьих шагах версия действует
    for top in list(used):
        seen, vid = set(), top
        while vid in by_id and vid not in seen and isinstance(by_id[vid].get('without'), str):
            seen.add(vid)
            vid = by_id[vid]['without']
            used.add(vid)
            acts.setdefault(vid, {vid}).add(top)
    default = (plan.get('tree') or {}).get('attr')
    out, first = [], {}
    stages = plan.get('stages') or []
    # этап нового вида — с чистого листа: без версии дерева он сам — несделанный выбор (stage_findings)
    if stages and phases and not stages[0].get('tree') and not buildstage.clean(stages):
        out.append({'kind': 'tree', 'level': 'bad', 'tab': 'stages',
                    'text': tr('Этап «%s» не назвал версию дерева — до первого этапа с деревом атрибуты считаются без него')
                            % (stages[0].get('name') or stages[0]['id'])})
    for ph in phases:
        name = ph.get('name') or ph['id']
        if ph['id'] not in used:
            out.append({'kind': 'tree', 'level': 'note', 'tab': 'stages',
                        'text': tr('Версию дерева «%s» не назвал ни один этап — она нигде не действует') % name})
            continue
        nodes = ph.get('nodes') or []
        gone = (ph.get('lost') or {}).get('gone')
        if gone:
            out.append({'kind': 'tree', 'level': 'bad', 'tab': 'tree:tree:' + ph['id'],
                        'text': tr('Дерево «%s»: узлов, которых нет в игре, — %d') % (name, gone)})
        out += locked_findings(plan, ph, acts[ph['id']], geo, cat, heroes, first)
        start = attrneed.class_start(nodes, geo)
        if want and nodes and start != want:
            out.append({'kind': 'tree', 'level': 'bad', 'tab': 'tree:tree:' + ph['id'],
                        'text': tr('Дерево «%s» растёт не от старта класса героя') % name if start
                                else tr('Дерево «%s»: не найден узел у старта класса — растёт ли оно от старта, не видно') % name})
        gives = attrneed.tree_gives(nodes, tree_lines, default, cat, geo)
        if gives['free']:
            out.append({'kind': 'tree', 'level': 'bad', 'tab': 'tree:tree:' + ph['id'],
                        'text': tr('Дерево «%s»: узлов «Характеристика» без назначенного атрибута — %d; в счёт атрибутов они не идут')
                                % (name, gives['free'])})
        for node, line in gives['odd']:
            out.append({'kind': 'tree', 'level': 'note', 'tab': 'tree:tree:' + ph['id'],
                        'text': tr('Дерево «%s»: узел «%s» в счёте атрибутов не учтён') % (name, node), 'detail': line})
    used_atlas = buildstage.users(plan, 'atlas')
    kinds = (atlas or {}).get('kind') or {}
    for ph in (plan.get('atlas') or {}).get('phases') or []:
        name = ph.get('name') or ph['id']
        if ph['id'] not in used_atlas:
            out.append({'kind': 'tree', 'level': 'note', 'tab': 'stages',
                        'text': tr('Версию атласа «%s» не назвал ни один этап — она нигде не действует') % name})
            continue
        gone = (ph.get('lost') or {}).get('gone')
        if gone:
            out.append({'kind': 'tree', 'level': 'bad', 'tab': 'tree:atlas:' + ph['id'],
                        'text': tr('Атлас «%s»: узлов, которых нет в игре, — %d') % (name, gone)})
        # узел с выбором без варианта: что брать, план не говорит (на вкладке «Дерево» — «узлов без выбранного варианта»)
        blank = sum(1 for n in ph.get('nodes') or () if isinstance(n, dict) and kinds.get(n.get('id')) == treeplan.CHOICE
                    and not n.get('opt'))
        if blank:
            out.append({'kind': 'tree', 'level': 'bad', 'tab': 'tree:atlas:' + ph['id'],
                        'text': tr('Атлас «%s»: узлов с выбором без выбранного варианта — %d') % (name, blank)})
    # Атлас есть только на картах (факт игры): версия атласа этапа действует с его первого шага на картах, сколько бы
    # кампании этап ни шёл до них. Невозможна она только у этапа, который кончается до карт (buildstage.on_maps).
    reach = buildstage.on_maps(plan, core.endgame_from(plan.get('steps') or []))
    for n, st in enumerate(stages):
        if st.get('atlas') and n not in reach:
            out.append({'kind': 'tree', 'level': 'bad', 'tab': 'stages',
                        'text': tr('Этап «%s» кончается до карт, а атлас есть только на картах — версию атласа называет этап, '
                                   'который доходит до карт') % (st.get('name') or st['id'])})
    return out


def stage_findings(plan):
    """Этапы нового вида — с чистого листа (buildstage): чего этап не назвал, того на нём нет, и за автора этого никто
    не выбирает — это несделанный выбор: версия дерева (если у билда версии есть), версия атласа у этапа, который доходит
    до карт (если версии есть; buildstage.on_maps), защита. У прежнего вида (с наследованием) таких замечаний нет. Списков статов
    редактор не показывает: пустой список — не замечание."""
    stages = plan.get('stages') or []
    if not stages or not buildstage.clean(stages):
        return []
    reach = buildstage.on_maps(plan, core.endgame_from(plan.get('steps') or []))
    trees = bool((plan.get('tree') or {}).get('phases'))
    atlases = bool((plan.get('atlas') or {}).get('phases'))
    out = []
    for n, st in enumerate(stages):
        name = st.get('name') or st['id']
        miss = []
        if trees and not st.get('tree'):
            miss.append(tr('версия дерева'))
        if atlases and not st.get('atlas') and n in reach:
            miss.append(tr('версия атласа'))
        if not st.get('kind'):
            miss.append(tr('защита'))
        if miss:
            out.append({'kind': 'choice', 'level': 'bad', 'tab': 'stages',
                        'text': tr('Этап «%s»: не выбрано — %s') % (name, i18n.join(', ', miss))})
    return out


def route_findings(plan):
    """Маршрут: шаги с зоной, которая в маршруте уже была. Программа ведёт шаги по зонам (core.derive): вход
    в зону ищет ближайший шаг ВПЕРЕДИ с такой зоной, поэтому одна зона может стоять в нескольких шагах. Зона
    текущего шага — его собственная или из «ещё зоны» — шаг не меняет, а шаг повторного захода (его зона уже была
    раньше) наступает только следующим: заход в его зону с дальнего шага — ради прежней цели, а не прыжок вперёд.
    Поэтому остаётся одно замечание — надо править: зона шага значится у шага прямо перед ним — с него в эту зону
    и входят, а программа останется на нём: шаг сам не наступит. Стоит у этого шага.
    Замечание называет шаг (step — его id): страница ставит замечание и под самим шагом. В порядке шагов."""
    steps = [s for s in plan.get('steps') or [] if isinstance(s, dict) and s.get('id')]
    name = lambda s: s.get('name') or s['id']                                   # noqa: E731
    zones = lambda s: [s.get('zone')] + list(s.get('also') or [])                # noqa: E731
    out = []
    for k, s in enumerate(steps):
        z = s.get('zone')
        if not z:
            continue
        if k and z in zones(steps[k - 1]):
            prev = steps[k - 1]
            text = (tr('Шаг сам не наступит: у него та же зона, что у шага «%s» перед ним, — программа останется на том шаге')
                    if prev.get('zone') == z else
                    tr('Шаг сам не наступит: его зона стоит в «ещё зоны» шага «%s» перед ним — программа останется на том '
                    'шаге. Уберите её оттуда')) % name(prev)
            out.append({'kind': 'route', 'level': 'bad', 'tab': 'route', 'step': s['id'], 'what': name(s), 'text': text})
    return out


def step_reach(cat, steps, zones=None):
    """Старший уровень боевой зоны, какой герой видел к концу каждого шага: список по шагам из пар (уровень — None,
    пока ни одной; подтверждён ли он). Уровень зоны — какой видели забеги (zones: код зоны -> младший из виденных
    уровней): у зон, чей уровень растёт с порядком прохождения (ветки второго акта, острова четвёртого, интерлюдии),
    он выше, чем в данных игры. Зона, где забеги не бывали, — по данным игры: это младший уровень зоны, настоящий
    бывает выше; с такой зоны уровень к шагу уже не подтверждён. Кроме убежища, которое отвоёвывают в кампании
    (gamedata.CAMPAIGN_MAPS): ходят туда не все, а уровень у него один — флагов, которые его поднимают (raise), нет. Не старше
    уже пройденного — и без него уровень к шагу тот же. Уровень шага карт (level) — уровень путевого камня. Зоны шага — его
    зона и «ещё зоны»; города не в счёт: их уровень в данных игры выше окрестных зон."""
    areas, top, sure, out = (cat or {}).get('areas') or {}, None, True, []
    for s in steps:
        for code in [s.get('zone')] + list(s.get('also') or []):
            a = areas.get(code) if isinstance(code, str) else None
            if isinstance(a, dict) and a.get('town'):
                continue
            seen = (zones or {}).get(code) if isinstance(code, str) else None
            lv = seen if core.is_int(seen) else (a or {}).get('level')
            if not (core.is_int(lv) and lv > 0):
                continue
            sure = sure and (core.is_int(seen) or code in gamedata.CAMPAIGN_MAPS and top is not None and lv <= top)
            top = max(top or 0, lv)
        if core.is_int(s.get('level')):
            top = max(top or 0, s['level'])
        out.append((top, sure))
    return out


def game_findings(cat, plan, zones=None):
    """Цели, которых игра не даст. Предмет, чьей базы в игре не получить (gone — gamedata.with_facts), — каким бы ни был его шаг.
    И цели, чей шаг раньше, чем игра вообще может это дать: неогранённый камень нужного уровня (умения, духа,
    поддержки, уровня камня) или база предмета падают только в зонах старше, чем герой видит к концу шага. Такой
    срок не выполнить без вины игрока: страница забега горела бы опозданием. Камень и вещь с редкого чудовища
    бывают на два уровня выше зоны (core.DROP_ABOVE); камень уровня выше нужного тоже годится (из него делают и
    младший). Умение, которое даёт предмет, приходит с ним — его камня не ищут. Уровни зон — step_reach."""
    steps = [s for s in plan.get('steps') or [] if isinstance(s, dict) and s.get('id')]
    uncut = ((cat or {}).get('rules') or {}).get('uncut') or {}
    if not steps or not uncut:
        return []
    reach = step_reach(cat, steps, zones)
    at = {s['id']: k for k, s in enumerate(steps)}
    name = lambda k: steps[k].get('name') or steps[k]['id']   # noqa: E731
    gems = {}
    for g in ((cat or {}).get('gems') or {}).values():
        if isinstance(g, dict) and g.get('name') and core.is_int(g.get('level')) and g['level'] >= 1:
            gems.setdefault((g['name'], g.get('type') == 'support'), g)
    goals = {g['id']: g for g in plan.get('goals') or [] if isinstance(g, dict) and g.get('id')}

    def first(zone):
        """Первый шаг, к концу которого то, что падает с зоны такого уровня, уже могло выпасть (None — ни на каком)."""
        return next((k for k, (top, _) in enumerate(reach) if top is not None and top + core.DROP_ABOVE >= zone), None)

    def gem_zone(table, level):
        """Младший уровень зоны, где падает неогранённый камень такого уровня или выше."""
        zones_up = [z for lv, z in (table or {}).items() if str(lv).isdigit() and int(lv) >= level and core.is_int(z)]
        return min(zones_up) if zones_up else None

    def skill_table(sk):
        gem = gems.get((gamedata.english(sk.get('title')), False)) or {}
        return ('spirit', tr('неогранённый камень духа %d уровня')) if gem.get('type') == 'spirit' \
            else ('skill', tr('неогранённый камень умения %d уровня'))

    never = tr('Не получить: %s не падает ни на одном шаге маршрута')
    out = []
    for g in goals.values():
        need = at.get(g.get('need'))
        if g.get('gone'):
            out.append({'kind': 'game', 'level': 'bad', 'tab': 'items', 'goal': g['id'], 'what': str(g.get('title') or g['id']),
                        'where': _step_words(g, name(need)) if need is not None else None, 'text': never % tr('эта база')})
            continue
        if need is None:
            continue
        sk = goals.get(g.get('for')) if g.get('for') else None
        what, zone = None, None
        if g.get('kind') == 'skill' and core.is_int(g.get('gemFrom')) and not g.get('grantedBy'):
            key, words = skill_table(g)
            what, zone = words % g['gemFrom'], gem_zone(uncut.get(key), g['gemFrom'])
        elif g.get('kind') == 'support' and sk is not None and core.is_int(g.get('skillGem')):
            # камень умения в гнезде мета-умения — из неогранённого камня умения
            key, words = skill_table(g)
            what, zone = words % g['skillGem'], gem_zone(uncut.get(key), g['skillGem'])
        elif g.get('kind') == 'support' and sk is not None:
            gem = gems.get((gamedata.english(g.get('title')), True))
            if gem:
                what, zone = tr('неогранённый камень поддержки %d уровня') % gem['level'], gem_zone(uncut.get('support'), gem['level'])
        elif g.get('part') == 'level' and sk is not None and str(g.get('title')).isdigit() and not sk.get('grantedBy'):
            key, words = skill_table(sk)
            what, zone = words % int(g['title']), gem_zone(uncut.get(key), int(g['title']))
        elif g.get('slot') and not g.get('part') and core.is_int(g.get('opens')) and g['opens'] > 1:
            # сделанная рунами сама не падает: раньше времени не найти базу, из которой её куют
            base = gamedata.item_base(cat, g.get('title')) or gamedata.english(g.get('title'))
            what, zone = tr('база для рунной ковки') if basepick.made({'name': base}) else tr('эта база'), g['opens']
        if what is None or zone is None:
            continue
        k = first(zone)
        if k is not None and k <= need:
            continue
        # подпись — из частей: на странице каждая на языке страницы (слово программы, число, название умения из плана)
        title = str(g.get('title') or g['id'])
        if g.get('part') == 'level':
            title = i18n.join(' ', [tr('уровень камня'), title])
        if sk is not None:
            title = i18n.join(' → ', [title, sk.get('title') or sk['id']])
        text = (tr('Так рано не получить: %s падает только с шага «%s»') % (what, name(k)) if k is not None
                else never % what)
        found = {'kind': 'game', 'level': 'bad', 'tab': 'items' if g.get('slot') else 'gems', 'goal': g['id'],
                 'what': title, 'where': _step_words(g, name(need)), 'text': text}
        if not reach[need][1]:
            # уровень зон к этому шагу — только по данным игры (младший): настоящий может быть выше — к сведению
            found.update(level='note', detail=tr('уровень зон — по данным игры: герои здесь ещё не были, настоящий бывает выше'))
        out.append(found)
    return out


def ascension_findings(cat, plan, zones=None):
    """Восхождения плана — по правилам игры. Какое восхождение по счёту, программа считает сама по порядку маршрута
    (core.norm_plan), поэтому «третье раньше второго» не бывает. Проверяется остальное. Восхождений в игре четыре. Ступень
    N дают испытания не младше её уровня зоны (levels записи справочника: Сехем 1–4 этажа, Хаос 4–10 испытаний и Мастер
    испытаний): маршрут к шагу восхождения должен до такого уровня дойти (step_reach) — бария и ультиматум падают с
    уровнем зоны; ступень, на которую игра даёт гарантированную барию (early записи: Элзара — третья), можно и раньше,
    если её запись в плане до шага восхождения. Берут восхождение на испытании (зоны записи) или на картах (шаг по уровню
    зоны) — где-то ещё надо править (уровень зон только по данным игры — к сведению: настоящий бывает выше).
    Шаг, который наступает по событию «N-е восхождение», стоит после N-го восхождения плана — иначе сам не наступит."""
    steps = [s for s in plan.get('steps') or [] if isinstance(s, dict) and s.get('id')]
    at = {s['id']: k for k, s in enumerate(steps)}
    name = lambda k: steps[k].get('name') or steps[k]['id']   # noqa: E731
    asc = sorted((g for g in plan.get('goals') or [] if isinstance(g, dict) and g.get('kind') == 'ascension'
                  and g.get('need') in at), key=lambda g: (at[g['need']], g.get('ascend') or 0))
    reach = step_reach(cat, steps, zones) if asc else []
    out = []
    for g in asc:
        k, i = g.get('ascend'), at[g['need']]
        if not core.is_int(k):
            continue
        base = {'kind': 'game', 'tab': 'route', 'goal': g['id'], 'what': str(g.get('title') or g['id']),
                'where': tr('шаг «%s»') % name(i)}
        if k > core.ASCENSIONS:
            out.append(dict(base, level='bad', text=tr('Восхождений в игре четыре: это уже %d-е — лишнее') % k))
            continue
        levels = g.get('levels') or []
        lv = levels[k - 1] if k <= len(levels) and core.is_int(levels[k - 1]) else None
        # ступень раньше её уровня: гарантированная бария (Элзара — на третье), если запись в плане раньше этого шага
        gift = (g.get('early') or {}).get(str(k)) if isinstance(g.get('early'), dict) else None
        if gift and any(x.get('id') == gift and at.get(x.get('need'), len(steps)) <= i for x in plan.get('goals') or []
                        if isinstance(x, dict)):
            lv = None
        top, sure = reach[i]
        if lv and (top is None or top < lv):
            found = dict(base, level='bad', text=tr('Так рано не взять: эту ступень дают испытания от %d уровня зоны, а маршрут '
                                                    'к этому шагу доходит до зоны %d') % (lv, top or 0))
            if not sure:
                found.update(level='note', detail=tr('уровень зон — по данным игры: герои здесь ещё не были, настоящий бывает выше'))
            out.append(found)
        s = steps[i]
        trials = set(g.get('zones') or ())
        if trials and not core.is_int(s.get('level')) and not trials & set([s.get('zone')] + list(s.get('also') or [])):
            out.append(dict(base, level='bad', text=tr('Восхождение берут на Испытании Сехем или Испытании Хаоса — в зонах '
                                                        'этого шага испытания нет')))
    for i, s in enumerate(steps):
        if s.get('event') in core.STEP_EVENTS:
            n = core.STEP_EVENTS.index(s['event']) + 1
            have = sum(1 for g in asc if at[g['need']] < i)
            if have < n:
                out.append({'kind': 'route', 'level': 'bad', 'tab': 'route', 'step': s['id'], 'what': name(i),
                            'text': tr('Шаг наступит сам, когда герой возьмёт %s, а восхождений до него в плане: %d')
                            % (core.ASC_WORDS[n - 1], have)})
    return out


def stat_findings(cat, plan, lang='ru', zones=None):
    """Цели по стату, чей порог к сроку в игре ещё не бывает (craftplan.too_early): на предмете, что к концу
    шага-срока уже можно собрать, его не набрать ничем вместе — свойством базы, строками, вставками, порчей — замечание
    «Раньше, чем бывает в игре» (kind game) с шагом, откуда он бывает. Что к сроку бывает, хоть случайным броском, —
    не замечание: как часто оно выпадает, программа не знает (норма выпадения закрыта и меняется без обновления
    игры), и игра у каждого автора своя — срок на его совести (решение автора программы 2026-12-02). Уровни зон к шагу
    — step_reach + core.DROP_ABOVE, как у game_findings (zones — уровни зон, какими их видели забеги); зона, где
    герои не были, — по данным игры: такое замечание к сведению. Срок программа не меняет. Стоит у цели (goal) и в
    общей проверке. Порог про сумму на предмете («дух от 120») и цель без срока — не сюда."""
    if not (cat or {}).get('craft'):
        return []
    steps = plan.get('steps') or []
    idx = {s['id']: i for i, s in enumerate(steps)}
    reach = step_reach(cat, steps, zones)
    name = lambda k: steps[k].get('name') or steps[k]['id']   # noqa: E731
    names = herostats._names(cat, lang)
    ats, out = {}, []
    for g in plan.get('goals') or []:
        if (not isinstance(g, dict) or not g.get('slot') or not g.get('stat') or g.get('need') not in idx
                or isinstance(g.get('min'), bool) or not isinstance(g.get('min'), (int, float))):
            continue
        pos = idx[g['need']]
        top = reach[pos][0]
        if not core.is_int(top):
            continue
        if pos not in ats:
            ats[pos] = herostats.at_step(cat, plan, pos)
        res = craftplan.too_early(cat, ats[pos], g, top + core.DROP_ABOVE)
        if not res:
            continue
        # шаг, к концу которого то, что его даёт, уже могло выпасть (как game_findings)
        k = next((j for j in range(pos + 1, len(steps)) if core.is_int(reach[j][0])
                  and reach[j][0] + core.DROP_ABOVE >= res['early']), None)
        aim = craftplan.threshold_text(cat, res['stat'], res['min'], lang)
        found = {'kind': 'game', 'level': 'bad', 'tab': 'items', 'goal': g['id'],
                 'what': _stat_words(cat, g, names, lang), 'where': _step_words(g, name(pos)),
                 'text': tr('Так рано не получить: %s бывает только с шага «%s»') % (aim, name(k)) if k is not None
                 else tr('Не получить: %s не бывает ни на одном шаге маршрута') % aim}
        if not reach[pos][1]:
            # уровень зон к этому шагу — только по данным игры (младший): настоящий может быть выше — к сведению
            found.update(level='note', detail=tr('уровень зон — по данным игры: герои здесь ещё не были, настоящий бывает выше'))
        out.append(found)
    return out


def seek_findings(cat, plan, lang='ru'):
    """«Ищем» (seek.py): свойство, которого предметы этого места в этот период не несут, — ловить его негде, и вещи по нему не различаются. У
    «Героя» — которого не несёт ни одно место. Период с шага, которого в маршруте нет, и свойство, которого не знает игра, — не сюда: о
    них говорит сборка плана."""
    rows, table = seek.rows(plan), ((cat or {}).get('stats') or {}).get('stats') or {}
    if not rows or not table or not cat.get('bases'):
        return []
    steps = [s for s in plan.get('steps') or () if isinstance(s, dict) and s.get('id')]
    idx, names, ats, out = slotwear.step_index(steps), herostats._names(cat, lang), {}, []
    title = dict({s['id']: s.get('name') or s['id'] for s in plan.get('slots') or () if isinstance(s, dict) and s.get('id')},
                 **{seek.HERO: tr('Герой'), jewels.ID: tr('Самоцветы')})

    def bears(pos, slot, sid):          # то же знание, по которому поле «Ищем» предлагает свойства (herostats.stage_view)
        if slot == jewels.ID:
            return sid in jewels.carry(cat)
        if pos not in ats:
            ats[pos] = herostats.at_step(cat, plan, pos)
        return seek.best(cat, ats[pos], slot, sid)
    # что на месте бывает, меняют его предметы (периоды) и этап (род защиты): смотрим каждый такой шаг внутри периода записи
    lines = {s['id']: sorted({0} | {idx[p['from']] for p in s.get('wear') or () if isinstance(p, dict) and p.get('from') in idx})
             for s in plan.get('slots') or () if isinstance(s, dict) and s.get('id')}
    turns = sorted({0} | {idx[st['from']] for st in plan.get('stages') or () if isinstance(st, dict) and st.get('from') in idx}.union(*lines.values()))
    for r in rows:
        if r['slot'] not in title or r.get('from') and r['from'] not in idx:
            continue
        pos = idx.get(r.get('from'), 0)
        end = next((n for n in lines.get(r['slot'], ()) if n > pos), len(steps) + 1)
        when = [pos] + [n for n in turns if pos < n < end]
        where = [x for x in title if x != seek.HERO] if r['slot'] == seek.HERO else [r['slot']]
        for sid in r['stats']:
            if sid in table and not any(bears(n, slot, sid) for n in when for slot in where):
                out.append(dict({'kind': 'game', 'level': 'bad', 'tab': 'items', 'slot': r['slot'],
                                 'text': tr('Не получить: %s на месте «%s» не бывает') % ((names.get(sid) or (sid,))[0], title[r['slot']])},
                                **({'where': tr('с шага «%s»') % (steps[pos].get('name') or steps[pos]['id'])} if r.get('from') else {})))
    return out


def spirit_findings(cat, plan):
    """Умения, которые по данным игры занимают дух, а сколько — не знают ни данные игры (умение узла восхождения героя
    дух не занимает — limits.Prep.game; призрак —
    его цену задаёт связанный монстр), ни автор (поле «Дух» умения пусто): пока так, предел духа на шагах, где такое
    умение в ходу, не известен — дух на предметах считается без предела (limits.py). Замечание — у самого умения."""
    out = []
    by_id = {g['id']: g for g in plan.get('goals') or [] if isinstance(g, dict) and g.get('id')}
    for gid, rec in limits.skills(cat, plan).items():
        if rec.get('need') and gid in by_id:
            out.append({'kind': 'choice', 'level': 'bad', 'tab': 'gems', 'goal': gid, 'what': by_id[gid].get('title') or gid,
                        'text': tr('Сколько духа занимает умение — не указано: в данных игры этого нет'),
                        'detail': tr('пока не указано, предел духа там, где умение в ходу, не известен — дух на предметах считается без предела')})
    return out


def item_skill_findings(cat, plan):
    """Умение, которое даёт только предмет (fromItem — gamedata.with_facts), есть у героя, пока надет предмет, который его
    даёт; шаги «Надеть» и «Снять» у него — от предмета плана, который даёт его наверняка (granted.py: пометка given; их
    слова 2026-12-15: «внешний источник этим управляет, а не игрок»). Такого предмета в плане нет — «надо править»:
    когда умение только может дать предмет плана (названа группа «Скипетры», «любой»), — с базами, которые его дают;
    когда не может ни один — что его даёт. Править — автору: назвать предмет, который даёт умение, или убрать умение."""
    steps = [s for s in plan.get('steps') or [] if isinstance(s, dict) and s.get('id')]
    goals = [g for g in plan.get('goals') or [] if isinstance(g, dict) and g.get('id')]
    skills = [g for g in goals if g.get('kind') == 'skill' and g.get('fromItem') and (g.get('grantBases') or g.get('grantUniques'))
              and not (g.get('given') or {}).get('by')]
    # умение, которое предмет плана даёт, но он сам или другой выключает, — о нём скажет ban_findings
    lent = granted.item_windows(cat, plan, free=True) if skills and cat else {}
    skills = [g for g in skills if core.english_name(g.get('title')) not in lent]
    if not skills or not cat:
        return []
    idx = slotwear.step_index(steps)
    slots = [s for s in plan.get('slots') or [] if isinstance(s, dict) and s.get('id')]

    def gives(sk, slot, g):
        """Даёт ли предмет цели g умение sk: 2 — наверняка, 1 — может, 0 — нет. Уникальный предмет — по своим умениям."""
        mine = set(sk.get('grantBases') or ())
        unique = gamedata.unique_named(cat, g.get('title'))
        if unique:
            return 2 if unique[0] in (sk.get('grantUniques') or ()) else 0
        if g.get('any'):
            period = slotwear.period_of(slot, goals, idx, g.get('use') or None) or {}
            classes = period.get('classes') or []
            return 1 if any(b.get('class') in classes and b.get('name') in mine for b in (cat.get('bases') or {}).values()) else 0
        exact, recs = gamedata.named_bases(cat, g.get('title'), gamedata.slot_classes(slot))
        names = {b['name'] for b in recs}
        if not names:
            return 0
        return 2 if names <= mine else 1 if names & mine else 0
    out = []
    for sk in skills:
        maybe = next(((s, g) for s in slots for g in goals if g.get('slot') == s['id'] and not g.get('part')
                      and gives(sk, s, g)), None)
        who = [i18n.ItemName.short(t) for t in sk.get('grantTitles') or ()]
        givers = i18n.join(', ', who[:2]) + (tr(' и ещё %d') % (len(who) - 2) if len(who) > 2 else '')
        if maybe is not None:
            slot, g = maybe
            text = tr('Умение даёт только предмет — по плану такой предмет назван неточно')
            detail = tr('«%s»: «%s» — даёт, если это: %s') % (slot.get('name') or slot['id'], g.get('title') or g['id'], givers)
        else:
            text = tr('Умение даёт только предмет — в плане нет ни одного такого предмета')
            detail = tr('даёт: %s') % givers
        out.append({'kind': 'item', 'level': 'bad', 'tab': 'gems', 'goal': sk['id'],
                    'what': str(sk.get('title') or sk['id']), 'text': text, 'detail': detail})
    return out


def ban_findings(cat, plan):
    """Умение, которое выключает предмет плана (places.silent: «Хватка тирании (Tyranny's Grip)» — «Не может использовать атаки снарядами»),
    пока план держит в ходу и то, и другое: умение, шаги, предмет, причина — строкой игры. Умение, которое даёт предмет, программа в план
    сама не ставит (granted.item_windows), но записанное автором — с камнями поддержки — остаётся: его шаги — пока предмет его дал бы."""
    steps = [s for s in plan.get('steps') or () if isinstance(s, dict) and s.get('id')]
    if not cat or not steps or not hands.saying(cat, 'bans'):
        return []
    lent, out = granted.item_windows(cat, plan, free=True), []
    goals = []
    for g in plan.get('goals') or ():
        w = lent.get(core.english_name(g.get('title'))) if isinstance(g, dict) and g.get('fromItem') and not (g.get('given') or {}).get('by') else None
        goals.append(dict(g, need=steps[w['need']]['id'], until=steps[w['until']]['id'] if w['until'] is not None else None) if w else g)
    by_id = {g['id']: g for g in goals if isinstance(g, dict) and g.get('id')}
    for gid, at in places.silent(cat, dict(plan, goals=goals)).items():
        (item, e), on = at[min(at)], sorted(at)
        out.append({'kind': 'item', 'level': 'bad', 'tab': 'gems', 'goal': gid, 'what': str(by_id[gid].get('title') or gid),
                    'where': _steps_words(steps, on[0], on[-1]), 'text': tr('Умение не работает: его выключает «%s»') % str(item.get('title') or item['id']),
                    'detail': hands.ban_line(e)})
    return out


def ascendancy_findings(cat, plan, asc_geo=None):
    """Восхождение (ascendancy.py). Версия — порядок, в каком узлы берут: первые два — на первом восхождении плана,
    следующие два — на втором; поэтому узлов в ней не больше, чем очков восхождения в игре всего (ascPoints × 4); узлы,
    которые очка не стоят (ascFree), в этот счёт не идут.
    Этап, у которого есть шаг после шага первого восхождения плана, версию восхождения называет (у билда версии есть,
    этапы нового вида — с чистого листа): не назвал — несделанный выбор. Этап, который кончается самим шагом восхождения,
    не называет: узлы берут в конце этого шага, их называет следующий этап. Умение, которое даёт узел (fromNode —
    ascendancy.mark), идёт за узлом: шаги «Надеть» и «Снять» у него — от узла (granted.py: пометка given); узла план не
    берёт вовсе — замечание. Версии есть, а восхождение героя не названо — тоже замечание. Узлы, которых герой не возьмёт (lost
    версии — oldnodes.real), — сколько их и почему. Узел с условием, который в версии стоит раньше нужных ему, — тоже: «Священное единство
    (Sacred Unity)» Ходящей среди духов очка не стоит, но игра даёт его взять после трёх узлов духов (asc_geo — лес восхождений,
    treeplan.load_geo; условия — treeplan.locked)."""
    phases = [ph for ph in (plan.get('ascendancy') or {}).get('phases') or [] if isinstance(ph, dict) and ph.get('id')]
    skills = [g for g in plan.get('goals') or [] if isinstance(g, dict) and g.get('kind') == 'skill' and g.get('fromNode')]
    if not phases and not skills:
        return []
    each = plan.get('ascPoints') or ascendancy.points_each(cat)
    asc = ascendancy.ascensions(plan)
    out = []
    if phases and not (plan.get('hero') or {}).get('ascendancy'):
        out.append({'kind': 'asc', 'level': 'bad', 'tab': 'build',
                    'text': tr('Версии восхождения есть, а восхождение героя не названо')})
    top, free = each * core.ASCENSIONS, set(plan.get('ascFree') or ())
    one = ascendancy.tree_of(plan, asc_geo) or {}
    said = lambda nid: gamedata.node_name(cat, nid, None, core.clean_markup(one['en'][nid]))        # noqa: E731
    for ph in phases:
        lost, name = ph.get('lost') or {}, ph.get('name') or ph['id']
        for text, n in ((tr('Восхождение «%s»: узлов другого восхождения — %d'), lost.get('alien')),
                        (tr('Восхождение «%s»: узлов, которых нет в игре, — %d'), lost.get('gone'))):
            if n:
                out.append({'kind': 'asc', 'level': 'bad', 'tab': 'tree:ascendancy:' + ph['id'], 'text': text % (name, n)})
        ids = [n['id'] for n in ph.get('nodes') or () if isinstance(n, dict) and n.get('id')]
        for nid, lack in treeplan.locked(ids, one).items():
            out.append({'kind': 'asc', 'level': 'bad', 'tab': 'tree:ascendancy:' + ph['id'],
                        'text': tr('Восхождение «%s»: узел «%s» игра даёт взять только после %s') % (name, said(nid), i18n.quoted(map(said, lack)))})
        cnt = len([n for n in ph.get('nodes') or [] if isinstance(n, dict) and n.get('id') not in free])
        if cnt > top:
            out.append({'kind': 'asc', 'level': 'bad', 'tab': 'tree:ascendancy:' + ph['id'],
                        'text': tr('Восхождение «%s»: узлов %d, а очков восхождения в игре всего %d — по %d за каждое из %d')
                                % (ph.get('name') or ph['id'], cnt, top, each, core.ASCENSIONS)})
    stages = plan.get('stages') or []
    if phases and asc and stages and buildstage.clean(stages):
        by = buildstage.per_step(plan)
        for n, st in enumerate(stages):
            span = [i for i, m in enumerate(by) if m == n]
            if span and not st.get('ascendancy') and span[-1] > asc[0]:
                out.append({'kind': 'choice', 'level': 'bad', 'tab': 'stages',
                            'text': tr('Этап «%s» не назвал версию восхождения — узлы восхождения на нём не взяты')
                                    % (st.get('name') or st['id'])})
    for g in skills:
        if g.get('partOf'):
            # команда джинна и любая часть умения: в игре у неё с умением один набор камней поддержки — своей цели нет
            out.append({'kind': 'asc', 'level': 'bad', 'tab': 'gems', 'goal': g['id'], 'what': str(g.get('title') or g['id']),
                        'text': tr('Это часть умения «%s»: камни поддержки у них общие — отдельной целью её не ставят')
                                % g['partOf']})
            continue
        if (g.get('given') or {}).get('by'):
            continue        # шаги умения — от узла, который план берёт (granted.py)
        node = g.get('grantNode') or g['fromNode']
        out.append({'kind': 'asc', 'level': 'bad', 'tab': 'gems', 'goal': g['id'], 'what': str(g.get('title') or g['id']),
                    'text': tr('Умение даёт узел восхождения «%s» — по плану этот узел не берут') % node})
    return out


def name_findings(cat, plan):
    """Камни поддержки, которых игра не знает: название не из данных игры — недописанный запрос поиска («Средо»),
    набрано рукой с ошибкой, в гнезде поддержки названо умение. Такой камень программа не узнаёт: ни уровня
    неогранённого камня (game_findings), ни духа (limits), ни рисунка. Узнаётся камень по английскому имени в скобках
    («Русское (English)» — gamedata.english). Камень без названия (строку только что добавили) — не замечание.
    Умение с названием не из игры — тоже: умения восхождения и призраков называют рукой, о них — строка «Из игры».
    В гнезде мета-умения камень умения, который игра туда пускает (skillGem — gamedata.with_facts), — не замечание;
    камень умения, которого это мета-умение не примет, — замечание: игра его в гнездо не пустит."""
    known = {g.get('name') for g in ((cat or {}).get('gems') or {}).values() if isinstance(g, dict) and g.get('type') == 'support'}
    if not known:
        return []
    goals = {g['id']: g for g in plan.get('goals') or [] if isinstance(g, dict) and g.get('id')}
    out = []
    for g in goals.values():
        title = g.get('title') if isinstance(g.get('title'), str) else ''
        if g.get('kind') != 'support' or not title.strip() or gamedata.english(title) in known or g.get('skillGem'):
            continue
        sk = goals.get(g.get('for')) if g.get('for') else None
        what = i18n.join(' → ', [title, sk.get('title') or sk['id']]) if sk is not None else title
        facts = gamedata.fact_index(cat)['gems']
        meta = sk is not None and (facts.get(gamedata.english(sk.get('title'))) or {}).get('accepts')
        text = (tr('Это мета-умение такой камень умения в гнездо не примет') if meta and gamedata.english(title) in facts
                else tr('Камня поддержки с таким названием в данных игры нет'))
        out.append({'kind': 'data', 'level': 'bad', 'tab': 'gems', 'goal': g['id'], 'what': what, 'text': text})
    return out


def _until(g, end, idx):
    """По какой шаг (номер) цель в ходу: перед своим «Снять», но не позже end."""
    return min(end, idx[g['until']] - 1) if g.get('until') in idx else end


def _sockets(goals, steps, skills):
    """Гнёзда поддержки у умений по порядку плана, как их нумерует редактор: {умение: {гнездо: [камни]}}."""
    out = {}
    for g in ladders.order(goals, steps):
        if g.get('kind') == 'support' and g.get('for') in skills:
            out.setdefault(g['for'], {}).setdefault(g.get('part') or '#' + g['id'], []).append(g)
    return out


def _stands(chain, end, idx):
    """Камни одного гнезда и шаги (номера), на которых они стоят в нём наверняка: [(камень, с какого, по какой)]. Камень стоит
    со своего «Вставить» до «Вставить» следующего; без срока — к концу своего времени. Камень умения в гнезде мета-умения —
    не поддержка."""
    out = []
    for g, after in zip(chain, chain[1:] + [None]):
        lo, hi = idx.get(g.get('need')), _until(g, end, idx)
        if after is not None:
            hi = min(hi, idx[after['need']] - 1 if after.get('need') in idx else -1 if lo is None else lo)
        lo = hi if lo is None else lo
        if 0 <= lo <= hi and not g.get('skillGem'):
            out.append((g, lo, hi))
    return out


def support_findings(cat, plan):
    """Камни поддержки одной категории сразу в двух гнёздах одного умения: второй игра не вставит
    (ItemDescriptionSupportSkillGem, ItemErrorSupportGemFamilyLimitReached). Категории — игры (каталог: categories камня, таблица
    SupportGems.Family): одна бывает и у камней с разными именами («Scouring Flame» и «Searing Flame I»), и две у одного. Каталог
    их не знает — узнаём то, что видно по имени: один и тот же камень и ступени одного камня («Цепь I» и «Цепь II»), они всегда
    одной категории.

    Судим только о невозможном — о том, чего план ждёт в обоих гнёздах разом. Камни одного гнезда сменяют друг друга в
    порядке плана: камень стоит со своего «Вставить» до «Вставить» следующего; камень без срока, за которым записан следующий
    без срока, к приходу такого же в другое гнездо может быть уже вынут — о нём молчим. На шаге «Снять» и на шаге следующего
    камня гнездо уже свободно от прежнего: переставить камень из гнезда в гнездо можно на одном шаге."""
    known = {}                          # имя камня поддержки -> его категории
    for g in ((cat or {}).get('gems') or {}).values():
        if isinstance(g, dict) and g.get('type') == 'support' and isinstance(g.get('name'), str):
            known.setdefault(g['name'], set()).update(g.get('categories') or ())
    known = {name: own or {(RE_RANK.sub('', name),)} for name, own in known.items()}
    steps = [s for s in plan.get('steps') or [] if isinstance(s, dict) and s.get('id')]
    idx = slotwear.step_index(steps)
    goals = [g for g in plan.get('goals') or [] if isinstance(g, dict) and g.get('id')]
    skills = {g['id']: g for g in goals if g.get('kind') == 'skill'}
    out = []
    for sid, chains in _sockets(goals, steps, skills).items() if known else ():
        end = _until(skills[sid], max(len(steps) - 1, 0), idx)
        seen = []                       # что уже стоит в гнёздах раньше этого
        for n, chain in enumerate(chains.values(), 1):
            mine = [(g, known[name], lo, hi) for g, lo, hi in _stands(chain, end, idx)
                    for name in [gamedata.english(g.get('title'))] if name in known]
            for g, own, lo, hi in mine:
                hit = next(((m, was, max(lo, a), min(hi, b)) for m, was, other, a, b in seen
                            if own & other and max(lo, a) <= min(hi, b)), None)
                if hit is None:
                    continue
                m, was, a, b = hit
                found = {'kind': 'plan', 'level': 'bad', 'tab': 'gems', 'goal': g['id'],
                         'what': i18n.join(' → ', [str(g['title']), str(skills[sid].get('title') or sid)]),
                         'text': tr('Камень поддержки этой категории в умении уже есть — «{0}» в гнезде {1}: второй игра вставить не даст'
                                    ).format(str(was['title']), m)}
                if b < end:             # не до конца умения: на каких шагах камни стоят вместе
                    name = [s.get('name') or s['id'] for s in steps[a:b + 1]]
                    found['where'] = tr('шаг «%s»') % name[0] if a == b else tr('шаги «%s» — «%s»') % (name[0], name[-1])
                out.append(found)
            seen += [(n, g, own, lo, hi) for g, own, lo, hi in mine]
    return out


def copy_findings(cat, plan):
    """Один и тот же камень поддержки в двух умениях, когда второй такой игра не вставит (gamedata.single_supports; её ответ —
    AlreadySocketedError). Ступени — разные камни: «Ясность ума I» и «Ясность ума II» у героя вместе стоят. Уникальный предмет может
    разрешить копии: «Солипсист (Solus Ipse)» — ещё две каждого династического (правило каталога lineageCopies), пока он по плану в ходу.

    Судим, как и о двух гнёздах одного умения (support_findings), только о том, чего план ждёт разом: стоят ли оба камня
    наверняка, говорит _stands — переставить камень из умения в умение можно. С какого шага они могли бы стоять вместе, говорят
    сроки камней и умений, а без срока — шаг, с которого камень можно вставить (attrneed.support_soonest), а умение — огранить
    (opens); до чего маршрут не доходит, то не в счёт. Замечание — у каждого из этих камней одними словами: в списке «Проверки»
    это одна строка."""
    single = gamedata.single_supports(cat)
    steps = [s for s in plan.get('steps') or [] if isinstance(s, dict) and s.get('id')]
    idx, last = slotwear.step_index(steps), len(steps) - 1
    goals = [g for g in plan.get('goals') or [] if isinstance(g, dict) and g.get('id')]
    skills = {g['id']: g for g in goals if g.get('kind') == 'skill'}
    held = {g['for'] for g in goals if g.get('kind') == 'support' and g.get('for') in skills and gamedata.english(g.get('title')) in single}
    if last < 0 or len(held) < 2:
        return []
    soon, reach = attrneed.support_soonest(cat, plan), attrneed.zone_reach(cat, steps)
    found = {}                          # камень -> [(умение, цель, с какого шага может стоять, наверняка с, по)]
    for sid, chains in _sockets(goals, steps, skills).items():
        sk = skills[sid]
        start = (idx[sk['need']] if sk.get('need') in idx
                 else next((i for i, z in enumerate(reach) if (z or 0) >= (sk.get('opens') or 0)), None))
        end = _until(sk, last, idx)
        for chain in chains.values() if start is not None else ():
            chain = [g for g in chain if g.get('need') in idx or soon.get(g['id'], 0) is not None]
            first, at = {}, start
            for g in chain:
                at = first[g['id']] = max(start, idx[g['need']]) if g.get('need') in idx else max(at, soon.get(g['id'], 0))
            for g, lo, hi in _stands(chain, end, idx):
                name, can = gamedata.english(g.get('title')), first[g['id']]
                if name in single:
                    found.setdefault(name, []).append((sid, g, can, max(lo, can), hi))
    more = ((cat or {}).get('rules') or {}).get('lineageCopies') or {}
    worn = [(lo, hi, sum(more.get(u, 0) for u in names)) for lo, hi, names in places.uniques(cat, plan)] if more and any(
        single[name] and len(rows) > 1 for name, rows in found.items()) else []
    out = []
    for name, rows in found.items():
        top = [1 + (sum(n for lo, hi, n in worn if lo <= pos <= hi) if single[name] else 0) for pos in range(last + 1)]
        runs = []                       # [с какого шага, по какой, строки камня]: стоит наверняка больше, чем можно
        for pos in range(last + 1):
            on = [r for r in rows if r[3] <= pos <= r[4]]
            if len({r[0] for r in on}) > top[pos]:
                if not runs or runs[-1][1] != pos - 1 or top[pos] != top[pos - 1]:
                    runs.append([pos, pos, []])
                runs[-1][1] = pos
                runs[-1][2] += [r for r in on if r not in runs[-1][2]]
        for lo, hi, on in runs:
            while lo and top[lo - 1] == top[lo] and len({r[0] for r in on if r[2] <= lo - 1 <= r[4]}) > top[lo]:
                lo -= 1
            where = _list(dict.fromkeys(str(skills[r[0]].get('title') or r[0]) for r in on))
            text = (tr('Такой камень поддержки у героя может быть только один, а по плану он стоит в умениях: %s') % where if top[lo] == 1
                    else tr('Таких камней поддержки у героя может быть не больше %d, а по плану они стоят в умениях: %s') % (top[lo], where))
            since = steps[lo].get('name') or steps[lo]['id']
            for sid, g, *_ in on:
                out.append({'kind': 'plan', 'level': 'bad', 'tab': 'gems', 'goal': g['id'], 'since': since, 'text': text,
                            'what': i18n.join(' → ', [str(g['title']), str(skills[sid].get('title') or sid)]),
                            'where': tr('с шага «%s»') % since if hi == last else _steps_words(steps, lo, hi)})
                if top[lo] == 1:
                    out[-1]['detail'] = tr('игра пишет: ваш персонаж уже использует такой камень поддержки')
    return out


def _steps_words(steps, lo, hi):
    """Шаги маршрута lo…hi (номера) — словами: «шаг «…»» или «шаги «…» — «…»»."""
    first, last = [steps[k].get('name') or steps[k]['id'] for k in (lo, hi)]
    return tr('шаг «%s»') % first if lo == hi else tr('шаги «%s» — «%s»') % (first, last)


def _stat_words(cat, g, names, lang):
    """Цель по стату — какой её называет замечание: имя стата и порог («запас здоровья от 100»). names — herostats._names."""
    # имя стата со строчной; свойство игры — строкой игры как есть (gamedata.with_stats)
    stat = (names.get(g['stat']) or [g['stat']])[0]
    label = stat if gamedata.is_prop(cat, g['stat']) else i18n.low(stat, lang)
    what = i18n.join(' ', [x for x in (label, g.get('title')) if x])
    if g.get('title') and gamedata.prop_one(cat, g['stat']):
        # цель по стату на свойстве игры с одним местом числа: значение — на месте числа («от 10% увеличение урона …»,
        # задание 2 stat-props), порог — своим ключом, знак — как у строки (П1, П2)
        what = i18n.StatValue(stat, gamedata.inline_title(g, g['title']), what, gamedata.prop_plus(cat, g['stat']))
    return what


def _goal_classes(cat, g, classes):
    """Классы, которые цель-предмет слота допускает: «любое» — классы её периода; названная база, семейство баз или
    группа игры («Скипетры (Sceptre)») — классы этих баз среди классов периода (gamedata.named_bases); название, какого
    игра не знает, — классы периода: о нём не судим."""
    if g.get('any'):
        return list(classes)
    out = []
    for b in gamedata.named_bases(cat, g.get('title'), classes)[1]:
        if b.get('class') and b['class'] not in out:
            out.append(b['class'])
    return out or list(classes)


def hand_findings(cat, plan, tree_lines=None, geo=None, lang='ru'):
    """Руки в плане — только то, чего в игре не надеть (проверка судит лишь невозможное; их решение 2026-12-02):
      - уникальный предмет, который держат только в другой руке («Эхо Каландры (Echo of Kalandra)» — «Можно держать только
        в правой руке»): никакая пара и никакой узел его туда не пустят — замечание своё, в пары он не идёт;
      - периоды основной и второй руки идут в одно время, а ни один класс второй руки не встаёт ни при одном классе
        основной — в эти шаги вторая рука не наденется вовсе: «Оружие [Самострелы] и Вторая рука [Щиты] вместе не
        надеть». Рука, о которой план в этом периоде молчит, — не ошибка: предмета в ней он не ждёт (slotwear.silent);
      - к шагу план ждёт в обеих руках предметы, которые вместе не надеть. Чего рука ждёт к шагу — цель-предмет её
        периода, чей срок наступил последним, или любая из следующих за ней по порядку замен (ladders.order):
        следующую можно надеть и раньше её срока — она сменит прежнюю. Замечание стоит у обеих целей.
    Классы периода — то, что в нём носят ПО ОЧЕРЕДИ, а не всё сразу: скипетр в основной руке, пока не пришёл жезл, а с
    жезлом — во второй; пара жезл + скипетр бывает — замечания нет (их вопрос 2026-12-02: «если этот же скипетр и
    ляжет в правую руку после нахождения жезла?»). Почему не надеть — словами правил рук (detail: «оружие двуручное»,
    «Скипетры парой не носят»). Исключения («Кровь гиганта», «Орудия власти») — из версий дерева и Восхождения этапов
    на этих шагах и от уникальных предметов, которые план в них носит (places.exceptions_at). Предмет, который без узла в
    эту руку не встаёт вовсе (жезл во второй, двуручный меч), в классы периода места не попал — судят его, а не всё, что
    игра туда пускает: «нужен узел «Колдовская стрельба (Arcane Archery)»»."""
    roles = plan.get('hands') or {}
    if not hands.table(cat).get('classes') or not roles.get(hands.MAIN) or not roles.get(hands.OFF):
        return []
    steps = plan.get('steps') or []
    if not steps:
        return []
    idx = slotwear.step_index(steps)
    goals = [g for g in plan.get('goals') or [] if isinstance(g, dict)]
    slot = {s['id']: s for s in plan.get('slots') or [] if isinstance(s, dict) and s.get('id')}
    main, off = roles[hands.MAIN], roles[hands.OFF]
    if main not in slot or off not in slot:
        return []
    nodes_of, given = hands.exception_nodes(cat, tree_lines), places.item_exceptions(cat, plan)
    node_words = hands.node_words(cat, geo, nodes_of, treeplan.face(geo, plan.get('hero')))
    order = sorted(idx, key=idx.get)
    word = lambda c: herostats.class_word(cat, c)        # noqa: E731
    sname = lambda sid: slot[sid].get('name') or sid    # noqa: E731
    hand_names = {hands.MAIN: sname(main), hands.OFF: sname(off)}
    ladder = ladders.order(goals, steps)
    made = {}

    def rules(lo, hi):
        # правила рук с исключениями, которые план даёт на шагах lo…hi
        on = frozenset(places.exceptions_at(plan, nodes_of, given, lo, hi))
        if on not in made:
            made[on] = hands.Rules(cat, roles, set(on), node_words)
        return made[on]

    def span(p):
        return (idx[p['from']] if p['from'] else 0), (idx[p['ends']] if p['ends'] else len(order) - 1)

    def where(lo, hi):
        return _steps_words([s for s in steps if isinstance(s, dict) and s.get('id')], lo, hi)

    def fits(rl, mains, offs):
        # бывает ли в игре хоть одна пара этих классов
        return any(rl.valid(cm, co) for cm in mains for co in offs)

    def why(rl, mains, offs):
        # почему пары нет — словами правил рук, без повторов
        out = []
        for cm in mains:
            for co in offs:
                w = hands.words(rl, rl.fit(hands.OFF, co, {hands.MAIN: cm}), co, hand_names)
                if w and w['why'] not in out:
                    out.append(w['why'])
        return i18n.join(', ', out)

    def text(mains, offs):
        return tr('%s [%s] и %s [%s] вместе не надеть') % (
            sname(main), i18n.join(', ', [word(c) for c in mains]), sname(off), i18n.join(', ', [word(c) for c in offs]))

    def judged(sid, p):
        # период p места sid с классами, по которым его судят: назвали его предметы то, чего место с узлами плана не берёт
        # (takes), — названное; иначе — как есть
        said = [c for g in goals if g.get('slot') == sid and (g.get('use') if g.get('use') in idx else None) == p['from']
                for c in (places.named(cat, g, every) or ((),))[0]]
        return dict(p, classes=list(dict.fromkeys(said))) if set(said) - set(slot[sid].get('takes') or said) else p

    def rungs(sid, p):
        # предметы периода p слота sid по порядку замен: [(номер шага срока или None, цель, её классы)]
        return [(idx.get(g.get('need')), g, _goal_classes(cat, g, p['classes'])) for g in ladder
                if g.get('slot') == sid and not g.get('part') and (g.get('use') if g.get('use') in idx else None) == p['from']]

    def wanted(rs, pos):
        # чего рука ждёт к шагу pos: (цель, чей срок наступил последним, классы её и следующих за ней) или None
        due = [k for k, r in enumerate(rs) if r[0] is not None and r[0] <= pos]
        if not due:
            return None
        cl = []
        for r in rs[due[-1]:]:
            cl += [c for c in r[2] if c not in cl]
        return rs[due[-1]][1], cl

    def what(sid, g):
        # цель — с названием слота: «любое» само не скажет, о какой руке речь, а «Скипетры (Sceptre)» бывают в обеих
        return i18n.join(': ', [sname(sid), str(g.get('title') or g['id'])])

    out, every = [], list(hands.table(cat)['classes'])
    for g in [g for g in goals if g.get('slot') == off and not g.get('part') and not g.get('stat')]:
        own = next((e for e in hands.saying(cat, 'only', places.rules_of(cat, g)) if e['only'] != hands.OFF), None)
        if own:
            goals.remove(g)
            out.append({'kind': 'hands', 'level': 'bad', 'tab': 'items', 'goal': g['id'], 'what': what(off, g),
                        'text': tr('%s во вторую руку не надеть') % str(g['title']),
                        'detail': itemstats.game_line(cat, own['stats'][0], [], lang) or ''})
    for a in [judged(main, p) for p in slotwear.periods(slot[main], goals, idx)]:
        for b in [judged(off, p) for p in slotwear.periods(slot[off], goals, idx)]:
            (sa, ea), (sb, eb) = span(a), span(b)
            lo, hi = max(sa, sb), min(ea, eb)
            if lo > hi or not a['classes'] or not b['classes']:
                continue
            if slotwear.silent(slot[main], goals, idx, a['from']) or slotwear.silent(slot[off], goals, idx, b['from']):
                continue
            rl = rules(lo, hi)
            if not fits(rl, a['classes'], b['classes']):
                out.append({'kind': 'hands', 'level': 'bad', 'tab': 'items', 'where': where(lo, hi),
                            'text': text(a['classes'], b['classes']), 'detail': why(rl, a['classes'], b['classes'])})
                continue
            ra, rb = rungs(main, a), rungs(off, b)
            runs = []       # подряд идущие шаги, к которым план ждёт одну и ту же пару целей, а её не надеть
            for pos in range(lo, hi + 1):
                wa, wb = wanted(ra, pos), wanted(rb, pos)
                if not wa or not wb:
                    continue
                rp = rules(pos, pos)
                if fits(rp, wa[1], wb[1]):
                    continue
                key = (wa[0]['id'], wb[0]['id'])
                if runs and runs[-1]['key'] == key and runs[-1]['hi'] == pos - 1:
                    runs[-1]['hi'] = pos
                else:
                    runs.append({'key': key, 'lo': pos, 'hi': pos, 'goals': (wa[0], wb[0]), 'classes': (wa[1], wb[1]), 'rules': rp})
            for r in runs:
                (ga, gb), (ca, cb) = r['goals'], r['classes']
                base = {'kind': 'hands', 'level': 'bad', 'tab': 'items', 'where': where(r['lo'], r['hi']),
                        'text': text(ca, cb), 'detail': why(r['rules'], ca, cb)}
                out.append(dict(base, goal=ga['id'], what=what(main, ga)))
                out.append(dict(base, goal=gb['id'], what=what(off, gb)))
    return out


def node_closings(cat, plan, tree_lines, geo):
    """Места, которые по плану закрывает узел дерева или восхождения (правило closes таблицы рук: «Оазис (Oasis)» — «Вы не можете
    использовать обереги») или где с ним носят предмет только одной редкости (rarity: «Можно использовать только обычный
    нательный доспех»): [{slot, rule — id правила, lo, hi — номера шагов, где узел точно взят (attrneed.rule_nodes), may — с
    какого шага он уже в деревьях этапов, only — единственная редкость или None, text, detail}]. Предмет плана, который за вещь в
    закрытом месте даёт своё (opens), может быть надет — место открыто."""
    rules = [e for e in hands.table(cat).get('exceptions') or () if e.get('closes') or e.get('rarity')]
    nodes_of = hands.exception_nodes(cat, tree_lines) if rules else {}
    rules = [e for e in rules if nodes_of.get(e['id'])]
    if not rules:
        return []
    taken = attrneed.rule_nodes(plan, lambda ids: {e['id']: nid for e in rules for nid in ids if nid in nodes_of[e['id']]})
    opens = {e['id']: e['opens'] for e in hands.saying(cat, 'opens')}
    held, out = places.item_exceptions(cat, plan) if opens else [], []
    for e in rules:
        on = [sure.get(e['id']) if not any(lo <= pos <= hi and e.get('closes') in {opens.get(x) for x in ids} for lo, hi, ids in held) else None
              for pos, (sure, _maybe) in enumerate(taken)]
        for lo in [pos for pos, nid in enumerate(on) if nid and not (pos and on[pos - 1])]:
            hi = next((pos for pos in range(lo, len(on)) if not on[pos]), len(on)) - 1
            may = next((pos + 1 for pos in range(lo, -1, -1) if e['id'] not in taken[pos][1]), 0)
            name = hands.node_words(cat, geo, {e['id']: [on[lo]]}, treeplan.face(geo, plan.get('hero')))[e['id']]
            row, line = {'rule': e['id'], 'lo': lo, 'hi': hi, 'may': may}, hands.node_line(e, on[lo])
            for p, cls in places.ONE.items():
                if cls == e.get('closes'):
                    out.append(dict(row, slot=p, only=None, text=tr('место закрывает «%s»') % name, detail=line))
                elif cls in (e.get('rarity') or {}):
                    out.append(dict(row, slot=p, only=e['rarity'][cls], text=line, detail=name))
    return out


def closed_findings(cat, plan, lang='ru', tree_lines=None, geo=None, zones=None):
    """Место, которое закрывает уникальный предмет плана (places.closings: «Несущий дождь (The Bringer of Rain)» — «Невозможно
    использовать нагрудную броню», «Воровская мука (Thief's Torment)» — «Невозможно использовать другие кольца») или взятый
    узел (node_closings): план ждёт в нём предмет или стат к шагу, на котором оно закрыто, или закрыт весь период, в котором они
    стоят. Предмет, который до этого шага уже носили, — не ошибка: его период просто кончается (places.shut). Замечание стоит у
    обеих целей, причина — строкой игры. Узел, с которым носят только обычный предмет, мешает лишь целям, которых обычный не
    выполнит (craftplan.rarity_meets). Место он не закрывает — последний предмет периода (ladders.order) носят до его конца, и
    судят его по концу периода. Так же судят цель без срока, когда узел стоит в деревьях всего её периода."""
    steps = [s for s in plan.get('steps') or () if isinstance(s, dict) and s.get('id')]
    goals = [g for g in plan.get('goals') or () if isinstance(g, dict) and g.get('id')]
    slot = {s['id']: s for s in plan.get('slots') or () if isinstance(s, dict) and s.get('id')}
    idx = slotwear.step_index(steps)
    sname = lambda sid: (slot.get(sid) or {}).get('name') or sid        # noqa: E731
    names = herostats._names(cat, lang)
    out, seen, by_node = [], set(), node_closings(cat, plan, tree_lines, geo)
    rung = lambda g: (g.get('slot'), idx.get(g.get('use'), 0), g.get('part'))        # noqa: E731
    last = {rung(g): g['id'] for g in ladders.order(goals, steps)} if by_node else {}
    reach = step_reach(cat, steps, zones) if by_node else []
    for r in places.closings(cat, plan) + by_node:
        mine = [g for g in goals if g.get('slot') == r['slot']]
        starts = {idx.get(g.get('use'), 0) for g in mine}
        for g in mine:
            lo = idx.get(g.get('use'), 0)
            hi = min((n for n in starts if n > lo), default=len(steps)) - 1
            due = idx.get(g.get('need'))
            by = r.get('goal')      # цель, чей предмет закрыл место; у узла её нет
            ends = not by and r['lo'] <= hi <= r['hi'] and (not r['only'] or last[rung(g)] == g['id']) and (
                due is None and r['may'] <= lo or r['only'] and not g.get('part') and not g.get('stat'))
            if not (due is not None and r['lo'] <= due <= r['hi']) and not r['lo'] <= lo <= hi <= r['hi'] and not ends:
                continue
            pair = frozenset((g['id'], by['id'] if by else r['rule']))
            if pair in seen:        # два таких кольца закрывают друг друга — замечание одно
                continue
            if not by and r['only']:
                pos = hi if due is None else due
                top, sure = reach[pos]
                if craftplan.rarity_meets(cat, herostats.at_step(cat, plan, pos), g, r['only'],
                                          top + core.DROP_ABOVE if sure and core.is_int(top) else None):
                    continue
            seen.add(pair)
            where = _steps_words(steps, max(r['lo'], lo, lo if due is None else min(due, hi)), min(r['hi'], hi))
            if not by:
                said = _stat_words(cat, g, names, lang) if g.get('stat') else str(g.get('title') or g['id'])
                out.append({'kind': 'hands', 'level': 'bad', 'tab': 'items', 'goal': g['id'], 'what': i18n.join(': ', [sname(g['slot']), said]),
                            'where': where, 'text': r['text'], 'detail': r['detail']})
                continue
            base = {'kind': 'hands', 'level': 'bad', 'tab': 'items', 'where': where,
                    'text': tr('%s [%s] и %s [%s] вместе не надеть') % (
                        sname(r['by']), str(r['goal']['title']), sname(r['slot']), herostats.class_word(cat, places.ONE[r['slot']])),
                    'detail': itemstats.game_line(cat, r['stat'], [], lang) or ''}
            for x in (by, g):
                said = _stat_words(cat, x, names, lang) if x.get('stat') else str(x.get('title') or x['id'])
                out.append(dict(base, goal=x['id'], what=i18n.join(': ', [sname(x['slot']), said])))
    return out


def flask_findings(cat, plan):
    """Флаконы и обереги (работа «Флаконы и обереги», задание 2) — только то, чего в игре не сделать:
      - оберегов, которых план ждёт к шагу (цели «Оберегов» периода, что в ходу, со сроком не позже шага), больше, чем
        ячеек может быть по плану на этом шаге (flaskplaces.plan_cells): замечание — у оберегов, которые не влезают
        (последние по сроку и порядку плана), остальные цели периода — кнопками той же строки «Проверки» (chip);
      - у места флакона названа база другого класса (в место «Флакон жизни» игра пускает только флаконы жизни), а предмета,
        который это разрешает («Врата на талии (Waistgate)»), на шагах, к которым флакон нужен, по плану нет."""
    steps = [s for s in plan.get('steps') or () if isinstance(s, dict) and s.get('id')]
    if not cat or not steps:
        return []
    idx = {s['id']: i for i, s in enumerate(steps)}
    slot = {s['id']: s for s in plan.get('slots') or [] if isinstance(s, dict) and s.get('id')}
    sname = lambda sid: (slot.get(sid) or {}).get('name') or sid        # noqa: E731
    out = []
    order = {g.get('id'): k for k, g in enumerate(plan.get('goals') or ()) if isinstance(g, dict)}
    for start, gs in flaskplaces.periods(plan, idx):
        nxt = [a for a, _g in flaskplaces.periods(plan, idx) if a > start]
        end = (min(nxt) - 1) if nxt else len(steps) - 1
        for pos in range(max(start, 0), end + 1):
            want = sorted((g for g in gs if idx.get(g.get('need'), -1) <= pos and g.get('need') in idx),
                          key=lambda g: (idx[g['need']], order.get(g['id'], 0)))
            n, rows = flaskplaces.plan_cells(cat, plan, pos, idx)
            if len(want) <= n:
                continue
            words = []
            for r in rows:
                if r['what'] == 'belt':
                    words.append(tr('пояс — до %d') % r['n'])
                elif r['what'] == 'unique':
                    # уникальный с ячейками (пояс «Волшебная кровь», доспех «Прагматизм») — своим верхом
                    words.append(tr('%s — до %d') % (r.get('title') or r.get('goal'), r['n']))
                elif r['what'] == 'reward':
                    words.append('%s — %d' % (r.get('title') or r.get('goal'), r['n']))
                elif r['what'] == 'node':
                    words.append('%s — %d' % (i18n.NodeName(r['name'], r['node'], r['name']), r['n']))
                else:
                    words.append('%s — %d' % (sname(r.get('slot')), r['n']))
            base = {'kind': 'flasks', 'level': 'bad', 'tab': 'items',
                    'text': tr('%d %s вместе не надеть: ячеек по плану — %d') % (len(want), i18n.plural(len(want), 'оберег|оберега|оберегов'), n),
                    'where': tr('шаг «%s»') % (steps[pos].get('name') or steps[pos]['id']),
                    'detail': tr('ячейки: %s') % i18n.join(', ', words)}
            for k, g in enumerate(want):
                rec = dict(base, goal=g['id'], what=i18n.join(': ', [sname(flaskplaces.CHARMS), str(g.get('title') or g['id'])]))
                if k < n:
                    rec['chip'] = True      # влезает: в «Проверке» — кнопкой строки, под самой целью замечания нет
                out.append(rec)
            break
    named = [g for g in plan.get('goals') or () if isinstance(g, dict) and g.get('slot') in flaskplaces.IDS
             and not g.get('part') and not g.get('stat') and not g.get('any') and isinstance(g.get('title'), str) and g['title']]
    # шаги, на которых по плану надет предмет, что пускает классы флаконов в места друг друга: (первый, последний, классы)
    mixed = [(lo, hi, set(e['mixes'])) for lo, hi, ids in places.item_exceptions(cat, plan)
             for e in hands.saying(cat, 'mixes', ids)]
    for g in named:
        cls = flaskplaces.CLASS[g['slot']]
        spec = gamedata.group_spec(cat, g['title'])
        said = {spec.split(' ')[0]} if spec else {b.get('class') for b in gamedata.named_bases(cat, g['title'])[1]}
        if not said or cls in said:
            continue
        rec = {'kind': 'flasks', 'level': 'bad', 'tab': 'items', 'goal': g['id'],
               'what': i18n.join(': ', [sname(g['slot']), g['title']]),
               'text': tr('В «%s» игра пускает только: %s') % (sname(g['slot']), herostats.class_word(cat, cls))}
        there = {k for lo, hi, both in mixed if cls in both and said & both for k in range(lo, hi + 1)}
        if there:
            # предмет в плане есть: флакону мало его шагов от своего срока до следующего периода места; без срока — ни одного
            lo = idx.get(g.get('use'), 0)
            hi = min((idx[x['use']] for x in named if x['slot'] == g['slot'] and idx.get(x.get('use'), 0) > lo), default=len(steps)) - 1
            due = idx.get(g.get('need'))
            short = [k for k in range(lo if due is None else max(lo, due), hi + 1) if k not in there]
            if not short or (due is None and len(short) <= hi - lo):
                continue
            rec['where'] = _steps_words(steps, short[0], next(k for k in short if k + 1 not in short))
        out.append(rec)
    return out


def coin_findings(cat, plan, zones=None):
    """Монеты Просперо (работа «Монеты Просперо») — только то, чего в игре не сделать, и одно к сведению:
      - монет, которых план ждёт к шагу (цели «Монет» периода, что в ходу, со сроком не позже шага), больше, чем ячеек
        (правило каталога: 2) — замечание у тех, что не влезают, остальные — кнопками той же строки (chip);
      - монета нужна раньше, чем план берёт узел «Клинок Просперо» (или план узла не берёт вовсе): без узла монету не
        надеть и не получить (poe2db; узел — правило каталога coinCells);
      - у цели-монеты нет суффикса из данных игры (название набрано, а не выбрано: «Монеты с таким названием в данных игры
        нет»);
      - к сведению: суффикс бывает только на монете с уровня предмета N (таблица свойств игры: SpawnLevel_Override), а
        боссы с монетой на маршруте до шага цели ниже уровнем — монета из кампании такой не будет (zones — уровни зон,
        какими их видели забеги; нет — уровни зон из данных игры)."""
    steps = [s for s in plan.get('steps') or () if isinstance(s, dict) and s.get('id')]
    if not cat or not steps or not any(coins.is_goal(g) for g in plan.get('goals') or ()):
        return []
    idx = {s['id']: i for i, s in enumerate(steps)}
    slot = {s['id']: s for s in plan.get('slots') or [] if isinstance(s, dict) and s.get('id')}
    place = (slot.get(coins.ID) or {}).get('name') or coins.NAME
    what = lambda g: i18n.join(': ', [place, str(g.get('title') or g['id'])])     # noqa: E731
    sname = lambda pos: steps[pos].get('name') or steps[pos]['id']                  # noqa: E731
    rule = coins.rule(cat)
    out = []
    order = {g.get('id'): k for k, g in enumerate(plan.get('goals') or ()) if isinstance(g, dict)}
    pers = coins.periods(plan, idx)
    for start, gs in pers:
        nxt = [a for a, _g in pers if a > start]
        end = (min(nxt) - 1) if nxt else len(steps) - 1
        for pos in range(max(start, 0), end + 1):
            want = sorted((g for g in gs if g.get('need') in idx and idx[g['need']] <= pos),
                          key=lambda g: (idx[g['need']], order.get(g['id'], 0)))
            n = rule['cells']
            if len(want) <= n:
                continue
            base = {'kind': 'coins', 'level': 'bad', 'tab': 'items',
                    'text': tr('%d %s вместе не надеть: ячеек %d') % (len(want), i18n.plural(len(want), 'монета|монеты|монет'), n),
                    'where': tr('шаг «%s»') % sname(pos)}
            for k, g in enumerate(want):
                rec = dict(base, goal=g['id'], what=what(g))
                if k < n:
                    rec['chip'] = True
                out.append(rec)
            break
    opened = coins.open_at(plan, cat)
    node_en = rule.get('name') or rule['node']
    node_ru = ((gamedata.names_pack(cat, 'ru') or {}).get('nodes') or {}).get(rule['node']) or node_en
    node = i18n.NodeName(node_ru, rule['node'], node_en)
    # с какого уровня зоны боссы маршрута с монетой: уровень зоны шага — что видели забеги, иначе из данных игры
    bosses = {b.get('id') for b in ((cat.get('coins') or {}).get('bosses') or ()) if isinstance(b, dict)}
    areas = cat.get('areas') or {}
    for g in plan.get('goals') or ():
        if not coins.is_goal(g) or g.get('any'):
            continue
        at = idx.get(g.get('need'), idx.get(g.get('use')))
        if at is not None and (opened is None or at < opened):
            out.append({'kind': 'coins', 'level': 'bad', 'tab': 'items', 'goal': g['id'], 'what': what(g),
                        'text': (tr('Монету раньше узла «%s» не надеть: план берёт его на шаге «%s»') % (node, sname(opened))
                                 if opened is not None else tr('Монету не надеть: план не берёт узел «%s»') % node),
                        'where': tr('цель к шагу «%s»') % sname(at)})
        if not coins.goal_family(cat, g.get('fam')):
            out.append({'kind': 'coins', 'level': 'bad', 'tab': 'items', 'goal': g['id'], 'what': what(g),
                        'text': tr('Монеты с таким названием в данных игры нет — выберите её из списка')})
            continue
        lv = coins.level(cat, g['fam'])
        if lv and lv > 1 and at is not None:
            top = 0
            for s in steps[:at + 1]:
                code = s.get('zone')
                rec = areas.get(code) or {}
                if bosses & set(rec.get('bosses') or ()):
                    top = max(top, (zones or {}).get(code) or rec.get('level') or 0)
            if top < lv:
                out.append({'kind': 'coins', 'level': 'note', 'tab': 'items', 'goal': g['id'], 'what': what(g),
                            'text': tr('Такая монета бывает только с уровня предмета %d: у боссов с монетой до шага «%s» уровень ниже') % (lv, sname(at)),
                            'where': tr('по таблице свойств игры')})
    return out


def jewel_findings(cat, plan, atlas=None):
    """Самоцветы, которые план назвал в гнёздах (jewels.is_goal), — только то, чего в игре не сделать:
      - гнезда нет в дереве: ни одна версия плана его не берёт, или берёт позже, чем самоцвет ждут;
      - уникальный самоцвет в «зловещем» гнезде: игра его туда не пускает (jewels.fits);
      - самоцвет, какой у героя бывает один («Максимум: 1»), назван и в другом гнезде;
      - самоцвета с таким названием в игре нет;
      - эмоция, которой его намазывают, на такой самоцвет не ложится или падает только с узлом атласа, которого план не берёт (atlas — данные атласа:
        названия узлов)."""
    steps = [s for s in plan.get('steps') or () if isinstance(s, dict) and s.get('id')]
    goals = [g for g in plan.get('goals') or () if jewels.is_goal(g)]
    if not cat or not goals:
        return []
    idx, nums = slotwear.step_index(steps), jewels.numbers(plan)
    since = {}                          # гнездо -> (номер шага, этап), с которых дерево плана его берёт
    for st, version in jewels.stage_versions(plan):
        for nid in jewels.version_sockets(version):
            since.setdefault(nid, (idx.get(st.get('from'), 0), st))
    out, held = [], {}
    mine = {n.get('id') if isinstance(n, dict) else n for ph in (plan.get('atlas') or {}).get('phases') or () for n in ph.get('nodes') or ()}
    for g in goals:
        node, at = g['place'], idx.get(g.get('need'))
        place = tr('Гнездо %d') % nums[node] if node in nums else jewels.class_word(cat)
        rec = {'kind': 'jewels', 'level': 'bad', 'tab': 'items', 'goal': g['id'], 'what': i18n.join(': ', [place, str(g.get('title') or g['id'])])}
        if node not in since:
            out.append(dict(rec, text=tr('Гнезда этого самоцвета дерево плана не берёт — вставить его некуда')))
        elif at is not None and at < since[node][0]:
            out.append(dict(rec, text=tr('К этому шагу гнезда ещё нет: дерево плана берёт его с этапа «%s»') % (since[node][1].get('name') or since[node][1]['id']),
                            where=tr('цель к шагу «%s»') % (steps[at].get('name') or steps[at]['id'])))
        if g.get('unique') and not jewels.fits({'rarity': 'unique'}, node):
            out.append(dict(rec, text=tr('Уникальный самоцвет в это гнездо не вставить')))
        if g.get('lone'):
            first = held.setdefault(g['unique'], g)
            if first is not g and first['place'] != node:
                out.append(dict(rec, text=tr('Такой самоцвет у героя может быть только один')))
        if not (g.get('any') or g.get('unique') or g.get('baseNames') or g.get('family') or g.get('spec')):
            out.append(dict(rec, text=tr('Самоцвета с таким названием в данных игры нет — выберите его из списка')))
        if g.get('emotion') and not g.get('oil'):
            out.append(dict(rec, text=tr('Такой эмоцией этот самоцвет не намазать — выберите её из списка')))
        lacks = [n for n, names in ((((cat.get('craft') or {}).get('rules') or {}).get('dropAtlas')) or {}).items() if g.get('oil') and g['emotion'] in names and n not in mine]
        if lacks:
            names = [i18n.NodeName((atlas.get('name') or {}).get(n) or (atlas.get('en') or {}).get(n) or n, n, (atlas.get('en') or {}).get(n) or n) for n in lacks] if atlas else []
            out.append(dict(rec, text=(tr('Эмоция падает только с узлом атласа «%s» — план его не берёт') if len(lacks) == 1
                                       else tr('Эмоция падает только с узлами атласа: %s — план их не берёт')) % i18n.join(', ', names or lacks)))
    return out


def run(cat, plan, tree_lines, geo, problems=(), lang='ru', zones=None, atlas=None, values=None, asc=None):
    """Все замечания к плану списком — в порядке: план, выбор, герой, дерево, атрибуты, игра, данные. problems — то,
    что сказала сборка плана (core.norm_plan и остальные): строки. zones — уровни зон, какими их видели забеги
    (step_reach): код зоны -> уровень. atlas — данные атласа (treeplan.load_geo): по ним видно узлы с выбором. values —
    числа узлов дерева (treevalues.json): по ним видно узлы, что меняют бонусы надетых предметов (attrneed.hero_at). asc — лес
    восхождений (treeplan.load_geo): по нему видно узлы восхождения с условием."""
    names = (((cat or {}).get('lang') or {}).get(lang) or {}).get('heroClasses') or {}
    out = [{'kind': 'plan', 'level': 'bad', 'text': p} for p in problems]
    # награда с выбором, у которой автор ещё не назвал вариант: выбор за него никто не делает — это несделанное
    steps = {s['id']: s.get('name') or s['id'] for s in plan.get('steps') or []}
    for g in plan.get('goals') or []:
        if g.get('unpicked'):
            out.append({'kind': 'choice', 'level': 'bad', 'tab': 'route', 'goal': g['id'],
                        'what': str(g.get('title') or g['id']).rsplit(': ', 1)[0], 'text': tr('У награды с выбором не назван вариант'),
                        'where': tr('шаг «%s»') % steps.get(g.get('need'), g.get('need'))})
    out += stage_findings(plan)
    out += seek_findings(cat, plan, lang)
    out += spirit_findings(cat, plan)
    out += route_findings(plan)
    out += hero_findings(plan, geo, names)
    out += tree_findings(plan, tree_lines, geo, atlas, cat, names)
    short, unknown = attrneed.check(cat, plan, tree_lines, geo, lang, values)
    by_id = {g['id']: g for g in plan.get('goals') or [] if isinstance(g, dict) and g.get('id')}
    for f in short:
        f['level'] = 'bad'
        f['where'] = (tr('с этапа «%s»') % f['later'] if f.get('later') else tr('с шага «%s»') % f['since'] if f.get('since')
                      else _step_words(by_id.get(f['goal']), f['stepName']))
    out += short
    out += hand_findings(cat, plan, tree_lines, geo, lang)
    out += closed_findings(cat, plan, lang, tree_lines, geo, zones)
    out += flask_findings(cat, plan)
    out += coin_findings(cat, plan, zones)
    out += jewel_findings(cat, plan, atlas)
    out += item_skill_findings(cat, plan)
    out += ban_findings(cat, plan)
    out += ascendancy_findings(cat, plan, asc)
    out += game_findings(cat, plan, zones)
    out += ascension_findings(cat, plan, zones)
    out += stat_findings(cat, plan, lang, zones)
    out += name_findings(cat, plan)
    out += support_findings(cat, plan)
    out += copy_findings(cat, plan)
    if unknown:
        out.append({'kind': 'data', 'level': 'note', 'tab': 'gems',
                    'text': tr('Нет данных о требованиях камней: %s — их атрибуты не проверены') % _list(u['what'] for u in unknown)})
    return out
