# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Правка билда со страницы «Билд» (/admin): то, что раньше вписывалось в файл билда руками.

На странице два блока билда и то, что относится к билду целиком.

Билд целиком: название (title), герой (раздел hero: класс и вознесение, как их называют данные дерева
GGG, — от класса зависят стартовые атрибуты) и свои статы (раздел statDefs, см. gamedata.with_stats):
стат, которого нет в готовом наборе каталога, билд собирает сам из свойств игры.

Деревья (разделы tree и atlas, см. treeplan.py): версии дерева героя и дерева атласа — своя библиотека
билда. Их создают, называют и правят на вкладке «Дерево» этой же страницы; какая версия действует, говорит
этап. Страница присылает полный набор версий каждого дерева вместе с остальными разделами.

Этапы (раздел stages файла билда, см. buildstage.py). Этап — шаг маршрута, с которого билд меняет
направление. Этапов сколько угодно; у каждого название, шаг начала (у первого шага нет — он действует
с начала забега) и то, что на нём меняется ЦЕЛИКОМ:

  * версия дерева героя и версия дерева атласа (сами версии правят на карте, здесь — какая действует);
  * база защиты — род баз из данных игры (какие вообще бывают), как и всё, что из рода следует:
    статы защиты (herostats);
  * атрибуты, которые билд берёт с вещей;
  * список статов — одна последовательность в трёх группах (решают по порядку, складываются, если остальное
    равно) — и свои списки слотов на этом этапе.

Этап — с чистого листа: называет всё сам, ничего не наследует и не копирует. Чего он не назвал, того на нём нет —
это замечание «Проверки билда» (buildcheck), а не значение с прежнего этапа.

Цели (раздел goals) — то, что меняется по одному, у каждой свои шаги. Цель живёт при своём носителе:

  * камни: умение (kind skill) — его поддержки (kind support, for — умение; part — гнездо: «Приказание I»
    и сменяющее его «Приказание II» делят одно) — уровни камня к шагу (kind gem, part level);
  * вещи: вещь в слоте (slot; gear — что это за вещь) — статы на ней (slot, part, stat, min);
  * прочее: запасы и проверки без носителя.

У любой цели: что (title), к какому шагу (need), с какого шага её ищут (from), с какого и по какой шаг
её вещь или камень в ходу (use, until), заметка. Названия умений, поддержек и баз страница
берёт из данных игры — на языке игрока с английским в скобках; оттуда же стартовый уровень камня,
описание и рисунок базы.

К шагу маршрута билд ничего не дописывает: что закрыть на шаге, говорит срок самой цели (need), и программа
сама показывает на карточке шага цели с этим сроком. Что сделать в городе, пишут обычной задачей шага —
в маршруте.

