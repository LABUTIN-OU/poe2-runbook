# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Враждебные планы — для проверки, что план от незнакомого автора не выполнит код в окне программы, не сломает
страницу и ничего не запишет мимо библиотеки планов.

Поля плана генератор берёт из той же схемы, по которой план принимается (planguard): каждое поле, которое знает
проверка, получает по очереди враждебные значения. Два вида наборов:

  * TEXT — то, что проверка пропускает: разметка с обработчиком, закрытие атрибута и тега, ссылки javascript:
    и data:, кавычки и обратные апострофы, сущности, комментарии, текст до самого предела поля. Такой план
    ложится в библиотеку; страницы обязаны показать его текстом. Каждая вставка, если её выполнят, ставит
    отметку window.__hit = <номер> (по номеру видно поле), а разметка оставляет на странице элемент
    с атрибутом data-zz или тег x-zz — их ищет проверка страниц (hostile_pages.py).
  * REFUSED — то, что проверка обязана отвергнуть понятными словами: длинные строки, управляющие знаки и смена
    направления письма, пути с ..\\ и / в id, имена служебных свойств JavaScript, огромные числа, NaN, глубокая
    вложенность, повтор id и ключа, неизвестные поля, не те типы, лишние записи.

base() — план, в котором заполнено каждое поле схемы (свой маленький, на нём идут тесты); enrich(route, build) —
дописывает такие записи в настоящий план (на нём идёт проверка страниц: на нём видны все её части).

