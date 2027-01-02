# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Предел стата (задание 2, 2026-11-30): один механизм для статов, у которых есть «сколько нужно», — сопротивления (порог
игры), дух (сколько занимают умения шага), атрибуты (сколько требуют вещи и камни шага). Программа стат только понижает:
часть до предела — в группе стата, излишек — в «если остальное равно».
Запуск: python -m unittest planner.test_limits"""
import copy
import os
import sys
import unittest
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buildcheck  # noqa: E402
import buildplan  # noqa: E402
import heromodel  # noqa: E402
import herostats  # noqa: E402
import limits  # noqa: E402
import planguard  # noqa: E402
import test_herostats as th  # noqa: E402
from test_herostats import STAGED, TREE_LINES, text  # noqa: E402

MINION = ['Minion', 'CreatesMinion', 'HasReservation', 'Persistent', 'MultipleReservation']
GEMS = {
    'SkillGemSkeletalSniper': {'name': 'Skeletal Sniper', 'type': 'active', 'level': 1, 'req': {'int': 100},
                               'spirit': [90, 65, 50, 41, 37], 'reserve': {'types': MINION}},
    'SkillGemSkeletalWarriorWeaponSkill': {'name': 'Skeletal Warrior', 'type': 'active', 'level': 0, 'req': {},
                                           'spirit': [60, 44, 33], 'reserve': {'types': MINION, 'free': 2, 'count': 2}},
    'SkillGemAscendancySummonSandDjinn': {'name': 'Kelari, the Tainted Sands', 'type': 'active', 'level': 0, 'req': {},
                                          'ascendancy': True,
                                          'reserve': {'types': ['Minion', 'HasReservation', 'Persistent'], 'count': 1, 'unknown': True}},
    'SkillGemSummonSpectre': {'name': 'Spectre: {0}', 'type': 'active', 'level': 0, 'req': {'int': 100}, 'spirit': [50],
                              'reserve': {'types': MINION, 'unknown': True}},
    'SkillGemConvalescence': {'name': 'Convalescence', 'type': 'active', 'level': 4, 'req': {'int': 100}, 'spirit': [30],
                              'reserve': {'types': ['Buff', 'HasReservation', 'Persistent']}},
    'SkillGemSpark': {'name': 'Spark', 'type': 'active', 'level': 1, 'req': {'int': 100}},
    'SupportGemClarity': {'name': 'Clarity I', 'type': 'support', 'level': 1, 'req': {}, 'spirit': [10]},
    'SupportGemClarityTwo': {'name': 'Clarity II', 'type': 'support', 'level': 1, 'req': {}, 'spirit': [20]},
}
RULES = {'gemAttr': {'100': [4, 9, 14, 21, 28, 35, 41, 48, 57, 65]},
         'reservation': {'efficiency': {'base_spirit_reservation_efficiency_+%': [],
                                        'reservation_efficiency_+%_of_minion_skills': ['Minion']},
                         'more': {'tactician_spirit_reservation_+%_final_for_permanent_buffs': ['Persistent', 'Buff']}}}
VALUES = {'lord': [['reservation_efficiency_+%_of_minion_skills', 12]],
          'tact': [['tactician_spirit_reservation_+%_final_for_permanent_buffs', -50]]}
LINES = {'lord': ['12% increased Reservation Efficiency of Minion Skills'],
         'ease': ['Equipment and Skill Gems have 10% reduced Attribute Requirements']}
STEPS = [{'id': 's%d' % i} for i in range(6)]
SKILLS = [
    {'id': 'skill-spark', 'kind': 'skill', 'title': 'Искра (Spark)', 'need': 's0', 'until': 's1', 'gemFrom': 1},
    {'id': 'skill-sniper', 'kind': 'skill', 'title': 'Скелет-снайпер (Skeletal Sniper)', 'need': 's1', 'gemFrom': 1},
    {'id': 'gem3-sniper', 'kind': 'gem', 'part': 'level', 'title': '3', 'for': 'skill-sniper', 'need': 's2'},
    {'id': 'sceptre', 'slot': 'weapon', 'title': 'Гремящий скипетр (Rattling Sceptre)'},
    {'id': 'skill-warrior', 'kind': 'skill', 'title': 'Скелет-воин (Skeletal Warrior)', 'need': 's1', 'grantedBy': 'sceptre'},
    {'id': 'skill-conv', 'kind': 'skill', 'title': 'Оздоровление (Convalescence)', 'need': 's2', 'until': 's4', 'gemFrom': 4},
    {'id': 'sup-clarity', 'kind': 'support', 'title': 'Ясность I (Clarity I)', 'for': 'skill-conv', 'part': 'mana', 'need': 's2'},
    {'id': 'sup-clarity2', 'kind': 'support', 'title': 'Ясность II (Clarity II)', 'for': 'skill-conv', 'part': 'mana', 'need': 's4'},
    {'id': 'skill-kelari', 'kind': 'skill', 'title': 'Келари (Kelari)', 'need': 's3'},
    {'id': 'skill-spectre', 'kind': 'skill', 'title': 'Призрак: Подвижник (Spectre: Powered Zealot)', 'need': 's5', 'gemFrom': 7},
]
PLAN = {'steps': STEPS, 'slots': [{'id': 'weapon', 'name': 'Оружие', 'gear': 'Sceptre'}, {'id': 'body', 'name': 'Нательный доспех'}],
        'stages': [{'id': 'a', 'name': 'Кампания', 'tree': 'early', 'stats': {'order': ['spirit'], 'sum': ['str', 'int'], 'tie': []}},
                   {'id': 'b', 'from': 's3', 'name': 'После', 'tree': 'late', 'stats': {'order': ['spirit'], 'sum': [], 'tie': []}}],
        'tree': {'phases': [{'id': 'early', 'name': 'Ранняя', 'nodes': [{'id': 'ease'}]},
                            {'id': 'late', 'name': 'Поздняя', 'nodes': [{'id': 'lord'}, {'id': 'ease'}]}]},
        'goals': SKILLS}


def catalog():
    cat = copy.deepcopy(th.test_itemstats.CAT)
    cat['gems'] = copy.deepcopy(GEMS)
    cat['rules'] = copy.deepcopy(RULES)
    st = cat['stats']['stats']
    st['spirit']['limit'] = 'reserve'
    st['str']['limit'] = 'require'
    st['int'] = {'ids': ['int'], 'local': [], 'limit': 'require'}
    cat['stats']['order'].append('int')
    cat['bases']['Armours/Body/Plate']['req'] = {'level': 33, 'str': 54}
    return cat


def plan_with(**changes):
    """План с правками целей: {id цели: {поле: значение}} (None — убрать поле)."""
    goals = []
    for g in copy.deepcopy(SKILLS):
        for k, v in (changes.get(g['id']) or {}).items():
            if v is None:
                g.pop(k, None)
            else:
                g[k] = v
        goals.append(g)
    return dict(PLAN, goals=goals)


class SpiritTest(unittest.TestCase):
    def setUp(self):
        self.cat = catalog()

    def at(self, pos, plan=PLAN, **kw):
        return limits.Prep(self.cat, plan, LINES, VALUES).at(pos, **kw)

    def test_limit_is_what_the_skills_in_use_reserve(self):
        """Дух нужен ровно в том количестве, которое занимают умения шага (окно от «Надеть» до «Снять»): цена из данных игры
        на уровне камня шага — запланированном (ступень «уровень N» со сроком не позже шага, иначе стартовый)."""
        s1 = self.at(1)['spirit']
        self.assertEqual((s1['kind'], s1['value'], [p['goal'] for p in s1['parts']]), ('reserve', 90, ['skill-sniper']))
        self.assertEqual((s1['parts'][0]['level'], s1['parts'][0]['levelBy']), (1, 'plan'))
        # шаг 2: снайпер — 3-й уровень камня (50), «Оздоровление» — одна цена на все уровни, и его камень поддержки сам
        # занимает дух
        s2 = self.at(2)['spirit']
        self.assertEqual(s2['value'], 50 + 30 + 10)
        self.assertEqual([(p['goal'], p['by'], p['spirit']) for p in s2['parts']],
                         [('skill-sniper', 'game', 50), ('skill-conv', 'game', 30), ('sup-clarity', 'support', 10)])
        # искра дух не занимает; скелеты-воины скипетра — два бесплатных, по умолчанию их два: ничего
        self.assertNotIn('skill-spark', [p['goal'] for p in self.at(0)['spirit']['parts']])
        self.assertEqual(self.at(0)['spirit']['value'], 0)

    def test_reservation_efficiency_of_the_tree(self):
        """«Эффективность резерва» узлов дерева: занято = цена / (1 + эффективность / 100), вверх до целого; только у умений с
        нужной меткой (приспешники). Множитель резерва («Persistent Buffs have 50% less») — у постоянных баффов."""
        cat = self.cat
        p = limits.Prep(cat, plan_with(**{'skill-kelari': {'spiritCost': 60}}), LINES, VALUES)
        s3 = p.at(3)['spirit']
        sniper = next(x for x in s3['parts'] if x['goal'] == 'skill-sniper')
        self.assertEqual((sniper['base'], sniper['eff'], sniper['spirit']), (50, 12, 45))     # 50 / 1,12 = 44,6 -> 45
        conv = next(x for x in s3['parts'] if x['goal'] == 'skill-conv')
        self.assertNotIn('eff', conv)                       # не приспешник
        # цена автора — как пишет игра у умения: эффективность к ней не применяется
        self.assertEqual(next(x for x in s3['parts'] if x['goal'] == 'skill-kelari')['spirit'], 60)
        self.assertEqual(s3['value'], 45 + 30 + 10 + 60)
        # узлы героя на забеге вместо версии дерева этапа: «Persistent Buffs have 50% less Reservation»
        s = p.at(3, nodes=['tact'])['spirit']
        self.assertEqual({x['goal']: x['spirit'] for x in s['parts']}, {'skill-sniper': 50, 'skill-conv': 15, 'sup-clarity': 10,
                                                                        'skill-kelari': 60})

    def test_gem_level_known_from_the_run_wins(self):
        """Уровень камня — какой у героя по забегу, если программа его знает (отмеченная ступень), иначе запланированный."""
        s = self.at(2, levels={'skill-sniper': 5})['spirit']
        sniper = s['parts'][0]
        self.assertEqual((sniper['level'], sniper['levelBy'], sniper['spirit']), (5, 'run', 37))

    def test_unknown_cost_makes_the_limit_unknown(self):
        """Умение по данным игры занимает дух, а числа нет ни в данных (джинн), ни у автора: предел не известен — стат
        считается без предела. Камень-заготовка призрака (число в данных — заготовки, цену задаёт связанный монстр) — тоже.
        Автор вписал цену — она и считается."""
        s3 = self.at(3)['spirit']
        self.assertIsNone(s3['value'])
        self.assertEqual(s3['unknown'], [{'goal': 'skill-kelari', 'what': 'Келари (Kelari)'}])
        s5 = self.at(5, plan=plan_with(**{'skill-kelari': {'spiritCost': 60}}))['spirit']
        self.assertEqual([u['goal'] for u in s5['unknown']], ['skill-spectre'])
        both = plan_with(**{'skill-kelari': {'spiritCost': 60}, 'skill-spectre': {'spiritCost': 50}})
        s5 = self.at(5, plan=both)['spirit']
        self.assertEqual((s5['value'], s5['unknown']), (45 + 60 + 50, []))
        # ноль — тоже ответ автора: умение дух не занимает
        zero = plan_with(**{'skill-kelari': {'spiritCost': 0}})
        self.assertEqual(self.at(3, plan=zero)['spirit']['value'], 45 + 30 + 10)
        self.assertIsNone(limits.value(self.at(3), 'spirit'))
        self.assertEqual(limits.value(self.at(2), 'spirit'), 90)

    def test_a_support_in_one_socket_is_the_last_one_inserted(self):
        """Камни поддержки одного гнезда (part) сменяют друг друга: в ходу последний вставленный к шагу; снимают их вместе
        с умением."""
        p = limits.Prep(self.cat, plan_with(**{'skill-kelari': {'spiritCost': 0}}), LINES, VALUES)
        self.assertEqual([(x['goal'], x['spirit']) for x in p.at(4)['spirit']['parts'] if x['by'] == 'support'], [('sup-clarity2', 20)])
        # «Оздоровление» снято вместе с поддержками; ноль, вписанный автором (Келари), виден в составе
        self.assertEqual([(x['goal'], x['spirit']) for x in p.at(5)['spirit']['parts']], [('skill-sniper', 45), ('skill-kelari', 0)])

    def test_stage_limits_for_the_editor(self):
        """Редактор («Этапы»): на этапе — больше всего по его шагам и шаг, где так; не известен хоть на одном шаге — не
        известен."""
        st = limits.Prep(self.cat, PLAN, LINES, VALUES).stages()
        self.assertEqual((st['a']['spirit']['value'], st['a']['spirit']['step']), (90, 's1'))
        self.assertIsNone(st['b']['spirit']['value'])
        self.assertEqual(st['b']['spirit']['unknown'][0]['goal'], 'skill-kelari')

    def test_skill_view_tells_where_the_author_writes_the_cost(self):
        """«Умения»: цена из данных игры — справкой (на самом высоком уровне камня, какой план называет); поле «Дух» —
        только где цены в данных нет; need — цены нет и у автора."""
        v = limits.skills(self.cat, PLAN)
        # many — каждый приспешник занимает свою цену (строка «Сколько»), count — сколько их ставит игра
        self.assertEqual(v['skill-sniper'], {'game': [90, 65, 50, 41, 37], 'level': 3, 'at': 50, 'paid': 1, 'many': True, 'count': 1})
        self.assertEqual(v['skill-conv'], {'game': 30, 'at': 30, 'paid': 1})
        self.assertEqual(v['skill-warrior'], {'game': [60, 44, 33], 'free': 2, 'paid': 0, 'many': True, 'count': 2})
        self.assertEqual(v['skill-kelari'], {'game': None, 'field': True, 'need': True})
        self.assertEqual(v['skill-spectre'], {'game': None, 'field': True, 'need': True, 'many': True, 'count': 1})
        self.assertNotIn('skill-spark', v)
        # вписал — поле остаётся (его можно исправить), замечания нет
        self.assertEqual(limits.skills(self.cat, plan_with(**{'skill-kelari': {'spiritCost': 60}}))['skill-kelari'],
                         {'game': None, 'field': True, 'need': False})
        # умения нет в данных игры: поле есть, замечания нет — что оно занимает дух, программа не знает
        odd = dict(PLAN, goals=PLAN['goals'] + [{'id': 'skill-own', 'kind': 'skill', 'title': 'Своё умение', 'need': 's1'}])
        self.assertEqual(limits.skills(self.cat, odd)['skill-own'], {'game': None, 'field': True, 'need': False})
        self.assertEqual(self.at(1, plan=odd)['spirit']['value'], 90)

    def test_how_many_minions(self):
        """«Сколько»: у умения, где каждый приспешник занимает свою цену (MultipleReservation), — число автора (minions), без
        него — как ставит игра; цена — за каждого, бесплатные — не в счёт. Цена автора у такого умения — за одного."""
        two = plan_with(**{'skill-sniper': {'minions': 2}})
        s1 = self.at(1, plan=two)['spirit']
        self.assertEqual((s1['value'], s1['parts'][0]['paid'], s1['parts'][0]['base']), (180, 2, 90))
        spectre = plan_with(**{'skill-kelari': {'spiritCost': 0}, 'skill-spectre': {'spiritCost': 50, 'minions': 2}})
        part = next(x for x in self.at(5, plan=spectre)['spirit']['parts'] if x['goal'] == 'skill-spectre')
        self.assertEqual((part['spirit'], part['paid'], part['by']), (100, 2, 'author'))
        # у джинна число приспешников не спрашивают (одна цена на умение): minions не действует
        djinn = plan_with(**{'skill-kelari': {'spiritCost': 60, 'minions': 3}})
        self.assertEqual(next(x for x in self.at(3, plan=djinn)['spirit']['parts'] if x['goal'] == 'skill-kelari')['spirit'], 60)
        # скелетов-воинов скипетра три: два бесплатных, третий — по уровню камня умения вещи, а его план не знает — нужна цена
        three = plan_with(**{'skill-warrior': {'minions': 3}})
        self.assertEqual([u['goal'] for u in self.at(1, plan=three)['spirit']['unknown']], ['skill-warrior'])
        self.assertEqual(limits.skills(self.cat, three)['skill-warrior'],
                         {'game': [60, 44, 33], 'free': 2, 'paid': 1, 'field': True, 'need': True, 'many': True, 'count': 2})

    def test_evaluation_limit_is_the_most_needed_until_the_stage_ends(self):
        """Предел для оценки (ahead) — наибольшая потребность от шага до конца этапа: на «Берегу реки» дух уже нужен
        снайперу, который придёт на этом же этапе; на шагах впереди уровень камня — не ниже запланированного. Предел того,
        что в ходу на самом шаге (at), — для предупреждения «умениям не хватит»."""
        p = limits.Prep(self.cat, PLAN, LINES, VALUES)
        self.assertEqual(p.at(0)['spirit']['value'], 0)
        a0 = p.ahead(0)['spirit']
        self.assertEqual((a0['value'], a0['step']), (90, 's1'))
        # герой по забегу — со снайпером 2-го уровня: сейчас 65; на s2 план — 3-й уровень: 50 + 30 + 10 = 90
        a1 = p.ahead(1, levels={'skill-sniper': 2})['spirit']
        self.assertEqual((p.at(1, levels={'skill-sniper': 2})['spirit']['value'], a1['value'], a1['step']), (65, 90, 's2'))
        # этап «После» (с s3): Келари без цены — не известен ни на одном его шаге
        self.assertIsNone(p.ahead(3)['spirit']['value'])
        # редактор: у этапа — то же, что ahead у его первого шага
        self.assertEqual(p.stages()['a']['spirit']['value'], a0['value'])

    def test_build_check_says_it_at_the_skill(self):
        """«Проверка билда»: у умения, которое занимает дух, а цены нет нигде, — замечание «не указано» у самого умения."""
        found = buildcheck.spirit_findings(self.cat, PLAN)
        self.assertEqual([(f['kind'], f['level'], f['tab'], f['goal']) for f in found],
                         [('choice', 'bad', 'gems', 'skill-kelari'), ('choice', 'bad', 'gems', 'skill-spectre')])
        self.assertEqual(found[0]['text'], 'Сколько духа занимает умение — не указано: в данных игры этого нет')
        done = plan_with(**{'skill-kelari': {'spiritCost': 60}, 'skill-spectre': {'spiritCost': 50}})
        self.assertEqual(buildcheck.spirit_findings(self.cat, done), [])

    def test_unique_item_skill_of_the_same_name_keeps_the_gem_cost(self):
        """Камень и умение, которое под тем же именем даёт уникальная вещь («Дарует умение: Истощающее присутствие»; так же
        три «Глашатая»): у вещи числа резерва в данных нет (reserve.unknown), у камня — 30. Цена — камня, в каком порядке ни
        лежали бы записи; замечания «не указано» нет (их план «hc-ssf-lich», 2026-12-08)."""
        aura = ['Buff', 'HasReservation', 'Aura', 'Persistent']
        gem = {'name': 'Withering Presence', 'type': 'active', 'level': 4, 'req': {'int': 100}, 'spirit': [30],
               'reserve': {'types': aura}}
        unique = {'name': 'Withering Presence', 'type': 'active', 'level': 0, 'req': {},
                  'reserve': {'types': aura, 'count': 1, 'unknown': True}}
        plan = dict(PLAN, goals=[{'id': 'skill-wp', 'kind': 'skill', 'title': 'Истощающее присутствие (Withering Presence)',
                                  'need': 's1', 'gemFrom': 4}])
        for order in ((('SkillGemWitheringPresence', gem), ('UniqueSkillGemWitheringPresence', unique)),
                      (('UniqueSkillGemWitheringPresence', unique), ('SkillGemWitheringPresence', gem))):
            cat = catalog()
            cat['gems'].update(copy.deepcopy(dict(order)))
            self.assertEqual(limits.skills(cat, plan)['skill-wp'], {'game': 30, 'at': 30, 'paid': 1})
            self.assertEqual(buildcheck.spirit_findings(cat, plan), [])
            self.assertEqual(limits.Prep(cat, plan, LINES, VALUES).at(1)['spirit']['value'], 30)


class Beasts:
    """План с двумя приручёнными зверями и каталог с их долями духа — для тестов ниже."""
    SHARE = {'Plague Harvester': 42.3, 'Mighty Silverfist': 47.4, 'Huge Beast': 60.0}
    BOND, KIN = 'reservation_efficiency_+%_of_companion_skills', 'keystone_2_companions'
    TREE = {'bond': [[BOND, 33]], 'kin': [[KIN, 1]]}
    GOALS = [{'id': 'skill-conv', 'kind': 'skill', 'title': 'Оздоровление (Convalescence)', 'need': 's0', 'gemFrom': 4},
             {'id': 'skill-reaper', 'kind': 'skill', 'title': 'Компаньон: Чумная жнейка (Companion: Plague Harvester)', 'need': 's1', 'gemFrom': 7,
              'spiritCost': 39},
             {'id': 'skill-fist', 'kind': 'skill', 'title': 'Компаньон: Могучий Седой кулак (Companion: Mighty Silverfist)', 'need': 's2',
              'gemFrom': 7, 'spiritCost': 44}]

    def setUp(self):
        self.cat = catalog()
        self.cat['gems']['SkillGemSummonBeast'] = {
            'name': 'Companion: {0}', 'type': 'active', 'level': 0, 'req': {'dex': 100},
            'reserve': {'types': ['Minion', 'CreatesMinion', 'HasReservation', 'Persistent', 'Companion'], 'count': 1, 'unknown': True,
                        'share': dict(self.SHARE)}}
        rule = self.cat['rules']['reservation']
        rule['efficiency'][self.BOND] = ['Companion']
        rule['moreEfficiency'] = {self.KIN: [[30, ['Companion']], [-20, ['!Companion']]]}

    def plan(self, *more, tree=('bond', 'kin'), **changes):
        """План с двумя зверями: more — ещё цели, changes — правки целей ({id: {поле: значение или None}})."""
        goals = [{k: v for k, v in dict(g, **(changes.get(g['id'].replace('skill-', '')) or {})).items() if v is not None} for g in self.GOALS]
        phases = [{'id': x, 'name': x, 'nodes': [{'id': n} for n in tree]} for x in ('early', 'late')]
        return dict(PLAN, goals=goals + list(more), tree={'phases': phases})

    def prep(self, *more, **kw):
        return limits.Prep(self.cat, self.plan(*more, **kw), LINES, self.TREE)

    def said(self, lim):
        return lim['value'], {p['goal'].replace('skill-', ''): p['spirit'] for p in lim['parts']}


class BeastTest(Beasts, unittest.TestCase):
    """Приручённый зверь занимает долю всего духа героя, а не число (№ 80, их случай 29.12.2026): 47,4% у «Могучего Седого кулака
    (Mighty Silverfist)» и 42,3% у «Чумной жнейки (Plague Harvester)». С эффективностью удержания 72,9% («Верное товарищество (Trusted
    Kinship)» и 33% малых узлов) — 27,4% и 24,5%: рядом с умением на 38 духа нужно 79, а у героя с 237 духа занято 161."""

    def test_the_least_spirit_that_is_enough(self):
        """Предел духа со зверями — наименьший дух T, которого хватает: T ≥ прочие умения + T × доли. 30 / 0,8 = 37,5, вверх — 38;
        38 / (1 − 0,42300 / 1,729 − 0,474 / 1,729) = 78,97 — 79. Части в сумме дают его же, у зверя видна и доля."""
        p = self.prep()
        self.assertEqual([self.said(p.at(n)['spirit']) for n in range(3)],
                         [(38, {'conv': 38}), (51, {'conv': 38, 'reaper': 13}), (79, {'conv': 38, 'reaper': 19, 'fist': 22})])
        self.assertEqual({x['goal']: (x['by'], x.get('share')) for x in p.at(2)['spirit']['parts']},
                         {'skill-conv': ('game', None), 'skill-reaper': ('game', 24.5), 'skill-fist': ('game', 27.4)})
        # с этим духом и с любым большим хватает всем, с меньшим на единицу — нет
        rows = [(g, (), p.cost(g, 2, ['bond', 'kin'])) for g in p.skills]
        need = lambda spirit: p.counted(rows, ['bond', 'kin'], spirit)[0]       # noqa: E731
        self.assertGreater(need(78), 78)
        self.assertEqual([t for t in range(79, 400) if need(t) > t], [])
        # узлов нет — доли целиком: 30 / (1 − 0,897) = 291,3
        self.assertEqual(p.at(2, nodes=[])['spirit']['value'], 292)

    def test_what_the_beasts_take_from_this_hero(self):
        """У героя автора 237 духа: звери занимают 65 и 58, «Прожорливый рой» — 38 (здесь на его месте «Оздоровление»), вместе — 161."""
        p = self.prep()
        rows = [(g, (), p.cost(g, 2, ['bond', 'kin'])) for g in p.skills]
        total, parts, unknown = p.counted(rows, ['bond', 'kin'], 237)
        self.assertEqual((total, [x['spirit'] for x in parts], unknown), (161, [38, 58, 65], []))
        # новому зверю нужно столько, сколько он займёт у этого героя; долю говорит share, у прочих умений её нет
        conv, reaper, fist = p.skills
        self.assertEqual([p.price(g, 7, ['bond', 'kin'], 237) for g in (conv, reaper, fist)], [38, 58, 65])
        self.assertEqual([p.share(g, ['bond', 'kin']) for g in (conv, reaper, fist)], [None, 24.5, 27.4])
        self.assertEqual([p.share(g, []) for g in (conv, reaper, fist)], [None, 42.3, 47.4])

    def test_what_the_window_names_when_there_is_not_enough(self):
        """Зверя, которого ещё нет, F2 оценивает по герою: 30 духа заняты, и чтобы он встал, нужно 52 — тогда он займёт 22. Доля
        нынешних 40 — 17: герой прибавил бы их и всё равно остался бы без зверя."""
        p = self.prep(tree=())
        view = {'holders': [{'id': 'skill:skill-conv', 'base': {'have': {'title': '1'}}}]}
        says = lambda spirit, row='skill-reaper': p.joins([], view, {'id': 'skill:' + row}, 7, spirit)      # noqa: E731
        self.assertEqual([says(n) for n in (0, 30, 40, 51, 52, 300)], [22, 22, 22, 22, 0, 0])
        # звери вместе занимают весь дух — встать не сможет никогда: называем долю нынешнего
        view['holders'].append({'id': 'skill:skill-fist', 'base': {'have': {'title': '1'}}})
        p.gem['skill-reaper']['reserve']['share']['Plague Harvester'] = 60.0
        self.assertEqual(says(100), 60)

    def test_the_number_of_the_author_does_not_matter(self):
        """Число, вписанное рукой, план хранит, но доля игры важнее: что бы ни было вписано, ответ один, и поля «Дух» у зверя нет."""
        want = self.said(self.prep().at(2)['spirit'])
        for cost in (None, 0, 5, 300):
            p = self.prep(reaper={'spiritCost': cost}, fist={'spiritCost': cost})
            self.assertEqual(self.said(p.at(2)['spirit']), want, cost)
            self.assertEqual({k: v for k, v in limits.skills(self.cat, p.plan).items() if k != 'skill-conv'},
                             {'skill-reaper': {'game': None, 'share': 42.3}, 'skill-fist': {'game': None, 'share': 47.4}}, cost)
            self.assertEqual(buildcheck.spirit_findings(self.cat, p.plan), [], cost)

    def test_a_beast_the_game_data_do_not_know(self):
        """Доля не известна — всё как было: число автора, а без него предел не известен и «Умения» просят его вписать."""
        title = 'Компаньон: Свой зверь (Companion: Homebrew Beast)'
        p = self.prep(fist={'title': title})
        s = p.at(2)['spirit']
        self.assertEqual(next((x['by'], x['base'] if 'base' in x else x['spirit']) for x in s['parts'] if x['goal'] == 'skill-fist'), ('author', 44))
        self.assertEqual(s['value'], 109)               # (38 + 44) / (1 − 0,24465) = 108,6
        self.assertEqual(limits.skills(self.cat, p.plan)['skill-fist'], {'game': None, 'field': True, 'need': False})
        p = self.prep(fist={'title': title, 'spiritCost': None})
        self.assertEqual((p.at(2)['spirit']['value'], [x['goal'] for x in p.at(2)['spirit']['unknown']]), (None, ['skill-fist']))
        self.assertEqual(limits.skills(self.cat, p.plan)['skill-fist'], {'game': None, 'field': True, 'need': True})
        # каталог прежней версии долей не знает ни у кого
        del self.cat['gems']['SkillGemSummonBeast']['reserve']['share']
        self.assertEqual(self.said(self.prep().at(2)['spirit']), (38 + 39 + 44, {'conv': 38, 'reaper': 39, 'fist': 44}))

    def test_beasts_that_take_everything(self):
        """Доли вместе — весь дух или больше: сколько его ни дай, не хватит. Предела числом нет, но это не «цена не известна»."""
        huge = {'id': 'skill-huge', 'kind': 'skill', 'title': 'Компаньон: Громада (Companion: Huge Beast)', 'need': 's2', 'gemFrom': 7}
        p = self.prep(huge, tree=())
        s = p.at(2)['spirit']
        self.assertEqual((s['value'], s['unknown'], [x.get('share') for x in s['parts']]), (None, [], [None, 42.3, 47.4, 60.0]))
        self.assertIsNone(limits.value({'spirit': s}, 'spirit'))
        # у героя, чей дух известен, — сколько займут: 30 + 149,7% от 100
        rows = [(g, (), p.cost(g, 2, [])) for g in p.skills]
        self.assertEqual(p.counted(rows, [], 100)[0], 180)

    def test_supports_of_a_beast(self):
        """Камень поддержки, что сам занимает дух, прибавляет число, а камень с множителем удержания увеличивает и долю."""
        self.cat['gems'].update({'Hulk': {'name': 'Hulking Minions', 'type': 'support', 'level': 1, 'req': {}, 'reserveMult': 130}})
        sup = lambda gid, title: {'id': gid, 'kind': 'support', 'title': title, 'for': 'skill-fist', 'need': 's2'}     # noqa: E731
        p = self.prep(sup('sup-clear', 'Ясность I (Clarity I)'), sup('sup-hulk', 'Громадные приспешники (Hulking Minions)'))
        total, parts, _ = p.counted([(p.skills[2], p.supports_at(p.skills[2], 2), p.cost(p.skills[2], 2, []))], [], 100)
        # (47,4% + 10) × 1,3 от 100 духа — 74,62, вверх; прибавку множителя несёт сам камень
        self.assertEqual((total, [(x['goal'], x.get('share')) for x in parts]),
                         (75, [('skill-fist', 47.4), ('sup-clear', None), ('sup-hulk', 14.2)]))

    def test_whole(self):
        """Счёт по долям сам по себе: наименьший дух — ровно тот, с которого хватает, каким бы ни был состав."""
        half = Fraction(1, 2)
        self.assertEqual(limits.whole([(1, [38]), (1, [0])], [[0], [half]]), (76, [[38], [38]]))
        self.assertEqual(limits.whole([(1, [38]), (1, [0])], [[0], [half]], 100), (88, [[38], [50]]))
        self.assertEqual(limits.whole([(1, [38]), (1, [0])], [[0], [Fraction(1)]]), (None, [[38], [0]]))
        for flat in (0, 1, 30, Fraction(75, 2), Fraction(1001, 10)):
            for part in (Fraction(1, 7), Fraction(423, 1729), Fraction(897, 1000), Fraction(99, 100)):
                rows, shares = [(1, [Fraction(flat)]), (1, [0])], [[0], [part]]
                total, ints = limits.whole(rows, shares)
                self.assertEqual((sum(map(sum, ints)), limits.whole(rows, shares, total)[0]), (total, total), (flat, part))
                if total:
                    self.assertGreater(limits.whole(rows, shares, total - 1)[0], total - 1, (flat, part))


class ComingTest(Beasts, unittest.TestCase):
    """Шаг впереди: дух его умений — у героя, который к нему дошёл (Prep.coming). Второго зверя план зовёт уже с «Верным товариществом», а
    сейчас узла у героя нет: по нынешним узлам предел просил бы 292 духа, хотя к тому шагу хватит 79."""
    QUEST = {'id': 'quest', 'title': 'Задание: +2 очка', 'need': 's1', 'reward': 'passive_points'}

    def walk(self, zones, *more, **kw):
        p = self.prep(*more, **kw)
        p.zone = zones
        return p

    def test_the_tree_grows_on_the_way(self):
        p = self.walk([10, 11, 12, 12, 12, 12], tree=('a', 'bond', 'kin', 'z'))
        self.assertEqual([p.points(n) for n in (0, 1, 2)], [9, 10, 11])
        # с шага s0 до s2 прибавится два очка: у героя взят «a» — дальше по дереву «bond» и «kin»; снятый со своего плана узел остаётся
        self.assertEqual(p.coming(2, ['a'], 0), ['a', 'bond', 'kin'])
        self.assertEqual(p.coming(2, ['own'], 0), ['own', 'a', 'bond'])
        a = p.ahead(0, nodes=['a'])['spirit']
        self.assertEqual((a['value'], a['step']), (79, 's2'))
        # на самом шаге — только взятые: там предел предупреждает о том, что есть сейчас
        self.assertEqual(p.at(2, nodes=['a'])['spirit']['value'], 292)
        self.assertEqual(p.ahead(2, nodes=['a'])['spirit']['value'], 292)

    def test_not_all_the_tree_at_once(self):
        """Дерево этапа целиком взять нельзя: «Верное товарищество» остальным умениям духа прибавляет, а до него ещё далеко."""
        p = self.walk([10, 10, 10, 10, 10, 10], reaper={'need': 's5'}, fist={'need': 's5'})
        self.assertEqual(p.coming(1, [], 0), [])
        self.assertEqual(p.ahead(0, nodes=[])['spirit']['value'], 30)
        self.assertEqual(p.at(1)['spirit']['value'], 38)                 # по плану — дерево этапа целиком, как у «Этапов»

    def test_points_of_quests(self):
        """Очки за задания маршрута — по два, с шага, к которому план их делает; уровень зон не известен — очков за уровни нет."""
        p = self.walk([5, 5, 5, 5, 5, 5], self.QUEST, tree=('a', 'bond', 'kin'))
        self.assertEqual([p.points(n) for n in (0, 1, 2)], [4, 6, 6])
        self.assertEqual(p.coming(2, ['a'], 0), ['a', 'bond', 'kin'])
        p = self.walk([None] * 6, tree=('a', 'bond', 'kin'))
        self.assertEqual((p.points(0), p.points(5), p.points(99), p.coming(2, ['a'], 0)), (0, 0, 0, ['a']))


class SwapTest(unittest.TestCase):
    """Шаг, на котором план одно умение снимает, а другое ставит (№ 68, их случай 27.12.2026: «Кет · Чумная жнейка» — 165 духа вместо 126):
    вместе старое и новое не стоят, предел — больший из двух наборов."""

    def setUp(self):
        self.cat = catalog()

    def spirit(self, pos, *more, **changes):
        plan = plan_with(**dict({'skill-kelari': {'spiritCost': 0}, 'skill-spectre': {'spiritCost': 0}}, **changes))
        s = limits.Prep(self.cat, dict(plan, goals=plan['goals'] + list(more)), LINES, VALUES).at(pos)['spirit']
        return s['value'], sorted(p['goal'] for p in s['parts'] if p['spirit'])

    def test_the_larger_of_the_two(self):
        # к s2 снайпер занимает 50, «Оздоровление» с «Ясностью I» — 40: снайпера снимают на том же шаге — 50, а не 90
        self.assertEqual(self.spirit(2), (90, ['skill-conv', 'skill-sniper', 'sup-clarity']))
        self.assertEqual(self.spirit(2, **{'skill-sniper': {'until': 's2'}}), (50, ['skill-sniper']))
        # новое дороже старого — его набор
        self.assertEqual(self.spirit(2, **{'skill-sniper': {'until': 's2'}, 'sup-clarity': {'title': 'Ясность II (Clarity II)'},
                                           'skill-conv': {'title': 'Чары: 60 (Costly)', 'spiritCost': 60}}), (80, ['skill-conv', 'sup-clarity']))

    def test_what_stays_is_in_both(self):
        stay = {'id': 'skill-stay', 'kind': 'skill', 'title': 'Чары: 7 (Steady)', 'need': 's0', 'spiritCost': 7}
        self.assertEqual(self.spirit(2, stay, **{'skill-sniper': {'until': 's2'}}), (57, ['skill-sniper', 'skill-stay']))
        self.assertEqual(self.spirit(3, stay, **{'skill-sniper': {'until': 's2'}}), (47, ['skill-conv', 'skill-stay', 'sup-clarity']))
        # на s3 снайпера (45) сменяет Келари (60), «Оздоровление» с «Ясностью» (40) остаётся
        self.assertEqual(self.spirit(3, **{'skill-sniper': {'until': 's3'}, 'skill-kelari': {'spiritCost': 60}}), (100, [
            'skill-conv', 'skill-kelari', 'sup-clarity']))

    def test_only_taken_off_or_only_put(self):
        """На шаге только снимают или только ставят — в счёт всё, как раньше: пока не снято, оно занимает."""
        early = {'skill-kelari': {'need': 's1', 'spiritCost': 60}}
        self.assertEqual(self.spirit(3, **dict(early, **{'skill-sniper': {'until': 's3'}})), (145, [
            'skill-conv', 'skill-kelari', 'skill-sniper', 'sup-clarity']))
        self.assertEqual(self.spirit(3, **{'skill-kelari': {'spiritCost': 60}})[0], 145)

    def test_a_support_of_the_skill_that_leaves(self):
        """«Ясность II» план вставляет в «Оздоровление» на том же шаге, где снимает его само: сменить она никого не может, в счёт — как
        раньше, вместе с умением."""
        self.assertEqual(self.spirit(4), (45 + 30 + 20, ['skill-conv', 'skill-sniper', 'sup-clarity2']))

    def test_a_support_gem_instead_of_another(self):
        """То же с камнями поддержки, что сами занимают дух: одну «Ясность» снимают, другую на том же шаге вставляют — в другое гнездо."""
        gone = {'sup-clarity': {'until': 's3', 'part': None}, 'sup-clarity2': {'need': 's3', 'part': None}}
        self.assertEqual(self.spirit(3, **gone), (45 + 30 + 20, ['skill-conv', 'skill-sniper', 'sup-clarity2']))
        self.assertEqual(self.spirit(3, **{'sup-clarity': {'part': None}, 'sup-clarity2': {'need': 's3', 'part': None}})[0], 45 + 30 + 30)

    def test_unknown_in_either_set(self):
        """Цены нет у снимаемого или у нового — предел шага не известен, как и был."""
        for gid, field in (('skill-sniper', 'until'), ('skill-new', 'need')):
            odd = {'id': 'skill-odd', 'kind': 'skill', 'title': 'Призрак: Подвижник (Spectre: Powered Zealot)', 'need': 's0', field: 's2', 'gemFrom': 7}
            self.assertIsNone(self.spirit(2, odd, **({'skill-sniper': {'until': 's2'}} if field == 'need' else {}))[0], gid)

    def test_for_items_too(self):
        """Предел для оценки (ahead) до такого шага — без лишнего: 90 требует снайпер на s1, а не 50 + 30 + 10 на s2."""
        plan = plan_with(**{'skill-sniper': {'until': 's2'}, 'sup-clarity': {'title': 'Ясность II (Clarity II)'}})
        a = limits.Prep(self.cat, plan, LINES, VALUES).ahead(2)['spirit']
        self.assertEqual((a['value'], a['step']), (50, 's2'))


class RequireTest(unittest.TestCase):
    def setUp(self):
        self.cat = catalog()

    def test_attribute_limit_is_the_highest_requirement(self):
        """Атрибуты — сколько требуют камни умений шага на их уровне и названные базы вещей: наибольшее требование (не
        сумма); «на N% меньше требований» дерева снижает каждое. На забеге — и надетое."""
        plan = dict(PLAN, goals=PLAN['goals'] + [{'id': 'plate', 'slot': 'body', 'title': 'Полные латы (Full Plate)', 'need': 's2'}],
                    tree={'phases': [{'id': 'early', 'nodes': []}, {'id': 'late', 'nodes': []}]})
        p = limits.Prep(self.cat, plan, LINES, VALUES)
        s2 = p.at(2)
        # интеллект: снайпер 3-го уровня — 14, «Оздоровление» 4-го — 21 (больше всего), искра уже снята
        self.assertEqual((s2['int']['kind'], s2['int']['value']), ('require', 21))
        self.assertEqual([(x['goal'], x['need']) for x in s2['int']['parts']], [('skill-conv', 21), ('skill-sniper', 14)])
        self.assertEqual((s2['str']['value'], s2['str']['parts'][0]['by']), (54, 'item'))
        # дерево: «Equipment and Skill Gems have 10% reduced Attribute Requirements» — 21 → 19, 54 → 49
        eased = p.at(2, nodes=['ease'])
        self.assertEqual((eased['int']['value'], eased['str']['value'], eased['str']['ease']), (19, 49, 10))
        # надетое на забеге: сапоги требуют 60 силы — предел 60
        self.assertEqual(p.at(2, nodes=[], worn=[('Сапоги', {'str': 60})])['str']['value'], 60)
        # ничего не требует — предел 0: всё сверх — в «если остальное равно»
        self.assertEqual(p.at(0, nodes=[])['str']['value'], 0)


class CompareTest(th.Base):
    """Сравнение и карточка слота: стат с пределом шага — тем же кодом, что стат с порогом."""

    def setUp(self):
        super().setUp()
        self.cat['stats']['stats']['spirit']['limit'] = 'reserve'
        self.cat['stats']['stats']['str']['limit'] = 'require'
        # как в test_stagelists: доспех требует силы — сила атрибут, этап её считает (attrs)
        self.cat['bases']['Armours/Body/Plate']['req'] = {'level': 33, 'str': 54}
        up = herostats.upgrade_stages(self.cat, STAGED, TREE_LINES)
        self.plan = dict(STAGED, stages=up)
        self.at = herostats.at_step(self.cat, self.plan, 0, TREE_LINES)

    def amulet(self, *lines):
        return text('Амулеты', 'Солнечный амулет', *lines)

    def cmp(self, slot, txt, extra=None, ilvl=70, plan=None, hero=None, lim=None):
        plan = plan or self.at
        return herostats.compare(self.cat, plan, slot, herostats.hero_keys(plan)[slot], self.item(txt), self.worn,
                                 extra or {}, ilvl, hero=hero, limits=lim)

    def line(self, res, sid):
        return next(ln for ln in res['lines'] if ln['id'] == sid)

    def test_spirit_above_the_limit_is_tie(self):
        """Дух в «решают по порядку»: пока у героя его хватает умениям шага и после замены, разница сверх предела — в «если
        остальное равно», и решает то, что ниже (здоровье). Без предела — как прежде: дух решил бы первым."""
        self.wear('amulet', self.amulet('+33 к духу'))
        new = self.amulet('+10 к духу', '+90 к максимуму здоровья')
        extra = {'spirit': 260}            # герой: 260 не с вещей + 33 амулета (+ встроенное амулета)
        lim = {'spirit': {'kind': 'reserve', 'value': 250}}
        before = self.cmp('amulet', new, extra)
        self.assertEqual((before['verdict'], [ln['id'] for ln in before['lines'] if ln.get('decides')]), ('worse', ['spirit']))
        after = self.cmp('amulet', new, extra, lim=lim)
        sp = self.line(after, 'spirit')
        self.assertEqual((sp['cls'], sp['limit'], sp['d'], sp['tie'] < 0), ('over', 250, 0, True))
        self.assertEqual(after['verdict'], 'better')
        self.assertEqual([ln['id'] for ln in after['lines'] if ln.get('decides')], [])
        # строка: «герой 305 → 282 из 250»
        self.assertEqual((sp['hero'] - sp['heroNew'], sp['limit']), (23, 250))

    def test_spirit_dropping_below_the_limit_decides_in_its_group(self):
        """Замена опускает дух ниже предела: часть до предела считается в группе стата — «решают по порядку» — и решает."""
        self.wear('amulet', self.amulet('+33 к духу'))
        new = self.amulet('+10 к духу', '+90 к максимуму здоровья')
        res = self.cmp('amulet', new, {'spirit': 260}, lim={'spirit': {'kind': 'reserve', 'value': 300}})
        sp = self.line(res, 'spirit')
        self.assertEqual((res['verdict'], sp['cls'], bool(sp.get('decides'))), ('worse', 'scarce', True))
        self.assertLess(sp['d'], 0)

    def test_unknown_or_absent_limit_changes_nothing(self):
        """Предел не известен (value None) или не передан (так сравнение зовёт крафт) — как прежде: без предела."""
        self.wear('amulet', self.amulet('+33 к духу'))
        new = self.amulet('+10 к духу', '+90 к максимуму здоровья')
        base = self.cmp('amulet', new, {'spirit': 260})
        for lim in (None, {}, {'spirit': {'kind': 'reserve', 'value': None, 'parts': [], 'unknown': [{'goal': 'x'}]}}):
            self.assertEqual(self.cmp('amulet', new, {'spirit': 260}, lim=lim), base)
        self.assertNotIn('limit', self.line(base, 'spirit'))

    def test_attribute_limit_counts_with_the_heros_attributes(self):
        """Атрибут с пределом: число героя — как считает wearcheck (сумма числом × повышение дерева), с вещью и после
        замены; сверх наибольшего требования — в «если остальное равно». Без модели героя атрибуты героя не узнать —
        предела нет."""
        self.wear('body', th.body('+20 к силе', armour=300))
        new = th.body('+5 к силе', '+30 к максимуму здоровья', armour=300)
        hero = heromodel.context(self.cat, {}, [], [], 30, {'str': 80}, attr_parts={'str': (80, 0)})
        lim = {'str': {'kind': 'require', 'value': 54}}
        res = self.cmp('body', new, hero=hero, lim=lim)
        st = self.line(res, 'str')
        self.assertEqual((st['hero'], st['heroNew'], st['limit'], st['cls'], st['d']), (80, 65, 54, 'over', 0))
        self.assertLess(st['tie'], 0)
        # ниже требования: 80 → 50 при пределе 54 — до предела считается в группе стата
        weak = th.body('+30 к максимуму здоровья', armour=300)
        hero2 = heromodel.context(self.cat, {}, [], [], 30, {'str': 70}, attr_parts={'str': (70, 0)})
        st2 = self.line(self.cmp('body', weak, hero=hero2, lim=lim), 'str')
        self.assertEqual((st2['hero'], st2['heroNew'], st2['cls']), (70, 50, 'need'))
        self.assertLess(st2['d'], 0)
        # модель героя без атрибутов: предела нет
        self.assertNotIn('limit', self.line(self.cmp('body', new, lim=lim), 'str'))

    def test_the_games_cap_is_the_limit_of_resistances(self):
        """Сопротивления — тот же механизм с пределом игры (cap, 75): часть до него — в группе стата, излишек — в «если остальное
        равно». Предел шага у стата с порогом игры его не подменяет (у строки нет limit)."""
        self.wear('boots', th.boots('+70% к сопротивлению огню'))
        res = self.cmp('boots', th.boots('+90% к сопротивлению огню'), lim={'res_fire': {'kind': 'reserve', 'value': 10}})
        fire = self.line(res, 'res_fire')
        self.assertEqual((fire['cap'], 'limit' in fire, fire['hero'], fire['heroNew']), (75, False, 70, 90))
        self.assertGreater(fire['d'], 0)           # 70 → 75 — до порога
        self.assertGreater(fire['tie'], 0)         # 75 → 90 — излишек

    def test_slot_card_line_with_a_limit(self):
        """Карточка слота: строка стата с пределом — как с порогом: «герой N из предела», «без предмета» — когда предел
        держит эта вещь; вещь лишняя (без неё герой у предела) — строка приглушена."""
        self.wear('amulet', self.amulet('+33 к духу'))
        key = herostats.hero_keys(self.at)['amulet']
        card = herostats.slot_item(self.cat, self.at, 'amulet', key, self.worn, {'spirit': 260}, 70,
                                   limits={'spirit': {'kind': 'reserve', 'value': 280}})
        sp = next(ln for ln in card['lines'] if ln['id'] == 'spirit')
        self.assertEqual((sp['limit'], sp['cls'], sp['without']), (280, 'scarce', 260))
        card = herostats.slot_item(self.cat, self.at, 'amulet', key, self.worn, {'spirit': 260}, 70,
                                   limits={'spirit': {'kind': 'reserve', 'value': 200}})
        sp = next(ln for ln in card['lines'] if ln['id'] == 'spirit')
        self.assertNotIn('without', sp)

    def test_shortfall_is_said_whatever_the_list(self):
        """Замена опускает дух ниже того, что занимают умения шага (и ниже, чем сейчас), — предупреждение, в списке слота дух
        или нет. Атрибуты здесь не говорятся — это wearcheck."""
        self.wear('amulet', self.amulet('+33 к духу'))
        key = herostats.hero_keys(self.at)['amulet']
        lim = {'spirit': {'kind': 'reserve', 'value': 300}, 'str': {'kind': 'require', 'value': 500}}
        new = self.item(self.amulet('+10 к духу'))
        short = herostats.shortfall(self.cat, self.at, 'amulet', key, new, self.worn, {'spirit': 260}, None, lim)
        # герой: 260 не с вещей + 33 амулета = 293; после замены 260 + 10 = 270 — меньше 300 и меньше, чем сейчас
        self.assertEqual([(s['id'], s['now'], s['after'], s['limit']) for s in short], [('spirit', 293, 270, 300)])
        # хватает и после замены — молчит; без пределов — молчит
        self.assertEqual(herostats.shortfall(self.cat, self.at, 'amulet', key, new, self.worn, {'spirit': 400}, None, lim), [])
        self.assertEqual(herostats.shortfall(self.cat, self.at, 'amulet', key, new, self.worn, {'spirit': 260}, None, None), [])


class FileTest(unittest.TestCase):
    def test_planguard_takes_the_spirit_cost(self):
        """Файл плана: у умения поле «Дух» (spiritCost) — целое от 0 до 1000; иное — отказ."""
        goal = {'id': 'skill-kelari', 'kind': 'skill', 'title': 'Келари (Kelari)', 'spiritCost': 60}
        self.assertEqual(planguard.problems({'steps': []}, {'goals': [goal]}), [])
        for bad in (-1, 1001, '60', 6.5, True):
            self.assertTrue(planguard.problems({'steps': []}, {'goals': [dict(goal, spiritCost=bad)]}), bad)
        self.assertEqual(buildplan.GOAL_INTS['spiritCost'], (0, 1000))
        # «Сколько» (minions) — целое от 1 до 20
        self.assertEqual(planguard.problems({'steps': []}, {'goals': [dict(goal, minions=2)]}), [])
        for bad in (0, 21, '2', True):
            self.assertTrue(planguard.problems({'steps': []}, {'goals': [dict(goal, minions=bad)]}), bad)
        self.assertEqual(buildplan.GOAL_INTS['minions'], (1, 20))


if __name__ == '__main__':
    unittest.main()
