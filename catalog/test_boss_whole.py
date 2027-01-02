# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Раздел «Боссы» целиком: каждый босс файлов игры — на странице сайта и в программе или назван с причиной.

Весь 1.0 в разделе не было Севиры, вершинного босса лиги, и ещё 95 боссов, а расчёт об этом молчал. Здесь сохранённый
расчёт сайта и файл ударов программы сверяются с таблицами игры той же версии: монстры с полосой здоровья босса, боссы
зон, уровни испытаний и храма, биомы замков; числа Севиры и двух прежних вершинных боссов — с poe2db по одному правилу.
Правила — work/site/tools/bosses/RULES.md, «Кто в разделе».

Запуск: python -X utf8 -m unittest catalog.test_boss_whole"""
import gzip
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'work' / 'site' / 'tools' / 'bosses'
SRC = ROOT / 'work' / 'site' / 'src' / 'bosses'


def load_tools():
    """calc.py, pages.py и biomes.py раздела. Имя gamedata есть и у программы (planner): на время загрузки её модуль
    убирается, потом он и пути поиска — как были, чтобы не задеть другие проверки того же прогона."""
    names, path = ('gamedata', 'biomes', 'calc', 'pages'), list(sys.path)
    held = {n: sys.modules.pop(n, None) for n in names}
    sys.path.insert(0, str(TOOLS))
    try:
        import biomes
        import calc
        import pages
        return calc, pages, biomes
    finally:
        sys.path[:] = path
        for n in names:
            sys.modules.pop(n, None)
            if held[n] is not None:
                sys.modules[n] = held[n]


calc, pages, biomes = load_tools() if (TOOLS / 'calc.py').is_file() else (None, None, None)
VERSION = (SRC / 'current.txt').read_text(encoding='utf-8').strip() if (SRC / 'current.txt').is_file() else None
there = unittest.skipUnless(calc and VERSION, 'нет раздела «Боссы» рядом (work/site)')


def read(path):
    data = path.read_bytes()
    return json.loads((gzip.decompress(data) if path.suffix == '.gz' else data).decode('utf-8'))


# poe2db, 24.12.2026: монстр → уровень страницы, «Base Damage», удары оружием — «Attack Damage», % от него, чары — от и до.
# Чары там без силы монстра (RULES.md, правило 1), стихии и хаос — без прибавки по уровню (правило 2)
POE2DB = {
    'LeagueConquerors/Vampire/VampireQueen/VampireQueenConquerorsBoss': (
        80, (801, 1202),
        {'GAVQCDelayedBite': 280, 'GAVQCBatSlam': 162, 'GAVQCComboAttackCleaveCleaveSlam3': 200, 'GAVQCBloodWavesVampDash': 175,
         'GAVQCChannelledBatSwarms': 130, 'GAVQCChannelledBatSwarmsTriggeredScytheCleave': 200},
        {'GSVQCBleedingGroundBurst': (1634, 2451), 'GSVQCBloodSuckBeam1': (1362, 2042), 'GSVQCBloodSuckBeam2': (2178, 3268),
         'GSVQCBloodSuckBeam3': (4085, 6127)}),
    'AtlasBosses/DemonClawBoss/DemonClawBoss': (
        74, (1007, 1510),
        {'MASDemonClawBossFire': 100, 'MASDemonClawBossDoubleSlash': 120, 'GADemonClawBossSwordSlam': 130, 'GADemonClawBossChasmSlam': 200},
        {'GSDemonClawBossFireballImpact': (411.9, 617.9), 'GSDemonClawBossFlameSeedDonutNuke': (18307, 27461)}),
    'LeagueAbyss/LichBoss/KulemakBoss': (
        79, (1380, 2070),
        {'GAKulemakBossTeleportSlam': 160, 'EAAKulemakBossDoubleCleaveAugment': 162, 'GAKulemakMeleeTriggeredSlam': 150},
        {'GSKulemakBossTotemLaser': (661.5, 1985), 'GSKulemakBossMegaBeam': (198.5, 595.4), 'GSKulemakBossCleave': (1852, 2778)}),
}


class Game:
    """Таблицы игры для правила полноты: монстры {id: (английское имя, полоса босса)} и зоны {код: [боссы]}."""

    def __init__(self, monsters, areas):
        self.monsters, self.areas = monsters, areas

    def catalog_table(self, _name):
        return {'Id': list(self.monsters), 'Name': {'en': [n for n, _bar in self.monsters.values()]}}

    def table(self, _name):
        return [{'Id': i, 'BossHealthBar': bar} for i, (_n, bar) in self.monsters.items()]

    def world_areas(self):
        return {c: {'bosses': b} for c, b in self.areas.items()}


@there
class RuleTest(unittest.TestCase):
    def test_who_is_not_in_the_section(self):
        """Не взятый босс назван всегда: монстр с полосой — по id, босс зоны — с зоной, даже когда он есть на странице, но в
        другой зоне. Молчат только названные с причиной: left поимённо, left по правилу (same — лишь у того, чьё имя на
        странице есть), зоны с drop; монстр без полосы и вне зон — не босс."""
        game = Game({'a': ('Asinia', True), 'b': ('Sevira', True), 'c': ('Asinia', True), 'dSTANDALONE': ('Asinia', True),
                     'eSTANDALONE': ('Nobody', True), 'f': ('Helper', True), 'g': ('Wolf', False)},
                    {'G1': ['a'], 'Arena': ['b'], 'G2': ['a'], 'Gone': ['c'], 'Hall': ['f'], 'Den': ['g']})
        rows = [{'ids': ['a'], 'places': [{'zone': 'G1'}]}]
        manual = {'left': [{'why': '…', 'ids': ['f']}, {'why': '…', 'like': 'STANDALONE$', 'same': True}],
                  'zones': {'Gone': {'drop': '…'}, 'G1': {'levels': [1, 2]}}}
        self.assertEqual(calc.unlisted(game, rows, manual), (['b', 'c', 'eSTANDALONE'], [('Arena', ['b']), ('Den', ['g']), ('G2', ['a'])]))
        rows += [{'ids': [i], 'places': [{'zone': z}]} for i, z in (('b', 'Arena'), ('a', 'G2'), ('c', 'x'), ('eSTANDALONE', 'y'), ('g', 'Den'))]
        self.assertEqual(calc.unlisted(game, rows, manual), ([], []))

    def test_levels_to_choose_from(self):
        """Уровень выбирает ключ или герой: оба края и каждый пятый уровень между ними, без повторов."""
        self.assertEqual(calc.ladder(38, 80), [38, 40, 45, 50, 55, 60, 65, 70, 75, 80])
        self.assertEqual(calc.ladder(10, 81)[-3:], [75, 80, 81])
        self.assertEqual((calc.ladder(75, 80), calc.ladder(60, 60), calc.ladder(47, 53)), ([75, 80], [60], [47, 50, 53]))

    def test_levels_of_a_growing_zone(self):
        """Зону кампании поднимают флаги заданий: +1 за каждый, а стоит флаг в списке зоны дважды — +2. Порядок выбирает
        игрок — возможен любой набор флагов."""
        self.assertEqual(calc.grown(21, [1, 1, 1, 1]), [21, 22, 23, 24, 25])
        self.assertEqual((calc.grown(47, [2, 2, 2]), calc.grown(35, [1, 2, 2])), ([47, 49, 51, 53], [35, 36, 37, 38, 39, 40]))
        self.assertEqual(calc.grown(18, []), [18])

    def test_levels_of_a_pinnacle_arena(self):
        """Вершинного босса по заданию бьют на уровне зоны, а потом — на уровне повторного боя из ручного слоя (repeat): оба и только
        они. Уровень арене даёт карта со входом (each) — возможен каждый. Не сказано ничего — один, из таблицы. Поднимет игра уровень
        зоны до повторного — расчёт останавливается: молча остался бы старый."""
        self.assertEqual(calc.arena_levels('X', 74, {'repeat': 82, 'why': '…'}), {'kind': 'repeat', 'list': [74, 82]})
        self.assertEqual(calc.arena_levels('X', 78, {'each': [78, 82]}), {'kind': 'range', 'list': [78, 79, 80, 81, 82]})
        self.assertEqual(calc.arena_levels('X', 80, {}), {'kind': 'fixed', 'list': [80]})
        for level in (82, 83, None):
            with self.assertRaisesRegex(SystemExit, 'zones: у X повторный бой'):
                calc.arena_levels('X', level, {'repeat': 82})

    def test_words_the_monster_id_does_not_have(self):
        """Имя босса в id умения, которого в id монстра нет (ручной слой, words): без него — чужой стебель."""
        own = ('Incursion', 'Commander')
        self.assertEqual(calc.stem('GABlackJawFlameSlam', own), 'BlackJawFlameSlam')
        self.assertEqual(calc.stem('GABlackJawFlameSlam', own, ('Black', 'Jaw')), 'FlameSlam')
        self.assertEqual(calc.stem('GAFlameSlamJaw', own, ('Jaw',)), 'FlameSlam')
        self.assertEqual(calc.stem('GAJaw', own, ('Jaw',)), 'GAJaw')            # в id одно имя — стебель не пуст: id целиком

    def test_one_name_is_one_boss(self):
        """Разновидности с одним именем — формы одного босса; заглушки файлов игры не берутся."""
        names = {'a': {'ru': 'Атзири', 'en': 'Atziri'}, 'b': {'ru': 'Атзири', 'en': 'Atziri'}, 'c': {'ru': 'Севира', 'en': 'Sevira'},
                 'd': {'ru': '[DNT] заглушка', 'en': '[DNT] x'}, 'e': {'ru': 'Имя', 'en': '[DNT-UNUSED] Name'}, 'f': {}}
        self.assertEqual(calc.by_name(['a', 'c', 'b', 'd', 'e', 'f', 'g'], names), [['a', 'b'], ['c']])

    def test_resistances_by_level(self):
        """Герой страницы: 75% у вершинных, карт и их контента; у боя, чей уровень выбирают, — с T1 (65); кампания — 0%."""
        sec = pages.Section.__new__(pages.Section)
        boss = lambda section, kind: {'section': section, 'levels': {'kind': kind}}      # noqa: E731
        for section, kind, level, want in (('act5', 'fixed', 66, 0), ('act2', 'range', 47, 0), ('trials', 'range', 60, 0),
                                           ('trials', 'range', 65, 75), ('temple', 'range', 81, 75), ('pinnacle', 'fixed', 80, 75),
                                           ('maps', 'tier', 65, 75), ('content', 'tier', 65, 75), ('interludes', 'interlude', 65, 0)):
            self.assertEqual(sec.res(boss(section, kind), level), want, (section, level))

    def test_a_castle_is_its_plain_biome(self):
        """Биом, который игрок видит под тем же именем на каждом языке, — тот же биом; имя разошлось хоть на одном — свой."""
        located = {'biomes': [{'id': i} for i in ('Grass', 'Forest', 'KaruiCastle', 'EzomyteCastle', 'Ocean')]}
        names = {'biomes': {'en': dict(Grass='Grass', Forest='Forest', KaruiCastle='Grass', EzomyteCastle='Forest', Ocean='Ocean'),
                            'ru': dict(Grass='Трава', Forest='Лес', KaruiCastle='Трава', EzomyteCastle='Замок', Ocean='Океан')}}
        self.assertEqual(biomes.same_biomes(located, names), {'KaruiCastle': 'Grass'})
        self.assertEqual(biomes.same_biomes(located, {}), {})

    def test_a_map_the_quest_puts_on_the_atlas(self):
        """Биом карты задания называет ручной слой: в таблице мест её нет. Появилось место — верна таблица; биома, которого в игре нет, не
        бывает; место без слова о биоме (арена с меткой, контент) — не карта."""
        located = {'biomes': [{'id': 'Forest'}, {'id': 'Grass'}], 'maps': {'MapA': ['Grass']}, 'game': '1'}
        placed = lambda zone, *names: {'placed': [{'ids': ['x'], 'why': '…', 'zones': [zone], 'biomes': list(names)},      # noqa: E731
                                                  {'ids': ['y'], 'why': '…', 'zones': ['Arena']}, {'ids': ['z'], 'why': '…', 'content': 'Breach'}]}
        self.assertEqual(biomes.with_quests(located, placed('Quest', 'Forest')), dict(located, maps={'MapA': ['Grass'], 'Quest': ['Forest']}))
        self.assertEqual(biomes.with_quests(located, placed('MapA', 'Forest')), located)
        self.assertEqual((biomes.with_quests(located, {}), located['maps']), (located, {'MapA': ['Grass']}))
        with self.assertRaises(SystemExit) as e:
            biomes.with_quests(located, placed('Quest', 'Woods'))
        self.assertIn('Woods', str(e.exception))


@there
class WholeTest(unittest.TestCase):
    """Сохранённый расчёт сайта — против таблиц игры той же версии (они есть только у автора: work/bestiary, work/dat)."""

    @classmethod
    def setUpClass(cls):
        if not (ROOT / 'work' / 'bestiary' / 'gamedata' / VERSION).is_dir():
            raise unittest.SkipTest('нет таблиц игры %s (work/bestiary/gamedata)' % VERSION)
        cls.T = calc.Tables(VERSION, ROOT)
        if not cls.T.zone_facts():
            raise unittest.SkipTest('нет полной выгрузки таблиц %s (work/dat)' % VERSION)
        cls.manual = read(SRC / 'manual.json')
        cls.saved = read(SRC / ('calc-%s.json' % VERSION))['bosses']

    def test_every_boss_is_shown_or_explained(self):
        """Главное правило раздела. Упало — в игре появился босс, которого нет на странице: добавить его (ручной слой, placed)
        или назвать причину (left, zones → drop)."""
        bars, zones = calc.unlisted(self.T, list(self.saved.values()), self.manual)
        mv = self.T.catalog_table('MonsterVarieties')
        names = dict(zip(mv['Id'], mv['Name']['en']))
        self.assertFalse(bars or zones, 'нет в разделе: монстров с полосой босса — %d (%s), зон с боссом — %d (%s)' % (
            len(bars), '; '.join('%s — %s' % (names.get(i), i) for i in bars[:8]), len(zones),
            '; '.join('%s: %s' % (z, ', '.join(names.get(i) or i for i in ids)) for z, ids in zones[:8])))

    def test_the_list_is_the_saved_one(self):
        """Список боссов сохранённого расчёта — тот, что выходит из таблиц и ручного слоя сейчас."""
        rows = calc.boss_list(self.T, self.manual, calc.program_languages(ROOT), ROOT)
        self.assertEqual([(r['key'], r['section'], r['ids'], r['levels']['list'], [p['zone'] for p in r['places']]) for r in rows],
                         [(b['key'], b['section'], b['ids'], b['levels']['list'], [p['zone'] for p in b['places']]) for b in self.saved.values()],
                         'пересчитать: python -X utf8 work/site/tools/bosses/calc.py .')

    def test_a_quest_zone_has_the_bosses_of_its_twin(self):
        """Зона задания «<код>_Quest» — та же арена с теми же боссами: цитадели, залы, первый Симулякр. Боссов Симулякра
        ставит ручной слой, и в первом Симулякре их не было: «Игра» там боссов не показывала."""
        at = {}
        for slug, b in self.saved.items():
            for p in b['places']:
                at.setdefault(p['zone'], set()).add(slug)
        twins = {c: c[:-len('_Quest')] for c in self.T.world_areas() if c.endswith('_Quest')}
        self.assertIn('Delirium_Act1Town_Quest', twins)
        self.assertEqual({c: sorted(at.get(c, ())) for c in twins}, {c: sorted(at.get(z, ())) for c, z in twins.items()})

    def test_reasons_are_about_real_things(self):
        """У каждой записи ручного слоя о списке есть причина; кого раздел «не берёт», на странице нет, а поставленный
        поимённо — есть, на своём месте."""
        shown = {i for b in self.saved.values() for i in b['ids']}
        at = {(p['zone'], i) for b in self.saved.values() for p in b['places'] for i in b['ids']}
        areas, monsters = self.T.world_areas(), {r['Id'] for r in self.T.table('MonsterVarieties')}
        for x in self.manual['left'] + self.manual['placed'] + list(self.manual['zones'].values()):
            self.assertTrue(x.get('why') or x.get('drop'), x)
        for x in self.manual['left']:
            self.assertEqual([i for i in x.get('ids') or () if i in shown], [], x['why'])
        for x in self.manual['placed']:
            places = [z for z in x.get('zones') or () if z in areas] or ['content:' + x['content']]
            self.assertEqual([(z, i) for z in places for i in x['ids'] if i in monsters and (z, i) not in at], [], x['why'])

    def test_levels_of_growing_zones(self):
        """Босс зоны, которую игра по ходу сюжета поднимает (WorldAreas.QuestFlags), посчитан на каждом её уровне: младший —
        только у того, кто пришёл туда первой. До 25.12.2026 двадцать боссов актов 2, 4 и 6 стояли на одном младшем."""
        world = {w['Id']: w for w in self.T.dat('WorldAreas')}
        seen = set()
        for slug, b in self.saved.items():
            for p in b['places']:
                flags = (world.get(p['zone']) or {}).get('QuestFlags')
                if flags:
                    seen.add(slug)
                    want = calc.grown(world[p['zone']]['AreaLevel'], [flags.count(f) for f in set(flags)])
                    self.assertEqual((p['levels'], b['levels']['list']), (want, want), slug)
                    self.assertTrue(all(set(a['levels']) == {str(L) for L in want} for a in b['attacks']), slug)
        self.assertGreaterEqual(len(seen), 25)

    def test_levels_of_trials_and_temple(self):
        """Края уровней ручного слоя — из таблиц игры: ключ этажа испытания Сехем (SanctumFloors.MinLevel), длина испытания
        Хаоса (UltimatumTrialLength: десятый раунд — с 75), храм Атзири (Incursion2TempleLevelPerCharacterLevel)."""
        world = [w['Id'] for w in self.T.dat('WorldAreas')]
        zones = self.manual['zones']
        floors = {world[f['Area']]: f['MinLevel'] for f in self.T.dat('SanctumFloors')}
        self.assertEqual({z: zones[z]['levels'][0] for z in floors if z in zones}, {z: lv for z, lv in floors.items() if z in zones})
        self.assertEqual(len([z for z in floors if z in zones]), 3)
        self.assertEqual(zones['G3_10']['levels'][0], self.T.world_areas()['G3_10']['area_level'])
        longest = max(self.T.dat('UltimatumTrialLength'), key=lambda x: x['Length'])
        master = next(b for b in self.saved.values() if any('TheTrialmaster' in i for i in b['ids']))
        self.assertEqual(master['levels']['list'][0], longest['MinAreaLevel'])
        top = max(x['AreaLevel'] for x in self.T.dat('Incursion2TempleLevelPerCharacterLevel'))
        temple = [b['levels']['list'] for b in self.saved.values() if b['section'] == 'temple']
        self.assertEqual({lv[-1] for lv in temple}, {top})
        keys = [b for b in self.saved.values() if b['section'] == 'trials']
        self.assertEqual({b['levels']['list'][-1] for b in keys}, {80})

    def test_numbers_as_on_poe2db(self):
        """Севира — по тому же правилу, что Арбитр пепла и Сосуд Кулемака, чьи числа раздел показывал и раньше."""
        for mid, (level, base, attacks, spells) in POE2DB.items():
            m = calc.Monster(self.T, 'Metadata/Monsters/' + mid)
            own = {x['id']: x for x in m.effects}
            for e, want in [(e, (base[0] * p / 100.0, base[1] * p / 100.0)) for e, p in attacks.items()] + list(spells.items()):
                p = m.piece(own[e], level)
                k = calc.SPELL_STRENGTH if e in spells else 1.0
                low, high = (sum(v[i] for v in p['types'].values()) for i in (0, 1))
                self.assertAlmostEqual((high - p['extra']) / k / want[1], 1, delta=0.006, msg='%s %s' % (mid, e))
                if not p['extra']:
                    self.assertAlmostEqual(low / k / want[0], 1, delta=0.006, msg='%s %s' % (mid, e))

    def test_rare_commanders(self):
        """Командиров лиги игра ставит на арену редкими монстрами: сопротивления — третье число столбца, а не последнее. Прочие боссы —
        уникальные, и такой пометки у них нет."""
        rare = {slug: b for slug, b in self.saved.items() if b.get('rarity')}
        self.assertEqual({b['rarity'] for b in rare.values()}, {'rare'})
        self.assertEqual({i for b in rare.values() for i in b['ids']}, {i for x in self.manual['placed'] if x.get('rarity') for i in x['ids']})
        for slug, b in self.saved.items():
            res = [self.T.resists(self.T.variety(i), b.get('rarity') or 'unique') for i in b['ids'] if self.T.variety(i)]
            self.assertEqual(b['resist'], (res[0] if all(r == res[0] for r in res) else None) if res else {}, slug)
        if VERSION == '1.0.1.2.2':
            self.assertEqual(len(rare), 11)
            bortol = self.T.variety(self.saved['bortol']['ids'][0])
            self.assertEqual([self.T.resists(bortol, r) for r in ('normal', 'magic', 'rare', 'unique')], [{'fire': n} for n in (15, 15, 20, 45)])
            self.assertEqual((self.T.resists(bortol), self.saved['bortol']['resist'], self.saved['skab']['resist']), ({'fire': 45}, {'fire': 20}, {'fire': 20}))

    def test_castles_on_the_maps_page(self):
        """Карта замка стоит под обычным биомом: на странице «Карты» и в программе биомов замков нет, второй «Травы» тоже."""
        rows = read(SRC / ('maps-%s.json' % VERSION))
        self.assertEqual(rows['same'], {'KaruiCastle': 'Grass', 'MarakethCastle': 'Desert', 'EzomyteCastle': 'Forest'})
        self.assertFalse(set(rows['same']) & ({b['id'] for b in rows['biomes']} | {b for r in rows['maps'] for b in r['biomes']}))
        for lists in (rows['biomes'], program()['biomes']):
            names = [json.dumps(b['name'], sort_keys=True) for b in lists]
            self.assertEqual(len(names), len(set(names)))

    @unittest.skipUnless(VERSION == '1.0.1.2.2', 'миссия — 1.0.1.2.2')
    def test_the_quest_map_has_a_biome(self):
        """«Осаждённая деревня»: на атлас её ставит задание, в таблице мест её нет. На странице «Карты» и в программе она — карта в лесу, а не
        «нет на атласе»."""
        code = 'Conquerors_Village_Offense_Endgame_Story'
        rows = read(SRC / ('maps-%s.json' % VERSION))['maps']
        self.assertEqual([(r['kind'], r['biomes'], [x['slug'] for x in r['bosses']]) for r in rows if code in r['codes']], [('map', ['Forest'], ['skab'])])
        self.assertEqual(program()['mapBiomes'][code], ['Forest'])


def program():
    """Файл ударов программы той же версии игры (catalog/data/<текущая>/bosses.json.gz) или None."""
    data = ROOT / 'catalog' / 'data'
    path = data / (data / 'current.txt').read_text(encoding='utf-8').strip() / 'bosses.json.gz'
    body = read(path) if path.is_file() else None
    return body if body and body['game'] == VERSION else None


@there
class ProgramTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.body = program()
        if cls.body is None:
            raise unittest.SkipTest('файл ударов программы — другой версии игры')
        cls.saved = read(SRC / ('calc-%s.json' % VERSION))['bosses']

    def test_the_program_has_the_same_bosses(self):
        """В программе те же боссы, что на сайте, с именем и местом на каждом языке; у каждого, у кого есть удары, есть и
        данные для времени боя."""
        self.assertEqual(sorted(self.body['bosses']), sorted(self.saved))
        langs = len(self.body['langs'])
        for slug, b in self.body['bosses'].items():
            self.assertTrue(len(b['name']) == langs and all(b['name']), slug)
            self.assertTrue(all(len(p['name']) == langs and all(p['name']) for p in b['places']), slug)
            self.assertEqual(bool(b['attacks']), bool(self.saved[slug]['attacks']), slug)
        data = ROOT / 'catalog' / 'data'
        damage = read(data / (data / 'current.txt').read_text(encoding='utf-8').strip() / 'damage.json.gz')
        self.assertEqual([s for s, b in self.body['bosses'].items() if b['attacks'] and any(i not in damage['bosses'] for i in b['ids'])], [])

    @unittest.skipUnless(VERSION == '1.0.1.2.2', 'числа — для 1.0.1.2.2')
    def test_sevira(self):
        """Севира: вершинный босс, своя арена, 80 уровень, после первой победы — 81 (поправка GGG 30.12.2026); самые большие числа — как
        на странице сайта."""
        b, ru = self.body['bosses']['sevira'], self.body['langs'].index('ru')
        self.assertEqual((b['section'], b['kind'], b['levels'], [p['zone'] for p in b['places']], b['name'][ru]),
                         ('pinnacle', 'repeat', [80, 81], ['Conquerors_Castle_Vampire_Arena'], 'Севира, суверен Сайласа'))
        top = {self.body['names'][a['n']][ru]: (a['lv']['80'][0], round(sum(a['lv']['80'][1].values()))) for a in b['attacks']}
        self.assertEqual(len(top), 9)
        self.assertEqual({n: top[n] for n in ('Луч, пьющий кровь', 'Кровоточащая земля', 'Отложенный укус')},
                         {'Луч, пьющий кровь': ('beam', 4105), 'Кровоточащая земля': ('hit', 2184), 'Отложенный укус': ('hit', 5047)})
        self.assertEqual(len(self.body['bosses']), 289)      # граф Жеонор и порочный волк — один босс (test_boss_phases)

    @unittest.skipUnless(VERSION == '1.0.1.2.2', 'числа — для 1.0.1.2.2')
    def test_kaho(self):
        """Кахо, падший вождь: ни полосы босса в таблицах, ни строки в таблице зон у него нет, поэтому до 26.12.2026 раздел о нём
        молчал. Страниц две — сюжет (акт 4, зона растёт с 47 до 53) и карта; удары одни."""
        ru, both = self.body['langs'].index('ru'), [self.body['bosses'][s] for s in ('kaho', 'kaho-the-fallen-chieftain')]
        self.assertEqual([(b['section'], b['levels'][0], b['levels'][-1], [p['zone'] for p in b['places']], b['page']) for b in both],
                         [('act4', 47, 53, ['Conquerors_Karui_Offence'], True),
                          ('maps', 65, 80, ['Conquerors_Karui_Offence_Endgame'], True)])
        self.assertEqual({b['name'][ru] for b in both}, {'Кахо, падший вождь'})
        names = [{self.body['names'][a['n']][ru]: round(sum(a['lv'][str(b['levels'][0])][1].values())) for a in b['attacks']} for b in both]
        self.assertEqual(names[0], {'Обычный удар': 350, 'Мощный удар по земле': 727, 'Обычный удар по земле': 420, 'Наскок': 490,
                                    'Разлом': 78, 'Взрыв метки': 78})
        self.assertEqual(list(names[1]), list(names[0]))

    @unittest.skipUnless(VERSION == '1.0.1.2.2', 'числа — для 1.0.1.2.2')
    def test_commanders(self):
        """Ещё четыре командира лиги и те, кто вместо них на картах: игра называет их в цели задания, а в таблицах они не боссы, и до 26.12.2026
        раздел о них молчал. Числа — верх разброса на первом уровне страницы."""
        ru, seen = self.body['langs'].index('ru'), {}
        for slug, section, first, zone, name, top in (
                ('bortol', 'act1', 7, 'Village_Offense', 'Бортол, предводитель рейдеров', (49, 59, 71, 78, 49)),
                ('tormund', 'act1', 5, 'ForestCamp', 'Тормунд, офицер авангарда', (31, 43, 38)),
                ('drakkan', 'act2', 20, 'Caravan', 'Драккан, фаридунский дехари', (112, 191, 161, 161)),
                ('tirox', 'act5', 58, 'EstateSiege', 'Тайрокс, командир каменитов', (509, 1019, 566, 849, 708, 1019, 916, 560)),
                ('rotgut', 'maps', 65, 'Village_Offense_Endgame', 'Брага, предводитель рейдеров', (637, 764, 983, 1044, 637)),
                ('skab', 'maps', 65, 'Village_Offense_Endgame_Story', 'Скаб, глава рейдеров', (637, 764, 983, 1044, 637)),
                ('wilfrid', 'maps', 65, 'ForestCamp_Endgame', 'Вилфрид, капитан полка', (484, 668, 581)),
                ('drakkan-faridun-dekhari', 'maps', 65, 'Caravan_Endgame', 'Драккан, фаридунский дехари', (637, 1089, 918, 918)),
                ('istol', 'maps', 65, 'EstateSiege_Endgame', 'Истоль, командир каменитов', (637, 1275, 708, 1063, 886, 1275, 1147, 701))):
            b = self.body['bosses'][slug]
            self.assertEqual((b['section'], b['levels'][0], b['levels'][-1], [p['zone'] for p in b['places']], b['name'][ru], b['page'], b['rarity']),
                             (section, first, 80 if section == 'maps' else first, ['Conquerors_' + zone], name, True, 'rare'), slug)
            self.assertEqual(tuple(round(sum(a['lv'][str(first)][1].values())) for a in b['attacks']), top, slug)
            seen[slug] = [self.body['names'][a['n']][ru] for a in b['attacks']]
        self.assertEqual(seen['bortol'], ['Обычный удар', 'Рубящий удар топором', 'Раскол', 'Наскок', 'Прыжок при появлении'])
        self.assertEqual(seen['tormund'], ['Обычный удар', 'Рывок', 'Широкий взмах'])
        self.assertEqual(seen['drakkan'], ['Обычный удар', 'Наскок', 'Рассечение справа', 'Рассечение слева'])
        self.assertEqual(seen['tirox'], ['Обычный удар', 'Прицельный выстрел', 'Стрела молнии', 'Ледяной отскок', 'Стена стрел молнии',
                                         'Выстрел молнией в прыжке', 'Взрыв ледяной стрелы', 'Разряд громоотвода'])
        for one, two in (('bortol', 'rotgut'), ('bortol', 'skab'), ('tormund', 'wilfrid'), ('drakkan', 'drakkan-faridun-dekhari'), ('tirox', 'istol')):
            self.assertEqual(seen[one], seen[two])


if __name__ == '__main__':
    unittest.main()
