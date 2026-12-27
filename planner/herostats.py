# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Инвентарь на статах: что надето, что это даёт герою суммой и чем вещь из буфера лучше надетой.

Вещи подбирают под итоговые статы героя, а не под аффиксы: сопротивление холоду с суффикса, с руны и
со встроенного свойства кольца — одно и то же сопротивление. Поэтому всё считается по паспортам вещей
(itemstats): сколько каждого стата даёт надетая вещь, сколько — новая, и что от этого станет с героем.

Какие статы билду нужны и что важнее, говорит автор: список статов этапа (buildstage) — одна последовательность
в трёх группах. «Решают по порядку» — первая заметная разница решает, сверху вниз; «складываются» — в общий счёт;
«если остальное равно» — решает, только когда выше всё равно. У слота на этапе может быть свой список — он заменяет
общий для этого слота (slot_list: действующий список слота на шаге — одна функция для всех). Программа стат только
понижает, поднять не может:

  * с порогом или пределом — часть до него считается в своей группе, излишек сверх — в «если остальное равно». Порог —
    у сопротивлений (75% и прибавки к нему); предел — «сколько нужно» на шаге (limits.py): дух — сколько занимают
    умения шага, атрибуты — сколько требуют вещи и камни шага. Предел не известен — стат считается как обычно;
  * стат, который отменит узел версии дерева этапа («Иммунитет к хаосу» — здоровье), — в «если остальное равно»,
    пока герой узел не взял; взял — стат не в счёт;
  * свойство без числа («Физический урон от ударов удачлив») у героя есть или его нет: второй предмет с ним — монета в
    другой ячейке, второе кольцо — ничего не прибавляет, а потеря — только когда уходит последний (one_is_enough).

Редкость (стат сами несут не больше трёх слотов билда — скорость на сапогах, уровень умений приспешников на шлеме,
амулете и скипетре) считается по данным игры, но только как подсказка автору: в какой группе стат, решает он.
Прежний вид списка (до 2026-11-30, без групп) программа переводит сама (upgrade_stages): что тогда было редким,
встаёт в «решают по порядку». Сравнение с планом прежнего вида, без действующих списков слотов, идёт как раньше:
редкий стат решает первым, остальные складываются, сверх порога — ничего.

Мера разницы — доля лучшего аффикса этого стата, какой сейчас бывает на таком слоте (на вещи уровня
самой дальней зоны забега). Номера тиров тут ни при чём: у разных аффиксов разное число ступеней
и открываются они на разных уровнях предмета, поэтому сравнивается число на вещи с лучшим числом,
какое сейчас вообще может выпасть. У стата, который вещь несёт своим свойством (броня доспеха, дух
скипетра), мера — доля этого стата у героя со всех вещей. Обычные статы складываются в общий счёт;
разница меньше одной восьмой аффикса (TIE) разницей не считается.

Вещи разной редкости (белая, синяя, жёлтая) — защита базы попроще не перевешивает вложенного в вещь побогаче:
броня, уклонение и энергощит базы — то, за что её берут под крафт. Если при одной защите баз вещь побогаче
заметно лучше, ответ её; у белой рядом сказано «как база — лучше» (compare: even, basis).

Что герой получает не с вещей, известно пока частично: штраф сопротивлений стихиям за пройденные акты
и награды маршрута (поле gives цели). Дерево и остальное — отдельный шаг.