Страница присылает разделы целиком. Здесь они проверяются и вписываются в файл билда; остальной текст
файла не меняется (это проверяется перед записью), прежний файл сохраняется копией.
"""
import json
import os
import re
import shutil
import time
from pathlib import Path

import ascendancy
import basepick
import buildstage
import coins
import core
import flaskplaces
import gamedata
import granted
import herostats
import i18n
import itemstats
import jewels
import places
import slotwear
import treeplan
from i18n import game_name, tr

RE_ID = re.compile(r'[a-z0-9][a-z0-9_-]{0,39}')
MAX_NAME = 60        # длина названия этапа
MAX_STAGES = 40      # этапов в одном билде
MAX_STATS = 120      # статов в списке этапа — все три группы вместе (в одной — до 60: planguard.STAT_GROUPS)
MIN_BASES = 10       # род баз, у которого в игре меньше стольких баз, в выбор не идёт
KEEP_BACKUPS = 20    # сколько прежних версий файла хранить
SECTIONS = ('title', 'hero', 'statDefs', 'slots', 'stages', 'goals')    # разделы файла билда, которые правит страница
PAYLOAD = SECTIONS       # страница присылает их под теми же именами
TREES = ('tree', 'atlas', 'ascendancy')    # деревья билда: их версии страница присылает теми же ключами (см. server.tree_section)
MAX_TITLE = 80       # длина названия билда
MAX_SLOTS = 40       # слотов в одном билде
SLOT_ORDER = ('id', 'name', 'wear', 'classes', 'gear')     # поля слота в привычном порядке
MAX_WEAR = 20        # периодов у одного слота
WEAR_ORDER = ('from', 'classes', 'kind', 'until')          # поля периода в привычном порядке
STAGE_KEYS = ('id', 'from', 'name') + buildstage.PARAMS + ('slotStats',)     # поля этапа, которые знает страница

# --- цели: что страница правит и как -------------------------------------------------------------------
RE_GOAL_ID = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}')
MAX_GOALS = 600
GOAL_TEXT = {'title': 200, 'gear': 60, 'group': 40, 'part': 40}   # строки и их длина
# Заметки и своей подписи у цели нет (решение автора программы 2026-12-19): заметку страница забега показывала только
# наведением мыши, подпись повторяла название стата. Пустое значение — «ничего», прежнее из файла проходит как есть.
GOAL_GONE = ('note', 'label')
GOAL_STEPS = ('need', 'from', 'use', 'until')      # шаги маршрута
GOAL_FLAGS = ('any', 'soft', 'key')      # пометки: в записи либо true, либо поля нет
GOAL_INTS = {'gemFrom': (1, 40), 'opens': (1, 100), 'hero': (1, 100),
             'spiritCost': (0, 1000),     # сколько духа занимает умение, когда в данных игры числа нет (limits.py)
             'minions': (1, 20)}          # сколько приспешников призывает умение, где каждый занимает свою цену
GOAL_KINDS = ('skill', 'support', 'gem', 'resource')   # виды целей билда; боссы и награды — цели маршрута
GOAL_REFS = ('for', 'grantedBy')                   # ссылки на другую цель


def _names(cat, lang):
    packs = (cat or {}).get('lang') or {}
    return (packs.get(lang) or {}).get('statNames') or (packs.get('ru') or {}).get('statNames') or {}


def kinds(cat, lang='ru'):
    """Базы защиты, какие бывают в игре, — выбор для этапа: [{id, label, short, stats, needs}]. id — род баз
    из данных игры; stats — статы защиты, которые несут его базы (они и идут в счёт); needs — атрибуты,
    которых базы требуют (справка: в счёт они идут, только если этап назвал их сам); у обоих —
    [{id, name}]; label — название выбора: статы защиты через косую черту («Броня / Энергощит»); short —
    то же общепринятыми у игроков сокращениями («AR/ES»: поле abbr таблицы статов) — подпись кнопки там,
    где названия целиком в ряд не помещаются. Порядок — по атрибутам, как в игре: сила, ловкость,
    интеллект, потом связки."""
    cache = cat.setdefault('_kinds', {}) if isinstance(cat, dict) else {}
    if lang in cache:
        return cache[lang]
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    order = ((cat or {}).get('stats') or {}).get('order') or list(table)
    names = _names(cat, lang)
    count = {}
    for b in ((cat or {}).get('bases') or {}).values():
        if b.get('props'):
            for t in b.get('tags') or ():
                if t.endswith('_armour'):
                    count[t] = count.get(t, 0) + 1
    found = {}
    for kind, n in count.items():
        stats, attrs = herostats.defence_stats(cat, kind), herostats.kind_attrs(cat, kind)
        if n >= MIN_BASES and stats:
            found[kind] = (stats, attrs)
    # У чистого рода один стат защиты и один атрибут: по ним видно, какой стат к какому атрибуту относится —
    # так статы связки встают в привычном порядке («Броня / Энергощит», а не как в таблице статов).
    home = {stats[0]: order.index(attrs[0]) for stats, attrs in found.values() if len(stats) == 1 and len(attrs) == 1}
    full = lambda ids: [{'id': s, 'name': (names.get(s) or (s, s))[0]} for s in ids]   # noqa: E731
    out = []
    for kind, (stats, attrs) in found.items():
        stats = sorted(stats, key=lambda s: home.get(s, len(order)))
        label = ' / '.join((names.get(s) or (s, s))[1] for s in stats)
        abbr = [(table.get(s) or {}).get('abbr') for s in stats]
        out.append({'id': kind, 'label': label, 'short': '/'.join(abbr) if all(abbr) else label,
                    'stats': full(stats), 'needs': full(attrs)})
    place = lambda k: (len(k['needs']), [order.index(a['id']) for a in k['needs']], k['id'])   # noqa: E731
    cache[lang] = sorted(out, key=place)
    return cache[lang]


def own_guard(cat, kind, recs):
    """Защита самих баз recs — [id стата] в порядке kinds — для рода, которого kinds не называет: у его баз она у каждой своя.
    «str_dex_int_armour» — это и «Великолепный лик (Grand Visage)» с тремя защитами, и «Одеяние (Garment)» без единой. None — у рода есть
    своё название."""
    known = kinds(cat) if kind else []
    if not known or any(k['id'] == kind for k in known):
        return None
    table, have = cat['stats']['stats'], {p for b in recs for p in b.get('props') or ()}
    return [k['stats'][0]['id'] for k in known if len(k['stats']) == 1 and table[k['stats'][0]['id']].get('prop') in have]


def kind_label(cat, kind, lang='ru'):
    """Название базы защиты, как на странице «Билд»: «Броня», «Энергощит», «Броня / Энергощит»."""
    return next((k['label'] for k in kinds(cat, lang) if k['id'] == kind), kind)


def kind_short(cat, kind, lang='ru'):
    """Короткое название рода базы, как на кнопках этапа: «AR/ES». Рода нет в списке выбора (редкий род) —
    сокращения его статов защиты; не род вовсе — None."""
    if not kind:
        return None
    hit = next((k['short'] for k in kinds(cat, lang) if k['id'] == kind), None)
    if hit:
        return hit
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    stats = herostats.kind_stats(cat, [kind])
    return '/'.join((table.get(s) or {}).get('abbr') or s for s in stats) or None


def attributes(cat, lang='ru'):
    """Атрибуты героя из данных игры — выбор для этапа: [{id, name}]."""
    names = _names(cat, lang)
    return [{'id': a, 'name': (names.get(a) or (a, a))[0]} for a in herostats.attributes(cat)]


def hero_choices(cat, geo, lang='ru'):
    """Классы героя и их вознесения — выбор для билда: [{id, name, base, ascendancies}]. id — имя класса
    в данных дерева GGG («Sorceress»), name — как класс называет игра на языке страницы, base — атрибуты,
    с которыми класс начинает ({str, dex, int}), ascendancies — [{id — имя вознесения в данных, name, code —
    как оно зовётся в id узлов вознесения в логе игры: Sorceress3}]. geo — данные дерева (treeplan.load_geo)."""
    names = (((cat or {}).get('lang') or {}).get(lang) or {}).get('heroClasses') or {}
    out = []
    for cid, c in ((geo or {}).get('classes') or {}).items():
        out.append({'id': cid, 'name': names.get(cid) or cid, 'base': dict(zip(('str', 'dex', 'int'), c.get('base') or (0, 0, 0))),
                    'ascendancies': [{'id': a['name'], 'name': names.get(a['name']) or a['name'], 'code': a['id']}
                                     for a in c.get('ascendancies') or []]})
    return out


def prop_choices(cat, lang='ru'):
    """Свойства игры — строки аффиксов вещей: [{key, keys?, text, id?, more?}] по алфавиту, одно свойство — одна строка.
    key — ключ строки каталога (у свойства из нескольких строк — основной, gamedata.prop_main; keys — все его строки:
    «На #% больше урона от чар» жезла, посоха и фокуса — одно свойство, gamedata.prop_groups), text — строка на языке
    страницы («#% увеличение урона хаосом»), id — id свойства (gamedata.prop_ids, у свойства из нескольких строк — id
    основной: gamedata.main_id): с ним свойство встаёт в список этапа, в свой список слота и в цель по стату само, как стат
    программы; у строки без id (две строки с одним id, id готового стата) его нет — она входит в план своим статом. Из них
    же билд собирает свой стат (связку строк): свойство из нескольких строк редактор пишет в стат всеми строками. more —
    строка «больше» (gamedata.is_more): она умножает итог стата. Строка, у которой в данных игры нет текста (заготовки:
    ловушки, рыбалка), в выбор не идёт. У двух строк с одним текстом (скорость атаки героя и самого оружия) та, что
    меняет саму вещь, помечена."""
    rows, seen = [], set()
    lines = gamedata.affix_lines(cat)
    for key in lines:
        main = gamedata.prop_main(cat, key)
        if main in seen:
            continue
        seen.add(main)
        text = gamedata.line_text(cat, main, lang)
        if text != main:
            row = {'key': main, 'text': text + (tr(' · на самом предмете') if main.startswith('local_') else '')}
            keys = gamedata.prop_keys(cat, main)
            if len(keys) > 1:
                row['keys'] = list(keys)
            pid = gamedata.prop_id(cat, main)
            if pid:
                row['id'] = pid
            if any(gamedata.is_more(i) for k in keys for i in lines.get(k) or ()):
                row['more'] = True
            rows.append(row)
    return sorted(rows, key=lambda r: r['text'].lstrip('#%+ ').lower())


def stat_parts(cat, sid, lang='ru'):
    """Из чего складывается стат — словами игры: {lines, layers, prop, local, cap, half, base, penalty, void}.
      lines   — строки свойств, которые складываются в стат со всех вещей («#% к сопротивлению огню»);
      layers  — строки, которые стат считает слоем модели героя («#% увеличение максимума ЭЩ», «… от фокуса в руках»,
                максимум сопротивления — itemstats.stat_feeds): поле добавления стата помечает их «уже в стате»;
      prop    — собственное свойство вещи, которое идёт в стат числом («Броня»), и local — строки, которые
                уже внутри этого числа («# к броне» на доспехе);
      cap     — предел, выше которого стат бесполезен; half — у строк «от # до #» в стат идёт среднее;
      base    — в стат идёт и свойство базы, которого на вещи не написано (штраф скорости доспеха);
      penalty — на стат ложится штраф за пройденные акты; void — строки узла дерева, с которыми стат
                теряет смысл.
    Строка относится к стату, если все её свойства игры входят в него."""
    s = (((cat or {}).get('stats') or {}).get('stats') or {}).get(sid) or {}
    pack = ((cat or {}).get('lang') or {}).get(lang) or {}
    texts = pack.get('stats') or {}

    def lines(ids):
        want, out = set(ids or ()), []
        for key, shapes in texts.items():
            if shapes and want.issuperset(key.split()):
                text = gamedata.spelling(cat, lang, key) or shapes[0]      # «меньше — лучше» — уменьшением
                if text not in out:
                    out.append(text)
        return out

    def keys(ids):
        # ключи строк свойств, которые входят в стат, — по строке игры, а не по тексту (у строки local_… и её общей тёзки
        # текст один): поле выбора помечает ими «входит в «…»» (задание 3)
        want = set(ids or ())
        return [key for key, shapes in texts.items() if shapes and want.issuperset(key.split())]

    prop = next((name for name, pid in (pack.get('props') or {}).items() if pid == s.get('prop')), None) if s.get('prop') else None
    if sid in flaskplaces.READY_IDS:
        # готовый стат флакона или оберега: число самого предмета — строка подсказки игры («Восстанавливает # здоровья за #
        # сек.»), за ней — строки, которые уже внутри него; стат из одной строки игры — она сама (его название)
        out = {'lines': lines(s.get('local')), 'keys': keys(s.get('local'))}
        tip = flaskplaces.tip(cat, sid, lang)
        if tip:
            out['prop'], out['local'] = tip, out['lines']
        if sid in ('flask_low_life', 'flask_low_mana'):
            out['apart'] = (_names(cat, lang).get('flask_life' if sid == 'flask_low_life' else 'flask_mana') or [''])[0]
        if s.get('places'):
            out['places'] = list(s['places'])
        return out
    # строки стата: у своего стата и свойства-стата с «больше» (above) — и строки «больше»: это его строки, их слой —
    # правило числа стата (gamedata.layers_of); строки одного свойства из нескольких — одна строка (lines — по тексту)
    own = list(s.get('ids') or ()) + (list(s.get('more') or ()) if s.get('above') else [])
    out = {'lines': lines(own), 'keys': keys(own)}
    layer = set(itemstats.stat_feeds(cat).get(sid) or ()) - set(own) if cat and cat.get('stats') else set()
    if layer:
        out['layers'], out['layerKeys'] = lines(layer), keys(layer)
    if prop:
        out['prop'], out['local'] = prop, lines(s.get('local'))
    if s.get('cap'):
        out['cap'] = s['cap']
    if s.get('void'):
        out['void'] = [i18n.find_node_line(x) for x in s['void']]
    for key, on in (('half', s.get('scale') == 0.5), ('base', bool(s.get('base'))), ('penalty', bool(s.get('act_penalty')))):
        if on:
            out[key] = True
    return out


def describe_trees(build, heard=None, geo=None):
    """Деревья билда для вкладки «Дерево»: {'tree': {versions, names}, 'atlas': {versions, names}}. Версия —
    {id, name, nodes: [{id, attr?}]}: полный порядок узлов, у узла «Характеристика» — выбранный в нём
    атрибут; узел без выбора — пустой. В старом файле у дерева героя был атрибут «по умолчанию» (поле attr
    раздела): странице он не отдаётся — его значение записано каждому узлу, который на него опирался
    (treeplan.with_default; geo — данные дерева героя), так что смысл плана тот же. names — названия
    узлов, как их называет игра: из записанного плана и из лога (heard — {id узла: название})."""
    out = {}
    for key in TREES:
        sec = build.get(key) if isinstance(build.get(key), dict) else {}
        default = sec.get('attr') if key == 'tree' and isinstance(sec.get('attr'), str) else None
        vers = []
        for ph in sec.get('phases') or []:
            if isinstance(ph, dict) and ph.get('id'):
                rec = {'id': ph['id'], 'name': ph.get('name') or ph['id'],
                       'nodes': treeplan.with_default(ph.get('nodes'), default, geo if key == 'tree' else None)}
                # узлы с предметов (зачарование амулета): id и слот — когда версия их берёт
                items = [{'id': x['id'], 'slot': x.get('slot')} for x in ph.get('items') or []
                         if isinstance(x, dict) and x.get('id')]
                if items:
                    rec['items'] = items
                    if isinstance(ph.get('without'), str) and ph['without']:
                        rec['without'] = ph['without']      # запасная: пока узлов с предметов на предметах нет
                vers.append(rec)
        out[key] = {'versions': vers, 'names': treeplan.known_names(sec, heard)}
    return out


def versions(cat, plan, tree_lines, lang='ru'):
    """Версии деревьев билда — выбор для этапа: {'tree': [...], 'atlas': [...]}, запись — {id, name,
    nodes (сколько узлов)}; у версии дерева героя ещё voids — статы, которые она обнуляет: [{id, name,
    node, line}]. По ним страница показывает, почему стат на этапе не в счёт."""
    names = _names(cat, lang)
    rules = herostats.void_rules(cat)
    out = {}
    for key in TREES:
        out[key] = []
        for ph in (plan.get(key) or {}).get('phases') or []:
            rec = {'id': ph['id'], 'name': ph.get('name') or ph['id'], 'nodes': len(ph.get('nodes') or [])}
            if key == 'tree':
                # узел и его строка — словами игры языка страницы, а не как их записал план и не строкой данных GGG
                gone = herostats.version_voids(rules, ph, tree_lines, node_ids=True)
                rec['voids'] = [{'id': sid, 'name': (names.get(sid) or (sid, sid))[0], 'node': gamedata.node_name(cat, why['id'], why['node']),
                                 'line': i18n.find_node_line(why['line'], why['id'])} for sid, why in gone.items()]
            out[key].append(rec)
    return out


def gem_choices(cat, lang='ru'):
    """Камни из данных игры — названия для умений и поддержек: {'skills': [...], 'supports': [...]},
    запись — {name: «Русское (English)», а не переведённое игрой — «English» (gamedata.pair), level: уровень камня из данных}. У умения это стартовый уровень
    камня (ниже такое умение не сделать), у поддержки — ранг камня поддержки. Только камни, у которых
    в данных есть название на языке игрока: остальные (умения восхождения) называют рукой. Служебные записи
    игры (gamedata.RE_SERVICE) пропускаются."""
    names = (((cat or {}).get('lang') or {}).get(lang) or {}).get('gems') or {}
    found = {'skills': {}, 'supports': {}}
    for g in ((cat or {}).get('gems') or {}).values():
        own = names.get(g.get('name'))
        if not own or gamedata.RE_SERVICE.match(g['name']):
            continue
        part = found['supports' if g.get('type') == 'support' else 'skills']
        title, lv = gamedata.pair(own, g['name']), g.get('level') or 0
        # одно название у нескольких записей игры (умение оружия и его камень): берём уровень камня
        part[title] = max(part.get(title, 0), lv)
    return {k: [{'name': t, 'level': lv} for t, lv in sorted(v.items())] for k, v in found.items()}


def gem_facts(cat, lang='ru'):
    """Справка игры об умениях для страницы «Билд»: английское имя камня умения -> {level — с какого уровня
    камня умение делают (0 — камня не делают: умение предмета или восхождения), bases — базы предметов,
    которые дают это умение сами («Русское (English)»), gone — какие из них не называть: в игре их не получить
    (gamedata.giver_names), sockets — у умения восхождения: с какого уровня героя
    открыто 3-е, 4-е, 5-е гнездо поддержки, ascendancy — умение даёт восхождение, persistent — умение постоянное
    (метка игры), accepts — у мета-умения: английские имена камней умений, которые игра даёт вставить в его гнёзда,
    enemyCap — предел уровня врагов по уровням камня (проклятия, «Морозная бомба», «Гроза»), uniques — уникальные
    предметы, которые дают умение («Русское (English)»)}. По ascendancy, bases и persistent страница делит список умений на группы, как «Игра». Автор этого
    не выбирает: страница показывает."""
    if not cat:
        return {}
    names = (((cat.get('lang') or {}).get(lang) or {}).get('bases')) or {}
    givers = {}
    for en, recs in gamedata.fact_index(cat)['bases'].items():
        for key in {k for b in basepick.falling(recs) for k in b.get('grants') or ()}:
            givers.setdefault(key, set()).add(en)
    out = {}
    sockets = (((cat.get('rules') or {}).get('gemSockets')) or {}).get('level') or {}
    uniques_by_skill = {}
    for un, urec in sorted((cat.get('uniques') or {}).items()):
        for x in urec.get('grants') or ():
            if isinstance(x, dict) and isinstance(x.get('skill'), str):
                uniques_by_skill.setdefault(x['skill'], []).append(gamedata.unique_title(cat, un, lang))
    for name, rec in gamedata.fact_index(cat)['gems'].items():
        out[name] = {'level': rec['level']}
        if rec.get('ascendancy') and sockets:
            out[name]['sockets'] = dict(sockets)
        for key in ('ascendancy', 'persistent'):
            if rec.get(key):
                out[name][key] = True
        if rec.get('accepts'):
            out[name]['accepts'] = list(rec['accepts'])
        if rec.get('enemyCap'):
            out[name]['enemyCap'] = rec['enemyCap']
        # уникальные предметы, которые дают это умение (каталог uniques[имя].grants) — «Русское (English)»
        if rec['level'] < 1 and uniques_by_skill.get(name):
            out[name]['uniques'] = uniques_by_skill[name]
        mine = set().union(*[givers.get(k, set()) for k in rec['keys']])
        if mine:
            say = lambda ens: sorted(gamedata.pair(names.get(en), en) for en in ens)   # noqa: E731
            out[name]['bases'] = say(mine)
            gone = mine - set(gamedata.giver_names(cat, mine, out[name].get('uniques')))
            if gone:
                out[name]['gone'] = say(gone)
    return out


def class_uniques(cat, lang='ru', shown=None):
    """Уникальные предметы по классам — для списка названий слота (их заметка 2026-12-16: «умения уникальных предметов
    сами в план не приходят»): {класс: [{name — «Русское (English)», base — база, на которой он стоит, именем с самого
    предмета (gamedata.unique_base, basepick.own_name; не знаем — None), grants — [{name — умение «Русское (English)»,
    level — уровень своего умения предмета или None}]}]}; внутри класса — по названию. Только те, чьё имя есть на языке
    игрока. Базу страница только показывает: она на языке страницы (shown; не назван — на языке названий)."""
    if not cat:
        return {}
    pack = ((cat.get('lang') or {}).get(lang) or {})
    names = {}
    for local, en in (pack.get('uniques') or {}).items():
        for e in ([en] if isinstance(en, str) else en or ()):
            names.setdefault(e, local)
    gems, shown = pack.get('gems') or {}, shown or lang
    own = lambda en, table: gamedata.pair(table.get(en), en)          # noqa: E731
    out = {}
    # класс уникального в таблице — вкладка тайника («Flask», «Charm»), а не класс предмета игры: класс — у его базы
    classes = {b.get('class') for b in (cat.get('bases') or {}).values()}
    base_class = {b.get('name'): b.get('class') for b in (cat.get('bases') or {}).values() if b.get('name')}
    for en, u in (cat.get('uniques') or {}).items():
        if not u.get('class') or en not in names:
            continue
        base = (u.get('bases') or [None])[0]
        cls = u['class'] if u['class'] in classes else base_class.get(base) or u['class']
        local = basepick.own_name(cat, shown, gamedata.unique_base(cat, en)) if base else None
        out.setdefault(cls, []).append({
            'name': gamedata.pair(names[en], en), 'base': game_name(local or base, base, shown) if base else None,
            'grants': [{'name': own(x['skill'], gems), 'level': x.get('level')} for x in u.get('grants') or ()
                       if isinstance(x, dict) and x.get('skill')]})
    return {cls: sorted(rows, key=lambda r: r['name']) for cls, rows in out.items()}


def class_bases(cat, lang='ru', shown=None):
    """Базы вещей из данных игры по классам предметов — названия для вещей слота: {класс: [{name: «Русское
    (English)», gear: описание базы («Sceptre», «Helmet int_armour»), guard: защита базы, чей род названия не имеет (own_guard) — только
    у таких, level: с какого уровня зоны падает (made — та, из
    которой его куют), icon: рисунок, when: когда срабатывает, — только у оберега, made: вариант, который делают из базы, —
    только у таких, of: название той базы — где по названию кованой её не узнать, gone: базы в игре не получить (basepick.real) — только у таких: в плане страница её узнаёт, но не предлагает,
    also: другие имена базы в игре (basepick.names) — только где они есть: поиск находит её и по ним}]}; внутри
    класса — по уровню и названию. Название страница пишет в план: оно на языке плана (lang); строку оберега она только
    показывает: та — на языке страницы (shown; не назван — на языке названий), и другие имена — на обоих."""
    shown = shown or lang
    cache = cat.setdefault('_class_bases', {}) if isinstance(cat, dict) else {}
    if (lang, shown) in cache:
        return cache[lang, shown]
    names = (((cat or {}).get('lang') or {}).get(lang) or {}).get('bases') or {}
    out, seen = {}, set()
    for b in ((cat or {}).get('bases') or {}).values():
        own = names.get(b.get('name'))
        if not b.get('class') or not own or 'demigods' in (b.get('tags') or ()):
            continue
        title = gamedata.pair(own, b['name'])
        if (b['class'], title) in seen:
            continue
        seen.add((b['class'], title))
        # так зовут несколько баз класса — строка о той, что падает
        same = basepick.falling([x for _i, x in basepick.rows(cat, b['name']) if x.get('class') == b['class']
                                 and 'demigods' not in (x.get('tags') or ())])
        b = same[0]
        kinds_ = gamedata.ARMOUR_KINDS & set(b.get('tags') or ())
        kind = next(iter(kinds_)) if len(kinds_) == 1 else None
        gear = '%s %s' % (b['class'], kind) if kind else b['class']
        own = basepick.plain(cat, b)
        row = {'name': title, 'gear': gear, 'level': own.get('level') or 1, 'icon': b.get('icon')}
        guard = own_guard(cat, kind, same)
        if guard is not None:
            row['guard'] = guard
        when = flaskplaces.when_text(cat, b, shown)
        if when:
            row['when'] = when      # оберег: когда срабатывает — строка его неявного свойства (карточка цели: «Из игры»)
        if basepick.made(b):
            row['made'] = True      # вариант, который делают из базы, а не находят (gamedata.named_bases)
            if own is not b and not b['name'].endswith(' ' + own['name']):
                row['of'] = gamedata.pair(names.get(own['name']) or own['name'], own['name'])
        if not basepick.real(b):
            row['gone'] = True
        also = list(dict.fromkeys(x for lg in (lang, shown) for x in basepick.names(cat['lang'].get(lg) or {}, b['name'])[1:]))
        if also:
            row['also'] = also
        out.setdefault(b['class'], []).append(row)
    for rows in out.values():
        rows.sort(key=lambda r: (r['level'], r['name']))
    cache[lang, shown] = out
    return out


def base_choices(cat, slots, lang='ru'):
    """Базы вещей слота: {слот: [запись class_bases]} — базы тех классов, что слот назвал (classes),
    по порядку классов и уровня."""
    by_class = class_bases(cat, lang)
    out = {}
    for s in slots or []:
        rows, seen = [], set()
        for c in slotwear.classes_of(s):
            for r in by_class.get(c, ()) if isinstance(c, str) else ():
                if r['name'] not in seen:
                    seen.add(r['name'])
                    rows.append(r)
        out[s['id']] = rows
    return out


def class_kinds(cat):
    """Классы предметов, какие бывают у баз в данных игры, и роды баз каждого: {класс: {род}}. Род говорит,
    что за защита на вещи (str_armour — броня, int_armour — энергощит…); у оружия и бижутерии родов нет.
    Самоцветов здесь нет: их слот программа заводит сама по гнёздам дерева (jewels.py), классом периода слота они не
    бывают."""
    out = {}
    for b in ((cat or {}).get('bases') or {}).values():
        if b.get('class') and b['class'] != jewels.CLASS and 'demigods' not in (b.get('tags') or ()):
            out.setdefault(b['class'], set()).update(gamedata.ARMOUR_KINDS & set(b.get('tags') or ()))
    return out


def item_classes(cat, lang='ru'):
    """Классы предметов из данных игры — из чего собирать слот: [{id, name, kinds}]. id — класс, как его
    называют данные игры («Crossbow», «Body Armour»). name — по-русски: как клиент пишет класс в строке
    «Класс предмета» (слой языка, classes), а где это слово не проверено — как класс называет таблица
    классов игры (classNames); нет ни того, ни другого — None. kinds — роды баз класса из тех, что страница
    умеет назвать ([{id, label}], порядок — как у баз защиты этапа)."""
    pack = ((cat or {}).get('lang') or {}).get(lang) or {}
    words = {}
    for word, cid in (pack.get('classes') or {}).items():
        words.setdefault(cid, word)
    more = pack.get('classNames') or {}
    labels = {k['id']: k['label'] for k in kinds(cat, lang)}
    out = [{'id': c, 'name': words.get(c) or more.get(c), 'kinds': [{'id': k, 'label': labels[k]} for k in labels if k in ks]}
           for c, ks in class_kinds(cat).items()]
    return sorted(out, key=lambda c: (c['name'] is None, c['name'] or c['id']))


def route_ids(route):
    """Id целей маршрута (боссы, награды, уровень героя): цели билда такой id дать нельзя."""
    return {g['id'] for g in (route or {}).get('goals') or [] if isinstance(g, dict) and g.get('id')}


def coin_options(cat, lang='ru'):
    """Суффиксы монет Просперо для поля названия цели «Монеты»: [{fam, title — пара для плана, name — имя на языке
    страницы, level — с какого уровня предмета бывает, lines — строки свойства с числами на языке страницы}]."""
    if not (cat or {}).get('coins'):
        return []
    return [dict(o, lines=coins.lines(cat, o['fam'], lang)) for o in coins.options(cat, lang)]


def coin_cells(cat, plan):
    """Откуда у плана ячейки монет — строка «Ячейки» карточки «Монеты» (только чтение): {node — id узла, title — его название
    парой «Русское (English)», как названия плана (русское — из таблицы игры, names-ru), n — сколько ячеек, at — id шага, к
    концу которого план берёт узел, или None}."""
    rule = coins.rule(cat)
    at = coins.open_at(plan, cat)
    steps = [s for s in plan.get('steps') or () if isinstance(s, dict)]
    en = rule.get('name') or rule['node']
    ru = ((gamedata.names_pack(cat, 'ru') or {}).get('nodes') or {}).get(rule['node'])
    return {'node': rule['node'], 'title': '%s (%s)' % (ru, en) if ru and ru != en else en, 'n': rule['cells'],
            'at': steps[at]['id'] if at is not None and at < len(steps) else None}


def named_items(cat, goals, slots):
    """Что программа понимает под названиями предметов плана (gamedata.item_reading): [[место, название, чтение]]. Страница сама
    названий не разбирает; о названии, которого здесь нет, — его вписывают сейчас — она спрашивает (POST /api/named)."""
    takes = {s['id']: gamedata.slot_classes(s) for s in slots}
    seen = dict.fromkeys((g['slot'], g['title'].strip()) for g in goals
                         if g.get('slot') in takes and not g.get('part') and isinstance(g.get('title'), str))
    return [[sid, title, gamedata.item_reading(cat, title, takes[sid])] for sid, title in seen if title]


def describe_goals(cat, plan, build, route=None, lang='ru'):
    """Цели билда для страницы и из чего их выбирать. build и route — файлы билда и маршрута как есть:
    цели отдаются такими, какими записаны (ступени уровня камня, которые программа достраивает сама,
    сюда не идут). taken — id целей маршрута: новой цели билда такой id дать нельзя."""
    mine = [g for g in build.get('goals') or [] if isinstance(g, dict) and g.get('id')]
    ids = {g['id'] for g in mine}
    # слоты — места игры (places): их не заводят и не называют; периоды места — из его целей. Файл прежнего вида,
    # где слоты записал автор, страница получает уже переведённым (server.plan_parts) — тут он только у старых проверок
    if places.authored(build):
        slots = [dict(s) for s in build.get('slots') or [] if isinstance(s, dict) and s.get('id')]
    else:
        # вторая рука по правилам рук: где основная рука берёт то, с чем её период не надеть, он кончается (free_hand)
        # места, что есть не у всякого плана (places.OPTIONAL: «Монеты» — с узлом «Клинок Просперо» или целями-монетами)
        extra = tuple(pid for pid, want in places.OPTIONAL.items() if want(dict(plan, goals=mine), cat))
        slots = places.free_hand(cat, plan, places.derive(cat, mine, plan.get('steps'), extra, places.exceptions(cat, plan)))
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    return {
        'goals': mine,
        'slots': slots,
        'hands': places.hand_takes(cat, plan),
        'classes': item_classes(cat, lang),
        'classBases': class_bases(cat, shown=lang),
        # уникальные предметы по классам: в списке названий слота — своей группой (что дают — умения)
        'classUniques': class_uniques(cat, shown=lang),
        # группы баз из данных игры: любая база класса и любая база класса одного рода — {класс: [{name, spec, n}]}
        'classGroups': gamedata.base_groups(cat)['rows'],
        'named': named_items(cat, mine, slots),
        # места флаконов и оберегов (flaskplaces): у оберегов — откуда ячейки по плану (строка «Ячейки» карточки)
        'flaskPlaces': list(flaskplaces.IDS), 'charmCells': flaskplaces.charm_sources(cat, plan),
        # монеты Просперо (coins): суффиксы для выбора цели (имя игры, строки свойства на языке страницы, с какого уровня
        # предмета бывает) и откуда у плана ячейки (строка «Ячейки» карточки: узел, сколько, с какого шага)
        'coinOptions': coin_options(cat, lang), 'coinCells': coin_cells(cat, plan),
        # английское слово класса там, где id игры — не слово («UtilityFlask» — «Charm», «CrestShield» — «Crest Shield»)
        'classEn': gamedata.class_codes(cat),
        'gems': gem_choices(cat),
        # справка игры об умениях: с какого уровня камня умение делают и какие базы дают его сами
        'gemFacts': gem_facts(cat),
        # умения, которые дают предметы плана и узлы восхождения (granted.py): шаги — от источника, справкой; умение,
        # которого в файле нет, страница показывает в его группе
        'granted': granted.view(plan),
        # единица стата — в подпись цели по стату («от 75%»)
        'units': {sid: st['unit'] for sid, st in table.items() if st.get('unit')},
        # статы, число которых игра пишет со знаком «+» («от +1» — уровень умений приспешников): gamedata.plus_stats
        'plus': sorted(gamedata.plus_stats(cat)),
        # сколько уровней у камня — по таблице плана, а нет её — по правилу каталога (данные игры)
        'gemLevels': len(build.get('gemLevels') or ((cat or {}).get('rules') or {}).get('gemHero') or []),
        'groups': list(plan.get('groupOrder') or []),
        'taken': sorted(route_ids(route)),
    }


def describe(cat, plan, tree_lines, lang='ru', build=None, route=None, geo=None, heard=None):
    """Всё, что нужно странице «Билд»: шаги маршрута (к чему привязывать этап и цель), из чего выбирать —
    версии деревьев билда, базы защиты, атрибуты и статы из данных игры — и сами этапы: у каждого то,
    что он назвал сам (не названное — None: действует как на прежнем этапе). build и route — файлы билда
    и маршрута как есть (план из частей): тогда страница получает и цели билда с выбором для них
    (describe_goals), а с ними то, что относится к билду целиком: название, героя (hero; из чего выбирать —
    heroes, по данным дерева geo) и свои статы (statDefs; из чего их собирать — props). cat — каталог
    уже со своими статами билда (gamedata.with_stats): в catalog они помечены own."""
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    order = ((cat or {}).get('stats') or {}).get('order') or list(table)
    names = _names(cat, lang)
    steps = []
    # act — раздел маршрута, в котором шаг стоит (core.step_acts: шаг-возврат в зону пройденного акта раздела не
    # открывает); end — шаг на картах (с первого такого шага у героя есть атлас): атлас называет только этап,
    # который доходит до карт (buildstage.on_maps)
    acts = core.step_acts(plan.get('steps'))
    end_at = core.endgame_from(plan.get('steps'))
    for k, s in enumerate(plan.get('steps') or []):
        steps.append({'id': s['id'], 'name': s.get('name') or s['id'], 'act': acts[k], 'end': end_at is not None and k >= end_at})
    stages = []
    clean = buildstage.clean(plan.get('stages'))
    for n, st in enumerate(plan.get('stages') or []):
        rec = {'id': st['id'], 'name': st.get('name') or st['id'], 'from': (st.get('from') or None) if n else None}
        for k in buildstage.PARAMS:
            rec[k] = st.get(k)
        if rec['attrs'] is not None:
            rec['attrs'] = list(rec['attrs'])
        if clean:
            # список статов — группами (id); свои списки слотов — так же
            rec['stats'] = {g: [x['id'] for x in lst] for g, lst in buildstage.groups(st.get('stats')).items()}
            rec['slotStats'] = {slot: {g: [x['id'] for x in lst] for g, lst in buildstage.groups(own).items()}
                                for slot, own in (st.get('slotStats') or {}).items()}
        elif rec['stats'] is not None:
            rec['stats'] = [buildstage.entry(s)['id'] for s in rec['stats']]
        stages.append(rec)
    loose = jewels.loose(cat)
    return {
        'title': plan.get('title') or '',
        'steps': steps,
        'kinds': kinds(cat, lang),
        'attrs': attributes(cat, lang),
        # статы для выбора; у каждого — из чего он складывается (parts): страница показывает это подсказкой; свойство игры,
        # на которое ссылается план (gamedata.with_stats), — с ключом своей строки (line)
        'catalog': [dict({'id': sid, 'name': (names.get(sid) or (sid, sid))[0], 'short': (names.get(sid) or (sid, sid))[1],
                          'parts': stat_parts(cat, sid, lang)},
                         **({'own': True} if table[sid].get('own') else {}),
                         **({'line': table[sid]['line']} if table[sid].get('line') else {}),
                         # готовый стат мест флаконов и оберегов: выбирают его только в их списках (flaskplaces)
                         **({'places': list(table[sid]['places'])} if table[sid].get('places') else {}),
                         **({'limit': table[sid]['limit']} if table[sid].get('limit') else {}))
                    for sid in order if sid in table],
        'trees': versions(cat, plan, tree_lines, lang),
        # восхождение: очков за одно восхождение (правило игры) — по ним редактор говорит, какие узлы на каком
        'ascPoints': ascendancy.points_each(cat),
        # самоцвет, с которым узлы дерева берут без пути (правило игры): его радиус и название — карте дерева
        'loose': {'r': loose['radius'], 'by': gamedata.unique_title(cat, loose['unique'])} if loose else None,
        'stages': stages,
        **(describe_goals(cat, plan, build, route, lang) if isinstance(build, dict) else {}),
        **(describe_whole(cat, build, geo, lang) if isinstance(build, dict) else {}),
        **({'treePlan': describe_trees(build, heard, geo)} if isinstance(build, dict) else {}),
    }


def describe_whole(cat, build, geo, lang='ru'):
    """То, что относится к билду целиком, — как записано в файле билда: название (buildTitle), герой
    (hero: {class?, ascendancy?}) и свои статы (statDefs), — и из чего выбирать: heroes — классы
    и вознесения, props — свойства игры (статы программы и строки своего стата). Запись своего стата, которая на деле
    свойство игры под id своей строки (gamedata.def_prop: её заводил редактор, пока свойства не были статами программы),
    странице не идёт: план ссылается на свойство тем же id, а при записи билда запись уходит из файла (App.save_build).
    Запись-свойство под другим id (gamedata.def_alias) идёт в statDefs — страница отдаёт её обратно при записи, — и её id
    в propDefs: в «Своих статах» её нет, в списках она — свойство, названное строкой игры."""
    hero = build.get('hero') if isinstance(build.get('hero'), dict) else {}
    defs = [d for d in build.get('statDefs') or [] if isinstance(d, dict)] if isinstance(build.get('statDefs'), list) else []
    shown = [dict(d) for d in defs if gamedata.def_prop(cat, d) is None or gamedata.def_alias(cat, d) is not None]
    return {
        'buildTitle': build.get('title') if isinstance(build.get('title'), str) else '',
        'hero': {k: hero[k] for k in ('class', 'ascendancy') if isinstance(hero.get(k), str) and hero[k]},
        'heroes': hero_choices(cat, geo, lang),
        'statDefs': shown,
        'propDefs': [d['id'] for d in shown if gamedata.def_alias(cat, d) is not None],
        'props': prop_choices(cat, lang),
    }


def defs_kept(cat, defs):
    """Записи своих статов, которые остаются в файле билда: без лишних записей-свойств — тех, что под id своей строки
    (gamedata.def_prop, id по правилу: свойство и так стат программы под этим id). Запись-свойство под другим id
    (gamedata.def_alias) остаётся: на этот id ссылаются списки. None — убирать нечего."""
    if not isinstance(defs, list):
        return None
    keep = [d for d in defs if not (isinstance(d, dict) and gamedata.def_prop(cat, d) is not None and gamedata.def_alias(cat, d) is None)]
    return keep if len(keep) != len(defs) else None


def check(payload, plan, cat, build=None, route=None, verify=None, geo=None):
    """Проверяет присланные разделы билда — название (title), героя (hero), свои статы (statDefs), слоты
    (slots), этапы (stages), цели (goals), любые из них. Возвращает ({раздел: записи
    для файла}, замечания); при любом замечании записей нет. build и route — файлы билда и маршрута как
    есть (нужны целям: прежние записи и чужие id); verify — проверка плана целиком: функция от новых
    разделов, которая собирает план с ними и возвращает новые замечания к нему; geo — данные дерева
    (классы героя). cat — каталог со своими статами билда, какими они станут после этой же правки."""
    if not isinstance(payload, dict) or not any(k in payload for k in PAYLOAD):
        return {}, [tr('нечего записывать: нет ни одного раздела билда')]
    # свойство игры из нескольких строк — одним id (gamedata.same_stats): в файл встаёт один
    sub = {k: payload[k] for k in ('stages', 'goals') if k in payload}
    sub['statDefs'] = payload['statDefs'] if 'statDefs' in payload else (build or {}).get('statDefs') if isinstance(build, dict) else None
    canon = gamedata.same_stats(cat, sub)
    if canon is not sub:
        payload = dict(payload, **{k: canon[k] for k in ('stages', 'goals') if k in payload})
    out, problems = {}, []
    if 'stages' in payload:
        # свои списки статов — у слотов билда, какими они станут после этой же правки
        slots = payload['slots'] if isinstance(payload.get('slots'), list) else plan.get('slots') or []
        out.update(check_stages(payload['stages'], plan, cat, problems,
                                [s.get('id') for s in slots if isinstance(s, dict)]))
    whole = [k for k in ('title', 'hero', 'statDefs') if k in payload]
    if whole and not isinstance(build, dict):
        problems.append(tr('название, герой и свои статы правятся только у плана из частей (маршрут, билд, личное)'))
    else:
        if 'title' in payload:
            title = payload['title'].strip() if isinstance(payload['title'], str) else None
            if not title or len(title) > MAX_TITLE:
                problems.append(tr('название билда — текст не длиннее %d знаков') % MAX_TITLE)
            else:
                out['title'] = title
        if 'hero' in payload:
            words = (((cat or {}).get('lang') or {}).get(i18n.SOURCE) or {}).get('heroClasses')
            out['hero'] = check_hero(payload['hero'], geo, problems, words)
        if 'statDefs' in payload:
            out['statDefs'], found = gamedata.stat_defs(base_of(cat), payload['statDefs'])
            problems.extend(found)
    if any(k in payload for k in ('slots', 'goals')) and not isinstance(build, dict):
        problems.append(tr('%s правятся только у плана из частей (маршрут, билд, личное)') % (
            tr('слоты и цели') if 'slots' in payload else tr('цели')))
    else:
        if 'slots' in payload:
            # цели, какими они будут после этой же правки: слот с целями убрать нельзя
            goals = payload['goals'] if isinstance(payload.get('goals'), list) else None
            out['slots'] = check_slots(payload['slots'], build, cat, problems, goals, plan.get('steps'))
            build = dict(build, slots=out['slots'])       # цели сверяются уже с новыми слотами
        if 'goals' in payload:
            out['goals'] = check_goals(payload['goals'], build, plan, cat, problems, route_ids(route))
    # всё вместе ещё раз глазами сборки плана: уровень камня из таблицы и прочее
    if not problems and verify is not None:
        problems.extend(verify(out))
    return ({} if problems else out), problems


def base_of(cat):
    """Каталог без своих статов билда: таблица статов — только готовые. По нему проверяется новый набор
    своих статов: id своего стата не должен совпасть с готовым, а совпасть с прежним своим — может."""
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    if not any(s.get('own') for s in table.values()):
        return cat
    keep = {sid: s for sid, s in table.items() if not s.get('own')}
    out = {k: v for k, v in cat.items() if k not in ('_stat_index', '_layer_index', '_carriers', '_kinds', '_affix_lines')}
    out['stats'] = dict(cat['stats'], stats=keep, order=[s for s in cat['stats'].get('order') or [] if s in keep])
    return out


def check_hero(raw, geo, problems, names=None):
    """Проверяет героя билда и возвращает запись для файла: {class?, ascendancy?} — имена из данных дерева
    GGG. Класс — один из тех, за которые в игре можно играть; вознесение — одно из вознесений этого класса;
    вознесения у билда может не быть (билд без вознесения или до него), класса — тоже (ещё не назван). names — названия классов и
    вознесений ({имя из данных: название}), как у проверки билда (buildcheck.hero_findings): отказ говорит ими."""
    own = lambda x: (names or {}).get(x) or x   # noqa: E731
    classes = (geo or {}).get('classes') or {}
    if not isinstance(raw, dict) or set(raw) - {'class', 'ascendancy'}:
        problems.append(tr('герой: у героя есть класс (class) и восхождение (ascendancy)'))
        return {}
    cls, asc = raw.get('class') or None, raw.get('ascendancy') or None
    if not all(x is None or isinstance(x, str) for x in (cls, asc)):
        problems.append(tr('герой: класс и восхождение — названия из данных дерева'))
        return {}
    if not classes and (cls or asc):
        problems.append(tr('герой: нет данных дерева (planner/static/tree.json) — выбрать класс не из чего'))
        return {}
    out = {}
    if cls:
        if cls not in classes:
            problems.append(tr('герой: класса «%s» нет в данных дерева') % cls)
            return {}
        out['class'] = cls
    if asc:
        if not cls:
            problems.append(tr('герой: восхождение названо, а класс — нет'))
        elif asc not in [a['name'] for a in classes[cls].get('ascendancies') or []]:
            problems.append(tr('герой: у класса «%s» нет восхождения «%s»') % (own(cls), own(asc)))
        else:
            out['ascendancy'] = asc
    return out


def check_wear(val, idx, known, where, problems):
    """Проверяет присланные периоды слота и возвращает записи для файла по порядку шагов (None — есть замечания).
    Период — что носят в слоте с шага from (нет — с начала забега): classes — классы предметов из данных игры,
    kind — род базы (нет — как у этапа), until — последний шаг (обычно его нет: период длится до следующего)."""
    if not isinstance(val, list) or not val or len(val) > MAX_WEAR:
        problems.append(tr('%s: периоды — список, хотя бы один и не больше %d') % (where, MAX_WEAR))
        return None
    out, starts, bad = [], set(), len(problems)
    for p in val:
        if not isinstance(p, dict) or set(p) - set(WEAR_ORDER):
            problems.append(tr('%s: у периода есть шаг начала (from), классы (classes), род базы (kind) и срок (until)') % where)
            continue
        start = p.get('from') or None
        if start is not None and start not in idx:
            problems.append(tr('%s: шага «%s» в маршруте нет') % (where, start))
            continue
        if start in starts:
            problems.append(tr('%s: два периода начинаются с одного шага') % where)
            continue
        starts.add(start)
        cl = p.get('classes')
        if not (isinstance(cl, list) and cl and all(isinstance(c, str) for c in cl) and len(set(cl)) == len(cl)):
            problems.append(tr('%s: у периода нужен хотя бы один класс предметов, без повторов') % where)
            continue
        if any(c not in known for c in cl):
            problems.append(tr('%s: класса предметов «%s» нет в данных игры') % (where, next(c for c in cl if c not in known)))
            continue
        rec = dict([('from', start)] if start else [], classes=list(cl))
        kind = p.get('kind') or None
        if kind is not None:
            if not isinstance(kind, str) or not any(kind in known[c] for c in cl):
                problems.append(tr('%s: у классов периода нет баз рода «%s»') % (where, kind))
                continue
            rec['kind'] = kind
        until = p.get('until') or None
        if until is not None:
            if until not in idx or (start and idx[until] < idx[start]):
                problems.append(tr('%s: срок периода — шаг маршрута не раньше его начала') % where)
                continue
            rec['until'] = until
        out.append(rec)
    if len(problems) > bad:
        return None
    return sorted(out, key=lambda r: idx[r['from']] if r.get('from') else -1)


def check_slots(raw, build, cat, problems, goals=None, steps=None):
    """Проверяет присланные слоты и возвращает записи для файла (при замечаниях — что успело набраться).
    Слот — носитель вещей билда: id, название (name) и что в нём носят по ходу забега — периоды (wear,
    slotwear): с какого шага какие классы предметов и какой род базы. Слот старого вида называл это иначе —
    classes (классы на весь забег) и gear («Ring», «Helmet int_armour»); такая запись по-прежнему проходит.
    Поле, которое у прежней записи слота было таким же, проходит как есть (doneOn и прочее, чего страница
    не правит). goals — цели билда, какими они станут после этой же правки (None — как в файле): слот,
    в котором есть цели, убрать нельзя; период, в котором стоит предмет слота, — тоже. steps — шаги маршрута."""
    if not isinstance(raw, list) or len(raw) > MAX_SLOTS:
        problems.append(tr('слоты: нужен список не длиннее %d') % MAX_SLOTS)
        return []
    old = {s['id']: s for s in build.get('slots') or [] if isinstance(s, dict) and s.get('id')}
    known = class_kinds(cat)
    idx = slotwear.step_index(steps)
    step_name = {s['id']: s.get('name') or s['id'] for s in steps or [] if isinstance(s, dict) and s.get('id')}
    out, ids = [], set()
    for s in raw:
        if not (isinstance(s, dict) and isinstance(s.get('id'), str) and RE_ID.fullmatch(s['id'])):
            problems.append(tr('слот: id — латинские буквы, цифры, дефис'))
            continue
        sid = s['id']
        if sid in ids:
            problems.append(tr('слот «%s»: такой id уже есть') % sid)
            continue
        ids.add(sid)
        was, rec = old.get(sid) or {}, {}
        # название стёрли — слот зовётся прежним: кода слота автор не видел
        where = tr('слот «%s»') % ((s['name'].strip() if isinstance(s.get('name'), str) else '') or was.get('name') or tr('без названия'))
        for key, val in s.items():
            if key == 'id' or (key in was and was[key] == val):
                rec[key] = val
            elif key == 'name':
                if not isinstance(val, str) or len(val.strip()) > MAX_NAME:
                    problems.append(tr('%s: название — текст не длиннее %d знаков') % (where, MAX_NAME))
                elif val.strip():
                    rec[key] = val.strip()
            elif key == 'classes':
                if not (isinstance(val, list) and val and all(isinstance(c, str) for c in val) and len(set(val)) == len(val)):
                    problems.append(tr('%s: классы предметов — список без повторов, хотя бы один класс') % where)
                elif any(c not in known for c in val):
                    problems.append(tr('%s: класса предметов «%s» нет в данных игры') % (where, next(c for c in val if c not in known)))
                else:
                    rec[key] = list(val)
            elif key == 'wear':
                wear = check_wear(val, idx, known, where, problems)
                if wear is not None:
                    rec[key] = wear
            elif key == 'gear':
                if val in (None, ''):
                    continue
                if not isinstance(val, str):
                    problems.append(tr('%s: что носят в слоте — класс предмета и, если нужно, род базы') % where)
                else:
                    rec[key] = val.strip()        # класс и род сверяются ниже: с классами слота
            else:
                problems.append(tr('%s: поле «%s» со страницы не правится') % (where, key))
        if not rec.get('name'):
            problems.append(tr('%s: нужно название') % where)
        if 'classes' not in rec and 'wear' not in rec and not was:
            problems.append(tr('%s: нужен хотя бы один период — что в слоте носят') % where)
        # что носят в слоте: класс — один из классов слота, род — из тех, что у баз класса бывают
        if rec.get('gear') and not (was.get('gear') == rec['gear'] and was.get('classes') == rec.get('classes')):
            cls, kind = gamedata.spec_parts(rec['gear'])
            if cls not in (rec.get('classes') or ()):
                problems.append(tr('%s: в слоте носят «%s», а такого класса у слота нет') % (where, cls))
            elif kind and kind not in known.get(cls, ()):
                problems.append(tr('%s: у класса «%s» нет баз рода «%s»') % (where, cls, kind))
        if rec != was:
            # изменённая и новая запись — в привычном порядке полей; нетронутая остаётся как записана
            rec = dict([(k, rec[k]) for k in SLOT_ORDER if k in rec] + [(k, v) for k, v in rec.items() if k not in SLOT_ORDER])
        out.append(rec)
    # цели слотов: какими они будут после этой правки
    mine = {}
    for g in (build.get('goals') or []) if goals is None else goals:
        if isinstance(g, dict) and isinstance(g.get('slot'), str):
            mine.setdefault(g['slot'], []).append(g)
    title = lambda g: g.get('title') if isinstance(g.get('title'), str) and g['title'].strip() else g.get('id')   # noqa: E731
    for sid, was in old.items():
        if sid not in ids and mine.get(sid):
            problems.append(tr('слот «%s» не убрать: в нём есть цели (%d), первая — «%s»; сначала уберите их') % (
                was.get('name') or sid, len(mine[sid]), title(mine[sid][0])))
    for rec in out:
        # предмет слота стоит в одном из его периодов: период, в котором есть предметы, убрать нельзя
        if slotwear.stated(rec):
            starts = {p.get('from') for p in rec['wear']}
            for g in mine.get(rec['id'], ()):
                line = g.get('use') if g.get('use') in idx else None
                if line not in starts:
                    problems.append(tr('слот «%s»: у предмета «%s» нет периода (%s) — сначала уберите или перенесите его') % (
                        rec.get('name') or rec['id'], title(g), tr('с шага «%s»') % step_name.get(line, line) if line else tr('с самого начала')))
                    break
            continue
        was = old.get(rec['id']) or {}
        if rec.get('classes') == was.get('classes') or not isinstance(rec.get('classes'), list):
            continue
        for g in mine.get(rec['id'], ()):
            cls = gamedata.spec_parts(g.get('gear'))[0]
            if cls and cls not in rec['classes']:
                problems.append(tr('слот «%s»: класс «%s» не убрать — его называет предмет «%s»') % (rec.get('name') or rec['id'], cls, title(g)))
                break
    return out


def _nameless(g, was, goals, slots):
    """Как назвать в отказе цель без названия: стёртое — прежним, а новую — тем, что это и где стоит. Код цели (skill-new) автор нигде
    не видел. goals — присланные цели; slots — {id места: название}."""
    if was.get('title'):
        return tr('цель «%s»') % was['title']
    if g.get('kind') == 'skill':
        return tr('новое умение')
    top = next((x.get('title') for x in goals if isinstance(x, dict) and x.get('id') == g.get('for')), None) if g.get('for') else None
    if isinstance(top, str) and top.strip():
        return tr('новый камень поддержки у «%s»') % top
    if g.get('slot') in slots and not g.get('part'):
        return tr('новый предмет в слоте «%s»') % slots[g['slot']]
    return tr('новая цель')


def check_goals(raw, build, plan, cat, problems, taken=()):
    """Проверяет присланные цели билда и возвращает записи для файла (при замечаниях — что успело
    набраться). Поле, которое у прежней записи цели было таким же, проходит как есть: страница правит
    не всё, что в цели бывает (probe, heard, node…). Остальное — только поля, которые страница
    правит, и только верного вида. Пустая строка и снятая пометка в запись не идут."""
    if not isinstance(raw, list) or len(raw) > MAX_GOALS:
        problems.append(tr('цели: нужен список не длиннее %d') % MAX_GOALS)
        return []
    old = {g['id']: g for g in build.get('goals') or [] if isinstance(g, dict) and g.get('id')}
    taken = set(taken)
    steps = {s['id'] for s in plan.get('steps') or []}
    # цель слота стоит в месте игры (places); в файле прежнего вида — в слоте, который записал автор
    slots = places.named_ids(build)
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    out, ids = [], set()
    for g in raw:
        if not (isinstance(g, dict) and isinstance(g.get('id'), str) and RE_GOAL_ID.fullmatch(g['id'])):
            problems.append(tr('цель: id — латинские буквы, цифры, дефис'))
            continue
        gid = g['id']
        if gid in ids or gid in taken:
            problems.append(tr('цель «%s»: такой id уже есть%s') % (gid, tr(' у цели маршрута') if gid in taken else ''))
            continue
        ids.add(gid)
        was, rec = old.get(gid) or {}, {}
        name = g.get('title').strip() if isinstance(g.get('title'), str) else ''
        said = name or was.get('title') or tr('без названия')
        for key, val in g.items():
            if key == 'id' or (key in was and was[key] == val):
                rec[key] = val
            elif key in GOAL_TEXT:
                if val is None:
                    continue
                text = val.strip() if isinstance(val, str) else None
                if text is None or len(text) > GOAL_TEXT[key]:
                    problems.append(tr('цель «%s»: поле %s — текст не длиннее %d знаков') % (said, key, GOAL_TEXT[key]))
                elif text:
                    rec[key] = text
            elif key in GOAL_STEPS:
                if val in (None, ''):
                    continue
                if val not in steps:
                    problems.append(tr('цель «%s»: шага «%s» в маршруте нет') % (said, val))
                else:
                    rec[key] = val
            elif key in GOAL_FLAGS:
                if val not in (True, False, None):
                    problems.append(tr('цель «%s»: пометка %s — да или нет') % (said, key))
                elif val:
                    rec[key] = True
            elif key in GOAL_INTS:
                lo, hi = GOAL_INTS[key]
                if val in (None, ''):
                    continue
                if not core.is_int(val) or not lo <= val <= hi:
                    problems.append(tr('цель «%s»: поле %s — целое от %d до %d') % (said, key, lo, hi))
                else:
                    rec[key] = val
            elif key == 'min':
                if isinstance(val, bool) or not isinstance(val, (int, float)) or val < 0:
                    problems.append(tr('цель «%s»: «от» — число, меньше которого стата быть не должно') % said)
                else:
                    rec[key] = val
            elif key == 'stat':
                if val not in table:
                    problems.append(tr('цель «%s»: стата «%s» нет в данных игры') % (said, val))
                else:
                    rec[key] = val
            elif key == 'slot':
                if val not in slots:
                    problems.append(tr('цель «%s»: слота «%s» в билде нет') % (said, val))
                else:
                    rec[key] = val
            elif key == 'kind':
                if val not in GOAL_KINDS:
                    problems.append(tr('цель «%s»: такого вида цели у билда нет') % said)
                else:
                    rec[key] = val
            elif key == 'rarity':
                if val in (None, ''):
                    continue
                if val not in core.ITEM_RARITIES:
                    problems.append(tr('цель «%s»: редкость — Normal, Magic или Rare') % said)
                else:
                    rec[key] = val
            elif key == 'icon':
                if val in (None, ''):
                    continue
                if not (isinstance(val, str) and core.RE_ICON_NAME.fullmatch(val)):
                    problems.append(tr('цель «%s»: рисунок назван не так') % said)
                else:
                    rec[key] = val
            elif key == 'fam':
                # монета Просперо: семейство её суффикса — строка, выбранная в списке монет (coins.options); у чего,
                # кроме монеты, его быть не может — сказано ниже, по всей записи
                if val in (None, ''):
                    continue
                if not coins.goal_family(cat, val):
                    problems.append(tr('цель «%s»: монеты с таким названием в данных игры нет — выберите её из списка') % said)
                else:
                    rec[key] = val
            elif key in GOAL_REFS:
                if val in (None, ''):
                    continue
                rec[key] = val            # есть ли такая цель, видно после сбора всего списка
            elif key in GOAL_GONE and val in (None, ''):
                continue
            else:
                problems.append(tr('цель «%s»: поле «%s» со страницы не правится') % (said, key))
        if not rec.get('title'):
            problems.append(tr('%s: нужно название') % _nameless(g, was, raw, slots))
        out.append(rec)
    by_id = {g['id']: g for g in out}
    for g in out:
        name = g.get('title') or tr('без названия')
        for key in GOAL_REFS:
            if g.get(key) and g[key] not in by_id and g[key] not in taken:
                problems.append(tr('цель «%s»: нет цели «%s» (%s)') % (name, (old.get(g[key]) or {}).get('title') or g[key], key))
        if g.get('kind') in ('support', 'gem') and (by_id.get(g.get('for')) or {}).get('kind') != 'skill':
            problems.append(tr('цель «%s»: камень поддержки и уровень камня живут при умении') % name)
        if g.get('kind') == 'gem' and g.get('part') == 'level' and g['id'] not in old:
            # ступень уровня камня носит тот же id, что программа даёт ей сама: отметки ступени не теряются
            tail = g['for'][6:] if str(g.get('for')).startswith('skill-') else g.get('for')
            if not str(g.get('title')).isdigit() or g['id'] != 'gem%s-%s' % (g['title'], tail):
                problems.append(tr('цель «%s»: уровень камня — число, а id ступени — gem<уровень>-<умение>') % name)
        if g.get('stat') and not (g.get('slot') and g.get('part') and 'min' in g):
            problems.append(tr('цель «%s»: цели по стату нужны слот, стат и число «от»') % name)
        if g.get('rarity') and not (g.get('slot') and not g.get('part')):
            problems.append(tr('цель «%s»: редкость бывает только у предмета слота') % name)
        if g.get('fam') and not coins.is_goal(g):
            problems.append(tr('цель «%s»: суффикс монеты бывает только у монеты') % name)
    # предмет и стат слота стоят в одном из периодов слота (use = шаг начала периода)
    wears = {s['id']: {p.get('from') for p in s['wear'] if isinstance(p, dict)}
             for s in build.get('slots') or [] if isinstance(s, dict) and slotwear.stated(s)}
    step_name = {s['id']: s.get('name') or s['id'] for s in plan.get('steps') or []}
    for g in out:
        if g.get('slot') in wears and (g.get('use') or None) not in wears[g['slot']]:
            problems.append(tr('цель «%s»: у слота нет периода %s') % (
                g.get('title') or tr('без названия'), tr('с шага «%s»') % step_name.get(g['use'], g['use']) if g.get('use') else tr('с самого начала')))
    return out


def check_stages(raw, plan, cat, problems, slot_ids=None):
    """Проверяет присланный раздел этапов. Возвращает {'stages': записи для файла} — или пусто, если
    есть замечания (они дописываются в problems). У прежнего этапа (с тем же id) сохраняются поля,
    которых страница не правит; у его стата — прочие поля записи (cap). Этап — с чистого листа (buildstage):
    записано ровно то, что прислано; список статов — группами {order, sum, tie}, свои списки слотов (slotStats) —
    только у слотов slot_ids (None — у слотов плана)."""
    found = []
    if slot_ids is None:
        slot_ids = [s['id'] for s in plan.get('slots') or []]
    rows = _stages(raw, plan, cat, found, slot_ids)
    problems.extend(found)
    return {} if found else {'stages': rows}


def _stat_groups(raw, was, name, where, table, problems):
    """Список статов этапа или свой список слота — для файла: {order, sum, tie}, запись — id стата (у прежней записи
    с прочими полями, cap, они остаются: was — {стат: запись}). Стат — из таблицы статов, один раз на весь список."""
    if not isinstance(raw, dict) or any(g not in buildstage.GROUPS for g in raw) or any(
            not isinstance(raw.get(g, []), list) for g in buildstage.GROUPS):
        problems.append(tr('этап «%s»: список статов прислан не так — обновите страницу') % name)
        return None
    if sum(len(raw.get(g) or []) for g in buildstage.GROUPS) > MAX_STATS:
        problems.append(tr('этап «%s»: статы — список не длиннее %d') % (name, MAX_STATS))
        return None
    out, seen = {}, set()
    for g in buildstage.GROUPS:
        out[g] = []
        for x in raw.get(g) or []:
            x = x.get('id') if isinstance(x, dict) else x
            if x not in table:
                problems.append(tr('этап «%s»: стата «%s» нет в данных игры') % (name, x))
            elif x in seen:
                problems.append(tr('этап «%s»: стат «%s» записан дважды') % (name, x) if not where
                                else tr('этап «%s», свой список слота «%s»: стат «%s» записан дважды') % (name, where, x))
            else:
                seen.add(x)
                # запись стата — просто id; у прежней записи с прочими полями (cap) они остаются
                extra = {k: v for k, v in (was.get(x) or {}).items() if k != 'id'}
                out[g].append(dict({'id': x}, **extra) if extra else x)
    return out


def _stages(raw, plan, cat, problems, slot_ids):
    if not isinstance(raw, list):
        problems.append(tr('этапы: нужен список'))
        return []
    if not raw:
        problems.append(tr('нужен хотя бы один этап — тот, что действует с самого начала'))
        return []
    if len(raw) > MAX_STAGES:
        problems.append(tr('этапов больше %d') % MAX_STAGES)
        return []
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    old = {st['id']: st for st in plan.get('stages') or []}
    known = {k['id'] for k in kinds(cat)}
    attrs_all = herostats.attributes(cat)
    order = {s['id']: i for i, s in enumerate(plan.get('steps') or [])}
    have = {key: {ph['id'] for ph in (plan.get(key) or {}).get('phases') or []} for key in TREES}
    rows, ids, starts = [], set(), set()
    for st in raw:
        if not (isinstance(st, dict) and isinstance(st.get('id'), str) and RE_ID.fullmatch(st['id'])):
            problems.append(tr('этап: id — латинские буквы, цифры, дефис'))
            continue
        sid = st['id']
        name = st.get('name').strip() if isinstance(st.get('name'), str) else ''
        start = st.get('from') or None
        if sid in ids:
            problems.append(tr('этап «%s» прислан дважды') % sid)
            continue
        if not name or len(name) > MAX_NAME:
            where = tr('этап «%s»') % (name or (old.get(sid) or {}).get('name') or tr('без названия'))
            problems.append(tr('%s: нужно название не длиннее %d знаков') % (where, MAX_NAME))
            continue
        if start is not None and start not in order:
            problems.append(tr('этап «%s»: шага «%s» в маршруте нет') % (name, start))
            continue
        if start in starts:
            problems.append(tr('этап «%s»: с шага «%s» уже начинается другой этап') % (name, start) if start
                            else tr('с самого начала действует только один этап — остальным нужен шаг начала'))
            continue
        ids.add(sid)
        starts.add(start)
        rec = {'id': sid}
        if start is not None:
            rec['from'] = start
        rec['name'] = name
        for key, what in (('tree', tr('дерева')), ('atlas', tr('атласа')), ('ascendancy', tr('восхождения'))):
            if st.get(key) is not None:
                if st[key] not in have[key]:
                    problems.append(tr('этап «%s»: версии %s «%s» в билде нет') % (name, what, st[key]))
                else:
                    rec[key] = st[key]
        if st.get('kind') is not None:
            if st['kind'] not in known:
                problems.append(tr('этап «%s»: такой базы защиты в данных игры нет') % name)
            else:
                rec['kind'] = st['kind']
        if st.get('attrs') is not None:
            if not isinstance(st['attrs'], list) or any(a not in attrs_all for a in st['attrs']):
                problems.append(tr('этап «%s»: атрибуты — только те, что есть в игре') % name)
            else:
                # в порядке каталога; пустой список — «никаких», это тоже выбор этапа
                rec['attrs'] = [a for a in attrs_all if a in st['attrs']]
        # атрибуты — всегда списком: пустой — никаких (выбор этапа)
        rec.setdefault('attrs', [])
        # список статов — всегда, группами; пустой — на этапе предметы не сравниваются (замечание проверки билда)
        was = {x['id']: x for x in buildstage.flat((old.get(sid) or {}).get('stats'))}
        stats = _stat_groups(st.get('stats') if st.get('stats') is not None else {}, was, name, '', table, problems)
        if stats is not None:
            rec['stats'] = stats
        own = st.get('slotStats') if st.get('slotStats') is not None else {}
        if not isinstance(own, dict):
            problems.append(tr('этап «%s»: свои списки слотов присланы не так — обновите страницу') % name)
        else:
            mine = {}
            for slot, lst in own.items():
                # слот самоцветов (jewels.ID) автор не заводит — в slots его нет, свой список у него есть
                if slot not in slot_ids and slot != jewels.ID:
                    problems.append(tr('этап «%s»: свой список статов — у слота, которого в билде нет') % name)
                    continue
                was_own = {x['id']: x for x in buildstage.flat(((old.get(sid) or {}).get('slotStats') or {}).get(slot))}
                got = _stat_groups(lst, was_own, name, slot, table, problems)
                if got is not None:
                    mine[slot] = got
            if mine:
                # в порядке слотов билда, самоцветы — последними
                rec['slotStats'] = {s: mine[s] for s in list(slot_ids) + [jewels.ID] if s in mine}
        rec.update({k: v for k, v in (old.get(sid) or {}).items() if k not in STAGE_KEYS})
        rows.append(rec)
    if not problems and None not in starts:
        problems.append(tr('нет этапа, который действует с самого начала'))
    if problems:
        return []
    rows.sort(key=lambda r: -1 if r.get('from') is None else order[r['from']])
    return rows


def _dumps(x):
    return json.dumps(x, ensure_ascii=False)


def render(key, items):
    """Текст раздела-списка в том виде, в каком он лежит в файле билда: запись — одна строка."""
    if not items:
        return ['  %s: []' % _dumps(key)]
    return (['  %s: [' % _dumps(key)] +
            ['    %s%s' % (_dumps(x), ',' if i < len(items) - 1 else '') for i, x in enumerate(items)] + ['  ]'])


def splice(text, key, items):
    """Текст файла билда с новым разделом-списком key. Всё остальное остаётся как было — иначе
    ValueError. Раздела ещё нет — он встаёт перед разделом дерева, а если нет и его, то последним."""
    eol = '\r\n' if '\r\n' in text else '\n'
    lines = text.split(eol)
    head = '  %s: [' % _dumps(key)
    starts = [i for i, ln in enumerate(lines) if ln.startswith(head)]
    before = json.loads(text)
    if len(starts) > 1 or (not starts and key in before) or (starts and key not in before):
        raise ValueError(tr('раздел «%s» записан непривычно — править его со страницы нельзя') % key)
    new = render(key, items)
    if starts:
        s = starts[0]
        # раздел в одну строку («"stages": []») кончается там же, где начался
        e = s if lines[s].rstrip(',').endswith(']') else next(
            (i for i in range(s + 1, len(lines)) if lines[i] in ('  ],', '  ]')), None)
        if e is None:
            raise ValueError(tr('у раздела «%s» не найден конец') % key)
        if lines[e].endswith(','):
            new[-1] += ','
        out = eol.join(lines[:s] + new + lines[e + 1:])
    else:
        tree = [i for i, ln in enumerate(lines) if ln == '  "tree": {']
        if len(tree) == 1:
            new[-1] += ','
            out = eol.join(lines[:tree[0]] + new + lines[tree[0]:])
        else:
            ends = [i for i, ln in enumerate(lines) if ln == '}']
            e = (ends[-1] if ends else 0) - 1
            while e >= 0 and not lines[e].strip():
                e -= 1
            if not ends or e < 0:
                raise ValueError(tr('файл билда записан непривычно — добавить в него раздел «%s» нельзя') % key)
            lines[e] += ','
            out = eol.join(lines[:e + 1] + new + lines[e + 1:])
    after = json.loads(out)
    rest = lambda d: {k: v for k, v in d.items() if k != key}   # noqa: E731
    order = list(before) == list(after) if key in before else [k for k in after if k != key] == list(before)
    if after.get(key) != items or rest(before) != rest(after) or not order:
        raise ValueError(tr('после правки изменилось бы что-то ещё — файл не тронут'))
    return out


def _value_at(text, key):
    """Где в тексте файла лежит значение раздела верхнего уровня key: (начало, конец) — как бы его ни записали, в одну строку или в
    несколько. None — такого раздела нет. text — верный JSON, наверху — объект."""
    skip, read = re.compile(r'[\s,:]*').match, json.JSONDecoder().raw_decode
    at, found = skip(text, text.index('{') + 1).end(), None
    while text[at] != '}':
        name, at = read(text, at)
        start = skip(text, at).end()
        _value, end = read(text, start)
        if name == key:
            found = (start, end)            # раздел записан дважды — действует последний, как у json.loads
        at = skip(text, end).end()
    return found


def splice_value(text, key, value):
    """Текст файла билда с новым значением раздела (название билда, герой) — одной строкой, в сколько бы строк ни было записано прежнее.
    Раздела ещё нет — он встаёт перед слотами. Всё остальное остаётся как было — иначе ValueError."""
    before = json.loads(text)
    spot = _value_at(text, key)
    if spot:
        out = text if before[key] == value else text[:spot[0]] + _dumps(value) + text[spot[1]:]
    else:
        eol = '\r\n' if '\r\n' in text else '\n'
        lines = text.split(eol)
        slots = [i for i, ln in enumerate(lines) if ln.startswith('  "slots": [')]
        if len(slots) != 1:
            raise ValueError(tr('файл билда записан непривычно — добавить в него раздел «%s» нельзя') % key)
        lines.insert(slots[0], '  %s: %s,' % (_dumps(key), _dumps(value)))
        out = eol.join(lines)
    after = json.loads(out)
    rest = lambda d: {k: v for k, v in d.items() if k != key}   # noqa: E731
    order = list(before) == list(after) if key in before else [k for k in after if k != key] == list(before)
    if after.get(key) != value or rest(before) != rest(after) or not order:
        raise ValueError(tr('после правки изменилось бы что-то ещё — файл не тронут'))
    return out


def _goal_chunks(lines, s, e):
    """Записи раздела целей как они лежат в файле: {id: (строки записи без запятой в конце, запись)}.
    Запись начинается строкой «    {"id": …» и может занимать несколько строк (probe — на своей)."""
    chunks, cur = [], None
    for ln in lines[s + 1:e]:
        if ln.startswith('    {'):
            cur = [ln]
            chunks.append(cur)
        elif cur is not None and ln.strip():
            cur.append(ln)
        elif ln.strip():
            raise ValueError(tr('раздел «goals» записан непривычно — править его со страницы нельзя'))
    out = {}
    for ch in chunks:
        ch[-1] = ch[-1][:-1] if ch[-1].endswith(',') else ch[-1]
        rec = json.loads('\n'.join(ch))
        out[rec.get('id')] = (ch, rec)
    return out


def splice_goals(text, goals):
    """Текст файла билда с новым разделом целей. Запись цели, которая не изменилась (те же поля в том же
    порядке), остаётся в файле знак в знак — как была написана; изменённая и новая пишутся одной строкой.
    Всё остальное остаётся как было — иначе ValueError."""
    eol = '\r\n' if '\r\n' in text else '\n'
    lines = text.split(eol)
    starts = [i for i, ln in enumerate(lines) if ln == '  "goals": [']
    before = json.loads(text)
    if len(starts) != 1 or 'goals' not in before:
        raise ValueError(tr('раздел «goals» записан непривычно — править его со страницы нельзя'))
    s = starts[0]
    e = next((i for i in range(s + 1, len(lines)) if lines[i] in ('  ],', '  ]')), None)
    if e is None:
        raise ValueError(tr('у раздела «goals» не найден конец'))
    old = _goal_chunks(lines, s, e)
    body = []
    for n, g in enumerate(goals):
        was = old.get(g['id'])
        ch = list(was[0]) if was and was[1] == g and list(was[1]) == list(g) else ['    ' + _dumps(g)]
        if n < len(goals) - 1:
            ch[-1] += ','
        body += ch
    out = eol.join(lines[:s + 1] + body + lines[e:])
    after = json.loads(out)
    rest = lambda d: {k: v for k, v in d.items() if k != 'goals'}   # noqa: E731
    same_order = [list(g) for g in after.get('goals') or []] == [list(g) for g in goals]
    if after.get('goals') != goals or not same_order or rest(before) != rest(after) or list(before) != list(after):
        raise ValueError(tr('после правки изменилось бы что-то ещё — файл не тронут'))
    return out


def render_sections(text, sections):
    """Текст файла билда с новыми разделами ({раздел: записи}). Не сошлось хоть в одном — ValueError."""
    out = text
    for key in ('title', 'hero'):
        if key in sections:
            out = splice_value(out, key, sections[key])
    if 'statDefs' in sections:
        out = splice(out, 'statDefs', sections['statDefs'])
    if 'slots' in sections:
        out = splice(out, 'slots', sections['slots'])
    if 'stages' in sections:
        out = splice(out, 'stages', sections['stages'])
    if 'goals' in sections:
        out = splice_goals(out, sections['goals'])
    return out


def read_text(path):
    """Текст файла плана и была ли в начале метка порядка байтов: (текст, метка)."""
    raw = Path(path).read_bytes()
    return raw.decode('utf-8-sig'), raw.startswith(b'\xef\xbb\xbf')


def write_text(path, text, bom=False, backup_dir=None, tag='build', now=None):
    """Записывает файл плана целиком. Прежний файл перед этим копируется в backup_dir под именем
    <файл>.<tag>-<время>; копий одного вида хранится KEEP_BACKUPS."""
    path = Path(path)
    if backup_dir:
        backup_dir = Path(backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime('%Y%m%d-%H%M%S', time.localtime(now))
        shutil.copy2(path, backup_dir / ('%s.%s-%s%s' % (path.stem, tag, stamp, path.suffix)))
        old = sorted(backup_dir.glob('%s.%s-*%s' % (path.stem, tag, path.suffix)))
        for extra in old[:-KEEP_BACKUPS]:
            try:
                extra.unlink()
            except OSError:
                pass
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_bytes((b'\xef\xbb\xbf' if bom else b'') + text.encode('utf-8'))
    os.replace(tmp, path)


def save(path, sections, backup_dir=None, now=None):
    """Записывает разделы ({раздел: записи}) в файл билда. Прежний файл перед этим копируется
    в backup_dir. Не сошлось хоть в одном разделе — файл не тронут."""
    text, bom = read_text(path)
    out = render_sections(text, sections)
    write_text(path, out, bom, backup_dir, 'build', now)
    return out
