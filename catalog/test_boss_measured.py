# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Раздел «Боссы»: урон, которого в файлах игры нет, — измеренный по записям боёв.

У огненного луча и стены пламени Арбитра пепла (The Arbiter of Ash) числа нет ни в одном файле клиента, а герой гибнет в них за
секунду. До 26.12.2026 этих карточек не было. Показывать измеренное — слово автора: «С числом». Проверяется: в расчёт идёт урон до
сопротивлений героя с записи и только на измеренном уровне боя; «≈» и «Измерено по записям боёв» стоят у каждого такого числа и ни
у одного другого; программа считает его своему герою; прочие удары прежние. Все карточки — в KNOWN: появилась, пропала или
изменилась одна — тест называет её.
Правила — work/site/tools/bosses/RULES.md, «Урон, измеренный по записям боёв».

Запуск: python -X utf8 -m unittest catalog.test_boss_measured"""
import importlib.util
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_bosses  # noqa: E402
import test_boss_helpers as base  # noqa: E402  (игра для проверки: Game, attack, launch, attacks)
import test_boss_pieces as pieces  # noqa: E402  (pages.py и check.py раздела)

ROOT, SRC, VERSION, calc, there = base.ROOT, base.SRC, base.VERSION, base.calc, base.there
attack, launch, attacks, BOSS = base.attack, base.launch, base.attacks, base.BOSS
# страница, удар: уровень боя, сколько в секунду теряет герой страницы (сопротивления 75%), что спасает
KNOWN = {('arbiter-of-ash', 'flamewall'): ('74', {'fire': 5250}, 'ground'),
         ('arbiter-of-ash', 'fire-beam'): ('74', {'fire': 2830}, 'beam')}


def measured(key, taken, res=75, ids=(BOSS,)):
    """Ручной слой с одним замером: taken — {уровень боя: {тип: сколько в секунду теряли герои с сопротивлением res}}."""
    return {'measured': [{'ids': list(ids), 'res': res, 'why': '…',
                          'hits': [{'key': key, 'name': 'Wall', 'avoid': 'ground', 'taken': taken, 'seen': '…'}]}]}


@there
class CalcTest(unittest.TestCase):
    """Замер — своя карточка босса; прочие удары его не замечают."""

    OWN = [attack('GAGolemSlam', cd=4), launch('EASGolemCall', 'empty_action_spell')]
    BOTH = {'10': {'fire': 100, 'physical': 30}, '20': {'fire': 150}}

    def test_the_number_is_before_resists(self):
        """Герой с 75% терял 100 огнём — в расчёте, как у всех ударов, 400; физический урон сопротивления не режут. Полосы защит и
        перезарядки нет. Прежний удар и счёт кусков — те же."""
        plain, was = attacks(self.OWN, {}, {})
        got, count = attacks(self.OWN, {}, {}, measured('wall', self.BOTH))
        self.assertEqual((list(got), got['slam']), (['slam', 'wall'], plain['slam']))
        wall = got['wall']
        self.assertEqual({lv: (e['how'], e['types']) for lv, e in wall['levels'].items()},
                         {'10': ('dot', {'fire': [400, 400], 'physical': [30, 30]}), '20': ('dot', {'fire': [600, 600]})})
        self.assertEqual([wall[k] for k in ('monster', 'name', 'avoid', 'def', 'cd', 'pieces', 'measured')],
                         [BOSS, 'Wall', 'ground', None, 0, [], True])
        self.assertEqual((count.pop('measured'), count.pop('unmeasured')), ([('wall', self.BOTH)], []))
        self.assertEqual(count, {k: v for k, v in was.items() if k in count})
        self.assertEqual(attacks(self.OWN, {}, {}, measured('wall', self.BOTH, res=0))[0]['wall']['levels']['20']['types'],
                         {'fire': [150, 150]})

    def test_only_at_the_measured_level(self):
        """Хоть на одном уровне боя не измеряли — карточки нет, и расчёт называет её и уровни."""
        got, count = attacks(self.OWN, {}, {}, measured('wall', {'10': {'fire': 100}}))
        self.assertEqual((list(got), count['measured'], count['unmeasured']), (['slam'], [], [('wall', [10, 20])]))

    def test_the_number_came_to_the_files(self):
        """У босса уже есть удар с этим ключом — расчёт останавливается: двух чисел об одном на странице не бывает."""
        with self.assertRaisesRegex(SystemExit, 'measured: удар с ключом «slam» .* уже есть'):
            attacks(self.OWN, {}, {}, measured('slam', self.BOTH))

    def test_whose_damage(self):
        """В бою двух боссов карточка стоит под именем своего; у босса, которого запись не называет, её нет."""
        other = 'Metadata/Monsters/Test/Imp'
        T = base.Game({BOSS: (200, 0, [attack('GAGolemSlam')]), other: (100, 0, [attack('GAImpBite')])}, {})
        one, at = {'10': {'fire': 100}}, {'levels': {'list': [10]}}
        got = {a['key']: (a['monster'], a['who']) for a in calc.attacks_of(T, dict(at, ids=[BOSS, other]), measured('wall', one, ids=[other]))[0]}
        self.assertEqual(got['wall'], (other, 1))
        self.assertEqual(got['wall'], got['2-bite'])
        self.assertEqual([a['key'] for a in calc.attacks_of(T, dict(at, ids=[BOSS]), measured('wall', one, ids=[other]))[0]], ['slam'])


@there
class CheckTest(unittest.TestCase):
    """check.py: замер ручного слоя — на странице каждого своего босса."""

    def said(self, **bosses):
        out, sec = [], SimpleNamespace(bosses=bosses)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'work' / 'site' / 'src' / 'bosses'
            folder.mkdir(parents=True)
            (folder / 'manual.json').write_text(json.dumps(measured('wall', {'10': {'fire': 100}})), encoding='utf-8')
            pieces.check.check_measured(Path(tmp), sec, lambda kind, text: out.append(text))
        return out

    def test_a_lost_number_is_an_error(self):
        page = lambda *cards: {'ids': [BOSS], 'attacks': list(cards), 'others': []}
        wall = {'key': 'wall', 'measured': True}
        self.assertEqual(self.said(golem=page(wall), imp={'ids': ['Other'], 'attacks': [], 'others': []}), [])
        for cards in ((), ({'key': 'wall'},), (dict(wall, key='beam'),)):
            self.assertRegex(' '.join(self.said(golem=page(*cards))), r'^golem: the damage wall \(manual.json, measured\)')
        self.assertRegex(' '.join(self.said(golem=page(wall), map=page())), '^map: the damage wall')      # он же на картах
        self.assertRegex(' '.join(self.said()), '^%s: the damage wall' % BOSS)                            # босса зовут иначе


@there
class SavedTest(unittest.TestCase):
    """Записи ручного слоя, сохранённый расчёт, страницы на всех языках и программа."""

    @classmethod
    def setUpClass(cls):
        cls.manual = base.read(SRC / 'manual.json')
        codes = base.read(SRC / ('calc-%s.json' % VERSION))['head']['langs']
        cls.langs = [{'code': c, 'dir': '' if c == 'en' else c + '/'} for c in codes]
        cls.sec = pieces.pages.Section(ROOT, cls.langs)
        cls.cards = {(slug, a['key']): a for slug, b in cls.sec.bosses.items() for a in base.cards(b) if a.get('measured')}

    def test_every_record_is_proven(self):
        """У каждой записи названо, чем доказано, что в файлах числа нет, а у каждого числа — запись боя; оно на странице каждого
        босса записи, и других измеренных чисел в разделе нет."""
        want = set()
        for x in self.manual['measured']:
            self.assertTrue(x['why'].strip() and x['hits'], x['ids'])
            for h in x['hits']:
                self.assertRegex(h['seen'], r'\d:\d\d,\d.*\((YouTube: )?[\w-]{11}\)', h['key'])
                self.assertIn(h['avoid'], pieces.pages.SAVERS, h['key'])
            pages = [slug for slug, b in self.sec.bosses.items() if set(b['ids']) & set(x['ids'])]
            self.assertTrue(pages, x['ids'])
            want |= {(slug, h['key']) for slug in pages for h in x['hits']}
        self.assertEqual(set(self.cards), want)

    @unittest.skipUnless(VERSION == '1.0.1.2.2', 'числа — для 1.0.1.2.2')
    def test_every_card(self):
        """Все измеренные карточки — ровно те, что в KNOWN, числом героя страницы."""
        got = {}
        for (slug, key), a in self.cards.items():
            (lv, e), = a['levels'].items()
            res = self.sec.res(self.sec.bosses[slug], int(lv))
            self.assertEqual((e['how'], a['def'], a['cd']), ('dot', None, 0), key)
            got[slug, key] = lv, {t: hi * (100 - res) / 100 for t, (_lo, hi) in e['types'].items()}, a['avoid']
        self.assertEqual(got, KNOWN)

    def test_the_page_says_it_is_measured(self):
        """На каждом языке у измеренного числа — «≈» и откуда оно; у прочих карточек той же страницы — ни того, ни другого. Проверка
        раздела видит каждую из четырёх потерь: нет «≈», нет строки, «≈» или строка у числа из файлов игры."""
        for lang in self.langs:
            code = lang['code']
            said = '<p class="hc-lead">%s</p>' % self.sec.w(code, 'measured')
            for slug in {s for s, _key in self.cards}:
                b = self.sec.bosses[slug]
                page = self.sec.boss_page(lang, slug, b)['body']
                cards = dict(re.findall(r'(?s)<article class="hc" id="atk-([^"]+)">(.*?)</article>', page))
                mine = {key for s, key in self.cards if s == slug}
                self.assertEqual({k for k, c in cards.items() if '<b class="num">≈\u00a0' in c}, mine, code)
                self.assertEqual({k for k, c in cards.items() if said in c}, mine, code)

                def wrong(old='', new=''):
                    out, html = [], '<meta http-equiv="Content-Security-Policy" content="">' + page.replace(old, new, 1)
                    tell = lambda kind, text: out.append(text)
                    pieces.check.check_page(self.sec, code, slug, html, tell)
                    pieces.check.check_numbers(self.sec, code, slug, pieces.check.attack_cards(html), tell)
                    return out
                self.assertEqual(wrong(), [], code)
                plain = next(c for k, c in cards.items() if k not in mine and '<p class="hc-lead">' not in c and '<b class="num">' in c)
                for old, new, tells in (
                        ('≈\u00a0', '', r'level \d+ — page .*, calculation ≈'), (said, '<div class="hc-x"></div>', 'is missing'),
                        (plain, plain.replace('<b class="num">', '<b class="num">≈\u00a0', 1), r'level \d+ — page \[.≈'),
                        (plain, said.join(plain.rsplit('<div class="hc-x"></div>', 1)), 'at a number of the game files')):
                    self.assertIn(old, page)
                    self.assertRegex(' '.join(wrong(old, new)), tells, code)

    def test_beside_a_note(self):
        """Есть у удара и пояснение — на карточке оба: пояснение, под ним — откуда число."""
        (slug, key), a = min(self.cards.items())
        b, note = self.sec.bosses[slug], next(iter(self.sec.words['ru']['manual']))
        page = self.sec.boss_page(next(x for x in self.langs if x['code'] == 'ru'), slug,
                                  dict(b, attacks=[dict(x, note=note) if x is a else x for x in b['attacks']]))['body']
        self.assertEqual(page.count('<p class="hc-lead">%s<br>%s</p>' % (self.sec.m('ru', note), self.sec.w('ru', 'measured'))), 1, key)

    @unittest.skipUnless(VERSION == '1.0.1.2.2', 'числа — для 1.0.1.2.2')
    def test_the_program_counts_it_for_its_hero(self):
        """Тот же урон — у героя программы, с его сопротивлением. Герой с записи (2 772 здоровья, 75%) погиб в стене за полсекунды, и
        программа говорит «убьёт»; в луче он не прожил бы и секунды — тоже «убьёт»."""
        spec = importlib.util.spec_from_file_location('bossdanger_of_measured', ROOT / 'planner' / 'bossdanger.py')
        bd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bd)
        data = bd.Data(json.loads(json.dumps(build_bosses.build(ROOT, VERSION)[0])))

        def rows(life, fire, cap=75):
            hero = bd.hero_of(dict({'life': life, 'es': 0, 'armour': 5000}, res_fire=fire), {'res_fire': cap})
            return {r['key']: r for r in bd.rows_of(data, data.bosses['arbiter-of-ash'], 74, hero) if ('arbiter-of-ash', r['key']) in KNOWN}
        got = rows(2772, 75)
        self.assertEqual({k: (round(r['pct'] * 27.72), r['cls'], r['unit']) for k, r in got.items()},
                         {'flamewall': (5250, 'one', 'u_sec'), 'fire-beam': (2830, 'one', 'u_sec')})
        self.assertAlmostEqual(rows(2772, 80, 80)['flamewall']['pct'] * 27.72, 4200)
        self.assertAlmostEqual(rows(2772, 0)['fire-beam']['pct'] * 27.72, 11320)


@there
class TablesTest(unittest.TestCase):
    """Сохранённый расчёт — против таблиц игры той же версии (они есть только у автора)."""

    def test_the_former_hits_are_the_same(self):
        """Главное: замеры прибавили только свои карточки. И чем они доказаны: урона в секунду у этих боссов в таблицах нет ни у
        одного умения — появится, число брать оттуда."""
        if not (ROOT / 'work' / 'bestiary' / 'gamedata' / VERSION).is_dir():
            self.skipTest('нет таблиц игры %s (work/bestiary/gamedata)' % VERSION)
        T, manual = calc.Tables(VERSION, ROOT), base.read(SRC / 'manual.json')
        bosses = base.read(SRC / ('calc-%s.json' % VERSION))['bosses']
        seen = 0
        for slug, b in bosses.items():
            mine = [a['key'] for a in b['attacks'] if a.get('measured')]
            if mine:
                row = dict(b, forms=not any(a.get('who') is not None for a in base.cards(b)))
                was = calc.attacks_of(T, row, {k: v for k, v in manual.items() if k != 'measured'})
                now = calc.attacks_of(T, row, manual)
                self.assertEqual((now[0][:len(was[0])], now[1:3]), (was[0], was[1:3]), slug)
                self.assertEqual([a['key'] for a in now[0][len(was[0]):]], mine, slug)
                self.assertEqual(json.loads(json.dumps(calc.tidy(now[0][len(was[0]):]))), [a for a in b['attacks'] if a.get('measured')])
                self.assertEqual(now[3]['unmeasured'], [], slug)
                self.assertNotIn('dot', {p['how'] for a in was[0] + was[2] for e in a.get('levels', {}).values()
                                         for p in [e] + e.get('more', [])}, slug)
                seen += len(mine)
        self.assertEqual(seen, sum(len(x['hits']) * len([1 for b in bosses.values() if set(b['ids']) & set(x['ids'])])
                                   for x in manual['measured']))


if __name__ == '__main__':
    unittest.main()
