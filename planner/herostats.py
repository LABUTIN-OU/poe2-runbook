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

import affinity
import basepick
import buildstage
import coins
import flaskplaces
import gamedata
import hands
import heroinput
import heromodel
import i18n
import itemcopy
import itemstats
import jewelradius
import jewels
import limits as limits_mod
import runeset
import seek as seekmod
import slotstats
import slotwear
import toughness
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
WISH = 5            # уникальный предмет, названный целью слота, перевешивает другой, с которым итог героя лучше на столько процентов
DAMAGE = 'hero_damage'      # id строки «Урон героя» (geardmg): это урон героя, а не стат — в таблице статов его нет
SURVIVAL = 'hero_survival'  # id строки «Выживаемость героя» (toughness): все статы защиты одним числом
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
      lowered — статы, которые программа понизила деревом этапа (stage_lists); у прежнего вида — dropped: те, что убраны;
      slots — слоты с описанием базы того, что в слоте в ходу на этом шаге (поле gear цели его линии:
              до вознесения в оружии самострел, после — скипетр; нет — описание самого слота); слотам
              без названного рода базы дан род этапа;
      keys  — где в памяти надетого лежит вещь каждого слота: {слот: место} (одно место на слот — worn_key);
      floors — пороги автора: цели по стату у слота («дух скипетра от 120») — {место: [{stat, min, goal}]}.
              Порогом служит цель периода, который на этом шаге в ходу: цель будущего периода (use впереди) ещё
              не служит, цель, чей срок годности (until) позади, — уже.
      seek — «Ищем» (seek.py): {место: (свойства, ради которых оно существует)} — периода, что в ходу; hero — весь билд; никто не назвал —
              поля нет;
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
    lists, lowered, gone = None, None, {}
    if clean:
        lists, stats, lowered = stage_lists(cat, plan, st, pos, tree_lines, taken)
        lists = flaskplaces.with_usual(cat, lists)
    lines = slot_lines(plan)
    idx = {s['id']: i for i, s in enumerate(plan.get('steps') or [])}
    slots, keys, begun = [], {}, {}
    for s in plan.get('slots') or []:
        ln, gear = line_at(lines.get(s['id']), pos)
        begun[s['id']] = ln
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
    for k in ('lists', 'lowered', 'dropped', 'seek'):
        out.pop(k, None)
    wish = seekmod.at_step(plan, idx, pos, begun, (jewels.ID,)) if plan.get('seek') else None
    if wish:
        out['seek'] = wish
    if clean:
        out.update(lists=lists, lowered=lowered)
    elif gone:
        out['dropped'] = sorted(gone)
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
    {own, order, sum, tie} (записи {id, cap?}). Им пользуются все: сравнение, карточка слота «Игры», окно сравнения.
    plan — билд на шаге (at_step). None — у плана списков нет (этап прежнего вида): тогда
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


def ranked(where, slot, seq):
    """Список слота (slot_seq), где «решают по порядку» — только статы, которые предмет этого слота может нести сам (source_slots), а прочие
    складываются, как их и считает сравнение (is_rare): шанс блока, названный планом первым на всех слотах, на шлеме не решает ничего и
    сопротивлений из живучести не уводит (defended)."""
    return [(w, 'sum' if g == 'order' and slot not in source_slots(where, w['id']) else g) for w, g in seq]


def defended(table, seq, floors=(), lowered=()):
    """Статы защиты, которые ищет слот (seq — его список, ranked; floors — статы с порогом плана): сравнение меряет их вместе, живучестью
    героя (toughness). Стат со своим пределом в списке — своей мерой; так же — сопротивление, когда по порядку решает что-то одно из них
    двоих: «первым щит, сопротивления потом» — слово плана, а внутри живучести они решали бы вместе. lowered — стат, который отменит узел
    дерева этапа (stage_lists): он ждёт узла в «если остальное равно» — тоже своей строкой, и в процент не идёт. Хаос один живучести не
    зовёт: его лучший аффикс — малая её доля, и мерой слота (compare: bar) 20 здоровья перевешивали бы весь список. Внутри он, когда слот
    ищет и другую защиту, группой не ниже."""
    got = {s for s in toughness.STATS if s in table and s not in lowered and
           (s in floors or any(w['id'] == s and w.get('cap') is None for w, _g in seq))}
    group = {w['id']: g for w, g in seq}
    if not any(group.get(toughness.CHAOS) == 'tie' or group.get(s) != 'tie' for s in got - {toughness.CHAOS}):
        got.discard(toughness.CHAOS)
    first = {w['id'] for w, g in seq if g == 'order'} & got
    return {s for s in got if s not in toughness.RES or (s in first) == (not first <= set(toughness.RES))}


def named_guard(table, seq, floors):
    """Статы живучести, которые называет список слота seq (with_beside) или порог плана floors, — у слова по итогу героя (compare: counted).
    Здоровье, которое отменит узел дерева этапа (lowered), — тоже: пока узел не взят, герой теряет его на деле, а с узлом оно ничего не весит."""
    return {s for s in toughness.STATS if s in table and (s in floors or any(w['id'] == s for w, _g in seq))}


def pool_rows(table, plan, rows, listed, every=False):
    """Строки списка слота (rows — [(запись, группа)]) и остальные статы защиты, когда он ищет хоть один (listed — defended): живучесть у
    героя одна, и на слоте, где план ищет энергощит, здоровье — такая же прибавка, а уклонение — такая же потеря. Сравнение считает их
    все, «Крафт» ищет из них запас (craftcore.pool_of). Запись (pool) — следом за последним названным статом запаса, а нет его — защиты, в
    его группе. Стат, который отменяет узел дерева этапа («Maximum Life is 1»: lowered, у этапа прежнего вида — dropped), не
    добавляется: план его не назвал и снимет узлом. Группа у всей защиты одна, как у «Урона героя» (damage_spot): броня из «если
    остальное равно» складывается с уклонением, раз оно складывается, — иначе процент живучести спорил бы с ответом. Решает она по
    порядку — неназванных сопротивлений в ней нет (defended). every — слово даёт итог героя (hero_word): в нём вся защита, и строки — у
    каждого её стата, что бы список слота ни искал."""
    near = [i for i, (w, _g) in enumerate(rows) if w['id'] in listed]
    if every:
        have = {w['id'] for w, _g in rows}
        at = next((i for i in reversed(near) if rows[i][0]['id'] in toughness.POOL), near[-1]) + 1 if near else len(rows)
        group = 'sum' if any(g is not None for _w, g in rows) else None
        rows = [(w, group if g == 'tie' and w['id'] in listed else g) for w, g in rows]
        return rows[:at] + [({'id': s, 'beside': True, 'pool': True}, group) for s in toughness.STATS if s in table and s not in have] + rows[at:]
    if not near:
        return rows
    if any(rows[i][1] != 'tie' for i in near):
        rows = [(w, 'sum' if g == 'tie' and w['id'] in listed else g) for w, g in rows]
    at = next((i for i in reversed(near) if rows[i][0]['id'] in toughness.POOL), near[-1]) + 1
    have = {w['id'] for w, _g in rows}.union(plan.get('lowered') or (), plan.get('dropped') or ())
    if any(rows[i][1] == 'order' for i in near):
        have.update(toughness.RES)
    return rows[:at] + [({'id': s, 'beside': True, 'pool': True}, rows[at - 1][1]) for s in toughness.STATS if s in table and s not in have] + rows[at:]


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


def steady_keys(plan, slot):
    """hero_keys — что ещё надето, когда меряют предмет места slot: без оберегов. Оберег действует секунды после удара («+25% к
    сопротивлению огню» «Оберега с рубином (Ruby Charm)»), а кольцо носят всегда: с ним в числах героя окно писало 100% огня
    вместо 75 и потерю огня звало бесплатной. Меряют сам оберег — остальные на месте: их сравнивают между собой."""
    keys = hero_keys(plan)
    return keys if slot == flaskplaces.CHARMS else {s: k for s, k in keys.items() if flaskplaces.cell_of(k) is None}


def specs(plan):
    """Слоты героя с описанием базы: [(слот, название, описание)]. plan — билд на шаге (at_step). У слота,
    в период которого носят предметы нескольких классов, — по строке на класс."""
    return [(s['id'], s.get('name') or s['id'], spec) for s in plan.get('slots') or [] if s.get('gear')
            for spec in (s.get('specs') or [s['gear']])]


def awaited(plan, slot):
    """Классы предметов, которые план выбрал для слота на этом шаге. Пусто — выбора нет: годится всё, что пускает туда игра."""
    got = frozenset(gamedata.spec_parts(x)[0] for s, _name, x in specs(plan) if s == slot)
    takes = next((s.get('takes') for s in plan.get('slots') or () if s['id'] == slot), None)
    return frozenset() if takes and got.issuperset(takes) else got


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
        if len(cache) > 9:
            for k in [k for k in cache if k != 'slots']:
                del cache[k]
        table = cache[key] = {sid: {} for sid in (cat.get('stats') or {}).get('stats') or {}}
        for slot in dict.fromkeys(a for a, _c in key):
            for sid, by in _slot_carriers(cat, slot, tuple(c for a, c in key if a == slot)).items():
                table.setdefault(sid, {}).update(by)
    table = cache[key]
    jw = [x for x in sp if x[0] == jewels.ID]
    if jw:
        part = jewels.where(cat, jw)
        table = {sid: dict(by, **part[sid]) if part.get(sid) else by for sid, by in table.items()}
    out = Where(table)
    out.lists = plan.get('lists') if isinstance(plan.get('lists'), dict) else None
    return out


def _slot_carriers(cat, slot, kinds):
    """carriers одного слота с описаниями баз kinds — раз на них: сменится период одной руки, а остальные слоты те же. У каталога с
    «Уроном оружия» (weapondmg) прежние статы — те же, что у каталога до него: своих у него несколько."""
    memo, before = cat.setdefault('_carriers', {}).setdefault('slots', {}), cat.get('_before')
    if (slot, kinds) not in memo:
        if len(memo) > 60:
            memo.clear()
        rows, stats = [(slot, slot, c) for c in kinds], (cat.get('stats') or {}).get('stats') or {}
        had = ((before or {}).get('stats') or {}).get('stats') or {}
        same = {sid for sid, st in stats.items() if had.get(sid) is st}
        old, new = _slot_carriers(before, slot, kinds) if same else {}, slotstats.carriers(cat, rows, only=stats.keys() - same)
        memo[(slot, kinds)] = {sid: (old if sid in same else new)[sid] for sid in stats}
    return memo[(slot, kinds)]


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


def damage_spot(table, plan, slot, meter, seq=None):
    """Место «Урона героя» (geardmg) в списке слота — место первого свойства урона, которое этот слот несёт сам и которое меняет
    урон этого героя: (0 — «решают по порядку», 1 — «складываются», 2 — «если остальное равно»; само свойство). Список таких не
    назвал — (1, None). Уровень умений, что «решает по порядку», — своя строка (by_level), места урону он не даёт. table — carriers."""
    best = (1, None)
    for w, g in slot_seq(plan, slot) if seq is None else seq:
        sid = w['id']
        if (w.get('beside') or meter.live(sid) <= 0 or not is_source_at(slot, (table.get(sid) or {}).get(slot))
                or by_level(table, sid, slot, meter)):
            continue
        rank = 0 if is_rare(table, sid, slot) else 2 if g == 'tie' else 1
        if best[1] is None or rank < best[0]:
            best = (rank, sid)
    return best


def by_level(table, sid, slot, meter):
    """Уровень умений, который список слота поставил в «решают по порядку»: решает он сам, а не прибавка урона, — умению он даёт не один
    урон, а план назвал его первым. У героя, чей урон — приспешники, он внутри урона, как любое его свойство (Meter.alone). table —
    carriers."""
    return meter.alone(sid) and is_rare(table, sid, slot)


def by_order(ln):
    """Чем строка решает «по порядку»: своей разницей, а lead — им: у «Урона героя» это та его часть, что дали свойства верхней группы
    (ahead), у стата живучести — вся перемена живучести: «первым здоровье» — это сколько герой выдержит, а не само здоровье."""
    return ln.get('lead', ln.get('d') or 0)


def ahead(table, spot, numbers, meter):
    """Свойства урона, которые план поставил в «решают по порядку»: по порядку решает только то, что дали они, остальной урон идёт в общий
    счёт. Стоит в той же группе и дух — те, что выше него: сколько приспешников и усилений он держит, счёт урона не видит, и место ему
    назвал план. Дух — стат таблицы, который занимают умения (limit: reserve). None — «Урон героя» (spot) не в этой группе."""
    if spot[0] != 0:
        return None
    first = numbers.get(spot[1]) or 0
    walls = [n for sid, n in numbers.items() if n > first and (table.get(sid) or {}).get('limit') == 'reserve']
    return [sid for sid, n in numbers.items() if (not walls or n < min(walls)) and meter.live(sid) > 0 and not meter.alone(sid)]


def damage_place(table, plan, slot, meter, numbers, seq, stats):
    """Что у строки «Урон героя» на слоте постоянно: (её место — damage_spot; статы, чья доля решает по порядку, — ahead; её номер среди
    них; статы списка; базы, каких ждёт план, — None, когда список слота урона не ищет; есть ли у слота список). table — carriers,
    numbers — order_numbers, seq — статы, чьи строки сравнивают, stats — таблица статов."""
    spot = damage_spot(table, plan, slot, meter, seq)
    return (spot, ahead(stats, spot, numbers, meter), numbers.get(spot[1]), [w['id'] for w, _g in seq if w['id'] in stats],
            [x for s, _name, x in specs(plan) if s == slot] if spot[1] is not None else None, slot_list(plan, slot) is not None)


def damage_parts(stats, meter, was, then, sunk):
    """Какие статы таблицы прибавили урона (1), а какие убавили (−1) у пары вещей с паспортами was и then: «Крафту» — что искать на вещи."""
    here = meter.stats() | sunk
    ways = [(sid, sum(p['stats'].get(sid, 0) for p in then) - sum(p['stats'].get(sid, 0) for p in was))
            for sid in sorted(set().union(*(here & p['stats'].keys() for p in was + then)))]
    return {sid: 1 if (d < 0) == bool(stats[sid].get('less')) else -1 for sid, d in ways if d}


def damage_line(stats, meter, place, key, pair, cut, rest, unit, was, then, dex=(None, None), quick=False):
    """Строка «Урон героя» пары вещей pair (надетая и новая; None — вещи нет) на месте key и статы списка, что уже внутри неё: (строка или
    None — показывать нечего, статы). None — такой вещи счёт урона не знает. place — damage_place, cut — какие строки вещей в счёте
    (geardmg.Meter.cut), rest — что ещё надето иначе до замены и после неё (Meter.rest), unit — мера (Meter.unit), was и then —
    паспорта того, что уходит, и того, что встаёт (вещь слота — первой; then None — без parts: их посчитает зовущий, damage_parts),
    dex — ловкость героя до и после."""
    spot, above, number, listed, _bases, grouped = place
    now, new = (meter.dps(key, it, cut, rest[i], dex[i], None, quick) for i, it in enumerate(pair))
    sure = None if now is None or new is None else meter.sure(now, new)
    if sure is None:
        return None
    now, new, loose = sure
    sunk = meter.sunk(listed, key, pair, cut, rest[0], dex[0], quick)
    ln = meter.line(now, new, unit, loose)
    if not ln['delta'] and not (spot[0] == 0 and any(was[0]['stats'].get(sid) for sid in sunk)):
        return None, sunk
    if abs(ln['rel']) >= ARM_NOTED and abs(ln['d']) < TIE:
        ln['d'] = TIE * ln['delta']
    ln.update(minor=bool(ln['delta']) and abs(ln['d']) < TIE, cls='scarce' if spot[0] == 0 else 'grow')
    if spot[0] == 0:
        ln['n'] = number
        # по порядку решает доля свойств верхней группы — не больше всей разницы урона и той же стороны
        part = meter.share(above, key, pair, cut, rest[0], dex[0], unit, quick)
        ln['lead'] = ln['d'] if part is None else round(sorted((0, part, ln['d']))[1], 2)
    if grouped:
        ln['group'] = ('order', 'sum', 'tie')[spot[0]]
    if then is not None:
        ln['parts'] = damage_parts(stats, meter, was, then, sunk)
    return ln, sunk


