# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Ответ F2 на ресурс (invest.py): что за ресурс в руках, мера прибавки, куда его вложить — предметам и умениям, — слова окна и
путь копии через программу. Числа проверок сосчитаны вручную: белый урон базы, строка сущности, рост монстров по таблице игры.

Запуск: python -X utf8 -m unittest planner.test_invest"""
import copy
import functools
import json
import math
import os
import sys
import time
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import attrneed  # noqa: E402
import basepick  # noqa: E402
import bossdanger  # noqa: E402
import craftdesk  # noqa: E402
import craftplan  # noqa: E402
import gamedata  # noqa: E402
import heroinput  # noqa: E402
import i18n  # noqa: E402
import invest  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import limits  # noqa: E402
import pinned  # noqa: E402
import test_craftdesk as tc  # noqa: E402
import toughness  # noqa: E402

# Герой 31-го уровня в зоне 33-го
LOG = '\n'.join(['2026/12/20 20:07:03 1 a [DEBUG Client 1] Generating level 1 area "G1_1" with seed 1',
                 '2026/12/20 20:07:03 1 a [INFO Client 1] [SCENE] Set Source [Берег реки]',
                 '2026/12/20 20:10:55 1 a [DEBUG Client 1] Generating level 2 area "G1_2" with seed 5',
                 '2026/12/20 20:10:56 1 a [INFO Client 1] [SCENE] Set Source [Клирфелл]',
                 '2026/12/20 21:00:00 1 a [INFO Client 1] : Проба (Тень) достигает 31 уровня',
                 '2026/12/20 21:10:55 1 a [DEBUG Client 1] Generating level 33 area "G3_1" with seed 5',
                 '2026/12/20 21:10:56 1 a [INFO Client 1] [SCENE] Set Source [Песчаная топь]']) + '\n'
SLOTS = [{'id': 'weapon', 'name': 'Оружие', 'classes': ['Dagger'], 'gear': 'Dagger'},
         {'id': 'helmet', 'name': 'Шлем', 'classes': ['Helmet'], 'gear': 'Helmet dex_int_armour'},
         {'id': 'ring', 'name': 'Кольцо', 'classes': ['Ring'], 'gear': 'Ring'}]
STAGES = [{'id': 'maps', 'name': 'Карты', 'kind': 'dex_int_armour',
           'stats': ['life', 'res_fire', 'res_cold', 'res_lightning', 'res_chaos']}]
GOALS = [{'id': 'skill-viper', 'kind': 'skill', 'group': 'Навыки', 'title': 'Удар гадюки (Viper Strike)', 'gemFrom': 1},
         {'id': 'skill-shroud', 'kind': 'skill', 'group': 'Навыки', 'title': 'Покров (Shroud)', 'gemFrom': 1},
         {'id': 'skill-jagged', 'kind': 'skill', 'group': 'Навыки', 'title': 'Зазубренная кромка (Jagged Edge)', 'gemFrom': 4}]
VERDICTS = {'put', 'hold', 'needless', 'uncounted'}


def stack(cls, name):
    """Копия ресурса, как её пишет русский клиент: класс, редкость, название, стопка."""
    return '\r\n'.join(['Класс предмета: %s' % cls, 'Редкость: Валюта', name, '--------', 'Размер стопки: 3/20', '--------', 'Проба']) + '\r\n'


def resource(cat, en, level=None):
    """Ресурс, каким его отдаёт invest.read, по английскому названию."""
    kind, arg = invest.kind_of(cat, en)
    for word, what in (('Skill', 'skill'), ('Spirit', 'spirit'), ('Support', 'support')):
        if en.startswith('Uncut %s Gem' % word):
            kind, arg = 'uncut', what
    return {'en': en, 'name': en, 'kind': kind, 'arg': arg, 'level': level, 'cls': '', 'at': 1.0}


class NumbersTest(unittest.TestCase):
    """Числа окна: целые проценты, как их видит игрок."""

    def test_whole_and_span(self):
        self.assertEqual([invest.whole(x) for x in (2.5, 3.5, 7.49, -2.5, -0.4, 0)], [3, 4, 7, -3, 0, 0])
        self.assertEqual([invest.span(*x) for x in ((15.2, 22.7), (6, 6.3), (22.7, 15.2), (-3, -3), (0.2, 0.2), (-0.4, 0.4), (0, 4))],
                         ['+15–23%', '+6%', '+15–23%', '−3%', '0%', '0%', '+0–4%'])
        self.assertEqual(invest.span(30, 39, ''), '+30–39')

    def test_the_best_of_several_draws(self):
        """Лучшая из двух попыток, исходы +0 и +10 поровну: +10 выпадет хоть раз с шансом 3/4 — в среднем 7,5. Из одной — 5."""
        outs = [(1, 0.0, 0.0), (1, 2.0, 10.0)]
        self.assertAlmostEqual(invest.best_of(outs, 1), 5.0)
        self.assertAlmostEqual(invest.best_of(outs, 2), 7.5)
        # доли разные: +10 — у трёх четвертей исходов, из двух попыток мимо — 1/16
        self.assertAlmostEqual(invest.best_of([(1, 0.0, 0.0), (3, 2.0, 10.0)], 2), 10 * 15 / 16.0)

    def test_name_in_two_lines(self):
        self.assertEqual(tuple(map(str, invest.split_name('Удар гадюки (Viper Strike)'))), ('Удар гадюки', 'Viper Strike'))
        self.assertEqual(tuple(map(str, invest.split_name('Viper Strike'))), ('Viper Strike', ''))


class ReadTest(unittest.TestCase):
    """Что за ресурс в копии — по данным игры, на языке клиента."""

    def setUp(self):
        self.cat = tc.current() if pinned.new_world() else None
        if self.cat is None:
            self.skipTest(pinned.NEW_WORLD)

    def read(self, text):
        item = itemcopy.identify(self.cat, itemcopy.parse(text))
        return invest.read(self.cat, item)

    def test_kinds_of_the_russian_client(self):
        got = {name: self.read(stack(cls, name)) for cls, name in (
            ('Валюта', 'Малая сущность разрушения'), ('Валюта', 'Сфера царей'), ('Валюта', 'Сфера астромантии'), ('Валюта', 'Сфера алхимии'),
            ('Валюта', 'Малая сфера златокузнеца'), ('Валюта', 'Обглоданная ключица'), ('Валюта', 'Точильный камень'), ('Усилители', 'Руна шторма'),
            ('Валюта', 'Божественная сфера'), ('Неогранённые камни духа', 'Неогранённый камень духа (уровень 8)'),
            ('Неогранённые камни поддержки', 'Неогранённый камень поддержки (уровень 3)'))}
        self.assertEqual({k: (r['kind'], r['en'], r['level']) for k, r in got.items()}, {
            'Малая сущность разрушения': ('essence', 'Lesser Essence of Abrasion', None), 'Сфера царей': ('regal', 'Regal Orb', None),
            'Сфера астромантии': ('socket', "Artificer's Orb", None), 'Сфера алхимии': ('alchemy', 'Orb of Alchemy', None),
            'Малая сфера златокузнеца': ('links', "Lesser Jeweller's Orb", None), 'Обглоданная ключица': ('bone', 'Gnawed Collarbone', None),
            'Точильный камень': ('quality', "Blacksmith's Whetstone", None), 'Руна шторма': ('rune', 'Storm Rune', None),
            'Божественная сфера': ('other', 'Divine Orb', None),
            'Неогранённый камень духа (уровень 8)': ('uncut', 'Uncut Spirit Gem (Level 8)', 8),
            'Неогранённый камень поддержки (уровень 3)': ('uncut', 'Uncut Support Gem (Level 3)', 3)})
        self.assertEqual((got['Неогранённый камень духа (уровень 8)']['arg'], got['Малая сфера златокузнеца']['arg']), ('spirit', 3))

    def test_an_item_is_not_a_resource(self):
        self.assertIsNone(self.read(tc.item_text('Кинжалы', 'Обычный', 'Простой кинжал')))
        self.assertIsNone(invest.read(self.cat, None))
        self.assertIsNone(invest.read(None, {'cls_id': 'StackableCurrency'}))

    def test_every_client_language(self):
        """Один и тот же ресурс узнаётся на каждом языке, для которого у каталога есть названия."""
        seen = 0
        for lang in self.cat['lang']:
            names = (gamedata.names_pack(self.cat, lang) or {}).get('names') or {}
            for en, kind in (('Regal Orb', 'regal'), ('Storm Rune', 'rune'), ('Lesser Essence of Abrasion', 'essence')):
                local = en if lang == 'en' else names.get(en)
                if local:
                    got = invest.read(self.cat, {'cls_id': 'StackableCurrency', 'name': local, 'lang': lang})
                    self.assertEqual((got['en'], got['kind']), (en, kind), lang)
                    seen += 1
        self.assertGreater(seen, 20)

    def test_a_name_left_in_english(self):
        """Название, которое клиент оставил английским, значит само себя — и когда его не перевёл ни один клиент. Двумя английскими
        именами названо то, чего программа не считает, — берётся первое. Пробел в названии бывает двойным и неразрывным."""
        packs = {'ru': {'names': {'Divine Orb': 'Божественная сфера'}}, 'th': {'names': {'Storm Rune': 'Zz', 'Corrupt': 'Vv', 'Ruin': 'Vv'}}}
        with mock.patch.object(gamedata, 'names_pack', lambda cat, lang: packs.get(lang)):
            cat = {k: v for k, v in self.cat.items() if k != '_names_back'}
            for name, want in (('Regal Orb', ('Regal Orb', 'regal')), ('Regal\u00a0 Orb', ('Regal Orb', 'regal')), ('Divine Orb', ('Divine Orb', 'other')),
                               ('Zz', ('Storm Rune', 'rune')), ('Storm Rune', (None, 'other')), ('Qq', (None, 'other')), ('Vv', ('Corrupt', 'other'))):
                got = invest.read(cat, {'cls_id': 'StackableCurrency', 'name': name, 'lang': 'th'})
                self.assertEqual((got['en'], got['kind']), want, name)

    def test_level_in_the_title(self):
        """Уровень неогранённого камня в шапке — раз и сразу за словом, где бы клиент его ни писал: «미가공 스킬 젬 (9레벨)»."""
        for lang in self.cat['lang']:
            title = str(invest.title_of(craftplan.Game(self.cat, lang), resource(self.cat, 'Uncut Skill Gem (Level 9)', 9)))
            self.assertRegex(title, r'^Uncut Skill Gem \(Level 9\)$' if lang == 'en' else r'^[^\d()（）]+ 9 \(Uncut Skill Gem\)$', lang)

    def test_the_picture_of_every_resource(self):
        """У каждого ресурса, чьё действие программа знает, и у неогранённых камней рисунок лежит в папке программы."""
        icons = {p.stem for p in (Path(HERE) / 'static' / 'icons').glob('*.webp')}
        if not icons:
            self.skipTest('нет рисунков ресурсов (planner/static/icons/*.webp): в выгрузке для открытого репозитория рисунков нет')
        have = set(self.cat['craft']['icons'])
        names = [n for n in invest._known(self.cat)] + ['Divine Orb', 'Vaal Orb', 'Orb of Chance'] + [
            'Uncut %s Gem (Level %d)' % (w, n) for w, top in (('Skill', 20), ('Support', 5)) for n in range(1, top + 1)]
        lost = [n for n in names if invest.icon_of(self.cat, icons, resource(self.cat, n)) is None]
        self.assertEqual([n for n in lost if n in have], [])
        self.assertLess(len(lost), 0.05 * len(names), lost)


class BlowsTest(unittest.TestCase):
    def test_a_hit_is_measured_by_its_worst_piece(self):
        """Удар из нескольких кусков: сопротивление ослабит его не больше, чем кусок, который герою хуже. «Лунный луч» Жеонора
        на T1 — 1 313 холодом или 657 холодом и 561 физическим: до 75% сопротивления холоду он слабеет на 45%, а не на 75%. И
        удар, что при пределе сопротивлений всё равно убивает вторым куском, защиту не меряет."""
        data = bossdanger.load(gamedata.load(Path(HERE).parent / 'catalog' / 'data'))
        boss = data and data.bosses.get('count-geonor-map')
        beam = [a for a in boss['attacks'] if a['key'] == 'moonbeam' and len(a['lv']['65']) > 3] if boss else []
        if not beam:
            self.skipTest('в текущем каталоге у ударов один кусок')
        one = copy.copy(data)
        one.bosses, one.memo = {'count-geonor-map': dict(boss, attacks=beam)}, {}

        def hero(life):
            tot = {'life': life, 'es': 0, 'armour': 0, 'res_fire': 0, 'res_cold': 0, 'res_lightning': 0, 'res_chaos': 0}
            h = types.SimpleNamespace(bosses=one, now=tot, caps={'res_' + e: 75 for e in bossdanger.ELEMS}, ci=False,
                                      ahead=[('count-geonor-map', 65, 'Жеонор')])
            h.strikes = invest.Hero._strikes(h)
            return h
        h = hero(2000)                                                    # 1 313 × 1,3 крита × 25% — 427; второй кусок — 943
        self.assertEqual([len(pieces) for pieces in h.strikes['count-geonor-map']], [2])
        was, now = (invest.Hero.blows(h, dict(h.now, res_cold=cold))['count-geonor-map'] for cold in (0, 75))
        self.assertAlmostEqual(was, 100 * 1313 * 1.3 / 2000, delta=0.1)
        self.assertAlmostEqual(now, 100 * (561 + 657 / 4) * 1.3 / 2000, delta=0.1)
        self.assertEqual(hero(900).strikes, {})                           # второй кусок снимает всё и при 75%


class HeroCase(tc.NewDeskCase):
    """Герой с одним кинжалом и одним умением — «Ударом гадюки»: весь его урон — урон этого оружия, и прибавку видно вручную."""
    slots, stages, goals, log_text = SLOTS, STAGES, GOALS, LOG
    orb = True
    DAGGER = ['Физический урон: 6-14', 'Шанс критического удара: 15,00%', 'Атак в секунду: 1,90']

    def setUp(self):
        # счёт урона у учебного героя один, прежний: видит он его — посчитан и для окна
        self.enterContext(mock.patch.object(invest.Hero, 'priced', property(lambda h: h.hurts)))
        self.bare = True        # вещи учебного героя «Крафта» (скипетр, тиара, доспех) здесь не надевают
        super().setUp()
        self.bare = False
        self.assertTrue(self.app.mark('skill-viper', 2))

    def wear(self, text, slot=None):
        if not self.bare:
            super().wear(text, slot)

    def dagger(self, *mods, rarity='Волшебный', props=None):
        return tc.item_text('Кинжалы', rarity, 'Проба' if rarity == 'Редкий' else 'Простой кинжал', 'Простой кинжал' if rarity == 'Редкий' else None,
                            props=props or self.DAGGER, ilvl=33, mods=[tc.mod_text(self.cat, m) for m in mods])

    def desk(self, lang='ru'):
        """Desk с тем же счётом духа, что даёт ему программа."""
        d = super().desk(lang)
        d.spirit = self.app._desk_kw[lang]['spirit']
        return d

    def hero(self, ahead=()):
        view = self.app.view()
        return invest.Hero(self.desk(), self.app._dmg[1]['hin'], ahead), view

    def ask(self, en, level=None, ahead=(), lang='ru'):
        """Ответ окна словами на языке страницы."""
        h, view = self.hero(ahead)
        got = invest.answer(self.desk(lang) if lang != 'ru' else h.d, resource(self.cat, en, level), view, h.hin, ahead)
        return i18n.render(got, lang, self.app.names(lang), plain=True)

    def page(self):
        return self.cat['craft']['pages']['Daggers']


class ImprovedTest(HeroCase):
    """Надетое улучшили и скопировали снова: время записи прежнее (камни поддержки в его умении стоят), а урон героя — уже с новым предметом."""

    def ring(self, *more, name='Хватка'):
        return tc.item_text('Кольца', 'Редкий', name, 'Рубиновое кольцо', ilvl=72, mods=[tc.mod_text(self.cat, m) for m in ('ColdResist3', *more)],
                            extra=[['{ Собственное свойство — Огонь }', '+25(20-30)% к сопротивлению огню (implicit)']])

    def put(self, slot, text):
        """Предмет надет: (время записи, вход счёта урона, урон героя)."""
        self.wear(text, slot)
        self.app.view()
        prep = self.app._dmg[1]
        return next(e['at'] for k, e in self.app.run.worn.items() if k.startswith(slot)), prep, invest.Hero(self.desk(), prep['hin'], ()).damage0

    def test_the_damage_of_the_improved_item(self):
        """Две сферы подряд и точильный камень: каждый раз урон тот же, что посчитан заново, и признак новый — время боя, что помнится по
        нему, прежнему предмету не отдаётся."""
        dagger = lambda *props: self.dagger('LocalIncreasedPhysicalDamagePercent2', rarity='Редкий', props=[*props, *self.DAGGER[1:]])     # noqa: E731
        self.wear(dagger('Физический урон: 6-14'))
        for slot, texts in (('ring', [self.ring(), self.ring('AddedPhysicalDamage3'), self.ring('AddedPhysicalDamage3', 'IncreasedAccuracy5')]),
                            ('weapon', [dagger('Физический урон: 6-14'), dagger('Качество: +20% (augmented)', 'Физический урон: 8-17 (augmented)')])):
            got = [self.put(slot, text) for text in texts]
            self.assertEqual({at for at, _prep, _dmg in got}, {got[0][0]}, slot)
            self.assertEqual(len({prep['hk'] for _at, prep, _dmg in got}), len(texts), slot)
            self.assertGreater(got[1][2], got[0][2], slot)
            last, self.app._dmg = got[-1][1], (None, None)
            self.app.view()
            self.assertEqual((last['hk'], last['hin']), (self.app._dmg[1]['hk'], self.app._dmg[1]['hin']), slot)
        self.assertIn('attack_minimum_added_physical_damage', got[-1][1]['hin']['gear'])       # и кольцо никуда не делось

    def test_the_same_item_is_not_counted_anew(self):
        """Та же копия ещё раз — тот же предмет: вход урона прежний, счёта нет."""
        _at, was, _dmg = self.put('ring', self.ring('AddedPhysicalDamage3'))
        _at, now, _dmg = self.put('ring', self.ring('AddedPhysicalDamage3'))
        self.assertIs(now, was)


class WorthTest(HeroCase):
    """Мера статов рядом с уроном оружия — их прибавка к урону героя (Damage.worth): её же берёт сравнение предметов."""
    LEVEL, ACC, CRIT = 'melee_skill_gem_level', 'local_accuracy_rating', 'local_critical_strike_multiplier'
    stages = [dict(STAGES[0], stats={'order': [], 'sum': [{'id': LEVEL}, {'id': 'local_physical_damage'}, {'id': CRIT}], 'tie': [{'id': ACC}]})]
    WORN = ['Физический урон: 12-27 (augmented)', 'Шанс критического удара: 15,00%', 'Атак в секунду: 1,90']

    def test_what_a_unit_of_each_gives(self):
        """Весь урон героя — «Удар гадюки» одним кинжалом: на 1% больше урона кинжала — на 1% больше урона героя; уровень умения —
        рост его множителя; 10% к прибавке крита при шансе 15% — 1,5 к 115; о меткости счёт не судит."""
        self.wear(self.dagger('LocalIncreasedPhysicalDamagePercent5', props=self.WORN))
        h, _v = self.hero()
        arm = next(s for s, st in h.table.items() if st.get('weapon'))
        got = h.worth('weapon', [arm, self.LEVEL, self.CRIT, self.ACC])
        self.assertEqual(sorted(got), sorted([arm, self.LEVEL, self.CRIT]))
        self.assertAlmostEqual(got[arm] * 37.05, 1.0, places=2)
        self.assertAlmostEqual(got[self.CRIT], 0.15 / 100 / 1.15, places=5)
        mult = lambda n: 1 + invest.herodamage.level_row(                      # noqa: E731
            h.data['skills']['ViperStrikePlayer']['sets'][0]['lv'], n)['mult'] / 10000.0
        level = h.hin['skills'][0]['level']
        self.assertAlmostEqual(got[self.LEVEL], mult(level + 1) / mult(level) - 1, places=5)
        self.assertEqual(h.worth('ring', [arm, self.LEVEL]).get(arm), None)       # на кольце урона оружия нет

    def test_the_window_uses_it(self):
        """Программа ставит меру в модель героя сама: кинжал с +1 к уровню умений, но на треть слабее, — не «лучше»."""
        self.wear(self.dagger('LocalIncreasedPhysicalDamagePercent5', props=self.WORN))
        app = self.app
        new = self.dagger('GlobalMeleeSkillGemLevelWeapon2', props=['Физический урон: 8-17', self.WORN[1], self.WORN[2]])
        with app.cond:
            app.view_json('ru')
            self.assertTrue(app.take_copy(new, ts=300.0))
            row = json.loads(app.view_json('ru'))['copy']['rows'][0]
            worth = app._desk_args['ru'][4]['worth']['weapon']
            self.assertIn('weapon', {k for st in app._desk_args['ru'][0]['stats']['stats'].values() for k in st})
            with mock.patch.object(app, '_damage_prep', return_value=None):
                app.state_version += 1
                app.view('ru')
                self.assertEqual(app._desk_args['ru'][4]['worth'], {})          # урона героя программа не знает — мера прежняя
        self.assertEqual(row['verdict'], 'worse')
        self.assertTrue(0.03 < worth[self.LEVEL] < 0.12)


class DecidedTest(HeroCase):
    """«Решает …» в причине ответа: у свойства игры — её строкой со значением на месте числа, а не «# к уровню …: 0 → 1»."""
    stages = WorthTest.stages

    def test_the_value_stands_in_the_line(self):
        """Строка решает сама, когда урон с такими вещами программа не посчитала; посчитала — решает итог героя."""
        self.enterContext(mock.patch.object(self.app, '_damage_prep', return_value=None))
        self.wear(self.dagger('LocalIncreasedPhysicalDamagePercent5', props=WorthTest.WORN))
        new = self.dagger('GlobalMeleeSkillGemLevelWeapon4', props=['Физический урон: 11-25 (augmented)'] + WorthTest.WORN[1:])
        said = {}
        with self.app.cond:
            self.app.view_json('ru')
            self.assertTrue(self.app.take_copy(new, ts=300.0))
            for lang in ('ru', 'en'):
                said[lang] = json.loads(self.app.view_json(lang))['copy']['answer']
        self.assertEqual((said['ru']['kind'], said['ru']['by']), ('wear', 'решает 0 → 3 к уровню всех камней умений ближнего боя'))
        self.assertEqual(said['en']['by'], 'decided by 0 → 3 to Level of all Melee Skills')


class ZonesTest(HeroCase):
    """Мера прибавки: одна зона — рост монстров следующего уровня зоны."""

    def test_one_zone_is_the_growth_of_monsters(self):
        self.wear(self.dagger())
        h, _v = self.hero()
        table = h.data['levels']
        self.assertEqual(h.zone, 33)
        life, blow = table['life'][33] / table['life'][32], table['damage'][33] / table['damage'][32]
        self.assertAlmostEqual(h.zones(life, 1.0), 1.0)
        self.assertAlmostEqual(h.zones(1.0, blow), 1.0)
        self.assertAlmostEqual(h.zones(life ** 2, 1 / blow), 1.0)       # урон на две зоны, защита — минус зона
        self.assertAlmostEqual(h.zones(1.0, 1.0, 0.5), 1.0)             # половина лучшего свойства — зона
        self.assertEqual(invest.whole(100 * (life - 1)), 8)

    def test_the_verdict_agrees_with_the_numbers_on_screen(self):
        """«Урон +8%» против «монстры крепче на 8%» — не «мало»: сравниваются те целые, что видит игрок. +7% — мало. Потеря
        защиты в счёт идёт, а шансу 20% при средней прибавке ниже нуля верить нельзя."""
        self.wear(self.dagger())
        h, _v = self.hero()
        inv = invest.Invest(h, resource(self.cat, 'Regal Orb'))

        def sure(damage, defence=1.0):
            return inv.passes({'sure': True, 'mid': {'damage': damage, 'defence': defence, 'other': 0.0, 'broke': {}}, 'z': h.zones(damage, defence)})
        self.assertLess(h.zones(1.076, 1.0), 1.0)
        self.assertEqual((sure(1.076), sure(1.074), sure(1.076, 0.9)), (True, False, False))
        luck = lambda p, mean: inv.passes({'sure': False, 'p': p, 'mean': mean})     # noqa: E731
        self.assertEqual((luck(0.196, 0.02), luck(0.194, 0.02), luck(0.5, -0.02), luck(0.5, 0.001)), (True, False, False, False))


