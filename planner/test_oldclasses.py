# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Классы предметов прежней версии игры в старом плане (oldclasses.py): Shield 0.5.5 — один из трёх классов щитов 1.0
по роду базы, без рода — все три; у цели без рода — род этапа на её шаге; каталог прежней версии и каталог без правила
classesBefore — план как есть. На настоящем каталоге: названия групп щитов 0.5.5 — группами 1.0, и путь через
программу — план читается переведённым, первая запись в редакторе пишет перевод в файл.
Запуск: python -X utf8 -m unittest planner.test_oldclasses"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import buildplan  # noqa: E402
import gamedata  # noqa: E402
import oldclasses  # noqa: E402
import planlib  # noqa: E402

RULE = {'Shield': ['TowerShield', 'Targe', 'CrestShield']}
THREE = RULE['Shield']
STEPS = [{'id': 'start'}, {'id': 'ascension'}, {'id': 'maps'}]


def base(name, cls, *tags):
    return {'name': name, 'class': cls, 'tags': list(tags) + ['armour']}


def sample(rule=RULE, old=False):
    """Каталог-образец: базы щитов 1.0 (род — метка базы, как в таблицах игры 1.0.0.2), баклер, фокус, скипетр и правило
    classesBefore. old — ещё база класса Shield: каталог прежней версии."""
    bases = {
        't1': base('Splintered Tower Shield', 'TowerShield', 'str_armour', 'shield'),
        't2': base('Golden Shield', 'TowerShield', 'shield'),                                  # база без рода
        't3': base('Golden Flame', 'TowerShield', 'str_int_armour', 'shield', 'demigods'),     # награда — не в счёт
        'r1': base('Hardwood Targe', 'Targe', 'str_dex_armour', 'shield', 'targe'),
        'c1': base('Blazon Crest Shield', 'CrestShield', 'str_int_armour', 'shield', 'crest'),
        'b1': base('Leather Buckler', 'Buckler', 'dex_armour', 'shield', 'buckler'),
        'f1': base('Twig Focus', 'Focus', 'int_armour', 'focus'),
        's1': {'name': 'Rattling Sceptre', 'class': 'Sceptre', 'tags': ['sceptre', 'onehand']}}
    if old:
        bases['o1'] = base('Splintered Tower Shield', 'Shield', 'str_armour', 'shield')
    return {'bases': bases, 'rules': {'classesBefore': rule} if rule is not None else {}}


class RuleTest(unittest.TestCase):
    def test_the_catalogue_says_what_to_translate(self):
        self.assertEqual(oldclasses.table(sample()), RULE)
        # каталог прежней версии (класс Shield в нём есть), без правила, с правилом о классе, которого в нём нет, — нечего
        self.assertEqual(oldclasses.table(sample(old=True)), {})
        self.assertEqual(oldclasses.table(sample(rule=None)), {})
        self.assertEqual(oldclasses.table(sample(rule={'Shield': ['TowerShield', 'Kite']})), {})
        self.assertEqual(oldclasses.table(None), {})

    def test_the_kind_of_the_base_picks_the_class(self):
        cat = sample()
        self.assertEqual([oldclasses.targets(cat, 'Shield', k) for k in ('str_armour', 'str_dex_armour', 'str_int_armour')],
                         [['TowerShield'], ['Targe'], ['CrestShield']])     # награда (Golden Flame, str_int) не в счёт
        # без рода и с родом, которого ни у одного класса нет (баклер в правило не входит), — все три
        self.assertEqual(oldclasses.targets(cat, 'Shield'), THREE)
        self.assertEqual(oldclasses.targets(cat, 'Shield', 'dex_armour'), THREE)
        self.assertEqual(oldclasses.targets(cat, 'Focus', 'int_armour'), [])

    def test_lists_and_descriptions(self):
        cat = sample()
        self.assertEqual(oldclasses.classes(cat, ['Sceptre', 'Shield', 'Focus'], 'str_int_armour'), ['Sceptre', 'CrestShield', 'Focus'])
        self.assertEqual(oldclasses.classes(cat, ['Sceptre', 'Shield', 'Focus']), ['Sceptre'] + THREE + ['Focus'])
        self.assertEqual(oldclasses.classes(cat, ['Shield', 'CrestShield'], 'str_int_armour'), ['CrestShield'])
        same = ['Sceptre', 'Focus']
        self.assertIs(oldclasses.classes(cat, same), same)
        self.assertEqual(oldclasses.spec(cat, 'Shield str_armour'), 'TowerShield str_armour')
        self.assertEqual(oldclasses.spec(cat, 'Shield', 'str_dex_armour'), 'Targe')         # род этапа
        self.assertIsNone(oldclasses.spec(cat, 'Shield'))                                  # одним описанием три не назвать
        self.assertEqual(oldclasses.spec(cat, 'Focus'), 'Focus')


