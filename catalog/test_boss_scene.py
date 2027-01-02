# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Раздел «Боссы»: удары помощников, которых ставит сама сцена боя.

Часть помощников босса не выпускает ни одно умение вида move_daemon: их ставит сценарий боя, и в таблицах игры этой связи нет.
До 25.12.2026 их ударов не было ни на сайте, ни в программе — у Душекорня (Rootgrasp) это взрыв «Гремучего растения (Volatile
Orchard)», который до защит героя сильнее всех прочих его ударов. Связь, удары и записи боёв названы в ручном слое
(manual.json, scene). Проверяется: чьей силой бьёт помощник, что прежние удары босса от него не меняются, откуда перезарядка и
красная вспышка, как удар зовётся, и что запись, которой таблицы игры не верны, удара не даёт и названа. Числа всех карточек — в
KNOWN: появилась, пропала или изменилась одна — тест называет её.
Правила — work/site/tools/bosses/RULES.md, «Помощники, которых ставит сцена боя».

Запуск: python -X utf8 -m unittest catalog.test_boss_scene"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_boss_helpers as base  # noqa: E402  (игра для проверки: Game, attack, launch, attacks)
import test_boss_pieces as pieces  # noqa: E402  (check.py раздела)
import test_boss_strength as power  # noqa: E402  (чары: spell)

ROOT, SRC, VERSION, calc, marks, there = base.ROOT, base.SRC, base.VERSION, base.calc, base.marks, base.there
attack, launch, attacks, spell, BOSS = base.attack, base.launch, base.attacks, power.spell, base.BOSS
TREE = 'Metadata/Monsters/Test/Tree'
# Все карточки помощников сцены на 1.0.1.2.2: страница, удар, перезарядка на странице (0 — нет), урон на нижнем уровне страницы —
# верх каждого типа; «/с» — урон в секунду, после «+» — что стоит рядом в той же карточке, «×2» — попаданий два, а числа — одного.
# Сверено с записями боёв 25–26.12.2026, лучи отражения Жеонора (Geonor) и лозы-молоты — 30.12.2026
KNOWN = '''
anundr | tail-slam | 12 | physical 563 + chaos 282 physical 282
anundr | tail-sweep | 0 | chaos 217 physical 217 + physical 433
armando | stage-blood-projectiles | 20 | physical 58
asinia | husband-apparition | 0 | physical 116 + fire 24 physical 22
beast | blood-volatile | 28 | physical 492/с + physical 68
beast | huge-tentacle-slam | 0 | physical 1235
beast | tentacle-strike | 0 | physical 617
bodach | shadow-arm-intro-slam | 0 | physical 136
brambleghast | hammer-vine-slam | 30 | chaos 34 physical 51 ×2
brambleghast | tree-volatile | 32.5 | chaos 66
captain-hartlin | ghost-cannon-barrage | 12 | fire 131 physical 112
connal | mourning-wife | 20 | cold 328 physical 421
devourer | tail-slam | 12 | physical 30 + chaos 15 physical 15
devourer | tail-sweep | 0 | physical 23 + chaos 12 physical 12
diamora | drowning-orb | 0 | cold 141
diamora-song-of-death | drowning-orb | 0 | cold 255
draven | wife-apparition | 0 | physical 150
eldra | geonor-reflection-moonbeams | 45 | cold 1642
elzarah-the-cobra-lord | sand-arm | 0 | physical 96
fungus-behemoth | mushroom-explosion | 0 | physical 210 + chaos 130/с
fungus-behemoth | vine-slam | 0 | physical 433
gorian | tail-slam | 12 | physical 563 + chaos 282 physical 282
gorian | tail-sweep | 0 | chaos 217 physical 217 + physical 433
hadi-of-the-flaming-river | statue-falling-ice | 0 | cold 741
hadi-of-the-flaming-river | statue-ice-barrage | 0 | cold 741
ihemod | sand-arm | 0 | physical 446
it-that-was-esh | breach-volatile-orb | без числа
lachlann-of-endless-lament | mourning-wife | 20 | cold 24 physical 33
malgor | ghost-cannon-barrage | 12 | fire 238 physical 204
noxious-behemoth | mushroom-volatile | 0 | chaos 181
odyg | flamewall-burning-ground | 22.5 | fire 251/с
olroth | relic-beam-cage | 0 | cold 1204
olroth | relic-ice-projectiles | 0 | cold 3503 + cold 2554/с
olroth | relic-sweeping-beam | 0 | cold 2627 + cold 3649/с
olroth-origin-of-the-fall | relic-beam-cage | 0 | cold 226
olroth-origin-of-the-fall | relic-ice-projectiles | 0 | cold 657 + cold 479/с
olroth-origin-of-the-fall | relic-sweeping-beam | 0 | cold 492 + cold 684/с
oriana | geonor-reflection-moonbeams | 45 | cold 1543
phanos | fire-circle | 7 | fire 303/с
phanos | fire-orb-projectiles | 18 | fire 308
phanos | rolling-fireball | 7 | fire 103 physical 88 + fire 43/с
precursor-refiner | turret-beams | 8 | lightning 462
precursor-refiner | turret-bolt-barrage | 0 | lightning 308
precursor-refiner | turret-explosive-shot | 8 | lightning 256
rafiq-of-the-frozen-spring | statue-burning-ground | 0 | fire 129/с
raynor | flamewall-burning-ground | 22.5 | fire 356/с
remius | fire-circle | 7 | fire 404/с
remius | fire-orb-projectiles | 18 | fire 410
remius | rolling-fireball | 7 | fire 138 physical 118 + fire 57/с
rootgrasp | hammer-vine-slam | 30 | chaos 578 physical 867 ×2
rootgrasp | tree-volatile | 32.5 | chaos 1088
rotten-druid | mushroom-explosion | 0 | physical 15 + chaos 10/с
rotten-druid | vine-slam | 0 | physical 31
saphira | husband-apparition | 0 | physical 1396 + fire 308 physical 263
serath | sand-arm | 0 | physical 446
syvora | drowning-orb | 0 | cold 255
torrek-of-the-drowned-fleet | ghost-cannon-barrage | 12 | fire 238 physical 204
tycho | wife-apparition | 0 | physical 1754
valentino | stage-blood-projectiles | 20 | physical 70
xesht | esh-lightning-nova | 10 | lightning 4042
xesht | portal-hand-slam | 0 | physical 1362
xesht | tul-projectile-fan | 10 | cold 1819
'''


