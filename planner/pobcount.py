# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Урон героя счётом Path of Building — сторона программы: кто его запускает, каким показывает ему героя и какое одно число
берёт из его ответа.

Сам счёт — чужая свободная программа в своём процессе (pobhost.py). Здесь:
  * describe — герой словами программы: уровень, класс, узлы, надетое английскими строками игры, умения ключами камней. Язык
    клиента любой: строки переводит каталог (itemcopy.lines_on), имена счёта — его дело (pobhost.Names);
  * Model — какие умения героя дают его урон и как из их чисел выходит одно. Одно умение — удары и урон со временем лучшего;
    связка умений — по правилу из данных (knowledge/damage-rules.json): ключ — умение игры, правило — вид механики;
  * Count — «сколько урона с такими вещами и такими строками» для сравнения вещей (geardmg.Meter): вещь целиком (damage) и
    таблица цен свойств (Prices) — «Крафту», который перебирает вещи сотнями;
  * Keeper — свой поток: открывает героя, пока игрок занят другим, и держит последних;
  * Link — процесс: запуск, вопросы, предел ожидания, конец вместе с программой.

Нет файлов счёта, он не запустился, упал или героя не понял — Count нет, и программа отвечает как без него."""
import collections
import contextlib
import copy
import hashlib
import itertools
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import affinity
import basepick
import datafile
import gamedata
import herodamage
import heroinput
import heromodel
import i18n
import itemcopy
import itemstats
import jewelradius
import weapondmg

HERE = Path(__file__).resolve().parent
HOME = 'pob'                    # папка счёта рядом с программой: архив и две его библиотеки
CORE = 'core.zip'
SUMS = 'core.sha256'            # чья сумма у архива и библиотек: другие файлы не запускаются
ARG = '--damage-count'          # так программа запускает сама себя счётом (desktop.py)
START, ANSWER = 40.0, 6.0       # секунд ждать запуск и один ответ; дольше — процесс завис
EACH = 0.3                      # и ещё на каждый вариант вопроса: на медленной машине он идёт в разы дольше обычных 15–20 мс
OPEN = 20.0                     # и открытие героя
TRIES = 3                       # сколько раз поднимать упавший счёт за один запуск программы
PAUSE = 5                       # секунд перед новой попыткой — самое большее: первая через секунду, каждая следующая позже на одну
WAIT = 20.0                     # секунд окно ждёт счёт нового героя: дольше — отвечает без него, одной выживаемостью (было 8: на занятой машине счёт
                                # не успевал, и совет окна противоречил ответу со счётом — случай автора 30.12.2026)
KEPT = 4                        # сколько последних героев помнить: игрок возвращает снятую вещь, «Крафт» досчитывает прежнего
MEMORY = 20000                  # ответов в памяти одного героя
ROOM = 5                        # на сколько уровней выше героя бывают предметы, которые он находит
GROUP = 32                      # сколько строк проверять разом: меняют ли они урон
PIECE, MOST = 4, 64             # вариантов в одном вопросе: в фоновом (дольше он очередь не держит) и в срочном
SAME = 1e-9                     # урон другой, когда разница больше такой доли
LOOK = 3                        # сколько лучших умений и связок героя пробовать с проколами и засадой
SINGLE = 4                      # сколько атак героя мерить порознь: показывают три, а у цели с сопротивлениями порядок бывает другой
LITTLE = 0.01                   # чей урон меньше такой доли всего урона героя, того не считать: ответа он не меняет, а время берёт

# числа умения, которые нужны правилам и сумме: имена Path of Building и свои (pobhost: harvest)
FIELDS = ('TotalDPS', 'AverageDamage', 'Speed', 'TotalDotDPS', 'ImpaleDPS', 'CullMultiplier', 'PoisonDPS', 'PoisonDuration', 'BleedDPS',
          'HitChance', 'CastRate', 'Cooldown', 'ProjectileCount', 'PhysicalStoredCombinedAvg', 'ChaosStoredCombinedAvg',
          'taken:Physical', 'taken:Chaos', 'is:DualWielding', 'INC:ImpaleMagnitude', 'BASE:ImpaleExtract', 'BASE:ImpaleMaximum',
          'beside:Cooldown')
STATE = 'Runbook: %s %g'         # состояние боя, которое правило задаёт своей цели (pobhost.OWN)
STATS = ('Life', 'EnergyShield', 'Mana', 'Spirit', 'Str', 'Dex', 'Int')
FIXED = ('implicit', 'rune', 'enchant')         # строки базы, рун и зачарований: у счёта они отдельно от аффиксов
RESISTS = {'fire': 'enemyFireResist', 'cold': 'enemyColdResist', 'lightning': 'enemyLightningResist', 'chaos': 'enemyChaosResist',
           'physical': 'enemyPhysicalReduction'}
RE_ROLL = re.compile(r'(?<=\d)\(-?[\d.,]+[-–]-?[\d.,]+\)')     # пределы броска «45(40-50)»
# Урон, который приспешники получают, а не наносят: «Minions take 10% of Physical Damage as Lightning Damage» («Руна лидерства» в броне) Path of
# Building читает прибавкой их урону — сапоги с ней «давали» +5%. Такая строка до счёта не доходит
RE_TAKEN = re.compile(r'(?:Minions|Companions|Allies in your Presence) take \d')
ATTRS = {'str': 'strength', 'dex': 'dexterity', 'int': 'intelligence'}
MUTE = 'minions_deal_no_damage'     # свойство камня поддержки: приспешникам умения бить нельзя («Мозг Изувера», Brutus' Brain)
CASTERS = ('spell', 'command')      # чем бьёт сам герой (deals), который возьмёт чары нового оружия (Model.casts)
TOLD = 0.1                      # от какой доли урона героя назвать словами чары, которые в него не вошли (Count.without)
NEAR = 0.5                      # и второе своё умение: от какой доли урона главного с другим предметом оно может стать сильнее
# защита героя тем же вопросом (Count.raised): у счёта она рядом с числами любого его умения
GUARD = ('Life', 'EnergyShield', 'Evasion', 'Armour', 'Ward', 'BlockChance', 'FireResistTotal', 'ColdResistTotal', 'LightningResistTotal', 'ChaosResistTotal')


# --- герой словами программы ---------------------------------------------------------------------------------------------

class Speech:
    """Предметы и свойства английскими строками игры: предмет игрока — раз на строку (на языке lang у семейства fam)."""

    def __init__(self, cat):
        self.cat, self._line, self._said, self._keys, self._tops, self._node, self._on = cat, {}, {}, None, {}, {}, {}
        self._radius = {size: word for word, size in itemcopy.BUILTIN['en']['radii'].items()}
        self._gems = self._spells = None

    def _gives_node(self, lang, text):
        """Строка «Активирует <узел>» (зачарование амулета): узел — у самого героя (describe: anoint), предмет его не меняет —
        на новом игрок зачарует тот же."""
        if lang not in self._node:
            line = (((self.cat.get('lang') or {}).get(lang or 'en') or {}).get('anoint') or {}).get('line') or ''
            self._node[lang] = line.partition('{0}')[::2] if '{0}' in line else None
        ends = self._node[lang]
        return bool(ends and any(ends) and text.startswith(ends[0]) and text.endswith(ends[1]))

    def keys(self):
        """{свойство игры: ключ его строки}: строка аффикса, а на аффиксах его нет — любая строка игры; из нескольких — короче."""
        if self._keys is None:
            self._keys = {}
            for rows in (gamedata.affix_lines(self.cat),
                         ((self.cat.get('lang') or {}).get('en') or {}).get('stats') or ()):
                mine = {}
                for key in rows:
                    for code in key.split() if key.count(' ') < 2 else ():
                        old = mine.get(code)
                        if old is None or (len(key), key) < (len(old), old):
                            mine[code] = key
                for code, key in mine.items():
                    self._keys.setdefault(code, key)
        return self._keys

    def group(self, sums):
        """Свойства {код: число} строками: {ключ строки: числа по порядку её кодов}. У строки из двух свойств («от # до #»)
        недостающее — то же число. Свойства, чьей строки игра не знает, — нет."""
        keys, out = self.keys(), {}
        for code, v in sums.items():
            key = keys.get(code)
            if key is not None and key not in out:
                out[key] = tuple(sums.get(c, v) for c in key.split())
        return {key: nums for key, nums in out.items() if any(nums)}

    def say(self, key, nums):
        """Строка игры key с числами nums по-английски — списком строк; игра её так не пишет — пусто."""
        if (key, nums) not in self._said:
            if len(self._said) > MEMORY:
                self._said.clear()
            got = itemstats.write_line(self.cat, key, nums, 'en')
            self._said[(key, nums)] = tuple(got[0].split('\n')) if got else ()
        return self._said[(key, nums)]

    def gifts(self, events, given=None):
        """Награды кампании строками по-английски: из лога (events: у награды — её свойства и строка с числом) и те, что закрыл
        не лог (given: стат -> число)."""
        out, table = [], ((self.cat.get('stats') or {}).get('stats') or {})
        asked = [([c for c in e.get('keys') or () if not c.startswith('local_')], heromodel.RE_NUM.search(e.get('text') or ''))
                 for e in events or () if e.get('type') == 'reward']
        for codes, v in [(codes, m.group(0)) for codes, m in asked if m] + [
                ((table.get(sid) or {}).get('ids') or (), n) for sid, n in sorted((given or {}).items())]:
            said = self.group({c: float(str(v).replace(',', '.')) for c in codes})
            # у одной награды бывает два кода одной строки («к духу» — своему и с предметов)
            out += next((self.say(key, nums) for key, nums in said.items()), ())
        return out

    def tops(self, level, cls=None):
        """{ключ строки: её наибольшие числа среди аффиксов вещей, кроме оружия (cls — оружия этого класса), на предмете уровня level}: чем
        пробовать, меняет ли она урон, и чем мерить её цену. Свойство выше уровня — своей младшей ступенью."""
        got = self._tops.get((level, cls))
        if got is None:
            got = self._tops[(level, cls)] = {}
            tags = {tuple(sorted(b.get('tags') or ())) for b in (self.cat.get('bases') or {}).values()
                    if (b.get('class') == cls if cls else {'onehand', 'twohand'}.isdisjoint(b.get('tags') or ()))}
            for fam in (self.cat.get('mods') or {}).values():
                codes = [c for c in fam.get('stats') or () if not c.startswith('local_')]
                mods = sorted(fam.get('mods') or (), key=lambda m: m.get('level') or 0) if codes else ()
                if not mods or not any(gamedata.fits(m, t) for m in mods for t in tags):
                    continue
                mods = [m for m in mods if (m.get('level') or 0) <= level] or mods[:1]
                best = {c: max((m['vals'][j][1] or 0 for m in mods if j < len(m['vals'])), default=0)
                        for j, c in enumerate(fam['stats'])}
                for key, nums in self.group({c: best[c] for c in codes}).items():
                    got[key] = tuple(map(max, got.get(key, nums), nums))
        return got

    def on(self, tags):
        """Ключи строк аффиксов, какие бывают на базе с метками tags."""
        got = self._on.get(tags)
        if got is None:
            codes = {c: 1 for fam in (self.cat.get('mods') or {}).values() if any(gamedata.fits(m, tags) for m in fam.get('mods') or ())
                     for c in fam.get('stats') or () if not c.startswith('local_')}
            got = self._on[tags] = frozenset(self.group(codes))
        return got

    def arms(self, cls, level):
        """Какие из собственных чисел оружия (weapondmg.numbers) меняют аффиксы класса cls: {число: наибольшая прибавка на предмете уровня
        level}."""
        got = self._on.get((cls, level))
        if got is None:
            got = self._on[(cls, level)] = {}
            tags = {tuple(sorted(b.get('tags') or ())) for b in (self.cat.get('bases') or {}).values() if b.get('class') == cls}
            for fam in (self.cat.get('mods') or {}).values():
                codes = [(j, c) for j, c in enumerate(fam.get('stats') or ()) if c.startswith('local_')]
                mods = [m for m in fam.get('mods') or () if any(gamedata.fits(m, t) for t in tags)] if codes else ()
                for m in mods and ([m for m in mods if (m.get('level') or 0) <= level] or mods[:1]):
                    for j, c in codes:
                        got[weapondmg.number_of(c)] = max(got.get(weapondmg.number_of(c), 0), m['vals'][j][1] or 0)
        return got

    def lines(self, item):
        """[(вид строки, текст копии, строки по-английски)] предмета."""
        out, say = [], None
        for m in item.get('mods') or ():
            for text in m.get('lines') or ():
                if m.get('kind') == 'enchant' and self._gives_node(item.get('lang'), text):
                    continue
                sign = (item.get('lang'), m.get('fam'), text)
                got = self._line.get(sign)
                if got is None:
                    say = say or itemcopy.lines_on(self.cat, item, 'en')
                    got = '\n'.join(x for x in RE_ROLL.sub('', str(say(text) or text)).split('\n') if not RE_TAKEN.match(x))
                    if len(self._line) > 20000:
                        self._line.clear()
                    self._line[sign] = got
                out.append((m.get('kind'), text, got.split('\n') if got else []))
        return out

    def number(self, base):
        """{id: номер базы} — когда её названием игра зовёт и другую («Runeforged Shortsword» — два меча с разным уроном)."""
        return {'id': rid for rid in basepick.tag(self.cat, base).values()}

    def skill(self, name):
        """Id умения у игры, которое даёт предмет, по его названию — списком; умения такого нет — пусто."""
        if self._gems is None:
            self._gems = heroinput.gem_index(self.cat.get('gems'))
        key = heroinput.gem_key(self._gems, name, prefer='WeaponSkill') or heroinput.gem_key(self._gems, name)
        return ((self.cat.get('gems') or {}).get(key) or {}).get('skills', ())[:1]

    def gives(self, item):
        """Умения, что даёт предмет: [[id умения у игры, уровень]]. Без уровня — обычный удар оружия или щита: его счёт знает по базе."""
        return [[sid, level] for name, level in gamedata.grants_now(self.cat, item) for sid in self.skill(name)]

    def casts(self, gives):
        """Из умений, что даёт предмет (gives), — чары, которые герой применяет сам."""
        if self._spells is None:
            self._spells = {sid for g in (self.cat.get('gems') or {}).values()
                            if 'spell' in (g.get('tags') or ()) and {'persistent', 'trigger'}.isdisjoint(g['tags']) for sid in g.get('skills') or ()}
        return [x for x in gives if x[0] in self._spells]

    def staff(self, base, gives):
        """Белое оружие базы base словами счёта — с чарами gives, которые оно даёт."""
        return Made(rarity='normal', name=None, base=base['name'], ilvl=1, fixed=[], lines=[], **self.number(base),
                    **({'gives': gives} if gives else {}))

    def caster(self, item):
        """Предмет без своих строк, но с умениями, которые он даёт (staff): у оружия — со всеми (чары посоха, скелеты и ауры скипетра), у остального —
        с одними чарами; таких не даёт — None."""
        gives = self.gives(item) if item and not isinstance(item, Made) else ()
        base = basepick.of_item(self.cat, item) if gives else None
        if base and {'onehand', 'twohand'}.isdisjoint(base.get('tags') or ()):
            gives = self.casts(gives)
        return self.staff(base, gives) if base and gives else None

    def item(self, item):
        """Предмет для счёта (pobhost.item_text)."""
        props = (itemstats.passport(self.cat, item) or {})
        rows = [(kind, one) for kind, _text, said in self.lines(item) for one in said]
        out = {'rarity': item.get('rarity'), 'base': item.get('base_en') or item.get('base'), 'ilvl': item.get('ilvl'),
               'fixed': [[kind, text] for kind, text in rows if kind in FIXED],
               'lines': [text for kind, text in rows if kind not in FIXED], **self.number(basepick.of_item(self.cat, item))}
        gives = self.gives(item)
        if gives:
            out['gives'] = gives
        if item.get('rarity') == 'unique':          # часть уникальных предметов счёт узнаёт по имени («Kalandra's Touch»)
            known = gamedata.find_unique(self.cat, item.get('lang') or 'en', item.get('name'), item.get('base_en'))
            out['name'] = known[0] if known else None
        # метки свойств: по ним счёт открывает бонусы родства («Наказ Бледного владыки»)
        kin = sorted(affinity.tags(self.cat, item))
        if kin:
            out['tags'] = kin
        # качество от катализатора — доля свойств одного вида: числа строк его уже несут
        if 'quality' not in (props.get('kinds') or {}) and (props.get('props') or {}).get('quality'):
            out['quality'] = props['props']['quality']
        # строки «Радиус: …» на копии нет — наименьший, как у остального счёта (jewelradius.reach): без радиуса узлы вокруг не дали бы ничего
        size = item.get('radius') or ('small' if jewelradius.lost(item) else None)
        if size in self._radius:
            out['radius'] = self._radius[size]
        return out


def describe(cat, hin, worn, hero, attrs=None, anoint=(), lines=(), config=None, speech=None, main=None, inner=None):
    """Герой для счёта. hin — вход счёта урона (heroinput.hero_input: узлы и умения с уровнями), worn — надетое, hero —
    {class, ascendancy — id данных дерева}, attrs — {узел «Характеристика»: атрибут}, anoint — узлы с надетых предметов, lines — ещё
    строки героя по-английски (Speech.gifts), config — условия счёта, main — камень умения, без которого урона героя не посчитать,
    inner — {цель умения: {камень умения в его гнезде: уровень}} (мета-умения). Зверь и призрак идут вместе со своими числами из таблиц
    игры (bound): у счёта есть не каждый, кого можно связать. Приказ — с умением приспешника, которое он вызывает (call), и временем, что
    берёт у героя (time). Класса нет — None."""
    if not (hero or {}).get('class'):
        return None
    speech = speech or Speech(cat)
    gems, rows = cat.get('gems') or {}, hin.get('rows')
    extra, skills = set(anoint or ()), list(hin.get('skills') or ())
    known = herodamage.load_cat(cat) or {}
    calls = herodamage.calls(known, gems, [s['gem'] for s in skills]) if known else {}

    def bound(s):
        """Числа игры о монстре, которого связал камень s: спутником бывает только зверь, призраком — и зверь."""
        name, beast = s['monster'], (known.get('beasts') or {}).get(s['monster'])
        return beast if 'companion' in ((gems.get(s['gem']) or {}).get('tags') or ()) else (known.get('spectres') or {}).get(name) or beast

    return {
        'level': hin.get('heroLevel') or 1, 'class': hero['class'], 'ascendancy': hero.get('ascendancy') or '',
        'nodes': [n for n in hin.get('nodes') or () if n not in extra], 'anoint': sorted(extra),
        'attrs': {n: ATTRS[a] for n, a in sorted((attrs or {}).items()) if a in ATTRS},
        # только то, что работает у героя: чего прежний счёт не читает (закрытые места, флаконы, обереги), того нет и здесь
        'items': {key: speech.item(e['item']) for key, e in sorted((worn or {}).items())
                  if (e or {}).get('item') and (rows is None or key in rows)},
        'skills': [{'gem': s['gem'], 'ids': list((gems.get(s['gem']) or {}).get('skills') or ()),
                    'level': (s.get('levels') or {}).get('own') or (s.get('levels') or {}).get('plan') or s.get('level') or 1,
                    **({'monster': s['monster'], 'bound': bound(s)} if 'monster' in s else {}),
                    **(dict(zip(('call', 'time'), calls[s['gem']])) if s['gem'] in calls else {}),
                    'supports': [{'gem': k, 'ids': list((gems.get(k) or {}).get('skills') or ()),
                                  'level': ((inner or {}).get(s.get('goal')) or {}).get(k) or 1} for k in s.get('supports') or ()],
                    'count': s.get('count') or 1, 'own': s.get('how') == 'gem'} for s in skills],
        'main': next((n for n, s in enumerate(skills) if s['gem'] == main and s.get('how') == 'gem'), None),
        'lines': list(lines or ()), 'config': dict(config or {}), 'gear': dict(hin.get('gear') or {})}


def inner_gems(cat, view, plan, levels):
    """Камни умений в гнёздах мета-умений героя (view — «Игра»): {цель умения: {камень: уровень}}. Уровень — слово игрока (levels:
    цель камня -> уровень), а не сказал — тот, с какого камень огранивают."""
    gems, out = cat.get('gems') or {}, {}
    goals = {g.get('id'): g for g in (plan or {}).get('goals') or () if isinstance(g, dict)}
    index = None
    for r in (view or {}).get('holders') or ():
        have = (r.get('base') or {}).get('have') or {}
        for x in [p.get('have') or {} for p in (r.get('parts') or () if have else ())]:
            low = (goals.get(x.get('id')) or {}).get('skillGem')
            if low:
                index = index or heroinput.gem_index(gems)
                key = heroinput.gem_key(index, heroinput.english(x.get('title')))
                out.setdefault(have.get('id'), {})[key] = (levels or {}).get(x['id']) or low
    return out


def sign(what):
    """Подпись описания: то же — та же."""
    return hashlib.sha1(json.dumps(what, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


# --- какие умения и каким числом -----------------------------------------------------------------------------------------

class Rules:
    """Правила поверх счёта (knowledge/damage-rules.json): каких героев он берёт (heroes: attack — бьют оружием, spell — чарами, minion —
    приспешниками, что дерутся сами, command — по приказу), условия боя, которые он принимает (conditions), связки умений, каких он не
    знает (combos), проколы (impale), засада (ambush), части чар, которым нужен заряд (charged), части, что удар того же умения накладывает на
    цель (lasting: урон со временем), и строки игры, которым программа его учит (lines — их читает сам процесс: pobhost.own_lines). Файла
    нет или он испорчен — правил нет: и героев он не берёт. Файл держит другая программа — правил ещё нет: его дочитает цикл программы
    (App._data_back)."""

    def __init__(self, path=None):
        raw = datafile.read(path)[0] if path else None
        if path and not isinstance(raw, dict):
            i18n.say('damage rules: no file, or it is damaged or busy', flush=True)
        self.raw = raw if isinstance(raw, dict) else {}
        self.path = str(path or '')
        self.combos = [c for c in self.raw.get('combos') or () if c.get('kind') in COMBOS]
        self.heroes = frozenset(self.raw.get('heroes') or ())
        self.impale, self.ambush = self.raw.get('impale'), self.raw.get('ambush')
        self.charged = frozenset((self.raw.get('charged') or {}).get('parts') or ())
        self.lasting = list((self.raw.get('lasting') or {}).get('parts') or ())

    def config(self, level):
        """Условия счёта против цели уровня level."""
        out = {c['name']: c['value'] for c in self.raw.get('conditions') or ()}
        out['enemyLevel'] = min(max(1, int(level or 1)), 100)
        return out

    def bound(self, skill):
        """Часть умения, что сама по себе не бьёт: её вызывает связка (combos: extra), даёт скрытность (impale: parts) или заряд (charged)."""
        links = {(c['skill'], (c.get('extra') or {}).get('part')) for c in self.combos}
        hidden = (((self.impale or {}).get('parts') or {}).get(skill['id']) or {}).get(str(skill['part']))
        return (skill['id'], skill['part']) in links or hidden == 'stealth' or skill.get('label') in self.charged

    @staticmethod
    def foe(level, armour, evasion, resist):
        """Цель боя словами счёта: уровень, броня, уклонение и сопротивления самого босса ({вид: %}) — пары по порядку имён."""
        out = {'enemyLevel': min(max(1, int(level)), 100), 'enemyArmour': round(armour), 'enemyEvasion': round(evasion)}
        out.update({name: resist.get(kind) or 0 for kind, name in RESISTS.items()})
        return tuple(sorted(out.items()))


class Out:
    """Числа одного умения (FIELDS) из ответа счёта."""

    def __init__(self, got):
        self.row = dict(zip(FIELDS, (got or {}).get('hero') or [0.0] * len(FIELDS)))
        self.minion = dict(zip(FIELDS, got['minion'])) if (got or {}).get('minion') else None
        self.count = (got or {}).get('count') or 1

    @staticmethod
    def _all(row):
        return (row['TotalDPS'] + row['TotalDotDPS'] + row['ImpaleDPS']) * max(1.0, row['CullMultiplier'])

    @property
    def total(self):
        """Урон в секунду: удары, урон со временем, проколы и добивание; у призыва — все его приспешники."""
        return self._all(self.row) + (self._all(self.minion) * self.count if self.minion else 0.0)

    @property
    def most(self):
        """Не больше скольких урона в секунду у чар, что срабатывают сами: total, а когда счёт не знает и частоты (total — ноль) — удар за
        каждую перезарядку; нет и её — предела нет."""
        if self.total > 0 or not self.row['AverageDamage'] > 0:
            return self.total
        return self.row['AverageDamage'] / self.row['Cooldown'] if self.row['Cooldown'] > 0 else math.inf

    @property
    def time(self):
        """Секунд на одно применение."""
        return 1.0 / self.row['Speed'] if self.row['Speed'] > 0 else 0.0

    @property
    def use(self):
        """Секунд занимает одно применение, даже когда следующее ждёт перезарядки."""
        return 1.0 / self.row['CastRate'] if self.row['CastRate'] > 0 else self.time

    @property
    def hits(self):
        """Ударов за применение (обоими оружиями — два)."""
        one = self.row['AverageDamage'] * self.row['Speed']
        return self.row['TotalDPS'] / one if one > 0 else 0.0

    @property
    def poison(self):
        """Урон в секунду от яда одного удара — в среднем по ударам."""
        many = self.row['Speed'] * self.hits * self.row['PoisonDuration']
        return self.row['PoisonDPS'] / many if many > 0 else 0.0

    def stuck(self, physical=0.0, chaos=0.0, burst=0.0, venom=1.0):
        """То же умение, когда к каждому его удару добавлено столько урона до защиты цели, рядом вспыхивает ещё burst (уже после
        защиты), а яд действует на цель в venom раз сильнее. Добавленное усиливает и яд, и кровотечение: их сила — от удара."""
        out, r = copy.copy(self), dict(self.row)
        body, all_ = r['PhysicalStoredCombinedAvg'], r['PhysicalStoredCombinedAvg'] + r['ChaosStoredCombinedAvg']
        if r['AverageDamage'] > 0:
            more = (physical * r['taken:Physical'] + chaos * r['taken:Chaos'] + burst) * r['HitChance'] / 100.0
            more = 1 + more / r['AverageDamage']
            r['AverageDamage'], r['TotalDPS'] = r['AverageDamage'] * more, r['TotalDPS'] * more
        poison = r['PoisonDPS'] * (venom * (1 + (physical + chaos) / all_ if all_ else 1.0) - 1)
        bleed = r['BleedDPS'] * physical / body if body else 0.0
        r['PoisonDPS'], r['BleedDPS'] = r['PoisonDPS'] + poison, r['BleedDPS'] + bleed
        r['TotalDotDPS'] += poison + bleed
        out.row = r
        return out


class Blow:
    """Одно умение само по себе."""

    def value(self, outs):
        return outs[0].total

    def pace(self, outs):
        """Ударов в секунду."""
        return outs[0].hits * outs[0].row['Speed']


class PoisonToNecrotic:
    """Вид связки «обычные яды в некротические»: умение (skill) превращает все обычные яды цели в некротические, без предела, и
    обновляет их срок; рядом бьёт вторая часть (extra: part — её номер, times — сколько ударов против одного у первой). Яды кладёт
    другое умение героя — то, с каким связка сильнее. Удары идут по очереди, обычных ядов до превращения — не больше stacks: предел
    мешать не успевает, поэтому яд — средний, а не лучший из накопившихся (line — строка, с которой счёт отвечает так)."""

    def __init__(self, rule):
        self.rule = rule

    def pairs(self, skills):
        """Чем связка собирается у героя: списки (номер умения счёта, строки только для него)."""
        r, extra = self.rule, self.rule.get('extra') or {}
        mine = {s['part']: s for s in skills if s['id'] == r['skill']}
        if r.get('part', 1) not in mine:
            return []
        rest = [(mine[r.get('part', 1)]['aim'], ())] + ([(mine[extra['part']]['aim'], (r['line'],))]
                                                        if extra.get('part') in mine else [])
        return [[(s['aim'], (r['line'],))] + rest for s in skills
                if s['id'] != r['skill'] and 'Attack' in s['types'] and 'Triggered' not in s['types']
                and not s['got'].get('minion') and s['got']['hero'][FIELDS.index('PoisonDPS')] > 0]

    def pace(self, outs):
        first, turn, extra = outs[0], outs[1], outs[2] if len(outs) > 2 else None
        if not first.time or not turn.time:
            return 0.0
        return ((first.hits + turn.hits + (extra.hits * ((self.rule.get('extra') or {}).get('times') or 1) if extra else 0))
                / (first.time + turn.time))

    def value(self, outs):
        first, turn, extra = outs[0], outs[1], outs[2] if len(outs) > 2 else None
        if not first.time or not turn.time:
            return 0.0
        hit = first.row['AverageDamage'] * first.hits + turn.row['AverageDamage'] * turn.hits
        # яд первого умения живёт до превращения и ещё полный срок
        hit += first.poison * first.hits * (first.row['PoisonDuration'] + first.time)
        if extra:
            times = (self.rule.get('extra') or {}).get('times') or 1
            hit += extra.row['AverageDamage'] * extra.hits * times
            hit += extra.poison * extra.hits * times * extra.row['PoisonDuration']
        return hit / (first.time + turn.time)


COMBOS = {'poison-to-necrotic': PoisonToNecrotic}


class Impale:
    """Вид правила «проколы»: умение героя (knife), чьи удары накладывают проколы, запасает в каждом долю своего урона (share), а
    удары остальных умений оружием (blow — Blow или связка) извлекают их по одному за удар (extra — сколько сверх одного). Прокол
    добавляет удару урон до защиты цели — от него сильнее и яд; извлечённый из отравленной цели — ещё и вспышка (burst) и гноящиеся
    раны (wounds): с ними яд сильнее. На цели их не больше most.

    Проколы тратят время: их накладывают (раз или несколько подряд), выбивают ударами и накладывают снова. Часть умения, что
    доступна только из скрытности (parts: stealth), ждёт перезарядки того, что её даёт (shade), — остальное время герой бьёт без
    проколов. Из чисел накладываний берётся лучшее; проколы урона не прибавили — бой без них.

    Как умение накладывает и извлекает проколы, говорят его свойства в игре (TRAITS), а не его имя."""

    TIMES, MORE, SPECTRAL = 'inflict_impale_X_times_on_hit', 'active_skill_impale_magnitude_+%_final', 'impales_are_spectral'
    CANNOT, EXTRA = ('cannot_extract_impale', 'cannot_impale'), 'extract_up_to_X_additional_impale_stacks_on_hit'
    DUAL = 'active_skill_projectile_count_+%_final_while_dual_wielding'
    TRAITS = (TIMES, MORE, SPECTRAL, EXTRA, DUAL, 'impale_magnitude_+%') + CANNOT

    def __init__(self, rule, blow, many, knife, extra=(), shade=False):
        """many — сколько первых чисел относятся к blow, за ними — числа knife; shade — часть из скрытности: в её числах и перезарядка
        умения, что скрытность даёт (beside)."""
        self.rule, self.blow, self.many, self.knife, self.extra, self.shade = rule, blow, many, knife, tuple(extra), shade

    @classmethod
    def knives(cls, rule, skills):
        """Чем герой накладывает проколы: [(умение, умение, что даёт для него скрытность, или None)]."""
        shade = next((s for s in skills if s['id'] in (rule.get('stealth') or ()) and Out(s['got']).row['Cooldown'] > 0), None)
        out = []
        for s in skills:
            if (s.get('traits') or {}).get(cls.TIMES) and Out(s['got']).row['PhysicalStoredCombinedAvg'] > 0:
                hidden = ((rule.get('parts') or {}).get(s['id']) or {}).get(str(s['part'])) == 'stealth'
                if not hidden or shade:
                    out.append((s, shade if hidden else None))
        return out

    @classmethod
    def takes(cls, skill):
        """Извлекает ли удар умения прокол: удар оружием, что сам проколов не наносит."""
        have = skill.get('traits') or {}
        return 'Attack' in skill['types'] and not any(have.get(x) for x in (cls.TIMES,) + cls.CANNOT)

    def plan(self, outs):
        """Как идёт бой с проколами: [(урон в секунду, проколов за круг, секунд в круге, из них секунд ударов, из них — с проколами)] на
        каждое число накладываний подряд."""
        rule, hits, knife = self.rule, outs[:self.many], outs[self.many]
        have, row, wound = self.knife.get('traits') or {}, knife.row, rule['wounds']
        most = rule['most'] + row['BASE:ImpaleMaximum']
        shots = max(1.0, row['ProjectileCount']) * (1 + (have.get(self.DUAL, 0) / 100.0 if row['is:DualWielding'] else 0))
        one = min(most, int(shots + 1e-9) * have[self.TIMES])
        size = (row['PhysicalStoredCombinedAvg'] * rule['share'] * (1 + have.get(self.MORE, 0) / 100.0)
                * (1 + (row['INC:ImpaleMagnitude'] + have.get('impale_magnitude_+%', 0)) / 100.0))
        spectral, pace = bool(have.get(self.SPECTRAL)), self.blow.pace(hits)
        if pace <= 0 or one <= 0:
            return []
        out = []
        poison = any(h.row['PoisonDPS'] > 0 for h in hits)

        def struck(venom, stuck):
            """Бой, где яд сильнее в venom раз, а каждый удар извлекает проколы (stuck) или нет."""
            row_ = []
            for h, more in zip(hits, self.extra or (0,) * len(hits)):
                got = size * (1 + more + h.row['BASE:ImpaleExtract'] / 100.0) if stuck else 0.0
                burst = got * rule['burst']['chaos' if spectral else 'physical'] if poison else 0.0
                row_.append(h.stuck(0.0 if spectral else got, got if spectral else 0.0,
                                    burst * h.row['taken:Chaos' if spectral else 'taken:Physical'], venom))
            return self.blow.value(row_)
        each = sum(1 + more + h.row['BASE:ImpaleExtract'] / 100.0 for h, more in zip(hits, self.extra or (0,) * len(hits))) / len(hits)
        for times in range(1, int(math.ceil(most / one)) + 1):
            count = min(most, times * one)
            spent = (times + (1 if self.shade else 0)) * knife.use
            busy = count / (each * pace)
            whole = max(row['beside:Cooldown'] if self.shade else 0.0, spent + busy)
            wounds = min(wound['most'], wound['time'] * count / whole) if poison else 0
            venom = 1 + wound['each'] * wounds
            total = struck(venom, True) * busy + struck(venom, False) * (whole - spent - busy)
            out.append((total / whole, count, whole, whole - spent, busy))
        return out

    def value(self, outs):
        """Урон в секунду: с проколами или без них — что больше."""
        return max([self.blow.value(outs[:self.many])] + [x[0] for x in self.plan(outs)])

    def pace(self, outs):
        return self.blow.pace(outs[:self.many])


class Beside:
    """Своё умение героя или связка (blow — первые many чисел; None — своего нет) и приспешники, что дерутся рядом: урон — сумма. times —
    сколько секунд героя берёт одно применение каждого из них: приказ — свои доли секунды, а тем, что дерутся сами, — ничего."""

    def __init__(self, blow, many, times=()):
        self.blow, self.many, self.times = blow, many, tuple(times)

    def value(self, outs, other=0.0):
        """other — урон других чар, которые герой может взять вместо своего."""
        beside, own = outs[self.many:], self.blow.value(outs[:self.many]) if self.blow else 0.0
        busy = sum(t * o.minion['Speed'] for t, o in zip(self.times, beside) if o.minion)
        return max(own, other) * max(0.0, 1.0 - busy) + sum(o.total for o in beside)


def ordered(skill):
    """Бьёт ли приспешник умения только по приказу героя (джинны: приказ у них есть, а ранить их нельзя). Перезарядка у каждого приказа
    своя, поэтому приказы складываются и друг с другом, и с тем, чем герой бьёт сам."""
    return bool(skill['got'].get('minion')) and {'CommandableMinion', 'MinionsAreUndamagable'} <= set(skill['types'])


def alone(skill):
    """Дерутся ли приспешники умения сами, пока герой занят своим: призыв постоянный."""
    return bool(skill['got'].get('minion')) and 'Persistent' in skill['types'] and not ordered(skill)


def idle(skill):
    """Чары, что срабатывают сами («Вечные крики» посоха — когда цель обездвижена): скорость героя их не ускоряет, а как часто это бывает, счёт
    не знает — его число наибольшее."""
    return {'Spell', 'Triggered'} <= set(skill['types'])


def deals(skill):
    """Чем бьёт умение счёта: 'attack' — оружие, 'minion' — приспешники, что дерутся сами, 'command' — остальные приспешники, 'spell' —
    чары и прочее."""
    if skill['got'].get('minion'):
        return 'minion' if alone(skill) else 'command'
    return 'attack' if 'Attack' in skill['types'] else 'spell'


class Dealt(float):
    """Урон героя в секунду, чьи предметы дают ещё и чары, что срабатывают сами (idle): в число они не входят. loose — они: {id умения у игры: до
    скольких урона в секунду дают}."""

    def __new__(cls, hits, loose=None):
        got = super().__new__(cls, hits)
        got.loose = loose or {}
        return got


class Model:
    """Из каких умений складывается урон героя: aims — их номера у счёта со строками только для них (и номером умения, чья перезарядка
    нужна рядом), blow — правило, как из их чисел выходит одно (value), by — чем он бьёт (deals): тем, что даёт больше половины урона;
    casts — чародей ли он: сам бьёт чарами или приказывает, хотя бы приспешники и давали больше; spare — цели, какими чародей ударит, когда
    с другим предметом главное умение станет слабее их или уйдёт вместе с прежним; own — чем он бьёт сам (deals), каким бы малым рядом с
    приспешниками ни был его урон; None — сам он урона не наносит."""

    def __init__(self, aims, blow, names, kind='skill', by=None, spare=(), casts=None):
        self.aims, self.blow, self.names, self.kind, self.by, self.spare = list(aims), blow, names, kind, by, list(spare)
        self.casts, self.own = by in CASTERS if casts is None else casts, by

    def value(self, outs, more=()):
        """Урон в секунду из чисел целей outs: aims, а за ними, если спрошены, — spare. more — умения, что дал герою другой предмет (как
        skills): его приспешники дерутся рядом, его чары герой берёт вместо своих, когда они сильнее."""
        blow, n = self.blow if isinstance(self.blow, Beside) else Beside(self.blow, len(self.aims)), len(self.aims)
        cast = max([o.total for o in outs[n:]] + [Out(s['got']).total for s in more if not s['got'].get('minion') and not idle(s)], default=0.0)
        mine, calls = blow.value(outs[:n], cast), [total for total, _s in self.calls(more).values()]
        return mine + sum(x for x in calls if x >= LITTLE * (mine + sum(calls)))

    @staticmethod
    def calls(skills):
        """Призывы, что дерутся сами, и приказы: {умение: (урон в секунду, оно же)}. Из нескольких частей — одна, та, что сильнее."""
        best = {}
        for s in skills:
            total, call = Out(s['got']).total, (s['id'], s.get('key'), s.get('source'))
            if (alone(s) or ordered(s)) and total > best.get(call, (0.0,))[0]:
                best[call] = total, s
        return best

    @classmethod
    def best(cls, skills, rules, ask):
        """Чем герой бьёт: лучшее своё (own) и рядом с ним приспешники — те, что дерутся сами, и по приказу. skills — ответ счёта о герое,
        ask(цели) — его числа. None — урона не наносит ничто."""
        best = cls.calls(skills)
        mine = cls.own([s for s in skills if not alone(s) and not ordered(s)], rules, ask)
        hits = mine.value([Out(x) for x in ask(mine.aims)]) if mine else 0.0
        whole = hits + sum(total for total, _s in best.values())
        beside = [s for total, s in best.values() if total >= LITTLE * whole]
        if not beside:
            return mine
        if hits < LITTLE * whole:
            mine = None
        aims, names = (mine.aims, mine.names) if mine else ([], [])
        told = sum(total for total, s in best.values() if ordered(s))
        blow = Beside(mine and mine.blow, len(aims), [s.get('time') or 0.0 for s in beside])
        got = cls(aims + [(s['aim'], ()) for s in beside], blow, names + [s['id'] for s in beside],
                  by=mine.by if mine and hits > whole / 2 else 'command' if told > (whole - hits) / 2 else 'minion',
                  spare=mine.spare if mine else (), casts=mine.casts if mine else told > 0)
        got.own = mine.own if mine else None
        return got

    @classmethod
    def own(cls, skills, rules, ask):
        """Лучшее, чем герой бьёт сам: умение или связка по правилам. Чары, что срабатывают сами (idle), — когда больше бить нечем."""
        got, spare = [], []
        for s in skills:
            if s.get('source') == 'Default Attack' or s.get('label') in rules.charged:
                continue
            total = Out(s['got']).total
            if total > 0:
                (spare if idle(s) else got).append((total, cls([(s['aim'], ())], Blow(), [s['id']], by=deals(s))))
        for rule in rules.combos:
            combo = COMBOS[rule['kind']](rule)
            for aims in combo.pairs(skills):
                mine = [next(s for s in skills if s['aim'] == a) for a, _l in aims]
                total = combo.value([Out(x) for x in ask(aims)])
                if total > 0:
                    got.append((total, cls(aims, combo, [s['id'] for s in mine], rule['kind'], deals(mine[0]))))
        got = sorted(got or spare, key=lambda x: -x[0])
        if not got:
            return None
        every, got = got, [(t, m.ambushing(skills, rules, ask)) for t, m in got[:LOOK]]
        more = [x for _t, m in got for x in m.impaling(skills, rules, ask)]
        hits, _n, best = max([(m.value([Out(x) for x in ask(m.aims)]), -n, m) for n, m in enumerate([m for _t, m in got] + more)],
                             key=lambda x: x[:2])
        if best.casts:
            # умение предмета уйдёт вместе с ним — второе нужно, каким бы слабым ни было; камень останется, и обгонит его лишь близкое
            lent = any(str(s.get('source') or '').startswith('Item') for s in skills if s['aim'] == best.aims[0][0])
            best.spare = next((m.aims for t, m in every if m.kind == 'skill' and m.names[0] not in best.names and (lent or t >= NEAR * hits)), ())
        return best

    def _with(self, lines):
        """Цели со строками lines ко всем."""
        return [(a, tuple(own) + tuple(lines)) for a, own in self.aims]

    def ambushing(self, skills, rules, ask):
        """Тот же урон у героя, что уходит в скрытность: первый удар после неё — из засады. Строкам «с умениями из засады» — такая доля
        ударов первого умения: одно его применение за перезарядку скрытности."""
        rule = rules.ambush
        shade = rule and next((s for s in skills if s['id'] in rule['stealth'] and Out(s['got']).row['Cooldown'] > 0), None)
        first = next(s for s in skills if s['aim'] == self.aims[0][0])
        if not shade or 'Attack' not in first['types']:
            return self
        outs = [Out(x) for x in ask(self.aims)]
        part = min(1.0, sum(o.time for o in outs[:2 if len(outs) > 1 else 1]) / Out(shade['got']).row['Cooldown'])
        line = STATE % (rule['state'], round(100 * part))
        return Model([(self.aims[0][0], tuple(self.aims[0][1]) + (line,))] + self.aims[1:], self.blow, self.names, self.kind, self.by)

    def impaling(self, skills, rules, ask):
        """Тот же урон, когда герой ещё и накладывает проколы (Impale), — по одному на каждое умение, которым он это может."""
        rule, mine = rules.impale, [next(s for s in skills if s['aim'] == a) for a, _l in self.aims]
        if not rule or not all(map(Impale.takes, mine)):
            return []
        out = []
        for knife, shade in Impale.knives(rule, skills):
            blow = Impale(rule, self.blow, len(mine), knife, [(s.get('traits') or {}).get(Impale.EXTRA, 0) for s in mine], bool(shade))
            beside = (shade['aim'],) if shade else ()
            plan = blow.plan([Out(x) for x in ask(self.aims + [(knife['aim'], ()) + beside])])
            if not plan:
                continue
            _v, count, whole, strikes, busy = max(plan)
            # состояние боя для строк «за прокол на цели», «если недавно извлекли»: среднее за круг
            state, wound = rule['state'], rule['wounds']
            on = [STATE % (state['stuck'], round(count / 2.0 * busy / strikes)), STATE % (state['extracted'], round(wound['time'] * count / whole))]
            dark = [STATE % (state['necrotic'], rule['necrotic'])] if self.kind == 'poison-to-necrotic' else []
            out.append(Model(self._with(on) + [(knife['aim'], tuple(on[1:] + dark)) + beside], blow,
                             self.names + [knife['id']], self.kind + '+impale', self.by))
        return out


# --- процесс счёта -------------------------------------------------------------------------------------------------------

class Gone(Exception):
    """Счёта нет: не запустился, упал или не ответил вовремя."""


class Old(Gone):
    """Фоновый вопрос о герое, которого у программы уже нет: ради него нынешнего не закрывают."""


class Refused(ValueError):
    """Счёт понял вопрос, но посчитать не смог."""


class Unmeasured(ValueError):
    """Героя счёт открыл, а урона его не знает: это не сбой — ответы такому герою идут без него. without — из-за чьих приспешников
    (Count.without)."""

    def __init__(self, text, without=()):
        super().__init__(text)
        self.without = tuple(without)


_QUIET = threading.local()


@contextlib.contextmanager
def quiet(how=True):
    """Вопросы этого потока — фоновые: короткими частями, и ждут, пока спрашивает окно. how: 'soon' — о вещи, о которой окно спросит вот-вот,
    'open' — герой открывается: тоже ждут, но одним вопросом и в полную силу; понадобился другой герой — этот бросают."""
    was, _QUIET.on = getattr(_QUIET, 'on', False), how
    try:
        yield
    finally:
        _QUIET.on = was


def files(home):
    """Целы ли файлы счёта: суммы архива и библиотек — те, что в SUMS. -> чего не так (пусто — целы). Файл держит другая программа (сразу
    после обновления — антивирус) — подождать, а не дождались — OSError: «не знаю», а не «нет»."""
    home, read = Path(home), datafile.Patient()
    try:
        rows = [line.partition(' ')[::2] for line in read(home / SUMS).decode('utf-8', 'replace').splitlines() if line.strip()]
        rows = [(want, name.strip().lstrip('*')) for want, name in rows]
        for want, name in rows:
            if not name or hashlib.sha256(read(home / name)).hexdigest() != want.lower():
                return '%s: other content' % (name or SUMS)
        return '' if CORE in [name for _want, name in rows] else 'no %s in %s' % (CORE, SUMS)
    except FileNotFoundError as e:
        return str(e)


def which(home):
    """Какой это счёт — журналу программы: начало суммы архива."""
    try:
        rows = (Path(home) / SUMS).read_text(encoding='utf-8').splitlines()
    except OSError:
        return '?'
    return next((line[:8] for line in rows if line.rstrip().endswith(CORE)), '?')


class Link:
    """Процесс счёта. ask — вопрос и ответ по одному: спросить могут разные потоки, ждут они друг друга недолго (фоновые вопросы
    короткие и уступают: calm)."""

    def __init__(self, home=None, say=None, rules=''):
        self.home, self.rules = Path(home or HERE.parent / HOME), str(rules or '')
        self.say = say or (lambda text: i18n.say(text, flush=True))
        self.lock, self.proc, self.conn = threading.Lock(), None, None
        self.waiting, self.owner = set(), None          # потоки, кому ответ нужен сейчас, и чья сейчас очередь (turn)
        self.tries, self.dead = 0, False
        self.checked = None
        self.opened = None          # подпись героя, который у счёта сейчас
        self.newest = None          # и того, который нужен программе (Keeper): фоновые вопросы о прежнем его не сменят
        self.starter = None         # поток, которому поднимать процесс (Keeper); None — любой. Окно спрашивает под общим замком и запуска не ждёт

    def command(self, handle):
        """Чем запустить счёт: установленная программа — собой, исходники — своим Питоном."""
        if getattr(sys, 'frozen', False):
            return [sys.executable, ARG, str(handle), str(self.home), self.rules]
        return [sys.executable, '-B', '-X', 'utf8', str(HERE / 'pobhost.py'), ARG, str(handle), str(self.home), self.rules]

    def _start(self):
        if self.dead or self.tries >= TRIES:
            raise Gone('not started again')
        if self.checked is None:
            try:
                self.checked = files(self.home)
            except OSError as e:
                raise Gone(str(e))
        if self.checked:
            self.dead = True
            raise Gone(self.checked)
        from multiprocessing.connection import Pipe
        self.tries += 1
        started = time.monotonic()
        mine, other = Pipe(duplex=True)
        try:
            os.set_handle_inheritable(other.fileno(), True)
            info = subprocess.STARTUPINFO(lpAttributeList={'handle_list': [other.fileno()]})
            self.proc = subprocess.Popen(self.command(other.fileno()), startupinfo=info, creationflags=subprocess.CREATE_NO_WINDOW,
                                         close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL)
        except (OSError, AttributeError, ValueError) as e:
            mine.close()
            raise Gone(str(e))
        finally:
            other.close()
        self.conn, self.opened = mine, None
        got = self._read(START)     # «готов»
        if not got.get('ok'):
            raise Gone(got.get('why') or '?')
        self.say('damage count: ready in %.1f s, %s' % (time.monotonic() - started, which(self.home)))

    def _say(self, question):
        self.conn.send_bytes(json.dumps(question, ensure_ascii=False).encode('utf-8'))
        got = self._read(OPEN if question['do'] == 'hero' else ANSWER + EACH * len(question.get('variants') or ()))
        if not got.get('ok'):
            raise (Gone if got.get('over') else Refused)(got.get('why') or '?')
        return got['got']

    def _sure(self, question):
        """То же о том, что счёт обязан знать: не смог — сломан он сам."""
        try:
            return self._say(question)
        except Refused as e:
            raise Gone(str(e))

    def _read(self, wait):
        try:
            if not self.conn.poll(wait):
                raise Gone('no answer in %d s' % wait)
            return json.loads(self.conn.recv_bytes().decode('utf-8'))
        except (EOFError, OSError, ValueError) as e:
            raise Gone(str(e) or type(e).__name__)

    def _drop(self):
        proc, conn, self.proc, self.conn, self.opened = self.proc, self.conn, None, None, None
        for shut in ((conn.close,) if conn else ()) + ((proc.kill, lambda: proc.wait(2)) if proc else ()):
            try:
                shut()
            except (OSError, subprocess.TimeoutExpired):
                pass

    @contextlib.contextmanager
    def turn(self):
        """Очередь к счёту: один поток за раз. Фоновый (quiet) пропускает вперёд всех, кому ответ нужен сейчас. Внутри своей очереди —
        сразу."""
        me = threading.get_ident()
        if self.owner == me:
            yield
            return
        if getattr(_QUIET, 'on', False):
            while self.waiting:
                time.sleep(0.004)
        else:
            self.waiting.add(me)
        try:
            with self.lock:
                self.owner = me
                try:
                    yield
                finally:
                    self.owner = None
        finally:
            self.waiting.discard(me)

    def ask(self, what, hero=None, **question):
        """Вопрос счёту. Фоновый (quiet) ждёт, пока спрашивают другие. hero — (подпись, вопрос «hero»): о каком герое речь; у
        счёта другой (его спросил другой поток или счёт перезапущен) — сначала открыть этого. Счёта нет — Gone; не смог открыть
        героя или посчитать вещи — Refused."""
        calm = getattr(_QUIET, 'on', False)
        about = hero[0] if hero is not None else question.get('sign')
        with self.turn():
            if calm and self.newest not in (None, about) and about is not None and (calm == 'open' or self.opened != about):
                raise Old('another hero')
            try:
                if self.conn is None:
                    if self.starter not in (None, threading.get_ident()):
                        raise Gone('not running')
                    self._start()
                if hero is not None and self.opened != hero[0]:
                    self.opened = None
                    self._sure(dict(hero[1], do='hero', again=True))
                    self.opened = hero[0]
                if what == 'hero':
                    self.opened = None
                got = (self._say if what in ('hero', 'ask') else self._sure)(
                    dict(question, do=what, **({'calm': True} if calm is True else {})))
                if what == 'hero':
                    self.opened = question.get('sign')
            except (Gone, OSError) as e:
                self._drop()
                raise e if isinstance(e, Gone) else Gone(str(e))
        return got

    def close(self):
        with self.lock:
            self.dead = True
            self._drop()


# --- ответы сравнению вещей ----------------------------------------------------------------------------------------------

class Prices:
    """Цены свойств на одном месте героя: во сколько раз больше урона у него с вещью, что даёт такие свойства, чем с пустым местом
    (at — что ещё надето иначе: {место: вещь}). Крафт перебирает вещи сотнями — считать каждую целиком долго, а свойств, что
    меняют урон, на вещи несколько.

    Цена строки — урон с половиной её лучшего аффикса и с целым, между ними по прямой; у уровней умений и у убыли — ровно с таким
    числом. Как цены складываются, говорит связь двух строк (Count.pair, одна на все места героя): 0 — прибавки складываются (два
    плоских урона), 1 — умножаются (плоский урон и скорость атаки), больше — усиливают друг друга (шанс и урон крита). Мерить
    только прибавкой: отнятый у героя плоский урон счёт за убыль не считает."""

    def __init__(self, count, at):
        self.count, self.at = count, at
        self.tops, self.pairs = count.tops, count.pairs
        self.base = None
        self.points = {}        # {строка: {её величина: на какую долю урон больше}}
        self.ones = {}          # {(строка, числа): её прибавка} — посчитанное по points

    @staticmethod
    def size(nums):
        """Величина строки: у «от # до #» — сумма концов."""
        return float(sum(nums))

    def _near(self, key, nums):
        """Между какими измеренными числами лежит строка key с числами nums: списком [(величина, числа)]."""
        x, top = self.size(nums), self.tops.get(key)
        if x < 0 or not top or self.size(top) <= 0 or heroinput.RE_LEVEL.search(key):
            return self._whole(nums)
        half = tuple(max(1, int(round(v / 2.0))) if v else 0 for v in top)
        spots = [(self.size(half), half), (self.size(top), top)]
        if x > spots[1][0]:
            exact = self._whole(nums)
            return exact if len(exact) > 1 else [spots[1], *exact]
        return spots if x > spots[0][0] else spots[:1]

    def _whole(self, nums):
        """Строка ровно с числами nums. Середина ступени бывает дробной («65–74%» — 69,5), а в самой игре таких чисел у строки нет, и счёт их не
        читает: урон выходил прежним. Тогда это два соседних целых, меньшее и большее, — между ними по прямой."""
        return [(self.size(n), n) for n in dict.fromkeys(tuple(map(f, nums)) for f in (math.floor, math.ceil)) if any(n)]

    def measure(self, asks):
        """Измерить {строки: числа} — разом; ответы — на какую долю урон больше, чем с пустым местом."""
        if self.base is None:
            self.base = self.count.many([(self.at, None, {})])[0] or 0.0
        got = self.count.many([(self.at, None, rows) for rows in asks])
        return [(x or 0.0) / self.base - 1 if self.base else 0.0 for x in got]

    def fill(self, spots):
        """Измерить строки spots — [(ключ, числа)], каких ещё нет."""
        new = {(key, self.size(nums)): nums for key, nums in spots if self.size(nums) not in self.points.get(key, ())}
        for (key, x), v in zip(new, self.measure([{key: nums} for (key, _x), nums in new.items()]) if new else ()):
            self.points.setdefault(key, {})[x] = v

    def _price(self, key, nums):
        """Прибавка одной строки key с числами nums; ещё не измерена — KeyError."""
        got = self.ones.get((key, nums))
        if got is None:
            x, had = self.size(nums), self.points[key]
            spots = [s for s, _n in self._near(key, nums)]
            if len(spots) == 1 and spots[0] == x:
                got = had[x]
            else:
                lo, hi = (0.0, spots[0]) if len(spots) == 1 else spots
                a, b = had[lo] if lo else 0.0, had[hi]
                got = a + (b - a) * (x - lo) / (hi - lo)
            if key in self.count.near:
                # сама по себе не даёт ничего, а с другими — да: её прибавка — доля от лучшего аффикса
                got = x / self.size(self.count.trial(key, self.tops))
            self.ones[(key, nums)] = got
        return got

    def _live(self, rows):
        return {key: nums for key, nums in rows.items() if self.count.way(key) or key in self.count.near}

    def pair(self, duo):
        self.count.pair(duo)

    def every(self, tags):
        """Строки, что меняют урон героя и бывают аффиксами на базе с метками tags (None — на любой): {ключ: лучшие числа}."""
        on = None if tags is None else self.count.speech.on(tags)
        return self._live({k: nums for k, nums in self.tops.items() if on is None or k in on})

    def prepare(self, asks):
        """Измерить всё, чего не хватает для вещей asks ([{ключ: числа}]), — разом, а не по вещи."""
        asks = [self._live(rows) for rows in asks]
        self.pair({p for rows in asks for p in itertools.combinations(sorted(rows), 2)})
        self.fill([(key, n) for rows in asks for key, nums in rows.items() for _x, n in self._near(key, nums)])
        if self.base is None:
            self.measure(())

    def ratio(self, rows):
        """Во сколько раз больше урона с вещью, что даёт строки rows ({ключ: числа}): сумма по всем наборам строк — произведение их
        прибавок и связей между ними."""
        try:
            return self._ratio(rows)
        except KeyError:                # чего-то в таблице ещё нет
            self.prepare([rows])
            return self._ratio(rows)

    def _ratio(self, rows):
        if self.base is None:
            raise KeyError('base')
        rows, count = self._live(rows), self.count
        keys = sorted(rows)
        alone, plain = {key: self._price(key, rows[key]) for key in keys}, count.near.isdisjoint(keys)
        total = 1.0
        sets = [((), 1.0)]
        for key in keys:
            more = []
            for mine, value in sets:
                for other in mine:
                    value *= self.pairs[(other, key)][0]
                if value:
                    more.append((mine + (key,), value * alone[key]))
            sets += more
        for mine, value in sets[1:]:
            if plain or all(k not in count.near or any(self.pairs[tuple(sorted((k, x)))][1] for x in mine if x != k) for k in mine):
                total += value
        return max(total, SAME)

    def damage(self, rows):
        got = self.ratio(rows)
        return self.base * got


class Made(dict):
    """Предмет сразу словами счёта (Speech.item)."""


class Twin(Made):
    """Настоящий предмет, у которого сменили одну базу или одно качество (geardmg.Meter.shares): счёт спрашивают о нём то же, что о настоящем."""


class Arms(Prices):
    """Цены оружия класса cls на месте key — те же, что Prices, но от белого оружия этого класса, а не от пустых рук: без оружия героя не
    посчитать. Свойства самого оружия — не строки, а его числа (weapondmg.numbers): сколько в ударе урона каждого вида, атак в секунду,
    крита, меткости. У каждого числа своя ось: урон измерен в нескольких её узлах, между ними — по прямой. Поэтому одна таблица — на все
    базы класса, с любыми процентами и качеством. Чего в числах нет — время перезарядки базы, её встроенная строка, какой каталог не
    держит свойством, — поправка (odds): раз на базу."""

    AXIS = '='                      # начало ключа оси: у строк игры такого не бывает
    # узлы осей: проценты к числу белого оружия; урон вида, какого у белого нет, — в долях его удара; прочие — по лучшему аффиксу
    PART = {'phys': (weapondmg.PCT, (-85, -50, 50, 100, 200, 350)), 'speed': (weapondmg.SPEED, (-15, 15, 30, 60)), 'crit': (weapondmg.CRIT, (-30, 40, 100))}
    FLAT, SPREAD = (0.5, 1.5, 4.0), {'lightning': 0.9}      # SPREAD — насколько края такого удара дальше от середины; у остальных — 0.4

    def __init__(self, count, key, cls, rest):
        self.count, self.key, self.cls, self.rest = count, key, cls, rest
        self.white = count.white(cls)
        super().__init__(count, dict(rest, **{key: self.made()}))
        self.tops, self.pairs = count.speech.tops(count.reach, cls), count.arm_pairs.setdefault((key, cls), {})
        self.zero = weapondmg.numbers(self.white, {}) if self.white else {}
        self.own = count.speech.arms(cls, count.reach) if self.white else {}        # какие числа меняют аффиксы такого оружия
        self.axes, self.fixes = {}, {}      # {ось: [(на сколько число больше, чем у белого, строки оружия)]}, {(база, строки): поправка}

    def made(self, lines=(), base=None):
        """Оружие словами счёта: база (по умолчанию — от которой считает таблица) и строки по-английски."""
        base = base or self.white
        return Made(rarity='rare', name=None, base=base['name'], ilvl=1, fixed=[], lines=list(lines), **self.count.speech.number(base)) if base else None

    def axis(self, name):
        got = self.axes.get(name)
        if got is None:
            say, zero = self.count.speech, self.zero
            if name in self.PART:
                code, nums = self.PART[name]
                asks = [{code: n} for n in nums] if zero[name] > 0 else []
            elif name in weapondmg.TYPES:
                hit, wide = sum(zero[t] for t in weapondmg.TYPES), self.SPREAD.get(name, 0.4)
                low, high = ('local_%s_added_%s_damage' % (side, weapondmg.WORD[name]) for side in ('minimum', 'maximum'))
                asks = [{low: max(1, round(hit * k * (1 - wide))), high: max(2, round(hit * k * (1 + wide)))} for k in self.FLAT]
            else:
                top = self.own.get(name) or 10
                asks = [{name: n} for n in sorted({max(1, round(top / 2.0)), top})]
            got = [(weapondmg.numbers(self.white, codes)[name] - zero.get(name, 0),
                    tuple(t for k, nums in sorted(say.group(codes).items()) for t in say.say(k, nums))) for codes in asks]
            got = self.axes[name] = sorted(x for x in got if x[1])
        return got

    def rows(self, base, quality, sums):
        """Оружие базы base строками таблицы: {ось: (на сколько её число больше, чем у белого,)} и строки героя {ключ: числа}."""
        mine = weapondmg.numbers(base, sums, quality)
        out = {self.AXIS + a: (v - self.zero.get(a, 0),) for a, v in mine.items() if abs(v - self.zero.get(a, 0)) > SAME}
        out.update(self.count.speech.group({c: v for c, v in sums.items() if not c.startswith('local_')}))
        return out

    def _live(self, rows):
        axes = {key: nums for key, nums in rows.items() if key.startswith(self.AXIS)}
        live = {key: nums for key, nums in axes.items() if key not in self.points or self.moves(key[1:])}
        return dict(live, **super()._live({key: nums for key, nums in rows.items() if key not in axes}))

    def moves(self, name):
        """Меняет ли урон героя число оружия name (weapondmg.numbers)."""
        if not self.white:
            return False
        if self.AXIS + name not in self.points:
            self.fill([(0, self.AXIS + a) for a in {name, *self.zero, *self.own}])
        return any(abs(v) > SAME for v in self.points[self.AXIS + name].values())

    def every(self, tags):
        return dict(super().every(tags), **{self.AXIS + a: (self.axis(a)[-1][0],) for a in self.own if self.axis(a)})

    def prepare(self, asks):
        axes = {key for rows in asks for key in rows if key.startswith(self.AXIS)}
        if axes:                # сначала сами оси: у числа, что урона не меняет, и связей нет
            self.fill([(0, key) for key in axes])
        super().prepare(asks)

    def _near(self, key, nums):
        if key.startswith(self.AXIS):
            return [(x, key) for x, _lines in self.axis(key[1:])]
        return super()._near(key, nums)

    def _lines(self, rows):
        """Вопрос счёту о строках rows: (оружие, строки героя). У оси в rows — номер узла."""
        mine = [t for key, nums in sorted(rows.items()) if key.startswith(self.AXIS) for t in self.axis(key[1:])[nums][1]]
        return (dict(self.at, **{self.key: self.made(mine)}), None, {k: n for k, n in rows.items() if not k.startswith(self.AXIS)})

    def measure(self, asks):
        if self.base is None:
            self.base = self.count.many([(self.at, None, {})])[0] or 0.0 if self.white else 0.0
        got = self.count.many([self._lines(rows) for rows in asks]) if self.base else [None] * len(asks)
        return [(x or 0.0) / self.base - 1 if self.base else 0.0 for x in got]

    def fill(self, spots):
        new = {key: {} for _x, key in spots if isinstance(key, str) and key not in self.points}
        nodes = [(key, n) for key in sorted(new) for n in range(len(self.axis(key[1:])))]
        for (key, n), v in zip(nodes, self.measure([{key: n} for key, n in nodes]) if nodes else ()):
            new[key][self.axis(key[1:])[n][0]] = v
        self.points.update(new)         # целыми осями: таблицу читает и другой поток, а пустая ось значит «урона не меняет»
        super().fill([x for x in spots if not isinstance(x[1], str)])

    def _price(self, key, nums):
        if not key.startswith(self.AXIS):
            return super()._price(key, nums)
        x, spots = nums[0], sorted({**self.points[key], 0.0: 0.0}.items())
        n = next((i for i, (at, _v) in enumerate(spots) if at >= x), len(spots) - 1)
        (a, va), (b, vb) = spots[max(n, 1) - 1], spots[max(n, 1)]
        return va + (vb - va) * (x - a) / (b - a)

    def pair(self, duo):
        """Связи пар — как Count.pair, но с оружием в руке: у осей они другие. Одни на все миры «Крафта» (rest)."""
        new = sorted(p for p in duo if p not in self.pairs)
        if not new or not self.white:
            return
        if self.rest:
            return self.count.arms_at(self.key, self.cls, {}).pair(new)
        near, axis = self.count.near, lambda k: k.startswith(self.AXIS) and self.axis(k[1:])           # noqa: E731
        nums = {k: len(axis(k)) // 2 if axis(k) else self.count.trial(k, self.tops) for p in new for k in p}
        self.fill([(0, k) if axis(k) else (k, n) for k, n in nums.items()])
        alone = {k: 1.0 if k in near else self.points[k][axis(k)[n][0] if axis(k) else self.size(n)] for k, n in nums.items()}
        for (a, b), v in zip(new, self.measure([{a: nums[a], b: nums[b]} for a, b in new])):
            more, both = v - sum(alone[k] for k in (a, b) if k not in near), alone[a] * alone[b]
            live = abs(more) > SAME
            self.pairs[(a, b)] = (1.0 if not live and near & {a, b} else more / both if both else 0.0, live)

    def odds(self, base, texts):
        """Во сколько раз больше урона по счёту, чем по таблице, у белого оружия базы base с её строками texts."""
        got = self.fixes.get((id(base), texts))        # запись каталога: одним названием зовут и две разные базы
        if got is None:
            real = self.count.many([(dict(self.at, **{self.key: self.made(texts, base)}), None, None)])[0]
            mine = self.base * self.ratio(self.rows(base, 1.0, {})) if self.wields() else 0.0
            got = self.fixes[(id(base), texts)] = real / mine if real and mine else 0.0
        return got

    def wields(self):
        """Бьёт ли герой оружием такого класса: главному умению нужно другое — урона нет."""
        if self.base is None:
            self.measure(())
        return self.base > 0

    def worth(self, base, quality, sums, texts=()):
        """Урон героя с оружием базы base качества quality со свойствами sums ({код: сумма}) и строками базы texts, каких каталог не держит
        свойствами. 0 — таким оружием он не бьёт или такой базы счёт не знает."""
        fix = self.odds(base, texts)
        return self.base * self.ratio(self.rows(base, quality, sums)) * fix if fix else 0.0


class Count:
    """Урон героя с другими вещами и строками — то, чем меряет вещи geardmg.Meter. link — процесс, hero — описание (describe),
    speech — слова каталога cat, codes — свойства игры, о которых спросят (кроме аффиксов), live — строки, что меняли урон прежнего
    героя (их проверяют первыми). Герой открыт у счёта, пока о нём спрашивают: ответы помнятся по словам вещей, поэтому один и
    тот же вопрос считается раз."""

    def __init__(self, link, rules, hero, cat, speech=None, codes=(), live=()):
        self.link, self.rules, self.hero, self.cat = link, rules, hero, cat
        self.speech = speech or Speech(cat)
        self.sign = sign([hero, rules.raw])
        self._question = {'about': hero, 'fields': FIELDS, 'stats': STATS, 'traits': [*Impale.TRAITS, MUTE], 'lasting': rules.lasting}
        self._items, self._mem, self._tables, self._alone, self.pairs, self.arm_pairs, self._bears = {}, {}, {}, {}, {}, {}, {}
        self._ways, self._reads, self._names, self.near, self.model = {}, {}, {}, set(), None
        self.fights = {}                # (цель боя, герой позже или None) -> (весь урон в секунду, [урон каждой атаки attacks]); None — не посчитать
        # предметы падают уровня зоны; десятками — чтобы не считать слова каталога заново с каждой зоной
        self.reach = min(100, (int(hero['level']) + ROOM + 9) // 10 * 10)
        self.tops = self.speech.tops(self.reach)
        self._lent = {}                 # {(место, умения базы, где ещё надето не то): другой ли с ними урон героя} — bare
        self.seen = link.ask('hero', sign=self.sign, **self._question)
        self.without = self._without()
        # главного умения героя счёт не знает вовсе — чужим его не заменить; знает, но урона у него не видит (урон со смерти
        # врага, умение не для этого оружия) — герой меряется лучшим из остальных
        if hero.get('main') is not None and ['gem', hero['skills'][hero['main']]['gem']] in self.seen['lost']:
            raise Unmeasured('the main skill of the hero is not known to it')
        self.model = Model.best(self.seen['skills'], rules, lambda aims: self._ask(aims, [{}])[0]['got'])
        if self.model is None:
            raise Unmeasured('no skill of the hero deals damage', self.without)
        # зверь или призрак, какого счёт не знает: может статься, что бьёт больше всего он. С другими приспешниками меряться можно: вещи
        # прибавляют ему то же, что им
        if self.model.by not in ('minion', 'command') and any(what == 'monster' for what, _name in self.seen['lost']):
            raise Unmeasured('a minion of the hero is not known to it', self.without)
        self._acts = self._own_acts()
        mine = {a[0] for a in self.model.aims}
        self._lender = {s['item'] for s in self.seen['skills'] if s.get('item') and s['aim'] in mine}       # места, чьи вещи дают главное умение
        self.damage0 = 0.0
        self.damage0 = self.damage() or 0.0
        self.unknown, self.without = self.without, self.without + self._idle()
        self.learn(set(self.tops) | {self.speech.keys().get(c) for c in codes} - {None}, live)

    def forget(self):
        """Героя больше не помнят (Keeper): его таблицы цен держат его самого, а он — их, и без этого вместе со своими вещами он ждал бы полной
        уборки памяти. Кто им ещё меряет, посчитает нужное заново."""
        self._tables.clear()

    def _without(self):
        """Без чьего урона это число: номера умений (describe: skills) с монстром, которого выбрал игрок, когда такого зверя или призрака
        счёт не знает или не знает, чем он бьёт: урон — ноль, хотя бить ему не запрещено (MUTE)."""
        chosen, hits = [(n, s['monster']) for n, s in enumerate(self.hero['skills']) if 'monster' in s], {}
        for s in self.seen['skills'] if chosen else ():
            n = self.skill_no(s)
            hits[n] = hits.get(n) or (s.get('traits') or {}).get(MUTE) or Out(s['got']).total
        return tuple(n for n, name in chosen if ['monster', name] in self.seen['lost'] or hits.get(n, 1) <= 0)

    def _acting(self, skills):
        """(чары, до скольких урона в секунду они дают) — те из умений счёта skills, что срабатывают сами и в урон этого чародея не вошли."""
        mine = {a[0] for a in self.model.aims}
        for s in skills if self.model.casts else ():
            if idle(s) and s.get('aim') not in mine and s.get('label') not in self.rules.charged:
                yield s, Out(s['got']).most

    def _main(self):
        """Названия главных умений героя: чары предмета, что зовутся так же, словами не назвать — «без «Искра»» сказало бы о главном."""
        mine = {a[0] for a in self.model.aims}
        return {s['name'] for s in self.seen['skills'] if s['aim'] in mine}

    def _idle(self):
        """Номера умений чародея, что срабатывают сами: в его урон они не вошли, хотя дают заметную долю (TOLD)."""
        out = {self.skill_no(s): None for s, most in self._acting(self.seen['skills']) if most >= TOLD * self.damage0 and s['name'] not in self._main()}
        return tuple(n for n in out if n is not None and n not in self.without)

    def _loose(self, skills):
        """Чары предметов из умений счёта skills, что срабатывают сами: {id умения: до скольких урона в секунду}."""
        out = {}
        for s, most in self._acting(skills):
            if most > out.get(s['id'], 0):
                out[s['id']], self._names[s['id']] = most, s['name']
        return out

    def _own_acts(self):
        """Они же у надетых предметов: {место: _loose}. Герой, кому больше бить нечем, ими и меряется (Model.own) — тогда их здесь нет."""
        out = {key: self._loose([s for s in self.seen['skills'] if s.get('item') == key]) for key in self.hero['items']}
        return {key: acts for key, acts in out.items() if acts}

    def _dealt(self, one, said):
        """Урон героя из ответа счёта said на вопрос one (many); None — такого предмета счёт не знает."""
        if said['got'] is None:
            return None
        return self.still(self.model.value([Out(o or None) for o in said['got']], said['more']), one.get('swap', ()), self._loose(said['more']))

    def still(self, hits, gone, loose=None):
        """Урон hits с чарами, что срабатывают сами (Dealt): loose — новых предметов — и надетых, кроме мест gone, где теперь другое."""
        loose = dict(loose or {})
        for key, acts in self._acts.items():
            if key not in gone:
                loose.update({sid: max(v, loose.get(sid, 0)) for sid, v in acts.items()})
        return Dealt(hits, loose) if loose else hits

    @property
    def by(self):
        """Чем герой бьёт (deals) — тем, что даёт больше половины его урона (Model)."""
        return self.model.by

    def told(self, loose, hits):
        """Какие из чар loose (Dealt), которых в уроне hits нет, назвать словами: что дают заметную долю (TOLD) — названиями плана."""
        return [gamedata.skill_title(self.cat, self._names[sid]) for sid, most in sorted(loose.items())
                if most >= TOLD * hits and self._names[sid] not in self._main()]

    def owns(self, item):
        """Уникальный предмет чародея со своим умением: таблице цен о нём не судить — она знает лишь чары базы."""
        return self.model.casts and item.get('rarity') == 'unique' and bool(item.get('grants'))

    def beside(self, old):
        """Он же рядом с прежним счётом того же героя (old — invest.Damage): надетое, места слотов, монстры зоны. Память общая."""
        got = copy.copy(self)
        got.hin, got.worn, got.keys, got.table = old.hin, old.worn, old.keys, old.table
        got.levels, got.zone, got.dex, got.types = old.levels, old.zone, old.dex, old.types
        return got

    def strikes(self, gem):
        """Видит ли счёт урон камня gem."""
        mine = {n: s['ids'] for n, s in enumerate(self.hero['skills']) if s['gem'] == gem}
        ids = {i for own in mine.values() for i in own}
        return any((s['id'] in ids or s.get('item') and self.skill_no(s) in mine) and Out(s['got']).total > 0 for s in self.seen['skills'])

    # --- вопросы -----------------------------------------------------------------------------------------------------

    def _ask(self, aims, variants, spare=(), more=()):
        """Ответ счёта о каждом варианте: got — числа умений aims (а у варианта со spare — и умений spare), more — приспешники и чары новых
        предметов; got None — вариант посчитать нельзя (базы вещи счёт не знает). Параметр more — ещё числа счёта после FIELDS."""
        # чары оружия — дело того, кто бьёт чарами: воину с копьём чужой жезл урона не прибавит
        spells = {'spells': True} if self.model and self.model.casts else {}
        try:
            got = self.link.ask('ask', hero=(self.sign, self._question), aims=aims, variants=variants, fields=FIELDS + more, **spells,
                                **({'spare': spare} if spare else {}))
        except Refused as e:
            self.link.say('damage count: not counted: %s' % e)
            got = [{}] * len(variants)
        return [{'got': x.get('got'), 'more': [s for s in x.get('more') or () if s.get('label') not in self.rules.charged]} for x in got]

    def item_at(self, key, swap=None):
        return swap[key] if swap and key in swap else (self.worn.get(key) or {}).get('item')

    def said(self, item):
        """Предмет для счёта — раз на предмет."""
        if isinstance(item, Made):
            return item
        got = self._items.get(id(item))
        if got is None or got[0] is not item:
            if len(self._items) > MEMORY // 4:
                self._items.clear()
            got = self._items[id(item)] = (item, self.speech.item(item))
        return got[1]

    def same(self, key, item):
        """На месте key у счёта — этот самый предмет."""
        return (self.said(item) if item else None) == self.hero['items'].get(key)

    def lines(self, rows):
        """Свойства строками игры по-английски: rows — {ключ строки: числа}; без ключа — уже сами строки."""
        return [text for key, nums in sorted(rows.items()) for text in (self.speech.say(key, nums) if key else nums)]

    def damage(self, swap=None, plus=None, dex=None, **_more):
        """Урон героя в секунду с вещами swap ({место: предмет или None}) и ещё строками plus ({код игры: число}). Ловкость вещей
        счёт читает из их же строк — dex ему не нужна. None — такую вещь он не посчитает."""
        return self.many([(swap, plus, None)])[0]

    def _asked(self, swap, plus, rows):
        """Вопрос many словами счёта: (ключ его ответа в памяти, сам вопрос)."""
        # запасное умение — о настоящих вещах; таблицам цен (Made) хватает главного — кроме места, чья вещь его и даёт: с другой его не станет
        one = {'swap': {k: self.said(it) if it else None for k, it in sorted((swap or {}).items()) if not self.same(k, it)},
               'plus': self.lines(dict(self.speech.group(plus or {}), **(rows or {}))),
               'spare': bool(self.model.spare) and any(k in self._lender or it and (not isinstance(it, Made) or isinstance(it, Twin)) for k, it in (swap or {}).items())}
        one = {k: v for k, v in one.items() if v}
        return hashlib.sha1(json.dumps(one, sort_keys=True, ensure_ascii=False).encode('utf-8')).digest(), one

    def has(self, asks):
        """Есть ли уже ответы на вопросы asks (many) — не спрашивая."""
        return all(self._asked(*ask)[0] in self._mem for ask in asks)

    def many(self, asks):
        """То же — на несколько вопросов сразу: [(swap, plus, rows)], rows — ещё строки {ключ: числа}. Счёта не стало — Gone: что
        без него посчитано наполовину, то выбрасывают целиком (App.view)."""
        jobs, signs, have = {}, [], {}
        for ask in asks:
            key, one = self._asked(*ask)
            signs.append(key)
            try:
                have[key] = self._mem[key]
            except KeyError:
                jobs[key] = one
        left = list(jobs)
        while left:
            piece = PIECE if getattr(_QUIET, 'on', False) is True else MOST
            part, left = left[:piece], left[piece:]
            with self.link.turn():
                # пока ждали очереди, о том же мог спросить другой поток (ahead)
                have.update({k: self._mem[k] for k in part if k in self._mem})
                part = [k for k in part if k not in have]
                if part:
                    done = {k: self._dealt(jobs[k], x) for k, x in zip(part, self._ask(self.model.aims, [jobs[k] for k in part], self.model.spare))}
                    if len(self._mem) > MEMORY:
                        self._mem.clear()
                    self._mem.update(done)
                    have.update(done)
        return [have[k] for k in signs]

    def raised(self, asks):
        """Герой, чей камень умения стал другого уровня: asks — [(номер умения среди умений героя, уровень камня)]; ответ —
        [(во сколько раз другой урон героя, {число GUARD: (было, стало)})] тем же порядком. None — счёт перемены не видит: уровень меняет то,
        чего в его числах нет (перезарядку, размер), или умение бьёт вместо главного, а не рядом с ним. Умение, которого в «Уроне героя» нет
        (меньше LITTLE), а действует оно само — приспешниками или без нажатия, — прибавкой к нему."""
        return self._later([{'levels': 0, 'nodes': (), 'gems': ((no, level),)} for no, level in asks], [no for no, _level in asks])

    def grown(self, asks):
        """Герой, у которого узлов дерева больше (их даёт зачарование амулета): asks — [узлы]; ответ — как у raised."""
        return self._later([{'levels': 0, 'nodes': tuple(nodes), 'gems': ()} for nodes in asks], [None] * len(asks))

    def _later(self, laters, asked):
        """Герой позже (laters — что в нём другое), ответ — видом raised; asked — номер умения, чей камень вырос, или None."""
        mine, own, beside = {a[0] for a in self.model.aims}, len(self.model.aims), {}
        nos = set(asked) - self.mine()
        for s in self.seen['skills']:
            no, call, total = self.skill_no(s), (s['id'], s.get('key'), s.get('source')), Out(s['got']).total
            if no in nos and s['aim'] not in mine and (alone(s) or 'Triggered' in s['types']) and total > beside.get(call, (0.0,))[0]:
                beside[call] = total, no, s['aim']
        beside = list(beside.values())
        with self.link.turn():
            got = self._ask(self.model.aims + [(aim, ()) for _t, _no, aim in beside], [{}] + [
                {'later': x} for x in laters], more=GUARD)

        def hero(x, no):
            outs = [Out(o or None) for o in x['got']]
            row = next((o['hero'][len(FIELDS):] for o in x['got'] if o), ())
            return self.model.value(outs[:own]) + sum(o.total for o, b in zip(outs[own:], beside) if b[1] == no), dict(zip(GUARD, row))
        out = []
        for no, x in zip(asked, got[1:]):
            if got[0]['got'] is None or x['got'] is None:
                out.append(None)
                continue
            (was, guard), (now, then) = hero(got[0], no), hero(x, no)
            moved = {k: (guard[k], then[k]) for k in GUARD if k in guard and k in then and guard[k] != then[k]}
            k = now / was if was > 0 else 1.0
            out.append((k, moved) if moved or abs(k - 1) > 1e-6 else None)
        return out

    def part(self, no):
        """Какую долю урона героя даёт умение no (номер среди умений героя); None — в этот урон оно не входит."""
        mine = {a[0] for a in self.model.aims}
        got = [Out(s['got']).total for s in self.seen['skills'] if s['aim'] in mine and self.skill_no(s) == no]
        return min(1.0, sum(got) / self.damage0) if got and self.damage0 > 0 else None

    # --- бой -----------------------------------------------------------------------------------------------------------

    def attacks(self):
        """Чем герой бьёт, если бить только этим: умения счёта, сильнейшие — первыми, не больше SINGLE. У умения — его сильнейшая часть
        из тех, что бьют сами (Rules.bound). Что срабатывает само (Triggered), — только когда на нём держится урон героя."""
        best, main = {}, {a[0] for a in self.model.aims}
        for s in self.seen['skills']:
            call, total = (s['id'], s.get('key'), s.get('source')), Out(s['got']).total
            if (s.get('source') == 'Default Attack' or self.rules.bound(s) or 'Triggered' in s['types'] and s['aim'] not in main
                    or total < LITTLE * self.damage0 or total <= best.get(call, (0.0,))[0]):
                continue
            best[call] = total, s
        return [s for _t, s in sorted(best.values(), key=lambda x: -x[0])[:SINGLE]]

    def skill_no(self, skill):
        """Номер умения счёта среди умений героя (describe: skills); None — его там нет (умение, что счёт добавил сам)."""
        if skill.get('key'):
            return int(skill['key'])
        got = next((n for n, s in enumerate(self.hero['skills']) if skill['id'] in s['ids']), None)
        if got is None and skill.get('item'):           # те же чары, но запускает их предмет, — у игры умение с другим id
            gems = self.cat.get('gems') or {}
            got = next((n for n, s in enumerate(self.hero['skills']) if not s['own'] and (gems.get(s['gem']) or {}).get('name') == skill['name']), None)
        return got

    def mine(self):
        """Умения, из которых складывается урон героя (Model), — их номера среди умений героя."""
        aims = {a[0] for a in self.model.aims}
        return {self.skill_no(s) for s in self.seen['skills'] if s['aim'] in aims} - {None}

    def meet(self, asks):
        """Спросить о боях asks — [(цель: Rules.foe, герой позже: (уровней, узлы, ((номер умения, уровень камня), …)) или None)] —
        кусками: после каждого поток счёта смотрит, нет ли дела срочнее (Keeper). Ответы — в fights."""
        aims, own = list(self.model.aims), len(self.model.aims)
        each = []
        for s in self.attacks():
            if (s['aim'], ()) not in aims:
                aims.append((s['aim'], ()))
            each.append(aims.index((s['aim'], ())))
        left = [a for a in dict.fromkeys(asks) if a not in self.fights]
        if len(self.fights) > MEMORY:
            self.fights.clear()
        while left:
            part, left = left[:PIECE], left[PIECE:]
            with self.link.turn():
                got = self._ask(aims, [dict({'foe': dict(foe)}, **({'later': dict(zip(('levels', 'nodes', 'gems'), late))} if late else {}))
                                       for foe, late in part])
            for a, x in zip(part, got):
                outs = None if x['got'] is None else [Out(o or None) for o in x['got']]
                self.fights[a] = None if outs is None else (self.model.value(outs[:own]), [outs[i].total for i in each])
            yield

    # --- какие свойства меняют урон ----------------------------------------------------------------------------------

    def reads(self, keys):
        """Какие из строк keys счёт понимает."""
        new = [k for k in keys if k not in self._reads]
        texts = {k: self.speech.say(k, self.trial(k)) for k in new}
        flat = [t for k in new for t in texts[k]]
        if flat:
            said = dict(zip(flat, self.link.ask('read', lines=flat)['lines']))
            self._reads.update({k: bool(texts[k]) and all(said[t] for t in texts[k]) for k in new})
        self._reads.update({k: False for k in new if not texts[k]})
        return [k for k in keys if self._reads[k]]

    def trial(self, key, tops=None):
        """Чем пробовать строку key: числа её лучшего аффикса (tops — какие у вещей этого места), а аффикса такого нет — 10 (уровень — 1)."""
        top = (self.tops if tops is None else tops).get(key)
        return top if top and any(top) else ((1,) if heroinput.RE_LEVEL.search(key) else (10,)) * len(key.split())

    def _matter(self, tries, on=None, first=()):
        """Какие из строк tries ({ключ: числа}) меняют урон — рядом со строками on: группами, пополам; first — вероятные, по одной."""
        if not tries:
            return set()
        base = self.many([(None, None, on or {})])[0] or 0.0
        rest = [k for k in tries if k not in first]
        work, out = [[k] for k in tries if k in first] + [rest[i:i + GROUP] for i in range(0, len(rest), GROUP)], set()
        while work:
            got, more = self.many([(None, None, dict(on or {}, **{k: tries[k] for k in g})) for g in work]), []
            for g, d in zip(work, got):
                if d is None or abs(d - base) > SAME * max(base, self.damage0):
                    more += [g[:len(g) // 2], g[len(g) // 2:]] if len(g) > 1 else []
                    out.update(g if len(g) == 1 else ())
            work = more
        return out

    def learn(self, keys, live=()):
        """Как строки keys меняют урон (way): прибавкой, только убылью того, что уже надето, или только рядом с другими (near).
        Чего счёт не спрашивает вовсе (scan), то не проверяется; что спрашивает счёт удара или меняло урон прежнего героя
        (live), — по одному, остальное — группами."""
        keys = [k for k in self.reads(sorted(keys)) if k not in self._ways]
        if not keys:
            return
        got = self.link.ask('scan', hero=(self.sign, self._question), aims=self.model.aims, fields=FIELDS,
                            lines=[list(self.speech.say(k, self.trial(k))) for k in keys])
        hit, asked = ([keys[n - 1] for n in got.get(x) or ()] for x in ('hit', 'other'))
        first, asked = set(live) or set(hit), hit + asked
        up = self._matter({k: self.trial(k) for k in asked}, first=first)
        dead = [k for k in keys if k not in up]
        gear = self.speech.group({c: v for c, v in (self.hero.get('gear') or {}).items() if v})
        lose = self._matter({k: tuple(-v for v in gear[k]) for k in dead if k in gear})
        self._ways.update({k: 1 if k in up else -1 if k in lose else 0 for k in keys})
        self.near |= self._matter({k: self.trial(k) for k in asked if not self._ways[k]},
                                  {k: self.trial(k) for k, w in list(self._ways.items()) if w > 0}, first)

    def way(self, key):
        """Меняет ли урон строка key: 1 — прибавка меняет, -1 — только убыль, 0 — нет или счёт её не понимает."""
        if key not in self._ways:
            self.learn([key])
            self._ways.setdefault(key, 0)
        return self._ways[key]

    def knows(self, code):
        """Понимает ли счёт строку свойства игры code."""
        key = self.speech.keys().get(code)
        return key is not None and bool(self.reads([key]))

    def moves(self, codes):
        """То же, что way, о свойствах игры codes: 1, -1 или 0."""
        ways = {self.way(key) for key in {self.speech.keys().get(c) for c in codes} - {None}}
        return 1 if 1 in ways else -1 if -1 in ways else 0

    def beside_others(self, codes):
        """Меняют ли свойства codes урон только рядом с другими («увеличение урона от огня» — с огнём на той же вещи)."""
        return any(self.speech.keys().get(c) in self.near for c in codes)

    aims, whole = False, True       # ловкость вещей счёт читает из их же строк; вещь — целиком, со всеми строками

    def _strange(self, item, texts):
        """Какие из строк предмета texts, которых каталог не держит свойствами, ещё не проверены: ({строка: слова счёту}, новые слова)."""
        said = {text: tuple(ours) for _kind, text, ours in self.speech.lines(item)}
        return said, list(dict.fromkeys(said[t] for t in texts if t in said and said[t] not in self._alone))

    def odd(self, item, texts):
        """Какие из строк предмета texts, которых каталог не держит свойствами (у уникальных), меняют урон — каждая сама по себе."""
        said, new = self._strange(item, texts)
        off = lambda got: got is not None and abs(got - self.damage0) > SAME * self.damage0             # noqa: E731
        # обычно не меняет ни одна — тогда хватает одного счёта на все
        many = len(new) > 1 and off(self.many([(None, None, {'': tuple(t for ours in new for t in ours)})])[0])
        if many or len(new) == 1:
            self._alone.update(zip(new, map(off, self.many([(None, None, {'': ours}) for ours in new]))))
        self._alone.update({ours: False for ours in new if ours not in self._alone})
        return [t for t in texts if t in said and self._alone[said[t]]]

    # --- таблица цен -------------------------------------------------------------------------------------------------

    def table_at(self, at):
        """Таблица цен героя с вещами at ({место: предмет или None})."""
        key = json.dumps({k: self.said(it) if it else None for k, it in sorted(at.items())}, sort_keys=True, ensure_ascii=False)
        got = self._tables.get(key)         # одной операцией: памяти забытого героя чистит поток счёта (forget)
        if got is None:
            if len(self._tables) > 200:
                self._tables.clear()
            got = self._tables[key] = Prices(self, dict(at))
        return got

    def warm(self, spots):
        """Измерить заранее, о чём спросит сравнение: цены строк у нынешнего героя и на местах spots ([(место, метки базы, класс оружия или
        None)]). Частями: между ними Keeper смотрит, тот ли ещё герой и не скопировал ли игрок вещь."""
        parts = lambda rows: (rows[i:i + PIECE] for i in range(0, len(rows), PIECE))                    # noqa: E731
        for key, tags, cls in [(None, None, None), *spots]:
            arms = cls in weapondmg.classes(self.cat)
            table = self.arms_at(key, cls, {}) if arms else self.table_at(self.bare(key, self.item_at(key)) if key else {})
            if cls:
                yield
                if not (table.wields() if arms else self.bears(key, cls)):
                    continue
            if arms:
                self.learn(table.tops)
            rows = table.every(tags)
            for some in parts(sorted(rows)):
                yield
                table.prepare([{k: rows[k]} for k in some])
            for some in parts([] if tags is None else [p for p in itertools.combinations(sorted(table._live(rows)), 2) if p not in table.pairs]):
                yield
                table.pair(some)

    def ahead(self, asks, item, texts):
        """Спросить заранее, о чём вот-вот спросит окно: asks — как у many, item и texts — как у odd. Одним вопросом."""
        _said, new = self._strange(item, texts)
        self.many(asks + [(None, None, {'': tuple(t for ours in new for t in ours)})] * bool(new))

    def times(self, asks):
        """Во сколько раз больше урона у нынешнего героя с прибавкой свойств — по таблице: на каждую из asks ({код: число})."""
        rows, table = [self.speech.group(sums) for sums in asks], self.table_at({})
        table.prepare(rows)
        return [table.ratio(x) for x in rows]

    def pair(self, duo):
        """Измерить связи пар строк duo у нынешнего героя: {(строка, строка): (связь, усиливают ли они друг друга)} — на сколько две
        вместе прибавляют больше суммы своих прибавок, в долях их произведения. На другом месте связь та же: от него зависят сами
        прибавки, а они там измерены свои (Prices)."""
        new = sorted(p for p in duo if p not in self.pairs)
        if not new:
            return
        table, nums = self.table_at({}), {k: self.trial(k) for p in new for k in p}
        table.fill(nums.items())
        alone = {k: 1.0 if k in self.near else table.points[k][table.size(n)] for k, n in nums.items()}
        for (a, b), v in zip(new, table.measure([{a: nums[a], b: nums[b]} for a, b in new])):
            more = v - sum(alone[k] for k in (a, b) if k not in self.near)
            live = abs(more) > SAME
            both = alone[a] * alone[b]
            # строка, что сама по себе урона не меняет, с этой — тоже нет: с третьей они умножатся
            self.pairs[(a, b)] = (1.0 if not live and self.near & {a, b} else more / both if both else 0.0, live)

    def white(self, cls):
        """База, от которой считает таблица оружия класса cls (Arms): самая сильная из тех, что падают и герою по уровню; по уровню нет ни
        одной — самая слабая. Физический урон у неё есть — его ось меряют в процентах от её числа."""
        level, rows = int(self.hero['level']), [b for b in (self.cat.get('bases') or {}).values() if b.get('class') == cls]
        rows = basepick.choice([b for b in rows if any(((weapondmg.white_of(b) or {}).get('dmg') or {}).get('phys') or ())] or rows)
        near, power = [b for b in rows if (b.get('level') or 1) <= level], lambda b: (b.get('level') or 1, b['name'])        # noqa: E731
        return max(near, key=power) if near else min(rows, key=power, default=None)

    def lends(self, cls):
        """Белое оружие класса cls с каждыми из чар, какие дают его базы."""
        gems, out = self.cat.get('gems') or {}, {}
        for b in (self.cat.get('bases') or {}).values():
            for t in b.get('grants') or () if b.get('class') == cls else ():
                for sid, _n in self.speech.casts([[i, 1] for i in (gems.get(t) or {}).get('skills', ())[:1]]):
                    out.setdefault(sid, self.speech.staff(b, [[sid, 1]]))
        return list(out.values())

    def bears(self, key, cls, rest=None):
        """Бьёт ли герой, когда на месте key — оружие класса cls без своего урона: скипетр рядом с копьём — да, вместо копья — нет.
        Чародей бьёт и чарами самого оружия — хоть одними из тех, что бывают у класса. rest — где ещё надето не то."""
        rest = rest or {}
        sign = (key, cls, tuple(sorted((k, id(x)) for k, x in rest.items())))
        got = self._bears.get(sign)
        if got is None:
            base, hits = self.white(cls), lambda arms: any(self.many([(dict(rest, **{key: x}), None, None) for x in arms]))      # noqa: E731
            fine = bool(base) and (hits([self.speech.staff(base, ())]) or self.model.casts and hits(self.lends(cls)))
            # вещи rest — в записи: их id, пока она жива, никому другому не достанется
            got = self._bears[sign] = (fine, rest)
        return got[0]

    def arms_at(self, key, cls, rest):
        """Таблица цен оружия класса cls на месте key героя, у которого надето ещё и rest."""
        sign = json.dumps([key, cls, {k: self.said(it) if it else None for k, it in sorted(rest.items())}], sort_keys=True, ensure_ascii=False)
        got = self._tables.get(sign)
        if got is None:
            if len(self._tables) > 200:
                self._tables.clear()
            got = self._tables[sign] = Arms(self, key, cls, dict(rest))
        return got

    def bare(self, key, item, rest=None):
        """С чем на месте key мерить строки предмета item: ни с чем, а когда он сам даёт умение, с которым урон героя другой, — с ним (Speech.caster).
        Чары — только чародею и всегда: со строками предмета они могут обогнать его собственные. О приспешниках и аурах спрашивают счёт: урона они не
        меняют — таблица та же, что у пустого места. rest — где ещё надето не то."""
        made = self.speech.caster(item)
        if made is None or self.speech.casts(made['gives']):
            return {key: made if self.model.casts else None}
        sign = (key, made['base'], str(made['gives']), tuple(sorted((k, id(x)) for k, x in (rest or {}).items())))
        got = self._lent.get(sign)
        if got is None:
            with_, without = self.many([(dict(rest or {}, **{key: x}), None, None) for x in (made, None)])
            # вещи rest — в записи: их id, пока она жива, никому другому не достанется
            got = self._lent[sign] = with_ is not None and abs(with_ - (without or 0.0)) > SAME * self.damage0, rest
        return {key: made if got[0] else None}

    def guess(self, key, sums, rest, item=None):
        """Урон героя с вещью, что даёт урону свойства sums, на месте key — по таблице; rest — где ещё надето не то."""
        return self.table_at(dict(rest or {}, **self.bare(key, item, rest))).damage(self.speech.group(sums))


class Keeper:
    """Кто держит счёт для программы: свой поток открывает героя, пока окно отвечает о другом. get — не ждёт: есть счёт — Count,
    ещё считается — None (окно говорит «СЧИТАЮ»), героя не посчитать или счёта нет — False. ready — кого позвать, когда готово."""

    def __init__(self, home=None, rules=None, ready=None, say=None, fought=None):
        self.say = say or (lambda text: i18n.say(text, flush=True))
        self.rules, self.ready = rules or Rules(), ready or (lambda: None)
        self.fought = fought or self.ready      # кого позвать о времени боёв: герой и его вещи — прежние
        self.link = Link(home, self.say, self.rules.path)
        self.lock, self.wake, self.thread = threading.Lock(), threading.Event(), None
        self.done, self.want, self.since, self.next, self.first = collections.OrderedDict(), None, {}, None, None
        self.part = None
        self.fight, self.refused = None, {}
        self.speech, self.live, self.told, self.busy, self.fails = None, (), set(), False, 0

    def use(self, rules):
        """Файл правил дочитали: герои меряются заново."""
        with self.lock:
            self.rules = rules
            self._forget(0)
            self.refused.clear()

    def config(self, level):
        return self.rules.config(level)

    def words(self, cat):
        """Слова каталога cat (Speech) — одни на всех героев."""
        if self.speech is None or self.speech.cat is not cat:
            self.speech = Speech(cat)
        return self.speech

    def _once(self, text):
        """Одна строка в журнале на причину."""
        if text not in self.told:
            self.told.add(text)
            self.say(text)

    def get(self, cat, hero, codes=()):
        """Счёт героя hero (describe) с каталогом cat; codes — свойства игры, о которых спросят."""
        if hero is None:
            return False
        s = sign([hero, self.rules.raw])
        with self.lock:
            self.link.newest = s
            if s in self.done:
                self.want = None        # другого, что ещё открывается, программа больше не ждёт (_open его бросит)
                self.done.move_to_end(s)
                return self.done[s]
            if self.link.dead:
                return False
            if self.want is None or self.want[0] != s:
                self.want = (s, cat, hero, tuple(codes))
                self.since = {s: time.monotonic()}
                self.wake.set()
            if self.thread is None:
                self.thread = threading.Thread(target=self._run, name='damage count', daemon=True)
                self.thread.start()
            return None if time.monotonic() - self.since[s] < WAIT else False

    def newest(self):
        """Счёт героя, о котором программа спросила последним: Count, False — его не посчитать, None — ещё открывается или счёта больше нет."""
        with self.lock:
            return None if self.link.dead else self.done.get(self.link.newest)

    def without(self, hero):
        """Из-за чьих приспешников у героя hero нет числа (Unmeasured.without). Причина другая — пусто."""
        return self.refused.get(sign([hero, self.rules.raw]), ())

    def warm(self, count, spots):
        """Пока окно молчит, измерить герою count таблицы цен (Count.warm): ответ о первой вещи их не ждёт."""
        self.next = (count, spots)
        self.wake.set()

    def ahead(self, count, *what):
        """Игрок скопировал вещь: пока окно готовит остальное, спросить о ней счёт (Count.ahead) — раньше таблиц."""
        self.first = (count, what)
        self.wake.set()

    def tell(self, count, asks, then):
        """Из чего складывается урон предмета, что в окне (geardmg.Meter.shares): спросить asks (Count.many) фоном, раньше боёв и таблиц, —
        ответа окна это не держит; готово — then."""
        self.part = (count, asks, then)
        self.wake.set()

    def fights(self, count, asks):
        """Страница ждёт время боёв asks (Count.meet) героя count: спросить фоном, раньше таблиц; готово — fought."""
        with self.lock:
            was = self.fight[1] if self.fight and self.fight[0].sign == count.sign else ()
            self.fight = (count, list(dict.fromkeys([*was, *asks])))
        self.wake.set()

    def late(self):
        """Герой считается дольше, чем окно ждёт (WAIT): пора ответить без счёта. Раз на героя."""
        with self.lock:
            s = self.want[0] if self.want else None
            if s in self.since and self.since[s] and time.monotonic() - self.since[s] >= WAIT:
                self.since[s] = 0.0
                return True
            return False

    def lost(self):
        """Счёт пропал посреди ответа (Gone): героев он больше не держит — открыть заново."""
        with self.lock:
            self._forget(0)
            self.refused.clear()

    def _forget(self, most):
        """Помнить не больше most героев, последних. Под замком."""
        while len(self.done) > most:
            s, count = self.done.popitem(last=False)
            self.refused.pop(s, None)
            if count:
                count.forget()

    def _run(self):
        self.link.starter = threading.get_ident()
        while not self.link.dead:
            self.busy = False
            self.wake.wait()
            self.wake.clear()
            self.busy = True
            want = self.want
            if want is not None:
                self._open(*want)
                continue
            self._first()
            self._fights()
            job, self.next = self.next, None
            if job is not None:
                self._tables(*job)
        self.busy = False
        with self.lock:
            self.want = None
        self.ready()

    def _first(self):
        """О вещи, которую игрок только что скопировал, и о том, из чего её урон (tell)."""
        job, self.first = self.first, None
        if job is not None:
            with self._spare(), quiet('soon'):
                job[0].ahead(*job[1])
        job, self.part = self.part, None
        if job is not None:
            with self._spare(), quiet('soon'):
                for ask in job[1]:              # по одному: окно, которому нужен свой ответ, ждёт не дольше одного вопроса
                    job[0].many([ask])
                job[2]()

    def _fights(self):
        """Бои, чьё время ждёт страница; понадобился другой герой — не досчитаны: о своих боях спросит уже он."""
        with self.lock:
            job, self.fight = self.fight, None
        if job is None:
            return
        with self._spare(), quiet():
            for _ in job[0].meet(job[1]):
                self._first()
                if self.want is not None:
                    return
            self.fought()

    def _tables(self, count, spots):
        """Таблицы цен героя count — фоновыми вопросами, пока программе не понадобился другой герой."""
        with self._spare(), quiet():
            for _ in count.warm(spots):
                self._first()
                self._fights()
                if self.want is not None or self.next is not None:
                    return

    @contextlib.contextmanager
    def _spare(self):
        """Вопросы наперёд: не вышло — своё спросит сам ответ. А пропал счёт — героя открыть заново здесь, не дожидаясь ответа: тот держит
        общий замок."""
        try:
            yield
        except Old:                     # герой сменился
            pass
        except Gone:
            self.lost()
            self.ready()
        except Exception as e:          # noqa: BLE001 — поток счёта живёт: следующий герой откроется
            self._once('damage count: %s: %s' % (type(e).__name__, e))

    def _open(self, s, cat, hero, codes):
        try:
            with quiet('open'):
                count = Count(self.link, self.rules, hero, cat, self.words(cat), codes, self.live)
            self.live, self.fails = tuple(k for k, w in count._ways.items() if w or k in count.near), 0
        except Old:                     # пока его открывали, программе понадобился другой
            return
        except Exception as e:          # noqa: BLE001 — героя не посчитать: ответы ему — без счёта
            self._once('damage count: %s' % (e if isinstance(e, Unmeasured) else '%s: %s' % (type(e).__name__, e)))
            count = False
            self.refused[s] = getattr(e, 'without', ())
            if isinstance(e, Gone) and not self.link.dead:
                self.link.dead = self.link.tries >= TRIES
                if not self.link.dead:
                    self.lost()                 # упал — у него нет и прежних героев
                    self.fails += 1
                    time.sleep(min(self.fails, PAUSE))      # причина бывает минутной: новые файлы держит антивирус
                    self.wake.set()             # и ещё раз
                    return
        with self.lock:
            self.done[s] = count
            self._forget(KEPT)
            if self.want and self.want[0] == s:
                self.want = None
        self.ready()

    def close(self):
        self.link.close()
        self.wake.set()
