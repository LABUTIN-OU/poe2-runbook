# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверка разбора вещи из буфера обмена и её сравнения со слотом.
Запуск: python -m unittest planner.test_itemcopy"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core  # noqa: E402
import itemcopy  # noqa: E402
import pinned  # noqa: E402

DAY = '2026/11/15'

# Настоящая копия из русского клиента (Ctrl+Alt+C), 2026-11-15: по ней сверен формат и нумерация тиров.
REAL = '''Класс предмета: Нательные доспехи
Редкость: Редкий
Колючий спаситель
Полные латы
--------
Броня: 358 (augmented)
--------
Требуется: Уровень 36, 54 Сила
--------
Гнезда: S S
--------
Уровень предмета: 47
--------
+36% к сопротивлению холоду (rune)
--------
{ Префикс "Массивный" (Уровень: 7) — Здоровье }
+95(85-99) к максимуму здоровья
{ Префикс "Омаровый" (Уровень: 5) — Здоровье, Броня }
17(14-20)% повышение брони
+12(11-19) к максимуму здоровья
{ Префикс "Шипованный" (Уровень: 10) — Броня }
+36(28-56) к броне
{ Суффикс "грозовой тучи" (Уровень: 5) — Стихийный, Молния, Сопротивление }
+25(21-25)% к сопротивлению молнии
{ Суффикс "силача" (Уровень: 8) — Характеристика }
+5(5-8) к силе
{ Суффикс "углей" (Уровень: 8) — Стихийный, Огонь, Сопротивление }
+6(6-10)% к сопротивлению огню
'''


def item_text(cls, name, base=None, mods=(), rarity='Редкий', ilvl=30, extra=()):
    """Текст расширенной копии. mods — (заголовок без скобок, строка[, строка])."""
    head = ['Класс предмета: ' + cls, 'Редкость: ' + rarity, name] + ([base] if base else [])
    secs = [head, ['Уровень предмета: %d' % ilvl]] + [list(x) for x in extra]
    if mods:
        secs.append([ln for m in mods for ln in ['{ %s }' % m[0]] + list(m[1:])])
    return '\n--------\n'.join('\n'.join(s) for s in secs) + '\n'


PLAN = {
    'title': 'копия',
    'slots': [{'id': 'weapon', 'name': 'Оружие', 'classes': ['Самострелы', 'Скипетры']},
              {'id': 'body', 'name': 'Нательный доспех', 'classes': ['Нательные доспехи']},
              {'id': 'belt', 'name': 'Пояс', 'classes': ['Пояса']},
              {'id': 'ring1', 'name': 'Кольцо 1', 'classes': ['Кольца']},
              {'id': 'ring2', 'name': 'Кольцо 2', 'classes': ['Кольца']}],
    'steps': [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
              {'id': 'trial', 'zone': 'G1_2', 'name': 'Испытание'},
              {'id': 'after', 'zone': 'G1_4', 'name': 'После вознесения'}],
    # В оружии вещи сменяют друг друга: самострелы в ходу по испытание (until), скипетр — с шага «После
    # вознесения» (use). Что это за вещь, говорит её цель (gear): по классу строка слота узнаёт свои вещи.
    'goals': [
        {'id': 'bow-1', 'slot': 'weapon', 'until': 'trial', 'gear': 'Самострелы', 'title': 'Самодельный самострел (Makeshift Crossbow)'},
        {'id': 'bow-2', 'slot': 'weapon', 'until': 'trial', 'title': 'Прочный самострел (Sturdy Crossbow)'},
        {'id': 'bow-3', 'slot': 'weapon', 'until': 'trial', 'title': 'Лакированный самострел (Varnished Crossbow)'},
        {'id': 'sceptre', 'slot': 'weapon', 'use': 'after', 'gear': 'Скипетры', 'title': 'Гремящий скипетр (Rattling Sceptre)'},
        {'id': 'body-any', 'slot': 'body', 'title': 'любой', 'any': True, 'soft': True},
        {'id': 'belt-any', 'slot': 'belt', 'title': 'любой', 'any': True, 'soft': True},
        {'id': 'belt-plate', 'slot': 'belt', 'title': 'Ремень из пластин (Plate Belt)'},
        {'id': 'ring1-any', 'slot': 'ring1', 'title': 'любое', 'any': True, 'soft': True},
        {'id': 'ring2-any', 'slot': 'ring2', 'title': 'любое', 'any': True, 'soft': True},
    ],
}

START = ['%s 20:07:03 1000 abcd [DEBUG Client 1] Generating level 1 area "G1_1" with seed 1' % DAY,
         '%s 20:07:03 1000 abcd [INFO Client 1] [SCENE] Set Source [Берег реки]' % DAY]
LATER = START + ['%s 21:00:00 1000 abcd [DEBUG Client 1] Generating level 4 area "G1_4" with seed 1' % DAY,
                 '%s 21:00:00 1000 abcd [INFO Client 1] [SCENE] Set Source [После вознесения]' % DAY]


def state(marks=(), lines=START, plan=PLAN):
    """План и состояние забега с такими отметками — как их видит страница."""
    plan, problems = core.norm_plan(plan)
    assert problems == [], problems
    parser = core.LogParser(core.heard_ids(plan))
    run = core.Run()
    for line in lines:
        for ev in parser.feed(line):
            if ev['type'] == 'start':
                run = core.Run(core.run_id(ev['ts']), ev['ts'])
            else:
                run.events.append(ev)
    for i, (goal, status) in enumerate(marks):
        run.marks.append({'ts': 5000 + i, 'goal': goal, 'status': status})
    return plan, core.derive(plan, run, 0)


def cmp(text, marks=(), lines=START, plan=PLAN):
    plan, view = state(marks, lines, plan)
    return itemcopy.compare(plan, view, itemcopy.parse(text))


# Копии из русского клиента (Ctrl+Alt+C), 2026-11-20: пояс с ремесленным суффиксом и скипетр с очернённым префиксом.
CRAFTED_BELT = '''Класс предмета: Пояса
Редкость: Редкий
Орлиная ловушка
Ремень из пластин
--------
Требуется: Уровень 37
--------
Уровень предмета: 55
--------
{ Собственное свойство — Броня }
+144(140-180) к броне
{ Собственное свойство — Оберег }
Имеет 2(1-2) ячейки для оберегов
--------
{ Префикс "Массивный" (Уровень: 4) — Здоровье }
+98(85-99) к максимуму здоровья
{ Префикс "Лазурный" (Уровень: 5) — Мана }
+63(55-64) к максимуму маны
{ Префикс "Пластинчатый" (Уровень: 6) — Броня }
+134(108-140) к броне
{ Суффикс "шквала" (Уровень: 7) — Стихийный, Молния, Сопротивление }
+14(11-15)% к сопротивлению молнии
{ Суффикс "выздоровления" (Уровень: 3) — Здоровье }
Регенерация 15.8(13.1-18) здоровья в секунду
{ Ремесленное Суффикс "саламандры" (Уровень: 7) — Стихийный, Огонь, Сопротивление }
+13(11-15)% к сопротивлению огню
'''

DESECRATED_SCEPTRE = '''Класс предмета: Скипетры
Редкость: Редкий
Кровавая песнь
Гремящий скипетр
--------
Дух: 128 (augmented)
--------
Требуется: Уровень 20
--------
Гнезда: S
--------
Уровень предмета: 33
--------
Дарует умение: Приспешник скелет-воин 9 уровня
--------
{ Префикс "Болезненный" (Уровень: 8) — Урон, Физический, Атака }
Союзники в вашем присутствии наносят от 2(2-3) до 5(4-6) дополнительного физического урона атаками
{ Префикс "Охлаждающий" (Уровень: 8) — Урон, Стихийный, Холод, Атака }
Союзники в вашем присутствии наносят от 4(3-4) до 5(5-8) дополнительного урона от холода атаками
{ Очернённое Префикс "Баронский" (Уровень: 7) }
28(27-32)% увеличение духа
{ Суффикс "деспота" (Уровень: 3) — Приспешник, Камень }
+2 к уровню всех камней умений приспешников
{ Суффикс "вспыльчивости" (Уровень: 6) — Урон, Критический }
10(10-14)% увеличение дополнительного критического урона союзников в вашем присутствии
{ Суффикс "сноровки" (Уровень: 3) — Чародейский, Скорость }
Союзники в вашем присутствии имеют 12(9-12)% повышение скорости сотворения чар
'''