class UpgradeTest(unittest.TestCase):
    BUILD = {
        'slots': [
            {'id': 'weapon', 'name': 'Оружие', 'wear': [{'classes': ['Sceptre']}]},
            {'id': 'offhand', 'name': 'Вторая рука', 'wear': [
                {'classes': ['Sceptre']}, {'from': 'ascension', 'classes': ['Shield'], 'kind': 'str_int_armour'},
                {'from': 'maps', 'classes': ['Shield', 'Focus']}]},
            {'id': 'old', 'name': 'Щит', 'classes': ['Shield', 'Focus'], 'gear': 'Shield str_armour'},     # вид ещё старше
            {'id': 'any', 'name': 'Щит без рода', 'classes': ['Shield'], 'gear': 'Shield'}],
        'stages': [{'id': 's0', 'name': 'Кампания', 'kind': 'int_armour'},
                   {'id': 's1', 'name': 'После восхождения', 'from': 'ascension', 'kind': 'str_int_armour'}],
        'goals': [{'id': 'g1', 'slot': 'offhand', 'title': 'жёлтый щит', 'gear': 'Shield', 'use': 'ascension'},
                  {'id': 'g2', 'slot': 'offhand', 'title': 'щит с карт', 'gear': 'Shield str_dex_armour', 'use': 'maps'},
                  {'id': 'g3', 'slot': 'offhand', 'title': 'щит с начала', 'gear': 'Shield'},
                  {'id': 'g4', 'slot': 'weapon', 'title': 'Скипетры (Sceptre)'}]}

    def test_old_slots_and_goals(self):
        build = copy.deepcopy(self.BUILD)
        new = oldclasses.upgrade(sample(), build, STEPS)
        self.assertEqual(build, self.BUILD)                         # исходный файл не тронут
        slots = {s['id']: s for s in new['slots']}
        self.assertIs(slots['weapon'], build['slots'][0])
        self.assertEqual(slots['offhand']['wear'], [
            {'classes': ['Sceptre']}, {'from': 'ascension', 'classes': ['CrestShield'], 'kind': 'str_int_armour'},
            {'from': 'maps', 'classes': THREE + ['Focus']}])
        # перечень на весь забег — все три; описание базы слота — по своему роду, без рода оно уходит (период берёт перечень)
        self.assertEqual((slots['old']['classes'], slots['old']['gear']), (THREE + ['Focus'], 'TowerShield str_armour'))
        self.assertEqual((slots['any']['classes'], 'gear' in slots['any']), (THREE, False))
        goals = {g['id']: g for g in new['goals']}
        # описание базы цели без рода — по роду этапа на её шаге; у этапа рода, какой бывает у щитов, нет — как было
        self.assertEqual([goals[i].get('gear') for i in ('g1', 'g2', 'g3')], ['CrestShield', 'Targe str_dex_armour', 'Shield'])
        self.assertIs(goals['g4'], build['goals'][3])
        self.assertIs(oldclasses.upgrade(sample(), new, STEPS)['slots'], new['slots'])

    def test_nothing_to_translate(self):
        build = copy.deepcopy(self.BUILD)
        self.assertIs(oldclasses.upgrade(sample(old=True), build, STEPS), build)       # каталог прежней версии
        self.assertIs(oldclasses.upgrade(sample(rule=None), build, STEPS), build)
        plain = {'slots': [], 'goals': [{'id': 'g', 'slot': 'offhand', 'title': 'Гербовый щит (Crest Shield)'}]}
        self.assertIs(oldclasses.upgrade(sample(), plain, STEPS), plain)
        self.assertIs(oldclasses.upgrade(sample(), None, STEPS), None)


CAT = gamedata.load(HERE.parent / 'catalog' / 'data')
REAL = bool(CAT and oldclasses.table(CAT) and CAT.get('stats') and (CAT.get('hands') or {}).get('classes'))
WHY = 'каталог данных игры без трёх классов щитов 1.0 (правило classesBefore, базы catalog/dat_items.py)'
CREST_05 = 'Щиты · Броня / Энергощит (Shield · Armour / Energy Shield)'


@unittest.skipUnless(REAL, WHY)
class GroupTitleTest(unittest.TestCase):
    def test_groups_of_the_old_class(self):
        """Группа рода 0.5.5 — группа класса этого рода в 1.0 (у баз каждого класса щитов 1.0 род один: таблицы игры
        1.0.0.2); приписка остаётся; общее название — название баз, не группа: остаётся как было."""
        self.assertEqual([oldclasses.title(CAT, t) for t in (
            'Щиты · Броня (Shield · Armour)', 'Щиты · Броня / Уклонение (Shield · Armour / Evasion)', CREST_05,
            CREST_05 + ': жёлтый', 'Гербовый щит (Crest Shield)', 'Скипетры (Sceptre)')],
            ['Ростовые щиты (Tower Shield)', 'Тарджеты (Targe)', 'Гербовые щиты (Crest Shield)',
             'Гербовые щиты (Crest Shield): жёлтый', None, None])
        # «Щиты (Shield)» — без рода: одной группой не назвать; род этапа решает (решение ведущей 12.12.2026)
        self.assertIsNone(oldclasses.title(CAT, 'Щиты (Shield)'))
        self.assertEqual(oldclasses.title(CAT, 'Щиты (Shield)', 'str_int_armour'), 'Гербовые щиты (Crest Shield)')
        build = {'slots': [], 'stages': [{'id': 's', 'name': 'Этап', 'kind': 'str_armour'}],
                 'goals': [{'id': 'g', 'slot': 'offhand', 'title': 'Щиты (Shield)'}, {'id': 'h', 'slot': 'offhand', 'title': CREST_05}]}
        self.assertEqual([g['title'] for g in oldclasses.upgrade(CAT, build, STEPS)['goals']],
                         ['Ростовые щиты (Tower Shield)', 'Гербовые щиты (Crest Shield)'])