def scene(*hits, who=TREE, ids=(BOSS,), **more):
    """Ручной слой с одним помощником сцены: hits — (имя, умения помощника[, приёмы босса]) или готовая запись удара."""
    rows = [h if isinstance(h, dict) else dict({'name': h[0], 'pieces': h[1]}, **({'launch': h[2]} if len(h) > 2 else {}))
            for h in hits]
    return {'scene': [dict({'ids': list(ids), 'who': who, 'hits': rows, 'why': '…', 'seen': '…'}, **more)]}


class Bodies(base.Game):
    """Та же игра, но у каждого монстра своё тело: красная вспышка — только на теле того, чьё это умение (red). animated —
    умения помощника, чья анимация есть в его файлах; у босса — все."""

    animated = frozenset()

    def of(self, mid):
        return {x['id'] for x in self.monsters[mid][2]}

    def shown(self, mid, sid):
        return sid in self.of(mid) and sid not in self.red and (mid != TREE or sid in self.animated)

    def no_red(self, mid):
        return not self.red & self.of(mid)

    def red_clips(self, mid, sid=None):
        return {s for s in self.red & self.of(mid) if sid in (None, s)}


@there
class HitTest(unittest.TestCase):
    """Удар помощника сцены — своя карточка босса."""

    OWN = [attack('GAGolemSlam', cd=4), launch('GTGolemTrees', 'geometry_trigger', cd=32.5)]

    def test_the_strength_is_its_own(self):
        """Атака — множителем самого помощника (50 %), а не босса (200 %), на каждом уровне; чары — 0,67 у любого. Тело на странице —
        босса, помощник назван рядом."""
        burst = spell('GSTreeBurst', high=150)
        got, count = attacks(self.OWN, {}, {TREE: [attack('GATreeWhip'), burst]},
                             scene(('Whip', ['GATreeWhip']), ('Burst', ['GSTreeBurst'])))
        self.assertEqual(list(got), ['slam', 'whip', 'burst'])
        self.assertEqual({lv: e['types'] for lv, e in got['whip']['levels'].items()},
                         {'10': {'physical': [500, 500]}, '20': {'physical': [1000, 1000]}})
        self.assertEqual(got['burst']['levels']['10']['types']['physical'][1], round(150 * 3.885209 * 0.67, 2))
        self.assertEqual((got['whip']['monster'], got['whip']['scene']), (BOSS, {'GATreeWhip': TREE}))
        self.assertEqual((count['placed'], count['silent'], count['unplaced'], count['lost']), (3, 1, [], []))

    def test_the_other_hits_do_not_change(self):
        """Прежние удары босса — те же до последнего поля, хотя слова умения помощника те же, что у них: карточка — своя."""
        own = self.OWN + [attack('GAGolemRoar'), launch('MDGolemFan')]
        sent = {'MDGolemFan': 'Head'}, {'Head': [attack('GAGolemRay')]}
        plain = attacks(own, *sent)[0]
        got, _count = attacks(own, sent[0], {**sent[1], TREE: [attack('GSGolemSlam')]}, scene(('SlamOfTree', ['GSGolemSlam'])))
        self.assertEqual({k: a for k, a in got.items() if k in plain}, plain)
        self.assertEqual(set(got) - set(plain), {'slam-of-tree'})

    def test_the_launch_gives_the_cooldown_and_the_flash(self):
        """Приём босса, который ставит помощника, стоит в кусках удара: от него перезарядка (не своя у помощника) и красная вспышка."""
        whip = {TREE: [attack('GATreeWhip', cd=3)]}, scene(('Whip', ['GATreeWhip'], ['GTGolemTrees']))
        calm, red = attacks(self.OWN, {}, *whip)[0]['whip'], attacks(self.OWN, {}, *whip, red=['GTGolemTrees'])[0]['whip']
        self.assertEqual((calm['pieces'], calm['cd'], calm['helpers']),
                         (['GATreeWhip', 'GTGolemTrees'], 32.5, {'GATreeWhip': ['GTGolemTrees']}))
        self.assertEqual([calm['def'], red['def']], [[1, 1, 0], [0, 0, 0]])
        # приём бьёт и сам: он остаётся в своей карточке, а перезарядка и вспышка его анимации — и у удара помощника
        kit = {TREE: [attack('GATreeWhip', cd=3)]}, scene(('Whip', ['GATreeWhip'], ['GAGolemSlam']))
        calm, red = attacks(self.OWN, {}, *kit)[0], attacks(self.OWN, {}, *kit, red=['GAGolemSlam'])[0]
        self.assertEqual({k: (a['pieces'], a['cd']) for k, a in calm.items()}, {'slam': (['GAGolemSlam'], 4), 'whip': (['GATreeWhip'], 4)})
        self.assertEqual([[got[k]['def'] for k in ('slam', 'whip')] for got in (calm, red)], [[[1, 1, 0]] * 2, [[0, 0, 0]] * 2])

    def test_the_launch_is_not_found(self):
        """Не найдено, каким приёмом босс ставит помощника: перезарядка — самого помощника. Своей анимации у помощника нет, а у босса
        вспышки бывают — про уклонение и блок «не найдено», а не обещание."""
        def whip(red, animated=()):
            T = Bodies({BOSS: (200, 0, self.OWN), TREE: (50, 0, [attack('GATreeWhip', cd=3)])}, {}, red=red)
            T.animated = set(animated)
            row = {'ids': [BOSS], 'levels': {'list': [10]}}
            a = {a['key']: a for a in calc.attacks_of(T, row, scene(('Whip', ['GATreeWhip'])))[0]}['whip']
            return a['def'], a['cd']
        self.assertEqual(whip(['GAGolemSlam']), ([None, None, 0], 3))
        self.assertEqual(whip([]), ([1, 1, 0], 3))                                  # у босса ни следа красных приёмов
        self.assertEqual(whip(['GAGolemSlam'], ['GATreeWhip']), ([1, 1, 0], 3))     # помощник бьёт из своей анимации, метки на ней нет
        self.assertEqual(whip(['GATreeWhip'], ['GATreeWhip']), ([0, 0, 0], 3))      # вспышка — на теле самого помощника

    def test_two_helpers_of_one_hit(self):
        """Два помощника под одним именем удара — одна карточка: число — наибольшее, а кусок другого типа — рядом с ним."""
        dark = dict(attack('GAOrbDark', 'is_area_damage'), sets=[dict(attack('GAOrbDark')['sets'][0], constant={
            'active_skill_base_physical_damage_%_to_convert_to_lightning': 100})])
        manual = scene(('Orb', ['GAOrbDark']))
        manual['scene'] += scene(('Orb', ['GAOrbLight']), who='Light')['scene']
        got, count = attacks(self.OWN, {}, {TREE: [dark], 'Light': [attack('GAOrbLight', percent=80)]}, manual)
        orb = got['orb']
        self.assertEqual(orb['scene'], {'GAOrbDark': TREE, 'GAOrbLight': 'Light'})
        self.assertEqual(orb['levels']['10']['types'], {'lightning': [500, 500]})
        self.assertEqual([p['types'] for p in orb['levels']['10']['more']], [{'physical': [400, 400]}])
        self.assertEqual(count['unplaced'], [])

    def test_one_skill_of_two_helpers(self):
        """Одно умение у двух помощников (дети Лакланна): карточка одна, а про красную вспышку спрошено тело каждого."""
        def whip(red, first, second):
            T = Bodies({BOSS: (200, 0, self.OWN), **{who: (50, 0, [attack('GATreeWhip')]) for who in (TREE, 'Child')}}, {})
            T.mark, T.no_red = (lambda mid, _sid: mid == red), (lambda mid: mid != red)
            manual = scene(('Whip', ['GATreeWhip']), who=first)
            manual['scene'] += scene(('Whip', ['GATreeWhip']), who=second)['scene']
            got = {a['key']: a for a in calc.attacks_of(T, {'ids': [BOSS], 'levels': {'list': [10]}}, manual)[0]}
            self.assertEqual(sorted(got), ['slam', 'whip'])
            return got['whip']['def']
        for pair in ((TREE, 'Child'), ('Child', TREE)):
            self.assertEqual([whip(red, *pair) for red in (None, TREE, 'Child')], [[1, 1, 0], [0, 0, 0], [0, 0, 0]])

    def test_the_record_names_the_cooldown(self):
        """Перезарядку называет запись (cd), когда из приёмов её не взять: 0 — на странице её нет (призрак жены Дрейвена: перезарядка его
        удара — не то, как часто он приходит), число — своего умения помощника. Другие удары того же помощника — как были."""
        kit = {TREE: [attack('GATreeWhip', cd=3), attack('GATreeRoot', cd=5)]}
        for cd in (0, 8):
            for start in ([], ['GTGolemTrees']):
                hit = {'name': 'Whip', 'pieces': ['GATreeWhip'], 'launch': start, 'cd': cd}
                got = attacks(self.OWN, {}, kit, scene(hit, ('Root', ['GATreeRoot'])))[0]
                self.assertEqual([got[k]['cd'] for k in ('whip', 'root', 'slam')], [cd, 5, 4])

    def test_the_record_says_how_many_times_it_lands(self):
        """Сколько раз удар попадает в героя (hits) и записку карточки (note) называет запись боя. Числа удара от этого те же — одного
        попадания; у записи без них карточка о них молчит."""
        kit = {TREE: [attack('GATreeWhip')]}
        plain, twice = (attacks(self.OWN, {}, kit, scene(dict({'name': 'Whip', 'pieces': ['GATreeWhip']}, **more)))[0]['whip']
                        for more in ({}, {'hits': 2, 'note': 'tree.whip.note'}))
        self.assertEqual((twice['hits'], twice['note']), (2, 'tree.whip.note'))
        self.assertEqual(twice['levels'], plain['levels'])
        self.assertFalse({'hits', 'note'} & set(plain))

    def test_a_doubt_of_the_helper(self):
        """Стат урона из файла тела помощника, которого формулы не знают: удар этого помощника — без числа, в «Других приёмах», и
        сомнение названо. Удары другого помощника и самого босса — с числами."""
        T = base.Game({BOSS: (200, 0, self.OWN), TREE: (50, 0, [attack('GATreeWhip')]), 'Light': (50, 0, [attack('GAOrbLight')])}, {},
                      bodies={TREE: {'monster_rarity_damage_+%_final': -70}})
        manual = scene(('Whip', ['GATreeWhip']))
        manual['scene'] += scene(('Orb', ['GAOrbLight']), who='Light')['scene']
        row = {'ids': [BOSS], 'levels': {'list': [10, 20]}}
        shown, _hand, held, _count = calc.attacks_of(T, row, manual)
        self.assertEqual(([a['key'] for a in shown], [a['key'] for a in held]), (['slam', 'orb'], ['whip']))
        out = calc.held(held[0], row)
        self.assertEqual((out['held'], out['doubt'], out['monster']), (True, ['monster_rarity_damage_+%_final'], BOSS))

    def test_each_body_raises_its_own_hits(self):
        """Увеличение урона из файла тела — у того, чьё это тело: босса — к его ударам, помощника сцены — к ударам помощника."""
        kit = {TREE: [attack('GATreeWhip')]}, scene(('Whip', ['GATreeWhip']))
        for bodies, want in (({}, (2000, 500)), ({BOSS: {calc.INCREASED: 35}}, (2700, 500)), ({TREE: {calc.INCREASED: 40}}, (2000, 700))):
            got = attacks([attack('GAGolemSlam')], {}, *kit, bodies=bodies)[0]
            self.assertEqual(tuple(sum(v[0] for v in got[k]['levels']['10']['types'].values()) for k in ('slam', 'whip')),
                             (want[0] * .8, want[1]), bodies)

    def test_the_name_is_taken(self):
        """Имя удара босса или его же умение в записи — стоп с именем: карточка молча не сливается с чужой."""
        for hit, kit in ((('Slam', ['GATreeWhip']), [attack('GATreeWhip')]), (('Whip', ['GAGolemSlam']), [attack('GAGolemSlam')])):
            with self.assertRaisesRegex(SystemExit, 'scene.*%s.*Golem' % hit[0]):
                attacks(self.OWN, {}, {TREE: kit}, scene(hit))

    def test_both_the_boss_and_the_helper(self):
        """Тем же умением бьёт и босс, и помощник (выстрел Хартлина и залп его пушек) — запись говорит об этом (both): карточек две, у
        каждой своё число и своя перезарядка, удар босса — тот же. Лишняя пометка — стоп, как и её нет."""
        kit = {TREE: [attack('GAGolemSlam')]}
        hit = {'name': 'Barrage', 'pieces': ['GAGolemSlam'], 'launch': ['GTGolemTrees'], 'both': True}
        got, count = attacks(self.OWN, {}, kit, scene(hit))
        self.assertEqual(got['slam'], attacks(self.OWN, {}, {})[0]['slam'])
        self.assertEqual({k: (a['levels']['10']['types'], a['cd'], a.get('scene')) for k, a in got.items()},
                         {'slam': ({'physical': [1600, 2400]}, 4, None),
                          'barrage': ({'physical': [500, 500]}, 32.5, {'GAGolemSlam': TREE})})
        self.assertEqual((count['unplaced'], count['lost']), ([], []))
        for flash, red in (('GAGolemSlam', 'slam'), ('GTGolemTrees', 'barrage')):       # красная вспышка — у того, чья она
            T = Bodies({BOSS: (200, 0, self.OWN), TREE: (50, 0, kit[TREE])}, {}, red=[flash])
            T.mark = lambda mid, sid, flash=flash: (mid, sid) == (BOSS, flash)
            defs = {a['key']: a['def'] for a in calc.attacks_of(T, {'ids': [BOSS], 'levels': {'list': [10]}}, scene(hit))[0]}
            self.assertEqual({k for k, d in defs.items() if d == [0, 0, 0]}, {red}, defs)
        with self.assertRaisesRegex(SystemExit, 'scene.*Whip.*both'):
            attacks(self.OWN, {}, {TREE: [attack('GATreeWhip')]}, scene({'name': 'Whip', 'pieces': ['GATreeWhip'], 'both': True}))

    def test_a_silent_skill_is_an_error(self):
        """Умение помощника с признаком урона, о котором запись молчит, — как кусок босса без места; названное в not — нет."""
        kit = {TREE: [attack('GATreeWhip'), attack('GATreeRoot'), launch('EASTree', 'empty_action_spell')]}
        self.assertEqual(attacks(self.OWN, {}, kit, scene(('Whip', ['GATreeWhip'])))[1]['unplaced'], ['GATreeRoot'])
        self.assertEqual(attacks(self.OWN, {}, kit, scene(('Whip', ['GATreeWhip']), **{'not': {'GATreeRoot': 'в бою нет'}}))[1]
                         ['unplaced'], [])

    def test_the_game_has_changed(self):
        """Помощника, его умения или запуска в таблицах нет — удара на странице нет, а чего не хватает, названо."""
        kit = {TREE: [attack('GATreeWhip')]}
        for manual, lack in ((scene(('Whip', ['GATreeWhip']), who='Metadata/Monsters/Test/Gone'), ['GATreeWhip']),
                             (scene(('Whip', ['GATreeWhip', 'GATreeRoot'])), ['GATreeRoot']),
                             (scene(('Whip', ['GATreeWhip'], ['GTGolemRoots'])), ['GTGolemRoots'])):
            got, count = attacks(self.OWN, {}, kit, manual)
            self.assertEqual((list(got), count['lost']), (['slam'], [(manual['scene'][0]['who'], lack)]))
        # запись о другом боссе — не про этого
        self.assertEqual(attacks(self.OWN, {}, kit, scene(('Whip', ['GATreeWhip']), ids=['Other']))[1]['lost'], [])

    def test_forms_and_a_pair(self):
        """Формы одного босса — одна карточка; у пары разных боссов удар стоит у того, чей помощник."""
        other = 'Metadata/Monsters/Test/Imp'
        T = base.Game({BOSS: (200, 0, [attack('GAGolemSlam')]), other: (100, 0, [attack('GAImpSlam')]),
                       TREE: (50, 0, [attack('GATreeWhip')])}, {})
        row, manual = {'ids': [BOSS, other], 'levels': {'list': [10]}}, scene(('Whip', ['GATreeWhip']), ids=[BOSS, other])
        got = calc.attacks_of(T, dict(row, forms=True), manual)[0]
        self.assertEqual([(a['key'], a['pieces']) for a in got if 'scene' in a], [('whip', ['GATreeWhip'])])
        manual['scene'][0]['ids'] = [other]
        got = calc.attacks_of(T, row, manual)[0]
        self.assertEqual([(a['key'], a['who'], a['monster']) for a in got if 'scene' in a], [('2-whip', 1, other)])