class ParseTest(unittest.TestCase):
    def test_real_copy_from_the_russian_client(self):
        item = itemcopy.parse(REAL)
        self.assertEqual((item['cls'], item['rarity'], item['name'], item['base'], item['ilvl']),
                         ('Нательные доспехи', 'rare', 'Колючий спаситель', 'Полные латы', 47))
        self.assertTrue(item['advanced'] and item['identified'] and not item['corrupted'])
        self.assertEqual([(m['kind'], m['gen'], m['name'], m['tier']) for m in item['mods']], [
            ('rune', None, None, None),
            ('explicit', 'prefix', 'Массивный', 7), ('explicit', 'prefix', 'Омаровый', 5),
            ('explicit', 'prefix', 'Шипованный', 10), ('explicit', 'suffix', 'грозовой тучи', 5),
            ('explicit', 'suffix', 'силача', 8), ('explicit', 'suffix', 'углей', 8)])
        life, hybrid = item['mods'][1], item['mods'][2]
        # форма свойства — его текст с # вместо чисел, без диапазона тира
        self.assertEqual((life['shapes'], life['values'], life['ranges'], life['tags']),
                         (['+# к максимуму здоровья'], [[95.0]], [[(85.0, 99.0)]], ['Здоровье']))
        # гибрид — один заголовок, две строки
        self.assertEqual(hybrid['shapes'], ['#% повышение брони', '+# к максимуму здоровья'])
        self.assertEqual(hybrid['tags'], ['Здоровье', 'Броня'])
        self.assertEqual(item['mods'][0]['lines'], ['+36% к сопротивлению холоду'])
        # броня, требования и гнёзда — не свойства
        self.assertEqual(item['loose'], 3)

    def test_only_an_item_is_read(self):
        """В буфере может лежать что угодно: всё, что не начинается как вещь, не разбирается."""
        for text in ('пароль от почты', '', None, 42, 'Редкость: Редкий\nКласс предмета: Кольца',
                     'Класс предмета: Кольца\n' + 'x' * 30000):
            self.assertFalse(itemcopy.is_item(text))
            self.assertIsNone(itemcopy.parse(text))
        self.assertTrue(itemcopy.is_item('\r\n  Класс предмета: Кольца\r\nРедкость: Обычный\r\nЖелезное кольцо'))

    def test_plain_copy_has_no_tiers(self):
        plain = ('Класс предмета: Кольца\nРедкость: Редкий\nВихрь горя\nЖелезное кольцо\n--------\n'
                 'Уровень предмета: 12\n--------\nДобавляет от 1 до 4 физического урона к атакам (implicit)\n'
                 '--------\n+107 к максимуму здоровья\n+25% к сопротивлению молнии\n')
        item = itemcopy.parse(plain)
        self.assertFalse(item['advanced'])
        self.assertEqual([m['kind'] for m in item['mods']], ['implicit'])
        self.assertEqual(item['loose'], 2)

    def test_names_of_magic_normal_and_unusable_items(self):
        magic = itemcopy.parse(item_text('Самострелы', 'Гудящий Прочный самострел скорости', rarity='Волшебный'))
        self.assertEqual((magic['rarity'], magic['name'], magic['base']),
                         ('magic', 'Гудящий Прочный самострел скорости', 'Гудящий Прочный самострел скорости'))
        # вещь не по требованиям: строка об этом встаёт в шапку, а имя и база уезжают в следующую секцию
        text = ('Класс предмета: Шлемы\nРедкость: Редкий\n'
                'Вы не можете использовать этот предмет, его параметры не будут учтены\n--------\n'
                'Венец бури\nШапка мудреца\n--------\nУровень предмета: 30\n')
        item = itemcopy.parse(text)
        self.assertEqual((item['name'], item['base'], item['ilvl']), ('Венец бури', 'Шапка мудреца', 30))

    def test_unidentified_and_english_client(self):
        raw = itemcopy.parse('Класс предмета: Кольца\nРедкость: Редкий\nЖелезное кольцо\n--------\n'
                             'Уровень предмета: 40\n--------\nНеопознано\n')
        self.assertFalse(raw['identified'])
        en = itemcopy.parse('Item Class: Rings\nRarity: Rare\nGale Whorl\nIron Ring\n--------\nItem Level: 40\n'
                            '--------\n{ Prefix Modifier "Hale" (Tier: 8) — Life }\n+15(10-19) to maximum Life\n')
        self.assertEqual((en['cls'], en['rarity'], en['ilvl']), ('Rings', 'rare', 40))
        self.assertEqual([(m['kind'], m['gen'], m['name'], m['tier'], m['shapes']) for m in en['mods']],
                         [('explicit', 'prefix', 'Hale', 8, ['+# to maximum Life'])])

    def test_crafted_desecrated_and_fractured_marks_are_kept(self):
        """Аффикс от сущности, очернённый и расколотый — для сравнения всё тот же аффикс (kind — explicit), но пометка
        хранится у свойства (how): её читает помощник крафта. У обычного аффикса поля нет, и предмет, запомненный до
        пометок, узнаётся по-прежнему."""
        text = ('Класс предмета: Скипетры|Редкость: Редкий|Кровавая песнь|Гремящий скипетр|--------|Уровень предмета: 55|--------|'
                '{ Очернённый префикс "Маркиза" (Уровень: 5) — Дух }|28(27-32)% увеличение духа|'
                '{ Префикс "Сущности" — Урон }|Союзники в вашем присутствии наносят увеличенный на 80(75-89)% урон (crafted)|'
                '{ Суффикс "Надзирателя" (Уровень: 2) — Приспешник }|+3 к уровню всех умений приспешников (fractured)|'
                '{ Суффикс "Льда" (Уровень: 4) — Холод }|+20(16-20)% к сопротивлению холоду|').replace('|', chr(10))
        item = itemcopy.parse(text)
        self.assertEqual([(m['kind'], m['gen'], m.get('how')) for m in item['mods']],
                         [('explicit', 'prefix', 'desecrated'), ('explicit', 'prefix', 'crafted'),
                          ('explicit', 'suffix', 'fractured'), ('explicit', 'suffix', None)])
        self.assertNotIn('how', item['mods'][3])
        old = itemcopy.parse(text)
        for m in old['mods']:
            m.pop('how', None)                       # так предмет был запомнен до пометок
        self.assertTrue(itemcopy.same_item(dict(item, at=1), dict(old, at=2)))
        self.assertFalse(itemcopy.same_item(item, dict(old, ilvl=56)))

    def test_an_item_reworked_in_the_game(self):
        """reworked: редкий узнан по имени, базе и уровню, что бы с ним ни сделали; уникальный — когда сошлись все его броски, а бросается хоть
        один; волшебный и белый — нет. Простая копия подробную запись не сменит."""
        mod = lambda text, *r, kind='explicit': {'kind': kind, 'lines': [text], 'ranges': [list(r)]}                      # noqa: E731
        rare = {'lang': 'ru', 'rarity': 'rare', 'name': 'Сумрачный выступ', 'base': 'Обтёсанная маска', 'base_en': None, 'ilvl': 6, 'advanced': True,
                'mods': [mod('+27(20-29) к максимуму здоровья', (20, 29))], 'plain': [{'text': 'Качество: +5%'}]}
        better = dict(rare, plain=[{'text': 'Качество: +20%'}])
        yes = [better, dict(rare, mods=rare['mods'] + [mod('+14% к сопротивлению огню', kind='rune')]), dict(rare, corrupted=True), dict(rare, mods=[mod('+5 к силе')] + rare['mods'])]
        no = [dict(better, name='Сумрачный дозор'), dict(better, ilvl=7), dict(better, base='Капюшон ловчего'), dict(better, lang='en'), dict(better, rarity='unique'),
              dict(better, advanced=False), dict(better, identified=False), dict(better, name=None), dict(rare, mods=[mod('+5 к силе')])]
        self.assertEqual([itemcopy.reworked(rare, x) for x in yes + no], [True] * len(yes) + [False] * len(no))
        self.assertFalse(itemcopy.reworked(dict(rare, rarity='magic'), dict(better, rarity='magic')))
        grip = dict(rare, rarity='unique', name='Хватка тирании', mods=[mod('197(150-200)% увеличение физического урона', (150, 200), kind='unique')])
        rune = mod('18% увеличение физического урона', kind='rune')
        self.assertTrue(itemcopy.reworked(grip, dict(grip, mods=[rune] + grip['mods'])))
        self.assertFalse(itemcopy.reworked(grip, dict(grip, mods=[mod('180(150-200)% увеличение физического урона', (150, 200), kind='unique')])))
        plain = dict(grip, mods=[mod('Удары наносят урон по площади', kind='unique')])
        self.assertFalse(itemcopy.reworked(plain, dict(plain, mods=[rune] + plain['mods'])))          # такой же может быть и найден
        staff = lambda skill: dict(rare, plain=[{'text': skill, 'grant': {'skill': skill}}])        # noqa: E731
        self.assertEqual([itemcopy.reworked(staff('Chaos Bolt'), staff(x)) for x in ('Chaos Bolt', 'Soulrend')], [True, False])

    def test_item_improved_by_orbs_is_the_same_item(self):
        """improved: тот же предмет, улучшенный сферами. Синий — по базе каталога и прежним свойствам (все на месте —
        усиление, царская сфера, сущность только добавляют); редкий и уникальный — по имени; белый и другой уровень
        предмета — нет."""
        mod = lambda *ls: {'kind': 'explicit', 'lines': list(ls)}                      # noqa: E731
        magic = {'rarity': 'magic', 'name': 'Гремящий скипетр деспота', 'base': 'Гремящий скипетр деспота',
                 'base_en': 'Rattling Sceptre', 'ilvl': 36, 'mods': [mod('+2 к уровню всех камней умений приспешников')]}
        more = dict(magic, name='Вельможеский Гремящий скипетр деспота', base='Вельможеский Гремящий скипетр деспота',
                    mods=[mod('25% увеличение духа'), mod('+2 к уровню всех камней умений приспешников')])
        rare = dict(more, rarity='rare', name='Громадная звезда', base='Гремящий скипетр',
                    mods=more['mods'] + [mod('+20% к сопротивлению холоду')])
        self.assertTrue(itemcopy.improved(magic, more))                 # усиление
        self.assertTrue(itemcopy.improved(magic, rare))                 # царская сфера и возвышение
        self.assertTrue(itemcopy.improved(rare, dict(rare, mods=rare['mods'][1:])))   # редкий с тем же именем — хаос
        self.assertTrue(itemcopy.improved(dict(rare, rarity='unique'), dict(rare, rarity='unique', mods=[])))
        self.assertFalse(itemcopy.improved(rare, dict(rare, name='Другая звезда')))
        self.assertFalse(itemcopy.improved(magic, dict(more, mods=more['mods'][:1])))  # прежнего свойства нет
        self.assertFalse(itemcopy.improved(magic, dict(more, ilvl=37)))
        self.assertFalse(itemcopy.improved(magic, dict(more, base_en='Shrine Sceptre')))
        self.assertFalse(itemcopy.improved(dict(magic, base_en=None), dict(more, base_en=None)))   # без каталога не узнать
        self.assertFalse(itemcopy.improved(dict(magic, rarity='normal', mods=[]), more))           # белый
        self.assertFalse(itemcopy.improved(more, magic))                # свойство пропало — другой предмет
        self.assertFalse(itemcopy.improved(magic, dict(more, identified=False)))

    def test_crafted_and_desecrated_affixes_of_the_russian_client(self):
        """Настоящие копии: пометка стоит словом в начале заголовка аффикса — «Ремесленное Суффикс …», «Очернённое
        Префикс …» (у очернённого нет и списка меток после тире); в конце строки свойства пометки нет."""
        belt = itemcopy.parse(CRAFTED_BELT)
        self.assertEqual((belt['base'], belt['rarity'], belt['ilvl'], belt['advanced']), ('Ремень из пластин', 'rare', 55, True))
        self.assertEqual([(m['kind'], m['gen'], m['name'], m['tier'], m.get('how')) for m in belt['mods']], [
            ('implicit', None, None, None, None), ('implicit', None, None, None, None),
            ('explicit', 'prefix', 'Массивный', 4, None), ('explicit', 'prefix', 'Лазурный', 5, None),
            ('explicit', 'prefix', 'Пластинчатый', 6, None), ('explicit', 'suffix', 'шквала', 7, None),
            ('explicit', 'suffix', 'выздоровления', 3, None), ('explicit', 'suffix', 'саламандры', 7, 'crafted')])
        self.assertEqual((belt['mods'][-1]['lines'], belt['mods'][-1]['tags'], belt['mods'][-1]['ranges']),
                         (['+13(11-15)% к сопротивлению огню'], ['Стихийный', 'Огонь', 'Сопротивление'], [[(11.0, 15.0)]]))
        sceptre = itemcopy.parse(DESECRATED_SCEPTRE)
        self.assertEqual([(m['gen'], m['name'], m['tier'], m.get('how')) for m in sceptre['mods']], [
            ('prefix', 'Болезненный', 8, None), ('prefix', 'Охлаждающий', 8, None), ('prefix', 'Баронский', 7, 'desecrated'),
            ('suffix', 'деспота', 3, None), ('suffix', 'вспыльчивости', 6, None), ('suffix', 'сноровки', 3, None)])
        dark = sceptre['mods'][2]
        self.assertEqual((dark['kind'], dark['tags'], dark['lines'], dark['ranges']),
                         ('explicit', [], ['28(27-32)% увеличение духа'], [[(27.0, 32.0)]]))
        # свойство с одним числом идёт в копии без диапазона
        self.assertEqual((sceptre['mods'][3]['lines'], sceptre['mods'][3]['values'], sceptre['mods'][3]['ranges']),
                         (['+2 к уровню всех камней умений приспешников'], [[2.0]], [[]]))

    def test_veiled_line_with_the_builtin_labels(self):
        """Задание 27: без каталога (встроенные подписи ru и en — те же строки игры) нераскрытое очернённое свойство тоже
        узнаётся: заголовок без ступени, строка без чисел «Очернённый префикс» / «Desecrated Suffix»."""
        ru = itemcopy.parse('Класс предмета: Шлемы\nРедкость: Редкий\nЗвериный гребень\nЧародейская тиара\n--------\n'
                            'Уровень предмета: 70\n--------\n{ Префикс "Перламутровая" (Уровень: 5) — Мана }\n'
                            '+86(80-89) к максимуму маны\n{ Префикс "Завуалированный" }\nОчернённый префикс\n')
        self.assertEqual([itemcopy.veiled(m, ru['lang']) for m in ru['mods']], [None, 'prefix'])
        self.assertEqual((ru['mods'][1]['name'], ru['mods'][1]['tier'], ru['mods'][1]['values']), ('Завуалированный', None, [[]]))
        en = itemcopy.parse('Item Class: Rings\nRarity: Rare\nGale Whorl\nIron Ring\n--------\nItem Level: 40\n--------\n'
                            '{ Suffix Modifier "Veiled" }\nDesecrated Suffix\n')
        self.assertEqual([itemcopy.veiled(m, en['lang']) for m in en['mods']], ['suffix'])
        # строка с числом и строка другого языка клиента — не она
        mod = {'kind': 'explicit', 'gen': 'prefix', 'lines': ['Очернённый префикс'], 'values': [[]]}
        self.assertIsNone(itemcopy.veiled(dict(mod, values=[[5.0]]), 'ru'))
        self.assertIsNone(itemcopy.veiled(mod, 'en'))
        self.assertEqual(itemcopy.veiled(mod), 'prefix')

    def test_shape_of_a_line(self):
        for line, shape, values in (
                ('Добавляет от 2(1-2) до 22(20-24) урона от молнии', 'Добавляет от # до # урона от молнии', [2, 22]),
                ('10% повышение скорости передвижения', '#% повышение скорости передвижения', [10]),
                ('+1 к уровню всех камней умений приспешников', '+# к уровню всех камней умений приспешников', [1]),
                ('6.5(6-6.9)% физического урона от атак похищается в виде здоровья (desecrated)',
                 '#% физического урона от атак похищается в виде здоровья', [6.5])):
            s = itemcopy.stat_line(line)
            self.assertEqual((s['shape'], s['values']), (shape, values))


