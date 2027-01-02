# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Названия справочника маршрута на всех языках: справочник (knowledge/landmarks.json) пишет их парой «Русское (English)», а
страница на другом языке показывает местное название — из таблиц игры, через каталог (catalog/build.py, build_names): метки
карты мира — MapPins (marks), механики и Восхождение — строки остальных таблиц (NAME_ROWS, MARK_ROWS).
Запуск: python -m unittest planner.test_marknames"""
import gzip
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = Path(HERE).parent
sys.path.insert(0, HERE)
import core  # noqa: E402
import gamedata  # noqa: E402
import i18n  # noqa: E402
import landmarks  # noqa: E402
import lang_pages  # noqa: E402
import planfiles  # noqa: E402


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
        cls.found = i18n.Names('en')._found         # пары «Русское (English)» в строке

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
            shown = {en: i18n.to(landmarks.named(pairs[en]), lang, names) for en in there}
            self.assertEqual({en for en in there if not any('%s (%s)' % (w, en) in shown[en] for w in self.marks[en][lang] - {en})} -
                             {en for en in there if en in self.marks[en][lang]}, set(), lang)
            self.assertEqual(there - set(names.game_names(list(pairs.values()))), set(), lang)

    def words(self, text, lang):
        """Метки в русском названии записи: [(English, как её должна звать страница на языке lang)] — слова карты мира: у нескольких меток с
        одним английским словом их бывает несколько, а слово, которое клиент оставил английским, стоит одно."""
        return [(en, {en if w == en else '%s (%s)' % (w, en) for w in self.marks[en][lang]})
                for _a, _b, _ru, en in self.found(text) if self.marks.get(en, {}).get(lang)]

    def test_every_record_is_named_as_on_the_map(self):
        """Каждая метка справочника зовётся словом самой карты мира — на «Игре» и в «Билде», на каждом языке. Босса, зону и предмет с
        тем же английским словом клиент переводит отдельно, и до 25.12.2026 у 34 меток на шести языках стояло их слово: на
        французской карте «Abysse», а страница писала «Les Abysses»."""
        template = json.loads((ROOT / 'knowledge' / 'campaign.json').read_text(encoding='utf-8'))
        plan = core.norm_plan(planfiles.compose({}, template, {'title': 'Проверка', 'goals': []}, self.book)[0])
        plan = plan[0] if isinstance(plan, tuple) else plan
        run = core.Run('r', 100)
        run.events = [{'type': 'zone', 'ts': 100, 'code': 'G1_1', 'level': 1, 'name': 'G1_1', 'seed': 1}]
        title, seen = {g['id']: g['title'] for g in plan['goals'] if g.get('title')}, 0

        def rows(x):
            if isinstance(x, dict):
                if x.get('id') in title and isinstance(x.get('title'), str):
                    yield x['id'], x['title']
                for v in x.values():
                    yield from rows(v)
            elif isinstance(x, (list, tuple)):
                for v in x:
                    yield from rows(v)
        # строка и её же слова с пометкой, что это метка, — разные случаи: каждый показывается по разу
        view = list({(gid, type(said), said): {'id': gid, 'title': said} for gid, said in rows(core.derive(plan, run, 1000))}.values())
        for lang in self.langs:
            names = i18n.Names(lang, self.cat, {}, gamedata.names_pack(self.cat, lang))
            wrong = set()
            for gid, said in rows(i18n.render(view, lang, names, plain=True)):
                want = self.words(title[gid], lang)
                seen += bool(want)
                wrong |= {(en, said) for en, words in want if not any(w in said for w in words)}
            self.assertEqual(wrong, set(), lang)
            # «Билд» показывает запись словом, которое прислала программа (here)
            for rec in landmarks.describe(self.book, lambda s: i18n.to(s, lang, names)):
                self.assertEqual([en for en, words in self.words(rec['title'], lang) if not any(w in rec['here'] for w in words)], [], (lang, rec['id']))
        self.assertGreater(seen, 118 * len(self.langs))
        self.assertEqual([i18n.Names('fr', self.cat, {}, gamedata.names_pack(self.cat, 'fr')).of(x) for x in ('Бездна (Abyss)', 'Зверь (The Beast): +2 очка')],
                         ['Abysse (Abyss)', 'La Bête (The Beast): +2 points'])

    def test_a_mark_left_in_english_keeps_the_name_of_its_place(self):
        """Метка, которую клиент оставил английской, а её зону или босса перевёл, зовётся их именем, и слово карты стоит рядом: «La Bête
        (The Beast)». 25.12.2026 вместе со словами карты у 35 таких названий французское имя пропало: на странице было одно «The Beast».
        Проверка языков одинокое английское слово замечает, а пару — нет."""
        ru, seen = gamedata.names_pack(self.cat, 'ru')['marks'], {}
        for lang in self.langs:
            pack = gamedata.names_pack(self.cat, lang)
            names, known = i18n.Names(lang, self.cat, {}, pack), lang_pages.game_names(self.cat, lang, ())
            said = lambda text: [x['word'] for x in lang_pages.wrong_words({'text': text}, lang, known)]      # noqa: E731, B023
            for en, word in pack['marks'].items():
                own = pack['names'].get(en, en)
                if word != en or own == en:
                    continue
                pair, shown = '%s (%s)' % (ru[en], en), '%s (%s)' % (own, en)
                self.assertEqual([i18n.to(x, lang, names) for x in (pair, landmarks.named(pair))], [shown, shown], lang)
                self.assertEqual(names.game_names([pair]).get(en), own, lang)                # и у редактора
                self.assertEqual(said(shown), [], lang)
                if known.get(en, en) != en:                         # «Essences» пишет и сам перевод программы: на странице оно не чужое
                    self.assertEqual(said(en), [en], lang)
                    seen.setdefault(lang, set()).add(en)
        self.assertGreater(len(seen['fr']), 30)
        self.assertLessEqual({'The Beast', 'Ogham Prison', 'Strongboxes'}, seen['fr'])

    def test_a_mark_the_russian_client_left_in_english_has_the_map_s_own_word(self):
        """Метка, которую русский клиент не перевёл, стоит в справочнике без пары, а карта на других языках своё слово знает: «Löchriger Sarg
        (Gnawing Alcove)». До 26.12.2026 без пары читались только камни, базы, уникальные предметы и монеты: такая метка осталась бы
        английской на всех языках."""
        alone = {rec['title'].split(': ')[0]: rec['title'] for rec in self.book.values() if not i18n.CYR.search(rec['title'].split(': ')[0])}
        self.assertLessEqual({'Gnawing Alcove', 'Ichor of Isolation', 'Marooned Bathysphere', 'Colossus of Corruption'}, set(alone))
        local = 0
        for lang in self.langs:
            names = i18n.Names(lang, self.cat, {}, gamedata.names_pack(self.cat, lang))
            for en, title in alone.items():
                words = {en if w == en else '%s (%s)' % (w, en) for w in self.marks[en][lang]}
                local += en not in words
                for text in (landmarks.named(title), title, en):
                    self.assertIn(i18n.to(text, lang, names).split(': ')[0], words, (lang, en))
        self.assertGreater(local, 4 * (len(self.langs) - 1) - 1)          # французский клиент оставил английскими все четыре
        self.assertEqual(i18n.to('Gnawing Alcove', 'de', i18n.Names('de', self.cat, {}, gamedata.names_pack(self.cat, 'de'))), 'Löchriger Sarg (Gnawing Alcove)')

    def test_a_name_in_quotes_keeps_no_stray_quote(self):
        """Кавычки — часть названия метки («Любезная Марлена»): на другом языке встаёт слово карты, и от русских кавычек ничего не остаётся.
        До 26.12.2026 открывающую кавычку программа считала знаком перед названием: ««Die Schöne Marylene (The Fair Marylene)». Кавычка,
        которая закрывается уже после скобки, — по-прежнему знак текста, а не названия."""
        title = self.book['cache-the-fair-marylene']['title']
        self.assertTrue(title.startswith('«Любезная Марлена» (The Fair Marylene): '))
        for lang in ['en', *self.langs]:
            names = i18n.Names(lang, self.cat, {}, gamedata.names_pack(self.cat, lang))
            words = {'The Fair Marylene'} if lang == 'en' else {
                'The Fair Marylene' if w == 'The Fair Marylene' else '%s (The Fair Marylene)' % w for w in self.marks['The Fair Marylene'][lang]}
            self.assertIn(i18n.to(landmarks.named(title), lang, names).split(': ')[0], words, lang)
            inside = i18n.to('к шагу «Круги на полях (Crop Circle)»', lang, names)
            self.assertEqual((inside.count('Crop Circle'), inside[-1] in '»”"」'), (1, True), (lang, inside))
        # редактор показывает пары сам — тем же правилом (admin.html, namePairs)
        self.assertIn("start += opens && '»”'.includes(s[m.index - 1]) ? opens - 1 : opens;",
                      (ROOT / 'planner' / 'static' / 'admin.html').read_text(encoding='utf-8'))

    def test_a_place_off_the_world_map_has_its_name_too(self):
        """Место, которое игра отмечает только на миникарте, каталог не знает: имя стоит парой среди слов плана («Кладка (Hatchery)»). Это
        такая же метка: ею место зовётся и с наградой, и внутри строки, а редактор получает её вместе с остальными названиями."""
        heads = {rec['title'].split(': ')[0] for rec in self.book.values()}
        for lang in ['en', *self.langs]:
            names, plan = i18n.Names(lang, self.cat, {}, gamedata.names_pack(self.cat, lang)), i18n.table(lang)['plan']
            pairs = {k: i18n._PLACE.fullmatch(k).groups() for k in plan if i18n._PLACE.fullmatch(k)}
            self.assertGreater(len(pairs), 9, lang)
            self.assertLessEqual(set(pairs), heads, lang)
            for pair, (ru, en) in pairs.items():
                self.assertFalse(any((ru, en) in known for known in [gamedata.map_marks(self.cat, lang, gamedata.names_pack(self.cat, lang))[0]]), pair)
                self.assertTrue(plan[pair] == en or lang != 'en' and plan[pair].endswith(' (%s)' % en), (lang, pair))
                self.assertIn(plan[pair], i18n.to('к шагу «%s»: от 75%%' % pair, lang, names), (lang, pair))
                own = plan[pair].removesuffix(' (%s)' % en)
                self.assertEqual(names.game_names([pair]), {} if own == en else {pair: own}, (lang, pair))

    def test_everything_a_place_gives_comes_through(self):
        """Название записи на другом языке — её метка и всё, что она даёт: ни одно слово перечня не пропало, а уровень стоит у камня. 26.12.2026
        «редкие перчатки, Сфера астромантии (Artificer's Orb)» читалось одним названием, и перчаток на девяти языках не было; по-корейски и
        по-турецки «9 уровня» доставалось боссу: «9레벨 뿌리준설자 (Rootdredge)»."""
        lists = 0
        for lang in ['en', *self.langs]:
            names = i18n.Names(lang, self.cat, {}, gamedata.names_pack(self.cat, lang))
            for rid, rec in self.book.items():
                head, colon, gives = rec['title'].partition(': ')
                if not colon:
                    continue
                shown, head = (i18n.to(landmarks.named(x), lang, names) for x in (rec['title'], head))
                parts = gives.split(', ')
                lists += len(parts) > 1
                self.assertEqual(shown, '%s: %s' % (head, ', '.join(i18n.to(x, lang, names) for x in parts)), (lang, rid))
        self.assertGreater(lists, 4 * len(self.langs))

    def test_the_editor_page_knows_every_reward(self):
        """Подсказка редактора приклеивает к названию записи свои слова («… — из справочника игры: …»), и целиком его там уже не узнать: награду
        страница ищет сама — в словах и образцах файла языка (showName). Ключей с «%s» она не читает: «редкий нательный доспех или сапоги» программа
        собирала по ключу «%s или %s», а в подсказке слова оставались русскими на девяти языках (27.12.2026)."""
        seen = set()
        for lang in ['en', *self.langs]:
            page = i18n.page(lang)
            words, shapes = page['texts'], [re.compile(rx) for rx, _ in page['patterns']]
            for rid, rec in self.book.items():
                for x in rec['title'].partition(': ')[2].split(', '):
                    if i18n.CYR.search(x) and not self.found(x):
                        seen.add(x)
                        self.assertTrue(x in words or x[0].swapcase() + x[1:] in words or any(rx.fullmatch(x) for rx in shapes), (lang, rid, x))
        self.assertGreater(len(seen), 40)

    def test_an_english_mark_takes_no_other_thing_s_name(self):
        """Чужим именем метку не назвать: вещь, которая по-русски зовётся иначе, и умение с тем же словом — не она. Такая метка остаётся
        английской, как на карте."""
        packs = {'ru': {'marks': {'Zz': 'Берег', 'Yy': 'Топь', 'Xx': 'Клык'}, 'names': {'Zz': 'берег', 'Yy': 'Змей', 'Xx': 'Клык'}},
                 'fr': {'marks': {'Zz': 'Zz', 'Yy': 'Yy', 'Xx': 'Xx'}, 'names': {'Zz': 'Rivage', 'Yy': 'Serpent', 'Xx': 'Croc'}}}
        with mock.patch.object(gamedata, 'names_pack', lambda cat, lang: packs[lang]):
            marks, both = gamedata.map_marks({'lang': {'ru': {'gems': {'Xx': 'Клык'}}}}, 'fr', packs['fr'])
        self.assertEqual((marks, both), ({('Топь', 'Yy'): 'Yy', ('Клык', 'Xx'): 'Xx'}, {('Клык', 'Xx')}))

    def test_a_service_record_is_not_a_name(self):
        """На месте перевода у игры бывает служебная запись: у немецкой метки «The Grand Arena» — «[DNT-UNUSED] Gladiator Arena», у трёх
        турецких названий и японского узла — такие же. Ни метка, ни название её не несут ни на одном языке: вещь зовётся, как в остальных
        таблицах, а нет там имени — по-английски. Скобки ни при чём; вещь, служебная и по-английски, — как была."""
        service = re.compile('DNT|UNUSED|WIP|PLACEHOLDER')
        for lang in [i18n.SOURCE, *self.langs]:
            pack = gamedata.names_pack(self.cat, lang)
            marks = {en: w for (_, en), w in gamedata.map_marks(self.cat, lang, pack)[0].items()}
            self.assertEqual({en: w for part in (pack['names'], pack['marks'], marks) for en, w in part.items()
                              if service.search(w) and not service.search(en)}, {}, lang)
        names, pair = i18n.Names('de', self.cat, {}, gamedata.names_pack(self.cat, 'de')), 'Великая арена (The Grand Arena)'
        self.assertEqual([i18n.to(x, 'de', names) for x in (pair, landmarks.named(pair))], 2 * ['Die Große Arena (The Grand Arena)'])
        words = {'Gate': 'DNT-UNUSED Tor', 'Tower': '[DNT] Turm', 'Bridge': 'WIP', 'Hall': 'DNT大厅', 'Coast': '[UNUSED]', 'Sea': 'PLACEHOLDER 2'}
        kept = {'Shore': 'Todos los WIPER', '[DNT] Ship': '[DNT] Schiff', '(DNT) Orb': 'DNT', 'Field': 'Feld (unused)'}
        coins = {'a': {'en': 'Gate', 'de': 'Tor'}, 'b': {'en': 'Hill', 'de': '[DNT] Hügel'}}
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'names-de.json.gz').write_bytes(gzip.compress(json.dumps(
                {'names': {**words, **kept}, 'nodes': {'n1': 'DNT-UNUSED Notable'}, 'marks': {**words, **kept}}).encode('utf-8')))
            pack = gamedata.names_pack({'dir': d, 'namePacks': ['de'], 'coins': {'names': coins}}, 'de')
        self.assertEqual(pack, {'names': {**kept, 'Gate': 'Tor'}, 'nodes': {'n1': 'DNT-UNUSED Notable'}, 'marks': kept})

    def test_a_skill_and_a_node_keep_their_own_word(self):
        """Пара, которой зовут и метку, и умение или узел, меткой читается, только когда известно, что это запись справочника:
        «Кровавое жертвоприношение (Blood Sacrifice)» по-немецки на карте «Blutopfer», а умение — «Blutzoll»."""
        names = i18n.Names('de', self.cat, {}, gamedata.names_pack(self.cat, 'de'))
        pair = 'Кровавое жертвоприношение (Blood Sacrifice)'
        self.assertEqual([i18n.to(x, 'de', names) for x in (landmarks.named(pair), i18n.Thing(pair, 'skill'), pair)],
                         ['Blutopfer (Blood Sacrifice)'] + 2 * ['Blutzoll (Blood Sacrifice)'])
        # все такие пары найдены по данным игры: ни одна метка не заняла слово камня, базы, уникального предмета или узла
        for lang in self.langs:
            names, pack = i18n.Names(lang, self.cat, {}, gamedata.names_pack(self.cat, lang)), gamedata.names_pack(self.cat, lang)
            layer, ru = self.cat['lang'][lang], self.cat['lang']['ru']
            for part in ('gems', 'bases'):
                for en, loc in layer[part].items():
                    if en in self.marks and isinstance(ru[part].get(en), str):
                        self.assertEqual(names.game(en, ru[part][en]), en if loc == en else '%s (%s)' % (loc, en), lang)
            said = {w: k for k, w in gamedata.names_pack(self.cat, 'ru')['nodes'].items()}
            self.assertLess({(ru_, en) for ru_, en in names.marks if ru_ in said}, set(names.both) | {None})
            self.assertTrue(pack['marks'])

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
        # и проверка страниц их знает: русские слова справочника — слова карты мира и словаря игры
        known = lang_pages.game_names(self.cat, 'ru', ())
        for rec in self.book.values():
            for _a, _b, ru, en in self.found(rec['title']):
                if en in self.marks or en == 'Shrine':
                    self.assertIn(ru, known.of(en), rec['id'])
        # на остальных языках алтарь — тем же словом, что во всех строках свойств игры, а не надписью над предметом («Sanctuaire»)
        fr = i18n.Names('fr', self.cat, {}, gamedata.names_pack(self.cat, 'fr'))
        self.assertEqual(i18n.to(landmarks.named('Алтарь (Shrine)'), 'fr', fr), 'Autel (Shrine)')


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
        cls.russian = {en: ru for t in cls.titles for _a, _b, ru, en in i18n.Names('en')._found(t)}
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
            # имя места, которого нет на карте мира, стоит парой среди слов плана. Оно — слово значка миникарты; сундук того же места игра
            # изредка зовёт иначе: Impaled Karui по-тайски
            plan, editor = i18n.table(lang)['plan'], self.names[lang].game_names(self.titles)
            pair = {en: '%s (%s)' % (self.russian[en], en) for en in there}
            own = {en for en in there if pair[en] in plan}
            self.assertEqual({en for en in there - own if self.names[lang].game(en) == en}, set(), lang)
            self.assertEqual({en for en in own if self.names[lang].game(en, self.russian[en]) != '%s (%s)' % (editor.get(pair[en]), en)}, set(), lang)
            self.assertEqual(there - own - set(editor), set(), lang)              # у редактора тоже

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