class DefenceTest(HeroCase):
    """Защита меряется той же живучестью, что у сравнения предметов (toughness): уклонение спасает от любого удара обычного монстра."""

    def setUp(self):
        super().setUp()
        self.wear(self.dagger())
        self.wear(tc.item_text('Шлемы', 'Волшебный', 'Маска с вуалью', props=['Уклонение: 400', 'Энергетический щит: 200'], ilvl=33,
                               mods=[tc.mod_text(self.cat, 'LifeRegeneration1')]))
        self.h, _v = self.hero()
        accuracy = self.h.data['levels']['accuracy'][self.h.zone - 1]
        self.hit = lambda evasion: 1 - 0.95 * evasion / (evasion + 4 * accuracy)       # шанс монстра попасть по герою

    def test_evasion_saves_from_every_hit(self):
        """Во сколько раз реже попадают, во столько раз герой и крепче. У босса — кроме ударов с красной вспышкой: от них не
        уклониться."""
        h, low, high = self.h, dict(self.h.now, evasion=500), dict(self.h.now, evasion=2500)
        gain = lambda x: x.defence(high) / x.defence(low)       # noqa: E731
        self.assertIsNone(h.danger(low)[0])
        self.assertAlmostEqual(gain(h), self.hit(500) / self.hit(2500), places=4)
        self.assertGreater(gain(h), 1.5)
        near = {k: lv for k, b in sorted(h.bosses.bosses.items()) for lv in b['levels'] if 33 <= lv <= 38}
        boss = next(x for x in (invest.Hero(h.d, h.hin, [(k, lv, k)]) for k, lv in near.items()) if x.strikes)
        was, now = (boss.danger(tot)[0] for tot in (low, high))
        red = toughness.RED
        self.assertAlmostEqual(now / was, (red + (1 - red) * self.hit(2500)) / (red + (1 - red) * self.hit(500)), places=4)
        # монстры и боссы впереди — поровну
        self.assertAlmostEqual(gain(boss), math.sqrt(gain(h) * was / now), places=4)

    def test_deflection_is_counted_once(self):
        """Отклонение, что просит план, — защита, а не ещё и «прочий стат»: прибавка входит в исход один раз."""
        h, sid = self.h, toughness.DEFLECT
        # своим статом отклонение бывает только у плана, который его назвал (statDefs)
        h.d.table = dict(h.d.table, **{sid: {'unit': '%', 'ids': [sid]}})
        h.counted, key = h._counted(), h.d.keys['weapon']
        with mock.patch.object(h.d, 'totals', lambda swap=None: (dict(h.now, **{sid: 60}), h.caps)), \
                mock.patch.object(h.d.core, 'want_of', lambda slot: [sid]):
            eff = h.effect('weapon', key, h.item_at(key))
        self.assertGreater(eff['defence'], 1.01)
        self.assertEqual(eff['other'], 0.0)


class LinesTest(HeroCase):
    """Строки, которых нет в таблице времени боя: «больше урона от чар» жезла и посоха, урон в придачу, увеличения урона атак своим
    оружием, «союзники в вашем присутствии» скипетра."""
    WAND, FIRE = 'wand_mod_all_spell_damage_+%_final', invest.GAIN + 'fire'

    def one(self, mods, holder='hero', tag='spell'):
        """Удар и урон в секунду учебного источника: чары хаоса 80–120 и 50 в секунду."""
        src = {'gem': 'x', 'holder': holder, 'tags': {tag}, 'hit': {'chaos': [80.0, 120.0]}, 'dot': {'chaos': 50.0}, 'crit': 0.0,
               'stats': {}, 'own': {}, 'time': 1.0, 'cd': 0.0, 'uses': 0}
        return tuple(round(x, 6) for x in self.hero()[0].use(src, mods, *invest.beyond(mods))[:2])

    def test_more_spell_damage(self):
        self.assertEqual(self.one({}), (100.0, 50.0))
        self.assertEqual(self.one({self.WAND: 20}), (120.0, 60.0))
        self.assertEqual(self.one({self.WAND: 20, 'foci_mod_all_spell_damage_+%_final': 10, 'spell_damage_+%': 50}), (198.0, 99.0))
        self.assertEqual(self.one({self.WAND: 20}, holder='minion'), (100.0, 50.0))
        self.assertEqual(self.one({self.WAND: 20}, tag='attack'), (100.0, 50.0))

    def test_damage_gained_as_another(self):
        """Доля — от базы удара, увеличения — свои у каждого вида; урон в секунду придачи не даёт, придача сама — тоже."""
        self.assertEqual(self.one({self.FIRE: 10, 'fire_damage_+%': 50, 'chaos_damage_+%': 20}), (135.0, 60.0))
        self.assertEqual(self.one({self.FIRE: 10, 'non_skill_base_all_damage_%_to_gain_as_chaos_with_spells': 20}), (130.0, 50.0))
        self.assertEqual(self.one({self.FIRE: 10}, holder='minion'), (100.0, 50.0))

    def test_increases_of_the_weapon_in_hand(self):
        """Увеличение урона кинжалами действует на «Удар гадюки» кинжалом, мечами — нет; ближнего боя — действует."""
        self.wear(self.dagger())
        h, _v = self.hero()
        for sid, k in (('dagger_damage_+%', 1.5), ('sword_damage_+%', 1.0), ('damage_+%_with_bow_skills', 1.0), (invest.MELEE, 1.5)):
            self.assertAlmostEqual(h.damage(plus={sid: 50}) / h.damage0, k, places=6, msg=sid)
        fire = {'attack_minimum_added_fire_damage': 10, 'attack_maximum_added_fire_damage': 10}
        more = h.damage(plus=dict(fire, **{invest.ELEMENTAL_ATTACK: 100})) - h.damage0
        self.assertTrue(h.damage(plus=fire) > h.damage0)
        self.assertAlmostEqual(more, 2 * (h.damage(plus=fire) - h.damage0), places=6)

    def test_the_sceptre_and_the_minions(self):
        h, _v = self.hero()
        src = {'gem': 'x', 'holder': 'minion', 'tags': {'attack'}, 'hit': {'physical': [10.0, 10.0]}, 'dot': {}, 'crit': 0.0, 'stats': {},
               'own': {}, 'time': 1.0, 'cd': 0.0, 'uses': 0, 'count': 2, 'actor': 'minion', 'mode': 'cast'}
        with mock.patch.object(h, 'sources', return_value=[src]):
            base = h.damage()
            self.assertTrue(base > 0)
            self.assertAlmostEqual(h.damage(plus={'allies_in_presence_damage_+%': 30}) / base, 1.3, places=6)
            self.assertAlmostEqual(h.damage(plus={'allies_in_presence_attack_speed_+%': 20}) / base, 1.2, places=6)

    def test_the_chance_counts_them(self):
        """Свойство, что счёт знает, входит в шанс случайного шага; условного («с полностью разрушенной бронёй») счёт не знает."""
        h, _v = self.hero()
        rec = lambda sid: {'id': 'x', 'st': [[sid, 1, 2]]}                         # noqa: E731
        for sid in (self.WAND, self.FIRE, 'dagger_damage_+%', invest.ELEMENTAL_ATTACK, 'allies_in_presence_damage_+%'):
            self.assertTrue(h.touches(rec(sid)), sid)
        for sid in ('damage_+%_against_enemies_with_fully_broken_armour', invest.GAIN + 'nothing', 'support_x_damage_+%_final'):
            self.assertFalse(h.touches(rec(sid)), sid)


class LentCase(HeroCase):
    """Герой, чей урон — умение самого предмета: скелеты «Гремящего скипетра». Тестов здесь нет."""
    slots = [dict(SLOTS[0], classes=['Sceptre'], gear='Sceptre')] + SLOTS[1:]
    stages = [dict(STAGES[0], stats=STAGES[0]['stats'] + ['skill_level'])]
    WARRIOR, MALICE = 'Приспешник скелет-воин', 'Злость'

    def sceptre(self, says, base='Гремящий скипетр', skill=WARRIOR):
        return tc.item_text('Скипетры', 'Волшебный', base, ilvl=33, extra=[['Дарует умение: %s %s' % (skill, says)]],
                            mods=[tc.mod_text(self.cat, 'IncreasedMana3')])

    def worn(self, says):
        """Герой со скипетром, на котором написано says: (Hero, камень скелетов, место)."""
        self.wear(self.sceptre(says))
        h, _view = self.hero()
        skill, = [s for s in h.hin['skills'] if s.get('how') == 'item']
        self.assertTrue(h.damage0 > 0)
        return h, skill['gem'], h.d.keys['weapon']


class LentTest(LentCase):
    """Умение, которое даёт сам предмет: другой скипетр — другой уровень скелетов, и совет о новой белой базе меряет его, как окно
    сравнения."""

    def test_a_new_item_brings_its_own_level(self):
        """Белый скипетр 33-го уровня даёт скелетов 9-го, 18-го — 6-го (rules.itemSkillLevel)."""
        for says, ilvl, level in (('4 уровня', 33, 9), ('9 уровня', 18, 6), ('9 уровня', 33, None)):
            h, gem, key = self.worn(says)
            white = h.d.white_of('Rattling Sceptre', ilvl)
            self.assertEqual(h.given({key: white}), {gem: level} if level else {}, (says, ilvl))
            got = h.effect('weapon', key, white)['damage']
            self.assertAlmostEqual(got, h.damage(levels={gem: level}) / h.damage0 if level else 1.0, places=9)
            self.assertEqual((got > 1) - (got < 1), {9: 1, 6: -1, None: 0}[level])

    def test_the_level_of_the_hero_is_the_limit(self):
        """Герою 31-го уровня игра держит такое умение не выше 9-го: скипетр 75-го уровня сейчас ничем не сильнее. А записанное
        «4 уровня (Макс. уровень 9)» — прошлое: герой дорос, и скелеты у него те же, что у нового."""
        h, _gem, key = self.worn('9 уровня')
        self.assertEqual(gamedata.grants_now(self.cat, h.d.white_of('Rattling Sceptre', 75)), [('Skeletal Warrior', 17)])
        self.assertEqual(h.given({key: h.d.white_of('Rattling Sceptre', 75)}), {})
        h, _gem, key = self.worn('4 уровня (Макс. уровень 9)')
        self.assertEqual(h.given({key: h.d.white_of('Rattling Sceptre')}), {})

    def test_a_skill_goes_with_its_item(self):
        """Скипетр с другим умением или пустая рука: скелетов у героя больше нет."""
        h, gem, key = self.worn('9 уровня')
        for new in (h.d.white_of('Omen Sceptre'), None):
            self.assertEqual((h.given({key: new}), h.effect('weapon', key, new)['damage']), ({gem: None}, 0.0))
        self.assertEqual(h.given({h.d.keys['ring']: None}), {})

    def test_the_level_is_counted_once(self):
        """План назвал «Уровень дарованного умения» статом слота. У скелетов он уже внутри урона; у ауры урона нет — стат
        меряется своей долей, как прежде."""
        h, _gem, key = self.worn('4 уровня')
        self.assertIn('skill_level', h.d.core.want_of('weapon'))
        got = h.effect('weapon', key, h.d.white_of('Rattling Sceptre'))
        self.assertEqual((got['other'], got['damage'] > 1), (0.0, True))
        self.wear(self.sceptre('4 уровня', 'Скипетр предвестия', self.MALICE))
        h, _view = self.hero()
        got = h.effect('weapon', key, h.d.white_of('Omen Sceptre'))
        self.assertEqual((got['other'] > 0, got['damage']), (True, 1.0))


class LentBelowTest(LentCase):
    """Тот же герой в зоне 18-го уровня: падают скипетры со скелетами 6-го."""
    log_text = LOG.replace('level 33 area', 'level 18 area')

    def test_the_advice_about_a_new_base(self):
        """Сфера превращения зовёт новый скипетр, чьи скелеты сильнее надетых, и не зовёт тот, чьи слабее."""
        said = {}
        for says in ('4 уровня', '9 уровня'):
            h, gem, key = self.worn(says)
            self.assertEqual(h.given({key: h.d.white_of('Rattling Sceptre')}), {gem: 6})
            said[says] = self.ask('Orb of Transmutation')
        self.assertEqual((said['4 уровня']['verdict'], said['4 уровня']['rows'][0]['title']), ('put', 'Гремящий скипетр'))
        self.assertNotIn('Гремящий скипетр', [r['title'] for r in said['9 уровня']['rows']])


class LentWandTest(HeroCase):
    """Герой бьёт умением камня, а жезл даёт ему «Снаряд хаоса» — на низком уровне слабее."""
    slots = [dict(SLOTS[0], classes=['Wand'], gear='Wand')] + SLOTS[1:]
    stages = LentCase.stages
    goals = [dict(GOALS[0], title='Истощение сущности (Essence Drain)')]

    def wand(self, says):
        return tc.item_text('Жезлы', 'Волшебный', 'Увядший жезл', ilvl=33, extra=[['Дарует умение: Снаряд хаоса %s' % says]],
                            mods=[tc.mod_text(self.cat, 'IncreasedMana3')])

    def test_the_level_of_a_foreign_skill_is_no_gain(self):
        """«Снаряд хаоса» 1-го уровня этому герою урона не даёт, 9-го — даёт. Уровень у него уже внутри урона, и другой жезл с
        умением 9-го уровня, которого у героя нет, за это число лучше не становится (как у окна: Meter._lifts)."""
        self.wear(self.wand('1 уровня'))
        h, _view = self.hero()
        key = h.d.keys['weapon']
        same, other = (h.effect('weapon', key, h.d.white_of(en)) for en in ('Withered Wand', 'Siphoning Wand'))
        self.assertEqual((same['damage'] > 2, same['other']), (True, 0.0))
        self.assertEqual((other['damage'], other['other']), (1.0, 0.0))
        self.assertEqual([r['title'] for r in self.ask('Orb of Transmutation')['rows'] if 'жезл' in r['title']], ['Увядший жезл'])

    def test_a_skill_with_no_stats_beside_it(self):
        """Умение — единственное, чем два кольца отличаются: статы у них равны, а урон — нет."""
        self.wear(tc.item_text('Кольца', 'Волшебный', 'Железное кольцо', ilvl=33, extra=[['Дарует умение: Снаряд хаоса 9 уровня']]))
        h, _view = self.hero()
        key = h.d.keys['ring']
        plain = dict(h.item_at(key), grants=[])
        self.assertEqual(h._stats(key, plain), h._stats(key, h.item_at(key), True))
        self.assertLess(h.effect('ring', key, plain)['damage'], 0.5)


class ItemsTest(HeroCase):
    """Ресурсы предметов: числа — вручную по белому урону кинжала 6–14 и строке свойства."""

    def test_an_essence_on_the_dagger(self):
        """Малая сущность разрушения: «от 4–6 до 7–11 физического урона». Средний удар 10 станет 15,5–18,5 — урон +55–85%."""
        self.wear(self.dagger('LifeGainedFromEnemyDeath1'))
        rec = next(r for r in self.page()['essence'] if r['essence'] == 'Lesser Essence of Abrasion')
        self.assertEqual([x[1:] for x in rec['st']], [[4, 6], [7, 11]])
        got = self.ask('Lesser Essence of Abrasion')
        self.assertEqual((got['verdict'], got['why']), ('put', None))
        self.assertEqual([(r['title'], r['sub'], r['value'], r['note']) for r in got['rows']],
                         [('Простой кинжал', 'Оружие', 'урон +55–85%', 'наверняка')])

    def test_speed_and_quality(self):
        """Скорость атаки +11–13% — столько же урона; качество 20%: 6–14 станет 7–17, средний удар 12 против 10."""
        self.wear(self.dagger('LifeGainedFromEnemyDeath1'))
        self.assertEqual(self.ask('Lesser Essence of Haste')['rows'][0]['value'], 'урон +11–13%')
        row = self.ask("Blacksmith's Whetstone")['rows'][0]
        self.assertEqual((row['value'], row['sub'], row['note']), ('урон +20%', 'Оружие', 'качество 0 → 20%'))
        self.assertEqual(self.ask("Arcanist's Etcher")['verdict'], 'uncounted')        # чему оно прибавит, данные не говорят
        self.assertEqual(self.ask("Armourer's Scrap")['why'], 'надетое не запомнено')       # надет один кинжал, доспехов герой не показал

    def test_the_wrong_rarity_is_said(self):
        """Сущность кладут на синий предмет, Сферу возвышения — на жёлтый со свободным местом; отмена не усиливает."""
        self.wear(self.dagger('LifeGainedFromEnemyDeath1', rarity='Редкий'))
        self.assertEqual([(self.ask(en)['verdict'], self.ask(en)['why']) for en in ('Lesser Essence of Abrasion', 'Orb of Augmentation', 'Orb of Annulment')],
                         [('hold', 'ждёт синюю вещь')] * 2 + [('hold', 'ждёт вещь с лишним свойством: снимает случайное')])
        self.assertTrue(self.ask('Exalted Orb')['rows'])
        self.assertEqual(self.ask_on_blue('Exalted Orb'), 'ждёт жёлтую вещь со свободным местом')

    def ask_on_blue(self, en):
        self.wear(self.dagger('LifeGainedFromEnemyDeath1'))
        return self.ask(en)['why']

    def test_the_chance_counts_weights(self):
        """Сфера царей: шанс — доля веса тех свойств, что дают зону и больше; суффикс кинжала занят одним, префиксы свободны."""
        self.wear(self.dagger('LifeGainedFromEnemyDeath1'))
        h, view = self.hero()
        inv = invest.Invest(h, resource(self.cat, 'Regal Orb'), view)
        slot, key, item, thing, page, st = next(x for x in inv.places('magic'))
        recs = craftplan.pool(page, 33, None, st['taken'], 0)
        good = 0.0
        for r in recs:
            new = tc.craftdesk.with_rec(self.cat, item, r)
            good += r['w'] * (h.effect(slot, key, dict(new, rarity='rare'), item)['zones'] >= 1)
        o = inv.do_regal()['opts'][0]
        self.assertAlmostEqual(o['p'], good / sum(r['w'] for r in recs))
        self.assertTrue(0 < o['p'] < 1)

    def test_small_gain_is_not_worth_it(self):
        """У жёлтого кинжала с большим своим уроном та же прибавка — меньше зоны: «позже» и почему."""
        self.wear(self.dagger('LifeGainedFromEnemyDeath1', props=['Физический урон: 120-180', self.DAGGER[1], self.DAGGER[2]]))
        got = self.ask('Lesser Essence of Abrasion')
        self.assertEqual((got['verdict'], got['why']), ('hold', 'надетому почти не поможет: монстры следующей зоны крепче на 8%'))
        self.assertEqual([r['value'] for r in got['rows']], ['урон +4–6%'])

    def test_a_resistance_names_the_boss_ahead(self):
        """Сопротивление усиливает там, где впереди этим бьют: окно называет босса, чьи удары ослабнут сильнее всего. Тем, чем
        впереди почти не бьют, — «почти не поможет», и сказано чем."""
        self.wear(self.dagger())
        # защита у шлема выше, чем у белой базы, что падает сейчас: слабый шлем «Крафт» советует заменить, а не улучшать
        self.wear(tc.item_text('Шлемы', 'Волшебный', 'Маска с вуалью', props=['Уклонение: 400', 'Энергетический щит: 200'], ilvl=33,
                               mods=[tc.mod_text(self.cat, 'LifeRegeneration1')]))
        h, _v = self.hero()
        near = {k: lv for k, b in sorted(h.bosses.bosses.items()) for lv in b['levels'] if 33 <= lv <= 38}     # боссы этих уровней
        probe = invest.Hero(h.d, h.hin, [(k, lv, k) for k, lv in near.items()])
        self.assertGreater(len(probe.strikes), 5)
        more = dict(probe.now, res_lightning=probe.now['res_lightning'] + 13)
        was, now = probe.blows(probe.now), probe.blows(more)
        cut = {k: 1 - now[k] / was[k] for k in was if was[k]}
        struck, calm = max(cut, key=cut.get), min(cut, key=lambda k: (round(cut[k], 6), k))
        self.assertGreater(cut[struck], 0.07)
        self.assertLess(cut[calm], 0.001)
        first = 'впереди Первый: его удары станут слабее на %d%%' % invest.whole(100 * cut[struck])
        got = self.ask('Lesser Essence of Grounding', ahead=[(struck, near[struck], 'Первый')])
        self.assertEqual((got['verdict'], got['why']), ('put', first))
        self.assertEqual([(r['sub'], r['value']) for r in got['rows']], [('Шлем', 'выживаемость +1–2%')])          # число — как в окне вещи, об обычных монстрах; о боссе говорит причина
        self.assertRegex(str(got['rows'][0]['line']), r'^молния -?\d+ → -?\d+–-?\d+%$')          # из чего итог — с пределами броска
        both = invest.Hero(h.d, h.hin, [(calm, near[calm], 'Второй'), (struck, near[struck], 'Первый')])
        inv = invest.Invest(both, resource(self.cat, 'Lesser Essence of Grounding'))
        self.assertEqual(str(invest.Words(inv).put_why(inv.answer()['opts'][0])), first)
        got = self.ask('Lesser Essence of Grounding', ahead=[(calm, near[calm], 'Второй')])
        self.assertEqual((got['verdict'], got['why']), ('hold', 'надетому почти не поможет: боссы впереди почти не бьют этим: молния'))

    def test_a_closed_need_is_worth_a_zone(self):
        """Прибавка, что доводит сопротивление до предела, меньше зоны не считается."""
        self.wear(self.dagger())
        h, _v = self.hero()
        item = h.item_at(h.d.keys['weapon'])
        h.need = {'res_fire': 5}
        with mock.patch.object(h.d, 'totals', lambda swap=None: (dict(h.now, res_fire=h.now['res_fire'] + 5), h.caps)):
            eff = h.effect('weapon', h.d.keys['weapon'], item)
        self.assertEqual((eff['closed'], eff['zones'] >= 1), (['res_fire'], True))

    def test_a_socket_brings_the_best_rune(self):
        """Сфера астромантии: место — с руной, что падает сейчас и даёт больше всех; руне без гнезда нужна сфера."""
        self.wear(self.dagger())
        got = self.ask("Artificer's Orb")
        self.assertEqual(got['verdict'], 'put')
        self.assertRegex(got['rows'][0]['add']['name'], r'^\+ .+ \(.*Rune.*\)$')
        row = self.ask('Iron Rune')['rows'][0]
        self.assertEqual(row['add']['name'], "+ Сфера астромантии (Artificer's Orb)")

    def test_an_item_to_be_replaced_is_not_a_place(self):
        """Предмет, который «Крафт» советует заменить: ресурс уйдёт вместе с ним."""
        self.wear(self.dagger('LifeGainedFromEnemyDeath1'))
        key = self.desk().keys['weapon']
        with mock.patch.object(tc.craftdesk.Desk, 'orb_off', lambda d: {key}):
            got = self.ask('Lesser Essence of Abrasion')
        self.assertEqual((got['verdict'], got['why']), ('hold', 'ждёт новую вещь: эту лучше заменить'))

    def test_a_new_white_base(self):
        """Сфера алхимии и Сфера превращения — о новой белой базе против надетого: строка так и говорит."""
        self.wear(self.dagger())
        for en in ('Orb of Alchemy', 'Orb of Transmutation'):
            row = self.ask(en)['rows'][0]
            self.assertIn('новая белая база', row['sub'], en)
            self.assertRegex(row['value'], r'^(оценка · )?\d+(,\d)?%$')
        self.assertEqual(self.ask('Orb of Alchemy')['rows'], self.ask('Orb of Alchemy')['rows'])       # розыгрыш повторим

    def test_a_place_for_a_normal_item_only(self):
        """По взятому узлу на этом месте носят только обычный предмет (Desk.plain: «Можно использовать только обычный нательный
        доспех»): ни надетый, ни новую белую базу волшебными и редкими не делают."""
        self.wear(self.dagger())
        h, view = self.hero()
        said = lambda en: invest.answer(h.d, resource(self.cat, en), view, h.hin)          # noqa: E731
        orbs = ('Orb of Alchemy', 'Orb of Transmutation')
        self.assertEqual([said(en)['verdict'] for en in orbs], ['put'] * 2)
        h.d.plain = {'weapon': ('normal', 'только обычный')}
        self.assertEqual([(said(en)['verdict'], said(en)['rows']) for en in orbs], [('hold', [])] * 2)

    def test_what_the_program_does_not_count(self):
        self.wear(self.dagger())
        for en in ('Divine Orb', 'Vaal Orb', 'Orb of Chance'):
            got = self.ask(en)
            self.assertEqual((got['verdict'], got['why'], got['rows']), ('uncounted', 'что даст этот ресурс, программа не считает', []))

    def test_one_name_of_two_resources(self):
        """Клиент зовёт одним словом две руны, и копия не говорит, какая это: ответ называет обе, а не судит по первой."""
        self.wear(self.dagger())
        h, view = self.hero()
        res = dict(resource(self.cat, 'Storm Rune'), en=None, kind='other', both=['Storm Rune', 'Iron Rune'])
        got = i18n.render(invest.answer(h.d, res, view, h.hin), 'ru', self.app.names('ru'), plain=True)
        self.assertEqual((got['verdict'], got['rows']), ('uncounted', []))
        self.assertRegex(got['why'], r'^так называются несколько ресурсов: .+ \(Storm Rune\), .+ \(Iron Rune\) — какой это, по копии не видно$')


class SameNameWhiteTest(HeroCase):
    """Новая белая база, чьим названием игра зовёт и другие: совет считает каждую и говорит, о которой речь."""
    log_text = LOG.replace('достигает 31 уровня', 'достигает 70 уровня').replace('Generating level 33 area', 'Generating level 72 area')
    slots = SLOTS + [{'id': 'body', 'name': 'Нательный доспех', 'classes': ['Body Armour'], 'gear': 'Body Armour'},
                     {'id': 'amulet', 'name': 'Амулет', 'classes': ['Amulet'], 'gear': 'Amulet'}, {'id': 'belt', 'name': 'Пояс', 'classes': ['Belt'], 'gear': 'Belt'}]
    stages = [dict({k: v for k, v in STAGES[0].items() if k != 'kind'}, stats={'order': [], 'sum': ['res_fire', 'res_cold', 'res_lightning', 'life'], 'tie': []})]

    def test_the_words_name_the_one_counted(self):
        self.wear(self.dagger())
        for n, (cls, base) in enumerate((('Кольца', 'Железное кольцо'), ('Амулеты', 'Амулет с янтарём'), ('Пояса', 'Ремень из сыромятной кожи'))):
            self.wear(tc.item_text(cls, 'Редкий', 'Проба %d' % n, base, ilvl=80, mods=[tc.mod_text(self.cat, m, gen='suffix') for m in ('FireResist8', 'LightningResist8')]))
        self.wear(tc.item_text('Нательные доспехи', 'Обычный', 'Ратное облачение', props=['Броня: 100', 'Энергетический щит: 40'], ilvl=60))
        h, view = self.hero()
        d, inv = h.d, invest.Invest(h, resource(self.cat, 'Orb of Alchemy'), view)
        key, worn = d.keys['body'], h.item_at(d.keys['body'])
        mails = [b for b in d.cat['bases'].values() if b['name'] == 'Tournament Mail' and basepick.real(b)]
        if len(mails) != 3:
            self.skipTest('в данных игры не три «Турнирных доспеха»')
        cold = next(b for b in mails if 'Cold' in b['implicits'][0])
        sb = d.slot_base('body')

        def row(bases):
            d.slot_base = lambda slot, *a, **k: dict(sb, base=bases[0], bases=bases)
            inv.core._white.clear()
            best = inv.new_white('body', key, worn)
            got = invest.Words(inv).item_row({'slot': 'body', 'key': key, 'item': best, 'new': True, 'sure': False, 'p': 0.5, 'mean': 0.1})
            return basepick.of_item(d.cat, best), str(i18n.render(got['sub'], 'ru'))
        with mock.patch.object(invest.Invest, 'wearable', return_value=True):
            for bases in (mails, mails[::-1]):
                best, sub = row(bases)
                self.assertIs(best, cold)
                self.assertEqual(sub, 'Нательный доспех · новая белая база · ' + str(i18n.render(d.implicit_words(cold), 'ru')))
            self.assertEqual(row([cold])[1], 'Нательный доспех · новая белая база')