class BothTest(unittest.TestCase):
    """Строка свойства, что есть на двух предметах, — одной (was_now)."""

    def test_the_numbers_side_by_side(self):
        for one, two, want in (('+3 к уровню всех камней умений приспешников', '+2 к уровню всех камней умений приспешников', '+3 → 2 к уровню всех камней умений приспешников'),
                               ('Добавляет от 8 до 14 физического урона к атакам', 'Добавляет от 9 до 14 физического урона к атакам',
                                'Добавляет от 8 → 9 до 14 физического урона к атакам'),
                               ('%86 artmış hasar verir', '%25 artmış hasar verir', '%86 → 25 artmış hasar verir'), ('3.2 здоровья', '4 здоровья', '3.2 → 4 здоровья'),
                               ('10% увеличение урона', '5% уменьшение урона', '10% увеличение урона → 5% уменьшение урона'), ('10% урона', None, '10% урона')):
            self.assertEqual(itemcopy.was_now(one, two), want)


class CompareTest(unittest.TestCase):
    """Куда идёт вещь из буфера и что «надеть» отметит в плане. Чем она лучше надетой, решают статы
    (test_herostats)."""

    def test_item_finds_its_slot(self):
        c = cmp(REAL)
        self.assertEqual((c['name'], c['base'], c['rarity'], c['ilvl'], c['pick'], c['note']),
                         ('Колючий спаситель', 'Полные латы', 'rare', 47, 'slot:body:', None))
        row = c['rows'][0]
        self.assertEqual((row['row'], row['slot'], row['slotName'], row['line'], row['held']),
                         ('slot:body:', 'body', 'Нательный доспех', None, False))
        self.assertNotIn('stash', row)
        # база плана — «любой доспех»: о базе сказать нечего, «надеть» отметит слот занятым
        self.assertEqual((row['base']['named'], row['base']['to'], row['base']['delta']), (False, 'body-any', 0))
        self.assertEqual(itemcopy.wear_marks(c, 'slot:body:'), [('body-any', 2)])
        self.assertIsNone(itemcopy.wear_marks(c, 'slot:nowhere:'))
        # слот уже отмечен занятым
        self.assertTrue(cmp(REAL, [('body-any', 2)])['rows'][0]['held'])

    def test_ring_has_two_slots(self):
        ring = item_text('Кольца', 'Вихрь горя', 'Железное кольцо', [
            ('Префикс "Здоровый" (Уровень: 6) — Здоровье', '+75(70-84) к максимуму здоровья')])
        c = cmp(ring, [('ring1-any', 2)])
        self.assertEqual([(r['row'], r['held']) for r in c['rows']], [('slot:ring1:', True), ('slot:ring2:', False)])

    def test_weapon_in_use_and_the_one_worn_later(self):
        bow = item_text('Самострелы', 'Гудящий Прочный самострел', rarity='Волшебный', mods=[
            ('Префикс "Гудящий" (Уровень: 8) — Урон, Стихийный, Молния, Атака',
             'Добавляет от 1 до 30(27-33) урона от молнии')])
        c = cmp(bow, [('bow-1', 2)])
        self.assertEqual([(r['row'], r['line']) for r in c['rows']], [('slot:weapon:', None)])
        # база — в имени волшебной вещи; самострел получше надетого
        b = c['rows'][0]['base']
        self.assertEqual((b['named'], b['now'], b['new'], b['to'], b['delta']),
                         (True, 'Самодельный самострел (Makeshift Crossbow)', 'Прочный самострел (Sturdy Crossbow)', 'bow-2', 1))
        # «надеть» ставит вещь на её базу и снимает отметки баз получше
        self.assertEqual(itemcopy.wear_marks(c, 'slot:weapon:'), [('bow-3', 0), ('bow-2', 2)])
        self.assertEqual(cmp(bow, [('bow-3', 2)])['rows'][0]['base']['delta'], -1)
        # Скипетр до вознесения (по плану его носят после): рюкзака нет — его можно надеть в оружие и сейчас; цели плана
        # он сейчас не отвечает, отмечать нечего (сделана будет цель скипетра, когда её период настанет)
        sceptre = item_text('Скипетры', 'Гром душ', 'Гремящий скипетр', [
            ('Префикс "Вельможеский" (Уровень: 3) — Дух', '22(20-26)% увеличение духа')])
        c = cmp(sceptre, [('bow-1', 2)])
        self.assertEqual([(r['row'], r['line']) for r in c['rows']], [('slot:weapon:', None)])
        self.assertEqual((c['rows'][0]['base']['to'], itemcopy.wear_marks(c, 'slot:weapon:')), (None, []))
        # с шага, на котором скипетр входит в ход, он отвечает цели периода
        c = cmp(sceptre, [('bow-1', 2)], LATER)
        self.assertEqual([(r['row'], r['line']) for r in c['rows']], [('slot:weapon:', 'after')])
        self.assertEqual(itemcopy.wear_marks(c, 'slot:weapon:'), [('sceptre', 2)])
        # самострел после вознесения план не называет, но надеть его можно всегда: в оружии самострелы носят
        c = cmp(bow, [('bow-1', 2)], LATER)
        self.assertEqual(([(r['row'], r['base']['to']) for r in c['rows']], c['pick'], c['note']),
                         ([('slot:weapon:', None)], 'slot:weapon:', None))

    def test_named_base_against_any_base(self):
        belt = item_text('Пояса', 'Узы', 'Ремень из пластин')
        b = cmp(belt, [('belt-any', 2)])['rows'][0]['base']
        self.assertEqual((b['to'], b['delta'], b['named']), ('belt-plate', 1, True))
        # другой пояс вместо ремня из пластин: база хуже, отметка ремня снимется
        c = cmp(item_text('Пояса', 'Узы', 'Кожаный пояс'), [('belt-plate', 2)])
        self.assertEqual((c['rows'][0]['base']['to'], c['rows'][0]['base']['delta']), ('belt-any', -1))
        self.assertEqual(itemcopy.wear_marks(c, 'slot:belt:'), [('belt-plate', 0), ('belt-any', 2)])
        # в пустом слоте о базе сравнивать не с чем
        self.assertEqual(cmp(belt)['rows'][0]['base']['delta'], 0)
        # самострел, которого в плане нет: отметить нечего
        odd = cmp(item_text('Самострелы', 'Имя', 'Осадный самострел'))
        self.assertEqual((odd['rows'][0]['base']['to'], itemcopy.wear_marks(odd, 'slot:weapon:')), (None, []))

    def test_what_has_no_slot(self):
        c = cmp(item_text('Посохи', 'Имя', 'Дубовый посох'))
        self.assertEqual((c['rows'], c['note']), ([], 'класс «Посохи» не из плана'))
        raw = cmp('Класс предмета: Кольца\nРедкость: Редкий\nЖелезное кольцо\n--------\nНеопознано\n')
        self.assertEqual((raw['note'], len(raw['rows'])), ('предмет не опознан', 2))
        self.assertIsNone(itemcopy.compare(PLAN, {}, None))

    def test_plan_fields_are_checked(self):
        bad = dict(PLAN, slots=PLAN['slots'][:-1] + [{'id': 'ring2', 'name': 'Кольцо 2', 'classes': 'Кольца'}])
        self.assertEqual(core.norm_plan(bad)[1], ['Слот «ring2»: classes — список классов предметов, как их пишет игра'])