@there
class PageCheckTest(unittest.TestCase):
    """check.py: удар помощника сцены — на странице каждого босса записи."""

    def said(self, *cards, ids=(BOSS,), second=None):
        """Что скажет проверка о боссе BOSS с этими карточками, если запись говорит об ударе «Whip» у боссов ids; second — карточки
        второй страницы того же монстра."""
        out, sec = [], SimpleNamespace(bosses={'golem': {'ids': [BOSS], 'attacks': list(cards), 'others': []}})
        if second is not None:
            sec.bosses['golem-map'] = {'ids': [BOSS], 'attacks': [], 'others': list(second)}
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'work' / 'site' / 'src' / 'bosses'
            folder.mkdir(parents=True)
            (folder / 'manual.json').write_text(json.dumps(scene(('Whip', ['GATreeWhip']), ids=ids)), encoding='utf-8')
            pieces.check.check_scene(Path(tmp), sec, lambda kind, text: out.append(text))
        return out

    def test_a_lost_hit_is_an_error(self):
        whip = {'name': 'Whip', 'pieces': ['GATreeWhip', 'GTGolemTrees']}
        self.assertEqual(self.said(whip), [])
        for cards in ((), (dict(whip, name='Slam'),), (dict(whip, pieces=['GTGolemTrees']),)):
            self.assertRegex(' '.join(self.said(*cards)), 'golem: the hit Whip')
        self.assertRegex(' '.join(self.said(whip, ids=[BOSS, 'Other'])), '^Other: the hit Whip')     # босса записи в разделе нет

    def test_two_pages_of_one_monster(self):
        """Один монстр — и на вершине, и на картах (Олрот, Диамора): страниц две, и удар нужен на каждой, с числом или без."""
        whip = {'name': 'Whip', 'pieces': ['GATreeWhip']}
        self.assertEqual(self.said(whip, second=[whip]), [])
        for first, second, slug in (([whip], [], 'golem-map'), ([], [whip], 'golem')):
            got = self.said(*first, second=second)
            self.assertEqual(len(got), 1)
            self.assertRegex(got[0], '^%s: the hit Whip' % slug)