class WhitesTest(HeroCase):
    """Белые вещи: надетая и новая база. Сфера превращения одна ничего не решает — её мерят вместе со следующим шагом."""

    IRON = 'Железное кольцо'

    def ring(self, rarity='Обычный', *mods, base=IRON):
        return tc.item_text('Кольца', rarity, base, ilvl=33, mods=[tc.mod_text(self.cat, m) for m in mods])

    def test_the_chance_of_two_orbs(self):
        """Сфера превращения + Сфера усиления: шанс — по всем парам свойств с разных сторон; здесь каждая пара положена на кольцо
        целиком и измерена сама, а ответ складывает зоны двух свойств."""
        self.wear(self.dagger())
        self.wear(self.ring())
        h, view = self.hero()
        inv = invest.Invest(h, resource(self.cat, 'Orb of Transmutation'), view)
        slot, key, white, worn, new, thing, page, st = next(x for x in inv.whites() if x[0] == 'ring' and not x[4])
        first = craftplan.pool(page, 33, None, st['taken'], 0)
        self.assertEqual({r['side'] for r in first}, {'P', 'S'})
        p, total = 0.0, float(sum(r['w'] for r in first))
        for a in first:
            one = tc.craftdesk.with_rec(self.cat, white, a)
            more = [b for b in first if b['side'] != a['side'] and not set(a['fams']) & set(b['fams'])]
            share = float(sum(b['w'] for b in more))
            for b in more:
                both = tc.craftdesk.with_rec(self.cat, one, b)
                p += a['w'] / total * b['w'] / share * (h.effect(slot, key, dict(both, rarity='magic'), worn)['zones'] >= 1)
        outs = inv.blue(slot, key, white, worn, thing, page, st, 0)
        mine = sum(w for w, z, _g in outs if z >= 1) / sum(w for w, _z, _g in outs)
        self.assertAlmostEqual(mine, p, delta=0.02)
        self.assertTrue(0.1 < p < 0.9, p)

    def test_the_orb_goes_with_its_next_step(self):
        """Верная сущность «Крафта» за Сферой превращения — строка её и называет; Сфера усиления — когда сущности нет."""
        self.wear(self.dagger(props=RunesTest.BIG))
        self.wear(self.ring())
        rows = self.ask('Orb of Transmutation')['rows']
        by = {('новая' in r['sub'], r['sub'].split(' · ')[0]): r for r in rows}
        new = by[(True, 'Кольцо')]
        self.assertEqual((new['add']['name'], new['note']), ('+ Малая сущность тела (Lesser Essence of the Body)', 'наверняка'))
        self.assertRegex(new['value'], r'^выживаемость \+\d+–\d+%$')
        with mock.patch.object(tc.craftdesk.craftcore.Core, 'essence', lambda *a: None):
            rows = self.ask('Orb of Transmutation')['rows']
        self.assertTrue(rows)
        self.assertEqual({r['add']['name'] for r in rows}, {'+ Сфера усиления (Orb of Augmentation)'})
        self.assertTrue(all('%' in r['value'] and r['note'].startswith('в среднем +') for r in rows))

    def test_the_strongest_new_base(self):
        """Новая белая база оружия — самая сильная из падающих, а не та же, что надета: урон 6–14 и 1,9 атаки против старшей базы."""
        self.wear(self.dagger('LifeGainedFromEnemyDeath1'))
        h, view = self.hero()
        inv = invest.Invest(h, resource(self.cat, 'Orb of Alchemy'), view)
        key = h.d.keys['weapon']
        worn = h.item_at(key)
        best = inv.new_white('weapon', key, worn)
        self.assertNotEqual(best['base_en'], worn['base_en'])
        self.assertEqual([h.now[a] for a in ('str', 'dex', 'int')], [7, 11, 11])         # больше просит база — герою её не надеть
        fits = [b['name'] for b in self.cat['bases'].values() if b.get('class') == 'Dagger' and b.get('drop') == 'n' and (b.get('level') or 1) <= 31
                and (b['req'].get('dex') or 0) <= 11 and (b['req'].get('int') or 0) <= 11]
        self.assertGreater(len(fits), 1)
        self.assertIn(best['base_en'], fits)
        zones = {n: h.effect('weapon', key, h.d.white_of(n), worn)['zones'] for n in fits}
        self.assertAlmostEqual(h.effect('weapon', key, best, worn)['zones'], max(zones.values()), places=2)

    def test_a_worse_new_item_is_no_loss(self):
        """Новая вещь вышла хуже надетой — её не наденут, и в средней это ноль, а не потеря. Своя белая вещь уже на герое: у неё и потеря
        считается."""
        self.wear(self.dagger())
        h, view = self.hero()
        inv = invest.Invest(h, resource(self.cat, 'Orb of Alchemy'), view)
        outs = [(1, 2.0, 0.20), (1, -3.0, -0.30), (2, 0.0, 0.0)]
        new, own = (inv.lucky('ring', 'ring/', {}, outs, new=x) for x in (True, False))
        self.assertEqual((new['p'], own['p']), (0.25, 0.25))
        self.assertAlmostEqual(new['mean'], 0.05)
        self.assertAlmostEqual(own['mean'], -0.025)

    def test_one_new_base_is_named_once(self):
        """Одна и та же новая база на оба кольца — одна строка; надетое и другая база остаются."""
        def place(slot, base, new):
            return {'slot': slot, 'item': {'base_en': base}, 'new': new}
        opts = [place('ring1', 'Ruby Ring', True), place('ring1', 'Iron Ring', False), place('ring2', 'Ruby Ring', True), place('ring2', 'Iron Ring', False),
                place('belt', 'Rawhide Belt', True)]
        self.assertEqual([o['slot'] for o in invest.one_base(opts)], ['ring1', 'ring1', 'ring2', 'belt'])

    def test_an_essence_of_one_of_three(self):
        """«К силе, ловкости или интеллекту»: на кольце сущность даёт одно из трёх — это шанс, а не «наверняка»; на поясе бывает
        только сила — она верная."""
        base = lambda name: next(b for b in self.cat['bases'].values() if b.get('name') == name)        # noqa: E731
        name = 'Lesser Essence of the Infinite'
        page = {n: craftplan.page_of(self.cat, base(n)) for n in ('Iron Ring', 'Rawhide Belt')}
        have = {n: [r['id'] for r in p['essence'] if r['essence'] == name] for n, p in page.items()}
        self.assertEqual(have, {'Iron Ring': ['Strength2', 'Dexterity2', 'Intelligence2'], 'Rawhide Belt': ['Strength2']})
        sure = {n: [r['id'] for r in craftplan.sure_essences(p) if r['essence'] == name] for n, p in page.items()}
        self.assertEqual(sure, {'Iron Ring': [], 'Rawhide Belt': ['Strength2']})
        # осталось одно из трёх: два других рода на кольце уже стоят
        self.assertEqual([r['id'] for r in craftplan.sure_essences(page['Iron Ring'], {'Strength', 'Dexterity'}) if r['essence'] == name], ['Intelligence2'])
        self.wear(self.dagger())
        self.wear(self.ring('Волшебный', 'IncreasedLife4'))
        h, view = self.hero()
        inv = invest.Invest(h, resource(self.cat, name), view, only=h.d.keys['ring'])
        with mock.patch.object(tc.craftdesk.Desk, 'orb_off', lambda d: set()):
            o = inv.answer()['opts'][0]
        self.assertFalse(o['sure'])
        self.assertAlmostEqual(3 * o['p'], round(3 * o['p']))           # треть на каждый атрибут
        core = h.d.core
        self.assertNotIn(name, [r['essence'] for r in core.essences(o['item'], *core.parts(o['item'])[1:])])


class LevelTest(HeroCase):
    """Свойство, с которым предмет герою ещё не надеть (0,8 × уровень свойства выше героя): надетый перестаёт действовать, будто его
    сняли, новый ждёт. Таков предмет из тайника — от другого героя: его уровень далеко за зоной."""

    def setUp(self):
        super().setUp()
        self.wear(self.dagger())
        patch = mock.patch.object(tc.craftdesk.Desk, 'orb_off', lambda d: set())
        patch.start()
        self.addCleanup(patch.stop)

    def ring(self, rarity, *mods, ilvl=80):
        own = '{ Собственное свойство }\nДобавляет от 1 до 4 физического урона к атакам'
        self.wear(tc.item_text('Кольца', rarity, 'Проба' if rarity == 'Редкий' else 'Железное кольцо', 'Железное кольцо' if rarity == 'Редкий' else None,
                               ilvl=ilvl, mods=[own] + [tc.mod_text(self.cat, m) for m in mods]))

    def inv(self, en):
        """(Invest о кольце, его место, исход героя без кольца)."""
        h, view = self.hero()
        key = h.d.keys['ring']
        return invest.Invest(h, resource(self.cat, en), view, only=key), key, h.effect('ring', key, None)

    @staticmethod
    def high(rec):
        return int(rec['lvl'] * 0.8) > 31           # герой 31-го уровня

    def place(self, en, way):
        """Место кольца до вывода (Invest.best): шанс и средняя прибавка видны и тогда, когда сфера только портит."""
        with mock.patch.object(invest.Invest, 'best', lambda i, opts: opts):
            return getattr(self.inv(en)[0], way)()[0]

    def test_the_rule_is_the_one_of_the_game(self):
        inv = self.inv('Regal Orb')[0]
        self.assertEqual([inv.fits_level({'lvl': n}) for n in (38, 39, 40, 41)], [True, True, False, False])         # 30,4; 31,2; 32; 32,8

    def test_a_worn_item_stops_working(self):
        """Сфера царей: исход каждого свойства — кольцо с ним, а у свойства выше героя — герой без кольца."""
        self.ring('Волшебный', 'IncreasedLife4')
        inv, key, bare = self.inv('Regal Orb')
        self.assertLess(bare['zones'], 0)
        slot, key, item, _thing, page, st = inv.places('magic')[0]
        recs = craftplan.pool(page, 80, None, st['taken'], 0)
        self.assertTrue(0 < sum(map(self.high, recs)) < len(recs))
        p = mean = 0.0
        for r in recs:
            eff = bare if self.high(r) else inv.h.effect(slot, key, dict(tc.craftdesk.with_rec(self.cat, item, r), rarity='rare'), item)
            p += r['w'] * (eff['zones'] >= 1)
            mean += r['w'] * inv.gain_of(eff)
        total = float(sum(r['w'] for r in recs))
        o = inv.do_regal()['opts'][0]
        self.assertAlmostEqual(o['p'], p / total)
        self.assertAlmostEqual(o['mean'], mean / total)

    def test_two_orbs(self):
        """Сфера превращения и Сфера усиления: предмет не надеть, если выше героя хоть одно из двух свойств."""
        self.ring('Обычный')
        inv, key, bare = self.inv('Orb of Transmutation')
        self.assertLess(bare['damage'], 1)              # собственное свойство кольца — тоже урон
        slot, key, white, worn, _new, thing, page, st = next(x for x in inv.whites() if not x[4])
        first = craftplan.pool(page, 80, None, st['taken'], 0)
        total, p, mean = float(sum(r['w'] for r in first)), 0.0, 0.0
        for a in first:
            one = tc.craftdesk.with_rec(self.cat, white, a)
            more = [b for b in first if b['side'] != a['side'] and not set(a['fams']) & set(b['fams'])]
            share = float(sum(b['w'] for b in more))
            for b in more:
                off = self.high(a) or self.high(b)
                eff = bare if off else inv.h.effect(slot, key, dict(tc.craftdesk.with_rec(self.cat, one, b), rarity='magic'), worn)
                p += a['w'] / total * b['w'] / share * (eff['zones'] >= 1)
                mean += a['w'] / total * b['w'] / share * inv.gain_of(eff)
        got = inv.lucky(slot, key, white, inv.blue(slot, key, white, worn, thing, page, st, 0))
        self.assertAlmostEqual(got['p'], p, delta=0.02)
        self.assertAlmostEqual(got['mean'], mean, delta=0.005)

    def test_one_of_four_is_enough(self):
        """Сфера алхимии кладёт четыре свойства, на сторону — не больше трёх: выше героя все префиксы — значит, не надеть всегда."""
        self.ring('Обычный', ilvl=33)
        inv, key, bare = self.inv('Orb of Alchemy')
        self.assertGreater(self.place('Orb of Alchemy', 'do_alchemy')['p'], 0)
        with mock.patch.object(invest.Invest, 'fits_level', lambda i, r: r['side'] != 'P'):
            o = self.place('Orb of Alchemy', 'do_alchemy')
        self.assertEqual(o['p'], 0)
        self.assertAlmostEqual(o['mean'], inv.gain_of(bare))

    def test_a_swap(self):
        """Сфера хаоса: и свойство вместо снятого может оказаться выше героя."""
        self.ring('Редкий', 'IncreasedLife4', 'FireResist3', ilvl=33)
        inv, key, bare = self.inv('Chaos Orb')
        self.assertTrue(self.place('Chaos Orb', 'do_chaos')['some'])
        with mock.patch.object(invest.Invest, 'fits_level', lambda i, r: False):
            o = self.place('Chaos Orb', 'do_chaos')
        self.assertEqual(o['p'], 0)
        self.assertAlmostEqual(o['mean'], inv.gain_of(bare))

    def test_a_new_base_waits(self):
        """Новая база с таким свойством ждёт, а на герое остаётся прежняя вещь: ни прибавки, ни потери."""
        self.ring('Волшебный', 'IncreasedLife4')
        h, view = self.hero()
        with mock.patch.object(invest.Invest, 'fits_level', lambda i, r: False):
            inv = invest.Invest(h, resource(self.cat, 'Orb of Alchemy'), view)
            place = next(x for x in inv.whites() if x[0] == 'ring' and x[4])
            self.assertEqual({x[1:] for x in inv.each(*place[:4], craftplan.pool(place[6], 33, None, frozenset(), 0), True).values()}, {(0.0, 0.0)})


class AttrsTest(HeroCase):
    """Атрибуты: базу, которую герою не надеть, не зовут, а то, что оставит без атрибута камень или надетое, — потеря. У героя силы 7,
    ловкости 11 и интеллекта 11; «Зазубренной кромке» 4-го уровня нужно ловкости 13."""

    def setUp(self):
        super().setUp()
        self.wear(self.dagger('LifeGainedFromEnemyDeath1', props=RunesTest.BIG))

    def ring(self, *mods, rarity='Редкий', **more):
        name = ('Проба', 'Железное кольцо') if rarity == 'Редкий' else ('Железное кольцо', None)
        self.wear(tc.item_text('Кольца', rarity, *name, ilvl=33, mods=[tc.mod_text(self.cat, m) for m in mods], **more))

    def inv(self, en, **more):
        h, view = self.hero()
        return invest.Invest(h, resource(self.cat, en), view, **more)

    def test_what_needs_the_attribute(self):
        """Кольцо даёт ловкость +10: без него 11 из 13 — потеря не меньше зоны, хоть урон и защита те же."""
        self.ring('Dexterity2', rarity='Волшебный')
        inv = self.inv('Orb of Alchemy')
        h, key = inv.h, inv.h.d.keys['ring']
        self.assertEqual((h.now['dex'], h.asked.get('dex'), h.trust), (21, None, {'str', 'dex', 'int'}))
        eff = h.effect('ring', key, None)
        self.assertEqual((eff['broke'], eff['zones'] <= -1), ({'dex': 13}, True))
        whole = dict(eff, broke={})
        self.assertAlmostEqual((1 + inv.gain_of(eff)) * h.grow['damage'], 1 + inv.gain_of(whole))
        # новая база кольца ловкости не даёт — такую не зовут; ту же, что держит требование сама, можно
        self.assertNotIn('ring', [x[0] for x in inv.whites()])
        with mock.patch.object(h, 'held', {a: [] for a in h.held}):
            self.assertIn('ring', [x[0] for x in inv.whites()])

    def test_the_old_item_asks_for_itself(self):
        """Кольцо просит силы 15 и само её даёт (7 + 10): новой базе это не помеха, а без этого свойства не надеть его самого."""
        self.ring('Strength2', rarity='Волшебный', req='Требуется: Уровень 1, 15 Сила')
        inv = self.inv('Orb of Alchemy')
        h, key = inv.h, inv.h.d.keys['ring']
        self.assertEqual((h.now['str'], h.held['str']), (17, [(15, 'Железное кольцо')]))
        self.assertIn('ring', [x[0] for x in inv.whites()])
        worn = h.item_at(key)
        self.assertEqual(h.effect('ring', key, tc.craftdesk.without(self.cat, worn, 0))['broke'], {'str': 15})

    def test_a_base_the_hero_can_wear(self):
        """База выше героя — уровнем или атрибутом: зовут самую сильную из тех, что ему годятся."""
        inv = self.inv('Orb of Alchemy')
        h, key = inv.h, inv.h.d.keys['weapon']
        req = lambda white: h.d.game.base(white['base_en'])['req']         # noqa: E731
        worn = h.item_at(key)
        best = inv.new_white('weapon', key, worn)
        self.assertTrue((req(best).get('dex') or 0) <= 11 and (req(best).get('int') or 0) <= 11)
        with mock.patch.object(h, 'trust', set()):
            strong = inv.new_white('weapon', key, worn)
            self.assertGreater(req(strong)['dex'], 11)
            with mock.patch.object(inv, 'level', 5):
                self.assertLessEqual(req(inv.new_white('weapon', key, worn))['level'], 5)

    def test_a_count_below_the_worn_is_not_trusted(self):
        """Надетое просит ловкости 40, а по счёту у героя 11: на деле её больше — по ловкости базу не отвергают."""
        self.wear(tc.item_text('Кольца', 'Обычный', 'Железное кольцо', ilvl=33, req='Требуется: Уровень 1, 40 Ловк, 5 Инт'))
        h = self.hero()[0]
        self.assertEqual((h.now['dex'], h.trust, [x for x in h.held['dex'] if x[1]]), (11, {'str', 'int'}, [(40, 'Железное кольцо')]))
        eff = {'broke': {}, 'tot': h.now}
        inv = self.inv('Orb of Alchemy')
        self.assertTrue(inv.wearable({'base_en': next(b['name'] for b in self.cat['bases'].values() if b['class'] == 'Dagger' and b['req'].get('dex', 0) > 11
                                                      and b['req'].get('int', 0) <= 11 and b['req'].get('level', 1) <= 31)}, eff))
        self.assertFalse(inv.wearable({'base_en': 'Skinning Knife'}, eff))              # интеллекта ей нужно 16

    def test_the_base_named_by_craft(self):
        """База «Крафта», которую герою не надеть, — не последнее слово: из того же набора берут ту, что годится."""
        inv = self.inv('Orb of Alchemy')
        h, key = inv.h, inv.h.d.keys['weapon']
        with mock.patch.object(tc.craftdesk.craftcore.Core, 'slot_white', lambda c, slot, k, named=False: h.d.white_of('Skinning Knife')):
            got = inv.new_white('weapon', key, h.item_at(key))
            with mock.patch.object(h, 'trust', set()):
                self.assertEqual(h.d.game.base('Skinning Knife')['req']['level'], 16)
                with mock.patch.object(inv, 'level', 15):
                    low = inv.new_white('weapon', key, h.item_at(key))
        self.assertNotIn(got['base_en'], (None, 'Skinning Knife'))              # интеллекта у героя 11 из 16
        self.assertNotIn(low['base_en'], (None, 'Skinning Knife'))              # а здесь ей мало уровня

    def test_a_swap_may_take_the_attribute(self):
        """Сфера хаоса снимет одно из трёх свойств поровну: ловкость — потеря, что бы ни легло взамен; одна ловкость — удачи нет."""
        def chance(held=True):
            inv = self.inv('Chaos Orb', only=self.desk().keys['ring'])
            if not held:
                inv.h.held = {a: [] for a in inv.h.held}
            with mock.patch.object(invest.Invest, 'best', lambda i, opts: opts):
                return inv.do_chaos()[0]
        self.ring('Dexterity2', 'IncreasedLife4', 'FireResist3')
        real, free = chance(), chance(False)
        self.assertTrue(0 < real['p'] < free['p'])
        self.assertLess(real['mean'], free['mean'])
        self.ring('Dexterity2')
        self.assertEqual(chance()['p'], 0)
        self.assertGreater(chance(False)['p'], 0)

    def test_a_rune_in_place_of_the_attribute(self):
        """Руна урона на место Малой руны мастерства (ловкость +6): прибавка есть, а камню ловкости не хватит — «позже» и чего ждать."""
        def dagger(rune):
            return tc.item_text('Кинжалы', 'Волшебный', 'Простой кинжал', props=RunesTest.BIG, ilvl=33, mods=[tc.mod_text(self.cat, 'LifeGainedFromEnemyDeath1')],
                                extra=[['Гнезда: S S'], ['%s (rune)' % x for x in rune]])
        self.wear(dagger(['+12 к ловкости']))
        self.assertEqual(self.hero()[0].now['dex'], 23)
        self.assertEqual(self.ask('Greater Iron Rune')['verdict'], 'put')              # одну из двух сменить можно: останется 17
        self.wear(tc.item_text('Кинжалы', 'Волшебный', 'Простой кинжал', props=RunesTest.BIG, ilvl=33, mods=[tc.mod_text(self.cat, 'LifeGainedFromEnemyDeath1')],
                               extra=[['Гнезда: S'], ['+6 к ловкости (rune)']]))
        with mock.patch.object(invest.sockets, 'can_add', lambda cat, item: 0):
            got = self.ask('Greater Iron Rune')
        self.assertEqual((got['verdict'], got['why']), ('hold', 'ждёт 2 ловкости на другой вещи'))


class OrderTest(HeroCase):
    """Порядок мест: первым — где прибавка больше."""

    def best(self, *opts, maps=False):
        """Порядок мест (слот, шанс, средняя прибавка; шанс None — верное: средняя — множитель урона, зоны — сами)."""
        self.wear(self.dagger())
        h, view = self.hero()
        h.maps = maps
        inv = invest.Invest(h, resource(self.cat, 'Orb of Transmutation'), view)

        def place(slot, p, mean):
            o = {'slot': slot, 'key': slot, 'item': {'rarity': 'normal', 'base_en': slot}, 'new': True, 'sure': p is None, 'mean': mean, 'z': p, 'some': True}
            if p is None:
                eff = {'damage': 1 + mean, 'defence': 1.0, 'other': 0.0, 'closed': [], 'broke': {}, 'tot': h.now, 'zones': h.zones(1 + mean, 1.0)}
                o.update(mid=eff, lo=eff, hi=eff, z=eff['zones'])
            return dict(o, p=p)
        got = inv.best([place(*o) for o in opts])
        return got['verdict'], [o['slot'] for o in got['opts']]

    def test_the_largest_average_goes_first(self):
        """Порог — шанс, а порядок — средняя прибавка; при равной (целыми процентами) — больший шанс."""
        self.assertEqual(self.best(('amulet', 0.76, 0.10), ('belt', 0.60, 0.161), ('ring', 0.62, 0.158)), ('put', ['ring', 'belt', 'amulet']))

    def test_a_rare_luck_does_not_jump_ahead(self):
        self.assertEqual(self.best(('amulet', 0.76, 0.10), ('boots', 0.12, 0.40)), ('put', ['amulet']))

    def test_nothing_is_worth_it(self):
        """Не стоит ничего — первым то, что ближе к порогу."""
        self.assertEqual(self.best(('boots', 0.12, 0.40), ('belt', 0.17, 0.02)), ('hold', ['belt', 'boots']))

    def test_sure_places(self):
        """Верные — по зонам; рядом с шагом на удачу — той же мерой, что и он."""
        self.assertEqual(self.best(('ring', None, 0.20), ('belt', None, 0.30)), ('put', ['belt', 'ring']))
        self.assertEqual(self.best(('ring', None, 0.20), ('belt', 0.40, 0.30), ('boots', 0.90, 0.20)), ('put', ['belt', 'ring', 'boots']))