class ForgeAnswerTest(unittest.TestCase):
    """Ответ окна о базе, из которой рунами куют базу плана (forge_answers): продать её окно не советует."""
    WORDS = 'база для рунной ковки'

    LESS = 'хуже на 8%'

    def said(self, kind, why, worn=None, **base):
        row = {'key': 'body/', 'base': dict({'forge': self.WORDS, 'forgeFrom': ['Full Plate']}, **base),
               'answer': {'kind': kind, 'why': why, 'said': self.LESS, 'odds': 0.2}}
        itemcopy.forge_answers({'rows': [row, {'key': 'x', 'base': None, 'answer': None}]}, {'body/': {'item': worn}} if worn else {})
        self.assertEqual(row['answer']['odds'], 0.2)
        return row['answer']['kind'], row['answer']['why']

    def test_words(self):
        for kind, why, want in (
                ('sell', self.LESS + ' · шанс синими сферами 1,2%', ('keep', self.WORDS + ' · ' + self.LESS)),
                ('sell', self.LESS + ' · осквернён — изменить нельзя', ('keep', self.WORDS + ' · ' + self.LESS)),
                ('sell', 'на этом слоте ничего не ищем', ('keep', self.WORDS)),
                ('keep', 'лучше надетого · надеть пока нельзя', ('keep', self.WORDS + ' · лучше надетого · надеть пока нельзя')),
                ('wear', 'слот пуст', ('wear', self.WORDS + ' · слот пуст')),
                ('try', 'сейчас ' + self.LESS, ('try', self.WORDS + ' · сейчас ' + self.LESS)),
                ('keep', None, ('keep', self.WORDS)),       # причины нет — сказано хоть, кто этот предмет
                # надетый — блок о надетом, рука «нельзя», сравнить не с чем: ответ не о находке
                ('worn', None, ('worn', None)), ('no', 'правило рук', ('no', 'правило рук')), ('unknown', None, ('unknown', None))):
            self.assertEqual(self.said(kind, why), want)
            self.assertEqual(self.said(kind, why, forge=None), (kind, why))         # обычная находка — ответ прежний

    def test_the_worn_one_is_forged(self):
        """Надетое само на такой базе: куют его, а вторая не лучше его не нужна — «ПРОДАТЬ» остаётся. Уникальное, осквернённое и
        другую базу не куют — нужна находка."""
        sell = ('sell', self.LESS)
        for worn, want in (({'base_en': 'Full Plate', 'rarity': 'rare'}, sell), ({'base_en': 'Full Plate', 'rarity': 'rare', 'corrupted': True}, None),
                           ({'base_en': 'Full Plate', 'rarity': 'unique'}, None), ({'base_en': 'Plate Vest', 'rarity': 'rare'}, None)):
            self.assertEqual(self.said(*sell, worn=worn), want or ('keep', self.WORDS + ' · ' + self.LESS), worn)
            self.assertEqual(self.said('wear', 'лучше надетого', worn=worn), ('wear', self.WORDS + ' · лучше надетого'))


# --- каталог данных игры: вещь из буфера на идентификаторах игры ------------------------------------

def fam(kind, gen, stat, fmt, tiers_, lines=None):
    """Семейство аффиксов, как в каталоге: tiers_ — (уровень предмета, от, до, метки баз)."""
    stats = stat.split()
    return {'type': kind, 'gen': gen, 'stats': stats, 'lines': lines if lines is not None else [stat], 'fmt': [fmt],
            'mods': [{'id': '%s%d' % (kind, i + 1), 'name': kind, 'level': lv,
                      'vals': [[lo, hi]] * len(stats), 'on': [[t, 1] for t in on] + [['default', 0]]}
                     for i, (lv, lo, hi, on) in enumerate(tiers_)]}


