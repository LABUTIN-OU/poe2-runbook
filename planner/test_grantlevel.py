# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Уровень дарованного умения — готовый стат (skill_level, пометка granted): число самой вещи — уровень умения, которое
она дарует.

Правило игры: вещь, чья база дарует умение («Раздирающий посох» — «Разрыв души»), пишет его уровень строкой «Дарует
умение: Разрыв души 12 уровня»; уровень идёт от уровня предмета (таблица itemSkillLevel: 67 — 15-й, 80 — 18-й), а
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
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import attrneed  # noqa: E402
import gamedata  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import server  # noqa: E402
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
        cases = [(48, 12, 12), (80, 20, 20), (80, None, 18), (67, None, 15), (33, None, 9)]
        for ilvl, line, want in cases:
            p = itemstats.passport(self.cat, self.staff(ilvl, line))
            self.assertEqual(p['stats'].get('skill_level'), want, (ilvl, line))
        helmet = itemcopy.identify(self.cat, itemcopy.parse('\n'.join([
            'Класс предмета: Шлемы', 'Редкость: Редкий', 'Проба', 'Тиара небес', '--------', 'Энергетический щит: 90', '--------',
            'Уровень предмета: 80', '--------', '{ Префикс "Проба" (Уровень: 1) }', '+50 к максимуму энергетического щита']) + '\n'))
        self.assertNotIn('skill_level', itemstats.passport(self.cat, helmet)['stats'])

    def test_one_rule_for_item_skill_levels(self):
        rules = self.cat['rules']
        self.assertEqual([gamedata.item_skill_level(rules, x) for x in (1, 33, 48, 79, None)], [1, 9, 12, 18, None])
        self.assertEqual([attrneed.item_skill_level(rules, x) for x in (48, 80)], [12, 18])

    # Уровень предмета -> уровень умения: что написано на копиях автора из игры 1.0.1 (скипетры, пояс, сапоги и нательный доспех, 30.12.2026 — 01.01.2027)
    SEEN = {2: 1, 4: 2, 6: 3, 15: 5, 17: 5, 23: 7, 28: 8, 29: 8, 47: 12, 53: 13, 54: 13, 56: 13, 59: 14, 61: 14, 64: 14, 67: 15, 75: 17, 76: 17, 77: 17, 79: 18, 80: 18}

    def test_a_white_base_gives_what_the_game_writes(self):
        """Уровень умения белой базы — тот, что игра пишет на таком же предмете: с 64-го программа давала на один больше."""
        self.assertEqual({x: gamedata.item_skill_level(self.cat['rules'], x) for x in self.SEEN}, self.SEEN)
        white = {'base_en': 'Rattling Sceptre', 'cls_id': 'Sceptre', 'grants': [{'skill': 'Skeletal Warrior', 'level': None}]}
        self.assertEqual([gamedata.grants_now(self.cat, dict(white, ilvl=x)) for x in (64, 76, 80)], [[('Skeletal Warrior', n)] for n in (14, 17, 18)])

    def test_slots_whose_bases_grant_a_skill_carry_it(self):
        car = slotstats.carriers(self.cat, [('weapon', None, 'Staff'), ('helmet', None, 'Helmet int_armour')])
        prop = car['skill_level']['weapon']['prop']         # чего можно искать: 19-й и 20-й в игре есть, хотя новая база даёт их редко
        self.assertEqual((prop[0], prop[-1]), ([1, 1], [80, 20]))
        self.assertIn([66, 16], prop)
        self.assertNotIn('helmet', car['skill_level'])

    PLAN = {'slots': [{'id': 'weapon', 'name': 'Оружие', 'gear': 'Staff'}],
            'stats': [{'id': 'skill_level'}, {'id': 'res_fire'}], 'goals': []}

    def cmp(self, item, worn_item):
        key = herostats.hero_keys(self.PLAN)['weapon']
        return herostats.compare(self.cat, self.PLAN, 'weapon', key, item, {key: {'at': 1.0, 'item': worn_item}}, {}, 80)

    SHIELD = ('Класс предмета: Ростовые щиты\nРедкость: Редкий\nПроба\nОбшарпанный ростовой щит\n--------\nШанс заблокировать удар: 26%\n'
              'Броня: 33\n--------\nУровень предмета: {0}\n--------\n{1}{{ Префикс "Проба" (Уровень: 1) }}\n+{2} к максимуму здоровья\n')

    def test_a_shield_has_no_level(self):
        """«Дарует умение: Поднять щит» игра пишет без числа: уровня у этого умения нет, каким бы ни был предмет, и щит уровнем
        выше не лучше. Нет его и у белой базы, где строки нет вовсе, и среди статов места, куда надевают один щит."""
        says = 'Дарует умение: Поднять щит\n--------\n'
        shield = lambda ilvl, life=40, line=says: itemcopy.identify(self.cat, itemcopy.parse(self.SHIELD.format(ilvl, line, life)))     # noqa: E731
        for it in (shield(41), shield(80), shield(80, line='')):
            self.assertEqual([g['skill'] for g in gamedata.item_grants(self.cat, it)], ['Raise Shield'])
            self.assertNotIn('skill_level', itemstats.passport(self.cat, it)['stats'])
            self.assertEqual(gamedata.grants_now(self.cat, it), [])
        plan = dict(self.PLAN, slots=[{'id': 'weapon', 'name': 'Оружие', 'gear': 'TowerShield'}])
        key = herostats.hero_keys(plan)['weapon']
        res = herostats.compare(self.cat, plan, 'weapon', key, shield(80, 41), {key: {'at': 1.0, 'item': shield(41)}}, {}, 80)
        self.assertEqual((res['verdict'], res['lines']), ('same', []))
        for spec, some in (('TowerShield', False), ('Buckler', False), ('Sceptre', True), ('Wand', True)):
            self.assertEqual('offhand' in slotstats.carriers(self.cat, [('offhand', None, spec)])['skill_level'], some, spec)

    def test_a_level_weighs_as_a_line_of_levels(self):
        """Уровень дарованного умения стоит столько же, сколько уровень от строки «+# к уровню всех умений приспешников» на таком же
        скипетре: пять уровней — не пять лучших аффиксов. Где таких строк не бывает (обувь), мера — самая крупная в игре."""
        cat, sceptre = self.cat, {'base_en': 'Rattling Sceptre', 'cls_id': 'Sceptre'}
        where = slotstats.carriers(cat, [('weapon', None, 'Sceptre')])
        for ilvl in (20, 45, 60, 82):
            want = herostats.unit_of(where, 'minion_level', 'weapon', ilvl)
            self.assertEqual((herostats.skill_unit(cat, [sceptre], ilvl), herostats.own_unit(cat, 'skill_level', [None, sceptre], ilvl)), (want, want), ilvl)
        self.assertEqual([herostats.skill_unit(cat, [{'base_en': 'Rattling Sceptre'}], x) for x in (20, 82)], [1, 4])
        self.assertEqual(herostats.skill_unit(cat, [{'base_en': 'Golden Caligae', 'cls_id': 'Boots'}], 82), herostats.skill_unit(cat, [], 82))
        self.assertGreater(herostats.skill_unit(cat, [], 82), 4)

    def test_compare_counts_every_level(self):
        """Посох тех же строк, но уровня 80 («Разрыв души» 20-го уровня против 12-го) — лучше, решает уровень дарованного
        умения; на один уровень ниже — хуже; уровни равны — строки стата нет. Мера — лучшая строка «+# к уровню умений» на посохе."""
        unit = herostats.skill_unit(self.cat, [self.staff(80, 20)], 80)
        worn = self.staff(48, 12)
        res = self.cmp(self.staff(80, 20), worn)
        line = next(ln for ln in res['lines'] if ln['id'] == 'skill_level')
        self.assertEqual((res['verdict'], line['now'], line['new'], line['d'], line.get('decides')), ('better', 12, 20, round(8 / unit, 2), True))
        res = self.cmp(self.staff(78, 19), self.staff(80, 20))
        line = next(ln for ln in res['lines'] if ln['id'] == 'skill_level')
        self.assertEqual((res['verdict'], line['d']), ('worse', round(-1 / unit, 2)))
        self.assertGreaterEqual(1 / unit, herostats.TIE)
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
        self.assertEqual((res['verdict'], line['now'], line['new']), ('better', 16, 20))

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

    def test_the_line_is_read_once(self):
        """«Крафт» читает один и тот же щит сотни раз: строку «Дарует умение» программа разбирает раз, имена камней собирает раз.
        Прочитанное не портит тот, кто его взял; у каталога с другими камнями — свои имена, а не прежние."""
        cat = {k: v for k, v in self.cat.items() if k != '_facts'}
        item, white = self.staff(48, '9 уровня (Макс. уровень 12)'), dict(self.staff(48), plain=[], mods=[])
        first, given = gamedata.grant_lines(cat, item), gamedata.item_grants(cat, white)
        self.assertEqual(([g for _i, g in first], [g['skill'] for g in given]),
                         ([{'skill': 'Soulrend', 'off': False, 'level': 9, 'max': 12}], ['Soulrend']))
        first[0][1]['skill'] = 'Проба'
        with mock.patch.object(gamedata.re, 'search', side_effect=AssertionError('строку разбирают снова')):
            again = gamedata.grant_lines(cat, item)
        self.assertEqual((again[0][1]['skill'], again[0][1]['max']), ('Soulrend', 12))
        self.assertEqual(gamedata.item_grants(cat, white), given)
        cat['gems'] = {k: dict(g, name='Other') if g.get('name') == 'Soulrend' else g for k, g in cat['gems'].items()}
        self.assertEqual([g['skill'] for g in gamedata.item_grants(cat, white)], ['Other'])
        self.assertNotIn('Soulrend', [g['skill'] for _i, g in gamedata.grant_lines(cat, item)])


