# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Раздел «Боссы»: удары невидимых помощников, удары, которых в игре нет, и приёмы, которые урона не наносят.

Часть приёмов босс наносит не сам: его умение выпускает невидимого помощника, и бьёт помощник. До 25.12.2026 этих ударов
не было ни на сайте, ни в программе (у Зикоатля — лучей из голов, его самого частого приёма), зато стоял удар, от которого
разработчики отказались. Проверяется: кого выпускает умение (таблица клиента), чьей силой считается удар, его имя, куски,
перезарядка и красная метка, каким доказательством удар снимается со страницы и что сайт и программа показывают одно.
До 26.12.2026 атака помощника считалась силой босса, и числа были больше настоящих в 2,6–4,2 раза: помощник бьёт своей. Замеры
по записям боёв — в BLOWS.
Правила — work/site/tools/bosses/RULES.md: правило 9, «Удары невидимых помощников», «Удары, которых в игре нет», «Приёмы без урона».

Запуск: python -X utf8 -m unittest catalog.test_boss_helpers"""
import gzip
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'work' / 'site' / 'tools' / 'bosses'
SRC = ROOT / 'work' / 'site' / 'src' / 'bosses'


def load_tools():
    """marks.py (в нём calc и gamedata раздела). Имя gamedata есть и у программы (planner): на время загрузки её модуль
    убирается, потом он и пути поиска — как были, чтобы не задеть другие проверки того же прогона."""
    names, path = ('gamedata', 'biomes', 'calc', 'marks'), list(sys.path)
    held = {n: sys.modules.pop(n, None) for n in names}
    sys.path.insert(0, str(TOOLS))
    try:
        import marks
        return marks
    finally:
        sys.path[:] = path
        for n in names:
            sys.modules.pop(n, None)
            if held[n] is not None:
                sys.modules[n] = held[n]


marks = load_tools() if (TOOLS / 'marks.py').is_file() else None
calc = marks and marks.calc
VERSION = (SRC / 'current.txt').read_text(encoding='utf-8').strip() if (SRC / 'current.txt').is_file() else None
there = unittest.skipUnless(marks and VERSION, 'нет раздела «Боссы» рядом (work/site)')


def read(path):
    data = path.read_bytes()
    return json.loads((gzip.decompress(data) if path.suffix == '.gz' else data).decode('utf-8'))


# --- игра для проверки -----------------------------------------------------------------------------------------------
def attack(sid, *stats, cd=0, percent=100):
    """Умение-атака в виде calc.py: percent — сколько от урона монстра, cd — перезарядка в секундах."""
    level = {'actorLevel': 1, 'baseMultiplier': (percent - 100) * 100, 'float': {}, 'additional': {}, 'flags': []}
    return {'id': sid, 'skill': 'geometry_attack', 'name': None, 'types': ('Attack', 'Hit'), 'perLevel': [{'Cooldown': cd * 1000}],
            'sets': [{'implicit': list(stats or ('is_area_damage',)), 'constant': {}, 'levels': [level]}]}


def launch(sid, kind='move_daemon', cd=0):
    """Умение без урона: выпускает помощника (move_daemon) или играет анимацию приёма (empty_action_spell)."""
    level = {'actorLevel': 1, 'baseMultiplier': 0, 'float': {}, 'additional': {}, 'flags': []}
    return {'id': sid, 'skill': kind, 'name': None, 'types': ('Spell',), 'perLevel': [{'Cooldown': cd * 1000}],
            'sets': [{'implicit': [], 'constant': {}, 'levels': [level]}]}


class Game:
    """Таблицы игры для проверки. monsters — {монстр: (множитель, разброс, [умения])}, helpers — {умение: помощник},
    unplayed — {монстр: умения, действия которых у него нет}, red — умения с красной меткой, bodies — {монстр: статы урона из
    файла его тела}, summoned — монстры «призванного» вида: их атака — от MinionDamage, он здесь втрое больше Damage."""

    def __init__(self, monsters, helpers, unplayed=None, red=(), marks=True, bodies=None, summoned=()):
        self.monsters, self.helpers, self.lost, self.red, self.marks = monsters, helpers, unplayed or {}, set(red), marks
        self.bodies, self.summoned = bodies or {}, set(summoned)

    def variety(self, mid):
        if mid not in self.monsters:
            return None
        mult, spread, skills = self.monsters[mid]
        return {'DamageMultiplier': mult, 'spread': spread, 'GrantedEffects': [(mid, i) for i in range(len(skills))],
                'summoned': mid in self.summoned}

    def monster_type(self, v):
        return {'DamageSpread': v['spread'], 'IsSummoned': v['summoned']}

    def monster_stats(self, level):
        return {'Damage': 100 * level, 'MinionDamage': 300 * level, 'MoreElementalDamage': 0, 'MoreChaosDamage': 0}

    def effect(self, e):
        return self.monsters[e[0]][2][e[1]]

    def catalog_name(self, mid, _lang):
        return mid

    def helper(self, sid):
        return self.helpers.get(sid) if self.marks else None

    def unplayed(self, mid, sid):
        return self.marks and sid in self.lost.get(mid, ())

    def body(self, mid):
        return self.bodies.get(mid, {}) if self.marks else {}

    def mark(self, _mid, sid):
        return sid in self.red

    def shown(self, _mid, sid):
        return sid not in self.red

    def no_red(self, _mid):
        return not self.red

    def red_clips(self, _mid, sid=None):
        return {s for s in self.red if sid in (None, s)}


BOSS = 'Metadata/Monsters/Test/Golem'
TO_LIGHTNING = 'active_skill_base_physical_damage_%_to_convert_to_lightning'


def attacks(skills, helpers, others, manual=None, levels=(10, 20), strong=None, **game):
    """({ключ: удар}, счёт кусков) босса BOSS: множитель 200 %, разброс 20 %; helpers — {умение: помощник}, others —
    {помощник: его умения} (множитель 50 %, а назван в strong — оттуда; разброса нет)."""
    monsters = {BOSS: (200, 20, skills), **{mid: ((strong or {}).get(mid, 50), 0, xs) for mid, xs in others.items()}}
    got, _hand, held, count = calc.attacks_of(Game(monsters, helpers, **game), {'ids': [BOSS], 'levels': {'list': list(levels)}},
                                              manual or {})
    return {a['key']: a for a in got + held}, count


@there
class TableTest(unittest.TestCase):
    """Кого выпускает умение — таблица клиента MoveDaemon."""

    @staticmethod
    def file(*rows, width=40):
        """Файл таблицы: число строк, строки (ключ, прочее, ссылка на монстра с 24-го байта, прочее), конец."""
        body = b''.join((key.to_bytes(4, 'little') + bytes(20) + (b'\xfe' * 8 if ref is None else ref.to_bytes(8, 'little'))
                         ).ljust(width, b'\x01') for key, ref in rows)
        return len(rows).to_bytes(4, 'little') + body + b'\xbb' * 8

    def test_the_key_is_a_column_not_the_row(self):
        """Ключ строки — первый столбец: номер строки ему не равен (на 1.0.1.2.2 с SkillID 1055 они расходятся на два)."""
        raw = self.file((1000, 7), (1001, None), (1004, 9))
        self.assertEqual(marks.launch_table(raw, [7, None, 9], 24, marks.DAEMONS), {1000: 7, 1004: 9})

    def test_another_file_stops(self):
        """Ссылки не те, что в выгрузке таблиц, или ключ повторился — файл устроен иначе: стоп с именем таблицы."""
        raw = self.file((1000, 7), (1001, 8))
        for bad, seen in ((raw, [7, 9]), (raw, [7]), (self.file((1000, 7), (1000, 8)), [7, 8])):
            with self.assertRaisesRegex(SystemExit, 'movedaemon'):
                marks.launch_table(bad, seen, 24, marks.DAEMONS)

    def test_what_the_body_cannot_play(self):
        """Действия умения нет в файле действий этого монстра — у каждого монстра своё; умение без действия не в счёт."""
        class Client:
            @staticmethod
            def acts(path):
                return {'boss.act': {'Slam': {}}, 'wolf.act': {'Slam': {}, 'SpellNova': {}}}[path]
        skills = [('A', 'melee', 'Slam'), ('B', 'empty_action_spell', 'SpellNova'), ('C', 'geometry_spell', None)]
        self.assertEqual(marks.unplayed(Client, {'Boss': ('boss.act', 'b.ao'), 'Wolf': ('wolf.act', 'w.ao')}, lambda _mid: skills),
                         {'Boss': {'B': 'SpellNova'}, 'Wolf': {}})

    def test_no_table_stops_the_calc(self):
        """Таблицы помощников нет, босс новее её или она записана до статов тел — расчёт останавливается и называет команду, а не
        молчит об ударах; --no-marks (только проба) — помощников, снятых ударов и статов тел нет."""
        def tables(aids, read=True):
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp) / 'work' / 'bestiary' / 'gamedata' / '9.9'
                folder.mkdir(parents=True)
                for name, data in (('MonsterVarieties', []), ('Helpers', aids)):
                    if data is not None:
                        (folder / (name + '.json.gz')).write_bytes(gzip.compress(json.dumps(data).encode('utf-8')))
                T = calc.Tables('9.9', tmp, marks=read)
                T.helper('MDFan')               # файл читается при первом вопросе — пока папка есть
                return T
        table = {'helpers': {'MDFan': 'Helper'}, 'unplayed': {'Boss': {'EASCombo': 'SpellNova'}}}
        T = tables(dict(table, bodies={'Boss': {'damage_+%': 35}}))
        self.assertEqual((T.helper('MDFan'), T.helper('MDOther')), ('Helper', None))
        self.assertEqual((T.unplayed('Boss', 'EASCombo'), T.unplayed('Boss', 'MDFan')), (True, False))
        self.assertEqual(T.body('Boss'), {'damage_+%': 35})
        for ask in (lambda: T.unplayed('NewBoss', 'EASCombo'), lambda: T.body('NewBoss'), lambda: tables(table).body('NewBoss')):
            with self.assertRaisesRegex(SystemExit, 'NewBoss.*marks.py'):
                ask()
        with self.assertRaisesRegex(SystemExit, 'помощник.*marks.py .*--version 9.9'):
            tables(None)
        blind = tables(None, read=False)
        self.assertEqual((blind.helper('MDFan'), blind.unplayed('NewBoss', 'EASCombo'), blind.body('NewBoss')), (None, False, {}))


@there
class HitTest(unittest.TestCase):
    """Удар помощника стоит среди ударов босса: число — его силы, имя, куски, перезарядка, ответы «Что спасает»."""

    def test_the_strength_is_its_own(self):
        """У атаки помощника множитель и разброс — его, а не босса, на каждом уровне (RULES.md, правило 9: замеры — BLOWS). Чары
        помощника — test_boss_strength.py."""
        got, count = attacks([launch('MDGolemFan')], {'MDGolemFan': 'Head'}, {'Head': [attack('GAGolemRay')]})
        self.assertEqual(list(got), ['ray'])
        self.assertEqual({lv: e['types'] for lv, e in got['ray']['levels'].items()},
                         {'10': {'physical': [500, 500]}, '20': {'physical': [1000, 1000]}})
        self.assertEqual(got['ray']['helpers'], {'GAGolemRay': ['MDGolemFan']})
        self.assertEqual((count['placed'], count['silent'], count['unplaced']), (2, 0, []))

    def test_a_summoned_helper(self):
        """«Призванный» вид: атака — от MinionDamage, своим же множителем; чары и урон в секунду те же, что у любого. Пометка на виде
        самого помощника: у босса и у другого помощника всё по-прежнему."""
        pool = attack('GSGolemPool')
        pool['types'] = ('Spell',)
        pool['sets'][0]['levels'][0]['float'] = {'base_physical_damage_to_deal_per_minute': 6000}
        pool['sets'][0].update(baseEff=1, incEff=0, dmgIncEff=0)
        kit = ([attack('GAGolemSlam'), launch('MDGolemFan'), launch('MDGolemWall')], {'MDGolemFan': 'Head', 'MDGolemWall': 'Eye'},
               {'Head': [attack('GAGolemRay'), pool], 'Eye': [attack('GAGolemBeam')]})
        plain, now = attacks(*kit)[0], attacks(*kit, summoned=['Head'])[0]
        self.assertEqual({k for k in now if now[k] != plain[k]}, {'ray'})
        self.assertEqual([got['ray']['levels']['10']['types'] for got in (plain, now)],
                         [{'physical': [500, 500]}, {'physical': [1500, 1500]}])

    def test_one_skill_of_two_helpers(self):
        """Одно умение у двух помощников разной силы — удар один, и число его — того, кто бьёт сильнее, в каком бы порядке они ни шли."""
        starts, sent = [launch('MDGolemFan'), launch('MDGolemWall')], {'MDGolemFan': 'Head', 'MDGolemWall': 'Eye'}
        heads = {'Head': [attack('GAGolemRay')], 'Eye': [attack('GAGolemRay')]}
        for strong in ({'Head': 80}, {'Eye': 80}):
            got, _count = attacks(starts, sent, heads, strong=strong)
            self.assertEqual((list(got), got['ray']['levels']['10']['types'], got['ray']['helpers']),
                             (['ray'], {'physical': [800, 800]}, {'GAGolemRay': ['MDGolemFan', 'MDGolemWall']}), strong)

    def test_one_hit_of_several_techniques(self):
        """Одно умение помощника у разных приёмов — один удар: запуски — его куски, перезарядка — наименьшая из них, а есть
        запуск без перезарядки — её нет."""
        starts = [launch('MDGolemFanLeft', cd=11), launch('MDGolemWall', cd=8)]
        sent = {'MDGolemFanLeft': 'Head', 'MDGolemWall': 'Eye', 'MDGolemCross': 'Head'}
        heads = {'Head': [attack('GAGolemRay')], 'Eye': [attack('GAGolemRay')]}
        got, _count = attacks(starts, sent, heads)
        self.assertEqual((got['ray']['cd'], sorted(got['ray']['pieces'])), (8, ['GAGolemRay', 'MDGolemFanLeft', 'MDGolemWall']))
        got, count = attacks(starts + [launch('MDGolemCross')], sent, heads)
        self.assertEqual((list(got), got['ray']['cd'], count['silent']), (['ray'], 0, 0))

    def test_a_piece_of_the_same_technique(self):
        """Приём бьёт и сам, и помощником: удар один, перезарядка — как у остальных, наибольшая из кусков."""
        got, _count = attacks([attack('GAGolemVomit', percent=20), launch('MDGolemVomit', cd=6)], {'MDGolemVomit': 'Ball'},
                              {'Ball': [attack('GAGolemVomitBall')]})
        self.assertEqual((list(got), got['vomit']['cd']), (['vomit'], 6))
        self.assertEqual(got['vomit']['levels']['10']['types'], {'physical': [500, 500]})        # наибольший кусок — помощника
        self.assertEqual(set(got['vomit']['pieces']), {'GAGolemVomit', 'MDGolemVomit', 'GAGolemVomitBall'})
        # своего урона у приёма нет — удар тот же, и зовётся он приёмом, а не умением помощника
        got, _count = attacks([launch('MDGolemVomit', cd=6)], {'MDGolemVomit': 'Ball'}, {'Ball': [attack('GAGolemVomitBall')]})
        self.assertEqual({k: (a['pieces'], a['cd']) for k, a in got.items()}, {'vomit': (['MDGolemVomit', 'GAGolemVomitBall'], 6)})

    def test_a_piece_of_another_damage_is_its_own_hit(self):
        """Помощника выпускает сам приём, слова те же, а бьёт он другим: удар отдельный, приём остаётся как был. Число удара —
        наибольший кусок, и молния помощника вытеснила бы физическую бурю (Яманра, Чудовище)."""
        storm = [attack('GAGolemStorm', percent=50), launch('MDGolemStorm', cd=40)]
        plain = attacks(storm, {}, {})[0]['storm']
        bolt = attack('GAGolemStormContact', 'is_area_damage', TO_LIGHTNING)
        for name, part in {'другой тип': {TO_LIGHTNING: 100}, 'ещё один тип': {TO_LIGHTNING: 40}}.items():
            bolt['sets'][0]['constant'] = part
            got, count = attacks(storm, {'MDGolemStorm': 'Ball'}, {'Ball': [bolt]})
            self.assertEqual((sorted(got), got['storm'], count['unplaced']), (['storm', 'storm-contact'], plain, []), name)
            self.assertEqual(got['storm-contact']['cd'], 40, name)         # запуск — у приёма, а перезарядка — и у удара помощника
        # то же слово целиком, без «Contact»: своя карточка и тогда; к другому помощнику того же приёма — по тому же правилу
        pool = {'Ball': [dict(bolt, id='GAGolemStorm2')], 'Eye': [attack('GAGolemRay')], 'Cross': [dict(bolt, id='GAGolemRayFar')]}
        got, _count = attacks(storm + [launch('MDGolemFan'), launch('MDGolemWall')],
                              {'MDGolemStorm': 'Ball', 'MDGolemFan': 'Eye', 'MDGolemWall': 'Cross'}, pool)
        self.assertEqual(sorted(got), ['ray', 'ray-daemon', 'storm', 'storm-daemon'])
        self.assertEqual([got[k]['levels']['10']['types'].keys() for k in ('storm', 'ray')], [{'physical'}] * 2)

    def test_a_pool_is_not_a_part_of_a_blow(self):
        """Типы те же, но помощник оставляет урон в секунду, а приём бьёт: «в секунду» не подменяет число удара."""
        pool = attack('GAGolemSlamPool')
        pool['sets'][0]['levels'][0]['float'] = {'base_physical_damage_to_deal_per_minute': 1e6}
        pool['sets'][0].update(baseEff=1, incEff=0, dmgIncEff=0)
        slam = [attack('GAGolemSlam', percent=50), launch('MDGolemSlam')]
        got, _count = attacks(slam, {'MDGolemSlam': 'Pool'}, {'Pool': [pool]})
        self.assertEqual({k: a['levels']['10']['how'] for k, a in got.items()}, {'slam': 'hit', 'slam-pool': 'dot'})
        self.assertEqual(got['slam'], attacks(slam, {}, {})[0]['slam'])

    def test_own_hits_are_gathered_first(self):
        """Свои удары босса собраны так, как если бы помощников не было: ключ, имя и куски прежнего удара — те же, хотя слова
        умения помощника к запуску ближе, чем слова своего."""
        own = [launch('MDGolemVomitBall'), attack('GAGolemVomitBallPop')]
        bolt = attack('GAGolemVomitBall')
        bolt['sets'][0]['constant'] = {TO_LIGHTNING: 100}
        got, _count = attacks(own, {'MDGolemVomitBall': 'Ball'}, {'Ball': [bolt]})
        self.assertEqual(sorted(got), ['vomit-ball', 'vomit-ball-daemon'])
        self.assertEqual(got['vomit-ball'], attacks(own, {}, {})[0]['vomit-ball'])

    def test_the_same_word_is_not_the_same_hit(self):
        """Умение помощника зовётся как приём босса, а выпускает помощника другой приём (кузни: «Раскол» и волны лавы от
        боевого клича) — удары разные, и прежний удар не меняется."""
        own = [attack('GAGolemSunder', cd=5), launch('MDGolemWarcry', cd=20)]
        plain = attacks(own[:1], {}, {})[0]['sunder']
        for word, key in (('Sunder', 'sunder-daemon'), ('SunderDamage', 'sunder-damage')):
            got, _count = attacks(own, {'MDGolemWarcry': 'Lava'}, {'Lava': [attack('GSGolem' + word)]})
            self.assertEqual(sorted(got), sorted(['sunder', key]))
            self.assertEqual((got['sunder'], got[key]['cd']), (plain, 20))

    def test_a_helper_of_a_helper(self):
        """Помощник выпускает помощника (золотая лава): запуск — умение самого босса; круг из помощников — не бесконечность."""
        own = [launch('MDGolemCrush', cd=9)]
        got, _count = attacks(own, {'MDGolemCrush': 'Lava', 'MDLavaEdge': 'Edge'},
                              {'Lava': [launch('MDLavaEdge')], 'Edge': [attack('GSGolemWave'), launch('MDLavaEdge')]})
        self.assertEqual((got['wave']['helpers'], got['wave']['cd']), ({'GSGolemWave': ['MDGolemCrush']}, 9))
        self.assertEqual(got['wave']['pieces'], ['GSGolemWave', 'MDGolemCrush'])

    def test_a_launch_that_stays_in_its_own_hit(self):
        """Приём бьёт и сам, а помощник — ударом под другим именем: карточек две, запуск остаётся в своей, а перезарядка и
        красная вспышка его анимации — и у удара помощника."""
        own = [attack('GAGolemRoar'), launch('MDGolemRoar', cd=7)], {'MDGolemRoar': 'Spark'}, {'Spark': [attack('GAGolemSpark')]}
        calm, red = attacks(*own)[0], attacks(*own, red=['MDGolemRoar'])[0]
        self.assertEqual({k: (a['pieces'], a['cd']) for k, a in calm.items()},
                         {'roar': (['GAGolemRoar', 'MDGolemRoar'], 7), 'spark': (['GAGolemSpark'], 7)})
        self.assertEqual([[got[k]['def'] for k in ('roar', 'spark')] for got in (calm, red)], [[[1, 1, 0]] * 2, [[0, 0, 0]] * 2])
        # у босса есть вспышка, про которую не найдено, чья она: анимация удара помощника — у запуска, и блок не обещан ни там, ни там
        whose = attacks(own[0] + [launch('MDGolemGhost')], *own[1:], red=['MDGolemGhost'])[0]
        self.assertEqual([whose[k]['def'] for k in ('roar', 'spark')], [[None, None, 0]] * 2)

    def test_what_is_not_a_hit(self):
        """Помощник без урона, умение без помощника в таблице и умение, которое есть у самого босса, карточек не прибавляют."""
        ray = attack('GAGolemRay')
        plain = attacks([ray], {}, {})[0]
        got, count = attacks([ray, launch('MDGolemFan'), launch('MDGolemPush'), launch('MDGolemLost')],
                             {'MDGolemFan': 'Head', 'MDGolemPush': 'Push'},
                             {'Head': [ray], 'Push': [launch('EASPush', 'empty_action_spell')]})
        self.assertEqual((got, count['silent'], count['unplaced']), (plain, 3, []))
        wave = {'Head': [attack('GAGolemWave')]}
        self.assertEqual(attacks([ray, launch('MDGolemFan')], {'MDGolemFan': 'Head'}, wave, marks=False)[0], plain)     # --no-marks

    def test_the_red_flash_is_on_the_launch(self):
        """Красная вспышка горит на анимации босса — на запуске: удар помощника с ней не блокируется и не уклоняется."""
        fan = ([launch('MDGolemFan'), launch('MDGolemWall')], {'MDGolemFan': 'Head', 'MDGolemWall': 'Eye'},
               {'Head': [attack('GAGolemRay')], 'Eye': [attack('GAGolemWave')]})
        calm, red = attacks(*fan)[0], attacks(*fan, red=['MDGolemFan'])[0]
        self.assertEqual([calm[k]['def'] for k in ('ray', 'wave')], [[1, 1, 0]] * 2)
        self.assertEqual([red[k]['def'] for k in ('ray', 'wave')], [[0, 0, 0], [1, 1, 0]])


@there
class GoneTest(unittest.TestCase):
    """Удар, которого в игре нет: снимается ручным слоем и только пока файлы игры это подтверждают."""

    OWN = [launch('EASGolemCombo', 'empty_action_spell'), launch('MDGolemComboLeft'), attack('GAGolemCombo'),
           attack('GAGolemSlam')]
    SENT = {'MDGolemComboLeft': 'Head'}, {'Head': [attack('GAGolemRay')]}
    MANUAL = {'gone': [{'ids': [BOSS], 'launch': ['EASGolemCombo'], 'why': '…', 'seen': '…',
                        'pieces': ['EASGolemCombo', 'MDGolemComboLeft', 'GAGolemCombo']}]}

    def test_it_is_off_the_page(self):
        """Кусков приёма нет ни в ударах, ни в счёте «никуда» — они названы отдельно; его запуски никого не выпускают."""
        got, count = attacks(self.OWN, *self.SENT, self.MANUAL, unplayed={BOSS: ['EASGolemCombo']})
        self.assertEqual(sorted(got), ['slam'])
        self.assertEqual((count['gone'], count['back'], count['unplaced']),
                         (['EASGolemCombo', 'MDGolemComboLeft', 'GAGolemCombo'], [], []))

    def test_the_game_brought_it_back(self):
        """Действие запуска в файлах есть — удар на странице, что бы ни говорил ручной слой, и расчёт называет запись."""
        got, count = attacks(self.OWN, *self.SENT, self.MANUAL)
        self.assertEqual((sorted(got), count['gone'], count['back']), (['combo', 'ray', 'slam'], [], self.MANUAL['gone']))

    def test_files_alone_do_not_take_it_away(self):
        """Действия запуска нет, а ручной слой молчит (записей боёв нет) — удар остаётся, и расчёт называет его."""
        got, count = attacks(self.OWN, *self.SENT, unplayed={BOSS: ['EASGolemCombo', 'GAGolemSlam']})
        self.assertEqual((sorted(got), count['gone']), (['combo', 'ray', 'slam'], []))
        self.assertEqual(count['mute'], [('combo', ['EASGolemCombo'])])
        # чужая запись — не про этого босса
        other = {'gone': [dict(self.MANUAL['gone'][0], ids=['Metadata/Monsters/Test/Other'])]}
        got, _count = attacks(self.OWN, *self.SENT, other, unplayed={BOSS: ['EASGolemCombo']})
        self.assertEqual(sorted(got), ['combo', 'ray', 'slam'])


@there
class HandTest(unittest.TestCase):
    """Умение стоит в списке самого босса, а бьёт им его помощник (дух, шар, рука) — ручной слой, hands: число помощника."""

    OWN = [attack('GAGolemSlam', cd=4), attack('GAGolemGhostSlash', cd=7), launch('MDGolemFan')]
    SENT = {'MDGolemFan': 'Head'}
    KIT = {'Ghost': [attack('GAGolemGhostSlash')], 'Head': [attack('GAGolemRay')]}

    @staticmethod
    def manual(who='Ghost', pieces=('GAGolemGhostSlash',), ids=(BOSS,), **more):
        return dict({'hands': [{'ids': list(ids), 'who': who, 'pieces': list(pieces), 'why': '…', 'seen': '…'}]}, **more)

    def test_only_the_number_is_of_the_helper(self):
        """Карточка прежняя — ключ, имя, куски, перезарядка, место; число — помощника, на каждом уровне. Прочие удары те же."""
        plain, _count = attacks(self.OWN, self.SENT, self.KIT)
        got, count = attacks(self.OWN, self.SENT, self.KIT, self.manual())
        self.assertEqual((list(got), {k for k in got if got[k] != plain[k]}), (list(plain), {'ghost-slash'}))
        mine, was = got['ghost-slash'], plain['ghost-slash']
        self.assertEqual({k for k in mine if mine[k] != was[k]}, {'levels'})
        self.assertEqual({lv: (e['types'], was['levels'][lv]['types']) for lv, e in mine['levels'].items()},
                         {'10': ({'physical': [500, 500]}, {'physical': [1600, 2400]}),
                          '20': ({'physical': [1000, 1000]}, {'physical': [3200, 4800]})})
        self.assertEqual((count['hands'], count['lost'], count['unplaced']), ([('GAGolemGhostSlash', 'Ghost')], [], []))
        # запись о другом боссе — не про этого
        self.assertEqual(attacks(self.OWN, self.SENT, self.KIT, self.manual(ids=['Other']))[0], plain)

    def test_a_summoned_hand(self):
        """Рука «призванного» вида — от MinionDamage (Бодах)."""
        got, _count = attacks(self.OWN, self.SENT, self.KIT, self.manual(), summoned=['Ghost'])
        self.assertEqual(got['ghost-slash']['levels']['10']['types'], {'physical': [1500, 1500]})

    def test_the_game_has_changed(self):
        """Помощника или его умения в таблицах больше нет (или умения нет у босса) — число прежнее, босса, и запись названа."""
        plain, _count = attacks(self.OWN, self.SENT, self.KIT)
        for manual, lack in ((self.manual(who='Gone'), ['GAGolemGhostSlash']), (self.manual(pieces=['GAGolemSlam']), ['GAGolemSlam']),
                             (self.manual(pieces=['GAGolemOld']), ['GAGolemOld'])):
            got, count = attacks(self.OWN, self.SENT, self.KIT, manual)
            self.assertEqual((got, count['lost'], count['hands']), (plain, [(manual['hands'][0]['who'], lack)], []))

    def test_a_silent_skill_is_an_error(self):
        """Прочее ранящее умение помощника, о котором не сказано, — как кусок без места; оно же в записи сцены о нём, в ударе или в
        not, — нет."""
        kit = dict(self.KIT, Ghost=self.KIT['Ghost'] + [attack('GAGhostKick')])
        self.assertEqual(attacks(self.OWN, self.SENT, kit, self.manual())[1]['unplaced'], ['GAGhostKick'])
        row = {'ids': [BOSS], 'who': 'Ghost', 'why': '…', 'seen': '…', 'hits': [{'name': 'Kick', 'pieces': ['GAGhostKick']}]}
        got, count = attacks(self.OWN, self.SENT, kit, self.manual(scene=[row]))
        self.assertEqual((sorted(got), count['unplaced']), (['ghost-slash', 'kick', 'ray', 'slam'], []))
        far = dict(kit, Ghost=kit['Ghost'] + [attack('GAGhostRoar')])
        self.assertEqual(attacks(self.OWN, self.SENT, far, self.manual(scene=[dict(row, **{'not': {'GAGhostRoar': 'в бою нет'}})]))[1]
                         ['unplaced'], [])


@there
class HarmlessTest(unittest.TestCase):
    """Приём с множителем атаки, который урона не наносит (плавник Великой белой туши), — ручной слой, harmless."""

    OWN = [attack('GAGolemSlam'), attack('EAAGolemFin'), attack('GAGolemRay')]
    MANUAL = {'harmless': [{'ids': [BOSS], 'pieces': ['EAAGolemFin'], 'why': '…', 'seen': '…'}]}

    def test_it_is_off_the_page(self):
        """Карточки нет, кусок назван отдельно, а не потерян; прочие удары — те же. Чужая запись — не про этого босса."""
        plain, _count = attacks(self.OWN, {}, {})
        got, count = attacks(self.OWN, {}, {}, self.MANUAL)
        self.assertEqual(got, {k: a for k, a in plain.items() if k != 'fin'})
        self.assertEqual((count['harmless'], count['unplaced'], count['lost']), (['EAAGolemFin'], [], []))
        other = {'harmless': [dict(self.MANUAL['harmless'][0], ids=['Other'])]}
        self.assertEqual(attacks(self.OWN, {}, {}, other)[0], plain)

    def test_the_game_has_changed(self):
        """Умения из записи у босса больше нет — запись названа."""
        got, count = attacks(self.OWN[::2], {}, {}, self.MANUAL)
        self.assertEqual((sorted(got), count['harmless'], count['lost']), (['ray', 'slam'], [], [(BOSS, ['EAAGolemFin'])]))


def cards(b):
    """Все карточки босса сохранённого расчёта: удары с числом и «Другие приёмы»."""
    return b['attacks'] + b['others']


# босс: (ключ удара, уровень, {тип: верх разброса}, перезарядка) — 1.0.1.2.2, верх кампании и карт
KNOWN = {'zicoatl': ('laser-impacts', 38, {'lightning': 102}, 0), 'tetzcatl': ('laser-impacts', 80, {'lightning': 1368}, 0),
         'menmek': ('laser-impacts', 81, {'lightning': 1408}, 0),
         'captain-hartlin': ('wave', 52, {'physical': 10, 'cold': 47}, None),
         'caelus': ('tracking-sword', 56, {'physical': 106}, 20), 'vermin-lord': ('vomit', 55, {'physical': 306}, None), 'jikatzi': ('pool', 38, {'physical': 126}, 15.5),
         'mektul': ('sunder-damage', 41, {'fire': 12}, None),
         'jamanra-the-abomination-map': ('obsidian-storm-contact-damage', 80, {'physical': 30, 'lightning': 285}, 40)}
# умения из списка босса, которыми бьёт помощник (hands): (ключ удара, уровень, {тип: верх разброса}, число попаданий)
HANDS = {'balbala': [('clone-melee', 19, {'physical': 21}, None), ('clone-knife-throw', 19, {'physical': 30}, None)],
         'pirasha': [('clone-melee', 65, {'physical': 125}, None), ('clone-knife-throw', 65, {'physical': 178}, None)],
         'zicoatl': [('ball-lasers', 38, {'lightning': 71}, None)], 'tetzcatl': [('ball-lasers', 65, {'lightning': 180}, None)],
         'menmek': [('ball-lasers', 10, {'lightning': 16}, None)],
         'bodach': [('shadow-arm-vacuum-knockdown', 79, {'physical': 1767}, 2)]}
# Удары помощников на записях боёв 1.0 (RULES.md, правило 9): босс, помощник, умение, уровень, сколько снято — наименьшее и наибольшее
# (у двух рук Бодаха — на одну), какая доля доходит до этого героя — наименьшая и наибольшая, и что исключено: сила босса ('boss') или, у
# «призванных», столбец Damage ('damage')
BLOWS = (
    # волна: холод при 75% — самое большее сопротивление; физической части — не больше половины брони
    ('captain-hartlin', 'CaptainRothBossWave', 'GSCaptainRothWaveDamage', 47, (11, 21), (.25, 1), 'boss'),          # ykhfvQI4sBI
    # пушки: одиночный выстрел босса тем же ядром (573–859) снял с тех же героев 417 и 323: до них доходит от 38 до 73 %
    ('captain-hartlin', 'CaptainRothBossCannon', 'GACaptainRothGhostCannonImpact', 47, (81, 125), (323 / 859, 417 / 573), 'boss'),
    # дух: броня не больше 752 (удары самой Балбалы, 71–106, сняли 42–62) — от удара на 14 остаётся 16 %, от удара на 50 — 40 %
    ('balbala', 'BalbalaClone_', 'BalbalaCloneMelee', 19, (10, 12), ('armour', 752), 'boss'),                       # 9nf9DYTEgb8
    # луч шара: «Лучи от стен к шару» (136–408) сняли с того же героя 235 — сопротивление молнии не больше 42 %
    ('zicoatl', 'MDVaalBossStatueBallLightning', 'TBVaalStatueBossBallLasers', 38, (31, 32), (.58, 1), 'boss'),     # 53hZBSTpM9s
    # шар рвоты: пять ступеней по +10 % на герое, брони не больше 275 («Рвота вплотную», 187–281, сняла 210 и 256). Снято 46, 46, 58 и
    # критическим 79 (×1,3)
    ('vermin-lord', 'MDRatKingVomit', 'GARatVomitBallTravel', 55, (46 / 1.5, 79 / 1.5 / 1.3), ('armour', 275), 'boss'),      # uD3h7jeDtFQ
    # двойники в рывке: броня героини около 665 (три других удара того же боя)
    ('odyg', 'HarbourGuardBossChargeClone', 'GAHarborBossChargeStomp', 54, (174, 221), ('armour', 665), 'damage'),  # GcYmV0eB8jQ
    # рука тьмы: первый удар — в щит, конец «Затягивания» — две руки разом, 3 088 по героине без брони
    ('bodach', 'RitualWendigoDarknessArm', 'GARitualWendigoBossShadowArmIntroSlam', 79, (92, 92), (.9, 1), 'damage'),       # crU4U5-69gU
    ('bodach', 'RitualWendigoDarknessArm', 'GARitualWendigoBossShadowArmVacuumKnockdown', 79, (1544, 1544), (.9, 1), 'damage'),
)


@there
class PageTest(unittest.TestCase):
    """Сохранённый расчёт сайта и файл ударов программы — таблицы игры не нужны."""

    @classmethod
    def setUpClass(cls):
        cls.saved = read(SRC / ('calc-%s.json' % VERSION))['bosses']

    @unittest.skipUnless(VERSION == '1.0.1.2.2', 'числа — для 1.0.1.2.2')
    def test_known_hits(self):
        """Лучи статуй, волна Хартлина, меч Келуса, рвота Повелителя грызунов, шипы Джикатзи, лава Мектула, сфера Яманры-Чудовища —
        числа и перезарядка."""
        for slug, (key, level, types, cd) in KNOWN.items():
            a = {a['key']: a for a in self.saved[slug]['attacks']}[key]
            self.assertEqual({t: round(hi) for t, (_lo, hi) in a['levels'][str(level)]['types'].items()}, types, slug)
            if cd is not None:
                self.assertEqual(a['cd'], cd, slug)
        for slug in ('zicoatl', 'tetzcatl', 'menmek'):
            self.assertNotIn('combo', [a['key'] for a in cards(self.saved[slug])], slug)
        storm = {a['key']: a for a in self.saved['jamanra-the-abomination-map']['attacks']}['obsidian-storm']['levels']['80']
        self.assertEqual({t: round(hi) for t, (_lo, hi) in storm['types'].items()}, {'physical': 801})     # а не молния сферы

    @unittest.skipUnless(VERSION == '1.0.1.2.2', 'числа — для 1.0.1.2.2')
    def test_known_hands(self):
        """Дух Балбалы и Пирасхи, шары статуй, руки Бодаха — их силой; «Призрачная пушка» Хартлина — по-прежнему силой босса. Плавника
        Великой белой туши и Песчаного охотника среди ударов нет."""
        for slug, rows in HANDS.items():
            page = {a['key']: a for a in self.saved[slug]['attacks']}
            for key, level, types, hits in rows:
                a = page[key]
                self.assertEqual({t: round(hi) for t, (_lo, hi) in a['levels'][str(level)]['types'].items()}, types, (slug, key))
                self.assertEqual(a.get('hits'), hits, (slug, key))
        shot = {a['key']: a for a in self.saved['captain-hartlin']['attacks']}['ghost-cannon']['levels']['47']
        self.assertEqual({t: round(hi) for t, (_lo, hi) in shot['types'].items()}, {'physical': 396, 'fire': 463})
        for slug in ('great-white-one', 'sandstrider'):
            self.assertEqual([a['key'] for a in cards(self.saved[slug]) if 'burrowed-fin' in a['key']], [], slug)

    def test_the_program_shows_the_same(self):
        """У программы те же удары и числа, что на сайте, у каждого босса; имена новых ударов — на каждом языке."""
        data = ROOT / 'catalog' / 'data'
        body = read(data / (data / 'current.txt').read_text(encoding='utf-8').strip() / 'bosses.json.gz')
        if body['game'] != VERSION:
            self.skipTest('файл ударов программы — другой версии игры')

        def rows(b):
            return {a['key']: {lv: {t: v[1] for t, v in e['types'].items()} for lv, e in a['levels'].items()}
                    for a in b['attacks'] if not any(e.get('rules') or e.get('doubt') for e in a['levels'].values())}
        # луч чаще трёх раз в секунду у программы — за секунду (build_bosses.py, OFTEN): сверяется за попадание
        once = lambda e, rate: {t: round(v * rate, 1) for t, v in e[1].items()} if e[0] == 'often' else e[1]
        for slug, b in self.saved.items():
            mine, rate = body['bosses'][slug]['attacks'], {a['key']: a.get('rate') for a in b['attacks']}
            self.assertEqual({a['key']: {lv: once(e, rate[a['key']]) for lv, e in a['lv'].items()} for a in mine}, rows(b), slug)
            names = {a['key']: body['names'][a['n']] for a in mine}
            for a in b['attacks']:
                if a.get('helpers') and a['key'] in names:
                    self.assertTrue(len(names[a['key']]) == len(body['langs']) and all(names[a['key']]), (slug, a['key']))


@there
class SavedTest(unittest.TestCase):
    """Сохранённый расчёт сайта — против таблиц игры той же версии (они есть только у автора)."""

    @classmethod
    def setUpClass(cls):
        if not (ROOT / 'work' / 'bestiary' / 'gamedata' / VERSION).is_dir():
            raise unittest.SkipTest('нет таблиц игры %s (work/bestiary/gamedata)' % VERSION)
        cls.T = calc.Tables(VERSION, ROOT)
        cls.manual = read(SRC / 'manual.json')
        cls.saved = read(SRC / ('calc-%s.json' % VERSION))['bosses']
        cls.monsters = {slug: [calc.Monster(cls.T, i) for i in b['ids'] if cls.T.variety(i)] for slug, b in cls.saved.items()}

    def test_every_hit_of_a_helper_is_on_the_page(self):
        """Главное: что наносит урон у помощника босса, стоит в ударе на странице этого босса — или у приёма, которого в игре
        нет. Упало — в игре появился новый помощник, а пересчёта не было."""
        lost, bosses = [], set()
        for slug, b in self.saved.items():
            shown = {p for a in cards(b) for p in a['pieces']}
            for mon in self.monsters[slug]:
                dead, back = calc.gone_of(self.T, mon, self.manual)
                self.assertEqual(back, [], slug)
                got = calc.helped(self.T, mon, b['levels']['list'][-1], dead)
                bosses |= {slug} if got else set()
                lost += [(slug, sid) for sid in got if sid not in shown | calc.harmless_of(mon, self.manual)[0]]
        self.assertEqual(lost, [])
        self.assertGreaterEqual(len(bosses), 20)

    def hit_by(self, slug):
        """{умение: Monster}, кто бьёт умением помощника на странице slug: помощник запуска (RULES.md, правило 9)."""
        b = self.saved[slug]
        return {sid: aid for m in self.monsters[slug] for sid, (_x, _starts, aid) in calc.helped(
            self.T, m, b['levels']['list'][-1], calc.gone_of(self.T, m, self.manual)[0]).items()}

    def test_the_number_is_of_the_helper(self):
        """У удара помощника на каждом уровне боя — число его умения, посчитанного его силой; запуски — умения самого босса, и каждый
        стоит в кусках удара на странице."""
        index, seen = self.T.effect_by_id(), 0
        for slug, b in self.saved.items():
            shown = {p for a in cards(b) for p in a['pieces']}
            for a in cards(b):
                if not a.get('helpers') or a.get('scene'):       # помощник сцены бьёт сам: test_boss_scene.py
                    continue
                own = {x['id'] for m in self.monsters[slug] for x in m.effects}
                starts = {s for ids in a['helpers'].values() for s in ids}
                self.assertTrue(starts <= own & shown and not set(a['helpers']) & own, (slug, a['key']))
                if 'levels' not in a:
                    continue
                self.assertEqual(sorted(a['levels'], key=int), [str(lv) for lv in b['levels']['list']], slug)
                who = self.hit_by(slug)
                for lv, e in a['levels'].items():
                    parts = [m.piece(self.T.effect(index[p]), int(lv)) for p in a['pieces']
                             for m in ([who[p]] if p in who else self.monsters[slug])]
                    best = max(calc.total(p['types']) * p.get('centre', 1) for p in parts if p)
                    self.assertAlmostEqual(calc.total(e['types']) / best, 1, delta=0.01, msg='%s %s %s' % (slug, a['key'], lv))
                    seen += 1
        self.assertGreater(seen, 50)

    def test_helpers_leave_the_other_hits_alone(self):
        """Удары, собранные без помощников, — на странице с теми же типами урона и не меньшим числом на каждом уровне: кусок
        помощника удар другого типа не подменяет."""
        real, calc.helped = calc.helped, lambda *_a, **_kw: {}
        try:
            plain = {slug: calc.attacks_of(self.T, dict(b, forms=not any(a.get('who') is not None for a in cards(b))),
                                           self.manual)[0] for slug, b in self.saved.items()}
        finally:
            calc.helped = real
        seen, turned = 0, []
        for slug, mine in plain.items():
            page = {(a['key'], a.get('who')): a for a in self.saved[slug]['attacks']}
            for a in mine:
                now = page.get((a['key'], a.get('who')))
                for lv, e in a['levels'].items():
                    got = now and now['levels'][lv]
                    seen += 1
                    if not got or set(got['types']) != set(e['types']) or got['how'] != e['how'] or \
                            calc.total(got['types']) < calc.total(e['types']) - 0.2:
                        turned.append((slug, a['key'], lv))
        self.assertEqual(turned, [])
        self.assertGreater(seen, 5000)

    def test_whose_hand_is_proven(self):
        """Умение босса, которым бьёт помощник (hands): замер по записи 1.0 и причина названы, умение есть и у босса, и у помощника, а
        число на странице — помощника. Без этих записей число было бы босса, и ничто больше не изменилось бы."""
        index, hand = self.T.effect_by_id(), {(i, p): x for x in self.manual['hands'] for i in x['ids'] for p in x['pieces']}
        self.assertEqual(len(hand), sum(len(x['ids']) * len(x['pieces']) for x in self.manual['hands']))        # записано один раз
        for x in self.manual['hands']:
            self.assertTrue(x['why'].strip(), x['who'])
            self.assertRegex(x['seen'], r'верси[ия] 1\.0.*YouTube: [\w-]{11}[ ):,]')
            helper = calc.Monster(self.T, x['who'])
            for mid in x['ids']:
                for m in (helper, calc.Monster(self.T, mid)):
                    self.assertTrue(set(x['pieces']) <= {e['id'] for e in m.effects}, (mid, m.id))
        without = {k: v for k, v in self.manual.items() if k != 'hands'}
        for slug in sorted({s for s, b in self.saved.items() for mid in b['ids'] if any(mid == i for i, _p in hand)}):
            b = self.saved[slug]
            row = dict(b, forms=not any(a.get('who') is not None for a in cards(b)))
            was, now = ({a['key']: a for a in calc.attacks_of(self.T, row, manual)[0]} for manual in (without, self.manual))
            self.assertEqual(set(was), set(now), slug)
            for key, a in now.items():
                mine = {p: hand[mid, p] for mid in b['ids'] for p in a['pieces'] if (mid, p) in hand}
                if not mine:
                    self.assertEqual(a, was[key], (slug, key))
                    continue
                for lv, e in a['levels'].items():
                    shown = [({'beam': 'hit'}.get(p['how'], p['how']), set(p['types']), calc.total(p['types']))     # луч — те же попадания
                             for p in [e] + e.get('more', [])]
                    for p, x in mine.items():       # число помощника — на карточке, или рядом на ней же больший удар того же рода
                        got = calc.Monster(self.T, x['who']).piece(self.T.effect(index[p]), int(lv))
                        self.assertTrue(any(how == got['how'] and types == set(got['types']) and num > calc.total(got['types']) - .3
                                            for how, types, num in shown), (slug, key, lv, p))

    def test_harmless_is_proven(self):
        """Приём без урона (harmless): причина по файлам и запись 1.0 названы, умения у босса есть, на странице их нет."""
        for x in self.manual['harmless']:
            self.assertTrue(x['why'].strip() and x['pieces'], x)
            self.assertRegex(x['seen'], r'верси[ия] 1\.0.*YouTube: [\w-]{11}[ ):,]')
            for mid in x['ids']:
                self.assertEqual(set(x['pieces']) - {e['id'] for e in calc.Monster(self.T, mid).effects}, set(), mid)
                homes = [(slug, b) for slug, b in self.saved.items() if mid in b['ids']]
                self.assertTrue(homes, mid)
                for slug, b in homes:
                    self.assertEqual([a['key'] for a in cards(b) if set(a['pieces']) & set(x['pieces'])], [], slug)
                    self.assertTrue(set(x['pieces']) <= set(b['pieces']['harmless']), slug)

    @unittest.skipUnless(VERSION == '1.0.1.2.2', 'разобраны карточки 1.0.1.2.2')
    def test_what_an_empty_action_left(self):
        """Карточки, за которыми в файлах только движение («пустое действие»): сняты те, что на записи 1.0 урона не нанесли, а приём, который
        начинается с такого движения или кончается им, на месте. Прочие ждут записи: без неё карточка не уходит."""
        gone = """arbiter-of-ash dodge|arbiter-of-divinity ao-d-p-dodge|balbala combo|bodach taunt|eldra portal-dash sword-spinner-summon
            gressor-kul dash dodge|lythara-the-wayward-spear cyclone|morwyn cyclone|oriana portal-dash sword-spinner-summon|pirasha combo
            uxmal dash dodge|vasya cyclone|viper-napuatzi cyclone|viper-napuatzi-map cyclone|xilozoma dash dodge|xyclucian dash dodge"""
        rows = [r.split() for r in gone.replace('\n', '|').split('|')]
        self.assertEqual(sum(len(r) - 1 for r in rows), 22)
        for slug, *keys in rows:
            self.assertEqual({a['key'] for a in cards(self.saved[slug])} & set(keys), set(), slug)
        for slug, key in (('balbala', 'multi-stab'), ('viper-napuatzi', 'combo'), ('oriana', 'sword-spinner-damage'), ('eldra', 'sword-spinner-damage'),
                          ('xyclucian', 'wind-blast'), ('ekbab', 'left-turn'), ('ekbab', 'right-turn'), ('bahlak-the-sky-seer', 'nighttime-daytime'),
                          ('atziri-the-fell-serpent', 'dash-arc'), ('thariel', 'dual-strike')):
            self.assertIn(key, {a['key'] for a in self.saved[slug]['attacks']}, slug)
        index = self.T.effect_by_id()
        only = [(slug, a['key']) for slug, b in self.saved.items() for a in b['attacks']
                if a['pieces'] and all((self.T.effect(index[p])['skill'] or '').startswith('empty_action') for p in a['pieces'])]
        self.assertEqual((len(only), len({slug for slug, _key in only})), (84, 49))

    def test_who_is_summoned(self):
        """Пометка «призванный» (столбец IsSummoned) есть в таблицах новой версии: без неё атака руки Бодаха и двойников Одига молча упала бы
        в 2–5 раз. Помечены они, а из самих боссов — никто: появится — посмотреть его числа по записи."""
        def marked(mid):
            kind = self.T.monster_type(self.T.variety(mid))
            self.assertIn('IsSummoned', kind, 'столбца нет: fetch.py')
            return kind['IsSummoned']
        self.assertEqual({x['who'].rsplit('/', 1)[-1] for x in self.manual['hands'] if marked(x['who'])},
                         {'RitualWendigoDarknessArm', 'HarbourGuardBossChargeClone'})
        self.assertEqual([slug for slug, b in self.saved.items() for i in b['ids'] if self.T.variety(i) and marked(i)], [])

    @unittest.skipUnless(VERSION == '1.0.1.2.2', 'замеры сверены с таблицами 1.0.1.2.2')
    def test_every_blow_measured(self):
        """Снятое с героя сходится с силой помощника, а с силой босса (или, у «призванного», со столбцом Damage) — нет, какой бы ни
        была защита этого героя."""
        index = self.T.effect_by_id()

        def after(hit, left, side):
            """Сколько от удара hit доходит до героя: left — (наименьшая, наибольшая доля) или ('armour', сколько её самое большее)."""
            if left[0] != 'armour':
                return hit * left[side]
            return hit if side else 10 * hit * hit / (left[1] + 10 * hit)
        for slug, short, sid, level, (least, most), left, wrong in BLOWS:
            boss = self.monsters[slug][0]
            path = next(m for m in {**{x['who']: 1 for k in ('hands', 'scene') for x in self.manual[k] if boss.id in x['ids']},
                                    **{a.id: 1 for a in self.hit_by(slug).values()}} if m.endswith('/' + short))
            helper, x = calc.Monster(self.T, path), self.T.effect(index[sid])
            low, high = (sum(v[i] for v in helper.piece(x, level)['types'].values()) for i in (0, 1))
            self.assertTrue(after(low, left, 0) <= least * 1.01 and most <= after(high, left, 1) * 1.01, (slug, sid, low, high))
            if wrong == 'boss':
                bad = calc.Monster(self.T, boss.id).piece(x, level)['types'].values()
                self.assertGreater(after(sum(v[0] for v in bad), left, 0), most, (slug, sid))
            else:
                self.assertTrue(self.T.monster_type(helper.v)['IsSummoned'], short)
                stats = self.T.monster_stats(level)
                self.assertLess(high * stats['Damage'] / stats['MinionDamage'] * 1.3, least, (slug, sid))       # и критическим ударом

    def test_what_is_gone_is_proven(self):
        """Снятый со страницы приём: записи боёв и причина названы, монстры и умения есть в таблицах, а действия его запуска в
        файлах босса нет; кусков его нет ни в одном ударе."""
        for x in self.manual['gone']:
            self.assertTrue(x['why'] and x['seen'] and x['launch'] and set(x['launch']) <= set(x['pieces']), x)
            for mid in x['ids']:
                own = {e['id'] for e in calc.Monster(self.T, mid).effects}
                self.assertEqual(sorted(set(x['pieces']) - own), [], mid)
                self.assertTrue(all(self.T.unplayed(mid, e) for e in x['launch']), mid)
                homes = [(slug, b) for slug, b in self.saved.items() if mid in b['ids']]
                self.assertTrue(homes, mid)
                for slug, b in homes:
                    self.assertEqual([a['key'] for a in cards(b) if set(a['pieces']) & set(x['pieces'])], [], slug)
                    self.assertTrue(set(x['pieces']) <= set(b['pieces']['gone']), slug)


if __name__ == '__main__':
    unittest.main()
