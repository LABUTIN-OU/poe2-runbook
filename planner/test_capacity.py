# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Нужный атрибут: «Вместимость камней поддержки» — один камень поддержки на каждые 5 очков его атрибута, по всем умениям
героя вместе (правило игры, rules.supportEach), и умение от предмета — свои требования по его уровню, а уровень — от
уровня предмета (rules.itemSkillLevel). Где считается: проверка плана (attrneed), пределы атрибутов для сравнения
предметов (limits), проверка надевания в игре (wearcheck). Запуск: python -m unittest planner.test_capacity"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import attrneed  # noqa: E402
import core  # noqa: E402
import limits  # noqa: E402
import test_attrneed as ta  # noqa: E402
import wearcheck  # noqa: E402

SW = 'Приспешник скелет-воин (Skeletal Warrior)'


def catalogue():
    cat = ta.catalogue()
    cat['gems'].update({
        'P1': {'name': 'Pierce I', 'type': 'support', 'req': {'dex': 100}},
        'P2': {'name': 'Pierce II', 'type': 'support', 'req': {'dex': 100}},
        'P3': {'name': 'Pierce III', 'type': 'support', 'req': {'dex': 100}},
        'BR': {'name': 'Brutality I', 'type': 'support', 'req': {'str': 100}},
        'LG': {'name': 'Last Gasp', 'type': 'support', 'req': {'int': 100}},
        'KG': {'name': 'Runic Thing', 'type': 'support', 'req': {'dex': 0, 'int': 0, 'str': 0}},
        'SW': {'name': 'Skeletal Warrior', 'type': 'active', 'level': 0, 'req': {'int': 100}},
        'W1': {'name': 'Second Wind I', 'type': 'support', 'req': {'dex': 100}},
        'W2': {'name': 'Second Wind II', 'type': 'support', 'req': {'dex': 100}},
        'CR': {'name': 'Cooldown Recovery II', 'type': 'support', 'req': {'dex': 100}},
    })
    cat['rules'].update({'supportEach': 5, 'itemSkillLevel': [1, 3, 6, 10, 14, 18]})
    return cat


def state(*goals, change=None):
    cat = catalogue()
    raw = json.loads(json.dumps(ta.RAW))
    raw['goals'] += [dict(g) for g in goals]
    if change:
        change(raw)
    plan, problems = core.norm_plan(raw, cat)
    assert problems == [], problems
    return cat, plan


def sup(gid, title, need, until=None, skill='skill-bomb'):
    g = {'id': gid, 'kind': 'support', 'title': title, 'for': skill, 'need': need}
    if until:
        g['until'] = until
    return g


class RulesTest(unittest.TestCase):
    def test_game_rules(self):
        cat = catalogue()
        self.assertEqual([attrneed.support_attr(cat, t) for t in ('Пронзание I (Pierce I)', 'Брутальность I (Brutality I)',
                                                                   'Последний вздох (Last Gasp)', 'Руна (Runic Thing)', 'нет такого')],
                         ['dex', 'str', 'int', None, None])
        self.assertEqual([attrneed.support_need(cat['rules'], n) for n in (0, 1, 5)], [0, 5, 25])
        self.assertEqual(attrneed.support_need({}, 3), 0)                      # правила нет — нечего требовать
        self.assertEqual([attrneed.item_skill_level(cat['rules'], x) for x in (1, 2, 3, 10, 13, 18, 99, None)],
                         [1, 1, 2, 4, 4, 6, 6, None])


