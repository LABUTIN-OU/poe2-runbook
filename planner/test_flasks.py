# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Флаконы и обереги: чтение копии и числа подсказки предмета (planner/flasks.py) — ДОГОВОР для задания 2 работы
«Флаконы и обереги». На каталоге проекта (catalog/data, игра 1.0.0.5 и новее).

Копии здесь двух видов: COPIES — настоящие копии из клиента (Ctrl+Alt+C; work/flasks/samples/), и BUILT — собранные из
строк самой игры (ClientStrings, описания свойств) по образцу копий вещей: на них проверены разбор и счёт до того, как
настоящие копии пришли. Где число подсказки посчитано по правилу, которого копия ещё не подтвердила, — сказано в тесте.

Запуск: python -X utf8 -m unittest planner.test_flasks"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import flasks  # noqa: E402
import gamedata  # noqa: E402
import itemcopy  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Собраны из строк игры (русский клиент): заголовки свойств — как у вещей, «(augmented)» у изменённого числа — как у копий
# вещей («Броня: 358 (augmented)»).
BUILT_RU_LIFE = '''Класс предмета: Флаконы жизни
Редкость: Волшебный
Насыщенный Совершенный флакон жизни химика
--------
Качество: +20% (augmented)
Восстанавливает 1987 (augmented) здоровья за 3 сек.
Расходует 6 (augmented) из 75 зарядов при использовании
Содержит зарядов: 75
--------
Требуется: Уровень 60
--------
Уровень предмета: 83
--------
{ Префикс "Насыщенный" (Уровень: 1) }
80(76-80)% увеличение объёма восстановления
{ Суффикс "химика" (Уровень: 1) }
32(30-32)% уменьшение количества используемых зарядов
--------
Щёлкните ПКМ, чтобы выпить. Содержит заряды только когда висит на поясе. Пополняется у колодцев или по мере убийства монстров.
'''

BUILT_EN_CHARM = '''Item Class: Charms
Rarity: Magic
Sunburst Thawing Charm of the Ample
--------
Quality: +20% (augmented)
Lasts 3.6 (augmented) Seconds
Consumes 40 of 68 (augmented) Charges on use
Currently has 68 Charges
--------
Requires: Level 75
--------
Item Level: 81
--------
{ Implicit Modifier }
Used when you become Frozen (implicit)
--------
{ Prefix Modifier "Sunburst" (Tier: 1) }
Also grants 420(355-500) Guard
{ Suffix Modifier "of the Ample" (Tier: 1) }
70(63-70)% increased maximum Charges
--------
Used automatically when condition is met. Can only hold charges while in belt. Refill at Wells or by killing monsters.
'''

BUILT_RU_MANA_INSTANT = '''Класс предмета: Флаконы маны
Редкость: Волшебный
Бурлящий Великий флакон маны
--------
Восстанавливает 82 маны за 0 сек.
Расходует 10 из 75 зарядов при использовании
Содержит зарядов: 75
--------
Требуется: Уровень 30
--------
Уровень предмета: 50
--------
{ Префикс "Бурлящий" (Уровень: 1) }
Мгновенное восстановление
50% уменьшение объёма восстановления
'''


def _catalogue():
    return gamedata.load(os.path.join(ROOT, 'catalog', 'data'))


class FlaskCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = _catalogue()
        if not cls.cat or not any(b.get('flask') for b in cls.cat['bases'].values()):
            raise unittest.SkipTest('в каталоге нет флаконов и оберегов')
        itemcopy.use_catalog(cls.cat)

    @classmethod
    def tearDownClass(cls):
        itemcopy.use_catalog(None)

    def copy(self, text):
        return itemcopy.identify(self.cat, itemcopy.parse(text))


