# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Флаконы и обереги — места плана (работа «Флаконы и обереги», задание 2): готовые статы мест в таблице статов и в
паспорте предмета, три места игры, ячейки оберегов, цели-обереги одного периода (параллельные), ячейка Медальона, версия
файла плана, «Проверка», окно на копию флакона и оберега и «Надеть» — кнопкой и клавишей игры.
Копии — собраны из строк самой игры (русский клиент) по образцу копий вещей; настоящих копий флаконов пока нет (задание 1).
Запуск: python -X utf8 -m unittest planner.test_flaskplaces"""
import contextlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buildcheck  # noqa: E402
import buildplan  # noqa: E402
import flasks  # noqa: E402
import core  # noqa: E402
import craftdesk  # noqa: E402
import craftpath  # noqa: E402
import craftplan  # noqa: E402
import flaskplaces  # noqa: E402
import gamedata  # noqa: E402
import hands  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import itemtext  # noqa: E402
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


# «Врата на талии (Waistgate)»: «Флаконы здоровья и маны можно разместить в любой ячейке»
GATE = '''Класс предмета: Пояса
Редкость: Уникальный
Врата на талии
Тяжёлый ремень
--------
Требуется: Уровень 20
--------
Уровень предмета: 60
--------
{ Уникальное свойство }
Флаконы здоровья и маны можно разместить в любой ячейке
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
        self.assertEqual(planlib.NEWEST, 11)    # 11 — цель-самоцвет (test_jewelgoal); 10 — раздел «Ищем» (test_seek); 9 — место «Монеты» (работа «Монеты Просперо»)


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

    def test_lines_of_a_flask_in_the_language_of_the_page(self):
        """Свойство флакона, которого план не ищет, окно зовёт строкой игры на языке страницы: и «не в счёт» у найденного, и «уйдёт» у
        надетого. Флаконы — немецкого клиента, страницы — русская и английская."""
        app = self.start()
        with app.cond:
            words = itemtext.Client(app.catalog, 'de')
        plain, low = (words.item('Ultimate Life Flask', 'magic', kind) for kind in ('FlaskIncreasedRecoveryAmount', 'FlaskIncreasedRecoveryOnLowLife'))
        said = low.splitlines()[-1]
        value = itemcopy.stat_line(said)['values'][0]
        self.assertEqual(itemcopy.RE_RANGE.sub('', said), itemstats.game_line(app.catalog, flasks.LOW['life'], value, 'de'))
        for i, (worn, found, word) in enumerate(((plain, low, i18n.tr('не в счёт: %s')), (low, plain, i18n.tr('уйдёт: %s')))):
            self.copy(app, worn, 100.0 + 200.0 * i)
            self.assertTrue(self.wear(app))
            self.copy(app, found, 200.0 + 200.0 * i)
            for lang in ('ru', 'en'):
                with app.cond:
                    rows = json.loads(app.view_json(lang))['copy']['rows']
                line = itemstats.game_line(app.catalog, flasks.LOW['life'], value, lang)
                self.assertIn(i18n.to(word % line, lang), [o['text'] for o in rows[0]['answer']['offs']])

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
        # такой же базы слабее — «НЕ НУЖНО · такой же в ячейке 1 лучше»
        cp = self.copy(app, THAWING_98, 300.0)
        self.assertEqual((cp['answer']['kind'], cp['answer']['why']), ('sell', 'такой же в ячейке 1 лучше'))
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
        # «Снять» в карточке ячейки: цель, что игрок отметил и рукой, снова не взята
        self.assertTrue(app.mark('thawing', 2))
        with app.cond:
            self.assertTrue(app.wear({'forget': 'charms/1'}))
        self.assertNotIn('charms/1', app.run.worn)
        self.assertEqual(app._status('thawing'), 0)

    def test_what_goes_is_named_without_an_answer(self):
        """Ответ окна не посчитан, а «Надеть» в нём есть: прежний пояс и оберег, что уйдёт с ним, названы и тогда."""
        app = self.start()
        for i, text in enumerate((BELT_2, THAWING_160, SILVER)):
            self.copy(app, text, 100.0 * (i + 1))
            self.assertTrue(self.wear(app))
        with mock.patch.object(app, '_answer_rows', side_effect=KeyError('act')), contextlib.redirect_stdout(io.StringIO()):
            cp = self.copy(app, BELT_1, 500.0)
            self.assertEqual((cp['answer']['kind'], cp['rows'][0]['keep']), ('unknown', True))
            answer = cp['rows'][0]['answer'] or {}
            self.assertEqual([x['name'] for x in answer.get('vs') or ()], ['Мрачная петля'])
            self.assertEqual([(o['cell'], o['text']) for o in answer.get('offs') or ()], [(2, 'уйдёт: Стойкий Серебряный оберег запаса · ячейка 2')])
            self.assertTrue(self.wear(app))
        self.assertEqual(sorted(app.run.worn), ['belt/', 'charms/1'])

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
                self.assertEqual((cp['pick'], cp['answer']['kind']), ('charm:%d' % (i + 1), 'wear'))     # в плане такого нет, а ячейка пуста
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
        ruby, same = self.ruby, ('sell', 'такой же в ячейке 1 лучше')
        # слабее надетого: в ячейке 2 — не из плана, потом — оберег плана к шагу позже
        for second in (ruby(THAWING_98), STONE):
            self.assertEqual(self.answers(None, THAWING_160, second, THAWING_98), ({1: same, 2: same}, 'charm:1'))
        # лучше надетого: его ячейка — «лучше надетого»; рядом с оберегом не из плана — мера списка, оберег плана не вытесняет
        better, worse = ('wear', 'лучше надетого'), ('sell', 'хуже надетого')
        self.assertEqual(self.answers(None, THAWING_98, ruby(THAWING_98), THAWING_160), ({1: better, 2: better}, 'charm:1'))
        self.assertEqual(self.answers(None, THAWING_98, ruby(THAWING_160), THAWING_160), ({1: better, 2: worse}, 'charm:1'))
        self.assertEqual(self.answers(None, THAWING_98, STONE, THAWING_160),
                         ({1: better, 2: ('sell', 'пустой ячейки нет')}, 'charm:1'))       # и ничто её не откроет: ждать нечего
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
        self.assertEqual((pick, got[2]), ('charm:2', ('sell', 'хуже надетого')))
        both = group + [('g-thaw', 'Тающий оберег (Thawing Charm)', 'grelwood')]
        got, pick = self.answers(both, SILVER, THAWING_98, ruby(THAWING_160))
        self.assertEqual(got, {n: ('sell', 'пустой ячейки нет') for n in (1, 2)})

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

    def window_counts(self, app, cls, zone, hero, ts=1000.0, slot=None):
        """Одна мера с окном: базы класса cls, что падают сейчас и надеваются, на белую копию которых окно отвечает
        «НАДЕТЬ» или «ПОЗЖЕ · ждёт свойства · как база: …», — {английское имя базы}; said — что окно сказало про каждую: (вид ответа,
        причина). «Как база» — ровно тогда, когда сравнение считает «как база — лучше» (basis). slot — о каком месте
        спросить; без него — о том, что окно выбрало само."""
        got, said = set(), {}
        for bid, b in sorted(app.catalog['bases'].items(), key=lambda kv: kv[1].get('level') or 1):
            lv = b.get('level') or 1
            if b.get('class') != cls or not b.get('flask') or flaskplaces.is_unique_base(bid) \
                    or lv > zone + core.DROP_ABOVE or lv > hero:
                continue
            ts += 1
            cp = self.copy(app, white_copy(app.catalog, b['name']), ts)
            row = next(r for r in cp['rows'] if (r['slot'] == slot if slot else r['row'] == cp['pick']))
            answer = row['answer'] if slot else cp['answer']
            kind, why = answer['kind'], answer.get('why') or ''
            said[b['name']] = (kind, why)
            by_base = kind == 'keep' and why.startswith('ждёт свойства · как база:')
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
                        self.assertEqual(said[best][1], 'ждёт свойства · ' + lag['best']['sub'])
                # «ждёт свойства · как база» — числа баз белыми: надетой и найденной
                rec = lambda en: flasks.of_base(cat, flasks.find_base(cat, en))['recover']   # noqa: E731
                for name in got:
                    if said[name][0] == 'keep':
                        self.assertEqual(said[name][1], 'ждёт свойства · как база: восстановление здоровья %d → %d' % (rec(worn), rec(name)))

    def test_sheet6_window_keep_by_base_level(self):
        """Окно по базе, а надеть пока нельзя: герой 49 уровня, зона 52, надет «Громадный» +50% (1065); белый «Возвышенный»
        (840, уровень 50): не лучше надетого, но лучше базой — «ПОЗЖЕ · с 50 уровня героя, ждёт свойства · как база:
        восстановление здоровья 710 → 840». Плитка его не считает (герою ещё не надеть): серым «позже · Возвышенный · с 50 уровня»."""
        app = self.case_app(0, 'Gargantuan Life Flask', 50, 52, hero=49)
        lag = self.lag(app)
        self.assertEqual((lag['n'], lag['best'], lag['later']), (0, None, {
            'title': 'Возвышенный флакон жизни (Transcendent Life Flask)', 'since': 'с 50 уровня'}))
        cp = self.copy(app, white_copy(app.catalog, 'Transcendent Life Flask'), 200.0)
        self.assertEqual((cp['answer']['kind'], cp['answer']['why']),
                         ('keep', 'с 50 уровня героя, ждёт свойства · как база: восстановление здоровья 710 → 840'))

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
        маны» своего списка нет — меряет обычный (with_usual): «позже» есть и у него. «Бледный флакон» — база уникального, не в счёт."""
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
        self.assertEqual((cp['answer']['kind'], cp['answer']['why']), ('sell', 'хуже надетого'))
        self.copy(app, MANA_60, 200.0)
        self.assertTrue(self.wear(app))
        self.assertEqual(self.lag(app, 'flask-mana'), {'n': 0, 'best': None, 'later': {
            'title': 'Возвышенный флакон маны (Transcendent Mana Flask)', 'since': 'с зоны 48'}})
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

    def gate_app(self, lists, zone=42):
        """Герой в зоне zone с надетыми «Вратами на талии»; lists — списки мест флаконов у этапа плана: {место: первый стат}."""
        cat = need_flasks(self)
        if not hands.saying(cat, 'mixes'):
            self.skipTest('в каталоге нет правила «Врат на талии»')
        data = json.loads(self.plan.read_text(encoding='utf-8'))
        data['stages'][0]['slotStats'] = {k: {'order': [sid], 'sum': ['flask_uses'], 'tie': []} for k, sid in lists.items()}
        self.plan.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        self.log.write_text('\n'.join(log_at(zone)) + '\n', encoding='utf-8')
        app = self.start()
        self.copy(app, GATE, 50.0)
        self.assertTrue(self.wear(app))
        return app

    def put(self, app, text, slot, ts):
        self.copy(app, text, ts)
        self.assertTrue(app.wear({'row': 'slot:%s:' % slot}), slot)

    def test_a_life_flask_in_the_mana_place(self):
        """С «Вратами на талии» в месте маны — второй флакон жизни: сверяют его с флаконами жизни и тем же, чем флакон в своём месте.
        Напоминание «база отстаёт» и окно — одна мера; прежде напоминание звало флаконы маны: «восстановление маны 0 → 185»."""
        app = self.gate_app({'flask-life': 'flask_life', 'flask-mana': 'flask_mana'})
        cat = app.catalog
        for n, slot in enumerate(flaskplaces.FLASKS):
            self.put(app, flask_copy(cat, 'Colossal Life Flask', 50 - 10 * n), slot, 100.0 + n)
        lag = {'n': 1, 'best': {'title': gamedata.base_title(cat, 'Gargantuan Life Flask'), 'sub': 'как база: восстановление здоровья 450 → 710'},
               'later': {'title': gamedata.base_title(cat, 'Transcendent Life Flask'), 'since': 'с зоны 48'}}
        self.assertEqual([self.lag(app, slot) for slot in flaskplaces.FLASKS], [lag, lag])
        for slot, ts in zip(flaskplaces.FLASKS, (1000.0, 2000.0)):
            got, said = self.window_counts(app, 'LifeFlask', 42, 90, ts, slot)
            self.assertEqual((got, said['Gargantuan Life Flask'][1]),
                             ({'Gargantuan Life Flask'}, 'ждёт свойства · как база: восстановление здоровья 450 → 710' if slot == 'flask-life' else 'лучше надетого'), (slot, said))
        # флакон маны в место маны — по списку самого места: его там и ждёт план
        cp = self.copy(app, white_copy(cat, 'Gargantuan Mana Flask'), 3000.0)
        self.assertEqual({r['slot']: r['answer']['kind'] for r in cp['rows']}, {'flask-life': 'sell', 'flask-mana': 'wear'})

    def test_a_mana_flask_in_the_life_place(self):
        """То же наоборот: флакон маны в месте жизни. У места маны своего списка нет — его меряет обычный (with_usual)."""
        app = self.gate_app({'flask-life': 'flask_life', 'flask-mana': 'flask_mana'}, zone=32)
        cat = app.catalog
        self.put(app, white_copy(cat, 'Grand Mana Flask'), 'flask-life', 100.0)
        lag, (got, said) = self.lag(app), self.window_counts(app, 'ManaFlask', 32, 90, slot='flask-life')
        self.assertEqual(lag['n'], len(got), said)
        self.assertGreater(lag['n'], 0)
        self.assertTrue(lag['best']['sub'].startswith('как база: восстановление маны '), lag)
        self.assertIn(lag['best']['title'], {gamedata.base_title(cat, name) for name in got})
        self.runs = Path(self.tmp.name) / 'runs-2'
        app = self.gate_app({'flask-life': 'flask_life'}, zone=32)
        self.put(app, white_copy(cat, 'Grand Mana Flask'), 'flask-mana', 100.0)
        self.assertEqual(self.lag(app, 'flask-mana')['best']['title'], gamedata.base_title(cat, 'Colossal Mana Flask'))
        # а флакон жизни в месте маны меряет список флаконов жизни: он в плане есть
        self.put(app, white_copy(cat, 'Grand Life Flask'), 'flask-mana', 200.0)
        self.assertEqual(self.lag(app, 'flask-mana')['best']['title'], gamedata.base_title(cat, 'Colossal Life Flask'))

    def test_two_flasks_of_one_kind(self):
        """Два одинаковых флакона — два предмета, как два кольца: второй не «перекладывают» из первого места. Без пояса место у
        флакона одно."""
        app = self.gate_app({'flask-life': 'flask_life'})
        flask = flask_copy(app.catalog, 'Colossal Life Flask', 50)
        self.put(app, flask, 'flask-life', 100.0)
        cp = self.copy(app, flask, 200.0)
        self.assertEqual((cp['answer']['mode'], cp['answer']['into'], cp['answer']['intoKind']), ('worn', 'slot:flask-mana:', 'twin'))
        self.assertTrue(app.wear({'row': 'slot:flask-mana:'}))
        self.assertEqual({k for k in app.run.worn if k.startswith('flask')}, {'flask-life/', 'flask-mana/'})
        self.runs = Path(self.tmp.name) / 'runs-2'
        app = self.start()
        self.put(app, flask, 'flask-life', 100.0)
        self.assertEqual([r['slot'] for r in self.copy(app, flask, 200.0)['rows']], ['flask-life'])

    def fill(self, app):
        """Занять обе ячейки пояса нужными оберегами: только с ними потеря ячейки решает слово (herostats.cells_told, слово автора 01.01.2027)."""
        for n, text in enumerate((THAWING_160, SILVER)):
            self.copy(app, text, 200.0 + 100 * n)
            self.assertTrue(self.wear(app))
        self.assertLessEqual({'charms/1', 'charms/2'}, set(app.run.worn))

    def test_a_belt_without_cells_always_gets_an_answer(self):
        """Надет пояс с огнём 23% и двумя ячейками оберегов, найден «Длинный ремень» с огнём 36% и без ячеек: окно ячейки
        считает — «так же», оставить. Крафт ячеек не знал, звал находку лучшей как есть, и путь без единого шага ронял счёт:
        «Крафт не посчитан: 'act'», ответа в окне не было. «Верстак» говорит то же слово, что окно. Прочей защиты на надетом нет:
        пояс ищет сопротивление, и броня с холодом шли бы в счёт вместе с ним (herostats.pool_rows)."""
        plan = json.loads(self.plan.read_text(encoding='utf-8'))
        plan['stages'][0]['slotStats']['belt'] = {'order': [], 'sum': ['res_fire', 'charm_slots'], 'tie': []}
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        app = self.start()
        worn = BELT_2
        for line in ('{ Префикс "Лакированный" (Уровень: 9) — Защита, Броня }\n+30(23-35) к броне\n',
                     '{ Суффикс "йети" (Уровень: 5) — Стихийный, Холод, Сопротивление }\n+24(21-25)% к сопротивлению холоду\n'):
            self.assertIn(line, worn)
            worn = worn.replace(line, '')
        self.copy(app, worn, 100.0)
        self.assertTrue(self.wear(app))
        self.fill(app)
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            cp = self.copy(app, itemtext.Client(app.catalog, 'ru').item('Long Belt', 'rare', 'FireResistance'), 1000.0)
        self.assertEqual((cp['rows'][0]['verdict'], cp['answer']['kind'], cp['rows'][0]['answer']['kind']), ('same', 'sell', 'sell'))
        self.assertNotIn('Крафт не посчитан', said.getvalue())
        with app.cond:
            table = app.craft_view('ru')['table']
        self.assertEqual((table['verdict'], (table.get('found') or {}).get('kind')), ('same', 'sell'))

    @staticmethod
    def belt(app, rarity, cells, *kinds, base='Linen Belt', ilvl=75):
        """Пояс базы base с cells ячейками — строкой игры: в данных игры у базы её нет."""
        parts = itemtext.Client(app.catalog, 'ru').item(base, rarity, *kinds).split(itemtext.SEP)
        parts[2] += '\n{ Собственное свойство — Оберег }\nИмеет %d(1-2) %s для оберегов' % (cells, 'ячейку' if cells == 1 else 'ячейки')
        return itemtext.SEP.join(parts).replace('Уровень предмета: 75', 'Уровень предмета: %d' % ilvl)

    def belts(self, lst, worn=2, found=1, floor=None, base='Linen Belt', kinds=('FireResistance',)):
        """Надет синий пояс с огнём 36% (kinds) и worn ячейками, в них нужные обереги, найден белый той же базы (base) с found; lst — список слота
        пояса, floor — порог автора на ячейках. (копия окна, Desk, счёт окна, место, найденный, надетый). Герой в зоне, где падают сферы под
        свойства этого уровня."""
        doc = json.loads(self.plan.read_text(encoding='utf-8'))
        doc['stages'][0]['slotStats']['belt'] = lst
        if floor:
            doc['goals'].append({'id': 'cells', 'slot': 'belt', 'stat': 'charm_slots', 'min': floor, 'title': 'Ячейки пояса',
                                 'need': 'clearfell'})
        self.plan.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
        with open(self.log, 'a', encoding='utf-8') as fh:
            fh.write('2026/11/11 20:20:55 1 a [DEBUG Client 1] Generating level 60 area "G1_4" with seed 6\n'
                     '2026/11/11 20:20:56 1 a [INFO Client 1] [SCENE] Set Source [Грельвуд]\n')
        app = self.app = self.start()
        self.copy(app, self.belt(app, 'magic', worn, *kinds, base=base), 100.0)
        self.assertTrue(self.wear(app))
        self.fill(app)
        cp = self.copy(app, self.belt(app, 'normal', found, base=base), 1000.0)
        with app.cond:
            app.view(bosses=False)
            d, key = app.desk_for('ru'), herostats.hero_keys(app._copy_ctx['ru']['plan'])['belt']
            return cp, d, app._copy_ctx['ru'], key, app.copied, d.worn[key]['item']

    def test_a_belt_with_fewer_cells_is_not_promised_by_craft(self):
        """План ставит ячейки оберегов у пояса первыми, надет пояс с двумя. Ячейку крафт поясу не даёт — такой строки нет ни в одном
        наборе пояса, — поэтому белый пояс с одной окно и после любого крафта зовёт «хуже». Раньше оно обещало его:
        «ПОПРОБОВАТЬ N%», — мера крафта ячеек не знает."""
        cp, d, _ctx, key, item, worn = self.belts({'order': ['charm_slots'], 'sum': ['life', 'res_fire', 'res_cold', 'res_lightning'],
                                                   'tie': []})
        self.assertEqual((cp['rows'][0]['verdict'], cp['answer']['kind']), ('worse', 'sell'))
        page = craftplan.page_of(d.cat, d.game.base('Linen Belt'))
        lines = [m for side in ('P', 'S') for m in craftplan.pool(page, 100, side, frozenset(), 0) + craftplan.desecration_lines(
            page, 100, side, frozenset())]
        self.assertTrue(lines)
        self.assertFalse([m for m in lines if any(x[0] == 'charm_slots' or 'charm_slot' in str(m.get('id')).lower() for x in m['st'])])
        found = d.for_found('belt', key, item)
        self.assertEqual(craftpath.chance(found.core, 'belt', key, item, worn)['p'], 0.0)
        self.assertGreater(craftpath.chance(d.core, 'belt', key, item, worn)['p'], 0.0)

    def test_every_step_of_the_path_is_judged_as_the_window_does(self):
        """Ячейки — в общем счёте с огнём: пояс с одной крафт ещё может поднять выше надетого, но каждый исход пути судит то же
        сравнение, что шапка окна, а ячейка у предмета остаётся на каждом шаге."""
        _cp, d, ctx, key, item, worn = self.belts({'order': [], 'sum': ['charm_slots', 'life', 'res_fire', 'res_cold', 'res_lightning'],
                                                 'tie': []})
        found = d.for_found('belt', key, item)
        self.assertIsNot(found, d)
        seen = 0
        for t in craftpath.trace(found.core, 'belt', key, item, worn, runs=12):
            for m in t['moves']:
                if m.get('item') is None or not m.get('vs'):
                    continue
                st = herostats.compare(ctx['cat'], ctx['plan'], 'belt', key, m['item'], ctx['worn'], ctx['extra'], ctx['ilvl'],
                                       hero=ctx['hero'], limits=ctx['lims'])
                self.assertEqual(m['vs'], st['verdict'])
                self.assertEqual(itemstats.passport(ctx['cat'], m['item'])['stats'].get('charm_slots'), 1)
                seen += 1
        self.assertGreater(seen, 0)

    def test_the_search_line_is_about_a_belt_with_the_worn_cells(self):
        """«Поиск» зовёт пояс, где ячеек не меньше, чем у надетого, — о таком и его строка «белая база под крафт». Шанс у неё и у окна о
        найденном таком поясе один: счёт прогрева окно говорит сразу. Белый пояс с одной ячейкой — другой предмет: «продать».
        Надетый — с бронёй и здоровьем: белый пояс одной синей сферой лучше его не станет, и шанс скажет только счёт пути. Он мал —
        порог шанса здесь опущен: сверяется число, а не порог."""
        lst = {'order': ['charm_slots'], 'sum': ['life', 'res_fire', 'res_cold', 'res_lightning'], 'tie': []}
        counted = []
        real = craftpath.chance

        def chance(core, slot, key, item, bar, tick=None, over=None):
            counted.append((slot, itemstats.passport(core.cat, item)['stats'].get('charm_slots')))
            return real(core, slot, key, item, bar, tick)
        with mock.patch.object(craftdesk.Desk, 'room_of', lambda *_a: (0, (0, 0))), mock.patch.object(craftpath, 'N_MAX', 60), \
                mock.patch.object(craftdesk, 'DEAR_FLOOR', 0.01), mock.patch.object(craftpath, 'chance', chance):
            _cp, d, _ctx, key, _item, _worn = self.belts(lst, floor=2, base='Plate Belt', kinds=('FireResistance', 'IncreasedLife'))
            app = self.app
            with app.cond:
                app.warm = True
                app.view(bosses=False)
            until = time.time() + 60
            while 'belt' not in next(iter(app._warm.values()), {}) and time.time() < until:
                time.sleep(0.02)
            line = next(iter(app._warm.values()))['belt']
            self.assertEqual([c for c in counted if c[0] == 'belt' and c[1] == 2], [('belt', 2)])
            self.assertGreater(line['p'], 0.0)
            base = d.craft_gate('belt')[2]['name']
            self.assertIsNot(d.for_white('belt', key, d.craft_gate('belt')[1]), d)      # порог автора: мера — окна
            cp = self.copy(app, self.belt(app, 'normal', 2, base=base, ilvl=d.ilvl), 2000.0)
            self.assertFalse(cp.get('pending'))
            self.assertEqual((cp['answer']['kind'], cp['answer']['odds']), ('try', line['p']))
            # «Верстак» — то же слово и число: и пока копия в окне, и когда её минута вышла, а пояс остался на столе
            for gone in (False, True):
                with app.cond:
                    if gone:
                        self.assertTrue(app.expire_copy(now=app.copy_until + 1))
                        app._bump(copy=True)
                    table = app.craft_view('ru', app.view('ru', bosses=False))['table']
                self.assertFalse(table.get('pending'), gone)
                self.assertEqual((table['found']['kind'], table['found']['odds']), ('try', line['p']), gone)
            self.assertEqual(len([c for c in counted if c == ('belt', 2)]), 1)
            cp = self.copy(app, self.belt(app, 'normal', 1, base=base, ilvl=d.ilvl), 3000.0)
            self.assertEqual((cp['rows'][0]['verdict'], cp['answer']['kind']), ('worse', 'sell'))

    def test_the_window_answers_when_the_craft_count_fails(self):
        """Счёт крафта упал — окно всё равно отвечает: словом своего сравнения, без совета продать."""
        app = self.start()
        self.copy(app, BELT_2, 100.0)
        self.assertTrue(self.wear(app))
        with mock.patch.object(craftdesk.Desk, 'hold_word', side_effect=KeyError('act')), contextlib.redirect_stdout(io.StringIO()) as said:
            cp = self.copy(app, BELT_1, 200.0)
        verdict = cp['rows'][0]['verdict']
        self.assertIn(verdict, ('same', 'worse'))
        self.assertEqual((cp['answer']['kind'], cp['answer']['why']),
                         ('uncounted', 'хуже надетого' if verdict == 'worse' else 'почти так же'))
        self.assertIn("Крафт не посчитан: 'act'", said.getvalue())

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