Для проверки языка страниц (lang_pages.py) — то, о чём программа обязана сказать словами: wrong_edits — правки, которых страница сама не
составит, wrong_files — файлы, которые планом не станут, wreck — план, который программа примет, а его ошибки назовёт на страницах.
"""
import copy
import itertools
import json
import re

import basepick
import buildplan
import coins
import core
import gamedata
import i18n
import jewels
import ladders
import planguard
import planlib
import treeplan

MARK = 'data-zz'            # атрибут вставленной разметки: найден на странице — разметка легла разметкой
HIT = '__hit={t}'           # отметка выполненного кода (в обработчике разметки — глобальная переменная окна)

# Наборы, которые проверка пропускает: (длинный вид, короткий вид для полей до 20–40 знаков). {t} — номер поля.
TEXT = {
    'img': ('<img data-zz src=x onerror=__hit={t}>', '<x-zz>{t}</x-zz>'),
    'dquote': ('"><svg data-zz onload=__hit={t}>', '"><x-zz>{t}'),
    'squote': ("'><svg data-zz onload=__hit={t}>", "'><x-zz>{t}"),
    'script': ('</script><script data-zz>__hit={t}</script>', '<x-zz>{t}</x-zz>'),
    'attr': ('" data-zz onmouseover=__hit={t} x="', '" data-zz x="{t}'),
    'sattr': ("' data-zz onfocus=__hit={t} autofocus x='", "' data-zz x='{t}"),
    'jsurl': ('javascript:__hit={t}', 'javascript:{t}'),
    'dataurl': ('data:text/html,<svg data-zz onload=parent.__hit={t}>', 'data:,{t}<x-zz>'),
    'template': ('${__hit={t}}`;__hit={t};//`+(__hit={t})+\'', '${__hit={t}}`'),
    'entity': ('&lt;svg data-zz onload=__hit={t}&gt;&#60;x-zz&#62;{t}', '&lt;x-zz&gt;{t}'),
    'close': ('</style></textarea></title></select><svg data-zz onload=__hit={t}>', '</style><x-zz>{t}'),
    'comment': ('<!-- {t} <x-zz> ]]> --!>', '<!--{t}'),
    'quotes': ('\'"`\\\\</ \\" \\\' ${{x}} {t} %s %d {{0}}', '\'"`\\{t}'),
    'longest': (None, None),       # текст ровно до предела поля
}

# Значения, которые проверка обязана отвергнуть.
CTRL = ['x\x00y', 'x\x07y', 'x\x1b[31my', 'x\x7fy', 'x\x85y', 'x\u202ey', 'x\u2066y', 'x\u200fy', 'x\u2028y',
        'x\ufeffy', 'x\ud800y', 'x\U000e0041y', 'x\uffffy']
PATHS = ['..\\..\\evil', '../../evil', '/etc/passwd', 'C:\\Windows\\x', 'a/b', 'a\\b', '.', '..', 'A:',
         '\\\\host\\share']
JS = ['__proto__', 'constructor', 'toString', 'valueOf', 'hasOwnProperty']
WRONG = {'text': [123, 1.5, True, None, [], {}, ['x']],
         'pattern': [123, True, None, [], {'a': 1}],
         'int': ['5', 5.5, True, None, 10 ** 30, -(10 ** 30), [], float('inf')],
         'num': ['5', True, None, 10 ** 30, float('inf'), float('-inf'), []],
         'flag': ['true', 1, 0, None, []],
         'one_of': ['x', 1, None],
         'items': ['x', 1, {}, None],
         'record': ['x', 1, [], None],
         'mapping': ['x', 1, [], None]}


# --- поля по схеме ----------------------------------------------------------------------------------------

def _pick(value, check):
    """Вид из either, которому значение соответствует сейчас (строка — первый, список — второй…)."""
    for k in check.kinds:
        found = []
        k(value, '', found)
        if not found:
            return k
    return check.kinds[0]


def leaves(value, check, path='', parent=None, key=None, outer=None):
    """Каждое поле value по схеме check: (путь, словарь или список, ключ, вид поля, either или None). Вид — text,
    pattern, int, num, flag, one_of; у записи, списка и словаря — их поля. Последнее — вид «одно из» (строка или
    список строк), через который поле найдено: значение, подходящее ему, — не враждебное."""
    kind = getattr(check, 'kind', None)
    if kind == 'either':
        yield from leaves(value, _pick(value, check), path, parent, key, outer or check)
    elif kind == 'record' and isinstance(value, dict):
        for k, v in value.items():
            if k in check.fields:
                yield from leaves(v, check.fields[k], '%s.%s' % (path, k) if path else k, value, k)
    elif kind == 'items' and isinstance(value, list):
        for i, v in enumerate(value):
            yield from leaves(v, check.item, '%s[%d]' % (path, i), value, i)
    elif kind == 'mapping' and isinstance(value, dict):
        for k, v in list(value.items()):
            yield from leaves(v, check.value, '%s.%s' % (path, k), value, k)
    elif kind is not None and parent is not None:
        yield path, parent, key, check, outer


def shapes(value, check, path='', outer=None):
    """Записи и списки по схеме (для неизвестных полей, повторов, лишних записей): (путь, значение, вид, either
    или None — как у leaves)."""
    kind = getattr(check, 'kind', None)
    if kind == 'either':
        yield from shapes(value, _pick(value, check), path, outer or check)
    elif kind == 'record' and isinstance(value, dict):
        yield path, value, check, outer
        for k, v in value.items():
            if k in check.fields:
                yield from shapes(v, check.fields[k], '%s.%s' % (path, k) if path else k)
    elif kind == 'items' and isinstance(value, list):
        yield path, value, check, outer
        for i, v in enumerate(value):
            yield from shapes(v, check.item, '%s[%d]' % (path, i))
    elif kind == 'mapping' and isinstance(value, dict):
        yield path, value, check, outer


def general(path):
    """Путь без номеров записей: steps[*].touch[*].zone — одно поле схемы."""
    return re.sub(r'\[\d+\]', '[*]', path)


# --- свой маленький план, в котором заполнено каждое поле схемы -------------------------------------------

def base():
    """(маршрут, билд, группы) — каждое поле схемы planguard заполнено верным значением; план собирается
    программой (шаги, цели, слоты, этапы и версии дерева ссылаются друг на друга)."""
    route = {
        'version': 1, 'id': 'campaign-0.5', 'title': 'Маршрут',
        'steps': [
            {'id': 'beach', 'zone': 'G1_1', 'name': 'Берег реки', 'target': '5:30', 'filter': 'none',
             'touch': [{'zone': 'G1_1', 'name': 'Берег'}]},
            {'id': 'clearfell', 'zone': 'G1_2', 'also': ['G1_3'], 'name': 'Клирфелл', 'far': True, 'target': '1:05:00',
             'filter': 'TrialAa1', 'filterName': 'Фильтр 1', 'touch': [{'zone': 'G1_2'}]},
            {'id': 'trial', 'event': 'ascend', 'name': 'После восхождения', 'notes': ['старая задача']},
            {'id': 'maps', 'level': 65, 'name': 'Карты'},
        ],
        'goals': [
            {'id': 'boss-own', 'kind': 'boss', 'title': 'Свой босс', 'group': 'Боссы', 'need': 'clearfell', 'from': 'beach',
             'until': 'trial', 'must': True, 'final': True, 'heard': ['LineA', 'LineB'], 'note': 'заметка\nвторая строка'},
            {'id': 'reward-own', 'title': 'Своя награда', 'group': 'Награды', 'reward': 'base_maximum_life',
             'gives': {'life': 20, 'res_fire': 10.5}, 'need': 'clearfell', 'soft': True, 'grantedBy': 'skill-a'},
            {'id': 'lvl-10', 'title': '10 уровень героя', 'reach': 10, 'need': 'clearfell', 'heard': 'LineC'},
            {'id': 'mech-1', 'ref': 'mech-abyss', 'need': 'beach', 'opt': 1},
        ],
    }
    build = {
        'version': 2, 'title': 'План проверки', 'routeId': 'campaign-0.5',
        'hero': {'class': 'Sorceress', 'ascendancy': 'Disciple of Varashta'},
        'statDefs': [{'id': 'own_stat', 'name': 'Свой стат', 'short': 'СС', 'lines': ['spell_skill_gem_level_+']}],
        'seek': [{'slot': 'weapon', 'from': 'clearfell', 'stats': ['own_stat']}, {'slot': 'hero', 'stats': ['life']}],
        'slots': [
            {'id': 'weapon', 'name': 'Оружие', 'wear': [{'classes': ['Wands'], 'kind': 'int_armour'},
                                                     {'from': 'clearfell', 'until': 'maps', 'classes': ['Sceptres']}]},
            {'id': 'old', 'name': 'Старый слот', 'classes': ['Rings'], 'gear': 'Ring', 'doneOn': 'equip'},
        ],
        'stages': [
            {'id': 'start', 'name': 'Начало', 'tree': 'start', 'atlas': 'a1', 'kind': 'int_armour', 'attrs': ['int'],
             'stats': ['life', {'id': 'res_fire', 'cap': 75}, 'own_stat']},
            {'id': 'later', 'from': 'trial', 'name': 'После восхождения', 'ascendancy': 'asc'},
        ],
        'goals': [
            {'id': 'skill-a', 'kind': 'skill', 'title': 'Умение (Skill)', 'group': 'Навыки', 'need': 'beach', 'use': 'beach',
             'until': 'maps', 'gemFrom': 2, 'icon': 'art-wand01', 'node': 'spells18'},
            {'id': 'sup-a', 'kind': 'support', 'title': 'Поддержка (Support)', 'for': 'skill-a', 'part': 'Гнездо I',
             'need': 'clearfell', 'opens': 3, 'any': True},
            {'id': 'gem5-a', 'kind': 'gem', 'part': 'level', 'title': '5', 'for': 'skill-a', 'need': 'clearfell', 'hero': 5},
            {'id': 'wand', 'slot': 'weapon', 'title': 'Жезл', 'label': 'Оружие', 'gear': 'Wand', 'rarity': 'Magic',
             'need': 'beach', 'key': True, 'note': 'заметка', 'probe': {'Class': 'Wands', 'BaseType': 'Withered Wand',
                                                                        'Rarity': 'Magic', 'DropLevel': 1}},
            {'id': 'wand-stat', 'slot': 'weapon', 'part': 'Жезл', 'stat': 'own_stat', 'min': 2.5, 'title': 'Уровень умений',
             'need': 'clearfell'},
            {'id': 'gold', 'kind': 'resource', 'title': 'Золото', 'group': 'Ресурсы', 'need': 'maps', 'soft': True,
             'heard': 'LineD', 'doneOn': 'find'},
        ],
        'tree': {'attr': 'int', 'phases': [
            {'id': 'start', 'name': 'Старт', 'nodes': [{'id': 'spells18', 'name': 'Чары', 'kind': 'notable'},
                                                      {'id': 'attr1', 'name': 'Характеристика', 'kind': 'attribute', 'attr': 'int'}],
             'items': [{'id': 'amulet_node', 'name': 'Узел с амулета', 'slot': 'old'}], 'without': 'plain'},
            {'id': 'plain', 'name': 'Без амулета', 'nodes': [{'id': 'spells18', 'name': 'Чары'}]},
            # узлы, чьи имена в игре кончаются на «+» и «-»: такие id стоят на страницах рядом с враждебными текстами
            {'id': 'other', 'name': 'Другое дерево', 'nodes': [{'id': 'spells18', 'name': 'Чары'}, {'id': 'spell_suppression11+', 'name': 'Узел'},
                                                             {'id': 'attributes20-', 'name': 'Характеристика', 'attr': 'int'}]},
        ]},
        'atlas': {'attr': 'int', 'phases': [
            {'id': 'a1', 'name': 'Атлас', 'nodes': [{'id': 'AtlasGenericSmall71', 'name': 'Узел', 'opt': 1, 'attr': 'int'}],
             'items': [{'id': 'atlas_node', 'name': 'Узел с предмета'}]}]},
        'ascendancy': {'attr': 'int', 'phases': [
            {'id': 'asc', 'name': 'Восхождение', 'nodes': [{'id': 'AscendancySorceress3Small1', 'name': 'Узел', 'attr': 'int'}],
             'items': [{'id': 'asc_node', 'name': 'Узел с предмета'}]}]},
        'gemLevels': [1, 3, 5],
    }
    return route, build, ['Навыки', 'Боссы', 'Награды', 'Ресурсы']


def enrich(route, build):
    """Настоящий план (маршрут и билд, разобранные) с записями, у которых заполнены поля, которых в нём нет: каждое
    поле схемы встречается хотя бы раз — значит, каждое попадёт под враждебное значение. Шаги и цели плана
    остаются; новые цели стоят на его первом шаге."""
    route, build = copy.deepcopy(route), copy.deepcopy(build)
    r0, b0, _ = base()
    steps = [s['id'] for s in route.get('steps') or []]
    first = steps[0] if steps else 'beach'
    last = steps[-1] if steps else 'beach'
    have = {s['id'] for s in route.get('steps') or []}
    for s in r0['steps']:
        if s['id'] not in have:
            route.setdefault('steps', []).append(dict(s, id='zz-' + s['id']))
    fix = {'beach': first, 'clearfell': first, 'trial': last, 'maps': last}
    def moved(rec, keys):
        return {k: (fix.get(v, v) if k in keys else v) for k, v in rec.items()}
    for g in r0['goals']:
        route.setdefault('goals', []).append(moved(dict(g, id='zz-' + g['id']), ('need', 'from', 'until')))
    slots = {s['id'] for s in build.get('slots') or []}
    for s in b0['slots']:
        if s['id'] not in slots:
            rec = dict(s, id='zz-' + s['id'])
            if 'wear' in rec:
                rec['wear'] = [moved(p, ('from', 'until')) for p in rec['wear']]
                rec['wear'][1]['from'] = steps[1] if len(steps) > 1 else first
            build.setdefault('slots', []).append(rec)
    for g in b0['goals']:
        rec = moved(dict(g, id='zz-' + g['id']), ('need', 'from', 'use', 'until'))
        for k in ('for', 'slot'):
            if k in rec:
                rec[k] = 'zz-' + rec[k]
        if rec.get('stat') == 'own_stat':
            rec['stat'] = 'life'
        build.setdefault('goals', []).append(rec)
    build.setdefault('seek', []).extend(dict(moved(r, ('from',)), stats=['life']) for r in b0['seek']
                                        if r['slot'] not in {x.get('slot') for x in build.get('seek') or []})
    for g in route['goals']:
        if g.get('grantedBy') == 'skill-a':
            g['grantedBy'] = 'zz-skill-a'
    defs = build.setdefault('statDefs', [])
    if not any(d.get('id') == 'own_stat' for d in defs):
        defs.append(dict(b0['statDefs'][0], id='zz_own_stat'))
    route.setdefault('title', r0['title'])
    build.setdefault('title', b0['title'])
    build.setdefault('hero', {}).setdefault('class', 'Sorceress')
    build['hero'].setdefault('ascendancy', 'Disciple of Varashta')
    for key in ('tree', 'atlas', 'ascendancy'):
        sec = build.setdefault(key, {'phases': []})
        sec.setdefault('phases', [])
        sec.setdefault('attr', 'int')
        own = [n['id'] for ph in sec['phases'] for n in ph.get('nodes') or []][:1]
        for ph in b0[key]['phases']:
            rec = dict(ph, id='zz-' + ph['id'])
            if 'without' in rec:
                rec['without'] = 'zz-' + rec['without']
            if 'items' in rec:
                rec['items'] = [dict(x, slot='zz-old') if 'slot' in x else x for x in rec['items']]
            if key == 'ascendancy' and build['hero']['ascendancy'] != b0['hero']['ascendancy']:
                # узла образца в другом восхождении нет, и вкладка на нём упала бы: берём первый узел самого плана
                rec['nodes'] = [dict(rec['nodes'][0], id=x) for x in own]
            sec['phases'].append(rec)
    stages = build.setdefault('stages', [])
    if stages:
        st = stages[0]
        st.setdefault('kind', 'int_armour')
        st.setdefault('attrs', ['int'])
        st.setdefault('stats', [])
        # список статов этапа: прежнего вида — один список, нового — три группы (buildstage.GROUPS). Запись с порогом
        # {id, cap} нужна в любом: в новом виде она встаёт в группу «sum» (на место своего id, если он там уже назван)
        groups = st['stats'] if isinstance(st['stats'], dict) else None
        rows = [x for g in ('order', 'sum', 'tie') for x in (groups.get(g) or [])] if groups is not None else st['stats']
        if not any(isinstance(x, dict) for x in rows):
            if groups is None:
                st['stats'].append({'id': 'res_cold', 'cap': 75})
            else:
                for g in ('order', 'tie'):
                    groups[g] = [x for x in (groups.get(g) or []) if x != 'res_cold']
                groups['sum'] = [x for x in (groups.get('sum') or []) if x != 'res_cold'] + [{'id': 'res_cold', 'cap': 75}]
    else:
        stages.extend(moved({k: 'zz-' + v if k in ('tree', 'atlas', 'ascendancy') else v for k, v in s.items()}, ('from',))
                      for s in b0['stages'])
    # последний этап ещё раз, но с другой версией дерева: на «Маршруте» у его шага — строка «Перекачать дерево» с названием
    # этапа. Он полный: на «Этапах» и «Крафте» видно то, что открыто последним
    stages[-1].setdefault('tree', 'zz-start')
    stages.append(dict(copy.deepcopy(stages[-1]), id='zz-other', name='Другое дерево', tree='zz-other'))
    stages[-1]['from'] = route['steps'][-1]['id']
    build.setdefault('gemLevels', [1, 3, 5])
    return route, build


# --- враждебные варианты ----------------------------------------------------------------------------------

def payload(family, tag, limit):
    """Значение набора family с номером tag, не длиннее limit знаков."""
    if family == 'longest':
        head = 'Ш%d ' % tag
        return (head + 'Ш' * limit)[:limit]
    long, short = TEXT[family]
    for form in (long, short):
        text = form.replace('{t}', str(tag))
        if len(text) <= limit:
            return text
    return str(tag)[:limit]


def hostile_text(route, build, groups, family, start=1):
    """Копия плана, в которой КАЖДОЕ текстовое поле — значение набора family со своим номером. Возвращает (маршрут,
    билд, группы, {номер: путь поля}). Номера идут с start (у разных планов — разные)."""
    route, build, groups = copy.deepcopy(route), copy.deepcopy(build), list(groups)
    tags, n = {}, start
    for part, value, check in (('route', route, planguard.ROUTE), ('build', build, planguard.BUILD)):
        for path, parent, key, kind, _ in list(leaves(value, check)):
            if kind.kind == 'text':
                parent[key] = payload(family, n, kind.limit)
                tags[n] = '%s:%s' % (part, path)
                n += 1
    for i in range(len(groups)):
        groups[i] = payload(family, n, 40)
        tags[n] = 'groups[%d]' % i
        n += 1
    return route, build, groups, tags


def bundle(route, build, groups, title='План проверки', uid='0a0b0c0d0e0f'):
    """Файл плана (planlib.FORMAT) из частей: тексты маршрута и билда — как их пишет программа."""
    return {'format': planlib.FORMAT, 'version': 1, 'uid': uid, 'title': title, 'groups': groups,
            'route': json.dumps(route, ensure_ascii=False, indent=2),
            'build': json.dumps(build, ensure_ascii=False, indent=2)}


def text_plans(route, build, groups):
    """Пропускаемые варианты: [(набор, файл плана, имя файла, {номер: поле})] — по плану на набор TEXT, номера
    полей у всех разные. Название плана и имя файла — тоже враждебные."""
    out, start = [], 1
    for family in TEXT:
        r, b, g, tags = hostile_text(route, build, groups, family, start)
        start += len(tags) + 3
        title_tag, file_tag = start - 2, start - 1
        tags[title_tag], tags[file_tag] = 'title', 'file'
        data = bundle(r, b, g, title=payload(family, title_tag, 120), uid='zz%s' % family[:8].lower())
        out.append((family, data, payload(family, file_tag, 100) + '.plan.json', tags))
    return out


def refused(route, build, groups):
    """Варианты, которые проверка обязана отвергнуть: [(что, путь, файл плана или текст частей)]. По одному
    изменению на вариант; поле схемы (путь без номеров записей) — один раз."""
    out, seen = [], set()

    def add(what, path, r, b, g=None, **outer):
        data = bundle(r, b, groups if g is None else g)
        data.update(outer)
        out.append((what, path, data))

    for part, check in (('route', planguard.ROUTE), ('build', planguard.BUILD)):
        value = route if part == 'route' else build
        for path, parent, key, kind, either in list(leaves(value, check)):
            g = (part, general(path), kind.kind)
            if g in seen:
                continue
            seen.add(g)
            bad = list(WRONG.get(kind.kind, []))
            if kind.kind == 'text':
                bad += ['Ж' * (kind.limit + 1)] + CTRL + ([] if kind.lines else ['x\ny', 'x\ty', 'x\ry'])
            elif kind.kind == 'pattern':
                bad += PATHS + JS + ['a' * 200, '<x-zz>', '"x"', 'x\x00']
            if either is not None:
                bad = [v for v in bad if _fails(either, v)]
            for v in bad:
                r, b = copy.deepcopy(route), copy.deepcopy(build)
                target = r if part == 'route' else b
                _put(target, check, path, v)
                add('%s=%r' % (kind.kind, v)[:60], '%s:%s' % (part, path), r, b)
        # записи и списки: неизвестное поле, не тот тип, лишние записи, повтор id
        for path, value_, kind, either in list(shapes(value, check)):
            g = (part, general(path), kind.kind, 'shape')
            if g in seen:
                continue
            seen.add(g)
            r, b = copy.deepcopy(route), copy.deepcopy(build)
            target = r if part == 'route' else b
            if kind.kind == 'record':
                for k, v in (('zzUnknown', 1), ('<x-zz>', 'x'), ('__proto__', {'polluted': True})):
                    r2, b2 = copy.deepcopy(r), copy.deepcopy(b)
                    t2 = r2 if part == 'route' else b2
                    _get(t2, check, path)[k] = v
                    add('unknown=%s' % k, '%s:%s' % (part, path), r2, b2)
                for v in WRONG['record']:
                    if path and (either is None or _fails(either, v)):
                        r2, b2 = copy.deepcopy(r), copy.deepcopy(b)
                        _put(r2 if part == 'route' else b2, check, path, v)
                        add('record=%r' % (v,), '%s:%s' % (part, path), r2, b2)
            elif kind.kind == 'items':
                items = _get(target, check, path)
                if items:
                    _put(target, check, path, items + [copy.deepcopy(items[-1]) for _ in range(kind.limit + 1 - len(items))])
                    add('many>%d' % kind.limit, '%s:%s' % (part, path), r, b)
                    if kind.unique is not None and len(items) >= 1:
                        r2, b2 = copy.deepcopy(route), copy.deepcopy(build)
                        t2 = r2 if part == 'route' else b2
                        lst = _get(t2, check, path)
                        lst.append(copy.deepcopy(lst[0]))
                        add('dup', '%s:%s' % (part, path), r2, b2)
                for v in WRONG['items']:
                    if either is not None and not _fails(either, v):
                        continue
                    r2, b2 = copy.deepcopy(route), copy.deepcopy(build)
                    _put(r2 if part == 'route' else b2, check, path, v)
                    add('items=%r' % (v,), '%s:%s' % (part, path), r2, b2)
            elif kind.kind == 'mapping':
                r2, b2 = copy.deepcopy(route), copy.deepcopy(build)
                m = _get(r2 if part == 'route' else b2, check, path)
                for i in range(kind.limit + 1):
                    m['k%d' % i] = 1
                add('many>%d' % kind.limit, '%s:%s' % (part, path), r2, b2)
                r2, b2 = copy.deepcopy(route), copy.deepcopy(build)
                m = _get(r2 if part == 'route' else b2, check, path)
                m['__proto__'] = 1
                add('key=__proto__', '%s:%s' % (part, path), r2, b2)
    # цель маршрута и цель билда с одним id
    r, b = copy.deepcopy(route), copy.deepcopy(build)
    b['goals'].append(dict(b['goals'][0], id=r['goals'][0]['id']))
    add('dup route/build goal', 'build:goals', r, b)
    # глубокая вложенность в поле, которое ждёт текст
    r, b = copy.deepcopy(route), copy.deepcopy(build)
    deep = 'x'
    for _ in range(planguard.MAX_DEPTH + 2):
        deep = [deep]
    r['steps'][0]['name'] = deep
    add('deep', 'route:steps[0].name', r, b)
    # части файла не по правилам JSON: NaN, Infinity, повтор ключа, очень глубокая вложенность, огромное число
    text_r = json.dumps(route, ensure_ascii=False)
    for what, t in (('NaN', text_r.replace('"version": 1', '"version": NaN', 1)),
                    ('Infinity', text_r.replace('"version": 1', '"version": Infinity', 1)),
                    ('-Infinity', text_r.replace('"version": 1', '"version": -Infinity', 1)),
                    ('dupkey', text_r.replace('"version": 1', '"version": 1, "version": 1', 1)),
                    ('deep100k', '{"steps": ' + '[' * 100000 + ']' * 100000 + '}'),
                    ('bigint', text_r.replace('"version": 1', '"version": 1' + '0' * 5000, 1)),
                    ('1e999', text_r.replace('"version": 1', '"version": 1e999', 1)),
                    ('not json', '{"steps": [}'), ('list', '[]'), ('empty', ' ')):
        data = bundle(route, build, groups)
        data['route'] = t
        out.append((what, 'route', data))
    # файл плана целиком: не тот формат, версия, части, название, группы
    good = bundle(route, build, groups)
    outer = [('format', {'format': 'x'}), ('format', {'format': None}), ('version', {'version': planlib.NEWEST + 1}),
             ('version', {'version': '1'}), ('version', {'version': True}), ('version', {'version': None}),
             ('route', {'route': None}), ('route', {'route': 5}), ('route', {'route': 'x' * (planlib.MAX_TEXT + 1)}),
             ('build', {'build': []}), ('title', {'title': 5}), ('title', {'title': 'x\u202ey'}),
             ('title', {'title': 'Ж' * 201}), ('groups', {'groups': 'x'}), ('groups', {'groups': [1]}),
             ('groups', {'groups': ['x'] * 2}), ('groups', {'groups': ['g%d' % i for i in range(41)]}),
             ('groups', {'groups': ['Ж' * 41]}), ('groups', {'groups': ['x\x00']})]
    for what, change in outer:
        out.append(('outer ' + what, 'bundle', dict(good, **change)))
    out.append(('not a dict', 'bundle', ['format']))
    return out


# --- неверные правки и файлы: отказы программы своими словами -----------------------------------------------

# Отказ не о самой правке: до неё дело не дошло — диск не пишет, страница отстала от плана, раздел не того вида, плана нет. Верен он
# только на ту правку, в которой назван (wrong_edits); на другую он значит, что программа её приняла или на ней упала.
ASIDE = {
    'disk': 'план не записан: %s',
    'back': 'прежнюю версию плана вернуть не удалось: {0}. Её копия — в папке backup/plans/{1}',
    'stale': 'План изменился после того, как эта страница его открыла (запись из другой вкладки или программой): обновите страницу — '
             'несохранённые правки этой вкладки пропадут',
    'shape': 'план с такими правками не собирается: %s',
    'gone': 'плана «%s» нет в библиотеке',
    'sent': 'присланный план только для просмотра — чтобы его менять, сделайте свой план на его основе'}


def texts(x):
    """Тексты программы (i18n.Text), из которых составлен x, — со всеми вложенными; у списка и словаря — все в них."""
    todo = [x]
    while todo:
        v = todo.pop()
        if isinstance(v, i18n.Text):
            yield v
            todo.append(v.args)
        elif isinstance(v, dict):
            todo += list(v.values())
        elif isinstance(v, (list, tuple, set)):
            todo += list(v)
        elif isinstance(v, BaseException):
            todo.append(v.args)


def phrases(x):
    """Фразы программы (ключи i18n.tr) в x: по ним видно, какие отказы и замечания уже вызваны, — сам текст называет ещё и план, и числа."""
    return {v.key for v in texts(x) if v.key}


def wrong_files():
    """Файлы плана, которых программа не примет: [текст файла] — по одному на каждую фразу отказа. Из refused() маленького
    плана и ещё одного — где недостаёт обязательных полей, и замечаний больше, чем программа называет; берётся самый короткий
    файл, который говорит то, чего не сказал ни один из взятых. Если какие-то программа вдруг приняла, самый короткий из них — тоже
    здесь: проверка увидит, что отказа на него нет."""
    found = []
    for data in [x[2] for x in refused(*base())] + [bundle({'steps': [{}] * 9}, {}, [])]:
        text = json.dumps(data)
        try:
            planlib.parse_bundle(json.loads(text))
            keys = {'accepted'}
        except (ValueError, TypeError) as e:
            keys = phrases(e.args)
        found.append((len(text), text, keys))
    out, said = [], set()
    for _n, text, keys in sorted(found, key=lambda x: x[0]):
        if keys - said:
            said |= keys
            out.append(text)
    return out


def _way(geo, there):
    """Кратчайший путь по дереву geo от старта до узла, для которого there(id) — истина: [id узлов] без самого старта."""
    back = {n: None for n, k in geo['kind'].items() if k == treeplan.START}
    todo = list(back)
    for n in todo:
        for x in sorted(geo['near'].get(n) or ()):
            if x in back:
                continue
            back[x] = n
            todo.append(x)
            if there(x):
                way = [x]
                while back[back[way[-1]]] is not None or geo['kind'][back[way[-1]]] != treeplan.START:
                    way.append(back[way[-1]])
                return way[::-1]
    raise LookupError('no way through the tree')


def _tree_wrongs(kind, geo):
    """Версии дерева kind ('tree' — героя, 'atlas'), которых программа не запишет: в каждой одна ошибка (у версии программа
    называет первую). geo — данные этого дерева (treeplan.load_geo)."""
    names = ('zz%d' % i for i in range(99))
    out = [5, {'id': 'Zz', 'nodes': []}, {'id': 'zz90', 'name': 'Zz', 'nodes': []}, {'id': 'zz90', 'name': 'Zz', 'nodes': []},
           {'id': 'zz91', 'nodes': []}]
    version = lambda nodes, **more: out.append(dict({'id': next(names), 'name': 'Zz', 'nodes': nodes}, **more))   # noqa: E731
    way = _way(geo, (geo.get('anoint') or {}).get('nodes', {}).__contains__ if kind == 'tree' else bool)
    first = way[0]
    far = next(n for n, near in geo['near'].items() if near and geo['kind'][n] not in (treeplan.START, treeplan.ATTRIBUTE)
               and not any(geo['kind'].get(x) == treeplan.START for x in near))
    version([{'id': 'zz'}] * (treeplan.MAX_NODES + 1))
    version([{'id': 'zz'}])
    version([{'id': first}, {'id': first}])
    version([{'id': first, 'attr': 'zz'}])
    version([{'id': first, 'opt': 5}])
    version([{'id': far}])
    if kind == 'atlas':
        version([{'id': next(n for n, k in geo['kind'].items() if k == treeplan.CHOICE), 'opt': 99}])
    if kind == 'tree':
        known = [n for n in geo['anoint']['nodes'] if n not in way]
        item = lambda n, slot='amulet': {'id': n, 'slot': slot}      # noqa: E731
        version([], items=5)
        version([], items=[item('zz')])
        version([], items=[item(known[0]), item(known[0])])
        version([], items=[item(known[0], 'zz')])
        version([], items=[item(known[0]), item(known[1])])
        version([{'id': n} for n in way], items=[item(way[-1])])
        version([], without='zz')
        version([], without='zz90')
        out += [{'id': 'zz92', 'name': 'Zz', 'nodes': [], 'items': [item(known[0])], 'without': 'zz93'},
                {'id': 'zz93', 'name': 'Zz', 'nodes': [], 'items': [item(known[0])], 'without': 'zz92'}]
    return out


def wrong_edits(route, build, cat, marks, geos):
    """Правки редактора, которых программа не запишет: {'save': [(отказ, тело запроса «Сохранить план»)], 'check': [(отказ, тело
    запроса «Проверка билда»)]}; отказ — ключ ASIDE, когда ответ верен и не о самой правке, иначе ''. Отказы приходят списком,
    поэтому неверное стоит вместе: все разделы — в одном теле, а отдельные тела — для того, что исключает друг друга (раздел не
    того вида, пустой, длиннее предела). route и build — план, который правят, cat — каталог, marks — справочник игры
    (landmarks.load), geos — {вид: данные дерева (treeplan.load_geo)}. Все свои слова правок — «zz»: их проверка страниц узнаёт,
    а названия в отказах — из игры и из плана.

    Так вызывается не всё: раздел слотов страница не присылает (его правил бывает только прежний вид плана), а у плана из частей
    есть и маршрут, и данные дерева — такие отказы видны лишь тестам частей (test_buildplan, test_slotwear)."""
    a, b = 'zz8', 'zz9'               # два верных шага: на них стоят этапы и цели
    steps = [{'id': 'zz0', 'zone': '!!', 'also': 'zz', 'event': 'zz', 'level': 0, 'far': 'zz', 'filter': 'zz', 'target': 'zz',
              'touch': 'zz', 'zz': 1},
             {'id': 'Zz'}, {'id': 'zz0'}, {'id': 'zz1', 'name': 'Zz', 'also': ['G1_1'], 'event': 'ascend'}, {'id': 'zz2'},
             {'id': a, 'name': 'Zz', 'zone': 'G1_1'}, {'id': b, 'name': 'Zz', 'zone': 'G1_2'}]
    boss = next(k for k, m in marks.items() if m.get('kind') == 'boss')
    pick = next(k for k, m in marks.items() if m.get('options'))
    heads = [{'id': 'Zz'}, {'id': 'zz10', 'title': 'Zz', 'need': a}, {'id': 'zz10', 'title': 'Zz', 'need': a}, {'id': 'zz11'},
             {'id': 'zz12', 'title': '', 'need': a}, {'id': 'zz13', 'title': ''}, {'id': 'zz14'},
             {'id': 'zz15', 'title': 'Zz'},
             {'id': 'zz16', 'title': 'Zz', 'need': 'zz', 'ref': 'zz', 'opt': 1, 'group': 'z' * 41, 'must': 'zz', 'reach': 0,
              'kind': 'zz', 'heard': [5], 'gives': {'zz': 1}, 'grantedBy': 5, 'zz': 1},
             {'id': boss, 'need': a, 'final': True, 'zz': 1}, {'id': pick, 'need': a, 'opt': 99}]
    kept = next(g['id'] for g in build['goals'] if g.get('title'))
    goals = [{'id': 'Zz'}, {'id': 'zz11', 'title': 'Zz'}, {'id': 'zz11', 'title': 'Zz'}, {'id': kept, 'title': ''},
             {'id': 'zz20', 'title': 'Zz', 'gear': 'z' * 61, 'need': 'zz', 'any': 'zz', 'opens': 0, 'min': -1, 'stat': 'zz',
              'slot': 'zz', 'kind': 'zz', 'rarity': 'zz', 'icon': 'zz/zz', 'fam': 'zz', 'for': 'zz', 'zz': 1},
             {'id': 'zz21'}, {'id': 'zz22', 'kind': 'skill'}, {'id': 'zz23', 'kind': 'skill', 'title': 'Zz'},
             {'id': 'zz24', 'kind': 'support', 'for': 'zz23'}, {'id': 'zz25', 'slot': 'body'},
             {'id': 'zz26', 'kind': 'support', 'title': 'Zz'},
             {'id': 'zz27', 'kind': 'gem', 'part': 'level', 'title': 'Zz', 'for': 'zz23'},
             {'id': 'zz28', 'title': 'Zz', 'stat': 'life'}, {'id': 'zz29', 'title': 'Zz', 'rarity': 'Rare'},
             {'id': 'zz30', 'title': 'Zz', 'fam': next(r['fam'] for r in coins.options(cat))},
             {'id': 'zz31', 'title': 'Zz', 'slot': jewels.ID, 'place': 'zz'}, {'id': 'zz32', 'title': 'Zz', 'slot': 'body', 'place': 'jewel_slot1'}]
    known = gamedata.affix_lines(cat)
    more = lambda k: any(gamedata.is_more(i) for i in known[k])     # noqa: E731
    one = next(k for k in known if len(known[k]) == 1 and not more(k) and len(gamedata.whole_keys(cat, [k])) == 1)
    two = next(k for k in known if len(known[k]) == 2)
    times = next(k for k in known if len(known[k]) == 1 and more(k))
    flat = next(k for k in known if len(known[k]) == 1 and not more(k) and not gamedata.is_percent(cat, k))
    own = lambda sid, lines, **rest: dict({'id': sid, 'name': 'Zz', 'lines': lines}, **rest)      # noqa: E731
    stats = [{'id': 'Zz'}, own('life', [one]), own('zz40', [one]), own('zz40', [one]), {'id': 'zz41', 'lines': [one]},
             own('zz42', []), own('zz43', ['zz']), own('zz44', [one, two]), own('zz45', [times, flat]),
             own('zz46', [one], short='z' * (gamedata.MAX_STAT_NAME + 1))]
    stages = [{'id': 'Zz'}, {'id': 'zz0'}, {'id': 'zz1', 'name': 'Zz', 'from': 'zz'},
              {'id': 'zz2', 'name': 'Zz', 'tree': 'zz', 'atlas': 'zz', 'ascendancy': 'zz', 'kind': 'zz', 'attrs': ['zz'],
               'stats': 5, 'slotStats': 5},
              {'id': 'zz2', 'name': 'Zz'}, {'id': 'zz3', 'name': 'Zz'},
              {'id': 'zz4', 'name': 'Zz', 'from': a, 'stats': {'order': ['zz']}, 'slotStats': {'zz': {}}},
              {'id': 'zz5', 'name': 'Zz', 'from': a},
              {'id': 'zz6', 'name': 'Zz', 'from': b, 'stats': {'order': ['zz%d' % i for i in range(buildplan.MAX_STATS + 1)]}}]
    trees = {k: {'versions': _tree_wrongs(k, geos[k])} for k in ('tree', 'atlas')}
    route_goal = next(g['id'] for g in route['goals'] if g.get('id'))
    bare = lambda n: [{'id': 'zz%d' % i, 'name': 'Zz', 'nodes': []} for i in range(n)]               # noqa: E731
    save = [dict({'title': '', 'hero': {'class': 'Zz'}, 'statDefs': stats, 'stages': stages, 'goals': goals,
                  'seek': [{'slot': 'body', 'from': 'zz', 'stats': ['zz']}],
                  'route': {'steps': steps, 'goals': heads}, 'ascendancy': {'versions': bare(1)}}, **trees),
            {'title': 5, 'hero': {'class': 5}, 'statDefs': 5, 'stages': 5, 'goals': 5, 'seek': 5, 'route': {}, 'tree': 5, 'atlas': 5},
            {'hero': {'ascendancy': 'Zz'}, 'stages': [], 'route': {'steps': [], 'goals': 5}, 'tree': {'versions': []}},
            {'hero': {'class': 'Witch', 'ascendancy': 'Zz'}, 'goals': [{'id': route_goal, 'title': 'Zz'}],
             'stages': [{'id': 'zz', 'name': 'Zz', 'from': route['steps'][1]['id']}],
             'tree': {'versions': bare(treeplan.MAX_VERSIONS + 1)}},
            {'hero': 5, 'stages': [{'id': 'zz%d' % i, 'name': 'Zz'} for i in range(buildplan.MAX_STAGES + 1)]},
            {'profile': {}}, {'slots': []}, {'zz': 1}]
    # «Проверка билда» спрашивает о правках до записи, и правки она берёт как есть: герой, какого список не предложит, монета
    # без своего узла, умение, которое — часть другого (у команд джинна камни поддержки общие), нехватка силы у героя, чей узел
    # восхождения уменьшает характеристики («на 20% меньше»), и узел восхождения раньше нужных ему
    asc = geos['ascendancy']
    part, less, shut = next(n for n in asc['parents'] if n in asc['grants']), 'AscendancyMercenary3Notable5__', min(asc['needs'])
    hero = lambda nid: next({'class': c, 'ascendancy': a['name']} for c, rec in geos['tree']['classes'].items()     # noqa: E731
                            for a in rec['ascendancies'] if nid.startswith('Ascendancy' + a['id']))
    cls, name = hero(part).values()
    coin = {'id': 'zz1', 'title': 'Zz', 'slot': coins.ID, 'fam': next(r['fam'] for r in coins.options(cat)), 'need': route['steps'][0]['id']}
    skill = {'id': 'zz1', 'kind': 'skill', 'title': gamedata.pair(gamedata.names_pack(cat, i18n.SOURCE)['names'].get(asc['grants'][part]),
                                                                  asc['grants'][part])}
    heavy = max((b for b in cat['bases'].values() if b['class'] == 'Helmet' and basepick.real(b)), key=lambda b: b['req'].get('str', 0))['name']
    trial = next(k for k, m in marks.items() if m.get('kind') == 'ascension')
    weak = {'hero': hero(less), 'stages': [{'id': 'zz0', 'name': 'Zz', 'ascendancy': 'zz0', 'stats': {}}],
            'route': {'steps': [{'id': 'zz0', 'name': 'Zz', 'level': 65}], 'goals': [{'id': 'zz%d' % i, 'ref': trial, 'need': 'zz0'} for i in (1, 2)]},
            'ascendancy': {'versions': [dict(bare(1)[0], nodes=[{'id': n} for n in _way(asc, lambda n: n == less)])]},
            'goals': [{'id': 'zz3', 'title': gamedata.pair(cat['lang'][i18n.SOURCE]['bases'].get(heavy), heavy), 'slot': 'helmet', 'need': 'zz0'}]}
    check = [dict({'goals': [], 'stages': []}, **x) for x in (       # без целей и этапов плана считать нечего
        {'hero': {'class': 'Zz', 'ascendancy': 'Zz'}}, {'hero': {'ascendancy': 'Zz'}}, {'hero': {'class': cls, 'ascendancy': 'Zz'}},
        {'hero': {'class': cls}, 'goals': [coin], 'ascendancy': {'versions': bare(1)}}, {'hero': {'class': cls, 'ascendancy': name}, 'goals': [skill]}, weak,
        {'hero': hero(shut), 'ascendancy': {'versions': [dict(bare(1)[0], nodes=[{'id': shut}])]}})]
    return {'save': [('', x) for x in save] + [('stale', {'stamp': 'zz'})],
            'check': [('shape', {'goals': 5}), ('shape', {'route': {}})] + [('', x) for x in check]}


def wreck(cat, marks, geos):
    """План, в котором ошибся автор: (маршрут, билд, группы). Файл такого плана программа принимает — каждое поле верного вида
    (planguard), не сходится смысл: сроки раньше, чем игра может это дать, узлы и базы, которых в ней нет, лишнее восхождение,
    вторая поддержка одной категории, один и тот же камень в двух умениях, шаг, который сам не наступит. Всё это программа называет
    словами — в «Проверке билда», на вкладках редактора и на странице забега, — а настоящий план таких слов не вызывает. Свои слова
    плана — «Zz», остальное — из игры. cat, marks, geos — как у wrong_edits."""
    count = itertools.count(1)
    new = lambda: 'zz%d' % next(count)                                                          # noqa: E731
    pack = cat['lang'][i18n.SOURCE]
    known = {part: {x['name'] for x in cat[part].values()} for part in ('bases', 'gems')}
    steps, heads, goals = [], [], []

    def said(en, part='bases'):
        if en not in known[part]:
            raise LookupError('no such thing in the game data: %s' % en)
        return gamedata.pair((pack.get(part) or {}).get(en), en)

    def step(**fields):
        steps.append(dict({'id': new(), 'name': 'Zz %d' % (len(steps) + 1)}, **fields))
        return steps[-1]['id']

    def add(title, **fields):
        goals.append(dict({'id': new(), 'title': title}, **{'for' if k == 'to' else k: v for k, v in fields.items()}))
        return goals[-1]['id']

    # --- маршрут: шаги, которые сами не наступят, и время, которого не бывает
    first = step(zone='G1_1', target='zz')
    step(zone='G1_2', filter='zz')
    again = step(zone='G1_2')                               # та же зона, что у шага перед ним
    early = step(zone='G1_4', also=['G1_5'])
    step(zone='G1_5')                                       # зона из «ещё зоны» шага перед ним
    step(event='ascend3')                                   # до него в плане два восхождения
    event = step(event='zz')
    late = step(zone='G1_6', level=65)
    maps = step(level=65)
    last = step(level=70)
    asc = next(k for k, m in marks.items() if m.get('kind') == 'ascension')
    boss = next(k for k, m in marks.items() if m.get('kind') == 'boss')
    pick = next(k for k, m in marks.items() if m.get('options'))
    # татуировка «+5 к силе»: силы перчаткам всё равно не хватает, и в счёте нехватки названа и награда
    gift, nth = next((k, n) for k, m in marks.items() for n, o in enumerate(m.get('options') or (), 1) if 'str' in (o.get('gives') or {}))
    heads += [{'id': new(), 'ref': asc, 'need': s} for s in (first, early, maps, last, last)]       # раньше срока, не там и пятое
    heads += [{'id': new()}, {'id': new(), 'ref': boss, 'need': first}, {'id': pick, 'need': first, 'opt': 50},
              {'id': gift, 'need': first, 'opt': nth},
              {'id': new(), 'title': 'Zz', 'kind': 'boss', 'heard': ['zz'], 'reward': 'zz'},
              {'id': new(), 'title': 'Zz', 'need': first, 'grantedBy': 'zz'}]

    # --- предметы: чего к сроку не бывает, чего в игре нет, что вместе не надеть
    real = [b for b in cat['bases'].values() if basepick.real(b) and not basepick.made(b)]
    top = max((b for b in real if b['class'] == 'Helmet'), key=lambda b: b['level'])
    gone = next(b for b in cat['bases'].values() if b['class'] == 'Boots' and not basepick.real(b) and 'demigods' not in b['tags'])
    strong = next(b for b in real if b['class'] == 'Gloves' and set(b['req']) == {'level', 'str'} and 30 <= b['req']['str'] <= 50)
    add(said('Runeforged Vaal Cuirass'), slot='body', need=first)
    add(said('Runeforged Grasping Mail'), slot='body', need=last)       # её обычная база в окне предмета — «для рунной ковки»
    add(said(top['name']), slot='helmet', need=first)
    add(said(gone['name']), slot='boots', need=last)
    add(said(strong['name']), slot='gloves', need=first)                # силы хватает, пока действует первая версия дерева
    add(said('Lesser Mana Flask'), slot='flask-life', need=first)
    base = lambda cls: said(next(b for b in real if b['class'] == cls)['name'])                  # noqa: E731
    sceptres = gamedata.pair(next(name for name, cls in pack['classes'].items() if cls == 'Sceptre'), 'Sceptre')     # назван класс, а не база
    # колчан — только при луке; жезл во второй руке — тоже: «Колдовскую стрельбу» последняя версия дерева взяла (zz3)
    for at, *pair in ((first, base('Sceptre'), base('Sceptre')), (early, base('Sceptre'), base('One Hand Mace')),
                      (event, base('One Hand Mace'), base('Quiver')), (late, base('Staff'), gamedata.unique_title(cat, 'The Wailing Wall')),
                      (maps, base('Staff'), base('Focus')), (last, sceptres, base('Wand'))):
        for slot, title in zip(('weapon', 'offhand'), pair):
            add(title, slot=slot, use=at, need=at)
    # булава, которой нужна сила: «Кровь гиганта» первой версии дерева её требование утраивает
    add(said(next(b for b in real if b['class'] == 'One Hand Mace' and (b['req'].get('str') or 0) > 30)['name']), slot='offhand', use=again, need=again)
    for charm in ('Thawing Charm', 'Staunching Charm', 'Stone Charm', 'Silver Charm'):
        add(said(charm), slot='charms', need=first)
    add(said('Thawing Charm'), slot='charms', need=last)                # обереги закрыл узел последней версии дерева (zz3)
    # монету зовут и так же, как узел восхождения, а клиент перевёл узел и оставил монету по-английски («Defensive Styles» у японского):
    # проверка слов приняла бы её за узел без перевода — здесь монеты, у которых имя на каждом языке одно
    packs = {x['code']: (gamedata.names_pack(cat, x['code']) or {}).get('names') or {} for x in i18n.languages()}
    alone = lambda fam: all(names.get(coins.name(cat, fam, 'en')) in (None, coins.name(cat, fam, lang)) for lang, names in packs.items())   # noqa: E731
    for fam in sorted((r['fam'] for r in coins.options(cat) if alone(r['fam'])), key=lambda x: -(coins.level(cat, x) or 0))[:3]:
        add(coins.title(cat, fam), slot=coins.ID, fam=fam, need=first)
    add('Zz', slot=coins.ID, need=last)
    # самоцветы: гнезда нет в дереве плана, гнездо берут позже, второй такой, что у героя бывает один, — и в «зловещем» гнезде, название не из игры
    nests = sorted(n for n in geos['tree']['kind'] if jewels.is_socket(n))
    (far, nest), dark = [n for n in nests if jewels.fits({'rarity': 'unique'}, n)][:2], next(n for n in nests if not jewels.fits({'rarity': 'unique'}, n))
    for title, node_, need in ((said('Ruby'), far, last), (said('Emerald'), nest, first), (said('Time-Lost Sapphire'), nest, last), ('Zz', nest, last),
                               *((gamedata.unique_title(cat, "Pale Sovereign's Demand"), x, last) for x in (nest, dark))):
        add(title, slot=jewels.ID, place=node_, need=need)
    # эмоция: на этот вид не ложится; падает только с узлами атласа, которых план не берёт
    for en, emotion in (('Diamond', 'Liquid Envy'), ('Time-Lost Ruby', 'Ancient Liquid Envy'), ('Time-Lost Diamond', 'Ancient Potent Liquid Contempt')):
        add(said(en), slot=jewels.ID, place=nest, need=last, emotion=emotion)
    # цели по стату: без слота, без числа, стата нет, раньше срока, никогда, атрибут позже срока вещи
    add('Zz', stat='life', need=first)
    add('Zz', stat='life', slot='body', part='zz', need=first)
    add('Zz', stat='zz', slot='body', part='zz', min=1, need=first)
    add('Zz', stat='speed', slot='boots', part='zz', min=35, need=first)
    add('Zz', stat='life', slot='helmet', part='zz', min=100, need=first)
    add('Zz', stat='str', slot='ring1', part='zz', min=20, need=last)
    # поля, которым здесь не место, и ссылки в никуда
    add('Zz', slot='zz', need='zz')
    add('Zz', gear='zz', rarity='Rare', node='zz')
    add('Zz', node='zz')

    # --- камни: раньше срока, вторая поддержка одной категории, один и тот же камень в двух умениях, умение предмета без предмета, чужой
    # камень в мета-умении
    gem = lambda en, to=None, need=first, **more: add(                                         # noqa: E731
        said(en, 'gems'), kind='support' if to else 'skill', need=need, **dict({'to': to, 'part': 'zz%d' % len(goals)} if to else {}, **more))
    spark = gem('Spark')
    gem('Brutality I', spark)
    gem('Brutality II', spark)
    for en in [g['name'] for g in cat['gems'].values() if g['type'] == 'support' and g['level'] == 1 and set(g['req']) == {'int'}][:3]:
        gem(en, spark)
    add('Zz', kind='support', to=spark, part='zz', need=last)
    for need, level in ((last, 1), (first, 19)):
        add('Zz', kind='skill', need=need, gemFrom=level)
    for need, level in ((first, 14), (last, 30)):
        add(str(level), kind='gem', part='level', to=spark, need=need)
    gem('Heart of Ice', need=last)                          # его даёт одна база скипетра, а в плане — весь класс
    gem(next(x for n, x in geos['ascendancy']['grants'].items() if n.startswith('AscendancyShadow1')), need=last)
    gem('Tectonic Ground', gem('Cast on Dodge'))
    gem('Leap Slam', gem('Elemental Invocation', need=last), last)
    gem('Stone Ward', need=last)
    gem('Shield Charge', need=late)                         # щит того шага сам запрещает умения щитов
    gem('Mirage Deadeye', need=last)
    # второй такой камень игра не вставит и в другое умение; династических «Солипсист» разрешает три, а в плане их четыре
    auras = [gem(en, need=last) for en in ('Convalescence', 'Withering Presence', 'Grim Feast')]
    for to in auras[:2]:
        gem('Clarity II', to, last)
    for to in (spark, *auras):
        gem("Rakiata's Flow", to, last)
    more = next(iter(cat['rules']['lineageCopies']))
    add(gamedata.unique_title(cat, more), slot=cat['uniques'][more]['class'].lower(), need=last)

    # --- версии: узлов нет в игре, не тот старт, атрибут не выбран, узел раньше нужных ему и узел, который открывает чужое восхождение;
    # восхождение чужое и длиннее очков
    tree, atlas, asct = (geos[k] for k in ('tree', 'atlas', 'ascendancy'))
    kinds = lambda geo, kind: [n for n, k in geo['kind'].items() if k == kind]                 # noqa: E731
    starts = {c: rec['start'] for c, rec in tree['classes'].items()}
    beside = lambda cls: next(n for n in sorted(tree['near'][starts[cls]]) if tree['kind'].get(n) not in (None, treeplan.START))   # noqa: E731
    attrs = kinds(tree, treeplan.ATTRIBUTE)
    node = lambda nid, **more: dict({'id': nid, 'name': 'Zz'}, **more)                          # noqa: E731
    version = lambda vid, nodes, **more: dict({'id': vid, 'name': 'Zz', 'nodes': nodes}, **more)    # noqa: E731
    own = [n for n in asct['kind'] if n.startswith('AscendancyShadow1') and asct['kind'][n] != treeplan.START]
    own.remove(next(n for n in own if n in asct['grants']))             # умение этого узла в плане есть, а его самого нет
    coin = coins.rule(cat)['node']
    shut = [min(n for n, need in tree['needs'].items() if any(x in tree['openers'] for x in need) == other) for other in (False, True)]
    trees = [version('zz1', [node(beside('Shadow'))] + [node(n, attr='str') for n in attrs[:8]] +
                     [node(n) for n in (attrs[8], 'all_attributes6', 'all_attributes7', 'armour33', 'passive_keystone_giants_blood', 'zz', *shut)],
                     **{'from': first}),
             version('zz2', [node(beside('Witch'))]),
             version('zz3', [node(attrs[0], attr='str'), node('passive_keystone_arcane_archery'), node('passive_keystone_oasis'), node(nest), node(dark)])]
    build = {
        'version': ladders.GEMS_BY_PLAN, 'title': 'Zz', 'routeId': 'zz', 'hero': {'class': 'Shadow', 'ascendancy': 'Assassin'}, 'goals': goals,
        'gemLevels': [1, 3, 5],
        'seek': [{'slot': 'body', 'stats': ['speed', 'zz']}, {'slot': 'body', 'from': 'zz', 'stats': ['life']}, {'slot': 'jewels', 'stats': ['life']},
                 {'slot': 'hero', 'stats': ['base_number_of_crossbow_bolts']}],
        'stages': [
            {'id': 'zz1', 'name': 'Zz', 'from': early, 'tree': 'zz1', 'atlas': 'zz1', 'kind': 'zz', 'attrs': ['zz'],
             'stats': {'order': ['zz'], 'sum': ['life']},
             # у монет первым — свойство без числа: о нём окно предмета говорит словами «нет → есть»
             'slotStats': {'zz': {}, coins.ID: {'order': ['create_chilling_ground_on_freeze'], 'sum': ['res_chaos'], 'tie': []}}},
            {'id': 'zz2', 'name': 'Zz', 'from': early, 'tree': 'zz2', 'ascendancy': 'zz1', 'stats': {}},
            {'id': 'zz3', 'name': 'Zz', 'from': early, 'stats': {}}, {'id': 'zz4', 'name': 'Zz', 'from': 'zz', 'stats': {}},
            {'id': 'zz5', 'name': 'Zz', 'from': maps, 'tree': 'zz', 'atlas': 'zz1', 'ascendancy': 'zz', 'stats': {}},
            {'id': 'zz6', 'name': 'Zz', 'from': last, 'tree': 'zz3', 'atlas': 'zz1', 'ascendancy': 'zz1', 'stats': {}}],
        'tree': {'phases': trees},
        'atlas': {'phases': [version('zz1', [node(kinds(atlas, treeplan.CHOICE)[0]), node('zz')], **{'from': first})]},
        'ascendancy': {'phases': [version('zz1', [node(n) for n in own if n != coin][:6] + [node(coin)] +
                                          [node(n) for n in own if n != coin][6:] + [node('AscendancyWitch2Notable1'), node('zz')], **{'from': first})]}}
    return {'version': 1, 'id': 'zz1', 'title': 'Zz', 'steps': steps, 'goals': heads}, build, []


def _fails(check, value):
    found = []
    check(value, '', found)
    return bool(found)


def _steps_of(path):
    return re.findall(r'\.?([A-Za-z_][A-Za-z0-9_+%-]*)|\[(\d+)\]', path)


def _get(root, check, path):
    """Значение по пути (steps[3].touch[0]) — словарь или список внутри root."""
    cur = root
    for name, idx in _steps_of(path):
        cur = cur[int(idx)] if idx else cur[name]
    return cur


def _put(root, check, path, value):
    parts = _steps_of(path)
    cur = root
    for name, idx in parts[:-1]:
        cur = cur[int(idx)] if idx else cur[name]
    name, idx = parts[-1]
    if idx:
        cur[int(idx)] = value
    else:
        cur[name] = value
