# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Гнёзда под вставку и Сфера астромантии (planner/sockets.py, задание 38, часть 1) — на настоящем каталоге и копиях
предметов, как их пишет клиент. Запуск: python -m unittest planner.test_sockets"""
import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import craftdesk  # noqa: E402
import craftplan  # noqa: E402
import gamedata  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import sockets  # noqa: E402

CAT = None

# Предел гнёзд по классам — правило игры (poe2wiki, Augment socket, Adding sockets; прочитано 05.12.2026): нательный
# доспех и двуручное оружие — 2, прочая броня и оружие — 1, колчан и бижутерия — нельзя; ловушки — не боевое оружие
# (poe2wiki Weapon, Traps), сфера к ним не применяется; удочка — не в списке боевого оружия, о гнёздах источники молчат:
# 0 (решение ведущей 05.12.2026). Игра 1.0 (таблицы 1.0.0.2, work/dat/reports/items-1.0.md): щиты — три класса
# (TowerShield, Targe, CrestShield), предел тот же, 1; ловушки стали двуручным оружием (у баз метки weapon,
# two_hand_weapon) — сфера к ним применяется (категория Martial Weapon), предел двуручного — 2
LIMITS = {'Amulet': 0, 'Belt': 0, 'Body Armour': 2, 'Boots': 1, 'Bow': 2, 'Buckler': 1, 'Claw': 1, 'Crossbow': 2, 'Dagger': 1,
          'Flail': 1, 'Focus': 1, 'Gloves': 1, 'Helmet': 1, 'One Hand Axe': 1, 'One Hand Mace': 1, 'One Hand Sword': 1,
          'Quiver': 0, 'Ring': 0, 'Sceptre': 1, 'TowerShield': 1, 'Targe': 1, 'CrestShield': 1, 'Spear': 1, 'Staff': 2,
          'Talisman': 2, 'TrapTool': 2,
          'FishingRod': 0, 'Jewel': 0, 'LifeFlask': 0, 'ManaFlask': 0, 'UtilityFlask': 0,
          'AssassinCoin': 0,          # монета Просперо Убийцы: гнёзд нет (каталог с 2026-12-19, работа «Монеты Просперо»)
          'Two Hand Axe': 2, 'Two Hand Mace': 2, 'Two Hand Sword': 2, 'Wand': 1, 'Warstaff': 2}

BODY = '''Класс предмета: Нательные доспехи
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
{ Суффикс "углей" (Уровень: 8) — Стихийный, Огонь, Сопротивление }
+6(6-10)% к сопротивлению огню
'''
# тот же доспех без гнёзд и без руны
BARE = BODY.replace('Гнезда: S S\n--------\n', '').replace('+36% к сопротивлению холоду (rune)\n--------\n', '')

HELMET_EN = '''Item Class: Helmets
Rarity: Normal
%s
--------
Requires: Level 1
--------
Item Level: 66
'''


def setUpModule():
    global CAT
    CAT = gamedata.load(Path(HERE).parent / 'catalog' / 'data')


def item(text):
    return itemcopy.identify(CAT, itemcopy.parse(text))


def rune(name, it):
    """Запись вставки name в данных игры для этого предмета — как craftdesk.Desk._rune_body."""
    for a in (CAT.get('augments') or {}).values():
        if a.get('name') == name:
            for category, body in (a.get('on') or {}).items():
                if body.get('vals') and gamedata.augment_fits(category, it.get('cls_id'), it.get('tags')):
                    return body
    return None


class SocketsTest(unittest.TestCase):
    def setUp(self):
        if not CAT or not ((CAT.get('craft') or {}).get('sockets')):
            self.skipTest('каталог данных игры без правила гнёзд (craft.json → sockets)')

    def test_orb_is_a_known_means_that_drops_from_level_5(self):
        """Сфера — средство каталога: имя, уровень выпадения 5 (таблица игры), картинка; падает с 5-го уровня, не раньше
        (раньше программа считала её падающей везде: имени не было в таблице)."""
        name = sockets.orb(CAT)
        self.assertEqual(name, "Artificer's Orb")
        self.assertEqual((craftplan.drop_of(CAT, name), craftplan.falls(CAT, name, 4), craftplan.falls(CAT, name, 5)),
                         (5, False, True))
        self.assertEqual(CAT['craft']['icons'][name]['icon'], 'cur-currencyaddequipmentsocket')
        self.assertIsNone(sockets.orb({}))

    def test_limit_of_every_class(self):
        """Предел у каждого класса баз каталога — по правилу игры; класс, которого правило не называет, — 0."""
        table = CAT['craft']['sockets']['max']
        for cls, n in LIMITS.items():
            self.assertEqual(table.get(cls), n, cls)
        for cls in table:
            self.assertIn(cls, LIMITS, cls)
        self.assertEqual(sockets.limit(CAT, {'cls_id': 'Gown'}), 0)
        self.assertEqual(sockets.limit(CAT, None), 0)

    def test_limit_from_real_copies_of_every_class(self):
        """Копия предмета каждого класса (база класса, имя на языке клиента) — предел своего класса."""
        names = CAT['lang']['ru']['bases']
        seen = set()
        for b in CAT['bases'].values():
            cls, ru = b['class'], names.get(b['name'])
            if cls in seen or cls not in LIMITS or not ru:
                continue
            it = item('Класс предмета: Проба\nРедкость: Обычный\n%s\n--------\nТребуется: Уровень 1\n--------\n'
                      'Уровень предмета: 66\n' % ru)
            if it.get('cls_id') != cls:
                continue                    # имя базы входит в имя другой базы — копия узнала другую
            seen.add(cls)
            self.assertEqual(sockets.limit(CAT, it), LIMITS[cls], cls)
        self.assertGreaterEqual(len(seen), 25)

    def test_sockets_counted_like_the_desk(self):
        """Гнёзда и пустые — как craftdesk.Desk._sockets: строка гнёзд паспорта минус вставки по одной (две руны холода игра
        пишет одной строкой +36% — это две вставки)."""
        body = item(BODY)
        self.assertEqual(sockets.state(CAT, body), {'limit': 2, 'sockets': 2, 'empty': 0, 'add': 0})
        p = itemstats.passport(CAT, body)
        self.assertEqual(sockets.count(CAT, body), (p['sockets'], p['sockets'] - len(itemstats.rune_parts(CAT, body))))
        self.assertEqual(sockets.state(CAT, item(BARE)), {'limit': 2, 'sockets': 0, 'empty': 0, 'add': 2})
        self.assertEqual(sockets.count(CAT, None), (0, 0))

    def test_no_orb_on_corrupted_or_above_the_limit(self):
        """Осквернённому предмету сферу не применить; гнёзд больше предела (порча, исключительная база) — добавлять нечего;
        кольцу — нельзя."""
        bad = item(BARE + '--------\nОсквернено\n')
        self.assertTrue(bad['corrupted'])
        self.assertEqual(sockets.state(CAT, bad), {'limit': 2, 'sockets': 0, 'empty': 0, 'add': 0})
        three = item(BODY.replace('Гнезда: S S', 'Гнезда: S S S'))
        self.assertEqual(sockets.state(CAT, three), {'limit': 2, 'sockets': 3, 'empty': 1, 'add': 0})
        ring = item('Класс предмета: Кольца\nРедкость: Обычный\nКольцо с рубином\n--------\nТребуется: Уровень 1\n--------\n'
                    'Уровень предмета: 72\n--------\n+25(20-30)% к сопротивлению огню (implicit)\n')
        self.assertEqual((ring['cls_id'], sockets.can_add(CAT, ring)), ('Ring', 0))

    def test_one_more_socket_takes_a_rune(self):
        """Предмет с ещё одним гнездом: строка гнёзд встаёт после требований («Гнезда: S»), потом удлиняется («Гнезда: S S»);
        руна встаёт в новое гнездо тем же craftdesk.rune_swap, паспорт видит и гнездо, и руну, сопротивление растёт на число
        руны. Сам предмет не меняется."""
        bare = item(BARE)
        one = sockets.with_socket(CAT, bare)
        texts = [p['text'] for p in one['plain']]
        self.assertEqual(texts[texts.index('Требуется: Уровень 36, 54 Сила') + 1], 'Гнезда: S')
        self.assertEqual(sockets.state(CAT, one), {'limit': 2, 'sockets': 1, 'empty': 1, 'add': 1})
        self.assertEqual(sockets.state(CAT, bare)['sockets'], 0)
        two = sockets.with_socket(CAT, one)
        self.assertIn('Гнезда: S S', [p['text'] for p in two['plain']])
        self.assertEqual(sockets.state(CAT, two), {'limit': 2, 'sockets': 2, 'empty': 2, 'add': 0})
        body = rune('Greater Desert Rune', one)
        self.assertIsNotNone(body)
        done = craftdesk.rune_swap(CAT, one, None, body)
        self.assertEqual(sockets.state(CAT, done), {'limit': 2, 'sockets': 1, 'empty': 0, 'add': 1})
        fire = lambda it: itemstats.passport(CAT, it)['stats'].get('res_fire', 0)     # noqa: E731
        self.assertEqual(fire(done) - fire(bare), body['vals'][0])
        self.assertEqual([p['name'] for p in itemstats.rune_parts(CAT, done)], ['Greater Desert Rune'])

    def test_socket_line_in_the_language_of_the_item(self):
        """Строка гнёзд — словом языка предмета: английский клиент — «Sockets: S»; у японского двоеточие широкое — как у
        его строки требований; копия без строки требований — строка гнёзд в конце. Языка нет в каталоге — None."""
        en_name = next(b['name'] for b in CAT['bases'].values() if b['class'] == 'Helmet' and 'armour' in b['tags'])
        helm = item(HELMET_EN % en_name)
        self.assertEqual(helm['lang'], 'en')
        one = sockets.with_socket(CAT, helm)
        self.assertEqual([p['text'] for p in one['plain']], ['Requires: Level 1', 'Sockets: S'])
        self.assertEqual(sockets.state(CAT, one), {'limit': 1, 'sockets': 1, 'empty': 1, 'add': 0})
        words = CAT['lang']['ja']['words']
        ja = {'lang': 'ja', 'plain': [{'sec': 1, 'text': words['requires'] + '：レベル 10', 'shape': '', 'values': [10],
                                       'mark': None}]}
        line = sockets.with_socket(CAT, ja)['plain'][1]
        self.assertEqual(line['text'], words['sockets'] + '：S')
        self.assertEqual(itemstats._props(CAT['lang']['ja'], [line])[2], 1)
        self.assertEqual([p['text'] for p in sockets.with_socket(CAT, {'lang': 'ru', 'plain': []})['plain']], ['Гнезда: S'])
        self.assertIsNone(sockets.with_socket(CAT, {'lang': 'xx', 'plain': []}))
        self.assertIsNone(sockets.with_socket(CAT, None))


if __name__ == '__main__':
    unittest.main()
