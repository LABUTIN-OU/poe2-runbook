# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверки catalog/poe2db_digest.py: выжимка весов «Крафта» из страницы класса poe2db.

    python -X utf8 -m unittest catalog.test_poe2db_digest

Данные проверки — малая вырезка страницы https://poe2db.tw/us/Wands от 2026-12-10: 7 строк свойств из 230 (2 обычных,
сущность, совершенная сущность, 3 очернённых), только поля свойств — около 1% страницы. Содержимое poe2db —
CC BY-NC-SA 3.0. Рядом — 15 свойств игры из mods.json 0.5.5.10 (кандидаты этих строк) и строки выжимки 19.11
(catalog/sources/0.5.5.10/poe2db/Wands.json) — то, что команда должна получить."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import poe2db_digest as pd  # noqa: E402

FIXTURE = json.loads(r'''{"page":{"baseitem":{"href":"Wands","cn":"Wand","attr":[]},"gen":{"1":"Prefix","2":"Suffix"},"normal":[{"Name":"of the Pupil","Level":"1","ModGenerationTypeID":"2","ModFamilyList":["Intelligence"],"DropChance":"1000","str":"<span class='mod-value'>+(5<span class=\"ndash\">—</span>8)</span> to <span class=\"KeywordPopups\" data-hover=\"?s=LZ4ujEwczH8fIdDA7bvjeiRmjWnycuqHPUUGpESPqmLCQ%3D%3D\">Intelligence</span>","spawn_no":["ring","amulet","helmet","int_armour","str_int_armour","dex_int_armour","str_dex_int_armour","dagger","warstaff","flail","wand","staff","sceptre","trap","talisman","default"],"fossil_no":["attribute"]},{"Name":"Beryl","Level":"1","ModGenerationTypeID":"1","ModFamilyList":["IncreasedMana"],"DropChance":"1000","str":"<span class='mod-value'>+(10<span class=\"ndash\">—</span>14)</span> to maximum Mana","spawn_no":["ring","amulet","belt","helmet","gloves","boots","focus","sceptre","wand","trap","default"],"fossil_no":["resource","mana"]}],"essence":[{"Name":"<a class=\"item_currency StackableCurrency\" data-hover=\"?s=LZ4ujEwczH1eI1RJbDusNOYnyCnyc%2BhHPEcF4wUdI6cCZGP9L2Co%2FarLbMKBKX9AjpQEAy6Q6JprpzID3oS73DBBPXlrW4iaQ%3D%3D\" href=\"Lesser_Essence_of_Sorcery\"><img loading=\"lazy\" decoding=\"async\" src=\"https://cdn.poe2db.tw/image/Art/2DItems/Currency/Essence/CasterEssenceLesser.webp\" alt=\"CasterEssenceLesser\" height=\"16\" />Lesser Essence of Sorcery</a>","Level":"8","ModGenerationTypeID":"1","ModFamilyList":["WeaponCasterDamagePrefix"],"DropChance":0,"str":"<span class='mod-value'>(35<span class=\"ndash\">—</span>44)</span>% increased <span class=\"KeywordPopups\" data-hover=\"?s=LZ4ujEwczH8fIdDA7bvjeiRmjWnydG0DfwU\">Spell</span> Damage","spawn_no":["focus","wand","default"],"fossil_no":["caster_damage","damage","caster"],"Code":"SpellDamageOnWeapon2","reqlvl":6,"Removes":false,"IsAlloy":false,"type":"essence"}],"perfect_essence":[{"Name":"<a class=\"item_currency StackableCurrency\" data-hover=\"?s=LZ4ujEwczH1eI1RJbDusNOYnyCnyc%2BhHPEcF4wUdI6cCZGP9L2Co%2FarLbMKBKX9AjpQEAy6X6Jou5zZPkwS%2BXvMAtPHv2kzfpQ%3D\" href=\"Perfect_Essence_of_Sorcery\"><img loading=\"lazy\" decoding=\"async\" src=\"https://cdn.poe2db.tw/image/Art/2DItems/Currency/Essence/CasterEssencePerfect.webp\" alt=\"CasterEssencePerfect\" height=\"16\" />Perfect Essence of Sorcery</a>","Level":"72","ModGenerationTypeID":"2","ModFamilyList":["IncreaseSocketedGemLevel"],"DropChance":0,"str":"<span class='mod-value'>+3</span> to Level of all <span class=\"KeywordPopups\" data-hover=\"?s=LZ4ujEwczH8fIdDA7bvjeiRmjWnydG0DfwU\">Spell</span> Skills","spawn_no":["default"],"fossil_no":["caster","gem"],"Code":"EssenceSpellSkillLevel1H1","reqlvl":57,"Removes":true,"IsAlloy":false,"type":"essence"}],"desecrated":[{"Name":"Amanamu's","Level":"65","ModGenerationTypeID":"1","ModFamilyList":["MinionDamage","WeaponCasterDamagePrefix"],"DropChance":1,"str":"<span class='mod-value'>(55<span class=\"ndash\">—</span>64)</span>% increased <span class=\"KeywordPopups\" data-hover=\"?s=LZ4ujEwczH8fIdDA7bvjeiRmjWnydG0DfwU\">Spell</span> Damage<br><span class=\"KeywordPopups\" data-hover=\"?s=LZ4ujEwczH8fIdDA7bvjeiRmjWnyc%2BtBvkXGA%3D%3D\">Minions</span> deal <span class='mod-value'>(55<span class=\"ndash\">—</span>64)</span>% increased Damage","spawn_no":["wand","default","amanamu_mod"],"fossil_no":["unveiled_mod","amanamu_mod","caster","minion"],"type":"Desecrated"},{"Name":"Amanamu's","Level":"65","ModGenerationTypeID":"1","ModFamilyList":["WeaponCasterDamagePrefix"],"DropChance":1,"str":"<span class='mod-value'>(74<span class=\"ndash\">—</span>89)</span>% increased <span class=\"KeywordPopups\" data-hover=\"?s=LZ4ujEwczH8fIdDA7bvjeiRmjWnydG0DfwU\">Spell</span> Damage with <span class=\"KeywordPopups\" data-hover=\"?s=LZ4ujEwczH8fIdDA7bvjeiRmjWnydG0DfwU\">Spells</span> that cost Life","spawn_no":["wand","default","amanamu_mod"],"fossil_no":["unveiled_mod","amanamu_mod"],"type":"Desecrated"},{"Name":"of Ulaman","Level":"65","ModGenerationTypeID":"2","ModFamilyList":["ArmourBreak"],"DropChance":1,"str":"<span class=\"KeywordPopups\" data-hover=\"https://cdn.poe2db.tw/cache2/us/Poe_Data_KeywordPopups_hover/75ac12b0388c69d446ae94b1f9bce22f1d8b95746b53e0861a86c820b1937f6c\">Break</span> <span class='mod-value'>(31<span class=\"ndash\">—</span>39)</span>% increased <span class=\"KeywordPopups\" data-hover=\"https://cdn.poe2db.tw/cache2/us/Poe_Data_KeywordPopups_hover/81d6844361b8e7be38e7b73b8e41f88d0ebd955fa1e02cc88216f6add4c52da3\">Armour</span>","spawn_no":["wand","default","ulaman_mod"],"fossil_no":["unveiled_mod","ulaman_mod"],"type":"Desecrated"}],"corrupted":[]},"mods":{"Intelligence1":{"name":"of the Pupil","required_level":1,"generation_type":"suffix","domain":"item","groups":["Intelligence"],"spawn_weights":[{"tag":"ring"},{"tag":"amulet"},{"tag":"helmet"},{"tag":"int_armour"},{"tag":"str_int_armour"},{"tag":"dex_int_armour"},{"tag":"str_dex_int_armour"},{"tag":"dagger"},{"tag":"warstaff"},{"tag":"flail"},{"tag":"wand"},{"tag":"staff"},{"tag":"sceptre"},{"tag":"trap"},{"tag":"talisman"},{"tag":"default"}],"stats":[{"id":"additional_intelligence"}]},"HandWrapsIntelligence1":{"name":"of the Pupil","required_level":1,"generation_type":"suffix","domain":"item","groups":["CooldownRecovery"],"spawn_weights":[{"tag":"default"}],"stats":[{"id":"base_cooldown_speed_+%"}]},"IncreasedMana1":{"name":"Beryl","required_level":1,"generation_type":"prefix","domain":"item","groups":["IncreasedMana"],"spawn_weights":[{"tag":"ring"},{"tag":"amulet"},{"tag":"belt"},{"tag":"helmet"},{"tag":"gloves"},{"tag":"boots"},{"tag":"focus"},{"tag":"sceptre"},{"tag":"wand"},{"tag":"trap"},{"tag":"default"}],"stats":[{"id":"base_maximum_mana"}]},"HandWrapsIncreasedMana1":{"name":"Beryl","required_level":1,"generation_type":"prefix","domain":"item","groups":["AttackDamage"],"spawn_weights":[{"tag":"default"}],"stats":[{"id":"hand_wraps_attack_damage_+%_final_on_low_mana"}]},"IncreasedManaTwoHandWeapon1":{"name":"Beryl","required_level":1,"generation_type":"prefix","domain":"item","groups":["IncreasedMana"],"spawn_weights":[{"tag":"staff"},{"tag":"default"}],"stats":[{"id":"base_maximum_mana"}]},"AbyssModWandAmanamuPrefixHybridSpellAndMinionDamage":{"name":"Amanamu's","required_level":65,"generation_type":"prefix","domain":"desecrated","groups":["MinionDamage","WeaponCasterDamagePrefix"],"spawn_weights":[{"tag":"wand"},{"tag":"default"},{"tag":"amanamu_mod"}],"stats":[{"id":"minion_damage_+%"},{"id":"spell_damage_+%"}]},"AbyssModWandAmanamuPrefixIncreasedElementalDamage":{"name":"Amanamu's","required_level":65,"generation_type":"prefix","domain":"desecrated","groups":["WeaponDamageTypePrefix"],"spawn_weights":[{"tag":"wand"},{"tag":"default"},{"tag":"amanamu_mod"}],"stats":[{"id":"elemental_damage_+%"}]},"AbyssModWandAmanamuPrefixSpellDamageWithSpellsThatCostLife":{"name":"Amanamu's","required_level":65,"generation_type":"prefix","domain":"desecrated","groups":["WeaponCasterDamagePrefix"],"spawn_weights":[{"tag":"wand"},{"tag":"default"},{"tag":"amanamu_mod"}],"stats":[{"id":"spell_damage_+%_with_spells_that_cost_life"}]},"AbyssMod1HMaceAmanamuPrefixDamageAgainstFullyArmourBrokenEnemies":{"name":"Amanamu's","required_level":65,"generation_type":"prefix","domain":"desecrated","groups":["DamagevsArmourBrokenEnemies"],"spawn_weights":[{"tag":"two_hand_weapon"},{"tag":"mace"},{"tag":"default"},{"tag":"ulaman_mod"}],"stats":[{"id":"damage_+%_against_enemies_with_fully_broken_armour"}]},"AbyssMod2HMaceAmanamuPrefixDamageAgainstFullyArmourBrokenEnemies":{"name":"Amanamu's","required_level":65,"generation_type":"prefix","domain":"desecrated","groups":["DamagevsArmourBrokenEnemies"],"spawn_weights":[{"tag":"one_hand_weapon"},{"tag":"mace"},{"tag":"default"},{"tag":"ulaman_mod"}],"stats":[{"id":"damage_+%_against_enemies_with_fully_broken_armour"}]},"AbyssModWandUlamanSuffixArmourBreakAmount":{"name":"of Ulaman","required_level":65,"generation_type":"suffix","domain":"desecrated","groups":["ArmourBreak"],"spawn_weights":[{"tag":"wand"},{"tag":"default"},{"tag":"ulaman_mod"}],"stats":[{"id":"armour_break_amount_+%"}]},"AbyssModWandUlamanSuffixBreakArmourSpellCrits":{"name":"of Ulaman","required_level":65,"generation_type":"suffix","domain":"desecrated","groups":["ArmourBreak"],"spawn_weights":[{"tag":"wand"},{"tag":"default"},{"tag":"ulaman_mod"}],"stats":[{"id":"armour_break_equal_to_%_physical_damage_dealt_on_critical_strike_with_spells"}]},"AbyssModWandUlamanSuffixHinderedEnemiesTakeIncreasedPhysical":{"name":"of Ulaman","required_level":65,"generation_type":"suffix","domain":"desecrated","groups":["HinderedEnemyTakeIncreasedDamage"],"spawn_weights":[{"tag":"wand"},{"tag":"default"},{"tag":"ulaman_mod"}],"stats":[{"id":"hinder_enemy_physical_damage_taken_+%"}]},"AbyssMod1HMaceUlamanSuffixTotemPlacementSpeed":{"name":"of Ulaman","required_level":65,"generation_type":"suffix","domain":"desecrated","groups":["SummonTotemCastSpeed"],"spawn_weights":[{"tag":"two_hand_weapon"},{"tag":"mace"},{"tag":"default"},{"tag":"ulaman_mod"}],"stats":[{"id":"summon_totem_cast_speed_+%"}]},"AbyssMod2HMaceUlamanSuffixTotemPlacementSpeed":{"name":"of Ulaman","required_level":65,"generation_type":"suffix","domain":"desecrated","groups":["SummonTotemCastSpeed"],"spawn_weights":[{"tag":"one_hand_weapon"},{"tag":"mace"},{"tag":"talisman"},{"tag":"default"},{"tag":"ulaman_mod"}],"stats":[{"id":"summon_totem_cast_speed_+%"}]}},"truth":{"normal":[{"id":"Intelligence1","name":"of the Pupil","lvl":1,"side":"S","w":1000,"fams":["Intelligence"],"text":"+(5—8) to Intelligence"},{"id":"IncreasedMana1","name":"Beryl","lvl":1,"side":"P","w":1000,"fams":["IncreasedMana"],"text":"+(10—14) to maximum Mana"}],"essence":[{"essence":"Lesser Essence of Sorcery","slug":"Lesser_Essence_of_Sorcery","id":"SpellDamageOnWeapon2","lvl":8,"side":"P","fams":["WeaponCasterDamagePrefix"],"text":"(35—44)% increased Spell Damage","req":6,"removes":false,"alloy":false},{"essence":"Perfect Essence of Sorcery","slug":"Perfect_Essence_of_Sorcery","id":"EssenceSpellSkillLevel1H1","lvl":72,"side":"S","fams":["IncreaseSocketedGemLevel"],"text":"+3 to Level of all Spell Skills","req":57,"removes":true,"alloy":false}],"desecrated":[{"id":"AbyssModWandAmanamuPrefixHybridSpellAndMinionDamage","name":"Amanamu's","lvl":65,"side":"P","w":1,"fams":["MinionDamage","WeaponCasterDamagePrefix"],"text":"(55—64)% increased Spell DamageMinions deal (55—64)% increased Damage","lord":"amanamu"},{"id":"AbyssModWandAmanamuPrefixSpellDamageWithSpellsThatCostLife","name":"Amanamu's","lvl":65,"side":"P","w":1,"fams":["WeaponCasterDamagePrefix"],"text":"(74—89)% increased Spell Damage with Spells that cost Life","lord":"amanamu"},{"id":"AbyssModWandUlamanSuffixArmourBreakAmount","name":"of Ulaman","lvl":65,"side":"S","w":1,"fams":["ArmourBreak"],"text":"Break (31—39)% increased Armour","lord":"ulaman"}]}}''')
PAGE = '<html><script>var x = 1; new ModsView(' + json.dumps(FIXTURE['page'], ensure_ascii=False) + ');</script></html>'