Надетое программа помнит сама: «надеть» сохраняет вещь целиком в файле забега.
"""
import math
import re

import basepick
import buildstage
import coins
import flaskplaces
import gamedata
import hands
import heromodel
import i18n
import itemcopy
import itemstats
import jewels
import limits as limits_mod
import slotstats
import slotwear
import weapondmg
from i18n import tr

SCARCE_MAX = 3      # стат, который наверняка несут не больше стольких слотов билда, — редкий
TIE = 0.12          # разница меньше одной восьмой лучшего аффикса — не разница
# смешанный обмен (в сумме «складываются» и выигрыш, и потеря): «лучше» — только при выигрыше не меньше MIXED × потеря,
# иначе «так же» — обычное равенство, его решают прежние правила («если остальное равно», база по плану); «хуже» — как
# было. 1,35 — число автора (задание 24, часть В, 04.12: его кольца «почти так на так» — аметист 1,26, рубин 1,12 —
# больше не «лучше»); 1 — правило выключено: при счёте от TIE выигрыш и так больше потери. Такое «так же» решает база по
# плану при ЛЮБОМ счёте (граница NEAR — «почти равны» по счёту, а узкий обмен правило уже объявило равенством; с ней слабый
# предмет выходил «лучше» по базе, а сильный — «так же»: пороги «Поиска», что ищутся по возрастанию числа, на такой мерке
# не стоят)
MIXED = 1.35
ARM_NOTED = 5       # урон оружия другой на столько процентов — уже разница, как бы велик ни был его лучший аффикс
NEAR = 0.25         # вещи «почти равны»: счёт меньше четверти лучшего аффикса — тогда решает база по плану
AFFIXES = {'rare': 6, 'magic': 2}      # сколько аффиксов вмещает вещь (префиксы и суффиксы вместе)
# Сколько в вещь вложено сверх базы — по её редкости: у белой аффиксов нет, у синей один-два, у жёлтой до шести.
# Уникальной здесь нет: её свойства — не вложение, а сама вещь.
INVESTED = {'normal': 0, 'magic': 1, 'rare': 2}

RE_ACT = re.compile(r'^G(\d+)_')
RE_INTERLUDE = re.compile(r'^P\d+_')


def worn_key(slot, line=None):
    """Имя места в памяти надетого: «слот/». Слот помнит один предмет — тот, что на герое надет; периоды слота (line
    — шаг, с которого в нём что-то носят по плану) места не меняют: рюкзака нет. Записи прежнего вида («слот/шаг»)
    читает slotwear.settle."""
    return '%s/' % slot


def signature(item):
    """По чему узнать ту же самую вещь: имя, база, уровень и все её строки; строка дарованного умения — тем, какое умение
    она даёт, без уровня и приписки предела (itemcopy.same_lines: правило то же, что у itemcopy.same_item — задание 8)."""
    return [item.get('name'), item.get('base'), item.get('ilvl'),
            [list(m.get('lines') or ()) for m in item.get('mods') or []],
            itemcopy.same_lines(item)]


def res_penalty(events):
    """Штраф к сопротивлениям стихиям по самому дальнему месту забега, числом процентов (хаоса не
    касается). Акт 2 — 10, акт 3 — 20, акт 4 — 30; в интерлюдиях по уровню зоны: 54–59 — 40, 60–64 — 50;
    с 65-го и на картах — 60. Игра считает штраф по зоне, где герой стоит; вещи подбирают под самое
    дальнее место, поэтому берётся оно."""
    act, inter, maps = 1, 0, False
    for e in events or []:
        if e.get('type') != 'zone':
            continue
        code = e.get('code') or ''
        m = RE_ACT.match(code)
        if m:
            act = max(act, int(m.group(1)))
        elif RE_INTERLUDE.match(code):
            inter = max(inter, e.get('level') or 1)
        elif gamedata.is_endgame(code):
            maps = True
    if maps or inter >= 65:
        return 60
    if inter >= 60:
        return 50
    if inter >= 54:
        return 40
    if inter:
        return 30
    return min(30, 10 * (act - 1))


def rest(cat, gained, events):
    """Что герой получает не с вещей — то, что уже умеем считать: награды маршрута (gained — стат ->
    сумма по сделанным целям с полем gives, её считает core.derive: награду отмечает лог) и штраф актов
    у статов с пометкой act_penalty. Возвращает {стат: число}."""
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    out = {sid: v for sid, v in (gained or {}).items()
           if sid in table and isinstance(v, (int, float)) and not isinstance(v, bool)}
    pen = res_penalty(events)
    for sid, s in table.items():
        if s.get('act_penalty') and pen:
            out[sid] = out.get(sid, 0) - pen
    return out


def gear(cat, worn):
    """Статы каждой запомненной вещи: место -> {стат: число}. По ним сами отмечаются цели по стату
    (core.derive). Без каталога паспорта нет — тогда такие цели отмечают рукой."""
    out = {}
    for key, entry in (worn or {}).items():
        p = itemstats.passport(cat, entry.get('item'))
        if p is not None:
            out[key] = p['stats']
    return out


# --- билд на шаге маршрута: этап -----------------------------------------------------------------------
# Что ценно на вещи, меняется по ходу забега вместе с направлением билда: до вознесения — урон оружия,
# после — приспешники; кампанию идут на броне, на картах переходят на энергощит, и броня с силой уже
# ни к чему. Всё это — параметры этапа билда (buildstage): статы по важности, база защиты (род баз, как
# кнопки «Armour / AR/EV / Evasion / EV/ES / Energy Shield / AR/ES» в фильтре) и атрибуты. Этап называет
# только то, что меняет; остальное действует как на прежнем. Из названного выводится само:
#   * статы защиты — то, что базы этого рода несут своим свойством (данные игры);
#   * стат, который дерево этапа обнуляет (здоровье при «Иммунитете к хаосу»), из счёта уходит —
#     правило в таблице статов каталога (void), узлы — из версии дерева, действующей на шаге.
# Атрибуты из базы НЕ выводятся: сила при броне — случай одного билда, у другого она нужна ради урона
# или не нужна вовсе. Их этап называет сам (attrs) — любые из тех, что в игре есть.

def stage(plan, pos):
    """Этап билда на шаге маршрута pos (номер шага; None — забег ещё не начат) со всем, что на нём
    действует, — см. buildstage.effective. None — этапов у билда нет."""
    return buildstage.at(plan, pos)


def _kind_share(cat, kind, field):
    """Что есть почти у всех баз рода в поле field (props — свои свойства, req — требования). Порог —
    девять баз из десяти: в данных игры попадаются одиночные странные базы (силовая с уклонением вместо
    брони)."""
    count, total = {}, 0
    for b in ((cat or {}).get('bases') or {}).values():
        if kind in (b.get('tags') or ()) and b.get('props'):
            total += 1
            for p in b.get(field) or ():
                count[p] = count.get(p, 0) + 1
    return {p for p, n in count.items() if n * 10 >= total * 9}


def defence_stats(cat, kind):
    """Статы, которыми держит удар база такого рода, — то, что её базы несут своим свойством: силовые —
    броню, на интеллект — энергощит, смешанные — и то и другое. В порядке каталога."""
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    props = _kind_share(cat, kind, 'props')
    order = ((cat or {}).get('stats') or {}).get('order') or list(table)
    return [sid for sid in order if sid in table and table[sid].get('prop') in props]


def kind_attrs(cat, kind):
    """Атрибуты, которых требуют базы такого рода: без них такую вещь не надеть (силовые — сила, на
    интеллект — интеллект, смешанные — оба). В порядке каталога. В счёт сами они не идут — по ним
    роды баз стоят в привычном порядке и подписаны (buildplan.kinds)."""
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    need = _kind_share(cat, kind, 'req')
    order = ((cat or {}).get('stats') or {}).get('order') or list(table)
    return [sid for sid in order if sid in table and sid in need]


def attributes(cat):
    """Атрибуты героя, какие есть в игре, — статы, которых базы требуют, чтобы их надеть (сила,
    ловкость, интеллект). Из данных игры, в порядке каталога."""
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    need = {k for b in ((cat or {}).get('bases') or {}).values() for k in (b.get('req') or ())}
    order = ((cat or {}).get('stats') or {}).get('order') or list(table)
    return [sid for sid in order if sid in table and sid in need]


def voided(cat, plan, pos, tree_lines):
    """Статы, которые на шаге pos потеряли смысл из-за узла в дереве этапа: {стат: {node, line}}.
    Правило — в таблице статов (void: строки узла, с которыми стат бесполезен: «Maximum Life is 1»);
    узлы — из версии дерева героя, действующей на шаге: билд идёт к ней, и вещи подбирают под неё
    заранее, не дожидаясь, пока узел взят. tree_lines — что даёт каждый узел дерева (treestats.json)."""
    return version_voids(void_rules(cat), buildstage.version(plan, 'tree', pos), tree_lines)


def void_rules(cat):
    """Правила «стат бесполезен»: {стат: строки узла дерева, с которыми он теряет смысл}."""
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    return {sid: set(s['void']) for sid, s in table.items() if s.get('void')}


def no_gear_rules(cat):
    """Правила «надетое этого стата не даёт»: {стат: строки узла дерева} («Cannot gain Spirit from Equipment») — тем же видом,
    что void_rules: какие действуют, говорит version_voids."""
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    return {sid: set(s['notFromGear']) for sid, s in table.items() if s.get('notFromGear')}


def version_voids(rules, phase, tree_lines, node_ids=False):
    """Что обнуляет одна версия дерева (phase — запись версии с узлами): {стат: {node, line}}; node_ids — ещё и id
    узла (поле id)."""
    if not rules or not tree_lines or not phase:
        return {}
    out = {}
    for n in phase.get('nodes') or []:
        lines = tree_lines.get(n.get('id'))
        lines = lines.get('text') if isinstance(lines, dict) else lines
        for sid, texts in rules.items():
            hit = next((ln for ln in lines or () if ln in texts), None)
            if hit and sid not in out:
                out[sid] = dict({'node': n.get('name') or n['id'], 'line': hit}, **({'id': n['id']} if node_ids else {}))
    return out


def _with_kind(cat, spec, kind):
    """Описание базы слота с родом этапа защиты: «Gloves» → «Gloves int_armour». Род, названный в самом
    описании («Helmet int_armour»), остаётся; класс, у которого такого рода нет (пояс), — как был."""
    cls, own = gamedata.spec_parts(spec)
    if own or not cls or not kind:
        return spec
    if any(b['class'] == cls and kind in b['tags'] for b in cat['bases'].values()):
        return '%s %s' % (cls, kind)
    return spec


def slot_lines(plan):
    """Периоды слотов: {слот: [(номер шага, id шага или None, описание базы или None)]} по порядку шагов.
    Период — то, что в слоте носят с одного шага (нет шага — с начала забега, номер −1). Вещи меняют по одной,
    поэтому периоды у каждого слота свои (slotwear). Описание базы — первое из описаний периода («Sceptre»,
    «Shield str_armour»); у слота старого вида — поле gear цели периода: сначала цели-базы, потом любой; нет
    ни у одной — None (тогда действует описание самого слота)."""
    idx = {s['id']: i for i, s in enumerate(plan.get('steps') or [])}
    out = {}
    for s in plan.get('slots') or []:
        rows = [(idx[p['from']] if p['from'] else -1, p['from'],
                 (slotwear.specs(None, p) or [None])[0] if p['stated'] else p['spec'])
                for p in slotwear.periods(s, plan.get('goals') or [], idx)]
        if rows:
            out[s['id']] = rows
    return out


def line_at(lines, pos):
    """Линия слота, которая в ходу на шаге pos: (id шага или None, описание базы или None). lines — линии
    одного слота из slot_lines; у слота без целей линий нет — (None, None)."""
    cur = (None, None)
    for at, ln, gear in lines or ():
        if at <= (pos or 0):
            cur = (ln, gear)
    return cur


def stage_lists(cat, plan, st, pos, tree_lines=None, taken=None, extra=()):
    """Списки статов этапа st (buildstage.effective) на шаге pos: (lists, stats, lowered).

      lists   — действующий список каждого слота билда: {слот: {own, order, sum, tie}} — свой список слота на этапе
                (own: True; ровно то, что в нём записано), иначе общий; записи {id, cap?};
      stats   — общий список одной последовательностью (order, sum, tie): его отдаёт wanted;
      lowered — что программа понизила деревом: {стат: {node, line, id}}.

    В общий список сами добавлены статы базы защиты этапа и атрибуты, которые он назвал (attrs), — в конец
    «складываются», если автор не поставил их сам. Программа стат только понижает: стат, который отменяет узел
    версии дерева этапа (правило void таблицы статов), стоит в «если остальное равно», пока герой узел не взял
    (taken — id взятых узлов; None — не известно: не взят); стат, который отменил взятый героем узел, не в счёт.
    extra — слоты не из plan['slots'], которым тоже нужен список (самоцветы: jewels.ID)."""
    common = buildstage.groups(st.get('stats'))
    have = {x['id'] for g in buildstage.GROUPS for x in common[g]}
    if cat and cat.get('bases'):
        kind, known = st.get('kind'), attributes(cat)
        for sid in (defence_stats(cat, kind) if kind else []) + [a for a in st.get('attrs') or [] if a in known]:
            if sid not in have:
                have.add(sid)
                common[buildstage.NEW_IN].append({'id': sid})
    rules = void_rules(cat) if cat else {}
    plan_void = version_voids(rules, buildstage.version(plan, 'tree', pos), tree_lines, node_ids=True)
    gone = version_voids(rules, {'nodes': [{'id': x} for x in taken or ()]}, tree_lines) if taken else {}
    lowered = {sid: why for sid, why in plan_void.items() if sid not in gone}

    def shape(groups, own):
        out = {g: [] for g in buildstage.GROUPS}
        for g in buildstage.GROUPS:
            for x in groups[g]:
                if x['id'] not in gone:
                    out['tie' if x['id'] in lowered else g].append(x)
        out['own'] = own
        return out
    mine = st.get('slotStats') or {}
    lists = {sid: (shape(buildstage.groups(mine[sid]), True) if isinstance(mine.get(sid), dict)
                   else shape(common, False)) for sid in [s['id'] for s in plan.get('slots') or []] + list(extra)}
    flat = shape(common, False)
    return lists, [x for g in buildstage.GROUPS for x in flat[g]], lowered


def at_step(cat, plan, pos, tree_lines=None, taken=None):
    """Билд, каким он действует на шаге маршрута pos — всё, что о нём нужно знать сравнению вещей:

      stats — общий список статов этапа по важности (wanted): у этапа нового вида — группами подряд (stage_lists),
              у прежнего — как записан; к нему добавлены статы базы защиты этапа и атрибуты, которые этап
              назвал (attrs); у прежнего вида статы, обнулённые деревом этапа, убраны;
      lists — действующий список статов каждого слота (stage_lists; slot_list); у этапа прежнего вида его нет;
      lowered — статы, которые программа понизила деревом этапа (stage_lists);
      slots — слоты с описанием базы того, что в слоте в ходу на этом шаге (поле gear цели его линии:
              до вознесения в оружии самострел, после — скипетр; нет — описание самого слота); слотам
              без названного рода базы дан род этапа;
      keys  — где в памяти надетого лежит вещь каждого слота: {слот: место} (одно место на слот — worn_key);
      floors — пороги автора: цели по стату у слота («дух скипетра от 120») — {место: [{stat, min, goal}]}.
              Порогом служит цель периода, который на этом шаге в ходу: цель будущего периода (use впереди) ещё
              не служит, цель, чей срок годности (until) позади, — уже.
      jewels — слот самоцветов (jewels.at): места — взятые героем гнёзда, номер гнезда, этап, чей список судит
              самоцветы; его действующий список — lists[jewels.ID] (того этапа). Нет у плана гнёзд, и герой их не
              брал — поля нет. В slots его нет: слоты — то, что носят по одному предмету (крафт, кукла).

    taken — id узлов дерева, которые герой взял (лог): по ним стат, отменённый узлом, не в счёт; None — не известно.
    Порядок taken — порядок взятия: по нему номера гнёзд, взятых мимо плана.
    Этапов у билда нет — статов нет. Без каталога данных игры вывести из базы защиты нечего: остаются
    список статов этапа, слоты и места."""
    st = stage(plan, pos)
    clean = st is not None and buildstage.clean(plan.get('stages'))
    stats = buildstage.flat((st or {}).get('stats'))
    lists = lowered = None
    if clean:
        lists, stats, lowered = stage_lists(cat, plan, st, pos, tree_lines, taken)
    lines = slot_lines(plan)
    idx = {s['id']: i for i, s in enumerate(plan.get('steps') or [])}
    slots, keys = [], {}
    for s in plan.get('slots') or []:
        ln, gear = line_at(lines.get(s['id']), pos)
        keys[s['id']] = worn_key(s['id'], ln)
        # Период слота записан в плане — у слота столько описаний базы, сколько классов носят в этот период
        # (specs): стат на слоте бывает, если бывает хотя бы на одном из них. gear — первое из них.
        per = slotwear.period_of(s, plan.get('goals') or [], idx, ln) if slotwear.stated(s) and lines.get(s['id']) else None
        if per and per['from'] == ln and (not ln or idx[ln] <= (pos or 0)):
            every = slotwear.specs(cat, per)
            slots.append(dict(s, gear=every[0], specs=every) if every else s)
        else:
            slots.append(dict(s, gear=gear) if gear else s)
    if cat and cat.get('bases') and st is not None:
        kind = st.get('kind')
        if not clean:
            gone = voided(cat, plan, pos, tree_lines)
            stats = [s for s in stats if s['id'] not in gone]
            known = attributes(cat)
            for sid in (defence_stats(cat, kind) if kind else []) + [a for a in st.get('attrs') or [] if a in known]:
                if sid not in gone and not any(x['id'] == sid for x in stats):
                    stats.append({'id': sid})
        if kind:
            slots = [dict(s, gear=_with_kind(cat, s['gear'], kind),
                          **({'specs': [_with_kind(cat, x, kind) for x in s['specs']]} if s.get('specs') else {}))
                     if s.get('gear') else s for s in slots]
    floors = {}
    for g in plan.get('goals') or []:
        if (not isinstance(g, dict) or not g.get('slot') or not g.get('stat') or isinstance(g.get('min'), bool)
                or not isinstance(g.get('min'), (int, float))):
            continue
        if g.get('until') in idx and (pos or 0) > idx[g['until']]:
            continue
        if g.get('use') in idx and (pos or 0) < idx[g['use']]:
            continue
        floors.setdefault(worn_key(g['slot']), []).append({'stat': g['stat'], 'min': g['min'], 'goal': g.get('id')})
    out = dict(plan, stats=stats, slots=slots, keys=keys, floors=floors)
    if clean:
        out.update(lists=lists, lowered=lowered)
    else:
        out.pop('lists', None)
        out.pop('lowered', None)
    out.pop('jewels', None)
    jw = jewels.at(cat, plan, pos, taken)
    if jw is not None:
        out['jewels'] = jw
        m = jewels.stage_at(plan, pos)
        if clean and m is not None:
            # список того этапа, чей список судит самоцветы (свой слота или общий): у этапа без гнёзд — ближайшего
            # следующего с гнёздами; позиция — его начало (версия дерева для понижений — его)
            here = buildstage.number(plan, pos) or 0
            idx = {s['id']: i for i, s in enumerate(plan.get('steps') or [])}
            at_j = pos if m == here else idx.get(plan['stages'][m].get('from'), pos)
            lj, _, _ = stage_lists(cat, plan, buildstage.effective(plan['stages'], m), at_j, tree_lines, taken,
                                   extra=(jewels.ID,))
            out['lists'] = dict(lists, **{jewels.ID: lj[jewels.ID]})
    return out


def turn_lists(plan, whole):
    """Билд шага (at_step), в чьих списках стат, который герой целиком превращает в другой (whole — {какой: в какой},
    heromodel.turned_whole), стоит тем другим: этап просит уклонение, а у героя «Стальные нервы (Iron Reflexes)» — на его месте
    броня. Другой стат в списке уже есть — остаётся на своём месте. Превращений нет — тот же билд."""
    if not whole:
        return plan

    def turn(rows, mine):
        out = []
        for x in rows:
            to = whole.get(x['id'])
            if to is None or to not in mine:
                mine.add(to or x['id'])
                out.append(dict(x, id=to) if to else x)
        return out
    out = dict(plan, stats=turn(plan.get('stats') or [], {x['id'] for x in plan.get('stats') or []}))
    if isinstance(plan.get('lists'), dict):
        out['lists'] = {}
        for sid, lst in plan['lists'].items():
            mine = {x['id'] for g in buildstage.GROUPS for x in lst.get(g) or ()}
            out['lists'][sid] = dict(lst, **{g: turn(lst.get(g) or [], mine) for g in buildstage.GROUPS})
    return out


# --- билд: какие статы нужны и где их берут ---------------------------------------------------------

def wanted(plan):
    """Статы, которые билд ведёт на своём шаге, по важности: общий список этапа одной последовательностью.
    plan — билд на шаге (at_step)."""
    return list(plan.get('stats') or [])


def slot_list(plan, slot):
    """Действующий список статов слота на шаге: свой список слота на этапе, если он есть, иначе общий —
    {own, order, sum, tie} (записи {id, cap?}). Им пользуются все: сравнение, карточка слота «Игры», окно сравнения,
    редактор (stage_view). plan — билд на шаге (at_step). None — у плана списков нет (этап прежнего вида): тогда
    группы, как раньше, считает программа (редкие — по данным игры)."""
    lists = plan.get('lists')
    if not isinstance(lists, dict):
        return None
    return lists.get(slot) or {'own': False, 'order': [], 'sum': [], 'tie': []}


def slot_seq(plan, slot):
    """Действующий список слота одной последовательностью: [(запись, группа)]. У плана без списков — общий список
    (wanted), группа None."""
    lst = slot_list(plan, slot)
    if lst is None:
        return [(w, None) for w in wanted(plan)]
    return [(x, g) for g in buildstage.GROUPS for x in lst[g]]


def with_beside(cat, seq):
    """Список слота (slot_seq) и статы того же запаса, которых план в нём не назвал (beside таблицы статов: рунический барьер —
    тот же запас, что энергощит и здоровье): запись такого стата — следом за первым из них, какой в списке есть, в его группе;
    решать по порядку она не может (beside в записи). Нет ни одного — нет и её: на этом слоте план живучести не ищет. Так его
    видят окно сравнения и карточка слота; что искать на слоте, решает по-прежнему план."""
    if cat is not None and '_beside' not in cat:
        cat['_beside'] = [(sid, st['beside']) for sid, st in ((cat.get('stats') or {}).get('stats') or {}).items() if st.get('beside')]
    out, have = list(seq), {w['id'] for w, _g in seq}
    for sid, pool in (cat or {}).get('_beside') or ():
        near = next((x for x in pool if x in have), None) if sid not in have else None
        if near is not None:
            at = next(i for i, (w, _g) in enumerate(out) if w['id'] == near)
            out.insert(at + 1, ({'id': sid, 'beside': True}, out[at][1]))
    return out


def hero_keys(plan):
    """Слот -> место в памяти надетого. plan — билд на шаге (at_step): места он уже назвал; у билда
    «как есть» вещь каждого слота лежит в месте с пустой линией. Самоцветы во взятых гнёздах — тоже вещи героя:
    «jewels:<узел>» -> «jewels/<узел>» (at_step: jewels.spots) — их числа идут в итоги героя, как у надетого."""
    keys = plan.get('keys') or {}
    out = {s['id']: keys.get(s['id']) or worn_key(s['id']) for s in plan.get('slots') or []
           if s['id'] not in (flaskplaces.CHARMS, coins.ID)}
    for sp in (plan.get('jewels') or {}).get('spots') or ():
        out['%s:%s' % (jewels.ID, sp['node'])] = sp['key']
    if any(s['id'] == flaskplaces.CHARMS for s in plan.get('slots') or []):
        # обереги — по ячейкам: «charms:<N>» -> «charms/<N>» (flaskplaces.cell_key), как самоцветы по гнёздам
        for n in range(1, flaskplaces.MAX_CELLS + 1):
            out['%s:%d' % (flaskplaces.CHARMS, n)] = flaskplaces.cell_key(n)
    if plan.get('coinCells') or any(s['id'] == coins.ID for s in plan.get('slots') or []):
        # монеты Просперо — по ячейкам: «coins:<N>» -> «coins/<N>» (coins.cell_key): префиксы и числа суффиксов — статы героя;
        # и у «Крафта», где места «Монеты» нет (coins.strip): надетые там — тоже вещи героя
        for n in range(1, coins.CELLS + 1):
            out['%s:%d' % (coins.ID, n)] = coins.cell_key(n)
    return out


def specs(plan):
    """Слоты героя с описанием базы: [(слот, название, описание)]. plan — билд на шаге (at_step). У слота,
    в период которого носят предметы нескольких классов, — по строке на класс."""
    return [(s['id'], s.get('name') or s['id'], spec) for s in plan.get('slots') or [] if s.get('gear')
            for spec in (s.get('specs') or [s['gear']])]


class Where(dict):
    """Где какой стат бывает на слотах героя (slotstats.carriers) — и действующие списки слотов билда на этом шаге
    (lists; None — у плана их нет): по ним is_rare знает верхнюю группу списка слота."""
    lists = None


def carriers(cat, plan):
    """Где какой стат бывает на слотах героя (slotstats.carriers); считается один раз на набор слотов. Вместе
    с таблицей — действующие списки слотов плана (Where.lists). Слот самоцветов (jewels.with_slot) считается отдельно
    (jewels.where — раз на данные игры) и приклеивается последним: счёт слота от других слотов не зависит."""
    sp = specs(plan)
    main = [x for x in sp if x[0] != jewels.ID]
    key = tuple((a, c) for a, _, c in main)
    cache = cat.setdefault('_carriers', {})
    if key not in cache:
        if len(cache) > 8:
            cache.clear()
        cache[key] = slotstats.carriers(cat, main)
    table = cache[key]
    jw = [x for x in sp if x[0] == jewels.ID]
    if jw:
        part = jewels.where(cat, jw)
        table = {sid: dict(by, **part[sid]) if part.get(sid) else by for sid, by in table.items()}
    out = Where(table)
    out.lists = plan.get('lists') if isinstance(plan.get('lists'), dict) else None
    return out


def is_source_at(slot, f):
    """Несёт ли слот стат сам (slotstats.is_source: аффиксом, свойством базы, её встроенным свойством); слот самоцветов —
    своим обычным свойством, в том числе строкой слоя («увеличением»): то же знание, каким редактор называет вид
    (jewels.carries)."""
    return slotstats.is_source(f) or (slot == jewels.ID and jewels.carries(f))


def spec_lines(cat, spec):
    """Строки свойств игры (ключи gamedata.affix_lines — то, из чего редактор заводит свой стат), которые бывают
    аффиксом на базах описания слота spec («Gloves int_armour», «Jewel intjewel»): семейство свойств ложится на метки баз
    (gamedata.tiers) — то же знание, что у статов слота (slotstats.carriers). Раз на данные игры и описание."""
    memo = cat.setdefault('_spec_lines', {})
    if spec not in memo:
        pick = gamedata.affix_lines(cat)
        sets = gamedata.tag_sets(cat, spec)
        got = set()
        for fam in (cat.get('mods') or {}).values():
            if sets and not fam.get('rad') and any(gamedata.tiers(fam, ts) for ts in sets):
                got.update(k for k in fam.get('lines') or () if k in pick)
        memo[spec] = frozenset(got)
    return memo[spec]


def source_slots(table, sid):
    """Слоты, которые несут стат сами: аффиксом, свойством базы или её встроенным свойством; слот самоцветов — и строкой
    слоя (is_source_at)."""
    return [slot for slot, f in (table.get(sid) or {}).items() if is_source_at(slot, f)]


def sure_slots(table, sid):
    """Слоты, которые несут стат наверняка: он бывает на предмете любого класса, который в слоте носят
    (slotstats.is_sure). Оружие, где принимается любой из четырёх классов, а стат бывает только на скипетре, —
    не из них. Слот самоцветов, что несёт стат только строкой слоя, — не наверняка (jewels.where: every)."""
    return [slot for slot, f in (table.get(sid) or {}).items() if is_source_at(slot, f) and f.get('every', True)]


def is_scarce(table, sid):
    """Редкий ли стат у билда: хоть один слот может нести его сам, а несущих наверняка — не больше трёх."""
    return bool(source_slots(table, sid)) and len(sure_slots(table, sid)) <= SCARCE_MAX


def is_rare(table, sid, slot):
    """Решает ли стат на этом слоте по порядку — первым, раньше общего счёта: слот может нести его сам, и стат —
    в верхней группе («решают по порядку») действующего списка слота (table — Where со списками). У плана без
    списков (этап прежнего вида) — как раньше: у билда стат редкий (is_scarce)."""
    if slot not in source_slots(table, sid):
        return False
    lists = getattr(table, 'lists', None)
    if lists is None:
        return is_scarce(table, sid)
    return any(x['id'] == sid for x in (lists.get(slot) or {}).get('order') or ())


def order_numbers(table, plan, slot):
    """Номера статов верхней группы действующего списка слота — среди тех, что слот может нести сам: {стат: номер с
    1}. Их показывают вместо слова «редкий». У плана без списков — по порядку билда среди редких статов слота."""
    out, n = {}, 0
    lst = slot_list(plan, slot)
    for w in (lst['order'] if lst is not None else wanted(plan)):
        if w['id'] not in out and (is_rare(table, w['id'], slot) if lst is None else slot in source_slots(table, w['id'])):
            n += 1
            out[w['id']] = n
    return out


def may_carry(table, sid, slot, cls):
    """Бывает ли стат на предмете этого класса в этом слоте: слот несёт его на любом классе, который в нём носят,
    либо класс предмета — из тех, на которых слот его несёт (slotstats.carriers: every, on). Класс не известен —
    считается, что бывает."""
    f = (table.get(sid) or {}).get(slot)
    return is_source_at(slot, f) and (f.get('every', True) or cls is None or cls in (f.get('on') or ()))


def class_word(cat, cls, lang='ru'):
    """Как класс предмета называет клиент игры («Скипетры»), иначе таблица классов игры, иначе как в данных."""
    pack = ((cat or {}).get('lang') or {}).get(lang) or {}
    return (next((w for w, cid in (pack.get('classes') or {}).items() if cid == cls), None)
            or (pack.get('classNames') or {}).get(cls) or cls)


def stage_rare(cat, plan, tree_lines=None, lang='ru'):
    """Какие статы на каком этапе редкие — для страницы «Билд»: {id этапа: {стат: [названия слотов]}}.

    Редкий стат (is_rare) на своих слотах решает сравнение вещей первым — по порядку списка этапа;
    остальные статы складываются в общий счёт, и порядок среди них ничего не меняет (compare). Страница
    показывает список этапа так, как им пользуется сравнение, — двумя группами. Названы все редкие статы
    таблицы, а не только те, что в списке этапа: про стат, который в список только что добавили, страница
    знает сразу. Слоты — по всем шагам этапа: вещь в слоте по ходу этапа сменяется (самострел → скипетр),
    и стат, редкий хотя бы на части этапа, назван редким на всех таких слотах; порядок слотов — как
    у билда. Слот, который несёт стат не наверняка (в нём носят предметы нескольких классов, а стат бывает не
    на всех), назван с этими классами: «Оружие (скипетры)» — в счёт редкости он не идёт (is_scarce).
    Этап, на который не приходится ни одного шага, пропущен. Нет каталога или этапов — {}.
    На этапе, где в версии дерева есть гнёзда, самоцветы — тоже слот (jewels): назван словом клиента («Самоцветы»),
    без классов в скобках — класс у них один, а вид самоцвета называет свой список слота."""
    stages = plan.get('stages') or []
    table = ((cat or {}).get('stats') or {}).get('stats')
    if not stages or not table or not cat.get('bases'):
        return {}
    by = buildstage.per_step(plan)
    # шаги, с которых в каком-нибудь слоте носят другую вещь: набор слотов меняется только на них
    turns = {at for lines in slot_lines(plan).values() for at, _, _ in lines if at > 0}
    names = [(s['id'], s.get('name') or s['id']) for s in plan.get('slots') or []]
    socks = jewels.stage_sockets(plan)
    out = {}
    for n, st in enumerate(stages):
        # у маршрута без шагов действует только первый этап — как до начала забега
        mine = [i for i, m in enumerate(by) if m == n] if by else ([None] if n == 0 else [])
        if not mine:
            continue
        found, part = {}, {}       # стат -> слоты; (стат, слот) -> классы, на которых он бывает, если не на всех
        here = names + ([(jewels.ID, jewels.class_word(cat, lang))] if socks.get(st['id']) else [])
        for pos in mine[:1] + [i for i in mine[1:] if i in turns]:
            at = at_step(cat, plan, pos, tree_lines)
            where = carriers(cat, jewels.with_slot(at) if socks.get(st['id']) else at)
            for sid in table:
                if is_scarce(where, sid):
                    slots = source_slots(where, sid)
                    found.setdefault(sid, set()).update(slots)
                    for slot in slots:
                        if not where[sid][slot].get('every', True) and slot != jewels.ID:
                            part.setdefault((sid, slot), set()).update(where[sid][slot].get('on') or ())
        said = lambda sid, slot, name: name if (sid, slot) not in part else '%s (%s)' % (     # noqa: E731
            name, ', '.join(sorted(i18n.low(class_word(cat, c, lang), lang) for c in part[(sid, slot)])))
        out[st['id']] = {sid: list(dict.fromkeys(said(sid, slot, name) for slot, name in here if slot in slots))
                         for sid, slots in found.items()}
    return out


def stage_view(cat, plan, tree_lines=None, lang='ru'):
    """Списки статов этапов по слотам — для редактора (блок «по слотам» этапа и строка «Сравниваем по» карточки
    слота): {id этапа: {carry — {слот: [статы, которые бывают на слоте]}, lists — {слот: {own, order, sum, tie}}
    действующий список слота (slot_list) уже только со статами, которые на слоте бывают (id), lowered — {стат: узел}:
    что программа понизит деревом этапа, пока узел не взят}.

    Бывает ли стат на слоте — по всем шагам этапа, где в слотах меняется вещь (классы периодов слота, объединение):
    слот несёт его сам — аффиксом, свойством базы или её встроенным свойством (source_slots). Этап, на который не
    приходится ни одного шага, пропущен. Нет каталога или этапов, или раздел этапов прежнего вида — {}.
    На этапе, где в версии дерева есть гнёзда, есть и слот самоцветов (jewels.ID): что он несёт — строки свойств
    простых видов, аффиксом или «увеличением» (jewels.carry); kinds — {стат: [вид словом на языке lang]} — на каком
    виде стат бывает («Сапфир»); sockets — сколько гнёзд в версии дерева этапа."""
    stages = plan.get('stages') or []
    table = ((cat or {}).get('stats') or {}).get('stats')
    if not stages or not table or not cat.get('bases') or not buildstage.clean(stages):
        return {}
    by = buildstage.per_step(plan)
    turns = {at for lines in slot_lines(plan).values() for at, _, _ in lines if at > 0}
    slots = [s['id'] for s in plan.get('slots') or []]
    socks = jewels.stage_sockets(plan)
    out = {}
    for n, st in enumerate(stages):
        mine = [i for i, m in enumerate(by) if m == n] if by else ([None] if n == 0 else [])
        if not mine:
            continue
        carry, first = {s: set() for s in slots}, None
        props = {s: set() for s in slots}
        for pos in mine[:1] + [i for i in mine[1:] if i in turns]:
            at = at_step(cat, plan, pos, tree_lines)
            first = first or at
            where = carriers(cat, at)
            for sid in table:
                for slot in source_slots(where, sid):
                    if slot in carry:
                        carry[slot].add(sid)
            # свойства игры, которые несут базы слота (поле своего списка слота: выбранное станет своим статом)
            for slot, _name, spec in specs(at):
                if slot in props:
                    props[slot].update(spec_lines(cat, spec))
        lists = {}
        for slot in slots:
            lst = slot_list(first, slot)
            lists[slot] = dict({g: [x['id'] for x in lst[g] if x['id'] in carry[slot]] for g in buildstage.GROUPS},
                               own=lst['own'])
        out[st['id']] = {'carry': {s: sorted(v) for s, v in carry.items()}, 'lists': lists,
                         'lowered': {sid: why['node'] for sid, why in (first.get('lowered') or {}).items()},
                         'props': {s: sorted(v) for s, v in props.items() if v}}
        here = socks.get(st['id'])
        if here and isinstance((first.get('lists') or {}).get(jewels.ID), dict):
            jc = jewels.carry(cat)
            lst = slot_list(first, jewels.ID)
            out[st['id']]['carry'][jewels.ID] = sorted(jc)
            out[st['id']]['lists'][jewels.ID] = dict({g: [x['id'] for x in lst[g] if x['id'] in jc] for g in buildstage.GROUPS},
                                                     own=lst['own'])
            words = jewels.kind_words(cat, lang)
            out[st['id']]['kinds'] = {sid: [words.get(k, k) for k in ks] for sid, ks in jc.items()}
            out[st['id']]['kindLines'] = jewels.lines(cat, lang)
            # свойства игры простых самоцветов — по виду (обычные свойства: очернённых без обычной пары и ремесленных
            # строк эмоций в семействах каталога нет); у строки — на каком виде она бывает, словами клиента
            by_kind = {k: spec_lines(cat, '%s %s' % (jewels.CLASS, k)) for k in jewels.SIMPLE}
            keys = sorted(set().union(*by_kind.values()))
            out[st['id']]['props'][jewels.ID] = keys
            out[st['id']]['propKinds'] = {key: [words.get(k, k) for k in jewels.SIMPLE if key in by_kind[k]] for key in keys}
            out[st['id']]['sockets'] = len(here)
    return out


def _filed(x):
    """Запись стата — как её пишет файл билда: без прочих полей — просто id."""
    x = buildstage.entry(x)
    return x['id'] if set(x) == {'id'} else x


def upgrade_stages(cat, plan, tree_lines=None):
    """Раздел этапов прежнего вида — в новый, с чистого листа (buildstage): каждый этап называет всё, что на нём
    действовало (унаследованное записано в него: дерево, атлас, защита, атрибуты, статы), список статов — группами:
    что программа считала на этапе редким (stage_rare), — в «решают по порядку» в их порядке (сначала названные
    этапом, потом добавленные выбором защиты и атрибутов — так их ставило сравнение), остальное, что этап назвал, —
    в «складываются»; «если остальное равно» пусто, своих списков слотов нет. Прочие поля этапа остаются.
    Записи — как их пишет файл билда. None — раздел уже нового вида или этапов нет."""
    stages = plan.get('stages') or []
    if not stages or buildstage.clean(stages):
        return None
    rare = stage_rare(cat, plan, tree_lines) if cat and cat.get('bases') and (cat.get('stats') or {}).get('stats') else {}
    known = attributes(cat) if cat and cat.get('bases') else []
    out = []
    for n, st in enumerate(stages):
        e = buildstage.effective(stages, n)
        rec = {'id': st['id']}
        if n and st.get('from') is not None:
            rec['from'] = st['from']
        rec['name'] = st.get('name') or st['id']
        for k in ('tree', 'atlas', 'kind'):
            if e.get(k) is not None:
                rec[k] = e[k]
        rec['attrs'] = list(e.get('attrs') or [])
        named = [buildstage.entry(x) for x in e.get('stats') or []]
        have = {x['id'] for x in named}
        auto = []
        if known:
            for sid in (defence_stats(cat, e['kind']) if e.get('kind') else []) + [a for a in rec['attrs'] if a in known]:
                if sid not in have and sid not in auto:
                    auto.append(sid)
        mine = rare.get(st['id']) or {}
        rec['stats'] = {'order': [_filed(x) for x in named if x['id'] in mine] + [a for a in auto if a in mine],
                        'sum': [_filed(x) for x in named if x['id'] not in mine], 'tie': []}
        rec.update({k: v for k, v in st.items() if k not in rec and k not in buildstage.PARAMS and k != 'from'})
        out.append(rec)
    return out


def unit_of(table, sid, slot, ilvl=None, own=False, more=False):
    """Лучший аффикс стата, какой бывает на этом слоте на вещи уровня ilvl (верх его диапазона): мера
    «одного аффикса». Свойства, меняющие саму вещь, не в счёт — их мера другая (см. compare). Слот стат
    аффиксом не несёт (холод с руны на щите, штраф скорости доспеха) — мера с того слота, где аффикс
    крупнее всего; own — только свой слот: чужая мера не годится как «лучшее, что тут бывает».
    Строка «больше» (slotstats.carriers: more) прибавляет не своё число, а долю итога героя — её мера своя
    (more_unit); more — брать и её числом строки (карточка слота: число вещи против лучшего, что бывает).
    None — меры нет."""
    def best(found):
        top = 0
        for a in (found or {}).get('affix') or []:
            if a['local'] or not a['steps'] or (a.get('more') and not more):
                continue
            ok = [st for st in a['steps'] if ilvl is None or st[0] <= ilvl] or a['steps'][:1]
            top = max(top, ok[-1][2] or 0)
        return top
    slots = table.get(sid) or {}
    mine = best(slots.get(slot))
    return mine or (None if own else max([best(f) for f in slots.values()] or [0]) or None)


def inc_unit(table, sid, slot, ilvl=None):
    """Лучший процент «увеличения» стата героя, какой бывает аффиксом на этом слоте («% увеличение максимума ЭЩ» на
    амулете), — верх ступени на вещи уровня ilvl (slotstats.carriers: inc). None — на слоте такого аффикса нет."""
    top = 0
    for a in (((table.get(sid) or {}).get(slot) or {}).get('inc') or []):
        if not a['steps']:
            continue
        ok = [st for st in a['steps'] if ilvl is None or st[0] <= ilvl] or a['steps'][:1]
        top = max(top, ok[-1][2] or 0)
    return top or None


def more_unit(table, sid, slot, ilvl=None):
    """Лучшее «больше» стата, какое бывает аффиксом на этом слоте («На #% больше урона от чар» на посохе), — верх ступени
    на вещи уровня ilvl (slotstats.carriers: affix с more). Мера в числах героя — итог героя × это число / 100 (compare).
    None — на слоте такого аффикса нет."""
    top = 0
    for a in (((table.get(sid) or {}).get(slot) or {}).get('affix') or []):
        if not a.get('more') or not a['steps']:
            continue
        ok = [st for st in a['steps'] if ilvl is None or st[0] <= ilvl] or a['steps'][:1]
        top = max(top, ok[-1][2] or 0)
    return top or None


# --- свойство самой вещи и её база -------------------------------------------------------------------

def item_base(cat, item):
    """Запись базы вещи в каталоге (basepick.of_item; базу узнаёт itemcopy.identify). None — базы нет."""
    return basepick.of_item(cat, item) if cat else None


def own_unit(cat, sid, items, ilvl=None):
    """Мера «одного аффикса» для стата, который вещь несёт своим свойством (броня доспеха, энергощит
    тиары, дух скипетра): сколько прибавит свойству лучший ОДИН аффикс, меняющий саму вещь, на базе этой
    вещи — числом (верх ступени, какая бывает на вещи уровня ilvl) или процентом от свойства базы, что
    больше. items — вещи, которые сравнивают (надетая и новая): берётся большая мера, обе измерены одной
    линейкой. Так свойство вещи стоит в одном ряду с остальными статами: «+90 энергощита» на тиаре — это
    примерно один лучший аффикс, как «+35% к сопротивлению». None — меры нет: у баз нет такого свойства
    или данные игры не называют таких аффиксов; тогда сравнение меряет долей от суммы героя.

    У брони, уклонения и энергощита (guard_stats) мера не меньше всей базы: целая база стоит не больше одного
    лучшего аффикса. Так на картах и выходит само (с 65-го уровня предмета лучший процент защиты +100% и
    больше), а в кампании проценты слабые (+26…55%), и база нательного доспеха без этого стоила бы 2–4 аффикса —
    больше, чем три аффикса сопротивлений вместе."""
    st = (((cat or {}).get('stats') or {}).get('stats') or {}).get(sid) or {}
    prop, local = st.get('prop'), set(st.get('local') or ())
    if not prop or not local:
        return None
    if st.get(weapondmg.KEY):
        return weapondmg.unit(cat, st, items, ilvl)     # урон оружия: лучший аффикс — тем, сколько урона он прибавит базе
    cache = cat.setdefault('_own_units', {})
    best = 0
    for it in items:
        base = item_base(cat, it)
        value = base_value(cat, sid, it, base)
        if not value:
            continue
        tags = tuple((base or {}).get('tags') or it.get('tags') or ())
        key = (sid, (base or {}).get('name') or it.get('base_en'), (base or {}).get('class') or it.get('cls_id'), tags,
               ilvl, value)
        if key not in cache:
            top = 0
            for fam in (cat.get('mods') or {}).values():
                for j, gid in enumerate(fam.get('stats') or ()):
                    if gid not in local:
                        continue
                    tiers = gamedata.tiers(fam, list(tags))
                    ok = [t for t in tiers if ilvl is None or (t.get('level') or 0) <= ilvl] or tiers[:1]
                    if not ok:
                        continue
                    hi = ok[-1]['vals'][j][1] or 0
                    line = next((k for k in fam.get('lines') or () if gid in k.split()), gid)
                    top = max(top, hi * value / 100.0 if gamedata.is_percent(cat, line) else hi)
            cache[key] = max(top, value) if top and sid in guard_stats(cat) else top
        best = max(best, cache[key])
    return best or None


def base_value(cat, sid, item, base=None, p=None):
    """Свойство базы вещи числом — броня базы доспеха, дух скипетра: по данным игры, а где выгрузка игры его не называет
    (дух скипетров в ней не записан), — по самой вещи: её число («Дух: 121») без прибавок, которые меняют саму вещь
    (21% увеличение духа), обратным счётом, как у вставок в itemstats.bare: 121 / 1,21 = 100. base — запись базы
    (item_base), p — паспорт вещи, если он уже есть. None — не узнать. Число — самой базы, без доли бонусов второй руки
    (паспорт с долей, itemstats.shared, — его плоские числа делятся обратно)."""
    st = (((cat or {}).get('stats') or {}).get('stats') or {}).get(sid) or {}
    prop = st.get('prop')
    if not prop:
        return None
    if st.get(weapondmg.KEY):
        white = weapondmg.white_of(base if base is not None else item_base(cat, item))
        if white is None:
            p = p if p is not None else itemstats.passport(cat, item)
            white = ((p or {}).get(weapondmg.KEY) or {}).get('white')
        return weapondmg.shown(white, st[weapondmg.KEY]) or None
    value = (((base if base is not None else item_base(cat, item)) or {}).get('props') or {}).get(prop)
    if value:
        return value
    p = p if p is not None else itemstats.passport(cat, item)
    have = ((p or {}).get('props') or {}).get(prop)
    if not have:
        return None
    loc = ((p.get('local') or {}).get(sid)) or {}
    share = p.get('share') or 1
    quality = 1 + (p.get('props') or {}).get('quality', 0) / 100.0
    core = (have / (1 + (loc.get('pct', 0) + loc.get('rune_pct', 0)) / 100.0) / quality
            - (loc.get('flat', 0) + loc.get('rune_flat', 0)) / share)
    return _num(core) if core > 0 else None


def guard_stats(cat):
    """Статы защиты, которые несут базы снаряжения своим числом, — броня, уклонение, энергощит: всё, что
    defence_stats находит у какого-нибудь рода баз. Из данных игры. И рунический барьер (guard таблицы статов): его несут
    руннокованые базы, их у каждого рода меньше, чем ждёт defence_stats."""
    if '_guard' not in cat:
        kinds = {t for b in (cat.get('bases') or {}).values() for t in b.get('tags') or () if t.endswith('_armour')}
        cat['_guard'] = {sid for k in kinds for sid in defence_stats(cat, k)}
        cat['_guard'] |= {sid for sid, st in (((cat.get('stats') or {}).get('stats')) or {}).items() if st.get('guard')}
    return cat['_guard']


def on_base(cat, under, under_p, item, p):
    """Паспорт вещи item с защитой базы вещи under: броня, уклонение, энергощит (guard_stats) — числом самой
    вещи и встроенным свойством — и штраф скорости базы — от under, всё остальное — от item, как есть. Так
    видно, чем вещи разнятся помимо своих баз: аффиксами и прочими встроенными свойствами (сопротивления
    кольца, здоровье амулета).

    under_p и p — паспорта вещей без вставок (itemstats.bare). Число самой вещи («Броня: 160») считается как
    у игры: (база under + числа аффиксов item) × (1 + проценты аффиксов item) × (1 + качество under) — прибавки,
    вложенные в item, остаются его. Базы under нет в каталоге — её базой считается всё её число."""
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    guard = guard_stats(cat)

    def of_base(sid, part):
        return part['src'] == 'base' or (sid in guard and part['src'] in ('property', 'implicit'))
    parts = {}
    for sid, ps in (p.get('parts') or {}).items():
        for part in ps:
            if not of_base(sid, part):
                parts.setdefault(sid, []).append(part)
    for sid, ps in (under_p.get('parts') or {}).items():
        for part in ps:
            if of_base(sid, part) and part['src'] != 'property':
                parts.setdefault(sid, []).append(part)
    layered = ([x for x in p.get('layered') or () if x['src'] not in ('implicit', 'base')]
               + [x for x in under_p.get('layered') or () if x['src'] in ('implicit', 'base')])
    base = item_base(cat, under)
    quality = 1 + (under_p.get('props') or {}).get('quality', 0) / 100.0
    # паспорт с долей бонусов второй руки (itemstats.shared): число базы по данным игры — той же долей, что его плоские
    # числа (они в паспорте уже с долей)
    share = p.get('share') or 1
    for sid in guard:
        prop = (table.get(sid) or {}).get('prop')
        own = [x['v'] for x in (under_p.get('parts') or {}).get(sid) or () if x['src'] == 'property']
        theirs = [x for x in (p.get('parts') or {}).get(sid) or () if x['src'] == 'property']
        if not prop or not (own or theirs):
            continue
        loc = (p.get('local') or {}).get(sid) or {}
        if base:
            v = (((base_value(cat, sid, under, base, under_p) or 0) * share + loc.get('flat', 0))
                 * (1 + loc.get('pct', 0) / 100.0) * quality)
        else:
            v = (sum(own) + loc.get('flat', 0)) * (1 + loc.get('pct', 0) / 100.0)
        if v:
            parts.setdefault(sid, []).append({'v': _num(v), 'src': 'property', 'text': None})
    out = {'stats': {sid: _num(sum(x['v'] for x in ps)) for sid, ps in parts.items()}, 'parts': parts,
           # требования — свойство базы: строки «… от требования силы надетых предметов» (слой byItem) — с ними же
           'props': under_p.get('props') or {}, 'req': under_p.get('req') or {}, 'local': {},
           # проценты героя на вещи («12% увеличение максимума ЭЩ») — её аффиксы, не база: остаются её
           'layered': layered}
    boosts = ([x for x in p.get('boosts') or () if x['src'] not in ('implicit', 'base')]
              + [x for x in under_p.get('boosts') or () if x['src'] in ('implicit', 'base')])
    if boosts:
        out['boosts'] = boosts          # чем предмет усиливает бонусы других надетых (hands.shares)
    named = ([x for x in p.get('asked') or () if x['src'] not in ('implicit', 'base')]
             + [x for x in under_p.get('asked') or () if x['src'] in ('implicit', 'base')])
    if named:
        out['asked'] = named            # строки, чьё число берут по имени свойства (itemstats.asked)
    if p.get('share') is not None:
        out['share'] = p['share']       # уже числа героя: модель героя второй раз долей не берёт (hands.handed)
    return _above(out, p, under_p)


def _above(out, *passports):
    """Паспорт, собранный из других (on_base, base_only): статы с «больше» (itemstats.restat) — тем же правилом, что у
    паспорта вещи."""
    above = sorted({sid for x in passports for sid in (x or {}).get('above') or ()})
    if above:
        out['above'] = above
        itemstats.restat(out, out['stats'])
    return out


def base_only(cat, item, p):
    """Паспорт одной базы вещи — какой эта вещь была бы белой: встроенные свойства, штраф базы и число самой
    вещи по данным игры (без прибавок аффиксов и качества). Базы нет в каталоге — её числом считается всё число
    вещи. p — паспорт вещи без вставок (itemstats.bare)."""
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    base = item_base(cat, item)
    parts = {}
    for sid, ps in (p.get('parts') or {}).items():
        for part in ps:
            if part['src'] in ('implicit', 'base') or (part['src'] == 'property' and not base):
                parts.setdefault(sid, []).append(part)
            elif part['src'] == 'property':
                # число базы — по данным игры, а нет его там (дух скипетра) — по самой вещи без её прибавок; у паспорта
                # с долей бонусов второй руки (itemstats.shared) — той же долей
                v = base_value(cat, sid, item, base, p)
                if v:
                    parts.setdefault(sid, []).append({'v': _num(v * (p.get('share') or 1)), 'src': 'property', 'text': None})
    out = {'stats': {sid: _num(sum(x['v'] for x in ps)) for sid, ps in parts.items()}, 'parts': parts,
           'props': p.get('props') or {}, 'req': p.get('req') or {}, 'local': {},
           'layered': [x for x in p.get('layered') or () if x['src'] in ('implicit', 'base')]}
    for k in ('boosts', 'asked'):
        mine = [x for x in p.get(k) or () if x['src'] in ('implicit', 'base')]
        if mine:
            out[k] = mine
    if p.get('share') is not None:
        out['share'] = p['share']       # уже числа героя: модель героя второй раз долей не берёт (hands.handed)
    return _above(out, p)


def kind_stats(cat, tags):
    """Статы защиты, которые несёт база с такими метками, — по её роду (метка вида «int_armour»,
    «str_int_armour»): [] — рода нет (кольцо, оружие)."""
    cache = cat.setdefault('_kind_stats', {})
    out = []
    for t in tags or ():
        if not (isinstance(t, str) and t.endswith('_armour')):
            continue
        if t not in cache:
            cache[t] = defence_stats(cat, t)
        out += [s for s in cache[t] if s not in out]
    return out


def kind_of(cat, tags):
    """Род базы вещи — её метка, по которой базы несут защиту («str_int_armour»). None — рода нет."""
    return next((t for t in tags or () if kind_stats(cat, [t])), None)


def hit_reduction(st, value, level):
    """Оценочное снижение физического урона от брони value у героя уровня level (задание 15, А): броня / (броня +
    times × удар монстра его уровня), не выше предела cap (poe2wiki «Armour»; таблица — effect стата брони), в пунктах
    процента. None — нет таблицы или уровня."""
    eff = (st or {}).get('effect') or {}
    hits = eff.get('hit') or ()
    if not hits or not level or value is None:
        return None
    hit = hits[min(max(int(level), 1), len(hits)) - 1]
    v = max(float(value), 0.0)
    if v + hit <= 0:
        return 0.0
    return min(v / (v + (eff.get('times') or 10) * hit), (eff.get('cap') or 90) / 100.0) * 100.0


def shown_reduction(x):
    """Снижение физического урона так, как его показывает окно персонажа игры: процент, округлённый вверх (четыре замера
    автора 01.12: 25-й — броня 231 → 33%, 146 → 24%; 26-й — 231 → 32%, 258 → 34%). None — нет числа."""
    return None if x is None else int(math.ceil(x - 1e-6))


def res_unit(where, slot, ilvl=None):
    """Мера пунктов сопротивления на этом слоте — лучший аффикс сопротивления стихии (unit_of): ею меряется и прирост
    снижения физического урона от брони (задание 15, А). None — меры нет."""
    return max([unit_of(where, s, slot, ilvl) or 0 for s in ('res_fire', 'res_cold', 'res_lightning')] or [0]) or None


def base_near(cat, want, tags):
    """Близость рода базы к роду, который план ждёт в слоте (задание 15, Б), — из состава рода: (нужных видов защиты на
    базе / нужных по плану) × (нужных на базе / всех видов на базе). План AR/ES: AR/ES — 1, чистая броня или энергощит —
    0,5, AR/EV и EV/ES — 0,25, чистое уклонение — 0, тройная — 0,67."""
    need, have = set(kind_stats(cat, [want])), set(kind_stats(cat, tags))
    k = len(need & have)
    if not need or not have or not k:
        return 0.0
    return (k / float(len(need))) * (k / float(len(have)))


def base_fit(cat, want, tags):
    """Насколько база вещи отвечает роду, который план ждёт в слоте (want): доля общих статов защиты
    среди всех статов защиты обоих родов. Тот же набор — 1; AR/ES при цели ES — 0.5; AR при цели ES — 0."""
    a, b = set(kind_stats(cat, [want])), set(kind_stats(cat, tags))
    return len(a & b) / float(len(a | b)) if a | b else 1.0


# --- суммы героя ------------------------------------------------------------------------------------

EMPTY = {'stats': {}, 'parts': {}}


def stat_changes(p1, p2, fed=None, cls=None, turned=None):
    """Статы, у которых вклад двух паспортов предметов в итоги героя и сравнение (числа stats, части parts, слои
    layered) разный; None — у одного из них строка, что связывает два стата (itemstats.LINKS): тогда всё целиком; так же —
    когда они по-разному усиливают бонусы других надетых предметов (boosts: меняются и чужие числа).
    fed — строки «от числа на надетом предмете», что действуют у героя (heromodel.feeds), cls — класс этих предметов: стат,
    который такая строка даёт от числа, что у них разное, — тоже («+1 к уклонению за каждые 1 энергетического щита на надетом
    шлеме»: у шлемов разный щит — разное и уклонение героя, хотя самого уклонения на них нет).
    turned — статы, что у героя делаются из другого стата (heromodel.turned): меняются вместе с ним."""
    l1, l2 = (p1 or {}).get('layered') or (), (p2 or {}).get('layered') or ()
    if any(x.get('layer') in itemstats.LINKS for xs in (l1, l2) for x in xs):
        return None
    if ((p1 or {}).get('boosts') or []) != ((p2 or {}).get('boosts') or []):
        return None
    a, b = (p1 or {}).get('parts') or {}, (p2 or {}).get('parts') or {}
    out = {sid for sid in set(a) | set(b) if a.get(sid) != b.get(sid)}
    s1, s2 = (p1 or {}).get('stats') or {}, (p2 or {}).get('stats') or {}
    out |= {sid for sid in set(s1) | set(s2) if s1.get(sid) != s2.get(sid)}
    if l1 != l2:
        g1, g2 = {}, {}
        for x in l1:
            g1.setdefault(x['stat'], []).append(x)
        for x in l2:
            g2.setdefault(x['stat'], []).append(x)
        out |= {sid for sid in set(g1) | set(g2) if g1.get(sid) != g2.get(sid)}
    for sid, rows in (fed or {}).items():
        if sid not in out and any(cls in on and heromodel.item_number(p1, of) != heromodel.item_number(p2, of)
                                  for of, on, _rule, _v in rows):
            out.add(sid)
    return out | {to for to, srcs in (turned or {}).items() if not out.isdisjoint(srcs)}


def passport_sums(passports):
    """Суммы статов по паспортам вещей. Штраф базы (скорость у доспеха и щита) умножается на прибавки,
    а не складывается: (1 − 5%) × (1 + 30%) − 1 = 23,5%. Стат с «больше» (паспорт: above) — по правилу числа стата
    (itemstats.above_value): строки, что складываются, со всех вещей и их «больше»."""
    return _sums_more(_sums_start(passports), ())


def _more_sums(more, passports):
    """«Больше» статов с above по паспортам: {стат: {свойство игры: сумма}} — добавляет в more и возвращает его."""
    for p in passports:
        for sid in p.get('above') or ():
            got = more.setdefault(sid, {})
            for k, v in itemstats.more_of(p, sid).items():
                got[k] = got.get(k, 0) + v
    return more


def _sums_start(passports):
    """Начало passport_sums: суммы, штрафы базы и «больше» по паспортам, ещё без шага штрафа и правила «больше» (их делает
    _sums_more)."""
    sums, base = {}, {}
    for p in passports:
        for sid, parts in p['parts'].items():
            for part in parts:
                bucket = base if part['src'] == 'base' else sums
                bucket[sid] = bucket.get(sid, 0) + part['v']
    return sums, base, _more_sums({}, passports)


def _sums_more(acc, passports):
    """passport_sums(те, что в начале acc, + passports) — те же сложения в том же порядке."""
    sums, base = dict(acc[0]), dict(acc[1])
    more = {sid: dict(v) for sid, v in (acc[2] if len(acc) > 2 else {}).items()}
    for p in passports:
        for sid, parts in p['parts'].items():
            for part in parts:
                bucket = base if part['src'] == 'base' else sums
                bucket[sid] = bucket.get(sid, 0) + part['v']
    _more_sums(more, passports)
    for sid, pen in base.items():
        sums[sid] = round(((1 + pen / 100.0) * (1 + sums.get(sid, 0) / 100.0) - 1) * 100, 1)
    for sid, by in more.items():
        if by:
            sums[sid] = itemstats.above_value(sums.get(sid, 0), by)
    return sums


def worn_pair(cat, key, item):
    """Предмет места key для счёта героя: (паспорт, класс); класс помнит место (hands.held: левое и правое кольцо)."""
    return itemstats.passport(cat, item) or EMPTY, hands.held(cat, (item or {}).get('cls_id'), key)


def gear_sums(cat, items, places=None, hero=None):
    """Суммы статов со всех вещей — как они есть, со вставками в гнёздах; вещь, чьи бонусы герой получает долей
    (hands.handed: фокус при посохе — «Орудия власти», колчан с «увеличением бонусов от надетого колчана»), — числами героя.
    places — места тех же вещей, hero — heromodel.context: узлы, что меняют доли."""
    items = list(items)
    pairs = [worn_pair(cat, k, it) for k, it in zip(places or [None] * len(items), items)]
    return passport_sums([p for p, _ in hands.handed(cat, pairs, hero)])


def _num(x):
    x = round(x, 1)
    return int(x) if x == int(x) else x


def hero_attr(hero, sid, minus=0, plus=0, pct=0):
    """Атрибут героя (сила, ловкость, интеллект), если вещь, которая даёт его minus, сменить вещью, которая даёт plus: сумма
    числом − minus + plus с повышением дерева и надетого — тем же счётом, что у wearcheck (heromodel.attr_total; hero —
    heromodel.context с attrParts); pct — на сколько процентов вещи повысят атрибут больше прежнего («8% увеличение силы»:
    heromodel.attr_pct). None — модель героя атрибутов не знает."""
    x = ((hero or {}).get('attrParts') or {}).get(sid)
    if not x:
        return None
    return heromodel.attr_total(x[0] - minus + plus, x[1] + pct * (x[2] if len(x) > 2 else 1))


def _limited(hero, sid, limits, now, after, sums_now, sums_after, extra, pct=None):
    """Стат с пределом шага (limits.py: дух, атрибуты) — его число у героя до и после: (предел, до, после); предела нет,
    он не известен или числа героя не узнать — (None, None, None). now и after — (что даёт этому стату вещь в слоте, итог
    модели героя или None, что даёт вещь, которая надета сейчас, как есть — от неё считается атрибут героя: hero_attr) до
    и после; sums_* — суммы вещей и extra (без модели героя); pct — {атрибут: на сколько процентов надетое повысит его больше
    прежнего}."""
    lim = limits_mod.value(limits, sid)
    if lim is None:
        return None, None, None
    if sid in heromodel.ATTRS:
        ha, hb = hero_attr(hero, sid, now[2], now[0]), hero_attr(hero, sid, now[2], after[0], (pct or {}).get(sid) or 0)
    elif now[1] is not None and after[1] is not None:
        ha, hb = now[1], after[1]
    else:
        ha, hb = sums_now + extra.get(sid, 0), sums_after + extra.get(sid, 0)
    if ha is None or hb is None:
        return None, None, None
    return lim, ha, hb


def shortfall(cat, plan, slot, key, item, worn, extra, hero=None, limits=None, lang='ru', gone=()):
    """Стат с пределом «по умениям» (дух: limits.py, reserve), которого после замены вещи в слоте станет меньше предела —
    и меньше, чем сейчас: умениям не хватит, встанут не все приспешники. Говорится всегда, в списке слота стат или нет.
    limits — пределы того, что в ходу на самом шаге (limits.Prep.at). Вещи — как есть, со вставками. [{id, name, now, after, limit}]. Атрибуты здесь не говорятся: что перестанет работать
    без атрибута, говорит wearcheck (надетые вещи и камни). gone — места памяти, чьи вещи уходят вместе с вещью слота
    (вторая рука, когда в основную встаёт двуручное: hands.py)."""
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    new = itemstats.passport(cat, item)
    if new is None or not limits:
        return []
    entry = (worn or {}).get(key)
    old = (itemstats.passport(cat, entry['item']) if entry else None) or EMPTY
    keys = hero_keys(plan)
    gone = [k for k in gone or () if k != key and k in (worn or {})]
    leave = [worn_pair(cat, k, worn[k]['item']) for k in gone]
    others = [worn_pair(cat, k, worn[k]['item'])
              for s, k in keys.items() if k in (worn or {}) and s != slot and k != key and k not in gone]
    # числа героя (hands.handed): вещь с долей бонусов (фокус при посохе — «Орудия власти», колчан, кольца и амулет с их
    # усилением) — своей долей в наборе «было» и в наборе «стало»
    n = len(others)
    now_set = hands.handed(cat, others + ([(old, hands.held(cat, entry['item'].get('cls_id'), key))] if entry else []) + leave, hero)
    new_set = hands.handed(cat, others + [(new, hands.held(cat, item.get('cls_id'), key))], hero)
    if entry:
        old = now_set[n][0]
    leave = now_set[n + (1 if entry else 0):]
    new = new_set[n][0]
    tot_now = tot_new = None
    if hero is not None:
        tot_now = heromodel.totals(cat, hero, now_set)
        tot_new = heromodel.totals(cat, hero, new_set)
    sums_now = passport_sums([p for p, _ in now_set])
    sums_new = passport_sums([p for p, _ in new_set])
    names = _names(cat, lang)
    out = []
    for sid, lim in (limits or {}).items():
        if not isinstance(lim, dict) or lim.get('kind') != 'reserve' or sid not in table:
            continue
        a, b = old['stats'].get(sid, 0) + sum(p['stats'].get(sid, 0) for p, _ in leave), new['stats'].get(sid, 0)
        now = (a, (tot_now.get(sid) or {}).get('total') if tot_now else None, a)
        after = (b, (tot_new.get(sid) or {}).get('total') if tot_new else None, a)
        need, ha, hb = _limited(hero, sid, limits, now, after, sums_now.get(sid, 0), sums_new.get(sid, 0), extra)
        if need is not None and hb < need and hb < ha:
            out.append({'id': sid, 'name': (names.get(sid) or (sid, sid))[0], 'now': _num(ha), 'after': _num(hb), 'limit': need})
    return out


def _names(cat, lang):
    packs = cat.get('lang') or {}
    return (packs.get(lang) or {}).get('statNames') or (packs.get('ru') or {}).get('statNames') or {}


def _own(st, *passports):
    """Несёт ли вещь стат своим свойством («Броня: 358»): тогда аффикс меняет вещь, а не героя."""
    sid = st['_id']
    return bool(st.get('prop')) and any(p['src'] == 'property' for ps in passports for p in ps['parts'].get(sid) or [])


def one_is_enough(st):
    """Свойство без числа (flag таблицы статов: «Физический урон от ударов удачлив», «Удары наносят урон по площади»),
    которое предмет даёт герою: одного предмета с ним достаточно, второе такое же игра не складывает. Свойство самого
    предмета («Улучшает радиус до большого» самоцвета: строки игры «local_…») — нет: у каждого предмета оно своё."""
    return bool(st.get('flag')) and not any(str(i).startswith('local_') for i in st.get('ids') or ())


def _there(total):
    """Есть ли у героя свойство без числа — по сумме со всего, что его даёт (total): 1 — есть, 0 — нет; −1 — есть обратное
    (строка игры со словом «меньше»: itemstats.passport, sign)."""
    return ((total or 0) > 0) - ((total or 0) < 0)


# --- вещь в слоте: что на ней работает на билд -------------------------------------------------------

def affix_bar(cat, table, want, where, slot, item, ilvl=None, via=None):
    """Аффиксы вещи отрезками — сколько из них работает на билд. Отрезок: q — насколько аффикс силён
    (число на вещи к лучшему, какое сейчас бывает у этого аффикса на такой базе; 0 — аффикс билду не
    нужен), rare — он несёт редкий для слота стат, free — место под аффикс свободно. Сначала редкие,
    потом по силе, потом бесполезные, в конце свободные. None — у вещи не видно аффиксов (простая
    копия, уникальная вещь). Самоцвет: мест у него меньше (правило класса каталога — jewels.affix_room), а его
    свойства — почти все «% увеличение» стата: любая строка, которой стат из списка его считает (itemstats.stat_feeds:
    «увеличение», от фокуса в руках, предел), тоже работает на билд. via — {стат списка: статы предмета, через которые он
    приходит герою} (heromodel.sources): щит шлема при «Маске уловки» — это его уклонение; самого стата среди них нет —
    надетое его герою не даёт, и строка с ним не нужна. None — героя не видно: каждый стат сам за себя."""
    jewel = jewels.is_jewel(item)
    room = jewels.affix_room(cat, item.get('rarity')) if jewel else AFFIXES.get(item.get('rarity'))
    if not item.get('advanced') or room is None:
        return None
    by_game = {}
    via = via or {w['id']: [w['id']] for w in want}
    for w in want:
        t = table[w['id']]
        # строка «больше» стата с above (свой стат, свойство-стат) — тоже его строка на вещи; так же — строки «от надетого …»
        # («на 24% больше брони от надетого нательного доспеха», «здоровье в размере 40% от его щита»)
        mine = (t.get('ids') or []) + (t.get('local') or []) + ((t.get('more') or []) if t.get('above') else [])
        mine = (mine if w['id'] in via[w['id']] else []) + sorted(itemstats.game_ids({k: t.get(k) for k in ('from', 'fromMore', 'byItem')}))
        for gid in mine + (sorted(itemstats.stat_feeds(cat).get(w['id']) or ()) if jewel else []):
            by_game.setdefault(gid, w['id'])
    for w in want:
        for t in (table.get(s) or {} for s in via[w['id']]):
            for gid in (t.get('ids') or []) + (t.get('local') or []):
                by_game.setdefault(gid, w['id'])
    tags = item.get('tags') or []
    cells = []
    for m in item.get('mods') or []:
        if m.get('kind') != 'explicit':
            continue
        fam = (cat.get('mods') or {}).get(m.get('fam')) if m.get('fam') else None
        cell = {'q': 0, 'rare': False, 'free': False, 'stat': None}
        if fam:
            tiers = gamedata.tiers(fam, tags)
            now = [t for t in tiers if ilvl is None or (t['level'] or 0) <= ilvl] or tiers[:1]
            rolled = {}
            for shape, values in zip(m['shapes'], m['values']):
                got = itemstats.read_line(cat, item.get('lang'), shape, values, fam['lines'])
                if got and got[0] in fam['lines']:
                    rolled.update((gid, abs(v)) for gid, v in zip(got[0].split(), got[1]) if v is not None)
            for j, gid in enumerate(fam['stats']):
                sid = by_game.get(gid)
                if sid is None or gid not in rolled or not now:
                    continue
                top = now[-1]['vals'][j][1]
                q = min(1.0, rolled[gid] / float(top)) if top else 1.0
                if q > cell['q']:
                    cell.update(q=round(q, 2), stat=sid, rare=is_rare(where, sid, slot))
        cells.append(cell)
    cells.sort(key=lambda c: (not c['rare'], -c['q']))
    cells += [{'q': 0, 'rare': False, 'free': True, 'stat': None}] * max(0, room - len(cells))
    return cells


def slot_item(cat, plan, slot, key, worn, extra, ilvl=None, lang='ru', hero=None, limits=None):
    """Вещь, запомненная в слоте, для его плитки и карточки. None — в слоте ничего не запомнено.

    name, base, at, icon — что за вещь, когда запомнена и её картинка (у уникального своя); lines — её статы билда (и редкие статы слота,
    которых на ней нет: missing): value — число на вещи, top — лучший аффикс, какой сейчас бывает,
    q — доля от него (не больше 1), cls — scarce / need / over / grow, у стата с порогом hero и cap (over — без
    этой вещи герой всё равно у порога; порог держит она — without: сколько у героя станет без неё); статы —
    по действующему списку слота (slot_list), сначала верхняя группа (n — номер стата в ней), потом «складываются»,
    потом «если остальное равно» (group — группа стата);
    bar — её аффиксы отрезками (affix_bar); stats — паспорт вещи целиком (itemstats.view).
    hero — то, что у героя не с надетого (heromodel.context): тогда hero — итог стата героя (heromodel.totals), у стата,
    который модель считает иначе суммы (здоровье, ЭЩ, броня, дух…), — и without: итог героя без этой вещи; pct —
    процент героя на вещи («12% увеличение максимума ЭЩ»). byHero у строки — True: числа стата на вещи нет, а герою она его даёт —
    числом, от которого его считает узел («Маска уловки»: щит шлема), строкой «от надетого …» или статом, из которого узел
    его делает; сколько — по hero и without.
    limits — пределы статов для оценки (limits.Prep.ahead: дух — по умениям, атрибуты — по требованиям; наибольшая
    потребность от шага до конца этапа): строка стата с пределом — как с порогом (hero, without, over), limit — сам предел.
    Порог (cap) у стата есть — он и действует.
    """
    entry = (worn or {}).get(key)
    if not entry:
        return None
    item = entry['item']
    name, base = gamedata.item_words(cat, item)
    out = {'name': name, 'base': base, 'at': entry.get('at'), 'lines': [], 'bar': None,
           'stats': itemstats.view(cat, item, lang),
           # картинка вещи (у уникального — своя, иначе базы): имя файла в папке картинок (есть ли сам файл,
           # проверяет программа)
           'icon': gamedata.item_icon(cat, item)}
    table = ((cat or {}).get('stats') or {}).get('stats')
    seq = [(w, g) for w, g in with_beside(cat, slot_seq(plan, slot)) if table and w['id'] in table]
    want = [w for w, _ in seq]
    p = itemstats.passport(cat, item)
    if not want or p is None:
        return out
    keys = hero_keys(plan)
    held = [k for k in keys.values() if k in worn]
    sums = gear_sums(cat, [worn[k]['item'] for k in held], held, hero)
    # числа героя от этой вещи (ph): вещь с долей бонусов (hands.shares: фокус при посохе — «Орудия власти», колчан, кольцо и
    # амулет с усилением) — своей долей в наборе надетого. Строки плитки — числа самой вещи (p), счёт героя «с ней и без
    # неё» — ph.
    places = list(dict.fromkeys(held))
    pairs = [worn_pair(cat, k, worn[k]['item']) for k in places]
    ph = p
    for k, s in zip(places, hands.shares(cat, [c for _, c in pairs], hero, [x for x, _ in pairs])):
        if k == key:
            ph = hands.take(cat, p, s, hero)
    where = carriers(cat, plan)
    names = _names(cat, lang)
    tot = tot_wo = tot_own = None
    no_gear, via = (hero or {}).get('notFromGear') or (), None
    if hero is not None:
        tot = heromodel.totals(cat, hero, pairs)
        tot_wo = tot_own = heromodel.totals(cat, hero, [pc for k, pc in zip(places, pairs) if k != key])
        if hands.share_of(cat, pairs, hero):
            # чего герой лишится от самого предмета: остальное надетое даёт то же, что при нём (без посоха фокус даёт щит целиком,
            # а не половину, — но это число фокуса, на карточке посоха ему не место)
            tot_own = heromodel.totals(cat, hero, [pc for k, pc in zip(places, hands.handed(cat, pairs, hero)) if k != key])
        # статы предмета, через которые герою приходит стат списка
        fed, turned = heromodel.feeds(cat, hero, pairs), heromodel.turned(cat, hero, pairs)
        via = {sid: heromodel.sources(sid, fed, turned, item.get('cls_id'), no_gear) for sid in (w['id'] for w in want)}
    rare, common, low = [], [], []
    numbers = order_numbers(where, plan, slot)
    for w, grp in seq:
        sid = w['id']
        st = dict(table[sid], _id=sid)
        v = p['stats'].get(sid, 0)
        pct = heromodel.item_layers(p, sid).get(('inc', None), 0)
        scarce = not w.get('beside') and is_rare(where, sid, slot)
        # редкий стат, которого на предмете нет, ищут на этом слоте, только если он бывает на предмете такого
        # класса: на жезле в оружии уровня умений приспешников не бывает — строки «нет» у него быть не должно; так же —
        # стат, которого надетое герою не даёт («Вы не можете получать дух от снаряжения»)
        gives = tot is not None and (tot[sid]['total'] or 0) != (tot_own[sid]['total'] or 0)     # итог героя с предметом другой
        by_hero = gives and not (v or pct)
        if not (v or pct or by_hero or (scarce and sid not in no_gear and may_carry(where, sid, slot, item.get('cls_id')))):
            continue
        cap = w.get('cap', st.get('cap'))
        if tot is not None and 'cap' not in w and (tot.get(sid) or {}).get('cap') is not None:
            cap = tot[sid]['cap']
        # число вещи против лучшего, что бывает на слоте одной строкой: у стата с «больше» — и строкой «больше» (число
        # вещи у такого стата — по его правилу, itemstats.above_value: одна строка «больше» — её число)
        top = None if by_hero or sid in no_gear or _own(st, p) else unit_of(where, sid, slot, ilvl, own=True, more=True)
        ln = {'id': sid, 'value': _num(v), 'unit': st.get('unit') or '', 'cap': cap, 'top': top,
              'q': round(min(1.0, v / float(top)), 2) if top and v > 0 else None, 'missing': scarce and not v and not by_hero}
        if by_hero:
            ln['byHero'] = True
        if pct:
            ln['pct'] = pct
        if st.get('flag'):
            ln['flag'] = True           # свойство без числа: на странице — галочка вместо «1 · сейчас до 1»
        ln['name'], ln['short'] = names.get(sid) or (sid, sid)
        over = sid in no_gear and not gives         # число на предмете есть, а герою оно ничего не даёт
        bound = cap
        vh = ph['stats'].get(sid, 0)        # что вещь даёт герою (с долей бонусов — её долей)
        if cap is not None:
            total = tot[sid]['total'] or 0 if tot is not None else sums.get(sid, 0) + extra.get(sid, 0)
            rest = tot_wo[sid]['total'] or 0 if tot_wo is not None else total - vh
        else:
            # предел шага (дух, атрибуты) — тем же кодом, что порог: число героя с этой вещью и без неё
            m = tot is not None and (tot.get(sid) or {}).get('total') is not None
            bound, total, rest = _limited(hero, sid, limits, (vh, tot[sid]['total'] if m else None, vh),
                                          (0, tot_wo[sid]['total'] if m else None, vh), sums.get(sid, 0), sums.get(sid, 0) - vh, extra,
                                          {a: -n for a, n in heromodel.attr_pct(cat, [(ph, None)]).items()})
            if bound is not None:
                ln['limit'] = bound
        if bound is not None:
            ln['hero'] = _num(total)
            # Сверх порога число вещи, только если без неё герой у порога остаётся. Герой выше порога, а без неё
            # ниже — порог держит она: строка нужная, и сказано, сколько станет без неё (их проверка 2026-11-24:
            # «сейчас больше 75 — значит, не важно» было неверно).
            over = over or rest >= bound
            if by_hero or total >= bound > rest:
                ln['without'] = _num(rest)
        elif tot is not None and heromodel.modelled(cat, sid) and tot[sid]['total'] is not None:
            # итог героя и без этой вещи — как в окне героя: с деревом, наградами и «увеличениями»
            ln['hero'], ln['without'] = _num(tot[sid]['total']), _num(tot_wo[sid]['total'])
        # сверх порога или предела — излишек, даже у стата верхней группы: программа его понизила (и «ищи здесь» не говорит)
        ln['cls'] = 'over' if over else 'scarce' if scarce else 'need' if bound is not None else 'grow'
        if over:
            ln['missing'] = False
        if scarce:
            ln['n'] = numbers.get(sid)
        if grp is not None:
            ln['group'] = 'order' if scarce else 'tie' if grp == 'tie' else 'sum'
        (rare if scarce else low if grp == 'tie' else common).append(ln)
    out['lines'] = rare + common + low
    out['bar'] = affix_bar(cat, table, want, where, slot, item, ilvl, via)
    return out


# --- вещь из буфера против надетой -----------------------------------------------------------------

def decided_by(verdict, lines, how, even, table, names):
    """Что решило ответ (задание 15, В): {id, short, own}. Решила строка верхней группы, порог, база по имени или по
    плану — она; ответ при одной защите баз — его стат; «если остальное равно» — её строка с наибольшим вкладом; иначе —
    строка суммы «складываются» (и строка «База» с весом) с наибольшим вкладом на стороне ответа. None — ответа нет."""
    if verdict not in ('better', 'worse'):
        return None
    sgn = 1 if verdict == 'better' else -1
    pick = None
    if how == 'even':
        sid = (even or {}).get('by')
        pick = {'id': sid} if sid else None
    else:
        dec = [ln for ln in lines if ln.get('decides')]
        if dec and how != 'tie':
            pick = dec[0]
        else:
            if how == 'tie':
                pool, part = dec, (lambda ln: ((ln['d'] if ln.get('group') == 'tie' else 0) + (ln.get('tie') or 0)) * sgn)
            else:
                pool = [ln for ln in lines if ln.get('group') != 'tie' and ln['cls'] not in ('base', 'scarce', 'floor', 'over')]
                part = (lambda ln: (ln.get('d') or 0) * sgn)
            cands = [ln for ln in pool if part(ln) > 0]
            pick = max(cands, key=part) if cands else None
    if not pick or not pick.get('id'):
        return None
    sid = pick['id']
    short = pick.get('short') or (names.get(sid) or (sid, sid))[1]
    return {'id': sid, 'short': short, 'own': bool(((table or {}).get(sid) or {}).get('own'))}


def shares_told(cat, plan, said, sets, hero):
    """Доли бонусов, с которыми посчитаны числа героя в сравнении, — для строк окна. said — [(место, класс, доля до замены,
    после неё)] (hands.shares; None — целиком или предмета там нет), sets — наборы надетого до и после: [(пары (паспорт,
    класс), предметы)]. None — говорить не о чем.

    Правило рук (фокус при посохе — «Орудия власти») — {id исключения рук, v — доля}. Свойство игры — {id: None, v — доля,
    was — прежняя, когда замена её меняет, of — слоты, чьи бонусы, nodes — id узлов, что меняют долю, items — такие же
    предметы словом, lines — свойства игры их строк: эти строки уже в счёте}; also — остальные записи: у левого и правого
    кольца доли свои."""
    pair = next((s for _k, _c, a, b in said for s in (a, b) if s and s[2] is not None), None)
    out, groups = [{'id': pair[2], 'v': pair[0]}] if pair else [], {}
    names = {k: next((s.get('name') or sid for s in plan.get('slots') or [] if s['id'] == sid), sid)
             for sid, k in hero_keys(plan).items()} if said else {}
    for k, cls, a, b in said:
        if any(s and s[2] is not None for s in (a, b)):
            continue
        nodes, items, lines = [], [], []
        for pairs, worn in sets:
            got = hands.share_from(cat, pairs, cls, hero)
            nodes += [n for n in got[0] if n not in nodes]
            items += [x for x in (hands.item_name(cat, worn[i]) for i, _gid in got[1]) if x not in items]
            lines += [gid for _i, gid in got[1] if gid not in lines]
        now, new = (a or (1.0,))[0], (b or (1.0,))[0]
        if not new:
            nodes, items = hands.away(cat, cls, hero), []       # бонусы — не герою: назвать узел, что их отдаёт
        groups.setdefault((now, new, tuple(nodes), tuple(items), tuple(lines)), []).append(names.get(k) or k)
    for (now, new, nodes, items, lines), of in groups.items():
        out.append(dict({'id': None, 'v': new, 'of': of, 'nodes': list(nodes), 'items': list(items), 'lines': list(lines)},
                        **({'was': now} if now != new else {})))
    return (dict(out[0], also=out[1:]) if out[1:] else out[0]) if out else None


def layers_apart(la, lb, best, less=False):
    """Насколько строки слоёв одного стата («33% увеличение максимума энергетического щита») на втором предмете (lb) лучше, чем
    на первом (la: heromodel.item_layers), когда итога героя нет: в долях лучшего такого аффикса на слоте (best — {слой:
    число}); слой без меры — в долях большего из двух чисел. Строки, что отдают стат другому (itemstats.LINKS), признаки
    и трата (ASIDE) — не прибавка, не в счёт."""
    out = 0.0
    for k in set(la) | set(lb):
        a, b = la.get(k, 0), lb.get(k, 0)
        big = best.get(k[0]) or max(abs(a), abs(b))
        if big and k[0] not in itemstats.LINKS + itemstats.ASIDE:
            out += (b - a) / big
    return -out if less else out


def tally(lines):
    """Счёт строк сравнения: (ответ, общий счёт, счёт «если остальное равно», объявило ли смешанный обмен равенством правило MIXED);
    строка, что решила сама, — с пометкой decides."""
    verdict, score, tie, even = None, 0.0, 0.0, False
    gain = loss = 0.0       # выигрыш и потеря в общем счёте — для смешанного обмена (MIXED)
    for ln in lines:
        tie += ln.get('tie') or 0           # излишек сверх порога — в «если остальное равно»
        if ln['cls'] == 'floor' or (ln['cls'] in ('base', 'scarce') and abs(ln['d']) >= TIE):
            if verdict is None:
                verdict = 'better' if (ln['delta'] if ln['cls'] == 'floor' else ln['d']) > 0 else 'worse'
                ln['decides'] = True
        elif ln.get('group') == 'tie':
            tie += ln['d']
        else:
            score += ln['d']     # мелкая разница стата верхней группы идёт в общий счёт
            gain, loss = gain + max(ln['d'], 0), loss + max(-ln['d'], 0)
    if verdict is None:
        verdict = 'better' if score >= TIE and gain >= MIXED * loss else 'worse' if score <= -TIE else 'same'
        even = verdict == 'same' and score >= TIE
    return verdict, score, tie, even


def settle(kind, verdict, lines, score):
    """Вещи почти равны (ни база по имени, ни стат верхней группы не решили, счёт меньше NEAR), а базы у них
    разного рода (kind — строка базы по плану) — решает база по плану, направлением близости к плановому: (ответ, решила ли она).
    В счёте строки «База» нет (слово автора 01.12: «только при равном»)."""
    if kind and not any(ln.get('decides') for ln in lines) and abs(score) < NEAR:
        return ('better' if kind['delta'] > 0 else 'worse'), True
    return verdict, False


def last(verdict, lines, tie):
    """Выше всё равно — решает «если остальное равно» (её счёт tie не меньше TIE): (ответ, решила ли она).
    Строки этой группы, что тянут в сторону ответа, обведены."""
    if verdict != 'same' or abs(tie) < TIE:
        return verdict, False
    for ln in lines:
        part = (ln['d'] if ln.get('group') == 'tie' else 0) + (ln.get('tie') or 0)
        if part and (part > 0) == (tie > 0) and ln['cls'] not in ('base', 'scarce', 'floor'):
            ln['decides'] = True
    return ('better' if tie > 0 else 'worse'), True


def by_rows(rows, frame):
    """Ответ сравнения, сложенный из готовых строк статов: rows — [(группа, строка)] по порядку списка слота (_raw: lines), frame — то, что у
    двух баз постоянно (_raw: frame): строка «База», база по плану, ответ вещи побогаче. Тот же счёт, что у compare: {verdict, lines}.
    None — решать может ответ при одной защите баз: его считает только compare."""
    first, kind, rich = frame
    lines = [dict(ln) for ln in first] + [dict(ln) for name in ('rare', 'common', 'low') for group, ln in rows if group == name]
    verdict, score, tie, even = tally(lines)
    verdict, done = settle(kind, verdict, lines, 0.0 if even else score)
    if not done:
        verdict = last(verdict, lines, tie)[0]
    return None if rich is not None and verdict != rich else {'verdict': verdict, 'lines': lines}


def _once(memo, *place):
    """compare, крафт (prep slot): once(имя, предметы, счёт) — раз на эти самые предметы у места place: у сотен сравнений одного места
    одно и то же не считается заново. Памяти нет — счёт каждый раз."""
    def once(name, of, make):
        if memo is None:
            return make()
        k = (name, place) + tuple(map(id, of))
        got = memo.get(k)
        if got is None or any(x is not y for x, y in zip(got[0], of)):
            got = memo[k] = (tuple(of), make())
        return got[1]
    return once


def compare(cat, plan, slot, key, item, worn, extra, ilvl=None, lang='ru', base=None, hero=None, limits=None, prep=None,
            gone=(), prior=None):
    """Вещь из буфера против той, что запомнена в слоте, — по статам билда. Чистая функция.

    plan — билд на шаге, где вещь носят (at_step); slot и key — слот и его место в памяти надетого;
    worn — память надетого; extra — что известно помимо вещей; base — что план говорит о базе вещи
    (itemcopy.compare: now, new, delta): у слота с названными базами (самострелы по именам) база
    получше решает первой, раньше любого стата. None — сравнить нельзя (нет каталога или билд не
    назвал статы).

    Сравниваются сами вещи, БЕЗ вставок в гнёздах (руны, сердцевины душ), но с собственными свойствами
    баз: руны в новую вещь ещё только предстоит вставить, и ответ нужен до того, как их потратят. Что
    дают вставки, отдано отдельно (runes) — вместе с ответом «как есть», если он другой.

    Статы — по действующему списку слота (slot_list): свой список слота на этапе, иначе общий. Как решается ответ.
    (1) База из плана, названная по имени, и статы верхней группы списка («решают по порядку»), которые слот несёт
    сам, — по порядку: первая заметная разница (не меньше TIE) решает. Стат, у которого план ставит этой вещи порог
    (цель «дух скипетра от 120», at_step: floors), а берёт его только одна из двух вещей, решает так же, на своём
    месте в порядке списка, — порогом, а не мерой разницы: 123 против 100 при пороге 120 — это цель плана, которая
    есть и которой не станет. (2) Статы «складываются» — в общий счёт, каждый долей лучшего аффикса; свойство самой
    вещи (броня доспеха, энергощит тиары) — той же меркой (own_unit); рядом с «Уроном оружия» уровень умений и крит —
    прибавкой к урону героя (hero: worth), а сам он другой на ARM_NOTED процентов — уже разница. (3) Вещи почти равны — ничто не решило, счёт
    меньше NEAR — и базы у них разного рода: лучше та, чья база ближе к роду, который план ждёт в слоте (строка kind:
    want — род по плану, now и new — роды баз надетой и новой вещи, decides — она и решила). (4) Выше всё равно —
    решает «если остальное равно»: её статы и излишек статов с порогом сверх порога (программа стат только
    понижает), той же меркой, суммой (tie — её счёт, byTie — она и решила). (5) Вещи разной редкости, и вещь
    побогаче не выиграла: тот же расчёт ещё раз, вещь попроще — с защитой базы вещи побогаче (on_base), кто бы из них
    ни был надет («туда» и «обратно» — одна пара чисел); выиграла в нём вещь побогаче — ответ её (byEven), строки первого
    расчёта ничего не решали. У плана без списков (этап прежнего вида)
    вместо верхней группы — редкие статы слота (is_rare), «если остальное равно» нет, излишек не стоит ничего.

    Возвращает verdict (better / worse / same / worn — это и есть надетая вещь), lines — строки статов,
    которые на вещах разные (и верхней группы, если они есть): сначала база, потом верхняя группа, потом
    «складываются», потом «если остальное равно», в порядке списка; now и new — числа на надетой и на новой вещи,
    d — разница в долях лучшего аффикса (с учётом порога), tie — разница излишка сверх порога (в «если остальное
    равно»), group — группа стата в списке слота (order / sum / tie), n — номер стата в верхней группе (его
    показывают вместо слова «редкий»), cls — base / scarce / floor / need / grow / over (сверх порога и до, и после;
    floor — порог автора берёт только одна из вещей, floor — сам этот порог),
    hero и heroNew — стат героя до и после (у стата с порогом; noRunes — без вставок этого слота, когда
    они этот стат дают), cap, minor — разница мелкая (меньше TIE), decides — эта строка решила ответ.
    score — общий счёт «складываются»; tie — счёт «если остальное равно»; byTie — он и решил; empty — в действующем
    списке слота нет ни одного стата (на этом слоте ничего не ищут); up и down — сколько строк заметно лучше
    и хуже; same — статы билда, одинаковые на обеих вещах. runes — None, если вставок нет ни на одной из двух вещей; иначе
    now и new — что они дают надетой и новой вещи ([{id, short, value, unit}]), sockets — гнёзд
    у надетой и у новой, verdict — ответ с тем, что вставлено сейчас, если он не такой, как без вставок.
    even — у вещей разной редкости ответ при одной защите баз ({verdict, score, by — стат, который в нём
    решил}), иначе None; byEven — он и дал ответ; basis — «better», когда новая вещь проще надетой и
    проиграла только потому, что защита её базы в зачёт не пошла: её стоит оставить под крафт. turned — какие статы герой
    и до замены, и после неё целиком превращает в другой: {какой: в какой} (heromodel.turned_whole); таких нет — поля нет.

    hero — то, что у героя не с надетого (heromodel.context: дерево, Восхождение, награды, уровень, атрибуты, штраф
    актов). С ним числа героя — итог стата, как его считает игра (heromodel.totals), и у стата, который модель
    считает иначе суммы (здоровье, ЭЩ, броня, дух…, heromodel.modelled), разница меряется итогом героя: плоская
    прибавка — с «увеличениями» героя, процент на вещи («12% увеличение максимума ЭЩ» на амулете) — от его плоской
    суммы; строка такого стата несёт hero, heroNew, а процент вещи — pct, pctNew. byHero у строки — True: стат герою
    вещи дают не только своими числами: он приходит от другого числа вещи («+1 к уклонению за каждые 1 энергетического щита
    на надетом шлеме», heromodel.feeds), делается из другого стата («5% максимума здоровья превращается в ЭЩ»,
    heromodel.turned) или даётся строкой слоя («на 24% больше брони от надетого нательного доспеха» монеты), —
    now и new — числа самого стата на вещах (хоть 0 и 0), разница — hero и heroNew. Без hero — прежний счёт: сумма вещей и extra.

    limits — пределы статов для оценки (limits.Prep.ahead: дух — сколько занимают умения, атрибуты — сколько требуют вещи и
    камни; наибольшая потребность от шага до конца этапа). Стат с пределом считается, как стат с порогом: часть до предела — в группе стата, излишек сверх — в «если
    остальное равно»; у строки limit — сам предел, hero и heroNew — число героя до и после. Порог (cap) у стата есть — он и
    действует. Без limits — как прежде: пределы только у сопротивлений.

    Свойство без числа (flag; one_is_enough) меряется героем, а не предметом: есть ли оно у него со всем остальным надетым и
    деревом до замены и после неё. Монета с «Физический урон от ударов удачлив» против монеты с уроном, когда такая же
    лежит в другой ячейке, — потеря урона, а не обмен: у строки свойства разницы нет (d и delta — 0). Чисел героя и порога
    у такой строки нет и тогда, когда план записал ему порог.

    prep — то, что зовущий много сравнений подряд (крафт) считает один раз на свой счёт и что живёт только этот счёт:
    {passport — предмет → паспорт (itemstats.passport), bare — паспорт → он же без вставок (itemstats.bare), totals —
    пары (паспорт, класс) → итоги модели героя (heromodel.totals с этим hero), lean — True: «как база» (basis), ответ со
    вставками (runes), чем решено (by) и имя надетого (worn) не считать — их читает только шапка окна, ответ и строки те же; direct —
    True: ответа «при одной защите баз» (even) не считать — прямое сравнение, разница баз не стирается (крафт: «слабее базы, что падает сейчас»,
    задание 16); slot — память постоянного у места (_once): prep с ней живёт, пока план, герой и надетое те же}. Ответ с prep тот же,
    что без него (кроме direct); без prep всё считается здесь, как прежде.

    prior — (ответ сравнения той же надетой с другой вещью-«родителем», сам родитель); у сравнений крафта (prep lean)
    строки статов, где новая вещь и родитель дают одно и то же (stat_changes), — из ответа родителя: строка стата
    считается только из чисел своего стата. Ответ тот же, что без prior.

    gone — места памяти надетого, чьи вещи уходят вместе с вещью слота (вторая рука, когда в основную встаёт двуручное:
    hands.py): новая вещь меряется против ПАРЫ — числа «было» и итоги героя до замены с ними, после — без них.
    """
    prep = prep or {}
    passport = prep.get('passport') or (lambda it: itemstats.passport(cat, it))
    bare_of = prep.get('bare') or itemstats.bare
    totals = prep.get('totals') or (lambda pairs: heromodel.totals(cat, hero, pairs))
    table = ((cat or {}).get('stats') or {}).get('stats')
    want = wanted(plan)
    lst = slot_list(plan, slot)
    new = passport(item)
    if not table or new is None or (lst is None and not want):
        return None
    entry = (worn or {}).get(key)
    old = (passport(entry['item']) if entry else None) or EMPTY
    setup = prep.get('slot')
    once = _once(setup, slot, key)
    keys = once('keys', (plan,), lambda: hero_keys(plan))
    cls_old, cls_new = (hands.held(cat, (it or {}).get('cls_id'), key) for it in ((entry or {}).get('item'), item))
    # Бонусы предмета этого места достаются не герою (узел: «Все бонусы от надетого амулета применяются к вашим приспешникам
    # вместо вас», hands.away): герою любой такой предмет — ноль, а выбирать его игроку всё равно. Ответ — по числам самих
    # предметов: без героя, остального надетого, порогов и пределов.
    alone_hero = hero if hands.away(cat, cls_new or cls_old, hero) else None
    alone = alone_hero is not None
    if alone:
        hero, limits, extra = None, None, {}
    # что уходит вместе с ней (вторая рука при двуручном) — как есть, со вставками: оно уходит целиком
    gone = [k for k in gone or () if k != key and k in (worn or {})]
    left = [(passport(worn[k]['item']) or EMPTY, hands.held(cat, worn[k]['item'].get('cls_id'), k)) for k in gone]
    # остальные вещи героя — как есть: их вставки на месте и в порог сопротивлений идут
    them_at = [k for s, k in keys.items() if k in (worn or {}) and s != slot and k != key and k not in gone and not alone]
    them = [worn[k]['item'] for k in them_at]
    # Доля бонусов (hands.shares: фокус при посохе — «Орудия власти»; колчан, кольца и амулет — узлы, самоцветы, пояс и лук
    # с «увеличением бонусов от надетого …»): числа героя — паспорта с долей (hands.take). «Было» — надетое: остальное, вещь
    # слота и то, что уходит с ней; «стало» — остальное и новая вещь. Доля остального — по надетому (s_them: посох в
    # основной надет), у места она постоянна (крафт помнит её в setup); вещь остального, чья доля с новой вещью другая
    # (посох сменяют не посохом, фокус остаётся; новый пояс усиливает кольцо), — ниже, moved.
    them_cls, them_p = once(('them', *them_at), them, lambda: (
        [hands.held(cat, worn[k]['item'].get('cls_id'), k) for k in them_at], [passport(it) or EMPTY for it in them]))
    n_them = len(them)
    now_set = list(zip(them_p, them_cls)) + ([(old, cls_old)] if entry else []) + left
    new_set = list(zip(them_p, them_cls)) + [(new, cls_new)]

    def shares_of(pairs):
        return hands.shares(cat, [c for _, c in pairs], hero, [p for p, _ in pairs])
    s_now, s_new = shares_of(now_set), shares_of(new_set)
    s_them = s_now[:n_them]
    s_old = s_now[n_them] if entry else None
    s_left = s_now[n_them + (1 if entry else 0):]
    old, new = hands.take(cat, old, s_old, hero), hands.take(cat, new, s_new[n_them], hero)
    left = [(hands.take(cat, p, s, hero), c) for (p, c), s in zip(left, s_left)]
    # доля вещи самого слота: мера лучшего аффикса слота (unit_of, inc_unit, own_unit…) — той же долей и тем же правилом
    # числа (itemstats.share_number: уровень — не ниже 1), так разница двух фокусов в мерах та же, что без доли
    slot_s = s_new[n_them] or s_old

    def slot_measure(sid, u):
        return itemstats.share_number(cat, sid, u, slot_s[0], slot_s[1]) if slot_s and u else u
    # крафт (prep с ключом slot): у места на весь счёт постоянны остальное надетое, где какой стат бывает, номера статов,
    # редкость статов и суммы остального надетого — раз на место (остальное надетое сверяется по самим предметам)
    hit = setup.get((slot, key)) if setup is not None else None
    if (hit is not None and len(hit['them']) == len(them) and all(x is y for x, y in zip(hit['them'], them))
            and hit['shares'] == s_them):
        others_cls, where, numbers, rares, acc = hit['others_cls'], hit['where'], hit['numbers'], hit['rares'], hit['acc']
        sides = hit['sides']
    else:
        others_cls = [(hands.take(cat, p, s, hero), c) for p, c, s in zip(them_p, them_cls, s_them)]
        where = carriers(cat, plan)
        numbers = order_numbers(where, plan, slot)
        rares, acc = {}, _sums_start([p for p, _ in others_cls])
        # сторона надетой: паспорт -> (он, суммы с ним, итоги героя с ним); вставки паспорта -> (он, вставки)
        sides = {'now': {}, 'ins': {}} if setup is not None else None
        if setup is not None:
            setup[(slot, key)] = {'them': them, 'shares': s_them, 'others_cls': others_cls, 'where': where, 'numbers': numbers,
                                  'rares': rares, 'acc': acc, 'sides': sides}

    def rest_of(before, after):
        """Остальное надетое по его долям до замены (before) и после неё (after): (чья доля та же, начало их сумм, что уходит
        вместе с вещью слота, что приходит с новой) — [(паспорт, класс)]. Вещь остального, чья доля с новой вещью другая (moved:
        посох в основной сменяют не посохом, а фокус во второй руке остаётся — его доля была 0,5, станет 1), «было» — её
        паспорт с долей надетого, как то, что уходит (leave), «стало» — с долей нового набора (arrive): новая вещь
        меряется против пары, как при двуручном (gone)."""
        still, out, come = [], [], []
        for p, c, a, b in zip(them_p, them_cls, before, after):
            for box, s in ((still, a),) if a == b else ((out, a), (come, b)):
                box.append((hands.take(cat, p, s, hero), c))
        return still, _sums_start([p for p, _ in still]), left + out, come
    leave, arrive = left, []
    moved = [i for i in range(n_them) if s_them[i] != s_new[i]]
    if moved:
        others_cls, acc, leave, arrive = rest_of(s_them, s_new)
    worn_stats = old['stats']       # что даёт надетая вещь как есть, со вставками: атрибуты героя (hero_attr) — с ней
    if leave:
        worn_stats = passport_sums([old] + [p for p, _ in leave])

    def inserts_of(p):
        """Вставки паспорта (itemstats.inserts) — у места раз на паспорт."""
        if sides is None:
            return itemstats.inserts(p)
        got = sides['ins'].get(id(p))
        if got is None or got[0] is not p:
            got = sides['ins'][id(p)] = (p, itemstats.inserts(p))
        return got[1]
    # строки «от числа на надетом предмете», что действуют у героя с любой из двух вещей: {стат: [(число, классы, правило,
    # число строки)]} — с ними стат меняется, хотя на самих вещах его нет («Маска уловки»: щит шлема — уклонение героя)
    mine = [(old, cls_old), (new, cls_new)] + leave + arrive

    def links(every):
        """fed и turned: статы, что у героя делаются из другого стата («5% максимума здоровья превращается в ЭЩ»)."""
        return heromodel.feeds(cat, hero, every) if hero is not None else {}, heromodel.turned(cat, hero, every)
    if hero is None:
        fed, turned = links([])
    elif moved or any(heromodel.binds(p) for p, _c in mine):
        fed, turned = links(others_cls + mine)
    else:
        fed, turned = once('links', (others_cls,), lambda: links(others_cls))       # своих таких строк у обеих вещей нет
    # на сколько процентов новый набор повышает атрибуты больше прежнего («8% увеличение силы»): предел атрибута (_limited)
    ups_was, ups_now = (heromodel.attr_pct(cat, x) for x in ([(old, cls_old)] + leave, [(new, cls_new)] + arrive))
    ups = {a: ups_now[a] - ups_was[a] for a in heromodel.ATTRS}
    names = _names(cat, lang)
    # крафт (prep lean): строки статов, где новая вещь и родитель (prior) дают одно и то же, — из ответа родителя (та же
    # надетая, то же остальное надетое, тот же класс и база, те же вставки, без превращений статов); raw — строки этого
    # ответа по статам для следующих
    reuse, raw = None, ({} if prep.get('lean') and not leave and not arrive else None)
    if prior is not None and raw is not None:
        p_res, p_item = prior
        raw0 = (p_res or {}).get('_raw')
        if (raw0 is not None and raw0['ref'] is (entry or {}).get('item') and len(raw0['them']) == len(them)
                and all(x is y for x, y in zip(raw0['them'], them))
                and all(p_item.get(k) == item.get(k) for k in ('cls_id', 'base_en', 'base_id', 'base', 'tags'))):
            p0 = passport(p_item)
            if p0 is not None:
                p0 = hands.take(cat, p0, s_new[n_them], hero)       # родитель того же класса — той же долей, что новая
            ch = stat_changes(bare_of(p0), bare_of(new), fed, cls_new, turned) if p0 is not None else None
            if ch is not None:
                reuse = (raw0['lines'], ch, p0)
    # пороги автора у вещи этого места: стат -> [min] (at_step: floors)
    floors = {}
    for f in (plan.get('floors') or {}).get(key) or ():
        floors.setdefault(f['stat'], []).append(f['min'])
    # у вещи без вставок, взятой целиком, снимать нечего
    gives_old, gives_new = inserts_of(old), itemstats.inserts(new) if new.get('runes') or s_new[n_them] else {}
    if reuse is not None and inserts_of(reuse[2]) != gives_new:
        reuse = None            # вставки родителя другие — строки всех статов заново
    # статы, которые вставки этих двух вещей дают герою строками слоёв («+1 к здоровью за каждые 8 брони на надетом шлеме»)
    rune_layers = {x['stat'] for p in (old, new) for x in p.get('layered') or () if x['src'] == 'rune'}

    def rune_made(sid):
        """Меняют ли вставки этого слота стат героя: своим числом, строкой слоя, числом, от которого его даёт узел (fed), или
        статом, из которого узел его делает (turned)."""
        return (any(x in rune_layers for x in [sid] + turned.get(sid, [])) or
                any(g.get(x) for g in (gives_old, gives_new) for x in heromodel.sources(sid, fed, turned, cls_new or cls_old)))
    pair = [it for it in ((entry or {}).get('item'), item) if it]
    own_units = {}
    # сколько урона герою даёт единица стата на оружии этого слота (heromodel.context, поле worth: сервер)
    worth = ((hero or {}).get('worth') or {}).get(slot) or {}
    arm = next((sid for sid, v in worth.items() if v > 0 and (table.get(sid) or {}).get(weapondmg.KEY)), None)

    def own_measure(sid):
        """Мера свойства самой вещи — одна на оба расчёта (без вставок и «как есть»)."""
        if sid not in own_units:
            own_units[sid] = own_unit(cat, sid, pair, ilvl)
        return own_units[sid]

    # База по плану: род базы, который слот ждёт на этом шаге (описание слота: «Helmet int_armour»), и
    # насколько ему отвечают базы надетой и новой вещи. Строка есть, только когда они отвечают по-разному.
    spec = next((s.get('gear') for s in plan.get('slots') or [] if s['id'] == slot), None)
    planned = gamedata.spec_parts(spec)[1] if spec else None
    kind = None
    if planned and entry:
        fit_old, fit_new = base_fit(cat, planned, entry['item'].get('tags')), base_fit(cat, planned, item.get('tags'))
        if fit_old != fit_new:
            # задание 15, Б, слово автора 01.12: в счёт не идёт (d — 0); решает, только когда остальное почти равно, —
            # направлением близости рода к плановому (новый − надетый); близость равна — «совпала / не совпала», как в
            # сборке 44
            near_old, near_new = base_near(cat, planned, entry['item'].get('tags')), base_near(cat, planned, item.get('tags'))
            w = round(near_new - near_old, 2)
            kind = {'id': 'kind', 'name': tr('База по плану'), 'short': tr('База'), 'unit': '', 'cap': None, 'cls': 'kind',
                    'want': planned, 'now': kind_of(cat, entry['item'].get('tags')), 'new': kind_of(cat, item.get('tags')),
                    'delta': (1 if w > 0 else -1) if w else (1 if fit_new > fit_old else -1), 'd': 0,
                    'near': [round(near_old, 2), round(near_new, 2)]}

    # Вещи разной редкости (белая, синяя, жёлтая): защита базы вещи попроще не перевешивает вложенное в другую.
    # Броня, уклонение и энергощит базы — то, за что базу берут под крафт; пока в неё не вложены аффиксы, лучше
    # вещи с аффиксами она не считается. Поэтому, когда вещь побогаче по обычному ответу не выиграла, вещи
    # сравниваются ещё раз тем же порядком (база по имени, редкие статы, счёт) — вещь попроще с защитой базы вещи
    # побогаче, кто бы из них ни был надет (on_base), всё остальное как есть. Выиграла вещь побогаче, когда защита баз одна, — ответ её. Иначе — как
    # у вещей одной редкости: белый амулет с перламутром (все сопротивления) честно лучше синего с одной силой,
    # белое кольцо с сапфиром — жёлтого, у которого полезно билду только встроенное, синие сапоги со скоростью —
    # жёлтых без неё.
    ranks = (INVESTED.get((entry or {}).get('item', {}).get('rarity')), INVESTED.get(item.get('rarity')))
    mixed = entry is not None and None not in ranks and ranks[0] != ranks[1]
    rich = ('better' if ranks[1] > ranks[0] else 'worse') if mixed else None    # ответ, когда выигрывает вещь побогаче
    even = None         # ответ при одной защите баз (вещи разной редкости) — считается ниже, когда judge уже есть

    def decide(old, new, stripped, reuse=None, raw=None):
        """Ответ по паспортам надетой и новой вещи: (verdict, lines, score, same, how, tie) — how: 'kind' — решила
        база по плану, 'tie' — решила «если остальное равно», 'even' — решил ответ при одной защите баз, None —
        строки."""
        verdict, lines, score, same, tie = judge(old, new, stripped, reuse, raw)
        # смешанный обмен, что MIXED объявил равенством, решает база по плану при любом счёте (задание 24, часть В)
        verdict, by_kind = settle(kind, verdict, lines, 0.0 if mixed_same[0] else score)
        by_tie = False
        if not by_kind:
            verdict, by_tie = last(verdict, lines, tie)
        if even is not None and verdict != rich and even['verdict'] == rich:
            return rich, lines, score, same, 'even', tie
        return verdict, lines, score, same, 'kind' if by_kind else 'tie' if by_tie else None, tie

    mixed_same = [False]    # judge: смешанный обмен правило MIXED объявило равенством (decide: его решает база по плану)
    frame = []              # judge: строка «База» основного счёта — для by_rows
    seq = once('seq', (plan,), lambda: with_beside(cat, slot_seq(plan, slot)))       # статы, чьи строки сравнивают

    def judge(old, new, stripped, reuse=None, raw=None, rest=(others_cls, acc, leave, arrive)):
        """Ответ по паспортам надетой и новой вещи, без базы по плану и «если остальное равно»: (verdict, lines,
        score, same, tie) — tie: счёт «если остальное равно» (решает его decide, last). reuse — (строки родителя по
        статам, статы, где вещи различаются): строки остальных статов — родителя; raw — сюда строки по статам; rest —
        остальное надетое (rest_of)."""
        others_cls, acc, leave, arrive = rest
        mixed_same[0] = False
        got = sides['now'].get(id(old)) if sides is not None and not leave else None
        if got is not None and got[0] is old:
            sums_now, tot_now = got[1], got[2]
        else:
            sums_now = _sums_more(acc, ([old] if entry else []) + [p for p, _ in leave])
            tot_now = totals(others_cls + ([(old, cls_old)] if entry else []) + leave) if hero is not None else None
            if sides is not None and not leave:
                sides['now'][id(old)] = (old, sums_now, tot_now)
        sums_new = _sums_more(acc, [new] + [p for p, _ in arrive])
        tot_new = totals(others_cls + [(new, cls_new)] + arrive) if hero is not None else None

        def hero_unit(sid, unit, own):
            """Мера стата sid в числах героя: лучший плоский аффикс (unit) — с «увеличениями» героя (и вещи этого класса, если
            стат — её собственное число: own), лучший процент на этом слоте — от плоской суммы героя, лучшее «больше» на этом
            слоте — от всего итога героя до вычетов (столько прибавит ещё один множитель); больший из них."""
            t = tot_now[sid]
            factor = heromodel.own_mult(t, cls_new or cls_old) if own else t['mult']
            top_pct = slot_measure(None, inc_unit(where, sid, slot, ilvl))
            top_more = slot_measure(None, more_unit(where, sid, slot, ilvl))
            cands = [(unit or 0) * factor, (top_pct or 0) * t['flat'] * t['more'] / 100.0,
                     (top_more or 0) * t['whole'] / 100.0]
            # стат приходит и от числа вещи (fed): лучший аффикс этого числа — ставкой строки, тоже с «увеличениями» героя
            cands += [heromodel.rate(rule, v) * (slot_measure(of, own_measure(of)) or 0) * t['mult']
                      for of, on, rule, v in fed.get(sid) or () if of in table and (cls_new or cls_old) in on]
            cands = [x for x in cands if x > 0]
            return max(cands) if cands else None

        def pool_unit(sid):
            """Мера стата sid для стата того же запаса (beside): она же, что у его собственной строки."""
            own = _own(dict(table[sid], _id=sid), old, new)
            unit = slot_measure(sid, own_measure(sid) if own else unit_of(where, sid, slot, ilvl))
            return (hero_unit(sid, unit, own) if tot_now is not None else unit) or 0

        def traded(near, useful):
            """Вес перемены useful стата того же запаса (beside): точка, что встала вместо точки соседа из списка слота (near — их меры),
            весит столько же, сколько она: такой обмен ответа не меняет. Остальное —
            по большей из мер: не тяжелее точки ни того, ни другого."""
            out, rest = 0.0, abs(useful)
            for x, unit in near.items():
                if unit and any(w['id'] == x for w, _g in seq):
                    gave = ((tot_new[x]['total'] or 0) - (tot_now[x]['total'] or 0) if tot_now is not None else
                            sums_new.get(x, 0) - sums_now.get(x, 0))
                    swap = min(rest, abs(gave)) if gave * useful < 0 else 0
                    out, rest = out + swap / unit, rest - swap
            return (out + rest / max(near.values())) * (1 if useful > 0 else -1)
        first, rare, common, low, same = [], [], [], [], []
        if base and base.get('delta'):
            first.append({'id': 'base', 'name': tr('База'), 'short': tr('База'), 'unit': '', 'cap': None, 'cls': 'base',
                          'now': base.get('now'), 'new': base.get('new'), 'delta': base['delta'], 'd': base['delta'],
                          'minor': False})
        for w, grp in seq + [({'id': sid}, None if lst is None else 'sum') for sid in floors
                             if not any(x['id'] == sid for x, _ in seq)]:
            sid = w['id']
            if sid not in table:
                continue
            if reuse is not None and sid in reuse[0] and reuse[1].isdisjoint([sid] + (table[sid].get('beside') or [])):
                kept = reuse[0][sid]
                if raw is not None:
                    raw[sid] = kept
                if kept[0] == 'same':
                    same.append(sid)
                elif kept[0] != 'skip':
                    (rare if kept[0] == 'rare' else low if kept[0] == 'low' else common).append(dict(kept[1]))
                continue
            st = dict(table[sid], _id=sid)
            a = old['stats'].get(sid, 0) + sum(p['stats'].get(sid, 0) for p, _ in leave)
            b = new['stats'].get(sid, 0) + sum(p['stats'].get(sid, 0) for p, _ in arrive)
            # слои модели героя на вещах: «12% увеличение максимума ЭЩ» на амулете — не число вещи, а процент героя
            la, lb = dict(heromodel.item_layers(old, sid)), heromodel.item_layers(new, sid)
            for p, _ in leave:
                for layer, v in heromodel.item_layers(p, sid).items():
                    la[layer] = la.get(layer, 0) + v
            if arrive:
                lb = dict(lb)
                for p, _ in arrive:
                    for layer, v in heromodel.item_layers(p, sid).items():
                        lb[layer] = lb.get(layer, 0) + v
            if st.get(weapondmg.KEY) and weapondmg.seen(a) == weapondmg.seen(b):
                b = a           # урон оружия, что игрок видит одним числом, — один и тот же
            scarce = rares[sid] if sid in rares else rares.setdefault(sid, not w.get('beside') and is_rare(where, sid, slot))
            # порог автора, который берёт только одна из вещей (из нескольких таких — самый высокий)
            crossed = max((m for m in floors.get(sid, ()) if (a >= m) != (b >= m)), default=None)
            # Строка нужна, когда стат на вещах разный — или у героя он разный из-за другого: числа вещи, от которого его даёт
            # узел дерева (fed), или стата, из которого узел его делает (turned).
            # Одинаковый обычный стат решению не помогает (он остаётся в паспорте вещи); одинаковый редкий показываем: видно,
            # что главное то же самое.
            by_hero = (sid in fed and tot_now[sid]['byItem'] != tot_new[sid]['byItem']
                       or sid in turned and tot_now[sid]['came'] != tot_new[sid]['came'])
            if a == b and la == lb and not (by_hero and tot_now[sid]['total'] != tot_new[sid]['total']) and not (scarce and a):
                if a or la:
                    same.append(sid)
                if raw is not None:
                    raw[sid] = ('same' if (a or la) else 'skip', None)
                continue
            cap = None if alone else w.get('cap', st.get('cap'))
            if tot_now is not None and 'cap' not in w and (tot_now.get(sid) or {}).get('cap') is not None:
                cap = tot_now[sid]['cap']        # порог с прибавками к нему (максимум сопротивления) — у героя
            model = tot_now is not None and heromodel.modelled(cat, sid)
            ln = {'id': sid, 'now': _num(a), 'new': _num(b), 'unit': st.get('unit') or '', 'cap': cap}
            if st.get(weapondmg.KEY):
                # урон оружия (arm): у края строки — на сколько процентов он другой, по тем же числам, что в строке
                ln['now'], ln['new'], ln['arm'] = weapondmg.seen(a), weapondmg.seen(b), True
                if ln['now'] > 0 and ln['new'] > 0:
                    ln['rel'] = int(round((ln['new'] / float(ln['now']) - 1) * 100))
            pa, pb = la.get(('inc', None), 0), lb.get(('inc', None), 0)
            if pa or pb:
                ln['pct'], ln['pctNew'] = pa, pb
            if by_hero or la != lb:
                # разницу делают не только числа вещей в строке: fed, turned, строки слоёв («больше», «увеличение брони от
                # надетого нательного доспеха») — на странице стрелка числом героя
                ln['byHero'] = True
            ln['name'], ln['short'] = names.get(sid) or (sid, sid)
            if st.get('flag'):
                ln['flag'] = True       # свойство без числа: на странице — стрелка вместо «нет → 1»
            # стат, у которого меньше — лучше (время восстановления флакона: less таблицы статов), меряется наоборот
            useful = a - b if st.get('less') else b - a
            over = False
            spare = 0           # излишек сверх порога (у плана со списками он — в «если остальное равно»)
            ha = hb = None
            bound = cap
            if one_is_enough(st):
                # есть у героя или нет — со всем остальным надетым и деревом; порога у такого свойства нет, даже записанного
                bound = ln['cap'] = None
                if tot_now is not None:
                    was, then = tot_now[sid]['total'], tot_new[sid]['total']
                else:
                    was, then = sums_now.get(sid, 0) + extra.get(sid, 0), sums_new.get(sid, 0) + extra.get(sid, 0)
                useful = _there(was) - _there(then) if st.get('less') else _there(then) - _there(was)
            elif cap is not None:
                if tot_now is not None:
                    ha, hb = tot_now[sid]['total'] or 0, tot_new[sid]['total'] or 0
                else:
                    ha = sums_now.get(sid, 0) + extra.get(sid, 0)
                    hb = sums_new.get(sid, 0) + extra.get(sid, 0)
            else:
                # предел шага (дух, атрибуты) — тем же кодом, что порог
                m = tot_now is not None and tot_now[sid]['total'] is not None and tot_new[sid]['total'] is not None
                bound, ha, hb = _limited(hero, sid, limits, (a, tot_now[sid]['total'] if m else None, worn_stats.get(sid, 0)),
                                         (b, tot_new[sid]['total'] if m else None, worn_stats.get(sid, 0)),
                                         sums_now.get(sid, 0), sums_new.get(sid, 0), extra, ups)
                if bound is not None:
                    ln['limit'] = bound
            if cap is not None and tot_now is not None and 'cap' not in w and ('capSet', None) in {**la, **lb}:
                # «Ваш максимум сопротивлений: 78%» на одной из вещей: порог с новой другой. Строка — о том, что у героя
                # работает: 80 при пороге 75 и 80 при пороге 78 — это 75 и 78
                then = tot_new[sid]['cap']
                if then != cap:
                    ha, hb, ln['cap'], bound = min(ha, cap), min(hb, then), then, max(cap, then)
            if bound is not None:
                ln['hero'], ln['heroNew'] = _num(ha), _num(hb)
                # числа героя — без вставок этого слота: с тем, что видно в окне героя, они не сойдутся
                ln['noRunes'] = bool(stripped and rune_made(sid))
                useful = min(hb, bound) - min(ha, bound)
                over = ha >= bound and hb >= bound
                if lst is not None:
                    spare = max(hb - bound, 0) - max(ha - bound, 0)
            elif model and tot_now[sid]['total'] is not None and tot_new[sid]['total'] is not None:
                # итог героя: плоское — с его «увеличениями» и «more», процент вещи — от его плоской суммы
                ha, hb = tot_now[sid]['total'], tot_new[sid]['total']
                ln['hero'], ln['heroNew'] = _num(ha), _num(hb)
                ln['noRunes'] = bool(stripped and rune_made(sid))
                # барьер, который урон обходит (idle), не защищает: в строке он есть, в счёте его нет
                useful = (0 if tot_new[sid].get('idle') else hb) - (0 if tot_now[sid].get('idle') else ha)
            eff_unit = None
            if bound is None and model and ha is not None and hb is not None and st.get('effect') and (hero or {}).get('level'):
                # задание 15, А: броня — тем, что она делает на уровне героя: прирост оценочного снижения физического урона
                # (пункты процента) мерой пунктов сопротивления на этом слоте; вся броня героя до и после
                da, db = hit_reduction(st, ha, hero['level']), hit_reduction(st, hb, hero['level'])
                ru = slot_measure(None, res_unit(where, slot, ilvl))
                if da is not None and db is not None and ru:
                    useful, eff_unit = db - da, ru
                    # на странице — как в окне персонажа: проценты, округлённые вверх; вес — по неокруглённым
                    ln['dr'] = [shown_reduction(da), shown_reduction(db)]
            # Мера: доля лучшего аффикса стата на таком слоте. У свойства самой вещи (броня доспеха, дух
            # скипетра) аффикс меняет вещь, а не героя, — мера та же по смыслу: сколько прибавит свойству
            # лучший один аффикс на такой базе (own_unit). Данных о таких аффиксах нет — доля этого стата
            # у героя со всех вещей.
            own = _own(st, old, new)
            unit = slot_measure(sid, own_measure(sid) if own else unit_of(where, sid, slot, ilvl))
            if arm and sid != arm and sid in worth and not scarce and own_measure(arm):
                # стат, что и сам меняет урон героя (уровень умений, крит): его лучший аффикс — не мера рядом с уроном
                # оружия, чей лучший аффикс прибавляет герою в разы больше. Мера — прибавкой к урону героя: столько стата, сколько
                # даёт её лучший аффикс урона оружия (invest.Damage.worth); урона не прибавляет — разницы нет
                unit = own_measure(arm) * worth[arm] / worth[sid] if worth[sid] > 0 else float('inf')
            if st.get('granted'):
                unit = 1        # уровень дарованного умения: каждый уровень — разница (у умения ~15% его урона)
            if model and cap is None and ha is not None:
                unit = hero_unit(sid, unit, own)
            near = {x: pool_unit(x) for x in st.get('beside') or () if x in table}
            if eff_unit is not None:
                unit = eff_unit
            big = unit or max(abs(x) for x in (ha if ha is not None else sums_now.get(sid, 0),
                                                hb if hb is not None else sums_new.get(sid, 0), a, b))
            d = useful / big if big else 0
            if any(near.values()):
                d = traded(near, useful)        # аффиксов на барьер в игре нет: точка его — точка того же запаса
            if alone and la != lb:
                # итога героя нет (бонусы предмета — не ему): процент на предмете — долей лучшего процента на таком слоте
                useful = d = d + layers_apart(la, lb, {'inc': inc_unit(where, sid, slot, ilvl), 'more': more_unit(where, sid, slot, ilvl)},
                                              st.get('less'))
            ln['d'] = round(d, 2)
            if abs(ln.get('rel') or 0) >= ARM_NOTED and abs(ln['d']) < TIE:
                ln['d'] = TIE if useful > 0 else -TIE
            if spare:
                ln['tie'] = round(spare / big, 2) if big else 0
            ln['delta'] = (useful > 0) - (useful < 0)
            ln['minor'] = bool(ln['delta']) and abs(ln['d']) < TIE      # разница есть, но мелкая: на странице не горит
            # сверх порога или предела на обеих вещах — излишек, даже у стата верхней группы: программа его понизила, он —
            # в «если остальное равно» (spare) и, когда решил он, обведён (last)
            ln['cls'] = 'over' if over else 'scarce' if scarce else 'need' if bound is not None else 'grow'
            if scarce:
                ln['n'] = numbers.get(sid)
            if grp is not None:
                ln['group'] = 'order' if scarce else 'tie' if grp == 'tie' else 'sum'
            if crossed is not None:
                # Порог автора берёт только одна из вещей: строка встаёт к верхней группе на месте своего стата и
                # решает, как она, — но не мерой разницы, а самим порогом («дух скипетра от 120»: 123 против 100).
                ln.update(floor=_num(crossed), delta=1 if b > a else -1, minor=False, cls='floor')
            group = 'rare' if scarce or crossed is not None else 'low' if grp == 'tie' else 'common'
            (rare if group == 'rare' else low if group == 'low' else common).append(ln)
            if raw is not None:
                raw[sid] = (group, dict(ln))
        if raw is not None and not frame:
            frame.append([dict(ln) for ln in first])
        lines = first + rare + common + low     # внутри каждой группы — порядок списка
        verdict, score, tie, mixed_same[0] = tally(lines)
        return verdict, lines, score, same, tie

    bare_old, bare_new = bare_of(old), bare_of(new)

    def even_of():
        # без вставок: ответ, счёт и стат, который решил. Защиту базы вещи побогаче получает вещь попроще, кто бы из них
        # ни был надет (поправка 7 ведущей): «туда» и «обратно» — одна пара чисел, ответы — зеркальные
        if rich == 'worse':     # надета вещь побогаче: новая — с защитой базы надетой
            v, ls, s, _, t = judge(bare_old, on_base(cat, entry['item'], bare_old, item, bare_new), True)
        else:                   # новая побогаче: надетая — с защитой базы новой
            v, ls, s, _, t = judge(on_base(cat, item, bare_new, entry['item'], bare_old), bare_new, True)
        v = last(v, ls, t)[0]
        return {'verdict': v, 'score': round(s, 2), 'by': next((ln['id'] for ln in ls if ln.get('decides')), None)}
    # крафт (lean) поле even не читает: ответ при одной защите баз считается, только когда может сменить ответ (основной
    # ответ — не тот, что у вещи побогаче); ответ и строки те же, что при счёте заранее
    lazy = mixed and not prep.get('direct') and bool(prep.get('lean'))
    if mixed and not prep.get('direct') and not lazy:
        even = even_of()
    verdict, lines, score, same, how, tie = decide(bare_old, bare_new, True, reuse, raw)
    if lazy and verdict != rich:
        even = even_of()
        if even['verdict'] == rich:
            verdict, how = rich, 'even'
    by_kind = how == 'kind'
    if how == 'even':
        # ответ дал второй расчёт: строки первого его не решали (броня базы, которая «решила» бы, — как раз то,
        # что в зачёт не пошло), обводить их нечего
        for ln in lines:
            ln.pop('decides', None)
    # Как база: новая вещь проще надетой, надеть её сейчас не стоит, а база у неё лучше — её стоит оставить под
    # крафт. Сравниваются одни базы — какими были бы обе вещи белыми (base_only), с базой по имени из плана и, когда
    # базы почти равны, с родом, который план ждёт в слоте. Сказано рядом с ответом, только когда «лучше».
    basis = None
    if rich == 'worse' and verdict != 'better' and not prep.get('lean'):
        white_old, white_new = base_only(cat, entry['item'], bare_old), base_only(cat, item, bare_new)
        rest = (others_cls, acc, leave, arrive)
        if old.get('boosts') or new.get('boosts'):
            # белыми обе вещи бонусов других не усиливают: доли остального надетого — без их строк
            rest = rest_of(shares_of(now_set[:n_them] + [(white_old, cls_old)] + now_set[n_them + 1:])[:n_them],
                           shares_of(now_set[:n_them] + [(white_new, cls_new)])[:n_them])
        bv, bl, bs, _, bt = judge(white_old, white_new, True, rest=rest)
        bv, by = settle(kind, bv, bl, 0.0 if mixed_same[0] else bs)      # понижённое MIXED «так же» — как в decide
        basis = 'better' if (bv if by else last(bv, bl, bt)[0]) == 'better' else None
    if kind:
        # строка базы по плану — сразу за базой, названной по имени; тихая, пока не решила (поправка 6 ведущей: как
        # строки «если остальное равно» — без цвета, в ▲▼ шапки не считается); решила — цвет стороны и обводка
        at = sum(1 for ln in lines if ln['cls'] == 'base')
        lines = lines[:at] + [dict(kind, decides=by_kind, minor=not by_kind)] + lines[at:]
    by = None if prep.get('lean') else decided_by(verdict, lines, how, even, table, names)
    runes = None
    if (gives_old or gives_new or rune_layers) and not prep.get('lean'):
        order = (cat.get('stats') or {}).get('order') or list(table)

        def rows(p, cls, gives):
            # «+1 к здоровью за каждые 8 брони на надетом шлеме» — числом, что строка вставки даёт герою
            gives = dict(gives)
            for x in p.get('layered') or ():
                if x['src'] == 'rune' and x['layer'] == 'byItem':
                    n = heromodel.by_item(table[x['stat']]['byItem'][x['cls']], x['v'], others_cls + [(p, cls)])
                    gives[x['stat']] = gives.get(x['stat'], 0) + n
            return [{'id': sid, 'short': (names.get(sid) or (sid, sid))[1], 'value': _num(gives[sid]),
                     'unit': table[sid].get('unit') or ''} for sid in order if gives.get(sid) and sid in table]
        as_is = decide(old, new, False)[0]
        runes = {'now': rows(old, cls_old, gives_old), 'new': rows(new, cls_new, gives_new),
                 'sockets': [old.get('sockets') or 0, new.get('sockets') or 0],
                 # с тем, что вставлено сейчас, ответ другой — только тогда о вставках и стоит говорить
                 'verdict': as_is if as_is != verdict else None}
    if entry and len(entry['item'].get('mods') or ()) == len(item.get('mods') or ()) and signature(entry['item']) == signature(item):
        verdict = 'worn'
        if runes:
            runes['verdict'] = None
    res = {'verdict': verdict, 'lines': lines, 'score': round(score, 2),
            # «если остальное равно»: её счёт и решила ли она; в действующем списке слота нет ни одного стата
            'tie': round(tie, 2), 'byTie': how == 'tie' and verdict != 'worn',
            'empty': lst is not None and not any(lst[g] for g in buildstage.GROUPS),
            # статы билда, которые на обеих вещах одинаковы: строкой не показаны
            'same': same,
            # сколько строк заметно лучше и хуже (мелкие разницы не в счёт)
            # (строка «если остальное равно» — только когда решила она: иначе её разница ничего не значит)
            'up': sum(1 for ln in lines if ln['delta'] > 0 and not ln['minor'] and (ln.get('group') != 'tie' or ln.get('decides'))),
            'down': sum(1 for ln in lines if ln['delta'] < 0 and not ln['minor'] and (ln.get('group') != 'tie' or ln.get('decides'))),
            'runes': runes,
            # вещи разной редкости: ответ при одной защите баз (вещь попроще с защитой базы побогаче) и решил ли он; как
            # база — «better», когда новая проще надетой, надеть её не стоит, а база у неё лучше
            'even': even, 'byEven': how == 'even' and verdict != 'worn',
            'basis': basis if verdict != 'worn' else None,
            # что решило ответ (задание 15, В): {id, short, own} — строка верхней группы, что решила, иначе строка суммы с
            # наибольшим вкладом на стороне ответа; шапка окна пишет «решает <стат>»
            'by': by if verdict in ('better', 'worse') else None,
            'worn': dict(zip(('name', 'base'), gamedata.item_words(cat, entry['item']))) if entry and not prep.get('lean') else None}
    # о доле бонусов окно говорит, только когда она задевает вещи самого сравнения: вещь слота, то, что уходит с ней, или вещь
    # остального, чья доля меняется; фокус в остальном при сравнении шлема — числа героя с ним, но без строки
    said = ([(key, cls_new, s_old or s_new[n_them], s_new[n_them] or s_old)] if s_old or s_new[n_them] else [])
    said += [(k, c, s, s) for k, (_p, c), s in zip(gone, left, s_left) if s] + [(them_at[i], them_cls[i], s_them[i], s_new[i])
                                                                               for i in moved]
    if alone:
        said, hero = [(key, cls_new, (0.0, None, None), (0.0, None, None))], alone_hero
    if said and not prep.get('lean'):
        told = shares_told(cat, plan, said, ((now_set, them + ([entry['item']] if entry else []) + [worn[k]['item'] for k in gone]),
                                             (new_set, them + [item])), hero)
        if told:
            res['share'] = told
    if hero is not None and not prep.get('lean'):
        # стат, который герой и до замены, и после неё целиком превращает в другой: он в строке того другого (server._offs)
        was, then = (heromodel.turned_whole(hero, pairs) for pairs in (now_set, new_set))
        whole = {sid: to for sid, to in was.items() if then.get(sid) == to}
        if whole:
            res['turned'] = whole
    if raw is not None:
        # строки по статам — для сравнений «от этого предмета» (prior) и «по строкам» (by_rows); только у сравнений крафта
        res['_raw'] = {'lines': raw, 'ref': (entry or {}).get('item'), 'them': them, 'frame': (frame[0], kind, rich if lazy else None)}
    return res