class RunesTest(HeroCase):
    """Вставки: место в гнезде, руна на место руны, уровень, которого руна требует."""
    BIG = ['Физический урон: 120-180', 'Шанс критического удара: 15,00%', 'Атак в секунду: 1,90']

    def full(self, percent):
        """Кинжал с двумя занятыми гнёздами: игра складывает две руны одной строкой."""
        return tc.item_text('Кинжалы', 'Волшебный', 'Простой кинжал', props=self.BIG, ilvl=33, mods=[tc.mod_text(self.cat, 'LifeGainedFromEnemyDeath1')],
                            extra=[['Гнезда: S S'], ['%d%% увеличение физического урона (rune)' % percent]])

    def place(self, en):
        h, view = self.hero()
        inv = invest.Invest(h, resource(self.cat, en), view, only=h.d.keys['weapon'])
        got = inv.answer()
        return got, (invest.Words(inv).item_row(got['opts'][0]) if got['opts'] else None)

    def test_the_rune_it_replaces(self):
        """28% — это 14 + 14: уйдёт Малая руна железа, станет 30%: 120–180 — это 122–183 (игра пишет целыми), урон +2%, мало.
        34% — это 14 + 20 или 16 + 18: какая именно, не узнать, — её зовут обычной руной рода, как «Крафт»."""
        self.wear(self.full(28))
        got, row = self.place('Iron Rune')
        self.assertEqual((got['verdict'], got['reason'], got['opts'][0]['instead']), ('hold', 'small', 'Lesser Iron Rune'))
        self.assertAlmostEqual(got['opts'][0]['mid']['damage'], (122 + 183) / 300.0, places=4)
        said = json.dumps(i18n.render(row, 'ru', self.app.names('ru'), plain=True), ensure_ascii=False)
        self.assertIn('Малая руна железа (Lesser Iron Rune)', said)
        self.wear(self.full(34))
        part = self.desk()._rune_parts(self.desk().worn[self.desk().keys['weapon']]['item'])[0]
        self.assertEqual((part['exact'], part['kin']), (False, 'Iron Rune'))
        self.assertEqual(self.place('Perfect Iron Rune')[0]['opts'][0]['instead'], 'Iron Rune')

    def test_a_rune_above_the_hero_level(self):
        """Совершенной руне нужен 50-й уровень, герой 31-го: «позже» с уровнем; Большой хватает."""
        self.wear(self.dagger('LifeGainedFromEnemyDeath1', props=self.BIG))
        need = {a['name']: a.get('level') for a in self.cat['augments'].values() if a.get('name') in ('Perfect Iron Rune', 'Greater Iron Rune')}
        self.assertEqual(need, {'Perfect Iron Rune': 50, 'Greater Iron Rune': 30})
        got = self.ask('Perfect Iron Rune')
        self.assertEqual((got['verdict'], got['why']), ('hold', 'с 50 уровня героя'))
        self.assertEqual(self.ask('Greater Iron Rune')['verdict'], 'put')
        h, _v = self.hero()
        self.assertNotIn('Perfect Iron Rune', invest.Invest(h, resource(self.cat, "Artificer's Orb")).runes())

    def test_strength_is_worth_its_life(self):
        """Сила +6 Малой руны мощи — это здоровье +12 (по 2 за единицу): строка говорит, что она даёт герою."""
        self.wear(self.dagger('LifeGainedFromEnemyDeath1', props=self.BIG))
        rune = next(a for a in self.cat['augments'].values() if a.get('name') == 'Lesser Robust Rune')
        self.assertIn([6], [b.get('vals') for b in rune['on'].values()])
        h, _v = self.hero()
        got = self.place('Lesser Robust Rune')[0]['opts'][0]
        self.assertEqual(got['mid']['tot']['life'] - h.now['life'], 12)
        self.assertEqual([(r['value'], r['line']) for r in self.ask('Lesser Robust Rune')['rows']], [('выживаемость +3%', 'здоровье %s → %s' % (h.now['life'], h.now['life'] + 12))])


class InsertsTest(HeroCase):
    """Вставки, что одно поднимают, а другое снижают, и вставки с действием, которого программа не считает."""
    slots = SLOTS + [{'id': 'body', 'name': 'Нательный доспех', 'classes': ['Body Armour'], 'gear': 'Body Armour dex_int_armour'}]

    def setUp(self):
        super().setUp()
        self.wear(self.dagger('LifeGainedFromEnemyDeath1', props=RunesTest.BIG))
        # защита выше, чем у белой базы, что падает сейчас: слабый доспех «Крафт» советует заменить
        self.wear(tc.item_text('Нательные доспехи', 'Волшебный', 'Плащ путника', props=['Уклонение: 600', 'Энергетический щит: 300'],
                               ilvl=33, mods=[tc.mod_text(self.cat, 'LifeRegeneration1')], extra=[['Гнезда: S']]))
        worn = self.desk().worn
        self.arm, self.coat = (next((k, e['item']) for k, e in worn.items() if e['item']['cls_id'] == c) for c in ('Dagger', 'Body Armour'))

    def inv(self, en):
        h, view = self.hero()
        return invest.Invest(h, resource(self.cat, en), view)

    def test_what_a_rune_lowers(self):
        """Руна призмы: +20% к сопротивлениям стихиям и -10% к их максимуму. Предел героя опускается вместе с ней, нужду она не
        закрывает (не число дошло до предела, а предел — до числа), а потеря названа строкой игры."""
        h, _v = self.hero()
        key, item = self.coat
        body = h.d._rune_body('Rune of the Prism', item)
        self.assertEqual(body['vals'], [20, -10])
        got = h.effect('body', key, craftdesk.rune_swap(self.cat, item, None, body))
        for s in ('res_fire', 'res_cold', 'res_lightning'):
            self.assertEqual((h.caps[s], got['tot'].caps[s]), (75, 65), s)
            self.assertEqual(got['tot'][s] - h.now[s], 20, s)
        full = dict(got['tot'], res_fire=90, res_cold=90, res_lightning=90)
        self.assertGreater(h.defence(invest.Totals(full, h.caps)), h.defence(invest.Totals(full, got['tot'].caps)))
        # до прежнего предела не хватает 5, а новый на 10 ниже: число до предела не дошло
        h.need = {'res_fire': 5}
        self.assertEqual(h.effect('body', key, craftdesk.rune_swap(self.cat, item, None, body))['closed'], [])
        said = self.ask('Rune of the Prism')
        self.assertEqual((said['verdict'], said['why']), ('put', '-10% к максимуму сопротивлений всем стихиям'))

    def test_what_the_hero_pays_for_a_rune(self):
        """Под итогом верного шага — всё, что стало другим: выросло — раньше, сопротивление — не выше предела, что останется; ничего — строки нет. Где
        бросок может выйти разным — оба края."""
        h, _v = self.hero()
        d, full = h.d, dict(h.now, res_fire=63, res_cold=72, res_lightning=51, evasion=1000)
        low, prism = dict(h.caps, res_fire=65, res_cold=65, res_lightning=65), dict(res_fire=83, res_cold=92, res_lightning=71)
        part = lambda more, caps=h.caps: d.guard_parts((dict(full, **more), caps), was=(full, h.caps))       # noqa: E731
        said = lambda *a, **k: str(tc.craftdesk.part_words(d, part(*a, **k)))        # noqa: E731
        self.assertEqual(said(prism, low), 'огонь 63 → 65% · молния 51 → 65% · холод 72 → 65%')
        self.assertEqual(said({'evasion': 400, 'life': full['life'] + 80}), 'здоровье %s → %s · уклонение 1000 → 400' % (full['life'], full['life'] + 80))
        self.assertEqual(said({}), '')
        ends = part({'res_lightning': 62}), part({'res_lightning': 66})
        self.assertEqual(str(tc.craftdesk.part_words(d, part({'res_lightning': 64}), ends)), 'молния 51 → 62–66%')

    def test_an_emotion_goes_to_the_amulet_that_waits_for_it(self):
        """Окно амулета зовёт зачаровать его тремя эмоциями — F2 на каждую из них говорит то же: амулет, узел, две другие. Никто не ждёт — «не считаю»."""
        inv = self.inv('Liquid Envy')
        page = invest.Words(inv).page(inv.answer())
        self.assertEqual((page['verdict'], page['rows']), ('uncounted', []))
        key = inv.d.items()[0][0] if not isinstance(inv.d.items(), dict) else next(iter(inv.d.items()))
        gain = [{'id': tc.herostats.DAMAGE, 'rel': 5, 'delta': 1}]
        step = {'act': 'anoint', 'uses': ['Liquid Envy', 'Liquid Paranoia', 'Diluted Liquid Guilt'], 'node': 'Вооружённая сила', 'gain': gain}
        inv.d.anoint_step = lambda k, _item: step if k == key else None
        page = i18n.render(invest.Words(inv).page(inv.answer()), 'ru')
        self.assertEqual((page['verdict'], page['why'], len(page['rows'])), ('put', None, 1))
        row = page['rows'][0]
        self.assertEqual((row['value'], row['line'], row['note'], row['add']['name'].count('+')), ('урон +5%', 'на амулет · Вооружённая сила', 'наверняка', 2))

    def test_a_rune_goes_where_the_item_calls_it(self):
        """Руну ждёт шлем (расстановка Desk.rune_set): F2 на неё называет шлем и только его, хоть одной этой руне доспех полезнее. Не ждёт никто — лучшее место."""
        self.wear(tc.item_text('Шлемы', 'Редкий', 'Проба', 'Маска с вуалью', props=['Уклонение: 400', 'Энергетический щит: 20'], ilvl=33, extra=[['Гнезда: S ']],
                               mods=[tc.mod_text(self.cat, 'IncreasedLife4')]))
        inv = self.inv('Body Rune')
        free = [o['key'] for o in inv.answer()['opts']]
        self.assertGreater(len(free), 1)
        inv.d.rune_set = lambda: [{'key': free[-1], 'tool': 'Body Rune'}]
        self.assertEqual([o['key'] for o in inv.answer()['opts']], [free[-1]])
        inv.d.rune_set = lambda: [{'key': free[-1], 'tool': 'Iron Rune'}]
        self.assertEqual([o['key'] for o in inv.answer()['opts']], free)

    def test_the_rune_that_leaves_has_its_price(self):
        """Под итогом героя — всё, что стало другим: у руны в свободное гнездо одна прибавка, на месте руны железа — и «уклонение 768 → 684»."""
        self.assertEqual([str(r['line']).count('→') for r in self.ask('Body Rune')['rows'] if r['sub'].startswith('Нательный')], [1])
        self.wear(tc.item_text('Нательные доспехи', 'Волшебный', 'Плащ путника', props=['Уклонение: 768', 'Энергетический щит: 384'], ilvl=33,
                               mods=[tc.mod_text(self.cat, 'LifeRegeneration1')], extra=[['Гнезда: S S'], ['28% повышение брони, уклонения и энергетического щита (rune)']]))
        inv, key = self.inv('Body Rune'), self.coat[0]
        coat = inv.h.item_at(key)
        row = invest.Words(inv).item_row(dict(inv.rune_on('body', key, coat, coat, ['Body Rune'], inv.d._rune_parts(coat)[0]), instead='Lesser Iron Rune'))
        self.assertRegex(str(row['value']), r'^выживаемость [+−]\d+%$')
        self.assertRegex(str(row['line']), r'^здоровье \d+ → \d+ · (уклонение|энергощит) \d+ → \d+')

    def test_a_minus_is_written_as_the_game_does(self):
        """Строка вставки с минусом ложится на предмет словами игры и читается с него минусом — на каждом языке каталога."""
        for name, want in (('Idol of the Martyr', -25), ('Idol of the Sycophant', -20), ('Idol of the Pharisee', -30)):
            body = self.desk()._rune_body(name, self.arm[1])
            self.assertEqual(body['vals'][1], want, name)
            for lang in sorted(self.cat['lang']):
                mod = craftdesk.rune_mod(self.cat, dict(self.arm[1], lang=lang), body)
                back = [itemstats.read_line(self.cat, lang, sh, v) for sh, v in zip(mod['shapes'], mod['values'])]
                self.assertEqual(back[1][1], [want], (name, lang, mod['lines']))

    def test_unseen_gear_is_not_judged(self):
        """Надетого, на что действует ресурс, программа не видела — судить не о чем: не «позже» с выдуманной причиной
        («качество надетого уже полное»). Камням умений вещи не нужны: о них говорит план."""
        self.app.run.worn.clear()
        self.app.state_version += 1
        said = lambda en, level=None: (lambda a: (a['verdict'], a['why'], len(a['rows'])))(self.ask(en, level))        # noqa: E731
        unseen = ('uncounted', 'надетое не запомнено', 0)
        for en in ('Orb of Transmutation', 'Orb of Augmentation', 'Orb of Alchemy', 'Regal Orb', 'Exalted Orb', 'Chaos Orb', 'Gnawed Rib',
                   "Artificer's Orb", "Blacksmith's Whetstone", "Armourer's Scrap", 'Lesser Body Rune', 'Lesser Essence of the Body'):
            self.assertEqual(said(en), unseen, en)
        self.assertEqual(said('Orb of Annulment')[:2], ('hold', 'ждёт вещь с лишним свойством: снимает случайное'))
        self.assertNotEqual(said('Uncut Skill Gem (Level 3)', 3)[0], 'uncounted')
        self.wear(self.dagger())            # одно оружие: о нём ответ есть, о броне — по-прежнему нет
        self.assertNotEqual(said("Blacksmith's Whetstone")[0], 'uncounted')
        self.assertNotEqual(said('Regal Orb')[0], 'uncounted')
        self.assertEqual(said("Armourer's Scrap"), unseen)

    def test_why_quality_has_no_place(self):
        """Точильный камень: «качество надетого уже полное» — только об оружии с уроном; посоху он не нужен вовсе, а осквернённому качества не
        добавить: камень подождёт новой вещи. Деталь доспеха судит о доспехах, а не о кольцах."""
        said = lambda en: (lambda a: (a['verdict'], a['why'], len(a['rows'])))(self.ask(en))        # noqa: E731
        stone, scrap = "Blacksmith's Whetstone", "Armourer's Scrap"
        useless, full = ('needless', 'герою ничего не даёт', 0), ('hold', 'ждёт новую вещь: качество надетого уже полное', 0)
        self.wear(self.dagger(props=self.DAGGER + ['Качество: +20% (augmented)']))
        self.assertEqual(said(stone), full)
        self.wear(self.dagger(props=self.DAGGER) + '--------\nОсквернено\n')
        self.assertTrue(self.app.run.worn['weapon/']['item'].get('corrupted'))
        self.assertEqual(said(stone), ('hold', 'надетому почти не поможет', 0))
        # посох: урона героя с ним учебный план не считает, а что камень ему ни к чему — известно и так
        self.app.run.worn['weapon/']['item'] = {'base_en': 'Ashen Staff', 'cls_id': 'Staff', 'rarity': 'normal', 'lang': 'ru', 'mods': [], 'plain': [], 'props': []}
        self.app.state_version += 1
        self.assertEqual(said(stone), useless)
        with mock.patch.object(invest.craftdesk.Desk, 'nothing_sought', return_value=True):       # план в этом слоте ничего не ищет
            self.assertEqual(said(stone), useless)
        for key in [k for k in self.app.run.worn if k != 'weapon/']:
            del self.app.run.worn[key]
        self.app.state_version += 1
        self.assertEqual(said(scrap), ('uncounted', 'надетое не запомнено', 0))

    def test_an_empty_socket_goes_first(self):
        """Прибавка та же — первым место с пустым гнездом: сферы на гнездо там не нужно. Сильнее она заметно — первым то, что сильнее, а
        строка «или» говорит, что гнездо там пусто: без этого её читают «и туда нужна сфера»."""
        self.wear(tc.item_text('Шлемы', 'Волшебный', 'Маска с вуалью', props=['Уклонение: 400', 'Энергетический щит: 200'], ilvl=33,
                               mods=[tc.mod_text(self.cat, 'LifeRegeneration1')]))
        key = next(k for k, e in self.desk().worn.items() if e['item']['cls_id'] == 'Helmet')
        inv = self.inv('Body Rune')
        ans = inv.answer()
        self.assertEqual((ans['verdict'], [(o['key'], bool(o.get('orb'))) for o in ans['opts']]), ('put', [(self.coat[0], False), (key, True)]))
        free, orb = ans['opts']
        self.assertAlmostEqual(free['z'], orb['z'], places=6)

        def rows(*opts):
            got = invest.Words(inv).page(dict(ans, opts=[dict(o) for o in opts]))['rows']
            got = json.loads(json.dumps(i18n.render(got, 'ru', self.app.names('ru'), plain=True)))
            return [(r['sub'], (r['add'] or {}).get('name')) for r in got]
        need = "+ Сфера астромантии (Artificer's Orb)"
        self.assertEqual(rows(free, orb), [('Нательный доспех', None), ('Шлем', need)])
        self.assertEqual(rows(orb, free), [('Шлем', need), ('Нательный доспех · гнездо пусто', None)])
        self.assertEqual(rows(orb, orb), [('Шлем', need)] * 2)
        self.assertEqual(rows(free, free), [('Нательный доспех', None)] * 2)
        # порядок: разницы не видно — пустое гнездо; видно — то, что сильнее
        for more, first in ((0.05, 'free'), (0.5, 'orb')):
            got = inv.best([dict(free, tag='free'), dict(orb, tag='orb', z=free['z'] + more)])
            self.assertEqual([o['tag'] for o in got['opts']][0], first, more)

    def test_a_line_the_program_does_not_know(self):
        """Действие, которого программа не считает («+50 к духу, -1 за 2 уровня»), — «не считаю», а не «ничего не даёт»: и когда вещи под
        вставку на герое нет («Руна досягаемости» — в шлем); вставке не по уровню — её уровень; а сапог план не ждёт — «не вставить»."""
        for name, want in dict(dict.fromkeys(('Rune of the Blossom', 'Rune of Reach', 'Passion of Aldur', 'Lesser Rebirth Rune'),
                                             ('uncounted', 'что даст этот ресурс, программа не считает')),
                               **{"Farrul's Rune of the Chase": ('needless', 'в надетое не вставить')}).items():
            got = self.ask(name)
            self.assertEqual((got['verdict'], got['why']), want, name)
        self.assertEqual(self.inv('Rune of Reach').dark('Rune of Reach', self.coat[1]), None)       # только посоху и жезлу
        self.assertEqual(self.inv('Rune of the Blossom').dark('Rune of the Blossom', self.coat[1]), [0])
        got = self.ask('Idol of Thruldana')
        self.assertEqual((got['verdict'], got['why']), ('hold', 'с 50 уровня героя'))
        # снижает она то, чего программа не знает, — одной прибавкой не зовут
        self.assertEqual(self.ask('Greater Iron Rune')['verdict'], 'put')
        with mock.patch.object(invest.Invest, 'dark', return_value=[-5]):
            self.assertEqual(self.ask('Greater Iron Rune')['verdict'], 'uncounted')
        # что программа знает, то и судит: здоровье доспеху — число, похищение кинжалу — нет
        rune = 'Lesser Body Rune'
        self.assertEqual((self.inv(rune).dark(rune, self.coat[1]), self.inv(rune).dark(rune, self.arm[1])), ([], [5]))


class WornTest(HeroCase):
    """Один порог для ресурса и надетого: окно вещи, «Улучшение надетого» и F2 на сам ресурс говорят одно и то же — вещь словом «мало»,
    ресурс — «надетому почти не поможет»."""
    BIG = RunesTest.BIG

    @staticmethod
    def of_resource(why):
        return why and why.replace('мало', 'надетому почти не поможет')

    def nimble(self):
        """Уклонения у героя вдоволь: ещё полсотни ему незаметны, и шансы — от запаса, сопротивлений и атрибутов. Урон его посчитан,
        и ничто из надетого его не меняет."""
        self.enterContext(mock.patch.object(invest.Hero, 'priced', property(lambda _h: True)))
        self.wear(self.helmet(props=['Уклонение: 4000']))

    def window(self, text):
        """Окно F2 на надетый предмет."""
        app = self.app
        with app.cond:
            app.view_json('ru')
            self.assertTrue(app.take_copy(text, ts=300.0))
            return json.loads(app.view_json('ru'))['copy']['answer']

    def ruby(self, rarity, *mods, made=()):
        """made — свойства, сделанные ремеслом: второго такого на предмете не бывает, и сплавы на него не идут."""
        return tc.item_text('Кольца', rarity, 'Проба', 'Кольцо с рубином', ilvl=33, extra=[['+25% к сопротивлению огню (implicit)']],
                            mods=[tc.mod_text(self.cat, m) for m in mods] + [tc.mod_text(self.cat, m, how='Ремесленное ') for m in made])

    def helmet(self, rarity='Волшебный', mods=('LifeRegeneration1',), props=('Уклонение: 400', 'Энергетический щит: 200')):
        return tc.item_text('Шлемы', rarity, 'Маска с вуалью', props=list(props), ilvl=33, mods=[tc.mod_text(self.cat, m) for m in mods])

    def test_the_item_and_the_resource_agree(self):
        cases = ((self.ruby('Редкий', 'IncreasedLife4', 'FireResist3', made=['ColdResist3']), 'ring', 'noinvest', ['Gnawed Collarbone']),
                 (self.ruby('Редкий', 'IncreasedLife3', 'FireResist3', 'ColdResist3'), 'ring', 'try', ['Runic Alloy']),
                 (self.ruby('Редкий', 'IncreasedLife4', 'FireResist3', 'ColdResist3'), 'ring', 'noinvest', ['Runic Alloy']),
                 (self.dagger('LifeGainedFromEnemyDeath1', props=self.BIG), 'weapon', 'improve', ["Artificer's Orb", 'Iron Rune']),
                 (self.dagger('LifeGainedFromEnemyDeath1', rarity='Редкий', props=self.BIG), 'weapon', 'improve', ["Artificer's Orb", 'Iron Rune']),
                 (tc.item_text('Кинжалы', 'Обычный', 'Простой кинжал', props=self.BIG, ilvl=33), 'weapon', 'improve', ["Artificer's Orb", 'Iron Rune']),
                 (self.helmet(), 'helmet', 'try', ['Orb of Augmentation']))
        self.nimble()
        for text, slot, kind, uses in cases:
            with self.subTest(slot=slot, uses=uses):
                self.wear(text)
                a = self.window(text)
                d = self.served()
                up = i18n.render(d.upgrade_of(slot), 'ru', self.app.names('ru'), plain=True)
                self.assertEqual((a['kind'], a['tool']['text'], a['why'], d.calls(d.keys[slot])[0]), (kind, up['tool'], up['small'], uses))
                for en in uses:
                    got = self.ask(en)
                    self.assertEqual(got['verdict'], 'put' if kind != 'noinvest' else 'hold', en)
                    self.assertEqual(self.of_resource(a['why']), got['why'] if kind == 'noinvest' else None, en)
                    self.assertIn(slot, [{'Оружие': 'weapon', 'Шлем': 'helmet', 'Кольцо': 'ring'}[r['sub']] for r in got['rows']], en)

    def test_the_reason_not_to_invest(self):
        """Кость на это кольцо: шанс 17% — меньше 20%; окно вещи говорит то же, что окно кости. Руками: суффикс выпадет с долей
        40450 / (34200 + 40450) = 54,2%, среди трёх его вариантов сила от второй ступени или все характеристики — 32,1%."""
        text = self.ruby('Редкий', 'IncreasedLife4', 'FireResist3', made=['ColdResist3'])
        self.nimble()
        self.wear(text)
        a = self.window(text)
        self.assertEqual((a['kind'], a['why']), ('noinvest', 'мало: заметно усилит с шансом 17%, стоит от 20%'))
        self.assertEqual([(r['text'], r['odds']) for r in a['lines'][:1]], [('заметно усилит', '17%')])

    def test_the_first_evasion_is_worth_it(self):
        """То же кольцо у героя почти без уклонения (№ 41 списка находок): первые его полсотни — та же защита, что здоровье, и кость
        стоит вложить: к 17% добавилось «уклонение от +39»."""
        text = self.ruby('Редкий', 'IncreasedLife4', 'FireResist3', made=['ColdResist3'])
        self.wear(self.helmet(props=['Энергетический щит: 200']))
        self.wear(text)
        self.assertLess(self.served().totals()[0]['evasion'], 50)
        a = self.window(text)
        self.assertEqual((a['kind'], a['tool']['text']), ('try', 'Обглоданная ключица (Gnawed Collarbone)'))
        self.assertIn('уклонение от +', a['lines'][0]['text'])
        self.assertEqual(self.ask('Gnawed Collarbone')['verdict'], 'put')

    def test_the_alloy_of_the_ward(self):
        """«Рунный сплав» снимает случайное свойство кольца и кладёт +37–49 к руническому барьеру. Уйдёт сопротивление (два случая из трёх) —
        герой сильнее на 7%, а монстры следующей зоны бьют сильнее на 4%: шанс 2/3 = 67%. У кольца с 34 здоровья и потеря здоровья героя не
        ослабит (+2%) — вложить. С 49 здоровья ослабит (−1%), а в среднем выходит +4%: шаг, что может испортить, стоит от +5% — не вкладывать."""
        for mod, life, verdict, why, kind in (('IncreasedLife3', 436, 'put', None, 'try'),
                                              ('IncreasedLife4', 451, 'hold', 'мало: предмет может стать хуже', 'noinvest')):
            text = self.ruby('Редкий', mod, 'FireResist3', 'ColdResist3')
            self.nimble()
            self.wear(text)
            self.assertEqual(self.served().totals()[0]['life'], life)
            got = self.ask('Runic Alloy')
            self.assertEqual((got['verdict'], got['why'], [(r['sub'], r['value']) for r in got['rows']]),
                             (verdict, self.of_resource(why), [('Кольцо', '67%')]))
            a = self.window(text)
            self.assertEqual((a['kind'], a['tool']['text'], a['why'], a['lines'][0]['odds']), (kind, 'Рунный сплав (Runic Alloy)', why, '67%'))

    def test_what_a_swap_takes_is_unknown_without_the_damage(self):
        """Урон героя не посчитан счётом окна (не успел, не знает зверя): сплав, что снимет случайное свойство, не зовут, и руну урона другой не
        сменят — потери никто не увидел бы. Железо в шлеме — защита: что уйдёт, видно и так; пустому гнезду терять нечего."""
        self.wear(self.dagger('LifeGainedFromEnemyDeath1', props=self.BIG))
        self.wear(self.helmet(props=['Уклонение: 4000']))
        self.wear(self.ruby('Редкий', 'IncreasedLife3', 'FireResist3', 'ColdResist3'))
        d = self.desk()

        def rune(key, name):
            """Руна в единственном гнезде надетого."""
            item = d.worn[key]['item']
            self.app.run.worn[key]['item'] = craftdesk.rune_swap(self.cat, invest.sockets.with_socket(self.cat, item), None, d._rune_body(name, item))
            self.app.state_version += 1
        rune('weapon/', 'Lesser Desert Rune')
        rune(d.keys['helmet'], 'Lesser Iron Rune')
        with mock.patch.object(invest.sockets, 'can_add', lambda cat, item: 0):
            for known in (False, True):
                with mock.patch.object(invest.Hero, 'priced', property(lambda _h, known=known: known)):
                    self.assertTrue(self.hero()[0].hurts)           # прежний счёт кинжал видит, но слово не за ним
                    self.assertEqual([self.ask(en)['verdict'] for en in ('Greater Iron Rune', 'Greater Body Rune')], ['put' if known else 'hold', 'put'], known)
                    self.assertEqual(self.ask('Runic Alloy')['why'], None if known else 'надетому почти не поможет: предмет может стать хуже')

    def test_the_rune_of_the_ward(self):
        """Большая руна барьера в доспехе: +25 к его барьеру; запас героя 451 здоровья + 20 щита = 471, и это 5,3% — больше, чем растёт
        урон монстров за зону. Качество предмета множит и руну: на шлеме с качеством 20% она прибавит 30, но при запасе
        451 + 300 + 67 = 818 это 3,7% — мало."""
        def hat(base, *props):
            return tc.item_text('Шлемы', 'Редкий', 'Проба', base, props=list(props), ilvl=33, extra=[['Гнезда: S ']],
                                mods=[tc.mod_text(self.cat, 'IncreasedLife4')])
        for text, pool, verdict, value, line in (
                (hat('Маска с вуалью', 'Уклонение: 400', 'Энергетический щит: 20'), (451, 20, 0), 'put', 'выживаемость +5%', 'рунический барьер 0 → 25'),
                (hat('Руннокованая фамильная тиара', 'Качество: +20% (augmented)', 'Энергетический щит: 300',
                     'Рунический барьер: 67 (augmented)'), (451, 300, 67), 'hold', 'выживаемость +4%', 'рунический барьер 67 → 97')):
            self.wear(text)
            tot = self.served().totals()[0]
            self.assertEqual((tot['life'], tot['es'], tot['ward']), pool)
            got = self.ask('Greater Ward Rune')
            self.assertEqual((got['verdict'], [(r['sub'], r['value'], r['line'], r['note']) for r in got['rows']]),
                             (verdict, [('Шлем', value, line, 'наверняка')]))
            self.assertEqual(got['why'], None if verdict == 'put' else 'надетому почти не поможет: монстры следующей зоны бьют сильнее на 4%')

    def test_the_ward_of_a_hero_who_spends_it(self):
        """Умение или свойство вещи тратит барьер — в запас он не идёт, и сколько стоит прибавка к нему, программа не знает: так и
        сказано, а не «мало». Руна здоровья у того же героя — как у всех."""
        self.wear(tc.item_text('Шлемы', 'Редкий', 'Проба', 'Маска с вуалью', props=['Уклонение: 400', 'Энергетический щит: 20'], ilvl=33,
                               extra=[['Гнезда: S ']], mods=[tc.mod_text(self.cat, 'IncreasedLife4')]))
        real = heroinput.spent
        self.addCleanup(setattr, heroinput, 'spent', real)
        for spent, verdicts in ((set(), ['put', 'put']), ({'ward'}, ['uncounted', 'put'])):
            heroinput.spent = lambda *a, got=spent: got
            self.app.state_version += 1
            self.assertEqual([self.ask(en)['verdict'] for en in ('Greater Ward Rune', 'Greater Body Rune')], verdicts, spent)

    def test_a_rune_on_the_worn_weapon(self):
        """Руна железа, 16% физического урона: 120–180 станет 139–209 — +16%; белой вещи без шага «Крафта» её тоже называют. Синей
        «Крафт» берёт Руну мощи: план ищет здоровье, а 9 силы — это 18 здоровья."""
        for text, said in ((self.dagger('LifeGainedFromEnemyDeath1', props=self.BIG), [('Выживаемость героя', 4), ('Здоровье', None)]),
                           (tc.item_text('Кинжалы', 'Обычный', 'Простой кинжал', props=self.BIG, ilvl=33), 'урон +16%')):
            self.wear(text)
            a = self.window(text)
            lines = [(x['name'], x.get('rel')) for x in a['after']['lines']] if a['after'] else a['lines'][0]['text']      # урон этого героя счёт не судит: строка — о самом кинжале
            self.assertEqual((a['kind'], lines), ('improve', said))

    def test_an_item_to_replace(self):
        """Вещь, которую любая новая база лучше: редкое в неё не кладут, дешёвую сферу — пока окно вещи не говорит «НА ЗАМЕНУ»."""
        self.desk = self.served         # как у программы: находку, и белую базу тоже, судит окно
        off = 'ждёт новую вещь: эту лучше заменить'
        blue = self.helmet(props=['Уклонение: 40'])
        places = lambda en: [r['sub'] for r in self.ask(en)['rows']]        # noqa: E731
        self.wear(self.dagger())
        self.wear(blue)
        d = self.served()
        self.assertIn(d.keys['helmet'], d.orb_off())
        # окно вещи говорит «НА ЗАМЕНУ» — и дешёвой сфере там не место, и сущности
        a = self.window(blue)
        self.assertEqual((a['kind'], a['lines'][-1]['label'], places('Orb of Augmentation')), ('replace', 'искать', ['Оружие']))
        self.assertIsNone(d.upgrade_of('helmet'))
        got = self.ask('Lesser Essence of the Body')
        self.assertEqual((got['verdict'], got['why']), ('hold', off))
        # окно вещи на замену ещё не зовёт — дешёвую кладут, сущность нет
        with mock.patch.object(tc.craftdesk.Desk, 'going', lambda s, key: False):
            self.assertEqual(places('Orb of Augmentation'), ['Оружие', 'Шлем'])
            got = self.ask('Lesser Essence of the Body')
        self.assertEqual((got['verdict'], got['why']), ('hold', off))
        # кроме неё места нет — так и сказано
        with mock.patch.object(tc.craftdesk.Desk, 'nothing_sought', lambda s, slot: slot == 'weapon'):
            got = self.ask('Orb of Augmentation')
        self.assertEqual((got['verdict'], got['why']), ('hold', off))

    def test_a_slot_the_plan_leaves_alone(self):
        """План на этом слоте ничего не ищет: «Крафт» о нём молчит, и ресурсу там не место."""
        self.wear(self.dagger('LifeGainedFromEnemyDeath1', props=self.BIG))
        self.assertEqual(self.ask('Iron Rune')['rows'][0]['sub'], 'Оружие')
        with mock.patch.object(tc.craftdesk.Desk, 'nothing_sought', lambda d, slot: slot == 'weapon'):
            h, view = self.hero()
            inv = invest.Invest(h, resource(self.cat, 'Iron Rune'), view)
            self.assertEqual((inv.items(), [x for x in inv.whites() if x[0] == 'weapon']), ([], []))

    def test_a_failed_count_changes_nothing(self):
        """Мера сбилась — советы «Крафта» прежние, сбой сказан в журнале."""
        self.wear(self.dagger())
        text = self.helmet()
        self.wear(text)
        d = self.served()
        key = d.keys['helmet']
        plain = self.served()
        plain.weigh = None

        def broken(_desk):
            raise KeyError('x')
        d.weigh = broken
        with mock.patch.object(i18n, 'say') as said:
            got = d.answer('helmet', key, d.worn[key]['item'], 'worn')
        want = plain.answer('helmet', key, plain.worn[key]['item'], 'worn')
        self.assertIsNone(got.get('small'))
        self.assertEqual([str(got['answer'])] + [str(r['text']) for r in got['rows']], [str(want['answer'])] + [str(r['text']) for r in want['rows']])
        self.assertTrue(any('Ресурс не посчитан' in str(c.args[0]) for c in said.call_args_list))