class PlanCheckTest(unittest.TestCase):
    def test_support_capacity_is_told_at_the_support_that_does_not_fit(self):
        # три камня ловкости к шагу «Лес»: нужно 5, 10, 15 ловкости; у героя там 7 (класс) + 2 (дерево) + 5 (лук) = 14
        cat, plan = state(sup('p1', 'Пронзание I (Pierce I)', 'a'), sup('p2', 'Пронзание II (Pierce II)', 'b'),
                          sup('p3', 'Пронзание III (Pierce III)', 'b'))
        rows = {r['goal']: r for r in attrneed.sources(cat, plan)[0] if r['goal'].startswith('p')}
        self.assertEqual({k: (r['need'], r['flat']) for k, r in rows.items()},
                         {'p1': ({'dex': 5}, True), 'p2': ({'dex': 15}, True), 'p3': ({'dex': 15}, True)})
        found = [(f['goal'], f['attr'], f['need'], f['have']) for f in attrneed.check(cat, plan, ta.LINES, ta.GEO)[0]
                 if f['goal'].startswith('p')]
        self.assertEqual(found, [('p2', 'dex', 15, 14), ('p3', 'dex', 15, 14)])

    def test_supports_end_with_their_skill_and_ease_does_not_cut_capacity(self):
        # газовая граната снята после «Лес»: её камень дальше места не занимает; на «Пустыне» дерево снижает требования
        # на 10%, а вместимость — нет
        cat, plan = state(sup('g1', 'Пронзание I (Pierce I)', 'a', skill='skill-gas'),
                          sup('c1', 'Брутальность I (Brutality I)', 'c'))
        used = {g['id']: (a, lo, hi) for g, a, lo, hi in attrneed.supports_in_use(cat, plan)}
        self.assertEqual(used, {'g1': ('dex', 0, 1), 'c1': ('str', 3, 4)})
        row = next(r for r in attrneed.sources(cat, plan)[0] if r['goal'] == 'c1')
        self.assertEqual(row['need'], {'str': 5})

    def test_a_replaced_support_leaves_its_socket_and_its_place(self):
        # их случай (2026-12-06): «Второе дыхание I» → «Второе дыхание II» в одном гнезде (part) и «Ускорение перезарядки II»
        # к «Пустыне». В гнезде один камень: с «Пустыни» вставлены два камня ловкости, не три — нужно 10, у героя там 12
        # (класс 7 + дерево «Позднее» 5); прежде первое дыхание оставалось вставленным до конца и требовалось 15
        def second_wind(gid, n, need):
            return dict(sup(gid, 'Второе дыхание %s (Second Wind %s)' % (n, n), need), part='second-wind')
        cat, plan = state(second_wind('w1', 'I', 'a'), second_wind('w2', 'II', 'c'),
                          sup('cr', 'Ускорение перезарядки II (Cooldown Recovery II)', 'c'))
        used = {g['id']: (a, lo, hi) for g, a, lo, hi in attrneed.supports_in_use(cat, plan)}
        self.assertEqual(used, {'w1': ('dex', 0, 2), 'w2': ('dex', 3, 4), 'cr': ('dex', 3, 4)})
        self.assertEqual([f for f in attrneed.check(cat, plan, ta.LINES, ta.GEO)[0] if f['goal'] in used], [])
        dex = limits.Prep(cat, plan, ta.LINES, {}).require(3, [])['dex']
        self.assertIn({'what': '', 'n': 2, 'by': 'support', 'need': 10}, dex['parts'])
        # камень без атрибута, вставленный в то же гнездо, прежний тоже вынимает
        cat, plan = state(second_wind('w1', 'I', 'a'), dict(sup('rt', 'Руна (Runic Thing)', 'b'), part='second-wind'))
        self.assertEqual([(g['id'], lo, hi) for g, _, lo, hi in attrneed.supports_in_use(cat, plan)], [('w1', 0, 0)])
        # сменённый на том же шаге камень не вставлен вовсе
        cat, plan = state(second_wind('w1', 'I', 'b'), second_wind('w2', 'II', 'b'))
        self.assertEqual([(g['id'], lo, hi) for g, _, lo, hi in attrneed.supports_in_use(cat, plan)], [('w2', 1, 4)])

    def test_a_skill_leaves_its_places_to_the_one_that_comes_instead(self):
        # № 68: на шаге «Лес» снимают газовую гранату с её камнем ловкости, а бомбе вставляют два. Вместе эти три камня не стоят: нужно
        # 10 ловкости, а не 15, и до этого шага так же. У героя с деревом «Раннее» — 12: замечаний нет, прежде их было два
        cat, plan = state(sup('g1', 'Пронзание I (Pierce I)', 'a', skill='skill-gas'), sup('p2', 'Пронзание II (Pierce II)', 'b'),
                          sup('p3', 'Пронзание III (Pierce III)', 'b'),
                          change=lambda raw: raw['tree']['phases'][0]['nodes'][2].update(attr='dex'))
        need = {r['goal']: (r['at'], r['need'], r['atStep']) for r in attrneed.sources(cat, plan)[0] if r['goal'] in ('g1', 'p2', 'p3')}
        self.assertEqual(need, {'g1': (0, {'dex': 5}, {}), 'p2': (1, {'dex': 10}, {}), 'p3': (1, {'dex': 10}, {})})
        self.assertEqual([f for f in attrneed.check(cat, plan, ta.LINES, ta.GEO)[0] if f['goal'] in need], [])
        prep = limits.Prep(cat, plan, ta.LINES, {})
        count = lambda pos: next((p['n'] for p in prep.require(pos, [])['dex']['parts'] if p['by'] == 'support'), 0)      # noqa: E731
        self.assertEqual([count(pos) for pos in (0, 1, 2)], [1, 2, 2])
        # гранату не снимают — в «Лесу» стоят все три
        cat, plan = state(sup('g1', 'Пронзание I (Pierce I)', 'a', skill='skill-gas'), sup('p2', 'Пронзание II (Pierce II)', 'b'),
                          sup('p3', 'Пронзание III (Pierce III)', 'b'), change=lambda raw: raw['goals'][9].pop('until'))
        self.assertEqual(next(r['need'] for r in attrneed.sources(cat, plan)[0] if r['goal'] == 'p2'), {'dex': 15})
        # у снимаемого камней больше, чем у нового, — нужны места снимаемого: они заняты, пока его не сняли
        cat, plan = state(sup('g1', 'Пронзание I (Pierce I)', 'a', skill='skill-gas'), sup('g2', 'Пронзание II (Pierce II)', 'a', skill='skill-gas'),
                          sup('p3', 'Пронзание III (Pierce III)', 'b'))
        prep = limits.Prep(cat, plan, ta.LINES, {})
        self.assertEqual([count(pos) for pos in (0, 1, 2)], [2, 2, 1])

    def test_a_support_taken_out_frees_its_place_for_the_others(self):
        # Три камня ловкости с «Берега», «Пронзание I» вынимают после «Леса» («Снять»). На «Берегу» у героя 19 (класс 7 +
        # дерево «Раннее» 7 + лук 5) — троим хватает (15). С «Пустыни» новый этап, дерево «Позднее» здесь без ловкости — у
        # героя 7: двоим оставшимся нужно 10, а не 15, и слова называют двоих
        def change(raw):
            raw['tree']['phases'][0]['nodes'][2]['attr'] = 'dex'
            del raw['tree']['phases'][1]['nodes'][3]['attr']
        three = (sup('p1', 'Пронзание I (Pierce I)', 'a', until='b'), sup('p2', 'Пронзание II (Pierce II)', 'a'),
                 sup('p3', 'Пронзание III (Pierce III)', 'a'))
        cat, plan = state(*three, change=change)
        found = [(f['goal'], f['step'], f['need'], f['have'], f['later'], f['what'][-2:]) for f in
                 attrneed.check(cat, plan, ta.LINES, ta.GEO)[0] if f['goal'].startswith('p')]
        self.assertEqual(found, [('p2', 'c', 10, 7, 'Конец', ' 2'), ('p3', 'c', 10, 7, 'Конец', ' 2')])
        # вынимают и третий — последнему хватает одного места (5 из 7)
        cat, plan = state(three[0], three[1], dict(three[2], until='b'), change=change)
        self.assertEqual([f for f in attrneed.check(cat, plan, ta.LINES, ta.GEO)[0] if f['goal'].startswith('p')], [])

    def test_item_skill_needs_its_level_from_the_item(self):
        # умение, которое даёт только предмет: к «Пустыне» (зоны до 20-го уровня) — предмет 20-го уровня, умение 6-го ур.
        cat, plan = state({'id': 'sk', 'kind': 'skill', 'title': SW, 'need': 'c', 'fromItem': True})
        row = next(r for r in attrneed.sources(cat, plan)[0] if r['goal'] == 'sk')
        self.assertEqual((row['need'], row['flat'], row['at']), ({'int': 60}, True, 3))
        self.assertIn('6', row['what'])
        f = next(f for f in attrneed.check(cat, plan, ta.LINES, ta.GEO)[0] if f['goal'] == 'sk')
        self.assertEqual(f['need'], 60)                 # «снижение требований» дерева к нему не применяется


