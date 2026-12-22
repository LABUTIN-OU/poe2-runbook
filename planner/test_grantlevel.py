# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Уровень дарованного умения — готовый стат (skill_level, пометка granted): число самой вещи — уровень умения, которое
она дарует.

Правило игры: вещь, чья база дарует умение («Раздирающий посох» — «Разрыв души»), пишет его уровень строкой «Дарует
умение: Разрыв души 12 уровня»; уровень идёт от уровня предмета (таблица игры itemSkillLevel: 66 — 16-й, 80 — 20-й), а
«+# к уровню всех камней умений чар хаоса» прибавляется сверху (это уже стат «Уровень камней»).

Программа: каталог (catalog/extra/stats.json и данные каталога) — стат skill_level с granted, названия на девяти языках
(«Уровень дарованного умения»); itemstats.passport — уровень самой вещи: предел из пометки «(Макс. уровень M)», без неё —
число строки, без строки — по уровню предмета (gamedata.grant_level); slotstats.carriers — стат бывает на слоте, база которого дарует умение ([младший уровень
предмета, уровень умения]); herostats.compare — мера стата — один уровень. Их слова 2026-12-19: «Научить окно
сравнения уровню «Разрыва души» с посоха — да научи»: посох уровня 80 с теми же строками окно называло «одинаковым».
Запуск: python -m unittest planner.test_grantlevel"""
import json
import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import attrneed  # noqa: E402
import gamedata  # noqa: E402
import herostats  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import slotstats  # noqa: E402

ROOT = Path(HERE).parent
REAL = ROOT / 'catalog' / 'data'
LANGS = ('ru', 'en', 'de', 'fr', 'es', 'pt', 'ja', 'ko', 'th')


def staff_text(ilvl, level=None, *lines):
    """Копия «Раздирающего посоха» уровня ilvl: со строкой «Дарует умение» (level) или без неё (None)."""
    out = ['Класс предмета: Посохи', 'Редкость: Редкий', 'Проба', 'Раздирающий посох', '--------', 'Требуется: Уровень 60',
           '--------', 'Уровень предмета: %d' % ilvl, '--------']
    if level is not None:      # число — «N уровня»; строка — хвост строки как есть («9 уровня (Макс. уровень 12)»)
        out += ['Дарует умение: Разрыв души %s' % (level if isinstance(level, str) else '%d уровня' % level), '--------']
    for ln in lines or ('+3 к уровню всех камней умений чар хаоса',):
        out += ['{ Префикс "Проба" (Уровень: 1) }', ln]
    return '\n'.join(out) + '\n'


@unittest.skipUnless((REAL / 'current.txt').is_file(), 'каталог данных игры не собран')
class GrantLevelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(str(REAL))

    def staff(self, ilvl, level=None, *lines):
        return itemcopy.identify(self.cat, itemcopy.parse(staff_text(ilvl, level, *lines)))

    def test_stat_is_in_the_catalogue_with_names(self):
        """Стат в таблице каталога — тот же, что в его источнике (catalog/extra/stats.json); название — на девяти языках."""
        table = self.cat['stats']['stats']
        self.assertEqual(table['skill_level'], {'ids': [], 'granted': True, 'local': []})
        extra = json.loads((ROOT / 'catalog' / 'extra' / 'stats.json').read_text(encoding='utf-8'))
        self.assertEqual(extra['stats']['skill_level'], {'ids': [], 'granted': True})
        self.assertEqual(self.cat['stats']['order'][:4], extra['order'][:4])
        for code in LANGS:
            names = self.cat['lang'][code]['statNames']['skill_level']
            self.assertEqual(len(names), 2, code)
            self.assertTrue(all(isinstance(x, str) and x for x in names), code)
        self.assertEqual(self.cat['lang']['ru']['statNames']['skill_level'], ['Уровень дарованного умения', 'Дарованное умение'])
        self.assertNotIn('skill_level', gamedata.plus_stats(self.cat))

    def test_level_from_the_line_else_from_item_level(self):
        """Строка «Дарует умение … N уровня» — её число; строки нет — по уровню предмета; у вещи без умения — стата нет."""
        cases = [(48, 12, 12), (80, 20, 20), (80, None, 20), (66, None, 16), (33, None, 9)]
        for ilvl, line, want in cases:
            p = itemstats.passport(self.cat, self.staff(ilvl, line))
            self.assertEqual(p['stats'].get('skill_level'), want, (ilvl, line))
        helmet = itemcopy.identify(self.cat, itemcopy.parse('\n'.join([
            'Класс предмета: Шлемы', 'Редкость: Редкий', 'Проба', 'Тиара небес', '--------', 'Энергетический щит: 90', '--------',
            'Уровень предмета: 80', '--------', '{ Префикс "Проба" (Уровень: 1) }', '+50 к максимуму энергетического щита']) + '\n'))
        self.assertNotIn('skill_level', itemstats.passport(self.cat, helmet)['stats'])

    def test_one_rule_for_item_skill_levels(self):
        rules = self.cat['rules']
        self.assertEqual([gamedata.item_skill_level(rules, x) for x in (1, 33, 48, 65, 66, 79, 80, None)],
                         [1, 9, 12, 15, 16, 19, 20, None])
        self.assertEqual([attrneed.item_skill_level(rules, x) for x in (48, 80)], [12, 20])

    def test_slots_whose_bases_grant_a_skill_carry_it(self):
        car = slotstats.carriers(self.cat, [('weapon', None, 'Staff'), ('helmet', None, 'Helmet int_armour')])
        prop = car['skill_level']['weapon']['prop']
        self.assertEqual((prop[0], prop[-1]), ([1, 1], [80, 20]))
        self.assertIn([66, 16], prop)
        self.assertNotIn('helmet', car['skill_level'])

    PLAN = {'slots': [{'id': 'weapon', 'name': 'Оружие', 'gear': 'Staff'}],
            'stats': [{'id': 'skill_level'}, {'id': 'res_fire'}], 'goals': []}

    def cmp(self, item, worn_item):
        key = herostats.hero_keys(self.PLAN)['weapon']
        return herostats.compare(self.cat, self.PLAN, 'weapon', key, item, {key: {'at': 1.0, 'item': worn_item}}, {}, 80)

    def test_compare_counts_every_level(self):
        """Посох тех же строк, но уровня 80 («Разрыв души» 20-го уровня против 12-го) — лучше, решает уровень дарованного
        умения, мера — один уровень; на один уровень ниже — хуже; уровни равны — строки стата нет."""
        worn = self.staff(48, 12)
        res = self.cmp(self.staff(80, 20), worn)
        line = next(ln for ln in res['lines'] if ln['id'] == 'skill_level')
        self.assertEqual((res['verdict'], line['now'], line['new'], line['d'], line.get('decides')), ('better', 12, 20, 8.0, True))
        res = self.cmp(self.staff(78, 19), self.staff(80, 20))
        line = next(ln for ln in res['lines'] if ln['id'] == 'skill_level')
        self.assertEqual((res['verdict'], line['d']), ('worse', -1.0))
        # уровни равны (вещь другая — строка уровня камней, которого в списке этого плана нет): ответа стат не даёт
        res = self.cmp(self.staff(80, 20, '+4 к уровню всех камней умений чар хаоса'), self.staff(80, 20))
        self.assertEqual(res['verdict'], 'same')
        self.assertFalse([ln for ln in res['lines'] if ln['id'] == 'skill_level' and ln.get('d')])

    def test_level_of_the_item_not_of_the_hero(self):
        """Пока герой не дорос, игра пишет «Разрыв души 9 уровня (Макс. уровень 12)»: первое число — текущий уровень
        умения, 12 — уровень самой вещи. Стат — уровень вещи, когда бы её ни скопировали; уровень в grants (его
        показывает «Игра») и признак строки — прежние. Находка сессии «База знаний модификаций крафта» 2026-12-19:
        надетый посох уровня 48 с записью «9 уровня (Макс. уровень 12)» и его близнец уровня 49 с «12 уровня» — окно
        называло близнеца «лучше надетого»."""
        for tail in ('9 уровня (Макс. уровень 12)', '11 уровня (Макс. уровень 12)', '12 уровня'):
            p = itemstats.passport(self.cat, self.staff(48, tail))
            self.assertEqual(p['stats'].get('skill_level'), 12, tail)
        worn = self.staff(48, '9 уровня (Макс. уровень 12)')
        self.assertEqual([g['level'] for g in worn['grants']], [9])
        self.assertEqual([p['grant'] for p in worn['plain'] if p.get('grant')], [{'skill': 'Soulrend', 'off': False}])
        res = self.cmp(self.staff(49, 12), worn)
        self.assertEqual(res['verdict'], 'same')
        self.assertFalse([ln for ln in res['lines'] if ln['id'] == 'skill_level' and ln.get('d')])
        # предел выше — вещь лучше, даже когда сейчас обе держит один уровень героя
        res = self.cmp(self.staff(80, '14 уровня (Макс. уровень 20)'), self.staff(66, '14 уровня (Макс. уровень 16)'))
        line = next(ln for ln in res['lines'] if ln['id'] == 'skill_level')
        self.assertEqual((res['verdict'], line['now'], line['new'], line['d']), ('better', 16, 20, 4.0))

    def test_max_level_word_of_every_client_language(self):
        """Слово пометки — из данных игры языка клиента (names_pack: «Max Level»): на каждом языке «N (Макс. уровень M)»
        даёт M, «M» — M, а level строки — первое число, как прежде. Английский клиент — как пишет игра: «Grants Skill:
        Level 9 Soulrend (Max Level 12)»."""
        langs = ['en'] + sorted(self.cat.get('namePacks') or ())
        self.assertEqual(len(langs), 11)         # десять языков клиента и турецкий (у игры — с 1.0)
        for lang in langs:
            pack = (gamedata.names_pack(self.cat, lang) or {}).get('names') or {}
            label = 'Grants Skill' if lang == 'en' else pack.get('Grants Skill')
            most = 'Max Level' if lang == 'en' else pack.get('Max Level')
            name = 'Soulrend' if lang == 'en' else self.cat['lang'][lang]['gems']['Soulrend']
            self.assertTrue(label and most and name, lang)
            low = {'lang': lang, 'ilvl': 48, 'plain': [{'text': '%s: %s 9 (%s 12)' % (label, name, most)}], 'mods': []}
            top = {'lang': lang, 'ilvl': 48, 'plain': [{'text': '%s: %s 12' % (label, name)}], 'mods': []}
            self.assertEqual([g for _i, g in gamedata.grant_lines(self.cat, low)],
                             [{'skill': 'Soulrend', 'off': False, 'level': 9, 'max': 12}], lang)
            self.assertEqual((gamedata.grant_level(self.cat, low), gamedata.grant_level(self.cat, top)), (12, 12), lang)
        en = {'lang': 'en', 'ilvl': 48, 'plain': [{'text': 'Grants Skill: Level 9 Soulrend (Max Level 12)'}], 'mods': []}
        self.assertEqual(gamedata.grant_level(self.cat, en), 12)


if __name__ == '__main__':
    unittest.main()
