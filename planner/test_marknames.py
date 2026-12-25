# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Названия справочника маршрута на всех языках: справочник (knowledge/landmarks.json) пишет их парой «Русское (English)», а
страница на другом языке показывает местное название — из таблиц игры, через каталог (catalog/build.py, build_names): метки
карты мира — MapPins, механики и Восхождение — строки остальных таблиц (NAME_ROWS).
Запуск: python -m unittest planner.test_marknames"""
import gzip
import json
import os
import re
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = Path(HERE).parent
sys.path.insert(0, HERE)
import gamedata  # noqa: E402
import i18n  # noqa: E402
import landmarks  # noqa: E402


class MarkNamesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(ROOT / 'catalog' / 'data')
        cls.book, cls.game, _ = landmarks.load(ROOT / 'knowledge' / 'landmarks.json')
        if not cls.cat or not cls.book:
            raise unittest.SkipTest('нет каталога данных игры или справочника')
        if cls.game != cls.cat['version']:
            raise unittest.SkipTest('справочник — другой версии игры')
        dat = ROOT / 'catalog' / 'sources' / cls.cat['version'] / 'dat'
        if not dat.is_dir():
            raise unittest.SkipTest('нет исходных таблиц игры (catalog/sources)')
        # источники есть, а таблицы меток в них нет — ошибка, а не пропуск: названия меток снова стали бы английскими
        if not (dat / 'MapPins.json.gz').is_file():
            raise AssertionError('в источниках каталога нет таблицы меток карты мира (%s): выгрузить её — catalog/dat_fetch.py'
                                 % (dat / 'MapPins.json.gz'))
        tab = json.loads(gzip.decompress((dat / 'MapPins.json.gz').read_bytes()).decode('utf-8'))['columns']['Name']
        cls.marks = {}              # {английское название метки: {язык: {её названия в игре}}}
        for lang, vals in tab.items():
            for en, loc in zip(tab['en'], vals):
                if en and loc:
                    cls.marks.setdefault(en.strip(), {}).setdefault(lang, set()).add(loc.strip())
        cls.langs = [x['code'] for x in i18n.languages() if x['code'] not in ('en', i18n.SOURCE)]

    def test_every_mark_of_the_reference_is_named_in_every_language(self):
        """Каждая метка справочника на каждом языке названа местным названием, если игра её на этом языке назвала. Метку,
        которую клиент сам оставляет английской («Ritual» по-немецки), тест не судит. 23.12.2026 английскими на всех языках
        были 46 меток: таблицы MapPins в каталоге не было."""
        pairs = {}
        for rid, rec in self.book.items():
            for m in i18n._PAIR.finditer(rec['title']):
                if m.group(1) in self.marks:
                    pairs.setdefault(m.group(1), rec['title'])
        self.assertGreater(len(pairs), 100)
        for lang in self.langs:
            names = i18n.Names(lang, self.cat, {}, gamedata.names_pack(self.cat, lang))
            there = {en for en in pairs if self.marks[en].get(lang, set()) - {en}}
            self.assertGreater(len(there), 100, lang)
            self.assertEqual({en for en in there if names.game(en) == en}, set(), lang)
            # в самом названии записи — «Местное (English)», и у редактора оно есть (gameNames)
            self.assertEqual({en for en in there if names.game(en) not in names.of(pairs[en])}, set(), lang)
            self.assertEqual(there - set(names.game_names(list(pairs.values()))), set(), lang)

    def test_a_name_only_the_map_knows_is_the_mark_s_own(self):
        """Название, которое есть только у меток, — ровно то, что игра пишет на карте мира."""
        for en in ('Dread Crab', 'Golden Tomb', 'Orok Poison', 'Mad Butcher', 'Magma Twins'):
            for lang in self.langs:
                names = i18n.Names(lang, self.cat, {}, gamedata.names_pack(self.cat, lang))
                self.assertIn(names.game(en), {'%s (%s)' % (loc, en) for loc in self.marks[en][lang]}, lang)


    def test_three_names_the_check_doubted(self):
        """«Обрывок карты», «Передовой командный пункт» и «Алтарь» — слова русского клиента, менять их не нужно. Проверка страниц
        24.12.2026 сочла их ошибкой: у предмета и у заставки зоны русские слова другие («Оборванный кусок карты», «Передовой
        командный шатёр»), а одна строка интерфейса зовёт алтарь «Святыней». Метка карты мира и справка игры пишут так."""
        self.assertEqual([self.marks[en]['ru'] for en in ('Torn Map Piece', 'Forward Command Tents')],
                         [{'Обрывок карты'}, {'Передовой командный пункт'}])
        dat = ROOT / 'catalog' / 'sources' / self.cat['version'] / 'dat' / 'KeywordPopups.json.gz'
        term = json.loads(gzip.decompress(dat.read_bytes()).decode('utf-8'))['columns']['Term']
        self.assertEqual({ru for en, ru in zip(term['en'], term['ru']) if en == 'Shrine'}, {'Алтарь'})
        said = {m.group(0) for rec in self.book.values() for m in re.finditer(r'[А-ЯЁ][^()«»:,]* \((?:Torn Map Piece|Forward Command Tents|Shrine)\)',
                                                                              rec['title'])}
        self.assertEqual(said, {'Обрывок карты (Torn Map Piece)', 'Передовой командный пункт (Forward Command Tents)', 'Алтарь (Shrine)'})


class ReferenceNamesTest(unittest.TestCase):
    """Все названия справочника, а не только метки: раз хоть одна таблица источников знает название на языке, знает его и
    страница. 23.12.2026 английскими на всех языках были «Восхождение (Ascendancy)», «Делириум (Delirium)», «Ларец (Strongbox)» и
    «Бродячий изгнанник (Rogue Exile)»: их таблиц в каталоге не было."""
    # строка таблицы, чьё слово видит игрок: по ней страница и называет
    ROWS = {'Strongbox': ('Chests', 'Name', 'Metadata/Chests/StrongBoxes/BasicStrongbox'),
            'Delirium': ('KeywordPopups', 'Term', 'ContainsDelirium'), 'Rogue Exile': ('KeywordPopups', 'Term', 'RogueExile'),
            'Ascendancy': ('PassiveSkillStatCategories', 'Name', 'Ascendancy')}

    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(ROOT / 'catalog' / 'data')
        cls.book, cls.game, _ = landmarks.load(ROOT / 'knowledge' / 'landmarks.json')
        if not cls.cat or not cls.book:
            raise unittest.SkipTest('нет каталога данных игры или справочника')
        if cls.game != cls.cat['version']:
            raise unittest.SkipTest('справочник — другой версии игры')
        dat = ROOT / 'catalog' / 'sources' / cls.cat['version'] / 'dat'
        if not dat.is_dir():
            raise unittest.SkipTest('нет исходных таблиц игры (catalog/sources)')
        # реплики и слова, из которых игра складывает имена вещей («Delirium-»), — не названия
        cls.tables = {p.name[:-len('.json.gz')]: json.loads(gzip.decompress(p.read_bytes()).decode('utf-8'))['columns']
                      for p in sorted(dat.glob('*.json.gz')) if p.name[:-len('.json.gz')] not in ('NPCTextAudio', 'Mods')}
        cls.titles = [rec['title'] for rec in cls.book.values()]
        cls.pairs = {m.group(1) for t in cls.titles for m in i18n._PAIR.finditer(t)}
        cls.said = {}               # {английское название справочника: {язык: {как его зовут таблицы игры}}}
        for cols in cls.tables.values():
            for col in ('Name', 'ShortName', 'Term', 'Text'):
                vals = cols.get(col)
                for lang, words in vals.items() if isinstance(vals, dict) else ():
                    for en, loc in zip(vals['en'], words):
                        if en in cls.pairs and loc and loc != en:
                            cls.said.setdefault(en, {}).setdefault(lang, set()).add(loc)
        cls.langs = [x['code'] for x in i18n.languages() if x['code'] not in ('en', i18n.SOURCE)]
        cls.names = {lang: i18n.Names(lang, cls.cat, {}, gamedata.names_pack(cls.cat, lang)) for lang in cls.langs}

    def test_what_the_game_translates_is_translated(self):
        self.assertGreater(len(self.said), 120)
        for lang in self.langs:
            there = {en for en, by in self.said.items() if by.get(lang)}
            self.assertGreater(len(there), 120, lang)
            self.assertEqual({en for en in there if self.names[lang].game(en) == en}, set(), lang)
            self.assertEqual(there - set(self.names[lang].game_names(self.titles)), set(), lang)              # у редактора тоже

    def test_mechanics_are_named_by_their_rows(self):
        """Механики — ровно словом своей строки. «Ascendancy» клиент не перевёл только в турецкой таблице раздела — там слово
        метки магазина. Слова, которые клиент сам пишет по-английски (Delirium по-немецки), остаются."""
        self.assertLessEqual(set(self.ROWS), self.pairs)
        for en, (table, col, rid) in self.ROWS.items():
            cols = self.tables[table]
            self.assertIn(rid, cols['Id'], table)
            k = cols['Id'].index(rid)
            self.assertEqual(cols[col]['en'][k], en)
            for lang in self.langs:
                word = cols[col][lang][k] if lang in cols[col] else 'Yükseliş' if (en, lang) == ('Ascendancy', 'tr') else None
                self.assertTrue(word, (en, lang))
                self.assertEqual(self.names[lang].game(en), en if word == en else '%s (%s)' % (word, en), lang)
        self.assertEqual([self.names['de'].game(en) for en in ('Strongbox', 'Delirium', 'Rogue Exile', 'Ascendancy')],
                         ['Tresor (Strongbox)', 'Delirium', 'Abtrünniger Verbannter (Rogue Exile)', 'Aszendenz (Ascendancy)'])


if __name__ == '__main__':
    unittest.main()
