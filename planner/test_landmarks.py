# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Справочник игры: боссы, задания и награды по зонам; план ссылается на его записи и говорит только своё.
Запуск: python -m unittest planner.test_landmarks"""
import gzip
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = Path(HERE).parent
sys.path.insert(0, HERE)
import gamedata  # noqa: E402
import i18n  # noqa: E402
import itemstats  # noqa: E402
import landmarks  # noqa: E402
import planfiles  # noqa: E402
import logtext  # noqa: E402
import routeplan  # noqa: E402
import test_core  # noqa: E402
import test_routeplan  # noqa: E402

# Файл справочника в том виде, в каком его пишет программа: запись — одна строка.
MARKS = '''{
  "version": 1,
  "game": "0.5.5.9",
  "landmarks": [
    {"id": "boss-miller", "kind": "boss", "zone": "G1_1", "title": "Раздувшийся мельник (The Bloated Miller)", "must": true},
    {"id": "boss-beira", "kind": "boss", "zone": "G1_2", "title": "Бейра (Beira): +10% к холоду", "group": "Награды", "reward": "base_cold_damage_resistance_%", "gives": {"res_cold": 10}, "heard": ["CarrionCroneRotten2", "UnaNewAfterSinging"]},
    {"id": "points-una", "zone": "G1_2", "title": "Хижина Уны (Una's Hut): +2 очка", "group": "Награды", "reward": "passive_points"}
  ]
}
'''
# Тот же учебный маршрут, но боссы в нём — ссылки на справочник
ROUTE = test_routeplan.ROUTE.replace(
    '{"id": "boss-miller", "kind": "boss", "must": true, "title": "Раздувшийся мельник (The Bloated Miller)", "need": "riverbank"}',
    '{"id": "boss-miller", "need": "riverbank"}').replace(
    '{"id": "boss-beira", "kind": "boss", "group": "Награды", "title": "Бейра (Beira): +10% к холоду", "reward": "base_cold_damage_resistance_%", '
    '"gives": {"res_cold": 10}, "heard": ["CarrionCroneRotten2", "UnaNewAfterSinging"], "need": "clearfell"}',
    '{"id": "boss-beira", "need": "clearfell", "from": "riverbank"}')


def marks():
    return {r['id']: r for r in json.loads(MARKS)['landmarks']}


# Награда с выбором: в справочнике — все варианты; какой брать, говорит план
CHOICE = {'id': 'tattoo-una', 'zone': 'G1_2', 'title': "Испытание Уны (Una's Test)", 'group': 'Награды', 'swap': False, 'options': [
    {'title': '+5 к ловкости', 'name': 'Татуировка ловкости (Dexterity Tattoo)', 'reward': 'additional_dexterity', 'gives': {'dex': 5}},
    {'title': '+5% к сопротивлению молнии', 'name': 'Татуировка молнии (Lightning Tattoo)', 'reward': 'base_lightning_damage_resistance_%',
     'gives': {'res_lightning': 5}}]}


def with_choice():
    return dict(marks(), **{'tattoo-una': CHOICE})


class FileTest(unittest.TestCase):
    def load(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'landmarks.json'
            path.write_text(text, encoding='utf-8')
            return landmarks.load(path)

    def test_reference_is_read_in_file_order(self):
        got, game, problems = self.load(MARKS)
        self.assertEqual((list(got), game, problems), (['boss-miller', 'boss-beira', 'points-una'], '0.5.5.9', []))
        self.assertEqual(got['boss-beira']['gives'], {'res_cold': 10})
        # файла нет — справочник пуст, и это не ошибка
        self.assertEqual(landmarks.load(Path(HERE) / 'no-such-file.json'), ({}, None, []))

    def test_what_is_wrong_in_the_file_is_said(self):
        self.assertEqual(self.load('{ не json')[0], {})
        self.assertRegex(self.load('{ не json')[2][0], r'^Справочник игры не читается \([^()]+\): ошибка в строке 1, знак 3$')
        self.assertEqual(self.load('{"things": []}')[2], ['Справочник игры записан не так: нужен список landmarks'])
        bad = json.loads(MARKS)
        bad['landmarks'] += [{'id': 'boss-miller', 'title': 'Дубль'}, {'id': 'no-name'}, {'title': 'Без id'},
                             {'id': 'odd', 'kind': 'skill', 'title': 'Не тот вид'}]
        got, _, problems = self.load(json.dumps(bad, ensure_ascii=False))
        self.assertEqual(list(got), ['boss-miller', 'boss-beira', 'points-una'])
        self.assertEqual(problems, ['Справочник игры: запись «boss-miller» стоит дважды', 'Справочник игры: у записи «no-name» нет названия',
                                    'Справочник игры: запись без id',
                                    'Справочник игры: запись «odd» — босс (boss), задание (quest), механика (mechanic), тайник (cache), лагерь (camp), восхождение (ascension) или награда (без kind)'])

    def test_an_ascension_has_its_levels(self):
        """Восхождение — одна запись справочника: зоны испытаний и младший уровень зоны каждой ступени (levels). Ставят его
        ссылкой ref, как механику, — на нескольких шагах; в цель плана идут вид, уровни и зоны (по зонам проверка видит,
        на испытании ли шаг). Уровни ступеней — только у восхождения, и у него всегда."""
        rec = {'id': 'ascendancy', 'kind': 'ascension', 'zones': ['G2_13', 'G3_10'], 'title': 'Восхождение (Ascendancy)',
               'group': 'Восхождение', 'levels': [22, 38, 60, 75]}
        good = json.loads(MARKS)
        good['landmarks'].append(rec)
        got, _, problems = self.load(json.dumps(good, ensure_ascii=False))
        self.assertEqual((problems, got['ascendancy']['levels']), ([], [22, 38, 60, 75]))
        goals, problems = landmarks.resolve([{'id': 'ascendancy-chaos', 'ref': 'ascendancy', 'need': 'chaos'},
                                             {'id': 'ascendancy-trial', 'ref': 'ascendancy', 'need': 'trial'}], got)
        self.assertEqual((problems, [g['need'] for g in goals]), ([], ['chaos', 'trial']))
        self.assertEqual(goals[0], dict(rec, id='ascendancy-chaos', need='chaos'))
        for rec in ({'id': 'a5', 'kind': 'ascension', 'title': 'Не по порядку', 'levels': [60, 22]},
                    {'id': 'a0', 'kind': 'ascension', 'title': 'Без уровней'},
                    {'id': 'b1', 'kind': 'boss', 'title': 'Босс с уровнями', 'levels': [22]}):
            bad = json.loads(MARKS)
            bad['landmarks'].append(rec)
            got, _, problems = self.load(json.dumps(bad, ensure_ascii=False))
            self.assertNotIn(rec['id'], got)
            self.assertEqual(len(problems), 1, rec['id'])

    def test_where_and_after_what_are_facts_of_the_record(self):
        """Где выдают награду, где это в зоне, падает ли случайно, что нужно раньше — факты игры в записи. Записанное
        не так и ожидание записи, которой нет, — замечание; запись остаётся без этого."""
        good = json.loads(MARKS)
        good['landmarks'][2].update(handout='G1_town', spot='у колодца', needs=['boss-beira'])
        good['landmarks'][1].update(random=True)
        got, _, problems = self.load(json.dumps(good, ensure_ascii=False))
        self.assertEqual((problems, got['points-una']['needs'], got['boss-beira']['random']), ([], ['boss-beira'], True))
        bad = json.loads(MARKS)
        bad['landmarks'][0]['random'] = 'да'
        bad['landmarks'][2]['needs'] = ['boss-beira', 'boss-nobody', 'points-una']
        got, _, problems = self.load(json.dumps(bad, ensure_ascii=False))
        self.assertEqual(problems, ['Справочник игры: у записи «boss-miller» поле random записано не так',
                                    'Справочник игры: запись «points-una» ждёт записей, которых нет: boss-nobody, points-una'])
        self.assertEqual((list(got), got['points-una']['needs']), (['boss-beira', 'points-una'], ['boss-beira']))
        # в цели плана — что нужно раньше, с названиями записей
        goal = landmarks.resolve([{'id': 'points-una', 'need': 'clearfell'}], {r['id']: r for r in good['landmarks']})[0][0]
        self.assertEqual((goal['handout'], goal['spot'], goal['needs']),
                         ('G1_town', 'у колодца', [{'id': 'boss-beira', 'title': 'Бейра (Beira): +10% к холоду'}]))

    def test_which_monsters_drop_a_quest_item_is_a_fact_of_the_record(self):
        """С каких монстров падает предмет задания — список названий, как их пишет игра; в цель плана он идёт как
        есть. Не список, пустой список или пустое название — замечание, запись не читается."""
        good = json.loads(MARKS)
        good['landmarks'][1].update(random=True, monsters=['Гигант ваал (Vaal Goliath)'])
        got, _, problems = self.load(json.dumps(good, ensure_ascii=False))
        self.assertEqual((problems, got['boss-beira']['monsters']), ([], ['Гигант ваал (Vaal Goliath)']))
        goal = landmarks.resolve([{'id': 'boss-beira', 'need': 'clearfell'}], got)[0][0]
        self.assertEqual((goal['random'], goal['monsters']), (True, ['Гигант ваал (Vaal Goliath)']))
        for wrong in ('Гигант ваал (Vaal Goliath)', [], ['  ']):
            bad = json.loads(MARKS)
            bad['landmarks'][1]['monsters'] = wrong
            got, _, problems = self.load(json.dumps(bad, ensure_ascii=False))
            self.assertEqual(problems, ['Справочник игры: у записи «boss-beira» поле monsters записано не так'])
            self.assertNotIn('boss-beira', got)

    def test_a_goal_splits_into_a_fact_and_a_link_and_comes_back_whole(self):
        old = [g for g in test_routeplan.route()['goals'] if 'reach' not in g]
        table, links = {}, []
        for g in old:
            ref, link = landmarks.split(dict(g, until='maps'), 'G1_2')
            table[g['id']] = ref
            links.append(link)
        # в записи — факты игры и зона, в ссылке — только то, что сказал план
        self.assertEqual(table['boss-miller'], {'id': 'boss-miller', 'kind': 'boss', 'zone': 'G1_2',
                                                'title': 'Раздувшийся мельник (The Bloated Miller)', 'must': True})
        self.assertEqual(links[0], {'id': 'boss-miller', 'need': 'riverbank', 'until': 'maps'})
        back, problems = landmarks.resolve(links, table)
        self.assertEqual((problems, back), ([], [dict(g, until='maps') for g in old]))
        # файл справочника: запись — одна строка; читается обратно таким же
        text = landmarks.render(table, '0.5.5.9')
        self.assertIn('    {"id": "boss-miller", "kind": "boss", "zone": "G1_2", "title": "Раздувшийся мельник (The Bloated Miller)", "must": true},\n', text)
        self.assertEqual(self.load(text), (table, '0.5.5.9', []))


class ResolveTest(unittest.TestCase):
    def test_links_become_goals_of_the_usual_kind(self):
        goals = json.loads(ROUTE)['goals']
        got, problems = landmarks.resolve(goals, marks())
        self.assertEqual(problems, [])
        # цель самого плана (уровень героя) — как записана; ссылка — факты записи плюс сказанное планом; зоны в цели нет
        self.assertEqual(got[0], {'id': 'hero-7', 'group': 'Уровень', 'title': '7 уровень героя', 'reach': 7, 'need': 'clearfell'})
        self.assertEqual(got[1], {'id': 'boss-miller', 'kind': 'boss', 'title': 'Раздувшийся мельник (The Bloated Miller)', 'must': True, 'need': 'riverbank'})
        self.assertEqual((got[2]['title'], got[2]['gives'], got[2]['need'], got[2]['from'], 'zone' in got[2]),
                         ('Бейра (Beira): +10% к холоду', {'res_cold': 10}, 'clearfell', 'riverbank', False))
        # план, собранный из ссылок, — тот же, что из маршрута, где факты записаны прямо в целях
        old = test_routeplan.route()['goals']
        self.assertEqual([dict(g) for g in got[:2]], old[:2])
        self.assertEqual({k: v for k, v in got[2].items() if k != 'from'}, old[2])

    def test_a_link_to_nothing_is_said_and_dropped(self):
        got, problems = landmarks.resolve([{'id': 'boss-nobody', 'need': 'riverbank'}, {'id': 'boss-own', 'kind': 'boss', 'title': 'Свой', 'need': 'riverbank'}], marks())
        self.assertEqual(problems, ['Маршрут: записи «boss-nobody» нет в справочнике игры'])
        self.assertEqual([g['id'] for g in got], ['boss-own'])          # цель со своим названием — не ссылка
        # без справочника цели с названиями живут как раньше
        self.assertEqual(landmarks.resolve(test_routeplan.route()['goals'], None), (test_routeplan.route()['goals'], []))

    def test_plan_is_composed_with_the_reference(self):
        raw, notes = planfiles.compose({'route': 'r', 'build': 'b'}, json.loads(ROUTE), json.loads(test_routeplan.BUILD), marks())
        self.assertEqual(notes, [])
        self.assertEqual([(g['id'], g.get('title')) for g in raw['goals']], [
            ('sceptre', 'Гремящий скипетр (Rattling Sceptre)'), ('hero-7', '7 уровень героя'),
            ('boss-miller', 'Раздувшийся мельник (The Bloated Miller)'), ('boss-beira', 'Бейра (Beira): +10% к холоду')])


class ChoiceTest(unittest.TestCase):
    def test_the_plan_says_which_option_it_takes(self):
        got, problems = landmarks.resolve([{'id': 'tattoo-una', 'need': 'clearfell', 'opt': 2, 'from': 'riverbank'}], with_choice())
        self.assertEqual(problems, [])
        # цель называется по выбранному варианту и даёт герою то, что даёт он; отмечается строкой лога любого варианта
        self.assertEqual(got, [{'id': 'tattoo-una', 'title': "Испытание Уны (Una's Test): +5% к сопротивлению молнии", 'group': 'Награды',
                                'need': 'clearfell', 'from': 'riverbank', 'reward': ['additional_dexterity', 'base_lightning_damage_resistance_%'],
                                'gives': {'res_lightning': 5}}])
        self.assertEqual(landmarks.picked(CHOICE, {'opt': 1})['title'], '+5 к ловкости')
        self.assertIsNone(landmarks.picked(CHOICE, {}))
        self.assertIsNone(landmarks.picked(marks()['boss-miller'], {'opt': 1}))

    def test_a_reward_in_percent(self):
        """Награда, что даёт герою проценты: её свойство игры и строка с числом едут в цель (gift), и модель читает их, как строку лога. У награды с
        числом стата (gives) этого нет; общая часть вариантов («+1 ячейка …») — награда самой записи."""
        refs = {'fin': {'id': 'fin', 'title': 'Плавник (Fin)', 'options': [{'title': '30% увеличение уклонения', 'reward': 'evasion_rating_+%'}, {'title': '+5 к ловкости', 'reward': 'additional_dexterity', 'gives': {'dex': 5}}]},
                'wheel': {'id': 'wheel', 'title': 'Колесо (Wheel): 5% максимума здоровья', 'reward': 'maximum_life_+%'},
                'medal': {'id': 'medal', 'title': 'Медальон (Medallion)', 'reward': ['charm_slots'], 'options': [{'title': '+1 ячейка, 30% увеличение зарядов', 'reward': 'charm_charges_gained_+%'}]},
                'cold': {'id': 'cold', 'title': 'Бейра (Beira): +10% к холоду', 'reward': 'base_cold_damage_resistance_%', 'gives': {'res_cold': 10}}}
        got = landmarks.resolve([{'id': 'fin', 'opt': 1}, {'id': 'wheel'}, {'id': 'medal', 'opt': 1}, {'id': 'cold'}, {'id': 'fin', 'opt': 2}, {'id': 'fin'}], refs)[0]
        self.assertEqual([g.get('gift') for g in got], [
            {'keys': ['evasion_rating_+%'], 'text': '30% увеличение уклонения'}, {'keys': ['maximum_life_+%'], 'text': '5% максимума здоровья'},
            {'keys': ['charm_charges_gained_+%'], 'text': '30% увеличение зарядов'}, None, None, None])

    def test_an_unmade_choice_is_not_made_by_the_program(self):
        got, problems = landmarks.resolve([{'id': 'tattoo-una', 'need': 'clearfell'}], with_choice())
        self.assertEqual(problems, [])
        self.assertEqual((got[0]['title'], got[0]['unpicked'], 'gives' in got[0], got[0]['reward']),
                         ("Испытание Уны (Una's Test): вариант не выбран", True, False, ['additional_dexterity', 'base_lightning_damage_resistance_%']))
        # назван вариант, которого нет, — сказано, и выбор считается несделанным
        got, problems = landmarks.resolve([{'id': 'tattoo-una', 'need': 'clearfell', 'opt': 5}], with_choice())
        self.assertEqual((problems, got[0]['unpicked']), (["Маршрут: у «Испытание Уны (Una's Test)» назван вариант 5, а их 2"], True))
        # и это стоит в проверке гайда как несделанное — со ссылкой на запись и её шаг
        import buildcheck
        plan = {'steps': [{'id': 'clearfell', 'name': 'Клирфелл'}], 'goals': landmarks.resolve([{'id': 'tattoo-una', 'need': 'clearfell'}], with_choice())[0]}
        found = [f for f in buildcheck.run({}, plan, {}, None) if f['kind'] == 'choice']
        self.assertEqual(found, [{'kind': 'choice', 'level': 'bad', 'tab': 'route', 'goal': 'tattoo-una', 'what': "Испытание Уны (Una's Test)",
                                  'text': 'У награды с выбором не назван вариант', 'where': 'шаг «Клирфелл»'}])

    def test_the_choice_is_checked_when_the_route_is_saved(self):
        def check(link):
            problems = []
            out = routeplan.check_goals([link], {'goals': []}, {'clearfell'}, set(), problems, marks=with_choice())
            return out, problems

        self.assertEqual(check({'id': 'tattoo-una', 'need': 'clearfell', 'opt': 1}), ([{'id': 'tattoo-una', 'need': 'clearfell', 'opt': 1}], []))
        self.assertEqual(check({'id': 'tattoo-una', 'need': 'clearfell', 'opt': ''}), ([{'id': 'tattoo-una', 'need': 'clearfell'}], []))
        self.assertEqual(check({'id': 'tattoo-una', 'need': 'clearfell', 'opt': 3})[1],
                         ["цель шага «Испытание Уны (Una's Test)»: вариант — номер от 1 до 2"])
        self.assertEqual(check({'id': 'boss-miller', 'need': 'clearfell', 'opt': 1})[1],
                         ['цель шага «Раздувшийся мельник (The Bloated Miller)»: выбирать вариант не из чего'])
        # сами варианты — факт игры: в плане их не правят
        self.assertEqual(check({'id': 'tattoo-una', 'need': 'clearfell', 'options': []})[1],
                         ["цель шага «Испытание Уны (Una's Test)»: поле «options» — факт игры из справочника, в плане он не правится"])

    def test_options_written_wrong_are_said(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'landmarks.json'
            bad = json.loads(MARKS)
            bad['landmarks'] += [dict(CHOICE, id='one', options=CHOICE['options'][:1]), dict(CHOICE, id='blank', options=[{'title': ' '}, {'title': 'б'}]), CHOICE]
            path.write_text(json.dumps(bad, ensure_ascii=False), encoding='utf-8')
            got, _, problems = landmarks.load(path)
        self.assertEqual(list(got), ['boss-miller', 'boss-beira', 'points-una', 'tattoo-una'])
        self.assertEqual(problems, ['Справочник игры: у записи «one» варианты записаны не так — нужно хотя бы два, у каждого название',
                                    'Справочник игры: у записи «blank» варианты записаны не так — нужно хотя бы два, у каждого название'])


class OptionWordsTest(unittest.TestCase):
    """Вариант награды назван строкой свойства игры. Редактор таких строк не знает: на языке страницы вариант присылает ему
    программа — рядом с названием, как название зоны (here)."""

    def test_an_option_goes_to_the_editor_in_the_page_language_too(self):
        book = with_choice()
        kinds = []
        got = {r['id']: r for r in landmarks.describe(book, lambda s: (kinds.append(getattr(s, 'kind', None)), 'de: ' + s)[1])}
        self.assertEqual([(o['title'], o['here'], o['reward']) for o in got['tattoo-una']['options']],
                         [('+5 к ловкости', 'de: +5 к ловкости', 'additional_dexterity'),
                          ('+5% к сопротивлению молнии', 'de: +5% к сопротивлению молнии', 'base_lightning_damage_resistance_%')])
        # остальное — как в файле, и сам справочник не тронут: его читают все страницы
        self.assertEqual({k: v for k, v in got['tattoo-una'].items() if k not in ('options', 'here')},
                         {k: v for k, v in CHOICE.items() if k != 'options'})
        # так же приходит и название записи — и программа знает, что это метка карты мира, а не умение или узел с тем же словом
        self.assertEqual(got['boss-beira'], dict(book['boss-beira'], here='de: ' + book['boss-beira']['title']))
        self.assertEqual((kinds.count('mark'), kinds.count(None)), (len(book), 2))
        self.assertFalse(any('here' in o for o in CHOICE['options']))
        self.assertEqual(landmarks.describe(book), list(book.values()))       # по-русски — записи как в файле

    def test_every_option_is_the_games_line_in_every_language(self):
        """Каждый вариант справочника на каждом языке — без русского и со строкой игры его свойства (reward), какой её пишет
        единственный писатель строк (itemstats.write_line). У «Медальона» и «Урока Ракиаты» свойств несколько: строка
        reward — одна из них. 23.12.2026 варианты в редакторе были русскими на всех языках."""
        cat = gamedata.load(ROOT / 'catalog' / 'data')
        book = landmarks.load(ROOT / 'knowledge' / 'landmarks.json')[0]
        if not cat or not cat.get('stats') or not book:
            self.skipTest('нет каталога данных игры или справочника')
        seen = 0
        for x in i18n.languages():
            code = x['code']
            if code == i18n.SOURCE:
                continue
            stats = tuple((gamedata.log_pack(cat, c) or {}).get('stat') or {} for c in (i18n.SOURCE, code))
            names = i18n.Names(code, cat, {}, gamedata.names_pack(cat, code), stats)
            for rec in landmarks.describe(book, lambda s: i18n.to(s, code, names)):       # noqa: B023
                self.assertFalse(i18n.CYR.search(rec['here']), (code, rec['id'], rec['here']))
                for o in rec.get('options') or ():
                    seen += 1
                    self.assertFalse(i18n.CYR.search(o['here']), (code, rec['id'], o['here']))
                    # число свойства — то, с которым русская строка игры стоит в названии варианта
                    num = next(int(n) for n in re.findall(r'\d+', o['title'])
                               if (itemstats.game_line(cat, o['reward'], int(n), i18n.SOURCE) or '?') in o['title'])
                    self.assertIn(itemstats.game_line(cat, o['reward'], num, code), o['here'], (code, rec['id']))
        self.assertGreater(seen, 100)


# Записи о боссах, которые названы не именем монстра, а меткой карты мира: местом или событием в зоне. «Безумный мясник» —
# такая же метка; имени монстра (Harano, the Meat Carver) у него в файле ударов нет, там стоит название из справочника
BY_MAP_MARK = {'boss-dread-crab', 'boss-dryadic-ritual', 'boss-crop-circle', 'boss-forward-command-tents', 'boss-orok-campfire',
               'boss-narags-hut', 'boss-toxic-bloom', 'boss-beast-pen', 'boss-magma-twins', 'boss-mad-butcher'}


class BossNamesTest(unittest.TestCase):
    def test_a_boss_is_named_as_the_game_names_it(self):
        """Имя босса в справочнике — его имя в таблицах игры, по-русски и по-английски: по английскому имени программа находит
        местное, и с другим именем босс остаётся английским на всех языках. 23.12.2026 трое были названы подписью карты мира:
        «Rudja, Dread Engineer», «Diamora, Song of Death», «Tavakai, Tukohama Chieftain»."""
        cat = gamedata.load(ROOT / 'catalog' / 'data')
        path = Path((cat or {}).get('dir') or ROOT) / 'bosses.json.gz'
        book, game, _ = landmarks.load(ROOT / 'knowledge' / 'landmarks.json')
        if not path.is_file() or game != cat['version']:
            self.skipTest('нет ударов боссов в каталоге или справочник — другой версии игры')
        hits = json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))
        ru, en = hits['langs'].index('ru'), hits['langs'].index('en')
        there = {b['key']: '%s (%s)' % (b['name'][ru], b['name'][en]) for b in hits['bosses'].values()}
        mine = {rid: rec['title'].split('): ')[0].rstrip(')') + ')' for rid, rec in book.items() if rec.get('kind') == 'boss' and rid in there}
        self.assertGreater(len(mine), 70)
        self.assertEqual({rid: (t, there[rid]) for rid, t in mine.items() if t != there[rid] and rid not in BY_MAP_MARK}, {})
        # местное имя находится на каждом языке, где у игры оно своё
        for code in ('de', 'ja', 'ko', 'th'):
            names = i18n.Names(code, cat, {}, gamedata.names_pack(cat, code))
            at = hits['langs'].index(code)
            for rid in ('boss-rudja', 'boss-diamora', 'boss-tavakai'):
                b = next(b for b in hits['bosses'].values() if b['key'] == rid)
                self.assertTrue(names.of(book[rid]['title']).startswith('%s (%s)' % (b['name'][at], b['name'][en])), (code, rid))


# Что игра пишет в журнал, когда босса убили: код строки таблицы реплик. В журнале автора (14–28.12.2026) такая реплика была после каждой его победы, а
# после боя, где он погиб, — ни разу. Вторая строка — чего мало: насмешка над погибшим героем, начало боя
SAID_DEAD = {'boss-krutog': ('Matiki_Wild_Krutog_OpenCage_Random', 'Matiki_Wild_Krutog_Callout'),
             'boss-odyg-the-watch-sergeant': ('Cedrus_OdygDefeated_Wild_One', 'Odyg_PlayerKilled_Random'),
             'boss-phanos-last-disciple-of-auria': ('Phanos_FallenGodBoss_Death', 'Phanos_FallenGodBoss_Emerge'),
             'boss-anatolia': ('PainterRare_Death_13', 'PainterRare_ApproachFar_4'),
             'boss-paulius-protector-of-the-nine': ('Essie_Combat_OnPauliusDeath_Random', 'Essie_Combat_ShieldBash_3'),
             'boss-nero-pontifex-of-utopia': ('Nero_P2_Death', 'Nero_P1_PlayerKilled_Random'),
             'boss-lumerius-the-saviour': ('LumeriusBoss_Phase2_Death_1', 'LumeriusBoss_Phase2_PlayerKilled_Random'),
             'boss-asala-the-divine-sekhema': ('AscendedAsala_Death_1', 'AscendedAsala_PlayerDeath_Random'),
             'boss-doryani-the-prodigium': ('DoryaniDreamBoss_Death_', 'DoryaniDreamBoss_PhaseChangeP3'),
             'boss-tavakai-the-ngakuramakoi': ('TavakaiDream_Death_Random', 'TavakaiDream_PhaseChangeB'),
             'boss-oriana-the-fractured': ('CountessDream_Death', 'CountessDream_PlayerDeath_Random')}


class BossDiesTest(unittest.TestCase):
    """Босс отмечается сам, когда игра даёт знать, что он убит. 30.12.2026 автор отмечал рукой Урсею, хотя дальше неё не пройти: текст задания её не
    называет, а признаки актов 5–6 собирали по заданиям. Выход из Трущоб лежит в её комнате, и башня с колоколом рушится с её смертью
    (уровень игры: 5_2/rooms/unique/bossroom_*.arm, objects/mamabossbelltower.ot — boss_death). Из всех боссов кампании, в чьей
    комнате лежит путь дальше, без признака была она одна."""

    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(ROOT / 'catalog' / 'data')
        cls.book, game, _ = landmarks.load(ROOT / 'knowledge' / 'landmarks.json')
        if not cls.cat or game != cls.cat['version'] or not cls.cat.get('logs'):
            raise unittest.SkipTest('каталог не собран или справочник — другой версии игры')
        cls.texts = {}
        cls.route = [s for s in json.loads((ROOT / 'knowledge' / 'campaign.json').read_text(encoding='utf-8'))['steps'] if s.get('zone')]

    def state(self, rid, lang='ru', codes=(), after=()):
        """Босс на своём шаге: (отмечен ли, чем) после реплик codes в его зоне и переходов after."""
        rec = self.book[rid]
        at = next(n for n, s in enumerate(self.route) if s['zone'] == rec['zone'])
        steps = [{k: s[k] for k in ('id', 'zone', 'name')} for s in self.route[at:at + 2]]
        plan = {'title': 'Проба', 'steps': steps, 'goals': [dict({k: v for k, v in rec.items() if k != 'zone'}, need=steps[0]['id'])]}
        if lang not in self.texts:
            self.texts[lang] = logtext.LogText(gamedata.log_pack(self.cat, lang), lang)
        text = self.texts[lang]
        lines = test_core.zone('20:00:00', 1, 'G1_1', 'Берег реки') + test_core.zone('20:10:00', 55, rec['zone'], steps[0]['name'])
        for code in codes:
            row = text.say[code]
            lines.append(test_core.say('20:15:00', text.npc[row[1]], logtext.clean(row[0])))
        for n, code in enumerate(after):
            lines += test_core.zone('20:3%d:00' % n, 56, code, code)
        _, view, problems = test_core.build(lines, plan=plan, text=text)
        self.assertEqual(problems, [])
        b = test_core.boss(view, steps[0]['id'], rid)
        return b['urgency'] == 'done', b['closedBy'] if b['urgency'] == 'done' else None

    def test_the_way_on_opens_after_ursea(self):
        rid = 'boss-ursea-matron-of-the-slumborn'
        self.assertEqual([self.state(rid, after=z) for z in ((), ('G5_town',), ('G5_town', 'G5_2'), ('G5_3_1',), ('G5_3_1', 'G5_town'))],
                         [(False, None)] * 3 + [(True, 'pass')] * 2)

    def test_the_game_says_the_boss_is_dead(self):
        for rid, (dead, alive) in SAID_DEAD.items():
            for lang in self.cat['logs']:
                self.assertEqual([self.state(rid, lang, c) for c in ((), (alive,), (alive, dead))], [(False, None)] * 2 + [(True, 'phrase')], (rid, lang))


# Места 1.0, где игра помнит подобранную добычу героя, и те, у чьей метки на карте мира такой памяти нет: {метка карты мира: запись}
PLACES = {'G1_4_DeadMessenger': 'cache-dead-courier', 'G1_5_RustedSkeletons': 'camp-tarnished-skeletons', 'G1_7_SlainKnight': 'quest-knights-grave',
          'G1_8_ConquerorsBloodBasin': 'boss-rite-of-blood', 'G1_13_1_Frostwolf': 'boss-winter-henge', 'G1_13_2_FlameWraith': 'boss-yseld',
          'G2_10_1_Rashida': 'boss-rashida', 'G2_10_2_SealedVampire': 'boss-entombed-acolyte', 'G2_5_1_OgTheMangler': 'boss-og',
          'G2_4_1_MerchantRescue': 'camp-imperilled-merchant', 'G2_9_2_Locustmaster': 'boss-locust-master',
          'G3_6_2_VaalColossus': 'quest-colossus-of-corruption', 'G3_11_SealedVampire': 'boss-gnawing-alcove',
          'G4_2_1_Bathysphere': 'boss-marooned-bathysphere', 'G4_5_2_SealedVampire': 'boss-ichor-of-isolation',
          'G5_8_1_SealedVampire': 'boss-sanguar-tomb',
          'G5_1_Rare': 'boss-the-admiral', 'G5_1_FaustusBoat': 'cache-the-fair-marylene', 'G5_2_Rare': 'boss-humble-convent',
          'G5_2_Cellars': 'cache-thieves-hollows', 'G5_3_1_Rare': 'boss-skittering-horror', 'G5_3_1_SmugglerStash': 'cache-smugglers-stashes',
          'G5_3_1_PrisonerSupplies': 'quest-rafes-confession', 'G5_4_Rare': 'boss-madams-quarters', 'G5_5_Rare': 'boss-gallery-of-heroes',
          'G5_6_Rares': 'boss-beasts-of-the-arena', 'G5_6_NPC': 'cache-a-survivor', 'G5_7_StatuePuzzle': 'cache-ring-of-statues',
          'G5_7_Rare': 'boss-dark-descent', 'G5_8_1_Ambush': 'cache-cemetery-block', 'G5_8_1_Rare': 'boss-plagued-groundskeeper',
          'G5_8_2_Sarcophagus': 'cache-notable-sarcophagus', 'G5_8_2_Rare': 'boss-guarded-nest', 'G5_9_ChessBoard': 'cache-unfinished-match',
          'G5_9_Greenhouse': 'cache-overgrown-greenhouse', 'G5_9_Maze': 'cache-hedge-maze', 'G5_9_Rare': 'boss-anatolia',
          'G5_10_Rare': 'boss-gemling-commander', 'G5_10_WineCellar': 'cache-wine-cellar', 'G5_11_CurrencyCabinet': 'cache-exhibit-of-wealth',
          'G5_11_Bedroom': 'cache-dominus-bedchamber', 'G5_11_MapDeviceRoom': 'cache-hidden-room', 'G5_12_SmugglersStash': 'cache-smugglers-stash',
          'G5_12_SpiderAmbush': 'boss-shuddering-pit', 'G5_12_VaseMonster': 'boss-suspicious-vase', 'G5_13_Rare': 'boss-rector-austerus',
          'G5_13_Office': 'cache-orianas-office', 'G5_13_Library': 'cache-childrens-library', 'G5_14_Rare': 'boss-truths-hand',
          'G5_14_Jewel': 'cache-forgotten-tithings', 'G5_15_Bells': 'cache-tolling-bells', 'G5_16_Chests': 'cache-twilight-bureaus',
          'G6_2_Waterfall': 'quest-kaladi', 'G6_2_Ambush': 'boss-ivory-allegiance', 'G6_4_Rare': 'boss-jade-legacy'}
# Места без метки карты мира: их игра отмечает только на миникарте; меч — предмет задания
UNMARKED = {'cache-shrouded-falls': 'G4_4_1', 'quest-knights-sword': 'G1_7', 'cache-hatchery': 'G1_3', 'cache-raided-camp': 'G2_1',
            'cache-priesthood-crypt': 'G3_4', 'cache-supply-room': 'G3_6_1', 'cache-abandoned-ship': 'G4_2_1', 'boss-tidal-cay': 'G4_2_1',
            'cache-impaled-karui': 'G4_7', 'cache-stolen-fineries': 'G5_3_1', 'boss-doryanis-failure': 'G6_3'}


class OneTimePlacesTest(unittest.TestCase):
    """Места кампании 1.0 с добычей один раз на героя. Справочник собирали по 0.5, и до 26.12.2026 шестидесяти пяти таких мест в нём не было."""

    @classmethod
    def setUpClass(cls):
        cls.book, game, _ = landmarks.load(ROOT / 'knowledge' / 'landmarks.json')
        dat = ROOT / 'catalog' / 'sources' / str(game) / 'dat'
        if not cls.book or not dat.is_dir():
            raise unittest.SkipTest('нет справочника или исходных таблиц игры (catalog/sources)')
        cls.tab = lambda _, name: json.loads(gzip.decompress((dat / (name + '.json.gz')).read_bytes()).decode('utf-8'))['columns']

    def test_a_place_is_called_as_on_the_world_map(self):
        """Запись — в зоне своей метки и названа её словами: парой «Русское (English)», а метка, которую русский клиент оставил английской
        («Gnawing Alcove»), — одним английским словом. Метку, которая после подарка зовётся иначе, запись называет вторым именем, а первое,
        которое карта показывает до подарка, — место: «где: Serene Interloper»."""
        pins = self.tab('MapPins')
        said = {k: (ru, en) for k, ru, en in zip(pins['Id'], pins['Name']['ru'], pins['Name']['en'])}
        for pin, rid in PLACES.items():
            rec, (ru, en) = self.book[rid], said[pin]
            if rid == 'quest-kaladi':
                self.assertEqual((ru, en, rec['spot']), ('Serene Interloper',) * 3)
                ru, en = said[pin + 'Done']
            # тайник Рэйфа карта показывает там, где он стоит, а путь к нему начинается в другой зоне
            self.assertEqual(pin.rsplit('_', 1)[0], rec['handout'] if rid == 'quest-rafes-confession' else rec['zone'], rid)
            self.assertEqual(rec['title'].split(': ')[0], en if ru == en else '%s (%s)' % (ru, en), rid)
        self.assertEqual({rid: self.book[rid]['zone'] for rid in UNMARKED}, UNMARKED)

    def test_the_loot_is_called_as_the_game_calls_it(self):
        """Предмет в названии — его имя в таблице предметов игры, на обоих языках: «Алый амулет», а не «багровый»."""
        base, seen = self.tab('BaseItemTypes')['Name'], 0
        known = set(zip(base['ru'], base['en']))
        for rid in [*PLACES.values(), *UNMARKED]:
            title = self.book[rid]['title']
            for word in (title if rid == 'quest-knights-sword' else title.partition(': ')[2]).split(', '):
                m = re.fullmatch(r'(.+) \((.+)\)(?: \d+ уровня| — опыт)?', word)
                self.assertTrue(m or '(' not in word, (rid, word))
                if m:
                    seen += 1
                    self.assertIn(m.groups(), known, rid)
        self.assertGreater(seen, 40)
        self.assertIn(re.fullmatch(r'за дверью, ключ — (.+) \((.+)\)', self.book['cache-supply-room']['spot']).groups(), known)

    def test_the_grave_waits_for_the_sword_and_the_sword_falls_by_chance(self):
        """Могила рыцаря отдаёт сферу за меч, а меч падает с любого монстра той же зоны: без него к могиле не ходят."""
        grave, sword = self.book['quest-knights-grave'], self.book['quest-knights-sword']
        self.assertEqual((grave['needs'], grave['zone'], sword['zone'], sword['random'], 'monsters' in sword),
                         (['quest-knights-sword'], 'G1_7', 'G1_7', True, False))

    def test_the_trunk_waits_for_the_admiral(self):
        """Сундук на «Любезной Марлене» заперт, ключ моряка падает с адмирала той же гавани."""
        trunk, admiral = self.book['cache-the-fair-marylene'], self.book['boss-the-admiral']
        self.assertEqual((trunk['needs'], trunk['zone'], admiral['zone']), (['boss-the-admiral'], 'G5_1', 'G5_1'))
        self.assertIn("(Seafarer's Key)", admiral['title'])

    def test_rafes_stash_is_a_goal_of_the_zone_where_rafe_is(self):
        """Тайник стоит в Водохранилищах, а открывают его после разговора с Рэйфом: он в Подполье, и на маршруте оно позже. На шаге
        Водохранилищ такую цель не взять — она стоит на шаге Подполья и говорит, где награда."""
        rafe = self.book['quest-rafes-confession']
        self.assertEqual((rafe['zone'], rafe['handout'], rafe['spot'].split(' · ')[0]), ('G5_12', 'G5_3_1', 'Makeshift Prison'))
        route = json.loads((ROOT / 'knowledge' / 'campaign.json').read_text(encoding='utf-8'))
        steps = [s.get('zone') for s in route['steps']]
        self.assertLess(steps.index('G5_3_1'), steps.index('G5_12'))
        need = next(g['need'] for g in route['goals'] if g['id'] == 'quest-rafes-confession')
        self.assertEqual(next(s['zone'] for s in route['steps'] if s['id'] == need), 'G5_12')

    def test_essence_is_in_every_zone_the_map_shows_it_in(self):
        pins = self.tab('MapPins')
        there = {re.sub('_Essences?(Done)?$', '', k) for k, en in zip(pins['Id'], pins['Name']['en']) if en in ('Essence', 'Essences')}
        self.assertEqual((set(self.book['mech-essence']['zones']), len(there)), (there, 3))


# Механика — одна запись на механику игры; zones — где её показывает карта мира кампании
ABYSS = {'id': 'mech-abyss', 'kind': 'mechanic', 'zones': ['G1_2', 'G2_5_1'], 'title': 'Бездна (Abyss)', 'group': 'Механики'}


def with_mechanic():
    return dict(marks(), **{'mech-abyss': ABYSS})


class MechanicTest(unittest.TestCase):
    def test_a_mechanic_is_a_record_with_the_zones_where_the_game_shows_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'landmarks.json'
            raw = json.loads(MARKS)
            raw['landmarks'] += [ABYSS, dict(ABYSS, id='mech-bad', zones='G1_2'), dict(ABYSS, id='mech-empty', zones=[])]
            path.write_text(json.dumps(raw, ensure_ascii=False), encoding='utf-8')
            got, _, problems = landmarks.load(path)
        self.assertEqual(got['mech-abyss'], ABYSS)
        self.assertEqual(problems, ['Справочник игры: у записи «mech-bad» поле zones записано не так',
                                    'Справочник игры: у записи «mech-empty» поле zones записано не так'])

    def test_one_mechanic_stands_on_several_steps_by_ref(self):
        links = [{'id': 'abyss-clearfell', 'ref': 'mech-abyss', 'need': 'clearfell'},
                 {'id': 'abyss-maps', 'ref': 'mech-abyss', 'need': 'maps'},
                 {'id': 'mech-abyss', 'need': 'riverbank'}]
        got, problems = landmarks.resolve(links, with_mechanic())
        self.assertEqual(problems, [])
        # у каждой ссылки — своя цель со своим id; зон и ref в цели нет: зоны нужны редактору, ref — только файлу
        self.assertEqual(got, [
            {'id': 'abyss-clearfell', 'kind': 'mechanic', 'title': 'Бездна (Abyss)', 'group': 'Механики', 'need': 'clearfell'},
            {'id': 'abyss-maps', 'kind': 'mechanic', 'title': 'Бездна (Abyss)', 'group': 'Механики', 'need': 'maps'},
            {'id': 'mech-abyss', 'kind': 'mechanic', 'title': 'Бездна (Abyss)', 'group': 'Механики', 'need': 'riverbank'}])
        self.assertTrue(landmarks.is_ref(links[0], with_mechanic()))
        self.assertEqual(landmarks.ref_id(links[0]), 'mech-abyss')

    def test_only_a_mechanic_is_placed_by_ref(self):
        # босс — одна битва в одной зоне: на него ссылаются его id, по ref его на второй шаг не поставить
        got, problems = landmarks.resolve([{'id': 'miller-again', 'ref': 'boss-miller', 'need': 'clearfell'},
                                           {'id': 'abyss-x', 'ref': 'mech-nothing', 'need': 'clearfell'}], with_mechanic())
        self.assertEqual(got, [])
        self.assertEqual(problems, ['Маршрут: цель «miller-again» ссылается на «boss-miller» полем ref — так ставят только механику и восхождение',
                                    'Маршрут: записи «mech-nothing» нет в справочнике игры'])

    def test_a_mechanic_link_is_saved_with_its_ref(self):
        def check(goals):
            problems = []
            return routeplan.check_goals(goals, json.loads(ROUTE), {'riverbank', 'clearfell', 'maps'}, set(), problems,
                                         marks=with_mechanic()), problems

        links = [{'id': 'abyss-clearfell', 'ref': 'mech-abyss', 'need': 'clearfell'},
                 {'id': 'abyss-maps', 'ref': 'mech-abyss', 'need': 'maps'}]
        out, problems = check(links)
        self.assertEqual((problems, out, [list(g) for g in out]), ([], links, [['id', 'ref', 'need']] * 2))
        self.assertEqual(check([{'id': 'abyss-x', 'ref': 'boss-miller', 'need': 'clearfell'}])[1],
                         ['цель шага «Раздувшийся мельник (The Bloated Miller)»: ссылка ref — id механики или восхождения из справочника игры'])
        self.assertEqual(check([{'id': 'abyss-x', 'ref': 'mech-nothing', 'need': 'clearfell'}])[1],
                         ['новая цель: ссылка ref — id механики или восхождения из справочника игры',        # названия у неё нет
                          'цель шага «abyss-x»: такой записи нет в справочнике игры'])
        # факт игры (зоны, название) на ссылке не правится
        self.assertEqual(check([{'id': 'abyss-x', 'ref': 'mech-abyss', 'need': 'clearfell', 'zones': ['G1_1']}])[1],
                         ['цель шага «Бездна (Abyss)»: поле «zones» — факт игры из справочника, в плане он не правится'])
        self.assertEqual(check([{'id': 'abyss-x', 'ref': 'mech-abyss'}])[1], ['цель шага «Бездна (Abyss)»: не назван её шаг'])

    def test_a_mechanic_link_is_one_line_in_the_route_file(self):
        r = json.loads(ROUTE)
        r['goals'].append({'id': 'abyss-clearfell', 'ref': 'mech-abyss', 'need': 'clearfell'})
        out = routeplan.render(ROUTE, {'steps': r['steps'], 'goals': r['goals']})
        self.assertIn('    {"id": "abyss-clearfell", "ref": "mech-abyss", "need": "clearfell"}\n  ]\n', out)
        raw, notes = planfiles.compose({'route': 'r', 'build': 'b'}, json.loads(out), json.loads(test_routeplan.BUILD), with_mechanic())
        self.assertEqual(notes, [])
        self.assertEqual([(g['id'], g.get('kind'), g.get('title')) for g in raw['goals']][-1],
                         ('abyss-clearfell', 'mechanic', 'Бездна (Abyss)'))


class CheckTest(unittest.TestCase):
    def check(self, goals):
        problems = []
        return routeplan.check_goals(goals, json.loads(ROUTE), {'riverbank', 'clearfell', 'after', 'maps'}, set(), problems, marks=marks()), problems

    def test_a_record_of_the_reference_has_no_note_in_the_plan(self):
        """О записи справочника план говорит шаг; ни заметки, ни подсказки у целей шага нет."""
        self.assertEqual(self.check([{'id': 'boss-miller', 'need': 'clearfell', 'note': 'тактика'}])[1],
                         ['цель шага «Раздувшийся мельник (The Bloated Miller)»: поле «note» со страницы не правится'])
        self.assertEqual(self.check([{'id': 'boss-miller', 'need': 'clearfell', 'hint': 'у моста'}])[1],
                         ['цель шага «Раздувшийся мельник (The Bloated Miller)»: поле «hint» со страницы не правится'])

    def test_links_pass_and_only_the_plans_own_words_are_edited(self):
        goals = json.loads(ROUTE)['goals']
        out, problems = self.check(goals)
        self.assertEqual((problems, out, [list(g) for g in out]), ([], goals, [list(g) for g in goals]))
        goals[1].update({'need': 'clearfell', 'from': 'riverbank'})
        goals.append({'id': 'points-una', 'need': 'clearfell'})
        out, problems = self.check(goals)
        self.assertEqual(problems, [])
        self.assertEqual((out[1], out[3]), ({'id': 'boss-miller', 'need': 'clearfell', 'from': 'riverbank'},
                                           {'id': 'points-una', 'need': 'clearfell'}))
        # «о пропущенном боссе не напоминать» (soft) страница не ставит: босс в плане — цель
        self.assertEqual(self.check([{'id': 'boss-miller', 'need': 'clearfell', 'soft': True}])[1],
                         ['цель шага «Раздувшийся мельник (The Bloated Miller)»: поле «soft» со страницы не правится'])

    def test_facts_of_the_game_are_not_edited_in_the_plan(self):
        def bad(rec):
            return self.check(json.loads(ROUTE)['goals'] + [rec])[1]

        self.assertEqual(bad({'id': 'points-una', 'need': 'clearfell', 'reward': 'другая строка'}),
                         ["цель шага «Хижина Уны (Una's Hut): +2 очка»: поле «reward» — факт игры из справочника, в плане он не правится"])
        self.assertEqual(bad({'id': 'points-una', 'need': 'clearfell', 'must': True}),
                         ["цель шага «Хижина Уны (Una's Hut): +2 очка»: поле «must» — факт игры из справочника, в плане он не правится"])
        self.assertEqual(bad({'id': 'points-una'}), ["цель шага «Хижина Уны (Una's Hut): +2 очка»: не назван её шаг"])
        self.assertEqual(bad({'id': 'boss-nobody', 'need': 'clearfell'}), ['цель шага «boss-nobody»: такой записи нет в справочнике игры'])
        # цель со своим названием — цель самого плана: проверяется как раньше
        self.assertEqual(bad({'id': 'hero-9', 'title': '9 уровень героя', 'reach': 9, 'need': 'clearfell'}), [])

    def test_a_link_is_one_line_in_the_route_file(self):
        r = json.loads(ROUTE)
        self.assertEqual(routeplan.render(ROUTE, {'steps': r['steps'], 'goals': r['goals']}), ROUTE)          # знак в знак
        r['goals'].append({'id': 'points-una', 'need': 'clearfell'})
        out = routeplan.render(ROUTE, {'steps': r['steps'], 'goals': r['goals']})
        self.assertIn('    {"id": "boss-beira", "need": "clearfell", "from": "riverbank"},\n    {"id": "points-una", "need": "clearfell"}\n  ]\n', out)


class ServerTest(unittest.TestCase):
    """Справочник через программу: план из трёх частей, каталог настоящий, справочник — свой, во временной папке."""

    def setUp(self):
        import server
        import test_treeplan
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / 'Client.txt').write_text(test_treeplan.LOG, encoding='utf-8')
        (root / 'plan.json').write_text(json.dumps({'version': 2, 'route': 'route.json', 'build': 'build.json'}), encoding='utf-8')
        self.route, self.marks = root / 'route.json', root / 'knowledge' / 'landmarks.json'
        self.route.write_bytes(ROUTE.replace('\n', '\r\n').encode('utf-8'))
        (root / 'build.json').write_bytes(test_routeplan.BUILD.replace('\n', '\r\n').encode('utf-8'))
        self.marks.parent.mkdir()
        # справочник пробы составлен для той версии данных игры, что стоит в каталоге: с другой версией программа
        # просит его сверить (это проверяет последний тест)
        import gamedata
        cat = gamedata.load(server.ROOT / 'catalog' / 'data')
        self.MARKS = MARKS.replace('"game": "0.5.5.9"', '"game": %s' % json.dumps(cat['version'])) if cat else MARKS
        self.marks.write_text(self.MARKS, encoding='utf-8')
        self.app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs', knowledge_dir=root / 'knowledge', backup_dir=root / 'backup')
        with self.app.cond:
            self.app.load_plan()
            self.app.poll_log(initial=True)
            self.app.attach_run()

    def tearDown(self):
        self.tmp.cleanup()

    def test_plan_reads_the_facts_from_the_reference(self):
        if not self.app.catalog or not self.app.catalog.get('stats'):
            self.skipTest('каталог данных игры не собран')
        self.assertEqual(self.app.plan_problems, [])
        view = self.app.view()
        self.assertEqual([(b['id'], b['title'], b['must']) for b in view['bosses']],
                         [('boss-miller', 'Раздувшийся мельник (The Bloated Miller)', True), ('boss-beira', 'Бейра (Beira): +10% к холоду', False)])
        # редактор плана получает справочник (что предлагать шагу) и маршрут как он записан — ссылками
        d = self.app.build_view()
        self.assertEqual(([r['id'] for r in d['landmarks']], d['landmarks'][1]['zone']), (['boss-miller', 'boss-beira', 'points-una'], 'G1_2'))
        self.assertEqual(d['route']['goals'][1:], [{'id': 'boss-miller', 'need': 'riverbank'}, {'id': 'boss-beira', 'need': 'clearfell', 'from': 'riverbank'}])
        # запись справочника берут на шаг: в файле маршрута — одна строка со ссылкой
        r = d['route']
        ok, problems = self.app.save_build({'route': {'steps': r['steps'], 'goals': r['goals'] + [{'id': 'points-una', 'need': 'clearfell'}]}})
        self.assertEqual((ok, problems), (True, []))
        self.assertIn('    {"id": "points-una", "need": "clearfell"}\r\n  ]', self.route.read_bytes().decode('utf-8'))
        self.assertEqual(next(g for g in self.app.plan['goals'] if g['id'] == 'points-una')['title'], "Хижина Уны (Una's Hut): +2 очка")
        # факт игры в плане не правится — отказ, файл цел
        saved = self.route.read_bytes()
        d = self.app.build_view()
        goals = [dict(g, must=True) if g['id'] == 'points-una' else g for g in d['route']['goals']]
        ok, problems = self.app.save_build({'route': {'steps': d['route']['steps'], 'goals': goals}})
        self.assertEqual((ok, self.route.read_bytes() == saved), (False, True))
        self.assertIn('в плане он не правится', problems[0])

    def test_editor_gets_the_options_in_the_page_language(self):
        """Редактору варианты наград приходят и на языке страницы — тем же текстом, что показывает «Игра»."""
        if not self.app.catalog or not self.app.catalog.get('stats'):
            self.skipTest('каталог данных игры не собран')
        text = json.loads(self.MARKS)
        text['landmarks'].append(CHOICE)
        self.marks.write_text(json.dumps(text, ensure_ascii=False), encoding='utf-8')
        os.utime(self.marks, (4102444800, 4102444800))
        with self.app.cond:
            self.assertTrue(self.app.load_plan())
        options = lambda lang: self.app.build_view(lang)['landmarks'][-1]['options']      # noqa: E731
        for code in ('en', 'de', 'tr'):
            got = options(code)
            self.assertEqual([o['title'] for o in got], [o['title'] for o in CHOICE['options']])
            self.assertEqual([o['here'] for o in got], [self.app.names(code).of(o['title']) for o in got])
            self.assertFalse(any(i18n.CYR.search(o['here']) for o in got), got)
        self.assertEqual(options('ru'), CHOICE['options'])

    def test_reference_is_reread_and_its_troubles_are_shown(self):
        if not self.app.catalog or not self.app.catalog.get('stats'):
            self.skipTest('каталог данных игры не собран')
        # справочник поправили — план перечитан без перезапуска
        self.marks.write_text(self.MARKS.replace('Раздувшийся мельник', 'Толстый мельник'), encoding='utf-8')
        os.utime(self.marks, (4102444800, 4102444800))
        with self.app.cond:
            self.assertTrue(self.app.load_plan())
        self.assertEqual(self.app.view()['bosses'][0]['title'], 'Толстый мельник (The Bloated Miller)')
        # записи, на которую ссылается маршрут, в справочнике не стало — об этом сказано, цели нет
        self.marks.write_text(self.MARKS.replace('    {"id": "boss-miller", "kind": "boss", "zone": "G1_1", "title": "Раздувшийся мельник (The Bloated Miller)", "must": true},\n', ''),
                              encoding='utf-8')
        os.utime(self.marks, (4102444801, 4102444801))
        with self.app.cond:
            self.assertTrue(self.app.load_plan())
        self.assertIn('Маршрут: записи «boss-miller» нет в справочнике игры', self.app.plan_problems)
        self.assertEqual([b['id'] for b in self.app.view()['bosses']], ['boss-beira'])
        # справочник составлен для другой версии игры — после обновления игры его сверяют заново
        self.marks.write_text(MARKS.replace('"game": "0.5.5.9"', '"game": "0.4.0"'), encoding='utf-8')
        os.utime(self.marks, (4102444802, 4102444802))
        with self.app.cond:
            self.assertTrue(self.app.load_plan())
        version = self.app.base_catalog['version']
        self.assertEqual('Справочник игры составлен для версии 0.4.0, а данные игры — версии %s: сверьте его' % version in self.app.plan_problems,
                         version != '0.4.0')


if __name__ == '__main__':
    unittest.main()
