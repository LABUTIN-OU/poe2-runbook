# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Руки (hands.py): матрица «основная × вторая» по всем классам каталога против той, что сверена с вики (остановка 1
задания «руки», 2026-12-01), исключения дерева и предметов, ответ fit и его слова, роли слотов.
Запуск: python -X utf8 -m unittest planner.test_hands"""
import json
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gamedata  # noqa: E402
import hands  # noqa: E402

CAT = gamedata.load(HERE.parent / 'catalog' / 'data')
HAVE = bool(CAT and CAT.get('hands'))

# Матрица, сверенная с вики (Weapon — Summary, Off-hand, Sceptre, Dual wielding, страницы классов; 01.12): строка —
# основная рука (сначала пустая), столбец — вторая (сначала пустая), 1 — можно. Порядок классов — как в таблице правил.
# Игра 1.0: класса Shield нет — три класса щитов (TowerShield, Targe, CrestShield) встают туда же, где был он
# (catalog/extra/hands.json, источники ggg-1.0-notes и game-classes-1.0): его столбец — три одинаковых.
ORDER = ['Sceptre', 'Wand', 'Staff', 'Spear', 'Flail', 'One Hand Mace', 'One Hand Axe', 'One Hand Sword', 'Dagger', 'Claw',
         'Bow', 'Crossbow', 'Warstaff', 'Talisman', 'TrapTool', 'Two Hand Axe', 'Two Hand Mace', 'Two Hand Sword', 'FishingRod',
         'TowerShield', 'Targe', 'CrestShield', 'Buckler', 'Focus', 'Quiver']
MATRIX = {
    None:             '10000000000000000000111110',
    'Sceptre':        '10000000000000000000111110',
    'Wand':           '11000000000000000000111110',
    'Staff':          '10000000000000000000000000',
    'Spear':          '11000000000000000000111110',
    'Flail':          '11000000000000000000111110',
    'One Hand Mace':  '11000010000000000000111110',
    'One Hand Axe':   '11000001000000000000111110',
    'One Hand Sword': '11000000100000000000111110',
    'Dagger':         '11000000010000000000111110',
    'Claw':           '10000000001000000000000000',
    'Bow':            '10000000000000000000000001',
}
for c in ('Crossbow', 'Warstaff', 'Talisman', 'TrapTool', 'Two Hand Axe', 'Two Hand Mace', 'Two Hand Sword', 'FishingRod'):
    MATRIX[c] = '1' + '0' * 25
for c in ('TowerShield', 'Targe', 'CrestShield', 'Buckler', 'Focus', 'Quiver'):
    MATRIX[c] = '0' * 26
# что каждое исключение добавляет к матрице
EXTRA = {
    'giants-blood': {(m, o) for m in ('Two Hand Axe', 'Two Hand Mace', 'Two Hand Sword')
                     for o in ('TowerShield', 'Targe', 'CrestShield', 'Buckler', 'Focus', 'Sceptre', m, m.replace('Two', 'One'))}
                    | {(m.replace('Two', 'One'), m) for m in ('Two Hand Axe', 'Two Hand Mace', 'Two Hand Sword')},
    'lord-of-the-wilds': {('Talisman', 'Sceptre')},
    'instruments-of-power': {('Staff', 'Focus')},
    'arcane-archery': {('Bow', 'Wand')},
}

SCEPTRE = {'name': 'Скипетр стоика', 'base': 'Скипетр стоика', 'cls_id': 'Sceptre', 'tags': ['sceptre', 'onehand'], 'rarity': 'magic'}
OTHER_SCEPTRE = dict(SCEPTRE, name='Гремящий скипетр', base='Гремящий скипетр')
FOCUS = {'name': 'Гибель', 'base': 'Фокус из веток', 'cls_id': 'Focus', 'tags': ['focus'], 'rarity': 'rare'}
WAND = {'name': 'Увядший жезл', 'base': 'Увядший жезл', 'cls_id': 'Wand', 'tags': ['wand', 'onehand'], 'rarity': 'normal'}
CROSSBOW = {'name': 'Самодельный самострел', 'base': 'Самодельный самострел', 'cls_id': 'Crossbow',
            'tags': ['crossbow', 'twohand'], 'rarity': 'normal'}
NAMES = {'main': 'Оружие', 'off': 'Вторая рука'}


@unittest.skipUnless(HAVE, 'каталог данных игры без правил рук')
class MatrixTest(unittest.TestCase):
    def test_table_covers_every_class_held_in_hands(self):
        h = CAT['hands']
        self.assertEqual((sorted(h['classes']), h['missing'], h['notes']), (sorted(ORDER), [], []))
        self.assertEqual(sorted(h['held']), sorted(ORDER))
        for cls, rec in h['classes'].items():
            self.assertTrue(rec.get('src'), cls)
            for s in rec['src']:
                self.assertIn(s, h['sources'])

    def test_main_by_off(self):
        rules = hands.Rules(CAT)
        for m, row in MATRIX.items():
            for k, o in enumerate([None] + ORDER):
                self.assertEqual(rules.pair(m, o)[0], row[k] == '1', (m, o))

    def test_exceptions_add_only_their_pairs(self):
        base = hands.Rules(CAT)
        for eid, extra in EXTRA.items():
            rules = hands.Rules(CAT, active={eid})
            got = {(m, o) for m in ORDER for o in ORDER if rules.pair(m, o)[0] and not base.pair(m, o)[0]}
            self.assertEqual(got, extra, eid)
        # «Царь дикой природы» — только не уникальный скипетр
        lotw = hands.Rules(CAT, active={'lord-of-the-wilds'})
        self.assertFalse(lotw.pair('Talisman', dict(SCEPTRE, rarity='unique'))[0])
        self.assertEqual(lotw.pair('Talisman', dict(SCEPTRE, rarity='unique'))[1], 'unique')

    def test_exception_nodes_from_the_tree_and_items(self):
        lines = json.loads((HERE / 'static' / 'treestats.json').read_text(encoding='utf-8'))
        self.assertEqual(hands.exception_nodes(CAT, lines),
                         {'giants-blood': ['passive_keystone_giants_blood'], 'giants-blood-needs': ['passive_keystone_giants_blood'],
                          'lord-of-the-wilds': ['passive_keystone_lord_of_the_wilds'],
                          'instruments-of-power': ['AscendancySorceress3Notable5_'],
                          'arcane-archery': ['passive_keystone_arcane_archery'],
                          'no-charms': ['passive_keystone_oasis'], 'normal-body-armour': ['AscendancyWarrior3Notable6_0']})
        # на предмете — строкой свойства на языке клиента: «Кровь гиганта» (перчатки Treefingers) — и о руках, и о требованиях
        # оружия; шлем The Bringer of Rain — только о руках
        gloves = {'lang': 'ru', 'mods': [{'kind': 'unique', 'shapes': ['Кровь гиганта']}]}
        helmet = {'lang': 'ru', 'mods': [{'kind': 'unique', 'shapes': ['Вы можете брать двуручные топоры, булавы и мечи в одну руку']}]}
        self.assertEqual((hands.active(CAT, items=[gloves]), hands.active(CAT, items=[helmet])), ({'giants-blood', 'giants-blood-needs'}, {'giants-blood'}))
        self.assertEqual(hands.active(CAT, items=[{'lang': 'ru', 'mods': [{'shapes': ['+# к духу']}]}]), set())


@unittest.skipUnless(HAVE, 'каталог данных игры без правил рук')
class FitTest(unittest.TestCase):
    def setUp(self):
        self.rules = hands.Rules(CAT, {'main': 'weapon', 'off': 'offhand'})

    def said(self, hand, item, worn):
        f = self.rules.fit(hand, item, worn)
        w = hands.words(self.rules, f, item, NAMES)
        return f['state'], (str(w['why']) if w else None), (str(w['line']) if w else None)

    def test_author_case(self):
        """Скипетр в «Оружии», фокус во второй руке, копия — другой скипетр: годна только основная рука."""
        worn = {'main': SCEPTRE, 'off': FOCUS}
        self.assertEqual(self.said('main', OTHER_SCEPTRE, worn)[0], 'ok')
        self.assertEqual(self.said('off', OTHER_SCEPTRE, worn),
                         ('no', 'Скипетры парой не носят', 'Скипетры парой не носят · «Оружие»: Скипетр стоика'))

    def test_two_handed_takes_the_pair(self):
        worn = {'main': SCEPTRE, 'off': FOCUS}
        self.assertEqual(self.said('main', CROSSBOW, worn), ('swap', 'уйдёт: Фокус из веток', 'уйдёт: Фокус из веток'))
        self.assertEqual(self.rules.fit('main', CROSSBOW, worn)['gone'], FOCUS)
        # во вторую руку при двуручном — нельзя: оружие ради второй руки не снимают
        self.assertEqual(self.said('off', FOCUS, {'main': CROSSBOW})[:2], ('no', 'оружие двуручное'))
        # «Орудия власти» — фокус с посохом: нет узла — так и сказано
        staff = dict(CROSSBOW, cls_id='Staff', base='Пепельный посох')
        self.assertEqual(self.said('off', FOCUS, {'main': staff})[1], 'нужен узел «instruments-of-power»')

    def test_moving_and_empty_hand(self):
        # тот же скипетр из второй руки в оружие: его место освобождается
        self.assertEqual(self.said('main', SCEPTRE, {'main': WAND, 'off': SCEPTRE})[0], 'ok')
        # и в сравнении он не двоится: там, откуда его берут, его уже нет
        self.assertIs(self.rules.fit('main', SCEPTRE, {'main': WAND, 'off': SCEPTRE})['gone'], SCEPTRE)
        self.assertIsNone(self.rules.fit('main', OTHER_SCEPTRE, {'main': WAND, 'off': FOCUS}).get('gone'))
        # скипетр во вторую руку при пустой основной — игра наденет его в основную
        self.assertEqual(self.said('off', SCEPTRE, {'off': FOCUS})[:2], ('no', '«Оружие» пусто — игра наденет туда'))
        # тот же скипетр из оружия во вторую руку: оружие опустеет — тоже нельзя, и сказано, что он уже там
        self.assertEqual(self.said('off', SCEPTRE, {'main': SCEPTRE, 'off': FOCUS})[:2], ('no', 'уже надет: «Оружие»'))
        # жезл при скипетре во второй руке, во вторую руку — нет
        self.assertEqual(self.said('main', WAND, {'main': SCEPTRE, 'off': OTHER_SCEPTRE})[0], 'ok')
        self.assertEqual(self.said('off', WAND, {'main': SCEPTRE})[:2], ('no', 'Жезлы во вторую руку не надеть'))
        # колчан без лука — названо, с чем он бывает
        quiver = {'base': 'Колчан охотничьих стрел', 'cls_id': 'Quiver', 'tags': ['quiver']}
        self.assertEqual(self.said('off', quiver, {'main': CROSSBOW})[:2], ('no', 'Колчаны наденутся только с: Луки'))
        self.assertEqual(self.said('off', quiver, {})[:2], ('no', 'Колчаны наденутся только с: Луки'))

    def test_the_worn_one_moves_to_the_other_hand(self):
        """Жезл рядом со скипетром держат, только когда скипетр во второй руке: надетый в основной туда и перекладывают. Наоборот и с двумя
        кинжалами — нет: рядом их держат и так."""
        knife = {'name': 'Нож', 'base': 'Нож', 'cls_id': 'Dagger', 'tags': ['dagger'], 'rarity': 'normal'}
        for new, main, off, moves in ((WAND, SCEPTRE, FOCUS, True), (WAND, SCEPTRE, None, True), (SCEPTRE, WAND, None, False), (knife, dict(knife), None, False),
                                      (CROSSBOW, SCEPTRE, None, False), (OTHER_SCEPTRE, SCEPTRE, None, False), (WAND, None, SCEPTRE, False),
                                      (dict(WAND), WAND, None, False)):
            self.assertEqual(bool(self.rules.shifts(new, {'main': main, 'off': off})), moves, (new['base'], main and main['base']))

    def test_weapons_of_different_kinds(self):
        mace = {'base': 'Булава', 'cls_id': 'One Hand Mace', 'tags': ['mace', 'onehand']}
        sword = {'base': 'Меч', 'cls_id': 'One Hand Sword', 'tags': ['sword', 'onehand']}
        self.assertEqual(self.said('off', mace, {'main': dict(mace, base='Другая булава')})[0], 'ok')
        self.assertEqual(self.said('off', sword, {'main': mace})[:2], ('no', 'парой носят только оружие одного вида'))
        # с «Кровью гиганта» двуручная булава — парой с одноручной
        gb = hands.Rules(CAT, active={'giants-blood'})
        big = {'base': 'Большая булава', 'cls_id': 'Two Hand Mace', 'tags': ['mace', 'twohand']}
        self.assertEqual(gb.fit('off', big, {'main': mace})['state'], 'ok')
        self.assertEqual(self.rules.fit('off', big, {'main': mace})['state'], 'no')

    def test_giants_blood_gives_the_two_handed_a_pair(self):
        """«Кровь гиганта»: двуручный меч — в обеих руках, и скипетр рядом с двуручным. Без узла названо, какой узел нужен;
        где узел не поможет (жезл в основной, пустая рука, меч рядом с булавой), сказано прежнее."""
        sword = {'base': 'Меч Утреда', 'cls_id': 'Two Hand Sword', 'tags': ['sword', 'twohand']}
        other = dict(sword, base='Другой меч')
        mace = {'base': 'Большая булава', 'cls_id': 'Two Hand Mace', 'tags': ['mace', 'twohand']}
        gb = hands.Rules(CAT, active={'giants-blood'})
        for off in (other, SCEPTRE):
            self.assertEqual(gb.fit('off', off, {'main': sword})['state'], 'ok', off['base'])
        self.assertEqual(self.said('off', other, {'main': sword})[:2], ('no', 'нужен узел «giants-blood»'))
        self.assertEqual(self.said('off', other, {'main': WAND})[:2], ('no', 'Двуручные мечи во вторую руку не надеть'))
        self.assertEqual(self.said('off', other, {})[:2], ('no', 'Двуручные мечи во вторую руку не надеть'))
        self.assertEqual(self.said('off', other, {'main': mace})[:2], ('no', 'Двуручные мечи во вторую руку не надеть'))
        self.assertEqual(gb.fit('off', other, {'main': mace})['state'], 'no')
        # двуручное рядом со скипетром в основной руке узел не даёт: оружие ради второй руки не снимают
        self.assertEqual(gb.fit('off', other, {'main': SCEPTRE})['state'], 'no')

    def test_a_wand_beside_a_bow(self):
        """«Колдовская стрельба (Arcane Archery)»: «You can equip a Wand while wielding a Bow» — жезл во второй руке, и только
        при луке; сам жезл по-прежнему оружие основной руки. Без узла названо, какой нужен, а где он не поможет — прежнее."""
        bow = {'base': 'Короткий лук', 'cls_id': 'Bow', 'tags': ['bow', 'twohand'], 'rarity': 'normal'}
        other = dict(WAND, base='Промёрзший жезл')
        rules, self.rules = self.rules, hands.Rules(CAT, active={'arcane-archery'})
        self.assertEqual(set(self.rules.classes_in(hands.OFF)) - set(rules.classes_in(hands.OFF)), {'Wand'})
        self.assertEqual(self.rules.classes_in(hands.MAIN), rules.classes_in(hands.MAIN))
        self.assertEqual((self.said('off', WAND, {'main': bow}), self.said('main', bow, {'off': WAND})), (('ok', None, None),) * 2)
        self.assertEqual(self.said('off', other, {'main': WAND})[:2], ('no', 'Жезлы парой не носят'))
        self.assertEqual(self.said('off', WAND, {'main': SCEPTRE})[:2], ('no', 'Жезлы во вторую руку — только с: Луки'))
        self.assertEqual(self.said('off', WAND, {'main': CROSSBOW})[:2], ('no', 'Жезлы во вторую руку — только с: Луки'))
        self.assertEqual(self.said('off', WAND, {})[:2], ('no', '«Оружие» пусто — игра наденет туда'))
        self.assertEqual(self.said('main', SCEPTRE, {'main': bow, 'off': WAND})[:2], ('swap', 'уйдёт: Увядший жезл'))
        self.rules = rules
        self.assertEqual(self.said('off', WAND, {'main': bow})[:2], ('no', 'нужен узел «arcane-archery»'))
        self.assertEqual(self.said('main', bow, {'main': SCEPTRE, 'off': WAND})[0], 'swap')
        for main in (WAND, CROSSBOW, None):
            self.assertEqual(self.said('off', other, {'main': main})[:2], ('no', 'Жезлы во вторую руку не надеть'))

    def test_an_item_that_only_the_main_hand_takes(self):
        """«Эхо Каландры (Echo of Kalandra)»: «Можно держать только в правой руке» — во вторую руку не встанет ни при чём, даже с «Кровью
        гиганта», с которой другой двуручный меч там держат. Не пускает сам предмет: другая рука в строке не названа."""
        sword = {'base': 'Меч Утреда', 'cls_id': 'Two Hand Sword', 'tags': ['sword', 'twohand'], 'rarity': 'rare', 'lang': 'ru', 'mods': []}
        echo = dict(sword, name='Эхо Каландры', base='Первобытный клинок', rarity='unique',
                    mods=[{'kind': 'unique', 'shapes': ['Можно держать только в правой руке']}])
        self.rules = hands.Rules(CAT, {'main': 'weapon', 'off': 'offhand'}, active={'giants-blood'})
        no = ('no',) + ('Эхо Каландры во вторую руку не надеть',) * 2
        self.assertEqual((self.said('off', sword, {'main': dict(sword, base='Другой меч')})[0], self.said('off', echo, {'main': sword})), ('ok', no))
        self.assertEqual([self.said('off', echo, worn) for worn in ({}, {'main': SCEPTRE}, {'main': WAND, 'off': FOCUS})], [no] * 3)
        self.assertEqual((self.said('main', echo, {'off': SCEPTRE})[0], self.said('main', echo, {'main': WAND})[0]), ('ok', 'ok'))
        self.assertEqual((self.rules.pair(sword, echo)[:2], self.rules.pair(echo, sword)[0]), ((False, 'off-no'), True))
        # правило — у самого предмета: класс и предмет без этой строки пускают
        self.assertEqual((self.rules.pair(sword, 'Two Hand Sword')[0], self.rules.takes('off', 'Two Hand Sword', {'main': sword})), (True, True))

    def test_classes_of_a_hand(self):
        """Что игра пускает в руку: с «Кровью гиганта» во вторую — ещё двуручные топоры, булавы и мечи."""
        big = {'Two Hand Axe', 'Two Hand Mace', 'Two Hand Sword'}
        gb = hands.Rules(CAT, active={'giants-blood'})
        self.assertEqual(set(gb.classes_in(hands.OFF)) - set(self.rules.classes_in(hands.OFF)), big)
        self.assertEqual(gb.classes_in(hands.MAIN), self.rules.classes_in(hands.MAIN))
        self.assertEqual(self.rules.classes_in(hands.OFF), [c for c, r in CAT['hands']['classes'].items() if 'off' in r['hands']])

    def test_class_without_rule_is_not_silently_allowed(self):
        blade = {'base': 'Клинок', 'cls_id': 'Blade', 'tags': ['blade', 'onehand']}
        self.assertEqual(self.said('off', blade, {'main': SCEPTRE}),
                         ('unknown', 'правила рук для «Blade» нет — проверьте в игре', 'правила рук для «Blade» нет — проверьте в игре'))
        self.assertTrue(self.rules.takes('off', 'Blade', {'main': SCEPTRE}))

    def test_without_rules(self):
        self.assertIsNone(hands.Rules({}).fit('main', SCEPTRE, {}))
        self.assertEqual(hands.which({}, [{'id': 'weapon', 'classes': ['Sceptre']}]), {})


@unittest.skipUnless(HAVE, 'каталог данных игры без правил рук')
class RolesTest(unittest.TestCase):
    def test_roles_do_not_need_a_two_handed_class(self):
        two = [{'id': 'weapon', 'wear': [{'classes': ['Sceptre']}]}, {'id': 'offhand', 'wear': [{'classes': ['CrestShield']}]}]
        self.assertEqual(hands.which(CAT, two), {'main': 'weapon', 'off': 'offhand'})
        # вторая рука записана первой — роли по классам, не по порядку
        self.assertEqual(hands.which(CAT, two[::-1]), {'main': 'weapon', 'off': 'offhand'})
        # оба слота «в любую руку» (парные булавы) — первый основная; шлем рукой не бывает
        maces = [{'id': 'helmet', 'classes': ['Helmet']}, {'id': 'a', 'classes': ['One Hand Mace']}, {'id': 'b', 'classes': ['One Hand Mace']}]
        self.assertEqual(hands.which(CAT, maces), {'main': 'a', 'off': 'b'})
        self.assertEqual(hands.which(CAT, [{'id': 'weapon', 'classes': ['Crossbow']}]), {'main': 'weapon'})


if __name__ == '__main__':
    unittest.main()