def total_line(was, then):
    """Строка «Выживаемость героя» сама по себе — как в сравнении (survival_line): was и then — выживаемость логарифмом (toughness.worth) до и после."""
    now, new, name = math.exp(was), math.exp(then), tr('Выживаемость героя')
    rel = 100.0 * (new / now - 1)
    rel = int(round(rel)) if abs(rel) >= 1 else round(rel, 1)
    return {'id': SURVIVAL, 'now': int(round(now)), 'new': int(round(new)), 'unit': '', 'cap': None, 'arm': True, 'rel': rel, 'name': name, 'short': name, 'd': 0,
            'delta': (rel > 0) - (rel < 0), 'minor': False, 'cls': 'grow'}


def survival_line(firm, lines, was, then, bar, side=0, aside=(), back=()):
    """Строки сравнения с «Живучестью героя» над статами защиты, из которых она сложена (firm): сколько урона обычного монстра герой переживёт в
    среднем с той и с другой вещью (now, new; toughness), rel — разница в процентах, d — долями лучшего аффикса защиты (bar). Сами
    статы — сразу под ней и без цвета (minor), и ответ, что решил один из них, решила она. Меняет её одна строка об ударе («33% шанс
    избежать снаряда») — место у неё то же, за тем, что «решает по порядку», а стат, у которого эта доля стоит (still), не показан: он
    прежний. Живучесть не меняется — строки нет. side — сторона ответа (1 —
    лучше, −1 — хуже), когда решило «если остальное равно» (last), иначе 0: излишек сопротивления сверх предела (tie) в процент не идёт, и
    что решил он, скажет его строка. aside — сопротивления, которых в проценте нет словом плана: «первым щит, сопротивления потом»
    (defended); меняются только такие — строка так и говорит (sub). back — статы, которые руны растят у двух сторон по-разному: на вещах
    такой стат разный, а герою руны вернули то же число — его строки тоже нет."""
    parts = [ln for ln in lines if ln.get('firm')]
    for ln in parts:
        if ln['id'] in back and ln.get('hero') is not None and ln['hero'] == ln.get('heroNew'):
            ln['still'] = True
    now, new = (math.exp(firm.worth(x)) for x in (was, then))
    rel = 100.0 * (new / now - 1)
    rel = int(round(rel)) if abs(rel) >= 1 else round(rel, 1)
    if abs(rel) < 1 and not any(ln['d'] for ln in parts) or not rel and all(abs(ln['d']) < TIE for ln in parts):
        return [ln for ln in lines if not ln.get('still')]
    d, name, main = round(math.log(new / now) / bar, 2) if rel else 0, tr('Выживаемость героя'), [ln for ln in parts if ln.get('group') != 'tie']
    first = next((ln for ln in main if ln['cls'] == 'scarce'), None)
    out = {'id': SURVIVAL, 'now': int(round(now)), 'new': int(round(new)), 'unit': '', 'cap': None, 'arm': True, 'rel': rel, 'name': name,
           'short': name, 'd': d, 'delta': (rel > 0) - (rel < 0), 'minor': bool(rel) and abs(d) < TIE, 'cls': 'scarce' if first else 'grow'}
    if first:
        out['n'] = first.get('n')
    if any(ln.get('group') for ln in lines):
        out['group'] = 'order' if first else 'sum' if main or not parts else 'tie'
    res = {ln['id'] for ln in lines if ln['id'] in toughness.RES}
    if res and res <= set(aside):
        out['sub'] = tr('без сопротивлений')
    decided = [ln for ln in parts if ln.get('decides') and (ln.get('tie') or 0) * side <= 0]
    for ln in decided:
        del ln['decides']
    if decided and (not side or d * side > 0):
        out['decides'] = True
    for ln in parts:
        ln['minor'] = ln['minor'] or not ln.get('decides')
    rest = [ln for ln in lines if not ln.get('firm')]
    at = lines.index(parts[0]) if any(not ln.get('still') for ln in parts) else sum(1 for ln in rest if ln.get('group') == 'order' or ln['cls'] == 'base')
    return rest[:at] + [out] + [ln for ln in parts if not ln.get('still')] + rest[at:]


def mana_part(cat, hero, firm, sides, sums):
    """Сколько выживаемости прибавила (логарифмом) сама мана, которой принимают урон вместо здоровья (heromodel.traits: mana), и сколько её было и
    стало; None — урон в ману не идёт или её хватало и так: тогда лишняя запаса не растит. sides и sums — как у blow_parts."""
    was, now = (heromodel.traits(cat, hero, pairs).get('mana') for pairs in sides)
    if not was or not now or was[1] == now[1]:
        return None
    bent = heromodel.traits(cat, hero, sides[1])
    gain = firm.worth(firm.state(sums[1], bent)) - firm.worth(firm.state(sums[1], dict(bent, mana=(now[0], was[1]))))
    return (gain, was[1], now[1]) if abs(gain) > 1e-9 else None


def blow_parts(cat, hero, firm, sides, sums, start, items, rows, lang):
    """Из чего «Выживаемость героя», кроме статов: строки вещей об ударе по герою («33% шанс избежать снаряда», «Физический урон … неудачлив»),
    которые с заменой уйдут или придут, — {of: [{text — строка словами игры, up, rel — на сколько процентов из-за неё сменилась выживаемость}]}
    или {}; вид — как у частей «Урона героя» (server._damage_told). sides — надетое до замены и после ([(паспорт, класс)]), sums — итоги героя у
    обеих сторон, start — с какого места в них вещи самого сравнения, items — эти вещи, rows — статы, у которых
    есть своя строка: строка вещи, что питает такой стат («отклонение»), второй раз не называется.
    Одна и та же строка с другим числом — одной: «33 → 25% шанс избежать снаряда». Меньше 1% здесь нет. Здесь же — мана, когда урон
    идёт в неё, а её мало (mana_part): «Мана 600 → 650»."""
    def worth(side, without=None):
        # сколько урона герой этой стороны выдержит без строки without — (номер вещи, текст)
        pairs = [(dict(p, asked=[x for x in p.get('asked') or () if x['text'] != without[1]]) if without and i == without[0] else p, cls)
                 for i, (p, cls) in enumerate(sides[side])]
        return firm.worth(firm.state(sums[side], heromodel.traits(cat, hero, pairs)))
    # строки вещей, чьё число уже видно строкой стата
    ours = [p for pairs in sides for p, _cls in pairs[start:]]
    told = {y.get('text') for p in ours for sid, xs in (p.get('parts') or {}).items() if sid in rows for y in xs or ()}
    told |= {y.get('text') for p in ours for y in p.get('layered') or () if y['stat'] in rows}
    found = {}
    for side in (0, 1):
        whole = None
        for i, it in enumerate(items[side], start):
            for text, got in heromodel.bearing(cat, hero, sides[side], i):
                if text in told or not set(got) - set(toughness.ASIDE):
                    continue
                whole = worth(side) if whole is None else whole
                said = itemcopy.lines_on(cat, it, lang)(' '.join(itemcopy.RE_RANGE.sub('', text).split()))
                pair = found.setdefault(itemcopy.RE_NUM.sub('#', said), [[None, 0.0], [None, 0.0]])
                pair[side] = [said, pair[side][1] + whole - worth(side, (i, text))]
    out = []
    for (was, lost), (now, gave) in found.values():
        rel = int(round(100 * (math.exp(gave - lost) - 1)))
        if rel:
            out.append({'text': itemcopy.was_now(*(x for x in (was, now) if x is not None)), 'up': rel > 0, 'rel': rel})
    mana = mana_part(cat, hero, firm, sides, sums)
    rel = int(round(100 * (math.exp(mana[0]) - 1))) if mana else 0
    if rel:
        out.append({'text': i18n.beside(_names(cat, lang)['mana'][0], '%s → %s' % (_num(mana[1]), _num(mana[2]))), 'up': rel > 0, 'rel': rel})
    return {'of': sorted(out, key=lambda x: -abs(x['rel']))} if out else {}


def seek_line(cat, plan, slot, pair, old, new, names, ilvl=None, lang=i18n.SOURCE):
    """Строка «Ищем» (seek.py) — сколько на надетой и на новой вещи (паспорта old и new без вставок, pair — сами вещи) того, ради чего план держит
    место slot. Она решает раньше расчёта (hero_word, tally). None — автор о месте не сказал, таких свойств на нём не бывает или их на вещах
    поровну (seek.EVEN). Одно свойство — его числа, сопротивления — их сумма, разные — каждое, что изменилось, своей строкой под общей (each).
    told — чьи обычные строки она заменяет: то же свойство второй раз не показывают."""
    measure = seekmod.units(cat, plan, slot, pair, ilvl)
    if not measure:
        return None
    has = seekmod.sought(new, measure), seekmod.sought(old, measure)
    gap = has[0] - has[1]
    if abs(gap) < seekmod.EVEN:
        return None
    table, ids, plus = cat['stats']['stats'], list(measure), gamedata.plus_stats(cat)

    def row(sids, name):
        a, b = (sum(p['stats'].get(s) or 0 for s in sids) for p in (old, new))
        pa, pb = (_num(sum(sum(seekmod.percents(p, s).values()) for s in sids)) for p in (old, new))
        side = ((b - a) or (pb - pa)) * (-1 if table[sids[0]].get('less') else 1)
        return {'name': name, 'short': name, 'unit': table[sids[0]].get('unit') or '', 'now': _num(a), 'new': _num(b), 'delta': (side > 0) - (side < 0), 'minor': False,
                **({'pct': pa, 'pctNew': pb} if pa or pb else {}),
                # «+2» уровня — прибавка: знак у числа, как его пишет игра
                **({'plus': True} if len(sids) == 1 and 'level' in sids[0] and sids[0] in plus else {}),
                # свойство, что игра пишет целой строкой: число встаёт на своё место в ней (i18n.PropName, у страницы — fillOf)
                **({'prop': sids[0], 'sign': sids[0] in plus} if len(sids) == 1 and gamedata.prop_one(cat, sids[0]) else {})}
    named = lambda s: (names.get(s) or (s, s))[0]        # noqa: E731
    side = slot if seekmod.stats_of(plan, slot)[1] else seekmod.HERO
    out, at = {'id': seekmod.LINE, 'cls': 'floor', 'group': 'order', 'cap': None, 'seek': ids, 'where': side, 'd': round(gap, 2),
           'price': seekmod.price(*has, measure)}, seekmod.WHERE.get(side) or side
    sub, moved = [tr('ищем {0}##место').format(at)], [r for r in (dict(row([s], named(s)), id=s) for s in ids) if r['delta']]
    if len(ids) > 1 and all(s in toughness.RES for s in ids):
        out.update(row(ids, tr('Сопротивления')), told=[])
        sub.append(i18n.join(', ', [i18n.low((names.get(s) or (s, s))[1], lang) for s in ids]))
    elif len(moved) == 1:
        out.update({k: v for k, v in moved[0].items() if k != 'id'}, told=[moved[0]['id']])
    else:
        out.update(name=tr('Ищем'), short=tr('Ищем'), unit='', now=None, new=None, minor=False, told=[r['id'] for r in moved],
                   each=[dict(r, cls='need', part=True, minor=True) for r in moved])
        sub = [at]
    return dict(out, delta=1 if gap > 0 else -1, sub=i18n.join(' · ', sub))


def aim_told(lines, aim, wish, shown):
    """Строки сравнения, где решала главная половина итога героя (seek.aims; aim — её служебная строка), — для окна, и id её строки. Одна она —
    обычная строка «Урон героя» или «Выживаемость героя» говорит, что её ищут в билде; вместе со свойствами билда (wish) — часть их блока."""
    chief = aim['aim'][0]
    row = next((ln for ln in lines if ln['id'] == chief), None)
    if row is None or not aim.get('decides'):
        return lines, chief
    if wish is None:
        sub = i18n.join(' · ', [tr('ищем {0}##место').format(seekmod.WHERE[seekmod.HERO])] + [x for x in (row.get('sub'),) if x])
        return [dict(row, decides=True, minor=False, sub=sub) if ln is row else ln for ln in lines], chief
    own = wish.get('each') or [{k: wish[k] for k in ('name', 'short', 'unit', 'now', 'new', 'delta', 'pct', 'pctNew', 'plus', 'prop', 'sign') if k in wish}]
    gap = wish['d'] + seekmod.aimed(aim['aim'], shown['life'], shown['dealt'])
    wish.update(name=tr('Ищем'), short=tr('Ищем'), unit='', now=None, new=None, d=round(gap, 2), delta=1 if gap > 0 else -1, sub=seekmod.WHERE[seekmod.HERO],
                each=[dict({k: v for k, v in x.items() if k not in ('sub', 'of', 'decides')}, cls='need', part=True, minor=True) for x in (*own, row)])
    return lines, chief


def seek_said(res, lang=i18n.SOURCE):
    """Причина слова, когда решило то, что ищут на месте (seek_line): чего ищут и сколько его было и стало, а за точкой — цена по расчёту: «на шлеме
    ищем уровень умений приспешников: +2 → нет · по расчёту лучше на 12%», «на поясе ищем сопротивления: 35 → 114% · выживаемость героя +5%»."""
    whole, by = res.get('whole') or {}, (res.get('by') or {}).get('id')
    half = {SURVIVAL: whole.get('life'), DAMAGE: whole.get('dealt')}
    # главное билда — половина итога героя целиком: у неё не «было → стало», а процент, как у её строки
    ln = {'where': seekmod.HERO, 'id': by} if by in seekmod.AIMS else next(x for x in res['lines'] if x['id'] == seekmod.LINE)

    def told(x):
        if x.get('id') in seekmod.AIMS:
            return i18n.join(': ', [i18n.low(i18n.to(seekmod.AIMS[x['id']], lang), lang), signed(half[x['id']])])
        num = lambda n, p: i18n.join(' · ', [('+' if x.get('plus') and n > 0 else '') + str(n)] * bool(n) + ['%s%%' % p] * bool(p)) if n or p else tr('нет')        # noqa: E731
        if x.get('prop') and not (x.get('pct') or x.get('pctNew')):
            # «компаньоны наносят увеличенный на 13% урон → нет»: внутри строки игры «нет» не пишут
            name, at = i18n.PropName(*(i18n.low(x[k], lang) for k in ('short', 'name')), x['sign']), [str(n) + x['unit'] for n in (x['now'], x['new']) if n]
            told_ = i18n.beside(name, i18n.join(' → ', at) if len(at) == 1 or not x['unit'] else '%s → %s' % (x['now'], at[1]))
            return told_ if len(at) == 2 else i18n.join(' → ', [told_, tr('нет')] if x['now'] else [tr('нет'), told_])
        a, b = (num(x[k], x.get(p) or 0) for k, p in (('now', 'pct'), ('new', 'pctNew')))
        unit = x['unit'] if x['new'] else ''
        if x['unit'] and x['now'] and not x['new']:
            a = i18n.join('', [a, x['unit']])
        return i18n.join(': ', [i18n.low(i18n.to(x['name'], lang), lang), i18n.join(' → ', [a, i18n.join('', [b, unit])])])
    what = ln.get('each') or [ln]
    out = [tr('{0} ищем {1}').format(seekmod.WHERE.get(ln['where']) or ln['where'], i18n.join(', ', [told(x) for x in what]))]
    if whole and res['verdict'] == 'better':
        out += [i18n.join(' ', [i18n.low(i18n.to(name, lang), lang), signed(n)]) for name, n in
                ((seekmod.AIMS[x], half[x]) for x in (SURVIVAL, DAMAGE) if x not in [w.get('id') for w in what]) if n]
    elif whole:
        n = whole['total']
        out.append(tr('по расчёту {0}').format(tr('лучше на {0}').format('%d%%' % n) if n > 0 else tr('хуже на {0}').format('%d%%' % -n) if n < 0 else tr('почти так же')))
    return i18n.join(' · ', out)