@there
class SavedTest(unittest.TestCase):
    """Записи ручного слоя, сохранённый расчёт сайта и файл ударов программы."""

    @classmethod
    def setUpClass(cls):
        cls.manual = base.read(SRC / 'manual.json')
        cls.saved = base.read(SRC / ('calc-%s.json' % VERSION))
        cls.bosses = cls.saved['bosses']
        cls.of = {}
        for slug, b in cls.bosses.items():
            for mid in b['ids']:
                cls.of.setdefault(mid, []).append(slug)         # один монстр — и на вершине, и на картах: страниц две

    def test_every_record_is_proven(self):
        """У каждого помощника названо, чем доказано, что он из этого боя, и на каких записях игры 1.0 его видно; удар — на каждой
        странице каждого босса записи. Помощник записан один раз."""
        self.assertTrue(self.manual['scene'])
        self.assertEqual(len({x['who'] for x in self.manual['scene']}), len(self.manual['scene']))
        for x in self.manual['scene']:
            self.assertTrue(x['why'].strip() and x['hits'], x['who'])
            self.assertRegex(x['seen'], r'версии 1\.0.*YouTube: [\w-]{11}[ )]')
            for slug in [slug for mid in x['ids'] for slug in self.of[mid]]:
                cards = {a['name']: a for a in base.cards(self.bosses[slug]) if a.get('pieces')}
                for h in x['hits']:
                    self.assertTrue(set(h['pieces']) | set(h.get('launch') or ()) <= {p for a in cards.values() for p in a['pieces']},
                                    (slug, h['name']))
                    self.assertTrue(set(h['pieces']) <= set(cards[h['name']]['pieces']), (slug, h['name']))

    def test_the_name_from_the_client(self):
        """Удар, который зовётся именем помощника, назван на каждом языке сайта, и это имя, а не служебное слово клиента."""
        seen = 0
        for slug, b in self.bosses.items():
            for a in b['attacks']:
                if a.get('called'):
                    names = a['gameNames']
                    self.assertEqual(set(names), set(self.saved['head']['langs']), (slug, a['key']))
                    self.assertTrue(all(names.values()), (slug, a['key']))
                    self.assertNotRegex(names['en'], r'^(Daemon|Invisible|N/A|\(DNT\).*)$')
                    seen += 1
        self.assertGreater(seen, 0)

    @unittest.skipUnless(VERSION == '1.0.1.2.2', 'числа — для 1.0.1.2.2')
    def test_known_hits(self):
        """«Гремучее растение» — у Жуткого колючника и Душекорня: хаос, раз в 32,5 с; до защит героя сильнее него только лозы-молоты."""
        for slug, level, top in (('brambleghast', '4', 66), ('rootgrasp', '65', 1088), ('rootgrasp', '80', 3393)):
            rows = {a['key']: a for a in self.bosses[slug]['attacks']}
            a = rows['tree-volatile']
            self.assertEqual({t: round(hi) for t, (_lo, hi) in a['levels'][level]['types'].items()}, {'chaos': top}, slug)
            self.assertEqual((a['cd'], a['avoid'], a['gameNames']['ru']), (32.5, 'area', 'Гремучее растение'), slug)
            self.assertGreater(top, max(calc.total(x['levels'][level]['types']) for k, x in rows.items()
                                        if k not in ('tree-volatile', 'hammer-vine-slam')))

    @unittest.skipUnless(VERSION == '1.0.1.2.2', 'числа — для 1.0.1.2.2')
    def test_the_two_hammer_vines(self):
        """Лоза-молот Жуткого колючника и Душекорня: приём босса с красной вспышкой, раз в 30 с; уклонение, блок и кувырок не спасают.
        В середине удар в полтора раза больнее — строки карточки «В центре» и «У края», как у прочих таких ударов, и числа их — одной
        лозы. Лоз две, и на записи боя попали обе: сильнейшим ударом босса страница и её проверка считают обе."""
        sec = pieces.pages.Section(ROOT, [{'code': 'ru', 'dir': 'ru/'}, {'code': 'en', 'dir': ''}])
        for slug, level, centre, edge in (('brambleghast', '4', {'physical': 51, 'chaos': 34}, {'physical': 34, 'chaos': 23}),
                                          ('rootgrasp', '76', {'physical': 1212, 'chaos': 1406}, {'physical': 808, 'chaos': 937}),
                                          ('rootgrasp', '80', {'physical': 1363, 'chaos': 1817}, {'physical': 908, 'chaos': 1211})):
            a = next(a for a in self.bosses[slug]['attacks'] if a['key'] == 'hammer-vine-slam')
            e = a['levels'][level]
            self.assertEqual([{t: round(hi) for t, (_lo, hi) in e[k].items()} for k in ('types', 'edge')], [centre, edge], slug)
            self.assertEqual((a['cd'], a['avoid'], a['def'], a['hits']), (30, 'area', [0, 0, 0], 2), slug)
            for res in (0, 75):
                one = sec.taken(e['types'], res)
                got = sec.danger(a, e, res, 'ru')
                self.assertEqual(got['rows'], [('r_centre', one), ('r_edge', sec.taken(e['edge'], res))])
                self.assertEqual((got['top'], got['score'], got['unit']), (one * 2, one * 2, 'u_hits_2'))
                self.assertAlmostEqual(pieces.check.pain(e, res, a['hits']), one * 2)
                self.assertAlmostEqual(pieces.check.expected(a, e, 'r_centre', res, 1.3), one)
                self.assertAlmostEqual(pieces.check.expected(a, e, None, res, 1.3), one * 2)
            self.assertTrue(all(sec.m(code, a['note']) for code in ('ru', 'en')), slug)

    @unittest.skipUnless(VERSION == '1.0.1.2.2', 'числа — для 1.0.1.2.2')
    def test_the_light_of_the_frame(self):
        """Рамка карточки босса в списке — цвета его собственной стихии. Лёд статуй арены не делает Хади из Пламенной реки
        холодным, призрак жены не гасит огонь Дрейвена; шар, который Ядовитый исполин выращивает сам, — его хаос. Значки
        «чем бьёт» — от всех ударов боя, и от помощников тоже."""
        sec = pieces.pages.Section(ROOT, [{'code': 'ru', 'dir': 'ru/'}, {'code': 'en', 'dir': ''}])
        for slug, light, icons in (('hadi-of-the-flaming-river', 'fire', ['physical', 'fire', 'cold']),
                                   ('draven', 'fire', ['physical', 'fire']), ('noxious-behemoth', 'chaos', ['physical', 'chaos'])):
            order, _top, _kinds, el = sec.blows(slug, sec.bosses[slug])
            self.assertEqual((el, sorted(order)), (light, sorted(icons)), slug)

    @unittest.skipUnless(VERSION == '1.0.1.2.2', 'числа — для 1.0.1.2.2')
    def test_every_card(self):
        """Все карточки помощников сцены, с числом и без, — ровно те, что в KNOWN."""
        def side(e):
            return ' '.join('%s %d%s' % (t, round(hi), '/с' if e['how'] == 'dot' else '') for t, (_lo, hi) in sorted(e['types'].items()))
        got = []
        for slug, b in self.bosses.items():
            for a in b['attacks']:
                if 'scene' in a:
                    e = a['levels'][str(b['levels']['list'][0])]
                    times = ' ×%d' % a['hits'] if a.get('hits') else ''
                    got.append(' | '.join((slug, a['key'], '%g' % a['cd'], ' + '.join(map(side, [e] + e.get('more', []))) + times)))
        helpers = {p for x in self.manual['scene'] for h in x['hits'] for p in h['pieces']}
        got += ['%s | %s | без числа' % (slug, a['key']) for slug, b in self.bosses.items() for a in b['others']
                if helpers & set(a.get('pieces') or ())]
        self.assertEqual(sorted(got), sorted(KNOWN.strip().splitlines()))