@unittest.skipUnless((REAL / 'current.txt').is_file(), 'каталог данных игры не собран')
class WindowTest(unittest.TestCase):
    """«Не в счёт» окна F2: которое умение дарует предмет, говорит строка самого предмета. «Уровень дарованного умения −13» о поясе со
    «Слепящим светом» не говорило ничего (письмо «Публикации», 30.12)."""
    LIGHT = 'Дарует умение: Слепящий свет 13 уровня'

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / 'Client.txt').write_text('2026/11/11 20:00:00 1 a [DEBUG Client 1] Generating level 1 area "G1_1" with seed 1\n', encoding='utf-8')
        (root / 'plan.json').write_text(json.dumps({
            'title': 'проба', 'steps': [{'id': 'a', 'zone': 'G1_1', 'name': 'Берег', 'act': 1}], 'goals': [],
            'slots': [{'id': 'belt', 'name': 'Пояс', 'wear': [{'classes': ['Belt']}]}]}, ensure_ascii=False), encoding='utf-8')
        cls.app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs', catalog_dir=REAL)
        with cls.app.cond:
            cls.app.load_plan()
            cls.app.poll_log(initial=True)
            cls.app.attach_run()

    def thing(self, cls, base, *lines):
        text = ['Класс предмета: ' + cls, 'Редкость: Редкий', 'Проба', base, '--------', 'Уровень предмета: 60', '--------', *lines]
        return itemcopy.identify(self.app.catalog, itemcopy.parse('\n'.join(text) + '\n'))

    def said(self, new, *worn, lang='ru', dealt=()):
        """Строки под окном: [(текст, разница уровней)]; dealt — статы, что уже в выживаемости героя."""
        offs = i18n.render(self.app._offs(new, {'dealt': {'stats': dealt, 'lines': ()}}, list(worn), lang)[0], lang, self.app.names(lang), plain=True)
        return [(o['text'], o['diff']) if o['kind'] == 'stat' else o['text'] for o in offs]

    def test_the_line_names_the_skill(self):
        """Умение даёт один предмет — его строкой: «уйдёт», когда он надет, «не в счёт» — когда он новый. У каждого своё — обеими,
        и тогда, когда уровни равны. То же умение — своим названием и обоими уровнями (картинка окна, принятая автором 2026-12-30)."""
        bare, belt = (self.thing('Пояса', 'Ремень из пластин', *lines) for lines in ((), (self.LIGHT,)))
        fire, chaos = (self.thing('Обувь', 'Железные поножи', 'Дарует умение: Спасение от %s 15 уровня' % x) for x in ('огня', 'хаоса'))
        four, nine = (self.thing('Скипетры', 'Скипетр стоика', 'Дарует умение: Дисциплина %d уровня' % n) for n in (4, 9))
        self.assertEqual((self.said(bare, belt), self.said(belt, bare), self.said(belt)),
                         (['уйдёт: ' + self.LIGHT], ['не в счёт: ' + self.LIGHT], ['не в счёт: ' + self.LIGHT]))
        self.assertEqual(self.said(fire, chaos), ['не в счёт: Дарует умение: Спасение от огня 15 уровня', 'уйдёт: Дарует умение: Спасение от хаоса 15 уровня'])
        self.assertEqual(self.said(bare, belt, nine), ['уйдёт: ' + self.LIGHT, 'уйдёт: Дарует умение: Дисциплина 9 уровня'])
        self.assertEqual((self.said(four, nine), self.said(nine, nine)), (['не в счёт: Дисциплина (Discipline) 9 → 4 уровня'], []))

    def test_an_aura_the_hero_already_has(self):
        """Сопротивление и энергощит от ауры предмета — в числах героя: «не в счёт» её не зовут, и разница её уровней — там же. Прочие умения того
        же предмета и аура, чьего числа в строках о герое нет, — как прежде."""
        four, nine = (self.thing('Скипетры', 'Скипетр стоика', 'Дарует умение: Дисциплина %d уровня' % n) for n in (4, 9))
        bare, fire, chaos = (self.thing('Обувь', 'Железные поножи', *('Дарует умение: Спасение от %s 15 уровня' % x for x in xs)) for xs in ((), ('огня',), ('хаоса',)))
        inside = ('es', 'res_chaos', 'res_cold', 'res_lightning')
        self.assertEqual([self.said(*x, dealt=inside) for x in ((bare, chaos), (chaos, bare), (chaos,), (four, nine), (four,))], [[]] * 5)
        self.assertEqual(self.said(fire, chaos, dealt=inside), ['не в счёт: Дарует умение: Спасение от огня 15 уровня'])
        self.assertEqual(self.said(bare, self.thing('Пояса', 'Ремень из пластин', self.LIGHT), nine, dealt=inside), ['уйдёт: ' + self.LIGHT])

    def test_what_has_a_line_of_its_own(self):
        """«Поднять щит» уровня не имеет, о нём окно молчит. «Дарует умение: Разложение» — свойство обуви: его строка одна. На предмете
        строки нет — умение его базы."""
        nine, bones = self.thing('Скипетры', 'Скипетр стоика', 'Дарует умение: Дисциплина 9 уровня'), self.thing('Скипетры', 'Гремящий скипетр')
        shield = self.thing('Щиты', 'Расписной ростовой щит', 'Дарует умение: Поднять щит')
        rot = self.thing('Обувь', 'Железные поножи', '{ Суффикс "Проба" (Уровень: 1) }', 'Дарует умение: Разложение')
        self.assertEqual([x for x in self.said(shield, nine) if isinstance(x, str)], ['уйдёт: Дарует умение: Дисциплина 9 уровня'])
        self.assertEqual((self.said(rot), self.said(self.thing('Обувь', 'Железные поножи'), rot)),
                         (['не в счёт: Дарует умение: Разложение'], ['уйдёт: Дарует умение: Разложение']))
        self.assertEqual(self.said(bones), ['не в счёт: Дарует умение: Приспешник скелет-воин (Skeletal Warrior)'])

    def test_a_page_of_another_language(self):
        """Страница не на языке копии: та же строка словами игры на языке страницы, уровень и предел не теряются. Запись без языка — русская."""
        bare, belt = (self.thing('Пояса', 'Ремень из пластин', *lines) for lines in ((), (self.LIGHT,)))
        old = {k: v for k, v in belt.items() if k != 'lang'}
        for lang, words in (('en', 'comes off: Grants Skill: Blazing Glare 13'), ('de', 'fällt weg: Gewährt Fertigkeit: Feuerschein 13')):
            self.assertEqual((self.said(bare, belt, lang=lang), self.said(bare, old, lang=lang)), ([words], [words]))
        text = ('Item Class: Wands\nRarity: Magic\nWithered Wand of Warmth\n--------\nItem Level: 9\n--------\n'
                'Grants Skill: Level 2 Chaos Bolt (Max Level 3)\n')
        wand = itemcopy.identify(self.app.catalog, itemcopy.parse(text))
        self.assertEqual((wand['lang'], self.said(wand), self.said(wand, lang='en')),
                         ('en', ['не в счёт: Дарует умение: Снаряд хаоса 2 (Макс. уровень 3)'], ['not counted: Grants Skill: Level 2 Chaos Bolt (Max Level 3)']))


if __name__ == '__main__':
    unittest.main()