class WeighedTest(HeroCase):
    """Порядок шагов надетого (Desk.weighed) при готовых ответах меры: что стоит своего, а что нет."""
    CORE, SOCK = ('Orb of Augmentation',), ("Artificer's Orb", 'Iron Rune')
    LITTLE = 'мало: проба'

    def setUp(self):
        super().setUp()
        self.wear(self.dagger())
        self.wear(WornTest.helmet(self))
        self.d = self.served()
        self.key = self.d.keys['helmet']
        self.item = self.d.worn[self.key]['item']
        self.sock = {'act': 'rune', 'side': None, 'sure': True, 'p': 1.0, 'uses': list(self.SOCK), 'mod': None, 'how': 'crafted', 'label': 'проба руны'}
        self.best = dict(self.sock, act='quality', uses=["Armourer's Scrap"], label='проба лучшего')

    def ways(self, small=(), best=None, sock=True, off=False):
        """(средства шагов окна, почему мало): small — чьи средства малы, best — ответ меры о лучшем для места."""
        d = self.d
        d._replace, d._order = {}, {}

        class Fake:
            def small(self, key, *names, then=None):
                return WeighedTest.LITTLE if names in small else None

            def best(self, key):
                return best
        with mock.patch.object(d, 'weigh', lambda _d: Fake()), mock.patch.object(d, '_measure', None), \
                mock.patch.object(d, 'worn_pre', lambda key, item: []), \
                mock.patch.object(d, 'grow_step', lambda key, item, a: self.sock if sock else None), \
                mock.patch.object(d, 'orb_off', lambda: {self.key} if off else set()):
            a = d.answer('helmet', self.key, self.item, 'worn')
            return a.get('replace'), d.calls(self.key), str(a['small']) if a.get('small') else None

    def test_the_order_of_steps(self):
        core, sock = list(self.CORE), list(self.SOCK)
        self.assertEqual(self.ways()[1:], ([core, sock], None))                                       # оба стоят своего: гнездо — «потом»
        self.assertEqual(self.ways(small=(self.SOCK,))[1:], ([core], None))                           # малое гнездо не называют
        self.assertEqual(self.ways(small=(self.CORE,))[1:], ([sock], None))                           # шаг мал — гнездо первым
        both = (self.CORE, self.SOCK)
        self.assertEqual(self.ways(small=both, best=(self.best, None))[1:], ([["Armourer's Scrap"]], None))         # лучшее из падающего
        self.assertEqual(self.ways(small=both, best=(self.best, self.LITTLE))[1:], ([["Armourer's Scrap"]], self.LITTLE))
        self.assertEqual(self.ways(small=both)[1:], ([core], self.LITTLE))                            # ничто не даст — шаг ядра и почему его мало

    def test_no_chance_is_a_number(self):
        """Шаг на удачу, что заметного не даст: «заметно усилит — 0%», а не строка без числа."""
        step = {'act': 'regal', 'side': None, 'sure': False, 'p': 0.0, 'uses': ['Regal Orb'], 'mod': None, 'how': 'crafted',
                'label': 'заметно усилит', 'note': None}
        d = self.desk()
        self.assertEqual(d.step_row(step)['odds'], '0%')
        self.assertEqual(d.step_row(dict(step, label=None))['odds'], None)
        self.assertEqual(d.step_row(dict(step, p=0.31))['odds'], '31%')

    def test_a_small_step_of_an_item_to_replace(self):
        """Вложить нечего, а новая база лучше — «на замену»; стоящий шаг остаётся."""
        both = (self.CORE, self.SOCK)
        self.assertTrue(self.ways(small=both, best=(self.best, self.LITTLE), off=True)[0])
        self.assertFalse(self.ways(off=True)[0])


# Тот же герой 68-го уровня на карте 68-го
MAP_LOG = LOG.replace('достигает 31 уровня', 'достигает 68 уровня').replace('level 33 area "G3_1"', 'level 68 area "MapWetlands"')


class MapsTest(HeroCase):
    """На картах порога зоны нет: валюту можно нагриндить. Верный шаг стоит любой видимой прибавки, шаг на удачу — планки крафта, как в окне самой
    вещи, и последнее слово — за этим окном."""
    log_text = MAP_LOG
    BIG = RunesTest.BIG

    def test_the_threshold_ends_with_the_campaign(self):
        """«Урон +4–6%» — в кампании мало (ItemsTest), на карте — вложить; советам надетому мера не нужна."""
        self.wear(self.dagger('LifeGainedFromEnemyDeath1', props=self.BIG))
        h, _v = self.hero()
        self.assertTrue(h.maps)
        m = invest.measure(h.d, h.hin)              # мера есть, но судит она одни вставки
        self.assertEqual((m.maps, m.best(h.d.keys['weapon']), m.small(h.d.keys['weapon'], 'Regal Orb')), (True, None, None))
        with mock.patch.object(craftplan, 'MAPS_FROM', 99):
            self.assertIsInstance(invest.measure(h.d, h.hin), invest.Measure)
        got = self.ask('Lesser Essence of Abrasion')
        self.assertEqual((got['verdict'], [r['value'] for r in got['rows']]), ('put', ['урон +4–6%']))

    def test_what_is_seen_as_a_percent(self):
        self.wear(self.dagger())
        h, _v = self.hero()
        inv = invest.Invest(h, resource(self.cat, 'Regal Orb'))
        sure = lambda damage, closed=(), z=0.0: inv.passes(                     # noqa: E731
            {'sure': True, 'z': z, 'mid': {'damage': damage, 'defence': 1.0, 'other': 0.0, 'closed': list(closed), 'broke': {}}})
        self.assertEqual((sure(1.006), sure(1.004), sure(1.0, ['res_fire'], 1.0), sure(1.0, ['res_fire'], 0.5)), (True, False, True, False))

    def lucky(self, *gains, slot='ring', **more):
        """Место шага на удачу с равными исходами gains (прибавки к итогу героя): (место, строка окна, причина)."""
        self.wear(self.dagger())
        h, view = self.hero()
        inv = invest.Invest(h, resource(self.cat, 'Exalted Orb'), view)
        o = dict(inv.lucky(slot, 'weapon/', h.item_at('weapon/'), [(1.0, 0.0, g) for g in gains], **more), slot=slot)
        w = invest.Words(inv)
        row = w.item_row(dict(o, slot='weapon'))
        return o, (row['value'], row['note']), inv.passes(o) or str(w.small_why(o))

    def test_a_step_of_luck_is_judged_as_the_item_is(self):
        """Шанс — доля исходов от herostats.WON процентов к итогу героя: тем же мерит удачу крафта окно самой вещи. Стоит шаг своего с шанса
        LUCK; а снимает он у вещи свойство и может её испортить — когда в среднем даёт ту же планку (craftcore.worth_risk)."""
        won = invest.herostats.WON / 100.0
        o, said, good = self.lucky(won, 0.01, 0.0, 0.0, 0.0)
        self.assertEqual((round(o['p'], 3), said, good), (0.2, ('20%', 'в среднем +1%'), True))
        o, said, good = self.lucky(won, 0.04, 0.0, 0.0, 0.0, 0.0)
        self.assertEqual((said, good), (('17%', 'в среднем +2%'), 'мало: заметно усилит с шансом 17%, стоит от 20%'))
        o, said, good = self.lucky(0.12, 0.12, 0.0, -0.02, takes=True)
        self.assertEqual((said, good), (('50%', 'в среднем +6%'), True))
        o, said, good = self.lucky(0.1, 0.1, 0.0, -0.04, takes=True)
        self.assertEqual((said, good), (('50%', 'в среднем +4%'), 'мало: предмет может стать хуже'))
        self.assertEqual(self.lucky(0.1, 0.0, -0.1, -0.1, takes=True)[2], 'мало: в среднем прибавки нет')

    def test_better_at_any_outcome(self):
        """Рунный сплав автора, 30.12: при любом исходе кольцо лучше на 1–3%, ни один до планки не дотянул — окно писало «ВЛОЖИТЬ», а шанс 0%.
        Такой шаг верный: не ясно только, на сколько."""
        o, said, good = self.lucky(0.015, 0.03, 0.03)
        self.assertEqual((o['p'], said, good), (0, ('+2–3%', 'наверняка'), True))
        self.assertEqual(self.lucky(0.03, 0.03, 0.0)[1:], (('0%', 'в среднем +2%'), 'мало: заметно усилит с шансом 0%, стоит от 20%'))

    def test_a_worse_new_item_stays_in_the_bag(self):
        """Новую базу, что вышла слабее надетой, не наденут: испортить она ничего не может, и среднюю не портит. Лучше ли — говорит итог героя:
        защиты прибавилось на зону, а урона убыло сильнее."""
        h, _view = (self.wear(self.dagger()), self.hero())[1]
        inv = invest.Invest(h, resource(self.cat, 'Orb of Alchemy'))
        new, own = (inv.lucky('ring', 'ring/', {}, [(1.0, 1.0, 0.1), (1.0, 0.4, -0.02), (2.0, 0.0, 0.0)], takes=True, new=x) for x in (True, False))
        self.assertEqual([(o['risky'], round(o['mean'], 3), inv.passes(o)) for o in (new, own)], [(False, 0.025, True), (True, 0.02, False)])

    def test_a_jewel_has_its_own_bar(self):
        """Строка самоцвета даёт около процента, поэтому его планка впятеро ниже."""
        self.assertEqual([round(self.lucky(0.012, 0.0, 0.0, slot=slot)[0]['p'], 2) for slot in ('ring', 'jewels')], [0, 0.33])

    def helmet(self):
        """Синий шлем, чья защита выше новой базы: его окно зовёт Большую сущность тела, а «потом» — руну в новое гнездо."""
        self.wear(self.dagger())
        self.wear(tc.item_text('Шлемы', 'Волшебный', 'Маска с вуалью', props=['Уклонение: 800', 'Энергетический щит: 500'], ilvl=68,
                               mods=[tc.mod_text(self.cat, 'LifeRegeneration1')]))
        d = self.served()
        self.assertEqual(d.calls(d.keys['helmet']), [['Greater Essence of the Body'], ["Artificer's Orb", 'Greater Iron Rune']])

    def test_the_essence_the_item_calls_goes_first(self):
        """Жёлтым шлем станет один раз: Сфера царей и сущность слабее уступают той, что зовёт его окно."""
        self.helmet()
        better = 'ждёт другую вещь: этой лучше Большая сущность тела (Greater Essence of the Body)'
        h, view = self.hero()
        for en in ('Regal Orb', 'Lesser Essence of Grounding'):
            inv = invest.Invest(h, resource(self.cat, en), view)
            got = invest.Words(inv).page(inv.answer())
            on = [str(r['sub']) for r in got['rows']]
            if got['verdict'] == 'hold':
                self.assertEqual((str(got['why']), on), (better, ['Шлем']), en)
            else:
                self.assertNotIn('Шлем', on, en)            # Сфера царей — кинжалу, шлему — нет
        got = self.ask('Greater Essence of the Body')
        self.assertEqual((got['verdict'], got['rows'][0]['sub']), ('put', 'Шлем'))

    def test_the_orb_names_the_rune_of_the_window(self):
        self.helmet()
        row = next(r for r in self.ask("Artificer's Orb")['rows'] if r['sub'] == 'Шлем')
        self.assertEqual(row['add']['name'], '+ Большая руна железа (Greater Iron Rune)')

    def test_the_window_of_the_item_has_the_last_word(self):
        """Вещь ждёт замены: ресурс, который зовёт её окно, всё равно вложить; другой ждёт другую вещь: «этой лучше <то, что зовёт окно>»; окно
        не зовёт ничего — ждёт новую: «эту лучше заменить»."""
        self.wear(self.dagger('LifeGainedFromEnemyDeath1', props=self.BIG))
        key = self.desk().keys['weapon']
        desk = tc.craftdesk.Desk
        said = {}
        for tag, calls in (('его', [['Greater Iron Rune']]), ('другое', [["Artificer's Orb", 'Greater Storm Rune']]), ('ничего', [])):
            with mock.patch.object(desk, 'orb_off', lambda d: {key}), mock.patch.object(desk, 'calls', lambda d, k, c=calls: c), \
                    mock.patch.object(desk, 'going', lambda d, k: False):
                got = self.ask('Greater Iron Rune')
            said[tag] = (got['verdict'], got['why'])
        self.assertEqual(said, {'его': ('put', None), 'другое': ('hold', 'ждёт другую вещь: этой лучше Большая руна шторма (Greater Storm Rune)'),
                                'ничего': ('hold', 'ждёт новую вещь: эту лучше заменить')})


class ElsewhereTest(HeroCase):
    """Сущность и вставка, что надетому сейчас ни к чему: «позже» и какой вещи они ждут, «не нужно» — когда не помогут ни на одной,
    «не считаю» — когда программа не знает их строки."""

    def setUp(self):
        super().setUp()
        self.wear(self.dagger('LifeGainedFromEnemyDeath1', props=RunesTest.BIG))

    def said(self, en, cells=0):
        """Окно о ресурсе: (слово, причина); cells — сколько гнёзд ещё можно сделать надетому."""
        with mock.patch.object(invest.sockets, 'can_add', lambda cat, item: cells):
            got = self.ask(en)
        self.assertTrue(got['verdict'] != 'hold' or got['why'], en)
        return got['verdict'], got['why']

    def test_the_item_it_waits_for(self):
        """Гнёзд у кинжала больше не сделать: руна ждёт другого оружия, и строка говорит, что она там даст."""
        self.assertEqual(self.said('Greater Iron Rune', 1)[0], 'put')
        self.assertEqual(self.said('Greater Iron Rune'), ('hold', 'ждёт другую вещь: Оружие · урон +18%'))

    def test_what_the_worn_item_hides(self):
        """Что руна тела даёт кинжалу, программа не знает, а шлему — знает: ждёт шлем. Шлем надет — руна на него и идёт."""
        self.assertEqual(self.said('Greater Body Rune'), ('hold', 'ждёт другую вещь: Шлем · здоровье +75'))
        self.wear(tc.item_text('Шлемы', 'Волшебный', 'Маска с вуалью', props=['Уклонение: 400', 'Энергетический щит: 200'], ilvl=33,
                               mods=[tc.mod_text(self.cat, 'LifeRegeneration1')]))
        self.assertEqual(self.said('Greater Body Rune', 1)[0], 'put')

    def test_nothing_for_this_hero(self):
        """Мана герою ничего не даёт, а сущность на урон от чар не идёт ни на одну вещь плана."""
        for en in ('Lesser Essence of the Mind', 'Lesser Essence of Sorcery'):
            self.assertEqual(self.said(en), ('needless', 'герою ничего не даёт'), en)

    def test_an_item_of_a_later_step(self):
        """Сапог нет ни на герое, ни в плане шага: руна скорости не нужна. Наденет их план дальше — подождёт; снял на пройденном шаге — не нужна."""
        rune, boots = "Farrul's Rune of the Chase", next(b['name'] for b in self.cat['bases'].values() if b.get('class') == 'Boots' and b.get('level') == 1)
        steps = [{'id': 'was', 'name': 'Был'}, {'id': 'now', 'name': 'Есть'}, {'id': 'then', 'name': 'Будет'}]

        def asked(**goal):
            h, view = self.hero()
            h.d.plan, h.d.pos = {'steps': steps, 'goals': [dict({'id': 'x', 'slot': 'boots', 'title': 'Проба (%s)' % boots}, **goal)] if goal else []}, 1
            words = invest.Words(invest.Invest(h, resource(self.cat, rune), view))
            a = words.i.answer()
            return a['verdict'], str(words.line(a))
        self.assertEqual(asked(use='then'), ('hold', 'надетому почти не поможет'))
        for goal in ({}, {'until': 'now'}, {'use': 'then', 'part': 'speed'}):
            self.assertEqual(asked(**goal), ('needless', 'в надетое не вставить'), goal)

    # --- само решение, по готовым исходам ---

    def judge(self, *found, reason='useless', seeks=(), planned=(), hurts=True):
        """Решение по исходам found: [(место, исход — effect или None, знает ли программа строку)] — (слово, причина, места)."""
        h, view = self.hero()
        inv, by = invest.Invest(h, resource(self.cat, 'Iron Rune'), view), {}
        for slot, eff, known in found:
            by.setdefault(slot, []).append((eff and eff(h), known))
        if not hurts:
            h.meter, h.damage0 = None, 0
        with mock.patch.object(inv, 'on_another', lambda slot, key: by.get(slot, ())), mock.patch.object(inv, 'planned', lambda: planned), \
                mock.patch.object(h.d.core, 'want_of', lambda slot: list(seeks)):
            ans = inv.elsewhere({'verdict': 'hold', 'reason': reason, 'opts': []})
        return (ans['verdict'], ans['reason']) + (([slot for slot, _key in ans['spots']],) if 'spots' in ans else (ans['stat'],) if 'stat' in ans else ())

    @staticmethod
    def effect(damage=1.0, defence=1.0, room=None, **up):
        """Исход: во сколько раз больше урон и выживаемость, что прибавилось к числам героя; room — {стат: сколько герою до его предела}."""
        def made(h):
            h.caps = dict(h.caps, **{s: (h.now.get(s) or 0) + x for s, x in (room or {}).items()})
            tot = invest.Totals({**h.now, **{s: (h.now.get(s) or 0) + by for s, by in up.items()}}, h.caps)
            return h.zoned({'damage': damage, 'defence': defence, 'other': 0.0, 'closed': [], 'broke': {}, 'tot': tot, 'new': {}})
        return made

    def test_the_places_named(self):
        """Называют места, где прибавка та же или почти та же; ниже порога кампании — «почти не поможет»."""
        near = [('weapon', self.effect(1.20), True), ('ring', self.effect(1.18), True), ('helmet', self.effect(1.12), True)]
        self.assertEqual(self.judge(*near), ('hold', 'other', ['weapon', 'ring']))
        self.assertEqual(self.judge(('weapon', self.effect(1.02), True)), ('hold', 'small'))
        self.assertEqual(self.judge(('weapon', self.effect(1.20), True), reason='magic'), ('hold', 'magic'))        # ждёт вещь другой редкости

    def test_a_resistance_near_its_cap(self):
        cold = lambda room: ('helmet', self.effect(defence=1.001, room={'res_cold': room}, res_cold=10), True)         # noqa: E731
        self.assertEqual([self.judge(cold(3)), self.judge(cold(8))], [('hold', 'capped', 'res_cold'), ('hold', 'small')])

    def test_what_the_program_does_not_know(self):
        """Строка незнакома — «не считаю»; но на другом месте ресурс знаком и там нужен — ждёт его. Барьер, который герой тратит, — тоже
        «не считаю», а здоровье, что стало барьером один к одному, посчитано: прибавки нет."""
        dark, same = ('weapon', self.effect(), False), ('weapon', self.effect(), True)
        self.assertEqual([self.judge(same), self.judge(dark), self.judge(same, hurts=False)], [('needless', 'useless')] + [('uncounted', 'unknown')] * 2)
        self.assertEqual(self.judge(dark, ('ring', self.effect(1.2), True)), ('hold', 'other', ['ring']))
        self.assertEqual(self.judge(('helmet', self.effect(ward=25), True)), ('uncounted', 'unknown'))
        self.assertEqual(self.judge(('helmet', self.effect(ward=25, life=-25), True)), ('hold', 'small'))
        self.assertEqual(self.judge(('helmet', None, True)), ('hold', 'small'))             # строка знакома, а посчитать её не вышло
        # не знает её на самом надетом: «почти не поможет» о ней не скажешь
        self.assertEqual([self.judge(same, reason='unknown'), self.judge(('ring', self.effect(1.02), True), reason='unknown'),
                          self.judge(('ring', self.effect(1.2), True), reason='unknown')], [('uncounted', 'unknown')] * 2 + [('hold', 'other', ['ring'])])

    def test_what_only_the_plan_asks_for(self):
        """Скорость, дух и ячейки оберегов итог героя не видит: нужны они или нет, говорит план. Атрибут пригодится всегда."""
        fast = 'helmet', self.effect(speed=5), True
        self.assertEqual([self.judge(fast, seeks=['speed']), self.judge(fast)], [('hold', 'other', ['helmet']), ('needless', 'useless')])
        self.assertEqual(self.judge(('helmet', self.effect(dex=6), True)), ('hold', 'small'))
        # духа умениям уже хватает: лишний вещи не ждёт, но и ненужным его не зовут
        for room, want in ((3, ('hold', 'other', ['helmet'])), (0, ('hold', 'small'))):
            self.assertEqual(self.judge(('helmet', self.effect(room={'spirit': room}, spirit=5), True), seeks=['spirit']), want, room)

    def test_a_rune_without_a_place(self):
        self.assertEqual([self.judge(reason='rune', planned=x) for x in ((), (True,), (False,))],
                         [('needless', 'rune'), ('hold', 'small'), ('uncounted', 'unknown')])
        self.assertEqual(self.judge(('weapon', self.effect(), True), reason='rune'), ('needless', 'useless'))
        # руна в доспех, которого на герое не видели: чисел у её строки в данных нет, но идёт она туда
        self.assertEqual(self.said('Rune of Reach')[0], 'uncounted')

    def test_the_level_is_worth_waiting_for(self):
        """Сущность не по уровню: свойство герою нужно — «с N уровня героя», не нужно — и ждать нечего."""
        for eff, want in ((self.effect(1.2), ('hold', 'level', 57)), (self.effect(), ('needless', 'useless', None))):
            h, view = self.hero()
            inv = invest.Invest(h, resource(self.cat, 'Lesser Essence of Abrasion'), view)
            inv.need, made = 57, eff(h)
            with mock.patch.object(inv, 'on_another', lambda slot, key, made=made: [(made, True)] * (slot == 'weapon')):
                got = inv.timed({'verdict': 'hold', 'reason': 'level', 'opts': []})
            self.assertEqual((got['verdict'], got['reason'], got.get('need')), want)