class CopyTest(FlaskCase):
    """Копия флакона и оберега: класс -> база -> редкость, качество, числа подсказки, каждая строка — семейство, сторона,
    ступень; неявное оберега («когда срабатывает»)."""

    def test_life_flask_ru(self):
        item = self.copy(BUILT_RU_LIFE)
        self.assertEqual((item['cls'], item['cls_id'], item['base_en'], item['rarity'], item['ilvl']),
                         ('Флаконы жизни', 'LifeFlask', 'Ultimate Life Flask', 'magic', 83))
        # числа, которые написала игра, — в item['flask'], а не в plain: «Содержит зарядов» меняется с каждым глотком
        self.assertEqual(item['flask'], {'life': 1987, 'secs': 3, 'use': 6, 'charges': 75, 'now': 75})
        self.assertEqual([p['text'] for p in item['plain']][:2], ['Качество: +20%', 'Требуется: Уровень 60'])
        self.assertEqual([(m['gen'], m['tier'], m['fam']) for m in item['mods']], [
            ('prefix', 1, 'FlaskIncreasedRecoveryAmount|prefix|local_flask_amount_to_recover_+%|flask'),
            ('suffix', 1, 'FlaskChargesUsed|suffix|local_charges_used_+%|flask')])

    def test_charm_en(self):
        item = self.copy(BUILT_EN_CHARM)
        self.assertEqual((item['cls_id'], item['base_en'], item['rarity']), ('UtilityFlask', 'Thawing Charm', 'magic'))
        self.assertEqual(item['flask'], {'lasts': 3.6, 'use': 40, 'charges': 68, 'now': 68})
        self.assertEqual([(m['kind'], m['gen'], (m.get('fam') or '').split('|')[0]) for m in item['mods']], [
            ('implicit', None, ''), ('explicit', 'prefix', 'CharmGuardWhileActive'),
            ('explicit', 'suffix', 'FlaskIncreasedMaxCharges')])

    def test_same_item_whatever_the_charges(self):
        """Тот же флакон, скопированный после глотка («Содержит зарядов» другое), — тот же предмет."""
        a = self.copy(BUILT_RU_LIFE)
        b = self.copy(BUILT_RU_LIFE.replace('Содержит зарядов: 75', 'Содержит зарядов: 13'))
        self.assertEqual(b['flask']['now'], 13)
        self.assertTrue(itemcopy.same_item(a, b))

    def test_without_catalogue_words(self):
        """Без каталога — встроенные русские и английские строки подсказки: числа читаются так же."""
        itemcopy.use_catalog(None)
        self.addCleanup(itemcopy.use_catalog, self.cat)
        self.assertEqual(itemcopy.parse(BUILT_RU_LIFE)['flask'], {'life': 1987, 'secs': 3, 'use': 6, 'charges': 75, 'now': 75})
        self.assertEqual(itemcopy.parse(BUILT_EN_CHARM)['flask'], {'lasts': 3.6, 'use': 40, 'charges': 68, 'now': 68})

    def test_other_items_have_no_flask_field(self):
        from test_itemcopy import REAL
        item = self.copy(REAL)
        self.assertNotIn('flask', item)


