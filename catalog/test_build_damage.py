# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Файл чисел урона каталога (catalog/build_damage.py): собирается одинаково (байт в байт), тот, что в каталоге, —
свежая сборка из таблиц игры; числа и связи — как у poe2db.

Запуск: python -X utf8 -m unittest catalog.test_build_damage"""
import gzip
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_damage  # noqa: E402


def project():
    """Папка проекта с таблицами игры (work/bestiary/gamedata) и каталогом — эта или выше (копия в work/)."""
    for p in [HERE.parent] + list(HERE.parents):
        if (p / 'work' / 'bestiary' / 'gamedata').is_dir() and (p / 'catalog' / 'data' / 'current.txt').is_file():
            return p
    return None


ROOT = project()
# числа проверок (уровни, жизнь босса) — таблиц игры 0.5.5.10: сборка — из её таблиц и её каталога по их папкам (они
# остаются и после установки данных новой версии); нет их — пропуск
VERSION = '0.5.5.10'
TABLES = ROOT / 'work' / 'bestiary' / 'gamedata' / VERSION if ROOT else None


@unittest.skipUnless(TABLES and TABLES.is_dir() and (ROOT / 'catalog' / 'data' / VERSION / 'meta.json').is_file(),
                     'нет таблиц игры и каталога 0.5.5.10 рядом (work/bestiary/gamedata, catalog/data)')
class BuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cat = ROOT / 'catalog' / 'data' / VERSION
        src = ROOT / 'catalog' / 'sources' / VERSION
        extra = HERE / 'extra' / 'damage.json'
        cls.body, cls.count = build_damage.build(TABLES, cat, extra, game=VERSION, sources=src)
        cls.data, cls.raw = build_damage.pack(cls.body)
        again, _ = build_damage.build(TABLES, cat, extra, game=VERSION, sources=src)
        cls.again = build_damage.pack(again)[0]

    def test_same_bytes(self):
        self.assertEqual(self.data, self.again)
        self.assertEqual(gzip.decompress(self.data), self.raw)

    def test_stored_is_fresh(self):
        stored = HERE.parent / 'catalog' / 'data' / VERSION / 'damage.json.gz'
        if not stored.is_file():
            self.skipTest('файла в каталоге нет')
        self.assertEqual(stored.read_bytes(), self.data)

    def test_every_gem_skill_found(self):
        self.assertEqual(self.count['missing'], [])

    def test_levels(self):
        lv = self.body['levels']
        self.assertEqual({k: len(v) for k, v in lv.items()},
                         {k: 100 for k in ('damage', 'minionDamage', 'life', 'armour', 'evasion', 'accuracy',
                                           'ailment', 'experience')})
        # DefaultMonsterStats 68: Damage 233,12, MinionDamage 968,76, MonsterLife 8257
        self.assertEqual((lv['damage'][67], lv['minionDamage'][67], lv['life'][67]), (233.12, 968.76, 8257))
        # опыт за обычного монстра растёт с его уровнем: 27-го — 1252, 68-го — 28634 (Experience)
        self.assertEqual((lv['experience'][26], lv['experience'][67]), (1252, 28634))

    def test_skeleton_links_by_name(self):
        links = self.body['minions']
        for gid in ('SummonSkeletalSnipersPlayer', 'SummonSkeletalWarriorsPlayer', 'SummonSkeletalArsonistsPlayer',
                    'SummonSkeletalFrostMagesPlayer', 'SummonSkeletalStormMagesPlayer', 'SummonSkeletalReaversPlayer',
                    'SummonSkeletalBrutesPlayer', 'SummonSkeletalClericsPlayer', 'SummonSandDjinnPlayer',
                    'SummonFireDjinnPlayer', 'SummonWaterDjinnPlayer'):
            self.assertEqual(len(links.get(gid) or ()), 1, gid)

    def test_sniper(self):
        m = self.body['monsters']['Metadata/Monsters/Skeletons/PlayerSummoned/SkeletonArcherPlayerSummoned']
        # poe2db: Damage 115%, Life 55%, Attack Time 1,5 с, Critical 5%, Damage Spread ±30%
        self.assertEqual((m['dmg'], m['life'], m['aspd'], m['crit'], m['spread']), (115, 55, 1500, 5, 30))
        self.assertEqual(m['skills'], ['MinionMeleeBow', 'GasShotSkeletonSniperMinion'])
        gas = self.body['skills']['GasShotSkeletonSniperMinion']
        self.assertEqual((gas['per']['1']['cd'], gas['per']['1']['aspm'], gas['sets'][0]['lv']['1']['mult']),
                         (6000, 20, -2000))
        self.assertEqual([s.get('label') for s in gas['sets']], ['Impact', 'PoisonCloud', 'Explosion'])

    def test_rarity(self):
        # скрытые свойства редкости (Mods): здоровье и энергощит, «more» в %
        self.assertEqual(self.body['rarity'], {'magic': {'life': 148, 'es': 21}, 'rare': {'life': 700, 'es': 100},
                                               'unique': {'life': 2800, 'es': 400}})

    def test_boss_life_multiplier(self):
        # Граф Жеонор кампании — 237%, его карта — 297% (MonsterVarieties.LifeMultiplier)
        mons = self.body['monsters']
        self.assertEqual(mons['Metadata/Monsters/Baron/BaronBossHumanForm']['life'], 237)
        self.assertEqual(mons['Metadata/Monsters/Baron/BaronBossHumanFormMap']['life'], 297)


if __name__ == '__main__':
    unittest.main()