class OmenTest(HeroCase):
    """Предзнаменование само ничего не даёт: окно называет вещь, чей шаг его просит, — тем же средством и тем же шансом, что в окне вещи."""
    log_text = MAP_LOG
    NECRO, ECHO, LIGHT = 'Omen of Dextral Necromancy', 'Omen of Abyssal Echoes', 'Omen of Light'

    DARK = 'Очернённый '         # пометка очернённого свойства в копии

    def ring(self, step, rows=(), how=''):
        """Герой с кольцом, чьё окно советует шаг step; how — пометка его свойства."""
        self.wear(tc.item_text('Кольца', 'Редкий', 'Болезненный палец', 'Кольцо с топазом', ilvl=70, mods=[tc.mod_text(self.cat, 'LifeRegeneration1', how=how)]))
        real = tc.craftdesk.Desk.answer
        said = lambda d, slot, key, item, *a, **k: ({'kind': 'next', 'step': step, 'rows': list(rows)}        # noqa: E731
                                                    if key == d.keys['ring'] else real(d, slot, key, item, *a, **k))
        return mock.patch.object(tc.craftdesk.Desk, 'answer', said)

    def test_the_item_and_the_step(self):
        """Карточка кольца автора, 30.12, звала кость с «Предзнаменованием некромантии правши», а о самом предзнаменовании: «программа не считает»."""
        step = {'act': 'bone', 'uses': ['Ancient Collarbone', self.NECRO], 'odds': '32%', 'side': 'S', 'aim': 'поймать здоровье'}
        echo = {'label': '＋', 'text': 'Предзнаменование отголосков Бездны (Omen of Abyssal Echoes)', 'odds': '54%'}
        with self.ring(step, [{'label': 'поймать', 'text': 'здоровье', 'odds': '32%'}, echo]):
            got = {en: self.ask(en) for en in (self.NECRO, self.ECHO, 'Omen of Sinistral Necromancy')}
            bone = self.ask('Ancient Collarbone')
        row = got[self.NECRO]['rows'][0]
        self.assertEqual((got[self.NECRO]['verdict'], row['title'], row['sub'], row['add']['name'], row['value'], row['note']),
                         ('put', 'Болезненный палец', 'Кольцо', '+ Древняя ключица (Ancient Collarbone)', '32%', 'только суффикс'))
        row = got[self.ECHO]['rows'][0]
        self.assertEqual((row['add']['name'], row['value'], row['note']), (
            '+ Древняя ключица (Ancient Collarbone) + Предзнаменование некромантии правши (Omen of Dextral Necromancy)', '54%', ''))
        other = got['Omen of Sinistral Necromancy']
        self.assertEqual((other['verdict'], other['why'], other['rows']), ('hold', 'надетому сейчас не нужно', []))
        # и кость на том же кольце называет то же предзнаменование с тем же шансом
        self.assertEqual([r['line'] for r in bone['rows'] if r['sub'] == 'Кольцо'],
                         ['＋ Предзнаменование некромантии правши (Omen of Dextral Necromancy) · 32%'])

    def test_only_the_items_it_can_change_are_asked(self):
        """Окно вещи считается секунды, а надето их шестнадцать: спрашивают ту, чей шаг предзнаменование меняет, — по редкости и местам."""
        def asked(rarity, *mods, corrupted=False, dark=None):
            self.wear(tc.item_text('Кольца', rarity, 'Болезненный палец' if rarity == 'Редкий' else 'Кольцо с топазом', 'Кольцо с топазом' if rarity == 'Редкий' else None,
                                   ilvl=70, mods=[tc.mod_text(self.cat, m, how=self.DARK * (m == dark)) for m in mods]) + ('--------\nОсквернено\n' if corrupted else ''))
            key, seen = self.desk().keys['ring'], []
            with mock.patch.object(tc.craftdesk.Desk, 'answer', lambda _d, _slot, k, _item, *_a, **_k: seen.append(k)):
                got = {en: (seen.clear(), self.ask(en)['verdict'], key in seen)[1:] for en in (self.NECRO, self.LIGHT, 'Omen of Dextral Coronation', 'Omen of the Liege')}
            self.assertEqual({v for v, _x in got.values()}, {'hold'})
            return [x for _v, x in got.values()]
        full = 'IncreasedLife3', 'IncreasedMana3', 'IncreasedAccuracy3', 'FireResist3', 'ColdResist3', 'LightningResist3'
        self.assertEqual([asked('Редкий', 'FireResist3'), asked('Редкий', *full), asked('Волшебный', 'FireResist3'), asked('Редкий', 'FireResist3', corrupted=True)],
                         [[True, False, False, True], [False] * 4, [True, False, True, True], [False] * 4])
        self.assertEqual(asked('Редкий', *full, dark='FireResist3'), [True, True, False, True])        # место освободит «Предзнаменование света»

    def test_a_sure_step_says_what_it_takes_off(self):
        step = {'act': 'clear', 'uses': [self.LIGHT, 'Orb of Annulment'], 'odds': 'наверняка', 'side': 'S', 'aim': 'снять «+5 к силе»'}
        with self.ring(step, how=self.DARK):
            row = self.ask(self.LIGHT)['rows'][0]
        self.assertEqual((row['add']['name'], row['value'], row['note'], row['line']), ('+ Сфера отмены (Orb of Annulment)', 'наверняка', '', 'снять «+5 к силе»'))

    def test_a_step_that_comes_later(self):
        with self.ring({'act': 'exalt', 'uses': ['Exalted Orb'], 'odds': '20%'}), mock.patch.object(tc.craftdesk.Desk, 'worn_order', lambda *_a: (None, 'потом')), \
                mock.patch.object(tc.craftdesk.Desk, 'step_row', lambda *_a: {'act': 'bone', 'uses': ['Ancient Collarbone', self.NECRO], 'odds': '25%', 'side': 'S'}):
            row = self.ask(self.NECRO)['rows'][0]
        self.assertEqual((row['value'], row['note']), ('25%', 'потом'))

    def test_gear_the_program_has_not_seen(self):
        got = self.ask(self.NECRO)
        self.assertEqual((got['verdict'], got['why']), ('uncounted', 'надетое не запомнено'))

    def test_the_copy_of_an_omen(self):
        """Узнают предзнаменования по правилам крафта; о других, которых крафт не берёт, — «программа не считает»."""
        for name, want in (('Предзнаменование некромантии правши', ('omen', self.NECRO)), ('Предзнаменование властителя', ('omen', 'Omen of the Liege'))):
            got = invest.read(self.cat, {'cls_id': 'Omen', 'name': name, 'lang': 'ru', 'at': 1.0})
            self.assertEqual((got['kind'], got['en']), want)
        self.assertEqual(invest.read(self.cat, {'cls_id': 'Omen', 'name': 'Omen of Whittling', 'lang': 'en', 'at': 1.0})['kind'], 'other')
        self.assertFalse(invest._omens(self.cat) & set(invest._known(self.cat)))      # «Крафт» меряет предзнаменованием шаг, а не его самого


class SkillsTest(HeroCase):
    """Ресурсы умений: порядок плана, ступени камней, уровень героя, дух, гнёзда."""

    @staticmethod
    def holder(title, level, have=True, n=2, sups=()):
        """Держатель «Игры»: умение, уровень его камня, сколько гнёзд, камни поддержки [(стоит, следующий)]."""
        goal = {'id': title, 'title': title}
        cell = lambda t: {'id': t, 'title': t} if t else None      # noqa: E731
        return {'id': 'skill:' + title, 'base': {'have': goal if have else None, 'next': None if have else goal}, 'socks': {'n': n, 'by': 'orb'},
                'parts': [{'have': {'id': 'level', 'part': 'level', 'title': str(level)} if have else None}]
                + [{'have': cell(a), 'next': cell(b)} for a, b in sups]}

    def ways(self, en, level, *holders, **now):
        """Ответ Invest на камень или сферу у героя с такими умениями: (вывод, причина, [(камень, с, до)], ответ целиком)."""
        if not self.app.run.worn:
            self.wear(self.dagger())
        h, _v = self.hero()
        h.now = dict(h.now, **dict({'spirit': 100}, **now))
        plan = {'goals': [dict(r['base']['have'] or r['base']['next'], kind='skill') for r in holders]}
        h.d.spirit = functools.partial(limits.Prep(self.cat, plan).joins, [])       # дух считают по плану из этих умений
        self.inv = invest.Invest(h, resource(self.cat, en, level), {'holders': list(holders)})
        a = self.inv.answer()
        return a['verdict'], a['reason'], [(o['skill']['gem']['name'], o['skill']['level'] if o['skill']['have'] else None, o.get('to')) for o in a['opts']], a

    VIPER, SHROUD, KNIVES, JAGGED = ('Удар гадюки (Viper Strike)', 'Покров (Shroud)', 'Бесплотные ножи (Ethereal Knives)', 'Зазубренная кромка (Jagged Edge)')

    def test_levels_in_the_order_of_the_plan(self):
        """Стоят все: сначала тот, чей уровень усилит героя, за ним те, чью пользу счёт не видит, — порядком плана; у кого уровень уже есть — мимо;
        камень духа — только умениям духа."""
        hs = self.holder(self.VIPER, 8), self.holder(self.SHROUD, 7), self.holder(self.KNIVES, 8), self.holder(self.JAGGED, 7)
        self.assertEqual(self.ways('Uncut Skill Gem (Level 9)', 9, *hs)[:3],
                         ('put', 'next', [('Viper Strike', 8, 9), ('Shroud', 7, 9), ('Ethereal Knives', 8, 9)]))
        self.assertEqual(self.ways('Uncut Skill Gem (Level 8)', 8, *hs)[:3], ('put', 'next', [('Shroud', 7, 8)]))
        self.assertEqual(self.ways('Uncut Skill Gem (Level 7)', 7, *hs)[:3], ('needless', 'levels', []))
        self.assertEqual(self.ways('Uncut Spirit Gem (Level 8)', 8, *hs)[:3], ('put', 'next', [('Jagged Edge', 7, 8)]))
        self.assertEqual(self.ways('Uncut Spirit Gem (Level 8)', 8, *hs[:3])[:3], ('needless', 'none', []))

    def test_a_skill_that_is_off(self):
        """Умению, которое выключил надетый предмет («Не может использовать атаки снарядами»), камня не предлагают; годился бы он только ему —
        окно называет причину строкой игры, а не «в плане нет умения под такой камень»."""
        why, two = 'пока: «Хватка тирании» · Не может использовать атаки снарядами', [self.holder(self.KNIVES, 1, have=False), self.holder(self.VIPER, 6)]
        said = lambda en, n, *hs, off=True: self.said_off(en, n, hs, {self.KNIVES: why} if off else {})        # noqa: E731
        self.assertEqual(said('Uncut Skill Gem (Level 7)', 7, *two, off=False)[2], ['Ethereal Knives', 'Viper Strike'])
        self.assertEqual(said('Uncut Skill Gem (Level 7)', 7, *two)[2], ['Viper Strike'])
        for en, n in (('Uncut Skill Gem (Level 7)', 7), ('Uncut Support Gem (Level 1)', 1)):
            self.assertEqual(said(en, n, two[0]), ('hold', why, []), en)
        self.assertNotEqual(said('Uncut Spirit Gem (Level 8)', 8, two[0])[1], why)       # камню духа это умение и так не место

    def said_off(self, en, level, holders, barred):
        self.ways(en, level, *holders)
        inv = self.inv
        inv.d.plan = dict(inv.d.plan, goals=[dict(r['base']['have'] or r['base']['next'], kind='skill') for r in holders])
        inv = invest.Invest(inv.h, inv.res, {'holders': list(holders), 'barred': barred})
        a = inv.answer()
        return a['verdict'], str(invest.Words(inv).line(a) or ''), [o['skill']['gem']['name'] for o in a['opts']]

    def raised(self, **ups):
        """Ответ счёта о другом уровне камня — готовый: {камень: (урон, защита) — во сколько раз сильнее}; чего нет — счёт не видит."""
        ups = {name.replace('_', ' '): x for name, x in ups.items()}
        return mock.patch.object(invest.Hero, 'raised', lambda _h, asks: [
            ups.get(s['gem']['name']) and {'damage': (ups[s['gem']['name']][0],) * 2, 'defence': ups[s['gem']['name']][1]} for s, _n in asks])

    def said(self, level, *hs, kind='Skill', **now):
        """Окно о камне: (слово, причина, [(умение, число)])."""
        a = self.ways('Uncut %s Gem (Level %d)' % (kind, level), level, *hs, **now)[3]
        w = invest.Words(self.inv)
        return a['verdict'], str(w.line(a) or ''), [(o['skill']['gem']['name'], str(w.skill_row(o)['value'])) for o in a['opts']]

    def test_the_place_that_strengthens_the_hero_goes_first(self):
        """Автор, 30.12: камень умения 18 звал «Подношение боли» без числа, а весь урон героя — у компаньонов. Порядок и число — на сколько сильнее
        станет герой: урон, выживаемость или вместе; чего счёт не видит — без числа, ниже посчитанного."""
        hs = self.holder(self.SHROUD, 7), self.holder(self.VIPER, 7), self.holder(self.KNIVES, 7)
        much = dict(str=300, dex=300, int=300)
        with self.raised(Viper_Strike=(1.021, 1.0), Ethereal_Knives=(1.0, 1.042)):
            self.assertEqual(self.said(9, *hs, **much)[2], [('Ethereal Knives', 'выживаемость +4%'), ('Viper Strike', 'урон +2%'), ('Shroud', '')])
        with self.raised(Viper_Strike=(1.021, 1.03), Ethereal_Knives=(1.0, 1.042)):
            self.assertEqual(self.said(9, *hs, **much)[2][0], ('Viper Strike', 'урон +2% · выживаемость +3%'))

    def test_a_gem_that_gives_almost_nothing(self):
        """Камень духа 18 автора: рою он даёт +63%, а рой — полпроцента урона героя. Порога у камня нет — другого применения у него нет: вложить и ради
        десятой процента, числом с десятой."""
        one, two = self.holder(self.VIPER, 7), self.holder(self.KNIVES, 7)
        with self.raised(Viper_Strike=(1.0028, 1.0), Ethereal_Knives=(1.0, 1.0044)):
            got = self.said(9, one, two)
            self.assertEqual((got[0], got[2]), ('put', [('Ethereal Knives', 'выживаемость +0,4%'), ('Viper Strike', 'урон +0,3%')]))
        with self.raised(Ethereal_Knives=(1.0006, 1.0)):        # чью пользу счёт не видит — ниже любой посчитанной
            got = self.said(9, one, two)
            self.assertEqual((got[0], got[2]), ('put', [('Ethereal Knives', 'урон +0,1%'), ('Viper Strike', '')]))

    def test_a_gem_that_gives_nothing(self):
        """Прибавки нет или она отрицательная — камень не нужен; а есть другое место — такое не называют и строкой «или»."""
        one, two = self.holder(self.VIPER, 7), self.holder(self.KNIVES, 7)
        for k, said in ((1.0003, 'урон 0%'), (0.997, 'урон −0,3%')):
            with self.raised(Viper_Strike=(k, 1.0)):
                self.assertEqual(self.said(9, one), ('needless', 'герой сильнее не станет', [('Viper Strike', said)]))
                got = self.said(9, one, two)            # пользу второго счёт не видит
                self.assertEqual((got[0], got[2]), ('put', [('Ethereal Knives', '')]))
                self.assertEqual(self.said(9, one, self.holder(self.KNIVES, 1, have=False))[2], [('Ethereal Knives', '')])
            with self.raised(Viper_Strike=(k, 1.0), Ethereal_Knives=(1.05, 1.0)):
                self.assertEqual(self.said(9, one, two)[2], [('Ethereal Knives', 'урон +5%')])

    def test_an_attribute_that_may_be_short(self):
        """Счёт атрибутов отстаёт от игры: из 41 камня, что автор поднял и играл с ним, 14 просили больше, чем насчитала программа. Поэтому нехватка
        не меняет ни слова, ни порядка — строка называет, сколько нужно."""
        need = attrneed.gem_need(self.cat['rules'], next(g for g in self.cat['gems'].values() if g.get('name') == 'Viper Strike').get('req'), 9)
        few = dict(dict(str=300, dex=300, int=300), **{a: n - 1 for a, n in need.items()})
        with self.raised(Viper_Strike=(1.05, 1.0), Shroud=(1.02, 1.0)):
            got = self.said(9, self.holder(self.SHROUD, 7), self.holder(self.VIPER, 7), **few)
        self.assertEqual(got, ('put', 'может не хватить: ловкость {dex}, интеллект {int}'.format(**need), [('Viper Strike', 'урон +5%'), ('Shroud', 'урон +2%')]))

    def test_a_missing_skill_goes_first(self):
        """Умения плана, которого ещё нет, — раньше уровней; из двух — старшей ступени: младшую сделает и младший камень. Ступень
        выше камня из него не выйдет."""
        by = {}
        for g in self.cat['gems'].values():
            if g.get('type') != 'support' and g.get('level') in (1, 5) and not g.get('spirit') and g['name'] != 'Viper Strike':
                by.setdefault(g['level'], g['name'])
        young, old = by[1], by[5]
        hs = self.holder(self.VIPER, 3), self.holder(young, 1, have=False), self.holder(old, 5, have=False)
        self.assertEqual(self.ways('Uncut Skill Gem (Level 9)', 9, *hs)[2], [(old, None, 9), (young, None, 9), ('Viper Strike', 3, 9)])
        self.assertEqual(self.ways('Uncut Skill Gem (Level 4)', 4, *hs)[2], [(young, None, 4), ('Viper Strike', 3, 4)])

    def test_the_hero_level_and_the_spirit(self):
        """Камень 10 уровня герою 31-го рано (нужен 36-й — таблица игры); умение, на которое не хватает духа, — после уровней,
        а одно — «позже»."""
        need = self.cat['rules']['gemHero'][9]
        got = self.ways('Uncut Skill Gem (Level 10)', 10, self.holder(self.VIPER, 8))
        self.assertEqual((got[:2], got[3]['need']), (('hold', 'hero'), need))
        self.assertGreater(need, 31)
        takes = next(g for g in self.cat['gems'].values() if g.get('name') == 'Jagged Edge')['spirit'][-1]
        self.assertGreater(takes, 0)
        got = self.ways('Uncut Spirit Gem (Level 8)', 8, self.holder(self.JAGGED, 1, have=False), spirit=takes - 1)
        self.assertEqual((got[:2], got[3]['need']), (('hold', 'spirit'), takes))
        self.assertEqual(self.ways('Uncut Spirit Gem (Level 8)', 8, self.holder(self.JAGGED, 1, have=False), spirit=takes)[0], 'put')

    @classmethod
    def monster(cls, title, level, first=7, **kw):
        """Плитка умения, в чьём камне сидит монстр: с какого уровня его огранивают, каталог не знает (у шаблона 0) — это
        начальная ступень плитки (first; None — план её не назвал)."""
        h = cls.holder(title, level, **kw)
        h['parts'][0]['rungs'] = [{'title': str(n), 'start': n == first} for n in range(first or 7, 21)]
        return h

    SPECTRE, BOAR = 'Призрак: Заряженный подвижник (Spectre: Powered Zealot)', 'Компаньон: Свирепый хряк (Companion: Diretusk Boar)'

    def test_an_uncut_skill_gem_raises_a_gem_with_a_monster(self):
        """Камень, в котором уже сидит монстр, поднимают тем же неогранённым камнем умения (ответ разработчиков игры о
        призраках, 05.04.2025); нового огранивают с уровня, который назвал план."""
        name, ask = 'Spectre: {0}', lambda n, h: self.ways('Uncut Skill Gem (Level %d)' % n, n, h)
        self.assertEqual(ask(9, self.monster(self.SPECTRE, 7))[:3], ('put', 'next', [(name, 7, 9)]))
        self.assertEqual(ask(9, self.monster(self.SPECTRE, 9))[:3], ('needless', 'levels', []))
        bare = self.monster(self.SPECTRE, 7)
        bare['parts'][0]['have'] = None         # ступень не отмечена — уровень начальный
        self.assertEqual(ask(9, bare)[:3], ('put', 'next', [(name, 7, 9)]))
        new = self.monster(self.SPECTRE, 7, have=False)
        self.assertEqual(ask(9, new)[:3], ('put', 'next', [(name, None, 9)]))
        self.assertEqual(ask(7, new)[:3], ('put', 'next', [(name, None, 7)]))
        self.assertEqual(ask(6, new)[:3], ('needless', 'none', []))
        # сколько духа займёт призрак, этот план не говорит: по начальной цене шаблона о нехватке не судят
        self.assertEqual(self.ways('Uncut Skill Gem (Level 9)', 9, new, spirit=0)[:3], ('put', 'next', [(name, None, 9)]))
        self.assertEqual(self.ways('Uncut Spirit Gem (Level 8)', 8, self.monster(self.SPECTRE, 7))[:3], ('needless', 'none', []))

    def test_a_gem_with_a_monster_among_the_others(self):
        """Место среди остальных — по тем же правилам: чего нет — раньше, старшая ступень первой; потом уровни: раньше те, чью прибавку видно."""
        young = next(g['name'] for g in self.cat['gems'].values()
                     if g.get('type') != 'support' and g.get('level') == 1 and not g.get('spirit') and g['name'] != 'Viper Strike')
        hs = self.holder(young, 1, have=False), self.monster(self.BOAR, 7, have=False), self.monster(self.SPECTRE, 7), self.holder(self.VIPER, 3)
        self.assertEqual(self.ways('Uncut Skill Gem (Level 9)', 9, *hs)[2], [('Companion: {0}', None, 9), (young, None, 9), ('Viper Strike', 3, 9)])
        self.assertEqual(self.ways('Uncut Skill Gem (Level 9)', 9, *hs[2:])[2], [('Viper Strike', 3, 9), ('Spectre: {0}', 7, 9)])
        self.assertEqual(self.ways('Uncut Skill Gem (Level 6)', 6, *hs)[2], [(young, None, 6), ('Viper Strike', 3, 6)])

    def test_the_plan_is_asked_only_about_a_gem_with_a_monster(self):
        """План не назвал, с какого уровня огранивают, или назвал не числом — о таком камне молчим; умение предмета с лесенкой в
        плане (скелет-воин скипетра, в каталоге тоже 0) камнем по-прежнему не поднять."""
        for h in (self.monster(self.SPECTRE, 7, first=None), self.monster('Приспешник скелет-воин (Skeletal Warrior)', 1, first=1)):
            self.assertEqual(self.ways('Uncut Skill Gem (Level 9)', 9, h)[:3], ('needless', 'none', []))
        for bad in ('семь', '', None, '7²'):
            h = self.monster(self.SPECTRE, 7)
            h['parts'][0]['rungs'] = [{'title': bad, 'start': True}]
            self.assertEqual(self.ways('Uncut Skill Gem (Level 9)', 9, h)[:3], ('needless', 'none', []), bad)
        h = self.monster(self.SPECTRE, 7)
        h['base']['have']['fromNode'] = True
        self.assertEqual(self.ways('Uncut Skill Gem (Level 9)', 9, h)[:3], ('needless', 'none', []))

    def test_a_skill_of_an_item_takes_no_gem(self):
        """Умение предмета или узла Восхождения камнем не поднять."""
        h = self.holder(self.VIPER, 3)
        h['base']['have']['fromItem'] = True
        self.assertEqual(self.ways('Uncut Skill Gem (Level 9)', 9, h)[:3], ('needless', 'none', []))
        self.assertEqual(self.ways('Uncut Skill Gem (Level 9)', 9, dict(self.holder(self.VIPER, 3), drop=True))[:3], ('needless', 'none', []))

    def test_support_gems(self):
        """Камень поддержки: старшая ступень, что из него выйдет, — раньше; некуда вставить — так и сказано."""
        chain, brutal = 'Цепь I (Chain I)', 'Жестокость II (Brutality II)'
        tier = {g['name']: g['level'] for g in self.cat['gems'].values() if g.get('type') == 'support' and g.get('level')}
        n, late = tier['Brutality II'], max(tier, key=tier.get)
        self.assertEqual(tier['Chain I'], 1)
        self.assertTrue(1 < n < tier[late])
        hs = self.holder(self.VIPER, 8, sups=[(None, chain)]), self.holder(self.KNIVES, 8, sups=[(None, brutal)])
        got = self.ways('Uncut Support Gem (Level %d)' % n, n, *hs)[3]
        self.assertEqual([(o['skill']['gem']['name'], o['support']['name']) for o in got['opts']],
                         [('Ethereal Knives', 'Brutality II'), ('Viper Strike', 'Chain I')])
        got = self.ways('Uncut Support Gem (Level 1)', 1, *hs)[3]
        self.assertEqual([o['support']['name'] for o in got['opts']], ['Chain I'])
        full = self.holder(self.VIPER, 8, n=1, sups=[(brutal, None), (None, chain)])
        self.assertEqual(self.ways('Uncut Support Gem (Level 1)', 1, full)[:2], ('hold', 'sockets'))
        self.assertEqual(self.ways('Uncut Support Gem (Level 1)', 1, self.holder(self.VIPER, 8, sups=[(brutal, late)]))[:2], ('needless', 'supports'))

    def test_of_equal_steps_the_hero_chooses(self):
        """Ступень одна — раньше место, где герою прибавится больше; так же и гнездо Сферы златокузнеца. Не посчитать — порядок плана."""
        one = [g['name'] for g in self.cat['gems'].values() if g.get('type') == 'support' and g.get('level') == 1 and not g.get('spirit')][:2]
        titles = ['Проба (%s)' % x for x in one]
        hs = [self.holder(who, 8, n=1, sups=[(None, x)]) for who, x in zip((self.VIPER, self.KNIVES), titles)]
        tight = [self.holder(who, 8, n=1, sups=[('Жестокость II (Brutality II)', None), (None, x)]) for who, x in zip((self.VIPER, self.KNIVES), titles)]
        orb = self.cat['rules']['gemSockets']['orbs']['3']
        first = lambda en, level, rows: self.ways(en, level, *rows)[3]['opts'][0]['skill']['gem']['name']        # noqa: E731
        for gains, want in (({'Viper Strike': 0.02, 'Ethereal Knives': 0.1}, 'Ethereal Knives'), ({}, 'Viper Strike')):
            with mock.patch.object(invest.Invest, 'with_support', lambda _i, s, _new, _old=None, gains=gains: gains.get(s['gem']['name'])):
                self.assertEqual((first('Uncut Support Gem (Level 1)', 1, hs), first(orb, None, tight)), (want, want))

    def test_a_support_gem_the_game_gives_once(self):
        """«Ясность ума I» уже стоит в одном умении — второй такой игра не вставит и в другое (gamedata.single_supports): ни неогранённый
        камень, ни сфера златокузнеца ради неё не нужны. Обычный камень повторить можно, а ступень II — уже другой камень."""
        clarity, higher, chain = 'Ясность ума I (Clarity I)', 'Ясность ума II (Clarity II)', 'Цепь I (Chain I)'
        orb = self.cat['rules']['gemSockets']['orbs']['3']
        two = lambda gem, *then: (self.holder(self.VIPER, 8, sups=[(gem, None)]),                          # noqa: E731
                                  self.holder(self.KNIVES, 8, sups=[(None, x) for x in (gem, *then)]))
        cut = lambda n, *hs: [(o['skill']['gem']['name'], o['support']['name']) for o in                   # noqa: E731
                              self.ways('Uncut Support Gem (Level %d)' % n, n, *hs)[3]['opts']]
        self.assertEqual(cut(1, *two(chain)), [('Ethereal Knives', 'Chain I')])
        self.assertEqual(self.ways('Uncut Support Gem (Level 1)', 1, *two(clarity))[:2], ('needless', 'supports'))
        self.assertEqual(cut(1, *two(clarity, chain)), [('Ethereal Knives', 'Chain I')])
        self.assertEqual(cut(4, *two(clarity, higher)), [('Ethereal Knives', 'Clarity II')])
        # у второго умения два гнезда: третье нужно, когда ждут три камня, а не два и ещё один такой же
        self.assertEqual(self.ways(orb, None, *two(chain, clarity, higher))[3]['opts'][0]['support']['name'], 'Clarity II')
        self.assertEqual(self.ways(orb, None, *two(clarity, chain, higher))[:2], ('needless', 'links'))
        # камень стоит в умении надетого предмета, которого в плане нет
        h, _v = self.hero()
        for gem, much in ((chain, ['Chain I']), (clarity, [])):
            view = {'holders': [self.holder(self.KNIVES, 8, sups=[(None, gem)])], 'itemSkills': [{'skill': 'Zz', 'supports': [gem]}]}
            got = invest.Invest(h, resource(self.cat, 'Uncut Support Gem (Level 1)', 1), view).answer()
            self.assertEqual([o['support']['name'] for o in got['opts']], much)

    HEAL, MIND1, MIND2, CHAIN = 'Оздоровление (Convalescence)', 'Ясность ума I (Clarity I)', 'Ясность ума II (Clarity II)', 'Цепь I (Chain I)'

    def test_a_support_gem_that_takes_spirit(self):
        """Камень поддержки, который сам берёт дух: не хватит — умение с ним не включится, «позже»; среди других мест он последний, и
        строка говорит, сколько нужно. Камень без своего духа вставляют всегда — и когда счёт программы больше духа героя."""
        gems = {g['name']: g for g in self.cat['gems'].values()}
        need = gems['Convalescence']['spirit'][-1] + gems['Clarity II']['spirit'][-1]
        self.assertEqual((need, gems['Clarity II']['level']), (50, 4))
        ask = lambda spirit, *hs: self.ways('Uncut Support Gem (Level 4)', 4, *hs, spirit=spirit)      # noqa: E731
        for old in (None, self.MIND1):          # в пустое гнездо — и на место младшей ступени: её дух освободится
            heal = self.holder(self.HEAL, 8, sups=[(old, self.MIND2)])
            got = ask(need - 1, heal)
            self.assertEqual((got[:2], got[3]['need'], got[3]['opts'][0]['support']['name']), (('hold', 'spirit'), need, 'Clarity II'), old)
            self.assertEqual(ask(need, heal)[0], 'put', old)
        viper = self.holder(self.VIPER, 8, sups=[(None, self.CHAIN)])
        got = ask(need - 1, heal, viper)
        self.assertEqual([(o['support']['name'], o['spirit']) for o in got[3]['opts']], [('Chain I', 0), ('Clarity II', need)])
        self.assertEqual(ask(need, heal, viper)[3]['opts'][0]['support']['name'], 'Clarity II')
        self.assertEqual(ask(5, self.holder(self.HEAL, 8, sups=[(None, self.CHAIN)]))[0], 'put')

    def test_a_socket_for_a_support_gem_that_takes_spirit(self):
        """Гнездо открывают под камень, который умению можно вставить сейчас; ждёт умение лишь того, на какой нет духа, — «позже»."""
        orb = self.cat['rules']['gemSockets']['orbs']['3']
        heal = lambda *then: self.holder(self.HEAL, 8, n=1, sups=[('Цепь II (Chain II)', None)] + [(None, x) for x in then])      # noqa: E731
        got = self.ways(orb, None, heal(self.MIND2), spirit=49)
        self.assertEqual((got[:2], got[3]['need']), (('hold', 'spirit'), 50))
        self.assertEqual(self.ways(orb, None, heal(self.MIND2), spirit=50)[0], 'put')
        got = self.ways(orb, None, heal(self.MIND2, self.CHAIN), spirit=49)
        self.assertEqual((got[0], got[3]['opts'][0]['support']['name']), ('put', 'Chain I'))
        viper = self.holder(self.VIPER, 8, n=2, sups=[(None, self.CHAIN), (None, 'Жестокость II (Brutality II)'), (None, self.MIND1)])
        self.assertEqual([o['skill']['gem']['name'] for o in self.ways(orb, None, heal(self.MIND2), viper, spirit=49)[3]['opts']],
                         ['Viper Strike', 'Convalescence'])

    def test_jewellers_orbs(self):
        """Сфера златокузнеца: гнездо тому, кому есть что вставить; у кого гнёзда заняты — раньше того, у кого есть свободное."""
        chain, brutal = 'Цепь I (Chain I)', 'Жестокость II (Brutality II)'
        orb = self.cat['rules']['gemSockets']['orbs']['3']
        tight = self.holder(self.KNIVES, 8, n=1, sups=[(brutal, None), (None, chain)])
        loose = self.holder(self.VIPER, 8, n=1, sups=[(None, brutal), (None, chain)])
        got = self.ways(orb, None, loose, tight)[3]
        self.assertEqual([(o['skill']['gem']['name'], o['free'], o['support']['name']) for o in got['opts']],
                         [('Ethereal Knives', 0, 'Chain I'), ('Viper Strike', 1, 'Chain I')])
        three = self.holder(self.VIPER, 8, n=3, sups=[(brutal, None), (None, chain)])
        self.assertEqual(self.ways(orb, None, three)[:2], ('needless', 'links'))
        self.assertEqual(self.ways(orb, None, self.holder(self.VIPER, 8, n=2, sups=[(None, chain)]))[:2], ('needless', 'links'))

    def test_what_a_level_gives(self):
        """Прибавка уровня — урон героя, а у умения, чью пользу счёт не видит, — растущее число строкой игры, без процента: чей он, не понять."""
        self.app.mark('skill-shroud', 2)
        self.app.mark('skill-jagged', 2)
        self.wear(self.dagger())
        got = self.ask('Uncut Skill Gem (Level 8)', 8)
        self.assertEqual(got['why'][:12], 'может не хва')
        rows = {r['title']: r for r in got['rows']}
        self.assertRegex(rows['Удар гадюки']['value'], r'^урон \+\d+%$')
        self.assertEqual(rows['Удар гадюки']['step'], '1\u00a0→\u00a08')
        self.assertRegex(rows['Покров']['line'], r'\d+ → \d+')
        self.assertEqual((rows['Покров']['value'], rows['Покров']['note']), ('', ''))
        self.assertRegex(self.ask('Uncut Spirit Gem (Level 8)', 8)['rows'][0]['value'], r'^урон \+\d+–\d+%$')

    def test_no_reason_to_hold_a_gem(self):
        """Уровню, которому атрибутов хватает, строка — с какой зоны падает следующий: держать нынешний незачем."""
        self.wear(self.dagger())
        table = self.cat['rules']['uncut']['skill']
        h, _v = self.hero()
        h.now = dict(h.now, str=99, dex=99, int=99)
        words = invest.Words(invest.Invest(h, resource(self.cat, 'Uncut Skill Gem (Level 9)', 9), {'holders': [self.holder(self.VIPER, 8)]}))
        got = words.page(words.i.answer())
        self.assertEqual(str(got['why']), 'камень 10 уровня падает с зоны %d — держать незачем' % table['10'])
        self.assertGreater(table['10'], 33)


