# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Аура, которую дарует надетый предмет: «Спасение от хаоса (Impurity)» ботинок «Сумрачная пагуба (Duskblight)», три других «Спасения» и «Дисциплина
(Discipline)» скипетров. Духа она не занимает, и герой получает её числа, пока предмет надет. Каталог — текущий (данные игры 1.0).
Запуск: python -X utf8 -m unittest planner.test_auras"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import heromodel  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import test_craftdesk  # noqa: E402
import test_runeset  # noqa: E402
from test_craftdesk import item_text  # noqa: E402
from test_ward import ES, EV, Case  # noqa: E402

GRANT = 'Дарует умение: %s %d уровня'
CHAOS, FIRE = 'Спасение от хаоса', 'Спасение от огня'
UP = '%d%% увеличение силы умений аур'
FASTER = '21% повышение скорости передвижения'


def boots(*skills, ev=370, mods=(FASTER,), quality=0):
    """Сапоги; skills — [(умение, уровень)], которые они даруют."""
    return item_text('Сапоги', 'Редкий', 'Проба', 'Сапоги из кожи дракона', props=['Качество: +%d%% (augmented)' % quality] * bool(quality) + [EV % ev], mods=mods,
                     extra=[[GRANT % s] for s in skills])


def sceptre(level=None, *mods):
    return item_text('Скипетры', 'Редкий', 'Проба', 'Скипетр стоика', mods=mods, extra=[[GRANT % ('Дисциплина', level)]] if level else ())


class StageTest(Case):
    """Защита от постоянных умений, что копят ступени, — числами окна персонажа автора."""

    def test_the_numbers_of_the_game(self):
        got = itemstats.stages(self.cat)
        self.assertEqual({k: [(sid, pct, most, by[1], by[17]) for sid, pct, most, by in rows] for k, rows in got.items()},
                         {'WindDancerPlayer': [('evasion', 10, 3, 1.5, 1.18)], 'ArcticTombPlayer': [('armour', 10, 10, 1.25, 0.93)]})

    def test_six_screenshots_of_the_author(self):
        """31.12.2026, убежище, зверь рядом: 17930 уклонения, с «Танцующим с ветром» — 23309. Плоское — 1309 на нательном доспехе («Звериная шкура»: +100%
        от него), 1445 на прочем и 7 у самого героя; увеличений 432% и ещё 30% — награда «Урок Каома»; 40% — пока рядом компаньон."""
        flat = lambda n: {'stats': {'evasion': n}, 'parts': {'evasion': [{'v': n, 'src': 'property'}]}}      # noqa: E731
        worn = [(flat(1309), 'Body Armour'), (flat(1445), 'Ring')]
        values = {'дерево': [['evasion_rating_+%', 432]], 'шкура': [['body_armour_evasion_rating_+%', 100]],
                  'зверь': [['global_armour_evasion_energy_shield_while_in_presence_of_companion_+%', 40]]}
        gift = [{'type': 'reward', 'keys': ['global_armour_evasion_energy_shield_+%'], 'text': '30% увеличение глобальной брони, уклонения и энергетического щита'}]
        for stages, want in (((), 17930), ([('evasion', 10, 3, 1.18)], 23309)):
            hero = heromodel.context(self.cat, values, list(values), gift, level=81, companion=True, stages=stages)
            self.assertEqual(heromodel.seen(heromodel.totals(self.cat, hero, worn)['evasion']), want)


