# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Файл чисел урона каталога (catalog/build_damage.py): собирается одинаково (байт в байт), тот, что в каталоге, —
свежая сборка из таблиц игры; числа и связи — как у poe2db.

Запуск: python -X utf8 -m unittest catalog.test_build_damage"""
import gzip
import importlib.util
import json
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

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

    def test_tables_without_the_beasts(self):
        """Таблиц и столбцов, по которым узнают зверей и призраков, у этой версии нет — нет и частей."""
        self.assertEqual([(self.body.get(part), self.count[part]) for part in ('beasts', 'spectres')], [(None, 0)] * 2)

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


@unittest.skipUnless(TABLES and TABLES.is_dir() and (ROOT / 'catalog' / 'data' / VERSION / 'meta.json').is_file(), 'нет таблиц игры и каталога рядом')
class BoundTest(unittest.TestCase):
    """Кого герой связывает — приручённые звери и призраки (части beasts и spectres): кого из одноимённых брать — на выдуманных строках,
    числа — на таблицах игры."""
    GAME = '1.0.1.2.2'

    def names(self, *rows, swaps=(), **lost):
        """[{имя зверя: Id}, {имя призрака: Id}] по строкам MonsterVarieties [(Id, имя, вид, «связать нельзя», опыт, ещё столбцы)] и подменам
        [(чей Id, кем станет)]. Умения и время атаки есть у каждого, если строка не говорит иначе."""
        mv = [dict({'Id': i, 'Name': n, 'MonsterCategory': c, 'NotSpectre': no, 'ExperienceMultiplier': xp, 'GrantedEffects': [0], 'AttackSpeed': 1500},
                   **dict(*more)) for i, n, c, no, xp, *more in rows]
        no = {r['Id']: k for k, r in enumerate(mv)}
        t = {'MonsterCategories': [{'Name': 'Humanoid'}, {'Name': 'Beast'}], 'ItemClasses': [{'Id': 'Bow'}],
             'SpectreOverrides': [{'Monster': no[a], 'Spectre': no.get(b)} for a, b in swaps] or [{'Monster': -1, 'Spectre': None}]}
        with mock.patch.object(build_damage, 'bound', lambda T, v: v['Id']):
            return list(build_damage.all_bound(types.SimpleNamespace(t=dict(t, **lost), mv=mv)))

    def test_who_is_tamed(self):
        """Зверь, которого можно поднять. У одного имени несколько записей — та, кем игра подменяет пойманного, потом меньшая по опыту."""
        self.assertEqual(self.names(('a', 'Crab', 1, False, 100), ('b', 'Priest', 0, False, 100), ('c', 'Boss', 1, True, 100), ('d', '', 1, False, 100)),
                         [{'Crab': 'a'}, {'Priest': 'b'}])
        pack = (('big', 'Crab', 1, False, 300), ('small', 'Crab', 1, False, 100), ('arena', 'Crab', 1, False, 50), ('pet', 'Crab', 1, True, 200))
        self.assertEqual(self.names(*pack[:2]), [{'Crab': 'small'}, {}])
        self.assertEqual(self.names(*pack, swaps=[('arena', 'pet')]), [{'Crab': 'pet'}, {}])
        self.assertEqual(self.names(*pack[1:3], swaps=[('arena', None)]), [{'Crab': 'small'}, {}])
        self.assertEqual(self.names(*pack[2:3], swaps=[('arena', None)]), [{}, {}])                # подменить нечем — не связать
        self.assertEqual(self.names(*pack[:2], SpectreOverrides=None), [{}, {}])

    def test_who_is_raised(self):
        """Призраком поднимают монстра любого вида, и без вида тоже. Зверя тоже — и он записан один раз, пока под его именем не нашлось монстра
        другого вида слабее его: спутником бывает только зверь."""
        self.assertEqual(self.names(('a', 'Priest', 0, False, 100), ('b', 'Rider', None, False, 100), ('c', 'Boss', 0, True, 100)),
                         [{}, {'Priest': 'a', 'Rider': 'b'}])
        crab = ('beast', 'Crab', 1, False, 100)
        for xp, raised in ((150, {}), (50, {'Crab': 'demon'})):
            self.assertEqual(self.names(crab, ('demon', 'Crab', 0, False, xp)), [{'Crab': 'beast'}, raised])

    def test_who_has_nothing_to_hit_with(self):
        """Ни одного умения или времени атаки в таблицах нет — нет и записи: урон такого монстра был бы выдуман."""
        for lost in ({'GrantedEffects': []}, {'GrantedEffects': None}, {'AttackSpeed': 0}):
            idle = ('idle', 'Crab', 1, False, 50, lost)
            self.assertEqual(self.names(idle), [{}, {}])
            self.assertEqual(self.names(idle, ('crab', 'Crab', 1, False, 100)), [{'Crab': 'crab'}, {}])
            self.assertEqual(self.names(('arena', 'Crab', 1, False, 100), idle, swaps=[('arena', 'idle')]), [{}, {}])       # судят того, кем он станет

    def test_the_next_dump(self):
        """Выгрузка таблиц новой версии игры (fetch.py) берёт всё, по чему зверей узнают и считают: без столбца часть молча пропала бы."""
        path = HERE.parent / 'work' / 'site' / 'tools' / 'bosses' / 'fetch.py'
        if not path.is_file():
            self.skipTest('выгрузки таблиц рядом нет')
        spec = importlib.util.spec_from_file_location('bosses_fetch', path)
        fetch = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fetch)
        have = {t['name']: set(t['columns']) for t in fetch.SPEC['tables']}
        need = {'MonsterVarieties': 'Id Name MonsterType MonsterCategory NotSpectre ExperienceMultiplier DamageMultiplier LifeMultiplier AttackSpeed '
                                    'AttackCrit MaximumAttackDistance MainHand_ItemClass GrantedEffects Mods Special_Mods',
                'MonsterTypes': 'Armour Evasion EnergyShieldFromLife DamageSpread BaseDamageIgnoresAttackSpeed MonsterResistances',
                'MonsterCategories': 'Name', 'SpectreOverrides': 'Monster Spectre', 'ItemClasses': 'Id'}
        self.assertEqual({t: sorted(set(cols.split()) - have.get(t, set())) for t, cols in need.items()}, {t: [] for t in need})

    def test_the_catalogue(self):
        """Файл каталога — свежая сборка; звери в нём — те же, кому камень «Приручение зверя» назначает долю духа."""
        folder, tables = '%s-early' % self.GAME, ROOT and ROOT / 'work' / 'bestiary' / 'gamedata' / self.GAME
        if not (ROOT and tables.is_dir() and (ROOT / 'catalog' / 'data' / folder / 'damage.json.gz').is_file()):
            self.skipTest('нет таблиц игры и каталога %s рядом' % self.GAME)
        data = ROOT / 'catalog' / 'data' / folder
        with tempfile.TemporaryDirectory() as tmp:
            for name in ('gems.json', 'bosses.json.gz'):
                shutil.copyfile(data / name, Path(tmp) / name)
            line = build_damage.build_into(ROOT, folder, Path(tmp), ROOT / 'catalog' / 'sources' / folder)
            made = (Path(tmp) / 'damage.json.gz').read_bytes()
        self.assertEqual(made, (data / 'damage.json.gz').read_bytes())
        body = json.loads(gzip.decompress(made))
        rows, raised = body['beasts'], body['spectres']
        share = json.loads((data / 'gems.json').read_text(encoding='utf-8'))['SkillGemSummonBeast']['reserve']['share']
        self.assertEqual(sorted(set(share) ^ set(rows)), ['Albino Rhoa', '[DNT] Spirit Vessel'])       # умений у них нет ни одного
        # пойманного босса игра заменяет обычным зверем его вида
        self.assertEqual({n: rows[x['name']] == x for n, x in rows.items() if x['name'] != n}, dict.fromkeys((
            'Adelina, Guardian of the Pearl', 'Ashen Arachnid', 'Bloodgulp', 'Chameleon Drake', 'Fleshpierce', 'Rakkar, the Frozen Talon', 'The Blind Beast'), True))
        self.assertIn('приручаемых зверей %d, призраков кроме них %d; ' % (len(rows), len(raised)), line)
        # Siro дерётся на арене, спутником он другая запись; оружие в руке — только у тех, у кого оно есть
        self.assertEqual((rows['Siro, the Tortured Beast']['id'], rows['Siro, the Tortured Beast']['dmg']),
                         ('Metadata/Monsters/GemlingPetMiniboss/GemlingBossMinion2', 223))
        self.assertEqual((rows['Alpha Primate']['hand'], 'hand' in rows['Mighty Silverfist']), ('One Hand Mace', False))
        # призраки — монстры всех видов; одного имени у разных монстров среди зверей и остальных пока нет. Как часто бьют эти семеро, в таблицах не
        # сказано
        self.assertEqual((len(raised) > 500, set(raised) & set(rows), raised['Forgotten Mauler']['dmg']), (True, set(), 250))
        self.assertEqual(set(raised) & {'Bloated Crawler', 'Boneflesh Crawler', 'Decrepit Corsair', 'Decrepit Harpooner', 'Decrepit Roustabout',
                                        'Sightless Devotee', 'Wretched Adherent'}, set())


@unittest.skipUnless(TABLES and TABLES.is_dir() and VERSION and (ROOT / 'catalog' / 'data' / VERSION / 'meta.json').is_file(), 'нет таблиц игры и каталога рядом')
class RarityTest(unittest.TestCase):
    """Босс, которого игра ставит редким монстром (rarity в bosses.json.gz): та же пометка у его монстра, у прочих её нет."""

    def test_the_mark_goes_to_the_monster(self):
        extra = HERE / 'extra' / 'damage.json'
        with tempfile.TemporaryDirectory() as tmp:
            for f in (ROOT / 'catalog' / 'data' / VERSION).iterdir():
                if f.is_file() and f.name != 'bosses.json.gz':
                    (Path(tmp) / f.name).write_bytes(f.read_bytes())
            rows = {'one': {'ids': ['BaronBossHumanForm'], 'rarity': 'rare'}, 'two': {'ids': ['BaronBossHumanFormMap']}}
            (Path(tmp) / 'bosses.json.gz').write_bytes(gzip.compress(json.dumps({'bosses': rows}).encode('utf-8')))
            body, _count = build_damage.build(TABLES, tmp, extra, game=VERSION, sources=ROOT / 'catalog' / 'sources' / VERSION)
        self.assertEqual([m.rsplit('/', 1)[-1] for m, x in body['monsters'].items() if 'rarity' in x], ['BaronBossHumanForm'])
        self.assertEqual(body['monsters'][body['bosses']['BaronBossHumanForm'][0]]['rarity'], 'rare')


class SkillLinesTest(unittest.TestCase):
    """Строки игры о росте умений (часть lines): число, которое меняет уровень камня, — на языке клиента."""
    CSD = '''description
\t1 shadow_life
\t2
\t\t1|# "Shadow Maximum Life@{0}"
\t\t# "{0} Life"
\tlang "Russian"
\t1
\t\t1|# "Максимум здоровья теней@{0}"
description
\t1 buff_ms
\t1
\t\t# "Buff lasts {0} seconds" milliseconds_to_seconds 1
description
\t2 low high
\t1
\t\t# # "Deals {0} to {1} Damage"
description
\t1 added_by_support
\t1
\t\t1|# "{0:+d} to Limit"
description
\t1 same_at_every_level
\t1
\t\t# "{0} Things"
'''

    def test_stats_that_grow(self):
        rows = {str(n): {'stats': {'shadow_life': 100 + n, 'same_at_every_level': 3}} for n in range(1, 21)}
        late = {str(n): {'stats': {'late': 1 if n < 21 else 2}} for n in range(1, 41)}
        skills = {'Shroud': {'sets': [{'lv': rows}]}, 'Late': {'sets': [{'lv': late}]}, 'Sup': {'sets': [{'lv': rows}]}}
        gems = {'a': {'type': 'active', 'skills': ['Shroud', 'Gone']}, 'b': {'type': 'active', 'skills': ['Late']}}
        self.assertEqual(build_damage.grown_stats(skills, gems), {'shadow_life'})
        self.assertEqual(build_damage.grown_stats(skills, {'s': {'type': 'support', 'skills': ['Sup']}}), set())

    def test_lines_of_the_game(self):
        import tempfile
        want = {'shadow_life', 'buff_ms', 'low', 'added_by_support', 'gone'}
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(build_damage.stat_lines(tmp, want), {})         # файлов описаний нет — части нет
            (Path(tmp) / 'dat').mkdir()
            for name in build_damage.LINE_FILES:
                (Path(tmp) / 'dat' / name).write_bytes(gzip.compress(self.CSD.encode('utf-16')))
            got = build_damage.stat_lines(tmp, want)
        # вид «имя@число» — первым; миллисекунды — в секундах; строка о двух числах и строка с «+» не годятся
        self.assertEqual(got['en'], {'shadow_life': ['Shadow Maximum Life@#', 1], 'buff_ms': ['Buff lasts # seconds', 1000]})
        self.assertEqual(got['ru'], {'shadow_life': ['Максимум здоровья теней@#', 1]})
        self.assertEqual(build_damage.stat_lines(None, want), {})


class IntoTest(unittest.TestCase):
    """Какие таблицы какой части берёт сборка каталога (build_into) — без настоящих таблиц: папки версий пусты, сам
    счёт (build) подменён и только называет, что ему дали."""

    def run_into(self, version, tables, base=None, calc=None):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            project, folder, sources = Path(tmp) / 'p', Path(tmp) / 'cat', Path(tmp) / 'src'
            for v in tables:
                (project / 'work' / 'bestiary' / 'gamedata' / v).mkdir(parents=True)
            folder.mkdir()
            sources.mkdir()
            if base:
                (sources / 'early.json').write_text(json.dumps({'base': base}), encoding='utf-8')
            if calc:
                (folder / 'bosses.json.gz').write_bytes(gzip.compress(json.dumps({'game': calc}).encode('utf-8')))
            got = {}

            def fake(tables, catalog, extra=None, game=None, sources=None, level_tables=None, boss_tables=None,
                     marks=None):
                got.update(skills=Path(tables).name, levels=Path(level_tables).name, bosses=Path(boss_tables).name,
                           game=game, marks=marks)
                return {'version': 1}, {'skills': 5, 'minions': 2, 'monsters': 3, 'bosses': 1, 'missing': []}
            with mock.patch.object(build_damage, 'build', fake):
                line = build_damage.build_into(project, version, folder, sources)
            return got, line, (folder / 'damage.json.gz').is_file()

    def test_full_version_one_set_of_tables(self):
        got, line, made = self.run_into('1.0.0.3', ['1.0.0.3', '0.5.5.10'], calc='1.0.0.3')
        self.assertEqual((got['skills'], got['levels'], got['bosses'], got['game']), ('1.0.0.3',) * 4)
        self.assertTrue(made)
        self.assertTrue(line.startswith('урон: таблицы 1.0.0.3 — умений 5, призывов со связью 2'), line)

    def test_early_before_the_patch_tables(self):
        """Таблиц патча ещё нет: всё по таблицам прежней полной версии, строка — как раньше."""
        got, line, _ = self.run_into('1.0.0.2-early', ['0.5.5.10'], base='0.5.5.10', calc='0.5.5.10')
        self.assertEqual((got['skills'], got['levels'], got['bosses']), ('0.5.5.10',) * 3)
        self.assertIn('урон: таблицы 0.5.5.10 (ранний каталог: таблицы той версии) — умений 5', line)

    def test_early_with_the_patch_tables(self):
        """Таблицы патча выгружены: умения — по-прежнему по таблицам версии камней (11.12.2026: по таблицам 1.0 при
        камнях 0.5.5 пропали 29 умений и связь 10 призывов из 16), таблица по уровню монстра — патча, боссы — версии
        расчёта ударов."""
        got, line, _ = self.run_into('1.0.0.2-early', ['0.5.5.10', '1.0.0.2'], base='0.5.5.10', calc='0.5.5.10')
        self.assertEqual((got['skills'], got['levels'], got['bosses'], got['game']),
                         ('0.5.5.10', '1.0.0.2', '0.5.5.10', '0.5.5.10'))
        self.assertEqual(got['marks'], {'levels': '1.0.0.2', 'bosses': '0.5.5.10'})
        self.assertIn('умения — по таблицам версии камней; по уровню монстра и опыт — 1.0.0.2; боссы — 0.5.5.10', line)
        got, _line, _ = self.run_into('1.0.0.2-early', ['0.5.5.10', '1.0.0.2'], base='0.5.5.10', calc='1.0.0.2')
        self.assertEqual((got['skills'], got['levels'], got['bosses']), ('0.5.5.10', '1.0.0.2', '1.0.0.2'))

    def test_early_without_the_gem_version_tables(self):
        """Таблиц версии камней нет: умения считаются по таблицам патча — и строка говорит об этом прямо."""
        got, line, _ = self.run_into('1.0.0.2-early', ['1.0.0.2'], base='0.5.5.10', calc='0.5.5.10')
        self.assertEqual((got['skills'], got['levels'], got['bosses']), ('1.0.0.2',) * 3)
        self.assertIn('ТАБЛИЦ ВЕРСИИ КАМНЕЙ 0.5.5.10 НЕТ', line)

    def test_early_with_gems_of_the_patch(self):
        """Камни раннего каталога взяты из таблиц игры патча (early.json, parts.gems — catalog/dat_gems.py): умения
        считаются по таблицам патча — по таблицам 0.5.5.10 у 430 умений 1.0 не было бы чисел."""
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            project, folder, sources = Path(tmp) / 'p', Path(tmp) / 'cat', Path(tmp) / 'src'
            for v in ('0.5.5.10', '1.0.0.2'):
                (project / 'work' / 'bestiary' / 'gamedata' / v).mkdir(parents=True)
            folder.mkdir()
            sources.mkdir()
            (sources / 'early.json').write_text(json.dumps({'base': '0.5.5.10', 'parts': {'gems': '1.0.0.2'}}),
                                                encoding='utf-8')
            (folder / 'bosses.json.gz').write_bytes(gzip.compress(json.dumps({'game': '0.5.5.10'}).encode('utf-8')))
            got = {}

            def fake(tables, catalog, extra=None, game=None, sources=None, level_tables=None, boss_tables=None,
                     marks=None):
                got.update(skills=Path(tables).name, levels=Path(level_tables).name, bosses=Path(boss_tables).name)
                return {'version': 1}, {'skills': 5, 'minions': 2, 'monsters': 3, 'bosses': 1, 'missing': []}
            with mock.patch.object(build_damage, 'build', fake):
                line = build_damage.build_into(project, '1.0.0.2-early', folder, sources)
        self.assertEqual(got, {'skills': '1.0.0.2', 'levels': '1.0.0.2', 'bosses': '0.5.5.10'})
        self.assertNotIn('ТАБЛИЦ ВЕРСИИ КАМНЕЙ', line)
        self.assertEqual(build_damage.gem_game(None), None)

    def test_base_variant_of_a_summoned_monster(self):
        """1.0: у призванного скелета варианты восхождений с тем же именем — связь призыва идёт к базовому."""
        f = build_damage.base_variant
        m = 'Metadata/Monsters/Skeletons/PlayerSummoned/'
        self.assertEqual(f([m + 'SkeletonArcherPlayerSummoned', m + 'SkeletonArcherPlayerSummonedInfernalist',
                            m + 'SkeletonArcherPlayerSummonedLich', m + 'SkeletonArcherPlayerSummonedExaltedDead']),
                         m + 'SkeletonArcherPlayerSummoned')
        self.assertEqual(f([m + 'SkeletonBrutePlayerSummonedInfernalist', m + 'SkeletonBrutePlayerSummoned_',
                            m + 'SkeletonBrutePlayerSummonedExaltedDead']), m + 'SkeletonBrutePlayerSummoned_')
        self.assertIsNone(f([m + 'WolfPlayerSummonedA', m + 'WolfPlayerSummonedB']))     # базового нет — связи нет
        self.assertIsNone(f([m + 'X', m + 'X_']))                                        # два равноправных

    def test_no_tables_no_part(self):
        got, line, made = self.run_into('1.0.0.2-early', [], base='0.5.5.10')
        self.assertEqual(got, {})
        self.assertFalse(made)
        self.assertIn('урон: таблиц игры нет', line)

    def test_missing_gem_skills_are_named_in_the_line(self):
        from unittest import mock
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            project, folder = Path(tmp) / 'p', Path(tmp) / 'cat'
            (project / 'work' / 'bestiary' / 'gamedata' / '1.0.0.3').mkdir(parents=True)
            folder.mkdir()
            fake = lambda *a, **k: ({'version': 1}, {'skills': 5, 'minions': 2, 'monsters': 3, 'bosses': 1,   # noqa: E731
                                                     'missing': ['A', 'B']})
            with mock.patch.object(build_damage, 'build', fake):
                line = build_damage.build_into(project, '1.0.0.3', folder, None)
        self.assertIn('умений 5, умений камней нет в таблицах — 2, призывов со связью 2', line)


PATCH = '1.0.0.2'
PATCH_TABLES = ROOT / 'work' / 'bestiary' / 'gamedata' / PATCH if ROOT else None


@unittest.skipUnless(TABLES and TABLES.is_dir() and PATCH_TABLES and PATCH_TABLES.is_dir()
                     and (ROOT / 'catalog' / 'data' / VERSION / 'bosses.json.gz').is_file(),
                     'нет таблиц игры 0.5.5.10 и 1.0.0.2 рядом (work/bestiary/gamedata) или каталога 0.5.5.10')
class EarlyRealTest(unittest.TestCase):
    """Ранний каталог на настоящих таблицах: камни и боссы — каталога 0.5.5.10, таблицы патча — 1.0.0.2."""

    @classmethod
    def setUpClass(cls):
        import shutil
        import tempfile
        cls.tmp = tempfile.TemporaryDirectory()
        cls.folder, sources = Path(cls.tmp.name) / 'cat', Path(cls.tmp.name) / 'src'
        cls.folder.mkdir()
        sources.mkdir()
        for name in ('gems.json', 'bosses.json.gz'):
            shutil.copyfile(ROOT / 'catalog' / 'data' / VERSION / name, cls.folder / name)
        (sources / 'early.json').write_text(json.dumps({'base': VERSION}), encoding='utf-8')
        # ярлыки наборов статов умений — из выгрузки версии камней (skills.json): ранний каталог копирует её в свои
        # источники (catalog/refresh.py, make_early); нет её рядом — умения сверяются без ярлыков
        labels = ROOT / 'catalog' / 'sources' / VERSION / 'skills.json'
        cls.labels = labels.is_file()
        if cls.labels:
            shutil.copyfile(labels, sources / 'skills.json')
        cls.line = build_damage.build_into(ROOT, PATCH + '-early', cls.folder, sources)
        cls.body = json.loads(gzip.decompress((cls.folder / 'damage.json.gz').read_bytes()).decode('utf-8'))
        cls.full = json.loads(gzip.decompress(
            (ROOT / 'catalog' / 'data' / VERSION / 'damage.json.gz').read_bytes()).decode('utf-8'))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_skills_and_minions_as_in_the_gem_version(self):
        """Умения, связи призывов, монстры и боссы — те же, что в каталоге версии камней: ни одно не пропало."""
        for part in ('skills', 'minions', 'monsters', 'bosses', 'rarity'):
            if part == 'skills' and not self.labels:
                self.assertEqual(sorted(self.body[part]), sorted(self.full[part]), part)
                continue
            self.assertEqual(self.body[part], self.full[part], part)
        self.assertEqual(len(self.body['minions']), 16)

    def test_experience_of_the_patch(self):
        """Опыт монстра — таблицы патча: 1.0 подняла его на уровнях 25–66 (27-й: 1252 → 1377, 50-й: 8439 → 9703),
        до 25-го и после 66-го он прежний; остальные столбцы таблицы уровня не менялись."""
        new, old = self.body['levels'], self.full['levels']
        self.assertEqual((new['experience'][26], new['experience'][49]), (1377, 9703))
        self.assertEqual((old['experience'][26], old['experience'][49]), (1252, 8439))
        self.assertEqual([i + 1 for i, (a, b) in enumerate(zip(old['experience'], new['experience'])) if a != b],
                         list(range(25, 67)))
        for col in new:
            if col != 'experience':
                self.assertEqual(new[col], old[col], col)

    def test_marks_and_line(self):
        self.assertEqual((self.body['game'], self.body.get('levelsGame'), self.body.get('bossesGame')),
                         (VERSION, PATCH, None))
        self.assertIn('урон: таблицы 0.5.5.10 (ранний каталог: умения — по таблицам версии камней; по уровню монстра и '
                      'опыт — 1.0.0.2; боссы — 0.5.5.10) — умений 1360, призывов со связью 16', self.line)


if __name__ == '__main__':
    unittest.main()