class NextStepTest(HeroCase):
    """Неогранённый камень за шаг до «Кет»: умению следующего шага камень берегут, умению, которое он снимет, — последнему."""
    VIPER, KNIVES, JAGGED = SkillsTest.VIPER, SkillsTest.KNIVES, SkillsTest.JAGGED
    TAME, BOAR = 'Приручение зверя (Tame Beast)', SkillsTest.BOAR
    holder, monster = staticmethod(SkillsTest.holder), staticmethod(SkillsTest.monster)

    def ways(self, level, holders, later=(), off=(), kind='Skill', zone=31, maps=False, gifts=(), **now):
        """Ответ на камень: (вывод, причина, [(камень, с, до)], слова окна). holders — плитки героя, later — цели умений, что приходят на
        «Кет» (название или словарь), off — названия тех, что он снимает, zone — уровень «Кет», maps — кампания пройдена; gifts —
        задания с духом: (шаг — 0 нынешний, 1 «Кет»; сколько; отметка цели, 2 — закрыта)."""
        if not self.app.run.worn:
            self.wear(self.dagger())
        h, _v = self.hero()
        h.now, h.maps = dict(h.now, **dict({'spirit': 100}, **now)), maps
        come = [dict({'use': 'keth', 'kind': 'skill'}, **(g if isinstance(g, dict) else {'id': g, 'title': g})) for g in later]
        mine = [dict(r['base']['have'] or r['base']['next'], kind='skill') for r in holders]
        plan = {'steps': [{'id': 'mines', 'name': 'Шахты', 'level': 31}, {'id': 'keth', 'name': 'Кет', 'level': zone}],
                'goals': [dict(g, until='keth') if g['title'] in off else g for g in mine] + come
                + [{'id': 'gift-%d' % n, 'kind': 'boss', 'gives': {'spirit': much}} for n, (_at, much, _s) in enumerate(gifts)]}
        cards = [{'bosses': [{'id': 'gift-%d' % n, 'status': x} for n, (at, _m, x) in enumerate(gifts) if at == step]} for step in (0, 1)]
        h.d.plan, h.d.pos, h.d.spirit = plan, 0, functools.partial(limits.Prep(self.cat, plan).joins, [])
        view = {'holders': list(holders), 'cards': cards}
        words = invest.Words(invest.Invest(h, resource(self.cat, 'Uncut %s Gem (Level %d)' % (kind, level), level), view))
        a = words.i.answer()
        rows = [(o['skill']['gem']['name'], o['skill']['level'] if o['skill']['have'] else None, o.get('to')) for o in a['opts']]
        return a['verdict'], a['reason'], rows, words.page(a)

    def test_the_gem_waits_for_the_skill_of_the_next_step(self):
        """Случай автора 27.12: за шаг до «Приручения зверя» оба камня 7 уровня ушли в уровни. Первое место — ему, уровни — ниже, «или»."""
        got = self.ways(7, [self.holder(self.VIPER, 6)], [self.TAME])
        self.assertEqual(got[:3], ('hold', 'soon', [('Tame Beast', None, 7), ('Viper Strike', 6, 7)]))
        self.assertEqual((got[3]['why'], got[3]['rows'][0]['step']), ('понадобится на шаге «Кет»', 'новое · 7 уровень'))
        # камнем младше его не сделать, а на картах камни падают всё время: там всё по-прежнему
        self.assertEqual(self.ways(4, [self.holder(self.VIPER, 3)], [self.TAME])[:3], ('put', 'next', [('Viper Strike', 3, 4)]))
        self.assertEqual(self.ways(7, [self.holder(self.VIPER, 6)], [self.TAME], maps=True)[:3], ('put', 'next', [('Viper Strike', 6, 7)]))

    def test_the_skill_of_this_step_goes_before(self):
        """Умению нынешнего шага камень нужен сейчас; то, что придёт следом, — «или» с названием своего шага."""
        got = self.ways(7, [self.holder(self.VIPER, 6), self.holder(self.KNIVES, 1, have=False)], [self.TAME])
        self.assertEqual(got[:3], ('put', 'next', [('Ethereal Knives', None, 7), ('Tame Beast', None, 7), ('Viper Strike', 6, 7)]))
        self.assertEqual([r['step'] for r in got[3]['rows']], ['новое · 7 уровень', 'новое · 7 уровень · шаг «Кет»', '6\u00a0→\u00a07'])

    def test_the_skill_the_next_step_takes_off_is_the_last(self):
        """Уровень, что пропадёт со следующим шагом, — после остальных; а умение, которое тем же шагом вернётся, остаётся на месте."""
        hs = [self.holder(self.VIPER, 6), self.holder(self.KNIVES, 6)]
        self.assertEqual(self.ways(7, hs, off=[self.VIPER])[:3], ('put', 'next', [('Ethereal Knives', 6, 7), ('Viper Strike', 6, 7)]))
        self.assertEqual(self.ways(7, hs[:1], off=[self.VIPER])[:3], ('put', 'next', [('Viper Strike', 6, 7)]))
        again = {'id': 'again', 'title': self.VIPER}
        self.assertEqual(self.ways(7, hs, [again], off=[self.VIPER])[:3], ('put', 'next', [('Viper Strike', 6, 7), ('Ethereal Knives', 6, 7)]))

    def test_the_beast_is_made_of_the_taming_gem(self):
        """«Приручение зверя» само станет «Компаньоном»: второго камня зверю не берегут, а уровень камня не пропадёт — ни за шаг до
        того, ни на самом шаге, где план одно снимает, а другое ставит. Зверю, чьего камня в плане нет, камень нужен."""
        name, boar = 'Companion: {0}', {'id': 'boar', 'title': self.BOAR, 'gemFrom': 7}
        hs = [self.holder(self.TAME, 7), self.holder(self.VIPER, 6)]
        self.assertEqual(self.ways(7, hs, [boar], off=[self.TAME])[:3], ('put', 'next', [('Viper Strike', 6, 7)]))
        self.assertEqual(self.ways(8, hs, [boar], off=[self.TAME])[2], [('Viper Strike', 6, 8), ('Tame Beast', 7, 8)])
        blind = mock.patch.object(invest.Hero, 'raised', lambda _h, asks: [None] * len(asks))
        with blind:             # счёт не видит обоих: порядок плана, «Приручение» — не последним
            self.assertEqual(self.ways(8, hs, [boar], off=[self.TAME])[2], [('Tame Beast', 7, 8), ('Viper Strike', 6, 8)])
        self.assertEqual(self.ways(7, hs[1:], [boar, self.TAME])[2], [('Tame Beast', None, 7), ('Viper Strike', 6, 7)])
        self.assertEqual(self.ways(7, hs[1:], [boar])[:3], ('hold', 'soon', [(name, None, 7), ('Viper Strike', 6, 7)]))
        new, tame = self.monster(self.BOAR, 7, have=False), dict(hs[0], drop=True)
        self.assertEqual(self.ways(7, [tame, hs[1], new])[2], [('Viper Strike', 6, 7)])
        with blind:
            self.assertEqual(self.ways(8, [tame, hs[1], new])[2], [('Tame Beast', 7, 8), ('Viper Strike', 6, 8)])
        self.assertEqual(self.ways(7, [hs[1], new])[2], [(name, None, 7), ('Viper Strike', 6, 7)])
        self.assertEqual(self.ways(8, [tame, hs[1], self.monster(self.BOAR, 7)])[2], [('Viper Strike', 6, 8), (name, 7, 8)])

    def test_the_hero_level_and_the_spirit_of_the_next_step(self):
        """Камень, который герою не по уровню и на следующем шаге, ему не берегут. Духа не хватит — уровни раньше, а строка говорит, сколько
        нужно; дух умения, которое следующий шаг снимет, к тому времени свободен."""
        need, viper = self.cat['rules']['gemHero'][9], [self.holder(self.VIPER, 6)]
        got = self.ways(10, viper, [self.TAME], zone=need)
        self.assertEqual((got[:2], got[2][0], got[3]['why']), (('hold', 'hero'), ('Tame Beast', None, 10),
                         'с %d уровня героя · понадобится на шаге «Кет»' % need))
        self.assertEqual(self.ways(10, viper, [self.TAME], zone=need - 1)[2], [('Viper Strike', 6, 10)])
        takes = next(g for g in self.cat['gems'].values() if g.get('name') == 'Jagged Edge')['spirit'][-1]
        ravens = {'id': 'jagged', 'title': self.JAGGED}
        self.assertEqual(self.ways(8, [], [ravens], kind='Spirit', spirit=takes)[:2], ('hold', 'soon'))
        got = self.ways(8, [], [ravens], kind='Spirit', spirit=takes - 1)
        self.assertEqual((got[:2], got[3]['why']), (('hold', 'spirit'),
                         'ждёт свободный дух: умению нужно %d · понадобится на шаге «Кет»' % takes))

    def test_the_spirit_the_quests_will_give(self):
        """Дух на новое умение ещё дадут задания: умению следующего шага — до него и на нём, умению этого — на этом. Камень берегут ему, а
        уровень другого — «или». Закрытое задание уже в счёте героя; не дадут — умение без духа после уровней, как и было."""
        need, own = (next(g for g in self.cat['gems'].values() if g.get('name') == n)['spirit'][-1] for n in ('Jagged Edge', 'Convalescence'))
        heal, jagged, short = self.holder(SkillsTest.HEAL, 6), [{'id': 'jagged', 'title': self.JAGGED}], own + need - 1
        keep, spend = [('Jagged Edge', None, 8), ('Convalescence', 6, 8)], [('Convalescence', 6, 8), ('Jagged Edge', None, 8)]
        for gifts, want in (([(1, 1, 0)], keep), ([(0, 1, 0)], keep), ([(1, 1, 2)], spend), ([], spend)):
            got = self.ways(8, [heal], jagged, kind='Spirit', gifts=gifts, spirit=short)
            self.assertEqual(got[:3], (('hold', 'spirit') if want is keep else ('put', 'next')) + (want,), gifts)
            if want is keep:
                self.assertEqual(got[3]['why'], 'ждёт свободный дух: умению нужно %d · понадобится на шаге «Кет»' % need)
        mine = [heal, self.holder(self.JAGGED, 1, have=False)]
        got = self.ways(8, mine, kind='Spirit', gifts=[(0, 1, 0)], spirit=short)
        self.assertEqual((got[:3], got[3]['why']), (('hold', 'spirit', keep), 'ждёт свободный дух: умению нужно %d' % need))
        self.assertEqual(self.ways(8, mine, kind='Spirit', gifts=[(1, 1, 0)], spirit=short)[:3], ('put', 'next', spend))
        self.assertEqual(self.ways(10, mine, kind='Spirit', gifts=[(0, 1, 0)], spirit=short)[:2], ('hold', 'hero'))

    def test_the_words_about_a_support_gem_without_spirit(self):
        """Камень поддержки, на который нет духа: один — причина под выводом, среди других — «или» с числом духа, как у умения."""
        heal = self.holder(SkillsTest.HEAL, 8, sups=[(None, SkillsTest.MIND2)])
        got = self.ways(4, [heal], kind='Support', spirit=49)
        self.assertEqual((got[:2], got[3]['why'], len(got[3]['rows'])), (('hold', 'spirit'), 'ждёт свободный дух: умению нужно 50', 1))
        got = self.ways(4, [heal, self.holder(self.VIPER, 8, sups=[(None, SkillsTest.CHAIN)])], kind='Support', spirit=49)
        self.assertEqual((got[0], [(r['title'], r['step'], r['add']['name']) for r in got[3]['rows']]), ('put', [
            ('Удар гадюки', '', '+ Цепь I (Chain I)'), ('Оздоровление', '', '+ Ясность ума II (Clarity II) · нужно 50 духа')]))

    def test_what_the_next_step_does_not_need(self):
        """Умение предмета или узла своего камня не просит; взятое раньше срока уже стоит; камню духа умение без духа не нужно."""
        viper = self.holder(self.VIPER, 6)
        for by in ('fromItem', 'fromNode', 'grantedBy', 'slot'):
            self.assertEqual(self.ways(7, [viper], [{'id': 'x', 'title': self.TAME, by: 'x'}])[:2], ('put', 'next'), by)
        self.assertEqual(self.ways(7, [viper, self.holder(self.TAME, 7)], [self.TAME])[2], [('Viper Strike', 6, 7)])
        self.assertEqual(self.ways(8, [viper], [self.TAME], kind='Spirit')[:3], ('needless', 'none', []))
        self.assertEqual(self.ways(7, [viper], [{'id': 'x', 'title': 'Нет такого (No Such Gem)'}, {'id': 'y', 'title': None}])[:2], ('put', 'next'))