class HeroTest(Case):
    """Числа героя."""

    def total(self, sid, *items, **kw):
        return self.totals(*items, **kw)[sid]['total']

    def test_the_numbers_of_the_game(self):
        """Из всех умений ауры защиты, что даруют предметы, — пять; проклятия с теми же свойствами («Отчаяние») сюда не попадают."""
        got = itemstats.auras(self.cat)
        self.assertEqual({name: [(sid, by[15]) for sid, by in rows] for name, rows in got.items()},
                         {'Impurity': [('res_chaos', 10)], 'Purity of Fire': [('res_fire', 36)], 'Purity of Ice': [('res_cold', 36)],
                          'Purity of Lightning': [('res_lightning', 36)], 'Discipline': [('es', 209)]})

    def test_worn_boots_with_an_aura(self):
        """Снимки автора 01.01.2027, «Сумрачная пагуба» с качеством 20%: у умения 15 уровня «Аура дарует +10% к сопротивлению хаосу», ещё +6% — от
        качества; с узлом на 10% к силе аур — 17,6, и в окне героя 18%."""
        self.assertEqual(self.total('res_chaos', (boots(), 'Boots')), 0)
        self.assertEqual(self.total('res_chaos', (boots((CHAOS, 15)), 'Boots')), 10)
        best = boots((CHAOS, 15), quality=20)
        self.assertEqual(self.total('res_chaos', (best, 'Boots')), 16)
        node = dict(nodes=('сила',), extra={'сила': [[itemstats.AURA_UP, 10]]})
        self.assertEqual(self.total('res_chaos', (best, 'Boots'), **node), 18)
        # строка предмета о силе аур — тоже
        self.assertEqual(self.total('res_chaos', (boots((CHAOS, 15), mods=(FASTER, UP % 10), quality=20), 'Boots')), 18)

    def test_only_one_level_reads_the_first_row(self):
        """Строку чисел игра берёт по уровню действия: у «Спасения от хаоса» 15 уровня он 1, у соседних — свой."""
        self.assertEqual([self.total('res_chaos', (boots((CHAOS, n)), 'Boots')) for n in (1, 14, 15, 16)], [10, 23, 10, 25])

    def test_the_quality_of_the_item_is_the_quality_of_the_aura(self):
        """Стихиям процент качества даёт 0,4, хаосу — 0,3, дробь отбрасывается; «Дисциплине» — не энергощит, а скорость его перезарядки."""
        bare = self.total('res_fire')
        self.assertEqual([self.total('res_fire', (boots((FIRE, 15), quality=n), 'Boots')) - bare for n in (0, 13, 20)], [36, 41, 44])
        self.assertEqual([self.total('res_chaos', (boots((CHAOS, 16), quality=n), 'Boots')) for n in (3, 4, 20)], [25, 26, 31])
        self.assertEqual(self.total('es', (sceptre(15).replace('--------\n', '--------\nКачество: +20% (augmented)\n--------\n', 1), 'Sceptre')), 209)

    def test_two_items_with_one_aura(self):
        """Две одинаковые ауры не складываются: действует сильнейшая. Разные — вместе."""
        a, b = (boots((CHAOS, 14)), 'Boots'), (item_text('Перчатки', 'Редкий', 'Проба', 'Колючие наручи', props=[EV % 200], extra=[[GRANT % (CHAOS, 10)]]), 'Gloves')
        self.assertEqual(self.total('res_chaos', a, b), 23)
        both = self.totals((boots((CHAOS, 14), (FIRE, 15)), 'Boots'))
        self.assertEqual((both['res_chaos']['total'], both['res_fire']['total'] - self.total('res_fire')), (23, 36))

    def test_energy_shield_of_an_aura_is_not_multiplied(self):
        """«Дисциплина» прибавляет к итогу энергощита: проценты героя растят шлем, а её — нет."""
        hat = (item_text('Шлемы', 'Редкий', 'Проба', 'Тиара волшебника надзирателя', props=[ES % 100]), 'Helmet')
        more = dict(nodes=('щит',), extra={'щит': [['maximum_energy_shield_+%', 50]]})
        self.assertEqual(self.total('es', hat, **more), 150)
        got = self.totals(hat, (sceptre(15), 'Sceptre'), **more)['es']
        self.assertEqual((got['total'], got['whole'], got['flat']), (359, 359, 100))

    def test_the_item_itself_is_as_it_was(self):
        """Аура — не свойство предмета: в его числах сопротивления нет, искать по ней предмет слот не станет, вставки и доля бонусов её не меняют."""
        item = self.item(boots((CHAOS, 15)))
        p = itemstats.passport(self.cat, item)
        self.assertNotIn('res_chaos', p['stats'])
        self.assertNotIn('res_chaos', itemstats.carried(self.cat, item))
        lit = [x for x in p['layered'] if x['layer'] == 'aura']
        self.assertEqual([(x['stat'], x['v'], x['text']) for x in lit], [('res_chaos', 10, GRANT % (CHAOS, 15))])
        self.assertEqual([x for x in itemstats.bare(p)['layered'] if x['layer'] == 'aura'], lit)
        for whole in (False, True):
            self.assertEqual([x for x in itemstats.shared(self.cat, p, 0.5, whole=whole)['layered'] if x['layer'] == 'aura'], lit)

    def test_part_of_the_stats(self):
        """Счёт только части статов («Крафт») даёт те же числа, и с памятью строк предмета тоже."""
        pairs = [(self.p(boots((CHAOS, 15), (FIRE, 15))), 'Boots'), (self.p(sceptre(15)), 'Sceptre')]
        whole = heromodel.totals(self.cat, self.hero(), pairs)

        def index(p):
            lay = {}
            for x in p.get('layered') or ():
                lay.setdefault(x['stat'], []).append(x)
            return lay, p.get('parts') or {}, heromodel.tied(self.cat, p)
        for sid in ('res_chaos', 'res_fire', 'es'):
            for how in (None, index):
                with self.subTest(sid=sid, index=how is not None):
                    self.assertEqual(heromodel.totals(self.cat, self.hero(), pairs, only={sid}, index=how)[sid], whole[sid])

    def test_a_curse_is_not_an_aura(self):
        """Умение предмета, что вешает проклятие на врагов («Отчаяние»), сопротивлений герою не меняет."""
        self.assertNotIn('Despair', itemstats.auras(self.cat))
        self.assertEqual(self.total('res_chaos', (boots(('Отчаяние', 15)), 'Boots')), 0)

    def test_no_damage_data(self):
        """Файла с числами умений нет — аур нет, остальное как было; появился — считаются."""
        cat = {k: v for k, v in self.cat.items() if k not in ('dir', '_auras')}
        self.assertEqual((itemstats.auras(cat), itemstats.auras(None)), ({}, {}))
        cat['dir'] = self.cat['dir']
        self.assertIn('Impurity', itemstats.auras(cat))