def richer(old, new):
    """Вещи разной редкости: ответ, когда выигрывает та, в которую вложено больше, — 'better' (новая) или 'worse' (надетая). None —
    редкость одна, вещь уникальная или её нет."""
    a, b = (INVESTED.get((it or {}).get('rarity')) for it in (old, new))
    return None if a is None or b is None or a == b else 'better' if b > a else 'worse'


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
    """Что на местах бывает — для редактора: из этого поле «Ищем» места предлагает свойства. {id этапа: {periods — {«слот|шаг начала
    периода»: {carry — статы (id), props — свойства игры (ключи gamedata.affix_lines)}}}}: что вещь этого места в этот период может нести — на базах
    любого рода тех классов, что в нём носят (seek.best): автор ищет энергощит — наденут вещь с энергощитом, хоть «Защита» этапа и другая.

    Периоды — те, что застаёт этап: какой идёт на его первом шаге и какие начинаются дальше. Этап, на который не приходится ни одного шага,
    пропущен. Нет каталога или этапов, или раздел этапов прежнего вида — {}.
    На этапе, где в версии дерева есть гнёзда, есть и слот самоцветов (jewels.ID в carry и props): что он несёт — строки свойств
    простых видов, аффиксом или «увеличением» (jewels.carry); kinds — {стат: [вид словом на языке lang]} — на каком
    виде стат бывает («Сапфир»); sockets — сколько гнёзд в версии дерева этапа."""
    stages = plan.get('stages') or []
    table = ((cat or {}).get('stats') or {}).get('stats')
    if not stages or not table or not cat.get('bases') or not buildstage.clean(stages):
        return {}
    by, worn = buildstage.per_step(plan), slot_lines(plan)
    turns = {at for lines in worn.values() for at, _, _ in lines if at > 0}
    socks = jewels.stage_sockets(plan)
    out, known = {}, {}         # known — {(слот, классы): (статы, свойства игры)}: у вещей тех же классов они те же

    def has(at, s):
        kinds = tuple(dict.fromkeys(slotwear.spec_parts(x)[0] for x in s.get('specs') or [s.get('gear')] if x))
        if (s['id'], kinds) not in known:
            near = seekmod._where(cat, at, s['id'])
            known[s['id'], kinds] = ({sid for sid in table if seekmod.best(cat, at, s['id'], sid, where=near)},
                                     set().union(*(spec_lines(cat, c) for c in kinds)))
        return known[s['id'], kinds]
    for n, st in enumerate(stages):
        mine = [i for i, m in enumerate(by) if m == n] if by else ([None] if n == 0 else [])
        if not mine:
            continue
        first, periods = None, {}
        for pos in mine[:1] + [i for i in mine[1:] if i in turns]:
            at = at_step(cat, plan, pos, tree_lines)
            first = first or at
            for s in at.get('slots') or []:         # вторая рука бывает занята двуручным и посреди своего периода: складываем все его шаги
                both = periods.setdefault('%s|%s' % (s['id'], line_at(worn.get(s['id']), pos)[0] or ''), (set(), set()))
                for have, more in zip(both, has(at, s)):
                    have |= more
        out[st['id']] = {'periods': {k: {'carry': sorted(got), 'props': sorted(keys)} for k, (got, keys) in periods.items()}}
        here = socks.get(st['id'])
        if here and isinstance((first.get('lists') or {}).get(jewels.ID), dict):
            jc = jewels.carry(cat)
            words = jewels.kind_words(cat, lang)
            # свойства игры простых самоцветов — по виду (обычные свойства: очернённых без обычной пары и ремесленных
            # строк эмоций в семействах каталога нет); у строки — на каком виде она бывает, словами клиента
            by_kind = {k: spec_lines(cat, '%s %s' % (jewels.CLASS, k)) for k in jewels.SIMPLE}
            keys = sorted(set().union(*by_kind.values()))
            out[st['id']].update(carry={jewels.ID: sorted(jc)}, props={jewels.ID: keys}, sockets=len(here), kindLines=jewels.lines(cat, lang),
                                 kinds={sid: [words.get(k, k) for k in ks] for sid, ks in jc.items()},
                                 propKinds={key: [words.get(k, k) for k in jewels.SIMPLE if key in by_kind[k]] for key in keys})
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


def own_unit(cat, sid, items, ilvl=None, passport=None):
    """Мера «одного аффикса» для стата, который вещь несёт своим свойством (броня доспеха, энергощит
    тиары, дух скипетра): сколько прибавит свойству лучший ОДИН аффикс, меняющий саму вещь, на базе этой
    вещи — числом (верх ступени, какая бывает на вещи уровня ilvl) или процентом от свойства базы, что
    больше. items — вещи, которые сравнивают (надетая и новая): берётся большая мера, обе измерены одной
    линейкой. Так свойство вещи стоит в одном ряду с остальными статами: «+90 энергощита» на тиаре — это
    примерно один лучший аффикс, как «+35% к сопротивлению». None — меры нет: у баз нет такого свойства
    или данные игры не называют таких аффиксов; тогда сравнение меряет долей от суммы героя. passport(вещь) — готовые паспорта вещей.

    У брони, уклонения и энергощита (guard_stats) мера не меньше всей базы: целая база стоит не больше одного
    лучшего аффикса. Так на картах и выходит само (с 65-го уровня предмета лучший процент защиты +100% и
    больше), а в кампании проценты слабые (+26…55%), и база нательного доспеха без этого стоила бы 2–4 аффикса —
    больше, чем три аффикса сопротивлений вместе."""
    st = (((cat or {}).get('stats') or {}).get('stats') or {}).get(sid) or {}
    if st.get('granted'):
        return skill_unit(cat, items, ilvl)
    prop, local = st.get('prop'), set(st.get('local') or ())
    if not prop or not local:
        return None
    if st.get(weapondmg.KEY):
        return weapondmg.unit(cat, st, items, ilvl)     # урон оружия: лучший аффикс — тем, сколько урона он прибавит базе
    cache = cat.setdefault('_own_units', {})
    best = 0
    for it in items:
        base = item_base(cat, it)
        value = base_value(cat, sid, it, base, passport(it) if passport else None)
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