ARM, RING = ['body_armour'], ['ring']
CAT = {
    'version': 'test', 'areas': {},
    'bases': {'Body/Plate': {'name': 'Full Plate', 'class': 'Body Armour', 'level': 33, 'req': {},
                             'tags': ['str_armour', 'body_armour', 'armour', 'default']},
              'Belts/Plate': {'name': 'Plate Belt', 'class': 'Belt', 'level': 25, 'req': {}, 'tags': ['belt', 'default']},
              'Rings/Iron': {'name': 'Iron Ring', 'class': 'Ring', 'level': 1, 'req': {}, 'tags': ['ring', 'default']}},
    'mods': {
        'IncreasedLife|prefix|life': fam('IncreasedLife', 'prefix', 'life', '+#', [
            (1, 10, 19, ARM + RING), (6, 20, 29, ARM + RING), (80, 200, 214, ARM)]),
        'FireResistance|suffix|fire': fam('FireResistance', 'suffix', 'fire', '+#%', [
            (1, 6, 10, ARM + RING), (12, 11, 15, ARM + RING), (24, 16, 20, ARM + RING)]),
        'ColdResistance|suffix|cold': fam('ColdResistance', 'suffix', 'cold', '+#%', [
            (1, 6, 10, ARM + RING), (14, 11, 15, ARM + RING), (26, 16, 20, ARM + RING)]),
        'Armour|prefix|local_armour': fam('Armour', 'prefix', 'local_armour', '+#', [(1, 16, 27, ['str_armour'])]),
        'Armour|prefix|global_armour': fam('Armour', 'prefix', 'global_armour', '+#', [(1, 12, 22, ['belt'])]),
        'ArmourLife|prefix|armour_pct life': fam('ArmourLife', 'prefix', 'armour_pct life', '#%', [
            (8, 6, 13, ['str_armour'])], lines=['armour_pct', 'life']),
        'Fire|prefix|min_fire max_fire': fam('Fire', 'prefix', 'min_fire max_fire', '#', [
            (1, 1, 4, RING), (8, 5, 9, RING)], lines=['min_fire max_fire']),
    },
    'lang': {
        'ru': {'classes': {'Кольца': 'Ring'},
               'bases': {'Full Plate': 'Полные латы', 'Plate Belt': 'Ремень из пластин', 'Iron Ring': 'Железное кольцо'},
               'stats': {'life': ['# к максимуму здоровья'], 'fire': ['#% к сопротивлению огню'],
                         'cold': ['#% к сопротивлению холоду'], 'local_armour': ['# к броне'],
                         'global_armour': ['# к броне'], 'armour_pct': ['#% повышение брони']}},
        'en': {'bases': {'Full Plate': 'Full Plate', 'Plate Belt': 'Plate Belt', 'Iron Ring': 'Iron Ring'},
               'stats': {'life': ['# to maximum Life'], 'fire': ['#% to Fire Resistance'],
                         'cold': ['#% to Cold Resistance'], 'local_armour': ['# to Armour'],
                         'global_armour': ['# to Armour'], 'armour_pct': ['#% increased Armour']}},
    },
}
# план, который называет классы вещей идентификаторами игры
BY_ID = {
    'title': 'каталог',
    'slots': [{'id': 'body', 'name': 'Нательный доспех', 'classes': ['Body Armour'], 'gear': 'Body Armour str_armour'},
              {'id': 'belt', 'name': 'Пояс', 'classes': ['Belt'], 'gear': 'Belt'},
              {'id': 'ring1', 'name': 'Кольцо 1', 'classes': ['Ring'], 'gear': 'Ring'}],
    'steps': [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'}, {'id': 'next', 'zone': 'G1_2', 'name': 'Дальше'}],
    'goals': [{'id': 'body-any', 'slot': 'body', 'title': 'любой', 'any': True, 'soft': True},
              {'id': 'belt-any', 'slot': 'belt', 'title': 'любой', 'any': True, 'soft': True},
              {'id': 'ring1-any', 'slot': 'ring1', 'title': 'любое', 'any': True, 'soft': True}],
}


def cat_cmp(text):
    plan, view = state(plan=BY_ID)
    return itemcopy.compare(plan, view, itemcopy.identify(CAT, itemcopy.parse(text)))


class CatalogTest(unittest.TestCase):
    def test_item_is_recognised_by_game_ids(self):
        ru = item_text('Нательные доспехи', 'Колючий спаситель', 'Полные латы', [
            ('Префикс "Массивный" (Уровень: 2) — Здоровье', '+25(20-29) к максимуму здоровья'),
            ('Префикс "Омаровый" (Уровень: 1) — Здоровье, Броня', '9(6-13)% повышение брони',
             '+12(6-13) к максимуму здоровья'),
            ('Префикс "Шипованный" (Уровень: 1) — Броня', '+20(16-27) к броне'),
            ('Суффикс "углей" (Уровень: 3) — Сопротивление', '+6(6-10)% к сопротивлению огню'),
            ('Суффикс "тюленя" (Уровень: 2) — Сопротивление', '+12(11-15)% к сопротивлению холоду')])
        item = itemcopy.identify(CAT, itemcopy.parse(ru))
        self.assertEqual((item['lang'], item['cls_id'], item['tags'][:2]), ('ru', 'Body Armour', ['str_armour', 'body_armour']))
        self.assertEqual([m['fam'] for m in item['mods']], [
            'IncreasedLife|prefix|life', 'ArmourLife|prefix|armour_pct life', 'Armour|prefix|local_armour',
            'FireResistance|suffix|fire', 'ColdResistance|suffix|cold'])
        # слот находится по классу базы — идентификатору игры, а не по слову клиента
        self.assertEqual([r['row'] for r in cat_cmp(ru)['rows']], ['slot:body:'])
        # та же вещь из английского клиента узнаётся так же: план от языка не зависит
        en = ('Item Class: Body Armours\nRarity: Rare\nThorn Saviour\nFull Plate\n--------\nItem Level: 47\n--------\n'
              '{ Prefix Modifier "Healthy" (Tier: 2) — Life }\n+25(20-29) to maximum Life\n'
              '{ Prefix Modifier "Lacquered" (Tier: 1) — Armour }\n+20(16-27) to Armour\n'
              '{ Suffix Modifier "of Embers" (Tier: 3) — Resistance }\n+6(6-10)% to Fire Resistance\n'
              '{ Suffix Modifier "of the Seal" (Tier: 2) — Resistance }\n+12(11-15)% to Cold Resistance\n')
        other = itemcopy.identify(CAT, itemcopy.parse(en))
        self.assertEqual((other['lang'], other['cls_id'], [m['fam'] for m in other['mods']]),
                         ('en', 'Body Armour', ['IncreasedLife|prefix|life', 'Armour|prefix|local_armour',
                                                'FireResistance|suffix|fire', 'ColdResistance|suffix|cold']))
        self.assertEqual([r['row'] for r in cat_cmp(en)['rows']], ['slot:body:'])
        # «к броне» на поясе — другое свойство игры, чем на доспехе: вещь находит своё по своей базе
        belt = itemcopy.identify(CAT, itemcopy.parse(item_text('Пояса', 'Узы', 'Ремень из пластин', [
            ('Префикс "Лакированный" (Уровень: 1) — Броня', '+15(12-22) к броне')])))
        self.assertEqual((belt['cls_id'], belt['mods'][0]['fam']), ('Belt', 'Armour|prefix|global_armour'))
        # волшебная вещь: база — внутри имени
        magic = itemcopy.identify(CAT, itemcopy.parse(
            item_text('Кольца', 'Крепкое Железное кольцо углей', rarity='Волшебный')))
        self.assertEqual(magic['cls_id'], 'Ring')
        # названия базы нет в данных игры: слот находится по строке «Класс предмета» (слова слоя языка)
        new = cat_cmp(item_text('Кольца', 'Имя', 'Кольцо грёз', [
            ('Префикс "Крепкий" (Уровень: 2) — Здоровье', '+15(10-19) к максимуму здоровья')]))
        self.assertEqual([r['row'] for r in new['rows']], ['slot:ring1:'])
        # нет ни базы, ни такого класса — так и сказано
        odd = cat_cmp(item_text('Жезлы', 'Имя', 'Жезл грёз'))
        self.assertEqual((odd['rows'], odd['note']), ([], 'база «Жезл грёз» не найдена в данных игры'))

    @pinned.world
    def test_real_item_on_the_real_catalogue(self):
        """Настоящая вещь из игры на настоящем каталоге: семейства и тиры те же, что видел игрок. Копия — из клиента 0.5.5,
        каталог — того же мира 0.5.5.10 (по папке, pinned)."""
        import gamedata
        cat = pinned.catalog()
        item = itemcopy.identify(cat, itemcopy.parse(REAL))
        self.assertEqual((item['cls_id'], 'str_armour' in item['tags'], 'body_armour' in item['tags']),
                         ('Body Armour', True, True))
        self.assertEqual([(m['fam'].split('|')[0] if m['fam'] else None, m['tier']) for m in item['mods'] if m['kind'] == 'explicit'], [
            ('IncreasedLife', 7), ('LocalIncreasedArmourAndLife', 5), ('LocalPhysicalDamageReductionRating', 10),
            ('LightningResistance', 5), ('Strength', 8), ('FireResistance', 8)])
        tiers = {t['tier']: t for t in gamedata.tiers(cat['mods'][item['mods'][1]['fam']], item['tags'])}
        self.assertEqual(tiers[7]['vals'], [[85, 99]])

    @unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
    def test_real_item_as_the_game_1_0_writes_it(self):
        """Пара к test_real_item_on_the_real_catalogue на текущих данных игры 1.0 (каталог 1.0.0.2-early от 11.12.2026 22:40).
        Настоящих копий предметов 1.0 у проекта ещё нет: копия — та же вещь, какой её написал бы клиент 1.0. Здоровье в 1.0
        выше с тира 33-го уровня (work/dat/reports/mods-1.0.md): +95 на нательном доспехе — ступень 8 из 13 (IncreasedLife6,
        80–99, таблица Mods игры 1.0.0.2), а не 7 (85–99), как в 0.5.5; ступень 7 в 1.0 — 100–119. Остальные пять свойств
        вещи в 1.0 те же — семейства и ступени узнаются как прежде."""
        import gamedata
        cat = gamedata.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'catalog', 'data'))
        text = REAL.replace('{ Префикс "Массивный" (Уровень: 7) — Здоровье }\n+95(85-99) к максимуму здоровья',
                            '{ Префикс "Массивный" (Уровень: 8) — Здоровье }\n+95(80-99) к максимуму здоровья')
        self.assertNotEqual(text, REAL)
        item = itemcopy.identify(cat, itemcopy.parse(text))
        self.assertEqual([(m['fam'].split('|')[0] if m['fam'] else None, m['tier']) for m in item['mods'] if m['kind'] == 'explicit'], [
            ('IncreasedLife', 8), ('LocalIncreasedArmourAndLife', 5), ('LocalPhysicalDamageReductionRating', 10),
            ('LightningResistance', 5), ('Strength', 8), ('FireResistance', 8)])
        tiers = {t['tier']: t for t in gamedata.tiers(cat['mods'][item['mods'][1]['fam']], item['tags'])}
        self.assertEqual((tiers[8]['vals'], tiers[7]['vals']), ([[80, 99]], [[100, 119]]))