class WindowTest(test_runeset.HeroCase):
    """Сравнение в окне F2."""

    def worn(self, *skills):
        return self.dressed(boots=boots(*skills))

    def test_boots_without_the_aura_cost_chaos(self):
        """Надеты ботинки с аурой, найдены такие же без неё: хаос падает, и выживаемость с ним. Надеты без ауры — терять нечего."""
        new = boots(ev=390)
        lost, even = (self.compare(self.worn(*skills), 'boots', new) for skills in ([(CHAOS, 15)], []))
        chaos = next(ln for ln in lost['lines'] if ln['id'] == 'res_chaos')
        self.assertEqual((chaos['hero'], chaos['heroNew'], chaos['now'], chaos['new']), (10, 0, 0, 0))
        self.assertLess(lost['whole']['life'], even['whole']['life'])
        self.assertGreaterEqual(even['whole']['life'], 0)

    def test_the_strength_of_auras_is_counted(self):
        """«#% увеличение силы умений аур» на находке: у героя с аурой ботинок — внутри выживаемости, без ауры — не в счёт."""
        helm = item_text('Шлемы', 'Редкий', 'Проба', 'Тиара волшебника надзирателя', props=[ES % 100], mods=(UP % 25,))
        for skills, inside in (([(CHAOS, 15)], True), ([], False)):
            with self.subTest(inside=inside):
                st = self.compare(self.worn(*skills), 'helmet', helm)
                self.assertEqual(UP % 25 in (st.get('dealt') or {}).get('lines', ()), inside)


class CraftTest(test_craftdesk.NewDeskCase):
    """Страница «Крафт»."""

    def test_a_line_does_not_carry_the_aura(self):
        """Аура — самого предмета: ни одна его строка сопротивления хаосу не «трогает»."""
        d = self.desk()
        item = itemcopy.identify(d.cat, itemcopy.parse(boots((CHAOS, 15), mods=('+12% к сопротивлению огню',))))
        m = next(m for m in item['mods'] if m['kind'] == 'explicit')
        self.assertIn('res_chaos', {x['stat'] for x in d.mod_passport(item, m)['layered']})
        self.assertEqual(d._touched(item, m), {'res_fire'})


if __name__ == '__main__':
    unittest.main()
