# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Узлы дерева и строки предметов, что меняют сам счёт героя: занятое здоровье, превращения, «стата нет», половина прибавки от
силы, усиление малых узлов, «Body Armour grants …», прибавки от атрибутов и камней поддержки, урон мимо энергощита.

Узлы — настоящие, из данных дерева 1.0.1: проверка находит узел по свойству игры, названий и id здесь нет. Строка игры
(английская, treestats.json и описания свойств) стоит в описании проверки, числа посчитаны рукой. Где у героя сайта лестницы 1.0
есть число окна, счёт сверен с ним: work/weapon-sets/model/СВЕРКА.md.

Правила — записи таблицы статов (catalog/extra/stats.json): zero, convertAll, gain, capGain, byHero, times, inherent, byItem, pct,
разделы passives (числа самих узлов) и taken (удар по герою). Считают их planner/heromodel.py и planner/bossdanger.py.
Запуск: python -m unittest planner.test_heropool"""
import itertools
import json
import math
import os
import re
import sys
import unittest
from fractions import Fraction
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import attrneed  # noqa: E402
import basepick  # noqa: E402
import bossdanger  # noqa: E402
import core  # noqa: E402
import craftdesk  # noqa: E402
import gamedata  # noqa: E402
import hands  # noqa: E402
import herodamage  # noqa: E402
import heroinput  # noqa: E402
import heromodel  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402
import invest  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import jewelradius  # noqa: E402
import jewels  # noqa: E402
import limits  # noqa: E402
import pinned  # noqa: E402
import test_attrneed as ta  # noqa: E402
import test_craftdesk as tc  # noqa: E402
import test_invest as ti  # noqa: E402
import toughness  # noqa: E402
import treeplan  # noqa: E402
import waystone  # noqa: E402
import wearcheck  # noqa: E402
from itemtext import Client  # noqa: E402
from test_craftdesk import item_text  # noqa: E402
from test_waystone import MOCK_STONE  # noqa: E402

REAL = Path(HERE).parent / 'catalog' / 'data'
STATIC = Path(HERE) / 'static'
UNI, PREFIX = '{ Уникальное свойство }\n', '{ Префикс "Проба" (Уровень: 1) }\n'
RES = ('res_fire', 'res_cold', 'res_lightning', 'res_chaos')
RESERVED = 'life_reserved_by_stat_only_for_midnight_bargain_and_infernalist_%'
# уникальные предметы: (класс, название, база) на русском клиенте
AYAH = ('Шлемы', 'Лик Айи', 'Обруч с чётками')
PRICE = ('Шлемы', 'Кровавая цена', 'Свирепый большой шлем')
THORNS = ('Шлемы', 'Терновый венец', 'Венок из ветвей')
RAIN = ('Шлемы', 'Несущий дождь', 'Украшенный шлем')
ACUITY = ('Шлемы', 'Указ о проницательности', 'Древний забранный шлем')
VEIL = ('Шлемы', 'Покров ночи', 'Корона мученика')
CHAOS = ('Шлемы', 'Взгляд хаоса', 'Племенная маска')
ATZIRI = ('Шлемы', 'Презрение Атзири', 'Венец из золота')
SUN = ('Шлемы', 'Гребень чёрного солнца', 'Обмотанный большой шлем')
KAOM = ('Нательные доспехи', 'Сердце Каома', 'Доспех завоевателя')
VESSEL = ('Нательные доспехи', 'Затонувшее судно', 'Рыцарский доспех')
DAWN = ('Нательные доспехи', 'Окутывающий рассвет', 'Облачение пилигрима')
WRITHE = ('Нательные доспехи', 'Призрачные изгибы', 'Рваное платье')
GRASP = ('Нательные доспехи', 'Железная хватка', 'Рыцарский доспех')
LEVIATHAN = ('Нательные доспехи', 'Левиафан', 'Доспех вождя')
COIL = ('Нательные доспехи', 'Электрошок', 'Фамильный доспех')
CLOAK = ('Нательные доспехи', 'Накидка пламени', 'Шёлковое платье')
DORYANI = ('Нательные доспехи', 'Прототип Дориани', 'Чешуйчатый доспех')
ROBE = ('Нательные доспехи', 'Проба', 'Ратное облачение')
FINGERS = ('Перчатки', 'Древохваты', 'Клёпаные рукавицы')
BLIGHT = ('Ботинки', 'Сумрачная пагуба', 'Тяжёлые сабатоны')
BRACE = ('Перчатки', 'Небесный хват', 'Рукавицы разрушителя')
ANVIL = ('Амулеты', 'Наковальня', 'Амулет с кровавым камнем')
FAITH = ('Амулеты', 'Безукоризненная приверженность', 'Солнечный амулет')
GAZE = ('Амулеты', 'Вечный взор', 'Лазурный амулет')
XOPH = ('Амулеты', 'Кровь Ксофа', 'Амулет с янтарём')
GIRDLE = ('Пояса', 'Кровавый кушак', 'Ремень из пластин')
NECK = ('Колчаны', 'Пронзатель шей', 'Колчан пронзающих стрел')
NIGHT = ('Ростовые щиты', 'Наступление ночи', 'Ледяная крепость')
MAHUXOTL = ('Гербовые щиты', 'Махинации Махушотля', 'Гербовый щит знамения')
HAMMER = ('Одноручные булавы', 'Туманность', 'Проклятый молот')
RING = ('Кольца', 'Проба', 'Кольцо с рубином')
SMALL, MEDIUM, LARGE, HUGE = 840, 966, 1092, 1260      # радиусы самоцветов в единицах дерева: 1000, 1150, 1300 и 1500 игры × 0,84


@unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
class PoolCase(unittest.TestCase):
    """Герой из настоящих узлов дерева и предметов."""

    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(REAL)
        cls.values, cls.lines = (json.loads((STATIC / name).read_text(encoding='utf-8')) for name in ('treevalues.json', 'treestats.json'))
        cls.tree, cls.asc = (treeplan.load_geo(STATIC / name) for name in ('tree.json', 'ascendancy.json'))
        cls.kinds = treeplan.sorts(cls.tree, cls.asc)
        cls.near = dict(cls.asc['near'], **cls.tree['near'])

    def node(self, gid):
        """Узел дерева со свойством игры gid (их несколько — первый по id)."""
        got = sorted(n for n, rows in self.values.items() if any(g == gid for g, _v in rows))
        self.assertTrue(got, 'в дереве нет узла со свойством %s' % gid)
        return got[0]

    def hero(self, *nodes, attrs=None, level=None, counts=None, penalty=0, **flat):
        """Герой с узлами nodes (id или свойство игры), атрибутами attrs и плоскими статами flat (life=1000)."""
        ids = [n if n in self.kinds else self.node(n) for n in nodes]
        values = heromodel.hero_values(self.cat, self.values, ids, self.kinds, self.near)
        return heromodel.context(self.cat, values, ids, level=level, attrs=attrs, given=flat, penalty=penalty, counts=counts)

    def item(self, what, *lines, props=(), rarity='Уникальный', runes=()):
        cls_ru, name, base = what
        text = item_text(cls_ru, rarity, name, base, props=props, mods=[UNI + ln for ln in lines], ilvl=82,
                         extra=[['%s (rune)' % ln for ln in runes]] if runes else [])
        return itemcopy.identify(self.cat, itemcopy.parse(text))

    def past_shield(self, pct):
        """Узел «#% of Damage taken bypasses Energy Shield» с числом pct."""
        return next(n for n, rows in sorted(self.values.items()) if ['base_all_damage_bypass_energy_shield_%', pct] in rows)

    def pair(self, what, *lines, **kw):
        it = self.item(what, *lines, **kw)
        return itemstats.passport(self.cat, it), it.get('cls_id')

    def total(self, hero, sids, *items, field='total'):
        got = heromodel.totals(self.cat, hero, items)
        return got[sids][field] if isinstance(sids, str) else tuple(got[s][field] for s in sids)


class SpentTest(PoolCase):
    """Запас, которого у героя нет."""

    def test_reserved_life(self):
        """«Reserves 33% of Life» у трёх узлов Инферналистки. 3000 здоровья: в окне героя — 3000, под удар остаётся 2010 с одним
        узлом, 1020 с двумя, 30 с тремя. Их прибавки — от всего здоровья: «+1 to Maximum Mana per 6 Maximum Life» — 500,
        «+1 to Maximum Energy Shield per 8» — 375, «+1 to Spirit per 25» — 120."""
        three = sorted(n for n, rows in self.values.items() if any(g == RESERVED for g, _v in rows))
        self.assertEqual(len(three), 3)
        self.assertEqual(self.total(self.hero(*three, life=3000), ('life', 'mana', 'es', 'spirit')), (3000, 500, 375, 120))
        left = []
        for n in range(4):
            hero = self.hero(*three[:n], life=3000)
            left.append(bossdanger.hero_of({'life': 3000, 'traits': heromodel.traits(self.cat, hero)}, {})['life'])
        self.assertEqual(left, [3000, 2010, 1020, 30])

    def test_a_rune_takes_its_share_of_the_whole_life(self):
        """Руна «Дарует 10% от максимума здоровья в виде … рунического барьера»: занятое узлами здоровье максимума не меняет, поэтому
        при 3000 здоровья барьер — 300 и без узлов Инферналистки, и с двумя. Под удар с ними остаётся 1020 + 300. А у героя с узлом
        «Maximum Life is 1» здоровья 1, и руне взять от него нечего."""
        two = sorted(n for n, rows in self.values.items() if any(g == RESERVED for g, _v in rows))[:2]
        vest = self.pair(ROBE, runes=['Дарует 10% от максимума здоровья в виде дополнительного максимума рунического барьера'])
        self.assertEqual([self.total(self.hero(*n, life=3000), ('life', 'ward'), vest) for n in ((), two)], [(3000, 300)] * 2)
        hero = self.hero(*two, life=3000)
        found = bossdanger.hero_of({'life': 3000, 'ward': 300, 'traits': heromodel.traits(self.cat, hero, [vest])}, {})
        self.assertEqual((found['life'], found['ward'], found['pool']), (1020, 300, 1320))
        one = self.node('keystone_chaos_inoculation')
        gone = herostats.version_voids(herostats.void_rules(self.cat), {'nodes': [{'id': one}]}, self.lines)
        self.assertEqual(self.total(heromodel.context(self.cat, self.values, [one], given={'life': 3000}, voided=gone), ('life', 'ward'), vest), (1, 0))

    def test_life_of_strength_is_halved(self):
        """«Inherent Life granted by Strength is halved»: 80-й уровень и 400 силы — 28 + 12 × 79 + 2 × 400 = 1776, с узлом 976 + 400 =
        1376. Узел с перчаток «Древохваты» («Кровь гиганта») — то же; «Вы можете брать двуручные топоры … в одну руку» шлема
        «Несущий дождь» здоровья не трогает."""
        plain, taken = (self.hero(*n, level=80, attrs={'str': 400}) for n in ((), ('keystone_giants_blood',)))
        self.assertEqual([self.total(h, 'life') for h in (plain, taken)], [1776, 1376])
        gloves, helmet = self.pair(FINGERS, 'Кровь гиганта'), self.pair(RAIN, 'Вы можете брать двуручные топоры, булавы и мечи в одну руку')
        self.assertEqual([self.total(plain, 'life', x) for x in (gloves, helmet)], [1376, 1776])
        self.assertEqual(self.total(taken, 'life', gloves), 1376)       # узел и перчатки — одна половина, а не четверть

    def test_energy_shield_becomes_mana(self):
        """«Convert 100% of maximum Energy Shield to maximum Mana»: 1000 энергощита и 200 маны — щита нет, маны 1200. Та же строка
        на шлеме «Лик Айи» со своими 200 энергощита — 1400 маны."""
        self.assertEqual(self.total(self.hero('keystone_eldritch_battery', es=1000, mana=200), ('es', 'mana')), (0, 1200))
        mask = self.pair(AYAH, 'Мистический накопитель', props=['Энергетический щит: 200'])
        self.assertEqual(self.total(self.hero(es=1000, mana=200), ('es', 'mana'), mask), (0, 1400))

    def test_evasion_becomes_armour(self):
        """«Converts all Evasion Rating to Armour»: броня 100 и уклонение 1000 — броня 1100, уклонения нет. Дальше действуют только
        увеличения брони: узел на 15% уклонения ничего не даёт."""
        more = next(n for n, rows in sorted(self.values.items()) if rows == [['evasion_rating_+%', 15]] and self.kinds[n] == 'small')
        for nodes in ((), (more,)):
            hero = self.hero('keystone_iron_reflexes', *nodes, armour=100, evasion=1000)
            self.assertEqual(self.total(hero, ('armour', 'evasion')), (1100, 0))

    def test_stats_the_hero_does_not_have(self):
        """«50% less Spirit» — 100 духа станет 50; «You have no Spirit» узла и нагрудника «Сердце Каома» — 0; «You have no Mana» узла и
        «Магия крови» на шлеме «Кровавая цена» — 0; «Нет энергетического щита» амулета «Безукоризненная приверженность» — 0."""
        spirit = [self.total(self.hero(*n, spirit=100), 'spirit') for n in ((), ('keystone_lord_of_the_wilds',), ('keystone_darkness',))]
        self.assertEqual(spirit, [100, 50, 0])
        self.assertEqual(self.total(self.hero(spirit=100), 'spirit', self.pair(KAOM, 'У вас отсутствует дух')), 0)
        self.assertEqual(self.total(self.hero('keystone_blood_magic', mana=500), 'mana'), 0)
        self.assertEqual(self.total(self.hero(mana=500), 'mana', self.pair(PRICE, 'Магия крови')), 0)
        self.assertEqual(self.total(self.hero(es=500), 'es', self.pair(FAITH, 'Нет энергетического щита')), 0)

    def test_the_build_is_not_asked_for_such_a_stat(self):
        """Узел стоит в версии дерева этапа — стат этапу не нужен: «You have no Spirit» — дух, «You have no Mana» — мана. «Converts all
        Evasion Rating to Armour» уклонения не отменяет: оно станет бронёй."""
        rules = herostats.void_rules(self.cat)
        for gid, want in (('keystone_darkness', {'spirit'}), ('keystone_blood_magic', {'mana'}), ('keystone_iron_reflexes', set())):
            self.assertEqual(set(herostats.version_voids(rules, {'nodes': [{'id': self.node(gid)}]}, self.lines)), want, gid)

    def test_the_list_of_the_stage_when_a_stat_is_converted(self):
        """Чистая функция: другой стат этап назвал и сам — он остаётся на своём месте, второго такого нет; два превращения навстречу друг
        другу («Converts all Evasion Rating to Armour» и «Затонувшее судно») списка не меняют; превращений нет — тот же билд."""
        rows = lambda *ids: [{'id': x} for x in ids]      # noqa: E731
        own, common = {'order': rows('evasion'), 'sum': rows('life'), 'tie': rows('armour')}, {'order': rows('evasion'), 'sum': rows('life'), 'tie': []}
        at = {'stats': rows('evasion', 'life', 'armour'), 'lists': {'ring': dict(own, own=True), 'body': dict(common, own=False)}}
        got = herostats.turn_lists(at, {'evasion': 'armour'})
        self.assertEqual(got['stats'], rows('life', 'armour'))
        self.assertEqual(got['lists'], {'ring': {'own': True, 'order': [], 'sum': rows('life'), 'tie': rows('armour')},
                                        'body': {'own': False, 'order': rows('armour'), 'sum': rows('life'), 'tie': []}})
        self.assertEqual(at['stats'], rows('evasion', 'life', 'armour'))
        self.assertIs(herostats.turn_lists(at, {}), at)
        reflexes = heromodel.context(self.cat, self.values, [self.node('keystone_iron_reflexes')])
        self.assertEqual(heromodel.turned_whole(reflexes), {'evasion': 'armour'})
        vessel = self.pair(VESSEL, 'Преобразует всю броню в уклонение')
        self.assertEqual(heromodel.turned_whole({}, [vessel]), {'armour': 'evasion'})
        self.assertEqual(heromodel.turned_whole(reflexes, [vessel]), {})

    def test_resistances_the_hero_does_not_have(self):
        """«Покров ночи» — нет сопротивлений стихиям, «Левиафан» — молнии, «Взгляд хаоса» — хаосу. Стата нет, поэтому и штраф за акты
        не снимается: 0, а не −60."""
        hero = self.hero(penalty=60, **dict.fromkeys(RES, 90))
        self.assertEqual(self.total(hero, RES), (30, 30, 30, 90))
        for what, line, want in ((VEIL, 'У вам нет сопротивлений к стихиям', (0, 0, 0, 90)),
                                 (LEVIATHAN, 'У вас отсутствует сопротивление молнии', (30, 30, 0, 90)),
                                 (CHAOS, 'Сопротивление хаосу равно нулю', (30, 30, 30, 0))):
            self.assertEqual(self.total(hero, RES, self.pair(what, line)), want, line)

    def test_resistances_go_with_every_augment(self):
        """«-4% to all Elemental Resistances per non-Idol Augment in your Equipment»: шесть вставок — −24% к огню, холоду и молнии;
        хаоса строка не касается."""
        gid = 'resist_all_elements_%_per_socketed_non_idol_augment'
        hero = self.hero(gid, counts={'augments': 6}, **dict.fromkeys(RES, 75))
        self.assertEqual(self.total(hero, RES), (51, 51, 51, 75))
        self.assertEqual(self.total(self.hero(gid, counts={'augments': 0}, res_fire=75), 'res_fire'), 75)

    def test_attributes_give_no_life_and_mana(self):
        """Первый уровень: здоровье 28 и мана 34. «Интеллект не дарует изначальные бонусы» («Окутывающий рассвет»): 200 интеллекта маны
        не дают (без доспеха 34 + 400). «Железная хватка» и «Железная воля» нагрудника «Железная хватка» — «Gain no inherent bonus
        from Strength»: 200 силы здоровья не дают (без него 28 + 400)."""
        hero = self.hero(level=1, attrs={'str': 200, 'int': 200})
        self.assertEqual(self.total(hero, ('life', 'mana')), (428, 434))
        self.assertEqual(self.total(hero, ('life', 'mana'), self.pair(DAWN, 'Интеллект не дарует изначальные бонусы')), (428, 34))
        for line in ('Железная хватка', 'Железная воля'):
            self.assertEqual(self.total(hero, ('life', 'mana'), self.pair(GRASP, line)), (28, 434), line)

    def test_life_and_mana_become_energy_shield(self):
        """«Призрачные изгибы»: 35% от 1000 здоровья становится энергощитом — 650 и 350. «Презрение Атзири»: 10% от 2000 здоровья —
        щитом сверх, здоровье то же. «Вечный взор»: 5% от 1000 маны — 50 щита."""
        self.assertEqual(self.total(self.hero(life=1000), ('life', 'es'), self.pair(
            WRITHE, '35% от максимума здоровья становится энергетическим щитом')), (650, 350))
        self.assertEqual(self.total(self.hero(life=2000), ('life', 'es'), self.pair(
            ATZIRI, 'Добавляет 10(10-15)% от максимума здоровья в виде дополнительного максимума энергетического щита')), (2000, 200))
        self.assertEqual(self.total(self.hero(mana=1000), ('mana', 'es'), self.pair(
            GAZE, 'Дарует 5(4-6)% от максимума маны в виде дополнительного максимума энергетического щита')), (1000, 50))