class NumbersTest(FlaskCase):
    """Числа подсказки предмета — договор для задания 2 (flasks.numbers, flasks.of_base). Правило качества — из каталога
    (flasks.rules: флакон — «больше», оберег — «увеличение»); округление — flasks.ROUND (вниз). Пока настоящих копий нет,
    правила и округление сверены только с копиями, собранными по этим же правилам: они проверяют счёт, но не игру."""

    def test_life_flask(self):
        got = flasks.numbers(self.cat, self.copy(BUILT_RU_LIFE))
        self.assertEqual({k: got[k] for k in ('kind', 'base', 'quality', 'recover', 'instant', 'secs', 'charges', 'use', 'uses')},
                         {'kind': 'life', 'base': 'Ultimate Life Flask', 'quality': 20, 'recover': 1987, 'instant': 0,
                          'secs': 3, 'charges': 75, 'use': 6, 'uses': 12})
        self.assertEqual(got['perSec'], 662.33)
        self.assertIs(got['same'], True)

    def test_charm(self):
        got = flasks.numbers(self.cat, self.copy(BUILT_EN_CHARM))
        self.assertEqual({k: got[k] for k in ('kind', 'secs', 'guard', 'charges', 'use', 'uses', 'when')},
                         {'kind': 'charm', 'secs': 3.6, 'guard': 420, 'charges': 68, 'use': 40, 'uses': 1,
                          'when': 'local_flask_use_on_affected_by_freeze'})
        self.assertEqual(got['gives'], {'stats': {}, 'flags': ['base_immune_to_freeze']})
        self.assertIs(got['same'], True)

    def test_instant(self):
        got = flasks.numbers(self.cat, self.copy(BUILT_RU_MANA_INSTANT))
        # «Великий флакон маны (Colossal Mana Flask)»: 165 маны; «Мгновенное восстановление» ценой −50% объёма — 82 сразу
        self.assertEqual((got['base'], got['recover'], got['instant'], got['secs']), ('Colossal Mana Flask', 82, 82, 0))
        self.assertNotIn('perSec', got)

    def test_of_base(self):
        """Цель плана — база и строки словарём: те же числа без копии."""
        life = flasks.of_base(self.cat, 'Ultimate Life Flask', {'local_flask_amount_to_recover_+%': 80,
                                                                'local_charges_used_+%': -32}, 20)
        self.assertEqual((life['recover'], life['use'], life['uses']), (1987, 6, 12))
        part = flasks.of_base(self.cat, 'Ultimate Life Flask', {'local_flask_recovery_amount_%_to_recover_instantly': 30,
                                                                'local_flask_recovery_speed_+%': 50})
        self.assertEqual((part['recover'], part['instant'], part['secs']), (920, 276, 2))
        ruby = flasks.of_base(self.cat, 'Ruby Charm', {'charm_recover_X_life_when_used': 300})
        self.assertEqual((ruby['secs'], ruby['life'], ruby['gives']['stats']), (4, 300, {'base_fire_damage_resistance_%': 25}))
        self.assertEqual(ruby['when'], 'local_flask_use_on_fire_damage_taken')
        # строка, которой счёт не знает (свойство уникального), — названа, числа — без неё
        odd = flasks.of_base(self.cat, 'Ultimate Life Flask', {'local_unique_flask_instantly_recovers_%_maximum_life': 75})
        self.assertEqual(odd['unknown'], ['local_unique_flask_instantly_recovers_%_maximum_life'])
        # не флакон — нет чисел
        self.assertIsNone(flasks.of_base(self.cat, 'Iron Ring', {}))
        self.assertIsNone(flasks.numbers(self.cat, self.copy(__import__('test_itemcopy').REAL)))

    def test_charges_per_second(self):
        """«Получает зарядов в секунду: 0.25» — в секунду и число: у строки предмета, у ступени каталога и у ответа одно."""
        gain = 'local_flask_gain_X_charges_every_minute'
        tier = next(m for f in self.cat['mods'].values() if f['stats'] == [gain] for m in f['mods'] if m['vals'][0][1] == 0.25)
        self.assertEqual(tier['vals'], [[0.25, 0.25]])
        text = self.cat['lang']['ru']['stats'][gain][0].replace('#', '0.25')
        item = self.copy(BUILT_RU_LIFE.rstrip('\n') + '\n{ Суффикс "Проба" (Уровень: 1) }\n' + text + '\n')
        self.assertEqual(flasks.item_stats(self.cat, item)[0][gain], 0.25, text)
        self.assertEqual(flasks.numbers(self.cat, item)['chargesPerSec'], 0.25)
        self.assertEqual(flasks.of_base(self.cat, 'Ultimate Life Flask', {gain: 0.25})['chargesPerSec'], 0.25)

    def test_disagreement_is_said(self):
        """Игра написала другое число — same False (так узнаётся неверное правило счёта)."""
        got = flasks.numbers(self.cat, self.copy(BUILT_RU_LIFE.replace('1987 (augmented)', '2000 (augmented)')))
        self.assertIs(got['same'], False)


class NeedTest(FlaskCase):
    def test_flask_suffix_never_on_gear(self):
        """Суффикс флакона (вес на default) — ни на одной базе снаряжения: поле need ступени (gamedata.fits)."""
        fam = self.cat['mods']['FlaskChargesUsed|suffix|local_charges_used_+%|flask']
        gear = {tuple(b['tags']) for b in self.cat['bases'].values() if b['class'] not in flasks.KINDS}
        self.assertFalse([t for t in gear if gamedata.tiers(fam, list(t))])
        self.assertEqual(len(gamedata.tiers(fam, ['utility_flask', 'flask', 'default'])), 6)

    def test_flask_lines_are_not_hero_properties(self):
        """Строки флаконов меняют сам флакон (local): в «свойствах игры» редактора их нет — числа флакона считает flasks."""
        lines = gamedata.affix_lines(self.cat)
        flask = {k for key, f in self.cat['mods'].items() if key.endswith('|flask') for k in f['lines']}
        self.assertTrue(flask)
        self.assertFalse(flask & set(lines))


if __name__ == '__main__':
    unittest.main()
