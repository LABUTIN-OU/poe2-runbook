# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Утерянный самоцвет, который меняет сами узлы вокруг гнезда или свой радиус (jewelradius), и крафт такого самоцвета: страница весов
глазами гнезда, древние жидкие эмоции, слово окна F2. Сколько даёт строка «… в радиусе также дают …» сама по себе — test_heropool.RadiusTest.

Правило усиления — Path of Building (CalcSetup.lua, buildModListForNode): строки самоцвета ложатся в список узла, а потом весь список
умножается: малый узел — на «увеличение эффекта малых пассивных умений» героя и самоцвета вместе, значимый — на число самоцвета; целое — вниз.

Запуск: python -m unittest planner.test_jewelradius"""
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import craftdesk  # noqa: E402
import craftplan  # noqa: E402
import geardmg  # noqa: E402
import heroinput  # noqa: E402
import heromodel  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import jewelradius  # noqa: E402
import pobcount  # noqa: E402
import server  # noqa: E402
import test_craftcore  # noqa: E402
import test_craftdesk  # noqa: E402
import test_geardmg as tg  # noqa: E402
import test_heropool as th  # noqa: E402
import test_pobcount  # noqa: E402

SMALL, NOTABLE = jewelradius.EFFECT['small'], jewelradius.EFFECT['notable']
CRIT, SHIELD = 'base_critical_strike_multiplier_+', 'maximum_energy_shield_+%'
ANCIENT, POTENT = 'AtlasDeliriumNotable16', 'AtlasDeliriumNotable17'        # «Я знаю твои детские страхи...» и «Тебе меня больше не напугать!»


class LostCase(th.PoolCase):
    """Утерянный самоцвет в гнезде, вокруг которого взяты названные узлы."""
    SOCKET = 'jewel_slot2008'       # семь малых узлов в радиусе 840
    PAIR = 'jewel_slot1981'         # два значимых
    jewel, ring = th.RadiusTest.jewel, th.RadiusTest.ring

    def about(self, socket, nodes, given=()):
        return jewelradius.around(self.tree, [socket] + list(nodes), given)[socket]

    def gives(self, item):
        """Что самоцвет в гнезде даёт герою — и паспортом (модель героя), и входом счёта урона: одно и то же."""
        return {k: v for k, v in heroinput.item_stats(self.cat, item)[0].items() if k not in itemstats.SEAT}


class SeatTest(LostCase):
    def test_what_it_grants_grows_with_its_own_effect(self):
        """«+21% усиление эффекта значимых…» и «7% к бонусу критического удара»: узел получает 8 (8,47), два — 16. «25% ослабление
        эффекта малых…» и «3% энергощита»: узел — 2 (2,25). Строка другого вида узлов не меняется."""
        two = self.ring(self.PAIR, 0, th.SMALL, 'notable')
        self.assertEqual(len(two), 2)
        crit = ('radius_notable:' + CRIT, 7)
        for lines, want in (((crit,), 14), ((crit, (NOTABLE, 21)), 16), ((crit, (SMALL, 21)), 14)):
            seat = jewelradius.seated(self.cat, self.jewel(*lines, base='Утерянный изумруд'), self.about(self.PAIR, two))
            self.assertEqual(self.gives(seat), {CRIT: want}, lines)
        near = self.about(self.SOCKET, self.ring(self.SOCKET, 0, th.SMALL, 'small')[:3])
        es = ('radius_small:' + SHIELD, 3)
        for lines, want in (((es,), 9), ((es, (SMALL, -25)), 6), ((es, (NOTABLE, 21)), 9)):
            seat = jewelradius.seated(self.cat, self.jewel(*lines), near)
            self.assertEqual(self.gives(seat), {SHIELD: want}, lines)
            self.assertEqual(itemstats.passport(self.cat, seat)['layered'][0]['v'], want, lines)

    def test_the_hero_strengthens_what_small_nodes_get(self):
        """Узел Восхождения «50% increased effect of Small Passive Skills» и «24% усиление эффекта малых…» на самоцвете складываются:
        3% энергощита узлу — 5 (3 × 1,74 = 5,22), без самоцвета усиления — 4. Значимым узлам герой ничего не прибавил."""
        node = self.node('small_passives_effect_+%')
        given = jewelradius.gifts(self.cat, self.values, [node])
        self.assertEqual(given, (0, {'small': 50}))
        near = self.about(self.SOCKET, self.ring(self.SOCKET, 0, th.SMALL, 'small')[:3], given)
        es = ('radius_small:' + SHIELD, 3)
        got = [self.gives(jewelradius.seated(self.cat, self.jewel(*lines), near)) for lines in ((es,), (es, (SMALL, 24)))]
        self.assertEqual(got, [{SHIELD: 12}, {SHIELD: 15}])
        two = self.about(self.PAIR, self.ring(self.PAIR, 0, th.SMALL, 'notable'), given)
        self.assertEqual(self.gives(jewelradius.seated(self.cat, self.jewel(('radius_notable:' + CRIT, 7), base='Утерянный изумруд'), two)), {CRIT: 14})

    def test_a_wider_radius_of_the_hero(self):
        """«Non-Unique Time-Lost Jewels have 40% increased radius» (узел Восхождения): радиусы — 1176, 1352,4 и 1528,8 единиц
        дерева (1400, 1610 и 1820 × 0,84), как у Path of Building; уникальному самоцвету — прежние."""
        given = jewelradius.gifts(self.cat, self.values, [self.node(jewelradius.WIDE)])
        self.assertEqual(given, (40, {}))
        item = self.jewel(('radius_small:cold_damage_+%', 2))
        sized = lambda word, **kw: jewelradius.reach(self.cat, dict(item, radius=word, **kw), given[0])         # noqa: E731
        self.assertEqual([sized(w) for w in ('small', 'medium', 'large')], [1176, 1352.4, 1528.8])
        self.assertEqual(sized('large', rarity='unique'), th.LARGE)
        far = self.ring(self.SOCKET, th.LARGE, 1176, 'small')
        self.assertTrue(far)
        got = [self.gives(jewelradius.seated(self.cat, item, self.about(self.SOCKET, far, g))) for g in ((), given)]
        self.assertEqual(got, [{}, {'cold_damage_+%': 2 * len(far)}])

    def test_a_line_about_the_radius_changes_the_count(self):
        """На самоцвет в гнезде легла строка «Улучшает радиус до большого» с «25% ослабление…» — узлов стало больше, а каждый получил
        меньше; ушла — всё прежнее. Самоцвет не в гнезде меняет только размер."""
        near = self.about(self.SOCKET, self.ring(self.SOCKET, 0, th.LARGE, 'small'))
        inner, every = (sum(1 for far, _k, _n in near if far <= top) for top in (th.SMALL, th.LARGE))
        self.assertLess(inner, every)
        item = jewelradius.seated(self.cat, self.jewel(('radius_small:' + SHIELD, 3), radius='Маленький'), near)
        page = craftplan.page_of(self.cat, craftplan.base_named(self.cat, 'Time-Lost Sapphire'))
        large = next(r for r in page['normal'] if r['id'] == 'JewelRadiusLargeSize')
        grown = craftdesk.with_rec(self.cat, item, large)
        self.assertEqual((grown['radius'], grown['around']['small'], grown['around']['effect']), ('large', every, {'small': -25}))
        self.assertEqual((self.gives(item), self.gives(grown)), ({SHIELD: 3 * inner}, {SHIELD: 2 * every}))
        back = craftdesk.without(self.cat, grown, len(grown['mods']) - 1)
        self.assertEqual((back['radius'], back['around'], self.gives(back)), ('small', item['around'], self.gives(item)))
        self.assertEqual((item['radius'], item['around']['small']), ('small', inner))         # прежний предмет не тронут
        loose = craftdesk.with_rec(self.cat, self.jewel(('radius_small:' + SHIELD, 3), radius='Маленький'), large)
        self.assertEqual((loose['radius'], 'around' in loose), ('large', False))


class CountTest(LostCase):
    def test_the_damage_count_knows_the_radius(self):
        """Счёт урона (Path of Building) узнаёт радиус из текста предмета: есть строка — её слово, нет — наименьший, как у счёта
        выживаемости (reach). Без радиуса самоцвет ничего не дал бы узлам: выживаемость росла бы, а урон — нет."""
        speech, line = pobcount.Speech(self.cat), ('radius_notable:' + CRIT, 7)
        self.assertEqual([speech.item(self.jewel(line, base='Утерянный изумруд', radius=r)).get('radius') for r in (None, 'Маленький', 'Большой')],
                         ['Small', 'Small', 'Large'])
        self.assertNotIn('radius', speech.item(self.jewel((SHIELD, 15), base='Сапфир')))


class TurnsTest(LostCase):
    """Другой самоцвет в том же гнезде меняет числа самих узлов: в счёт идёт разница с нынешними."""

    def turns(self, worn, nodes, socket=None):
        """Turns героя с узлами nodes и вставленными worn: {гнездо: самоцвет}."""
        near = jewelradius.around(self.tree, list(worn) + list(nodes) + ([socket] if socket else []))
        tree = lambda effects: heromodel.hero_values(self.cat, self.values, nodes, self.kinds, self.near, effects=effects)     # noqa: E731
        return near, jewelradius.Turns(self.cat, tree, [(it, s) for s, it in worn.items() if it], near)

    def test_the_nodes_follow_the_jewel(self):
        """Узел «20% …» под «25% усиление эффекта малых…» даёт 25. Самоцвет найден: +5 против нынешнего счёта и против пустого гнезда;
        он же вставлен: нынешний счёт его уже знает, против пустого гнезда — те же +5; на его месте обычный — убыль 5."""
        node, gid = next((n, self.values[n][0][0]) for n in self.ring(self.SOCKET, 0, th.SMALL, 'small') if [v for _g, v in self.values.get(n) or ()] == [20])
        strong = self.jewel((SMALL, 25))
        plain = self.jewel((SHIELD, 15), base='Сапфир')

        def moved(worn, item):
            near, turns = self.turns({self.SOCKET: worn}, [node], self.SOCKET)
            got = jewelradius.seated(self.cat, item, near[self.SOCKET], turns.at(self.SOCKET)).get('around') or {}
            return [dict(got.get(k) or ()).get(gid) for k in ('nodes', 'alone')]
        self.assertEqual([moved(None, strong), moved(strong, strong), moved(strong, plain), moved(None, plain)],
                         [[5, 5], [None, 5], [-5, None], [None, None]])
        near, turns = self.turns({self.SOCKET: strong}, [node])
        out = jewelradius.seated(self.cat, plain, near[self.SOCKET], turns.at(self.SOCKET))
        self.assertEqual(self.gives(out), {SHIELD: 15, gid: -5})        # обычный самоцвет несёт убыль сам
        kept = jewelradius.seated(self.cat, strong, near[self.SOCKET], turns.at(self.SOCKET))
        self.assertEqual(self.gives(jewelradius.alone(kept)), {gid: 5})

    def test_two_jewels_around_one_node(self):
        """Узел в радиусе двух гнёзд: их проценты складываются, а смена самоцвета в одном меняет только его долю."""
        at, sockets = self.tree['at'], sorted(s for s in self.tree['at'] if s.startswith('jewel_slot') and self.tree['near'].get(s))
        both = next(((a, b, n, rows) for a in sockets for b in sockets if a < b for n in self.ring(a, 0, th.LARGE, 'small')
                     if th.math.dist(at[b], at[n]) <= th.LARGE for rows in [[r for r in self.values.get(n) or () if abs(r[1]) >= 10]] if rows), None)
        if both is None:
            self.skipTest('на дереве этой версии радиусы гнёзд не пересекаются')
        a, b, node, rows = both
        gid, v = rows[0]
        up = self.jewel((SMALL, 20), radius='Большой')
        near, turns = self.turns({a: up, b: up}, [node])
        got = jewelradius.seated(self.cat, self.jewel((SHIELD, 15), base='Сапфир'), near[a], turns.at(a))
        self.assertEqual(dict(got['around']['nodes'])[gid], int(v * 1.2) - int(v * 1.4))


class PageTest(LostCase):
    """Страница весов глазами гнезда: строка узлов — свойством героя и числом всех узлов в радиусе."""

    def test_the_page_seen_from_a_socket(self):
        """«Малые пассивные умения в радиусе также дают: 2–3% увеличение энергощита»: у двух узлов — 4–6, с усилением на 50% — 6–8 (3 и 4
        узлу); строки о значимых без значимых узлов — как были. Страница одна на число узлов; у обычного самоцвета — та же самая."""
        page = craftplan.page_of(self.cat, craftplan.base_named(self.cat, 'Time-Lost Sapphire'))
        own = next(r for r in page['normal'] if r['st'][0][0] == 'radius_small:' + SHIELD)
        self.assertEqual(own['st'], [['radius_small:' + SHIELD, 2, 3]])
        n = page['normal'].index(own)
        for near, want in (({'small': 2}, (4, 6)), ({'small': 2, 'effect': {'small': 50}}, (6, 8))):
            view = craftplan.seat_page(self.cat, page, near)
            self.assertEqual(view['normal'][n]['st'], [[SHIELD, *want]])
            self.assertIs(view['normal'][n]['of'], own)
            self.assertIs(craftplan.seat_page(self.cat, page, dict(near)), view)
            still = [r for r in view['normal'] if r.get('rad') == 'notable']
            self.assertTrue(still)
            self.assertFalse([r for r in still if 'of' in r])
        plain = craftplan.page_of(self.cat, craftplan.base_named(self.cat, 'Sapphire'))
        self.assertIs(craftplan.seat_page(self.cat, plain, {'small': 2}), plain)
        self.assertIs(craftplan.seat_page(self.cat, page, None), page)

    def test_the_number_to_catch_is_the_one_on_the_jewel(self):
        """Крафт меряет строку всеми узлами разом, а ловить зовёт числом, какое игрок прочтёт на самоцвете."""
        cat = self.cat
        page = craftplan.page_of(cat, craftplan.base_named(cat, 'Time-Lost Sapphire'))
        own = next(r for r in page['normal'] if r['id'].startswith('JewelRadiusEnergyShield'))
        rec = next(r for r in craftplan.seat_page(cat, page, {'small': 4, 'notable': 0})['normal'] if r.get('of') is own)
        low, high = own['st'][0][1:]
        self.assertEqual(rec['st'], [['maximum_energy_shield_+%', low * 4, high * 4]])
        self.assertEqual(craftplan.as_on_item(rec)['st'], [['maximum_energy_shield_+%', low, high]])
        self.assertIs(craftplan.as_on_item(own), own)

    def test_every_line_of_the_page_is_read_back(self):
        """Каждая строка утерянных самоцветов, что бывает на них в игре, на всех языках клиента: написана словами игры — и узнана на
        скопированном самоцвете той же ступенью. «Улучшает радиус…» говорит размер словом, «ослабление» — своим словом без минуса."""
        itemcopy.use_catalog(self.cat)
        bases = [craftplan.base_named(self.cat, 'Time-Lost ' + x) for x in ('Ruby', 'Emerald', 'Sapphire', 'Diamond')]
        shown = lambda _n, lo, hi: '%g(%g-%g)' % (lo, lo, hi) if lo != hi else '%g' % lo      # noqa: E731
        for lang in self.cat['lang']:
            client, bad = th.Client(self.cat, lang), []
            for base in bases:
                page = craftplan.page_of(self.cat, base)
                for part, how in (('normal', None), ('desecrated', 'desecrated'), ('crafted', 'crafted')):
                    for rec in page[part] if lang == 'ru' else page[part][::7]:
                        head = client.say['prefix' if rec['side'] == 'P' else 'suffix'].replace('{0}', 'Zz')
                        rolls, rows = {x[0]: x[1:3] for x in rec['st']}, ['{ %s }' % (client.say[how].replace('{0}', head) if how else head)]
                        for key in rec['lines']:
                            rows += itemstats.write_line(self.cat, key, [rolls.get(x) for x in key.split()], lang, own=True, say=shown)[0].split('\n')
                        item = itemcopy.identify(self.cat, itemcopy.parse(client.text(base, 'rare', None, [rows])))
                        got = craftplan.copied_item(self.cat, item)['mods'][0]
                        if (got['id'], got['side']) != (rec['id'], rec['side']):
                            bad.append((base['name'], part, rec['id'], got, rows))
            self.assertEqual(bad, [], lang)

    def test_the_size_a_line_gives(self):
        """Строка о радиусе: «Улучшает радиус до …», и «25% ослабление эффекта малых пассивных умений в радиусе» — словами
        игры, а не «-25% усиление»."""
        page = craftplan.page_of(self.cat, craftplan.base_named(self.cat, 'Time-Lost Ruby'))
        item = self.jewel(('radius_small:cold_damage_+%', 2), radius='Маленький')
        for rid, size, word in (('JewelRadiusMediumSize', 'medium', 'Улучшает радиус до среднего'), ('JewelRadiusLargeSize', 'large', 'Улучшает радиус до большого')):
            new = craftdesk.with_rec(self.cat, item, next(r for r in page['normal'] if r['id'] == rid))
            self.assertEqual(new['radius'], size)
            self.assertIn(word, new['mods'][-1]['lines'][0])
        self.assertIn('25% ослабление эффекта малых пассивных умений в радиусе', ' '.join(new['mods'][-1]['lines']))


class CountedTest(test_pobcount.RealCase):
    """Герой, чей урон меряет Path of Building: взято гнездо и значимый узел рядом."""
    SOCKET, NEAR = 'jewel_slot1981', ('all_attributes6',)
    log_text = tg.ti.LOG + ''.join('2026/12/20 21:11:30 1 a [INFO Client 1] Successfully allocated passive skill id: %s, name: Проба\n' % n for n in (SOCKET,) + NEAR)

    def test_the_quick_look_checks_itself_by_the_jewel_in_its_socket(self):
        """«Крафт» меряет вещь таблицей цен и сверяет её со счётом по настоящей. Утерянный самоцвет настоящий только в гнезде: счёт даёт
        узлам вокруг своё и без подсказки, а таблица — нет, и сверенная по нему без гнезда берёт малую прибавку дважды: окно говорило
        «ПРОДАТЬ», а причина — «лучше на 1%»."""
        page = craftplan.page_of(self.cat, craftplan.base_named(self.cat, 'Time-Lost Emerald'))
        lines = [test_craftdesk.mod_text(self.cat, r['id']) for r in page['normal'] if r['id'] == 'JewelRadiusAttackSpeed']
        text = th.item_text('Самоцветы', 'Редкий', 'Проба', 'Утерянный изумруд', mods=lines, ilvl=80)
        self.assertTrue(self.app.take_copy(text, ts=300.0))
        m, key = self.meter(), 'jewels/' + self.SOCKET
        here = self.app.seated(key, self.app.copied)
        exact, quick, empty = m.dps(key, here), m.dps(key, dict(here), quick=True), m.dps(key, None)
        self.assertEqual(here['around']['notable'], 1)
        self.assertTrue(1 < exact / empty < 1 + geardmg.CLOSE, exact / empty)       # больше CLOSE — таблице и так не верят
        self.assertAlmostEqual(quick / exact, 1.0, places=9)


class StepTest(test_craftcore.CoreCase, test_craftdesk.NewDeskCase):
    """Крафт самоцвета: какие эмоции герою падают и что они снимают."""
    slots = test_craftcore.JewelTest.slots
    stages = test_craftcore.JewelTest.stages

    def jewel_of(self, *mods, **kw):
        return self.item(test_craftcore.jewel([test_craftdesk.mod_text(self.cat, x) for x in mods], **kw))

    def test_emotions_that_need_a_node_of_the_atlas(self):
        """Древние жидкие эмоции падают с узлом атласа «Я знаю твои детские страхи...», густые — с узлом «Тебе меня больше не напугать!», древняя
        густая — с обоими. Обычная — без узлов. Атлас неизвестен — узлов не спрашивают."""
        d = self.core().d
        names = ('Diluted Liquid Ire', 'Ancient Diluted Liquid Ire', 'Potent Liquid Ferocity', 'Ancient Potent Liquid Ferocity')
        got = {}
        for have in ((), (ANCIENT,), (POTENT,), (ANCIENT, POTENT), None):
            d.atlas = have if have is None else set(have)
            got[have] = [d.falls(n) for n in names]
        self.assertEqual(got, {(): [True, False, False, False], (ANCIENT,): [True, True, False, False], (POTENT,): [True, False, True, False],
                               (ANCIENT, POTENT): [True] * 4, None: [True] * 4})

    def test_the_words_of_a_caught_line(self):
        """«Поймать …» у самоцвета в гнезде — числом его строки: и одним статом, и среди нескольких."""
        cat = self.app.catalog
        desk = self.core().d
        page = craftplan.page_of(cat, craftplan.base_named(cat, 'Time-Lost Diamond'))
        rec = next(r for r in craftplan.seat_page(cat, page, {'small': 0, 'notable': 3})['normal'] if r['id'] == 'JewelRadiusMovementSpeed')
        self.assertEqual((rec['st'], rec['of']['st'][0][1:]), ([['base_movement_velocity_+%', 3, 3]], [1, 1]))
        self.assertEqual((desk.low_of([(rec, {})], 'speed'), desk.stat_low(rec, 'speed')), ('1%', (1, True)))
        self.assertEqual(str(craftplan._aim(desk.game, {'mod': rec, 'stat': 'speed'})), 'скорость передвижения 1%')

    def test_a_line_that_only_raises_a_limit(self):
        """«+1% к максимальному сопротивлению молнии» поднимает предел, а самого сопротивления не даёт: зовётся строка собой, а не
        «сопротивление молнии от 1%», и в плане, где такого стата нет. Строку самого сопротивления зовут статом."""
        cat = self.app.catalog
        desk = self.core().d
        page = craftplan.page_of(cat, craftplan.base_named(cat, 'Emerald'))
        limit, plain = next(r for r in page['normal'] if r['id'] == 'JewelMaximumLightningResistance'), {'st': [['base_lightning_damage_resistance_%', 5, 10]]}
        with mock.patch.object(desk, 'game', craftplan.Game(geardmg.Meter.words(cat), 'ru')), mock.patch.object(desk, '_owner', None, create=True):
            self.assertNotIn('base_maximum_lightning_damage_resistance', desk.table)
            self.assertEqual([desk.worded('res_lightning', r) for r in (limit, plain)], ['base_maximum_lightning_damage_resistance', 'res_lightning'])
            self.assertEqual(desk.stat_low(limit, desk.worded('res_lightning', limit)), (1, True))
            self.assertEqual(str(desk.game.stat_name(desk.worded('res_lightning', limit))), '#% к максимальному сопротивлению молнии')

    def test_a_base_nobody_finds_plain(self):
        """Чистый самоцвет — планка найденному, когда такой падает обычным предметом: алмаз и утерянные — нет. Планки нет — самоцвет, что
        даёт хоть что-то, стоит работы; причина у прочих — «прибавка мала», а не «хуже надетого» и не «белая база»."""
        core = self.core()
        desk = core.d
        found = lambda base: self.item(test_craftdesk.item_text('Самоцветы', 'Редкий', 'Проба', base, ilvl=76,        # noqa: E731
                                                                mods=[test_craftdesk.mod_text(self.cat, 'JewelCastSpeed')]))
        said = lambda base, bar: str(desk.reason('jewel', 'jewel/', found(base), {'losses': [], 'bar': bar}))        # noqa: E731
        self.assertEqual([desk.comes_plain(found(base)) for base in ('Сапфир', 'Алмаз', 'Утерянный сапфир')], [True, False, False])
        self.assertEqual((said('Сапфир', 'clean'), said('Алмаз', 'none')), ('проще взять белую базу: Сапфир (Sapphire), наверняка', 'прибавка мала'))

    def test_the_sure_emotion_that_raises_the_hero_most(self):
        """Верных эмоций две: по списку этапа первая — энергощит, а итог героя выше с уроном. Найденному самоцвету, которого меряет итог, названа
        вторая, вставленному — первая; та, с которой он у вставленного не выигрывает, — последней."""
        core = self.counted()
        item = self.jewel_of('JewelSpellDamage', 'JewelCurseArea', 'JewelCastSpeed', 'JewelMinionResistances')
        names = 'Diluted Liquid Guilt', 'Diluted Liquid Ire'
        steps = [{'act': 'emotion', 'sure': True, 'tool': [n]} for n in names]
        es = lambda x: 'maximum_energy_shield_+%' in heroinput.item_stats(self.cat, x)[0]       # noqa: E731

        def chosen(counted, raised, won=lambda x: True):
            core._goes.clear()
            with mock.patch.object(core, '_emotion_steps', lambda *_a, **_k: steps), mock.patch.object(core.d, 'counted', counted), \
                    mock.patch.object(core, 'worn_of', lambda _key: item), mock.patch.object(core, 'won', lambda _s, _k, new, _ref: won(new)), \
                    mock.patch.object(core, 'raised', lambda _s, _k, new, _ref: raised(new) if counted else 0):
                return core.sure_emotion('jewel', 'jewel/', item)['step']['tool'][0]
        shield = next(o[3] for o in core.emotion_outcomes(item, *core.parts(item)[1:], core.emotions_of(*core.parts(item)[1:])[names[1]]))
        self.assertTrue(es(shield))
        self.assertEqual(chosen(False, None), names[1])
        self.assertEqual(chosen(True, lambda x: 3 if es(x) else 7), names[0])
        self.assertEqual(chosen(True, lambda x: 7 if es(x) else 3), names[1])
        self.assertEqual(chosen(True, lambda x: 3 if es(x) else 7, won=es), names[1])

    def test_the_best_of_the_sockets(self):
        """Слово о найденном утерянном самоцвете — лучшего из гнёзд: «оставить» под эмоцию сильнее «попробовать», а то — «почти так же»; большой
        итог после эмоции — малого, большой шанс — малого; равные — у того гнезда, где самоцвет сильнее сейчас; везде «продать» — гнезда нет."""
        item = self.jewel_of('JewelSpellDamage')
        rows = [{'row': 'jewel:%d' % n, 'slot': 'jewels', 'key': 'jewels/%d' % n} for n in range(3)]
        here = {r['row']: item for r in rows}

        def best(*words):
            says = dict(zip((r['key'] for r in rows), words))
            core = types.SimpleNamespace(raised=lambda _slot, _key, new, ref: new - ref, worn_of=lambda _key: 1)
            desk = types.SimpleNamespace(hold_word=lambda _slot, key, _item, **_kw: says[key], core=core)
            app = types.SimpleNamespace(_found_desk=lambda _desk, _row, _item: desk)
            got = server.App._best_seat(app, desk, rows, here)
            return got and got['key'][-1]
        sell, near = {'kind': 'sell'}, {'kind': 'keep', 'ripe': 84, 'got': {}}
        keep, tried = lambda n: {'kind': 'keep', 'got': {'after': n}}, lambda p: {'kind': 'try', 'p': p}
        for words, want in (((sell, sell, sell), None), ((sell, keep(6), tried(0.9)), '1'), ((sell, tried(0.3), tried(0.5)), '2'),
                            ((keep(6), keep(14), keep(14)), '1'), ((keep(6), keep(6), keep(None)), '0'), ((sell, tried(None), sell), '1'),
                            ((near, sell, keep(6)), '2'), ((near, tried(0.2), sell), '1'), ((sell, near, near), '1')):
            self.assertEqual(best(*words), want, words)

    def test_a_fractured_line_stays(self):
        """Расколотое свойство эмоция не снимает (подсказка игры «A Fractured Modifier is locked onto the item permanently»): на полной стороне уходит
        второе — наверняка."""
        core = self.core()
        item = self.jewel_of('JewelSpellDamage', 'JewelCurseArea', 'JewelCastSpeed', 'JewelMinionResistances')
        page, st = core.parts(item)[1:]
        lines = core.emotions_of(page, st)['Diluted Liquid Ire']
        self.assertEqual(len(core.emotion_outcomes(item, page, st, lines)), 2)
        n = next(i for i, m in enumerate(item['mods']) if m.get('gen') == 'prefix')
        item['mods'][n]['how'] = 'fractured'
        outs = core.emotion_outcomes(item, page, core.parts(item)[2], lines)
        self.assertEqual([p for p, *_ in outs], [1.0])
        self.assertEqual([m['lines'] for m in outs[0][3]['mods'] if m.get('how') == 'fractured'], [item['mods'][n]['lines']])


if __name__ == '__main__':
    unittest.main()
