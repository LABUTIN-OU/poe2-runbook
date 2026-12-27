# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Строки очернения среди строк свойств: свой стат их берёт, число идёт герою с вещи, знак числа — по их формату.

Правило игры: очернение (повелители Бездны — Аманаму, Каргал, Уламан) ставит на вещь префикс или суффикс, как любой
аффикс; на амулете — например, «+1 к уровню всех камней умений» Уламана. В каталоге такие строки лежат не в семействах
аффиксов (mods.json), а в страницах крафта (craft.json, pages.*.desecrated).

Программа: gamedata.affix_lines берёт и их — после строк семейств, без строк самой вещи (local готовых статов); номера
свойств (prop_ids), группы строк одного текста (prop_groups) и знак числа (plus_stats) прежних строк от этого не меняются.
Их пользователь 2026-12-19: «+1 к уровню всех камней умений» не попадал в свой стат «Уровень камней», и окно сравнения
давало амулету с ним и без него одно число.
Запуск: python -m unittest planner.test_desecrated"""
import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buildplan  # noqa: E402
import craftplan  # noqa: E402
import gamedata  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import pinned  # noqa: E402

REAL = Path(HERE).parent / 'catalog' / 'data'


def mini():
    """Каталог на две строки семейств, строку самой вещи и три строки очернения (одна — повтор строки семейства)."""
    return {
        'stats': {'stats': {'es': {'ids': ['base_maximum_energy_shield'], 'local': ['local_energy_shield'], 'prop': 'energy_shield'}}},
        'mods': {'SpellLevel|suffix|spell_skill_gem_level_+': {'gen': 'suffix', 'lines': ['spell_skill_gem_level_+'], 'fmt': ['+#']},
                 'SpellDamage|prefix|spell_damage_+%': {'gen': 'prefix', 'lines': ['spell_damage_+%'], 'fmt': ['#%']},
                 'LocalEs|prefix|local_energy_shield': {'gen': 'prefix', 'lines': ['local_energy_shield'], 'fmt': ['+#']}},
        'craft': {'pages': {'Amulets': {'class': 'Amulet', 'desecrated': [
            {'id': 'U', 'side': 'S', 'lines': ['all_skill_gem_level_+'], 'fmt': ['+#'], 'lord': 'ulaman'},
            {'id': 'K', 'side': 'P', 'lines': ['spell_damage_+%_while_es_full'], 'fmt': ['#%'], 'lord': 'kurgal'},
            {'id': 'D', 'side': 'P', 'lines': ['spell_damage_+%'], 'fmt': ['#%'], 'lord': 'amanamu'}]},
            'Body_Armours_int': {'class': 'Body Armour', 'desecrated': [
                {'id': 'L', 'side': 'P', 'lines': ['local_energy_shield'], 'fmt': ['+#']}]}}},
        'lang': {'ru': {'stats': {'spell_skill_gem_level_+': ['# к уровню всех камней умений чар'],
                                  'spell_damage_+%': ['#% увеличение урона от чар'],
                                  'all_skill_gem_level_+': ['# к уровню всех камней умений'],
                                  'spell_damage_+%_while_es_full': ['#% увеличение урона от чар при полном энергетическом щите']}}},
    }


class RuleTest(unittest.TestCase):
    def test_desecrated_lines_join_after_family_lines(self):
        """Строки очернения — после строк семейств, повтор строки семейства — один раз, строка самой вещи — нет."""
        lines = gamedata.affix_lines(mini())
        self.assertEqual(list(lines), ['spell_skill_gem_level_+', 'spell_damage_+%', 'all_skill_gem_level_+',
                                       'spell_damage_+%_while_es_full'])
        self.assertEqual(lines['all_skill_gem_level_+'], ('all_skill_gem_level_+',))

    def test_multiplier_with_a_condition_after_final_is_a_multiplier(self):
        """Строка очернения-множитель берётся и множителем считается — и когда id кончается на «_+%_final», и когда за ним условие
        («#% more Spell Damage while wielding a Melee Weapon»: до 1.0.1.7 статом плана такую было не выбрать)."""
        cat = mini()
        cat['craft']['pages']['Foci'] = {'class': 'Focus', 'desecrated': [
            {'id': 'M', 'side': 'P', 'lines': ['x_spell_damage_+%_final'], 'fmt': ['#%']},
            {'id': 'W', 'side': 'P', 'lines': ['x_spell_damage_+%_final_while_wielding_melee_weapon'], 'fmt': ['#%']}]}
        lines = gamedata.affix_lines(cat)
        for key in ('x_spell_damage_+%_final', 'x_spell_damage_+%_final_while_wielding_melee_weapon'):
            self.assertIn(key, lines)
            self.assertTrue(gamedata.is_more(key))
        self.assertFalse(gamedata.is_more('x_additional_projectiles_final_chance_%'))

    def test_own_stat_takes_a_desecrated_line_and_its_sign(self):
        """Свой стат из строки семейства и строки очернения принят; знак числа «+» — по формату обеих строк."""
        cat, problems = gamedata.with_stats(mini(), [{'id': 'own_levels', 'name': 'Уровень камней',
                                                       'lines': ['spell_skill_gem_level_+', 'all_skill_gem_level_+']}])
        self.assertEqual(problems, [])
        self.assertIn('own_levels', gamedata.plus_stats(cat))
        alone, problems = gamedata.with_stats(mini(), [{'id': 'own_es_full', 'name': 'Урон при полном щите',
                                                         'lines': ['spell_damage_+%_while_es_full']}])
        self.assertEqual(problems, [])
        self.assertNotIn('own_es_full', gamedata.plus_stats(alone))


@unittest.skipUnless((REAL / 'current.txt').is_file(), 'каталог данных игры не собран')
class RealTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(str(REAL))
        # тот же каталог без страниц крафта — каким его видела программа до строк очернения
        cls.bare = {k: v for k, v in cls.cat.items() if k != 'craft' and not k.startswith('_')}

    def test_all_skill_levels_is_a_property(self):
        lines = gamedata.affix_lines(self.cat)
        self.assertIn('all_skill_gem_level_+', lines)
        self.assertNotIn('all_skill_gem_level_+', gamedata.affix_lines(self.bare))
        self.assertEqual(gamedata.prop_id(self.cat, 'all_skill_gem_level_+'), 'all_skill_gem_level')
        rows = {r['key']: r for r in buildplan.prop_choices(self.cat, 'ru')}
        self.assertEqual(rows['all_skill_gem_level_+']['text'], '# к уровню всех камней умений')

    def test_melee_weapon_multiplier_of_a_focus_is_a_property(self):
        """Фокус, Уламан: «На #% больше урона от чар с оружием ближнего боя в руках» — стат плана: он есть в списке «Редактора», множитель, и
        число скопированного фокуса — его."""
        key = 'abyss_mod_spell_damage_+%_final_while_wielding_melee_weapon'
        self.assertIn('more', gamedata.line_text(self.cat, key, 'en').split())
        self.assertEqual([(r['text'], r['more']) for r in buildplan.prop_choices(self.cat, 'ru') if r['key'] == key],
                         [('На #% больше урона от чар с оружием ближнего боя в руках', True)])
        cat, problems = gamedata.with_stats(self.cat, [{'id': 'own_melee_spells', 'name': 'Чары', 'lines': [key]}])
        self.assertEqual((problems, cat['stats']['stats']['own_melee_spells']['more']), ([], [key]))
        focus = itemstats.passport(cat, itemcopy.identify(cat, itemcopy.parse('\n'.join([
            'Класс предмета: Фокусы', 'Редкость: Редкий', 'Проба', cat['lang']['ru']['bases']['Twig Focus'], '--------', 'Уровень предмета: 80', '--------',
            '{ Префикс "Уламана" (Уровень: 65) — Урон, Чародейский }', 'На 21(17-25)% больше урона от чар с оружием ближнего боя в руках']) + '\n')))
        self.assertEqual(focus['stats'].get('own_melee_spells'), 21)

    def test_former_lines_keep_ids_groups_and_signs(self):
        """Номера свойств, группы строк одного текста и знак числа прежних строк — как без строк очернения."""
        old_ids, new_ids = gamedata.prop_ids(self.bare), gamedata.prop_ids(self.cat)
        self.assertEqual({pid: new_ids.get(pid) for pid in old_ids}, old_ids)
        old_groups, new_groups = gamedata.prop_groups(self.bare), gamedata.prop_groups(self.cat)
        self.assertEqual({k: new_groups.get(k) for k in gamedata.affix_lines(self.bare)},
                         {k: old_groups.get(k) for k in gamedata.affix_lines(self.bare)})
        self.assertEqual(gamedata.plus_stats(self.cat), gamedata.plus_stats(self.bare))

    def test_copied_amulet_counts_the_line_in_own_stat(self):
        """Скопированный амулет с «+1 к уровню всех камней умений» и «+2 к уровню всех камней умений чар»: свой стат из
        этих строк — 3; без строки очернения в стате — 2 (как было)."""
        text = '\n'.join([
            'Класс предмета: Амулеты', 'Редкость: Редкий', 'Проба', 'Солнечный амулет', '--------',
            'Уровень предмета: 80', '--------', '{ Собственное свойство }', '+12(10-15) к духу (implicit)', '--------',
            '{ Суффикс "Уламана" (Уровень: 65) }', '+1 к уровню всех камней умений',
            '{ Суффикс "мага" (Уровень: 2) — Чародейский, Камень }', '+2 к уровню всех камней умений чар']) + '\n'
        for lines, want in ((['spell_skill_gem_level_+', 'all_skill_gem_level_+'], 3), (['spell_skill_gem_level_+'], 2)):
            cat, problems = gamedata.with_stats(self.cat, [{'id': 'own_levels', 'name': 'Уровень камней', 'lines': lines}])
            self.assertEqual(problems, [])
            p = itemstats.passport(cat, itemcopy.parse(text))
            self.assertEqual(p['stats'].get('own_levels'), want, lines)


COST, INVOCATED = 'abyss_mod_spell_damage_+%_final_with_spells_that_cost_life', 'abyss_mod_damage_+%_final_with_invocated_spells'
WAND_MORE = 'wand_mod_all_spell_damage_+%_final'
# страница весов → новое свойство игры 1.0: владыка и числа
NEW = {
    'Foci': {'AbyssModFocusKurgalPrefixInvocationMoreSpellDamage': ('kurgal', [[INVOCATED, 17, 25]])},
    'Staves': {'AbyssModStaffAmanamuPrefixMoreSpellDamageWithSpellsThatCostLife': ('amanamu', [[COST, 71, 81]])},
    'Wands': {'AbyssModWandAmanamuPrefixMoreSpellDamageWithSpellsThatCostLife': ('amanamu', [[COST, 43, 49]]),
              'AbyssModWandAmanamuPrefixHybridMoreSpellAndIncreasedMinionDamage': (
                  'amanamu', [['minion_damage_+%', 55, 64], [WAND_MORE, 33, 37]]),
              'AbyssModWandKurgalPrefixInvocatedMoreSpellDamage': ('kurgal', [[INVOCATED, 45, 55]])}}
# прежние свойства с теми же именем, уровнем и группами: в таблице игры остались, веса у них 0 — игра их не даёт
OLD = ('AbyssModFocusKurgalPrefixInvocationSpellDamage', 'AbyssModStaffAmanamuPrefixSpellDamageWithSpellsThatCostLife',
       'AbyssModWandAmanamuPrefixSpellDamageWithSpellsThatCostLife', 'AbyssModWandAmanamuPrefixHybridSpellAndMinionDamage',
       'AbyssModWandKurgalPrefixInvocatedSpellDamage')


@unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
class CastersTest(unittest.TestCase):
    """Пять очернённых префиксов фокуса, посоха и жезла игры 1.0 — «на N% больше», а не «N% увеличение». До 22.12.2026 на
    страницах весов стояли прежние свойства (жезл: «74–89% увеличение урона чар, стоящих здоровья» вместо «на 43–49%
    больше»): копия предмета с новым свойством своей строки не находила, а «Крафт» и «Возможные свойства» показывали то,
    чего игра не даёт. Числа — данных 1.0.0.5."""

    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(str(REAL))

    def test_pages_have_what_the_game_gives(self):
        pages = self.cat['craft']['pages']
        for slug, want in NEW.items():
            rows = {r['id']: r for r in pages[slug]['desecrated']}
            self.assertEqual({i: (rows[i]['lord'], rows[i]['st']) for i in want if i in rows}, want, slug)
        self.assertEqual([(slug, r['id']) for slug, p in pages.items() for r in p['desecrated'] if r['id'] in OLD], [])

    def test_more_is_not_offered_as_increased(self):
        """Строки «увеличение» прежних свойств среди строк свойств больше нет — ни стату плана, ни списку; новые — множители:
        гибрид жезла — той же строки, что у обычного префикса, строки с условием — свои."""
        lines = gamedata.affix_lines(self.cat)
        for key in ('spell_damage_+%_with_spells_that_cost_life', 'damage_+%_with_invocated_spells'):
            self.assertNotIn(key, lines)
        for key in (COST, INVOCATED, WAND_MORE):
            self.assertIn('more', gamedata.line_text(self.cat, key, 'en').split(), key)
            self.assertIn(key, lines)
            self.assertTrue(gamedata.is_more(key))

    def test_copied_item_finds_its_property(self):
        """Копия предмета с новым свойством: программа узнаёт его на странице весов — id игры, очернённое."""
        def ids(cls, base, *lines):
            text = '\n--------\n'.join(['Item Class: %s\nRarity: Rare\nDoom Song\n%s' % (cls, base), 'Item Level: 82', '\n'.join(lines)]) + '\n'
            item = itemcopy.identify(self.cat, itemcopy.parse(text))
            return [(m['id'], m['how']) for m in craftplan.copied_item(self.cat, item)['mods']]
        lord = '{ Desecrated Prefix Modifier "%s" (Tier: 1) }'
        cost, invocated = '%s%% more Spell Damage with Spells that cost Life', 'Invocated Spells deal %s%% more Damage'
        self.assertEqual(ids('Wands', 'Withered Wand', lord % "Amanamu's", cost % '46(43-49)'),
                         [('AbyssModWandAmanamuPrefixMoreSpellDamageWithSpellsThatCostLife', 'desecrated')])
        self.assertEqual(ids('Wands', 'Withered Wand', lord % "Kurgal's", invocated % '50(45-55)'),
                         [('AbyssModWandKurgalPrefixInvocatedMoreSpellDamage', 'desecrated')])
        self.assertEqual(ids('Wands', 'Withered Wand', lord % "Amanamu's", '35(33-37)% more Spell Damage',
                             'Minions deal 60(55-64)% increased Damage'),
                         [('AbyssModWandAmanamuPrefixHybridMoreSpellAndIncreasedMinionDamage', 'desecrated')])
        self.assertEqual(ids('Staves', 'Ashen Staff', lord % "Amanamu's", cost % '75(71-81)'),
                         [('AbyssModStaffAmanamuPrefixMoreSpellDamageWithSpellsThatCostLife', 'desecrated')])
        self.assertEqual(ids('Foci', 'Twig Focus', lord % "Kurgal's", invocated % '20(17-25)'),
                         [('AbyssModFocusKurgalPrefixInvocationMoreSpellDamage', 'desecrated')])


if __name__ == '__main__':
    unittest.main()