class AheadTest(HeroCase):
    """Чего план просит дальше: камень поддержки, камень духа и сфера златокузнеца, которым на этом шаге места нет."""
    CHAIN, BRUTAL, HEAL = 'Цепь I (Chain I)', 'Жестокость II (Brutality II)', 'Оздоровление (Convalescence)'

    def said(self, en, *goals, level=None, holders=(), pos=1):
        """Окно о ресурсе при целях goals; «Удар гадюки» у героя стоит: (слово, причина)."""
        self.wear(self.dagger())
        h, _v = self.hero()
        plan = {'steps': [{'id': x, 'name': name, 'level': 31} for x, name in (('was', 'Был'), ('now', 'Есть'), ('then', 'Будет'), ('end', 'Конец'))],
                'goals': [{'id': SkillsTest.VIPER, 'kind': 'skill', 'title': SkillsTest.VIPER}, *goals]}
        h.now = dict(h.now, spirit=200)
        h.d.plan, h.d.pos, h.d.spirit = plan, pos, functools.partial(limits.Prep(self.cat, plan).joins, [])
        words = invest.Words(invest.Invest(h, resource(self.cat, en, level), {'holders': list(holders) or [SkillsTest.holder(SkillsTest.VIPER, 8)], 'cards': []}))
        a = words.i.answer()
        return a['verdict'], str(words.line(a))

    @staticmethod
    def sup(n, skill=SkillsTest.VIPER, title='Цепь I (Chain I)', **more):
        return dict({'id': 'sup-%d' % n, 'kind': 'support', 'for': skill, 'title': title}, **more)

    @staticmethod
    def skill(title, **more):
        return dict({'id': title, 'kind': 'skill', 'title': title, 'sockets': {'by': 'orb'}}, **more)

    WAIT, SPARE = ('hold', 'понадобится на шаге «Будет»'), ('needless', 'умениям плана гнёзд хватает')

    def test_a_socket_of_a_later_step(self):
        """У умений плана два гнезда, третье понадобится, когда поддержек станет три: у стоящего умения — со своего шага, у нового — вместе с ним."""
        three = [self.sup(n, use=use) for n, use in ((1, None), (2, None), (3, 'then'))]
        for orb in ("Lesser Jeweller's Orb", "Perfect Jeweller's Orb"):
            self.assertEqual(self.said(orb, *three), self.WAIT, orb)
            self.assertEqual(self.said(orb, *three[:2]), self.SPARE, orb)
        knives = [self.sup(n, SkillsTest.KNIVES) for n in (1, 2, 3)]
        self.assertEqual(self.said("Lesser Jeweller's Orb", self.skill(SkillsTest.KNIVES, use='then'), *knives), self.WAIT)
        self.assertEqual(self.said("Lesser Jeweller's Orb", self.skill(SkillsTest.KNIVES, use='then'), *knives[1:]), self.SPARE)
        # гнёзда открывает уровень героя, лесенка одного камня — одно место, а камень, снятый к тому шагу, места не занимает
        self.assertEqual(self.said("Lesser Jeweller's Orb", self.skill(SkillsTest.KNIVES, use='then', sockets={'by': 'hero'}), *knives), self.SPARE)
        self.assertEqual(self.said("Lesser Jeweller's Orb", three[0], *(dict(x, part='x') for x in three[1:])), self.SPARE)
        self.assertEqual(self.said("Lesser Jeweller's Orb", dict(three[0], until='then'), *three[1:]), self.SPARE)

    def test_a_support_gem_of_a_later_step(self):
        cut = 'Uncut Support Gem (Level 1)'
        idle = 'needless', 'камни поддержки плана этого уровня уже стоят'
        self.assertEqual(self.said(cut, self.sup(1, use='then'), level=1), self.WAIT)
        self.assertEqual(self.said(cut, self.skill(SkillsTest.KNIVES, use='then'), self.sup(1, SkillsTest.KNIVES), level=1), self.WAIT)
        for goal in (self.sup(1, title=self.BRUTAL, use='then'), self.sup(1), self.sup(1, title='Нет такого (No Such Gem)', use='then')):
            self.assertEqual(self.said(cut, goal, level=1), idle, goal)

    def test_a_spirit_gem_of_a_later_step(self):
        """Умение следующего шага камень уже бережёт само (next_step), а это — о тех, что дальше."""
        gem = 'Uncut Spirit Gem (Level 8)'
        self.assertEqual(self.said(gem, self.skill(self.HEAL, use='end'), level=8), ('hold', 'понадобится на шаге «Конец»'))
        for goal in (self.skill(self.HEAL, use='was'), self.skill(self.HEAL, use='end', fromItem=True), self.skill(SkillsTest.KNIVES, use='end')):
            self.assertEqual(self.said(gem, goal, level=8), ('needless', 'в плане нет умения под такой камень'), goal)
        self.assertEqual(self.said(gem, self.skill(self.HEAL, use='end'), level=8, pos=None)[0], 'needless')         # где герой, программа не знает


# Камни, в которых сидит монстр: имя камня в каталоге -> название умения в плане
MONSTERS = {'Spectre: {0}': 'Призрак: Заряженный подвижник (Spectre: Powered Zealot)',
            'Companion: {0}': 'Компаньон: Свирепый хряк (Companion: Diretusk Boar)',
            'Soul Crystal: {0}': 'Кристалл души: Роа-шипоспин (Soul Crystal: Bramble Rhoa)'}
SUPS = ('Цепь I (Chain I)', 'Жестокость II (Brutality II)', 'Сборище (Muster)')
SPIRIT = ({'spiritCost': 55}, {}, {})      # сколько духа займёт монстр: у призрака план это говорит, у остальных — нет


def walk(x):
    """Все словари вида страницы."""
    if isinstance(x, dict):
        yield x
        x = list(x.values())
    for y in x if isinstance(x, list) else ():
        yield from walk(y)


class MonsterGemTest(HeroCase):
    """Камень, в котором сидит монстр: «Призрак», «Компаньон», «Кристалл души». Каталог знает только шаблон его имени
    («Spectre: {0}»), кто внутри — говорит план. Окно зовёт такое умение, как его плитка на «Игре»."""
    goals = GOALS + [g for n, title in enumerate(MONSTERS.values()) for g in (
        [{'id': 'skill-monster-%d' % n, 'kind': 'skill', 'group': 'Навыки', 'title': title, 'gemFrom': 7, **SPIRIT[n]}]
        + [{'id': 'support-%d-%d' % (n, k), 'kind': 'support', 'group': 'Навыки', 'title': sup, 'for': 'skill-monster-%d' % n}
           for k, sup in enumerate(SUPS)])]
    LANGS = [x['code'] for x in i18n.languages()]

    def setUp(self):
        super().setUp()
        self.wear(self.dagger())
        self.orb3 = self.cat['rules']['gemSockets']['orbs']['3']

    def shown(self, x, lang):
        """Как страница получает x на языке lang: название из плана — тем же правилом, что на плитке умения."""
        return i18n.render(x, lang, self.app.names(lang), plain=True)

    def rows(self, h, lang, en, level, title):
        """Строки ответа герою h, у которого стоит умение title, а его камни поддержки ждут гнёзд."""
        hold = SkillsTest.monster(title, 7, n=1, sups=[(None, s) for s in SUPS[:2]])
        w = invest.Words(invest.Invest(h, resource(self.cat, en, level), {'holders': [hold]}))
        return self.shown(w.page(w.i.answer()), lang)['rows']

    def named(self, rows, names, msg):
        """Строки rows называют умения names: целиком и по частям — имя, под ним английское и ступень."""
        self.assertEqual([r['name'] for r in rows], names, msg)
        for r, name in zip(rows, names):
            local, en = invest.split_name(name)
            self.assertEqual((r['title'], r['sub']), (local, ' · '.join(x for x in (en, r['step']) if x)), msg)

    def test_the_program_calls_them_as_their_tiles(self):
        """Весь путь: умения отмечены, скопированы сфера златокузнеца, камень поддержки и камень умения — на каждом языке строки
        ответа называют умения, как плитки того же состояния."""
        app = self.app
        for gid in ['skill-monster-%d' % n for n in range(len(MONSTERS))] + ['skill-shroud', 'gem9-shroud', 'gem9-viper']:
            self.assertTrue(app.mark(gid, 2), gid)
        self.assertGreater(len(self.LANGS), 9)
        with app.cond:
            for n, (cls, name) in enumerate((('Валюта', 'Малая сфера златокузнеца'),
                                             ('Неогранённые камни поддержки', 'Неогранённый камень поддержки (уровень 1)'),
                                             ('Неогранённые камни умений', 'Неогранённый камень умения (уровень 9)'))):
                self.assertTrue(app.take_copy(stack(cls, name), ts=300.0 + n))
                for lang in self.LANGS:
                    v = json.loads(app.view_json(lang))
                    tiles = [r['base']['have']['title'] for r in v['holders'] if r['id'].startswith('skill:skill-monster-')]
                    self.assertEqual(tiles, [self.shown(t, lang) for t in MONSTERS.values()], lang)
                    self.assertEqual(v['copy']['verdict'], 'put', (lang, name))
                    self.named(v['copy']['rows'], tiles, (lang, name))
                    self.assertNotIn('{0}', json.dumps(v, ensure_ascii=False), (lang, name))
            self.assertEqual({r['step'] for r in v['copy']['rows']}, {'7\u00a0→\u00a09'})

    def test_every_such_gem_on_every_language(self):
        """Все камни каталога с местом для имени, а не только три сегодняшних."""
        ru = self.cat['lang']['ru']['gems']
        every = sorted({g['name'] for g in self.cat['gems'].values() if '{' in (g.get('name') or '')})
        self.assertLessEqual(set(MONSTERS), set(every))
        seen = {}
        for lang in self.LANGS:
            h = invest.Hero(self.desk(lang), self.app._dmg[1]['hin'])
            for tpl in every:
                title = '%s (%s)' % (ru[tpl].replace('{0}', 'Заряженный подвижник'), tpl.replace('{0}', 'Powered Zealot'))
                for en, level in ((self.orb3, None), ('Uncut Support Gem (Level 1)', 1), ('Uncut Skill Gem (Level 9)', 9)):
                    self.named(self.rows(h, lang, en, level, title), [self.shown(title, lang)], (lang, tpl, en))
                self.assertIn('Powered Zealot', self.shown(title, lang))
                seen[lang, tpl] = self.rows(h, lang, self.orb3, None, title)[0]
        en = 'Spectre: Powered Zealot'
        self.assertEqual({lang: (seen[lang, 'Spectre: {0}']['title'], seen[lang, 'Spectre: {0}']['sub']) for lang in ('ru', 'en', 'de', 'fr', 'th')},
                         {'ru': ('Призрак: Заряженный подвижник', en), 'en': (en, ''), 'de': ('Schemen: Angetriebener Eiferer', en),
                          'fr': ('Spectre: Zélote chargé', en), 'th': ('สเปคเตอร์: Powered Zealot', en)})

    def test_the_spirit_of_a_monster_is_the_number_of_the_plan(self):
        """Сколько духа займёт монстр, данные игры не знают (у шаблона «Spectre: {0}» — лишь начальная цена): число — из плана
        («Дух» умения). В плане его нет — о духе нового умения ни слова, как на его плитке."""
        def ask(en, level, spirit, *ids):
            h, view = self.hero()
            h.now = dict(h.now, spirit=spirit)
            rows = [r for r in view['holders'] if r['id'] in ['skill:skill-' + x for x in ids]]
            self.assertEqual(len(rows), len(ids))
            a = invest.Invest(h, resource(self.cat, en, level), {'holders': rows}).answer()
            return a['verdict'], a['reason'], a.get('need'), [o['skill']['gem']['name'] for o in a['opts']]
        base = next(g for g in self.cat['gems'].values() if g.get('name') == 'Spectre: {0}')['spirit'][0]
        self.assertNotEqual(base, 55)
        skill, spirit = ('Uncut Skill Gem (Level 9)', 9), ('Uncut Spirit Gem (Level 4)', 4)
        self.assertEqual(ask(*skill, 54, 'monster-0'), ('hold', 'spirit', 55, ['Spectre: {0}']))
        self.assertEqual(ask(*skill, 55, 'monster-0'), ('put', 'next', None, ['Spectre: {0}']))
        self.assertEqual(ask(*skill, 0, 'monster-1'), ('put', 'next', None, ['Companion: {0}']))
        # взятый призрак занимает своё: умению за 30 духа остаётся то, что сверх 55
        self.assertTrue(self.app.mark('skill-monster-0', 2))
        self.assertEqual(ask(*spirit, 84, 'monster-0', 'jagged'), ('hold', 'spirit', 30, ['Jagged Edge']))
        self.assertEqual(ask(*spirit, 85, 'monster-0', 'jagged'), ('put', 'next', None, ['Jagged Edge']))

    def test_the_spirit_is_counted_as_the_limit_of_the_step(self):
        """Дух монстра F2 считает так же, как предел духа шага (limits.py): каждый призрак — свою цену, кристалл — одну, а приручённый
        зверь — 39% всего духа героя, что бы ни было вписано в план (№ 80). От шага число не зависит: призрака берут и раньше, чем его
        ждёт план. Новому призраку нужен дух на первого."""
        goals = {g['id']: g for g in self.app.plan['goals']}
        for n in range(len(MONSTERS)):
            goals['skill-monster-%d' % n].update(spiritCost=55 + n, minions=2)

        def ask(spirit):
            h, view = self.hero()
            inv = invest.Invest(h, resource(self.cat, 'Uncut Skill Gem (Level 9)', 9), view)
            return h, [h.d.spirit(view, s['row'], 9, spirit) for s in inv.skills() if '{0}' in s['gem']['name'] and not s['have']]
        self.assertEqual(ask(0)[1], [55, 0, 57])
        self.assertTrue(self.app.mark('skill-monster-0', 2))
        # двое призраков — 110: кристаллу хватает со 167, зверю — со 181; он займёт тогда 39% от 181 — 70,6
        self.assertEqual([ask(n)[1] for n in (120, 166, 167, 180, 181)], [[71, 57], [71, 57], [71, 0], [71, 0], [0, 0]])
        # предел шага — ещё и с «Зазубренной кромкой» за 30: (110 + 57 + 30) / 0,61 = 322,95 — с 323 духа хватает всем
        lim = ask(0)[0].d.at['limitsNow']['spirit']
        self.assertEqual((lim['value'], {p['goal']: p['spirit'] for p in lim['parts']}),
                         (323, {'skill-jagged': 30, 'skill-monster-0': 110, 'skill-monster-1': 126, 'skill-monster-2': 57}))

    def test_the_words_about_the_share_of_a_beast(self):
        """«Нужно N духа» у цели — приручить зверя: числа нет, есть доля всего духа, целая — без знака после запятой, на языке страницы."""
        goal = next(g for g in self.app.plan['goals'] if g['id'] == 'skill-monster-1')
        goal['need'] = 'clearfell'

        def facts(lang):
            self.app._bump()
            return {g['fact'] for g in walk(json.loads(self.app.view_json(lang))) if g.get('id') == goal['id'] and g.get('fact')}
        self.assertEqual([facts(lang) for lang in ('ru', 'en')], [{'нужно 39% духа'}, {'needs 39% spirit'}])
        goal['title'] = 'Компаньон: Могучий Седой кулак (Companion: Mighty Silverfist)'
        self.assertEqual([facts(lang) for lang in ('ru', 'en')], [{'нужно 47,4% духа'}, {'needs 47.4% spirit'}])

    def test_a_title_without_a_pair(self):
        """В плане — только английское имя: плитка пишет его на любом языке как есть, окно — тоже."""
        title = 'Spectre: Powered Zealot'
        for lang in ('ru', 'en', 'de'):
            h = invest.Hero(self.desk(lang), self.app._dmg[1]['hin'])
            self.named(self.rows(h, lang, 'Uncut Support Gem (Level 1)', 1, title), [title], lang)
            self.assertEqual(self.shown(title, lang), title)

    def test_ordinary_gems_keep_the_name_of_the_game(self):
        """У обычного умения и у камня поддержки имя — из данных игры, какими бы словами его ни записал план."""
        for lang in self.LANGS:
            h, game = invest.Hero(self.desk(lang), self.app._dmg[1]['hin']), craftplan.Game(self.cat, lang)
            row = self.rows(h, lang, self.orb3, None, 'Моя гадюка (Viper Strike)')[0]
            self.assertEqual((row['name'], row['add']['name']), (game.name('Viper Strike'), '+ ' + game.name('Brutality II')), lang)
            if lang == 'ru':
                self.assertEqual((row['title'], row['sub'], row['add']['name']), ('Удар гадюки', 'Viper Strike', '+ Жестокость II (Brutality II)'))


class WordsTest(HeroCase):
    """Слова окна на каждом языке: русских букв в них нет, кроме имени предмета, как его скопировал игрок."""

    # ключ причины: слово окна при нём
    REASONS = dict(dict.fromkeys(('annul', 'magic', 'rare', 'full', 'bone', 'socket', 'quality', 'sockets', 'off', 'idle', 'small', None), 'hold'),
                   **dict.fromkeys(('levels', 'vain', 'none', 'supports', 'links', 'rune', 'useless'), 'needless'),
                   **dict.fromkeys(('unseen', 'short', 'unknown'), 'uncounted'))

    def test_every_reason_has_words(self):
        self.wear(self.dagger())
        _h, view = self.hero()
        for lang in [x['code'] for x in i18n.languages()]:
            h = invest.Hero(self.desk(lang), self.app._dmg[1]['hin'])
            w = invest.Words(invest.Invest(h, resource(self.cat, 'Uncut Skill Gem (Level 9)', 9), view))
            opt = {'skill': {'gem': next(g for g in self.cat['gems'].values() if g.get('name') == 'Viper Strike'), 'have': True, 'level': 8}, 'to': 9}
            ans = [{'verdict': word, 'reason': r, 'opts': []} for r, word in self.REASONS.items()]
            ans += [{'verdict': 'hold', 'reason': 'hero', 'need': 36, 'opts': [opt]}, {'verdict': 'hold', 'reason': 'spirit', 'need': 30, 'opts': [opt]},
                    {'verdict': 'hold', 'reason': 'level', 'need': 50, 'opts': []}, {'verdict': 'hold', 'reason': 'soon', 'step': 'Keth', 'opts': []},
                    {'verdict': 'put', 'reason': 'next', 'opts': [dict(opt, lack={'int': 37})]}]
            for a in ans:
                self.reads(lang, w.page(a), a['reason'])
            # строка без мест: чего ждёт ресурс, о котором решила elsewhere, и каждое «почти не поможет»
            key, eff = h.d.keys['weapon'], h.effect('weapon', h.d.keys['weapon'], h.item_at(h.d.keys['weapon']))
            better = dict(eff, damage=1.2)
            for reason, more in (('other', {'spots': [('weapon', key)], 'slot': 'weapon', 'eff': better}), ('capped', {'stat': 'res_cold'}),
                                 ('other', {'spots': [('weapon', key)], 'slot': 'weapon', 'eff': dict(eff, defence=1.06)}),
                                 ('other', {'spots': [('weapon', key)] * 9, 'slot': 'weapon', 'eff': dict(better, was=h.now)}),
                                 ('rival', {'opts': [{'rival': 'Regal Orb'}]}), ('lack', {'opts': [{'lack': {'dex': 99}, 'mid': eff}]})):
                self.reads(lang, {'why': w.line(dict({'verdict': 'hold', 'reason': reason, 'opts': []}, **more))}, (reason, more.keys()))
            for maps in (False, True):
                h.maps = maps
                for o in ({'sure': False, 'risky': True, 'mean': 0.02, 'p': 0.5}, {'sure': False, 'mean': 0.0, 'p': 0.5}, {'sure': False, 'mean': 0.02, 'p': 0.1},
                          *({'sure': True, 'mid': dict(eff, **x)} for x in ({'damage': 1.01}, {'defence': 1.01}, {'other': 0.1}))):
                    self.reads(lang, {'why': w.line({'verdict': 'hold', 'reason': 'small', 'opts': [o]})}, o)

    def reads(self, lang, said, what):
        """Строка причины есть и написана на языке страницы."""
        got = i18n.render(said, lang, self.app.names(lang), plain=True)
        self.assertTrue(got['why'], (lang, what))
        if lang != 'ru':
            self.assertIsNone(i18n.CYR.search(json.dumps(got, ensure_ascii=False)), (lang, got))

    def test_the_english_page(self):
        self.wear(self.dagger('LifeGainedFromEnemyDeath1'))
        got = self.ask('Lesser Essence of Abrasion', lang='en')
        self.assertEqual((got['name'], [(r['title'], r['value'], r['note']) for r in got['rows']]),
                         ('Lesser Essence of Abrasion', [('Simple Dagger', 'damage +55–85%', 'guaranteed')]))

    def test_the_title(self):
        game = self.desk().game
        self.assertEqual(str(invest.title_of(game, resource(self.cat, 'Regal Orb'))), 'Сфера царей (Regal Orb)')
        self.assertEqual(str(invest.title_of(game, resource(self.cat, 'Uncut Skill Gem (Level 9)', 9))), 'Неогранённый камень умения 9 (Uncut Skill Gem)')
        self.assertEqual(str(invest.title_of(game, {'en': None, 'name': 'Что-то новое', 'level': None})), 'Что-то новое')


class CopyTest(HeroCase):
    """Путь ресурса через программу: F2 — лёгкий шаг — ответ; предмет «Верстака» и надетое не меняются."""

    def test_f2_answers_and_the_bench_stays(self):
        app = self.app
        self.wear(self.dagger('LifeGainedFromEnemyDeath1'))
        ring = tc.ring_text('Кольцо с сапфиром', '+20% к сопротивлению холоду')
        with app.cond:
            app.view_json('ru')
            self.assertTrue(app.take_copy(ring, ts=200.0))
            app.view_json('ru')
            bench, worn = app.desk, json.dumps(app.run.worn, ensure_ascii=False, sort_keys=True)
            self.assertIsNotNone(bench)
            self.assertTrue(app.take_copy(stack('Валюта', 'Малая сущность разрушения'), ts=300.0))
            light = json.loads(app.view_light('ru'))['copy']
            self.assertEqual((light['pending'], light['res'], light['name'], light['at'], light['rows']), (True, True, 'Малая сущность разрушения (Lesser Essence of Abrasion)', 300.0, []))
            cp = json.loads(app.view_json('ru'))['copy']
            self.assertNotIn('pending', cp)
            self.assertEqual((cp['verdict'], cp['name'], cp['rows'][0]['value'], cp['at']),
                             ('put', 'Малая сущность разрушения (Lesser Essence of Abrasion)', 'урон +55–85%', 300.0))
            self.assertIsInstance(cp['took'], int)
            self.assertFalse(app.hotkey_wear())             # надевать нечего
            self.assertIs(app.desk, bench)
            self.assertEqual(json.dumps(app.run.worn, ensure_ascii=False, sort_keys=True), worn)
            # тот же ответ — из памяти: счёт второй раз не идёт
            with mock.patch.object(invest, 'answer', side_effect=AssertionError('посчитан заново')):
                self.assertEqual(json.loads(app.view_json('ru'))['copy']['rows'], cp['rows'])
            self.assertTrue(app.expire_copy(time.time() + 3600))
            self.assertIsNone(app.view('ru').get('copy'))
            self.assertIs(app.desk, bench)

    def test_a_failed_count_says_so(self):
        """Счёт сбился — окно говорит «не посчитано», а «Игра» показывается как была."""
        app = self.app
        self.wear(self.dagger())
        with app.cond, mock.patch.object(invest, 'answer', side_effect=KeyError('x')), mock.patch.object(i18n, 'say') as said:
            self.assertTrue(app.take_copy(stack('Валюта', 'Сфера царей'), ts=300.0))
            v = json.loads(app.view_json('ru'))
        self.assertEqual((v['copy']['verdict'], v['copy']['why'], v['copy']['rows']), ('uncounted', 'не посчитано', []))
        self.assertTrue(v['holders'])
        self.assertTrue(any('Ресурс не посчитан' in str(c.args[0]) for c in said.call_args_list))

    def test_a_plan_without_bosses_counts_damage(self):
        """Вход счёта урона готовит сам ответ: блока боёв у плана может не быть."""
        app = self.app
        self.wear(self.dagger('LifeGainedFromEnemyDeath1'))
        app._dmg = (None, None)
        with app.cond, mock.patch.object(type(app), '_damage_view', lambda *a, **k: None):
            self.assertTrue(app.take_copy(stack('Валюта', 'Малая сущность разрушения'), ts=300.0))
            cp = json.loads(app.view_json('ru'))['copy']
        self.assertEqual(cp['rows'][0]['value'], 'урон +55–85%')

    def test_the_page_draws_it(self):
        """Страница: слова ответа ресурса и его ветка окна — до ветки предмета."""
        html = (Path(HERE) / 'static' / 'index.html').read_text(encoding='utf-8')
        for word in ("['put', T('ВЛОЖИТЬ'), 'a-wear']", "['hold', T('ПОЗЖЕ'), 'a-later']", "['needless', T('НЕ НУЖНО'), 'a-sell']", "['uncounted', T('НЕ СЧИТАЮ'), 'a-sell']"):
            self.assertIn(word, html)
        self.assertIn('function cxRes(cp) {', html)
        self.assertIn('else if (cp.res)', html)
        self.assertIn("${r.mean ? ` <small>${esc(r.mean)}</small>` : ''}", html)       # строка «или» шага на удачу — и средняя прибавка
        for cost in ('${add(a)}${line(a)}</div>', 'out += cost(u);', 'out += cost(af);'):
            self.assertIn(cost, html)           # из чего итог верного шага — под тем, что ставится; цена — в «Улучшении надетого»

    def test_the_average_stands_by_the_chance(self):
        """Шаг на удачу — и шанс, и средняя прибавка: по ней места и стоят; у верного места её нет."""
        self.wear(self.dagger('LifeGainedFromEnemyDeath1'))
        row = self.ask('Regal Orb')['rows'][0]
        self.assertEqual(row['note'], 'в среднем ' + row['mean'])
        self.assertIsNone(self.ask('Lesser Essence of Abrasion')['rows'][0]['mean'])


class OldWorldTest(tc.DeskCase):
    """Каталог прежней версии игры (0.5.5.10): данных об уроне и боссах 1.0 у него нет — ответ всё равно есть, без сбоя."""

    def test_no_growth_table_no_threshold(self):
        """Роста монстров каталог не знает: порога надетому нет, советы «Крафта» прежние."""
        self.app.view()
        data = invest.herodamage.load_cat(self.cat) or {}
        with mock.patch.object(craftplan, 'MAPS_FROM', 99):
            with mock.patch.object(invest.herodamage, 'load_cat', lambda *a, **k: dict(data, levels={})):
                self.assertIsNone(invest.measure(self.desk()))

    def test_every_kind_answers(self):
        seen = {}
        for en, (kind, _arg) in invest._known(self.cat).items():
            seen.setdefault(kind, []).append(en)
        self.assertGreater(len(seen), 7)
        view = self.app.view()
        d = self.desk()
        for kind, names in seen.items():
            for en in names[:3]:
                got = i18n.render(invest.answer(d, resource(self.cat, en), view), 'ru', self.app.names('ru'), plain=True)
                self.assertIn(got['verdict'], VERDICTS, en)
                self.assertTrue(got['name'] and (got['rows'] or got['why']), en)


if __name__ == '__main__':
    unittest.main()
