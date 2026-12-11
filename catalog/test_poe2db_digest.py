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

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import poe2db_digest as pd  # noqa: E402

FIXTURE = json.loads(r'''{"page":{"baseitem":{"href":"Wands","cn":"Wand","attr":[]},"gen":{"1":"Prefix","2":"Suffix"},"normal":[{"Name":"of the Pupil","Level":"1","ModGenerationTypeID":"2","ModFamilyList":["Intelligence"],"DropChance":"1000","str":"<span class='mod-value'>+(5<span class=\"ndash\">—</span>8)</span> to <span class=\"KeywordPopups\" data-hover=\"?s=LZ4ujEwczH8fIdDA7bvjeiRmjWnycuqHPUUGpESPqmLCQ%3D%3D\">Intelligence</span>","spawn_no":["ring","amulet","helmet","int_armour","str_int_armour","dex_int_armour","str_dex_int_armour","dagger","warstaff","flail","wand","staff","sceptre","trap","talisman","default"],"fossil_no":["attribute"]},{"Name":"Beryl","Level":"1","ModGenerationTypeID":"1","ModFamilyList":["IncreasedMana"],"DropChance":"1000","str":"<span class='mod-value'>+(10<span class=\"ndash\">—</span>14)</span> to maximum Mana","spawn_no":["ring","amulet","belt","helmet","gloves","boots","focus","sceptre","wand","trap","default"],"fossil_no":["resource","mana"]}],"essence":[{"Name":"<a class=\"item_currency StackableCurrency\" data-hover=\"?s=LZ4ujEwczH1eI1RJbDusNOYnyCnyc%2BhHPEcF4wUdI6cCZGP9L2Co%2FarLbMKBKX9AjpQEAy6Q6JprpzID3oS73DBBPXlrW4iaQ%3D%3D\" href=\"Lesser_Essence_of_Sorcery\"><img loading=\"lazy\" decoding=\"async\" src=\"https://cdn.poe2db.tw/image/Art/2DItems/Currency/Essence/CasterEssenceLesser.webp\" alt=\"CasterEssenceLesser\" height=\"16\" />Lesser Essence of Sorcery</a>","Level":"8","ModGenerationTypeID":"1","ModFamilyList":["WeaponCasterDamagePrefix"],"DropChance":0,"str":"<span class='mod-value'>(35<span class=\"ndash\">—</span>44)</span>% increased <span class=\"KeywordPopups\" data-hover=\"?s=LZ4ujEwczH8fIdDA7bvjeiRmjWnydG0DfwU\">Spell</span> Damage","spawn_no":["focus","wand","default"],"fossil_no":["caster_damage","damage","caster"],"Code":"SpellDamageOnWeapon2","reqlvl":6,"Removes":false,"IsAlloy":false,"type":"essence"}],"perfect_essence":[{"Name":"<a class=\"item_currency StackableCurrency\" data-hover=\"?s=LZ4ujEwczH1eI1RJbDusNOYnyCnyc%2BhHPEcF4wUdI6cCZGP9L2Co%2FarLbMKBKX9AjpQEAy6X6Jou5zZPkwS%2BXvMAtPHv2kzfpQ%3D\" href=\"Perfect_Essence_of_Sorcery\"><img loading=\"lazy\" decoding=\"async\" src=\"https://cdn.poe2db.tw/image/Art/2DItems/Currency/Essence/CasterEssencePerfect.webp\" alt=\"CasterEssencePerfect\" height=\"16\" />Perfect Essence of Sorcery</a>","Level":"72","ModGenerationTypeID":"2","ModFamilyList":["IncreaseSocketedGemLevel"],"DropChance":0,"str":"<span class='mod-value'>+3</span> to Level of all <span class=\"KeywordPopups\" data-hover=\"?s=LZ4ujEwczH8fIdDA7bvjeiRmjWnydG0DfwU\">Spell</span> Skills","spawn_no":["default"],"fossil_no":["caster","gem"],"Code":"EssenceSpellSkillLevel1H1","reqlvl":57,"Removes":true,"IsAlloy":false,"type":"essence"}],"desecrated":[{"Name":"Amanamu's","Level":"65","ModGenerationTypeID":"1","ModFamilyList":["MinionDamage","WeaponCasterDamagePrefix"],"DropChance":1,"str":"<span class='mod-value'>(55<span class=\"ndash\">—</span>64)</span>% increased <span class=\"KeywordPopups\" data-hover=\"?s=LZ4ujEwczH8fIdDA7bvjeiRmjWnydG0DfwU\">Spell</span> Damage<br><span class=\"KeywordPopups\" data-hover=\"?s=LZ4ujEwczH8fIdDA7bvjeiRmjWnyc%2BtBvkXGA%3D%3D\">Minions</span> deal <span class='mod-value'>(55<span class=\"ndash\">—</span>64)</span>% increased Damage","spawn_no":["wand","default","amanamu_mod"],"fossil_no":["unveiled_mod","amanamu_mod","caster","minion"],"type":"Desecrated"},{"Name":"Amanamu's","Level":"65","ModGenerationTypeID":"1","ModFamilyList":["WeaponCasterDamagePrefix"],"DropChance":1,"str":"<span class='mod-value'>(74<span class=\"ndash\">—</span>89)</span>% increased <span class=\"KeywordPopups\" data-hover=\"?s=LZ4ujEwczH8fIdDA7bvjeiRmjWnydG0DfwU\">Spell</span> Damage with <span class=\"KeywordPopups\" data-hover=\"?s=LZ4ujEwczH8fIdDA7bvjeiRmjWnydG0DfwU\">Spells</span> that cost Life","spawn_no":["wand","default","amanamu_mod"],"fossil_no":["unveiled_mod","amanamu_mod"],"type":"Desecrated"},{"Name":"of Ulaman","Level":"65","ModGenerationTypeID":"2","ModFamilyList":["ArmourBreak"],"DropChance":1,"str":"<span class=\"KeywordPopups\" data-hover=\"https://cdn.poe2db.tw/cache2/us/Poe_Data_KeywordPopups_hover/75ac12b0388c69d446ae94b1f9bce22f1d8b95746b53e0861a86c820b1937f6c\">Break</span> <span class='mod-value'>(31<span class=\"ndash\">—</span>39)</span>% increased <span class=\"KeywordPopups\" data-hover=\"https://cdn.poe2db.tw/cache2/us/Poe_Data_KeywordPopups_hover/81d6844361b8e7be38e7b73b8e41f88d0ebd955fa1e02cc88216f6add4c52da3\">Armour</span>","spawn_no":["wand","default","ulaman_mod"],"fossil_no":["unveiled_mod","ulaman_mod"],"type":"Desecrated"}],"corrupted":[]},"mods":{"Intelligence1":{"name":"of the Pupil","required_level":1,"generation_type":"suffix","domain":"item","groups":["Intelligence"],"spawn_weights":[{"tag":"ring"},{"tag":"amulet"},{"tag":"helmet"},{"tag":"int_armour"},{"tag":"str_int_armour"},{"tag":"dex_int_armour"},{"tag":"str_dex_int_armour"},{"tag":"dagger"},{"tag":"warstaff"},{"tag":"flail"},{"tag":"wand"},{"tag":"staff"},{"tag":"sceptre"},{"tag":"trap"},{"tag":"talisman"},{"tag":"default"}],"stats":[{"id":"additional_intelligence"}]},"HandWrapsIntelligence1":{"name":"of the Pupil","required_level":1,"generation_type":"suffix","domain":"item","groups":["CooldownRecovery"],"spawn_weights":[{"tag":"default"}],"stats":[{"id":"base_cooldown_speed_+%"}]},"IncreasedMana1":{"name":"Beryl","required_level":1,"generation_type":"prefix","domain":"item","groups":["IncreasedMana"],"spawn_weights":[{"tag":"ring"},{"tag":"amulet"},{"tag":"belt"},{"tag":"helmet"},{"tag":"gloves"},{"tag":"boots"},{"tag":"focus"},{"tag":"sceptre"},{"tag":"wand"},{"tag":"trap"},{"tag":"default"}],"stats":[{"id":"base_maximum_mana"}]},"HandWrapsIncreasedMana1":{"name":"Beryl","required_level":1,"generation_type":"prefix","domain":"item","groups":["AttackDamage"],"spawn_weights":[{"tag":"default"}],"stats":[{"id":"hand_wraps_attack_damage_+%_final_on_low_mana"}]},"IncreasedManaTwoHandWeapon1":{"name":"Beryl","required_level":1,"generation_type":"prefix","domain":"item","groups":["IncreasedMana"],"spawn_weights":[{"tag":"staff"},{"tag":"default"}],"stats":[{"id":"base_maximum_mana"}]},"AbyssModWandAmanamuPrefixHybridSpellAndMinionDamage":{"name":"Amanamu's","required_level":65,"generation_type":"prefix","domain":"desecrated","groups":["MinionDamage","WeaponCasterDamagePrefix"],"spawn_weights":[{"tag":"wand"},{"tag":"default"},{"tag":"amanamu_mod"}],"stats":[{"id":"minion_damage_+%"},{"id":"spell_damage_+%"}]},"AbyssModWandAmanamuPrefixIncreasedElementalDamage":{"name":"Amanamu's","required_level":65,"generation_type":"prefix","domain":"desecrated","groups":["WeaponDamageTypePrefix"],"spawn_weights":[{"tag":"wand"},{"tag":"default"},{"tag":"amanamu_mod"}],"stats":[{"id":"elemental_damage_+%"}]},"AbyssModWandAmanamuPrefixSpellDamageWithSpellsThatCostLife":{"name":"Amanamu's","required_level":65,"generation_type":"prefix","domain":"desecrated","groups":["WeaponCasterDamagePrefix"],"spawn_weights":[{"tag":"wand"},{"tag":"default"},{"tag":"amanamu_mod"}],"stats":[{"id":"spell_damage_+%_with_spells_that_cost_life"}]},"AbyssMod1HMaceAmanamuPrefixDamageAgainstFullyArmourBrokenEnemies":{"name":"Amanamu's","required_level":65,"generation_type":"prefix","domain":"desecrated","groups":["DamagevsArmourBrokenEnemies"],"spawn_weights":[{"tag":"two_hand_weapon"},{"tag":"mace"},{"tag":"default"},{"tag":"ulaman_mod"}],"stats":[{"id":"damage_+%_against_enemies_with_fully_broken_armour"}]},"AbyssMod2HMaceAmanamuPrefixDamageAgainstFullyArmourBrokenEnemies":{"name":"Amanamu's","required_level":65,"generation_type":"prefix","domain":"desecrated","groups":["DamagevsArmourBrokenEnemies"],"spawn_weights":[{"tag":"one_hand_weapon"},{"tag":"mace"},{"tag":"default"},{"tag":"ulaman_mod"}],"stats":[{"id":"damage_+%_against_enemies_with_fully_broken_armour"}]},"AbyssModWandUlamanSuffixArmourBreakAmount":{"name":"of Ulaman","required_level":65,"generation_type":"suffix","domain":"desecrated","groups":["ArmourBreak"],"spawn_weights":[{"tag":"wand"},{"tag":"default"},{"tag":"ulaman_mod"}],"stats":[{"id":"armour_break_amount_+%"}]},"AbyssModWandUlamanSuffixBreakArmourSpellCrits":{"name":"of Ulaman","required_level":65,"generation_type":"suffix","domain":"desecrated","groups":["ArmourBreak"],"spawn_weights":[{"tag":"wand"},{"tag":"default"},{"tag":"ulaman_mod"}],"stats":[{"id":"armour_break_equal_to_%_physical_damage_dealt_on_critical_strike_with_spells"}]},"AbyssModWandUlamanSuffixHinderedEnemiesTakeIncreasedPhysical":{"name":"of Ulaman","required_level":65,"generation_type":"suffix","domain":"desecrated","groups":["HinderedEnemyTakeIncreasedDamage"],"spawn_weights":[{"tag":"wand"},{"tag":"default"},{"tag":"ulaman_mod"}],"stats":[{"id":"hinder_enemy_physical_damage_taken_+%"}]},"AbyssMod1HMaceUlamanSuffixTotemPlacementSpeed":{"name":"of Ulaman","required_level":65,"generation_type":"suffix","domain":"desecrated","groups":["SummonTotemCastSpeed"],"spawn_weights":[{"tag":"two_hand_weapon"},{"tag":"mace"},{"tag":"default"},{"tag":"ulaman_mod"}],"stats":[{"id":"summon_totem_cast_speed_+%"}]},"AbyssMod2HMaceUlamanSuffixTotemPlacementSpeed":{"name":"of Ulaman","required_level":65,"generation_type":"suffix","domain":"desecrated","groups":["SummonTotemCastSpeed"],"spawn_weights":[{"tag":"one_hand_weapon"},{"tag":"mace"},{"tag":"talisman"},{"tag":"default"},{"tag":"ulaman_mod"}],"stats":[{"id":"summon_totem_cast_speed_+%"}]}},"truth":{"normal":[{"id":"Intelligence1","name":"of the Pupil","lvl":1,"side":"S","w":1000,"fams":["Intelligence"],"text":"+(5—8) to Intelligence"},{"id":"IncreasedMana1","name":"Beryl","lvl":1,"side":"P","w":1000,"fams":["IncreasedMana"],"text":"+(10—14) to maximum Mana"}],"essence":[{"essence":"Lesser Essence of Sorcery","slug":"Lesser_Essence_of_Sorcery","id":"SpellDamageOnWeapon2","lvl":8,"side":"P","fams":["WeaponCasterDamagePrefix"],"text":"(35—44)% increased Spell Damage","req":6,"removes":false,"alloy":false},{"essence":"Perfect Essence of Sorcery","slug":"Perfect_Essence_of_Sorcery","id":"EssenceSpellSkillLevel1H1","lvl":72,"side":"S","fams":["IncreaseSocketedGemLevel"],"text":"+3 to Level of all Spell Skills","req":57,"removes":true,"alloy":false}],"desecrated":[{"id":"AbyssModWandAmanamuPrefixHybridSpellAndMinionDamage","name":"Amanamu's","lvl":65,"side":"P","w":1,"fams":["MinionDamage","WeaponCasterDamagePrefix"],"text":"(55—64)% increased Spell DamageMinions deal (55—64)% increased Damage","lord":"amanamu"},{"id":"AbyssModWandAmanamuPrefixSpellDamageWithSpellsThatCostLife","name":"Amanamu's","lvl":65,"side":"P","w":1,"fams":["WeaponCasterDamagePrefix"],"text":"(74—89)% increased Spell Damage with Spells that cost Life","lord":"amanamu"},{"id":"AbyssModWandUlamanSuffixArmourBreakAmount","name":"of Ulaman","lvl":65,"side":"S","w":1,"fams":["ArmourBreak"],"text":"Break (31—39)% increased Armour","lord":"ulaman"}]}}''')
PAGE = '<html><script>var x = 1; new ModsView(' + json.dumps(FIXTURE['page'], ensure_ascii=False) + ');</script></html>'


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


if __name__ == '__main__':
    unittest.main()