class ClientLanguageTest(unittest.TestCase):
    """Копия предмета на любом из языков игры: подписи, классы, базы и строки свойств — из таблиц игры в каталоге."""

    @classmethod
    def setUpClass(cls):
        import gamedata
        cls.cat = gamedata.load(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'catalog', 'data'))
        if not cls.cat or 'ja' not in cls.cat['lang']:
            raise unittest.SkipTest('в каталоге нет языков клиента')
        itemcopy.use_catalog(cls.cat)

    @classmethod
    def tearDownClass(cls):
        itemcopy.use_catalog(None)          # прочим проверкам — встроенные подписи

    def copy_in(self, lang, mods):
        """Полные латы с аффиксами mods [(gen, тир, ключ строки, число)] — копией клиента на языке lang."""
        pack, c = self.cat['lang'][lang], self.cat['lang'][lang]['copy']
        cls_word = next(w for w, cid in pack['classes'].items() if cid == 'Body Armour')
        rare = next(w for w, k in c['rarities'].items() if k == 'rare')
        out = ['%s: %s' % (c['class'], cls_word), '%s: %s' % (c['rarity'], rare), 'Name', pack['bases']['Full Plate'],
               '--------', '%s: %d' % (c['ilvl'], 47), '--------']
        for gen, tier, key, value in mods:
            head = c['prefix' if gen == 'prefix' else 'suffix'].replace('{0}', 'X')
            out.append('{ %s %s }' % (head, c['tier'].replace('{0}', str(tier))))
            out.append(pack['stats'][key][0].replace('#', str(value), 1))
        return '\n'.join(out)

    def test_same_item_in_every_language(self):
        mods = [('prefix', 2, 'base_maximum_life', 25), ('suffix', 3, 'base_fire_damage_resistance_%', 6)]
        want = None
        for lang in ('ru', 'en', 'de', 'fr', 'ja', 'ko', 'th', 'zh-Hant', 'es', 'pt', 'tr'):
            item = itemcopy.identify(self.cat, itemcopy.parse(self.copy_in(lang, mods)))
            got = (item['lang'], item['cls_id'], item['base_en'], [(m['gen'], m['tier'], m['fam']) for m in item['mods']])
            want = want or ('', 'Body Armour', 'Full Plate', got[3])
            self.assertEqual(got[1:], want[1:], lang)
            self.assertEqual(got[0], lang)
            self.assertTrue(all(f for _, _, f in got[3]), lang)

    def unique_in(self, lang):
        """«Ремень Мегинорда» (Meginord's Girdle) копией клиента на языке lang (Ctrl+Alt+C): собственные свойства базы,
        свойства уникального и строки описания. Имя — как его пишет клиент этого языка (тайский — по-английски)."""
        pack, c = self.cat['lang'][lang], self.cat['lang'][lang]['copy']
        cls_word = next(w for w, cid in pack['classes'].items() if cid == 'Belt')
        unique = next(w for w, k in c['rarities'].items() if k == 'unique')
        name = next((w for w, en in (pack.get('uniques') or {}).items() if en == "Meginord's Girdle"), "Meginord's Girdle")
        line = lambda key, value: pack['stats'][key][0].replace('#', value, 1)
        return '\n'.join(['%s: %s' % (c['class'], cls_word), '%s: %s' % (c['rarity'], unique), name,
                          pack['bases']['Rawhide Belt'], '--------', '%s: %d' % (c['ilvl'], 11), '--------',
                          '{ %s }' % c['implicit'], line('flask_life_to_recover_+%', '20(20-30)'),
                          '{ %s }' % c['implicit'], line('local_charm_slots', '1(1-3)'), '--------',
                          '{ %s }' % c['uniqueMod'], line('additional_strength', '+43(40-50)'),
                          '{ %s }' % c['uniqueMod'], line('base_cold_damage_resistance_%', '+11(10-15)'),
                          '{ %s }' % c['uniqueMod'], line('flask_charges_gained_+%', '100'),
                          '{ %s }' % c['uniqueMod'], line('flask_charges_used_+%', '50'),
                          '--------', 'Kaom', 'Meginord'])

    # имя нераскрытого аффикса в заголовке копии — строка игры UnifiedCraftingCategoryVeiled («Завуалированный»); его
    # узнавание на имени не держится (условие ведущей к заданию 27): здесь оно — для правдивой копии
    VEILED = {'ru': 'Завуалированный', 'en': 'Veiled', 'de': 'Verhüllt', 'es': 'Encriptado', 'fr': 'Crypté', 'ja': 'ヴェール',
              'ko': '장막', 'pt': 'Oculto', 'th': 'ผนึก', 'zh-Hant': '隱匿', 'tr': 'Gizemli'}

    def test_veiled_line_in_every_language(self):
        """Задание 27: нераскрытое очернённое свойство на любом из десяти языков клиента. Кость брошена, свойство не
        раскрыто: заголовок аффикса без ступени, строка без чисел — «Очернённый префикс» / «Очернённый суффикс» (строки
        игры ItemDisplayVeiledPrefix / ItemDisplayVeiledSuffix, каталог: copy). Строка узнаётся строками языка клиента;
        место её стороны помощник крафта читает очернённым (вторая кость не ляжет), обычная строка — нет. Место раскрытия и его кнопку каталог
        знает на каждом языке (ui: UnveilingUITitle, у турецкого клиента — AbyssWellInteractableText: окно он пишет
        по-английски; UnveilingWindowUnveilButton)."""
        import craftplan
        for lang, name in self.VEILED.items():
            pack, c = self.cat['lang'][lang], self.cat['lang'][lang]['copy']
            self.assertTrue(c.get('veiledPrefix') and c.get('veiledSuffix'), lang)
            self.assertTrue((pack.get('ui') or {}).get('well') and (pack.get('ui') or {}).get('reveal'), lang)
            for gen, label in (('prefix', c['veiledPrefix']), ('suffix', c['veiledSuffix'])):
                text = self.copy_in(lang, [('prefix', 2, 'base_maximum_life', 25)]) + '\n{ %s }\n%s' % (
                    c[gen].replace('{0}', name), label)
                item = itemcopy.identify(self.cat, itemcopy.parse(text))
                self.assertEqual((item['lang'], [itemcopy.veiled(m, lang) for m in item['mods']]), (lang, [None, gen]), gen)
                thing = craftplan.copied_item(self.cat, item)
                self.assertEqual([(m['side'], m['how']) for m in thing['mods']],
                                 [('P', None), ('P' if gen == 'prefix' else 'S', 'desecrated')], (lang, gen))

    def test_unique_item_in_every_language(self):
        """Уникальный предмет на любом языке клиента: его свойства — свойства уникального (не аффиксы и не «прочее»),
        они идут в статы героя; по имени он находится в каталоге — у него своя картинка, а не рисунок базы."""
        import gamedata
        import itemstats
        for lang in ('ru', 'en', 'de', 'fr', 'ja', 'ko', 'th', 'zh-Hant', 'es', 'pt', 'tr'):
            item = itemcopy.identify(self.cat, itemcopy.parse(self.unique_in(lang)))
            self.assertEqual((item['rarity'], item['cls_id'], item['base_en']), ('unique', 'Belt', 'Rawhide Belt'), lang)
            self.assertEqual([m['kind'] for m in item['mods']], ['implicit'] * 2 + ['unique'] * 4, lang)
            self.assertEqual(gamedata.find_unique(self.cat, lang, item['name'], item['base_en'])[0], "Meginord's Girdle", lang)
            self.assertEqual(gamedata.item_icon(self.cat, item), 'uniq-meginordsgirdle', lang)
            p = itemstats.passport(self.cat, item)
            self.assertEqual((p['stats'].get('str'), p['stats'].get('res_cold')), (43, 11), lang)
            self.assertEqual({x['src'] for x in p['parts']['str'] + p['parts']['res_cold']}, {'unique'}, lang)

    def test_turkish_client(self):
        """Копия турецкого клиента (игра 1.0): знак процента перед числом — местный процент брони считается процентом, как
        у русской копии («%40 zırh artışı» на латах — броня +40% самой вещи, а не +40 брони); в имени волшебного предмета с
        суффиксом база стоит притяжательной формой («… Yakut Yüzüğü» при «Yakut Yüzük») — база всё равно находится."""
        import itemstats
        key = 'local_physical_damage_reduction_rating_+%'
        self.assertTrue(self.cat['lang']['tr']['stats'][key][0].startswith('%#'))
        for lang in ('ru', 'tr'):
            item = itemcopy.identify(self.cat, itemcopy.parse(self.copy_in(lang, [('prefix', 3, key, 40)])))
            self.assertEqual([m['fam'] for m in item['mods']],
                             ['LocalPhysicalDamageReductionRatingPercent|prefix|' + key], lang)
            local = itemstats.passport(self.cat, item)['local']
            self.assertEqual((local['armour']['pct'], local['armour']['flat']), (40, 0), lang)
        pack, c = self.cat['lang']['tr'], self.cat['lang']['tr']['copy']
        self.assertEqual((pack['bases']['Ruby Ring'], pack['basesPossessive']['Ruby Ring']), ('Yakut Yüzük', 'Yakut Yüzüğü'))
        text = '\n'.join(['%s: %s' % (c['class'], next(w for w, cid in pack['classes'].items() if cid == 'Ring')),
                          '%s: %s' % (c['rarity'], next(w for w, k in c['rarities'].items() if k == 'magic')),
                          'Isıtılmış Yakut Yüzüğü', '--------', '%s: %d' % (c['ilvl'], 30)])
        item = itemcopy.identify(self.cat, itemcopy.parse(text))
        self.assertEqual((item['lang'], item['cls_id'], item['base_en']), ('tr', 'Ring', 'Ruby Ring'))

    def test_unique_name_shared_by_two_uniques(self):
        """Одно имя у двух уникальных на языке клиента (по-немецки «Atziris Verachtung»): выбирает база; не выбрала —
        уникальный не назван (картинкой остаётся рисунок базы, а не чужого предмета)."""
        import gamedata
        layer = self.cat['lang']['de'].get('uniques') or {}
        shared = next(((local, ens) for local, ens in layer.items() if isinstance(ens, list)), None)
        if shared is None:
            self.skipTest('в каталоге нет общих имён')
        local, ens = shared
        base = self.cat['uniques'][ens[1]]['bases'][0]
        self.assertEqual(gamedata.find_unique(self.cat, 'de', local, base)[0], ens[1])
        self.assertIsNone(gamedata.find_unique(self.cat, 'de', local, None))
        item = {'rarity': 'unique', 'lang': 'de', 'name': local, 'base_en': 'Rawhide Belt'}
        self.assertEqual(gamedata.item_icon(self.cat, item), gamedata.base_icon(self.cat, item))

    def test_affix_headers_of_other_languages(self):
        # японские кавычки «」», французские «ёлочки» и пробел перед двоеточием, тайское «ремесленное» после имени
        ja = itemcopy._mod_head('プレフィックスモッド「健康」 (ティア: 4) — ライフ', itemcopy.copy_lang('アイテムクラス: 指輪'))
        self.assertEqual((ja['gen'], ja['name'], ja['tier']), ('prefix', '健康', 4))
        fr = itemcopy._mod_head('Préfixe : « Sain » (Palier : 2) — Vie', itemcopy.copy_lang("Classe d'objet : Bagues"))
        self.assertEqual((fr['gen'], fr['name'], fr['tier']), ('prefix', 'Sain', 2))
        th = itemcopy.copy_lang('ชนิดไอเทม: แหวน')
        crafted = itemcopy._mod_head('ม็อดซัฟฟิกซ์ "X" ที่ถูกคราฟท์ (อันดับ: 1)', th)
        self.assertEqual((crafted['gen'], crafted.get('how'), crafted['tier']), ('suffix', 'crafted', 1))

    def test_requirements_with_a_wide_colon(self):
        import itemstats
        pack = self.cat['lang']['zh-Hant']
        words = pack['words']
        plain = [itemcopy.stat_line('%s：%s 36，54 %s' % (words['requires'], words['level'][0], words['str'][0]))]
        props, req, sockets = itemstats._props(pack, plain)
        self.assertEqual(req, {'level': 36, 'str': 54})


# Самоцветы автора из русского клиента (Ctrl+Alt+C, 2026-12-07): work/jewels/samples/ — по ним сверен вид копии самоцвета.
JEWEL_HINT = ('Поместите в доступное гнездо для самоцветов на дереве пассивных умений. Чтобы вынуть из гнезда, щёлкните по '
              'нему правой кнопкой мыши.')
SAPPHIRES = [
    '''Класс предмета: Самоцветы
Редкость: Редкий
Колючее мерцание
Сапфир
--------
Уровень предмета: 76
--------
{ Префикс "Мистический" (Уровень: 1) — Урон, Чародейский }
15(5-15)% увеличение урона от чар
{ Префикс "Распространяющий" (Уровень: 1) — Чародейский, Проклятие }
10(8-12)% увеличение области действия проклятий
{ Суффикс "зачарования" (Уровень: 1) — Чародейский, Скорость }
3(2-4)% повышение скорости сотворения чар
{ Суффикс "акклиматизации" (Уровень: 1) — Стихийный, Огонь, Холод, Молния, Сопротивление, Приспешник }
Приспешники имеют +9(5-10)% к сопротивлению всем стихиям
--------
''' + JEWEL_HINT,
    '''Класс предмета: Самоцветы
Редкость: Редкий
Отвратительная звезда
Сапфир
--------
Уровень предмета: 79
--------
{ Префикс "Застывающий" (Уровень: 1) — Урон, Стихийный, Холод }
6(5-15)% увеличение урона от холода
{ Префикс "Безмятежный" (Уровень: 1) — Энергетический щит }
14(10-15)% ускорение начала перезарядки энергетического щита
{ Суффикс "дикости" (Уровень: 1) — Скорость }
4(2-4)% повышение скорости умений будучи превращенным
{ Суффикс "акклиматизации" (Уровень: 1) — Стихийный, Огонь, Холод, Молния, Сопротивление, Приспешник }
Приспешники имеют +5(5-10)% к сопротивлению всем стихиям
--------
''' + JEWEL_HINT,
    '''Класс предмета: Самоцветы
Редкость: Редкий
Проклятый хрусталь
Сапфир
--------
Уровень предмета: 76
--------
{ Префикс "Мерцающий" (Уровень: 1) — Энергетический щит }
19(10-20)% увеличение максимума энергетического щита
{ Префикс "Вздрагивающий" (Уровень: 1) — Стихийный, Молния, Состояние }
15(10-15)% увеличение силы накладываемого вами шока
{ Суффикс "барьеров" (Уровень: 1) }
Дарует дополнительный порог оглушения в размере 11(5-15)% от максимума энергетического щита
{ Суффикс "закалки" (Уровень: 1) — Состояние }
Дарует дополнительный порог состояний в размере 14(5-15)% от максимума энергетического щита
--------
''' + JEWEL_HINT,
    '''Класс предмета: Самоцветы
Редкость: Редкий
Племенной узор
Сапфир
--------
Уровень предмета: 22
--------
{ Префикс "Хаотический" (Уровень: 1) — Урон, Хаос }
7(7-13)% увеличение урона хаосом
{ Префикс "Жертвенный" (Уровень: 1) — Здоровье, Приспешник }
22(15-25)% увеличение максимума здоровья подношений
{ Суффикс "ледников" (Уровень: 1) — Стихийный, Холод, Состояние }
17(10-20)% повышение скорости накопления шкалы заморозки боевыми посохами
{ Суффикс "паралича" (Уровень: 1) — Стихийный, Молния, Состояние }
25(15-25)% увеличение длительности шока
--------
''' + JEWEL_HINT,
]


