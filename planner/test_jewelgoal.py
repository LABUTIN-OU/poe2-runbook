# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Цель плана «самоцвет»: какой самоцвет, по имени, носить в гнезде дерева (jewels.is_goal) — приём плана и редактора, что о самоцвете знает игра и
где его берут, чем его намазывают, проверка билда, состояние цели по вставленному, строка «Поиска экипировки» и слово окна F2 о самоцвете, который
план назвал.

Запуск: python -m unittest planner.test_jewelgoal"""
import copy
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bossdanger  # noqa: E402
import buildcheck  # noqa: E402
import buildplan  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import i18n  # noqa: E402
import itemtext  # noqa: E402
import jewels  # noqa: E402
import planlib  # noqa: E402
import test_affinity as ta  # noqa: E402
import test_buildplan as tb  # noqa: E402
import test_heropool as th  # noqa: E402

FIRST, SECOND = th.JewelAnswerTest.SOCKET, 'jewel_slot2007'
PALE, RUBY = "Pale Sovereign's Demand", 'Ruby'


def goal(gid, node, title, **kw):
    return dict({'id': gid, 'slot': jewels.ID, 'place': node, 'title': title}, **kw)


class PlanTest(tb.unittest.TestCase):
    """План и редактор: цель — имя самоцвета и гнездо дерева плана."""

    @classmethod
    def setUpClass(cls):
        cls.build, cls.plan, _old = tb.goals_state()
        cls.cat = gamedata.load(Path(__file__).resolve().parent.parent / 'catalog' / 'data')

    def test_the_plan_takes_a_name_and_a_socket(self):
        """Гнездо есть — цель принята; гнезда нет, узел — не гнездо или у цели число свойства — замечание, как о слоте, которого нет."""
        def said(**kw):
            raw = dict(copy.deepcopy(self.build), steps=tb.GOALS_ROUTE['steps'], goals=[goal('jewel', FIRST, 'Рубин (Ruby)', **kw)])
            return [str(x) for x in core.norm_plan(raw, self.cat)[1] if '«jewel»' in str(x)]
        self.assertEqual(said(), [])
        for bad in ({'place': None}, {'place': 'strength1'}, {'part': 'life', 'stat': 'life', 'min': 5}):
            self.assertEqual(len(said(**bad)), 1, bad)

    def test_the_editor_keeps_the_socket(self):
        """Со страницы цель приходит с гнездом дерева; узел, что не гнездо, и гнездо у предмета слота — замечания. Гнездо, которого дерево плана уже не берёт,
        записи не мешает: о нём скажет проверка билда."""
        plan = dict(self.plan, tree={'phases': [{'id': 'v', 'nodes': [{'id': FIRST, 'kind': 'socket'}]}]}, stages=[dict(self.plan['stages'][0], tree='v')])

        def check(g):
            out, problems = buildplan.check({'goals': [g]}, plan, self.cat, build=self.build, route=tb.GOALS_ROUTE)
            return [x for x in (out or {}).get('goals') or ()], [str(x) for x in problems]
        mine = goal('jewel', FIRST, 'Рубин (Ruby)', need='maps')
        for good in (mine, dict(mine, place=SECOND), dict(mine, emotion='Liquid Envy')):
            self.assertEqual(check(good), ([good], []))
        for bad in (dict(mine, emotion='Envy'), dict(mine, emotion=5), {'id': 'body', 'slot': 'body', 'emotion': 'Liquid Envy', 'title': 'Ржавая кираса (Rusted Cuirass)'}, dict(mine, place='strength1'), dict(mine, place=None), {'id': 'body', 'slot': 'body', 'place': FIRST, 'title': 'Ржавая кираса (Rusted Cuirass)'}):
            self.assertTrue(check(bad)[1], bad)


    def test_a_jewel_without_a_name_is_told_one_thing(self):
        """Новый самоцвет сохранили без названия: «нужно название» — и всё. Второй причиной шло имя поля кода: «поле «place» со страницы не правится»."""
        plan = dict(self.plan, tree={'phases': [{'id': 'v', 'nodes': [{'id': FIRST, 'kind': 'socket'}]}]}, stages=[dict(self.plan['stages'][0], tree='v')])
        nameless = dict(goal('jewel', FIRST, 'Рубин (Ruby)', need='maps'), title='')
        problems = buildplan.check({'goals': [nameless]}, plan, self.cat, build=self.build, route=tb.GOALS_ROUTE)[1]
        self.assertEqual(len(problems), 1, problems)
        self.assertIn('нужно название', str(problems[0]))

    def test_older_programs_are_told_to_update(self):
        """Файл плана с целью-самоцветом — версии 11: слота для неё прежняя программа не знает."""
        for goals, version in (([], 1), ([goal('jewel', FIRST, 'Рубин (Ruby)')], 11)):
            self.assertEqual(planlib.file_version(json.dumps(dict(self.build, goals=goals, stages=None, seek=None, slots=None)), ready=()), version)

    def test_where_every_jewel_comes_from(self):
        """У каждого уникального самоцвета игры назван босс или место, у утерянных — место, у алмазов — рецепт верстака; босс есть в данных боссов под тем же
        именем, место и босс есть в таблицах названий."""
        cat, names = self.cat, gamedata.names_pack(self.cat, 'ru')['names']
        uniques = [en for en, u in cat['uniques'].items() if u.get('class') == jewels.CLASS]
        self.assertGreater(len(uniques), 10)
        bosses, rule = bossdanger.load(cat).bosses, cat['jewels']['rules']['from']
        self.assertEqual(set(uniques) - set(rule['boss']) - set(rule['place']), set())
        for en, (slug, name) in rule['boss'].items():
            self.assertEqual((bosses[slug]['name'][0], bool(names.get(name))), (name, True), en)
        for en, name in rule['place'].items():
            self.assertTrue(names.get(name), en)
        said = {en: str(jewels.got_words(gamedata.jewel_source(cat, en), full)) for en, full in ((PALE, False), ('Megalomaniac', True), ('Diamond', False))}
        self.assertEqual(said, {PALE: 'с босса: Севира, суверен Сайласа', 'Megalomaniac': 'где: Симулякр (Simulacrum)', 'Diamond': 'перековать: Рубин, Изумруд, Сапфир'})
        self.assertEqual(gamedata.jewel_source(cat, RUBY), {})

    def test_the_build_check(self):
        """Проверка билда говорит только о том, чего в игре не сделать."""
        steps = [{'id': 'a'}, {'id': 'b'}, {'id': 'c'}]
        tree = {'phases': [{'id': 'one', 'nodes': [{'id': FIRST, 'kind': 'socket'}]},
                           {'id': 'two', 'nodes': [{'id': n, 'kind': 'socket'} for n in (FIRST, SECOND, 'voices_jewel_slot1')]}]}
        stages = [{'id': 's1', 'name': 'Первый', 'tree': 'one'}, {'id': 's2', 'name': 'Второй', 'tree': 'two', 'from': 'b'}]

        def said(*goals):
            plan = gamedata.with_facts(self.cat, {'steps': steps, 'stages': stages, 'tree': tree, 'goals': list(goals)})
            return [(f['goal'], str(f['text'])) for f in buildcheck.jewel_findings(self.cat, plan)]
        pale = gamedata.pair(ta.called(self.cat, PALE), PALE)
        self.assertEqual(said(goal('g', FIRST, 'Рубин (Ruby)', need='a'), goal('h', SECOND, pale, need='c')), [])
        self.assertEqual(said(goal('g', SECOND, 'Рубин (Ruby)', need='a')), [('g', 'К этому шагу гнезда ещё нет: дерево плана берёт его с этапа «Второй»')])
        self.assertEqual(said(goal('g', 'jewel_slot1', 'Рубин (Ruby)', need='c')), [('g', 'Гнезда этого самоцвета дерево плана не берёт — вставить его некуда')])
        self.assertEqual(said(goal('g', 'voices_jewel_slot1', pale)), [('g', 'Уникальный самоцвет в это гнездо не вставить')])
        self.assertEqual(said(goal('g', FIRST, pale), goal('h', SECOND, pale)), [('h', 'Такой самоцвет у героя может быть только один')])
        self.assertEqual(said(goal('g', FIRST, 'Рубин с огнём и льдом')), [('g', 'Самоцвета с таким названием в данных игры нет — выберите его из списка')])
        self.assertEqual(said(goal('g', FIRST, 'любой', any=True), goal('h', SECOND, 'Самоцветы (Jewel)')), [])
        # эмоция: ложится ли она на этот вид и берёт ли план узлы атласа, без которых она не падает
        self.assertEqual(said(goal('g', FIRST, 'Рубин (Ruby)', emotion='Liquid Envy')), [])
        self.assertEqual(said(goal('g', FIRST, 'Алмаз (Diamond)', emotion='Liquid Envy')), [('g', 'Такой эмоцией этот самоцвет не намазать — выберите её из списка')])
        nodes = sorted(self.cat['craft']['rules']['dropAtlas'])
        names = {n: 'Узел %d' % k for k, n in enumerate(nodes, 1)}

        def atlas(emotion, *have):
            plan = gamedata.with_facts(self.cat, {'steps': steps, 'stages': stages, 'tree': tree, 'atlas': {'phases': [{'id': 'a', 'nodes': [{'id': n} for n in have]}]},
                                                  'goals': [goal('g', FIRST, 'Утерянный рубин (Time-Lost Ruby)', emotion=emotion)]})
            return [str(f['text']) for f in buildcheck.jewel_findings(self.cat, plan, {'name': names, 'en': names})]
        self.assertEqual(atlas('Ancient Liquid Envy'), ['Эмоция падает только с узлом атласа «Узел 1» — план его не берёт'])
        self.assertEqual(atlas('Ancient Potent Liquid Contempt'), ['Эмоция падает только с узлами атласа: Узел 1, Узел 2 — план их не берёт'])
        self.assertEqual(atlas('Ancient Potent Liquid Contempt', nodes[0]), ['Эмоция падает только с узлом атласа «Узел 2» — план его не берёт'])
        self.assertEqual(atlas('Ancient Potent Liquid Contempt', *nodes), [])


class HeroTest(ta.HeroTest):
    """Герой со взятым гнездом FIRST; план ждёт в нём Рубин, а «Наказ» — в SECOND."""
    # проверки родителя здесь не повторяются
    locals().update({name: None for name in dir(ta.HeroTest) if name.startswith('test_')})

    def setUp(self):
        super().setUp()
        steps = [s['id'] for s in self.app.plan['steps']]
        self.aims(goal('ruby', FIRST, 'Рубин (Ruby)', need=steps[-1]), goal('pale', SECOND, gamedata.pair(ta.called(self.cat, PALE), PALE), need=steps[-1]))

    def aims(self, *goals):
        """План с целями goals — с тем, что о самоцветах знает игра (with_facts)."""
        app = self.app
        with app.cond:
            raw = gamedata.with_facts(app.catalog, dict(app.plan, goals=[g for g in app.plan['goals'] if g.get('slot') != jewels.ID] + list(goals)))
            app.plan = dict(app.plan, goals=raw['goals'])
            app.desk = None
            app._bump()

    def state(self):
        """{цель: закрыта ли} и её место словами — из состояния «Игры»."""
        got = {}

        def walk(x):
            if isinstance(x, dict):
                if x.get('id') in ('ruby', 'pale') and 'status' in x:
                    got[x['id']] = x['status'] == 2, str(x.get('kind'))
                for y in x.values():
                    walk(y)
            elif isinstance(x, list):
                for y in x:
                    walk(y)
        walk(self.app.view())
        return got

    def ruby(self, pct, base=RUBY):
        return ta.copy(self.cat, 'Проба', ['%d%% увеличение максимума энергетического щита' % pct], base=base, rarity='rare')

    def test_what_the_game_knows(self):
        """Название из игры: Рубин — база, «Наказ» — уникальный с пределом «Максимум: 1»."""
        ruby, pale = (g for g in self.app.plan['goals'] if g.get('slot') == jewels.ID)
        self.assertEqual((ruby['baseNames'], ruby.get('lone'), ruby.get('unique')), ([RUBY], None, None))
        self.assertEqual((pale['unique'], pale['lone']), (PALE, True))
        self.assertIn(ta.called(self.cat, PALE), pale['uniqueNames'])

    def test_the_jewel_in_the_socket_closes_the_goal(self):
        """Рубин закрывает цель своего гнезда, Сапфир — нет. «Наказ» у героя один: цель закрыта, хоть вставлен он не в то гнездо, что в плане, а
        вынут — открыта снова."""
        n = jewels.numbers(self.app.plan).get(FIRST)
        self.assertEqual(self.state()['ruby'][0], False)
        for text, want in ((self.ruby(5, 'Sapphire'), (False, False)), (self.ruby(5), (True, False)), (ta.demand(self.cat, 'Lesser Vitae', 'Moderate Vitae'), (False, True)),
                           (self.ruby(6), (True, False))):
            self.put(text)
            got = self.state()
            self.assertEqual((got['ruby'][0], got['pale'][0]), want, text)
        if n:
            self.assertEqual(got['ruby'][1], 'гнездо %d' % n)

    def test_the_named_one_keeps_its_socket(self):
        """Уникальный, которого назвал план, уступает другому самоцвету, только когда герой с тем лучше на 5% (herostats.WISH); не названный — от 1%."""
        words, line = {}, 'Пассивные умения в радиусе Соглашение ваал могут быть размещены без соединения с вашим древом'
        for named in (True, False):
            self.aims(*([goal('pale', FIRST, gamedata.pair(ta.called(self.cat, 'From Nothing'), 'From Nothing'))] if named else []))
            self.put(ta.copy(self.cat, ta.called(self.cat, 'From Nothing'), [line]))
            for pct in (12, 90):
                row = self.ask(self.ruby(pct, 'Sapphire'))
                words[named, pct] = self.said()[0], row['st']['whole']['total']
        self.assertTrue(1 <= words[False, 12][1] < 5 <= words[False, 90][1], words)
        self.assertEqual({k: v[0] == 'insert' for k, v in words.items()}, {(True, 12): False, (True, 90): True, (False, 12): True, (False, 90): True})

    def test_the_named_one_the_program_cannot_count(self):
        """«Из ничего» меняет дерево, а не героя: в пустое гнездо и на место слабого самоцвета его ставит план, а вставленный, что держит больше 5% героя, —
        остаётся. «Наказ» программа считает: он встаёт, только если герой с ним сильнее."""
        named = lambda en: gamedata.pair(ta.called(self.cat, en), en)       # noqa: E731
        line = 'Пассивные умения в радиусе Соглашение ваал могут быть размещены без соединения с вашим древом'
        void = lambda: ta.copy(self.cat, ta.called(self.cat, 'From Nothing'), [line])       # noqa: E731
        self.aims(goal('void', FIRST, named('From Nothing')))
        n, got = jewels.numbers(self.app.plan, [FIRST])[FIRST], []
        self.ask(void())
        self.assertEqual(self.said(), ('insert', 'цель плана · в пустое гнездо %d' % n))
        for pct in (3, 90):
            self.put(self.ruby(pct, 'Sapphire'))
            self.ask(void())
            got.append(self.said())
        self.assertEqual(got[0], ('insert', 'цель плана'))
        self.assertEqual((got[1][0], got[1][1].split(' · ')[0]), ('uncounted', 'цель плана'))
        # цель закрыта — другой такой же ей не нужен: слово о нём то же, что без плана
        self.put(void())
        self.ask(ta.copy(self.cat, ta.called(self.cat, 'From Nothing'), [line.replace('Соглашение ваал', 'Кровь гиганта')]))
        kind, why = self.said()
        self.assertEqual((kind, 'цель плана' in why), ('uncounted', False))
        self.aims(goal('pale', FIRST, named(PALE)))
        self.put(self.ruby(5, 'Sapphire'))
        self.ask(ta.demand(self.cat, 'Lesser Vitae', 'Moderate Vitae'))
        good = self.said()
        self.ask(ta.demand(self.cat, 'Lesser Elusion', 'Moderate Tumble'))
        bad = self.said()
        self.assertEqual((good[0], good[1].split(' · ')[0], bad[0], bad[1].split(' · ')[0]), ('insert', 'цель плана', 'sell', 'цель плана'))

    def test_a_goal_whose_socket_is_not_taken_yet(self):
        """План ждёт «Наказ» позже или в гнезде, которого у героя ещё нет, а в этом он хуже вставленного: в тайник, и сказано почему. Гнездо у героя есть, а
        вставленное лучше на 5% — решает герой: «цель плана» и чем хуже."""
        last = self.app.plan['steps'][-1]
        self.put(self.ruby(90, 'Sapphire'))
        self.ask(ta.demand(self.cat, 'Lesser Elusion', 'Moderate Tumble'))
        self.assertEqual(self.said(), ('keep', 'по плану с шага «%s»' % (last.get('name') or last['id'])))
        named = gamedata.pair(ta.called(self.cat, PALE), PALE)
        self.aims(goal('pale', SECOND, named))
        self.ask(ta.demand(self.cat, 'Lesser Elusion', 'Moderate Tumble', plain=True))
        n = jewels.numbers(self.app.plan, [FIRST]).get(SECOND)
        self.assertEqual(self.said(), ('keep', 'цель плана' + (' · гнездо %d' % n if n else '')))
        self.aims(goal('pale', FIRST, named))
        self.ask(ta.demand(self.cat, 'Lesser Elusion', 'Moderate Elusion'))
        kind, why = self.said()
        self.assertEqual((kind, why.split(' · ')[0]), ('sell', 'цель плана'))
        self.aims()
        self.ask(ta.demand(self.cat, 'Lesser Elusion', 'Moderate Tumble', plain=True))
        self.assertEqual(self.said()[0], 'sell')

    def rows(self):
        """Самоцветы плана на «Крафте»: [(имя, гнездо, шаг, где берут, счёт боя)]."""
        got = self.app.craft_view()['slots']['aims']
        return [(str(a['name']), str(a['nest']), a['step'], a['got'] and str(a['got']), a['foe'] and sorted(a['foe'])) for a in got]

    def test_the_gear_search(self):
        """«Поиск экипировки»: ближайший ненайденный самоцвет каждого гнезда — к какому шагу, где берут и бой с боссом. До карт самоцвета с босса там нет,
        пока не подошёл его срок; вставленный и снятый уходят."""
        steps, n = self.app.plan['steps'], jewels.numbers(self.app.plan, [FIRST])
        named, last = gamedata.pair(ta.called(self.cat, PALE), PALE), steps[-1].get('name') or steps[-1]['id']
        self.put(self.ruby(5, 'Sapphire'))
        ruby = ('Рубин (Ruby)', 'Гнездо %d' % n[FIRST], last, None, None)
        maps = self.app.desk_for('ru').ilvl >= 65
        pale = (named, 'Гнездо %d' % n[SECOND], last, 'с босса: Севира, суверен Сайласа (Sevira, Sovereign of Silas)', ['m', 'may', 'one']) if SECOND in n else None
        got = self.rows()
        self.assertEqual(got[0], ruby)
        self.assertEqual([r[0] for r in got[1:]], [named] if maps else [])
        if maps and pale:
            self.assertEqual(got[1], pale)
        self.aims(goal('ruby', FIRST, 'Рубин (Ruby)', need=steps[0]['id']), goal('diamond', FIRST, 'Алмаз (Diamond)', need=steps[-1]['id']))
        self.assertEqual([r[0] for r in self.rows()], ['Рубин (Ruby)'])
        self.put(self.ruby(5))
        self.assertEqual(self.rows(), [('Алмаз (Diamond)', 'Гнездо %d' % n[FIRST], last, 'перековать: Рубин, Изумруд, Сапфир', None)])

    def test_the_emotion_of_the_plan(self):
        """План назвал эмоцию: тот же самоцвет без неё цели не закрывает, и на плашке остаётся только она, а с её ремесленной строкой — закрывает."""
        make, seen = lambda *kinds: itemtext.Client(self.cat, 'ru').item('Time-Lost Sapphire', 'rare', *kinds), []       # noqa: E731
        kind = next(m['type'] for m in self.cat['mods'].values() if 'JewelRadiusEnergyShield' in [x['id'] for x in m['mods']])
        self.aims(goal('oil', FIRST, 'Утерянный сапфир (Time-Lost Sapphire)', emotion='Ancient Diluted Liquid Ire'))
        for text in (None, make(kind), make((kind, 'crafted'))):
            if text:
                self.put(text)
            g, = self.app.view()['jewelAims']
            seen.append((g['status'], str(g['fact'])))
        self.assertEqual(seen, [(0, 'где: Испытание Сехем · эмоция: Древний разбавленный жидкий гнев'), (0, 'эмоция: Древний разбавленный жидкий гнев'), (2, 'None')])

    def test_the_emotion_the_program_counts(self):
        """План назвал только самоцвет — на «Крафте» стоит эмоция, с которой герою больше пользы, и узлы атласа, без которых она не падает; назвал и эмоцию —
        стоит она, и крафт находки другой не советует. На уникальный эмоции нет."""
        self.put(self.ruby(5))
        rows = lambda: [a['oil'] for a in self.app.craft_view()['slots']['aims']]       # noqa: E731
        self.aims(goal('one', FIRST, 'Сапфир (Sapphire)'))
        oil, = rows()
        self.assertTrue(str(oil['name']).endswith('(Diluted Liquid Ire)'), oil)         # её строка на Сапфире — энергетический щит, а он у героя есть
        self.assertEqual((str(oil['said']), oil['atlas']), ('лучше на 1%', []))
        self.aims(goal('one', FIRST, 'Сапфир (Sapphire)', emotion='Liquid Envy'), goal('two', SECOND, 'Утерянный сапфир (Time-Lost Sapphire)', emotion='Ancient Liquid Envy'))
        oil, lost = rows()
        self.assertTrue(str(oil['name']).endswith('(Liquid Envy)'), oil)
        self.assertEqual((oil['said'], len(lost['atlas'])), (None, 1))
        desk = self.app.desk_for('ru')
        self.assertEqual((desk.planned_oil('Sapphire'), desk.planned_oil('Ruby')), ('Liquid Envy', None))
        self.aims(goal('pale', FIRST, gamedata.pair(ta.called(self.cat, PALE), PALE), need=self.app.plan['steps'][0]['id']))
        self.assertEqual(rows(), [None])

    def test_a_filled_socket_is_not_searched(self):
        """Уникальный самоцвет, которого зовёт план, занял гнездо: «Поиск» меряет находки с другими гнёздами, а других нет — замену не ищет."""
        self.aims(goal('pale', FIRST, gamedata.pair(ta.called(self.cat, PALE), PALE)))
        self.put(ta.demand(self.cat, 'Lesser Vitae', 'Moderate Vitae'))
        find = {r['slot']: r.get('find') for r in sum((self.app.craft_view()['slots'][k] for k in ('change', 'keep')), []) if not r.get('upOnly')}
        self.assertEqual(find[jewels.ID]['state'], 'unique')
        self.aims()
        find = {r['slot']: r.get('find') for r in sum((self.app.craft_view()['slots'][k] for k in ('change', 'keep')), []) if not r.get('upOnly')}
        self.assertNotEqual(find[jewels.ID]['state'], 'unique')


if __name__ == '__main__':
    unittest.main()