def pair(gid, up, down):
    """Описание «увеличение / уменьшение» (или «больше / меньше») одного числа — как в stat_descriptions.csd."""
    return 'description\n\t1 %s\n\t2\n\t\t1|# "%s"\n\t\t#|-1 "%s" negate 1\n' % (gid, up, down)


# Описания свойств игры 1.0 в виде самого файла игры (dat/stat_descriptions.csd) — только строки этих проверок
DESCS = pd.item_tools().parse_descriptions(
    pair('minion_damage_+%', '[Minion|Minions] deal {0}% increased Damage', '[Minion|Minions] deal {0}% reduced Damage')
    + pair('spell_damage_+%', '{0}% increased [Spell] Damage', '{0}% reduced [Spell] Damage')
    + pair('wand_mod_all_spell_damage_+%_final', '{0}% more [Spell] Damage', '{0}% less [Spell] Damage')
    + pair('spell_damage_+%_with_spells_that_cost_life', '{0}% increased [Spell] Damage with [Spell|Spells] that cost Life',
           '{0}% reduced [Spell] Damage with [Spell|Spells] that cost Life')
    + pair('abyss_mod_spell_damage_+%_final_with_spells_that_cost_life', '{0}% more [Spell] Damage with [Spell|Spells] that cost Life',
           '{0}% less [Spell] Damage with [Spell|Spells] that cost Life')
    + pair('parry_skill_effect_duration_+%', '{0}% increased [ParriedDebuff|Parried Debuff] Duration',
           '{0}% reduced [ParriedDebuff|Parried Debuff] Duration')
    + pair('parried_magnitude_+%', '{0}% increased [ParriedDebuff|Parried Debuff] Magnitude',
           '{0}% reduced [ParriedDebuff|Parried Debuff] Magnitude')
    + 'description\n\t1 additional_intelligence\n\t1\n\t\t# "{0:+d} to [Intelligence|Intelligence]"\n'
    + 'description\n\t1 grenade_uses\n\t2\n\t\t1 "{0:+d} Cooldown Use"\n\t\t2|# "{0:+d} Cooldown Uses"\n'
    + 'description\n\t1 odd_number\n\t1\n\t\t# "{0} odd" nobody_knows_it 1\n'
    + 'description\n\t2 fire_min fire_max\n\t1\n\t\t# # "Adds {0} to {1} [Fire] Damage"\n'
    + 'description\n\t1 only_over_ten\n\t1\n\t\t10|# "{0} over ten"\n')


