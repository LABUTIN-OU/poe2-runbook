# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Хватит ли герою уровня и атрибутов надеть вещь из буфера и не перестанет ли работать надетое.
Запуск: python -m unittest planner.test_wearcheck"""
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import i18n  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import test_itemstats  # noqa: E402
import treegeo  # noqa: E402
import wearcheck  # noqa: E402
from i18n import tr  # noqa: E402

NAMES = {'str': 'сила', 'dex': 'ловкость', 'int': 'интеллект'}


def lacking(lacks=None, stops=(), level=None):
    """Чего не хватает в ответе judge: {атрибут: сколько} (число точное — им и закроют), что перестанет работать, с какого уровня."""
    return {'lacking': {'level': level, 'lacks': {a: (n, n) for a, n in (lacks or {}).items()}, 'stops': list(stops)}}


# что дают узлы дерева и где они стоят: s — старт класса, g1…g4 — «Характеристика», j — гнездо самоцвета
LINES = {'n1': ['+10 to Strength'], 'g1': ['+5 to any Attribute'], 'g2': ['+5 to any Attribute'], 'g3': ['+5 to any Attribute'],
         'g4': ['+5 to any Attribute'], 'n2': ['10% increased Intelligence'], 'AscendancyX1': ['+6 to all Attributes'],
         'k1': ['Attribute Requirements of Gems can be satisified by your highest Attribute']}
GEO = {'near': {'n1': {'s', 'g1'}}, 'starts': {'s': [7, 7, 15]},
       'kind': {'n1': treegeo.SMALL, 'g1': treegeo.ATTRIBUTE, 'j': treegeo.SOCKET, 'k1': treegeo.KEYSTONE}}
# версия дерева этапа: узлу g1 назначена сила, g2 — атрибут дерева по умолчанию; g3 и g4 в плане нет
VERSION = {'id': 'v', 'nodes': [{'id': 'n1'}, {'id': 'g1', 'kind': 'attribute', 'attr': 'str'}, {'id': 'g2', 'kind': 'attribute'}]}


def take(*ids):
    return [{'type': 'passive', 'op': 'take', 'id': i} for i in ids]


def tree(**more):
    """Дерево героя для проверок счёта: класс 7 / 7 / 15, от узлов — сила 15 и интеллект 5, без повышений."""
    out = {'base': {'str': 7, 'dex': 7, 'int': 15}, 'flat': {'str': 15, 'dex': 0, 'int': 5}, 'inc': {'str': 0, 'dex': 0, 'int': 0},
           'ease': 0, 'nodes': {'str': 3, 'dex': 0, 'int': 1}, 'unset': [], 'notes': []}
    out.update(more)
    return out


class TreeTest(unittest.TestCase):
    def test_taken_nodes_come_from_the_log(self):
        events = take('n1', 'g1', 'AtlasNode1', 'AscendancyX1', 'g2') + [{'type': 'passive', 'op': 'drop', 'id': 'g2'}] + take('n1') + \
            [{'type': 'zone', 'code': 'G1_1'}]
        # атлас не в счёт; снятый узел снят; повторный клик по взятому — не второй узел
        self.assertEqual(wearcheck.taken(events), (['n1', 'g1'], ['AscendancyX1']))

    def test_attribute_nodes_count_as_the_plan_assigns_them(self):
        events = take('n1', 'g1', 'g2', 'g3', 'AscendancyX1')
        got = wearcheck.tree_state(LINES, GEO, events, VERSION, 'инт')
        # g1 — сила (так в плане), g2 — интеллект (атрибут дерева по умолчанию), g3 в плане нет — не считается;
        # узел восхождения и узел «+10 к силе» считаются как есть; класс — по старту, с которым соседствует дерево
        self.assertEqual(got, {'base': {'str': 7, 'dex': 7, 'int': 15}, 'flat': {'str': 21, 'dex': 6, 'int': 11},
                               'inc': {'str': 0, 'dex': 0, 'int': 0}, 'ease': 0, 'arms': 0, 'nodes': {'str': 1, 'dex': 0, 'int': 1},
                               'unset': ['g3'], 'notes': []})
        # игрок назвал сам: узел вне плана считается; назначенное планом заменяется его словом
        got = wearcheck.tree_state(LINES, GEO, events, VERSION, 'инт', {'g3': 'dex', 'g1': 'int'})
        self.assertEqual((got['flat'], got['nodes'], got['unset']), ({'str': 16, 'dex': 11, 'int': 16}, {'str': 0, 'dex': 1, 'int': 2}, []))
        self.assertEqual(got['own'], {'dex': 1, 'int': 1})           # и сколько их назвал он сам: эти узлы — не догадка
        # плана дерева нет вовсе — узлы «Характеристика» не считаются, пока игрок их не назовёт
        got = wearcheck.tree_state(LINES, GEO, events)
        self.assertEqual((got['flat'], got['unset']), ({'str': 16, 'dex': 6, 'int': 6}, ['g1', 'g2', 'g3']))
        # у дерева нет атрибута по умолчанию — узел плана без своего атрибута тоже не посчитан
        self.assertEqual(wearcheck.tree_state(LINES, GEO, events, VERSION)['unset'], ['g2', 'g3'])

    def test_what_is_not_counted_is_said(self):
        # взятое гнездо самоцвета — не пропуск: вставленный самоцвет программа считает вместе с надетым (jewels.live), а пустое не даёт ничего
        self.assertEqual(wearcheck.tree_state(LINES, GEO, take('n1', 'j'))['notes'], [])
        self.assertEqual(wearcheck.tree_state(LINES, GEO, take('n1', 'k1'))['notes'],
                         ['узел дерева не учтён: Attribute Requirements of Gems can be satisified by your highest Attribute'])
        got = wearcheck.tree_state(LINES, GEO, take('g2'))
        self.assertEqual((got['notes'], got['base']), (['класс героя не назван ни логом, ни билдом и по дереву не найден — его атрибуты не посчитаны'],
                                                      {'str': 0, 'dex': 0, 'int': 0}))

    def test_the_class_is_the_one_played_not_the_one_of_the_build(self):
        """Билд написан для одного класса, а играют другим: атрибуты класса — того, кем играют (по логу)."""
        geo = dict(GEO, classes={'Witch': {'base': [7, 7, 15]}, 'Warrior': {'base': [15, 7, 7]}})
        state = lambda **more: wearcheck.hero_state(test_itemstats.CAT, {'hero': {'class': 'Witch'}}, {}, [], {}, {}, LINES, geo, **more)   # noqa: E731
        self.assertEqual(state(cls='Warrior')['tree']['base'], {'str': 15, 'dex': 7, 'int': 7})
        # лог героя ещё не назвал — до тех пор класс тот, что в билде
        self.assertEqual(state()['tree']['base'], {'str': 7, 'dex': 7, 'int': 15})
        self.assertEqual(wearcheck.tree_state(LINES, GEO, take('n1', 'n2'))['inc'], {'str': 0, 'dex': 0, 'int': 10})


class BoundsTest(unittest.TestCase):
    def test_attributes_are_numbers_by_the_plan(self):
        gear = {'amulet/': {'str': 12}, 'ring1/': {'int': 8}}
        b = wearcheck.bounds(tree(), gear, {'str': (30, 'Сапоги')})
        # сила 7 + 15 + 12, интеллект 15 + 5 + 8: числа, а не границы
        self.assertEqual({a: (x['value'], x['lo'], x['hi']) for a, x in b['attrs'].items()},
                         {'str': (34, 34, 34), 'dex': (7, 7, 7), 'int': (28, 28, 28)})
        self.assertEqual((b['conflict'], b['notes']), ({}, []))
        # повышение от дерева применяется к сумме и округляется, как в окне героя, к ближайшему: 28 × 1,1 = 30,8 — это 31
        b = wearcheck.bounds(tree(inc={'str': 0, 'dex': 0, 'int': 10}), gear, {})
        self.assertEqual((b['attrs']['int']['value'], b['attrs']['int']['lo_flat']), (31, 28))

    def test_count_below_what_is_worn_is_a_conflict(self):
        gear = {'amulet/': {'str': 12}}
        # надетые сапоги требуют 40, а по счёту 34: в узлах взято не то, что в плане. Считать ответы дальше
        # можно только от «не меньше 40»
        b = wearcheck.bounds(tree(), gear, {'str': (40, 'Сапоги'), 'int': (20, 'Камень')})
        self.assertEqual(b['conflict'], {'str': (40, 'Сапоги')})
        self.assertEqual({a: (x['value'], x['lo'], x['hi']) for a, x in b['attrs'].items()},
                         {'str': (34, 40, None), 'dex': (7, 7, 7), 'int': (20, 20, 20)})
        # перекачка: узлы вернули, очки ещё не расставлены — надетое и камни в игре просто не работают, счёт верен
        b = wearcheck.bounds(tree(), gear, {'str': (40, 'Сапоги'), 'int': (20, 'Камень')}, free=67)
        self.assertEqual(b['conflict'], {})
        self.assertEqual({a: (x['value'], x['lo'], x['hi']) for a, x in b['attrs'].items()},
                         {'str': (34, 34, 34), 'dex': (7, 7, 7), 'int': (20, 20, 20)})
        # что не посчитано, сказано словами, а сверху неизвестно
        b = wearcheck.bounds(tree(unset=['g3', 'g4'], notes=['узел дерева не учтён: …']), gear, {}, blind=['Кольцо 1', 'Пояс'])
        self.assertEqual({a: (x['lo'], x['hi']) for a, x in b['attrs'].items()}, {'str': (34, None), 'dex': (7, None), 'int': (20, None)})
        self.assertEqual(b['notes'], ['узел дерева не учтён: …',
                                      'узлов «Характеристика» вне плана без названного атрибута: 2 — не посчитаны',
                                      'надетое не запомнено и не посчитано: Кольцо 1, Пояс'])

    def spans(self, *args, **more):
        return {a: (x['value'], x['lo'], x['hi']) for a, x in wearcheck.bounds(*args, **more)['attrs'].items()}

    def test_a_node_outside_the_plan_may_be_any_attribute(self):
        """Узел взят мимо плана: в число он не идёт, но +5 он кому-то дал. Сколько у героя — «от … до …», а не число по счёту."""
        two = tree(unset=['g3', 'g4'])
        self.assertEqual(self.spans(two, {}, {}), {'str': (22, 22, 32), 'dex': (7, 7, 17), 'int': (20, 20, 30)})
        # повышение атрибута действует и на них: (20 + 10) × 1,2
        self.assertEqual(self.spans(dict(two, inc={'str': 0, 'dex': 0, 'int': 20}), {}, {})['int'], (24, 24, 36))
        # камень просит 12 ловкости и работает: один из двух узлов — наверняка ловкость, силе и интеллекту остаётся один
        self.assertEqual(self.spans(two, {}, {'dex': (12, 'Камень')}), {'str': (22, 22, 27), 'dex': (7, 12, 17), 'int': (20, 20, 25)})
        # перекачка: что отмечено, не работает — узлы всё равно чьи угодно
        self.assertEqual(self.spans(two, {}, {'dex': (12, 'Камень')}, free=5)['dex'], (7, 7, 17))

    def test_the_count_disagrees_by_the_nodes_of_the_plan(self):
        """№ 103, герой 65 уровня: узлы все из плана, а «Вестник чумы» просит 92 ловкости при 86 по счёту — два узла план после взятия
        назначил другому. Больше 106 ловкости у него быть не может: узлов столько нет, — а силы и интеллекта меньше, чем по счёту."""
        hero = tree(base={'str': 7, 'dex': 11, 'int': 11}, flat={'str': 15, 'dex': 60, 'int': 40}, nodes={'str': 3, 'dex': 10, 'int': 6})
        gear = {'gloves/': {'dex': 15}, 'boots/': {'int': 15}}
        proof = {'dex': (92, 'Вестник чумы'), 'int': (57, 'Удар гадюки')}
        self.assertEqual(self.spans(hero, gear, proof), {'str': (22, 12, 22), 'dex': (86, 92, 106), 'int': (66, 61, 66)})
        b = wearcheck.bounds(hero, gear, proof)
        self.assertEqual(b['conflict'], {'dex': (92, 'Вестник чумы')})
        ask = lambda need, old=None: wearcheck.judge(b, need, {}, old or {}, [('Вестник чумы', {'dex': 92}), ('Удар гадюки', {'int': 57})], names=NAMES)  # noqa: E731
        self.assertEqual(ask({'dex': 92}), {'state': 'ok', 'lines': []})
        self.assertEqual(ask({'dex': 100})['lines'], ['ловкость: нужно 100, у героя 92–106'])
        self.assertEqual(ask({'dex': 107}), {'state': 'no', 'lines': ['ловкость: нужно 107, у героя не больше 106'],
                                             'lacking': {'level': None, 'lacks': {'dex': (1, 15)}, 'stops': []}})
        self.assertEqual(ask({}, {'dex': 15})['lines'], ['перестанет работать «Вестник чумы»: ловкость 92, останется не больше 91'])
        # 66 интеллекта по счёту, а на деле может быть и 61: об этом сказано, а не промолчано
        self.assertEqual(ask({'int': 64}), {'state': 'check', 'lines': ['интеллект: нужно 64, у героя 61–66']})
        # узлы, которые назвал сам игрок, — не догадка: их двигать нельзя
        self.assertEqual(self.spans(dict(hero, own={'str': 3, 'int': 6}), gear, proof, held={'dex': 48, 'int': 48})['dex'], (86, 86, None))

    def test_a_marked_gem_may_not_work(self):
        """31.12.2026, герой автора: кольцо с интеллектом снято, по счёту его 104, а «Подношение боли» отмечено с требованием 116. Узлами трёх
        недостающих не набрать — камень просто не работает, и 116 интеллекта у героя нет. Надетое — другое: его игра не дала бы надеть."""
        hero = tree(base={'str': 7, 'dex': 11, 'int': 11}, flat={'str': 49, 'dex': 124, 'int': 93}, nodes={'str': 1, 'dex': 10, 'int': 12})
        proof = {'str': (45, 'Щит'), 'dex': (126, 'Метка'), 'int': (116, 'Подношение боли')}
        self.assertEqual(self.spans(hero, {}, proof, held={'str': 45, 'dex': 121, 'int': 48}),
                         {'str': (56, 56, 56), 'dex': (135, 135, 135), 'int': (104, 104, None)})
        self.assertEqual(self.spans(hero, {}, proof, held={'str': 45, 'dex': 121, 'int': 116})['int'], (104, 116, None))

    def test_the_game_tells_the_attribute(self):
        """Слово игры из текста копии: «94 (unmet) Сила» — силы меньше 94, без пометки — не меньше. Оно вернее счёта."""
        said = lambda **got: dict({'least': {}, 'most': {}}, **got)          # noqa: E731
        two = tree(unset=['g3', 'g4'])
        self.assertEqual(self.spans(two, {}, {}, said=said(least={'dex': 12}, most={'str': 25})), {'str': (22, 22, 24), 'dex': (7, 12, 17), 'int': (20, 20, 25)})
        # счёт с этим спорит: столько узлами не набрать — верят игре, а сверху неизвестно
        self.assertEqual(self.spans(two, {}, {}, said=said(least={'dex': 40}))['dex'], (7, 40, None))
        # по счёту силы 22, а игра говорит «меньше 20»: узел, что план назначил силе, — чужой
        self.assertEqual(self.spans(tree(), {}, {}, said=said(most={'str': 20})), {'str': (22, 7, 19), 'dex': (7, 7, 12), 'int': (20, 20, 25)})
        # сама игра говорит, что столько нет, — значит, отмеченный камень не работает
        self.assertEqual(self.spans(tree(), {}, {'str': (30, 'Камень')}, said=said(most={'str': 25})), {'str': (22, 22, 22), 'dex': (7, 7, 7), 'int': (20, 20, 20)})


class JudgeTest(unittest.TestCase):
    def setUp(self):
        # сила 34, ловкость 7, интеллект 28
        self.b = wearcheck.bounds(tree(), {'amulet/': {'str': 12}, 'ring1/': {'int': 8}}, {'str': (30, 'Стальные поножи')})
        self.boots = ('Стальные поножи', {'str': 30})

    def judge(self, need, own=None, old=None, others=None, **more):
        return wearcheck.judge(self.b, need, own or {}, old or {}, [self.boots] if others is None else others, names=NAMES, **more)

    def test_own_requirements(self):
        self.assertEqual(self.judge({'level': 12, 'str': 34}), {'state': 'ok', 'lines': []})
        self.assertEqual(self.judge({'level': 12, 'str': 36}), {'state': 'no', 'lines': ['сила: нужно 36, у героя 34'], **lacking({'str': 2})})
        self.assertEqual(self.judge({'level': 20, 'int': 20}, hero_level=18), {'state': 'no', 'lines': ['с 20 уровня героя (сейчас 18)'], **lacking(level=20)})
        self.assertEqual(self.judge({'level': 20, 'dex': 13, 'str': 36}, hero_level=30),
                         {'state': 'no', 'lines': ['сила: нужно 36, у героя 34', 'ловкость: нужно 13, у героя 7'], **lacking({'str': 2, 'dex': 6})})
        # собственный бонус вещи в счёт её требования не идёт — но сказано, когда дело только в нём
        self.assertEqual(self.judge({'str': 40}, own={'str': 10}),
                         {'state': 'check', 'lines': ['сила: нужно 40 — хватит только с её собственным бонусом +10']})
        self.assertEqual(self.judge({'str': 50}, own={'str': 10}), {'state': 'no', 'lines': ['сила: нужно 50, у героя 44'], **lacking({'str': 6})})

    def test_what_stops_working_after_the_swap(self):
        # новая вещь даёт столько же или больше — надетому ничего не грозит
        self.assertEqual(self.judge({}, own={'str': 12}, old={'str': 12}), {'state': 'ok', 'lines': []})
        self.assertEqual(self.judge({}, own={'str': 20}, old={'str': 12}), {'state': 'ok', 'lines': []})
        # отнимает 12 силы: останется 22, сапогам нужно 30
        self.assertEqual(self.judge({}, old={'str': 12}),
                         {'state': 'drop', 'lines': ['перестанет работать «Стальные поножи»: сила 30, останется 22'], **lacking({'str': 8}, ['Стальные поножи'])})
        self.assertEqual(self.judge({}, own={'str': 6}, old={'str': 12})['lines'], ['перестанет работать «Стальные поножи»: сила 30, останется 28'])
        self.assertEqual(self.judge({}, own={'str': 8}, old={'str': 12}), {'state': 'ok', 'lines': []})
        # спрашивают у самого требовательного; кому атрибут не нужен, тот не в счёт
        self.assertEqual(self.judge({}, old={'str': 12}, others=[('Щит', {'str': 19}), ('Кольцо', {})]), {'state': 'ok', 'lines': []})
        self.assertEqual(self.judge({}, old={'int': 8}, others=[('Камень · 4 ур.', {'int': 21}), ('Тиара', {'int': 16})]),
                         {'state': 'drop', 'lines': ['перестанет работать «Камень · 4 ур.»: интеллект 21, останется 20'], **lacking({'int': 1}, ['Камень · 4 ур.'])})

    def test_what_stops_is_named_for_the_reason(self):
        """Для причины слова (craftdesk.differs_by): камень умения — без уровня, лишний камень поддержки — последним, одно и то же — раз."""
        gem = tr('%s · камень %d ур.') % ('Подношение боли (Pain Offering)', 16)
        sup = tr('камень поддержки')
        self.assertEqual(wearcheck._stop_words([sup, gem, gem], {sup}), 'перестанет работать «Подношение боли (Pain Offering)», камень поддержки')
        self.assertEqual(i18n.to(wearcheck._stop_words([gem], {sup}), 'en'), '“Подношение боли (Pain Offering)” will stop working')
        self.assertEqual(wearcheck._stop_words(['Стальные поножи'], ()), 'перестанет работать «Стальные поножи»')

    def test_when_the_count_disagrees_with_what_is_worn(self):
        # по счёту сила 34, а надетое требует 40: дальше известно только «не меньше 40»
        self.b = wearcheck.bounds(tree(), {'amulet/': {'str': 12}}, {'str': (40, 'Сапоги')})
        self.boots = ('Сапоги', {'str': 40})
        self.assertEqual(self.judge({'str': 36}), {'state': 'ok', 'lines': []})
        self.assertEqual(self.judge({'str': 86}), {'state': 'check', 'lines': ['сила: нужно 86, у героя от 40']})
        self.assertEqual(self.judge({}, old={'str': 12}), {'state': 'check', 'lines': ['сила после замены от 28: «Сапоги» требует 40']})

    def test_the_game_itself_knows_best(self):
        # игра написала, что вещью пользоваться нельзя: это ответ, даже когда причина не видна
        self.assertEqual(self.judge({'str': 30}, unusable=True), {'state': 'no', 'lines': ['игра пишет: этим предметом пользоваться нельзя'], **lacking()})
        self.assertEqual(self.judge({'str': 36}, unusable=True), {'state': 'no', 'lines': ['сила: нужно 36, у героя 34'], **lacking({'str': 2})})

    def test_what_is_not_known_is_said_as_a_range(self):
        """Один узел взят мимо плана: сила 34–39. Это не «не хватает»: слово не откладывает вещь, а числа говорит строка под ним."""
        self.b = wearcheck.bounds(tree(unset=['g3']), {'amulet/': {'str': 12}, 'ring1/': {'int': 8}}, {'str': (30, 'Стальные поножи')})
        self.assertEqual(self.judge({'str': 34}), {'state': 'ok', 'lines': []})
        self.assertEqual(self.judge({'str': 36}), {'state': 'check', 'lines': ['сила: нужно 36, у героя 34–39']})
        # собственный бонус — причина, только когда без него не хватит наверняка
        self.assertEqual(self.judge({'str': 36}, own={'str': 10})['lines'], ['сила: нужно 36, у героя 34–39'])
        self.assertEqual(self.judge({'str': 40}, own={'str': 10})['lines'], ['сила: нужно 40 — хватит только с её собственным бонусом +10'])
        # не хватит, чьим бы узел ни был: «от 3», а руну ищут на все 8 — с ней хватит наверняка
        self.assertEqual(self.judge({'str': 42}), {'state': 'no', 'lines': ['сила: нужно 42, у героя не больше 39'],
                                                   'lacking': {'level': None, 'lacks': {'str': (3, 8)}, 'stops': []}})
        self.assertEqual(self.judge({}, old={'str': 7}), {'state': 'check', 'lines': ['сила после замены 27–32: «Стальные поножи» требует 30']})


class TextTest(unittest.TestCase):
    def test_requirements_and_the_cannot_use_line_are_read_from_the_item(self):
        cat = test_itemstats.CAT
        body = test_itemstats.BODY.replace('Требуется: Уровень 36, 54 Сила', 'Требуется: Уровень 54, 40 (augmented) Сила, 40 (augmented) Инт')
        self.assertEqual(test_itemstats.passport(body)['req'], {'level': 54, 'str': 40, 'int': 40})
        self.assertEqual(test_itemstats.passport(test_itemstats.BODY)['req'], {'level': 36, 'str': 54})
        text = ('Класс предмета: Шлемы\nРедкость: Редкий\nВы не можете использовать этот предмет, его параметры не будут учтены\n'
                '--------\nВенец бури\nШапка мудреца\n--------\nТребуется: Уровень 30, 48 Ловк\n--------\nУровень предмета: 30\n')
        item = itemcopy.identify(cat, itemcopy.parse(text))
        self.assertEqual((item.get('unusable'), item['base'], itemstats.passport(cat, item)['req']), (True, 'Шапка мудреца', {'level': 30, 'dex': 48}))
        self.assertNotIn('unusable', itemcopy.parse(test_itemstats.BODY))

    def test_the_mark_of_what_the_hero_lacks_is_read(self):
        """Строки из копий автора 31.12.2026. Пометка «(unmet)» у клиента одна на всех языках, как «(augmented)»."""
        cat = test_itemstats.CAT
        text = lambda req, *lines: itemcopy.identify(cat, itemcopy.parse('\n'.join((        # noqa: E731
            'Класс предмета: Перчатки', 'Редкость: Редкий', 'Пророческие подкладки', 'Рукавицы ваал', '--------', req, '--------', 'Уровень предмета: 77', '--------') + lines)))
        head = ('{ Префикс "Могучие" (Уровень: 2) — Здоровье }', '+122(120-139) к максимуму здоровья')
        gloves = text('Требуется: Уровень 75, 94 (unmet) Сила, 65 Инт', *head)
        self.assertEqual(itemstats.required(cat, gloves), ({'level': 75, 'str': 94, 'int': 65}, {'str'}))
        self.assertEqual(itemstats.passport(cat, gloves)['req'], {'level': 75, 'str': 94, 'int': 65})
        self.assertEqual(wearcheck.heard(cat, gloves), {'least': {'int': 65}, 'most': {'str': 94}})
        # простую копию умеет и сайт торговли, а он о герое не знает: пометка — слово игры, а молчание — нет
        self.assertEqual(wearcheck.heard(cat, text('Требуется: Уровень 75, 94 (unmet) Сила, 65 Инт', head[1])), {'least': {}, 'most': {'str': 94}})
        self.assertIsNone(wearcheck.heard(cat, text('Требуется: Уровень 75, 65 Инт', head[1])))
        self.assertIsNone(wearcheck.heard(cat, text('Требуется: Уровень 75', *head)))
        # у белого предмета заголовков нет ни в какой копии
        white = itemcopy.parse('Класс предмета: Нательные доспехи\nРедкость: Обычный\nПлащ подпольщика\n--------\nТребуется: Уровень 54, 48 Инт\n--------\nУровень предмета: 60\n')
        self.assertEqual(wearcheck.heard(cat, white), {'least': {'int': 48}, 'most': {}})


LOG = ''.join('2026/11/11 %s 1 a [%s Client 1] %s\n' % row for row in (
    ('20:07:03', 'DEBUG', 'Generating level 1 area "G1_1" with seed 1'),
    ('20:07:03', 'INFO', '[SCENE] Set Source [Берег реки]'),
    ('20:08:00', 'INFO', 'Successfully allocated passive skill id: spells18, name: Урон чарами'),
    ('20:08:10', 'INFO', 'Successfully allocated passive skill id: intelligence11, name: Характеристика'),
    ('20:08:20', 'INFO', 'Successfully allocated passive skill id: intelligence12, name: Характеристика'),
))
# В плане дерева один узел «Характеристика» из двух взятых, и ему назначена сила.
BUILD = {'title': 'Учебный билд',
         'slots': [{'id': 'amulet', 'name': 'Амулет', 'classes': ['Amulet'], 'gear': 'Amulet'},
                   {'id': 'boots', 'name': 'Сапоги', 'classes': ['Boots'], 'gear': 'Boots'}],
         'stages': [{'id': 'start', 'name': 'Начало', 'tree': 'v1', 'stats': ['life', 'str']}],
         'tree': {'attr': 'int', 'phases': [{'id': 'v1', 'name': 'Дерево', 'nodes': [
             {'id': 'spells18', 'name': 'Урон чарами'}, {'id': 'intelligence11', 'name': 'Характеристика', 'kind': 'attribute', 'attr': 'str'}]}]},
         'goals': [{'id': 'amulet-any', 'slot': 'amulet', 'any': True, 'title': 'любой', 'need': 'riverbank'},
                   {'id': 'boots-any', 'slot': 'boots', 'any': True, 'title': 'любые', 'need': 'riverbank'}]}
ROUTE = {'id': 'r', 'steps': [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'}]}


def item(cls, base, req, *lines, head=None):
    """Текст вещи, как его копирует русский клиент: редкая вещь с требованиями и строками свойств."""
    return ('Класс предмета: %s\nРедкость: Редкий\n%sЗнак бури\n%s\n--------\nТребуется: %s\n--------\nУровень предмета: 30\n--------\n%s\n'
            % (cls, (head + '\n--------\n') if head else '', base, req, '\n'.join(lines)))


def unmet(text):
    """Тот же предмет в копии героя, которому не хватает силы: игра помечает число."""
    return re.sub(r'(\d+) Сила', r'\1 (unmet) Сила', text)


def plain(text):
    """Простая копия (Ctrl+C): без заголовков свойств."""
    return '\n'.join(ln for ln in text.split('\n') if not ln.startswith('{ '))


AMBER = item('Амулеты', 'Амулет с янтарём', 'Уровень 1', '+12 к силе (implicit)')
AZURE = item('Амулеты', 'Лазурный амулет', 'Уровень 1', '+25 к максимуму маны (implicit)')
GREAVES = item('Сапоги', 'Стальные рифлёные поножи', 'Уровень 1, 21 Сила', '{ Префикс "Массивный" (Уровень: 7) — Здоровье }', '+40(30-49) к максимуму здоровья')
HEAVY = item('Сапоги', 'Стальные рифлёные поножи', 'Уровень 1, 40 Сила', '{ Префикс "Массивный" (Уровень: 7) — Здоровье }', '+60(50-69) к максимуму здоровья')
LOCKED = item('Сапоги', 'Стальные рифлёные поножи', 'Уровень 45 (unmet), 25 (unmet) Сила', '{ Префикс "Массивный" (Уровень: 7) — Здоровье }', '+60(50-69) к максимуму здоровья',
              head='Вы не можете использовать этот предмет, его параметры не будут учтены')


class ServerTest(unittest.TestCase):
    """Ответ доходит до карточки скопированной вещи: настоящие каталог и дерево, герой из учебного лога —
    класс 7 / 7 / 15 и два узла «Характеристика», из которых в плане один (сила)."""

    def setUp(self):
        import server
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / 'Client.txt').write_text(LOG, encoding='utf-8')
        (root / 'plan.json').write_text(json.dumps({'version': 2, 'route': 'route.json', 'build': 'build.json'}), encoding='utf-8')
        (root / 'route.json').write_text(json.dumps(ROUTE, ensure_ascii=False), encoding='utf-8')
        (root / 'build.json').write_text(json.dumps(BUILD, ensure_ascii=False), encoding='utf-8')
        self.root = root
        self.app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs', backup_dir=root / 'backup')
        with self.app.cond:
            self.app.load_plan()
            self.app.poll_log(initial=True)
            self.app.attach_run()

    def tearDown(self):
        self.tmp.cleanup()

    def wear(self, text, row):
        self.assertTrue(self.app.take_copy(text))
        self.assertTrue(self.app.wear({'row': row}))

    def answer(self, text):
        self.assertTrue(self.app.take_copy(text))
        rows = self.app.view()['copy']['rows']
        self.assertEqual(len(rows), 1)
        return rows[0].get('wear')

    def hero(self):
        h = self.app.view()['heroAttrs']
        return {a['id']: a for a in h['attrs']}, h

    def test_hero_attributes_follow_the_plan_and_the_players_choice(self):
        app = self.app
        if not app.catalog or not app.catalog.get('stats') or not app.tree_geo('tree'):
            self.skipTest('каталог данных игры или дерево не собраны')
        self.assertEqual(app.plan_problems, [])
        by, h = self.hero()
        # узел из плана — сила; второй узел в плане не значится — не считается
        self.assertEqual(([(a, by[a]['value'], by[a]['nodes']) for a in ('str', 'dex', 'int')], h['unset'], h['picks'], h['notes']),
                         ([('str', 12, 1), ('dex', 7, 0), ('int', 15, 0)], ['intelligence12'], {},
                          ['узлов «Характеристика» вне плана без названного атрибута: 1 — не посчитаны']))
        # посчитано 12, а второй узел мог быть и силой: больше 17 её нет никак
        self.assertEqual(self.answer(unmet(GREAVES))['lines'], ['сила: нужно 21, у героя не больше 17'])
        # игрок назвал, что взял во втором узле: теперь он считается; выбор лежит в забеге
        self.assertTrue(app.pick({'node': 'intelligence12', 'attr': 'str'}))
        by, h = self.hero()
        self.assertEqual((by['str']['value'], by['str']['nodes'], h['unset'], h['picks'], h['notes']), (17, 2, [], {'intelligence12': 'str'}, []))
        saved = json.loads((self.root / 'runs' / ('%s.json' % app.run.id)).read_text(encoding='utf-8'))
        self.assertEqual(saved['picks'], {'intelligence12': 'str'})
        # не узел «Характеристика» и не атрибут — отказ
        self.assertFalse(app.pick({'node': 'spells18', 'attr': 'str'}))
        self.assertFalse(app.pick({'node': 'intelligence12', 'attr': 'мана'}))
        # амулет с силой: 29 — сапоги надеваются; амулет без силы потом их выключит
        self.wear(AMBER, 'slot:amulet:')
        w = self.answer(GREAVES)
        self.assertEqual((w['state'], w['lines'], w['hero']['str']), ('ok', [], {'lo': 29, 'hi': 29}))
        self.assertEqual(self.answer(unmet(HEAVY))['lines'], ['сила: нужно 40, у героя 29'])
        self.wear(GREAVES, 'slot:boots:')
        w = self.answer(AZURE)
        self.assertEqual((w['state'], w['lines']), ('drop', ['перестанет работать «Стальные рифлёные поножи»: сила 21, останется 17']))
        self.assertIsNone(self.answer(GREAVES))                      # надетую вещь не спрашивают
        # выбор игрока важнее плана: узел плана назван интеллектом, второй — снова «как в плане» (то есть никак).
        # По счёту силы 19, а надетые сапоги требуют 21 — счёт неверен, и это сказано
        self.assertTrue(app.pick({'node': 'intelligence11', 'attr': 'int'}))
        self.assertTrue(app.pick({'node': 'intelligence12', 'attr': None}))
        by, h = self.hero()
        self.assertEqual((by['str']['value'], by['str']['need'], by['str']['by'], by['str']['low'], by['int']['value'], h['picks']),
                         (19, 21, 'Стальные рифлёные поножи', True, 20, {'intelligence11': 'int'}))
        # недостающее дал второй узел, и больше 24 силы у героя нет: сапоги с 40 — «ПОЗЖЕ», а не «НАДЕТЬ» наугад
        w = self.answer(unmet(HEAVY))
        self.assertEqual((w['state'], w['lines'], w['hero']['str']), ('no', ['сила: нужно 40, у героя не больше 24'], {'lo': 21, 'hi': 24}))
        # не хватает от 16, а руну, что закроет, ищут на все 19: с ней хватит наверняка
        self.assertEqual(([str(x) for x in w['lacking']['lacks']], w['lacking']['short']), (['от 16 силы'], {'str': 19}))
        self.assertIn('сила по счёту 19, а «Стальные рифлёные поножи» требует 21 — в узлах взято не то, что в плане', w['notes'])
        # память забега читается обратно
        app.run.picks = {}
        app.attach_run()
        self.assertEqual(app.run.picks, {'intelligence11': 'int'})

    def test_the_craft_asks_the_same_check(self):
        """«УЛУЧШИТЬ» обещает, что после шага окно скажет «НАДЕТЬ»: о предмете, которого у героя ещё нет, крафт спрашивает ту же проверку, что стоит
        у строки окна (Desk.halts), и теми же словами."""
        app = self.app
        if not app.catalog or not app.catalog.get('stats') or not app.tree_geo('tree'):
            self.skipTest('каталог данных игры или дерево не собраны')
        self.assertTrue(app.pick({'node': 'intelligence12', 'attr': 'str'}))
        self.wear(AMBER, 'slot:amulet:')
        self.wear(GREAVES, 'slot:boots:')
        for text, slot, state, lacks, stops in ((AZURE, 'amulet', 'drop', ['4 силы'], ['перестанет работать «Стальные рифлёные поножи»']), (unmet(HEAVY), 'boots', 'no', ['11 силы'], [])):
            w = self.answer(text)
            with app.cond:
                d = app.desk_for('ru')
                told = d.halts(slot, d.keys[slot], app.copied)
                self.assertEqual((w['state'], [str(x) for x in told['lacks']], [str(x) for x in told['stops']]), (state, lacks, stops))
                self.assertEqual((told['level'], str(told)), (None, str(w['lacking'])))
                # чего не хватило, решило слово: «не в счёт» этой характеристики нет — числа говорит янтарная строка
                row = next(r for r in app.view()['copy']['rows'] if r['slot'] == slot)
                self.assertEqual((told['attrs'], [o for o in row['answer']['offs'] if o.get('id') == 'str']), (['str'], []))
                self.assertIsNone(d.halts(slot, d.keys[slot], d.worn[d.keys[slot]]['item']))        # надетое на своём месте: всего хватает
                # удачей крафта исход не считается, только когда перестанет работать другое: до уровня самой вещи герой дорастёт
                self.assertEqual((d.costs(slot, d.keys[slot], app.copied), d.costs(slot, d.keys[slot], d.worn[d.keys[slot]]['item'])), (state == 'drop', False))

    def ready(self):
        if not self.app.catalog or not self.app.catalog.get('stats') or not self.app.tree_geo('tree'):
            self.skipTest('каталог данных игры или дерево не собраны')
        return self.app

    def word(self, text):
        """(вид ответа окна, причина, проверка надевания) скопированного предмета."""
        self.assertTrue(self.app.take_copy(text))
        row = self.app.view()['copy']['rows'][0]
        return row['answer']['kind'], str(row['answer']['why']), (row['wear']['state'], [str(x) for x in row['wear']['lines']])

    def test_the_silence_of_the_cannot_use_line_proves_nothing(self):
        """«Вы не можете использовать этот предмет» игра пишет о надетом, что перестало работать. У находки, которой герою не надеть, этой строки
        нет (три копии автора из трёх) — прежде, увидев её раз, окно звало надеть всё остальное и молчало."""
        self.ready()
        self.assertEqual(self.word(LOCKED)[2], ('no', ['с 45 уровня героя (сейчас 1)', 'сила: нужно 25, у героя не больше 17']))
        for text in (unmet(HEAVY), plain(HEAVY)):
            kind, why, wear = self.word(text)
            self.assertEqual((kind, why, wear), ('keep', 'ждёт от 23 силы на другой вещи: слот пуст', ('no', ['сила: нужно 40, у героя не больше 17'])))

    def test_the_game_knows_that_there_is_enough(self):
        """По счёту силы 12, самое большее 17, а в подробной копии у 40 силы пометки нет: герой их наденет, и ждать нечего — ни окну, ни
        «Крафту»."""
        app = self.ready()
        halts = lambda: (lambda d: d.halts('boots', d.keys['boots'], app.copied))(app.desk_for('ru'))        # noqa: E731
        with app.cond:
            self.assertEqual(self.word(plain(HEAVY))[0], 'keep')
            self.assertEqual([str(x) for x in halts()['lacks']], ['от 23 силы'])
            self.assertEqual(self.word(HEAVY), ('wear', 'слот пуст', ('ok', [])))
            self.assertIsNone(halts())
        # слово о герое помнится, пока он тот же: простая копия ничего не говорит, но 40 силы у него уже видели
        self.assertEqual(self.word(plain(GREAVES))[2], ('ok', []))
        # новое слово вернее старого
        self.assertEqual(self.word(unmet(HEAVY))[2], ('no', ['сила: нужно 40, у героя не больше 17']))
        self.assertEqual(self.word(HEAVY)[0], 'wear')
        # герой другой — надел предмет: прежнее слово уже не о нём
        self.wear(AMBER, 'slot:amulet:')
        self.assertEqual(self.word(plain(HEAVY))[2], ('no', ['сила: нужно 40, у героя не больше 29']))
        self.assertEqual(self.word(HEAVY)[2], ('ok', []))
        # и снял: записи о надетом больше нет. Место отмечено занятым, а чем, программа не видела — сверху неизвестно
        app.run.worn.clear()
        app._bump()
        self.assertEqual(self.word(plain(HEAVY))[2], ('check', ['сила: нужно 40, у героя от 12']))
        app.run.marks.clear()
        app._bump()
        self.assertEqual(self.word(plain(HEAVY))[2], ('no', ['сила: нужно 40, у героя не больше 17']))
        # и взял узел
        self.assertEqual(self.word(HEAVY)[2], ('ok', []))
        app.run.events.append({'type': 'passive', 'op': 'drop', 'id': 'intelligence12', 'ts': app.run.events[-1]['ts'] + 1})
        app._bump()
        self.assertEqual(self.word(plain(HEAVY))[2], ('no', ['сила: нужно 40, у героя 12']))

    def test_the_game_knows_that_there_is_not_enough(self):
        """Опасная сторона: по счёту силы 12, а на деле узел отдан другому, и у 10 силы стоит пометка. Прежде окно звало надеть и молчало."""
        self.ready()
        light = HEAVY.replace('40 Сила', '10 Сила')
        self.assertEqual(self.word(plain(light))[2], ('ok', []))
        self.assertEqual(self.word(unmet(light)), ('keep', 'ждёт от 1 силы на другой вещи: слот пуст', ('no', ['сила: нужно 10, у героя не больше 9'])))

    def test_what_the_program_does_not_know_does_not_put_the_item_off(self):
        """Узел мимо плана мог быть и силой: 12–17. Сапоги с 15 силы — «НАДЕТЬ», и под словом сказано, чего программа не знает."""
        self.ready()
        text = plain(HEAVY.replace('40 Сила', '15 Сила'))
        self.assertEqual(self.word(text), ('wear', 'слот пуст', ('check', ['сила: нужно 15, у героя 12–17'])))
        # игрок назвал узел — догадки нет
        self.assertTrue(self.app.pick({'node': 'intelligence12', 'attr': 'int'}))
        self.assertEqual(self.word(text), ('keep', 'ждёт 3 силы на другой вещи: слот пуст', ('no', ['сила: нужно 15, у героя 12'])))


if __name__ == '__main__':
    unittest.main()