class SoonestTest(unittest.TestCase):
    """Камень поддержки без срока (план камней по порядку, их решение 2026-12-15) в счёте вместимости и духа — с шага,
    с которого его можно вставить: падает неогранённый камень поддержки его уровня и у умения есть его гнездо."""

    def state(self, *goals):
        cat, plan = state(*goals)
        cat['rules'].update({'uncut': {'support': {'1': 1, '2': 16, '3': 33}},
                             'gemSockets': {'drops': {'3': 25, '4': 45, '5': 65}}})
        return cat, plan

    def test_zone_reach_counts_zones_and_maps_not_towns(self):
        cat, plan = self.state()
        # Берег 2, Лес 10, город (15) не в счёт, Пустыня 20, Карты — уровень записан в шаге
        self.assertEqual(attrneed.zone_reach(cat, plan['steps']), [2, 10, 10, 20, 65])

    def test_support_without_deadline_waits_for_its_gem_and_socket(self):
        def nosup(gid, title, **facts):
            return dict({k: v for k, v in sup(gid, title, None).items() if k != 'need'}, **facts)
        cat, plan = self.state(
            nosup('s1', 'Пронзание I (Pierce I)', supLevel=1),                                  # с начала
            nosup('s2', 'Пронзание II (Pierce II)', supLevel=2),                                # уровень 2 — с зоны 16
            nosup('s3', 'Последний вздох (Last Gasp)', supLevel=1, socket={'n': 3, 'orb': 'Малая сфера'}),   # сфера — с 25
            nosup('s4', 'Брутальность I (Brutality I)', supLevel=3, socket={'n': 5, 'orb': 'Совершенная сфера'}),
            nosup('s5', 'Второе дыхание I (Second Wind I)', supLevel=1, socket={'n': 4, 'hero': 70}),  # уровень героя 70 — нет
            sup('s6', 'Ускорение перезарядки II (Cooldown Recovery II)', 'b'))                   # срок назван — его шаг
        self.assertEqual(attrneed.support_soonest(cat, plan), {'s1': 0, 's2': 3, 's3': 4, 's4': 4, 's5': None})
        used = {g['id']: (lo, hi) for g, _, lo, hi in attrneed.supports_in_use(cat, plan)}
        self.assertEqual(used, {'s1': (0, 4), 's2': (3, 4), 's3': (4, 4), 's4': (4, 4), 's6': (1, 4)})
        # в гнезде один камень: замена без срока сменяет прежний с шага, с которого её можно вставить
        cat, plan = self.state(dict(nosup('w1', 'Второе дыхание I (Second Wind I)', supLevel=1), part='wind'),
                               dict(nosup('w2', 'Второе дыхание II (Second Wind II)', supLevel=2), part='wind'))
        self.assertEqual([(g['id'], lo, hi) for g, _, lo, hi in attrneed.supports_in_use(cat, plan)],
                         [('w1', 0, 2), ('w2', 3, 4)])