def wand_1_0(groups, weight, *stats):
    """Очернённый префикс Аманаму жезла — как в mods.json: weight 0 — прежнее свойство, игра его больше не даёт."""
    return {'name': "Amanamu's", 'required_level': 65, 'generation_type': 'prefix', 'domain': 'desecrated', 'groups': groups,
            'spawn_weights': [{'tag': 'wand', 'weight': weight}, {'tag': 'default', 'weight': 0},
                              {'tag': 'amanamu_mod', 'weight': weight}],
            'stats': [{'id': i, 'min': lo, 'max': hi} for i, lo, hi in stats]}


BOTH = ['MinionDamage', 'WeaponCasterDamagePrefix']
WAND_1_0 = {                               # прежние свойства жезла и новые — числа игры 1.0
    'AbyssModWandAmanamuPrefixHybridSpellAndMinionDamage': wand_1_0(
        BOTH, 0, ('minion_damage_+%', 55, 64), ('spell_damage_+%', 55, 64)),
    'AbyssModWandAmanamuPrefixHybridMoreSpellAndIncreasedMinionDamage': wand_1_0(
        BOTH, 1, ('minion_damage_+%', 55, 64), ('wand_mod_all_spell_damage_+%_final', 33, 37)),
    'AbyssModWandAmanamuPrefixSpellDamageWithSpellsThatCostLife': wand_1_0(
        BOTH[1:], 0, ('spell_damage_+%_with_spells_that_cost_life', 74, 89)),
    'AbyssModWandAmanamuPrefixMoreSpellDamageWithSpellsThatCostLife': wand_1_0(
        BOTH[1:], 1, ('abyss_mod_spell_damage_+%_final_with_spells_that_cost_life', 43, 49))}


