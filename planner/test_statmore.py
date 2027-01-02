# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Задание 5 работы «Возможные свойства»: одно свойство одной строкой, «больше» умножает.

Правило 1 — строки свойств игры с одним текстом игры и одним числом чисел, из которых ни одна не local_…, — одно свойство
(gamedata.prop_groups): в 1.0 «На #% больше урона от чар» жезла, посоха и фокуса. План с любым ключом свойства читает его
целиком, запись называет все ключи, два id свойства в одном списке — одна запись.
Правило 2 — строка-множитель (id свойства игры на «_+%_final», gamedata.is_more) умножает число стата: (100 + сумма
остальных строк) × произведение (1 + множитель / 100) − 100; одно свойство игры со всех источников складывается, разные
перемножаются. Стат без множителей и готовые статы — как раньше.
Запуск: python -m unittest planner.test_statmore"""
import json
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buildplan  # noqa: E402
import craftdesk  # noqa: E402
import craftplan  # noqa: E402
import gamedata  # noqa: E402
import heromodel  # noqa: E402
import herostats  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import pinned  # noqa: E402
import slotstats  # noqa: E402
import test_buildplan as tb  # noqa: E402
from test_craftdesk import item_text  # noqa: E402

REAL = Path(HERE).parent / 'catalog' / 'data'
WAND, STAFF, FOCUS = ('wand_mod_all_spell_damage_+%_final', 'staff_mod_all_spell_damage_+%_final',
                      'foci_mod_all_spell_damage_+%_final')
TRIO = (FOCUS, STAFF, WAND)                     # ключи свойства — по алфавиту
# «Recover #% of maximum Mana on Kill» — два свойства игры с одним текстом: префикс монеты Просперо (recover_…, каталог с
# 2026-12-19) и свойство вещей (maximum_mana_%_gained_on_kill): для автора и игрока это одно свойство, как тройка «больше»
MANA_ON_KILL = ('maximum_mana_%_gained_on_kill', 'recover_%_maximum_mana_on_kill')
MAIN_ID = 'foci_mod_all_spell_damage_final'     # основной id: меньший по алфавиту из id строк свойства
# свой стат автора (его build.json 16.12: две строки «больше» из трёх)
AUTHOR = {'id': 'own_caster_damage', 'name': 'Урон хаосом и чарами',
          'lines': ['chaos_damage_+%', 'spell_damage_+%', WAND, STAFF]}


def current():
    """Текущий каталог проекта — данные игры 1.0 (правило про тройку «больше» — о них)."""
    return gamedata.load(REAL)


def mini(order=None, fr=None):
    """Каталог из строк аффиксов: тройка «больше» одного текста, пара «общая / local_…», две строки «увеличение», строка
    маны и строка «от # до #». order — порядок семейств (правило основного ключа от него не зависит), fr — французские
    тексты по ключам."""
    lines = {WAND: '#% more Spell Damage', STAFF: '#% more Spell Damage', FOCUS: '#% more Spell Damage',
             'attack_speed_+%': '#% increased Attack Speed', 'local_attack_speed_+%': '#% increased Attack Speed',
             'spell_damage_+%': '#% increased Spell Damage', 'chaos_damage_+%': '#% increased Chaos Damage',
             'base_maximum_mana': '+# to maximum Mana', 'min_x max_x': 'Adds # to # Damage'}
    ru = {WAND: 'На #% больше урона от чар', STAFF: 'На #% больше урона от чар', FOCUS: 'На #% больше урона от чар',
          'attack_speed_+%': '#% повышение скорости атаки', 'local_attack_speed_+%': '#% повышение скорости атаки',
          'spell_damage_+%': '#% увеличение урона от чар', 'chaos_damage_+%': '#% увеличение урона хаосом',
          'base_maximum_mana': '+# к максимуму маны', 'min_x max_x': 'Добавляет от # до # урона'}
    keys = list(order or lines)
    mods = {'F%s' % k: {'type': 'F', 'gen': 'prefix', 'stats': k.split(), 'lines': [k], 'fmt': ['#'] * len(k.split()), 'mods': []}
            for k in keys}
    lang = {'en': {'stats': {k: [lines[k]] for k in keys}}, 'ru': {'stats': {k: [ru[k]] for k in keys}}}
    if fr:
        lang['fr'] = {'stats': {k: [v] for k, v in fr.items()}}
    return {'mods': mods, 'stats': {'stats': {}, 'order': []}, 'lang': lang}


def more_text(text):
    """Английский текст строки говорит «больше / меньше» (more / less)."""
    words = text.lower().replace('#%', ' ').split()
    return 'more' in words or 'less' in words


class GroupTest(unittest.TestCase):
    """Правило 1: одно свойство — строки одного текста игры и одного числа чисел, ни одной local_…"""

    def test_trio_is_one_property_pairs_stay_two(self):
        cat = mini()
        self.assertEqual(gamedata.prop_keys(cat, STAFF), TRIO)
        self.assertEqual(gamedata.prop_keys(cat, WAND), TRIO)
        # пара «общая / local_…» — две строки: строка самой вещи — другое по смыслу
        self.assertEqual(gamedata.prop_keys(cat, 'attack_speed_+%'), ('attack_speed_+%',))
        self.assertEqual(gamedata.prop_keys(cat, 'local_attack_speed_+%'), ('local_attack_speed_+%',))
        self.assertEqual(gamedata.prop_keys(cat, 'spell_damage_+%'), ('spell_damage_+%',))
        rows = buildplan.prop_choices(cat, 'ru')
        more = [r for r in rows if r['text'] == 'На #% больше урона от чар']
        self.assertEqual(more, [{'key': FOCUS, 'text': 'На #% больше урона от чар', 'keys': list(TRIO), 'id': MAIN_ID, 'more': True}])
        speed = sorted(r['text'] for r in rows if 'скорости атаки' in r['text'])
        self.assertEqual(speed, ['#% повышение скорости атаки', '#% повышение скорости атаки · на самом предмете'])

    def test_main_key_does_not_depend_on_table_order(self):
        keys = list(mini()['mods'])
        for seed in range(5):
            order = [k[1:] for k in keys]
            random.Random(seed).shuffle(order)
            cat = mini(order)
            self.assertEqual((gamedata.prop_main(cat, WAND), gamedata.main_id(cat, 'wand_mod_all_spell_damage_final'),
                              gamedata.main_id(cat, 'staff_mod_all_spell_damage_final')), (FOCUS, MAIN_ID, MAIN_ID))
            self.assertEqual(gamedata.main_id(cat, 'chaos_damage'), 'chaos_damage')

    def test_name_is_the_line_of_any_key_in_the_page_language(self):
        """Название — строка игры любого ключа на языке страницы: своя есть хоть у одной — она, нет — английская."""
        cat = mini(fr={STAFF: '#% Davantage de Dégâts des Sorts'})
        self.assertEqual(gamedata.line_text(cat, FOCUS, 'fr'), '#% Davantage de Dégâts des Sorts')
        self.assertEqual(gamedata.line_text(cat, WAND, 'de'), '#% more Spell Damage')
        self.assertEqual(next(r['text'] for r in buildplan.prop_choices(cat, 'fr') if r.get('more')), '#% Davantage de Dégâts des Sorts')

    @unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
    def test_live_1_0(self):
        """Данные 1.0: строк выбора с одним английским текстом и разными ключами — тройка «больше» (одно свойство) и пары
        «общая / local_…» (две строки); выдача — одна строка тройки, у каждой пары — две."""
        cat = current()
        groups = {v for v in gamedata.prop_groups(cat).values()}
        self.assertEqual(groups, {TRIO, MANA_ON_KILL})
        rows = buildplan.prop_choices(cat, 'ru')
        self.assertEqual(sorted(r['keys'] for r in rows if r.get('keys')), sorted([list(TRIO), list(MANA_ON_KILL)]))
        self.assertEqual(len([r for r in rows if r['text'] == 'На #% больше урона от чар']), 1)
        by_text = {}
        for key in gamedata.affix_lines(cat):
            text = gamedata.line_text(cat, key, 'en')
            if text != key:
                by_text.setdefault((text, len(gamedata.affix_lines(cat)[key])), []).append(key)
        pairs = [ks for ks in by_text.values() if len(ks) > 1 and any(k.startswith('local_') for k in ks)]
        self.assertTrue(pairs)
        for ks in pairs:
            shown = [r for r in rows if r['key'] in ks]
            self.assertEqual(len(shown), len(ks), ks)

    @pinned.world
    def test_world_0_5_has_no_groups(self):
        """Мир 0.5.5.10: «больше» на оружии нет — свойств из нескольких строк нет, выдача как была (строка — ключ)."""
        cat = pinned.catalog()
        self.assertEqual(gamedata.prop_groups(cat), {})
        rows = buildplan.prop_choices(cat, 'ru')
        self.assertFalse([r for r in rows if r.get('keys') or r.get('more')])


class PlanReadTest(unittest.TestCase):
    """План с одним, двумя и тремя ключами свойства читается одинаково; запись называет все ключи; id — одним."""

    def test_one_two_three_keys_read_the_same(self):
        cat = mini()
        recs = []
        for lines in ([STAFF], [WAND, STAFF], [STAFF, FOCUS, WAND]):
            defs = [{'id': 'own_x', 'name': 'Чары', 'lines': ['spell_damage_+%'] + lines}]
            got, problems = gamedata.with_stats(dict(cat, stats={'stats': {'x': {'ids': ['x']}}, 'order': ['x']}), defs, ['own_x'])
            self.assertEqual(problems, [])
            recs.append(got['stats']['stats']['own_x'])
        self.assertEqual(recs[0], recs[1])
        self.assertEqual(recs[1], recs[2])
        self.assertEqual(recs[0], {'ids': ['spell_damage_+%'], 'more': list(TRIO), 'above': 100, 'own': True, 'unit': '%'})

    def test_record_for_the_file_names_every_key(self):
        cat = mini()
        out, problems = gamedata.stat_defs(cat, [dict(AUTHOR)])
        self.assertEqual(problems, [])
        self.assertEqual(out[0]['lines'], ['chaos_damage_+%', 'spell_damage_+%', FOCUS, STAFF, WAND])
        # повтор ключа — по-прежнему нельзя; два ключа одного свойства — можно (одно свойство)
        self.assertEqual(gamedata.stat_defs(cat, [dict(AUTHOR, lines=[STAFF, STAFF])])[0], [])
        self.assertEqual(gamedata.stat_defs(cat, [dict(AUTHOR, lines=[STAFF, WAND])])[0][0]['lines'], list(TRIO))

    def test_limit_counts_properties(self):
        """MAX_STAT_LINES считает свойства: 12 свойств, одно из них — тройка (14 ключей), — можно; 13 — нельзя."""
        keys = ['k%02d_+%%' % n for n in range(12)]
        cat = mini()
        for k in keys:
            cat['mods']['F' + k] = {'type': 'F', 'gen': 'prefix', 'stats': [k], 'lines': [k], 'fmt': ['#'], 'mods': []}
            cat['lang']['en']['stats'][k] = ['#%% increased thing %s' % k]
            cat['lang']['ru']['stats'][k] = ['#%% увеличение %s' % k]
        cat.pop('_affix_lines', None)
        ok = gamedata.stat_defs(cat, [{'id': 'own_x', 'name': 'Икс', 'lines': keys[:11] + [WAND, STAFF, FOCUS]}])
        self.assertEqual((len(ok[0]), ok[1]), (1, []))
        self.assertEqual(len(ok[0][0]['lines']), 14)
        bad = gamedata.stat_defs(cat, [{'id': 'own_x', 'name': 'Икс', 'lines': keys + [WAND]}])
        self.assertEqual(bad[0], [])
        self.assertEqual(len(bad[1]), 1)

    def test_two_ids_in_one_list_are_one_row(self):
        cat = mini()
        raw = {'stages': [{'id': 's', 'stats': {'order': ['wand_mod_all_spell_damage_final'],
                                                 'sum': ['staff_mod_all_spell_damage_final', 'res_cold', MAIN_ID], 'tie': []},
                           'slotStats': {'weapon': ['staff_mod_all_spell_damage_final', {'id': 'wand_mod_all_spell_damage_final', 'cap': 5}]}}],
               'goals': [{'id': 'g', 'stat': 'staff_mod_all_spell_damage_final', 'gives': {'wand_mod_all_spell_damage_final': 3}}],
               'route': {'goals': [{'id': 'r', 'gives': {'staff_mod_all_spell_damage_final': 2, MAIN_ID: 5, 'life': 1}}]}}
        got = gamedata.same_stats(cat, raw)
        st = got['stages'][0]
        self.assertEqual(st['stats'], {'order': [MAIN_ID], 'sum': ['res_cold'], 'tie': []})
        self.assertEqual(st['slotStats'], {'weapon': [MAIN_ID]})
        self.assertEqual((got['goals'][0]['stat'], got['goals'][0]['gives']), (MAIN_ID, {MAIN_ID: 3}))
        self.assertEqual(got['route']['goals'][0]['gives'], {MAIN_ID: 2, 'life': 1})
        # исходный план не тронут; приводить нечего — тот же объект
        self.assertEqual(raw['stages'][0]['stats']['order'], ['wand_mod_all_spell_damage_final'])
        self.assertIs(gamedata.same_stats(cat, got), got)
        # id, который план назвал своим статом, — его запись, не свойство
        named = dict(raw, statDefs=[{'id': 'staff_mod_all_spell_damage_final', 'name': 'Своё', 'lines': ['spell_damage_+%']}])
        self.assertEqual(gamedata.same_stats(cat, named)['goals'][0]['stat'], 'staff_mod_all_spell_damage_final')

    def test_any_id_reads_the_whole_property(self):
        cat = dict(mini(), stats={'stats': {'life': {'ids': ['base_maximum_life']}}, 'order': ['life']})
        got, problems = gamedata.with_stats(cat, None, ['staff_mod_all_spell_damage_final'])
        self.assertEqual(problems, [])
        self.assertEqual(got['stats']['stats'][MAIN_ID],
                         {'ids': [], 'more': list(TRIO), 'above': 100, 'own': True, 'unit': '%', 'line': FOCUS})
        self.assertNotIn('staff_mod_all_spell_damage_final', got['stats']['stats'])
        self.assertEqual(got['lang']['ru']['statNames'][MAIN_ID], ['На #% больше урона от чар'] * 2)


class MoreTest(unittest.TestCase):
    """Правило 2: какая строка множитель и как считается число стата."""

    def test_more_by_id_matches_the_text(self):
        """Множитель — по id («…_+%_final», дальше — конец или условие); английский текст каждой строки выбора сверен: id говорит
        «множитель» — в тексте more / less, и наоборот (на обоих мирах). Расхождение — красная проверка."""
        cats = [current()] + ([pinned.catalog()] if pinned.ready() else [])
        for cat in cats:
            lines = gamedata.affix_lines(cat)
            wrong = [k for k, ids in lines.items() if gamedata.line_text(cat, k, 'en') != k
                     and any(gamedata.is_more(i) for i in ids) != more_text(gamedata.line_text(cat, k, 'en'))]
            self.assertEqual(wrong, [], cat.get('version'))
        self.assertTrue(gamedata.is_more(STAFF))
        self.assertTrue(gamedata.is_more('titan_damage_+%_final_against_heavy_stunned_enemies'))
        self.assertFalse(gamedata.is_more('spell_damage_+%_finality'))          # только целым словом
        self.assertFalse(gamedata.is_more('spell_skills_fire_2_additional_projectiles_final_chance_%'))

    def test_formula(self):
        """(100 + сумма) × произведение (1 + м / 100) − 100: один множитель; два разных свойства игры; одно свойство с двух
        источников (складываются); «меньше» (отрицательное)."""
        cat, _ = gamedata.with_stats(dict(mini(), stats={'stats': {}, 'order': []}),
                                     [{'id': 'own_x', 'name': 'Чары', 'lines': ['spell_damage_+%', WAND, STAFF]}], ['own_x'])

        def hero(*more, flat=447):
            rec = {'flat': [(flat, 'tree')], 'inc': [], 'more': [(v, 'item', gid) for gid, v in more], 'capUp': [], 'from': {},
                   'convert': {}}
            return heromodel.totals(cat, {'fixed': {'own_x': rec}}, [])['own_x']['total']
        self.assertEqual(hero(), 447)                                       # без множителя — сумма
        self.assertEqual(hero((STAFF, 62)), 786)                            # (100 + 447) × 1,62 − 100 = 786,14
        self.assertEqual(hero((WAND, 30), (FOCUS, 25)), 789)               # 547 × 1,3 × 1,25 − 100 = 788,875
        self.assertEqual(hero((STAFF, 10), (STAFF, 62)), 841)              # одно свойство: 547 × 1,72 − 100 = 840,84
        self.assertEqual(hero((STAFF, -20)), 338)                           # «меньше»: 547 × 0,8 − 100 = 337,6
        self.assertEqual(hero((STAFF, 62), flat=0), 62)

    @unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
    def test_items_by_the_formula_1_0(self):
        """Посох «больше» 62%: число предмета 62; с рунами (100% увеличения) — (100 + 100) × 1,62 − 100 = 224, без рун —
        62, вставки дают 162; у героя с 447 — 786 и 948 (руны 100 + 447). Жезл и фокус с «больше» — два множителя."""
        base, _ = gamedata.with_stats(current(), [dict(AUTHOR)], ['own_caster_damage'])

        def item(cls, base_ru, line, runes=()):
            mods = ['{ Префикс "Проба" (Уровень: 1) }\n' + line]
            text = item_text(cls, 'Редкий', 'Проба', base_ru, ilvl=48, mods=mods, extra=[list(runes)] if runes else ())
            return itemcopy.identify(base, itemcopy.parse(text))
        staff = itemstats.passport(base, item('Посохи', 'Пепельный посох', 'На 62(58-66)% больше урона от чар'))
        runed = itemstats.passport(base, item('Посохи', 'Пепельный посох', 'На 62(58-66)% больше урона от чар',
                                              ['100% увеличение урона от чар (rune)']))
        self.assertEqual(staff['stats']['own_caster_damage'], 62)
        self.assertEqual(runed['stats']['own_caster_damage'], 224)
        self.assertEqual(itemstats.bare(runed)['stats']['own_caster_damage'], 62)
        self.assertEqual(itemstats.inserts(runed)['own_caster_damage'], 162)
        ctx = {'fixed': {'own_caster_damage': {'flat': [(447, 'tree')], 'inc': [], 'more': [], 'capUp': [], 'from': {}, 'convert': {}}}}
        tot = lambda pairs: heromodel.totals(base, ctx, pairs)['own_caster_damage']['total']      # noqa: E731
        self.assertEqual((tot([]), tot([(staff, 'Staff')]), tot([(runed, 'Staff')])), (447, 786, 948))
        wand = itemstats.passport(base, item('Жезлы', 'Увядший жезл', 'На 30(27-31)% больше урона от чар'))
        focus = itemstats.passport(base, item('Фокусы', 'Фокус из веток', 'На 12(10-12)% больше урона от чар'))
        self.assertEqual(tot([(wand, 'Wand'), (focus, 'Focus')]), round(547 * 1.3 * 1.12 - 100))
        self.assertEqual(herostats.passport_sums([wand, focus])['own_caster_damage'], round(100 * 1.3 * 1.12 - 100))
        # паспорт для страницы: строка стата — число по правилу, из чего оно — и строка «больше»
        row = next(r for r in itemstats.view(base, item('Посохи', 'Пепельный посох', 'На 62(58-66)% больше урона от чар'))['rows']
                   if r['id'] == 'own_caster_damage')
        self.assertEqual((row['value'], [p['v'] for p in row['parts']]), (62, [62]))

    @unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
    def test_passport_parts_name_game_lines_when_a_part_multiplies_1_0(self):
        """Дополнение 1 (решение автора 16.12, вариант Б): среди частей стата на предмете есть «больше» — у частей строка
        игры с числом на языке страницы (line, без диапазона) и пометка множителя (more): подсказка паспорта называет их
        строками игры через « · ». Множителя среди частей нет — части прежние ({v, src, text}: сумма «+»)."""
        base, _ = gamedata.with_stats(current(), [dict(AUTHOR)], ['own_caster_damage'])

        def row(line, runes=(), lang='ru'):
            mods = ['{ Префикс "Проба" (Уровень: 1) }\n' + line]
            text = item_text('Посохи', 'Редкий', 'Проба', 'Пепельный посох', ilvl=48, mods=mods, extra=[list(runes)] if runes else ())
            it = itemcopy.identify(base, itemcopy.parse(text))
            return next(r for r in itemstats.view(base, it, lang)['rows'] if r['id'] == 'own_caster_damage')
        got = row('На 54(51-57)% больше урона от чар', ['50% увеличение урона от чар (rune)'])
        self.assertEqual(got['value'], 131)
        self.assertEqual(got['parts'], [
            {'v': 50, 'src': 'rune', 'text': '50% увеличение урона от чар', 'line': '50% увеличение урона от чар'},
            {'v': 54, 'src': 'prefix', 'text': 'На 54(51-57)% больше урона от чар', 'line': 'На 54% больше урона от чар', 'more': True}])
        en = row('На 54(51-57)% больше урона от чар', ['50% увеличение урона от чар (rune)'], 'en')
        self.assertEqual([p['line'] for p in en['parts']], ['50% increased Spell Damage', '54% more Spell Damage'])
        # множителя нет — прежние части (подсказка — сумма «+»)
        plain = row('+47(29-48) к максимуму маны', ['50% увеличение урона от чар (rune)'])
        self.assertEqual(plain['parts'], [{'v': 50, 'src': 'rune', 'text': '50% увеличение урона от чар'}])
        # части одной строки игры от одного источника сложены; «меньше» — вариантом «меньше»
        parts = itemstats.game_parts(base, [
            {'v': 50, 'src': 'rune', 'text': 'a', 'key': 'spell_damage_+%'}, {'v': 50, 'src': 'rune', 'text': 'b', 'key': 'spell_damage_+%'},
            {'stat': 'own_caster_damage', 'layer': 'more', 'v': -20, 'src': 'prefix', 'text': 'c', 'key': STAFF}], 'ru')
        self.assertEqual([(p['v'], p.get('line'), p.get('more')) for p in parts],
                         [(100, '100% увеличение урона от чар', None), (-20, 'На 20% меньше урона от чар', True)])

    @unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
    def test_two_affixes_of_one_property_on_one_item_add_up_1_0(self):
        """Чистый префикс «больше» и гибрид «больше / мана» на ОДНОМ посохе — одно свойство игры (staff_…): значения
        складываются, потом множитель один (игра в простой копии и сама пишет их одной строкой «На 77% больше»): число
        предмета 77; у героя с 386 — (100 + 386) × 1,77 − 100 = 760, руна 50% к нему — 849. В подсказке паспорта — одна
        часть «больше» (одна строка игры от одного источника)."""
        base, _ = gamedata.with_stats(current(), [dict(AUTHOR)], ['own_caster_damage'])
        mods = ['{ Префикс "Проба" (Уровень: 4) }\nНа 54(51-57)% больше урона от чар',
                '{ Префикс "Гибрид" (Уровень: 4) }\nНа 23(22-25)% больше урона от чар\n+60(57-66) к максимуму маны']

        def staff(runes=()):
            text = item_text('Посохи', 'Редкий', 'Проба', 'Пепельный посох', ilvl=48, mods=mods, extra=[list(runes)] if runes else ())
            return itemcopy.identify(base, itemcopy.parse(text))
        p = itemstats.passport(base, staff())
        more = [(x['gid'], x['v']) for x in p['layered'] if x['stat'] == 'own_caster_damage']
        self.assertEqual(more, [(STAFF, 54), (STAFF, 23)])
        self.assertEqual(p['stats']['own_caster_damage'], 77)
        ctx = {'fixed': {'own_caster_damage': {'flat': [(386, 'tree')], 'inc': [], 'more': [], 'capUp': [], 'from': {}, 'convert': {}}}}
        tot = lambda pp: heromodel.totals(base, ctx, [(pp, 'Staff')])['own_caster_damage']['total']      # noqa: E731
        self.assertEqual(tot(p), 760)
        self.assertEqual(tot(itemstats.passport(base, staff(['50% увеличение урона от чар (rune)']))), 849)
        row = next(r for r in itemstats.view(base, staff())['rows'] if r['id'] == 'own_caster_damage')
        self.assertEqual([(x['v'], x.get('line'), x.get('more')) for x in row['parts']], [(77, 'На 77% больше урона от чар', True)])

    @unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
    def test_lord_prefix_of_a_wand_multiplies_1_0(self):
        """Очернённый гибрид Аманаму жезла («на 33–37% больше урона от чар», «55–64% увеличение урона приспешников»),
        поставленный на предмет «Крафтом» (craftdesk.with_rec — запись страницы весов, середина ступени): в стат идёт
        множителем — с рунами 100% (100 + 100) × 1,35 − 100 = 170. До 22.12.2026 на странице стояло прежнее «увеличение
        55–64%» — оно складывалось: 159,5."""
        base, _ = gamedata.with_stats(current(), [dict(AUTHOR)], ['own_caster_damage'])
        page = craftplan.page_of(base, craftplan.Game(base).base('Withered Wand'))
        rec = next(r for r in page['desecrated'] if WAND in [s[0] for s in r['st']])
        self.assertEqual(rec['st'], [['minion_damage_+%', 55, 64], [WAND, 33, 37]])
        text = item_text('Жезлы', 'Редкий', 'Проба', 'Увядший жезл', ilvl=80, extra=[['100% увеличение урона от чар (rune)']],
                         mods=['{ Суффикс "Проба" (Уровень: 1) }\n+7(5-8) к интеллекту'])
        bare = itemcopy.identify(base, itemcopy.parse(text))
        got = itemstats.passport(base, craftdesk.with_rec(base, bare, rec))
        self.assertEqual(itemstats.passport(base, bare)['stats']['own_caster_damage'], 100)
        self.assertEqual([(x['layer'], x['v']) for x in got['layered'] if x['stat'] == 'own_caster_damage'], [('more', 35)])
        self.assertEqual(got['stats']['own_caster_damage'], 170)

    def test_refused_with_a_flat_line(self):
        """Строка-множитель в стате со строкой без процентов — отказ словами; «от # до #» — прежний отказ числа чисел;
        стат из одних множителей — можно."""
        cat = mini()
        out, problems = gamedata.stat_defs(cat, [{'id': 'own_x', 'name': 'Икс', 'lines': [STAFF, 'base_maximum_mana']}])
        self.assertEqual(out, [])
        self.assertEqual(problems, ['свой стат «Икс»: строку «больше» нельзя сложить в один стат со строкой без процентов'])
        out, problems = gamedata.stat_defs(cat, [{'id': 'own_x', 'name': 'Икс', 'lines': [STAFF, 'min_x max_x']}])
        self.assertEqual(problems, ['свой стат «Икс»: строку «от # до #» нельзя сложить в один стат со строкой из одного числа'])
        out, problems = gamedata.stat_defs(cat, [{'id': 'own_x', 'name': 'Икс', 'lines': [STAFF, WAND]}])
        self.assertEqual((problems, out[0]['lines']), ([], list(TRIO)))

    def test_stat_without_multipliers_as_before(self):
        """Стат без строк-множителей: запись без more и above, итог героя — сумма (не целым: модель его не считает)."""
        cat, _ = gamedata.with_stats(dict(mini(), stats={'stats': {}, 'order': []}),
                                     [{'id': 'own_x', 'name': 'Икс', 'lines': ['spell_damage_+%', 'chaos_damage_+%']}], ['own_x'])
        rec = cat['stats']['stats']['own_x']
        self.assertEqual(rec, {'ids': ['spell_damage_+%', 'chaos_damage_+%'], 'own': True, 'unit': '%'})
        self.assertFalse(heromodel.modelled(cat, 'own_x'))
        ctx = {'fixed': {'own_x': {'flat': [(10.5, 'tree'), (20, 'reward')], 'inc': [], 'more': [], 'capUp': [], 'from': {}, 'convert': {}}}}
        self.assertEqual(heromodel.totals(cat, ctx, [])['own_x']['total'], 30.5)

    def test_same_property_adds_different_multiply(self):
        self.assertAlmostEqual(heromodel.more_mult([(10, 'a', 'x'), (20, 'b', 'x'), (50, 'c', 'y')]), 1.3 * 1.5)
        # строка слоя без свойства игры (прежняя запись) — своим множителем, как раньше
        self.assertAlmostEqual(heromodel.more_mult([(10, 'a'), (20, 'b')]), 1.1 * 1.2)


class CarriersTest(unittest.TestCase):
    """Строка «больше» — источник стата на слоте (помощник её видит), мера её — в числах героя."""

    @unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
    def test_staff_carries_the_stat(self):
        cat, _ = gamedata.with_stats(current(), [dict(AUTHOR)], ['own_caster_damage'])
        table = slotstats.carriers(cat, [('weapon', 'Оружие', 'Staff')], ilvl=48)
        found = table['own_caster_damage']['weapon']
        more = [a for a in found['affix'] if a.get('more')]
        self.assertTrue(more)
        self.assertTrue(slotstats.is_source(found))
        # мера одного аффикса: строка «больше» — своей мерой (more_unit), не числом увеличения
        self.assertEqual(herostats.more_unit(table, 'own_caster_damage', 'weapon', 48), 66)
        self.assertIsNone(herostats.unit_of(table, 'own_caster_damage', 'weapon', 48, own=True))
        self.assertEqual(herostats.unit_of(table, 'own_caster_damage', 'weapon', 48, own=True, more=True), 66)
        # готовый стат: его слой more — узлы восхождения, аффиксом их нет
        self.assertFalse([a for f in table['life'].values() for a in f['affix'] if a.get('more')])

    @unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
    def test_a_line_of_two_numbers_is_measured_by_its_middle(self):
        """«Добавляет от 3 до 9 урона»: ступень, встроенное свойство и вставка дают стату середину строки, как и сам предмет, —
        у «от 1–4 до 60–71» лучший аффикс 37,5, а не 4. И у «Крафта»: диапазон и порог ступени — той же мерой."""
        keys = [' '.join(sid.format(x) for x in ('minimum', 'maximum')) for sid in (
            'attack_{0}_added_physical_damage', 'attack_{0}_added_lightning_damage',
            'allies_in_presence_attack_{0}_added_lightning_damage')]
        phys, light, allies = refs = [gamedata.prop_id(current(), k) for k in keys]
        cat, problems = gamedata.with_stats(current(), [], refs)
        self.assertEqual(problems, [])
        table = slotstats.carriers(cat, [('ring', 'Кольцо', 'Ring'), ('weapon', 'Оружие', 'Sceptre')])
        top = lambda sid, slot: slotstats.best_step(table[sid][slot]['affix'][0])[1:]      # noqa: E731
        self.assertEqual((top(phys, 'ring'), top(light, 'ring'), top(allies, 'weapon')), ([17, 25.5], [30.5, 37.5], [30.5, 37.5]))
        self.assertIn([2.5, 2.5], [x['vals'] for x in table[phys]['ring']['implicit'] if x['base'] == 'Iron Ring'])
        # свойство с одним числом — как было: числа ступеней каталога
        life = next(a for a in table['life']['ring']['affix'] if not a['hybrid'])
        fam = next(f for f in cat['mods'].values() if f['type'] == life['type'] and f['stats'] == ['base_maximum_life'])
        self.assertTrue({tuple(x[1:]) for x in life['steps']} <= {tuple(m['vals'][0]) for m in fam['mods']})
        game = craftplan.Game(cat, 'ru')
        page = craftplan.page_of(cat, game.base('Iron Ring'))
        self.assertEqual(max(game.span(m, light) for m in page['normal'] if game.gives(m, light)), (30.5, 37.5))
        self.assertTrue(any(game.gives(m, light, 30) for m in page['normal']))
        self.assertFalse(any(game.gives(m, light, 31) for m in page['normal']))


class ServerTest(unittest.TestCase):
    """Через программу: файл билда с двумя ключами тройки читается целиком, запись пишет три; id — одним."""

    def setUp(self):
        import server
        import test_treeplan
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / 'Client.txt').write_text(test_treeplan.LOG, encoding='utf-8')
        (root / 'plan.json').write_text(json.dumps({'version': 2, 'route': 'route.json', 'build': 'build.json'}), encoding='utf-8')
        (root / 'route.json').write_text(json.dumps(tb.GOALS_ROUTE, ensure_ascii=False), encoding='utf-8')
        self.build = root / 'build.json'
        self.root = root
        self.server = server

    def tearDown(self):
        self.tmp.cleanup()

    def app(self, text):
        self.build.write_bytes(text.replace('\n', '\r\n').encode('utf-8'))
        app = self.server.App(self.root / 'Client.txt', self.root / 'plan.json', self.root / 'runs', backup_dir=self.root / 'backup')
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        if not app.catalog or STAFF not in gamedata.affix_lines(app.catalog):
            self.skipTest('нет данных игры 1.0')
        return app

    def test_author_file_reads_whole_and_writes_three_keys(self):
        text = buildplan.render_sections(tb.GOALS_BUILD, {
            'statDefs': [dict(AUTHOR)],
            'stages': [{'id': 'start', 'name': 'Кампания', 'attrs': [],
                        'stats': {'order': ['own_caster_damage', 'wand_mod_all_spell_damage_final'],
                                  'sum': ['staff_mod_all_spell_damage_final', 'res_cold', 'life'], 'tie': []}}]})
        app = self.app(text)
        self.assertEqual(app.plan_problems, [])
        rec = app.catalog['stats']['stats']['own_caster_damage']
        self.assertEqual((rec['ids'], rec['more'], rec['above']), (['chaos_damage_+%', 'spell_damage_+%'], list(TRIO), 100))
        # два id свойства в одном списке — одна строка, id — основной
        st = app.plan['stages'][0]['stats']
        ids = [x['id'] for g in ('order', 'sum', 'tie') for x in st[g]]
        self.assertEqual(ids, ['own_caster_damage', MAIN_ID, 'res_cold', 'life'])
        d = app.build_view()
        self.assertEqual(d['stages'][0]['stats']['order'], ['own_caster_damage', MAIN_ID])
        self.assertEqual(len([r for r in d['props'] if r['text'] == 'На #% больше урона от чар']), 1)
        part = next(c for c in d['catalog'] if c['id'] == 'own_caster_damage')['parts']
        self.assertEqual(part['lines'].count('На #% больше урона от чар'), 1)
        # запись — как с редактора: разделы, какими их отдаёт страница
        ok, problems = app.save_build({'statDefs': d['statDefs'], 'stages': d['stages']})
        self.assertEqual((ok, problems), (True, []))
        build = json.loads(self.build.read_bytes().decode('utf-8'))
        self.assertEqual(build['statDefs'][0]['lines'], ['chaos_damage_+%', 'spell_damage_+%', FOCUS, STAFF, WAND])
        self.assertEqual(build['stages'][0]['stats']['order'], ['own_caster_damage', MAIN_ID])
        self.assertEqual(build['stages'][0]['stats']['sum'], ['res_cold', 'life'])
        self.assertEqual(app.plan_problems, [])

    def test_unlisted_stat_with_more_once_in_not_counted(self):
        """Стат с «больше», которого нет в списке слота: окно сравнения называет его «не в счёт» одной строкой — числом по
        правилу у вещи без вставок (жезл «больше» 30% и руна 50%: без руны — 30), а его строка паспорта («ещё …») — числом
        с рунами (95) и частями-строками игры (вариант Б)."""
        text = buildplan.render_sections(tb.GOALS_BUILD, {'statDefs': [dict(AUTHOR)]})
        app = self.app(text)
        wand = ('Класс предмета: Жезлы\nРедкость: Редкий\nПроба\nУвядший жезл\n--------\nТребуется: Уровень 1\n--------\nГнезда: S\n'
                '--------\nУровень предмета: 48\n--------\n50% увеличение урона от чар (rune)\n--------\n'
                '{ Префикс "Проба" (Уровень: 5) — Урон, Чародейский }\nНа 30(27-31)% больше урона от чар\n')
        self.assertTrue(app.take_copy(wand))
        cp = app.view('ru')['copy']
        row = next(r for r in cp['stats']['rows'] if r['id'] == 'own_caster_damage')
        self.assertEqual((row['value'], [(p.get('line'), p.get('more')) for p in row['parts']]),
                         (95, [('50% увеличение урона от чар', None), ('На 30% больше урона от чар', True)]))
        offs = [o for r in cp['rows'] for o in (r.get('answer') or {}).get('offs') or () if o.get('id') == 'own_caster_damage']
        self.assertEqual([(o['kind'], o['diff'], o['unit']) for o in offs], [('stat', 30, '%')])


if __name__ == '__main__':
    unittest.main()