@there
class TablesTest(unittest.TestCase):
    """Сохранённый расчёт — против таблиц игры той же версии (они есть только у автора)."""

    PROVEN = {(slug, 'azmeri-carnivorous-plant-vine-cascade') for slug in ('brambleghast', 'rootgrasp')}

    @classmethod
    def setUpClass(cls):
        if not (ROOT / 'work' / 'bestiary' / 'gamedata' / VERSION).is_dir():
            raise unittest.SkipTest('нет таблиц игры %s (work/bestiary/gamedata)' % VERSION)
        cls.T = calc.Tables(VERSION, ROOT)
        cls.manual = base.read(SRC / 'manual.json')
        cls.bosses = base.read(SRC / ('calc-%s.json' % VERSION))['bosses']

    def recount(self, manual):
        """Удары всех боссов заново: {слаг: (удары, другие приёмы без числа, счёт)}."""
        out = {}
        for slug, b in self.bosses.items():
            row = dict(b, forms=not any(a.get('who') is not None for a in base.cards(b)))
            attacks_, _hand, held, count = calc.attacks_of(self.T, row, manual)
            out[slug] = attacks_, held, count
        return out

    def test_the_former_hits_are_the_same(self):
        """Главное: помощники сцены прибавили карточки и не изменили ни одной прежней — ни числа, ни имени, ни ответа «Что спасает».
        Ответ сменился только у PROVEN, и только с «не найдено» на «спасает»: красная вспышка тела была ничьей, а она — запуск помощника."""
        plain, now = self.recount({k: v for k, v in self.manual.items() if k != 'scene'}), self.recount(self.manual)
        added, proven = 0, set()
        for slug, (was, held, _count) in plain.items():
            mine, mine_held, count = now[slug]
            own = [a for a in mine if 'scene' not in a]
            for i, (old, new) in enumerate(zip(was, own)):
                if old['def'] != new['def']:
                    self.assertEqual((old['def'], new['def']), ([None, None, 0], [1, 1, 0]), (slug, old['key']))
                    proven.add((slug, old['key']))
                    own[i] = dict(new, **{'def': old['def']})
            self.assertEqual(own, was, slug)
            self.assertEqual([a for a in mine_held if 'scene' not in a], held, slug)
            self.assertEqual((count['lost'], count['unplaced']), ([], []), slug)
            new = [a for a in mine + mine_held if 'scene' in a]
            added += len(new)
            self.assertEqual(bool(new), any(mid in x['ids'] for x in self.manual['scene'] for mid in self.bosses[slug]['ids']), slug)
        self.assertGreater(added, 0)
        self.assertEqual(proven, self.PROVEN)

    def test_the_number_is_of_the_helper(self):
        """Число удара на каждом уровне — умения самого помощника: его множитель, его строки уровней."""
        index, seen = self.T.effect_by_id(), 0
        for slug, b in self.bosses.items():
            for a in b['attacks']:
                if 'scene' not in a:
                    continue
                own = {x['id'] for mid in b['ids'] if self.T.variety(mid) for x in calc.Monster(self.T, mid).effects}
                both = any(h.get('both') and h['name'] == a['name'] for x in self.manual['scene'] if set(x['ids']) & set(b['ids'])
                           for h in x['hits'])
                self.assertTrue({s for ids in a['helpers'].values() for s in ids} <= own, (slug, a['key']))
                self.assertEqual(set(a['scene']) & own, set(a['scene']) if both else set(), (slug, a['key']))    # both — у обоих
                self.assertEqual(sorted(a['levels'], key=int), [str(lv) for lv in b['levels']['list']], slug)
                for lv, e in a['levels'].items():
                    parts = [calc.Monster(self.T, who).piece(self.T.effect(index[p]), int(lv)) for p, who in a['scene'].items()]
                    best = max(calc.total(p['types']) * p.get('centre', 1) for p in parts if p)
                    self.assertAlmostEqual(calc.total(e['types']) / best, 1, delta=0.01, msg='%s %s %s' % (slug, a['key'], lv))
                    seen += 1
        self.assertGreater(seen, 0)

    def test_the_cooldown_of_a_record(self):
        """Перезарядка, названная в записи, не выдумана: 0 (на странице её нет) или перезарядка своего умения этого помощника."""
        for x in self.manual['scene']:
            own = {calc.cooldown(s) for s in calc.Monster(self.T, x['who']).effects}
            for h in x['hits']:
                self.assertIn(h.get('cd') or 0, own | {0}, (x['who'], h['name']))

    def test_the_marks_know_the_helpers(self):
        """Тело каждого помощника — в таблице красных меток: без неё удар с красной вспышкой обещал бы блок."""
        for x in self.manual['scene']:
            self.T.no_red(x['who'])         # нет в таблице — стоп с командой marks.py


if __name__ == '__main__':
    unittest.main()