class DigestTest(unittest.TestCase):
    def test_rows_as_in_the_digest_of_19_11(self):
        """Строки выжимки — как 19.11: обычные, сущности (и совершенные — в том же списке), очернённые с владыкой; id
        игры — по mods.json: имя, уровень, сторона, метки выпадения, группы, слова свойств."""
        rec, info = pd.digest('Wands', PAGE, FIXTURE['mods'])
        self.assertEqual((rec['slug'], rec['url'], rec['class'], rec['attr']),
                         ('Wands', 'https://poe2db.tw/us/Wands', 'Wand', None))
        truth = FIXTURE['truth']
        self.assertEqual(rec['normal'], truth['normal'])
        self.assertEqual(rec['essence'], truth['essence'])
        self.assertEqual(rec['desecrated'], truth['desecrated'])
        self.assertEqual((info['ids'], info['lost']), (5, []))

    def test_without_game_data_no_ids(self):
        rec, info = pd.digest('Wands', PAGE, None)
        self.assertEqual([r['id'] for r in rec['normal']], [None, None])
        self.assertEqual(rec['essence'][0]['id'], 'SpellDamageOnWeapon2')          # у сущности id — на странице
        self.assertEqual(len(info['lost']), 5)

    def test_the_line_takes_the_property_that_drops(self):
        """Игра 1.0 оставила в таблице прежнее свойство без выпадения рядом с новым: имя, уровень, сторона, метки и
        группа те же, веса у прежнего 0 («увеличение урона от чар» жезла — «больше урона от чар», 12.12.2026). Строка
        берёт то, что выпадает; по словам текста выиграло бы прежнее — и строка получила бы id и числа свойства, которого
        в игре нет. Правило одно у обычных и очернённых строк (до 22.12.2026 у очернённых его не было)."""
        spawn = lambda w: [{'tag': 'wand', 'weight': w}, {'tag': 'default', 'weight': 0}]  # noqa: E731
        same = {'domain': 'item', 'generation_type': 'prefix', 'name': 'Glyphic', 'required_level': 70,
                'groups': ['WeaponCasterDamagePrefix']}
        mods = {'SpellDamageOnWeapon7': dict(same, stats=[{'id': 'spell_damage_+%'}], spawn_weights=spawn(0)),
                'MoreSpellDamageOnWeapon7': dict(same, stats=[{'id': 'wand_mod_all_spell_damage_+%_final'}],
                                                 spawn_weights=spawn(1))}
        args = (pd.mod_index(mods), mods, 'Glyphic', 70, 'P', ['WeaponCasterDamagePrefix'], ['wand', 'default'],
                '(47—51)% more Spell Damage')
        self.assertEqual(pd.find_id(*args), ('MoreSpellDamageOnWeapon7', 1))
        # веса нет ни у одного кандидата — правило никого не убирает: остаются слова, и по ним побеждает прежнее
        mods['MoreSpellDamageOnWeapon7']['spawn_weights'] = spawn(0)
        self.assertEqual(pd.find_id(*args), ('SpellDamageOnWeapon7', 1))

    def test_desecrated_rows_take_the_new_properties(self):
        """Очернённые строки жезла 1.0: «на N% больше» — с id нового свойства, а не прежнего «увеличения» с теми же именем,
        уровнем, стороной, метками и группами (так ошиблась выжимка 13.12.2026). Хватает и веса, и текста игры: без
        описаний решает вес, а где в таблице весов нет — текст."""
        def row(fams, text):
            return {'Name': "Amanamu's", 'Level': '65', 'ModGenerationTypeID': '1', 'ModFamilyList': fams, 'DropChance': 1,
                    'str': text, 'spawn_no': ['wand', 'default', 'amanamu_mod'], 'fossil_no': ['unveiled_mod', 'amanamu_mod']}
        page = '<script>new ModsView(%s);</script>' % json.dumps({'baseitem': {'href': 'Wands', 'cn': 'Wand'}, 'desecrated': [
            row(['MinionDamage', 'WeaponCasterDamagePrefix'], '(33<b>—</b>37)% more Spell Damage<br>Minions deal (55—64)% increased Damage'),
            row(['WeaponCasterDamagePrefix'], '(43—49)% more <span>Spell</span> Damage with Spells that cost Life')]})
        want = ['AbyssModWandAmanamuPrefixHybridMoreSpellAndIncreasedMinionDamage',
                'AbyssModWandAmanamuPrefixMoreSpellDamageWithSpellsThatCostLife']
        bare = json.loads(json.dumps(WAND_1_0))
        for m in bare.values():
            for s in m['spawn_weights']:
                s.pop('weight')
        for mods, descs in ((WAND_1_0, DESCS), (WAND_1_0, None), (bare, DESCS)):
            rec, info = pd.digest('Wands', page, mods, descs)
            self.assertEqual(([r['id'] for r in rec['desecrated']], info['lost']), (want, []))
            self.assertEqual([r['lord'] for r in rec['desecrated']], ['amanamu', 'amanamu'])

    def test_the_text_of_the_game_decides_between_neighbours(self):
        """Два свойства щита с одним именем, уровнем, стороной, метками и группой, и оба выпадают: «длительность ослабления»
        и «сила ослабления». По словам id обе строки уходили одному; решает строка игры."""
        spawn = ['str_shield', 'str_int_shield', 'shield', 'default', 'ulaman_mod']
        same = {'domain': 'desecrated', 'generation_type': 'suffix', 'name': 'of Ulaman', 'required_level': 65,
                'groups': ['ParriedDebuff'], 'spawn_weights': [{'tag': t, 'weight': w} for t, w in zip(spawn, (0, 0, 1, 0, 1))]}
        mods = {'ParryDuration': dict(same, stats=[{'id': 'parry_skill_effect_duration_+%', 'min': 25, 'max': 35}]),
                'ParryMagnitude': dict(same, stats=[{'id': 'parried_magnitude_+%', 'min': 20, 'max': 30}])}
        game = pd.GameText(mods, DESCS)
        find = lambda text, game: pd.find_id(pd.mod_index(mods), mods, 'of Ulaman', 65, 'S', ['ParriedDebuff'], spawn, text, game)[0]  # noqa: E731
        duration, magnitude = '(25—35)% increased Parried Debuff Duration', '(20—30)% increased Parried Debuff Magnitude'
        self.assertEqual([find(duration, game), find(magnitude, game)], ['ParryDuration', 'ParryMagnitude'])
        self.assertEqual([find(duration, None), find(magnitude, None)], ['ParryMagnitude', 'ParryMagnitude'])     # как было
        # текст ничей (страница отстала от игры) — сверка никого не убирает, решают прежние признаки
        self.assertEqual(find('(1—2)% increased Parried Debuff Duration', game), 'ParryMagnitude')

    def test_page_without_the_model(self):
        with self.assertRaises(ValueError):
            pd.digest('Wands', '<html>no data</html>', None)

    def test_armour_kind_from_the_page_name(self):
        self.assertEqual([pd.attr_of(s) for s in ('Body_Armours_str_int', 'Boots_int', 'Wands', 'Helmets_str_dex')],
                         ['StrInt', 'Int', None, 'StrDex'])

    def test_classes_from_the_newest_digest(self):
        """Какие страницы качать: выжимка папки версии, а нет её (день выхода) — самой новой выжимки источников."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for ver, names in (('0.5.5.9', ['Old']), ('0.5.5.10', ['Wands', 'Staves']), ('1.0.0.1', [])):
                (base / ver / 'poe2db').mkdir(parents=True)
                for n in names:
                    (base / ver / 'poe2db' / ('%s.json' % n)).write_text('{}', encoding='utf-8')
            self.assertEqual(pd.known_classes(base / '1.0.0.1', base), ['Staves', 'Wands'])
            self.assertEqual(pd.known_classes(base / '0.5.5.9', base), ['Old'])

    def test_compare_names_row_and_field(self):
        rec, _ = pd.digest('Wands', PAGE, FIXTURE['mods'])
        theirs = json.loads(json.dumps(rec))
        theirs['normal'][1]['w'] = 1
        self.assertEqual(pd.compare(rec, theirs, 'Wands'), ['Wands: normal[1] «Beryl» w — было 1, стало 1000'])

    def test_nothing_is_downloaded_without_yes(self):
        """Без --yes — только что и откуда; с --yes — по странице, размер каждой и сумма."""
        got, said = [], []
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(pd.fetch(['Wands', 'Staves'], tmp, False, say=said.append, get=got.append), 0)
            self.assertEqual((got, list(Path(tmp).iterdir())), ([], []))
            self.assertIn('https://poe2db.tw/us/Wands', '\n'.join(said))
            total = pd.fetch(['Wands', 'Staves'], tmp, True, pause=0, say=said.append, get=lambda url: url.encode())
            self.assertEqual(total, len(b'https://poe2db.tw/us/Wands') + len(b'https://poe2db.tw/us/Staves'))
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ['Staves.html', 'Wands.html'])

    def test_command_writes_the_digest_and_source(self):
        """Команда: страницы из папки, id — по mods.json папки источников; выжимка и SOURCE.txt (страница, выжимка,
        SHA-256, счёт строк); сверка с той же выжимкой — расхождений нет."""
        with tempfile.TemporaryDirectory() as tmp:
            pages, src = Path(tmp) / 'pages', Path(tmp) / 'src'
            pages.mkdir()
            src.mkdir()
            (pages / 'Wands.html').write_text(PAGE, encoding='utf-8')
            (src / 'mods.json').write_text(json.dumps(FIXTURE['mods']), encoding='utf-8')
            self.assertEqual(pd.main(['--pages', str(pages), '--sources', str(src), '--classes', 'Wands',
                                      '--note', 'проба']), 0)
            out = src / 'poe2db'
            body = (out / 'Wands.json').read_bytes()
            self.assertEqual(json.loads(body)['desecrated'], FIXTURE['truth']['desecrated'])
            self.assertFalse(body.endswith(b'\n'))
            text = (out / 'SOURCE.txt').read_text(encoding='utf-8')
            self.assertIn(hashlib.sha256(body).hexdigest(), text)
            self.assertIn('обычных 2, сущностей 2, очернённых 3', text)
            self.assertIn('проба', text)
            self.assertIn('CC BY-NC-SA 3.0', text)
            self.assertEqual(pd.main(['--pages', str(pages), '--sources', str(src), '--classes', 'Wands', '--out',
                                      str(Path(tmp) / 'again'), '--compare', str(out)]), 0)

    def test_command_takes_foreign_lines_from_the_game_table(self):
        """Команда с --estimate: чужие строки — по таблице игры папки источников (mods.json и base_items.json): строка,
        что на классе не выпадает, убрана, а если у неё оценка poe2db — это сказано отдельно; нет base_items.json — чужие
        не определены, не убрано ничего, и это написано в SOURCE.txt."""
        mods = json.loads(json.dumps(FIXTURE['mods']))
        for m in mods.values():
            for s in m.get('spawn_weights') or ():
                s['weight'] = 0 if s['tag'] == 'default' else 1
        next(s for s in mods['IncreasedMana1']['spawn_weights'] if s['tag'] == 'wand')['weight'] = 0
        wand = {'Metadata/Items/Weapons/OneHandWeapons/Wands/Wand1': {
            'name': 'Withered Wand', 'item_class': 'Wand', 'domain': 'item', 'tags': ['wand', 'onehand', 'default']}}
        with tempfile.TemporaryDirectory() as tmp:
            pages, src, prior = Path(tmp) / 'pages', Path(tmp) / 'src', Path(tmp) / 'prior'
            for d in (pages, src, prior):
                d.mkdir()
            (pages / 'Wands.html').write_text(PAGE, encoding='utf-8')
            (src / 'mods.json').write_text(json.dumps(mods), encoding='utf-8')
            args = ['--pages', str(pages), '--sources', str(src), '--classes', 'Wands', '--estimate', str(prior)]
            self.assertEqual(pd.main(args), 0)
            self.assertEqual([r['id'] for r in json.loads((src / 'poe2db' / 'Wands.json').read_text(encoding='utf-8'))['normal']],
                             ['Intelligence1', 'IncreasedMana1'])
            self.assertIn('Таблиц игры (mods.json и base_items.json) в папке нет: чужие строки не определены и не убраны.',
                          (src / 'poe2db' / 'SOURCE.txt').read_text(encoding='utf-8'))
            (src / 'base_items.json').write_text(json.dumps(wand), encoding='utf-8')
            self.assertEqual(pd.main(args), 0)
            self.assertEqual([r['id'] for r in json.loads((src / 'poe2db' / 'Wands.json').read_text(encoding='utf-8'))['normal']],
                             ['Intelligence1'])
            text = (src / 'poe2db' / 'SOURCE.txt').read_text(encoding='utf-8')
            self.assertIn('Чужие строки — по таблице игры этой папки (mods.json, base_items.json)', text)
            self.assertIn('строк чужих классов (по таблице игры на классе не выпадают) убрано 1 (из них с оценкой poe2db 1 — '
                          'сверить выжимку с таблицей игры)', text)


class EstimateTest(unittest.TestCase):
    """Вес свойствам, которым poe2db своей оценки ещё не дал (на странице у них флаг таблицы игры 1): 11.12.2026 так
    стояли все свойства, новые в игре 1.0, и шанс поймать «+1 к уровню умений приспешников» на скипетре выходил
    «меньше 0,1%» при прежних 2,6%."""

    def row(self, mid, lvl, side, w, text, fams=()):
        return {'id': mid, 'name': mid, 'lvl': lvl, 'side': side, 'w': w, 'fams': list(fams), 'text': text}

    def pages(self):
        r = self.row
        old = {'Sceptres': {'normal': [
            r('MinionLevel1', 2, 'S', 750, '+1 to Level of all Minion Skills', ['GemLevel']),
            r('MinionLevel2', 25, 'S', 500, '+2 to Level of all Minion Skills', ['GemLevel']),
            r('SpellDmg1', 1, 'P', 1000, '(25—34)% increased Spell Damage', ['Caster']),
            r('SpellDmg2', 8, 'P', 600, '(35—44)% increased Spell Damage', ['Caster']),
            r('Quirk1', 15, 'S', 1, '(51—60)% increased Flammability Magnitude', ['Ignite']),
            r('Recharge4', 48, 'S', 1, '(16—19)% increased Energy Shield Recharge Rate', ['Recharge'])]}}
        new = {'Sceptres': {'normal': [
            r('MinionLevelPrefix1', 2, 'P', 1, '+1 to Level of all Minion Skills', ['GemLevel']),
            r('MinionLevelPrefix2', 25, 'P', 1, '+2 to Level of all Minion Skills', ['GemLevel']),
            r('MinionLevelPrefix3', 55, 'P', 1, '+3 to Level of all Minion Skills', ['GemLevel']),
            r('MoreSpell1', 1, 'P', 1, '(20—23)% more Spell Damage', ['Caster']),
            r('MoreSpell2', 8, 'P', 1, '(24—26)% more Spell Damage', ['Caster']),
            r('Wither1', 50, 'S', 1, '(19—29)% increased Withered Magnitude', ['Wither']),
            r('Life1', 1, 'P', 1000, '+(10—19) to maximum Life', ['Life']),
            r('Life2', 6, 'P', 800, '+(20—29) to maximum Life', ['Life']),
            r('Res1', 1, 'S', 900, '+(6—10)% to Fire Resistance', ['Res']),
            r('Quirk1', 15, 'S', 1, '(51—60)% increased Flammability Magnitude', ['Ignite']),
            r('Recharge4', 48, 'S', 1, '(16—19)% increased Energy Shield Recharge Rate', ['Recharge']),
            r('Elsewhere1', 5, 'S', 1, '(5—9)% increased Cast Speed', ['Cast']),
            r('Stray1', 10, 'S', 300, '(10—15)% increased Stun Buildup', ['Stun'])]},
            'Wands': {'normal': [r('Elsewhere1', 5, 'S', 700, '(5—9)% increased Cast Speed', ['Cast'])]}}
        return new, old

    def test_same_text_family_and_typical(self):
        """Чужие строки — по таблице игры (own): Quirk1 и Stray1 на классе не выпадают — убраны, хоть оценки poe2db на
        другой странице у них нет (а у Stray1 — своя оценка: такая строка посчитана отдельно, foreignRated); Elsewhere1
        выпадает — своя, хоть на странице жезлов у неё есть оценка poe2db (прежнее правило убирало её — так ушёл шанс
        критического удара перчаток, 16.12.2026). Своя строка с флагом оценивается, даже если флаг стоял и в прежней
        выжимке (Recharge4: свойство новое для класса)."""
        new, old = self.pages()
        own = {'Sceptres': {x['id'] for x in new['Sceptres']['normal']} - {'Quirk1', 'Stray1'}, 'Wands': {'Elsewhere1'}}
        rep = pd.estimate(new, old, own)
        got = {x['id']: (x['w'], x.get('est')) for x in new['Sceptres']['normal']}
        # тот же текст: вес прежнего свойства того же уровня; ступени сверх прежних — вес последней
        self.assertEqual((got['MinionLevelPrefix1'], got['MinionLevelPrefix2'], got['MinionLevelPrefix3']),
                         ((750, 'same'), (500, 'same'), (500, 'same')))
        # другой текст, та же группа: веса прежних свойств группы по ступеням
        self.assertEqual((got['MoreSpell1'], got['MoreSpell2']), ((1000, 'family'), (600, 'family')))
        # ни текста, ни группы: типичный вес первой ступени суффиксов страницы
        self.assertEqual((got['Wither1'], got['Elsewhere1'], got['Recharge4']),
                         ((900, 'typical'), (900, 'typical'), (900, 'typical')))
        # настоящие оценки не тронуты
        self.assertEqual((got['Life1'], got['Life2'], got['Res1']), ((1000, None), (800, None), (900, None)))
        self.assertNotIn('Quirk1', got)
        self.assertNotIn('Stray1', got)
        self.assertEqual(rep, {'Sceptres': {'same': 3, 'family': 2, 'typical': 3, 'foreign': 2, 'foreignRated': 1}})
        self.assertEqual([x['id'] for x in new['Wands']['normal']], ['Elsewhere1'])

    def test_without_the_game_table_nothing_is_foreign(self):
        """Таблицы игры нет (own не дан, о странице молчит): чужих не определить — не убирается ничего; флаг, что стоял и в
        прежней выжимке, не оценивается (скорее строка другого класса), остальные флаги — оцениваются."""
        for own in (None, {'Wands': {'Elsewhere1'}}, {'Sceptres': None}):
            new, old = self.pages()
            rep = pd.estimate(new, old, own)
            got = {x['id']: (x['w'], x.get('est')) for x in new['Sceptres']['normal']}
            self.assertEqual(len(got), 13)
            self.assertEqual((got['Quirk1'], got['Recharge4'], got['Stray1']), ((1, None), (1, None), (300, None)))
            self.assertEqual((got['Wither1'], got['Elsewhere1']), ((900, 'typical'), (900, 'typical')))
            self.assertEqual(rep, {'Sceptres': {'same': 3, 'family': 2, 'typical': 2}})

    def test_own_lines_by_the_game_table(self):
        """Что выпадает на классе страницы — по таблице игры: первая метка списка выпадения, что есть у базы; базы — класса
        страницы и её рода (метка рода из attr страницы), выпущенные; свойства — обычные (домен item, не только сущностей)."""
        items = {
            'A': {'item_class': 'Body Armour', 'domain': 'item', 'tags': ['int_armour', 'body_armour', 'armour', 'default']},
            'B': {'item_class': 'Body Armour', 'domain': 'item', 'tags': ['str_armour', 'body_armour', 'armour', 'default']},
            'C': {'item_class': 'Gloves', 'domain': 'item', 'tags': ['int_armour', 'gloves', 'armour', 'default']},
            'D': {'item_class': 'Body Armour', 'domain': 'item', 'release_state': 'unreleased',
                  'tags': ['odd', 'int_armour', 'body_armour', 'default']}}

        def m(on, domain='item', gen='suffix', **kw):
            return dict({'domain': domain, 'generation_type': gen,
                         'spawn_weights': [{'tag': t, 'weight': w} for t, w in on]}, **kw)
        mods = {'Recharge4': m([('int_armour', 1), ('default', 0)]),
                'Recharge1': m([('body_armour', 0), ('int_armour', 1), ('default', 0)]),     # первая метка базы — вес 0
                'Strength1': m([('str_armour', 1), ('default', 0)]),                          # другого рода
                'Gloves1': m([('gloves', 1), ('default', 0)]),                                 # другого класса
                'Odd1': m([('odd', 1), ('default', 0)]),                                       # только у невыпущенной
                'Essence1': m([('int_armour', 1)], is_essence_only=True),
                'Lich1': m([('int_armour', 1)], domain='desecrated'),
                'Implicit1': m([('int_armour', 1)], gen='unique')}
        self.assertEqual(pd.own_ids({'class': 'Body Armour', 'attr': 'Int'}, mods, items), {'Recharge4'})
        self.assertEqual(pd.own_ids({'class': 'Body Armour', 'attr': None}, mods, items), {'Recharge4', 'Strength1'})
        self.assertIsNone(pd.own_ids({'class': 'Quiver', 'attr': None}, mods, items))
        self.assertEqual([pd.kind_tag(a) for a in ('Int', 'StrInt', 'StrDexInt', None)],
                         ['int_armour', 'str_int_armour', 'str_dex_int_armour', None])

    def test_typical_table(self):
        """Типичная ступень (её зовут и выжимка, и сборщик каталога): медиана весов poe2db по ступеням строк стороны; глубже
        известных — самая глубокая известная; стороны без ступеней — None; оценки выжимки (est) и флаги в счёт не идут."""
        r = self.row
        rows = [r('A1', 1, 'S', 1000, 'a #'), r('A2', 10, 'S', 500, 'a #'), r('B1', 1, 'S', 600, 'b #'),
                r('C1', 1, 'S', 5, 'c #'), r('D1', 1, 'S', 1, 'd #'), r('P1', 1, 'P', 700, 'p #')]
        rows[3]['est'] = 'typical'
        typical = pd.typical_table(rows)
        self.assertEqual([typical('S', i) for i in range(3)], [1000, 500, 500])
        self.assertEqual((typical('P', 0), typical('P', 4)), (700, 700))
        self.assertIsNone(pd.typical_table([r('X', 1, 'S', 1, 'x')])('S', 0))

    def test_family_with_several_old_lines_takes_the_median_by_tier(self):
        r = self.row
        old = {'Amulets': {'normal': [
            r('Spell1', 5, 'S', 500, '+1 to Level of all Spell Skills', ['GemLevel']),
            r('Spell2', 41, 'S', 250, '+2 to Level of all Spell Skills', ['GemLevel']),
            r('Minion1', 5, 'S', 300, '+1 to Level of all Minion Skills', ['GemLevel']),
            r('Minion2', 41, 'S', 150, '+2 to Level of all Minion Skills', ['GemLevel']),
            r('Melee1', 5, 'S', 500, '+1 to Level of all Melee Skills', ['GemLevel'])]}}
        new = {'Amulets': {'normal': [r('Trap1', 5, 'S', 1, '+1 to Level of all Trap Skills', ['GemLevel']),
                                      r('Trap2', 41, 'S', 1, '+2 to Level of all Trap Skills', ['GemLevel']),
                                      r('Known', 1, 'S', 1000, '+(6—10)% to Fire Resistance', ['Res'])]}}
        pd.estimate(new, old)
        self.assertEqual([(x['w'], x.get('est')) for x in new['Amulets']['normal'][:2]], [(500, 'family'), (250, 'family')])

    def test_nothing_to_estimate(self):
        r = self.row
        pages = {'Rings': {'normal': [r('Life1', 1, 'P', 1000, '+(10—19) to maximum Life', ['Life'])]}}
        self.assertEqual(pd.estimate(pages, {}), {})
        self.assertEqual(pd.line_shape('(20—23)% more Spell Damage'), '#% more Spell Damage')
        self.assertEqual(pd.line_shape('Flasks gain (0.3—0.35) charges per Second'), 'Flasks gain # charges per Second')


def class_page(slug, cls, rows):
    """Страница класса poe2db из строк (имя, уровень, сторона, вес, группа, текст): поля скрипта ModsView — как у FIXTURE."""
    shown = [{'Name': name, 'Level': str(lvl), 'ModGenerationTypeID': '1' if sd == 'P' else '2', 'ModFamilyList': [fam],
              'DropChance': str(w), 'str': text, 'spawn_no': ['default'], 'fossil_no': []} for name, lvl, sd, w, fam, text in rows]
    return '<html><script>new ModsView(%s);</script></html>' % json.dumps(dict(
        FIXTURE['page'], baseitem={'href': slug, 'cn': cls, 'attr': []}, normal=shown, essence=[], perfect_essence=[],
        desecrated=[]), ensure_ascii=False)


class TuneTest(unittest.TestCase):
    """Частота, которую сменила GGG, а poe2db ещё не показывает (tune, CHANGES; игра 1.0.1: «скорость сотворения чар» колец и
    амулетов ×1,25, урон стихий и хаоса колец ×1,5, регенерация здоровья ×0,8): вес — прежний, умноженный, с пометкой ggg.
    Считается всегда от веса до поправки: ни повтор, ни прежняя выжимка второй раз его не умножают."""
    GAME = '1.0.1.2.2-early'
    CAST = ('of Talent', 1, 'S', 1, 'IncreasedCastSpeed', '(6—8)% increased Cast Speed')
    FIRE = ('Searing', 8, 'P', 500, 'FireDamagePercentage', '(12—14)% increased Fire Damage')
    COLD = ('Bitter', 8, 'P', 500, 'ColdDamagePercentage', '(12—14)% increased Cold Damage')
    REGEN = ('of the Newt', 1, 'S', 1000, 'LifeRegeneration', '(1—2) Life Regeneration per second')
    STR = ('of the Brute', 1, 'S', 1000, 'Strength', '+(5—8) to Strength')

    @staticmethod
    def rows(*rows, **more):
        return {'normal': [dict({'id': n, 'name': n, 'lvl': lvl, 'side': sd, 'w': w, 'fams': [fam], 'text': text}, **more)
                           for n, lvl, sd, w, fam, text in rows]}

    def pages(self):
        """Выжимка до поправки: у «скорости сотворения чар» poe2db веса не дал — стоит оценка «типичная ступень»."""
        pages = {'Rings': self.rows(self.CAST, self.FIRE, self.COLD, self.REGEN, self.STR),
                 'Amulets': self.rows(self.REGEN, self.FIRE), 'Gloves_int': self.rows(self.REGEN)}
        pages['Rings']['normal'][0].update(w=1000, est='typical')
        return pages

    def test_the_former_weight_times_what_ggg_said(self):
        pages, before = self.pages(), self.pages()
        said = pd.tune(pages, self.GAME)
        cast, fire, cold, regen, strength = pages['Rings']['normal']
        self.assertEqual({k: cast[k] for k in ('w', 'est', 'was', 'wasEst')},
                         {'w': 1250, 'est': 'ggg', 'was': 1000, 'wasEst': 'typical'})
        for row, w, was in ((fire, 750, 500), (cold, 750, 500), (regen, 800, 1000), (pages['Amulets']['normal'][0], 800, 1000)):
            self.assertEqual((row['w'], row['est'], row['was'], 'wasEst' in row), (w, 'ggg', was, False), row['name'])
        # остальное как было: другое свойство кольца; урон огнём на амулете и регенерация на перчатках — их GGG не меняла
        self.assertEqual(strength, before['Rings']['normal'][4])
        self.assertEqual((pages['Amulets']['normal'][1], pages['Gloves_int']),
                         (before['Amulets']['normal'][1], before['Gloves_int']))
        self.assertEqual([(x['page'], x['rows'], x['flags'], x['fresh']) for x in said],
                         [('Rings', 1, 0, False), ('Rings', 2, 0, False), ('Rings', 1, 0, False), ('Amulets', 1, 0, False)])
        # повтор считает от прежнего веса: ничего не меняется
        done = json.dumps(pages, ensure_ascii=False)
        self.assertEqual([x['rows'] for x in pd.tune(pages, self.GAME)], [1, 2, 1, 1])
        self.assertEqual(json.dumps(pages, ensure_ascii=False), done)
        # без поправки строка — та же, что до неё
        self.assertEqual([pd.untuned(r) for r in pages['Rings']['normal']], before['Rings']['normal'])

    def test_new_weights_of_poe2db_stay(self):
        """poe2db перечитал игру — хоть одна строка записи показывает другой вес: остаются его числа, у всей записи на этой
        странице; остальные записи поправляются. Прежде веса не было вовсе (was — None) — новый любой."""
        pages = self.pages()
        pages['Rings']['normal'][1]['w'] = 740
        pages['Rings']['normal'][0] = self.rows(self.CAST[:3] + (1250,) + self.CAST[4:])['normal'][0]
        before = json.loads(json.dumps(pages))
        said = pd.tune(pages, self.GAME)
        self.assertEqual(pages['Rings']['normal'][:3], before['Rings']['normal'][:3])
        self.assertEqual([(r['w'], r.get('est')) for r in pages['Rings']['normal'][3:]], [(800, 'ggg'), (1000, None)])
        self.assertEqual([(x['page'], x['rows'], x['fresh']) for x in said],
                         [('Rings', 0, True), ('Rings', 0, True), ('Rings', 1, False), ('Amulets', 1, False)])

    def test_a_digest_of_an_older_game_is_not_about_it(self):
        for game, count in (('0.5.5.10', 0), ('1.0.0.5', 0), ('1.0.1', 4), ('1.0.1.2.2', 4), ('1.0.2-early', 4)):
            pages = self.pages()
            self.assertEqual(len(pd.tune(pages, game)), count, game)
            self.assertEqual(pages == self.pages(), not count, game)

    def test_a_flag_is_not_a_weight(self):
        """Вместо веса флаг 1, и его ничем не оценили: умножать нечего — строка остаётся, отчёт её называет."""
        pages = {'Rings': self.rows(self.CAST)}
        said = pd.tune(pages, self.GAME)
        self.assertEqual(pages, {'Rings': self.rows(self.CAST)})
        self.assertEqual([(x['rows'], x['flags'], x['fresh']) for x in said], [(0, 1, False)])
        self.assertIsNone(pd.tuned_head(said))

    def test_the_former_digest_is_not_multiplied_again(self):
        """Прежняя выжимка уже с поправкой, а новая страница веса не дала: оценка берёт вес до поправки — тот же текст и та же
        группа, — и поправка умножает его один раз."""
        old = self.pages()
        pd.tune(old, self.GAME)
        flag = lambda row, text=None: row[:3] + (1, row[4], text or row[5])          # noqa: E731
        new = {'Rings': self.rows(flag(self.CAST), flag(self.FIRE, '(12—14)% more Fire Damage'), flag(self.REGEN), self.STR)}
        pd.estimate(new, old)
        self.assertEqual([(r['w'], r.get('est')) for r in new['Rings']['normal']],
                         [(1000, 'same'), (500, 'family'), (1000, 'same'), (1000, None)])
        pd.tune(new, self.GAME)
        self.assertEqual([(r['w'], r.get('was'), r.get('wasEst')) for r in new['Rings']['normal']],
                         [(1250, 1000, 'same'), (750, 500, 'family'), (800, 1000, 'same'), (1000, None, None)])

    def test_estimates_of_other_rows_do_not_see_it(self):
        """Типичная ступень страницы и признак «вес дал poe2db» — по весу до поправки: она о своих свойствах, а не об остальных."""
        pages = self.pages()
        rows = pages['Rings']['normal']
        look = lambda: ([pd.rated(r) for r in rows], [pd.typical_table(rows)(sd, i) for sd in 'PS' for i in range(2)])  # noqa: E731
        before = look()
        pd.tune(pages, self.GAME)
        self.assertEqual(look(), before)
        self.assertEqual(before, ([False, True, True, True, True], [500, 500, 1000, 1000]))

    def test_a_ready_digest_and_the_pages_give_the_same(self):
        """Поправить готовую выжимку (--tune) и снять её со страниц заново — один и тот же результат, до байта и вместе с
        SOURCE.txt: суммы файлов, сколько строк поправлено, что сказала GGG. Повтор ничего не меняет."""
        with tempfile.TemporaryDirectory() as tmp:
            pages = Path(tmp) / 'pages'
            pages.mkdir()
            (pages / 'Rings.html').write_text(class_page('Rings', 'Ring', [self.CAST, self.FIRE, self.REGEN, self.STR]), encoding='utf-8')
            (pages / 'Gloves_int.html').write_text(class_page('Gloves_int', 'Gloves', [self.REGEN]), encoding='utf-8')
            files = {}
            for way in ('whole', 'ready'):
                src = Path(tmp) / way / '1.0.1.9'
                src.mkdir(parents=True)
                args = ['--pages', str(pages), '--sources', str(src), '--estimate', str(Path(tmp) / 'prior'),
                        '--classes', 'Gloves_int,Rings']
                if way == 'whole':
                    self.assertEqual(pd.main(args), 0)
                else:
                    with mock.patch.object(pd, 'CHANGES', ()):
                        self.assertEqual(pd.main(args), 0)
                    rows = json.loads((src / 'poe2db' / 'Rings.json').read_text(encoding='utf-8'))['normal']
                    self.assertEqual([(r['w'], r.get('est')) for r in rows], [(1000, 'typical'), (500, None), (1000, None), (1000, None)])
                    self.assertNotIn(pd.TUNED_HEAD, (src / 'poe2db' / 'SOURCE.txt').read_text(encoding='utf-8'))
                    self.assertEqual(pd.main(['--tune', '--sources', str(src)]), 0)
                files[way] = {p.name: p.read_bytes() for p in (src / 'poe2db').iterdir()}
            self.assertEqual(sorted(files['whole']), ['Gloves_int.json', 'Rings.json', 'SOURCE.txt'])
            self.assertEqual(files['ready'], files['whole'])
            rows = json.loads(files['whole']['Rings.json'])['normal']
            self.assertEqual([(r['w'], r.get('est')) for r in rows], [(1250, 'ggg'), (750, 'ggg'), (800, 'ggg'), (1000, None)])
            text = files['whole']['SOURCE.txt'].decode('utf-8')
            self.assertIn(hashlib.sha256(files['whole']['Rings.json']).hexdigest(), text)
            self.assertIn('ЧАСТОТА ПО СЛОВАМ GGG: у 3 строк', text)
            self.assertIn('скорость сотворения чар на кольцах и амулетах — чаще на 25%: ×1.25, группы IncreasedCastSpeed (Rings: 1)', text)
            self.assertEqual([x.split(';')[-1].strip() for x in text.splitlines() if 'частота поправлена' in x],
                             ['частота поправлена по словам GGG у 3'])
            self.assertEqual(pd.main(['--tune', '--sources', str(src)]), 0)
            self.assertEqual({p.name: p.read_bytes() for p in (src / 'poe2db').iterdir()}, files['whole'])

    def test_the_command_says_what_it_needs(self):
        for args in ([], ['--tune'], ['--tune', '--sources', 'x', '--pages', 'y']):
            with mock.patch('sys.stderr'), self.assertRaises(SystemExit) as stop:
                pd.main(args)
            self.assertEqual(stop.exception.code, 2, args)


SOURCES = pd.ROOT / 'catalog' / 'sources'


@unittest.skipUnless((SOURCES / 'current.txt').is_file(), 'нужны catalog/sources')
class TunedSourcesTest(unittest.TestCase):
    def test_the_digest_of_the_installed_game_is_tuned(self):
        """Выжимка версии, на которой стоит программа (ранняя и полная папки): частоту, которую сменила GGG, в ней видно —
        поправка внесена (ещё раз ничего не меняет) или poe2db уже дал свои новые веса. Снята новая выжимка без неё или
        прибавлена запись CHANGES, а --tune не запущена, — здесь и упадёт."""
        name = (SOURCES / 'current.txt').read_text(encoding='utf-8').strip()
        name = Path(name).name
        folders = [SOURCES / n / 'poe2db' for n in {name, name[:-len('-early')] if name.endswith('-early') else name + '-early'}]
        folders = [f for f in folders if f.is_dir()]
        self.assertTrue(folders)
        for folder in folders:
            pages = {p: json.loads((folder / ('%s.json' % p)).read_text(encoding='utf-8')) for c in pd.CHANGES for p in c['pages']}
            before = json.dumps(pages, ensure_ascii=False)
            said = pd.tune(pages, folder.parent.name)
            self.assertEqual(json.dumps(pages, ensure_ascii=False), before, folder)
            self.assertEqual([(x['page'], x['change']['fams']) for x in said if x['flags'] or not (x['rows'] or x['fresh'])], [], folder)
            self.assertEqual(len(said), sum(len(c['pages']) for c in pd.CHANGES
                                            if pd.version_key(folder.parent.name) >= pd.version_key(c['since'])), folder)


class EssenceIdsTest(unittest.TestCase):
    """С 1.0.1 (24.12.2026) страница не пишет у сущностей Code — id свойства игры: его даёт таблица игры."""

    @staticmethod
    def mod(side, lvl, *groups):
        return {'generation_type': side, 'required_level': lvl, 'groups': list(groups)}

    TABLE = {'EssenceTargetItemCategories': [{'Id': 'Rings', 'ItemClasses': ['Ring', 'Amulet']}, {'Id': 'Body', 'ItemClasses': ['Body Armour']}],
             'Essences': [{'BaseItemType': {'Name': 'Lesser Essence of the Infinite', 'Tags': []}, 'Tier': 0},
                          {'BaseItemType': {'Name': 'Essence of the Abyss', 'Tags': []}, 'Tier': 1}],
             'EssenceMods': [{'Essence': 0, 'TargetItemCategory': 0, 'Mod': None, 'OutcomeMods': ['Str2', 'Dex2', 'Int2']},
                             {'Essence': 0, 'TargetItemCategory': 1, 'Mod': 'Str3', 'OutcomeMods': []},
                             {'Essence': 1, 'TargetItemCategory': 0, 'Mod': None, 'OutcomeMods': ['AbyssP', 'AbyssS']}]}

    def rows(self, *rows):
        return [{'essence': e, 'side': sd, 'lvl': lvl, 'fams': fams, 'id': mid} for e, sd, lvl, fams, mid in rows]

    def test_ids_from_the_game_table(self):
        m = self.mod
        mods = {'Str2': m('suffix', 11, 'Strength'), 'Dex2': m('suffix', 11, 'Dexterity'), 'Int2': m('suffix', 11, 'Intelligence'),
                'Str3': m('suffix', 22, 'Strength'), 'AbyssP': m('prefix', 1, 'Abyss'), 'AbyssS': m('suffix', 1, 'Abyss')}
        table = pd.essence_mods(self.TABLE)
        self.assertEqual(table[('Lesser Essence of the Infinite', 'Amulet')], ['Str2', 'Dex2', 'Int2'])
        inf, abyss = 'Lesser Essence of the Infinite', 'Essence of the Abyss'
        rows = self.rows((inf, 'S', 11, ['Dexterity'], None), (inf, 'S', 11, ['Strength'], None), (abyss, 'P', 1, ['Abyss'], None),
                         (abyss, 'S', 1, ['Abyss'], None), (inf, 'S', 11, ['Intelligence'], 'FromThePage'), (inf, 'S', 12, ['Strength'], None))
        self.assertEqual(pd.essence_ids(rows, 'Ring', mods, table), 4)
        # исход — по группе, сторона и уровень — свои; id со страницы не трогается; уровня нет в таблице — id нет
        self.assertEqual([r['id'] for r in rows], ['Dex2', 'Str2', 'AbyssP', 'AbyssS', 'FromThePage', None])
        self.assertEqual(pd.essence_ids(self.rows((inf, 'S', 11, ['Strength'], None)), 'Body Armour', mods, table), 0)

    def test_outcomes_of_one_group_go_in_the_order_of_the_table(self):
        """«Lesser Essence of Enhancement»: шесть исходов одной группы — страница пишет их в порядке таблицы игры."""
        m = self.mod
        mods = {i: m('prefix', 16, 'DefencesPercent') for i in ('Armour2', 'Evasion2', 'Shield2')}
        table = {('Enhancement', 'Body Armour'): ['Armour2', 'Evasion2', 'Shield2']}
        rows = self.rows(*[('Enhancement', 'P', 16, ['DefencesPercent'], None)] * 3)
        self.assertEqual(pd.essence_ids(rows, 'Body Armour', mods, table), 3)
        self.assertEqual([r['id'] for r in rows], ['Armour2', 'Evasion2', 'Shield2'])
        rows = self.rows(*[('Enhancement', 'P', 16, ['DefencesPercent'], None)] * 2)      # строк не столько, сколько исходов
        self.assertEqual((pd.essence_ids(rows, 'Body Armour', mods, table), [r['id'] for r in rows]), (0, [None, None]))

    def test_no_table_no_ids(self):
        self.assertEqual(pd.essence_mods(None), {})
        rows = self.rows(('X', 'P', 1, [], None))
        self.assertEqual((pd.essence_ids(rows, 'Ring', {}, {}), rows[0]['id']), (0, None))


class InOrderTest(unittest.TestCase):
    def test_ranges_go_from_the_smaller_number(self):
        """С 1.0.1 poe2db пишет «уменьшение» от большего к меньшему — выжимка держит прежний порядок, порядок игры."""
        self.assertEqual(pd.in_order('(20—10)% reduced Cast Speed'), '(10—20)% reduced Cast Speed')
        self.assertEqual(pd.in_order('(13—-13)% reduced Skill Effect Duration'), '(-13—13)% reduced Skill Effect Duration')
        for same in ('(10—20)% reduced Cast Speed', '(-300—-200) to Accuracy Rating', 'Adds (3—5) to (8—9) Fire Damage', '+5 to Strength',
                     '(0.3—0.35) charges', ''):
            self.assertEqual(pd.in_order(same), same)

    def test_the_page_line_is_read_in_order(self):
        page = json.loads(json.dumps(FIXTURE['page']))
        turned = '<span class="mod-value">(20<span class="ndash">—</span>10)</span>% reduced Attribute Requirements'
        for part in ('normal', 'essence', 'desecrated'):
            page[part][0]['str'] = turned
        rec, _ = pd.digest('Wands', '<script>new ModsView(' + json.dumps(page, ensure_ascii=False) + ');</script>')
        self.assertEqual([rec[part][0]['text'] for part in ('normal', 'essence', 'desecrated')],
                         ['(10—20)% reduced Attribute Requirements'] * 3)


class GameTextTest(unittest.TestCase):
    """GameText — пишет ли игра о свойстве то же, что строка страницы: те же слова и те же числа."""

    @staticmethod
    def game(*stats, descs=DESCS):
        return pd.GameText({'M': {'stats': [{'id': i, 'min': lo, 'max': hi} for i, lo, hi in stats]}}, descs)

    def test_new_and_retired_property(self):
        """«На (43—49)% больше…» — о новом свойстве; о прежнем игра пишет «(74—89)% увеличение…»."""
        game = pd.GameText(WAND_1_0, DESCS)
        new, old = ('AbyssModWandAmanamuPrefixMoreSpellDamageWithSpellsThatCostLife',
                    'AbyssModWandAmanamuPrefixSpellDamageWithSpellsThatCostLife')
        self.assertEqual([game.says(m, '(43—49)% more Spell Damage with Spells that cost Life') for m in (new, old)], [True, False])
        self.assertEqual([game.said(m) for m in (new, old)], ['(43—49)% more Spell Damage with Spells that cost Life',
                                                              '(74—89)% increased Spell Damage with Spells that cost Life'])
        self.assertFalse(game.says(new, '(43—50)% more Spell Damage with Spells that cost Life'))      # число другое

    def test_words_and_numbers_as_the_page_writes_them(self):
        # строки гибрида страница склеивает без пробела и в своём порядке; у игры порядок свойств другой
        hybrid = self.game(('minion_damage_+%', 55, 64), ('wand_mod_all_spell_damage_+%_final', 33, 37))
        self.assertTrue(hybrid.says('M', '(33—37)% more Spell DamageMinions deal (55—64)% increased Damage'))
        self.assertTrue(hybrid.says('M', 'Minions deal (55—64)% increased Damage(33—37)% more Spell Damage'))
        self.assertFalse(hybrid.says('M', '(33—37)% more Spell Damage'))                  # строки не все
        self.assertFalse(hybrid.says('M', '(55—64)% more Spell DamageMinions deal (33—37)% increased Damage'))
        # знак «+» страница ставит перед скобкой, игра — у каждого числа; одно число — без скобок
        self.assertTrue(self.game(('additional_intelligence', 5, 8)).says('M', '+(5—8) to Intelligence'))
        self.assertTrue(self.game(('additional_intelligence', 5, 5)).says('M', '+5 to Intelligence'))
        # «уменьшение»: числа игры отрицательные, на странице — по величине
        self.assertTrue(self.game(('spell_damage_+%', -30, -20)).says('M', '(20—30)% reduced Spell Damage'))
        self.assertFalse(self.game(('spell_damage_+%', -30, -20)).says('M', '(20—30)% increased Spell Damage'))
        # два числа одного описания; число слова («Use» / «Uses») — любое из написаний того же описания
        self.assertTrue(self.game(('fire_min', 3, 5), ('fire_max', 8, 9)).says('M', 'Adds (3—5) to (8—9) Fire Damage'))
        self.assertTrue(self.game(('grenade_uses', 1, 1)).says('M', '+1 Cooldown Uses'))
        self.assertEqual(self.game(('grenade_uses', 1, 1)).said('M'), '+1 Cooldown Use')

    def test_what_cannot_be_said(self):
        """Нет текста, описаний или знакомого обработчика числа — «сказать нельзя», а не «другое свойство»."""
        spell = ('spell_damage_+%', 1, 2)
        self.assertIsNone(self.game(spell).says('M', ''))
        self.assertIsNone(self.game(spell, descs={}).says('M', '(1—2)% increased Spell Damage'))
        self.assertIsNone(self.game(('odd_number', 1, 2)).says('M', '(1—2) odd'))
        self.assertIn('обработчик числа не знаком', self.game(('odd_number', 1, 2)).said('M'))
        # строки у свойства нет вовсе (игра на вещи её не пишет) — о нём не может быть и строки страницы
        for stat in (('nobody_describes_it', 1, 2), ('only_over_ten', 1, 2)):
            self.assertEqual((self.game(stat).says('M', '(1—2)% increased Spell Damage'), self.game(stat).said('M')), (False, 'строки нет'))

    def test_numbers_of_an_essence(self):
        """Сущности страница пишет одну строку на все её исходы: слова общие, числа — те же."""
        one = self.game(('additional_intelligence', 25, 33))
        line = '+(25—33) to Strength, Dexterity or Intelligence'
        self.assertEqual((one.says('M', line), one.counts('M', line)), (False, True))
        self.assertFalse(one.counts('M', '+(25—34) to Strength, Dexterity or Intelligence'))
        self.assertIsNone(self.game(('odd_number', 1, 2)).counts('M', line))


if __name__ == '__main__':
    unittest.main()
