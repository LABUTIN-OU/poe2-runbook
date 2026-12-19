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
import gamedata  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402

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

    def test_multiplier_with_a_condition_after_final_is_not_taken(self):
        """Строка очернения-множитель с id на «_+%_final» берётся (и она — множитель); с условием после «_+%_final»
        («#% more Spell Damage while wielding a Melee Weapon») — нет: по id множитель не узнать (is_more)."""
        cat = mini()
        cat['craft']['pages']['Foci'] = {'class': 'Focus', 'desecrated': [
            {'id': 'M', 'side': 'P', 'lines': ['x_spell_damage_+%_final'], 'fmt': ['#%']},
            {'id': 'W', 'side': 'P', 'lines': ['x_spell_damage_+%_final_while_wielding_melee_weapon'], 'fmt': ['#%']}]}
        lines = gamedata.affix_lines(cat)
        self.assertIn('x_spell_damage_+%_final', lines)
        self.assertTrue(gamedata.is_more('x_spell_damage_+%_final'))
        self.assertNotIn('x_spell_damage_+%_final_while_wielding_melee_weapon', lines)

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

    def test_melee_weapon_multiplier_of_a_focus_is_not_taken(self):
        """Фокус, Уламан: «#% more Spell Damage while wielding a Melee Weapon» — множитель, а id его так не называет."""
        key = 'abyss_mod_spell_damage_+%_final_while_wielding_melee_weapon'
        self.assertIn('more', gamedata.line_text(self.cat, key, 'en').split())
        self.assertFalse(gamedata.is_more(key))
        self.assertNotIn(key, gamedata.affix_lines(self.cat))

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


if __name__ == '__main__':
    unittest.main()
