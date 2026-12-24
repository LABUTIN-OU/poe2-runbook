# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Флаконы и обереги — места плана (работа «Флаконы и обереги», задание 2): готовые статы мест в таблице статов и в
паспорте предмета, три места игры, ячейки оберегов, цели-обереги одного периода (параллельные), ячейка Медальона, версия
файла плана, «Проверка», окно на копию флакона и оберега и «Надеть» — кнопкой и клавишей игры.
Копии — собраны из строк самой игры (русский клиент) по образцу копий вещей; настоящих копий флаконов пока нет (задание 1).
Запуск: python -X utf8 -m unittest planner.test_flaskplaces"""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buildcheck  # noqa: E402
import buildplan  # noqa: E402
import flasks  # noqa: E402
import core  # noqa: E402
import flaskplaces  # noqa: E402
import gamedata  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import places  # noqa: E402
import planlib  # noqa: E402
import server  # noqa: E402
import slotwear  # noqa: E402

ROOT = os.path.dirname(HERE)

LIFE_50 = '''Класс предмета: Флаконы жизни
Редкость: Волшебный
Насыщенный Громадный флакон жизни химика
--------
Восстанавливает 1065 (augmented) здоровья за 5 сек.
Расходует 10 из 105 (augmented) зарядов при использовании
Содержит зарядов: 105
--------
Требуется: Уровень 40
--------
Уровень предмета: 50
--------
{ Префикс "Насыщенный" (Уровень: 1) }
50(46-50)% увеличение объёма восстановления
{ Суффикс "химика" (Уровень: 1) }
40(39-42)% увеличение максимума зарядов
--------
Щёлкните ПКМ, чтобы выпить. Содержит заряды только когда висит на поясе. Пополняется у колодцев или по мере убийства монстров.
'''

LIFE_60 = '''Класс предмета: Флаконы жизни
Редкость: Волшебный
Обильный Громадный флакон жизни запасливого
--------
Восстанавливает 1136 (augmented) здоровья за 5 сек.
Расходует 10 из 111 (augmented) зарядов при использовании
Содержит зарядов: 111
--------
Требуется: Уровень 40
--------
Уровень предмета: 50
--------
{ Префикс "Обильный" (Уровень: 1) }
60(56-60)% увеличение объёма восстановления
{ Суффикс "запасливого" (Уровень: 1) }
48(43-48)% увеличение максимума зарядов
--------
Щёлкните ПКМ, чтобы выпить. Содержит заряды только когда висит на поясе. Пополняется у колодцев или по мере убийства монстров.
'''

MANA_60 = '''Класс предмета: Флаконы маны
Редкость: Волшебный
Обильный Громадный флакон маны
--------
Восстанавливает 296 (augmented) маны за 2 сек.
Расходует 10 из 75 зарядов при использовании
Содержит зарядов: 75
--------
Требуется: Уровень 40
--------
Уровень предмета: 50
--------
{ Префикс "Обильный" (Уровень: 1) }
60(56-60)% увеличение объёма восстановления
--------
Щёлкните ПКМ, чтобы выпить. Содержит заряды только когда висит на поясе. Пополняется у колодцев или по мере убийства монстров.
'''

THAWING_160 = '''Класс предмета: Обереги
Редкость: Волшебный
Целебный Тающий оберег изобилия
--------
Длится 3 сек.
Расходует 40 из 40 зарядов при использовании
Содержит зарядов: 40
--------
Требуется: Уровень 12
--------
Уровень предмета: 50
--------
{ Собственное свойство }
Используется, когда вы получаете заморозку
--------
{ Префикс "Целебный" (Уровень: 1) }
Восстанавливает 160(145-175) здоровья при использовании
{ Суффикс "изобилия" (Уровень: 1) }
47(43-47)% увеличение количества получаемых зарядов
--------
Используется автоматически при определённых условиях. Содержит заряды только когда висит на поясе. Пополняется у колодцев или по мере убийства монстров.
'''

THAWING_98 = '''Класс предмета: Обереги
Редкость: Волшебный
Живительный Тающий оберег бережливости
--------
Длится 3 сек.
Расходует 30 (augmented) из 40 зарядов при использовании
Содержит зарядов: 40
--------
Требуется: Уровень 12
--------
Уровень предмета: 50
--------
{ Собственное свойство }
Используется, когда вы получаете заморозку
--------
{ Префикс "Живительный" (Уровень: 1) }
Восстанавливает 98(85-110) здоровья при использовании
{ Суффикс "бережливости" (Уровень: 1) }
23(21-23)% уменьшение количества используемых зарядов
--------
Используется автоматически при определённых условиях. Содержит заряды только когда висит на поясе. Пополняется у колодцев или по мере убийства монстров.
'''

SILVER = '''Класс предмета: Обереги
Редкость: Волшебный
Стойкий Серебряный оберег запаса
--------
Длится 3 сек.
Расходует 20 из 54 (augmented) зарядов при использовании
Содержит зарядов: 54
--------
Требуется: Уровень 10
--------
Уровень предмета: 50
--------
{ Собственное свойство }
Используется, когда вас ошеломляют
--------
{ Префикс "Стойкий" (Уровень: 1) }
Также дарует 190(170-200) обороны
{ Суффикс "запаса" (Уровень: 1) }
35(31-38)% увеличение максимума зарядов
--------
Используется автоматически при определённых условиях. Содержит заряды только когда висит на поясе. Пополняется у колодцев или по мере убийства монстров.
'''

STONE = '''Класс предмета: Обереги
Редкость: Волшебный
Целебный Каменный оберег бережливости
--------
Длится 3 сек.
Расходует 16 (augmented) из 40 зарядов при использовании
Содержит зарядов: 40
--------
Требуется: Уровень 8
--------
Уровень предмета: 50
--------
{ Собственное свойство }
Используется, когда вас оглушают
--------
{ Префикс "Целебный" (Уровень: 1) }
Восстанавливает 120(105-125) здоровья при использовании
{ Суффикс "бережливости" (Уровень: 1) }
20(18-20)% уменьшение количества используемых зарядов
--------
Используется автоматически при определённых условиях. Содержит заряды только когда висит на поясе. Пополняется у колодцев или по мере убийства монстров.
'''

BELT_2 = '''Класс предмета: Пояса
Редкость: Редкий
Мрачная петля
Длинный ремень
--------
Требуется: Уровень 45
--------
Уровень предмета: 60
--------
{ Собственное свойство — Оберег }
18(15-20)% увеличение длительности эффекта оберега
{ Собственное свойство — Оберег }
Имеет 2(1-2) ячейки для оберегов
--------
{ Префикс "Кобальтовый" (Уровень: 7) — Мана }
+28(25-34) к максимуму маны
{ Префикс "Лакированный" (Уровень: 9) — Защита, Броня }
+30(23-35) к броне
{ Суффикс "йети" (Уровень: 5) — Стихийный, Холод, Сопротивление }
+24(21-25)% к сопротивлению холоду
{ Суффикс "саламандры" (Уровень: 5) — Стихийный, Огонь, Сопротивление }
+23(21-25)% к сопротивлению огню
{ Суффикс "отвергнутого" (Уровень: 4) — Хаос, Сопротивление }
+14(12-15)% к сопротивлению хаосу
'''

BELT_1 = '''Класс предмета: Пояса
Редкость: Редкий
Ветхая петля
Длинный ремень
--------
Требуется: Уровень 45
--------
Уровень предмета: 60
--------
{ Собственное свойство — Оберег }
18(15-20)% увеличение длительности эффекта оберега
{ Собственное свойство — Оберег }
Имеет 1(1-2) ячейку для оберегов
--------
{ Префикс "Кобальтовый" (Уровень: 7) — Мана }
+28(25-34) к максимуму маны
{ Префикс "Лакированный" (Уровень: 9) — Защита, Броня }
+30(23-35) к броне
{ Суффикс "йети" (Уровень: 5) — Стихийный, Холод, Сопротивление }
+24(21-25)% к сопротивлению холоду
{ Суффикс "саламандры" (Уровень: 5) — Стихийный, Огонь, Сопротивление }
+23(21-25)% к сопротивлению огню
{ Суффикс "отвергнутого" (Уровень: 4) — Хаос, Сопротивление }
+14(12-15)% к сопротивлению хаосу
'''


_CAT = []


def catalogue():
    if not _CAT:
        _CAT.append(gamedata.load(os.path.join(ROOT, 'catalog', 'data')))
    return _CAT[0]


def item(text):
    it = itemcopy.parse(text)
    itemcopy.identify(catalogue(), it)
    return it


def flask_copy(cat, base_en, pct=0):
    """Копия флакона базы base_en (русский клиент): белая, а с pct — синяя с префиксом «pct% увеличение объёма
    восстановления» (форма пробы ведущей lagprobe.py): имя, числа подсказки (flasks.of_base), требование уровня."""
    base = flasks.find_base(cat, base_en)
    n = flasks.of_base(cat, base)
    ru = (cat['lang']['ru'].get('bases') or {}).get(base_en) or base_en
    cls = next(w for w, c in cat['lang']['ru']['classes'].items() if c == base['class'])
    what = 'здоровья' if n['kind'] == 'life' else 'маны'
    rec = n['recover'] * (100 + pct) / 100
    assert rec == int(rec), (base_en, pct, rec)
    out = ['Класс предмета: %s' % cls, 'Редкость: %s' % ('Волшебный' if pct else 'Обычный'), ('Насыщенный ' if pct else '') + ru,
           '--------', 'Восстанавливает %d%s %s за %s сек.' % (rec, ' (augmented)' if pct else '', what, n['secs']),
           'Расходует %d из %d зарядов при использовании' % (n['use'], n['charges']), 'Содержит зарядов: %d' % n['charges']]
    if (base.get('level') or 1) > 1:
        out += ['--------', 'Требуется: Уровень %d' % base['level']]
    out += ['--------', 'Уровень предмета: %d' % max(5, base.get('level') or 1)]
    if pct:
        out += ['--------', '{ Префикс "Насыщенный" (Уровень: 1) }', '%d(%d-%d)%% увеличение объёма восстановления' % (pct, pct, pct)]
    out += ['--------', 'Щёлкните ПКМ, чтобы выпить. Содержит заряды только когда висит на поясе. Пополняется у колодцев или '
            'по мере убийства монстров.']
    return '\n'.join(out) + '\n'


def white_copy(cat, base_en):
    """Белая копия флакона базы base_en."""
    return flask_copy(cat, base_en, 0)


# уникальный флакон жизни на «Громадном флаконе жизни» (Gargantuan Life Flask) с сильным свойством: напоминания о базе у
# него нет, окно на белую базу получше о базе молчит
BLOOD = '''Класс предмета: Флаконы жизни
Редкость: Уникальный
Blood of the Warrior
Громадный флакон жизни
--------
Восстанавливает 1065 (augmented) здоровья за 5 сек.
Расходует 10 из 75 зарядов при использовании
Содержит зарядов: 75
--------
Требуется: Уровень 40
--------
Уровень предмета: 52
--------
{ Уникальное свойство }
50% увеличение объёма восстановления
--------
Щёлкните ПКМ, чтобы выпить. Содержит заряды только когда висит на поясе. Пополняется у колодцев или по мере убийства монстров.
'''


def need_flasks(case):
    cat = catalogue()
    if not cat or not any(b.get('flask') for b in (cat.get('bases') or {}).values()):
        case.skipTest('в каталоге нет флаконов (задание 1)')
    return cat


class ReadyStatsTest(unittest.TestCase):
    """Готовые статы мест — в таблице статов каталога (prime), с названиями на всех языках, белые числа баз — свойствами."""

    def test_table_names_and_base_numbers(self):
        cat = need_flasks(self)
        table = cat['stats']['stats']
        for sid in flaskplaces.READY_IDS + (flaskplaces.CELLS,):
            self.assertIn(sid, table)
            self.assertIn(sid, cat['stats']['order'])
            for code, pack in cat['lang'].items():
                self.assertTrue((pack.get('statNames') or {}).get(sid), (code, sid))
        self.assertEqual(cat['lang']['ru']['statNames']['flask_life'][0], 'Восстановление здоровья')
        self.assertEqual(cat['lang']['en']['statNames']['flask_life'][0], 'Life Recovery')
        # «Ячейки для оберегов» — словами игры (строка num_charm_slots без числа)
        self.assertEqual(cat['lang']['ru']['statNames']['charm_slots'][0], 'Ячейки для оберегов')
        self.assertEqual(cat['lang']['en']['statNames']['charm_slots'][0], 'Charm Slots')
        # турецкий клиент игры 1.0 своей строки num_charm_slots не пишет (в слое она английская, gameEnglish), а подпись
        # свойства пояса у него своя (ItemDisplayBeltCharmSlots): название — она, не английская строка
        self.assertEqual(cat['lang']['tr']['statNames']['charm_slots'][0], 'Tılsım Boşlukları')
        # стат из одной строки игры — сама строка
        self.assertEqual(cat['lang']['ru']['statNames']['flask_gain'][0], '#% увеличение количества получаемых зарядов')
        self.assertTrue(table['flask_secs'].get('less'))
        garg = next(b for b in cat['bases'].values() if b.get('name') == 'Gargantuan Life Flask')
        self.assertEqual((garg['props']['flask_life'], garg['props']['flask_secs'], garg['props']['flask_uses']), (710, 5, 7))
        # повторный вызов ничего не добавляет
        n = len(cat['stats']['order'])
        flaskplaces.prime(cat)
        self.assertEqual(len(cat['stats']['order']), n)

    def test_catalogue_without_flasks_is_untouched(self):
        cat = {'stats': {'stats': {'life': {'ids': ['base_maximum_life']}}, 'order': ['life']},
               'bases': {'b': {'name': 'Ring', 'class': 'Ring'}}, 'lang': {'ru': {'statNames': {}}}}
        flaskplaces.prime(cat)
        self.assertEqual(list(cat['stats']['stats']), ['life'])

    def test_passport_of_a_flask_copy(self):
        """Числа подсказки — свойства самого флакона (flasks.numbers задания 1); строки, что уже внутри них, — не «не в
        счёт»."""
        need_flasks(self)
        p = itemstats.passport(catalogue(), item(LIFE_60))
        self.assertEqual((p['stats']['flask_life'], p['stats']['flask_uses'], p['stats']['flask_charges']), (1136, 11, 111))
        self.assertEqual(p['otherLines'], [])
        p = itemstats.passport(catalogue(), item(THAWING_160))
        self.assertEqual((p['stats']['charm_life'], p['stats']['flask_gain'], p['stats']['charm_secs']), (160, 47, 3))
        # пояс: «Имеет 2 ячейки для оберегов» — «Ячейки для оберегов»
        self.assertEqual(itemstats.passport(catalogue(), item(BELT_2))['stats']['charm_slots'], 2)

    def test_measure_of_the_recovery(self):
        """Мера «один лучший аффикс» восстановления — процент лучшей строки на базе этого флакона (own_unit), база —
        белое число базы."""
        cat = need_flasks(self)
        self.assertEqual(herostats.base_value(cat, 'flask_life', item(LIFE_50)), 710)
        self.assertGreater(herostats.own_unit(cat, 'flask_life', [item(LIFE_50)], 50) or 0, 0)


class PlacesTest(unittest.TestCase):
    def test_three_places_in_belt_order(self):
        cat = need_flasks(self)
        self.assertEqual(places.IDS[-3:], ('flask-life', 'charms', 'flask-mana'))
        self.assertEqual(places.GEAR[-1], 'ring2')
        got = {s['id']: s for s in places.derive(cat, [], [{'id': 'a'}])}
        self.assertEqual(got['flask-life']['takes'], ['LifeFlask'])
        self.assertEqual(got['charms']['takes'], ['UtilityFlask'])
        self.assertEqual(got['flask-mana']['takes'], ['ManaFlask'])

    def test_class_groups_are_named_with_the_client_word(self):
        cat = need_flasks(self)
        self.assertEqual(gamedata.group_spec(cat, 'Флаконы жизни (Life Flask)'), 'LifeFlask')
        self.assertEqual(gamedata.group_spec(cat, 'Обереги (Charm)'), 'UtilityFlask')

    def test_cells(self):
        self.assertEqual((flaskplaces.cell_key(2), flaskplaces.cell_of('charms/2'), flaskplaces.cell_of('charms/')), ('charms/2', 2, None))
        self.assertIsNone(flaskplaces.cell_of('belt/'))
        worn = {'charms/2': {'item': {'name': 'b'}}, 'charms/1': {'item': {'name': 'a'}}, 'belt/': {'item': {}}}
        self.assertEqual(list(flaskplaces.worn_cells(worn)), [1, 2])
        self.assertEqual(sorted(flaskplaces.without(worn)), ['belt/'])


STEPS = [{'id': 'a', 'name': 'Шаг А'}, {'id': 'b', 'name': 'Шаг Б'}, {'id': 'c', 'name': 'Шаг В'}]
CHARM_GOALS = [
    {'id': 'thawing', 'slot': 'charms', 'title': 'Тающий оберег (Thawing Charm)', 'need': 'a'},
    {'id': 'silver', 'slot': 'charms', 'title': 'Серебряный оберег (Silver Charm)', 'need': 'b'},
    {'id': 'stone', 'slot': 'charms', 'title': 'Каменный оберег (Stone Charm)', 'need': 'c'},
    {'id': 'thawing2', 'slot': 'charms', 'title': 'Тающий оберег (Thawing Charm)', 'use': 'c', 'need': 'c'},
    {'id': 'silver2', 'slot': 'charms', 'title': 'Серебряный оберег (Silver Charm)', 'use': 'c', 'need': 'c'},
    {'id': 'stone2', 'slot': 'charms', 'title': 'Каменный оберег (Stone Charm)', 'use': 'c', 'need': 'c'},
    {'id': 'dousing2', 'slot': 'charms', 'title': 'Охлаждающий оберег (Dousing Charm)', 'use': 'c', 'need': 'c'},
    {'id': 'medallion', 'title': 'Медальон (Medallion)', 'need': 'b', 'reward': ['local_additional_charm_slots', 'num_charm_slots']},
]


class CharmLineTest(unittest.TestCase):
    def test_editor_shows_when_a_charm_works_in_the_page_language(self):
        """Вкладка «Предметы»: название оберега — пара «Русское (English)» на любой странице (его пишут в план), а строка
        «когда срабатывает» только показана — строкой игры на языке страницы. 23.12.2026 на всех девяти языках стояла
        русская."""
        cat, cls = catalogue(), flaskplaces.CLASS[flaskplaces.CHARMS]
        rows = lambda lang: buildplan.describe_goals(cat, {}, {}, lang=lang)['classBases'][cls]      # noqa: E731
        ru = rows('ru')
        self.assertGreater(len(ru), 10)
        self.assertEqual({r['name']: r['when'] for r in ru}['Тающий оберег (Thawing Charm)'], 'Используется, когда вы получаете заморозку')
        for x in i18n.languages():
            code = x['code']
            if code == i18n.SOURCE:
                continue
            got = rows(code)
            self.assertEqual([dict(r, when='') for r in got], [dict(r, when='') for r in ru], code)
            stats = cat['lang'][code]['stats']
            for r in got:
                key = cat['implicits'][flasks.find_base(cat, gamedata.english(r['name']))['implicits'][0]]['lines'][0]
                self.assertEqual(r['when'], (stats.get(key) or cat['lang']['en']['stats'][key])[0], (code, r['name']))
                self.assertFalse(i18n.CYR.search(r['when']), (code, r['when']))
        self.assertEqual(rows('ru'), ru)          # русская страница после других — снова со своей строкой


class PlanCellsTest(unittest.TestCase):
    def test_periods_cells_and_limit(self):
        cat = need_flasks(self)
        plan = {'steps': STEPS, 'goals': CHARM_GOALS}
        self.assertEqual([g['id'] for g in flaskplaces.period_goals(plan, 1)], ['thawing', 'silver', 'stone'])
        self.assertEqual(len(flaskplaces.period_goals(plan, 2)), 4)
        # пояс — до 2 (неявное свойство пояса), Медальон — с его шага
        self.assertEqual(flaskplaces.plan_cells(cat, plan, 0)[0], 2)
        self.assertEqual(flaskplaces.plan_cells(cat, plan, 1)[0], 3)
        self.assertEqual(flaskplaces.most_at(plan, 0, 2), 4)
        self.assertEqual(flaskplaces.charm_sources(cat, plan)['max'], 3)

    def test_check_more_charms_than_cells(self):
        """«Проверка»: на шаге В план ждёт 4 оберега, а ячеек по плану 3 — замечание у четвёртого, три — кнопками."""
        cat = need_flasks(self)
        plan = {'steps': STEPS, 'goals': CHARM_GOALS, 'slots': [{'id': 'charms', 'name': 'Обереги'}]}
        got = [f for f in buildcheck.flask_findings(cat, plan) if f['kind'] == 'flasks']
        self.assertEqual(len(got), 4)
        self.assertEqual(len({f['text'] for f in got}), 1)
        self.assertEqual(got[0]['text'], '4 оберега вместе не надеть: ячеек по плану — 3')
        self.assertEqual(got[0]['where'], 'шаг «Шаг В»')
        self.assertEqual([f['goal'] for f in got if not f.get('chip')], ['dousing2'])

    def test_check_foreign_base(self):
        cat = need_flasks(self)
        plan = {'steps': STEPS, 'slots': [{'id': 'flask-life', 'name': 'Флакон жизни'}],
                'goals': [{'id': 'x', 'slot': 'flask-life', 'title': 'Возвышенный флакон маны (Transcendent Mana Flask)', 'need': 'a'}]}
        got = buildcheck.flask_findings(cat, plan)
        self.assertEqual([f['goal'] for f in got], ['x'])


class AssignTest(unittest.TestCase):
    """Дополнение 1, пункт 4: какой оберег закрывает какую цель — наибольшее паросочетание (дополняющие пути Куна по порядку
    срока), а не «каждая цель берёт первую подходящую ячейку»."""
    THAW = {'cls_id': 'UtilityFlask', 'base': 'Тающий оберег', 'base_en': 'Thawing Charm'}
    SILVER = {'cls_id': 'UtilityFlask', 'base': 'Серебряный оберег', 'base_en': 'Silver Charm'}
    STONE = {'cls_id': 'UtilityFlask', 'base': 'Каменный оберег', 'base_en': 'Stone Charm'}

    def goal(self, gid, title, group=False):
        return dict({'id': gid, 'title': title}, **({'spec': 'UtilityFlask'} if group else {}))

    def test_group_does_not_take_the_named_charm(self):
        """Проба ведущей на копии плана автора: «Обереги (Charm)» со сроком раньше и «Тающий оберег» позже, надеты Тающий
        (ячейка 1) и Серебряный (ячейка 2) — закрыты обе цели, в любом порядке."""
        any_, thaw = self.goal('p-any', 'Обереги (Charm)', True), self.goal('g-thaw', 'Тающий оберег (Thawing Charm)')
        cells = {1: {'item': self.THAW}, 2: {'item': self.SILVER}}
        self.assertEqual(flaskplaces.assign([any_, thaw], cells, slotwear.fits), {'g-thaw': 1, 'p-any': 2})
        self.assertEqual(flaskplaces.assign([thaw, any_], cells, slotwear.fits), {'g-thaw': 1, 'p-any': 2})

    def test_two_groups_and_a_named_charm(self):
        """Две цели-группы и названный оберег, надеты три оберега — закрыты все три: Тающий достаётся своей цели."""
        goals = [self.goal('any1', 'Обереги (Charm)', True), self.goal('any2', 'Обереги (Charm)', True),
                 self.goal('thaw', 'Тающий оберег (Thawing Charm)')]
        cells = {1: {'item': self.THAW}, 2: {'item': self.SILVER}, 3: {'item': self.STONE}}
        got = flaskplaces.assign(goals, cells, slotwear.fits)
        self.assertEqual(got['thaw'], 1)
        self.assertEqual(sorted(got), ['any1', 'any2', 'thaw'])
        self.assertEqual(len(set(got.values())), 3)

    def test_latest_stays_open_when_not_all_fit(self):
        """Закрыть всех нельзя — открытой остаётся цель с самым поздним сроком (порядок goals — по сроку)."""
        goals = [self.goal('any1', 'Обереги (Charm)', True), self.goal('thaw', 'Тающий оберег (Thawing Charm)'),
                 self.goal('any2', 'Обереги (Charm)', True)]
        cells = {1: {'item': self.THAW}, 2: {'item': self.SILVER}}
        self.assertEqual(flaskplaces.assign(goals, cells, slotwear.fits), {'thaw': 1, 'any1': 2})
        two = [self.goal('t1', 'Тающий оберег (Thawing Charm)'), self.goal('t2', 'Тающий оберег (Thawing Charm)')]
        self.assertEqual(flaskplaces.assign(two, {1: {'item': self.THAW}}, slotwear.fits), {'t1': 1})


class UniqueCellsTest(unittest.TestCase):
    """Дополнение 1: ячейки уникальных — числа карточек в каталоге (uniques[…].charmSlots); в плане уникальная цель места в
    периоде считается своим верхом, уникальный пояс — вместо верха обычного пояса."""

    def test_catalogue_numbers(self):
        cat = need_flasks(self)
        u = cat.get('uniques') or {}
        if not any(r.get('charmSlots') for r in u.values()):
            self.skipTest('в каталоге нет чисел ячеек уникальных (дополнение 1)')
        self.assertEqual(u['Mageblood']['charmSlots'], {'implicit': [1, 3], 'top': 3})
        self.assertEqual(u['Bijouborne']['charmSlots'], {'implicit': [1, 3], 'local': [2, 2], 'top': 5})
        self.assertEqual(u['Pragmatism']['charmSlots'], {'global': [1, 3], 'top': 3})
        belts = [n for n, r in u.items() if r.get('class') == 'Belt']
        self.assertEqual(len(belts), 24)
        self.assertTrue(all((u[n].get('charmSlots') or {}).get('implicit') == [1, 3] for n in belts))
        self.assertEqual(sum(1 for r in u.values() if r.get('charmSlots')), 25)

    def plan(self, belt=None, body=None):
        goals = [dict(g) for g in CHARM_GOALS]
        if belt:
            goals.append({'id': 'belt-u', 'slot': 'belt', 'title': belt, 'need': 'a'})
        if body:
            goals.append({'id': 'body-u', 'slot': 'body', 'title': body, 'need': 'a'})
        return {'steps': STEPS, 'goals': goals, 'slots': [{'id': 'charms', 'name': 'Обереги'}, {'id': 'belt', 'name': 'Пояс'},
                                                          {'id': 'body', 'name': 'Нательный доспех'}]}

    def test_mageblood_example(self):
        """Пример ведущей: «Волшебная кровь», Медальон и 4 оберега — игра даёт до 4 ячеек, «не надеть» нет; обычный пояс —
        по-прежнему до 2, и замечание остаётся."""
        cat = need_flasks(self)
        if not ((cat.get('uniques') or {}).get('Mageblood') or {}).get('charmSlots'):
            self.skipTest('в каталоге нет чисел ячеек уникальных (дополнение 1)')
        plan = self.plan(belt='Волшебная кровь (Mageblood)')
        n, rows = flaskplaces.plan_cells(cat, plan, 2)
        self.assertEqual(n, 4)
        self.assertIn({'what': 'unique', 'goal': 'belt-u', 'title': 'Волшебная кровь (Mageblood)', 'slot': 'belt', 'n': 3, 'at': None},
                      rows)
        self.assertNotIn('belt', [r['what'] for r in rows])
        self.assertEqual([f for f in buildcheck.flask_findings(cat, plan) if f['kind'] == 'flasks'], [])
        plain = self.plan()
        self.assertEqual(flaskplaces.plan_cells(cat, plain, 2)[0], 3)
        self.assertEqual([r for r in flaskplaces.plan_cells(cat, plain, 2)[1] if r['what'] == 'belt'], [{'what': 'belt', 'n': 2}])
        self.assertEqual(len([f for f in buildcheck.flask_findings(cat, plain) if not f.get('chip')]), 1)
        # строка «Ячейки» редактора: «Волшебная кровь (Mageblood) · до 3» — и «Пояс до 2» не пишется: пояс плана — уникальный
        src = flaskplaces.charm_sources(cat, plan)
        self.assertEqual([(r['what'], r.get('title'), r['n']) for r in src['rows']],
                         [('unique', 'Волшебная кровь (Mageblood)', 3), ('reward', 'Медальон (Medallion)', 1)])
        self.assertEqual(src['max'], 4)

    def test_bijouborne_and_pragmatism(self):
        cat = need_flasks(self)
        if not ((cat.get('uniques') or {}).get('Bijouborne') or {}).get('charmSlots'):
            self.skipTest('в каталоге нет чисел ячеек уникальных (дополнение 1)')
        self.assertEqual(flaskplaces.plan_cells(cat, self.plan(belt='Цацконосец (Bijouborne)'), 2)[0], 6)     # 5 + Медальон
        n, rows = flaskplaces.plan_cells(cat, self.plan(body='Прагматизм (Pragmatism)'), 2)
        self.assertEqual(n, 6)                                                              # пояс 2 + 3 + Медальон
        self.assertIn('body', [r.get('slot') for r in rows if r['what'] == 'unique'])


class FileVersionTest(unittest.TestCase):
    def test_flask_places_need_version_8(self):
        base = {'stages': [{'id': 's', 'stats': {'order': [], 'sum': ['res_fire'], 'tie': []}}], 'goals': []}
        self.assertLess(planlib.file_version(json.dumps(base), ready=frozenset({'res_fire'})), 8)
        with_goal = dict(base, goals=[{'id': 'g', 'slot': 'charms', 'title': 'Тающий оберег (Thawing Charm)'}])
        self.assertEqual(planlib.file_version(json.dumps(with_goal), ready=frozenset({'res_fire'})), 8)
        with_list = dict(base, stages=[dict(base['stages'][0], slotStats={'flask-life': {'order': ['flask_life'], 'sum': [], 'tie': []}})])
        self.assertEqual(planlib.file_version(json.dumps(with_list), ready=frozenset({'res_fire'})), 8)
        with_stat = dict(base, stages=[dict(base['stages'][0], stats={'order': [], 'sum': ['charm_slots'], 'tie': []})])
        self.assertEqual(planlib.file_version(json.dumps(with_stat), ready=frozenset({'res_fire'})), 8)
        self.assertEqual(planlib.NEWEST, 9)     # 9 — место «Монеты» (работа «Монеты Просперо»)


LOG = [
    '2026/11/11 20:07:03 1 a [DEBUG Client 1] Generating level 1 area "G1_1" with seed 1',
    '2026/11/11 20:07:03 1 a [INFO Client 1] [SCENE] Set Source [Берег реки]',
    '2026/11/11 20:08:00 1 a [INFO Client 1] : Проба (Чародейка) достигает 2 уровня',
    '2026/11/11 20:09:00 1 a [INFO Client 1] : Проба (Чародейка) достигает 50 уровня',
    '2026/11/11 20:10:55 1 a [DEBUG Client 1] Generating level 2 area "G1_2" with seed 5',
    '2026/11/11 20:10:56 1 a [INFO Client 1] [SCENE] Set Source [Клирфелл]']


def log_at(zone, hero=90):
    """Лог пробы: герой достигает hero уровня, лучшая зона — zone (как в пробе ведущей lagprobe.py)."""
    return LOG[:3] + ['2026/11/11 20:09:00 1 a [INFO Client 1] : Проба (Чародейка) достигает %d уровня' % hero] + LOG[4:] + [
        '2026/11/11 20:20:00 1 a [DEBUG Client 1] Generating level %d area "G4_1_1" with seed 7' % zone,
        '2026/11/11 20:20:01 1 a [INFO Client 1] [SCENE] Set Source [Остров Рода]']


APP_STEPS = [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'}, {'id': 'clearfell', 'zone': 'G1_2', 'name': 'Клирфелл'},
             {'id': 'grelwood', 'zone': 'G1_4', 'name': 'Грельвуд'}]


class AppFlaskTest(unittest.TestCase):
    """Путь пробы на программе: копия → окно → «Надеть» (кнопкой и клавишей игры) → «Игра» — на флаконе жизни, флаконе маны
    и обереге в пустую ячейку; правила оберегов (такой же базы, «ПОЗЖЕ», пояс с меньшим числом ячеек)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.log, self.plan, self.runs = root / 'Client.txt', root / 'plan.json', root / 'runs'
        plan = {'steps': APP_STEPS,
                'stages': [{'id': 'all', 'name': 'Общий', 'tree': 'none', 'kind': 'int_armour',
                            'stats': {'order': [], 'sum': ['res_fire', 'charm_slots'], 'tie': []},
                            'slotStats': {'flask-life': {'order': ['flask_life'], 'sum': ['flask_uses'], 'tie': []},
                                          'charms': {'order': ['charm_life'], 'sum': ['charm_guard', 'charm_secs'], 'tie': []}}}],
                'tree': {'phases': [{'id': 'none', 'name': 'Без узлов', 'nodes': []}]},
                'goals': [{'id': 'life', 'slot': 'flask-life', 'title': 'Флаконы жизни (Life Flask)', 'need': 'clearfell'},
                          {'id': 'mana', 'slot': 'flask-mana', 'title': 'Флаконы маны (Mana Flask)', 'need': 'clearfell'},
                          {'id': 'thawing', 'slot': 'charms', 'title': 'Тающий оберег (Thawing Charm)', 'need': 'clearfell'},
                          {'id': 'silver', 'slot': 'charms', 'title': 'Серебряный оберег (Silver Charm)', 'need': 'clearfell'},
                          {'id': 'stone', 'slot': 'charms', 'title': 'Каменный оберег (Stone Charm)', 'need': 'grelwood'}]}
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        self.log.write_text('\n'.join(LOG) + '\n', encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def start(self):
        app = server.App(self.log, self.plan, self.runs)
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        need_flasks(self)
        if not any(s.get('id') == 'charms' for s in app.plan.get('slots') or ()):
            self.skipTest('мест флаконов нет')
        return app

    def copy(self, app, text, ts):
        # ответ, который ждёт счёта пути крафта (задание 34), приходит не сразу: копия «pending», пока счёт идёт
        self.assertTrue(app.take_copy(text, ts=ts))
        t0 = time.time()
        while True:
            with app.cond:
                cp = app.view(bosses=False)['copy']
            if not cp.get('pending') or time.time() - t0 > 120:
                return cp
            time.sleep(0.05)

    def wear(self, app):
        with app.cond:
            cp = app.view(bosses=False)['copy']
            return app.wear({'row': cp['pick']})

    def test_flasks_by_button_and_by_key(self):
        app = self.start()
        cp = self.copy(app, LIFE_50, 100.0)
        self.assertEqual((cp['pick'], cp['answer']['kind'], cp['answer']['why']), ('slot:flask-life:', 'wear', 'слот пуст'))
        self.assertTrue(self.wear(app))
        cp = self.copy(app, LIFE_60, 200.0)
        self.assertEqual(cp['answer']['kind'], 'wear')
        row = next(r for r in cp['rows'] if r['row'] == cp['pick'])
        self.assertEqual([(ln['id'], ln['now'], ln['new']) for ln in row['st']['lines']],
                         [('flask_life', 1065, 1136), ('flask_uses', 10, 11)])
        # флакон маны — клавишей игры: первое нажатие — копия, второе — «Надеть»
        self.assertTrue(app.hotkey_item(MANA_60, now=300.0))
        self.assertTrue(app.hotkey_item(MANA_60, now=300.0 + server.SAME_GUARD + 1))
        with app.cond:
            v = app.view(bosses=False)
        self.assertIn('flask-mana/', app.run.worn)
        held = {h['slot']: h for h in v['holders'] if h.get('slot')}
        self.assertEqual(held['flask-life']['state'], 'done')         # цель-группа «Флаконы жизни» закрыта надетым
        self.assertEqual(held['flask-mana']['state'], 'done')

    def test_charms_cells_and_belt(self):
        app = self.start()
        # ячеек ещё нет: «ПОЗЖЕ», надеть некуда
        cp = self.copy(app, THAWING_160, 100.0)
        self.assertEqual((cp['answer']['kind'], [r['row'] for r in cp['rows']]), ('later', ['charm:']))
        self.assertFalse(cp['rows'][0]['keep'])
        # пояс с 1 ячейкой
        self.copy(app, BELT_1, 150.0)
        self.assertTrue(self.wear(app))
        cp = self.copy(app, THAWING_160, 200.0)
        self.assertEqual((cp['pick'], cp['answer']['kind'], cp['answer']['why']), ('charm:1', 'wear', 'в пустую ячейку 1'))
        # клавишей игры — «Надеть» в ячейку 1
        self.assertTrue(app.hotkey_item(THAWING_160, now=200.0 + server.SAME_GUARD + 1))
        self.assertIn('charms/1', app.run.worn)
        with app.cond:
            v = app.view(bosses=False)
        self.assertEqual(v['charms']['fit'], {'thawing': 1})
        # ячеек столько, сколько оберегов хочет период (3), закрытые — словом, что их откроет
        self.assertEqual([(t['n'], bool(t['item']), t['open']) for t in v['charms']['tiles']],
                         [(1, True, True), (2, False, False), (3, False, False)])
        self.assertIn('пояс с 2 ячейками', v['charms']['tiles'][1]['why'])
        # такой же базы слабее — «НЕ ЛУЧШЕ · такой же в ячейке 1 лучше»
        cp = self.copy(app, THAWING_98, 300.0)
        self.assertEqual((cp['answer']['kind'], cp['answer']['why']), ('notbetter', 'такой же в ячейке 1 лучше'))
        # ячейки заняты оберегами плана, срок этого не раньше — «ПОЗЖЕ», F2 тусклая, «вместо» — самый поздний по сроку
        cp = self.copy(app, SILVER, 400.0)
        self.assertEqual(cp['answer']['kind'], 'later')
        self.assertTrue(cp['answer'].get('dim'))
        self.assertIn('пустой ячейки нет', cp['answer']['why'])
        # пояс с 2 ячейками: «Ячейки для оберегов» 1 → 2 (предел — обереги плана)
        cp = self.copy(app, BELT_2, 500.0)
        row = next(r for r in cp['rows'] if r['row'] == cp['pick'])
        cells = next(ln for ln in row['st']['lines'] if ln['id'] == 'charm_slots')
        self.assertEqual((cells['hero'], cells['heroNew'], cells['limit']), (1, 2, 3))
        self.assertTrue(self.wear(app))
        cp = self.copy(app, SILVER, 600.0)
        self.assertEqual((cp['pick'], cp['answer']['why']), ('charm:2', 'в пустую ячейку 2'))
        self.assertTrue(self.wear(app))
        # обратно пояс с 1 ячейкой: оберег ячейки 2 уходит
        cp = self.copy(app, BELT_1, 700.0)
        row = next(r for r in cp['rows'] if r['row'] == cp['pick'])
        self.assertIn('уйдёт: Стойкий Серебряный оберег запаса · ячейка 2', [o['text'] for o in row['answer']['offs']])
        self.assertTrue(self.wear(app))
        self.assertNotIn('charms/2', app.run.worn)
        self.assertIn('charms/1', app.run.worn)
        # «Снять» в карточке ячейки
        with app.cond:
            self.assertTrue(app.wear({'forget': 'charms/1'}))
        self.assertNotIn('charms/1', app.run.worn)

    def test_weaker_of_two_charms_outside_the_plan(self):
        """Обе ячейки заняты оберегами не из плана: окно встаёт на ту, где новый даёт больше (слабее надетый), — в каком
        порядке их ни надели; обе ячейки остаются на выбор."""
        app = self.start()
        ru = app.catalog['lang']['ru']['bases']
        other = lambda text, base: text.replace('Тающий оберег', ru[base])       # noqa: E731
        strong, weak = other(THAWING_160, 'Ruby Charm'), other(THAWING_98, 'Sapphire Charm')
        for n, pair in enumerate(((strong, weak), (weak, strong))):
            ts = 1000.0 * (n + 1)
            self.copy(app, BELT_2, ts)
            self.wear(app)
            for k in ('charms/1', 'charms/2'):
                if k in app.run.worn:
                    with app.cond:
                        self.assertTrue(app.wear({'forget': k}))
            for i, text in enumerate(pair):
                cp = self.copy(app, text, ts + 100 * (i + 1))
                self.assertEqual((cp['pick'], cp['answer']['kind']), ('charm:%d' % (i + 1), 'notbetter'))     # в плане такого нет
                self.assertTrue(self.wear(app))
            cp = self.copy(app, THAWING_160, ts + 500)
            rows = {r['row']: r['verdict'] for r in cp['rows']}
            weak_row = 'charm:%d' % (2 - n)
            self.assertEqual(sorted(rows), ['charm:1', 'charm:2'])
            self.assertEqual([r for r, v in rows.items() if v == 'better'], [weak_row])
            self.assertEqual((cp['pick'], cp['answer']['kind']), (weak_row, 'wear'))

    def answers(self, goals, first, second, new):
        """Что окно говорит об обереге new каждой ячейке, когда надеты first (ячейка 1) и second (ячейка 2; None — пусто):
        {N: (вид ответа, причина)} и строка окна. goals — цели-обереги плана вместо обычных (None — обычные)."""
        self.runs = Path(self.tmp.name) / ('runs-%d' % len(os.listdir(self.tmp.name)))      # свой забег на случай
        if goals is not None:
            data = json.loads(self.plan.read_text(encoding='utf-8'))
            data['goals'] = [g for g in data['goals'] if g.get('slot') != 'charms'] + [
                {'id': gid, 'slot': 'charms', 'title': title, 'need': need} for gid, title, need in goals]
            self.plan.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        app = self.start()
        for ts, text, row in ((100.0, BELT_2, None), (200.0, first, 'charm:1'), (300.0, second, 'charm:2')):
            if text:
                cp = self.copy(app, text, ts)
                with app.cond:
                    self.assertTrue(app.wear({'row': row or cp['pick']}))
        with app.cond:
            app.copy_pick = None
        cp = self.copy(app, new, 400.0)
        return {r['cell']['n']: (r['answer']['kind'], r['answer']['why']) for r in cp['rows']}, cp['pick']

    def ruby(self, text):
        """Тот же оберег другой базы — «Оберег с рубином»: целью плана он не назван."""
        ru = need_flasks(self)['lang']['ru']['bases']
        return text.replace(ru['Thawing Charm'], ru['Ruby Charm'])

    def test_goal_closed_by_the_other_cell(self):
        """Цель «Тающий оберег» закрыл оберег в ячейке 1: второму такому ячейка 2 не «не из плана» и не «нужен раньше» — плану
        он не нужен. То же правило, что у монет (test_coins)."""
        ruby, same = self.ruby, ('notbetter', 'такой же в ячейке 1 лучше')
        # слабее надетого: в ячейке 2 — не из плана, потом — оберег плана к шагу позже
        for second in (ruby(THAWING_98), STONE):
            self.assertEqual(self.answers(None, THAWING_160, second, THAWING_98), ({1: same, 2: same}, 'charm:1'))
        # лучше надетого: его ячейка — «лучше надетого»; рядом с оберегом не из плана — мера списка, оберег плана не вытесняет
        better, worse = ('wear', 'лучше надетого'), ('notbetter', 'не лучше надетого')
        self.assertEqual(self.answers(None, THAWING_98, ruby(THAWING_98), THAWING_160), ({1: better, 2: better}, 'charm:1'))
        self.assertEqual(self.answers(None, THAWING_98, ruby(THAWING_160), THAWING_160), ({1: better, 2: worse}, 'charm:1'))
        self.assertEqual(self.answers(None, THAWING_98, STONE, THAWING_160),
                         ({1: better, 2: ('later', 'пустой ячейки нет')}, 'charm:1'))
        # в пустую ячейку второй такой же — по-прежнему «надеть»
        self.assertEqual(self.answers(None, THAWING_160, None, THAWING_98),
                         ({1: same, 2: ('wear', 'в пустую ячейку 2')}, 'charm:1'))

    def test_group_goal_closed_by_another_charm(self):
        """Цель «Обереги (Charm)» закрыл Серебряный в ячейке 1. Тающий ей тоже подходит, но она уже закрыта: оберег не из
        плана в ячейке 2 он меняет по мере списка, а оберег другой цели — никогда."""
        ruby, group = self.ruby, [('p-any', 'Обереги (Charm)', 'clearfell')]
        got, pick = self.answers(group, SILVER, ruby(THAWING_98), THAWING_160)
        self.assertEqual((pick, got[2]), ('charm:2', ('wear', 'лучше надетого')))
        got, pick = self.answers(group, SILVER, ruby(THAWING_160), THAWING_98)
        self.assertEqual((pick, got[2]), ('charm:2', ('notbetter', 'не лучше надетого')))
        both = group + [('g-thaw', 'Тающий оберег (Thawing Charm)', 'grelwood')]
        got, pick = self.answers(both, SILVER, THAWING_98, ruby(THAWING_160))
        self.assertEqual(got, {n: ('later', 'пустой ячейки нет') for n in (1, 2)})

    def test_group_goal_and_named_charm_on_the_page(self):
        """Пункт 4 на программе: цель «Обереги (Charm)» к «Клирфелл» и «Тающий оберег» к «Грельвуд», надеты Тающий (ячейка 1)
        и Серебряный (ячейка 2) — на «Игре» закрыты обе цели."""
        data = json.loads(self.plan.read_text(encoding='utf-8'))
        data['goals'] = [g for g in data['goals'] if g.get('slot') != 'charms'] + [
            {'id': 'p-any', 'slot': 'charms', 'title': 'Обереги (Charm)', 'need': 'clearfell'},
            {'id': 'g-thaw', 'slot': 'charms', 'title': 'Тающий оберег (Thawing Charm)', 'need': 'grelwood'}]
        self.plan.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        app = self.start()
        self.copy(app, BELT_2, 100.0)
        self.assertTrue(self.wear(app))
        for ts, text in ((200.0, THAWING_160), (300.0, SILVER)):
            self.copy(app, text, ts)
            self.assertTrue(self.wear(app))
        self.assertEqual(sorted(k for k in app.run.worn if k.startswith('charms/')), ['charms/1', 'charms/2'])
        with app.cond:
            v = app.view(bosses=False)
        self.assertEqual(v['charms']['fit'], {'g-thaw': 1, 'p-any': 2})
        self.assertEqual({g['id']: g['status'] for g in v['charms']['goals']}, {'p-any': 2, 'g-thaw': 2})

    def test_opener_names_the_unique_belt(self):
        """«откроет …» — тем же счётом, что ячейки плана: пояс плана — «Волшебная кровь», на герое обычный с одной ячейкой —
        закрытая ячейка и «ПОЗЖЕ» называют «Волшебную кровь»."""
        data = json.loads(self.plan.read_text(encoding='utf-8'))
        data['goals'].append({'id': 'mageblood', 'slot': 'belt', 'title': 'Волшебная кровь (Mageblood)', 'need': 'grelwood'})
        self.plan.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        app = self.start()
        if not ((app.catalog.get('uniques') or {}).get('Mageblood') or {}).get('charmSlots'):
            self.skipTest('в каталоге нет чисел ячеек уникальных (дополнение 1)')
        self.copy(app, BELT_1, 100.0)
        self.assertTrue(self.wear(app))
        self.copy(app, THAWING_160, 200.0)
        self.assertTrue(self.wear(app))
        cp = self.copy(app, SILVER, 300.0)
        self.assertEqual(cp['answer']['kind'], 'later')
        self.assertIn('откроет «Волшебная кровь (Mageblood)»', cp['answer']['why'])
        with app.cond:
            v = app.view(bosses=False)
        self.assertEqual(v['charms']['tiles'][1]['why'], 'откроет «Волшебная кровь (Mageblood)»')

    def lag(self, app, slot='flask-life'):
        with app.cond:
            v = app.view(bosses=False)
        return next(h for h in v['holders'] if h.get('slot') == slot).get('lag')

    def case_app(self, i, worn, pct, zone, hero=90):
        """Свой герой на пример: лучшая зона zone, уровень hero, надет флакон базы worn с префиксом pct% (свои забеги)."""
        self.runs = Path(self.tmp.name) / ('runs-%d' % i)
        self.log.write_text('\n'.join(log_at(zone, hero)) + '\n', encoding='utf-8')
        app = self.start()
        self.copy(app, flask_copy(app.catalog, worn, pct), 100.0)
        self.assertTrue(self.wear(app))
        return app

    def window_counts(self, app, cls, zone, hero, ts=1000.0):
        """Одна мера с окном: базы класса места, что падают сейчас и надеваются, на белую копию которых окно отвечает
        «НАДЕТЬ» или «ОСТАВИТЬ · как база: …», — {английское имя базы}; said — что окно сказало про каждую: (вид ответа,
        причина). «ОСТАВИТЬ · как база» — ровно тогда, когда сравнение считает «как база — лучше» (basis)."""
        got, said = set(), {}
        for bid, b in sorted(app.catalog['bases'].items(), key=lambda kv: kv[1].get('level') or 1):
            lv = b.get('level') or 1
            if b.get('class') != cls or not b.get('flask') or flaskplaces.is_unique_base(bid) \
                    or lv > zone + core.DROP_ABOVE or lv > hero:
                continue
            ts += 1
            cp = self.copy(app, white_copy(app.catalog, b['name']), ts)
            row = next(r for r in cp['rows'] if r['row'] == cp['pick'])
            kind, why = cp['answer']['kind'], cp['answer'].get('why') or ''
            said[b['name']] = (kind, why)
            by_base = kind == 'keep' and why.startswith('как база:')
            self.assertEqual(by_base, kind != 'wear' and (row.get('st') or {}).get('basis') == 'better', (b['name'], kind, why))
            if kind == 'wear' or by_base:
                got.add(b['name'])
        return got, said

    def test_sheet6_by_base_lead_examples(self):
        """Дополнение 2 (ответ автора «По базе»): плитка отстаёт на базы, что падают сейчас и надеваются, если окно на их
        белую копию отвечает «НАДЕТЬ» или пишет «как база — лучше»; строка «лучше» — числа база против базы. Примеры
        ведущей, надет флакон жизни +50% (форма её пробы lagprobe.py, герой 90 уровня); сильный префикс базу не гасит,
        порог заметной разницы остаётся (Совершенный после Возвышенного, +9,5%, не в счёт). В каждом примере плитка
        считает ровно те базы, что окно называет «НАДЕТЬ» или «как база — лучше»."""
        cases = [  # надето: база, префикс %, лучшая зона → полосок, «лучше» (база, числа), «позже» (база, с какой)
            ('Grand Life Flask', 50, 25, 1, 'Giant Life Flask', '260 → 340', 'Colossal Life Flask', 'с зоны 28'),
            ('Colossal Life Flask', 50, 42, 1, 'Gargantuan Life Flask', '450 → 710', 'Transcendent Life Flask', 'с зоны 48'),
            ('Colossal Life Flask', 50, 48, 2, 'Transcendent Life Flask', '450 → 840', 'Ultimate Life Flask', 'с зоны 58'),
            ('Gargantuan Life Flask', 50, 52, 1, 'Transcendent Life Flask', '710 → 840', 'Ultimate Life Flask', 'с зоны 58'),
            ('Transcendent Life Flask', 50, 62, 0, None, None, None, None),
            ('Colossal Life Flask', 0, 42, 1, 'Gargantuan Life Flask', '450 → 710', 'Transcendent Life Flask', 'с зоны 48')]
        for i, (worn, pct, zone, n, best, nums, later, since) in enumerate(cases):
            with self.subTest(worn=worn, pct=pct, zone=zone):
                app = self.case_app(i, worn, pct, zone)
                cat = app.catalog
                lag = self.lag(app)
                self.assertEqual(lag, {
                    'n': n,
                    'best': best and {'title': gamedata.base_title(cat, best),
                                      'sub': 'как база: восстановление здоровья ' + nums},
                    'later': later and {'title': gamedata.base_title(cat, later), 'since': since}})
                got, said = self.window_counts(app, 'LifeFlask', zone, 90)
                self.assertEqual(len(got), n, said)
                if best:
                    self.assertIn(best, got, said)
                    if said[best][0] == 'keep':           # та же строка, что у плитки
                        self.assertEqual(said[best][1], lag['best']['sub'])
                # «ОСТАВИТЬ · как база» — числа баз белыми: надетой и найденной
                rec = lambda en: flasks.of_base(cat, flasks.find_base(cat, en))['recover']   # noqa: E731
                for name in got:
                    if said[name][0] == 'keep':
                        self.assertEqual(said[name][1], 'как база: восстановление здоровья %d → %d' % (rec(worn), rec(name)))

    def test_sheet6_window_keep_by_base_level(self):
        """Окно по базе, а надеть пока нельзя: герой 49 уровня, зона 52, надет «Громадный» +50% (1065); белый «Возвышенный»
        (840, уровень 50): не лучше надетого, но лучше базой — «ОСТАВИТЬ · как база: восстановление здоровья 710 → 840 ·
        надеть пока нельзя». Плитка его не считает (герою ещё не надеть): серым «позже · Возвышенный · с 50 уровня»."""
        app = self.case_app(0, 'Gargantuan Life Flask', 50, 52, hero=49)
        lag = self.lag(app)
        self.assertEqual((lag['n'], lag['best'], lag['later']), (0, None, {
            'title': 'Возвышенный флакон жизни (Transcendent Life Flask)', 'since': 'с 50 уровня'}))
        cp = self.copy(app, white_copy(app.catalog, 'Transcendent Life Flask'), 200.0)
        self.assertEqual((cp['answer']['kind'], cp['answer']['why']),
                         ('keep', 'как база: восстановление здоровья 710 → 840 · надеть пока нельзя'))

    def test_sheet6_lagging_flask(self):
        """Лист 6: надет белый «Малый флакон жизни», зоны героя до 2 — падают базы до 4: «Средний» лучше — отстаёт на 1;
        строка «лучше · Средний · как база: восстановление здоровья 50 → 90», серым «позже · Большой · с зоны 8». Одна мера
        с окном: каждая база, которую плитка считает, на своей белой копии — «НАДЕТЬ» (у белого надетого — как прежде)."""
        app = self.start()
        cat = app.catalog
        self.copy(app, white_copy(cat, 'Lesser Life Flask'), 100.0)
        self.assertTrue(self.wear(app))
        lag = self.lag(app)
        self.assertEqual(lag['n'], 1)
        self.assertEqual(lag['best'], {'title': 'Средний флакон жизни (Medium Life Flask)',
                                       'sub': 'как база: восстановление здоровья 50 → 90'})
        self.assertEqual(lag['later'], {'title': 'Большой флакон жизни (Greater Life Flask)', 'since': 'с зоны 8'})
        counted = [b['name'] for bid, b in cat['bases'].items() if b.get('class') == 'LifeFlask' and (b.get('level') or 1) <= 4
                   and b['name'] != 'Lesser Life Flask']
        self.assertEqual(counted, ['Medium Life Flask'])
        for k, name in enumerate(counted):
            cp = self.copy(app, white_copy(cat, name), 200.0 + k)
            self.assertEqual((cp['pick'], cp['answer']['kind']), ('slot:flask-life:', 'wear'), name)
        # база, которую называет цель плана, — значком цели, строкой не называется (в счёт идёт)
        data = json.loads(self.plan.read_text(encoding='utf-8'))
        data['goals'].append({'id': 'medium', 'slot': 'flask-life', 'title': 'Средний флакон жизни (Medium Life Flask)',
                              'need': 'grelwood'})
        self.plan.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        with app.cond:
            app.load_plan()
        lag = self.lag(app)
        self.assertEqual((lag['n'], lag['best']), (1, None))

    def test_sheet6_later_unique_and_no_list(self):
        """Надет «Громадный» с 50% (1065), зоны до 2: в счёт нечего — ни строки «лучше», ни полосок; «позже» — «Возвышенный»
        (как база 710 → 840), с зоны 48. Надет уникальный флакон — напоминания нет: уникальный берут не за базу. У «Флакона
        маны» своего списка нет — напоминания нет. «Бледный флакон» — база уникального, не в счёт."""
        app = self.start()
        self.copy(app, LIFE_50, 100.0)
        self.assertTrue(self.wear(app))
        self.assertEqual(self.lag(app), {'n': 0, 'best': None, 'later': {
            'title': 'Возвышенный флакон жизни (Transcendent Life Flask)', 'since': 'с зоны 48'}})
        self.copy(app, BLOOD, 150.0)
        self.assertTrue(self.wear(app))
        self.assertEqual((app.run.worn.get('flask-life/') or {}).get('item', {}).get('rarity'), 'unique')
        self.assertIsNone(self.lag(app))
        # окно на белый «Возвышенный» (840 против 1065; базой было бы 710 → 840): надет уникальный — о базе не говорит:
        # «как база» против уникального сравнение не считает (у уникального нет ступени вложенного, herostats.INVESTED),
        # и ответ окна уникальный надетый исключает сам — как плитка
        cp = self.copy(app, white_copy(app.catalog, 'Transcendent Life Flask'), 160.0)
        self.assertEqual((cp['answer']['kind'], cp['answer']['why']), ('notbetter', 'хуже надетого'))
        self.copy(app, MANA_60, 200.0)
        self.assertTrue(self.wear(app))
        self.assertIsNone(self.lag(app, 'flask-mana'))
        self.assertTrue(flaskplaces.is_unique_base('Flasks/FourFlaskManaUnique1'))
        self.assertFalse(flaskplaces.is_unique_base('Flasks/FourFlaskMana9'))

    def test_sheet6_mana_equal_base(self):
        """Мана, свой список места: надет белый «Огромный флакон маны», зона 32 — «Великий» (165 = 165) не в счёт: окно на
        его белую копию — не «НАДЕТЬ» и не «как база — лучше»."""
        data = json.loads(self.plan.read_text(encoding='utf-8'))
        data['stages'][0]['slotStats']['flask-mana'] = {'order': ['flask_mana'], 'sum': ['flask_uses'], 'tie': []}
        self.plan.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        self.log.write_text('\n'.join(log_at(32)) + '\n', encoding='utf-8')
        app = self.start()
        cat = app.catalog
        self.assertEqual((flasks.of_base(cat, flasks.find_base(cat, 'Giant Mana Flask'))['recover'],
                          flasks.of_base(cat, flasks.find_base(cat, 'Colossal Mana Flask'))['recover']), (165, 165))
        self.copy(app, white_copy(cat, 'Giant Mana Flask'), 100.0)
        self.assertTrue(self.wear(app))
        lag = self.lag(app, 'flask-mana')
        self.assertEqual((lag['n'], lag['best']), (0, None))
        got, said = self.window_counts(app, 'ManaFlask', 32, 90)
        self.assertEqual(got, set(), said)
        self.assertIn('Colossal Mana Flask', said)

    def test_craft_does_not_see_flask_places(self):
        """«Крафт» до задания 3 мест флаконов не знает: в его билде их нет, предмет на «Верстаке» — как прежде."""
        app = self.start()
        self.copy(app, LIFE_50, 100.0)
        self.assertTrue(self.wear(app))
        with app.cond:
            app.view(bosses=False)
        args = app._desk_args.get('ru')
        self.assertIsNotNone(args)
        self.assertFalse(any(s['id'] in flaskplaces.IDS for s in args[2]['slots']))
        self.assertFalse(any(str(k).split('/', 1)[0] in flaskplaces.IDS for k in args[3]))
        self.assertFalse(any(k in flaskplaces.IDS for k in app._desk_kw['ru']['holders']))


if __name__ == '__main__':
    unittest.main()