class BlowTest(PoolCase):
    """Что удар снимает с героя — строками узлов и предметов (раздел taken таблицы статов)."""
    DATA = type('Data', (), {'crit': 1.3})      # крит монстра — на 30% больше (bossdanger)

    def target(self, hero=None, *items, life=1000, es=0, armour=0, ward=0, evasion=0, **res):
        """Герой глазами счёта удара: черты — из узлов и предметов."""
        tot = {'life': life, 'es': es, 'armour': armour, 'ward': ward, 'evasion': evasion, **{s: res.get(s, 0) for s in RES}}
        return bossdanger.hero_of(dict(tot, traits=heromodel.traits(self.cat, hero, items)), {})

    def hit(self, target, how='hit', **types):
        """Сколько прошло после брони и сопротивлений — всего, целым."""
        return int(sum(bossdanger.parts(sorted(types.items()), target, 1.0, how)) + 0.5)

    def test_damage_past_the_energy_shield(self):
        """«5% of Damage taken bypasses Energy Shield» узла дерева и 10% узла Бездушной формы. Здоровья 500, щита 5000, удар 5200:
        всё в щит — герой жив; 10% мимо — 520 здоровья, и герой мёртв, хотя щит цел: удар стоит всего запаса. Урон во времени
        1000 в секунду: 500 здоровья кончатся через 5 секунд, а не через 5,5."""
        plain, bare = (self.target(self.hero(*n), life=500, es=5000) for n in ((), (self.past_shield(10),)))
        self.assertEqual([bossdanger.through('hit', 5200, 0, t) >= t['pool'] for t in (plain, bare)], [False, True])
        self.assertEqual([round(t['pool'] / bossdanger.through('dot', 1000, 0, t), 6) for t in (plain, bare)], [5.5, 5.0])
        # числа у них одни, а ответы разные: память прогноза их не путает
        self.assertEqual([plain[k] for k in ('life', 'es', 'pool', 'armour', 'res')], [bare[k] for k in ('life', 'es', 'pool', 'armour', 'res')])
        self.assertNotEqual(bossdanger.hero_key(plain), bossdanger.hero_key(bare))
        # 5% мимо щита: 260 здоровья из 500 — жив
        few = self.target(self.hero(self.past_shield(5)), life=500, es=5000)
        self.assertLess(bossdanger.through('hit', 5200, 0, few), few['pool'])

    def test_damage_that_mana_takes(self):
        """Случай автора 01.01.2027: сапфир «6% от получаемого урона берётся сначала из маны вместо здоровья» окно писало «не в счёт». 1975
        здоровья держатся как 2101, пока маны хватает (126); «Разум превыше материи» отдаёт мане весь урон — запас
        складывается; строки складываются, но не больше 100%; кончилась мана — урон идёт в здоровье."""
        mine, whole = self.node('base_damage_removed_from_mana_before_life_%'), 'passive_keystone_mind_over_matter'
        jewel = self.pair(('Самоцветы', 'Химерическое дыхание', 'Сапфир'), '6% от получаемого урона берется сначала из маны вместо здоровья', rarity='Редкий')
        hero = lambda *n, mana=0: self.hero(*n, level=80, attrs={'int': 0}, mana=mana)       # noqa: E731
        have = self.total(hero(), 'mana')
        self.assertEqual(self.target(hero(), life=1975)['life'], 1975)
        self.assertEqual(self.target(hero(), jewel, life=1975)['life'], 2101)
        self.assertEqual(self.target(hero(whole), life=1975)['pool'], 1975 + have)
        self.assertEqual(self.target(hero(whole, mine), jewel, life=1975)['life'], 1975 + have)
        # маны меньше, чем нужно этой доле, — только она сама
        self.assertEqual(self.target(hero(mana=50 - have), jewel, life=1975)['life'], 2025)
        # здоровье узлом 1 — запас держит мана; занятое здоровье мана не заменит
        self.assertEqual(bossdanger.hero_of({'life': 1975, 'es': 0, 'traits': {'ci': 1, 'mana': (100, 700)}}, {})['life'], 701)
        self.assertEqual(bossdanger.hero_of({'life': 1000, 'es': 0, 'traits': {'reserved': 50, 'mana': (20, 700)}}, {})['life'], 625)

    def test_what_the_mana_itself_adds(self):
        """У «Разума превыше материи» каждая единица маны — запас, и окно её называет; с 4% урона из маны лишняя мана ничего не растит."""
        ring, plain = self.pair(RING, '+100 к максимуму маны', rarity='Редкий'), self.pair(RING, rarity='Редкий')
        firm = toughness.Toughness(1000, lambda v: 0)
        for nodes, more in ((('passive_keystone_mind_over_matter',), True), (('damage_from_mana1',), False), ((), False)):        # узел на 4%: 82 маны на 1976 здоровья хватает
            hero = self.hero(*nodes, level=80, attrs={'int': 0}, life=1000)
            sides = [[plain], [ring]]
            sums = [heromodel.totals(self.cat, hero, pairs) for pairs in sides]
            got = herostats.mana_part(self.cat, hero, firm, sides, sums)
            self.assertEqual(got is not None, more, nodes)
            if more:
                self.assertEqual(got[2] - got[1], 100)
                self.assertAlmostEqual(math.exp(got[0]), (sums[1]['life']['total'] + got[2]) / (sums[1]['life']['total'] + got[1]))
                named = herostats.blow_parts(self.cat, hero, firm, sides, sums, 0, ([], []), set(), 'ru')['of']
                self.assertEqual([(x['text'], x['up']) for x in named], [('Мана %d → %d' % got[1:], True)])

    def test_damage_past_the_energy_shield_meets_the_ward(self):
        """Рунический барьер стоит за энергощитом: урон мимо щита снимает здоровье и барьер. 15% мимо щита 5000: у героя с 300
        здоровья — удар 2000, а с барьером 300 — 4000; урон 1000 в секунду он держит 2 секунды, а с барьером — 4."""
        past = self.hero(self.past_shield(10), self.past_shield(5))
        got = []
        for ward in (0, 300):
            t = self.target(past, life=300, es=5000, ward=ward)
            got.append(([bossdanger.through('hit', d, 0, t) >= t['pool'] - 1e-6 for d in (1990, 2000, 3990, 4000)],
                        round(t['pool'] / bossdanger.through('dot', 1000, 0, t), 6)))
        self.assertEqual(got, [([False, True, True, True], 2), ([False, False, False, True], 4)])

    def test_the_bypass_of_a_helmet(self):
        """«10% получаемого урона обходит энергетический щит» шлема «Презрение Атзири»: вместе с узлом на 10% — 20%."""
        helmet = self.pair(ATZIRI, '10% получаемого урона обходит энергетический щит')
        got = [self.target(self.hero(*n), helmet, es=5000).get('bypass') for n in ((), (self.past_shield(10),))]
        self.assertEqual(got, [0.1, 0.2])

    def test_the_energy_shield_not_above_armour(self):
        """«You cannot Recover Energy Shield to above Armour»: щит 3000, броня 1000 — под удар идёт 1000 щита."""
        gid = 'keystone_alternate_es_recovery'
        self.assertEqual([self.target(self.hero(*n), es=3000, armour=1000)['es'] for n in ((), (gid,))], [3000, 1000])

    def test_the_energy_shield_the_hero_sacrifices(self):
        """«Вечное жертвоприношение» щита «Махинации Махушотля» (подсказка игры: «When you reach full Energy Shield, Sacrifice all Energy
        Shield to gain +5% to all Maximum Resistances for 4 seconds»): в окне героя энергощит прежний, а под удар его нет."""
        shield = self.pair(MAHUXOTL, 'Вечное жертвоприношение')
        self.assertEqual(self.total(self.hero(es=3000), 'es', shield), 3000)
        self.assertEqual([[self.target(self.hero(), *x, es=3000, ward=200)[k] for k in ('es', 'pool')] for x in ((), (shield,))],
                         [[3000, 4200], [0, 1200]])

    def test_damage_over_time_is_stronger(self):
        """«Take 50% more Damage over Time if you haven't started taking Damage over Time in the past second»: 1240 огнём в секунду при 75% —
        310, а с узлом 465; удары прежние. 1000 здоровья кончатся за 2,2 секунды вместо 3,2 — «может убить», а не «не убьёт»."""
        plain, stop = (self.target(self.hero(*n), res_fire=75) for n in ((), ('keystone_heartstopper',)))
        self.assertEqual([self.hit(t, how, fire=1240) for t in (plain, stop) for how in ('hit', 'dot')], [310, 310, 310, 465])
        burn = [('fire', 1240)]
        self.assertEqual([bossdanger.kind(self.DATA, 'dot', 1, None, burn, burn, t)['cls'] for t in (plain, stop)], ['safe', 'may'])

    def test_critical_damage_against_the_hero(self):
        """«Hits against you have 50% more Critical Damage Bonus»: крит босса сильнее обычного на 30%, с узлом — на 45%; то же —
        «Вдохновение болью» на шлеме «Терновый венец»."""
        crits = [self.target(self.hero()), self.target(self.hero('keystone_pain_attunement')),
                 self.target(self.hero(), self.pair(THORNS, 'Вдохновение болью'))]
        self.assertEqual([round(bossdanger.crit_of(self.DATA, None, t), 6) for t in crits], [1.3, 1.45, 1.45])
        # удар 750 по 1000 здоровья: критом 975 — «не убьёт», с узлом 1087,5 — «может убить только критом»
        hit = [('physical', 750)]
        self.assertEqual([round(bossdanger.value(self.DATA, 'hit', 1, hit, t), 1) for t in crits], [975, 1087.5, 1087.5])
        self.assertEqual([[bossdanger.kind(self.DATA, 'hit', 1, None, hit, hit, t)[k] for k in ('cls', 'why')] for t in crits],
                         [['safe', '']] + [['may', 'crit']] * 2)

    def test_physical_damage_taken_as_another(self):
        """Удар 1000 физического урона без брони. «20% of Physical Damage taken as Chaos Damage» с 50% сопротивления хаосу: 800 + 100.
        «Накидка пламени», 50% уроном от огня с 75%: 500 + 125. «Электрошок», 40% ударов — уроном от молнии с 0%: 1000, а с 75% —
        600 + 100; урона во времени строка об ударах не касается."""
        gift = self.target(self.hero('physical_hit_and_dot_damage_%_taken_as_chaos'), res_chaos=50)
        self.assertEqual((self.hit(gift, physical=1000), self.hit(gift, 'dot', physical=1000)), (900, 900))
        cloak = self.target(self.hero(), self.pair(CLOAK, '50% получаемого физического урона становится уроном от огня'), res_fire=75)
        self.assertEqual(self.hit(cloak, physical=1000), 625)
        coil = self.pair(COIL, '40(30-50)% получаемого физического урона от ударов становится уроном от молнии')
        self.assertEqual([self.hit(self.target(self.hero(), coil, res_lightning=r), physical=1000) for r in (0, 75)], [1000, 700])
        self.assertEqual(self.hit(self.target(self.hero(), coil, res_lightning=75), 'dot', physical=1000), 1000)

    def test_every_rule_says_its_line(self):
        """Каждая запись «урон одного вида становится уроном другого» говорит то же, что строка игры: «#% of Cold Damage from Hits taken as
        Fire Damage» — холод, огонь, только удары; «Body Armour grants …» — только с доспехом. У свойства без своей фразы — строки
        узла: у каждого узла они те же, что у его записей."""
        line = re.compile(r'^(Body Armour grants )?[\d#]+% of ([\w-]+) damage (from hits )?(?:is )?taken as (?:damage of a )?(\w+)', re.I)
        wide = {'elemental': ('fire', 'cold', 'lightning'), 'non-fire': ('physical', 'cold', 'lightning', 'chaos')}

        def said(text):
            m = line.match(text)
            return m and (wide.get(m[2].lower(), (m[2].lower(),)), m[4].lower(), bool(m[3]), bool(m[1]))
        rules = {gid: (tuple(r['from']), r['to'], bool(r.get('hits')), r.get('on') == ['Body Armour'])
                 for gid, r in self.cat['stats']['taken'].items() if r['as'] == 'turn'}
        self.assertGreaterEqual(len(rules), 20)
        texts, bare = self.cat['lang']['en']['stats'], set()
        for gid, rule in rules.items():
            if gid in texts:
                self.assertEqual(said(texts[gid][0]), rule, gid)
            else:
                bare.add(gid)
        for n, rows in self.values.items():
            mine = sorted(rules[g] for g, _v in rows if g in rules)
            if mine:
                self.assertEqual(sorted(filter(None, map(said, self.lines[n]))), mine, n)
                bare -= {g for g, _v in rows}
        self.assertEqual(bare, set())

    def test_every_other_damage_taken_as_fire(self):
        """«Кровь Ксофа», 20%: удар 1000 холодом при 75% к огню и 0% к холоду — 800 + 50; удар огнём не меняется."""
        blood = self.target(self.hero(), self.pair(XOPH, '20(10-20)% получаемого урона не от огня становится уроном от огня'), res_fire=75)
        self.assertEqual((self.hit(blood, cold=1000), self.hit(blood, fire=1000)), (850, 250))

    def test_armour_doubled_and_capped(self):
        """«Кровавый кушак»: «Защищает с 200% брони» и «Максимальное уменьшение … — 50%». Удар 1000 физического урона при броне 3000:
        без пояса проходит 1000 × (1 − 3000 / 13000) = 769; с двойной бронёй — 1000 × (1 − 6000 / 16000) = 625; удар 100 при той же
        броне — не меньше половины, 50 (без пояса 100 × (1 − 3000 / 4000) = 25)."""
        belt = self.pair(GIRDLE, 'Защищает с 200% брони', 'Максимальное уменьшение получаемого физического урона - 50%')
        plain, girded = self.target(self.hero(), armour=3000), self.target(self.hero(), belt, armour=3000)
        self.assertEqual([self.hit(t, physical=d) for d in (1000, 100) for t in (plain, girded)], [769, 625, 25, 50])

    def test_a_resistance_that_does_not_help(self):
        """«Сопротивление молнии не влияет на получаемый урон от молнии» («Прототип Дориани»): удар 1000 молнией при 75% — 1000, при
        −60% — тоже 1000; огонь — как всегда."""
        armour = self.pair(DORYANI, 'Сопротивление молнии не влияет на получаемый урон от молнии')
        rows = [self.target(self.hero(), armour, res_lightning=r, res_fire=75) for r in (75, -60)]
        self.assertEqual([(self.hit(t, lightning=1000), self.hit(t, fire=1000)) for t in rows], [(1000, 250), (1000, 250)])

    def test_more_damage_taken(self):
        """«10% increased Damage taken» — собственное свойство одноручного топора «Яростный рассекатель (Fury Cleaver)»: удар 1000 — 1100."""
        ru = self.cat['lang']['ru']
        line = ru['stats']['base_damage_taken_+%'][0].replace('#', '10')
        axe = self.pair(('Одноручные топоры', 'Проба', ru['bases']['Fury Cleaver']), line, rarity='Редкий')
        self.assertEqual(axe[1], 'One Hand Axe')
        self.assertEqual(self.hit(self.target(self.hero(), axe), cold=1000), 1100)

    def test_armour_and_evasion_against_chaos(self):
        """«Сумрачная пагуба»: «+40% брони также применяется к получаемому урону хаосом» и «44% уклонения также дарует уменьшение
        получаемого урона хаосом». Броня 1000 и уклонение 5000 гасят хаос, как 400 + 2200 брони — физический урон: удар 500 —
        500 × (1 − 2600 / (2600 + 5000)) = 329, с 50% сопротивления — вдвое меньше. Физический удар и урон во времени — прежние."""
        boots = self.pair(BLIGHT, '+40% брони также применяется к получаемому урону хаосом',
                          '44(40-50)% уклонения также дарует уменьшение получаемого урона хаосом')
        plain, shod = (self.target(self.hero(), *x, armour=1000, evasion=5000) for x in ((), (boots,)))
        self.assertEqual([self.hit(t, chaos=500) for t in (plain, shod)], [500, 329])
        self.assertEqual(self.hit(self.target(self.hero(), boots, armour=1000, evasion=5000, res_chaos=50), chaos=500), 164)
        self.assertEqual([(self.hit(t, physical=500), self.hit(t, 'dot', chaos=500)) for t in (plain, shod)], [(417, 500)] * 2)
        # числа героя, от которых удар теперь зависит, память прогноза не путает
        more = self.target(self.hero(), boots, armour=1000, evasion=9000)
        self.assertNotEqual(bossdanger.hero_key(shod), bossdanger.hero_key(more))
        self.assertLess(self.hit(more, chaos=500), 329)

    def test_what_works_as_armour(self):
        """«Physical Damage Reduction from Armour is based on your combined Armour and Evasion Rating» узла: уклонение 3000 при броне 1000 —
        как броня 4000: удар 1000 слабее на 29%. «60% of Evasion Rating also grants Elemental Damage reduction»: из 5000 — 3000
        против стихий, 1000 огнём — 769. Щит «добавляется к броне» своей долей. «10% дополнительного уменьшения» —
        сверх брони, а вместе с ней — не больше её предела."""
        monk = 'evasion_rating_also_reduces_physical_damage'
        self.assertEqual([self.hit(self.target(self.hero(*n), armour=1000, evasion=3000), physical=1000) for n in ((), (monk,))], [909, 714])
        finder = self.target(self.hero('elemental_damage_reduction_%_from_evasion_rating'), evasion=5000)
        self.assertEqual([self.hit(finder, **{t: 1000}) for t in ('fire', 'cold', 'lightning', 'chaos', 'physical')], [769] * 3 + [1000] * 2)
        robe = self.pair(ROBE, '30% от вашего текущего энергетического щита добавляется к вашей броне для определения вашего уменьшения получаемого '
                         'физического урона от брони', '10% дополнительного уменьшения получаемого физического урона', rarity='Редкий')
        self.assertEqual(self.hit(self.target(self.hero(), robe, es=10000, armour=1000), physical=1000), 614)
        belt = self.pair(GIRDLE, 'Максимальное уменьшение получаемого физического урона - 50%')
        self.assertEqual(self.hit(self.target(self.hero(), robe, belt, armour=11000), physical=1000), 500)

    def test_every_soak_says_its_line(self):
        """Каждая запись «стат гасит урон, как броня» и «отклонение от стата» говорит то же, что строка игры: какая доля чего, против
        какого урона и с доспехом ли. У свойства без своей фразы — строка узла."""
        damage = {'elemental': ['fire', 'cold', 'lightning'], **{t: [t] for t in ('fire', 'cold', 'lightning', 'chaos')}}
        stat = {'armour': 'armour', 'evasion rating': 'evasion', 'current energy shield': 'es', 'maximum runic ward': 'ward'}
        forms = [(re.compile(r'^(Body Armour grants )?\+?([\d#]+)% of (Armour|Evasion Rating) also (?:applies to|grants) (\w+) Damage'),
                  lambda m: ('soak', stat[m[3].lower()], damage[m[4].lower()], m[2] if m[2] == '100' else None, bool(m[1]))),
                 (re.compile(r'^Physical Damage Reduction from Armour is based on your combined Armour and (Evasion Rating)'),
                  lambda m: ('soak', stat[m[1].lower()], ['physical'], '100', False)),
                 (re.compile(r'^#% of your (current Energy Shield) is added to your Armour for\s+determining your Physical Damage Reduction'),
                  lambda m: ('soak', stat[m[1].lower()], ['physical'], None, False)),
                 (re.compile(r'^Gain Deflection Rating equal to #% of (Armour|Evasion Rating)'), lambda m: ('deflect', stat[m[1].lower()], None, None, False)),
                 (re.compile(r'^# to Deflection Rating per 10 (maximum Runic Ward)'), lambda m: ('deflect', stat[m[1].lower()], None, None, False))]
        texts, seen = self.cat['lang']['en']['stats'], 0
        for gid, r in self.cat['stats']['taken'].items():
            if r['as'] in ('soak', 'deflect'):
                with self.subTest(gid=gid):
                    said = [texts[gid][0]] if gid in texts else self.lines[self.node(gid)]
                    got = [make(m) for form, make in forms for m in map(form.match, said) if m]
                    self.assertEqual(got, [(r['as'], r['of'], r.get('to'), str(r['value']) if 'value' in r else None, r.get('on') == ['Body Armour'])])
                    seen += 1
        self.assertGreaterEqual(seen, 15)

    def test_which_roll_the_monster_takes(self):
        """«Физический урон наносящих по вам удары врагов неудачлив» — строка без числа: та же, что «удачлив», но с другим знаком. Шансы
        узлов — своим числом; «Maximum Chance to Evade is 50%» — предел, из двух — меньший."""
        line = 'Физический урон наносящих по вам удары врагов %s'
        got = [heromodel.traits(self.cat, self.hero(), [self.pair(VESSEL, line % w)]).get('rolls') for w in ('неудачлив', 'удачлив')]
        self.assertEqual(got, [(('physical', 100),), (('physical', -100),)])
        few = heromodel.traits(self.cat, self.hero('enemy_extra_damage_rolls_chance_%'), [self.pair(VESSEL, line % 'неудачлив')])['rolls']
        self.assertEqual(dict(few), {'physical': 120, 'fire': 20, 'cold': 20, 'lightning': 20, 'chaos': 20})
        hero = self.hero('maximum_chance_to_evade_is_50%')
        self.assertEqual(heromodel.traits(self.cat, hero)['evadeCap'], 50)
        self.assertEqual(heromodel.traits(self.cat, hero, [self.pair(VESSEL, 'Невозможно уклониться от вражеских атак')])['evadeCap'], 0)

    def test_deflection_of_the_hero(self):
        """Отклонение — черта героя: доли уклонения всех узлов и вещей складываются, а «+3% к предотвращаемому урону» — своё число."""
        some = [n for n, rows in sorted(self.values.items()) if ['base_deflection_rating_%_of_evasion_rating', 8] in rows][:2]
        vest = self.pair(ROBE, 'Дарует отклонение урона в размере 20% от уклонения', '10% уменьшение отклонения ударов', rarity='Редкий')
        got = heromodel.traits(self.cat, self.hero('base_deflection_rating_%_of_armour', 'base_damage_%_deflected', *some), [vest])
        self.assertEqual(got, {'deflect': (('armour', 20), ('evasion', 36)), 'deflectMore': 3, 'deflectInc': -10})

    def test_a_hero_immune_to_chaos(self):
        """«Maximum Life is 1. Immune to Chaos Damage»: здоровья нет, урона хаосом — тоже, от кого бы о нём ни узнали."""
        ci = self.target(self.hero('keystone_chaos_inoculation'), es=3000)
        self.assertEqual((ci['life'], ci['pool'], ci['ci'], self.hit(ci, chaos=500, fire=100)), (1, 3001, True, 100))

    def test_a_hero_without_such_lines_is_counted_as_before(self):
        """Ни узла, ни строки — черт нет, и удар считается прежним путём."""
        hero = self.target(self.hero(), self.pair(ROBE, '+100(90-110) к максимуму здоровья', rarity='Редкий'), es=300, armour=500, res_fire=75)
        self.assertEqual((heromodel.traits(self.cat, self.hero()), 'traits' in hero, hero['pool']), ({}, False, 1300))