class LimitsTest(unittest.TestCase):
    def test_limits_count_supports_and_item_skills(self):
        cat, plan = state(sup('p1', 'Пронзание I (Pierce I)', 'a'), sup('p2', 'Пронзание II (Pierce II)', 'b'),
                          {'id': 'sk', 'kind': 'skill', 'title': SW, 'need': 'b', 'fromItem': True})
        prep = limits.Prep(cat, plan, ta.LINES, {})
        dex = prep.require(1, [])['dex']
        self.assertIn({'what': '', 'n': 2, 'by': 'support', 'need': 10}, dex['parts'])
        self.assertEqual(dex['value'], 11)                  # лук на этом шаге требует 11 — больше, чем камни
        intel = prep.require(1, [])['int']
        self.assertIn({'what': SW, 'level': 4, 'by': 'granted', 'need': 21}, intel['parts'])
        # у героя в игре — что вставлено и надето на деле
        got = prep.require(1, [], sockets={'dex': 4}, granted=[(SW, 5)])
        self.assertEqual(got['dex']['value'], 20)
        self.assertIn({'what': SW, 'level': 5, 'by': 'granted', 'need': 28}, got['int']['parts'])


class WearTest(unittest.TestCase):
    VIEW = {'holders': [{'id': 'skill:skill-bomb', 'base': {'have': {'id': 'skill-bomb', 'title': 'Морозная бомба (Frost Bomb)'}},
                         'parts': [{'have': {'id': 'p1', 'title': 'Пронзание I (Pierce I)'}},
                                   {'have': {'id': 'p2', 'title': 'Пронзание II (Pierce II)'}},
                                   {'have': {'id': 'l2', 'title': '2', 'part': 'level'}}]},
                        # умения нет — его камни не стоят
                        {'id': 'skill:gas', 'base': {'next': {'id': 'skill-gas'}}, 'parts': [{'have': {'title': 'Пронзание III (Pierce III)'}}]}],
            'itemSkills': [{'skill': 'Chaos Bolt', 'level': 3, 'supports': ['Брутальность I (Brutality I)']}]}

    def test_socketed_supports_need_the_attribute_but_prove_nothing(self):
        cat = catalogue()
        self.assertEqual(attrneed.view_sockets(cat, self.VIEW), {'dex': 2, 'str': 1})
        self.assertEqual(wearcheck.support_needs(cat, self.VIEW),
                         [('камень поддержки', {'dex': 10}), ('камень поддержки', {'str': 5})])
        # лишний камень игра отключает молча: отмеченный камень — не доказательство, что атрибута хватает
        self.assertEqual([need for _, need in wearcheck.gem_proofs(cat, {'goals': []}, self.VIEW) if 'dex' in need], [])
        self.assertEqual(attrneed.view_granted({'itemSkills': [{'title': 'Снаряд хаоса (Chaos Bolt)', 'level': 3}]}),
                         [('Снаряд хаоса (Chaos Bolt)', 3)])

    def test_shortage_for_supports_is_shown_and_a_swap_warns(self):
        cat = catalogue()
        tree = {'base': {'str': 7, 'dex': 7, 'int': 15}, 'flat': {'str': 0, 'dex': 0, 'int': 0}, 'inc': {'str': 0, 'dex': 0, 'int': 0},
                'notes': [], 'unset': [], 'nodes': {'str': 0, 'dex': 0, 'int': 0}, 'ease': 0}
        b = wearcheck.bounds(tree, {'ring1/': {'dex': 4}}, {})
        sups = wearcheck.support_needs(cat, self.VIEW)
        state = {'b': b, 'tree': tree, 'proof': {}, 'sups': sups, 'free': 0, 'names': {'dex': 'Ловкость'}, 'picks': {},
                 'mine': [('ring1/', 'Кольцо', {}, {'dex': 4})], 'gems': [], 'level': 20}
        dex = next(a for a in wearcheck.hero_view(state)['attrs'] if a['id'] == 'dex')
        self.assertEqual((dex['value'], dex['supNeed'], dex['supShort'], dex['low']), (11, 10, False, False))
        # кольцо с ловкостью меняют на кольцо без неё: вставленным камням не хватит
        out = wearcheck.judge(b, {}, {}, {'dex': 4}, sups, 20, names={'dex': 'ловкость'})
        self.assertEqual(out['state'], 'drop')
        self.assertEqual(out['lines'], ['перестанет работать «камень поддержки»: ловкость 10, останется 7'])
        # без кольца ловкости по счёту 7 < 10: строка о камнях поддержки; пока очки дерева свободны — нет
        b2 = wearcheck.bounds(tree, {}, {})
        dex = next(a for a in wearcheck.hero_view(dict(state, b=b2))['attrs'] if a['id'] == 'dex')
        self.assertTrue(dex['supShort'])
        dex = next(a for a in wearcheck.hero_view(dict(state, b=b2, free=3))['attrs'] if a['id'] == 'dex')
        self.assertFalse(dex['supShort'])


if __name__ == '__main__':
    unittest.main()
