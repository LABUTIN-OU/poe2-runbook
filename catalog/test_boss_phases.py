# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Раздел «Боссы»: босс, который в бою меняет тело, — один босс с фазами.

У файлов игры каждое тело — свой монстр со своим именем: граф Жеонор кончает бой порочным волком, и раньше это были две страницы и две
строки в программе. Кто с кем — ручной слой (manual.json, phases). Проверяется: тела одного боя сходятся в одну строку, удары каждого
собраны отдельно и стоят под своей фазой, прежний адрес ведёт на новую страницу, а поиск находит босса и по имени другой фазы.
Правила — work/site/tools/bosses/RULES.md, «Фазы босса».

Запуск: python -X utf8 -m unittest catalog.test_boss_phases"""
import re
import sys
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_boss_helpers as base  # noqa: E402
import test_boss_pieces as cards  # noqa: E402

ROOT, VERSION, calc, there, pages = base.ROOT, base.VERSION, base.calc, base.there, cards.pages
MANUAL = {'phases': [{'bodies': [['Граф', 'ГрафКарт'], ['Волк', 'ВолкКарт']], 'list': [
    {'name': 'b.count', 'body': 0}, {'name': 'b.beast', 'body': 0, 'look': ['Облик', 'ОбликКарт'], 'pieces': ['прыжок'],
                                    'also': [{'key': 'beast-melee', 'name': 'BeastMelee', 'of': ['удар']}]},
    {'name': 'b.putrid', 'body': 1}]}]}


def rows_of(*rows):
    return [{'key': ids[0], 'ids': list(ids), 'places': [{'zone': zone}], 'forms': False} for zone, ids in rows]


@there
class OneFightTest(unittest.TestCase):
    """Строки списка боссов: тела одного боя — одна строка."""

    def join(self, rows, lost=()):
        return calc.one_fight(rows, MANUAL, types.SimpleNamespace(variety=lambda i: i not in lost))

    def test_bodies_of_one_fight_are_one_row(self):
        """Первое тело берёт остальные — и в кампании, и на картах; их строки уходят, чужие стоят где стояли."""
        got = self.join(rows_of(('A1', ['Граф']), ('A1', ['Волк']), ('A2', ['Чужой']), ('M', ['ВолкКарт']), ('M', ['ГрафКарт'])))
        self.assertEqual([r['ids'] for r in got], [['Граф', 'Волк'], ['Чужой'], ['ГрафКарт', 'ВолкКарт']])
        self.assertEqual([(p['id'], p['monster']) for p in got[2]['phases']], [('ГрафКарт', 'ГрафКарт'), ('ОбликКарт', 'ГрафКарт'), ('ВолкКарт', 'ВолкКарт')])
        self.assertEqual([r['forms'] for r in got], [True, False, True])

    def test_without_a_body_nothing_is_joined(self):
        """Версия игры без второго тела: босс остаётся как был. Общей зоны нет — это не один бой, и расчёт стоит."""
        rows = rows_of(('A1', ['Граф']), ('A1', ['Другой']))
        self.assertEqual([r.get('phases') for r in self.join(rows, lost=['Волк'])], [None, None])
        with self.assertRaisesRegex(SystemExit, 'нет общей зоны'):
            self.join(rows_of(('A1', ['Граф']), ('A7', ['Волк'])))

    def test_whose_phase_a_hit_is(self):
        """Удар — фазы своего тела; у тела с двумя фазами вторая берёт названные ей умения. Обычный удар есть у обеих: вторая карточка с
        теми же числами. Удара, который фаза повторяет, больше нет — это видно в отчёте расчёта."""
        body = lambda i, *skills: types.SimpleNamespace(id=i, effects=[{'id': s} for s in skills])      # noqa: E731
        count_, wolf = body('Граф', 'удар', 'прыжок'), body('Волк', 'укус')
        row = self.join(rows_of(('A1', ['Граф']), ('A1', ['Волк'])))[0]
        hits = lambda: [{'key': k, 'name': k, 'pieces': [k], 'who': w} for k, w in (('удар', 'Граф'), ('прыжок', 'Граф'), ('укус', 'Волк'))]      # noqa: E731
        got, lost = hits(), {'lost': []}
        calc.stages_of(row, got, [{'key': 'вой', 'name': 'вой', 'pieces': ['укус']}], [], [count_, wolf], lost)
        self.assertEqual([(a['key'], a['name'], a['phase'], a['pieces']) for a in got],
                         [('удар', 'удар', 0, ['удар']), ('прыжок', 'прыжок', 1, ['прыжок']), ('укус', 'укус', 2, ['укус']), ('beast-melee', 'BeastMelee', 1, ['удар'])])
        self.assertFalse([a for a in got if 'who' in a] + lost['lost'])
        calc.stages_of(row, hits()[1:], [], [], [count_, wolf], lost)
        self.assertEqual(lost['lost'], [('Облик', ['удар'])])


@there
@unittest.skipUnless(VERSION == '1.0.1.2.2', 'граф Жеонор — для 1.0.1.2.2')
class GeonorTest(unittest.TestCase):
    """Граф Жеонор: акт и карты, по три фазы на странице. Слово автора 31.12.2026: «босс как таковой он один… волк это лишь фаза босса»."""

    @classmethod
    def setUpClass(cls):
        cls.sec = pages.Section(ROOT, [{'code': 'ru', 'dir': 'ru/', 'tag': 'ru'}, {'code': 'en', 'dir': '', 'tag': 'en'}])

    def test_hits_of_each_body(self):
        """«Удары мечом» волка не вбирают «Взрыв меча» графа, хотя слова их id начинаются одинаково; обычный удар волка — числа графа."""
        for slug, n in (('count-geonor', [9, 6, 12]), ('count-geonor-map', [10, 6, 12])):
            b = self.sec.bosses[slug]
            hits = {a['key']: a for a in b['attacks']}
            self.assertEqual([sum(a['phase'] == p for a in b['attacks']) for p in range(3)], n, slug)
            self.assertEqual((hits['sword']['pieces'], hits['sword']['phase'], hits['sword-explosion']['phase']), (['MAASBaronBossSword'], 2, 0))
            main = hits.get('melee-at-animation-speed') or hits['endgame-basic']
            self.assertEqual((hits['wolf-melee']['levels'], hits['wolf-melee']['phase'], main['phase']), (main['levels'], 1, 0))
            self.assertEqual(b['resist'], {'cold': 45})

    def test_page(self):
        """Строка «Фазы» — по порядку боя, каждая ведёт к своим ударам; над ними её имя; картинка у каждой своя."""
        for slug in ('count-geonor', 'count-geonor-map'):
            html = self.sec.boss_page({'code': 'ru', 'dir': 'ru/'}, slug, self.sec.bosses[slug])['body']
            row = re.search(r'<dt class="k">Фазы</dt><dd class="v">(.*?)</dd>', html).group(1)
            self.assertEqual(re.findall(r'href="#phase-(\d)"><img [^>]*/112/([^"]+)\.webp"[^>]*><span class="bp-name">([^<]+)</span>', row),
                             [('1', slug, 'Граф'), ('2', slug + '-phase-2', 'Граф в облике волка'), ('3', slug + '-phase-3', 'Порочный волк')])
            self.assertEqual(re.findall(r'<h3 class="hc-who" id="phase-(\d)">([^<]+)</h3>', html), [('1', 'Граф'), ('2', 'Граф в облике волка'), ('3', 'Порочный волк')])
            under = re.search(r'id="phase-2">.*?(?=<h3)', html, re.S).group(0)
            self.assertEqual({k.split('-')[0] for k in re.findall(r'id="atk-([^"]+)"', under)}, {'wolf'})
        other = self.sec.boss_page({'code': 'ru', 'dir': 'ru/'}, 'crowbell', self.sec.bosses['crowbell'])['body']
        self.assertNotIn('Фазы', other)

    def test_former_addresses_lead_to_the_phase(self):
        self.assertEqual(self.sec.moved(), {'geonor-the-putrid-wolf': ('count-geonor', 2), 'geonor': ('count-geonor-map', 2)})
        got = self.sec.moved_pages([{'code': 'ru', 'dir': 'ru/', 'tag': 'ru'}], 'https://site/')
        page = got['ru/bosses/geonor/index.html']
        self.assertIn('<meta http-equiv="refresh" content="0; url=../count-geonor-map/#phase-3">', page)
        self.assertIn('<link rel="canonical" href="https://site/ru/bosses/count-geonor-map/">', page)
        self.assertEqual(len(got), 2)

    def test_found_by_the_name_of_another_phase(self):
        """Полоса здоровья второй половины боя говорит «Жеонор, порочный волк»: по этому имени босса находят и список, и «Карты»."""
        b = self.sec.bosses['count-geonor']
        self.assertIn('data-also="Жеонор, порочный волк|Geonor, the Putrid Wolf"', self.sec.boss_card('ru', 'count-geonor', b))
        maps = [self.sec.map_card('ru', r, '../') for r in self.sec.maps['maps'] if any(x.get('slug') == 'count-geonor-map' for x in r['bosses'])]
        self.assertTrue(maps and all('Жеонор, порочный волк' in m for m in maps))
        self.assertEqual(self.sec.other_names('ru', self.sec.bosses['crowbell']), [])


if __name__ == '__main__':
    unittest.main()