class MoreTest(PoolCase):
    """Запас, который программа не видела."""

    def small(self, gid, v):
        return next(n for n, rows in sorted(self.values.items()) if rows == [[gid, v]] and self.kinds[n] == 'small')

    def test_small_nodes_are_stronger(self):
        """«50% increased effect of Small Passive Skills»: малый узел «15% increased maximum Energy Shield» даёт 22% (22,5 — целым вниз):
        из 1000 щита — 1220, а не 1150. Узлов «Характеристика», значимых и узлов Восхождения строка не касается: «+5 к силе» так и
        остаётся 5."""
        node, strong = self.small('maximum_energy_shield_+%', 15), 'small_passives_effect_+%'
        self.assertEqual([self.total(self.hero(node, *more, es=1000), 'es') for more in ((), (strong,))], [1150, 1220])
        attribute = next(n for n, k in sorted(self.kinds.items()) if k == 'attribute')
        flat = next(n for n, rows in sorted(self.lines.items()) if self.kinds.get(n) == 'small'
                    and any(attrneed.RE_FLAT.fullmatch(ln) for ln in rows))
        give = lambda *ids: attrneed.tree_gives([{'id': i, 'attr': 'str'} for i in ids], self.lines, geo=self.tree)['flat']      # noqa: E731
        hulk = self.node(strong)
        one, two = give(flat), give(flat, hulk)
        a = next(a for a, n in one.items() if n)
        self.assertEqual((give(attribute, hulk)['str'], two[a]), (give(attribute)['str'], one[a] * 3 // 2))

    def test_inherent_bonuses_are_doubled(self):
        """«20% less Attributes · Inherent bonuses gained from Attributes are doubled». 80-й уровень, 500 силы и 200 интеллекта числом:
        силы 400, здоровья 976 + 4 × 400 = 2576 (без узла 976 + 2 × 500 = 1976); интеллекта 160, маны 350 + 4 × 160 = 990 (без
        узла 350 + 400 = 750)."""
        node = self.node('gemling_double_basic_attribute_bonuses')
        got = []
        for ids in ((), (node,)):
            gives = attrneed.tree_gives([{'id': i} for i in ids], self.lines, geo=self.tree)
            attrs = attrneed.totals({'str': 500, 'dex': 0, 'int': 200}, gives['flat'], attrneed.percents(gives))
            got.append((attrs['str'], attrs['int']) + self.total(self.hero(*ids, level=80, attrs=attrs), ('life', 'mana')))
        self.assertEqual(got, [(500, 200, 1976, 750), (400, 160, 2576, 990)])

    def test_chaos_resistance_is_doubled(self):
        """«+10% to Maximum Chaos Resistance · Chaos Resistance is doubled»: 30% — это 60%, предел 85%."""
        gid = 'chaos_damage_resistance_is_doubled'
        got = [self.total(self.hero(*n, res_chaos=30), 'res_chaos', field=f) for n in ((), (gid,)) for f in ('total', 'cap')]
        self.assertEqual(got, [30, 75, 60, 85])

    def test_the_body_armour_grants(self):
        """Кузнец: «Body Armour grants 15% increased maximum Life», «… 30% increased Spirit», «… +75% to Fire Resistance» и «+200 to Armour
        for each Connected Notable Passive Skill Allocated» — с доспехом 1000 здоровья станет 1150, 100 духа — 130, огонь 75%, броня —
        три узла по 200. Без доспеха строки «Body Armour grants …» не дают ничего; «20% increased Strength» — тоже."""
        nodes = ['body_armour_grants_x_maximum_life_+%', 'body_armour_grants_spirit_+%', 'body_armour_grants_x_base_fire_damage_resistance_%',
                 'connected_notables_grant_armour_display']
        hero, armour = self.hero(*nodes, life=1000, spirit=100), self.pair(ROBE, rarity='Обычный')
        self.assertEqual(self.total(hero, ('life', 'spirit', 'res_fire', 'armour'), armour), (1150, 130, 75, 600))
        self.assertEqual(self.total(hero, ('life', 'spirit', 'res_fire', 'armour')), (1000, 100, 0, 600))
        strong = [{'id': self.node('body_armour_grants_x_strength_+%')}]
        self.assertEqual([attrneed.tree_gives(strong, self.lines, geo=self.tree, armour=a)['inc']['str'] for a in (True, False)], [20, 0])
        burn = self.hero('body_armour_grants_x_physical_damage_taken_%_as_fire')
        self.assertEqual([heromodel.traits(self.cat, burn, x) for x in ((armour,), ())], [{'turn': (('physical', 'fire', 25, True),)}, {}])

    def test_fire_resistance_grants_cold_and_lightning(self):
        """«Modifiers to Fire Resistance also grant Cold and Lightning Resistance at 50% of their value»: кольцо с +40% к огню и +10% ко
        всем стихиям — огонь 50, холод и молния 10 + 20 (строка обо всех стихиях половиной не идёт). «Body Armour grants +75% to Fire
        Resistance» — тоже строка об огне: 37 холода и молнии (37,5 — вниз). «Modifiers to Maximum Fire Resistance also grant Maximum
        Cold and Lightning Resistance»: +3% к максимуму огня — 78% у всех трёх."""
        ring = self.pair(RING, '+40(36-40)% к сопротивлению огню', '+10(8-10)% к сопротивлению всем стихиям', rarity='Редкий')
        half = 'modifiers_to_fire_resistance_also_apply_to_cold_lightning_resistance_at_%_value'
        self.assertEqual([self.total(self.hero(*n), RES[:3], ring) for n in ((), (half,))], [(50, 10, 10), (50, 30, 30)])
        smith = self.hero(half, 'body_armour_grants_x_base_fire_damage_resistance_%')
        self.assertEqual(self.total(smith, RES[:3], self.pair(ROBE, rarity='Обычный')), (75, 37, 37))
        top = 'modifiers_to_maximum_fire_resistance_apply_to_maximum_cold_and_lightning_resistance'
        line = self.cat['lang']['ru']['stats']['base_maximum_fire_damage_resistance_%'][0].replace('#', '3')
        shield = self.pair(NIGHT, line if line.startswith('+') else '+' + line)
        self.assertEqual([self.total(self.hero(*n), RES[:3], shield, field='cap') for n in ((), (top,))], [(78, 75, 75), (78, 78, 78)])

    def test_armour_from_other_stats(self):
        """1000 уклонения: «Дарует 20% уклонения в виде дополнительной брони» шлема «Указ о проницательности» — 200 брони, уклонение то
        же. «Преобразует всю броню в уклонение» доспеха «Затонувшее судно» — его 300 брони и 500 героя станут уклонением. «+1 к броне
        за единицу силы» при 200 силы и «+2 к броне за 1 духа» при 100 духа — 200."""
        both = ('armour', 'evasion')
        gain = 'Дарует 20(15-30)% уклонения в виде дополнительной брони'
        self.assertEqual(self.total(self.hero(evasion=1000), both, self.pair(ACUITY, gain)), (200, 1000))
        self.assertEqual(self.total(self.hero(armour=500, evasion=1000), both, self.pair(
            VESSEL, 'Преобразует всю броню в уклонение', props=['Броня: 300'])), (0, 1800))
        for line, hero in (('+1 к броне за единицу силы', {'attrs': {'str': 200}}), ('+2 к броне за 1 духа', {'spirit': 100})):
            self.assertEqual(self.total(self.hero(**hero), 'armour', self.pair(ROBE, line, rarity='Редкий')), 200, line)

    def test_a_share_of_evasion_is_not_rounded(self):
        """Два героя сайта лестницы 1.0. «Gain 8% of Evasion Rating as extra Armour»: 2149 брони и 2157 уклонения при 297% — броня
        9217 (172,56 из уклонения; целым, 173, вышло бы 9218); 2073 и 767 при 379% и «на 50% меньше» — 5112 (61,36, а не 61).
        Доля здоровья — целым: «10% от максимума здоровья» от 2857 при 51% — 432 энергощита (286; дробью, 285,7, вышло бы 431).
        Маны — так же: 5% от 1010 при 100% — 102 (51), а не 101."""
        gain = next(n for n, rows in sorted(self.values.items()) if ['evasion_rating_%_to_gain_as_armour', 8] in rows)
        for armour, evasion, inc, more, whole in ((2149, 2157, 297, None, 9217), (2073, 767, 379, -50, 5112)):
            hero = self.hero(gain, armour=armour, evasion=evasion)
            hero['fixed'].setdefault('armour', {})['inc'] = [(inc, 'tree')]
            if more:
                hero['fixed']['armour']['more'] = [(more, 'tree', 'witchhunter_armour_evasion_+%_final')]
            self.assertEqual(self.total(hero, 'armour'), whole)
        for flat, inc, who, line, whole in (
                ({'life': 2857}, 51, ATZIRI, 'Добавляет 10(10-15)% от максимума здоровья в виде дополнительного максимума энергетического щита', 432),
                ({'mana': 1010}, 100, GAZE, 'Дарует 5(4-6)% от максимума маны в виде дополнительного максимума энергетического щита', 102)):
            hero = self.hero(**flat)
            hero['fixed'].setdefault('es', {})['inc'] = [(inc, 'tree')]
            self.assertEqual(self.total(hero, 'es', self.pair(who, line)), whole)

    def test_a_part_of_the_stats_is_the_same_count(self):
        """Спрошены не все статы («Крафт» пересчитывает только те, что меняет предмет): строка, что берёт один стат из другого, — узел или
        строка предмета — действует и тогда. Порядок статов в ответе — порядок таблицы, хоть считаются они по очереди превращений."""
        def index(p):
            lay = {}
            for x in p['layered']:
                lay.setdefault(x['stat'], []).append(x)
            return lay, p['parts'], heromodel.tied(self.cat, p)
        vessel = self.pair(VESSEL, 'Преобразует всю броню в уклонение', props=['Броня: 300'])
        for hero, item in ((self.hero('keystone_iron_reflexes', evasion=1000), self.pair(RING, '+100 к максимуму здоровья')),
                           (self.hero(armour=500, evasion=1000), vessel)):
            full = heromodel.totals(self.cat, hero, [item], detail=False)
            self.assertEqual(list(full), list(self.cat['stats']['stats']))
            for sid in ('armour', 'evasion'):
                for kw in ({}, {'index': index}):
                    got = heromodel.totals(self.cat, hero, [item], detail=False, only={sid}, **kw)
                    self.assertEqual(got[sid], full[sid], (item[0]['name'] if 'name' in item[0] else sid, sid, bool(kw)))

    def test_only_the_tied_stats_are_counted_together(self):
        """«Converts all Evasion Rating to Armour» у героя и «1 к броне за 1 духа» на нагруднике. Спрошено здоровье — посчитано оно одно,
        спрошено уклонение — с ним броня и дух: «Крафт» спрашивает тысячи раз, лишние статы — секунды."""
        robe = self.pair(ROBE, self.cat['lang']['ru']['stats']['armour_+_per_1_spirit'][0].replace('#', '1'))
        count = lambda *only: set(heromodel.totals(self.cat, self.hero('keystone_iron_reflexes'), [robe], False, only))      # noqa: E731
        self.assertEqual([count('life'), count('evasion')], [{'life'}, {'evasion', 'armour', 'spirit'}])

    def test_life_and_evasion_from_attributes(self):
        """«+1 to Maximum Life per 4 Dexterity»: 103 ловкости — 25 здоровья. «3% increased Evasion Rating per 10 Intelligence»: 105
        интеллекта — 30%: 1000 уклонения — 1300."""
        self.assertEqual(self.total(self.hero('X_life_per_4_dexterity', attrs={'dex': 103}, life=1000), 'life'), 1025)
        self.assertEqual(self.total(self.hero('evasion_+%_per_10_intelligence', attrs={'int': 105}, evasion=1000), 'evasion'), 1300)

    def test_support_gems_of_a_colour(self):
        """«5% increased Maximum Life if you have at least 10 Red Support Gems Socketed»: девять красных — 1000, десять — 1050; так же мана с
        синими. «+1% to Maximum Fire Resistance per 3 Red Support Gems Socketed»: восемь — +2%. «+2% to Maximum Fire Resistance if you
        have at least 5 Red …»: четыре — 0, пять — +2%; холод — с синими, молния — с зелёными, и чужой цвет не в счёт. «+1% to all
        Maximum Elemental Resistances if you have at least 5 Red, Green and Blue …» — когда пять есть каждого цвета."""
        none = dict.fromkeys(('supports.str', 'supports.dex', 'supports.int', 'supports.each'), 0)
        count = lambda key, n: dict(none, **{'supports.' + key: n})      # noqa: E731
        for sid, key, gem in (('life', 'str', 'maximum_life_+%_if_10_red_supports_socketed'),
                              ('mana', 'int', 'maximum_mana_+%_if_10_blue_supports_socketed')):
            got = [self.total(self.hero(gem, counts=count(k, n), **{sid: 1000}), sid) for k, n in ((key, 9), (key, 10), ('dex', 10))]
            self.assertEqual(got, [1000, 1050, 1000])
        cap = lambda gid, counts, sid: self.total(self.hero(gid, counts=counts), sid, field='cap')      # noqa: E731
        for sid, key, other, colour in (('res_fire', 'str', 'int', 'red'), ('res_cold', 'int', 'dex', 'blue'),
                                        ('res_lightning', 'dex', 'str', 'green')):
            name = sid[len('res_'):]
            per = 'maximum_%s_resistance_+1_per_X_corresponding_support' % name
            five = 'maximum_%s_resistance_+%%_if_at_least_5_%s_supports_socketed' % (name, colour)
            self.assertEqual([cap(per, count(key, 8), sid), cap(per, count(other, 8), sid)], [77, 75], per)
            self.assertEqual([cap(five, count(k, n), sid) for k, n in ((key, 4), (key, 5), (other, 5))], [75, 77, 75], five)
        every = 'additional_maximum_all_elemental_resistances_%_if_at_least_5_red_green_blue_supports_socketed'
        self.assertEqual([[cap(every, {'supports.str': 9, 'supports.each': n}, sid) for sid in RES] for n in (4, 5)],
                         [[75] * 4, [76, 76, 76, 75]])

    def test_attribute_percents_on_items(self):
        """«Гребень чёрного солнца»: 10% силы, ловкости и интеллекта; кольцо «5% повышение силы» — с ним вместе 15%: 200 силы — 230. «5%
        увеличение характеристик» — ко всем трём."""
        sun = self.pair(SUN, '10(5-15)% повышение силы', '10(5-15)% повышение ловкости', '10(5-15)% повышение интеллекта')
        ring = self.pair(RING, '5% повышение силы')
        self.assertEqual(heromodel.attr_pct(self.cat, [sun, ring]), {'str': 15, 'dex': 10, 'int': 10})
        self.assertEqual(heromodel.attr_pct(self.cat, [self.pair(RING, '5% увеличение характеристик')]), {'str': 5, 'dex': 5, 'int': 5})
        self.assertEqual(heromodel.attr_total(200, 15), 230)
        tree = {'base': dict.fromkeys(wearcheck.ATTRS, 100), 'flat': dict.fromkeys(wearcheck.ATTRS, 0), 'inc': {'str': 10, 'dex': 0, 'int': 0},
                'ease': 0, 'unset': [], 'notes': []}
        got = wearcheck.bounds(tree, {'ring1': {'str': 100, 'dex': 0, 'int': 0}}, {}, pct={'str': 15, 'dex': 10, 'int': 10})
        self.assertEqual({a: r['value'] for a, r in got['attrs'].items()}, {'str': 250, 'dex': 110, 'int': 110})

    def test_maximum_of_every_resistance(self):
        """«+1% к максимуму всех сопротивлений» — и к хаосу: 76% у четырёх."""
        line = self.cat['lang']['ru']['stats']['additional_maximum_all_resistances_%'][0].replace('#', '1')
        ring = self.pair(RING, line if line.startswith('+') else '+' + line, rarity='Редкий')
        self.assertEqual(self.total(self.hero(), RES, ring, field='cap'), (76, 76, 76, 76))

    def test_maximum_resistance_is_never_above_90(self):
        """Подсказка игры: «Maximum resistances cannot be raised above 90%». «+14% к максимальному сопротивлению огню» — 89, «+18%» — 90, а не
        93; с узлом «Modifiers to Maximum Fire Resistance also grant Maximum Cold and Lightning Resistance» 90 и у холода с молнией;
        «+18% к максимуму всех сопротивлений» — у хаоса тоже. Удар 1000 огнём по герою с 95% сопротивления — 100, а не 70."""
        said = self.cat['lang']['ru']['stats']
        ring = lambda gid, n: self.pair(RING, '+' + said[gid][0].replace('#', str(n)), rarity='Редкий')      # noqa: E731
        fire, every = 'base_maximum_fire_damage_resistance_%', 'additional_maximum_all_resistances_%'
        also = self.hero('modifiers_to_maximum_fire_resistance_apply_to_maximum_cold_and_lightning_resistance')
        got = [self.total(h, RES, ring(gid, n), field='cap') for h, gid, n in (
            (self.hero(), fire, 14), (self.hero(), fire, 18), (also, fire, 18), (self.hero(), every, 18))]
        self.assertEqual(got, [(89, 75, 75, 75), (90, 75, 75, 75), (90, 90, 90, 75), (90, 90, 90, 90)])
        caps = heromodel.totals(self.cat, self.hero(), [ring(fire, 18)])
        hero = bossdanger.hero_of({'life': 1000, 'res_fire': 95}, {s: t.get('cap') for s, t in caps.items() if t.get('cap') is not None})
        self.assertEqual(round(bossdanger.taken([('fire', 1000)], hero), 6), 100)

    def test_armour_and_evasion_in_one_line(self):
        """«+250 к броне и уклонению» пояса «Бандольер Бельмунда» — в оба стата."""
        belt = self.pair(('Пояса', 'Бандольер Бельмунда', 'Разгрузочный ремень'), '+250(200-300) к броне и уклонению')
        self.assertEqual(self.total(self.hero(), ('armour', 'evasion'), belt), (250, 250))


class OwnLineTest(PoolCase):
    """Одна фраза игры — два свойства: своё у самого предмета (local_…) и героя."""

    def stats(self, what, line, **kw):
        return heroinput.item_stats(self.cat, self.item(what, line, **kw))[0]

    def test_attack_speed_and_accuracy_go_to_the_hero(self):
        """«10% повышение скорости атаки» колчана «Пронзатель шей» и перчаток, «+150 к меткости» шлема, амулета и кольца — герою: своей
        скорости и меткости у них нет. У оружия та же строка меняет его само."""
        speed = '10(8-12)% повышение скорости атаки'
        self.assertEqual([self.stats(x, speed) for x in (NECK, FINGERS)], [{'attack_speed_+%': 10}] * 2)
        self.assertEqual([self.stats(x, '+150(100-200) к меткости') for x in (RAIN, ANVIL, RING)], [{'accuracy_rating': 150}] * 3)
        self.assertEqual((self.stats(HAMMER, speed), self.stats(HAMMER, '+150(100-200) к меткости')), ({}, {}))
        # совет по ресурсу берёт собственные свойства предмета оттуда же
        self.assertEqual([invest.own_stats(self.cat, self.item(x, speed)) for x in (NECK, FINGERS, HAMMER)], [{}, {}, {'local_attack_speed_+%': 10}])

    def test_block_chance(self):
        """«25% увеличение шанса блока» амулета «Наковальня» и перчаток «Небесный хват» — герою; у щита — внутри его «Шанс блока: 31%»."""
        line = '25% увеличение шанса блока'
        self.assertEqual([self.stats(x, line) for x in (ANVIL, BRACE)], [{'block_chance_+%': 25}] * 2)
        self.assertEqual(self.stats(NIGHT, line, props=['Шанс блока: 31%']), {})

    def test_the_own_defence_stays_own(self):
        """«30% повышение брони» перчаток уже внутри их числа «Броня: 130»: героя строка не усиливает. У амулета брони нет — та же
        строка усиливает броню героя."""
        gloves = self.pair(FINGERS, '30(30-60)% повышение брони', props=['Броня: 130'])
        self.assertEqual(self.total(self.hero(armour=1000), 'armour', gloves), 1130)
        self.assertEqual(self.total(self.hero(armour=1000), 'armour', self.pair(ANVIL, '30(25-50)% повышение брони')), 1300)

    def test_the_crit_chance_of_a_weapon(self):
        """Две базы с одним названием разнятся шансом критического удара: 5% и 10%. На первой — «60% повышение шанса критического
        удара», подсказка пишет 8%: строка меняет само оружие, и база — первая, а не та, что к восьми ближе."""
        five, ten = (next(b for rid, b in self.cat['bases'].items() if rid.endswith('/FourTwoHandSwordVerisium' + n)) for n in ('6', '6b'))
        self.assertEqual((five['name'], five['weapon']['crit'], ten['weapon']['crit']), (ten['name'], 5, 10))
        client = Client(self.cat, 'ru')
        speed = client.props['attacks_per_second'] + ':'
        text = client.copy(five, 'rare', mods=[('local_critical_strike_chance_+%', 60)])
        self.assertIn(speed, text)
        text = text.replace(speed, '%s: 8.00%%\n%s' % (client.props['crit_chance'], speed))
        self.assertIs(basepick.of_item(self.cat, itemcopy.identify(self.cat, itemcopy.parse(text))), five)


class ReservationTest(PoolCase):
    """Сколько духа занимают умения у героя с узлами, что меняют эффективность удержания (limits.Prep)."""
    SKILLS = {'Archmage': 'бафф', 'Raging Spirits': 'приспешник', 'Rhoa Mount': 'спутник'}

    def spirit(self, *nodes):
        """{умение: сколько духа занимает}, у бафа — ещё и эффективность удержания."""
        plan = {'steps': [{'id': 's0'}], 'goals': [{'id': k, 'kind': 'skill', 'title': k, 'need': 's0', 'gemFrom': 1} for k in self.SKILLS]}
        got = limits.Prep(self.cat, plan, self.lines, self.values).at(0, nodes=[self.node(n) for n in nodes])['spirit']
        json.dumps(got)         # ответ уходит на страницу
        parts = {p['goal']: p for p in got['parts']}
        return [parts[k]['spirit'] for k in self.SKILLS] + [parts['Archmage'].get('eff')]

    def test_more_and_less_efficiency(self):
        """Подсказка игры «Efficiency»: «Efficiency modifiers act as divisors». «Царь дикой природы» — «Non-Minion Skills have 50% less
        Reservation Efficiency»: бафф на 100 духа занимает 200, приспешник и спутник — сколько занимали. «Верное товарищество» — «30%
        more … of Companion Skills», «20% less … of non-Companion Skills»: 100 / 1,3 и 100 / 0,8. «10% increased Reservation Efficiency
        of non-Minion Skills» — 100 / 1,1; вместе с «Царём» — 100 / (1,1 × 0,5)."""
        wilds, kin, tenth = 'keystone_lord_of_the_wilds', 'keystone_2_companions', 'reservation_efficiency_+%_of_non_minion_skills'
        self.assertEqual([self.spirit(*n) for n in ((), (wilds,), (kin,), (tenth,), (wilds, tenth))],
                         [[100, 30, 100, None], [200, 30, 100, -50], [125, 38, 77, -20], [91, 30, 100, 10], [182, 30, 100, -45]])

    def asked(self, at, *nodes):
        """{цель: сколько духа занимает} на шаге at: у двух умений свои камни поддержки, а «Причастие Атзири» вставлено на шаге s1."""
        goal = lambda gid, kind, title, need='s0', **kw: dict({'id': gid, 'kind': kind, 'title': title, 'need': need}, **kw)      # noqa: E731
        plan = {'steps': [{'id': s} for s in ('s0', 's1', 's2')], 'goals': [
            goal('mage', 'skill', 'Archmage'), goal('mind', 'support', 'Clarity I', **{'for': 'mage'}),
            goal('ghosts', 'skill', 'Raging Spirits', gemFrom=1), goal('master', 'support', 'Puppet Master I', **{'for': 'ghosts'}),
            goal('blood', 'support', "Atziri's Communion", 's1', until='s1', **{'for': 'mage'})]}
        got = limits.Prep(self.cat, plan, self.lines, self.values).at(at, nodes=[self.node(n) for n in nodes])['spirit']
        return {p['goal']: p['spirit'] for p in got['parts']}

    def test_the_support_is_dearer_too(self):
        """Камни поддержки «Ясность ума I» (10) и «Кукловод I» (15) сами занимают дух, и эффективность удержания делит его вместе с
        ценой умения: с «Царём дикой природы» умение без приспешников с камнем — 220, с «Верным товариществом» — 110 / 0,8 и
        45 / 0,8, с «повышением эффективности на 10%» — 110 / 1,1, ровно 100. Целые части в сумме дают предел."""
        wilds, kin, tenth = 'keystone_lord_of_the_wilds', 'keystone_2_companions', 'reservation_efficiency_+%_of_non_minion_skills'
        self.assertEqual([tuple(self.asked(0, *n).values()) for n in ((), (wilds,), (kin,), (tenth,), (wilds, tenth))],
                         [(100, 10, 30, 15), (200, 20, 30, 15), (125, 13, 37, 19), (91, 9, 30, 15), (182, 18, 30, 15)])
        self.assertEqual([limits.dearer(*x) for x in ((0, 1), (10, 1), (-50, 1), (-20, 2), (-100, 1), (-120, 1))], [1, 1, 2, 2.5, 1, 1])

    def test_life_instead_of_spirit(self):
        """«Supports Persistent Skills, making them Reserve Life instead of Spirit»: пока такой камень вставлен, ни умение, ни его камни
        поддержки духа не просят; соседнее умение — просит."""
        self.assertEqual([self.asked(at) for at in range(3)], [
            {'mage': 100, 'mind': 10, 'ghosts': 30, 'master': 15}, {'ghosts': 30, 'master': 15}, {'mage': 100, 'mind': 10, 'ghosts': 30, 'master': 15}])

    def test_every_line_of_the_tree_is_known(self):
        """Каждая строка дерева об эффективности удержания есть в правиле — или названа здесь: «за каждый идол» считать нечем, без
        неё умения занимают в плане больше, чем в игре. Метки правила — метки умений игры."""
        rule = self.cat['rules']['reservation']
        said = {g for n, rows in self.lines.items() if any('Reservation Efficiency' in ln for ln in rows or ())
                for g, _v in self.values.get(n) or () if 'reservation' in g or g.startswith('keystone_')}
        self.assertEqual(said - set(rule['efficiency']) - set(rule['moreEfficiency']), {'reservation_efficiency_+%_of_skills_per_socketed_idol'})
        tags = [t for k in ('efficiency', 'more') for ts in rule[k].values() for t in ts] + [
            t for rows in rule['moreEfficiency'].values() for _n, ts in rows for t in ts]
        known = {t for g in self.cat['gems'].values() for t in (g.get('reserve') or {}).get('types') or ()}
        self.assertEqual({t.lstrip('!') for t in tags} - known, set())


class MultiplierTest(PoolCase):
    """Камень поддержки, с которым умение удерживает духа больше (reserveMult), и как дух становится целым числом."""
    STEPS = [{'id': 'a', 'zone': 'G1_1', 'name': 'Берег', 'act': 1}, {'id': 'b', 'zone': 'G1_2', 'name': 'Роща', 'act': 1}]
    GOALS = {'hex': ('Богохульство (Blasphemy)', None), 'chains': ('Путы времени (Temporal Chains)', 'hex'),
             'weak': ('Беззащитность (Vulnerability)', 'hex'), 'strong': ('Возвышенное проклятие (Heightened Curse)', 'hex'),
             'ghosts': ('Яростные духи (Raging Spirits)', None), 'master': ('Кукловод I (Puppet Master I)', 'ghosts'),
             'huge': ('Громадные приспешники (Hulking Minions)', 'ghosts'), 'harvest': ('Жатва сущности (Essence Harvest)', 'ghosts'),
             'mage': ('Архимаг (Archmage)', None),
             'mind': ('Ясность ума I (Clarity I)', 'mage'), 'desire': ("Желание Диаллы (Dialla's Desire)", 'mage')}
    TENTH = 'reservation_efficiency_+%_of_non_minion_skills'

    def plan(self, names, **more):
        """План из целей names (через пробел); more — поля цели сверх обычных."""
        goals = [dict({'id': gid, 'kind': 'support' if own else 'skill', 'title': title, 'need': 'a'}, **({'for': own} if own else {}),
                      **more.get(gid, {})) for gid, (title, own) in ((n, self.GOALS[n]) for n in names.split())]
        plan, problems = core.norm_plan(gamedata.with_facts(self.cat, {'title': 'проба', 'steps': self.STEPS, 'goals': goals}), self.cat)
        self.assertEqual(problems, [])
        return plan

    def asked(self, names, *nodes, at=0, **more):
        """(предел духа, {цель: её часть}) у плана из целей names с узлами nodes на шаге at."""
        got = limits.Prep(self.cat, self.plan(names, **more), self.lines, self.values).at(at, nodes=[self.node(n) for n in nodes])['spirit']
        json.dumps(got)         # ответ уходит на страницу
        self.assertEqual(sum(p['spirit'] for p in got['parts']), got['value'])
        return got['value'], {p['goal']: p['spirit'] for p in got['parts']}

    def test_the_stones_of_the_game(self):
        """Девять камней поддержки с множителем удержания — числа игры, в процентах."""
        self.assertEqual({g['name']: g['reserveMult'] for g in self.cat['gems'].values() if g.get('reserveMult')}, {
            'Heightened Curse': 140, 'Hulking Minions': 130, "Catha's Brilliance": 125, 'Find Weakness': 120, "Khatal's Rejuvenation": 120,
            'Durability I': 110, 'Durability II': 110, 'Essence Harvest': 110, "Dialla's Desire": 90})

    def test_a_curse_with_a_dear_support(self):
        """«Богохульство» — 60 духа за проклятие, с «Возвышенным проклятием» — в 1,4 раза больше: 84 с одним и 168 с двумя; прибавка —
        число самого камня. Проклятий нет — и увеличивать нечего. С «повышением эффективности на 10%» — 84 / 1,1 = 76,4, вверх."""
        self.assertEqual([self.asked(x) for x in ('hex chains', 'hex chains strong', 'hex chains weak strong', 'hex strong')], [
            (60, {'hex': 60}), (84, {'hex': 60, 'strong': 24}), (168, {'hex': 120, 'strong': 48}), (0, {})])
        self.assertEqual(self.asked('hex chains strong', self.TENTH), (77, {'hex': 55, 'strong': 22}))

    def test_the_support_multiplies_other_supports_too(self):
        """Умение на 30 духа, «Кукловод I» — ещё 15, «Громадные приспешники» — всё в 1,3 раза: 58,5, вверх; «Жатва сущности» — ещё в 1,1:
        64,35, вверх. Подтвердить это не на ком — берём большее. А меньший множитель («Желание Диаллы», 90%) — только цене умения:
        100 × 0,9 и 10 «Ясности ума I»."""
        self.assertEqual(self.asked('ghosts master huge'), (59, {'ghosts': 30, 'master': 15, 'huge': 14}))
        self.assertEqual(self.asked('ghosts master huge harvest'), (65, {'ghosts': 30, 'master': 15, 'huge': 14, 'harvest': 6}))
        self.assertEqual(self.asked('mage mind desire'), (100, {'mage': 90, 'mind': 10}))

    def test_the_price_of_the_author_is_whole(self):
        """Цену, которой нет в данных игры, автор переписал из окна умения, — множитель и эффективность в ней уже есть. Дух других
        камней поддержки — сверх неё, как и был."""
        cat = dict(self.cat, gems=dict(self.cat['gems']))
        key = next(k for k, g in cat['gems'].items() if g['name'] == 'Raging Spirits')
        cat['gems'][key] = dict({k: v for k, v in cat['gems'][key].items() if k != 'spirit'}, reserve=dict(cat['gems'][key]['reserve'], unknown=True))
        with mock.patch.object(self, 'cat', cat):
            self.assertEqual(self.asked('ghosts master huge', ghosts={'spiritCost': 41}), (56, {'ghosts': 41, 'master': 15}))

    def test_no_efficiency_left(self):
        """Эффективности удержания не осталось (−100%): делить не на что — цена умения не известна, а с ней и предел; камень поддержки
        называет своё число."""
        got = limits.Prep(self.cat, self.plan('mage mind'), {}, {'n': [[self.TENTH, -100]]}).at(0, nodes=['n'])['spirit']
        self.assertEqual((got['value'], [u['goal'] for u in got['unknown']], [(p['goal'], p['spirit']) for p in got['parts']]), (None, ['mage'], [('mind', 10)]))

    def test_the_socket_holds_one_support(self):
        """В гнезде «Возвышенного проклятия» со второго шага стоит другой камень, хотя духа он не меняет, — умение снова на 60. Справка
        редактора называет наибольшее по шагам — 84."""
        self.GOALS = dict(self.GOALS, plain=('Долгое действие I (Prolonged Duration I)', 'hex'))
        more = dict(strong={'part': 'sup1'}, plain={'part': 'sup1', 'need': 'b'})
        self.assertEqual([self.asked('hex chains strong plain', at=n, **more) for n in (0, 1)], [(84, {'hex': 60, 'strong': 24}), (60, {'hex': 60})])
        said = limits.skills(self.cat, self.plan('hex chains strong plain', **more))['hex']
        self.assertEqual((said['curses'], said['at']), (1, 84))

    def test_the_number_is_whole(self):
        """110 / 1,1 — ровно 100, а не 91 + 10: так у героев лестницы, чей дух занят впритык. Из двух способов, которые у них сходятся,
        берём больший: у двух умений по 10,5 до ближайшего — 22, а не 21; у трёх приспешников по 33,4 сумма вверх — 101, а не 99."""
        n = Fraction
        self.assertEqual([limits.whole(x) for x in ([(1, [n(1000, 11), n(100, 11)])], [(1, [n(21, 2)]), (1, [n(21, 2)])], [(3, [n(167, 5)])], [])],
                         [(100, [[91, 9]]), (22, [[11], [11]]), (101, [[101]]), (0, [])])


class HeldTest(PoolCase):
    """Здоровье, которое умения героя удерживают вместо духа (heroinput.life_held)."""
    STEPS = [{'id': 'a', 'zone': 'G1_1', 'name': 'Берег', 'act': 1}, {'id': 'b', 'zone': 'G1_2', 'name': 'Роща', 'act': 1}]
    BLOOD = "Причастие Атзири (Atziri's Communion)"
    GOALS = {'mage': ('Архимаг (Archmage)', None), 'mage-blood': (BLOOD, 'mage'), 'mind': ('Ясность ума I (Clarity I)', 'mage'),
             'hex': ('Богохульство (Blasphemy)', None), 'hex-blood': (BLOOD, 'hex'), 'chains': ('Путы времени (Temporal Chains)', 'hex'),
             'weak': ('Беззащитность (Vulnerability)', 'hex'), 'strong': ('Возвышенное проклятие (Heightened Curse)', 'hex'),
             'desire': ("Желание Диаллы (Dialla's Desire)", 'mage')}

    def held(self, done, *nodes):
        """Сколько процентов здоровья удерживают умения героя, который отметил цели done и взял узлы nodes."""
        goals = [dict({'id': gid, 'kind': 'support' if own else 'skill', 'title': title, 'need': 'a'}, **({'for': own} if own else {}))
                 for gid, (title, own) in self.GOALS.items()]
        plan, problems = core.norm_plan(gamedata.with_facts(self.cat, {'title': 'проба', 'steps': self.STEPS, 'goals': goals}), self.cat)
        self.assertEqual(problems, [])
        run = core.Run('r', 100)
        run.events = [{'type': 'zone', 'ts': 100, 'code': 'G1_1', 'level': 1, 'name': 'Берег', 'seed': 1}]
        run.marks = [{'goal': g, 'status': 2, 'ts': 150} for g in done.split()]
        return heroinput.life_held(self.cat, self.cat['gems'], core.derive(plan, run, 1000), plan, [self.node(n) for n in nodes], self.values)

    def test_the_share_of_life(self):
        """Число камня — 66 сотых долей процента за единицу духа. «Архимаг» на 100 духа удерживает 66% здоровья, с «Ясностью ума I» на
        10 — 72,6%; «Богохульство» на 60 за проклятие — 39,6% с одним и 79,2% с двумя, без проклятий — ничего; оба умения — сумму. Нет
        камня или умения — ничего."""
        self.assertEqual({g['name']: g['lifeForSpirit'] for g in self.cat['gems'].values() if g.get('lifeForSpirit')}, {"Atziri's Communion": 66})
        self.assertEqual([self.held(d) for d in ('', 'mage mind', 'hex chains', 'mage mage-blood', 'mage mage-blood mind', 'hex hex-blood',
                                                 'hex hex-blood chains', 'hex hex-blood chains weak', 'mage mage-blood hex hex-blood chains')],
                         [0, 0, 0, 66, 72.6, 0, 39.6, 79.2, 105.6])

    def test_efficiency_only_against_the_hero(self):
        """«Царь дикой природы» вдвое снижает эффективность удержания — доля вдвое больше: 79,2% вместо 39,6%. «10% increased» долю не
        снижает: действует ли эффективность на здоровье, в данных игры не сказано."""
        self.assertEqual([self.held('hex hex-blood chains', n) for n in ('keystone_lord_of_the_wilds', 'reservation_efficiency_+%_of_non_minion_skills')],
                         [79.2, 39.6])

    def test_a_dear_support_holds_more_life(self):
        """«Возвышенное проклятие» увеличивает удержание в 1,4 раза и тогда, когда умение удерживает здоровье: 55,44% вместо 39,6%, с «Царём
        дикой природы» — ещё вдвое, и у духа самих камней тоже. «Желание Диаллы» (90%) — только цене умения: (100 × 0,9 + 10) × 0,66%."""
        self.assertEqual([self.held(d) for d in ('hex hex-blood chains strong', 'mage mage-blood mind desire')], [55.44, 66])
        self.assertEqual([self.held(d, 'keystone_lord_of_the_wilds') for d in ('hex hex-blood chains strong', 'mage mage-blood mind')], [110.88, 145.2])

    def test_the_pool_is_what_is_left(self):
        """Удержано 19,8%: из 1000 здоровья к удару остаётся 802, с «Reserves 33% of Life» — 472; больше всего здоровья не удержать.
        Максимум здоровья — прежний."""
        def left(held, *nodes):
            ctx = dict(self.hero(*nodes, life=1000), held=held)
            life = self.total(ctx, 'life')
            return life, bossdanger.hero_of({'life': life, 'traits': heromodel.traits(self.cat, ctx)}, {})['life']
        self.assertEqual([left(0), left(19.8), left(19.8, RESERVED), left(132)], [(1000, 1000), (1000, 802), (1000, 472), (1000, 1)])


class KnownTest(PoolCase):
    """Что программа знает о строке, кроме числа: какой стат она кормит, чья она и что от неё остаётся без вставок и с долей."""
    TURN, PAST = 'maximum_life_%_to_convert_to_maximum_energy_shield', 'base_all_damage_bypass_energy_shield_%'
    SPEND = 'attack_spend_x%_maximum_ward_for_added_physical_damage'

    def say(self, gid, n):
        return self.cat['lang']['ru']['stats'][gid][0].replace('#', '%g' % n)

    def test_which_lines_feed_a_stat(self):
        """«+100 к максимуму маны» и «+1 to Life per 4 Dexterity» дают стат, «У вас нет маны», «Кровь гиганта» и «Атаки расходуют 5%
        барьера» — нет: строкой, где взять ману, такой узел или шлем не назван. Но о стате они говорят: их стат программа по ним
        узнаёт."""
        feeds, table = itemstats.stat_feeds(self.cat), self.cat['stats']['stats']
        self.assertLessEqual({'base_maximum_mana', 'ascendancy_beidats_gaze_mana_+_per_X_maximum_life'}, feeds['mana'])
        self.assertLessEqual({'base_maximum_life', 'X_life_per_4_dexterity'}, feeds['life'])
        self.assertFalse({'keystone_blood_magic', 'keystone_giants_blood'} & (feeds['mana'] | feeds['life']))
        self.assertEqual([self.SPEND in ids for ids in (feeds['ward'], itemstats.game_ids(table['ward']))], [False, True])
        self.assertLessEqual({'keystone_giants_blood', 'X_life_per_4_dexterity'}, itemstats.game_ids(table['life']))
        self.assertIn('keystone_lord_of_the_wilds', itemstats.game_ids(table['spirit']))

    def test_what_an_item_carries(self):
        """Шлем «+100 к максимуму маны» несёт ману; «Магия крови» — нет, и «5% максимума здоровья превращается в энергощит» не несёт
        ни здоровья, ни щита; «Атаки расходуют 5% барьера» — не барьер. Строка превращения и строка о трате помнят, какие они: в «не в
        счёт» их называют словами игры."""
        carry = lambda *lines: itemstats.carried(self.cat, self.item(PRICE, *lines)) & {'mana', 'life', 'es', 'ward'}      # noqa: E731
        self.assertEqual([carry('+100 к максимуму маны'), carry('Магия крови'), carry(self.say(self.TURN, 5))], [{'mana'}, set(), set()])
        self.assertEqual([carry('+100 к максимуму рунического барьера'), carry(self.say(self.SPEND, 5))], [{'ward'}, set()])
        said = [[(x['stat'], x['layer'], x['gid'], x['v']) for x in self.pair(PRICE, self.say(gid, 5))[0]['layered']]
                for gid in (self.TURN, self.SPEND)]
        self.assertEqual(said, [[('life', 'convert', self.TURN, 5)], [('ward', 'spent', self.SPEND, 5)]])

    def test_a_trait_of_a_rune(self):
        """«5% получаемого урона обходит энергетический щит» из вставки и 10% самого шлема: у героя 15%, без вставок — 10%. Бонусы
        предмета усилены в полтора раза — 7 и 15; отданы наполовину (правило рук) — 2,5 и 5."""
        helmet, cls = self.pair(ATZIRI, self.say(self.PAST, 10), runes=[self.say(self.PAST, 5)])
        said = lambda p: sorted(x['v'] for x in p['asked'])      # noqa: E731
        self.assertEqual(heromodel.traits(self.cat, {}, [(helmet, cls)])['bypass'], 15)
        self.assertEqual((said(helmet), said(itemstats.bare(helmet))), ([5, 10], [10]))
        self.assertEqual([said(itemstats.shared(self.cat, helmet, *how)) for how in ((1.5, None, True), (0.5,))], [[7, 15], [2.5, 5]])


class CompareTest(PoolCase):
    """Сравнение предметов: строки, что меняют счёт героя, — у базы и у аффиксов порознь; превращение стата — не прибавка."""

    def test_lines_of_the_base_and_of_the_affixes(self):
        """Шлем с собственным «10% увеличение получаемого урона» и аффиксом «10% получаемого урона обходит энергетический щит»: на базе
        другого шлема у него остаётся аффикс, у другого на его базе — собственное свойство, у одной базы — оно же."""
        text = item_text(RAIN[0], 'Редкий', 'Проба', RAIN[2], mods=[PREFIX + '10% получаемого урона обходит энергетический щит'], ilvl=72,
                         extra=[['10% увеличение получаемого урона (implicit)']])
        one = itemcopy.identify(self.cat, itemcopy.parse(text))
        two = self.item(('Шлемы', 'Проба', RAIN[2]), rarity='Редкий')
        p1, p2 = (itemstats.bare(itemstats.passport(self.cat, it)) for it in (one, two))
        said = lambda p: [x['gid'] for x in p.get('asked') or ()]      # noqa: E731
        self.assertEqual([said(p) for p in (p1, p2)], [['base_damage_taken_+%', 'base_all_damage_bypass_energy_shield_%'], []])
        self.assertEqual(said(herostats.on_base(self.cat, two, p2, one, p1)), ['base_all_damage_bypass_energy_shield_%'])
        self.assertEqual(said(herostats.on_base(self.cat, one, p1, two, p2)), ['base_damage_taken_+%'])
        self.assertEqual(said(herostats.base_only(self.cat, one, p1)), ['base_damage_taken_+%'])

    def test_a_conversion_is_not_a_bonus(self):
        """«5% от максимума здоровья становится энергетическим щитом» меняет у героя два стата: какие — решает весь счёт (None), а не числа
        двух предметов. В «насколько строки лучше» она не входит: 20% из 40% лучших — половина, и только."""
        line = self.cat['lang']['ru']['stats']['maximum_life_%_to_convert_to_maximum_energy_shield'][0].replace('#', '5')
        plain, life, turns = (self.pair(PRICE, *lines)[0] for lines in ((), ('+100 к максимуму здоровья',), (line,)))
        self.assertEqual(herostats.stat_changes(plain, life), {'life'})
        whole = self.pair(VESSEL, 'Преобразует всю броню в уклонение')[0]
        self.assertEqual([herostats.stat_changes(plain, p) for p in (turns, whole)], [None, None])
        for layer in (('convert', 'es'), ('convertAll', 'armour'), ('zero', None), ('inherent', 'str'), ('spent', None)):
            self.assertEqual(herostats.layers_apart({}, {layer: 5, ('inc', None): 20}, {'inc': 40}), 0.5, layer)

    def test_a_stat_table_of_another_plan(self):
        """Счёт строк самоцветов помнится на данные игры и таблицу статов: у стата другое правило «за каждую единицу» — счёт свой."""
        table = self.cat['stats']['stats']
        other = [dict(self.cat, stats=dict(self.cat['stats'], stats=dict(table, es=dict(table['es'], **{k: None})))) for k in ('gain', 'byHero')]
        got = [jewels.memo(c, 'проба', self.id(), lambda n=n: n) for n, c in enumerate([self.cat] + other + [self.cat])]
        self.assertEqual(got, [0, 1, 2, 0])


class PlanAttrTest(PoolCase):
    """Атрибуты плана и героя: малые узлы, «20% less Attributes», доспех Кузнеца, самоцвет."""

    def test_the_words_of_the_check(self):
        """План проверок (test_attrneed), в позднем дереве «20% less Attributes»: 7 + 10 + 12 силы — 23, 15 + 22 интеллекта — 30 (29,6).
        Камню нужно 60 — «Проверка билда» говорит о снижении на 20%, вкладка «Дерево» — те же числа. С «3% increased Attributes» вместе
        это 1,03 × 0,8 — на 17,6% меньше: словами — 18%."""
        lines = dict(ta.LINES, n4=['20% less Attributes'])
        cat, plan = ta.state(lambda raw: raw['goals'].append({'id': 'gem6-bomb', 'kind': 'gem', 'part': 'level', 'title': '6', 'for': 'skill-bomb',
                                                              'need': 'c'}))
        late = attrneed.versions_attrs(plan, lines, ta.GEO)['late']
        self.assertEqual((late['inc'], late['total']), ({'str': -20, 'dex': -20, 'int': -20}, {'str': 23, 'dex': 10, 'int': 30}))
        found = next(f for f in attrneed.check(cat, plan, lines, ta.GEO)[0] if f['goal'] == 'gem6-bomb')
        self.assertEqual((found['have'], found['detail']), (30, 'класс 15 + дерево «Позднее» 22 + предметы по плану 0 · снижение 20%'))
        self.assertEqual(attrneed.hero_at(plan, lines, ta.GEO, 3)['inc'], {'str': -20, 'dex': -20, 'int': -20})
        both = dict(lines, n4=['20% less Attributes', '3% increased Attributes'])
        self.assertEqual(attrneed.hero_at(plan, both, ta.GEO, 3)['inc']['int'], -17.6)
        found = next(f for f in attrneed.check(cat, plan, both, ta.GEO)[0] if f['goal'] == 'gem6-bomb')
        self.assertTrue(found['detail'].endswith(' · снижение 18%'), found['detail'])

    def test_small_nodes_that_give_attributes(self):
        """«50% increased effect of Small Passive Skills»: малый узел «+3 to all Attributes» — +4 (4,5), «4% reduced Attribute Requirements» —
        6%. «Inherent bonuses gained from Attributes are doubled» строкой, которой программа не понимает, больше не названа."""
        node = lambda line: next(n for n, own in sorted(self.lines.items()) if line in own and self.kinds.get(n) == 'small')      # noqa: E731
        some = [node('+3 to all Attributes'), node('Equipment and Skill Gems have 4% reduced Attribute Requirements')]
        give = lambda *more: attrneed.tree_gives([{'id': n} for n in some + list(more)], self.lines, geo=self.tree)      # noqa: E731
        was, now = give(), give(self.node('small_passives_effect_+%'))
        self.assertEqual([(x['flat'], x['ease']) for x in (was, now)], [(dict.fromkeys(('str', 'dex', 'int'), n), e) for n, e in ((3, 4), (4, 6))])
        self.assertEqual(give(self.node('gemling_double_basic_attribute_bonuses'))['odd'], [])

    def test_the_tree_of_the_hero(self):
        """Дерево героя из лога (wearcheck): «Body Armour grants 20% increased Strength» — только с доспехом; малому узлу «+3 to all
        Attributes» в радиусе самоцвета «… 50% усиление …» — 4; «20% less Attributes» — отдельным полем."""
        small = next(n for n, own in sorted(self.lines.items()) if own == ['+3 to all Attributes'] and self.kinds.get(n) == 'small')
        smith = next(n for n, own in sorted(self.lines.items()) if 'Body Armour grants 20% increased Strength' in own)
        less = self.node('gemling_all_attributes_+%_final')
        def state(*nodes, **kw):
            events = [{'type': 'passive', 'op': 'take', 'id': n} for n in nodes]
            return wearcheck.tree_state(self.lines, self.tree, events, cls='Warrior', **kw)
        self.assertEqual([state(smith, armour=on)['inc']['str'] for on in (True, False)], [20, 0])
        self.assertEqual([state(small, effects=e)['flat']['dex'] for e in (None, {small: 50}, {small: -25})], [3, 4, 2])
        self.assertEqual([state(*n).get('less') for n in ((), (less,))], [None, 20])
        # 15 + 85 силы и «20% less Attributes» — 80; предмет «10% повышение силы» даёт с ним 100 × 1,1 × 0,8 — 88
        b = wearcheck.bounds(state(less), {'ring1': {'str': 85}}, {})
        self.assertEqual((b['attrs']['str']['value'], [wearcheck.judge(b, {'str': n}, {}, {}, [], pct={'str': (10, 0)})['state'] for n in (80, 88, 89)]),
                         (80, ['ok', 'check', 'no']))


class ShieldDamageTest(PoolCase):
    """«… while holding a Shield», урон умений щита и «за каждые 2% блока»."""

    @staticmethod
    def one(mods, context, tags=('attack',)):
        src = {'holder': 'hero', 'tags': set(tags), 'hit': {'physical': [100.0, 100.0]}, 'dot': {}, 'crit': 0.0, 'stats': {}, 'own': {},
               'time': 1.0, 'cd': 0.0, 'uses': 0}
        x = herodamage.scaled(src, mods, context)
        return round(x['hit']['physical'], 6), x['unknown']

    def test_attacks_with_a_shield_in_hand(self):
        """«10% increased Attack Damage while holding a Shield» пяти узлов — 50% со щитом, 0 без него; чар не касается."""
        gid = 'attack_skills_damage_+%_while_holding_shield'
        self.assertEqual([self.one({gid: 50}, {'shield': s}) for s in (1, 0)], [(150.0, []), (100.0, [])])
        self.assertEqual(self.one({gid: 50}, {'shield': 1}, ('spell',))[0], 100.0)

    def test_shield_skills(self):
        """«50% increased Damage with Shield Skills» — только умениям щита; «3% increased Damage with Shield Skills per 2% Block chance»:
        25% блока — это 12 раз по 2%: 36%."""
        skills = herodamage.load_cat(self.cat)['skills']
        self.assertEqual(['shield' in herodamage.tags_of(skills[k]) for k in ('ShieldChargePlayer', 'ViperStrikePlayer')], [True, False])
        gid, per = 'damage_+%_with_shield_skills', 'damage_+%_with_shield_skills_per_2%_attack_block'
        self.assertEqual([self.one({gid: 50}, {}, t)[0] for t in (('attack', 'shield'), ('attack',))], [150.0, 100.0])
        self.assertEqual(self.one({per: 3}, {'blockTwos': 12}, ('attack', 'shield'))[0], 136.0)

    def test_what_the_worn_shield_is(self):
        """Щит в руке — единица, его «Шанс блока: 25%» — 12 полных раз по 2%; без щита — нули."""
        shield = self.item(NIGHT, props=['Шанс блока: 25%', 'Броня: 100'])
        self.assertEqual(heroinput.shield_context(self.cat, [shield]), {'shield': 1, 'shieldGuard': 1, 'blockTwos': 12})
        self.assertEqual(heroinput.shield_context(self.cat, [self.item(RING), None]), {'shield': 0, 'shieldGuard': 0, 'blockTwos': 0})


class FocusTest(PoolCase):
    """«50% reduced bonuses gained from Equipped Focus»: фокус при посохе и у взятого узла отдаёт половину — и в уроне, и в плане."""
    STAFF, WAND = ('Посохи', 'Проба', 'Раздирающий посох'), ('Жезлы', 'Проба', 'Увядший жезл')
    BLAST, LEVEL = 'spell_damage_+%', 'spell_skill_gem_level_+'

    def given(self, main, *nodes):
        """Что счёт урона берёт с фокуса «41% увеличение урона от чар, +1 к уровню» рядом с предметом main (None — рука пуста)."""
        focus = self.item(('Фокусы', 'Проба', 'Фокус Тасалио'), '41(40-45)% увеличение урона от чар', '+1 к уровню всех камней умений чар',
                          rarity='Редкий')
        worn = {'offhand/': {'item': focus}}
        if main:
            worn['weapon/'] = {'item': self.item(main, rarity='Обычный')}
        ids = [self.node(n) for n in nodes]
        got = heroinput.gear_stats(self.cat, worn, {'boosts': hands.boosts(self.cat, self.values, ids)})[0]
        return got[self.BLAST], got[self.LEVEL]

    def test_damage_of_a_focus_beside_a_staff(self):
        """41% урона чар: с жезлом — 41, с посохом — 20,5, уровень умений — не меньше единицы. Белый посох без единой строки — тоже
        посох. Узел взят — половина и с жезлом, и с пустой рукой; с посохом — та же половина, а не четверть."""
        node = 'focus_mod_effect_+%'
        self.assertEqual([self.given(self.WAND), self.given(self.STAFF)], [(41, 1), (20.5, 1)])
        self.assertEqual([self.given(x, node) for x in (self.WAND, None, self.STAFF)], [(20.5, 1)] * 3)

    def test_attributes_of_a_focus_in_the_plan(self):
        """«Проверка билда»: цель «+30 к интеллекту» на фокусе — 15 при посохе в основной руке и 30 при жезле."""
        def intellect(main, boosts=None):
            plan = {'slots': [{'id': 'weapon', 'gear': main}, {'id': 'offhand', 'gear': 'Focus'}], 'hands': {'main': 'weapon', 'off': 'offhand'},
                    'steps': [{'id': 'one'}], 'goals': [{'id': 'g', 'slot': 'offhand', 'part': 'int', 'stat': 'int', 'min': 30, 'need': 'one'}]}
            idx, lines = {'one': 0}, {}
            return attrneed.gear_plan(plan, idx, lines, 0, attrneed.item_shares(self.cat, plan, idx, lines, 0, boosts or []))[0]['int']
        boosts = hands.boosts(self.cat, self.values, [self.node('focus_mod_effect_+%')])
        self.assertEqual([intellect('Staff'), intellect('Wand'), intellect('Wand', boosts)], [15, 30, 15])


class RadiusTest(PoolCase):
    """Утерянный самоцвет: «Малые пассивные умения в радиусе также дают …» — число строки на каждый взятый узел в радиусе."""
    SOCKET = 'jewel_slot1981'

    def jewel(self, *lines, radius=None, base='Утерянный сапфир'):
        """Самоцвет: lines — (ключ строки каталога, число); radius — слово размера на предмете. Строки «radius_…», которых в каталоге
        нет, на предмете те же: обёртка и строка свойства (уникальный самоцвет «Противление тьме»)."""
        out, texts, less = [], self.cat['lang']['ru']['stats'], self.cat['lang']['ru']['less']
        for key, v in lines:
            head, inner = '', key
            if key not in texts:
                head, inner = itemstats.radius_wraps(self.cat, 'ru')[key.split(':')[0].split('_')[1]][0], key.split(':')[1]
            out.append(PREFIX + head + (less[inner] if v < 0 else texts[inner])[0].replace('#', '%g' % abs(v)))
        text = item_text('Самоцветы', 'Редкий', 'Проба', base, mods=out, ilvl=80, extra=[['Радиус: %s' % radius]] if radius else [])
        return itemcopy.identify(self.cat, itemcopy.parse(text))

    def ring(self, socket, r0, r1, sort):
        """Узлы сорта sort на расстоянии от r0 до r1 от гнезда."""
        at = self.tree['at']
        return sorted(n for n, k in self.kinds.items() if k == sort and n in at and r0 < math.dist(at[socket], at[n]) <= r1)

    def seat(self, item, *nodes, socket=None):
        socket = socket or self.SOCKET
        return jewelradius.seated(self.cat, item, jewelradius.around(self.tree, [socket] + list(nodes)).get(socket))

    def test_strength_of_a_hero_of_the_ladder(self):
        """Герой сайта лестницы 1.0: сила 702 — это 610 и 15%: по узлам Восхождения и дерева 9% и «Значимые пассивные умения в радиусе
        также дают 3% повышение силы» с двумя взятыми значимыми узлами. Строка сама по себе не даёт ничего: пока самоцвет не
        в гнезде или узлов вокруг не взято, силы 665."""
        item = self.jewel(('radius_notable:strength_+%', 3), base='Утерянный рубин')
        near = self.ring(self.SOCKET, 0, SMALL, 'notable')
        self.assertEqual(len(near), 2)
        got = []
        for x in (item, self.seat(item), self.seat(item, *near)):
            pct = heromodel.attr_pct(self.cat, [(itemstats.passport(self.cat, x), 'Jewel')])['str']
            got.append(heromodel.attr_total(610, 9 + pct))
        self.assertEqual(got, [665, 665, 702])

    def test_every_small_node_in_the_radius(self):
        """Герой лестницы 1.0: энергощит 10 645 — это 1608 и 562%: 541% и семь малых узлов по 3%. Значимые узлы и «Характеристика»
        строки о малых не получают."""
        socket = 'jewel_slot2008'
        item = self.jewel(('radius_small:maximum_energy_shield_+%', 3))
        small, notable = (self.ring(socket, 0, SMALL, k) for k in ('small', 'notable'))
        hero = heromodel.context(self.cat, {'n': [['maximum_energy_shield_+%', 541]]}, ['n'], given={'es': 1608})
        es = lambda *nodes: self.total(hero, 'es', (itemstats.passport(self.cat, self.seat(item, *nodes, socket=socket)), 'Jewel'))      # noqa: E731
        self.assertEqual((es(), es(*small[:7]), es(*small[:7], *notable[:3])), (10307, 10645, 10645))

    def test_the_radius_of_the_size_on_the_jewel(self):
        """Без слова размера самоцвет достаёт на 840 единиц дерева, средний — на 966, большой — на 1092: числа свойств игры 1.0
        (1000, +150 и +300) × 0,84 — константа игры PassiveTreeJewelDistanceMultiplier, так же считает Path of Building."""
        self.assertEqual([jewelradius.reach(self.cat, self.jewel(('radius_small:cold_damage_+%', 2), radius=w))
                          for w in (None, 'Маленький', 'Средний', 'Большой')], [SMALL, SMALL, MEDIUM, LARGE])
        socket = 'jewel_slot2008'
        near, far = self.ring(socket, 0, SMALL, 'small'), self.ring(socket, SMALL, MEDIUM, 'small')
        self.assertTrue(near and far)
        cold = lambda w: heroinput.item_stats(self.cat, self.seat(self.jewel(('radius_small:cold_damage_+%', 2), radius=w), near[0], far[0],      # noqa: E731
                                                                  socket=socket))[0]
        self.assertEqual([cold(w) for w in ('Маленький', 'Средний')], [{'cold_damage_+%': 2}, {'cold_damage_+%': 4}])

    def test_the_quiver_grows_by_a_jewel(self):
        """«Значимые пассивные умения в радиусе также дают 6% увеличение бонусов, полученных от надетого колчана»: два узла — 12%,
        здоровье колчана 67 — 75 (75,04). И скорость его атак в счёте урона: 10 — 11."""
        item = self.jewel(('radius_notable:quiver_mod_effect_+%', 6), base='Утерянный изумруд')
        seat = self.seat(item, *self.ring(self.SOCKET, 0, SMALL, 'notable'))
        quiver = self.item(NECK, '+67(60-90) к максимуму здоровья', '10(8-12)% повышение скорости атаки')
        pairs = [(itemstats.passport(self.cat, x), x['cls_id']) for x in (quiver, seat)]
        self.assertEqual([self.total(self.hero(), 'life', *p) for p in (pairs[:1], pairs)], [67, 75])
        worn = {'offhand/': {'item': quiver}, 'jewels/' + self.SOCKET: {'item': seat}}
        self.assertEqual(heroinput.gear_stats(self.cat, worn)[0]['attack_speed_+%'], 11)

    def test_weaker_small_nodes_around_a_large_jewel(self):
        """Большой радиус в игре 1.0 идёт вместе с «25% ослабление эффекта малых пассивных умений в радиусе»: узел «15% increased
        maximum Energy Shield» даёт 11 (11,25), «+8 к силе» — 6; у значимого узла число прежнее."""
        socket = 'jewel_slot2008'
        item = self.jewel(('local_jewel_small_passive_in_radius_effect_+%', -25), radius='Большой')
        small, notable = (self.ring(socket, 0, LARGE, k)[0] for k in ('small', 'notable'))
        effects = jewelradius.node_effects(self.cat, [(item, jewelradius.around(self.tree, [socket, small, notable]).get(socket))])
        self.assertEqual(effects, {small: -25})
        values = heromodel.hero_values(self.cat, {small: [['maximum_energy_shield_+%', 15]], notable: [['maximum_energy_shield_+%', 20]]},
                                       [small, notable], self.kinds, self.near, effects=effects)
        self.assertEqual(values, {small: [['maximum_energy_shield_+%', 11]], notable: [['maximum_energy_shield_+%', 20]]})
        gives = attrneed.tree_gives([{'id': small}, {'id': notable}], {small: ['+8 to Strength'], notable: ['+20 to Strength']},
                                    geo=self.tree, effects=effects)
        self.assertEqual(gives['flat']['str'], 26)

    def test_a_socket_apart_from_the_tree(self):
        """«Зловещее гнездо для самоцвета». Подсказка игры «Sinister Jewel Sockets»: «They are entirely disconnected from the rest of your
        passive skill tree … no passive skill is within any radius of a Sinister Jewel Socket». На картинке вокруг него узлы есть, но
        самоцвет до них не достаёт: ни «также дают», ни «ослабление эффекта», ни завоевание. Своя строка самоцвета героя усиливает:
        541% и 15%."""
        apart = sorted(n for n in self.tree['kind'] if jewels.is_socket(n) and not self.tree['near'].get(n))
        self.assertEqual([self.tree['en'][n] for n in apart], ['Sinister Jewel Socket'] * 5)
        self.assertEqual({self.tree['en'][n] for n in self.tree['kind'] if jewels.is_socket(n) and n not in apart}, {'Jewel Socket'})
        # уникальный самоцвет в такое не вставить («Unique Jewels cannot be socketed in Sinister Jewel Sockets»), и в то, что даёт «Дар Зарока»
        self.assertEqual(sorted(n for n in self.tree['kind'] if jewels.is_socket(n) and not jewels.fits({'rarity': 'unique'}, n)), apart)
        self.assertEqual((self.lines[jewels.ZAROKH], jewels.fits({'rarity': 'unique'}, jewels.ZAROKH)), (['Sinister Jewel Socket'], False))
        self.assertTrue(all(jewels.fits({'rarity': r}, n) for r in ('normal', 'magic', 'rare') for n in apart))
        item = self.jewel(('radius_small:maximum_energy_shield_+%', 3), ('maximum_energy_shield_+%', 15))
        weak = self.jewel(('local_jewel_small_passive_in_radius_effect_+%', -25), radius='Большой')
        timeless = ConquestTest('test_the_abyss_replaces_small_nodes_too')
        timeless.cat, timeless.tree = self.cat, self.tree
        tragedy = timeless.jewel('Amanamu', seed='25039')
        hero = heromodel.context(self.cat, {'n': [['maximum_energy_shield_+%', 541]]}, ['n'], given={'es': 1608})
        for socket in apart:
            near = self.ring(socket, 0, SMALL, 'small')
            self.assertTrue(near)
            self.assertEqual(jewelradius.around(self.tree, [socket] + near), {socket: []})
            seat = self.seat(item, *near, socket=socket)
            self.assertEqual(self.total(hero, 'es', (itemstats.passport(self.cat, seat), 'Jewel')), 10548)
            self.assertEqual(jewelradius.node_effects(self.cat, [(weak, jewelradius.around(self.tree, [socket] + near)[socket])]), {})
            self.assertEqual(jewelradius.replaced(self.cat, self.tree, [(tragedy, socket)]), {})

    def test_an_ordinary_jewel_is_the_same_item(self):
        """У обычного самоцвета радиуса нет: он идёт в счёт самим собой, и память забега не меняется."""
        plain = self.jewel(('maximum_energy_shield_+%', 15), base='Сапфир')
        self.assertIs(self.seat(plain, *self.ring(self.SOCKET, 0, SMALL, 'notable')), plain)
        lost = self.jewel(('radius_notable:strength_+%', 3), base='Утерянный рубин')
        self.assertIsNot(self.seat(lost), lost)
        self.assertNotIn('around', lost)


class ConquestTest(PoolCase):
    """Вневременной самоцвет («Passives in radius are Conquered by the Kalguur»): узлы вокруг гнезда у героя уже другие."""
    SOCKET = 'jewel_slot2007'

    def jewel(self, who, lang='ru', seed='2432'):
        """Самоцвет, на котором написано имя завоевателя who (по-английски), на клиенте lang."""
        key = next(k for k in self.cat['lang']['en']['stats'] if k.startswith(jewelradius.CONQUEST))
        n = next(i for i, ln in enumerate(self.cat['lang']['en']['stats'][key]) if who in ln)
        line = self.cat['lang'][lang]['stats'][key][n].replace('#', seed)
        if lang == 'ru':
            return itemcopy.identify(self.cat, itemcopy.parse(item_text('Самоцветы', 'Уникальный', 'Трагедия героев', 'Вневременной самоцвет',
                                                                        mods=[UNI + line], ilvl=79, extra=[['Радиус: Очень большой']])))
        return {'cls_id': 'Jewel', 'lang': lang, 'mods': [{'kind': 'unique', 'shapes': [line.replace(seed, '#')], 'values': [[float(seed)]]}]}

    def near_node(self, gid, r0=0, r1=HUGE):
        at = self.tree['at']
        return [n for n, rows in sorted(self.values.items()) if n in at and any(g == gid for g, _v in rows)
                and r0 <= math.dist(at[self.SOCKET], at[n]) <= r1]

    def gone(self, item):
        return jewelradius.replaced(self.cat, self.tree, [(item, self.SOCKET)])

    def test_the_keystone_of_a_hero_of_the_ladder(self):
        """Герой сайта лестницы 1.0: «Convert 100% of maximum Energy Shield to maximum Mana» взят в радиусе самоцвета рода Вораны — у
        героя вместо него «Black Scythe Training». Значимые узлы заменены, малые — прежние; за радиусом 1260 всё прежнее."""
        got = self.gone(self.jewel('Vorana'))
        battery, = self.near_node('keystone_eldritch_battery')
        self.assertEqual(got[battery], [['keystone_alternate_strength_bonus', 1]])
        at = self.tree['at']
        far = {n: math.dist(at[self.SOCKET], at[n]) for n in self.kinds if n in at}
        for kind, inside in (('small', False), ('attribute', False), ('notable', True)):
            mine = [n for n in far if self.kinds[n] == kind and far[n] <= HUGE]
            self.assertTrue(mine)
            self.assertEqual({n in got for n in mine}, {inside}, kind)
            self.assertEqual({tuple(got.get(n, ())) for n in mine}, {()}, kind)
        self.assertLessEqual(max(far[n] for n in got), HUGE)

    def test_the_abyss_replaces_small_nodes_too(self):
        """«Passives in radius are Conquered by the Abyssals»: заменены и малые узлы. Что даёт ключевой узел завоевателя, таблицы игры не
        говорят — не считаем ничего."""
        got = self.gone(self.jewel('Amanamu', seed='25039'))
        self.assertEqual({self.kinds[n] for n in got}, {'small', 'notable', 'keystone'})
        self.assertEqual(set(map(tuple, got.values())), {()})

    def test_every_language_and_every_name(self):
        """Строка узнаётся на каждом языке клиента и в простой копии (без строк в скобках); ключевой узел — по имени: Ворана — от силы,
        Медведь — от ловкости, Олрот — от интеллекта."""
        want = {'Vorana': 'strength', 'Medved': 'dexterity', 'Olroth': 'intelligence'}
        for lang in self.cat['lang']:
            for who, attr in want.items():
                rule = jewelradius.conquered(self.cat, self.jewel(who, lang))
                self.assertEqual((rule or {}).get('keystone'), 'keystone_alternate_%s_bonus' % attr, (lang, who))
            for who in ('Amanamu', 'Kulemak', 'Kurgal', 'Tecrod', 'Ulaman'):
                self.assertIn('small', (jewelradius.conquered(self.cat, self.jewel(who, lang)) or {'kinds': ()})['kinds'], (lang, who))
        text = ('Item Class: Jewels\nRarity: Unique\nHeroic Tragedy\nTimeless Jewel\n--------\nLimited to: 1 Historic\nRadius: Very Large\n--------\n'
                'Item Level: 79\n--------\nRemembrancing 450 songworthy deeds by the line of Olroth\nPassives in radius are Conquered by the Kalguur\n'
                'Historic\n--------\nThey ploughed their last field...\n')
        simple = itemcopy.identify(self.cat, itemcopy.parse(text))
        self.assertEqual((simple['advanced'], jewelradius.conquered(self.cat, simple)['keystone']), (False, 'keystone_alternate_intelligence_bonus'))
        plain = itemcopy.identify(self.cat, itemcopy.parse(item_text('Самоцветы', 'Редкий', 'Проба', 'Сапфир', ilvl=80, mods=[
            PREFIX + '15% увеличение максимума энергетического щита'])))
        self.assertIsNone(jewelradius.conquered(self.cat, plain))
        self.assertEqual(self.gone(plain), {})

    def test_what_the_new_keystones_give(self):
        """«Black Scythe Training»: «Gain no inherent bonus from Strength · 1% increased Energy Shield per 2 Strength» — 200 силы: здоровья от
        неё нет (1 уровень — 28), энергощит 1000 — 2000. «Circular Teachings» — так же броня от ловкости; «Knightly Tenets» — уклонение
        от интеллекта и ни капли маны от него (1 уровень — 34)."""
        attrs = {'str': 200, 'dex': 200, 'int': 200}
        got = {}
        for attr in ('strength', 'dexterity', 'intelligence'):
            hero = heromodel.context(self.cat, {'n': [['keystone_alternate_%s_bonus' % attr, 1]]}, ['n'], level=1, attrs=attrs,
                                     given={'es': 1000, 'armour': 1000, 'evasion': 993})
            got[attr] = self.total(hero, ('life', 'mana', 'es', 'armour', 'evasion'))
        self.assertEqual(got, {'strength': (28, 434, 2000, 1000, 1000), 'dexterity': (428, 434, 1000, 2000, 1000),
                               'intelligence': (428, 34, 1000, 1000, 2000)})


class AppCase(tc.NewDeskCase):
    """Программа целиком: узел взят строкой лога."""

    @classmethod
    def setUpClass(cls):
        PoolCase.setUpClass.__func__(cls)

    node, take_line = PoolCase.node, '2026/12/20 21:%02d:%02d 1 a [INFO Client 1] Successfully allocated passive skill id: %s, name: Проба\n'

    def take(self, *nodes):
        """Взять узлы (id или свойство игры) — строками лога; ответ — страница забега."""
        self.taken = getattr(self, 'taken', 0)
        with self.log.open('a', encoding='utf-8') as f:
            for n in nodes:
                self.taken += 1
                f.write(self.take_line % (20 + self.taken // 60, self.taken % 60, n if n in self.kinds else self.node(n)))
        return self.read_log()

    def read_log(self):
        """Прочитать новые строки лога, как их читает программа: переменилось — состояние новое."""
        with self.app.cond:
            self.app.poll_log()
            self.app._bump()
            return self.app.view()

    def totals(self):
        return self.desk().totals()[0]

    def ring(self, *lines):
        return item_text('Кольца', 'Редкий', 'Проба', RING[2], mods=[PREFIX + ln for ln in lines], ilvl=72)


class AppTest(AppCase):
    """Числа «Крафта», шапки и прогноза боя — с новыми правилами."""

    def test_the_fight_is_counted_on_the_life_that_is_left(self):
        """«Reserves 33% of Life · +1 to Maximum Energy Shield per 8 Maximum Life»: здоровье героя в «Крафте» прежнее, а бой с боссом
        считается на 67% здоровья."""
        was, life = self.app.view()['bz']['hero'], self.totals()['life']
        self.assertEqual(was['life'], life)
        now = self.take('ascendancy_beidats_hand_energy_shield_+_per_X_maximum_life')['bz']['hero']
        self.assertEqual((self.totals()['life'], now['life']), (life, math.floor(life * 0.67)))
        self.assertGreater(now['es'], was['es'])
        self.assertEqual(now['pool'], now['life'] + now['es'])

    def test_a_line_about_the_hit_without_a_fight(self):
        """Вне шага карт боссов окно не считает, а живучесть строку об ударе по герою — да: она внутри «Живучести героя», «не в счёт» её не
        зовут."""
        line = '10% увеличение получаемого урона'
        self.assertTrue(self.app.take_copy(item_text('Пояса', 'Волшебный', 'Разгрузочный ремень', None, mods=[PREFIX + line], ilvl=72), ts=300.0))
        row = self.app.view()['copy']['rows'][0]
        self.assertEqual((row.get('bz'), row['answer']['offs']), (None, []))
        self.assertEqual([(ln['id'], ln['delta']) for ln in row['st']['lines']], [(herostats.SURVIVAL, -1)])

    def under(self, *texts, slot='ring'):
        """Что окно говорит о предметах texts в слоте slot: [(«Выживаемость героя» с предметом — None, когда строки о ней нет, — статы «не в
        счёт»)]."""
        out = []
        for text in texts:
            self.at = getattr(self, 'at', 300.0) + 1
            self.assertTrue(self.app.take_copy(text, ts=self.at))
            row = next(r for r in self.app.view()['copy']['rows'] if r['slot'] == slot)
            out.append((next((ln['new'] for ln in row['st']['lines'] if ln['id'] == herostats.SURVIVAL), None), [o.get('id') for o in row['answer']['offs']]))
        return out

    def test_a_small_defence_inside_the_survivability(self):
        """Уклонение, которого список кольца не называет, мелкой прибавкой: своей строки у него нет, а в «Выживаемости героя» оно есть — с
        ним она больше, и «не в счёт» его не зовут. Нет строки и о ней (одно оно её почти не меняет) — так же: слово окна даёт итог героя,
        а он считает и мелочь."""
        resist, small = '+12% к сопротивлению всем стихиям', '+40 к уклонению'
        self.wear(self.ring())
        both, alone, none = self.under(self.ring(resist, small), self.ring(resist), self.ring(small))
        self.assertGreater(both[0], alone[0])
        self.assertEqual((none[0], [both[1], alone[1], none[1]]), (None, [[], [], []]))

    def test_what_the_shield_is_made_of(self):
        """Сила кольца — здоровье: она внутри «Выживаемости героя», и «не в счёт» её не зовут, даже если надетое кольцо даёт столько же
        здоровья само. Интеллект — мана, а со строкой «Дарует 5% от максимума маны в виде … энергетического щита» — ещё и щит, хоть и через
        третий стат. С «Иммунитетом к хаосу» здоровья 1, сколько бы силы ни было: тогда «не в счёт» и она, как ловкость."""
        resist, dex, strong, clever = '+12% к сопротивлению всем стихиям', '+9 к ловкости', '+40 к силе', '+90 к интеллекту'
        gain = 'Дарует 5(4-6)% от максимума маны в виде дополнительного максимума энергетического щита'
        offs = lambda *lines: sorted(self.under(self.ring(resist, *lines, dex))[0][1])        # noqa: E731
        self.wear(self.ring())
        self.assertEqual([offs(strong), offs(clever), offs(gain, clever)], [['dex'], ['dex', 'int'], ['dex']])
        more, less = self.under(self.ring(resist, gain, clever, dex), self.ring(resist, gain, dex))
        self.assertGreater(more[0], less[0])
        self.wear(self.ring('+80 к максимуму здоровья'))
        self.assertEqual(offs(strong), ['dex'])
        self.wear(self.ring())
        self.take('keystone_chaos_inoculation')
        self.assertEqual(offs(strong), ['dex', 'str'])

    def test_a_place_the_craft_does_not_hold(self):
        """Оберега «Крафт» не держит и героя с ним не собирает: строки такого предмета бой не считает, а окно отвечает."""
        row = {'key': 'charms/1', 'answer': {'offs': [{'kind': 'text', 'line': 'строка', 'text': 'не в счёт: строка'}]}}
        self.app._in_fight(row, self.desk(), {'charms/1': {'lang': 'ru', 'mods': []}}, 'ru')
        self.assertEqual(row['answer']['offs'][0]['text'], 'не в счёт: строка')

    def test_the_program_asks_what_the_skills_hold(self):
        """Долю здоровья, которую удерживают умения, программа считает по забегу и плану героя и отнимает от запаса: 40% — и в бою
        60% здоровья, а в «Крафте» оно прежнее."""
        real, asked = heroinput.life_held, []
        was, life = self.app.view()['bz']['hero'], self.totals()['life']
        with mock.patch.object(heroinput, 'life_held', lambda *a: asked.append(a) or 40):
            now = self.take('maximum_mana_+%')['bz']['hero']
            self.assertEqual(self.totals()['life'], life)
        self.assertEqual((was['life'], now['life'], now['es']), (life, math.floor(life * 0.6), was['es']))
        cat, gems, view, plan, nodes, values = asked[0]
        self.assertEqual((cat, gems, plan), (self.app.catalog, self.app.catalog['gems'], self.app.plan))
        self.assertTrue(nodes and set(values) <= set(nodes) and heroinput.skills_of(cat, gems, view, plan, nodes, None, {})[0])
        self.assertEqual(real(*asked[0]), 0)

    def test_the_program_counts_the_augments(self):
        """«-4% to all Elemental Resistances per non-Idol Augment in your Equipment»: сколько вставок в надетом, столько раз −4%."""
        v, was = self.app.view(), self.totals()
        n = self.app.hero_counts(v, [e['item'] for e in self.app.run.worn.values() if e.get('item')])['augments']
        self.assertGreater(n, 0)
        self.take('resist_all_elements_%_per_socketed_non_idol_augment')
        now = self.totals()
        self.assertEqual([now[r] - was[r] for r in RES], [-4 * n] * 3 + [0])

    def test_small_nodes_are_stronger_in_the_program(self):
        """Малый узел «15% increased maximum Energy Shield» с узлом «50% increased effect of Small Passive Skills» — 22%."""
        small = next(n for n, rows in sorted(self.values.items()) if rows == [['maximum_energy_shield_+%', 15]] and self.kinds[n] == 'small')
        self.take(small)
        one = heromodel.totals(self.cat, self.desk().hero, self.desk().pairs())['es']
        self.take('small_passives_effect_+%')
        two = heromodel.totals(self.cat, self.desk().hero, self.desk().pairs())['es']
        self.assertEqual((one['flat'], two['inc'] - one['inc']), (two['flat'], 7))

    def test_a_jewel_with_a_radius(self):
        """Утерянный сапфир «Малые пассивные умения в радиусе также дают 3% увеличение максимума энергетического щита» вставлен в гнездо:
        с двумя узлами вокруг — 6%, с третьим — 9%, узел вернули — снова 6%. Окно на его копию во втором гнезде, где узлов вокруг не взято,
        ничего не обещает."""
        make = RadiusTest('test_an_ordinary_jewel_is_the_same_item')
        make.cat, make.tree, make.kinds = self.cat, self.tree, self.kinds
        socket, empty = 'jewel_slot2008', 'jewel_slot1981'
        small = make.ring(socket, 0, SMALL, 'small')
        inc = lambda: heromodel.totals(self.cat, self.desk().hero, self.desk().pairs())['es']['inc']      # noqa: E731
        self.take(socket, empty, *small[:2])
        text = item_text('Самоцветы', 'Редкий', 'Проба', 'Утерянный сапфир', ilvl=80, mods=[
            PREFIX + self.cat['lang']['ru']['stats']['radius_small:maximum_energy_shield_+%'][0].replace('#', '3')])
        was = inc()
        self.assertTrue(self.app.take_copy(text, ts=300.0))
        rows = {r['key']: r for r in self.app.view()['copy']['rows']}
        gain = {k: [ln['pctNew'] for ln in r['st']['lines'] if ln['id'] == 'es'] for k, r in rows.items()}
        self.assertEqual(gain, {'jewels/' + socket: [6], 'jewels/' + empty: []})
        self.assertTrue(self.app.wear({'row': 'jewel:' + socket}))
        got = [inc() - was]
        self.take(small[2])
        got.append(inc() - was)
        with self.log.open('a', encoding='utf-8') as f:
            f.write('2026/12/20 21:40:00 1 a [INFO Client 1] Successfully unallocated passive skill id: %s, name: Проба\n' % small[2])
        self.read_log()
        got.append(inc() - was)
        self.assertEqual(got, [6, 9, 6])

    def test_attributes_of_the_header(self):
        """Шапка «Игры». «Body Armour grants 20% increased Strength»: 15 силы воина и +93 с кольца — 130 (129,6) в доспехе и 108 без него."""
        smith = next(n for n, own in sorted(self.lines.items()) if 'Body Armour grants 20% increased Strength' in own)
        strength = lambda: next(a['value'] for a in self.app.view()['heroAttrs']['attrs'] if a['id'] == 'str')      # noqa: E731
        self.wear(self.ring('+93 к силе'))
        self.take(smith)
        dressed = strength()
        with self.app.cond:
            del self.app.run.worn['body/']
            self.app._bump()
        self.assertEqual((dressed, strength()), (130, 108))

    def conquer(self, socket, who='Вораны'):
        """Вставить в гнездо вневременной самоцвет рода who."""
        item = item_text('Самоцветы', 'Уникальный', 'Трагедия героев', 'Вневременной самоцвет', ilvl=79, extra=[['Радиус: Очень большой']], mods=[
            UNI + 'Вспоминая о 2432(100-8000) славных деяниях рода %s\nПассивные умения в радиусе завоеваны Калгууром' % who])
        self.assertTrue(self.app.take_copy(item, ts=300.0))
        self.assertTrue(self.app.wear({'row': 'jewel:' + socket}))
        return self.app.view()

    def test_chaos_immunity_a_timeless_jewel_replaced(self):
        """«Иммунитет к хаосу» (Chaos Inoculation) в 653 единицах от гнезда: здоровья 1, урон хаосом герою не страшен. Вставлен
        вневременной самоцвет — узел стал другим: здоровье прежнее, и урон хаосом снова в счёте — у боссов, в совете, чем
        усилиться, и в окне путевого камня."""
        self.app.know_path = Path(__file__).resolve().parent.parent / 'knowledge' / 'waystones.json'
        self.app.load_know()
        socket, bare = 'jewel_slot1999', self.totals()['life']

        def immune(ts):
            """Считает ли программа, что урон хаосом герою не страшен: (совет, окно камня «урон монстров дополнительным уроном хаосом»)."""
            self.assertTrue(self.app.take_copy(MOCK_STONE, ts=ts))
            v = self.app.view()
            return self.app._measure_of(v, 'ru')[3], *(bool(r['off']) for r in v['way']['rows'] if r['fam'] == 'MapMonsterDamageAsChaos')

        v = self.take(socket, 'passive_keystone_chaos_inoculation')
        self.assertEqual((self.totals()['life'], v['bz']['hero']['life'], immune(299.0)), (1, 1, (True, True)))
        v = self.conquer(socket, 'Олрота')
        self.assertEqual((self.totals()['life'], v['bz']['hero']['life'], immune(301.0)), (bare, bare, (False, False)))

    def test_hands_a_timeless_jewel_replaced(self):
        """«Кровь гиганта» (Giant's Blood) в 951 единице от гнезда пускает двуручную булаву в одну руку; самоцвет заменил узел — уже
        нет."""
        socket = 'jewel_slot1988'
        self.take(socket, 'passive_keystone_giants_blood')
        one = lambda: [bool(self.app.hand_rules().rec({'cls_id': 'Two Hand Mace', 'tags': []}).get('one'))]      # noqa: E731
        got = one()
        self.conquer(socket)
        self.assertEqual(got + one(), [True, False])

    def test_attributes_of_weaker_small_nodes(self):
        """Шапка «Игры»: узел «+12 to Strength» в 971 единице от гнезда — в большом радиусе (1092) самоцвета, чья та же строка ослабляет
        эффект малых пассивных умений на 25%, — даёт 9."""
        socket = 'jewel_slot1990'
        strength = lambda v: next(a['value'] for a in v['heroAttrs']['attrs'] if a['id'] == 'str')      # noqa: E731
        was = strength(self.app.view())
        got = [strength(self.take(socket, 'strength101')) - was]
        line = self.cat['lang']['ru']['less']['local_jewel_small_passive_in_radius_effect_+%'][0].replace('#', '25')
        self.assertTrue(self.app.take_copy(item_text('Самоцветы', 'Редкий', 'Проба', 'Утерянный рубин', ilvl=80, extra=[['Радиус: Большой']],
                                                     mods=[PREFIX + 'Улучшает радиус до большого\n' + line]), ts=300.0))
        self.assertTrue(self.app.wear({'row': 'jewel:' + socket}))
        got.append(strength(self.app.view()) - was)
        self.assertEqual(got, [12, 9])

    def test_the_nodes_a_timeless_jewel_replaced(self):
        """«Convert 100% of maximum Energy Shield to maximum Mana» взят в 937 единицах от гнезда: энергощита у героя нет, он стал маной.
        Вставлен самоцвет рода Вораны — вместо него «Black Scythe Training»: энергощит снова у героя и больше прежнего, здоровья от
        силы нет. Значимый узел в радиусе («+10 to Intelligence») интеллекта больше не даёт. Гнездо сняли — всё как без самоцвета."""
        make = ConquestTest('test_the_keystone_of_a_hero_of_the_ladder')
        make.cat, make.tree, make.kinds, make.values = self.cat, self.tree, self.kinds, self.values
        battery, = make.near_node('keystone_eldritch_battery')
        at, socket = self.tree['at'], make.SOCKET
        notable, = [n for n, lines in self.lines.items() if self.kinds.get(n) == 'notable' and n in at
                    and math.dist(at[socket], at[n]) <= HUGE and '+10 to Intelligence' in lines]
        smart = lambda v: next(a['value'] for a in v['heroAttrs']['attrs'] if a['id'] == 'int')      # noqa: E731
        self.wear(self.ring('+93 к силе', '+100 к максимуму энергетического щита'))
        pool = lambda: tuple(self.totals()[s] for s in ('life', 'es', 'mana'))      # noqa: E731
        bare = pool()
        self.take(socket, battery)
        turned = pool()
        self.assertEqual((turned[0], turned[1]), (bare[0], 0))
        self.assertGreater(turned[2], bare[2])
        self.conquer(socket)
        now = pool()
        self.assertEqual(now[2], bare[2])
        self.assertGreater(now[1], bare[1])
        self.assertLess(now[0], bare[0])
        was = smart(self.app.view())
        self.assertEqual(smart(self.take(notable)), was)
        with self.log.open('a', encoding='utf-8') as f:
            f.write('2026/12/20 21:40:00 1 a [INFO Client 1] Successfully unallocated passive skill id: %s, name: Проба\n' % socket)
        self.assertEqual(smart(self.read_log()), was + 10)
        self.assertEqual(pool()[:2], turned[:2])

    def test_a_line_that_takes_a_stat_away(self):
        """Шлем «Магия крови»: «не в счёт» названо строкой предмета, а не числом стата."""
        text = item_text(PRICE[0], 'Уникальный', PRICE[1], PRICE[2], mods=[UNI + 'Магия крови'], ilvl=72)
        self.assertTrue(self.app.take_copy(text, ts=300.0))
        row = self.app.view()['copy']['rows'][0]
        self.assertEqual([str(x['text']) for x in row['answer']['offs']], ['не в счёт: Магия крови'])

    def test_the_strength_of_a_jewel_with_a_radius(self):
        """«Противление тьме» с двумя значимыми узлами вокруг: «3% повышение силы» — дважды. 7 силы класса и +93 с кольца, узел «7%
        increased Attributes» — 107, с самоцветом — 113: столько и в шапке «Игры»."""
        socket = RadiusTest.SOCKET
        make = RadiusTest('test_an_ordinary_jewel_is_the_same_item')
        make.cat, make.tree, make.kinds = self.cat, self.tree, self.kinds
        self.wear(self.ring('+93 к силе'))
        strength = lambda v: next(a['value'] for a in v['heroAttrs']['attrs'] if a['id'] == 'str')      # noqa: E731
        was = strength(self.take(socket, *make.ring(socket, 0, SMALL, 'notable')))
        self.assertTrue(self.app.take_copy(item_text('Самоцветы', 'Уникальный', 'Противление тьме', 'Утерянный алмаз', ilvl=82, mods=[
            UNI + 'Значимые пассивные умения в радиусе также дают: 3% повышение силы']), ts=300.0))
        self.assertTrue(self.app.wear({'row': 'jewel:' + socket}))
        self.assertEqual((was, strength(self.app.view())), (107, 113))


class StrengthWindowTest(AppCase):
    """Атрибут в списке этапа: «10% повышение силы» предмета — в строке окна и в карточке слота."""
    stages = [dict(tc.STAGES[0], stats=['str', 'life'])]

    def test_strength_with_the_helmet(self):
        """7 силы класса и +93 с кольца — 100. Шлем «+5 к силе» и «10% повышение силы» — 116 (115,5). Надет, а доспех требует 110 — в
        карточке шлема 116, а без него 100."""
        self.wear(self.ring('+93 к силе'))
        text = item_text('Шлемы', 'Редкий', 'Проба', RAIN[2], mods=[PREFIX + '+5 к силе', PREFIX + '10% повышение силы'], ilvl=72)
        self.assertTrue(self.app.take_copy(text, ts=300.0))
        row = next(r for r in self.app.view()['copy']['rows'] if r['slot'] == 'helmet')
        line = next(x for x in row['st']['lines'] if x['id'] == 'str')
        told = [line['hero'], line['heroNew']]
        self.assertTrue(self.app.wear({'row': row['row']}))
        self.wear(item_text('Нательные доспехи', 'Редкий', 'Проба', ROBE[2], ilvl=72, req='Требуется: Уровень 1, 110 Сила'), 'body')
        card = next(r['item'] for r in itemcopy.slot_rows(self.app.view()) if r['slot'] == 'helmet')
        line = next(x for x in card['lines'] if x['id'] == 'str')
        self.assertEqual((told, [line['hero'], line['without']]), ([100, 116], [116, 100]))


class QuickTotalsTest(AppCase):
    """«Крафт» меняет один предмет и пересчитывает только его статы (Desk.hero_totals): итог тот же, что полным счётом."""

    item, pair = PoolCase.item, PoolCase.pair

    def test_a_hero_whose_stats_are_tied(self):
        """На герое «Преобразует всю броню в уклонение» и «10% повышение брони»; меняют последний предмет: пустой, «+100 к броне», «+100 к
        уклонению», «+80 к максимуму здоровья», «5% от максимума здоровья становится энергетическим щитом», «Магия крови»."""
        d = self.desk()
        line = self.cat['lang']['ru']['stats']['maximum_life_%_to_convert_to_maximum_energy_shield'][0].replace('#', '5')
        rest = d.pairs() + [self.pair(VESSEL, 'Преобразует всю броню в уклонение'), self.pair(ANVIL, '10% повышение брони')]
        self.same_as_the_whole_count(rest, (), ('+100 к броне',), ('+100 к уклонению',), ('+80 к максимуму здоровья',), (line,), ('Магия крови',))

    def test_a_stat_from_the_number_of_another(self):
        """«1 к броне за 1 духа» на нагруднике, «10% повышение брони» на амулете; меняют последний предмет: пустой, «+30 к духу»,
        «+100 к броне»."""
        line = self.cat['lang']['ru']['stats']['armour_+_per_1_spirit'][0].replace('#', '1')
        rest = self.desk().pairs() + [self.pair(ROBE, line), self.pair(ANVIL, '10% повышение брони')]
        self.same_as_the_whole_count(rest, (), ('+30 к духу',), ('+100 к броне',))

    def test_a_node_that_gives_a_stat_from_another(self):
        """Взят узел «+1 to Maximum Energy Shield per 8 Maximum Life»; меняют последний предмет: пустой, «+80 к максимуму здоровья» и «+160…».
        Энергощита на предмете нет, а у героя его каждый раз больше."""
        self.take('ascendancy_beidats_hand_energy_shield_+_per_X_maximum_life')
        rest, lines = self.desk().pairs(), ((), ('+80 к максимуму здоровья',), ('+160 к максимуму здоровья',))
        shield = [self.totals_with(rest, *x)['es']['total'] for x in lines]
        self.assertEqual(shield, sorted(set(shield)))
        self.same_as_the_whole_count(rest, *lines)

    def test_strength_and_what_it_gives(self):
        """Меняют последний предмет: пустой, «+43 к силе», «10% повышение силы», «+20 к интеллекту», «+80 к максимуму здоровья»; на
        кольце +93 силы, взят узел «+1 to Maximum Energy Shield per 8 Maximum Life». Сила — это здоровье, а из него и энергощит."""
        self.take('ascendancy_beidats_hand_energy_shield_+_per_X_maximum_life')
        self.wear(self.ring('+93 к силе'))
        lines = (), ('+43 к силе',), ('10% повышение силы',), ('+20 к интеллекту',), ('+80 к максимуму здоровья',)
        rest = self.desk().pairs()
        full = [{sid: t['total'] for sid, t in self.totals_with(rest, *x).items()} for x in lines]
        self.assertEqual([[t[s] - full[0][s] for s in ('str', 'int', 'life', 'mana', 'es')] for t in full],
                         [[0, 0, 0, 0, 0], [43, 0, 86, 0, 11], [10, 0, 20, 0, 3], [0, 20, 0, 40, 0], [0, 0, 80, 0, 10]])
        self.same_as_the_whole_count(rest, *lines)

    def test_the_attributes_are_those_of_the_check(self):
        """Надеты «+93 к силе» и «10% повышение силы»: атрибуты, что модель сложила с надетым, — те же, что посчитал wearcheck."""
        self.wear(self.ring('+93 к силе'))
        self.wear(item_text('Шлемы', 'Редкий', 'Проба', RAIN[2], mods=[PREFIX + '10% повышение силы'], ilvl=72), 'helmet')
        d = self.desk()
        self.assertEqual(d.hero['attrs'], {'str': 110, 'dex': 7, 'int': 15})
        self.assertEqual(heromodel.attrs_of(self.cat, d.hero, hands.handed(self.cat, d.pairs(), d.hero)), d.hero['attrs'])

    def totals_with(self, rest, *lines):
        """Итоги героя полным счётом: надето rest и шлем со строками lines."""
        d = self.desk()
        return heromodel.totals(d.cat, d.hero, rest + [self.pair(RAIN, *lines)], detail=False)

    def same_as_the_whole_count(self, rest, *lines):
        """Последний предмет меняют с одного на другой (lines — строки каждого): итог — тот же, что у полного счёта."""
        swaps, full = [self.pair(RAIN, *x) for x in lines], [self.totals_with(rest, *x) for x in lines]
        self.assertEqual(len({json.dumps(t, sort_keys=True, default=str) for t in full}), len(swaps))
        said = lambda t: {sid: x['total'] for sid, x in t.items()}      # noqa: E731
        for a, b in itertools.permutations(range(len(swaps)), 2):
            quick = self.desk()
            for k in (a, b):
                self.assertEqual(said(quick.hero_totals(rest + [swaps[k]])), said(full[k]), (a, b))


class JewelAnswerTest(AppCase):
    """Утерянный самоцвет в окне F2, на «Верстаке» и в уроне героя: в каждом гнезде — с узлами вокруг него."""
    SOCKET, EMPTY = 'jewel_slot2008', 'jewel_slot1981'

    def setUp(self):
        super().setUp()
        make = RadiusTest('test_an_ordinary_jewel_is_the_same_item')
        make.cat, make.tree, make.kinds = self.cat, self.tree, self.kinds
        self.small = make.ring(self.SOCKET, 0, SMALL, 'small')[:3]

    def copy(self, pct, key='radius_small:maximum_energy_shield_+%'):
        """Скопировать самоцвет со строкой key: «Малые пассивные умения в радиусе также дают: pct% увеличение максимума энергетического
        щита»."""
        self.at = getattr(self, 'at', 300.0) + 1
        line = self.cat['lang']['ru']['stats'][key][0].replace('#', '%d' % pct)
        self.assertTrue(self.app.take_copy(item_text('Самоцветы', 'Редкий', 'Проба %d' % pct, 'Утерянный сапфир', ilvl=80, mods=[PREFIX + line]),
                                           ts=self.at))
        return self.rows()

    def rows(self):
        """Строки окна по гнёздам. Крафт — а у утерянного самоцвета он тоже есть — окно досчитывает следующим состоянием."""
        for _again in range(5):
            rows = {r['jewel']['node']: r for r in self.app.view()['copy']['rows']}
            if all(r['answer'] is not None for r in rows.values()):
                break
        return rows

    def test_each_socket_has_its_own_answer(self):
        """Три малых узла вокруг первого гнезда и ни одного вокруг второго: в первом самоцвет хорош, а крафт добавить ничего не может —
        значимых узлов рядом нет; во втором в нём «нет ничего из списка», а строка его «не в счёт»."""
        self.take(self.SOCKET, self.EMPTY, *self.small)
        rows = self.copy(20)
        good, bad = rows[self.SOCKET], rows[self.EMPTY]
        self.assertEqual([(r['verdict'], len(r['answer']['offs'])) for r in (good, bad)], [('better', 0), ('same', 1)])
        self.assertEqual([(r['craftLine']['kind'], str(r['craftLine']['why'])) for r in (good, bad)],
                         [('done', 'на префиксах и суффиксах для героя ничего нет'), ('no', 'в нём нет ничего из списка самоцветов')])

    def test_a_weaker_jewel(self):
        """Вставлен самоцвет «20%…», скопирован такой же «10%…»: «хуже на 3%» — и в окне, и на «Верстаке», а не «в нём нет ничего
        из списка». Урон героя тоже знает вставленный: три узла по 20%."""
        self.take(self.SOCKET, *self.small)
        self.copy(20)
        self.assertTrue(self.app.wear({'row': 'jewel:' + self.SOCKET}))
        self.app.view()
        self.assertEqual(self.app._dmg[1]['hin']['mods']['maximum_energy_shield_+%'], 60)
        row = self.copy(10)[self.SOCKET]
        self.assertEqual((row['verdict'], row['answer']['kind'], str(row['answer']['why'])), ('worse', 'sell', 'хуже на 3%'))
        with self.app.cond:
            self.app.desk = self.app.copied
            table = self.app.craft_view('ru')['table']
        self.assertEqual((table['name'], str(table['answer']['why'])), ('Проба 10', 'хуже на 3%'))


    def insert(self, socket, pct):
        self.copy(pct)
        self.assertTrue(self.app.wear({'row': 'jewel:' + socket}))
        self.app.view()

    def test_the_reason_looks_at_every_socket(self):
        """В первом гнезде (три узла вокруг) — «20%…», во втором (ни одного) — «3%…», копия — «10%…»: в первом хуже, во втором так же
        пусто. Первый стал «4%…», копия — «40%…»: там она лучше. Окно говорит о гнезде, которое выбрал игрок, — «почти так же»;
        на «Верстаке» — те же слова."""
        self.take(self.SOCKET, self.EMPTY, *self.small)
        self.insert(self.SOCKET, 20)
        self.insert(self.EMPTY, 3)
        said = []
        for pct in (10, 40):
            rows = self.copy(pct)
            self.assertTrue(self.app.wear({'choose': 'jewel:' + self.EMPTY}))
            v = self.app.view()
            row = next(r for r in v['copy']['rows'] if r['jewel']['node'] == self.EMPTY)
            with self.app.cond:
                self.app.desk = self.app.copied
                table = self.app.craft_view('ru')['table']
            said.append((rows[self.SOCKET]['verdict'], *(str(x) for x in (row['answer']['why'], row['craftLine']['why'], table['answer']['why']))))
            self.insert(self.SOCKET, 4)
        same = 'почти так же'
        self.assertEqual(said, [('worse',) + (same,) * 3, ('better',) + (same,) * 3])

    def test_the_best_empty_socket(self):
        """Оба гнезда пусты, узлы — только вокруг взятого вторым: самоцвет зовут туда. Обычному самоцвету гнёзда равны — в первое."""
        self.take(self.EMPTY, self.SOCKET, *self.small)
        self.copy(20)
        cp = self.app.view()['copy']
        self.assertEqual((cp['pick'], cp['answer']['kind'], str(cp['answer']['why'])), ('jewel:' + self.SOCKET, 'insert', 'в пустое гнездо 2'))
        line = self.cat['lang']['ru']['stats']['maximum_energy_shield_+%'][0].replace('#', '20')
        self.assertTrue(self.app.take_copy(item_text('Самоцветы', 'Редкий', 'Проба', 'Сапфир', ilvl=80, mods=[PREFIX + line]), ts=self.at + 50))
        self.rows()
        cp = self.app.view()['copy']
        self.assertEqual((cp['pick'], str(cp['answer']['why'])), ('jewel:' + self.EMPTY, 'в пустое гнездо 1'))

    def test_the_count_of_the_path_belongs_to_the_jewel_in_its_socket(self):
        """Крафт спрашивает счёт пути о самоцвете в гнезде — с узлами вокруг: окно ждёт ответа именно о нём, а не о таком же вне гнезда."""
        self.take(self.SOCKET, *self.small)
        self.copy(20)
        item, key = self.app.copied, 'jewels/' + self.SOCKET
        live = self.app.seated(key, item)
        self.assertNotEqual(craftdesk.craftcore.sig(live), craftdesk.craftcore.sig(item))
        desk = mock.Mock(path_due={('jewels', key, craftdesk.craftcore.sig(live)): 'в гнезде', ('jewels', key, craftdesk.craftcore.sig(item)): 'вне гнезда'})
        self.assertEqual(self.app._path_due_of(desk, item), ['в гнезде'])

    def test_a_unique_jewel_and_the_sinister_socket(self):
        """Уникальный самоцвет: «Зловещего гнезда» среди его мест нет, а жёлтый встаёт в оба. Взяты одни «зловещие» — «ПОЗЖЕ» и причина
        словами игры, а не «гнёзд ещё нет»; на другом языке — его строкой игры."""
        dark = next(n for n in sorted(self.tree['kind']) if jewels.is_socket(n) and not self.tree['near'].get(n))

        def unique(lang='ru'):
            self.at = getattr(self, 'at', 300.0) + 1
            item = item_text('Самоцветы', 'Уникальный', 'Проба', 'Сапфир', ilvl=80, mods=[
                UNI + self.cat['lang']['ru']['stats']['maximum_energy_shield_+%'][0].replace('#', '20')])
            self.assertTrue(self.app.take_copy(item, ts=self.at))
            cp = self.app.view(lang)['copy']
            return [r['row'] for r in cp['rows']], cp['answer']['kind'], cp['answer']['why']
        self.take(dark)
        self.assertEqual(unique(), (['jewel:'], 'later', 'Зловещее гнездо для самоцвета · уникальный самоцвет сюда не вставить'))
        with self.app.cond:
            said = json.loads(self.app.view_json('de'))['copy']['answer']['why']
        self.assertEqual(said, 'Linksseitige Juwelenfassung · ein einzigartiges Juwel lässt sich hier nicht einsetzen')
        self.take(self.SOCKET)
        self.assertEqual(unique()[:2], (['jewel:' + self.SOCKET], 'insert'))
        self.assertEqual(set(self.copy(20)), {self.SOCKET, dark})

    def test_a_stat_that_gives_nothing_now(self):
        """«Значимые пассивные умения в радиусе также дают: 10% увеличение энергетического щита от фокуса в руках», а фокуса в руках нет:
        в пустом гнезде с двумя значимыми узлами самоцвет лучше пустого места, в гнезде без них — нет."""
        make = RadiusTest('test_an_ordinary_jewel_is_the_same_item')
        make.cat, make.tree, make.kinds = self.cat, self.tree, self.kinds
        self.take(self.SOCKET, self.EMPTY, *make.ring(self.EMPTY, 0, SMALL, 'notable'))
        rows = self.copy(10, 'radius_notable:energy_shield_from_focus_+%')
        self.assertEqual([rows[s]['verdict'] for s in (self.EMPTY, self.SOCKET)], ['better', 'same'])


class MapsTest(AppCase):
    """Герой на шаге карт: счёт боссов и урон «через два уровня»."""
    goals = tc.GOALS[:2] + [{'id': 'skill-herald', 'kind': 'skill', 'title': 'Вестник пепла (Herald of Ash)'}]
    MORE = '10% увеличение получаемого урона'

    def setUp(self):
        self.next = [n for n, rows in sorted(self.values.items()) if self.kinds.get(n) == 'small' and rows == [['minion_damage_+%', 10]]][:2]
        tree = {'phases': [{'id': 'maps', 'name': 'Карты', 'nodes': [{'id': n, 'name': 'Minion Damage'} for n in self.next]}]}
        self.enterContext(mock.patch.object(tc, 'STEPS', tc.STEPS + [{'id': 'maps', 'level': 65, 'name': 'Карты'}]))
        self.enterContext(mock.patch.object(tc, 'TREE', tree))
        super().setUp()

    def belt(self, *lines, rarity='Волшебный'):
        """Строка окна о скопированном поясе."""
        self.at = getattr(self, 'at', 300.0) + 1
        self.assertTrue(self.app.take_copy(item_text('Пояса', rarity, 'Разгрузочный ремень', None, mods=[PREFIX + ln for ln in lines], ilvl=72), ts=self.at))
        return self.app.view()['copy']['rows'][0]

    def test_bosses_with_the_item(self):
        """Пояс «10% увеличение получаемого урона»: числа героя те же, а «убьют с одного удара» больше боссов — и сейчас, и после шага
        крафта у предмета, который стоит оставить (слово крафта — заглушка: предмет после шага тот же)."""
        self.wear(item_text('Пояса', 'Обычный', 'Разгрузочный ремень', None, ilvl=72))
        word = lambda _d, _slot, _key, item, h=None, **_kw: {      # noqa: E731
            'kind': 'keep', 'why': 'проба', 'by': None, 'part': None, 'p': None,
            'got': {'keep': True, 'weak': None, 'room': None, 'after': item, 'steps': []}}
        with mock.patch.object(craftdesk.Desk, 'hold_word', word), \
                mock.patch.object(craftdesk.Desk, 'hold_step', lambda *_a: {'tools': [], 'lines': []}):
            row = self.belt(self.MORE)
        self.assertEqual(row['bz'], row['answer']['after']['bz'])
        self.assertGreater(row['bz']['after']['one'], row['bz']['before']['one'])

    def told(self, *lines, lang='ru'):
        """Что окно говорит под строками о герое: [(вид, слова)]."""
        self.belt(*lines)
        with self.app.cond:
            row = i18n.render(self.app.view(lang)['copy'], lang, self.app.names(lang))['rows'][0]
        return [(o['kind'], str(o['text'])) for o in row['answer']['offs']]

    def test_a_line_the_fight_counts(self):
        """Строку об ударе по герою не зовут «не в счёт»: какие считаются, говорит раздел taken таблицы статов — каждая его строка, что
        есть у русского клиента. Она внутри «Живучести героя», а о критическом ударе и об уроне во времени (toughness.ASIDE) —
        словами игры: их считает бой с этим предметом (строка из двух частей — в одну, как у «не в счёт»). «Уменьшение получаемого
        урона» и шанс отравить не считает никто — «не в счёт»; строка надетого, что уйдёт, — тоже внутри живучести."""
        self.wear(item_text('Пояса', 'Обычный', 'Разгрузочный ремень', None, ilvl=72))
        ru, taken = self.cat['lang']['ru']['stats'], self.cat['stats']['taken']
        lines = {gid: ru[gid][0].replace('#', '10') for gid in taken if gid in ru}
        self.assertGreater(len(lines), 15)
        aside = {gid for gid in lines if taken[gid]['as'] in toughness.ASIDE}
        self.assertEqual(aside, {'keystone_pain_attunement', 'unique_body_armour_black_doubt_drain_%_mana_to_recover_life_until_full_and_dot_bypasses_es'})
        self.assertEqual({gid: self.told(ln) for gid, ln in lines.items()},
                         {gid: [('text', ' '.join(ln.split()))] if gid in aside else [] for gid, ln in lines.items()})
        less, poison = '10% уменьшение получаемого урона', '10% шанс отравить при нанесении удара'
        self.assertEqual(self.told(less, self.MORE, poison), [('text', 'не в счёт: ' + less), ('text', 'не в счёт: ' + poison)])
        crit = 'keystone_pain_attunement'
        self.assertEqual(self.told(lines[crit], lang='en'), [('text', ' '.join(self.cat['lang']['en']['stats'][crit][0].split()))])
        self.wear(item_text('Пояса', 'Волшебный', 'Разгрузочный ремень', None, mods=[PREFIX + self.MORE], ilvl=72))
        self.assertEqual(self.told(poison), [('text', 'не в счёт: ' + poison)])

    def test_a_line_that_is_not_the_heros(self):
        """Бонусы амулета у «Талисмана некроманта» идут приспешникам: строка об ударе по герою на найденном амулете — «не в счёт»,
        до узла она внутри «Живучести героя»."""
        amulet = lambda rarity, *lines: item_text('Амулеты', rarity, 'Амулет с солнечным камнем', None, mods=lines, ilvl=72)      # noqa: E731
        self.wear(amulet('Обычный'))
        got = []
        for ts, node in ((301.0, None), (302.0, 'minions_get_amulet_stats_instead_of_you')):
            if node:
                self.take(node)
            self.assertTrue(self.app.take_copy(amulet('Волшебный', PREFIX + self.MORE), ts=ts))
            got.append([str(o['text']) for o in self.app.view()['copy']['rows'][0]['answer']['offs'] if o['line'] == self.MORE])
        self.assertEqual(got, [[], ['не в счёт: ' + self.MORE]])

    def test_damage_of_the_next_nodes(self):
        """Два малых узла «Minions deal 10% increased Damage» впереди по плану: взят первый — 10%, через два уровня — 20%; с «50% increased effect
        of Small Passive Skills» — 15% и 30%."""
        def minions():
            self.app.view()
            prep = self.app._dmg[1]
            return [p['hin']['mods'].get('minion_damage_+%', 0) for p in (prep, prep['ahead'])]
        got = [minions()]
        for n in (self.next[0], 'small_passives_effect_+%'):
            self.take(n)
            got.append(minions())
        self.assertEqual(got, [[0, 20], [10, 20], [15, 30]])

    def test_spirit_of_a_herald(self):
        """«Вестник пепла» — 30 духа. Три малых узла, 22% эффективности резерва вестников, — 25 (24,6), с «50% increased effect of Small Passive
        Skills» 33% — 23 (22,6)."""
        heralds = [n for n, rows in sorted(self.values.items()) if self.kinds.get(n) == 'small'
                   and [g for g, _v in rows] == ['reservation_efficiency_+%_of_herald_skills']]
        some = [n for n in heralds if self.values[n][0][1] == 6][:1] + [n for n in heralds if self.values[n][0][1] == 8][:2]
        spirit = lambda: self.desk().at['limitsNow']['spirit']['value']      # noqa: E731
        got = [spirit()]
        for nodes in (some, ['small_passives_effect_+%']):
            self.take(*nodes)
            got.append(spirit())
        self.assertEqual(got, [30, 25, 23])


class WindowTest(AppCase):
    """Окно F2: что даёт предмет — статом героя, в который узел его превращает."""
    stages = [dict(tc.STAGES[0], stats=['life', 'es', 'armour', 'evasion', 'mana'])]

    def told(self, text):
        """{стат: на сколько больше станет у героя} — строки окна о пустом месте кольца; у «Живучести героя» числа нет, только процент."""
        self.at = getattr(self, 'at', 300.0) + 1
        self.assertTrue(self.app.take_copy(text, ts=self.at))
        row = next(r for r in self.app.view()['copy']['rows'] if r['slot'] == 'ring')
        return {ln['id']: ln['heroNew'] - ln['hero'] for ln in row['st']['lines'] if ln['id'] != herostats.SURVIVAL}

    def test_the_stat_the_hero_gets(self):
        """Кольцо «+100 к уклонению» с узлом «Converts all Evasion Rating to Armour» — 100 брони; «+80 к максимуму здоровья» с «+1 to Maximum
        Energy Shield per 8 Maximum Life» — ещё и 10 энергощита; «+40 к максимуму энергетического щита» с «Convert 100% of maximum
        Energy Shield to maximum Mana» — 40 маны."""
        evasion, life, es = (self.ring(x) for x in ('+100 к уклонению', '+80 к максимуму здоровья', '+40 к максимуму энергетического щита'))
        self.assertEqual([self.told(x) for x in (evasion, life, es)], [{'evasion': 100}, {'life': 80}, {'es': 40}])
        self.take('keystone_iron_reflexes')
        self.assertEqual(self.told(evasion), {'armour': 100})
        self.take('ascendancy_beidats_hand_energy_shield_+_per_X_maximum_life')
        self.assertEqual(self.told(life), {'life': 80, 'es': 10})
        self.take('keystone_eldritch_battery')
        self.assertEqual(self.told(es), {'mana': 40})

    def test_what_is_not_counted(self):
        """Уклонение кольца, ставшее бронёй, в счёте — «не в счёт» его не зовут; «20% увеличение уклонения» броне ничего не даёт — оно не в
        счёт. Без узла не в счёт только меткость: уклонения этап просит сам. Превращает новое кольцо, а не герой — до замены уклонение у
        него было: уже в счёте оно не названо."""
        ring = self.ring('+100 к уклонению', '20% увеличение уклонения', '+50 к меткости')
        row = lambda: next(r for r in self.app.view()['copy']['rows'] if r['slot'] == 'ring')      # noqa: E731

        def offs():
            self.told(ring)
            return [(o.get('id'), o.get('diff'), o.get('unit')) for o in row()['answer']['offs']]
        plain = offs()
        self.assertNotIn('evasion', [x[0] for x in plain])
        self.told(self.ring('+100 к уклонению', self.cat['lang']['ru']['stats']['keystone_iron_reflexes'][0]))
        self.assertEqual(row()['st']['turned'], ({}, {'evasion': 'armour'}))
        self.take('keystone_iron_reflexes')
        self.assertEqual([x for x in offs() if x not in plain], [('evasion', 20, '%')])
        self.assertEqual(row()['st']['turned'], ({'evasion': 'armour'},) * 2)


class WearTest(AppCase):
    """«Надеть» в окне F2: процент атрибута на предмете приходит и уходит вместе с ним."""

    def armour(self, need):
        """Нательный доспех, который требует need силы."""
        return item_text('Нательные доспехи', 'Редкий', 'Проба', ROBE[2], ilvl=72, req='Требуется: Уровень 1, %d Сила' % need)

    def told(self, text, slot):
        """Что окно говорит о предмете text в слоте slot: (ответ, строки)."""
        self.at = getattr(self, 'at', 300.0) + 1
        self.assertTrue(self.app.take_copy(text, ts=self.at))
        row = next(r for r in self.app.view()['copy']['rows'] if r['slot'] == slot)
        return row['wear']['state'], row['wear']['lines']

    def helmet(self, *lines, need=''):
        return item_text('Шлемы', 'Редкий', 'Проба', RAIN[2], mods=[PREFIX + ln for ln in lines], ilvl=72,
                         req='Требуется: Уровень 1' + (', %s Сила' % need if need else ''))

    def test_the_percent_goes_with_the_helmet(self):
        """7 силы класса и +93 с кольца, шлем «10% повышение силы» — 110, доспех требует 105. Шлем без этой строки — 100: доспех перестанет
        работать. Шлем «+5 к силе» — 105: хватит."""
        self.wear(self.ring('+93 к силе'))
        self.wear(self.helmet('10% повышение силы'), 'helmet')
        self.wear(self.armour(105), 'body')
        state, lines = self.told(self.helmet(), 'helmet')
        self.assertEqual(state, 'drop')
        self.assertIn('сила 105, останется 100', lines[0])
        self.assertEqual(self.told(self.helmet('+5 к силе'), 'helmet')[0], 'ok')

    def test_a_helmet_that_helps_itself(self):
        """Герою не хватает 5 силы до 105, а у шлема свои 10% — 110: «хватит только с её собственным бонусом +10»."""
        self.wear(self.ring('+93 к силе'))
        state, lines = self.told(self.helmet('10% повышение силы', need='105 (unmet)'), 'helmet')
        self.assertEqual((state, len(lines)), ('check', 1))
        self.assertIn('нужно 105 — хватит только с её собственным бонусом +10', lines[0])

    def test_the_percent_of_a_ring_grows_by_the_helmet(self):
        """Кольцо «10% повышение силы» и шлем «40% усиление бонусов от надетых колец»: 93 силы кольца — 130, 10% — 14%. Доспех требует
        150: (7 + 130) × 1,14 — 156. Без шлема — (7 + 93) × 1,1 — 110, доспех перестанет работать; со шлемом «20% усиление …» —
        (7 + 111) × 1,12 — 132."""
        self.wear(self.ring('+93 к силе', '10% повышение силы'))
        self.wear(self.helmet('40% усиление бонусов от надетых колец'), 'helmet')
        self.wear(self.armour(150), 'body')
        strength = lambda: next(a['value'] for a in self.app.view()['heroAttrs']['attrs'] if a['id'] == 'str')      # noqa: E731
        self.assertEqual(strength(), 156)
        for line, left in ((None, 110), ('20% усиление бонусов от надетых колец', 132)):
            state, lines = self.told(self.helmet(*[line] if line else []), 'helmet')
            self.assertEqual(state, 'drop')
            self.assertIn('сила 150, останется %d' % left, lines[0])


class TurnedListTest(AppCase):
    """Этап просит только уклонение и энергощит, а герой их превращает: просьба — о том, чем они стали."""
    stages = [dict(tc.STAGES[0], stats=['life', 'es', 'evasion'])]

    def test_the_stage_asks_for_the_new_stat(self):
        """До узла «Converts all Evasion Rating to Armour» кольцо «+100 к уклонению» — 100 уклонения, с ним — 100 брони, и броня в списке
        на месте уклонения; с «Convert 100% of maximum Energy Shield to maximum Mana» на месте энергощита — мана."""
        ids = lambda: [x['id'] for x in self.desk().at['stats']]      # noqa: E731
        was = ids()
        self.assertEqual(set(was), {'life', 'es', 'evasion'})
        said = lambda **new: [new.get(x, x) for x in was]      # noqa: E731
        ring = self.ring('+100 к уклонению')
        self.assertEqual(WindowTest.told(self, ring), {'evasion': 100})
        self.take('keystone_iron_reflexes')
        self.assertEqual(ids(), said(evasion='armour'))
        self.assertEqual(WindowTest.told(self, ring), {'armour': 100})
        self.take('keystone_eldritch_battery')
        self.assertEqual(ids(), said(evasion='armour', es='mana'))
        self.assertEqual(WindowTest.told(self, self.ring('+40 к максимуму энергетического щита')), {'mana': 40})

class SwapTest(ti.HeroCase):
    """Совет по ресурсу и урон героя: предмет, что меняет сам удар, и узлы щита."""
    slots = ti.SLOTS + [{'id': 'offhand', 'name': 'Вторая рука', 'classes': ['Targe', 'Buckler'], 'gear': 'Targe'},
                        {'id': 'helmet', 'name': 'Шлем', 'classes': ['Helmet'], 'gear': 'Helmet'}]
    SHIELD = ['shield1', 'shield2', 'shield27']
    log_text = ti.LOG + ''.join('2026/12/20 21:12:%02d 1 a [INFO Client 1] Successfully allocated passive skill id: %s, name: Проба\n' % x
                                for x in enumerate(SHIELD))

    def test_damage_with_a_shield_in_hand(self):
        """Узлы «10% increased Attack Damage while holding a Shield» (два) и «3% increased Attack Speed while holding a Shield»: со щитом
        урон героя в 1,2 × 1,03 раза больше, чем без него."""
        self.wear(self.dagger())
        self.wear(item_text('Тарджеты', 'Редкий', 'Проба', 'Серповидный тарджет', props=['Броня: 40', 'Уклонение: 30'], ilvl=30), 'offhand')
        h = self.hero()[0]
        bare = h.damage({h.keys['offhand']: None})
        self.assertTrue(bare > 0)
        self.assertAlmostEqual(h.damage0 / bare, 1.2 * 1.03, places=6)

    def test_an_item_changes_the_blow(self):
        """«10% получаемого урона обходит энергетический щит» шлема: итоги героя с ним несут и эту черту, без него — нет."""
        self.wear(self.dagger())
        h = self.hero()[0]
        helmet = itemcopy.identify(self.cat, itemcopy.parse(item_text(
            *ATZIRI[:1], 'Уникальный', *ATZIRI[1:], mods=[UNI + '10% получаемого урона обходит энергетический щит'], ilvl=30)))
        with_it = h.totals(h.keys['helmet'], helmet)
        self.assertEqual([t.get('traits') for t in (h.now, with_it)], [None, {'bypass': 10}])
        self.assertEqual([bossdanger.hero_of(t, h.caps).get('bypass') for t in (h.now, with_it)], [None, 0.1])

    def test_the_blows_of_a_hero_who_takes_more(self):
        """Шлем «10% увеличение получаемого урона»: удары боссов впереди и обычного монстра в 1,1 раза сильнее — и у предмета, о котором
        спросили, и у надетого. Защита с ним — хуже, без него — лучше: числа героя у шлемов одни, разница в этой строке. Удара, что с
        ней убивает и при пределе сопротивлений, среди мерок защиты нет."""
        self.wear(self.dagger())
        made = lambda *lines: item_text('Шлемы', 'Редкий', 'Проба', RAIN[2], mods=[PREFIX + ln for ln in lines], ilvl=33)     # noqa: E731
        found = lambda *lines: itemcopy.identify(self.cat, itemcopy.parse(made(*lines)))      # noqa: E731
        more = '10% увеличение получаемого урона'
        self.wear(made(), 'helmet')
        h = self.hero()[0]
        ahead = [(k, lv, k) for k, b in sorted(h.bosses.bosses.items()) for lv in b['levels'] if 33 <= lv <= 38]
        h = self.hero(ahead)[0]
        key = h.keys['helmet']
        was, new = h.danger(h.now), h.danger(h.totals(key, found(more)))
        self.assertGreater(len(h.strikes), 5)
        self.assertEqual([round(b / a, 6) for a, b in zip(was, new)], [1.1, 1.1])
        self.assertLess(h.effect('helmet', key, found(more))['defence'], 0.95)
        self.wear(made(more), 'helmet')
        h = self.hero(ahead)[0]
        plain = invest.Totals({k: v for k, v in h.now.items() if k != 'traits'}, h.caps)
        self.assertEqual([round(b / a, 6) for a, b in zip(h.danger(plain), h.danger(h.now))], [1.1, 1.1])
        self.assertGreater(h.effect('helmet', key, found())['defence'], 1.05)
        full = bossdanger.hero_of(h.now, h.caps)
        full = dict(full, res=dict(full['cap']))
        worst = max(bossdanger.heaviest(h.bosses, pieces, full) for rows in h.strikes.values() for pieces in rows)
        self.assertLess(worst, full['pool'])


class StrengthTest(ti.HeroCase):
    """Совет по ресурсу: сила нового предмета — здоровьем героя по его узлам."""
    slots = ti.SLOTS + [{'id': 'gloves', 'name': 'Перчатки', 'classes': ['Gloves'], 'gear': 'Gloves'}]

    @classmethod
    def setUpClass(cls):
        PoolCase.setUpClass.__func__(cls)

    def test_life_of_the_new_strength(self):
        """Кольцо «+20 к силе»: 40 здоровья, с узлом «Inherent Life granted by Strength is halved» — 20. Перчатки «Древохваты» («Кровь
        гиганта» и «+20 к силе») герою без узла: 7 силы класса давали 14 здоровья, 27 дают 27 — на 13 больше. Шлем «10% повышение силы»
        при 107 силы — 118."""
        def made(what, *lines):
            text = item_text(what[0], 'Уникальный', what[1], what[2], mods=[UNI + ln for ln in lines], ilvl=33)
            return itemcopy.identify(self.cat, itemcopy.parse(text))
        self.wear(self.dagger())
        ring, sun = made(RING, '+20 к силе'), made(SUN, '10(5-15)% повышение силы')
        h = self.hero()[0]
        self.assertEqual([h.totals(h.keys['ring'], ring)[s] - h.now[s] for s in ('str', 'life')], [20, 40])
        gloves = h.totals(h.keys['gloves'], made(FINGERS, 'Кровь гиганта', '+20 к силе'))
        self.assertEqual([gloves[s] - h.now[s] for s in ('str', 'life')], [20, 13])
        with self.log.open('a', encoding='utf-8') as f:
            f.write(AppCase.take_line % (30, 0, PoolCase.node(self, 'keystone_giants_blood')))
        with self.app.cond:
            self.app.poll_log()
            self.app._bump()
        h = self.hero()[0]
        self.assertEqual([h.totals(h.keys['ring'], ring)[s] - h.now[s] for s in ('str', 'life')], [20, 20])
        self.wear(item_text('Кольца', 'Редкий', 'Проба', RING[2], mods=[PREFIX + '+100 к силе'], ilvl=33), 'ring')
        h = self.hero()[0]
        self.assertEqual((h.now['str'], h.totals(h.keys['helmet'], sun)['str']), (107, 118))


class GroundTest(PoolCase):
    """Горящая земля путевого камня — тем же счётом, что урон во времени у боссов."""

    def test_burning_ground_past_the_shield(self):
        """300 урона огнём в секунду при 0% сопротивления: 500 здоровья и 5000 щита держатся 18,3 секунды, с 10% мимо щита — 16,7
        (здоровье кончается раньше щита)."""
        stone = {'mods': [{'fam': waystone.BURNING, 'value': 3000}]}
        got = []
        for nodes in ((), (self.past_shield(10),)):
            hero = bossdanger.hero_of({'life': 500, 'es': 5000, 'traits': heromodel.traits(self.cat, self.hero(*nodes))}, {})
            got.append(round(waystone.burning(stone, hero, self.cat)['sec'], 1))
        self.assertEqual(got, [18.3, 16.7])


if __name__ == '__main__':
    unittest.main()
