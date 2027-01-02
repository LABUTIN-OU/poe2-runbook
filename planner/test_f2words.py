# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Слова окна F2 о том, что программа знает: огранённый камень (не «база не найдена») — именем на языке страницы, а не клиента, картинка
умения с монстром (та же, что на
его плитке), свойство без числа («нет → есть», а не «0 → 1»), пометка «Осквернено» простой копии (Ctrl+C) — строка целиком, а не
свойство, в котором есть это слово.

Запуск: python -X utf8 -m unittest planner.test_f2words"""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gamedata  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402
import itemcopy  # noqa: E402
import test_coins  # noqa: E402
import test_invest  # noqa: E402

PAGES = [x['code'] for x in i18n.languages()]
SKILL, SUPPORT = 'Active Skill Gem', 'Support Skill Gem'


def words(pack, *rows):
    """Простая копия (Ctrl+C) клиента, чьи подписи — pack (слой языка каталога): rows — строки по порядку, None — черта."""
    return '\r\n'.join('--------' if r is None else r for r in rows) + '\r\n'


def head(pack, cls, name, *rows):
    """Копия предмета класса игры cls с названием name на языке клиента pack."""
    word = next(w for w, cid in pack['classes'].items() if cid == cls)
    return words(pack, '%s: %s' % (pack['copy']['class'], word), '%s: %s' % (pack['copy']['rarity'], '?'), name, None, *rows)


class Window(unittest.TestCase):
    """Программа с пробным планом (помощники test_coins, без её тестов)."""

    def setUp(self):
        self.on = test_coins.AppCoinTest()
        self.on.setUp()
        self.addCleanup(self.on.tearDown)
        self.cat = test_coins.need_coins(self)
        itemcopy.use_catalog(self.cat)

    def shown(self, app, lang):
        """Копия, какой её получает страница на языке lang."""
        with app.cond:
            return json.loads(app.view_json(lang))['copy']


class GemTest(Window):
    PLAN = {'slots': [{'id': 'weapon', 'name': 'Оружие', 'classes': ['Wand']}], 'goals': [], 'steps': []}

    def note(self, pack, cls, name):
        item = itemcopy.identify(self.cat, itemcopy.parse(head(pack, cls, name, 'x: 1')))
        out = itemcopy.compare(self.PLAN, {'holders': []}, item)
        return item['lang'], out['rows'], out['note']

    def test_every_gem_on_every_client(self):
        """Камень умения и камень поддержки — на каждом языке клиента: окно говорит, что это."""
        want = {SKILL: 'камень умения: с надетым не сравнивается', SUPPORT: 'камень поддержки: с надетым не сравнивается'}
        seen = 0
        for lang, pack in self.cat['lang'].items():
            if not (pack.get('copy') or {}).get('class'):
                continue
            for cls, support in ((SKILL, False), (SUPPORT, True)):
                gems = sorted({g['name'] for g in self.cat['gems'].values()
                               if g.get('name') and '{' not in g['name'] and (g.get('type') == 'support') == support})
                for en in gems[::40]:
                    name = (pack.get('gems') or {}).get(en) or en
                    self.assertEqual(self.note(pack, cls, name), (lang, [], want[cls]), (lang, en))
                    seen += 1
        self.assertGreater(seen, 200)

    def names(self, cls, lang, line):
        """Как назвали бы вещь класса cls с названием line у клиента lang на каждой странице: {язык страницы: имя}."""
        name, base = gamedata.item_words(self.cat, {'cls_id': cls, 'tags': None, 'lang': lang, 'name': line, 'base': line})
        self.assertEqual(name, base)
        return {page: str(i18n.to(name, page, self.words[page])) for page in PAGES}

    def setUp(self):
        super().setUp()
        self.words = {page: i18n.Names(page, self.cat, None, gamedata.names_pack(self.cat, page)) for page in PAGES}

    def test_name_of_a_gem_on_every_page(self):
        """Камень, скопированный любым клиентом, на странице назван так, как его зовёт клиент её языка. Клиент, который двум камням дал одно имя
        (немецкий: «Wiederbewaffnung I» — и Rearm I, и Rearm II), не говорит, какой это: там стоит его строка."""
        local = lambda lang, en: ((self.cat['lang'].get(lang) or {}).get('gems') or {}).get(en) or en            # noqa: E731
        seen, twins = 0, set()
        for lang in self.cat['lang']:
            for cls, support in ((SKILL, False), (SUPPORT, True)):
                lines = {}
                for g in self.cat['gems'].values():
                    if g.get('name') and '{' not in g['name'] and g.get('level') and (g.get('type') == 'support') == support:
                        lines.setdefault(local(lang, g['name']), set()).add(g['name'])
                for line, gems in lines.items():
                    want = {page: line if len(gems) > 1 else local(page, *gems) for page in PAGES}
                    self.assertEqual(self.names(cls, lang, line), want, (lang, line))
                    seen += 1
                    twins |= {(lang, line)} if len(gems) > 1 else set()
        self.assertGreater(seen, 8000)
        self.assertIn(('de', local('de', 'Rearm I')), twins)
        self.assertLess(len(twins), 20)

    def test_gem_with_a_monster_inside(self):
        """«Призрак: Заряженный подвижник» — тоже именем на языке страницы: шаблон игры и имя монстра. Тайский клиент зовёт монстров
        по-английски."""
        for t in ('Spectre: {0}', 'Companion: {0}', 'Soul Crystal: {0}'):
            for mon in ('Powered Zealot', 'Diretusk Boar', 'Bramble Rhoa'):
                full = {lang: self.cat['lang'][lang]['gems'].get(t, t).replace('{0}', gamedata.client_name(self.cat, lang, mon)) for lang in self.cat['lang']}
                self.assertEqual((full['ru'].count(':'), full['en']), (1, t.replace('{0}', mon)))
                for lang, line in full.items():
                    self.assertEqual(self.names(SKILL, lang, line), {page: full[page] for page in PAGES}, (lang, line))
        # монстра игра не знает — строка клиента
        self.assertEqual(set(self.names(SKILL, 'ru', 'Призрак: Проба').values()), {'Призрак: Проба'})

    def test_tables_are_seen_only_whole(self):
        """Каталог один на все запросы: пока один собирает таблицу имён, другой не примет её начало за всю — вещь осталась бы на языке клиента."""
        fold = gamedata._fold
        for table, ask in (('_english', lambda cat: gamedata.english_name(cat, 'de', 'Urnen-Relikt')),
                           ('_gem_lines', lambda cat: gamedata.find_gem(cat, {'cls_id': SKILL, 'lang': 'de', 'base': 'Funken'}))):
            cat, beside = {k: v for k, v in self.cat.items() if k != table}, []

            def busy(text):
                if not beside:
                    beside.append(None)
                    beside[0] = ask(cat)            # noqa: B023
                return fold(text)
            with mock.patch.object(gamedata, '_fold', busy):
                got = ask(cat)
            self.assertEqual((got, beside), ({'_english': 'Urn Relic', '_gem_lines': 'Spark'}[table], [got]), table)

    def test_name_of_a_thing_that_is_not_worn(self):
        """Реликвия и другие вещи без баз в каталоге — именем игры на языке страницы; чего игра не знает — как в копии."""
        relic = {lang: gamedata.client_name(self.cat, lang, 'Urn Relic') for lang in self.cat['lang']}
        self.assertEqual((relic['ru'], len(set(relic.values()))), ('Урна', len(relic)))
        for lang, line in relic.items():
            self.assertEqual(self.names('SmallRelic', lang, line), {page: relic[page] for page in PAGES}, lang)
        self.assertEqual(set(self.names('QuestItem', 'ru', 'Проба').values()), {'Проба'})

    def test_window_and_page_language(self):
        """Весь путь: клавиша, копия, окно — на языке страницы."""
        app = self.on.start(node=False)
        said = {}
        for name, en, cls, first in (('Огненный шар', 'Fireball', SKILL, 'камень умения'), ('Цепь I', 'Chain I', SUPPORT, 'камень поддержки')):
            with app.cond:
                self.assertTrue(app.take_copy(head(self.cat['lang']['ru'], cls, name, 'Уровень: 1'), ts=100.0))
            for lang in PAGES:
                cp = self.shown(app, lang)
                said[lang, cls] = cp['note']
                self.assertEqual((cp['rows'], cp['pick'], cp['name']), ([], None, self.cat['lang'][lang]['gems'].get(en, en)), lang)
                self.assertTrue(cp['note'].startswith(i18n.to(i18n.tr(first), lang)), (lang, cp['note']))
            self.assertEqual(self.shown(app, 'ru')['name'], name)
        self.assertEqual(len(set(said.values())), 2 * len(PAGES))
        self.assertEqual(said['en', SKILL], 'skill gem: not compared with worn gear')

    def test_other_things_that_are_not_worn(self):
        """Реликвия, плитка, вещь для задания: игра такой класс знает, экипировка это не он — «не найдена в данных игры» о ней
        неправда. О том, чего не знает и каталог, — прежние слова."""
        ru = self.cat['lang']['ru']
        for cls in ('TowerAugmentation', 'SmallRelic', 'QuestItem'):
            word = next(w for w, cid in ru['classes'].items() if cid == cls)
            self.assertEqual(self.note(ru, cls, 'Проба'), ('ru', [], 'класс «%s» не из плана' % word))
        self.assertEqual(self.note(ru, 'Map', 'Проба')[2], 'база «Проба» не найдена в данных игры')      # уровня камня не узнать
        odd = dict(ru, classes={'Чудеса': 'Wonder'})
        self.assertEqual(self.note(odd, 'Wonder', 'Проба')[2], 'база «Проба» не найдена в данных игры')


@unittest.skipUnless((Path(__file__).resolve().parent / 'static/icons/skill-spectre-powered-zealot.webp').is_file(), 'картинок игры рядом нет (выгрузка исходников)')
class MonsterPictureTest(test_invest.HeroCase):
    """Камень с монстром в строке F2 — с картинкой его плитки; файла такой картинки нет — с общей картинкой камня."""
    goals = test_invest.MonsterGemTest.goals

    def test_the_same_picture_as_on_the_tile(self):
        app = self.app
        self.wear(self.dagger())
        for gid in ['skill-monster-%d' % n for n in range(len(test_invest.MONSTERS))] + ['skill-shroud', 'gem9-shroud', 'gem9-viper']:
            self.assertTrue(app.mark(gid, 2), gid)
        general = [next(g['icon'] for g in self.cat['gems'].values() if g.get('name') == en) for en in test_invest.MONSTERS]
        own = ['skill-spectre-powered-zealot', 'skill-companion-diretusk-boar', 'skill-soul-crystal-bramble-rhoa']
        self.assertEqual(len(set(general)), 3)
        # плитка «Игры» — та же картинка: пока программа её не называла, место картинки было пустым и мигало при каждой перерисовке (30.12.2026)
        tiles = lambda goals: [g.get('gemIcon') for g in goals if g['id'].startswith('skill-monster-')]     # noqa: E731
        self.assertEqual(tiles(app.plan['goals']), [own[0]] + general[1:])

        def pictures(ts):
            with app.cond:
                self.assertTrue(app.take_copy(test_invest.stack('Неогранённые камни умений', 'Неогранённый камень умения (уровень 9)'), ts=ts))
                got = {lang: json.loads(app.view_json(lang)) for lang in ('ru', 'ja')}
            for v in got.values():
                tiles = [r['base']['have']['title'] for r in v['holders'] if r['id'].startswith('skill:skill-monster-')]
                self.assertEqual([r['name'] for r in v['copy']['rows']], tiles)
            return [[r['icon'] for r in v['copy']['rows']] for v in got.values()]
        for n, (files, want) in enumerate((
                (general + own, own),                              # у каждого своя
                (general + own[:1], [own[0]] + general[1:]),       # своя — у призрака, как сейчас в программе
                (general, general),
                (own[1:], [None] + own[1:]),                       # нет ни своей, ни общей
                ([], [None] * 3))):
            with mock.patch.object(type(app), 'icon_names', return_value=files):
                app._desks.clear()
                self.assertEqual(pictures(300.0 + n), [want, want], files)
                self.assertEqual(tiles(gamedata.with_facts(self.cat, {'goals': [dict(g) for g in self.goals]}, set(files))['goals']),
                                 [w or g for w, g in zip(want, general)], files)


class FlagTest(Window):
    """Свойство без числа («Физический урон от ударов удачлив») решило ответ: оно есть или его нет."""
    WORDS = {'ru': ('нет → есть', 'есть → нет'), 'en': ('no → yes', 'yes → no'), 'de': ('nein → ja', 'ja → nein')}

    def test_the_reason_of_the_window(self):
        app = self.on.start_with({'order': [test_coins.LUCKY_ID], 'sum': ['res_chaos'], 'tie': []})
        _got, cp = self.on.answers(app, test_coins.LUCKY_DEX, 100.0, c1=test_coins.PLAN_CHAOS, c2=test_coins.HARMONY_CHAOS)
        self.assertEqual([str(r['answer']['by']) for r in cp['rows']],
                         ['решает Физический урон от ударов удачлив: нет → есть'] * len(cp['rows']))
        by = {lang: self.shown(app, lang)['answer']['by'] for lang in PAGES}
        for lang, text in by.items():
            self.assertNotRegex(text, r'\d', lang)
            if lang != 'ru':
                self.assertNotRegex(text, i18n.CYR, lang)
        self.assertEqual(by['en'], 'decided by Physical Damage with Hits is Lucky: no → yes')

    def test_both_ways_and_numbers_as_before(self):
        app = self.on.start()

        def said(lang='ru', **line):
            """«решает …», когда ответ решила строка line, а другая строка — против."""
            ans, sid = {}, line.pop('id', test_coins.LUCKY_ID)
            st = {'by': {'id': sid, 'short': 'X'}, 'lines': [dict(line, id=sid, delta=1), {'id': 'res_chaos', 'delta': -1}]}
            app._decided(ans, st, lang)
            return i18n.to(ans['by'], lang), ans['dec']
        for lang, (gained, lost) in self.WORDS.items():
            for a, b, want in ((0, 1, gained), (1, 0, lost)):
                for where in ({'hero': a, 'heroNew': b}, {'now': a, 'new': b}):
                    text, dec = said(lang, flag=True, **where)
                    self.assertTrue(text.endswith(want), (lang, where, text))
                    self.assertEqual(dec, test_coins.LUCKY_ID)
        self.assertEqual(said(id='res_fire', hero=0, heroNew=13, unit='%')[0], 'решает x: 0 → 13%')


class RowNameTest(Window):
    """«решает выживаемость героя: 6262 → 6579»: имя строки, которую пишет сама программа, — на языке страницы."""

    def test_every_page_language(self):
        app = self.on.start()
        for lang in PAGES:
            for sid, word in ((herostats.SURVIVAL, i18n.tr('Выживаемость героя')), (herostats.DAMAGE, i18n.tr('Урон героя')), ('kind', i18n.tr('База'))):
                ans, st = {}, {'by': {'id': sid, 'short': word}, 'lines': [{'id': sid, 'delta': 1, 'now': 6262, 'new': 6579, 'arm': True, 'decides': True},
                                                                          {'id': 'res_cold', 'delta': -1}]}
                app._decided(ans, st, lang)
                text = i18n.to(ans['by'], lang)
                self.assertIn(i18n.low(i18n.to(word, lang), lang), text, lang)
                if lang != 'ru':
                    self.assertNotRegex(text, i18n.CYR, lang)
                self.assertEqual(ans['dec'], sid)


class KindTest(Window):
    """Решила база по плану: род базы в причине — тем же названием, что в её строке («AR → ES»), а не кодом игры."""

    def test_every_page_language(self):
        app = self.on.start()
        for lang in PAGES:
            for now, new, want in (('AR/ES', 'EV', 'AR/ES → EV'), (None, 'ES', '%s → ES' % i18n.to(i18n.tr('нет'), lang))):
                ans, st = {}, {'by': {'id': 'kind', 'short': i18n.tr('База')}, 'lines': [
                    {'id': 'kind', 'cls': 'kind', 'now': 'str_int_armour', 'new': 'dex_armour', 'nowName': now, 'newName': new, 'delta': 1, 'decides': True},
                    {'id': 'res_cold', 'delta': -1}]}
                app._decided(ans, st, lang)
                text = i18n.to(ans['by'], lang)
                self.assertTrue(text.endswith(want), (lang, text))
                self.assertNotIn('_armour', text)
                self.assertEqual(ans['dec'], 'kind')


class CorruptedTest(Window):
    """«Осквернено» и «Дважды осквернено» — строки игры целиком."""

    def packs(self):
        return [(lang, p) for lang, p in self.cat['lang'].items() if (p.get('copy') or {}).get('corrupted')]

    def test_no_property_is_the_mark(self):
        """Ни одна строка свойств игры ни на одном языке клиента — не пометка; обе пометки — пометки."""
        def lines(x):
            if isinstance(x, str):
                yield from (ln.strip().replace('#', '5') for ln in x.split('\n'))
            elif isinstance(x, dict):
                for v in x.values():
                    yield from lines(v)
            elif isinstance(x, (list, tuple)):
                for v in x:
                    yield from lines(v)
        specs = {s.lang: s for s in itemcopy._LANGS}
        self.assertGreater(len(self.packs()), 9)
        for lang, pack in self.packs():
            c, spec = pack['copy'], specs[lang]
            bad = [ln for ln in set(lines(pack.get('stats') or {})) if spec.is_corrupted(ln)]
            self.assertEqual(bad, [], lang)
            for mark in {c['corrupted'], c.get('twice')} - {None}:
                self.assertTrue(spec.is_corrupted(mark), (lang, mark))
            self.assertFalse(spec.is_corrupted(''), lang)
        self.assertTrue(specs['zh-Hant'].is_corrupted('雙重 已汙染'))       # в таблице игры слово внутри — ссылкой

    def test_simple_copy_keeps_the_property(self):
        """Простая копия уникального самоцвета, чьё свойство — с этим словом: свойство на месте, а «Осквернено» — только когда
        игра это написала."""
        key = 'local_item_allow_modification_while_corrupted'
        for lang, pack in self.packs():
            c, line = pack['copy'], (pack['stats'].get(key) or [None])[0]
            if not isinstance(line, str):
                continue
            rows = ['%s: 60' % c['ilvl'], None, line]
            for mark in (None, c['corrupted'], c.get('twice') or c['corrupted']):
                item = itemcopy.parse(head(pack, 'Jewel', 'X', *(rows + ([None, mark] if mark else []))))
                self.assertEqual((item['lang'], item['corrupted']), (lang, bool(mark)), (lang, mark))
                self.assertEqual([p['text'] for p in item['plain']], [line], (lang, mark))


if __name__ == '__main__':
    unittest.main()