def skill_unit(cat, items, ilvl=None):
    """Мера уровня умения, которое дарует вещь: лучшая строка «+# к уровню умений», какая бывает на базах вещей items на
    уровне ilvl, — уровень и от строки, и от базы один и тот же. На скипетре это +4, на посохе +5, и 14-й уровень против 19-го
    стоит чуть больше одного аффикса, а не пяти. На таких базах этих строк нет (обувь) — мера с той, где строка крупнее всего."""
    cache = cat.setdefault('_own_units', {})

    def top(tags):
        key = ('granted', tags, ilvl)
        if key not in cache:
            cache[key] = 0
            for fam in (cat.get('mods') or {}).values():
                at = [j for j, gid in enumerate(fam.get('stats') or ()) if heroinput.RE_LEVEL.search(gid)]
                rows = (gamedata.tiers(fam, list(tags)) if tags is not None else sorted(fam['mods'], key=lambda m: m.get('level') or 0)) if at else ()
                ok = [t for t in rows if ilvl is None or (t.get('level') or 0) <= ilvl] or rows[:1]
                cache[key] = max([cache[key]] + [ok[-1]['vals'][j][1] or 0 for j in at if ok])
        return cache[key]
    return max([top(tuple((item_base(cat, it) or {}).get('tags') or it.get('tags') or ())) for it in items if it] or [0]) or top(None) or None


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
    if st.get('floor'):         # целое число игры (шанс блока): без качества
        core = itemstats.floored_core(have, loc.get('pct', 0) + loc.get('rune_pct', 0)) - (loc.get('flat', 0) + loc.get('rune_flat', 0)) / share
        return _num(core) if core > 0 else None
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
    turned — статы, что у героя делаются из другого стата (heromodel.turned: и из атрибута): меняются вместе с ним. Разные строки
    asked — разный процент к атрибутам («8% увеличение силы»)."""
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
    if ((p1 or {}).get('asked') or []) != ((p2 or {}).get('asked') or []):
        out |= {*heromodel.ATTRS, *itemstats.AURA.values()}
    for sid, rows in (fed or {}).items():
        if sid not in out and any(cls in on and heromodel.item_number(p1, of) != heromodel.item_number(p2, of)
                                  for of, on, _rule, _v in rows):
            out.add(sid)
    while True:         # и через третий: сила — здоровье, а из него — ЭЩ
        more = {to for to, srcs in (turned or {}).items() if to not in out and not out.isdisjoint(srcs)}
        if not more:
            return out
        out |= more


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
    keys = steady_keys(plan, slot)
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
    его делает; сколько — по hero и without. turned — статы, что герой целиком превращает в другой ({какой: в какой}): value — после
    превращения (heromodel.gives).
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
    keys = steady_keys(plan, slot)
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
    # стат, который герой целиком превращает в другой: число предмета — после превращения (доспех «Преобразует всю броню в уклонение»)
    whole = heromodel.turned_whole(hero, pairs)
    if whole:
        out['turned'] = whole
    rare, common, low = [], [], []
    numbers = order_numbers(where, plan, slot)
    for w, grp in seq:
        sid = w['id']
        st = dict(table[sid], _id=sid)
        v = heromodel.gives(p['stats'], sid, whole)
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
        # вещи у такого стата — по его правилу, itemstats.above_value: одна строка «больше» — её число); у числа, в котором два
        # стата (whole), такой строки нет
        both = v != p['stats'].get(sid, 0)
        top = None if by_hero or sid in no_gear or both or _own(st, p) else unit_of(where, sid, slot, ilvl, own=True, more=True)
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
            ln['hero'], ln['without'] = _num(heromodel.seen(tot[sid])), _num(heromodel.seen(tot_wo[sid]))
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
    pick, whole = None, next((ln for ln in lines if ln['id'] == SURVIVAL), None)
    if whole is not None:
        # статы защиты решают вместе, одной строкой; своей — излишек сопротивления сверх предела (survival_line)
        even = dict(even or {}, by=SURVIVAL) if (even or {}).get('by') in toughness.STATS else even
        lines = [ln for ln in lines if not ln.get('firm') or ln.get('decides')]
    if how == 'even':
        # живучесть, что решила при одной защите баз, а на самих вещах идёт в другую сторону, причиной не зовут: её числа спорили бы со словом
        sid = (even or {}).get('by')
        pick = {'id': sid} if sid and not (sid == SURVIVAL and whole['delta'] * sgn < 0) else None
    else:
        dec = [ln for ln in lines if ln.get('decides')]
        if dec and how != 'tie':
            pick = dec[0]
        else:
            if how == 'tie':
                pool, part = dec, (lambda ln: ((ln['d'] if ln.get('group') == 'tie' else 0) + (ln.get('tie') or 0)) * sgn)
            else:
                # строка верхней группы, что решает не своей разницей (lead), а ею не решила, — в сумме, как остальные
                pool = [ln for ln in lines if ln.get('group') != 'tie' and (ln['cls'] not in ('base', 'scarce', 'floor', 'over') or 'lead' in ln)]
                part = (lambda ln: (ln.get('d') or 0) * sgn)
            cands = [ln for ln in pool if part(ln) > 0]
            pick = max(cands, key=part) if cands else None
    return named_by(pick.get('id') if pick else None, pick, lines, table, names)


def named_by(sid, pick, lines, table, names):
    """Что решило ответ, словами для окна: {id, short, own} стата sid (pick — его строка или запись). None — ничего."""
    if not sid:
        return None
    short = ((pick or {}).get('short') or next((ln['short'] for ln in lines if ln['id'] == sid and ln.get('short')), None)
             or (names.get(sid) or (sid, sid))[1])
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


def plain(lines, score):
    """Дыра в сопротивлении — цель сама по себе, а весит оно живучестью, и немного: на первых уровнях +15% к огню — её 2%. Предмет, что
    заметно (мерой своих аффиксов: affix) прибавляет сопротивление и ничего заметного не теряет, — лучше, как бы мал ни был общий счёт
    score: насколько — той же мерой (меньше нуля — так же теряет). 0 — это не тот случай."""
    rows = [ln for ln in lines if ln.get('group') != 'tie' and ln['cls'] not in ('base', 'floor')]
    told = [ln for ln in rows if ln['delta'] and not ln['minor']]
    score = score or sum(ln['worth'] for ln in rows if ln.get('firm'))         # +7% к хаосу на первых уровнях — меньше сотой доли аффикса
    if not score or not any('affix' in ln for ln in told) or any(ln['delta'] * score < 0 for ln in told):
        return 0.0
    own = sum(ln.get('affix', ln['d']) for ln in rows)
    return own if own * score > 0 and abs(own) >= TIE else 0.0


# С BETTER процентов итога героя предмет лучше надетого, с потери в NOTED — хуже: столько урона монстрам прибавляет уровень зоны; между ними он
# «почти такой же» и в паре с другой вещью часто выходит лучше. Порог «лучше» ниже: хороший набор складывается из замен по 1–3%, а окно ошибается
# в среднем на полпункта (решено 30.12.2026 на сундуках автора: work/damage/f2-exam/next/runes). Ради WON стоит тратить сферы крафта. Процент —
# тот, что видит игрок (percent): слово и число на экране — одно и то же
BETTER, NOTED, WON = 1, 3, 5
GAIN = math.log(1 + NOTED / 100.0)
LONE = GAIN / TIE           # мера одного аффикса защиты там, где её аффиксов не бывает (жезл, скипетр): заметная разница свойства — уже GAIN
# чего итог героя не видит, а план ищет: скорость бега, ячейки оберегов, дух (список закрытый, слово автора 30.12.2026)
RUN = 'speed'
APART = (RUN, flaskplaces.CELLS, 'spirit')
# Цель плана не отвергает сильную вещь, а взвешивается (слово автора 01.01.2027: «Да, взвешивать»). Скорость бега ниже цели не больше чем на одну
# свою ступень — потеря, которую считает итог героя (WORTH): сапоги 30 → 25% с прибавкой 11% лучше на 9%. Ниже этой границы не отпускают, пока
# надетая выше неё: по одной мере и сапоги почти без скорости вышли бы лучше нынешних, хоть сразу, хоть второй заменой
STEP = 5


def percent(x):
    """Разница итога героя (логарифм) процентом, как в строках окна, — целым."""
    return int(round(100.0 * (math.exp(x) - 1)))


def speaks(ln, blind):
    """Решает ли строка сравнения сама, рядом с итогом героя (hero_word): стат APART, а у героя, чей урон с такими вещами не посчитан
    (blind), — и любое свойство списка, что не бережёт: уровень умений, урон, крит, мана. Характеристика — только та, которой
    герою не хватает (limit); «если остальное равно» и род базы не решают ничего."""
    if ln['id'] in (seekmod.LINE, seekmod.AIM):
        return True             # «Ищем»: слово автора о месте или о всём билде
    if ln.get('group') == 'tie' or ln.get('firm') or ln['cls'] in ('base', 'kind') or ln['id'] in (DAMAGE, SURVIVAL):
        return False
    return ln['id'] in APART or blind and ln['id'] not in toughness.STATS and (ln['id'] not in heromodel.ATTRS or ln.get('limit') is not None)


# Общее правило всех планов о том, чего итог героя не видит (решено 30.12.2026: work/damage/f2-exam/lists): лучшая строка духа или скорости бега,
# какая бывает на этом месте, стоит десятой части силы героя — столько обычно даёт лучшая строка защиты
WORTH = math.log(1.10)


def common(plan, lack=False):
    """Билд шага (at_step), где то, чего итог героя не видит (APART), стоит у всех планов одинаково, что бы ни записали списки: ячейки оберегов —
    первыми (сколько их нужно, говорят обереги плана, а нужна ли ячейка сейчас — надетые: cells_told); дух и на ботинках скорость бега — «складываются» с итогом героя (WORTH), дух — пока его не
    хватит умениям до конца этапа (limits.py); не хватает его умениям уже сейчас (lack) — он решает первым. Прочие строки остаются на своих
    местах: их пользу говорит итог героя, а список спрашивают, только когда урон с такими вещами не посчитан (speaks: blind). У самоцветов
    скорость — как в плане. Место, где ничего не ищут, и план без списков — как есть."""
    lists = plan.get('lists')
    if not isinstance(lists, dict):
        return plan
    boots, out = {s for s, _name, x in specs(plan) if gamedata.spec_parts(x)[0] == 'Boots'}, {}
    for slot, lst in lists.items():
        rows = {g: list(lst.get(g) or ()) for g in buildstage.GROUPS}
        if slot in (*flaskplaces.IDS, coins.ID) or lst.get('own') and not any(rows.values()):
            out[slot] = lst
            continue
        mine = {x['id']: x for g in buildstage.GROUPS for x in rows[g] if x['id'] in APART}
        rest = {g: [x for x in rows[g] if x['id'] not in APART] for g in buildstage.GROUPS}
        first = [flaskplaces.CELLS] + ['spirit'] * bool(lack)
        more = ['spirit'] * (not lack) + ['speed'] * (slot in boots or slot == jewels.ID and 'speed' in mine)
        rec = lambda ids, mine=mine: [mine.get(s) or {'id': s} for s in ids]         # noqa: E731
        out[slot] = dict(lst, order=rec(first) + rest['order'], sum=rest['sum'] + rec(more), tie=rest['tie'])
    return dict(plan, lists=out)


def lacks(cat, plan, worn, hero, limits, sid='spirit'):
    """Не хватает ли герою в надетом worn стата «по умениям» sid (дух) на то, что в ходу уже сейчас (limits — limits.Prep.at)."""
    need = limits_mod.value(limits, sid)
    if need is None or hero is None:
        return False
    keys = [k for k in dict.fromkeys(hero_keys(plan).values()) if (worn.get(k) or {}).get('item')]
    pairs = hands.handed(cat, [worn_pair(cat, k, worn[k]['item']) for k in keys], hero)
    return ((heromodel.totals(cat, hero, pairs, detail=False, only={sid}).get(sid) or {}).get('total') or 0) < need


def cells_told(ln, held, tot):
    """Строка «Ячейки для оберегов» ln, когда с новой вещью ячеек станет меньше, а всем оберегам, нужным герою с нею, места хватит (held —
    charmuse.Held, tot — его итоги с новой вещью): такая потеря не весит ничего и не решает ни порогом плана, ни по порядку. off — обереги без
    пользы, которые придётся снять: [(ячейка, название)]; gave — надетая вещь эту ячейку вернёт и решит ею (hero_word). Нужному места нет,
    или ячеек не убыло — строка прежняя."""
    if ln.get('left') is None:
        return ln
    off = held.spare(ln['left'], tot)
    return ln if off is None else dict(ln, cls='grow', d=0.0, minor=True, floor=None, off=off, gave=ln['cls'] in ('floor', 'scarce'))


def leading(lines, blind, small=False):
    """Строки, что решают раньше итога героя (hero_word): порог плана или заметная разница стата, который план поставил «решают по порядку». small —
    самоцвет: на нём статы APART сами не решают. Прочее — в сам итог; без округления он — raw: живучесть, урон, итог и мера лучшего аффикса."""
    return [ln for ln in lines if speaks(ln, blind) and (
        ln['cls'] == 'floor' or ln['cls'] == 'scarce' and abs(by_order(ln)) >= TIE and not (small and ln['id'] in APART))]


def spent(item):
    """Помазан ли надетый амулет: с заменой помазание пропадёт. Обычные руны в счёт не идут: их ставят заново у обеих сторон сравнения (runeset)."""
    return (item or {}).get('cls_id') == 'Amulet' and any(m.get('kind') == 'enchant' for m in item.get('mods') or ())


def holds(life, dealt):
    """Не слабее ли герой с предметом на NOTED — ни выживаемостью, ни итогом (логарифмы). Пока это так, вещь, что берёт цель плана или даёт ячейку,
    решает ею первой; тем же порогом меряют и обратную замену (hero_word: back) — у двух вещей «лучше» выходит одна."""
    return percent(life) > -NOTED and percent(life + dealt) > -NOTED


def hero_word(lines, life, dealt, bar, blind=False, empty=False, costly=False, small=False):
    """Слово о предмете по итогу героя (слово автора 30.12.2026: «Да, исправлять»): живучесть × урон, равным весом. life и dealt — во сколько раз
    с предметом другие живучесть и урон героя (логарифмы), bar — сколько живучести даёт лучший аффикс защиты места, lines — строки
    сравнения по порядку списка, blind — урон с такими вещами не посчитан, empty — место пустое, costly — замена съест вложенное в
    надетый (spent), small — предмет — самоцвет: 1–2% скорости на нём — не 30% ботинок, и одна она не решает: идёт в итог мерой списка, как то, что
    план «складывает».

    Цель плана сильную вещь не отвергает, а взвешивает (слово автора 01.01.2027: «Да, взвешивать»): какие строки — говорит compare (STEP, cells_told;
    gave — цели или ячейки с вещью не станет: «лучше» она, когда снятую не позовут обратно — holds).
    По порядку: база или предмет, которые план называет по имени (уникальный — пока итог героя с другим не лучше на WISH процентов); то, что автор
    ищет на месте (seek_line), — что бы ни вышло по расчёту: меньше искомого — хуже всегда, больше — лучше, пока герой не отдаёт за это больше, чем
    оно стоит (seek.price); то,
    чего итог не видит (speaks), какие план поставил «решают по порядку» или с порогом; итог героя, к которому те, что план
    «складывает», прибавлены мерой списка — их лучший аффикс весит как лучший аффикс защиты. Лучше — с BETTER процентов (вложенное пропадёт — с
    NOTED) и пока живучесть не упала на NOTED: упала — решать игроку (split); у стата «по порядку» — и пока не упал сам итог. Хуже — с потери в
    NOTED: меньшая — «почти так же». Пустое место порога не знает.

    {verdict — better, worse, same; total — итог логарифмом; by — id того, что решило (None — ничего); shown — что видит игрок, процентами: total,
    life, dealt, whole — итог вместе со статами «по порядку»; split; own — решила ли его строка сама; blind; pure — total говорит сам за себя:
    в нём живучесть × урон и, может быть, скорость бега, чью потерю причина назовёт рядом (craftdesk.paid), а других статов, которые план
    «складывает», нет."""
    bar = bar or LONE
    aim, wish = (next((ln for ln in lines if ln['id'] == x), None) for x in (seekmod.AIM, seekmod.LINE))
    if aim or wish:
        # свойства места или билда и главная половина итога (seek.AIMS) — одной мерой; поровну — слова автора здесь нет. Урон с такими вещами не
        # посчитан (blind) — и главным он быть не может
        aim = aim['aim'] if aim and not (blind and DAMAGE in aim['aim']) else ()
        gap = (wish['d'] if wish else 0.0) + seekmod.aimed(aim, percent(life), percent(dealt))
        lines = [ln for ln in lines if ln['id'] not in (seekmod.AIM, seekmod.LINE)]
        # искомого больше, но за это герой отдаёт свою силу — вместе с тем, чего итог не видит (скорость, ячейки оберегов): дороже, чем оно стоит
        # (seek.price), — решает расчёт. Терять искомое не предлагают ни за какую силу
        cost = -(life + dealt + sum(ln['d'] for ln in lines if ln['id'] in APART and ln.get('group') != 'tie') * WORTH)
        if abs(gap) >= seekmod.EVEN - 1e-9 and (gap < 0 or aim or cost <= wish.get('price', math.inf)):
            lines.insert(0, {'id': seekmod.LINE, 'cls': 'floor', 'd': gap, 'delta': 1 if gap > 0 else -1})
    mine = [ln for ln in lines if speaks(ln, blind)]
    loud = leading(mine, blind, small)
    first = {ln['id'] for ln in loud}
    more = {ln['id']: ln['d'] * (bar if blind or small or ln['id'] not in APART else WORTH) for ln in mine if ln['id'] not in first}
    total = life + dealt + sum(more.values())
    ran = not small and [sid for sid, x in more.items() if x] == [RUN]
    shown = {'total': percent(total), 'life': percent(life), 'dealt': percent(dealt), 'whole': percent(total + sum(ln['d'] for ln in loud) * bar),
             'split': False, 'own': True, 'blind': blind, 'pure': ran or percent(life + dealt) == percent(total)}
    # крафту — итог, где главное билда весит вдвое: из равных шагов он возьмёт тот, что даёт больше главного
    sway = seekmod.aimed(aim, *(100.0 * (math.exp(x) - 1) for x in (life, dealt))) * bar if aim else 0.0
    safe, out = shown['life'] > -NOTED, {'total': total, 'shown': shown, 'raw': (life, dealt, total + sway, bar), 'ran': ran}
    base = next((ln for ln in lines if ln['cls'] == 'base'), None)
    if base is not None and not (base.get('wish') and total * base['delta'] <= -math.log(1 + WISH / 100.0)):
        return dict(out, verdict='better' if base['delta'] > 0 else 'worse', by=base['id'])
    if loud:
        up = (loud[0]['delta'] if loud[0]['cls'] == 'floor' else by_order(loud[0])) > 0
        shown['split'] = up and not empty and loud[0]['id'] != seekmod.LINE and not holds(life, dealt)
        return dict(out, verdict='worse' if not up else 'same' if shown['split'] else 'better', by=loud[0]['id'])
    shown['own'] = False
    # с вещью цель или ячейка потеряна, а снятую F2 тут же позвал бы обратно — «лучше» такая вещь, только когда не позовёт
    back = any(ln.get('gave') for ln in lines) and holds(-life, -dealt)
    if empty:
        verdict = 'better' if total > 1e-9 else 'worse' if total < -1e-9 else 'same'
    else:
        up = NOTED if costly else BETTER
        shown['split'] = shown['total'] >= up and not safe
        verdict = 'worse' if shown['total'] <= -NOTED else 'better' if shown['total'] >= up and safe and not back else 'same'
    side = 1 if total > 0 else -1
    parts = [(life * side, SURVIVAL), (dealt * side, DAMAGE)] + [(x * side, sid) for sid, x in more.items()]
    top = max(parts, key=lambda x: x[0])
    return dict(out, verdict=verdict, by=top[1] if top[0] > 0 else None)


def said(res, lang=i18n.SOURCE):
    """Чем предмет отличается от надетого (res — compare) — словом и числом: «лучше на 8%», «хуже на 8%», «почти так же: +1%» (слова автора
    30.12.2026: «ответ не лучше — тоже ложь, он откровенно хуже»). Решило то, чего итог героя не видит, или итога нет (флакон, оберег,
    монета) — «лучше надетого», «хуже надетого»: что решило, скажет «решает …». Итог выше, а живучесть упала (split) — обе половины:
    «выживаемость героя −33% · урон героя +72%»."""
    whole, verdict = (res or {}).get('whole') or {}, (res or {}).get('verdict')
    by = (res or {}).get('by') or {}
    if by.get('id') == seekmod.LINE or by.get('sought'):
        return seek_said(res, lang)
    if whole.get('split'):
        halves = [(tr('Выживаемость героя'), whole['life']), (tr('Урон героя'), whole['dealt'])]
        return i18n.join(' · ', [i18n.join(' ', [i18n.low(i18n.to(name, lang), lang), signed(n)]) for name, n in halves if n])
    n = whole.get('total') if whole.get('pure') and not whole.get('own') else None
    if verdict == 'better':
        return tr('лучше на {0}').format('%d%%' % n) if n else tr('лучше надетого')
    if verdict == 'worse':
        return tr('хуже на {0}').format('%d%%' % -n) if n else tr('хуже надетого')
    return tr('почти так же: {0}').format(signed(n)) if n else tr('почти так же')


def runes_said(st, names, lang=i18n.SOURCE):
    """Какие руны сменить, чтобы герой с предметом стал таким, каким его меряет сравнение st (compare: swap), — «с рунами: огонь → молния (шлем,
    перчатки)»; пока они не стоят, герой заметно слабее нынешнего — «сначала руны: …, без них выживаемость −10%». names — {место: его имя}. None — менять
    нечего."""
    swap = (st or {}).get('swap')
    if not swap:
        return None
    what = i18n.join(', ', [i18n.join('', [RUNE_WORDS[now], ' \u2192 ', RUNE_WORDS[kind], ' (', i18n.join(', ', [i18n.low(names.get(k) or k, lang) for k in places]), ')'])
                            for now, kind, places in swap['runes']])
    if swap['bare'] is not None:
        return tr('сначала руны: {0}, без них выживаемость {1}').format(what, signed(swap['bare']))
    return tr('с рунами: {0}').format(what)


def signed(n):
    """Разница процентом со знаком: «+72%», «−33%»."""
    return '%s%d%%' % ('+' if n > 0 else '\u2212' if n < 0 else '', abs(n))


def outdone(lines):
    """Ступень «База» — уникальный предмет, который план назвал целью слота (wish), а не база, нужная билду: итог героя, живучесть и урон
    вместе, с другим предметом лучше на WISH процентов. Меньше — предмет плана держит место: не всё, за что его выбрали, видно в числах."""
    base = next((ln for ln in lines if ln['cls'] == 'base'), None)
    if base is None or not base.get('wish'):
        return False
    more = sum(ln['worth'] for ln in lines if ln.get('firm') and ln.get('group') != 'tie' or ln['id'] == DAMAGE)
    return more * base['delta'] <= -math.log(1 + WISH / 100.0)


def tally(lines):
    """Счёт строк сравнения: (ответ, общий счёт, счёт «если остальное равно», счёт для базы по плану — settle: у смешанного обмена, что
    правило MIXED объявило равенством, он 0, у предмета лучше одним сопротивлением — plain); строка, что решила сама, — с пометкой decides. Строки живучести (firm: здоровье, щит, уклонение, броня — toughness) — одно
    число: по порядку за любую из них решает вся его перемена (lead), и обмен одной на другую — не «смешанный»; группа у них одна
    (pool_rows). Ступень с уникальным предметом плана не решает, когда итог героя лучше с другим (outdone) и остальные строки
    говорят то же."""
    if outdone(lines):
        base = next(ln for ln in lines if ln['cls'] == 'base')
        rest = [ln for ln in lines if ln is not base]
        if tally([dict(ln) for ln in rest])[0] == ('worse' if base['delta'] > 0 else 'better'):
            return tally(rest)
    whole = [ln for ln in lines if ln.get('firm') and ln.get('group') != 'tie']
    if len(whole) > 1:
        for ln in whole:
            if ln['cls'] == 'scarce':
                ln['lead'] = round(sum(x['d'] for x in whole), 2)
    verdict, score, tie, apart = None, 0.0, 0.0, None
    stop = next((ln for ln in lines if ln.get('stops')), None)
    if stop is not None and not any(ln['cls'] == 'base' and abs(by_order(ln)) >= TIE for ln in lines):
        # с одним из предметов у героя нет урона: чем бы тот ни был хорош, решает это — раньше списка слота, после базы из плана
        verdict, stop['decides'] = 'better' if stop['delta'] > 0 else 'worse', True
    gain = loss = net = 0.0     # выигрыш и потеря в общем счёте — для смешанного обмена (MIXED); живучести — одним числом (net)
    for ln in lines:
        tie += ln.get('tie') or 0           # излишек сверх порога — в «если остальное равно»
        if ln['cls'] == 'floor' or (ln['cls'] in ('base', 'scarce') and abs(by_order(ln)) >= TIE):
            if verdict is None:
                verdict = 'better' if (ln['delta'] if ln['cls'] == 'floor' else by_order(ln)) > 0 else 'worse'
                if ln['cls'] == 'scarce' and by_order(ln) * ln['d'] < 0:
                    # живучесть выросла, хотя сам стат убыл (или наоборот): решил тот, что перевесил его
                    ln = max(whole, key=lambda x: x['d'] * by_order(ln))
                ln['decides'] = True
        elif ln.get('group') == 'tie':
            tie += ln['d']
        else:
            score += ln['d']     # мелкая разница стата верхней группы идёт в общий счёт
            if ln.get('firm'):
                net += ln['d']
            else:
                gain, loss = gain + max(ln['d'], 0), loss + max(-ln['d'], 0)
    gain, loss = gain + max(net, 0), loss + max(-net, 0)
    if verdict is None:
        verdict = 'better' if score >= TIE and gain >= MIXED * loss else 'worse' if score <= -TIE else 'same'
        if verdict == 'same' and score >= TIE:
            apart = 0.0
        elif abs(score) < NEAR:
            own = plain(lines, score)
            if own:
                verdict, apart = 'better' if own > 0 else 'worse', max(own, score, key=abs)
    return verdict, score, tie, score if apart is None else apart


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
        if part and (part > 0) == (tie > 0) and ln['cls'] not in ('base', 'floor'):
            ln.update(decides=True, minor=ln['minor'] and abs(part) < TIE)
    return ('better' if tie > 0 else 'worse'), True


def by_rows(rows, frame):
    """Ответ сравнения, сложенный из готовых строк статов: rows — [(группа, строка)] по порядку списка слота (_raw: lines), frame — то, что у
    двух баз постоянно (_raw: frame): строка «База», база по плану, ответ вещи побогаче. Тот же счёт, что у compare: {verdict, lines}.
    None — решать может ответ при одной защите баз: его считает только compare."""
    first, kind, rich = frame
    lines = [dict(ln) for ln in first] + [dict(ln) for name in ('rare', 'common', 'low') for group, ln in rows if group == name]
    verdict, _score, tie, apart = tally(lines)
    verdict, done = settle(kind, verdict, lines, apart)
    if not done:
        verdict = last(verdict, lines, tie)[0]
    return None if rich is not None and verdict != rich else {'verdict': verdict, 'lines': lines}


def to_bound(ha, hb, bound):
    """Стат с порогом bound, которого у героя было ha и станет hb: (разница до порога, оба ли числа за ним, разница излишка сверх него)."""
    return min(hb, bound) - min(ha, bound), ha >= bound and hb >= bound, max(hb - bound, 0) - max(ha - bound, 0)


def weighed(ln, d, useful, spare, big, over, scarce, bound, grp, n):
    """Строка сравнения ln с её весом: d — разница долей лучшего аффикса, useful — сама разница, spare — разница излишка сверх порога
    bound, big — мера, over — за порогом обе вещи, scarce — стат решает по порядку (номер n), grp — его группа в списке слота."""
    ln['d'] = round(d, 2)
    if abs(ln.get('rel') or 0) >= ARM_NOTED and abs(ln['d']) < TIE and big != float('inf'):
        ln['d'] = TIE if useful > 0 else -TIE
    if spare:
        ln['tie'] = round(spare / big, 2) if big else 0
    ln['delta'] = (useful > 0) - (useful < 0)
    ln['minor'] = bool(ln['delta'] or ln.get('still')) and max(abs(ln['d']), abs(ln.get('affix') or 0)) < TIE      # разница мелкая: на странице не горит
    # сверх порога или предела на обеих вещах — излишек, даже у стата верхней группы: программа его понизила, он —
    # в «если остальное равно» (spare) и, когда решил он, обведён (last)
    ln['cls'] = 'over' if over else 'scarce' if scarce else 'need' if bound is not None else 'grow'
    if scarce:
        ln['n'] = n
    if grp is not None:
        ln['group'] = 'order' if scarce else 'tie' if grp == 'tie' else 'sum'
    return ln


GUARD = frozenset(toughness.STATS)       # статы, чьи строки меряет живучесть (Guard)
# что стоит в гнезде (runeset) — словом
RUNE_WORDS = {'res_fire': tr('огонь'), 'res_cold': tr('холод'), 'res_lightning': tr('молния'), runeset.IRON: tr('железо'), runeset.LIFE: tr('здоровье'),
              None: tr('пусто')}


def runed(tot, lent):
    """Итоги героя (heromodel.totals) с сопротивлениями рун надетой вещи — lent: {стат: число}."""
    return dict(tot, **{s: dict(tot[s], total=(tot[s]['total'] or 0) + v) for s, v in lent.items() if s in tot}) if lent and tot else tot


class Guard:
    """Строки защиты (GUARD) сравнений с одной и той же надетой — прямо из чисел героя (lines), без остального сравнения: счёт пути крафта
    (craftcore.Core._soak) спрашивает о них десятки тысяч раз за ответ, а меняется в них одна строка предмета. Постоянное у места и надетой
    собирает само сравнение (compare: only), разницу в строку у обоих превращают одни и те же функции (to_bound, weighed); что строки те
    же до последнего знака, следит test_pathonce.DefenceTest.
    firm — счёт живучести, was — числа защиты с надетой, bar — сколько живучести даёт лучший аффикс, listed и unnamed — статы защиты, которые
    слот ищет и которых не назвал, skin — черты героя с новой вещью, others и cls — остальное надетое и класс вещи этого места, rows —
    {стат: (группа списка, не назван ли он, решает ли по порядку, номер, мера своего аффикса или None — порога нет, меряет ли его модель
    героя, приходит ли он герою и от другого, запись таблицы — у брони, чья разница — снижение урона)}, level — уровень героя, lists — есть ли у
    плана списки слотов, old — числа героя с надетой (figures), lent — сопротивления её вставок, кроме рун, которые переставляют (compare), place —
    гнёзда героя, в которых руны встанут как лучше (runeset.Place), None — таких нет; held — надетые обереги (charmuse.Held)."""
    stats = tuple(sorted(GUARD))

    def __init__(self, firm, was, bar, listed, unnamed, skin, others, cls, rows, level, lists, old, lent, place=None, held=None):
        self.firm, self.was, self.bar, self.listed, self.unnamed, self.skin = firm, was, bar, frozenset(listed), frozenset(unnamed), skin
        self.others, self.cls, self.rows, self.level, self.lists, self.old, self.lent = others, cls, rows, level, lists, old, lent
        self.place, self.every, self.held = place, self.listed | self.unnamed, held

    @classmethod
    def figures(cls, p, tot, stats=None):
        """Числа защиты героя с вещью p (паспорт без вставок), у которого с нею итоги tot (heromodel.totals): {стат: (число вещи, её слои —
        heromodel.item_layers, итог стата, собственное число вещи, на которое ложится руна, — runeset.cores)}. stats — какие из них (None — все)."""
        own = dict(runeset.cores(p, True))
        return {s: (p['stats'].get(s, 0), heromodel.item_layers(p, s), tot.get(s) or {}, own.get(s)) for s in stats or cls.stats}

    def hero(self, new):
        """(Итоги героя с числами new, они же числами живучести) — с лучшими рунами, как в сравнении."""
        tot = {sid: x[2] for sid, x in new.items()}
        if self.place is None:
            return tot, self.firm.state(tot, self.skin)
        return self.place.side(self.firm, tot, self.skin, self.cls, tuple((s, new[s][3]) for s in runeset.OWN if new[s][3])).fit()

    def worth(self, then):
        """Сколько живучести прибавила вещь, с которой у героя числа живучести then (hero), — логарифмом, как в сравнении (hero_word: life). None —
        запаса у героя нет."""
        if not then:
            return None
        then.update((s, self.was[s]) for s in self.stats if s not in self.every)
        return self.firm.worth(then) - self.firm.worth(self.was)

    def share(self, then):
        """{стат: сколько живучести он прибавил} с числами живучести then (hero) — как в сравнении: статы, которые слот ищет, и те, чья перемена
        заметна."""
        near = self.firm.parts(self.was, then, self.every)
        seen = self.listed | {s for s in self.unnamed if abs(near[s]) >= TIE * self.bar}
        # без тех, чья перемена незаметна, раскладывают заново — если они менялись вообще (или изменились черты героя)
        if any(self.was.get(k) != then.get(k) for k in (self.unnamed - seen) | {toughness.SKIN, toughness.DEFLECT, toughness.BLOCKED}):
            near = self.firm.parts(self.was, then, seen)
        return {s: near[s] for s in seen}

    def lines(self, only, new):
        """Строки статов only: {стат: (группа, строка)}; где вещи не разнятся, строки нет. new — числа героя с новой вещью (figures). None — их
        знает только само сравнение."""
        if not only <= self.rows.keys():
            return None
        tot, then = self.hero(new)
        if not then and not only.isdisjoint(self.every):
            return None
        old, share, out = self.old, {} if only.isdisjoint(self.every) else self.share(then), {}
        for sid in only:
            grp, pool, scarce, n, unit, model, linked, eff = self.rows[sid]
            if pool and sid not in share:
                continue
            (a, la, x, _own), (b, lb), y = old[sid], new[sid][:2], tot[sid]
            still = a == b and la == lb and not (scarce and a) and not (
                (linked and (x['byItem'] != y['byItem'] or x['came'] != y['came']) or runes_moved(x, y)) and x['total'] != y['total'])
            if still and not share.get(sid):
                continue
            ln, bound, over, spare, big = {'id': sid, 'still': still}, None, False, 0, 0
            if unit is not None:
                # сопротивление: до предела героя, а излишек — в «если остальное равно»
                ha, hb, bound = x['total'] or 0, y['total'] or 0, x['cap']
                if y['cap'] != bound:
                    ha, hb, bound = min(ha, bound), min(hb, y['cap']), max(bound, y['cap'])
                useful, over, spare = to_bound(ha, hb, bound)
                spare, big = spare if self.lists else 0, unit or max(abs(v) for v in (ha, hb, a, b))
                d = useful / big if big else 0
            elif model and x['total'] is not None and y['total'] is not None:
                useful = (0 if y.get('idle') else y['total']) - (0 if x.get('idle') else x['total'])
                if eff is not None:
                    useful = hit_reduction(eff, y['total'], self.level) - hit_reduction(eff, x['total'], self.level)
            else:
                useful = b - a
            if sid in share:
                if unit is not None:
                    ln['affix'] = round(d, 2)
                ln.update(firm=True, worth=round(share[sid], 4))
                d = share[sid] / self.bar
            out[sid] = 'rare' if scarce else 'low' if grp == 'tie' else 'common', weighed(ln, d, useful, spare, big, over, scarce, bound, grp, n)
        return out


def runes_moved(x, y):
    """По-разному ли руны растят стат героя у двух сторон сравнения: x и y — его итоги (runeset.Side.wearing: runes)."""
    return abs((x.get('runes') or 0) - (y.get('runes') or 0)) >= 0.5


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
            gone=(), prior=None, only=None, laid=None):
    """Вещь из буфера против той, что запомнена в слоте, — по статам билда. Чистая функция.

    plan — билд на шаге, где вещь носят (at_step); slot и key — слот и его место в памяти надетого;
    worn — память надетого; extra — что известно помимо вещей; base — что план говорит о базе вещи
    (itemcopy.compare: now, new, delta): у слота с названными базами (самострелы по именам) база
    получше решает первой, раньше любого стата. None — сравнить нельзя (нет каталога или билд не
    назвал статы).

    Сравниваются сами вещи, БЕЗ вставок в гнёздах (руны, сердцевины душ), но с собственными свойствами
    баз: руны в новую вещь ещё только предстоит вставить, и ответ нужен до того, как их потратят. Что
    дают вставки, отдано отдельно (runes) — вместе с ответом «как есть», если он другой.

    Обычные руны брони — сопротивления стихиям и железо — у обеих сторон стоят так, как герою лучше всего, и в этом слоте, и на остальном
    надетом (runeset; когда слово даёт итог героя): руну меняют в любую минуту, и огонь на кольце стоит столько, сколько даст та же руна другой
    стихии. Ответ поэтому один, что бы ни стояло в гнёздах. swap в ответе — какие руны для этого сменить: {runes: [(что стоит, что поставить,
    [места])], bare — на сколько процентов слабее нынешнего герой с новой вещью и нынешними рунами, когда заметно; None}. У строк runes —
    True: числа героя в ней не те, что сейчас, а с лучшими рунами.

    Статы — по действующему списку слота (slot_list): свой список слота на этапе, иначе общий. Как решается ответ.
    (1) База из плана, названная по имени, и статы верхней группы списка («решают по порядку»), которые слот несёт
    сам, — по порядку: первая заметная разница (не меньше TIE) решает. Стат, у которого план ставит этой вещи порог
    (цель «дух скипетра от 120», at_step: floors), а берёт его только одна из двух вещей, решает так же, на своём
    месте в порядке списка, — порогом, а не мерой разницы: 123 против 100 при пороге 120 — это цель плана, которая
    есть и которой не станет; у стата, что меряют итогом героя (здоровье, щит, уклонение, броня, мана, урон), порог ответа не
    решает. У слова по итогу героя (hero_word) вещь ниже порога взвешивается, а не отвергается: скорость бега, которой до цели не хватает не больше
    STEP, и ячейки, без которых место есть всем нужным оберегам (cells_told). (2) Статы «складываются» — в общий счёт, каждый долей лучшего аффикса; свойство самой
    вещи (броня доспеха, энергощит тиары) — той же меркой (own_unit); рядом с «Уроном оружия» уровень умений и крит —
    прибавкой к урону героя (hero: worth), а сам он другой на ARM_NOTED процентов — уже разница. (3) Вещи почти равны — ничто не решило, счёт
    меньше NEAR — и базы у них разного рода: лучше та, чья база ближе к роду, который план ждёт в слоте (строка kind:
    want — род по плану, now и new — роды баз надетой и новой вещи, decides — она и решила). (4) Выше всё равно —
    решает «если остальное равно»: её статы и излишек статов с порогом сверх порога (программа стат только
    понижает), той же меркой, суммой (tie — её счёт, byTie — она и решила). (5) Вещи разной редкости, и вещь
    побогаче не выиграла: тот же расчёт ещё раз, вещь попроще — с защитой базы вещи побогаче (on_base), кто бы из них
    ни был надет («туда» и «обратно» — одна пара чисел); выиграла в нём вещь побогаче — ответ её (byEven), строки первого
    расчёта ничего не решали. Выживаемость героя заметно меняется в другую сторону — решает она, а не этот расчёт. У плана без списков
    (этап прежнего вида)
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
    целиком превращает в другой: (до замены, после неё) — {какой: в какой} (heromodel.turned_whole); таких нет — поля нет. now и new
    строк об этих статах — числа предметов уже после превращения (heromodel.gives).

    hero — то, что у героя не с надетого (heromodel.context: дерево, Восхождение, награды, уровень, атрибуты, штраф
    актов). С ним числа героя — итог стата, как его считает игра (heromodel.totals), и у стата, который модель
    считает иначе суммы (здоровье, ЭЩ, броня, дух…, heromodel.modelled), разница меряется итогом героя: плоская
    прибавка — с «увеличениями» героя, процент на вещи («12% увеличение максимума ЭЩ» на амулете) — от его плоской
    суммы; строка такого стата несёт hero, heroNew, а процент вещи — pct, pctNew. byHero у строки — True: стат герою
    вещи дают не только своими числами: он приходит от другого числа вещи («+1 к уклонению за каждые 1 энергетического щита
    на надетом шлеме», heromodel.feeds), делается из другого стата («5% максимума здоровья превращается в ЭЩ»,
    heromodel.turned) или от атрибута (сила предмета — здоровье), либо даётся строкой слоя («на 24% больше брони от надетого
    нательного доспеха» монеты), — now и new — числа самого стата на вещах (хоть 0 и 0), разница — hero и heroNew. Без hero —
    прежний счёт: сумма вещей и extra.

    Уровень героя известен — его защита меряется одним числом, живучестью (toughness): d у здоровья, энергощита, барьера, уклонения,
    отклонения, брони и сопротивлений — на сколько стат меняет её, долей лучшего аффикса защиты на этом слоте; обмен одного на другое —
    не «смешанный» (net), в «решают по порядку» за любой из них решает вся перемена (lead). Живучесть одна: слот ищет щит — в счёт идёт
    и заметная разница здоровья или уклонения, даже если список их не назвал. Предел сопротивления — свой до замены и после неё: предмет, что его поднимает, держит и урон,
    прошедший сверх 75%. Над этими статами — строка «Выживаемость героя» (id SURVIVAL: survival_line), сами они — без цвета; у сравнений
    крафта (prep lean) её нет.

    С hero['meter'] (geardmg.Meter: урон этого героя программа считает) свойства урона отдельными строками не идут — ни те, что
    назвал список, ни остальные: одна строка «Урон героя» (id DAMAGE; now и new — урон с той и с другой вещью, rel — разница в
    процентах, d — доля лучшего аффикса урона) на месте первого свойства урона из списка (damage_spot). Порог плана на
    таком свойстве ответа не решает, кроме уровня умений: он решает порогом и по порядку списка своей строкой (by_level). lead — чем
    строка урона решает «по порядку»: той частью, что дали свойства верхней группы (ahead), остальное — в общем счёте; parts —
    какие статы прибавили урона (1) и убавили (−1). dealt в ответе — что уже внутри урона (Meter.told), характеристики, чьё здоровье
    или мана — в строках, и строки об ударе по герою, что внутри живучести. Оружие, которым бьёт главное умение, — так же, и «Урон
    оружия» уже внутри; стат урона, который этому герою урона не прибавит (Meter.idle: меткость, какой ему хватает), ничего на нём не
    весит. У прочего оружия строка урона — «Урон оружия».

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

    laid — {место: предмет}: каким станет остальное надетое, когда герой наденет новую вещь (руна атрибута, которого без неё не хватит:
    craftdesk.Desk.cover); сторона «стало» меряется с ним, «было» — с нынешним.

    only — статы, чьи строки нужны счёту пути (craftcore.Core._some; prep lean): ответ — одно поле _raw с этими строками, те же, что в
    полном сравнении. Поля нет — так их не посчитать. Без DAMAGE среди них свойства урона — строками, как если бы внутри него их не
    было; с ним sunk — что внутри него. Одни строки защиты (GUARD) — ещё и guard: чем прямо посчитать их у прочих вещей против этой же.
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
    keys = once('keys', (plan,), lambda: steady_keys(plan, slot))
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
    them = then = [worn[k]['item'] for k in them_at]
    if jewelradius.kindred(them):
        # Родство самоцвета («Наказ Бледного владыки»): сколько его бонусов открыто, решают метки надетого, а с новой вещью они другие — другой у
        # героя и сам самоцвет
        have = affinity.counts(cat, [e['item'] for k, e in worn.items() if k != key and k not in gone and (e or {}).get('item')])
        them, then = ([jewelradius.redress(cat, it, affinity.counts(cat, mine, have)) for it in them]
                      for mine in ([worn[k]['item'] for k in [key] * bool(entry) + gone], [item]))
    if laid:
        then = [laid.get(k, it) for k, it in zip(them_at, then)]
    # Доля бонусов (hands.shares: фокус при посохе — «Орудия власти»; колчан, кольца и амулет — узлы, самоцветы, пояс и лук
    # с «увеличением бонусов от надетого …»): числа героя — паспорта с долей (hands.take). «Было» — надетое: остальное, вещь
    # слота и то, что уходит с ней; «стало» — остальное и новая вещь. Доля остального — по надетому (s_them: посох в
    # основной надет), у места она постоянна (крафт помнит её в setup); вещь остального, чья доля с новой вещью другая
    # (посох сменяют не посохом, фокус остаётся; новый пояс усиливает кольцо), — ниже, moved.
    them_cls, them_p = once(('them', *them_at), them, lambda: (
        [hands.held(cat, worn[k]['item'].get('cls_id'), k) for k in them_at], [passport(it) or EMPTY for it in them]))
    n_them = len(them)
    then_p = [p if x is it else passport(x) or EMPTY for it, x, p in zip(them, then, them_p)]
    now_set = list(zip(them_p, them_cls)) + ([(old, cls_old)] if entry else []) + left
    new_set = list(zip(then_p, them_cls)) + [(new, cls_new)]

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
        for p, q, c, a, b in zip(them_p, then_p, them_cls, before, after):
            for box, x, s in ((still, p, a),) if a == b and p is q else ((out, p, a), (come, q, b)):
                box.append((hands.take(cat, x, s, hero), c))
        return still, _sums_start([p for p, _ in still]), left + out, come
    leave, arrive = left, []
    moved = [i for i in range(n_them) if s_them[i] != s_new[i] or then_p[i] is not them_p[i]]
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
        return (not rune_layers.isdisjoint([sid] + turned.get(sid, [])) or
                bool(rune_stats) and not rune_stats.isdisjoint(heromodel.sources(sid, fed, turned, cls_new or cls_old)))
    pair = [it for it in ((entry or {}).get('item'), item) if it]
    own_units = {}
    # сколько урона герою даёт единица стата на оружии этого слота (heromodel.context, поле worth: сервер)
    worth = ((hero or {}).get('worth') or {}).get(slot) or {}
    arm = next((sid for sid, v in worth.items() if v > 0 and (table.get(sid) or {}).get(weapondmg.KEY)), None)

    def own_measure(sid):
        """Мера свойства самой вещи — одна на оба расчёта (без вставок и «как есть»)."""
        if sid not in own_units:
            own_units[sid] = own_unit(cat, sid, pair, ilvl, passport)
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
    rich = richer((entry or {}).get('item'), item)      # ответ, когда выигрывает вещь побогаче
    mixed = rich is not None
    even = None         # ответ при одной защите баз (вещи разной редкости) — считается ниже, когда judge уже есть

    def decide(old, new, stripped, reuse=None, raw=None):
        """Ответ по паспортам надетой и новой вещи: (verdict, lines, score, same, how, tie) — how: 'kind' — решила
        база по плану, 'tie' — решила «если остальное равно», 'even' — решил ответ при одной защите баз, None —
        строки."""
        verdict, lines, score, same, tie = judge(old, new, stripped, reuse, raw)
        if counted:
            return verdict, lines, score, same, None, tie
        # смешанный обмен, что MIXED объявил равенством, решает база по плану при любом счёте (задание 24, часть В)
        verdict, by_kind = settle(kind, verdict, lines, apart[0])
        by_tie = False
        if not by_kind:
            verdict, by_tie = last(verdict, lines, tie)
        if even is not None and verdict != rich and even['verdict'] == rich and not parted():
            return rich, lines, score, same, 'even', tie
        return verdict, lines, score, same, 'kind' if by_kind else 'tie' if by_tie else None, tie

    def parted():
        """Выживаемость героя заметно меняется не в сторону вещи побогаче: защиту базы он теряет или получает на деле, и ответ «при одной
        защите баз» спорил бы с её процентом."""
        was, then, bar = lived[0] or (None, None, 0)
        return bool(bar) and round((firm.worth(then) - firm.worth(was)) / bar, 2) * (1 if rich == 'better' else -1) <= -TIE

    def charms_on():
        """Надетые обереги героя (charmuse.Held) — для строки «Ячейки для оберегов» (cells_told)."""
        import charmuse         # charmuse сам стоит на этом модуле
        return charmuse.Held(cat, hero, worn, key, item, gone)

    apart = [0.0]           # judge: счёт для базы по плану (tally; decide)
    heard = [None]          # judge: слово по итогу героя (hero_word), когда его даёт он (counted)
    frame = []              # judge: строка «База» основного счёта — для by_rows
    seq = once('seq', (plan,), lambda: with_beside(cat, slot_seq(plan, slot)))       # статы, чьи строки сравнивают
    # «Урон героя» (geardmg): сколько урона у героя с той и с другой вещью — одной строкой вместо отдельных свойств урона, на месте
    # первого из них в списке слота (damage_spot). Надето оружие, которым герой не бьёт (Meter.judges), — на «Уроне оружия» и своих
    # свойствах
    meter, spot, quick = (hero or {}).get('meter'), (1, None), bool(prep.get('lean'))
    if meter is not None:
        if not meter.judges(key, cls_old, cls_new, awaited(plan, slot)):
            meter = None
        else:
            # крафт: место строки, что решает до духа и какие базы ждёт план, — раз на место (setup)
            near = setup[(slot, key)] if setup is not None else {}
            if 'dealt' not in near:
                near['dealt'] = damage_place(where, plan, slot, meter, numbers, seq, table)
            spot, dealt_at = near['dealt'][0], near['dealt']
            dealt_rest, dealt_unit = meter.rest(key, worn or {}, keys.values(), gone), meter.unit(pair, dealt_at[4], ilvl, key, gone)

    # защита героя — тоже одним числом (toughness): здоровье, энергощит, барьер, уклонение, блок, отклонение и броня весят столько, на
    # сколько они меняют выживаемость героя. listed — статы защиты, которые слот ищет (список и цели плана); свой предел в списке —
    # своя мера. Запас у героя один: слот ищет энергощит — в счёт идёт и заметная разница здоровья (judge: beside), и наоборот
    firm = once('soak', (cat, hero), lambda: toughness.of(
        cat, hero, lambda v: (hit_reduction(table.get(toughness.ARMOUR), v, toughness.foe(hero)) or 0) / 100.0))
    # Слово даёт итог героя (hero_word) — у всего, что он носит. Флакон, оберег и монету он не видит, а «Крафту» о надетом (prep plain)
    # отвечает прежний счёт строк списка: tally
    counted = firm is not None and not alone and slot not in (*flaskplaces.IDS, coins.ID) and not prep.get('plain')
    if counted:
        rich, mixed = None, False       # защита базы — уже в живучести: второго расчёта, при одной защите баз, нет

    def sockets_of():
        """Гнёзда героя, в которых руны у обеих сторон стоят как лучше: (с надетой, с новой вещью) — runeset.Place. None — свободных нет."""
        at = {k: worn[k]['item'] for k in them_at + ([key] if entry else []) + gone}
        free = once('free', tuple(at.values()), lambda: runeset.free(cat, at, hero.get('level')))
        if not free:
            return None

        def parts(rows, free=free):
            return tuple(runeset.part(cat, free[k], c, p, s) for k, p, c, s in rows if k in free)

        def made(more):
            # что у героя делается из чего: своих таких строк у вещи нет — одно на все сравнения места
            if moved or any(heromodel.binds(p) for p, _c in more):
                tie = lambda: runeset.Links(cat, hero, others_cls + more, fed, turned)          # noqa: E731
                return tie() if moved or len(more) != 1 or more[0][0] is not old else once('tied', (others_cls, old), tie)
            return once('ties', (others_cls,), lambda: runeset.Links(cat, hero, others_cls, *once('links', (others_cls,), lambda: links(others_cls))))
        if moved:
            # в гнезде с руной атрибута (laid) у стороны «стало» другой руны нет
            new_free = dict({k: v for k, v in free.items() if k not in laid}, **runeset.free(cat, laid, hero.get('level'))) if laid else free
            mates = [parts(((k, hands.take(cat, p, s, hero), c, s) for k, p, c, s in zip(them_at, ps, them_cls, shares)), at_) for ps, shares, at_ in (
                (them_p, s_them, free), (then_p, s_new, new_free))]
        else:
            mates = [once('mates', (others_cls, free), lambda: parts((k, p, c, s) for k, (p, c), s in zip(them_at, others_cls, s_them)))] * 2
        mine_at, off = free.get(key, ()), parts((k, p, c, s) for k, (p, c), s in zip(gone, left, s_left))
        return (runeset.Place(mates[0] + off, runeset.shared(cat, mine_at, s_old), made(([(old, cls_old)] if entry else []) + leave)),
                runeset.Place(mates[1], runeset.shared(cat, mine_at, s_new[n_them]) if runeset.takes(cat, item) else (), made([(new, cls_new)] + arrive)))
    place = sockets_of() if counted else None

    def other_gives(it, p, cls, share, given):
        """Что вещи дают вставки, кроме рун, которые переставляют."""
        own = runeset.free(cat, {key: it}).get(key) if place is not None and given else None
        return runeset.aside(given, runeset.part(cat, own, cls, p, share)) if own else given
    keep_old = once('kept', (old,), lambda: other_gives((entry or {}).get('item'), old, cls_old, s_old, gives_old)) if place is not None else gives_old
    keep_new = other_gives(item, new, cls_new, s_new[n_them], gives_new)
    # Сопротивления героя — со вставками надетой вещи и с той, и с другой: такие же вставят и в новую. Без них огонь, который надетая добирает
    # до предела вставкой, у новой вещи был бы прибавкой, хотя у героя он тот же 75%
    lent = {s: v for s, v in keep_old.items() if s in toughness.RES}
    rune_stats = {x for given in (keep_old, keep_new) for x, v in given.items() if v}

    def defence():
        """Статы живучести слота, строки сравнения с ними, чего из них план не назвал и чей лучший аффикс — мера: того, что слот ищет;
        «если остальное равно» — только когда ищет одно его."""
        own = ranked(where, slot, seq)
        if counted:
            got = named_guard(table, seq, floors)
        else:
            got = defended(table, own, floors, plan.get('lowered') or ()) if firm is not None else set()
        asked = own + [({'id': sid}, None if lst is None else 'sum') for sid in floors if not any(x['id'] == sid for x, _ in seq)]
        rows = pool_rows(table, plan, asked, got, counted)
        beside = {w['id'] for w, _g in rows if w.get('pool')}
        seek = {w['id'] for w, g in asked if w['id'] in got and g != 'tie'} or got
        # один хаос мерой места не служит: лучший его аффикс — малая доля живучести (defended)
        return got, rows, beside, seek if seek - {toughness.CHAOS} else got | beside
    listed, wide, unnamed, sought = once('defence' if not counted else 'whole', (plan, firm), defence)

    # такой вещи счёт урона не знает; живучесть до и после и её мера, итоги героя и стороны с лучшими рунами (judge) — для строк и причины
    dealt_blind, lived = [False], [None, None, (None, None)]
    buried = [()]           # judge: статы списка, что внутри «Урона героя» (dealt)

    def dealt(old, new, leave, arrive, cut):
        """Строка «Урон героя» для паспортов old и new (None — показывать нечего) и статы списка, что уже внутри неё. cut — какие
        строки вещей в счёте (geardmg.Meter.cut)."""
        pair, was, then = ((entry or {}).get('item'), item), [old] + [p for p, _ in leave], [new] + [p for p, _ in arrive]
        dex = [hero_attr(hero, 'dex', worn_stats.get('dex', 0), sum(p['stats'].get('dex', 0) for p in ps))
               for ps in (was, then)] if meter.dmg.aims else (None, None)
        got = damage_line(table, meter, dealt_at, key, pair, cut, dealt_rest, dealt_unit, was, then, dex, quick)
        if got is None:
            dealt_blind[0] = True       # такой вещи счёт урона не знает: свойства урона — отдельными строками, как без него
        return got or (None, ())

    def one_meets(sid, old, new, leave, arrive):
        """Порог автора на стате sid, который берёт только одна из вещей (из нескольких таких — самый высокий), или None."""
        marks = floors.get(sid)
        if not marks:
            return None
        a, b = (p['stats'].get(sid, 0) + sum(q['stats'].get(sid, 0) for q, _ in more) for p, more in ((old, leave), (new, arrive)))
        return max((m for m in marks if (a >= m) != (b >= m)), default=None)

    def best_firm(old, new, was, unit):
        """Сколько живучести герою с числами was (надетое — паспорт old) прибавит лучший аффикс защиты на этом слоте (toughness.best);
        unit — лучший аффикс стата числом героя. Крафт: раз на надетую и базу новой вещи (setup)."""
        if setup is None:
            return firm.best(was, {s: unit(s) for s in sought})
        memo, k = setup[(slot, key)].setdefault('firm', {}), (id(old), cls_new, item.get('base_id') or item.get('base_en') or item.get('base'))
        got = memo.get(k)
        if got is None or got[0] is not old:
            got = memo[k] = (old, firm.best(was, {s: unit(s) for s in sought}))
        return got[1]

    def judge(old, new, stripped, reuse=None, raw=None, rest=(others_cls, acc, leave, arrive), cut=None):
        """Ответ по паспортам надетой и новой вещи, без базы по плану и «если остальное равно»: (verdict, lines,
        score, same, tie) — tie: счёт «если остальное равно» (решает его decide, last). reuse — (строки родителя по
        статам, статы, где вещи различаются): строки остальных статов — родителя; raw — сюда строки по статам; rest —
        остальное надетое (rest_of); cut — какие строки вещей в уроне героя (dealt): None — по stripped."""
        others_cls, acc, leave, arrive = rest
        apart[0] = 0.0
        dressed = place is not None and stripped and (only is None or not only.isdisjoint(GUARD))      # обе стороны — с лучшими рунами
        got = sides['now'].get(id(old)) if sides is not None and not leave else None
        if got is not None and got[0] is old:
            sums_now, tot_now, held = got[1:]
        else:
            sums_now = _sums_more(acc, ([old] if entry else []) + [p for p, _ in leave])
            tot_now = totals(others_cls + ([(old, cls_old)] if entry else []) + leave) if hero is not None else None
            tot_now = runed(tot_now, lent) if stripped else tot_now
            held = []       # черты героя и числа его защиты с надетой: одни на все сравнения с ней
            if sides is not None and not leave:
                sides['now'][id(old)] = (old, sums_now, tot_now, held)
        sums_new = _sums_more(acc, [new] + [p for p, _ in arrive])
        tot_new = totals(others_cls + [(new, cls_new)] + arrive) if hero is not None else None
        tot_new = runed(tot_new, lent) if stripped else tot_new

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
            """Мера стата sid для стата того же запаса (beside): она же, что у его собственной строки. У самоцвета — только его аффикс: 40%
            сопротивления, что бывают у колец, лучшей строкой самоцвета не назвать — её вес вышел бы вчетверо больше настоящего."""
            own = _own(dict(table[sid], _id=sid), old, new)
            unit = slot_measure(sid, own_measure(sid) if own else unit_of(where, sid, slot, ilvl, own=slot == jewels.ID))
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
        # сколько живучести прибавил каждый её стат и сколько её даёт лучший аффикс защиты слота
        firmer, bar, bent, lived[0], both = {}, 0, ({}, {}), None, (None, None)
        if dressed or (listed or unnamed) and (only is None or not only.isdisjoint(listed | unnamed)):
            if not held:
                skin = heromodel.traits(cat, hero, others_cls + ([(old, cls_old)] if entry else []) + leave)
                side = place[0].side(firm, tot_now, skin, cls_old, runeset.cores(old, True)) if dressed else None
                held[:] = skin, *(side.fit() if dressed else (tot_now, firm.state(tot_now, skin))), side
            bent = held[0], heromodel.traits(cat, hero, others_cls + [(new, cls_new)] + arrive)
            tot_now, was, then = held[1], held[2], None
            if dressed:
                both = held[3], place[1].side(firm, tot_new, bent[1], cls_new, runeset.cores(new, True))
                tot_new, then = both[1].fit()
            else:
                then = firm.state(tot_new, bent[1])
        if (listed or unnamed) and (only is None or not only.isdisjoint(listed | unnamed)):
            bar = (best_firm(old, new, was, pool_unit) or (GAIN if slot == jewels.ID else LONE if counted else 0)) if was and then else 0
            if bar:         # иначе живучесть здесь не мера: лучший аффикс её уже не прибавит (предел взят), — доли лучших аффиксов, как у прочих
                near = firm.parts(was, then, listed | unnamed)
                seen = listed | {s for s in unnamed if abs(near[s]) >= TIE * bar}
                firmer = {s: x for s, x in (near if seen >= unnamed else firm.parts(was, then, seen)).items() if s in seen}
                # стат защиты, который список слота меряет своим пределом, — своей строкой: в «Живучести героя» он прежний
                lived[:] = (was, dict(then, **{s: was[s] for s in toughness.STATS if s not in listed and s not in unnamed}), bar), (tot_now, tot_new), both
        # тот же запас даёт и стат, которого список слота не назвал («Здоровье» на амулете, где план ищет энергощит): его строка — только
        # с заметной переменой
        rows = [(w, g) for w, g in wide if (not w.get('pool') or w['id'] in firmer)
                and (only is None or w['id'] in only or w['id'] == spot[1] and DAMAGE in only)]
        first, rare, common, low, same = [], [], [], [], []
        if base and base.get('delta'):
            first.append({'id': 'base', 'name': tr('База'), 'short': tr('База'), 'unit': '', 'cap': None, 'cls': 'base',
                          'now': base.get('now'), 'new': base.get('new'), 'delta': base['delta'], 'd': base['delta'],
                          'minor': False, **({'wish': True} if base.get('wish') else {})})
        if (only is None or seekmod.LINE in only) and seekmod.stats_of(plan, slot)[0]:
            wish = seek_line(cat, plan, slot, pair, bare_of(old), bare_of(new), names, ilvl, lang)
            if wish:
                first.append(wish)
                if raw is not None:
                    raw[seekmod.LINE] = ('rare', dict(wish))
        if counted and seekmod.aims(plan, slot):
            first.append({'id': seekmod.AIM, 'cls': 'floor', 'group': 'order', 'aim': seekmod.aims(plan, slot), 'name': '', 'short': '', 'd': 0.0, 'delta': 0, 'minor': True})
        hurt, sunk = None, ()
        if meter is not None and (only is None or DAMAGE in only):
            hurt, sunk = dealt(old, new, leave, arrive, cut or ('bare' if stripped else None))
            buried[0] = sunk
        for w, grp in rows:
            sid = w['id']
            if sid not in table:
                continue
            if sid in sunk:
                # свойство урона — внутри «Урона героя»: своей строки у него нет, и порог плана на нём ответа не решает — как у
                # статов оружия внутри «Урона оружия». Уровень умений решает, как решал: порогом плана и по порядку списка
                if sid == spot[1] and hurt is not None:
                    (rare, common, low)[spot[0]].append(hurt)
                    if raw is not None:
                        raw[DAMAGE] = (('rare', 'common', 'low')[spot[0]], dict(hurt))
                if not (meter.level(sid) and (by_level(where, sid, slot, meter) or one_meets(sid, old, new, leave, arrive))):
                    continue
            if reuse is not None and sid in reuse[0] and reuse[1].isdisjoint(
                    [sid, *(table[sid].get('beside') or ()), *(
                        # руны встают по всей защите героя: сменилась она где угодно — может смениться и этот стат
                        toughness.STATS if dressed and sid in GUARD or sid in firmer and any(bent) else toughness.LINKED[sid] if sid in firmer else ())]):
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
            crossed = one_meets(sid, old, new, leave, arrive)
            # Строка нужна, когда стат на вещах разный — или у героя он разный из-за другого: числа вещи, от которого его даёт
            # узел дерева (fed), или стата, из которого узел его делает (turned).
            # Одинаковый обычный стат решению не помогает (он остаётся в паспорте вещи); одинаковый редкий показываем: видно,
            # что главное то же самое.
            by_hero = (sid in fed and tot_now[sid]['byItem'] != tot_new[sid]['byItem']
                       or sid in turned and tot_now[sid]['came'] != tot_new[sid]['came']
                       or dressed and sid in GUARD and runes_moved(tot_now[sid], tot_new[sid]))
            still = a == b and la == lb and not (by_hero and tot_now[sid]['total'] != tot_new[sid]['total']) and not (scarce and a)
            if still:
                if a or la:
                    same.append(sid)
                if not firmer.get(sid):
                    if raw is not None:
                        raw[sid] = ('same' if (a or la) else 'skip', None)
                    continue
            cap = None if alone else w.get('cap', st.get('cap'))
            if tot_now is not None and 'cap' not in w and (tot_now.get(sid) or {}).get('cap') is not None:
                cap = tot_now[sid]['cap']        # порог с прибавками к нему (максимум сопротивления) — у героя
            model = tot_now is not None and heromodel.modelled(cat, sid)
            if (model and tot_now[sid]['total'] is not None and not st.get('limit') or sid in firmer
                    or counted and sid not in APART and meter is not None and not dealt_blind[0]):
                # «итог героя» (слово автора 26.12.2026): стат, что программа меряет итогом героя, — здоровье, щит, уклонение, мана… —
                # решает тем, что даёт герою, а не порогом цели; порог решает у остальных: дух, скорость бега, ячейки оберегов (APART), а
                # пока урон не посчитан — и у прочих свойств списка
                crossed = None
            ln = {'id': sid, 'now': _num(a), 'new': _num(b), 'unit': st.get('unit') or '', 'cap': cap}
            if still:
                ln['still'] = True      # стат прежний, а живучесть меняет строка об ударе, чья доля стоит у него (toughness.parts)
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
            if cap is not None and tot_now is not None and tot_now[sid].get('cap') != tot_new[sid].get('cap'):
                # предел с новой вещью другой: «+5% к максимальному сопротивлению огню», «Ваш максимум сопротивлений: 78%» — на ней, на
                # той, что уходит, или от числа предмета. Строка — о том, что у героя работает: 80 при пределе 75 и 80 при пределе
                # 78 — это 75 и 78
                was, then = tot_now[sid]['cap'], tot_new[sid]['cap']
                ha, hb = min(ha, was), min(hb, then)
                if 'cap' not in w:
                    ln['cap'], bound = then, max(was, then)
            if bound is not None:
                ln['hero'], ln['heroNew'] = _num(ha), _num(hb)
                # числа героя — без вставок этого слота: с тем, что видно в окне героя, они не сойдутся (сопротивления — с ними: lent)
                ln['noRunes'] = bool(stripped and rune_made(sid) and not (sid in lent and tot_now is not None))
                useful, over, more = to_bound(ha, hb, bound)
                if lst is not None:
                    spare = more
            elif model and tot_now[sid]['total'] is not None and tot_new[sid]['total'] is not None:
                # итог героя: плоское — с его «увеличениями» и «more», процент вещи — от его плоской суммы; в строке — числа окна персонажа
                ha, hb = tot_now[sid]['total'], tot_new[sid]['total']
                ln['hero'], ln['heroNew'] = _num(heromodel.seen(tot_now[sid])), _num(heromodel.seen(tot_new[sid]))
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
                    seen = (hit_reduction(st, heromodel.seen(t), hero['level']) for t in (tot_now[sid], tot_new[sid])) if tot_now is not None else (da, db)
                    ln['dr'] = [shown_reduction(x) for x in seen]
            # Мера: доля лучшего аффикса стата на таком слоте. У свойства самой вещи (броня доспеха, дух
            # скипетра) аффикс меняет вещь, а не героя, — мера та же по смыслу: сколько прибавит свойству
            # лучший один аффикс на такой базе (own_unit). Данных о таких аффиксах нет — доля этого стата
            # у героя со всех вещей.
            own = _own(st, old, new)
            unit = slot_measure(sid, own_measure(sid) if own or st.get('granted') else unit_of(where, sid, slot, ilvl))
            if scarce:
                pass
            elif meter is not None and not dealt_blind[0]:
                if any(map(meter.arm, pair)) and meter.idle(sid):
                    # урона герою не прибавит. Урон самого оружия (бьёт щит) нужен другим умениям: он — в «если остальное равно»; прочие
                    # такие свойства (меткость, которой хватает) не решают ничего
                    unit, grp = (unit, 'tie') if st.get(weapondmg.KEY) else (float('inf'), grp)
            elif arm and sid != arm and sid in worth and own_measure(arm):
                # стат, что и сам меняет урон героя (уровень умений, крит): его лучший аффикс — не мера рядом с уроном
                # оружия, чей лучший аффикс прибавляет герою в разы больше. Мера — прибавкой к урону героя: столько стата, сколько
                # даёт её лучший аффикс урона оружия (invest.Damage.worth); урона не прибавляет — разницы нет
                unit = own_measure(arm) * worth[arm] / worth[sid] if worth[sid] > 0 else float('inf')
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
            if sid in firmer and sid in toughness.RES:
                ln['affix'] = round(d, 2)       # дыра в сопротивлении заметна и сама по себе (plain): мерой своих аффиксов
            if sid in firmer:
                # живучесть: сколько её прибавил этот стат (worth — как toughness.worth) — долей лучшего аффикса защиты
                ln.update(firm=True, worth=round(firmer[sid], 4))
                d = firmer[sid] / bar
            if alone and la != lb:
                # итога героя нет (бонусы предмета — не ему): процент на предмете — долей лучшего процента на таком слоте
                useful = d = d + layers_apart(la, lb, {'inc': inc_unit(where, sid, slot, ilvl), 'more': more_unit(where, sid, slot, ilvl)},
                                              st.get('less'))
            weighed(ln, d, useful, spare, big, over, scarce, bound, grp, numbers.get(sid))
            if counted and sid == flaskplaces.CELLS:
                lost = (tot_now[sid]['total'] or 0) - (tot_new[sid]['total'] or 0)
                if lost > 0:
                    # сколько ячеек останется: оберег, надетый сверх насчитанных, свою открыл сам (server._cells_top)
                    ln['left'] = int(max([tot_now[sid]['total'], *filter(None, map(flaskplaces.cell_of, worn or ()))]) - lost)
            if counted and sid == RUN and slot != jewels.ID and b < a:
                # вниз порог — на ступень ниже цели: выше него потерю взвесит итог героя (hero_word); и малая — не мелочь: цели больше нет
                if crossed is not None:
                    ln.update(floor=_num(crossed), minor=False, gave=True)
                crossed = max((m for m in floors.get(sid) or () if a >= m - STEP > b), default=None)
            if crossed is not None:
                ln['floor'] = _num(crossed)
                # Порог автора берёт только одна из вещей: строка встаёт к верхней группе на месте своего стата и
                # решает, как она, — но не мерой разницы, а самим порогом («дух скипетра от 120»: 123 против 100).
                ln.update(delta=1 if b > a else -1, minor=False, cls='floor')
            group = 'rare' if scarce or crossed is not None else 'low' if grp == 'tie' else 'common'
            (rare if group == 'rare' else low if group == 'low' else common).append(ln)
            if raw is not None:
                raw[sid] = (group, dict(ln))
        if hurt is not None and spot[1] is None:
            common.append(hurt)
            if raw is not None:
                raw[DAMAGE] = ('common', dict(hurt))
        if raw is not None and not frame:
            frame.extend(([dict(ln) for ln in first if ln['id'] != seekmod.LINE], sunk))
        lines = first + rare + common + low     # внутри каждой группы — порядок списка
        if counted:
            cells = next((ln for ln in lines if ln.get('left') is not None), None) if only is None else None
            free = cells_told(cells, charms_on(), tot_new) if cells else None
            if free is not cells:           # тихая строка — последней
                lines = [ln for ln in lines if ln is not cells] + [free]
            was, then, bar = lived[0] or (None, None, 0)
            heard[0] = told = hero_word(lines, firm.worth(then) - firm.worth(was) if was else 0.0, hurt['worth'] if hurt else 0.0, bar,
                                        meter is None or dealt_blind[0], not entry and not leave, spent((entry or {}).get('item')), small=slot == jewels.ID)
            if told['shown']['own']:
                for ln in lines:
                    if ln['id'] == told['by'] or told['by'] == seekmod.LINE and ln['id'] == seekmod.AIM:
                        ln['decides'] = True
            return told['verdict'], lines, told['total'] / LONE, same, 0.0
        verdict, score, tie, apart[0] = tally(lines)
        return verdict, lines, score, same, tie

    bare_old, bare_new = bare_of(old), bare_of(new)

    def guard_of():
        """Строки защиты прочих сравнений с этой же надетой — прямо (Guard). None — их знает только само сравнение: живучесть здесь не мера,
        вещи разных классов, доля бонусов у этого места своя, строка вещи связывает статы героя, мера стата — не его аффикс."""
        if (not lived[0] or not entry or cls_old != cls_new or leave or arrive or s_old or s_new[n_them]
                or any(p.get('boosts') or heromodel.binds(p) for p in (old, new))):
            return None
        rows, level = {}, (hero or {}).get('level')
        for w, grp in wide:
            sid, st = w['id'], table.get(w['id']) or {}
            capped, held = st.get('cap') is not None, w['id'] in listed or w['id'] in unnamed
            if sid not in GUARD or not st:
                continue
            if ('cap' in w or st.get('less') or st.get('flag') or st.get('granted') or st.get(weapondmg.KEY) or not capped and not held
                    or not capped and limits_mod.value(limits, sid) is not None or not held and floors.get(sid)
                    or (any(map(meter.arm, pair)) and meter.idle(sid) if meter is not None else arm and sid in worth)):
                continue
            eff = st if not capped and st.get('effect') and level and slot_measure(None, res_unit(where, slot, ilvl)) else None
            rows[sid] = (grp, bool(w.get('pool')), rares[sid] if sid in rares else not w.get('beside') and is_rare(where, sid, slot),
                         numbers.get(sid), slot_measure(sid, unit_of(where, sid, slot, ilvl)) or 0 if capped else None,
                         heromodel.modelled(cat, sid), sid in fed or sid in turned,
                         eff if hit_reduction(st, 0, level) is not None else None)
        return Guard(firm, lived[0][0], lived[0][2], listed, unnamed, heromodel.traits(cat, hero, others_cls + [(bare_new, cls_new)]),
                     others_cls, cls_new, rows, level, lst is not None, Guard.figures(bare_old, lived[1][0]), lent, place and place[1], charms_on())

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
    if only is not None:
        if raw is None:
            return {}
        judge(bare_old, bare_new, True, None, raw)
        got = {'lines': raw, 'frame': (frame[0], kind, rich if lazy else None), 'sunk': frame[1], 'counted': counted,
               'blind': meter is None or dealt_blind[0]}
        if only and only <= GUARD:
            got['guard'] = guard_of()
        return {'_raw': got}
    if mixed and not prep.get('direct') and not lazy:
        even = even_of()
    verdict, lines, score, same, how, tie = decide(bare_old, bare_new, True, reuse, raw)
    word = heard[0]
    survived, sums, fitted = lived      # до прочих расчётов (при одной защите баз, как база, со вставками): строка — о том, что решало
    shares = None
    if counted and meter is not None and not dealt_blind[0] and not prep.get('lean'):
        # уровень умений, что внутри «Урона героя», слова не решает (speaks): своей строки у него нет — он в расшифровке урона
        lines = [ln for ln in lines if ln['id'] not in buried[0]]
        shares = {'meter': meter, 'ask': (key, ((entry or {}).get('item'), item), dealt_rest, tuple(k for k in gone if (worn.get(k) or {}).get('item'))), 'line': None, 'at': 0}
    if lazy and verdict != rich and not parted():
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
        bv, bl, bs, _, bt = judge(white_old, white_new, True, rest=rest, cut='base')
        bv, by = settle(kind, bv, bl, apart[0])      # понижённое MIXED «так же» — как в decide
        basis = 'better' if (bv if by else last(bv, bl, bt)[0]) == 'better' else None
    back = {s for s, x in sums[0].items() if s in sums[1] and runes_moved(x, sums[1][s])} if sums else set()
    if survived and not prep.get('lean'):
        lines = survival_line(firm, lines, *survived, side=0 if how != 'tie' else 1 if verdict == 'better' else -1,
                              aside=set(toughness.RES) - listed - unnamed - set(plan.get('lowered') or ()), back=back)
        # числа героя не те, что сейчас, а с лучшими рунами: сказано один раз — у «Выживаемости героя», нет её — у самих строк
        aside = {sid for side in fitted if side is not None for sid in side.shifted()}
        top = [ln for ln in lines if ln['id'] == SURVIVAL] or [ln for ln in lines if ln['id'] in aside and ln.get('hero') is not None]
        for ln in top if aside else ():
            ln['runes'] = True
        # строки об ударе по герою, что уходят с надетой («33% шанс избежать снаряда») и приходят с новой, — её же части
        for ln in lines if sums else ():
            if ln['id'] == SURVIVAL:
                ln.update(blow_parts(cat, hero, firm, (now_set, new_set), sums, n_them,
                                     ([worn[k]['item'] for k in [key] * bool(entry) + gone], [item]), {x['id'] for x in lines}, lang))
        if counted:
            # «17% увеличение уклонения» — внутри «Выживаемости героя»: что оно дало герою, говорит её часть «Уклонение 14692 → 15124»
            within = {gid for ln in lines if ln.get('firm') and ln.get('heroNew') is not None for gid in (table.get(ln['id']) or {}).get('inc') or ()}
            lines = [ln for ln in lines if ln.get('firm') or ln.get('decides') or not within.issuperset((table.get(ln['id']) or {}).get('ids') or (None,))]
    if kind:
        # строка базы по плану — сразу за базой, названной по имени; тихая, пока не решила (поправка 6 ведущей: как
        # строки «если остальное равно» — без цвета, в ▲▼ шапки не считается); решила — цвет стороны и обводка
        at = sum(1 for ln in lines if ln['cls'] == 'base' or ln['id'] in (seekmod.LINE, seekmod.AIM))
        lines = lines[:at] + [dict(kind, decides=by_kind, minor=not by_kind)] + lines[at:]
    if shares and not any(ln['id'] == DAMAGE for ln in lines):
        # урон почти прежний, и строки о нём нет; но одна строка могла его отнять, а другая вернуть — тогда она есть, тихая: место — за живучестью
        now, new_ = (meter.dps(key, it, 'bare', dealt_rest[i]) for i, it in enumerate(shares['ask'][1]))
        if now and new_:
            shares['line'] = dict(meter.line(now, new_, dealt_unit), cls='grow', minor=False)
        shares['at'] = 1 + max((i for i, ln in enumerate(lines) if ln.get('firm') or ln['id'] == SURVIVAL or ln['cls'] in ('base', 'kind', 'scarce', 'floor')),
                               default=-1)
    wish, aim = next((ln for ln in lines if ln['id'] == seekmod.LINE), None), next((ln for ln in lines if ln['id'] == seekmod.AIM), None)
    if aim:
        lines, chief = aim_told([ln for ln in lines if ln is not aim], aim, wish, word['shown'])
    if wish:
        # части живучести остаются: из них её процент
        lines = [ln for ln in lines if ln is wish or ln.get('firm') or ln['id'] not in wish['told']]
    # крафту «что решило» не нужно; два числа (split) — ответ игроку и на «Верстаке», где сравнивает крафт
    split = counted and word['shown']['split']
    by = (None if prep.get('lean') and not split and not (wish or {}).get('decides') else decided_by(verdict, lines, how, even, table, names) if not counted else
          named_by(word['by'], next((ln for ln in lines if ln['id'] == word['by']), None), lines, table, names))
    if aim and aim.get('decides') and not wish:
        by = {'id': chief, 'short': seekmod.AIMS[chief], 'own': False, 'sought': True}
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
        # с лучшими рунами у обеих сторон ответ от того, что вставлено сейчас, не зависит
        as_is = decide(old, new, False)[0] if place is None else verdict
        runes = {'now': rows(old, cls_old, gives_old), 'new': rows(new, cls_new, gives_new),
                 'sockets': [old.get('sockets') or 0, new.get('sockets') or 0], **({'best': True} if place is not None else {}),
                 # с тем, что вставлено сейчас, ответ другой — только тогда о вставках и стоит говорить
                 'verdict': as_is if as_is != verdict else None}
    if entry and len(entry['item'].get('mods') or ()) == len(item.get('mods') or ()) and signature(entry['item']) == signature(item):
        verdict = 'worn'
        if runes:
            runes['verdict'] = None
    res = {'verdict': verdict, 'lines': lines, 'score': round(score, 2),
            # «если остальное равно»: её счёт и решила ли она; в действующем списке слота нет ни одного стата
            'tie': round(tie, 2), 'byTie': how == 'tie' and verdict != 'worn',
            # …и список этот — свой: так сказал автор (о прочем план молчит), а итогу героя (counted) список не нужен
            'empty': bool(lst and lst.get('own')) and not counted and not any(lst[g] for g in buildstage.GROUPS),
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
            # итог героя выше, а живучесть упала — решать игроку: чем он выше, видно из двух чисел (said); не видно (решил стат, которого
            # итог героя не видит) — скажет «решает …»
            'by': by if verdict in ('better', 'worse') or split and (word['shown']['own'] or word['ran'] or not word['shown']['pure']) else None,
            'worn': dict(zip(('name', 'base'), gamedata.item_words(cat, entry['item']))) if entry and not prep.get('lean') else None}
    if place is not None:
        # статы, которые меняют руны, — с лучшими рунами до замены и после неё: чего герою не хватит (craftdesk.Desk.holes) и скольким
        # боссам хватит одного удара (server.App._boss_counts)
        moves = set(runeset.ELEMENTS).union(*(side.sids for side in fitted if side is not None)) if sums else ()
        res['fitted'] = {s: tuple(t[s]['total'] or 0 for t in sums) for s in sorted(moves) if s in sums[0]}
    if shares:
        res['_shares'] = shares             # из чего «Урон героя» — спросит и допишет окно (server._damage_told)
    if counted:
        # слово по итогу героя: проценты и кто его дал; крафту — ещё и без округления (craftcore.Core.gain)
        res['whole'] = dict(word['shown'], raw=word['raw']) if prep.get('lean') else word['shown']
        if fitted[1] is not None and not prep.get('lean'):
            change = fitted[1].changes()
            if change:
                # с нынешними рунами, пока их не сменили: новая вещь — с такими же, как в надетой
                bare = percent(fitted[1].worth(fitted[1].now) - fitted[0].worth(fitted[0].now))
                # те же руны и так нужны герою, а в самом предмете их нет (самоцвет, кольцо): к находке они не относятся
                if bare <= -NOTED or change != fitted[0].changes() or any(key in places for _now, _kind, places in change):
                    res['swap'] = {'runes': change, 'bare': bare if bare <= -NOTED else None}
    # о доле бонусов окно говорит, только когда она задевает вещи самого сравнения: вещь слота, то, что уходит с ней, или вещь
    # остального, чья доля меняется; фокус в остальном при сравнении шлема — числа героя с ним, но без строки
    said = ([(key, cls_new, s_old or s_new[n_them], s_new[n_them] or s_old)] if s_old or s_new[n_them] else [])
    said += [(k, c, s, s) for k, (_p, c), s in zip(gone, left, s_left) if s] + [(them_at[i], them_cls[i], s_them[i], s_new[i])
                                                                               for i in moved if s_them[i] != s_new[i]]
    if alone:
        said, hero = [(key, cls_new, (0.0, None, None), (0.0, None, None))], alone_hero
    if said and not prep.get('lean'):
        told = shares_told(cat, plan, said, ((now_set, them + ([entry['item']] if entry else []) + [worn[k]['item'] for k in gone]),
                                             (new_set, them + [item])), hero)
        if told:
            res['share'] = told
    if hero is not None and not prep.get('lean'):
        # стат, который герой целиком превращает в другой: он в строке того другого (server._offs), и числа предметов в ней — после
        # превращения
        whole = tuple(heromodel.turned_whole(hero, pairs) for pairs in (now_set, new_set))
        if any(whole):
            res['turned'] = whole
            both, bound_up = (([bare_old], leave), ([bare_new], arrive)), {x for w in whole for pair in w.items() for x in pair}
            for ln in lines:
                if ln['id'] in bound_up:
                    ln['now'], ln['new'] = (_num(sum(heromodel.gives(p['stats'], ln['id'], w) for p in own + [p for p, _ in more]))
                                            for (own, more), w in zip(both, whole))
    if not prep.get('lean'):
        # что уже внутри урона и живучести, и атрибут, чьё здоровье или мана — в строках (числом и процентом): «не в счёт» их не зовут
        # (server._offs)
        near, told = [item] + [worn[k]['item'] for k in ([key] if entry else []) + list(gone) if worn.get(k)], []
        if meter is not None and not dealt_blind[0]:
            # вещь слота — без вставок, та, что уходит вместе с ней, — как есть (left)
            told.append(meter.told([(item, 'bare', key, dealt_rest[1])] + [(worn[k]['item'], cut, k, dealt_rest[0]) for k, cut in [(key, 'bare')] * bool(entry)
                                                                           + [(k, None) for k in gone] if worn.get(k)]))
        if survived:
            # строки об ударе по герою — внутри живучести: у новой вещи, у надетой и у той, что уходит с ней
            told.append({'stats': ('mana',) if mana_part(cat, hero, firm, (now_set, new_set), sums) else (),
                         'lines': {text for pairs in (now_set, new_set) for i in range(len(them_p), len(pairs))
                                                for text, got in heromodel.bearing(cat, hero, pairs, i) if set(got) - set(toughness.ASIDE)}})
            if any(x['layer'] == 'aura' for pairs in (now_set, new_set) for p, _cls in pairs for x in (p or {}).get('layered') or ()):
                # сила аур — внутри чисел, что даёт аура надетой вещи
                told[-1]['lines'] |= {x['text'] for it in near for x in (passport(it) or {}).get('asked') or () if x['gid'] == itemstats.AURA_UP}
        # из чего у героя сделаны статы строк, хоть через третий (heromodel.sources): здоровье — из силы, энергощит — из здоровья узлом.
        # Число узла («Maximum Life is 1») не меняет ничто; превращённый в другой целиком — в строке того другого (turned: server._offs)
        fixed = {*((hero or {}).get('becomes') or ()), *((hero or {}).get('voided') or ())}
        flows = {to: srcs for to, srcs in turned.items() if to not in fixed}

        def made_of(sid):
            return {x for c in {cls_old, cls_new} if c for x in heromodel.sources(sid, fed, flows, c)} - {sid}
        seen = {ln['id'] for ln in lines}
        rowed = frozenset(seen)
        if survived and (counted or SURVIVAL in rowed):
            # внутри живучести — и статы защиты, что переменились: у мелочи, которой список слота не назвал, своей строки нет. Слово по
            # итогу героя (counted) считает и ту, с которой живучесть почти прежняя и не показана. И ничья внутри стата: сила дала
            # здоровья столько, сколько отняла строка о нём. И стат, который вернули руны: от него зависит, где какая
            moved = {s for s, x in sums[1].items() if x['total'] != sums[0][s]['total']}
            seen |= {s for s in listed | unnamed if s in back or survived[0][s] != survived[1][s] or not moved.isdisjoint(made_of(s))}
        fed_by = seen.union(*map(made_of, seen)) - rowed - fixed - {x for side in res.get('turned') or () for x in side}
        if fed_by:
            pct = {gid for a in fed_by for gid in (table.get(a) or {}).get('pct') or ()}
            told.append({'stats': fed_by, 'lines': {x['text'] for it in near for x in (passport(it) or {}).get('asked') or () if x['gid'] in pct}})
        if told:
            res['dealt'] = {k: sorted(set().union(*(x[k] for x in told))) for k in ('stats', 'lines')}
    if raw is not None:
        # строки по статам — для сравнений «от этого предмета» (prior) и «по строкам» (by_rows); только у сравнений крафта
        res['_raw'] = {'lines': raw, 'ref': (entry or {}).get('item'), 'them': them, 'frame': (frame[0], kind, rich if lazy else None)}
    return res