def _real_catalogue():
    import gamedata
    return gamedata.load(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'catalog', 'data'))


class JewelCopyTest(unittest.TestCase):
    """Копия самоцвета из русского клиента на настоящем каталоге: класс «Самоцветы» -> база -> вид; у каждой строки —
    семейство, сторона, ступень и свойство игры (mod); паспорт кладёт строки в статы героя теми же слоями, что узлы
    дерева."""

    @classmethod
    def setUpClass(cls):
        cls.cat = _real_catalogue()
        if not cls.cat or not cls.cat.get('jewels'):
            raise unittest.SkipTest('в каталоге нет самоцветов')
        itemcopy.use_catalog(cls.cat)

    @classmethod
    def tearDownClass(cls):
        itemcopy.use_catalog(None)

    def copy(self, text, cat=None):
        return itemcopy.identify(cat or self.cat, itemcopy.parse(text))

    def old(self):
        """Мир 0.5.5.10 на время проверки: каталог по папке (pinned) и подписи копии — его (itemcopy.use_catalog)."""
        cat = pinned.catalog()
        itemcopy.use_catalog(cat)
        self.addCleanup(itemcopy.use_catalog, self.cat)
        return cat

    @pinned.world
    def test_authors_sapphires(self):
        """Самоцветы автора из клиента 0.5.5 на каталоге того же мира 0.5.5.10 (по папке): у каждой строки — семейство."""
        cat = self.old()
        want = [
            [('prefix', 'WeaponSpellDamage', 'JewelSpellDamage'), ('prefix', 'CurseAreaOfEffect', 'JewelCurseArea'),
             ('suffix', 'IncreasedCastSpeed', 'JewelCastSpeed'), ('suffix', 'MinionElementalResistance', 'JewelMinionResistances')],
            [('prefix', 'ColdDamagePercentage', 'JewelColdDamage'), ('prefix', 'EnergyShieldDelay', 'JewelEnergyShieldDelay'),
             ('suffix', 'ShapeshiftSkillSpeedForJewel', 'JewelShapeshiftSpeed'),
             ('suffix', 'MinionElementalResistance', 'JewelMinionResistances')],
            [('prefix', 'GlobalEnergyShieldPercent', 'JewelEnergyShield'), ('prefix', 'ShockEffect', 'JewelShockEffect'),
             ('suffix', 'StunThresholdfromEnergyShield', 'JewelStunThresholdfromEnergyShield'),
             ('suffix', 'AilmentThresholdfromEnergyShield', 'JewelAilmentThresholdfromEnergyShield')],
            [('prefix', 'IncreasedChaosDamage', 'JewelChaosDamage'), ('prefix', 'OfferingLife', 'JewelOfferingLife'),
             ('suffix', 'QuarterstaffFreezeBuildup', 'JewelQuarterstaffFreezeBuildup'), ('suffix', 'ShockDuration', 'JewelShockDuration')]]
        for text, mods, ilvl in zip(SAPPHIRES, want, (76, 79, 76, 22)):
            item = self.copy(text, cat)
            self.assertEqual((item['cls'], item['cls_id'], item['base_en'], item['rarity'], item['ilvl'], item['corrupted']),
                             ('Самоцветы', 'Jewel', 'Sapphire', 'rare', ilvl, False))
            # семейство самоцвета — с доменом игры в ключе; ступень одна — «Уровень: 1»
            self.assertEqual([(m['gen'], m['fam'].split('|')[0], m['mod']) for m in item['mods']], mods)
            self.assertTrue(all(m['fam'].endswith('|misc') and m['tier'] == 1 and m['kind'] == 'explicit' and 'how' not in m
                                for m in item['mods']))
            # подсказка «Поместите в доступное гнездо…» — строкой без свойства, как подсказки прочих предметов
            self.assertEqual([p['text'] for p in item['plain']], [JEWEL_HINT])
            self.assertNotIn('radius', item)
        # заголовок без меток («{ Суффикс "барьеров" (Уровень: 1) }») — свойство как свойство
        self.assertEqual(self.copy(SAPPHIRES[2], cat)['mods'][2]['tags'], [])

    @pinned.world
    def test_lines_that_are_not_ordinary(self):
        """Строки, которые не из обычного набора вида: ремесленная (жидкая эмоция), очернённая, зачарование осквернения;
        утерянный с радиусом и строками в обёртке. Вид заголовков — как у вещей (копии таких самоцветов у автора ещё нет).
        Мир 0.5.5.10 (каталог по папке, pinned)."""
        cat = self.old()
        ru = cat['lang']['ru']['stats']

        def line(key, *nums):
            out = ru[key][0]
            for n in nums:
                out = out.replace('#', n, 1)
            return out
        text = '\n'.join([
            'Класс предмета: Самоцветы', 'Редкость: Редкий', 'Имя', 'Сапфир', '--------', 'Уровень предмета: 80', '--------',
            '{ Ремесленное Префикс "" (Уровень: 1) }', line('local_maximum_suffixes_allowed_+', '+1'),
            '{ Ремесленное Суффикс "" (Уровень: 1) }', line('recover_%_maximum_life_on_kill', '2(1-2)'),
            '{ Очернённое Префикс "Беспросветный" (Уровень: 1) — Защита, Урон }',
            line('physical_damage_reduction_rating_+%', '7(5-10)'), line('spell_damage_+%', '6(4-8)'),
            '--------', '{ Улучшение от осквернения }', line('additional_strength', '+15'), '--------', 'Осквернено'])
        item = self.copy(text, cat)
        got = [(m['kind'], m['gen'], m.get('how'), m.get('fam'), m.get('mod')) for m in item['mods']]
        self.assertEqual(got, [
            ('explicit', 'prefix', 'crafted', None, 'CraftedJewelAdditionalSuffixAllowed'),
            # жизнь при убийстве — из набора Сапфира: семейство есть, свойство — его ступень
            ('explicit', 'suffix', 'crafted', 'MaximumLifeOnKillPercent|suffix|recover_%_maximum_life_on_kill|misc',
             'JewelLifeonKill'),
            ('explicit', 'prefix', 'desecrated', None, 'AbyssModJewelPrefixSpellDamageArmour'),
            # число решает, обычное зачарование или усиленное сферой Югула
            ('enchant', None, None, None, 'CorruptionUpgradeJewelStrength1')])
        self.assertTrue(item['corrupted'])
        weak = self.copy(text.replace(line('additional_strength', '+15'), line('additional_strength', '+5')), cat)
        self.assertEqual(weak['mods'][3]['mod'], 'CorruptionJewelStrength1')
        # у Изумруда жизнь при убийстве — не своего набора: семейства нет, свойство — строка ремесленных свойств эмоций
        emerald = self.copy(text.replace('\nСапфир\n', '\nИзумруд\n'), cat)
        self.assertEqual((emerald['base_en'], emerald['mods'][1].get('fam'), emerald['mods'][1].get('mod')),
                         ('Emerald', None, 'JewelLifeonKill'))
        lost = '\n'.join([
            'Класс предмета: Самоцветы', 'Редкость: Редкий', 'Имя', 'Утерянный сапфир', '--------', 'Радиус: Большой',
            '--------', 'Уровень предмета: 80', '--------',
            '{ Префикс "Великий" (Уровень: 1) }', ru['local_jewel_display_radius_change'][1],
            '{ Префикс "Леденящий" (Уровень: 1) — Урон, Стихийный, Холод }', line('radius_small:cold_damage_+%', '2(1-2)')])
        item = self.copy(lost, cat)
        self.assertEqual((item['base_en'], item['radius']), ('Time-Lost Sapphire', 'large'))
        self.assertEqual([(m['fam'].split('|')[2], m['mod']) for m in item['mods']], [
            ('local_jewel_effect_base_radius local_jewel_display_radius_change', 'JewelRadiusLargeSize'),
            ('radius_small:cold_damage_+%', 'JewelRadiusColdDamage')])
        self.assertEqual(cat['mods'][item['mods'][1]['fam']]['rad'], 'small')

    @unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
    def test_authors_sapphires_in_1_0(self):
        """Пара к test_authors_sapphires на текущих данных игры 1.0 (каталог 1.0.0.2-early от 11.12.2026 22:40; аффиксы —
        catalog/dat_mods.py из таблицы Mods игры 1.0.0.2). Копий самоцветов из клиента 1.0 у проекта ещё нет. Три строки
        самоцветов автора из 0.5.5 в игре 1.0 другие: скорости умений в облике зверя у Сапфира больше нет (семейства
        ShapeshiftSkillSpeedForJewel в каталоге 1.0 нет), порог оглушения и порог состояний от энергощита — новые свойства
        add_%_maximum_energy_shield_to_stun_threshold / …_to_ailment_threshold со строкой «Добавляет #% от максимума
        энергетического щита к вашему порогу …» и ступенью 8–12 (в 0.5.5 — «Дарует дополнительный порог … в размере #%», 5–15).
        Копия 0.5.5 читается и на 1.0: такая строка остаётся свойством своей стороны без семейства (не падение и не чужое
        семейство). Тот же самоцвет, как его напишет клиент 1.0, узнаётся целиком."""
        none = lambda item: [(m['gen'], (m['fam'] or '').split('|')[0] or None) for m in item['mods']]  # noqa: E731
        self.assertEqual(none(self.copy(SAPPHIRES[1])), [('prefix', 'ColdDamagePercentage'), ('prefix', 'EnergyShieldDelay'),
                                                         ('suffix', None), ('suffix', 'MinionElementalResistance')])
        old = self.copy(SAPPHIRES[2])
        self.assertEqual(none(old), [('prefix', 'GlobalEnergyShieldPercent'), ('prefix', 'ShockEffect'), ('suffix', None),
                                     ('suffix', None)])
        self.assertTrue(all(m['kind'] == 'explicit' and m['tier'] == 1 for m in old['mods']))
        for text in (SAPPHIRES[0], SAPPHIRES[3]):
            self.assertTrue(all(m['fam'] for m in self.copy(text)['mods']))
        ru = self.cat['lang']['ru']['stats']
        stun, ailment = (ru['add_%%_maximum_energy_shield_to_%s_threshold' % k][0] for k in ('stun', 'ailment'))
        now = (SAPPHIRES[2].replace('19(10-20)% увеличение', '17(12-18)% увеличение')
               .replace('Дарует дополнительный порог оглушения в размере 11(5-15)% от максимума энергетического щита',
                        stun.replace('#', '11(8-12)'))
               .replace('Дарует дополнительный порог состояний в размере 14(5-15)% от максимума энергетического щита',
                        ailment.replace('#', '12(8-12)')))
        self.assertEqual(now.count('(8-12)'), 2)
        item = self.copy(now)
        self.assertEqual([(m['gen'], m['fam'].split('|')[0], m['mod']) for m in item['mods']], [
            ('prefix', 'GlobalEnergyShieldPercent', 'JewelEnergyShield'), ('prefix', 'ShockEffect', 'JewelShockEffect'),
            ('suffix', 'StunThresholdfromEnergyShield', 'JewelStunThresholdfromEnergyShield'),
            ('suffix', 'AilmentThresholdfromEnergyShield', 'JewelAilmentThresholdfromEnergyShield')])

    @unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
    def test_lines_that_are_not_ordinary_in_1_0(self):
        """Пара к test_lines_that_are_not_ordinary на текущих данных игры 1.0 (каталог 1.0.0.2-early от 11.12.2026 22:40).
        Ремесленные, очернённая строка и зачарование осквернения в 1.0 читаются так же. Утерянный самоцвет другой: в 1.0
        большой радиус — своё семейство JewelRadiusLargerRadiusTwo (Mods.JewelRadiusLargeSize игры 1.0.0.2: радиус 300,
        «до большого», и третий стат local_jewel_small_passive_in_radius_effect_+% = −25), и клиент пишет его двумя строками —
        «Улучшает радиус до большого» и «25% ослабление эффекта малых пассивных умений в радиусе»; в семействе
        JewelRadiusLargerRadius осталась только средняя ступень. Копий утерянных самоцветов 1.0 у проекта нет — копия
        собрана по строкам каталога (lang-ru.json)."""
        ru = self.cat['lang']['ru']['stats']

        def line(key, *nums, form=0):
            out = ru[key][form]
            for n in nums:
                out = out.replace('#', n, 1)
            return out
        text = '\n'.join([
            'Класс предмета: Самоцветы', 'Редкость: Редкий', 'Имя', 'Сапфир', '--------', 'Уровень предмета: 80', '--------',
            '{ Ремесленное Префикс "" (Уровень: 1) }', line('local_maximum_suffixes_allowed_+', '+1'),
            '{ Ремесленное Суффикс "" (Уровень: 1) }', line('recover_%_maximum_life_on_kill', '2(1-2)'),
            '{ Очернённое Префикс "Беспросветный" (Уровень: 1) — Защита, Урон }',
            line('physical_damage_reduction_rating_+%', '7(5-10)'), line('spell_damage_+%', '6(4-8)'),
            '--------', '{ Улучшение от осквернения }', line('additional_strength', '+15'), '--------', 'Осквернено'])
        self.assertEqual([(m['kind'], m.get('how'), m.get('mod')) for m in self.copy(text)['mods']], [
            ('explicit', 'crafted', 'CraftedJewelAdditionalSuffixAllowed'), ('explicit', 'crafted', 'JewelLifeonKill'),
            ('explicit', 'desecrated', 'AbyssModJewelPrefixSpellDamageArmour'), ('enchant', None, 'CorruptionUpgradeJewelStrength1')])
        lost = '\n'.join([
            'Класс предмета: Самоцветы', 'Редкость: Редкий', 'Имя', 'Утерянный сапфир', '--------', 'Радиус: Большой',
            '--------', 'Уровень предмета: 80', '--------',
            '{ Префикс "Великий" (Уровень: 1) }', ru['local_jewel_display_radius_change'][1],
            line('local_jewel_small_passive_in_radius_effect_+%', '25', form=1),
            '{ Префикс "Леденящий" (Уровень: 1) — Урон, Стихийный, Холод }', line('radius_small:cold_damage_+%', '2(1-2)')])
        item = self.copy(lost)
        self.assertEqual((item['base_en'], item['radius']), ('Time-Lost Sapphire', 'large'))
        self.assertEqual([(m['fam'].split('|')[0], m['mod'], m['values']) for m in item['mods']], [
            ('JewelRadiusLargerRadiusTwo', 'JewelRadiusLargeSize', [[], [25.0]]), ('ColdDamagePercentage', 'JewelRadiusColdDamage', [[2.0]])])
        self.assertEqual(self.cat['mods'][item['mods'][0]['fam']]['stats'],
                         ['local_jewel_effect_base_radius', 'local_jewel_display_radius_change',
                          'local_jewel_small_passive_in_radius_effect_+%'])
        self.assertEqual(self.cat['mods'][item['mods'][1]['fam']]['rad'], 'small')

    def test_passport_layers_like_tree_nodes(self):
        import heromodel
        import itemstats
        item = self.copy(SAPPHIRES[2])
        p = itemstats.passport(self.cat, item)
        # «19% увеличение максимума ЭЩ» самоцвета — тот же слой, что у узла дерева с тем же свойством игры
        node = heromodel.node_parts(self.cat, {'n': [['maximum_energy_shield_+%', 19]]}, ['n'])
        self.assertEqual([(x['stat'], x['layer'], x['v']) for x in p['layered']], [('es', 'inc', 19)])
        self.assertEqual(node['es']['inc'], [(19, 'tree')])
        self.assertEqual(p['affixes'], {'prefix': 2, 'suffix': 2})
        # зачарование осквернения «+15 к силе» — плоско, как узел «+15 к силе»
        corrupt = self.copy('\n'.join(['Класс предмета: Самоцветы', 'Редкость: Редкий', 'Имя', 'Сапфир', '--------',
                                       'Уровень предмета: 80', '--------', '{ Улучшение от осквернения }', '+15 к силе',
                                       '--------', 'Осквернено']))
        q = itemstats.passport(self.cat, corrupt)
        self.assertEqual(q['parts']['str'], [{'v': 15, 'src': 'enchant', 'text': '+15 к силе'}])
        self.assertEqual(heromodel.node_parts(self.cat, {'n': [['additional_strength', 15]]}, ['n'])['str']['flat'],
                         [(15, 'tree')])
        # строка радиуса утерянного в стат героя напрямую не идёт: её даёт каждый узел в радиусе
        lost = self.copy('\n'.join(['Класс предмета: Самоцветы', 'Редкость: Редкий', 'Имя', 'Утерянный сапфир', '--------',
                                    'Уровень предмета: 80', '--------', '{ Префикс "Мерцающий" (Уровень: 1) }',
                                    'Малые пассивные умения в радиусе также дают: 2(2-3)% увеличение максимума '
                                    'энергетического щита']))
        r = itemstats.passport(self.cat, lost)
        self.assertEqual((r['stats'], r['layered'], r['other']), ({}, [], 1))

    def test_quality_and_its_kind(self):
        import itemstats
        # вид качества от катализатора — как его пишет клиент (точных слов копии самоцвета пока нет: здесь — по образцу)
        text = SAPPHIRES[2].replace('--------\nУровень предмета: 76',
                                    '--------\nКачество (свойства защиты): +20% (augmented)\n--------\nУровень предмета: 76')
        p = itemstats.passport(self.cat, self.copy(text))
        self.assertEqual((p['props'], p['kinds']), ({'quality': 20}, {'quality': 'свойства защиты'}))
        plain = itemstats.passport(self.cat, self.copy(SAPPHIRES[2].replace(
            '--------\nУровень предмета: 76', '--------\nКачество: +7%\n--------\nУровень предмета: 76')))
        self.assertEqual(plain['props'], {'quality': 7})
        self.assertNotIn('kinds', plain)

    def test_own_stats_take_jewel_lines_but_not_radius_lines(self):
        import gamedata
        lines = gamedata.affix_lines(self.cat)
        # строка самоцвета — то же свойство героя, что на вещи; строка утерянного в обёртке радиуса — нет: её даёт узел
        self.assertEqual(lines['minion_elemental_resistance_%'], ('minion_elemental_resistance_%',))
        self.assertFalse([k for k in lines if k.startswith('radius_')])
        self.assertTrue([k for f in self.cat['mods'].values() if f.get('rad') for k in f['lines']])

    def test_other_items_are_read_as_before(self):
        # доспех: ни свойства игры (mod), ни радиуса — часть самоцветов о нём не знает
        item = self.copy(REAL)
        self.assertEqual(item['cls_id'], 'Body Armour')
        self.assertFalse([m for m in item['mods'] if 'mod' in m])
        self.assertNotIn('radius', item)


if __name__ == '__main__':
    unittest.main()
