# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""«Ищем» на месте (planner/seek.py): раздел файла билда, периоды мест, мера вещи и слово окна по ней.
Запуск: python -X utf8 -m unittest planner.test_seek"""
import copy
import json
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buildplan  # noqa: E402
import core  # noqa: E402
import flaskplaces  # noqa: E402
import gamedata  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402
import itemstats  # noqa: E402
import jewels  # noqa: E402
import places  # noqa: E402
import planguard  # noqa: E402
import planlib  # noqa: E402
import craftdesk  # noqa: E402
import seek  # noqa: E402
import test_craftdesk as tc  # noqa: E402
from test_craftdesk import item_text, mod_text, words  # noqa: E402

STEPS = [{'id': 'start', 'zone': 'G1_1', 'name': 'Берег'}, {'id': 'mid', 'zone': 'G2_1', 'name': 'Середина'}, {'id': 'maps', 'zone': 'G_Endgame_Town', 'name': 'Карты'}]
FIRE, COLD, BOLT = 'res_fire', 'res_cold', 'res_lightning'
SEEK = [{'slot': 'helmet', 'stats': ['minion_level']}, {'slot': 'boots', 'from': 'mid', 'stats': [FIRE, COLD, BOLT]},
        {'slot': 'jewels', 'stats': ['es']}, {'slot': 'jewels', 'from': 'maps', 'stats': []}, {'slot': 'hero', 'from': 'mid', 'stats': ['life']}]


def raw_plan(rows=SEEK):
    return {'title': 'Учебный', 'steps': STEPS, 'seek': copy.deepcopy(rows), 'stages': [{'id': 'all', 'name': 'Всё', 'stats': {'order': [], 'sum': ['life'], 'tie': []}, 'attrs': []}],
            'goals': [{'id': 'hat', 'title': 'любой', 'any': True, 'slot': 'helmet', 'use': 'maps'}]}


class FormatTest(unittest.TestCase):
    def setUp(self):
        self.cat = tc.current()
        if self.cat is None:
            self.skipTest('нет каталога данных игры')

    def test_what_the_program_reads(self):
        """Свойство в записи — один раз, вторая запись о том же месте с того же шага не в счёт; чужое по виду программа не читает."""
        got = seek.rows({'seek': [{'slot': 'belt', 'stats': [FIRE, FIRE, 5, COLD]}, {'slot': 'belt', 'stats': ['life']}, {'slot': 'belt', 'from': 'mid', 'stats': ['life']},
                                  {'slot': 7, 'stats': []}, {'slot': 'boots', 'stats': 'life'}, 'x']})
        self.assertEqual(got, [{'slot': 'belt', 'stats': [FIRE, COLD]}, {'slot': 'belt', 'from': 'mid', 'stats': ['life']}])
        self.assertEqual([seek.rows(x) for x in (None, {}, {'seek': {'belt': []}})], [[]] * 3)

    def test_a_place_takes_it_into_its_periods(self):
        """Период места несёт своё «Ищем»; заводит период и одна такая запись, без предметов: классы у него — прежнего. Шаг, которого нет, периода не заводит."""
        wear = {s['id']: s['wear'] for s in places.apply(self.cat, raw_plan(SEEK + [{'slot': 'belt', 'from': 'gone', 'stats': ['life']}]))['slots']}
        self.assertEqual([(p.get('from'), p.get('seek')) for p in wear['helmet']], [(None, ['minion_level']), ('maps', None)])
        self.assertEqual([(p.get('from'), p['classes'], p.get('seek')) for p in wear['boots']], [(None, ['Boots'], None), ('mid', ['Boots'], [FIRE, COLD, BOLT])])
        self.assertEqual([p.get('seek') for p in wear['belt'] + wear['gloves']], [None, None])

    def test_the_step_knows_what_is_sought(self):
        """На шаге — слово того периода места, что в ходу; у самоцветов и героя — последнее. Нет своего у места — слово о билде целиком. Пустой план
        поля не заводит."""
        plan, found = core.norm_plan(raw_plan(), self.cat)
        self.assertEqual([str(x) for x in found if 'Ищем' in str(x)], [])
        at = [herostats.at_step(self.cat, plan, pos) for pos in range(3)]
        self.assertEqual([x['seek'] for x in at], [{'helmet': ('minion_level',), 'jewels': ('es',)},
                                                   {'helmet': ('minion_level',), 'boots': (FIRE, COLD, BOLT), 'jewels': ('es',), 'hero': ('life',)},
                                                   {'boots': (FIRE, COLD, BOLT), 'hero': ('life',)}])
        self.assertEqual([seek.stats_of(at[2], s) for s in ('boots', 'helmet')], [((FIRE, COLD, BOLT), True), (('life',), False)])
        self.assertEqual(seek.stats_of(at[0], 'boots'), ((), False))
        for empty in ([], None):
            self.assertNotIn('seek', herostats.at_step(self.cat, core.norm_plan(dict(raw_plan(), seek=empty), self.cat)[0], 1))

    def test_a_strangers_plan(self):
        """Чужой план: запись — только тех полей и длины, что пишет программа; файл с «Ищем» прежняя программа не возьмёт (версия 10)."""
        build = {'goals': [], 'stages': [], 'seek': SEEK}
        self.assertEqual(planguard.problems({'steps': STEPS}, build), [])
        for bad in ({'slot': 'belt', 'stats': ['life'], 'note': 'x'}, {'slot': 'belt'}, {'slot': 'belt', 'stats': ['<b>']}, {'slot': 'belt', 'stats': ['s%d' % n for n in range(seek.MAX + 1)]}):
            self.assertEqual(len(planguard.problems({'steps': STEPS}, dict(build, seek=[bad]))), 1, bad)
        self.assertEqual([planlib.file_version(json.dumps(dict(build, seek=x))) for x in (SEEK, [])], [10, 1])
        self.assertGreaterEqual(planlib.NEWEST, 10)

    def test_the_editor_writes_it(self):
        """Со страницы раздел приходит целиком: место, шаг и свойство сверяются, пустые записи уходят (у самоцветов и героя «отсюда ищет программа» остаётся),
        порядок — мест и шагов. В файл встаёт одним разделом; пустого в нём нет; остальной файл — знак в знак."""
        plan, found = core.norm_plan(raw_plan(), self.cat)[0], []
        got = buildplan.check_seek(list(reversed(SEEK)) + [{'slot': 'belt', 'stats': []}], plan, self.cat, found)
        self.assertEqual((got, found), (SEEK, []))
        file = '{\n  "title": "Билд",\n  "tree": {},\n  "goals": []\n}\n'
        out = buildplan.render_sections(file, {'seek': got})
        self.assertEqual(json.loads(out), dict(json.loads(file), seek=SEEK))
        self.assertEqual((buildplan.render_sections(file, {'seek': []}), json.loads(buildplan.render_sections(out, {'seek': []}))['seek']), (file, []))
        for rows, said in (([{'slot': 'helmet', 'stats': ['no_such']}], '«Ищем», Шлем: свойства «no_such» нет в данных игры'),
                           ([{'slot': 'boots', 'from': 'gone', 'stats': ['life']}], '«Ищем», Сапоги: шага «gone» в маршруте нет'),
                           ([{'slot': 'hero', 'from': 'gone', 'stats': ['life']}], '«Ищем», Герой: шага «gone» в маршруте нет'),
                           ([{'slot': 'tail', 'stats': ['life']}], '«Ищем»: записано не так — обновите страницу'), ({}, '«Ищем»: записано не так — обновите страницу')):
            found = []
            buildplan.check_seek(rows, plan, self.cat, found)
            self.assertEqual([str(x) for x in found], [said])
        self.assertIn('«Ищем», Пояс: шага «gone» в маршруте нет', [str(x) for x in core.norm_plan(raw_plan([{'slot': 'belt', 'from': 'gone', 'stats': ['life']}]), self.cat)[1]])

    def test_a_game_property_is_one_id(self):
        """Свойство игры в «Ищем» — стат программы, как в списках этапа: план на него ссылается, а id любой его строки становится одним."""
        keys = next(ks for ks in gamedata.prop_groups(self.cat).values() if len(ks) > 1 and all(gamedata.prop_id(self.cat, k) for k in ks))
        ids = [gamedata.prop_id(self.cat, k) for k in keys]
        got = gamedata.same_stats(self.cat, {'seek': [{'slot': 'belt', 'stats': ids}]})['seek']
        self.assertEqual(got, [{'slot': 'belt', 'stats': [gamedata.main_id(self.cat, ids[0])]}])
        self.assertEqual(gamedata.stat_refs({'seek': got}), got[0]['stats'])


class MeasureTest(unittest.TestCase):
    """Мера знает всё, что на месте бывает: свойство, которое автор может выбрать, окно без ответа не оставит."""

    def setUp(self):
        self.cat = tc.current()
        if self.cat is None:
            self.skipTest('нет каталога данных игры')

    def top(self, sid, slot, *specs, **more):
        return seek.best(self.cat, dict({'slots': [{'id': slot, 'gear': specs[0], 'specs': list(specs)}]}, **more), slot, sid)

    def test_a_base_of_another_kind(self):
        """«Защита» этапа — уклонение, а на сапогах ищут энергощит: нужны другие сапоги, и мера у них та же, что без «Защиты»."""
        got = [self.top('es', 'boots', spec) for spec in ('Boots', 'Boots dex_armour', 'Boots str_armour')]
        self.assertTrue(got[0])
        self.assertEqual(got, [got[0]] * 3)

    def test_what_the_base_itself_carries(self):
        """Дух — свойство самого скипетра, строки дают ему проценты; на луке духа не бывает."""
        self.assertGreater(self.top('spirit', 'weapon', 'Wand', 'Sceptre'), 0)
        self.assertIsNone(self.top('spirit', 'weapon', 'Bow'))

    def test_flasks(self):
        """У флакона мера есть и там, где строка меняет его собственное число."""
        for place in flaskplaces.FLASKS:
            for sid in flaskplaces.place_stats(self.cat, place):
                self.assertTrue(self.top(sid, place, flaskplaces.CLASS[place]), (place, sid))

    def test_every_property_of_a_jewel(self):
        carry = jewels.carry(self.cat)
        self.assertTrue(carry)
        at = {'slots': [], 'jewels': dict(jewels.slot(self.cat, 'ru'))}
        self.assertEqual([sid for sid in carry if not seek.best(self.cat, at, jewels.ID, sid)], [])

    def test_a_line_that_is_not_a_plain_number(self):
        """Самоцвет даёт сопротивлению «+1% к максимуму», а энергощиту — «увеличение»: мера и слова их видят. «От щита в руках» — нет: героя мера не знает."""
        at = {'slots': [], 'jewels': dict(jewels.slot(self.cat, 'ru')), 'seek': {jewels.ID: (FIRE, 'es')}}
        line = lambda sid, layer, v: {'stats': {}, 'layered': [{'stat': sid, 'layer': layer, 'v': v, 'cls': 'Focus' if layer == 'from' else None, 'src': 'affix'}]}      # noqa: E731
        measure = seek.units(self.cat, at, jewels.ID, [])
        self.assertEqual([seek.sought(line(*x), measure) for x in ((FIRE, 'capUp', 1), ('es', 'inc', 9), ('es', 'from', 48), ('life', 'inc', 9))], [1.0, 0.5, 0.0, 0.0])
        ln = herostats.seek_line(self.cat, at, jewels.ID, [], line('es', 'from', 48), line(FIRE, 'capUp', 1), herostats._names(self.cat, 'ru'))
        self.assertEqual(str(i18n.render(herostats.seek_said({'verdict': 'better', 'lines': [ln]}), 'ru')), 'на самоцветах ищем сопротивление огню: нет → 1%')

    def test_flasks_without_a_list(self):
        """План о флаконах молчит — их сравнивает обычный список: итог героя флаконов не видит. Свой список плана остаётся."""
        own = {'own': True, 'order': [{'id': 'flask_uses'}], 'sum': [], 'tie': []}
        none = {'own': False, 'order': [], 'sum': [{'id': 'life'}], 'tie': []}
        got = flaskplaces.with_usual(self.cat, {flaskplaces.LIFE: none, flaskplaces.MANA: own, 'belt': none})
        self.assertEqual((got[flaskplaces.MANA], got['belt']), (own, none))
        self.assertEqual({g: [x['id'] for x in got[flaskplaces.LIFE][g]] for g in ('order', 'sum', 'tie')},
                         {'order': ['flask_life'], 'sum': ['flask_per_min', 'flask_gain'], 'tie': []})
        plan = core.norm_plan(raw_plan(), self.cat)[0]
        self.assertTrue(all(herostats.at_step(self.cat, plan, 0)['lists'][s]['own'] for s in flaskplaces.FLASKS))


class WholeTest(unittest.TestCase):
    """«Герой»: главное у билда — урон или выживаемость целиком. Правило то же, что у свойств."""

    HIT, LIVE = herostats.DAMAGE, herostats.SURVIVAL

    def word(self, aim, life, dealt, lines=(), **more):
        """Слово (verdict, by) о вещи, с которой у героя на life% другая выживаемость и на dealt% — урон."""
        head = [{'id': seek.AIM, 'cls': 'floor', 'group': 'order', 'aim': (aim,), 'd': 0.0, 'delta': 0}] if aim else []
        got = herostats.hero_word(head + list(lines), math.log(1 + life / 100.0), math.log(1 + dealt / 100.0), 0.09, **more)
        return got['verdict'], got['by'], got

    def test_the_rows_are_those_of_the_window(self):
        self.assertEqual(set(seek.AIMS), {self.HIT, self.LIVE})

    def test_more_is_worn_less_is_not(self):
        """Больше главного — лучше, меньше — хуже, каким бы ни был расчёт; разница меньше двух процентов — решает расчёт."""
        ask = lambda *x: self.word(*x)[:2]      # noqa: E731
        self.assertEqual([ask(self.HIT, -40, 5), ask(self.HIT, 40, -5), ask(self.LIVE, -5, 40), ask(self.LIVE, 5, -40)],
                         [('better', seek.LINE), ('worse', seek.LINE), ('worse', seek.LINE), ('better', seek.LINE)])
        self.assertEqual([ask(self.HIT, 20, x) == ask(None, 20, x) for x in (1, -1, 2, -2)], [True, True, False, False])
        self.assertEqual(ask(None, 40, -5)[0], 'better')
        self.assertFalse(self.word(self.HIT, -40, 5)[2]['shown']['split'])         # автор уже решил: игрока не спрашивают

    def test_damage_that_is_not_counted(self):
        """Урон с такими вещами не посчитан — сравнивать его нечем, решает расчёт. Выживаемость посчитана."""
        self.assertEqual(self.word(self.HIT, 12, 0, blind=True)[:2], self.word(None, 12, 0, blind=True)[:2])
        self.assertEqual(self.word(self.LIVE, 12, 0, blind=True)[1], seek.LINE)

    def test_the_base_of_the_plan_is_first(self):
        base = {'id': 'base', 'cls': 'base', 'd': 1, 'delta': 1}
        self.assertEqual(self.word(self.HIT, 0, -30, [base])[:2], ('better', 'base'))

    def test_together_with_a_property(self):
        """Свойство билда и урон — одной мерой: 10% урона весят как лучшая строка."""
        line = lambda d: {'id': seek.LINE, 'cls': 'floor', 'd': d, 'delta': 1 if d > 0 else -1}      # noqa: E731
        got = [self.word(self.HIT, 0, dealt, [line(d)])[:2] for d, dealt in ((1.0, -5), (0.5, -9), (0.5, -5))]
        self.assertEqual(got[:2], [('better', seek.LINE), ('worse', seek.LINE)])
        self.assertEqual(got[2], self.word(None, 0, -5)[:2])           # поровну

    def test_the_craft_weighs_it_twice(self):
        """Крафту нужен порядок шагов: главное весит вдвое — из двух равных по расчёту он возьмёт тот, что даёт урон."""
        hit, live = (self.word(self.HIT, *x)[2]['raw'][2] for x in ((0, 10), (10, 0)))
        self.assertGreater(hit, live * 1.8)
        self.assertEqual(self.word(None, 0, 10)[2]['raw'][2], self.word(None, 10, 0)[2]['raw'][2])

    def test_a_place_with_its_own_word(self):
        """Место, где названо своё, строку «Герой» не слушает; названы обе половины — они поровну, как без слова. Свойства билда — отдельно."""
        at = {'seek': {'helmet': ('minion_level',), 'hero': (self.HIT, 'life')}}
        self.assertEqual([seek.aims(at, s) for s in ('helmet', 'boots')], [(), (self.HIT,)])
        self.assertEqual([seek.stats_of(at, s) for s in ('helmet', 'boots')], [(('minion_level',), True), (('life',), False)])
        self.assertEqual([seek.aims({'seek': x}, 'boots') for x in ({'hero': (self.HIT, self.LIVE)}, {'hero': ('life',)}, {}, None)], [()] * 4)

    def test_only_the_hero_may_say_it(self):
        cat = tc.current()
        if cat is None:
            self.skipTest('нет каталога данных игры')
        plan = core.norm_plan(raw_plan(), cat)[0]
        for slot, said in (('hero', []), ('helmet', ['«Ищем», Шлем: свойства «%s» нет в данных игры' % self.HIT])):
            found, rec = [], [{'slot': slot, 'stats': [self.HIT]}]
            self.assertEqual(buildplan.check_seek(rec, plan, cat, found), rec)
            self.assertEqual([str(x) for x in found], said)
            self.assertEqual([str(x) for x in core.norm_plan(raw_plan(rec), cat)[1] if 'Ищем' in str(x)], said)
            self.assertEqual(planguard.problems({'steps': STEPS}, {'goals': [], 'stages': [], 'seek': rec}), [])


class PriceTest(unittest.TestCase):
    """Терять искомое окно не предложит никогда, а за прибавку герой отдаст столько, сколько искомого вещь несёт: за всё сразу — и половину силы,
    за малую часть — почти ничего."""

    THREE, ONE = {s: (40, None) for s in ('res_fire', 'res_cold', 'res_lightning')}, {'minion_level': (2, None)}

    def word(self, new, old, measure, life, dealt=0, speed=0.0):
        """(слово, чем решено) о вещи, где искомого new, а на надетой old (долями лучшей строки); speed — разница скорости в её строках."""
        gap = new - old
        lines = [{'id': seek.LINE, 'cls': 'floor', 'group': 'order', 'd': gap, 'delta': 1 if gap > 0 else -1, 'price': seek.price(new, old, measure)}]
        if speed:
            lines.append({'id': 'speed', 'cls': 'floor', 'group': 'order', 'd': speed, 'delta': 1 if speed > 0 else -1})
        got = herostats.hero_word(lines, math.log(1 + life / 100.0), math.log(1 + dealt / 100.0), 0.09)
        return got['verdict'], got['by']

    def test_the_whole_of_it_is_worth_half_a_hero(self):
        """Примеры автора 30.12.2026: шлем без «+2 к приспешникам» — не нужен, хоть он и лучше на 12%; три сопротивления на поясе и сапогах — надеть."""
        for life in (36, 300):
            self.assertEqual(self.word(0, 1, self.ONE, life, -18), ('worse', seek.LINE))
        self.assertEqual(self.word(2.8, 0.85, self.THREE, 5, 0, -0.7), ('better', seek.LINE))
        self.assertEqual(self.word(2.8, 0, self.THREE, -30), ('better', seek.LINE))
        self.assertNotEqual(self.word(2.8, 0, self.THREE, -60)[1], seek.LINE)

    def test_a_weak_part_of_it_does_not_beat_a_strong_item(self):
        """Из трёх сопротивлений на сапогах одно, да и то «+8% к огню», а герой с ними слабее на 17% и не бегает — решает расчёт."""
        self.assertEqual(self.word(0.2, 0, self.THREE, -17)[0], 'worse')
        self.assertNotEqual(self.word(0.2, 0, self.THREE, -17)[1], seek.LINE)
        self.assertEqual(self.word(0.75, 0, self.THREE, -8, 0, -0.7), ('worse', 'speed'))
        # а когда с ними герой не слабее — вещь с искомым и лучше
        self.assertEqual(self.word(0.75, 0, self.THREE, 0), ('better', seek.LINE))

    def test_the_price_grows_with_the_share(self):
        """Одно и то же прибавленное сопротивление тем дороже, чем полнее набор; «меньше — лучше» меряется так же."""
        got = [seek.price(x + 0.9, x, self.THREE) for x in (0, 0.9, 1.8)]
        self.assertEqual(got, sorted(got))
        self.assertAlmostEqual(seek.price(3, 0, self.THREE), math.log(2))
        self.assertAlmostEqual(seek.price(1, 0, self.ONE), math.log(2))
        self.assertAlmostEqual(seek.price(-1, 0, self.ONE), seek.price(0, -1, self.ONE))
        self.assertAlmostEqual(seek.price(3, 0, dict(self.THREE, life=(100, None), es=(50, None))), math.log(2))     # больше трёх строк на вещи не бывает

    def test_a_word_without_a_price_is_as_it_was(self):
        line = {'id': seek.LINE, 'cls': 'floor', 'd': 0.3, 'delta': 1}
        self.assertEqual(herostats.hero_word([line], math.log(0.5), 0, 0.09)['by'], seek.LINE)


class WordTest(tc.NewDeskCase):
    """Окно F2 героя DeskCase: слово автора о месте — выше расчёта. На герое синяя тиара с «+1 к уровню приспешников»."""

    def seek(self, **rows):
        with self.app.cond:
            self.app.plan = dict(self.app.plan, seek=[{'slot': s, 'stats': list(stats)} for s, stats in rows.items()])
            self.app._bump()

    def helm(self, *mods, es=300):
        return item_text('Шлемы', 'Редкий', 'Проба', 'Тиара волшебника', props=['Энергетический щит: %d' % es], ilvl=80, mods=[mod_text(self.cat, m) for m in mods])

    def ask(self, text, slot='helmet'):
        """(вид ответа, причина, строка «Ищем») о находке."""
        self.assertTrue(self.app.take_copy(text, ts=300.0))
        row = next(r for r in self.app.view()['copy']['rows'] if r['slot'] == slot)
        ln = next((x for x in row['st']['lines'] if x['id'] == seek.LINE), None)
        return row['answer']['kind'], str(i18n.render(row['answer']['why'], 'ru')), ln

    def coat(self, *mods, es=600):
        return item_text('Нательные доспехи', 'Редкий', 'Проба', 'Ратное облачение', props=['Броня: 150', 'Энергетический щит: %d' % es], ilvl=80, mods=[mod_text(self.cat, m) for m in mods])

    STRONG = 'IncreasedLife9', 'FireResist8', 'ColdResist8', 'LightningResist8'
    WARM = 'IncreasedLife9', 'IncreasedSpirit4', 'FireResist8', 'LightningResist8'

    def test_less_of_it_is_not_needed(self):
        """Доспех сильнее надетого, а холода на нём нет: по расчёту — «НАДЕТЬ», со словом автора — нет, и причина называет цену. Уровень умений
        пишется со знаком, как в игре."""
        self.assertEqual(self.ask(self.coat(*self.WARM), 'body')[0], 'wear')
        self.seek(body=[COLD], helmet=['minion_level'])
        kind, why, ln = self.ask(self.coat(*self.WARM), 'body')
        self.assertEqual((kind, ln['now'], ln['new'], ln['delta'], ln['decides'], str(ln['sub'])), ('sell', 23, 0, -1, True, 'ищем на нательном доспехе'))
        # за ценой — что скажет крафт: дадут ли искомое сущность, сферы или белая база
        self.assertRegex(why, r'^на нательном доспехе ищем сопротивление холоду: 23% → нет · по расчёту лучше на \d+%( · .+)?$')
        self.assertRegex(self.ask(self.helm(*self.STRONG))[1], r'^на шлеме ищем уровень умений приспешников: \+1 → нет · по расчёту лучше на \d+%( · .+)?$')

    def test_more_of_it_is_worn(self):
        """Уровень выше — «НАДЕТЬ», хоть щита и меньше; поровну — решает расчёт, и строки «Ищем» нет."""
        self.seek(helmet=['minion_level'])
        kind, why, ln = self.ask(self.helm('GlobalMinionSpellSkillGemLevel2', es=20))
        self.assertEqual((kind, ln['delta'], why.startswith('на шлеме ищем уровень умений приспешников: +1 → +2')), ('wear', 1, True), why)
        self.assertIsNone(self.ask(self.helm('GlobalMinionSpellSkillGemLevel1', *self.STRONG[:3]))[2])

    def test_the_word_about_the_whole_build(self):
        """«Герой» — слово обо всех местах, где свойство бывает и о которых своего слова нет."""
        self.seek(hero=['minion_level'])
        kind, why, ln = self.ask(self.helm(*self.STRONG))
        self.assertEqual((kind, str(ln['sub']), why.startswith('в билде ищем уровень умений приспешников: +1 → нет')), ('sell', 'ищем в билде', True), why)
        self.seek(hero=['minion_level'], helmet=['es'])
        kind, why, ln = self.ask(self.helm(*self.STRONG))
        self.assertEqual((kind, str(ln['sub']), why.startswith('на шлеме ищем энергетический щит: 86 → 300')), ('wear', 'ищем на шлеме', True), why)

    def test_resistances_are_one_sum(self):
        """Три сопротивления — одной суммой, и предел героя её не режет; разные свойства — каждое своей строкой под общей."""
        self.seek(helmet=[FIRE, COLD, BOLT])
        kind, why, ln = self.ask(self.helm(*self.STRONG))
        self.assertEqual((kind, ln['unit'], ln['now'], str(ln['sub'])), ('wear', '%', 0, 'ищем на шлеме · огонь, холод, молния'))
        self.assertGreater(ln['new'], 100)
        self.assertRegex(why, r'^на шлеме ищем сопротивления: нет → 1\d\d%')
        self.seek(helmet=['minion_level', 'es', 'life'])
        kind, why, ln = self.ask(self.helm('GlobalMinionSpellSkillGemLevel2'))
        self.assertEqual((str(ln['short']), str(ln['sub'])), ('Ищем', 'на шлеме'))
        self.assertEqual((kind, [(p['id'], p['now'], p['new'], p['delta']) for p in ln['each']]), ('wear', [('minion_level', 1, 2, 1), ('es', 86, 300, 1)]))
        self.assertTrue(why.startswith('на шлеме ищем уровень умений приспешников: +1 → +2, энергетический щит: 86 → 300'), why)
        # изменилось одно — его строка, без общей
        ln = self.ask(self.helm('GlobalMinionSpellSkillGemLevel1', es=300))[2]
        self.assertEqual((ln.get('each'), str(ln['short']), ln['now'], ln['new'], str(ln['sub'])), (None, 'Энергетический щит', 86, 300, 'ищем на шлеме'))

    def test_the_craft_says_the_same_at_once(self):
        """Вещи, на которой меньше того, что ищут, крафт шагов не считает: то же слово и та же причина, что у окна, и ни одного задания счёту пути."""
        self.seek(helmet=['minion_level'])
        kind, why, _ln = self.ask(self.helm(*self.STRONG))
        with self.app.cond:
            d = self.app.desk_for('ru')
            row = next(r for r in self.app.view()['copy']['rows'] if r['slot'] == 'helmet')
            self.app.desk = self.app.copied
            table = self.app.craft_view('ru')['table']
        self.assertEqual((kind, row['craftLine']['hold'], str(i18n.render(row['craftLine']['why'], 'ru'))), ('sell', 'sell', why))
        self.assertEqual((table['found']['kind'], table.get('pending'), dict(d.path_due)), ('sell', None, {}))

    def test_a_game_line_takes_its_number(self):
        """Свойство, что игра пишет целой строкой, — словами игры, с числом на его месте; «нет» внутри строки не пишется."""
        line = 'Компаньоны наносят увеличенный на #% урон'
        said = lambda now, new: str(i18n.render(herostats.seek_said({'verdict': 'worse', 'lines': [{  # noqa: E731
            'id': seek.LINE, 'where': 'jewels', 'name': line, 'short': line, 'unit': '%', 'now': now, 'new': new, 'delta': -1, 'prop': 'companion_damage', 'sign': False}]}), 'ru'))
        self.assertEqual([said(*x) for x in ((13, 0), (0, 13), (13, 5))], ['на самоцветах ищем %s' % x for x in (
            'компаньоны наносят увеличенный на 13% урон → нет', 'нет → компаньоны наносят увеличенный на 13% урон', 'компаньоны наносят увеличенный на 13 → 5% урон')])

    def test_it_is_not_told_twice(self):
        """Свойство, о котором говорит строка «Ищем», второй строкой не показывается и «не в счёт» не зовётся; части выживаемости остаются."""
        self.seek(helmet=['mana', 'es'])
        self.assertTrue(self.app.take_copy(self.helm('IncreasedMana8'), ts=300.0))
        row = next(r for r in self.app.view()['copy']['rows'] if r['slot'] == 'helmet')
        ids = [ln['id'] for ln in row['st']['lines']]
        self.assertEqual((ids[0], ids.count('mana'), 'es' in ids), (seek.LINE, 0, True))
        self.assertNotIn('mana', [o.get('id') for o in row['answer']['offs']])

    def test_a_property_that_is_never_there_decides_nothing(self):
        """Свойства, которого на месте не бывает, мера не знает: решает расчёт."""
        self.seek(helmet=['spirit'], body=['minion_level'])
        with self.app.cond:
            self.app.view()
            at = self.app._copy_ctx['ru']['plan']
        self.assertEqual((seek.best(self.cat, at, 'helmet', 'spirit'), seek.best(self.cat, at, 'helmet', 'minion_level') > 0), (None, True))
        self.assertEqual([seek.units(self.cat, at, s, [], 80) for s in ('helmet', 'body')], [{}, {}])
        kind, _why, ln = self.ask(self.coat(*self.WARM), 'body')
        self.assertEqual((kind, ln), ('wear', None))

    def test_survival_of_the_whole_build(self):
        """«Герой: выживаемость» в окне: решает её обычная строка — с подписью и рамкой, второй такой нет; причина — с процентом. Место со своим
        словом её не слушает."""
        self.seek(hero=[herostats.SURVIVAL], helmet=['minion_level'])
        for mods, es, kind, side in ((self.STRONG, 600, 'wear', '[+]'), ((), 40, 'sell', '−')):
            self.assertTrue(self.app.take_copy(self.coat(*mods, es=es), ts=300.0))
            row = next(r for r in self.app.view()['copy']['rows'] if r['slot'] == 'body')
            a, lines = row['answer'], row['st']['lines']
            self.assertRegex(str(i18n.render(a['why'], 'ru')), r'^в билде ищем выживаемость героя: %s\d+%%' % side)
            self.assertEqual((a['kind'], a['dec'], craftdesk.by_seek(row['st'])), (kind, herostats.SURVIVAL, True))
            mine = [ln for ln in lines if ln['id'] == herostats.SURVIVAL]
            self.assertEqual((len(mine), mine[0]['decides'], mine[0]['minor'], str(mine[0]['sub']).startswith('ищем в билде')), (1, True, False, True))
            self.assertFalse({seek.AIM, seek.LINE} & {ln['id'] for ln in lines})
        self.assertEqual(self.ask(self.helm(*self.STRONG))[2]['seek'], ['minion_level'])

    def test_a_property_out_of_its_place(self):
        """Уровень приспешников на доспехе строкой не бывает, а на самой вещи есть (уникальная, осквернённая): мера — с шлема, и слово автора в силе."""
        self.seek(hero=['minion_level'])
        kind, why, ln = self.ask(self.coat('GlobalMinionSpellSkillGemLevel2', es=60), 'body')
        self.assertEqual((kind, ln['new'], ln['decides'], ln['d'] < 2), ('wear', 2, True, True))
        self.assertRegex(why, '^в билде ищем уровень .*: нет → [+]2 · ')

    def test_an_empty_list_is_not_silence(self):
        """Свой список места пуст — «на этом слоте ничего не ищем»; автор назвал, ради чего место существует, — ищем. Пользу строк даёт итог героя —
        ищем всегда: списка игроку негде поправить."""
        got = []
        for rows, priced in (({}, False), ({'hero': ['life']}, False), ({'helmet': ['minion_level']}, False), ({}, True)):
            self.seek(**rows)
            d = self.served()
            d.at = dict(d.at, lists=dict(d.at['lists'], helmet={'own': True, 'order': [], 'sum': [], 'tie': []}))
            d.core.want_of, d.core.priced = (lambda slot: []), priced
            got.append(d.nothing_sought('helmet'))
        self.assertEqual(got, [True, True, False, False])

    def test_a_plan_without_lists(self):
        """Списков у плана нет ни одного или у места свой пустой: отвечает итог героя, а не «ничего не ищем»."""
        none = {'order': [], 'sum': [], 'tie': []}
        for own in ({}, {'helmet': none, 'body': none}):
            with self.app.cond:
                self.app.plan = dict(self.app.plan, stages=[dict(st, stats=none, attrs=[], slotStats=own) for st in self.app.plan['stages']])
                self.app._bump()
            kind, why, _ln = self.ask(self.coat(*self.STRONG), 'body')
            self.assertEqual((kind, 'ничего не ищем' in why), ('wear', False))
            self.assertTrue(self.app.take_copy(self.helm(es=40), ts=300.0))
            row = next(r for r in self.app.view()['copy']['rows'] if r['slot'] == 'helmet')
            self.assertEqual((row['st']['verdict'], row['st']['empty'], 'ничего не ищем' in str(i18n.render(row['answer']['why'], 'ru'))), ('worse', False, False))

    def test_the_measure_is_a_plain_sum(self):
        """Мера вещи — сумма долей лучшей строки, без героя: избыток сопротивления в ней целиком."""
        self.assertTrue(self.app.take_copy(self.helm(*self.STRONG), ts=300.0))
        p = itemstats.bare(itemstats.passport(self.cat, self.app.copied))
        total = sum(p['stats'][s] for s in (FIRE, COLD, BOLT))
        self.assertAlmostEqual(seek.sought(p, {s: (40, None) for s in (FIRE, COLD, BOLT)}), total / 40.0)
        self.assertEqual((seek.sought(p, {}), seek.sought(p, {'minion_level': (2, None)})), (0.0, 0.0))

    def test_other_languages_say_it_too(self):
        self.seek(helmet=['minion_level'])
        self.assertTrue(self.app.take_copy(self.helm(*self.STRONG), ts=300.0))
        row = next(r for r in self.app.view('en')['copy']['rows'] if r['slot'] == 'helmet')
        self.assertRegex(words(i18n.render(row['answer']['why'], 'en')), r'^on the helmet we look for .*: \+1 → none · by the numbers \d+% better$')


if __name__ == '__main__':
    unittest.main()