ROUTE = {'id': 'r', 'steps': [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
                              {'id': 'clearfell', 'zone': 'G1_2', 'name': 'Клирфелл'},
                              {'id': 'maps', 'zone': 'G_Endgame_Town', 'name': 'Выход на карты'}]}
OLD_BUILD = {
    'version': 2, 'title': 'проба 0.5.5',
    'slots': [{'id': 'weapon', 'name': 'Оружие', 'wear': [{'classes': ['Wand']}]},
              {'id': 'offhand', 'name': 'Вторая рука', 'wear': [
                  {'classes': ['Sceptre']}, {'from': 'clearfell', 'classes': ['Shield'], 'kind': 'str_int_armour'}]}],
    'stages': [{'id': 'start', 'name': 'Кампания', 'kind': 'str_int_armour', 'attrs': [],
                'stats': {'order': [], 'sum': ['life'], 'tie': []}}],
    'goals': [{'id': 'w', 'slot': 'weapon', 'title': 'Жезлы (Wand)', 'need': 'riverbank'},
              {'id': 'osc', 'slot': 'offhand', 'title': 'Скипетры (Sceptre)'},
              {'id': 'sh', 'slot': 'offhand', 'title': CREST_05, 'use': 'clearfell', 'need': 'maps'}]}


@unittest.skipUnless(REAL, WHY)
class ProgramTest(unittest.TestCase):
    """План из частей, записанный при 0.5.5 (слоты автора со «Shield», цель-группа щитов рода): программа читает его
    классами 1.0, а первая запись в редакторе пишет перевод в файл."""

    def setUp(self):
        import server
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / 'Client.txt').write_text('', encoding='utf-8')
        (root / 'plan.json').write_text(json.dumps({'version': 2, 'route': 'route.json', 'build': 'build.json'}), encoding='utf-8')
        (root / 'route.json').write_text(json.dumps(ROUTE, ensure_ascii=False), encoding='utf-8')
        self.build = root / 'build.json'
        # файл — в том виде, в каком его пишет сама программа (редактор правит разделы на их местах)
        text = planlib.empty_build(OLD_BUILD['title'], ROUTE['id'])
        self.build.write_text(buildplan.render_sections(text, {k: OLD_BUILD[k] for k in ('slots', 'stages', 'goals')}),
                              encoding='utf-8')
        self.app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs', backup_dir=root / 'backup')
        with self.app.cond:
            self.app.load_plan()

    def tearDown(self):
        self.tmp.cleanup()

    def test_old_plan_reads_itself(self):
        self.assertIsNone(self.app.plan_error)
        self.assertFalse([p for p in self.app.plan_problems if 'Shield' in p])
        off = next(s for s in self.app.plan['slots'] if s['id'] == 'offhand')
        self.assertEqual([(p.get('from'), p['classes'], p.get('kind')) for p in off['wear']],
                         [(None, ['Sceptre'], None), ('clearfell', ['CrestShield'], None)])
        self.assertEqual(next(g for g in self.app.plan['goals'] if g['id'] == 'sh')['title'], 'Гербовые щиты (Crest Shield)')
        found = self.app.build_view('ru').get('findings') or []
        self.assertFalse([f for f in found if 'вместе не надеть' in str(f.get('text'))])

    def test_first_save_writes_the_translation(self):
        parts = self.app.plan_parts()
        self.assertEqual(parts['oldClasses'], {'changed': ['slots', 'goals']})
        self.assertEqual(next(g for g in parts['build']['goals'] if g['id'] == 'sh')['title'], 'Гербовые щиты (Crest Shield)')
        self.assertIn('Shield', self.build.read_text(encoding='utf-8'))          # на диске файл ещё прежний
        with self.app.cond:
            ok, problems = self.app.save_build({'title': 'проба 1.0'})
        self.assertTrue(ok, problems)
        saved = json.loads(self.build.read_text(encoding='utf-8'))
        self.assertEqual((saved['title'], saved['slots']), ('проба 1.0', []))
        # в файле группа — кодом игры: слово «Crest Shield» прежняя программа за группу не примет
        self.assertEqual(next(g for g in saved['goals'] if g['id'] == 'sh')['title'], 'Гербовые щиты (CrestShield)')
        self.assertNotIn('"Shield', self.build.read_text(encoding='utf-8'))
        self.assertNotIn('(Shield', self.build.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
