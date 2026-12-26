# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Раздел «Боссы»: сила взмаха и снаряд, который сам не ранит.

До 25.12.2026 у удара вблизи брался главный набор статов умения, а каждый взмах бьёт своим: обычная атака Элзары — ×0,8, второй
взмах Бурголома — ×1,6. И число бралось с клинков Кабалы и Манассы, у которых стоит «урона не наносит», — а ранит их взрыв.
Проверяется: как набор взмаха читается из файла тела, что без замера число не падает, что урон снаряда измеренного вида в число
не идёт, а сам он стоит со своим взрывом, что у прочих видов число прежнее, что осколок двойника Ямы бьёт вместе со взрывом, что
замеры по записям боёв сходятся с числами раздела и что изменились только удары, названные в CHANGED.
Правила — work/site/tools/bosses/RULES.md, «Правила движка», 11 и 12, «Как куски собраны в удары».

Запуск: python -X utf8 -m unittest catalog.test_boss_swings"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_boss_helpers as base  # noqa: E402  (игра для проверки: Game, attack, launch, attacks)
import test_boss_partners as mates  # noqa: E402  (ручной слой с напарником: partners)
import test_boss_pieces as pieces  # noqa: E402  (check.py раздела)
import test_boss_strength as power  # noqa: E402  (чары: spell)

ROOT, SRC, VERSION, calc, marks, there = base.ROOT, base.SRC, base.VERSION, base.calc, base.marks, base.there
attack, launch, attacks, spell, BOSS = base.attack, base.launch, base.attacks, power.spell, base.BOSS
partners, MATE = mates.partners, mates.MATE
FLAG, TO_FIRE = 'base_deal_no_damage', power.TO_FIRE
# Все удары, чьё число изменили правила 11 и 12, на 1.0.1.2.2: страница, удар, верх каждого типа на верхнем уровне страницы,
# было → стало; «снят» — карточки больше нет, её снаряд стоит в карточке взрыва
CHANGED = '''
amatili | melee-at-animation-speed | physical 1202 → physical 961
atziri | elemental-spear-combo | physical 1567 → fire 3760 physical 627
atziri-the-fell-serpent | elemental-spear-combo | physical 1855 → fire 4453 physical 742
balbala | melee-at-animation-speed | physical 106 → physical 64
caedron | melee-at-animation-speed | physical 1369 → physical 2191
captain-hartlin | melee-at-animation-speed | physical 471 → physical 377
elzarah-the-cobra-lord | melee-at-animation-speed | physical 155 → physical 124
ihemod | melee-at-animation-speed | physical 1134 → physical 907
ixlitzi | melee-at-animation-speed | physical 300 → physical 240
kabala | decelerating-projectile-serpent-clan | physical 519 → снят
lythara-the-wayward-spear | combo | physical 452 → physical 502
malgor | melee-at-animation-speed | physical 1134 → physical 907
manassa | decelerating-projectile-serpent-clan | physical 4044 → снят
manoki | unhinged-combo | physical 1142 → physical 1941
morwyn | combo | physical 1442 → physical 1602
netor | melee-at-animation-speed | physical 893 → physical 536
pirasha | melee-at-animation-speed | physical 1001 → physical 601
precursor-extractor | melee-at-animation-speed-lightning | lightning 1602 physical 601 → lightning 2403 physical 400
precursor-separator | melee-at-animation-speed-fire | fire 1602 physical 601 → fire 2403 physical 400
rathbreaker | melee-at-animation-speed | physical 131 → physical 210
serath | melee-at-animation-speed | physical 1134 → physical 907
siro | melee-at-animation-speed | physical 454 → physical 272
torrek-of-the-drowned-fleet | melee-at-animation-speed | physical 801 → physical 641
vasya | combo | physical 1442 → physical 1602
viper-napuatzi | combo | physical 435 → physical 484
viper-napuatzi-map | combo | physical 1442 → physical 1602
ytzara | melee-at-animation-speed | physical 1202 → physical 961
'''
# Записи нет — число осталось (безопасная сторона): удары, чьё число держится на снаряде с флагом «урона не наносит», и удары, у
# которых взмахи слабее главного набора, а замера нет
FLAG_STAYS = {
    'atziri lightning-spear-proj': 2534, 'blackjaw fireball': 11, 'eater-of-flesh mortar': 230, 'high-priest souler-coaster': 5254,
    'ishtaroth ball': 94, 'jamanra ball': 36, 'kosis flurry-projectile-fire': 1095, 'kosis flurry-projectile-lightning': 657,
    'kosis projectile-spammable-lightning': 2463, 'kosis-the-revelation flurry-projectile-fire': 1095,
    'kosis-the-revelation flurry-projectile-lightning': 657, 'kosis-the-revelation projectile-spammable-lightning': 2463,
    'oloton fireball': 67, 'ranbu-the-pale-shaman 1-swap-mortar': 9, 'stormgore-the-guardian fireball': 72,
    'uhtred apparition-orbs': 438, 'xipocado tablet-warp': 6195, 'xolotl fireball': 68, 'xolotl-the-forgotten fireball': 68}
MAIN_STAYS = {'bortol melee-at-animation-speed', 'clawcrunch melee-at-animation-speed', 'lythara-the-wayward-spear combo',
              'mimbok melee-at-animation-speed', 'morwyn combo', 'rotgut melee-at-animation-speed', 'skab melee-at-animation-speed', 'vasya combo',
              'viper-napuatzi combo', 'viper-napuatzi-map combo'}
# Кто бьёт не главным набором статов: умение | наборы его взмахов | страницы. Всего 62 карточки, снято с 1.0.1.2.2. Список живёт и на
# следующих версиях игры: по нему SwungTest называет взмахи, которые сдвинулись
SWUNG = '''
AtziriElementalSpearCombo | главный, MeleeAtAnimationSpeedFire60Convert, MeleeAtAnimationSpeedLightning60Convert | atziri atziri-the-fell-serpent
DTTYamaJumpForwards | главный, DTTYamaJumpCleave | yama-the-white yama-the-white-map
DTTYamaJumpForwardsShort | главный, DTTYamaJumpCleave | yama-the-white yama-the-white-map
MAASBaronEndgameBasic | главный, MAASBaronEndgameBasic80 | count-geonor-map
MAASKaruiCaptainBossUnhingedCombo | главный, MAASKaruiCaptainBossUnhingedComboWeapon | manoki tavakai
MAASViperNapuatziCombo | MAASViperNapuatziComboSmallStrike | lythara-the-wayward-spear morwyn vasya viper-napuatzi viper-napuatzi-map
MAASViperNapuatziCombo2 | MAASViperNapuatziComboSmallStrike, MAASViperNapuatziComboLargeStrike | lythara-the-wayward-spear morwyn vasya
MAASViperNapuatziCombo2 | MAASViperNapuatziComboSmallStrike, MAASViperNapuatziComboLargeStrike | viper-napuatzi viper-napuatzi-map
MAASViperNapuatziSerpentStrike | MAASViperNapuatziComboSmallStrike | lythara-the-wayward-spear morwyn vasya viper-napuatzi viper-napuatzi-map
MeleeAtAnimationSpeedBoss | MeleeAtAnimationSpeedComboTEMP60 | balbala netor pirasha siro
MeleeAtAnimationSpeedBoss | MeleeAtAnimationSpeedComboTEMP60, MeleeAtAnimationSpeedComboTEMP80 | amatili ixlitzi ytzara
MeleeAtAnimationSpeedBoss | MeleeAtAnimationSpeedComboTEMP80 | captain-hartlin elzarah-the-cobra-lord ihemod malgor serath
MeleeAtAnimationSpeedBoss | MeleeAtAnimationSpeedComboTEMP80 | torrek-of-the-drowned-fleet
MeleeAtAnimationSpeedBoss | главный, MeleeAtAnimationSpeedComboTEMP60 | brambleghast lythara-the-wayward-spear morwyn pale-angel rootgrasp vasya
MeleeAtAnimationSpeedBoss | главный, MeleeAtAnimationSpeedComboTEMP60 | viper-napuatzi viper-napuatzi-map
MeleeAtAnimationSpeedBoss | главный, MeleeAtAnimationSpeedComboTEMP80 | aberration bahlak bahlak-the-sky-seer count-geonor crizar cualli gulzal
MeleeAtAnimationSpeedBoss | главный, MeleeAtAnimationSpeedComboTEMP80 | ishtaroth jamanra mektul rakkar-the-frozen-talon thraeven
MeleeAtAnimationSpeedBoss | главный, MeleeAtAnimationSpeedComboTEMP80 | kaho kaho-the-fallen-chieftain
MeleeAtAnimationSpeedBoss | главный, MeleeAtAnimationSpeedComboTEMP80, MeleeAtAnimationSpeedComboTEMP140, MeleeAtAnimationSpeedComboTEMP160 | caedron
MeleeAtAnimationSpeedBoss | главный, MeleeAtAnimationSpeedComboTEMP80, MeleeAtAnimationSpeedComboTEMP140, MeleeAtAnimationSpeedComboTEMP160 | rathbreaker
MeleeAtAnimationSpeedComboTEMP | MeleeAtAnimationSpeedComboTEMP70 | bortol rotgut skab
MeleeAtAnimationSpeedComboTEMP | MeleeAtAnimationSpeedComboTEMP80 | mimbok
MeleeAtAnimationSpeedComboTEMP | главный, MeleeAtAnimationSpeedComboTEMP80, MeleeAtAnimationSpeedComboTEMP60 | lim-the-impaler
MeleeAtAnimationSpeedComboTEMP2 | MeleeAtAnimationSpeedComboTEMP50 | clawcrunch
MeleeAtAnimationSpeedFire | главный, MeleeAtAnimationSpeedFire60Convert | precursor-separator
MeleeAtAnimationSpeedLightning | главный, MeleeAtAnimationSpeedLightning60Convert | precursor-extractor
'''
# Осколки Белого Ямы (47-й уровень) на записях: чей, какая доля урона доходит до героя (по земле того же боя, тоже хаосом), сколько
# снято. Отклонённое попадание (×0,6) приведено к целому, щит хаос снимает вдвойне: 164 жизни и 189 щита — 258,5
SHARDS = (
    ('Яма', (.91, .97), (131, 122, 109, 139, 115, 135)),                    # tAvIb1qCQ5k 671,65–693,06 с; первое и последнее — прямо в тело
    ('Яма', (1.00, 1.05), (69 / .6, 70 / .6, 79 / .6, 120)),                # s6U5KJKUXzY 552,23–554,41 с
    ('двойник', (.91, .97), (173, 196, 191, 191)),                          # tAvIb1qCQ5k 652,52; 698,02; 698,12 (два разом)
    ('двойник', (1.00, 1.05), (213, 206)),                                  # s6U5KJKUXzY 504,57; 504,64
    ('двойник', (.67, .82), (167,)),                                        # LO3zzquLlHg 28,02
    ('двойник', (1.12, 1.18), (258.5,)),                                    # vm8aCl_m6VU 791,33
)


class Swinging(base.Game):
    """Та же игра, в которой у тела босса известны взмахи: {умение: [номера наборов]} (table)."""

    table = {}

    def swings(self, _mid, sid):
        return self.table.get(sid) if self.marks else None


class Hot(Swinging):
    """Она же на высоком уровне: стихиям монстра +300 %, как на 80-м."""

    def monster_stats(self, level):
        return dict(super().monster_stats(level), MoreElementalDamage=300)


def swing(*percents, sid='MeleeAtSpeed', kind='melee', **constant):
    """Удар вблизи: percents — сила наборов статов, первый — главный; constant — статы второго набора (его перевод урона)."""
    x = dict(attack(sid, percent=percents[0]), skill=kind)
    x['sets'] = [dict(attack(sid, percent=p)['sets'][0], id='Set%d' % i) for i, p in enumerate(percents)]
    if constant:
        x['sets'][1]['constant'] = constant
    return x


def number(x, used, cls=Swinging, measured=(), **game):
    """Урон удара x на 10-м уровне, когда его взмахи бьют наборами used: [{тип: верх} у каждого куска]; сила главного набора — 2 000."""
    T = cls({BOSS: (200, 0, [x])}, {}, **game)
    T.table = {x['id']: used} if used is not None else {}
    with mock.patch.dict(calc.SWINGS_MEASURED, {(x['id'], i): '…' for i in measured}):
        return [{t: round(v[1]) for t, v in p['types'].items()} for p in calc.Monster(T, BOSS).parts(x, 10)]


def mute(sid, kind='decelerating_projectile', high=150, a_minute=0, flag=True, cd=0):
    """Снаряд-чары с записанным уроном попадания и (flag) с флагом «урона не наносит»."""
    x = dict(spell(sid, high=high, a_minute=a_minute), skill=kind, perLevel=[{'Cooldown': cd * 1000}])
    x['sets'][0]['implicit'] = [FLAG] if flag else []
    return x


def tie(hit, *by):
    """Ручной слой с одним запуском."""
    return {'launched': [{'hit': hit, 'by': list(by), 'why': '…'}]}


@there
class FileTest(unittest.TestCase):
    """Каким набором бьёт взмах — из файла тела (marks.py)."""

    @staticmethod
    def body(clips, extends='Metadata/Parent', views=''):
        """Текст .ao: clips — {анимация: [(время, номер набора или None)]}; None — номера у взмаха нет."""
        def pattern(at, i):
            return dict({'key_frames': [[at, 0.0], [at + 0.2, 1.0]]}, **({} if i is None else {'damage_statset_index': i}))
        rows = [dict({'name': n, 'events': []}, **({'melee_data': {'damage_patterns': [pattern(*p) for p in ps]}} if ps else {}))
                for n, ps in clips.items()]
        return 'version 3\nextends "%s"\n\nMelee\n{\n%s\tanimations = \'%s\'\n}\n' % (extends, views, json.dumps(rows))

    def client(self, **files):
        files = {'Metadata/Monsters/%s.ao' % n: t for n, t in files.items()}
        got = marks.Client(SimpleNamespace(text=files.__getitem__, where=str))
        got.read(['Metadata/Monsters/Boss.ao'])
        return got

    def test_the_number_stands_at_the_swing(self):
        """Номер набора — у взмаха; поля нет — главный (0). Своя запись движения важнее, чем у предка; без взмахов движения нет."""
        got = self.client(Boss=self.body({'slam': [(0.5, 3)], 'idle': []}, 'Metadata/Monsters/Base'),
                          Base=self.body({'slam': [(0.5, 7)], 'combo': [(0.4, None), (0.9, 6)]}))
        self.assertEqual(got.swings('Metadata/Monsters/Boss.ao'), {'slam': [3], 'combo': [0, 6]})

    def test_a_window_takes_its_own_swings(self):
        """Отрезок view_of берёт взмахи анимации-источника, которые начинаются в его окне, а свои, записанные под его именем, — следом."""
        cut = ('\tview_of = "long"\n\t\tview_name = "first"\n\t\tview_end = 1000\n'
               '\tview_of = "long"\n\t\tview_name = "rest"\n\t\tview_begin = 1000\n'
               '\tview_of = "long"\n\t\tview_name = "tail"\n\t\tview_begin = 5000\n')
        clips = {'long': [(0.5, 1), (1.0, 2), (3.0, 4)], 'first': [(0.2, 6)]}
        got = self.client(Boss=self.body(clips, views=cut)).swings('Metadata/Monsters/Boss.ao')
        self.assertEqual({n: got.get(n) for n in ('long', 'first', 'rest', 'tail')},
                         {'long': [1, 2, 4], 'first': [1, 6], 'rest': [2, 4], 'tail': None})

    def test_all_the_motions_of_the_skill(self):
        """Умению — наборы всех движений его действия во всех стойках; движение без взмахов бьёт событием, главным набором (0). Своего
        действия у тела нет — играет обычная атака (Melee), нет и её — умения в ответе нет, как и удара не вблизи."""
        acts = marks.parse_act('animated_object "Metadata/Monsters/Boss.ao"\n{\n\tMelee = "one, two";\n\tSlam = "one";\n\tFar = "bare";\n'
                               '\tstance stance2\n\t{\n\t\tMelee = "three";\n\t}\n}\n')
        client = SimpleNamespace(acts=lambda _p: acts, swings=lambda _p: {'one': [2], 'two': [2, 3], 'three': [5]})
        rows = [('A', 'melee', 'Melee'), ('B', 'melee', 'Slam'), ('C', 'melee', 'Far'), ('D', 'geometry_attack', 'Melee'),
                ('E', 'melee', 'Nothing')]
        self.assertEqual(marks.blows(client, 'boss.act', 'boss.ao', rows), {'A': [2, 3, 5], 'B': [2], 'C': [0], 'E': [2, 3, 5]})
        del acts['Melee']
        self.assertEqual(marks.blows(client, 'boss.act', 'boss.ao', rows), {'B': [2], 'C': [0]})


@there
class SwingTest(unittest.TestCase):
    """Число удара вблизи — по наборам его взмахов: на игре для проверки."""

    def test_a_stronger_swing_is_the_number(self):
        """Взмах сильнее главного набора — число удара, сразу по файлам, и главного рядом нет: им никто не бьёт. Слабый взмах рядом
        с сильным — не потеря."""
        for x, used, want in ((swing(100, 60, 160), [0, 1, 2], 3200), (swing(100, 60, 160), [2], 3200),
                              (swing(100, 160, 60), [2], 2000)):       # набора ×1,6 ни один взмах не берёт — и числа его нет
            self.assertEqual(max(p['physical'] for p in number(x, used)), want, used)
        self.assertEqual(number(swing(100, 60, 160), [2]), [{'physical': 3200}])

    def test_never_down_without_a_recording(self):
        """Все взмахи слабее главного набора: измерены — их число, не измерен хоть один — главный набор. «Слабее» — хоть для одного
        героя: взмах стихией в сумме сильнее, а герою с сопротивлением слабее — без замера считаются оба, и удар назван."""
        x = swing(100, 60, 80)
        for used, measured, want in (([1], (), 2000), ([1], (1,), 1200), ([1, 2], (1,), 2000), ([1, 2], (1, 2), 1600),
                                     ([0, 1], (), 2000)):
            self.assertEqual(max(p['physical'] for p in number(x, used, measured=measured)), want, (used, measured))
        T = Swinging({BOSS: (200, 0, [x])}, {})
        for used, told in (([1], True), ([0, 1], False), ([5], False), (None, False)):
            T.table = {x['id']: used}
            self.assertEqual(calc.Monster(T, BOSS).unproven(x, 10), told, used)
        x, fire = swing(100, 80, **{TO_FIRE: 60}), {'physical': 640, 'fire': 3840}      # с 75% сопротивления — 1 600, у главного — 2 000
        self.assertEqual(number(x, [1], Hot), [{'physical': 2000}, fire])
        self.assertEqual(number(x, [1], Hot, measured=[1]), [fire])
        T = Hot({BOSS: (200, 0, [x])}, {})
        T.table = {x['id']: [1]}
        self.assertTrue(calc.Monster(T, BOSS).unproven(x, 10))

    def test_the_set_brings_its_own_conversion(self):
        """У набора взмаха свой перевод урона: огонь получает прибавку уровня, и взмах с тем же множителем сильнее. Физический взмах
        рядом не пропадает: герою без брони, но с сопротивлением больнее он. У каждого взмаха — своё имя (from): строки
        карточки сайта различают куски по нему."""
        x = swing(100, 100, **{TO_FIRE: 60})
        self.assertEqual(number(x, [0, 1], Hot), [{'physical': 2000}, {'physical': 800, 'fire': 4800}])
        T = Hot({BOSS: (200, 0, [x])}, {})
        T.table = {x['id']: [0, 1]}
        got, _hand, _held, _count = calc.attacks_of(T, {'ids': [BOSS], 'levels': {'list': [10]}}, {})
        e = got[0]['levels']['10']
        self.assertEqual((e['from'], e['types'], [(p['from'], p['types']) for p in e['more']]),
                         ('Set1', {'physical': [800, 800], 'fire': [4800, 4800]}, [('MeleeAtSpeed', {'physical': [2000, 2000]})]))

    def test_when_the_main_set_is_the_answer(self):
        """Главный набор: о взмахах файлы молчат, номера у умения нет, удар не вблизи, метки не читаны (--no-marks)."""
        x = swing(100, 160)
        for used, skill, game in ((None, x, {}), ([7], x, {}), ([1], swing(100, 160, kind='geometry_attack'), {}), ([1], x, {'marks': False})):
            self.assertEqual(number(skill, used, **game), [{'physical': 2000}], (used, skill['skill'], game))


@there
class MuteTest(unittest.TestCase):
    """Снаряд с флагом «урона не наносит», у которого урон записан: на игре для проверки."""

    ONE = power.LawTest.ONE

    def test_the_number_beside_the_flag(self):
        """Измеренный вид снаряда: попадание не в счёт, урон в секунду — в счёт. Без флага и у прочих видов число остаётся."""
        def kinds(x):
            return {p['how']: round(sum(v[1] for v in p['types'].values()), 2) for p in calc.Monster(power.game(), power.STRONG).parts(x, 10)}
        self.assertTrue(calc.MUTE_KINDS and all(calc.MUTE_KINDS.values()))
        for kind in calc.MUTE_KINDS:
            self.assertEqual(kinds(mute('GSOrb', kind)), {}, kind)
            self.assertEqual(kinds(mute('GSOrb', kind, flag=False)), {'hit': self.ONE}, kind)
            self.assertEqual(list(kinds(mute('GSOrb', kind, a_minute=600))), ['dot'], kind)
        for kind in ('monster_projectile_spell', 'monster_mortar', 'geometry_projectiles_spell', 'trigger_beam', 'geometry_spell'):
            self.assertEqual(kinds(mute('GSOrb', kind)), {'hit': self.ONE}, kind)

    def test_the_words_bring_it_to_its_burst(self):
        """Взрыв с теми же словами id: карточка одна, число — взрыва, и второго числа нет. Запись ручного слоя о них же ничего не
        меняет: снаряд уже стоит с ним."""
        skills = [mute('MPSGolemOrb', high=900), spell('GSGolemOrbImpact')]
        got, count = attacks(skills, {}, {})
        self.assertEqual(list(got), ['orb'])
        self.assertEqual((got['orb']['levels']['10']['types']['physical'][1], 'more' in got['orb']['levels']['10']), (self.ONE, False))
        self.assertEqual(count['unplaced'], [])
        self.assertEqual(attacks(skills, {}, {}, tie('GSGolemOrbImpact', 'MPSGolemOrb')), (got, count))

    def test_alone_it_is_an_error(self):
        """Слова id со взрывом не сводят: карточки у снаряда нет, и расчёт называет его — а не молчит. Взрыв назван ручным слоем —
        снаряд стоит куском его карточки, и ключ, имя и число — взрыва. Урона у снаряда не записано — называть нечего."""
        skills = [mute('MPSGolemFireball', high=900, cd=6), spell('GSGolemExplosion'), attack('GAGolemSlam')]
        got, count = attacks(skills, {}, {})
        self.assertEqual((list(got), count['unplaced']), (['explosion', 'slam'], ['MPSGolemFireball']))
        plain = got['explosion']
        got, count = attacks([mute('MPSGolemFireball', high=0)] + skills[1:], {}, {})
        self.assertEqual((list(got), count['unplaced']), (['explosion', 'slam'], []))
        got, count = attacks(skills, {}, {}, tie('GSGolemExplosion', 'MPSGolemFireball'))
        self.assertEqual((list(got), count['unplaced'], count['tied']),
                         (['explosion', 'slam'], [], [('GSGolemExplosion', 'MPSGolemFireball')]))
        self.assertEqual((got['explosion']['pieces'], got['explosion']['name'], got['explosion']['cd']),
                         (['GSGolemExplosion', 'MPSGolemFireball'], plain['name'], 6))
        self.assertEqual(got['explosion']['levels'], plain['levels'])

    def test_a_launch_with_its_own_damage(self):
        """Запуск, который ранит и сам, остаётся своей карточкой, а удару отдаёт перезарядку — только когда своей у него нет.
        Запусков два — меньшая из их перезарядок."""
        for cd, want in ((0, 21), (5, 5)):
            skills = [attack('GAGolemTotem', cd=21), attack('LGGolemOrbit', cd=cd)]
            plain = attacks(skills, {}, {})[0]
            got, _count = attacks(skills, {}, {}, tie('LGGolemOrbit', 'GAGolemTotem'))
            self.assertEqual((list(got), got['orbit']['cd'], got['totem']), (list(plain), want, plain['totem']))
            self.assertEqual(dict(got['orbit'], cd=cd), plain['orbit'])
        two = [attack('GAGolemTotem', cd=21), attack('GAGolemPillar', cd=9), attack('LGGolemOrbit')]
        self.assertEqual(attacks(two, {}, {}, tie('LGGolemOrbit', 'GAGolemTotem', 'GAGolemPillar'))[0]['orbit']['cd'], 9)

    def test_a_record_for_another_boss(self):
        """У босса нет удара записи или её запуска — запись его не касается."""
        skills = [mute('MPSGolemFireball'), spell('GSGolemExplosion')]
        for hit, start in (('GSOther', 'MPSGolemFireball'), ('GSGolemExplosion', 'MPSOther')):
            got, count = attacks(skills, {}, {}, tie(hit, start))
            self.assertEqual((got, count), attacks(skills, {}, {}))

    def test_what_nobody_measured_is_named(self):
        """Число, которое держится на снаряде с флагом неизмеренного вида, и взмахи без замера расчёт называет: по ним и искать записи.
        Взрыв в той же карточке не слабее — от флага число не зависит, и карточки в списке нет."""
        T = Swinging({BOSS: (200, 0, [
            swing(100, 60, sid='MeleeAtSpeed'), mute('GSGolemOrb', 'monster_mortar'), mute('GSGolemRay'),
            mute('MPSGolemShard', 'monster_projectile_spell', 160), spell('GSGolemShardImpact'),
            mute('MPSGolemSpark', 'monster_projectile_spell'), spell('GSGolemSparkImpact')])}, {})
        T.table = {'MeleeAtSpeed': [1]}
        count = calc.attacks_of(T, {'ids': [BOSS], 'levels': {'list': [10]}}, {})[3]
        self.assertEqual((count['flagged'], [ids for _key, ids in count['unproven']]),
                         ([('orb', ['GSGolemOrb']), ('shard', ['MPSGolemShard'])], [['MeleeAtSpeed']]))

    def test_the_sum_of_the_shard_and_its_burst(self):
        """Удар с sum ручного слоя: кусков два, и герой получает оба — число каждого типа складывается, вниз и вверх, на каждом уровне;
        рядом ничего не спрятано, а в списке чисел без записи его нет. Без sum — наибольший кусок, и в списке он есть: удар
        напарника назван, как и удар босса. Пропало число у одного куска — у удара числа нет: половина суммы обманула бы."""
        shard, burst = mute('MPSMateShard', 'monster_projectile_spell', 300), dict(spell('GSMateBurst'), skill='geometry_spell')

        def card(*skills, **more):
            hit = dict({'key': 'shard', 'name': 'Shard', 'pieces': [x['id'] for x in skills]}, **more)
            got, count = attacks([attack('GAGolemSlam')], {}, {MATE: list(skills)}, partners(hit))
            return got['mate-shard'], count
        whole, count = card(shard, burst, sum=True)
        alone, named = card(shard, burst)
        one = {x['id']: card(x)[0]['levels'] for x in (shard, burst)}
        for lv, e in whole['levels'].items():
            parts = [one[x['id']][lv]['types']['physical'] for x in (shard, burst)]
            self.assertEqual([round(v, 1) for v in e['types']['physical']], [round(a + b, 1) for a, b in zip(*parts)])
            self.assertEqual((sorted(e), alone['levels'][lv]['types']['physical']), (sorted(one[burst['id']][lv]), max(parts, key=max)))
        self.assertEqual((whole['sum'], count['flagged'], count['unplaced']), (True, [], []))
        self.assertEqual(named['flagged'], [('mate-shard', ['MPSMateShard'])])
        broken, count = card(shard, launch('GSMateBurst', 'empty_action_spell'), sum=True)
        self.assertTrue(broken['unknown'])

    def test_a_dead_record_is_an_error(self):
        """check.py: босса, у которого есть и запуск, и удар, нет — ошибка раздела."""
        def said(*cards):
            out, sec = [], SimpleNamespace(bosses={'golem': {'attacks': list(cards), 'others': []}})
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp) / 'work' / 'site' / 'src' / 'bosses'
                folder.mkdir(parents=True)
                (folder / 'manual.json').write_text(json.dumps(tie('GSBurst', 'MPSOrb')), encoding='utf-8')
                pieces.check.check_launched(Path(tmp), sec, lambda kind, text: out.append(text))
            return out
        self.assertEqual(said({'pieces': ['GSBurst', 'MPSOrb']}), [])
        self.assertEqual(said({'pieces': ['GSBurst']}, {'pieces': ['MPSOrb']}), [])
        for cards in ((), ({'pieces': ['GSBurst']},), ({'pieces': ['MPSOrb']},)):
            self.assertRegex(' '.join(said(*cards)), '^GSBurst <- MPSOrb .*no boss has both')

    def test_check_py_asks_about_the_records(self):
        """check.py и правда зовёт эту проверку, до чтения страниц."""
        check, stop = pieces.check, RuntimeError('дальше — страницы')
        with mock.patch.object(check.P, 'Section', return_value=SimpleNamespace(bosses={})), mock.patch.object(check, 'check_scene'), \
                mock.patch.object(check, 'check_launched') as asked, mock.patch.object(check, 'check_whole', side_effect=stop):
            self.assertRaises(RuntimeError, check.main, [str(ROOT), str(ROOT)])
        self.assertEqual(asked.call_count, 1)


@there
class SwungTest(power.RealTables):
    """Чьи взмахи бьют не главным набором — на любой версии игры, чьи таблицы лежат рядом."""

    maxDiff = None

    def test_who_swings_with_another_set(self):
        """Взмахи — те, что в SWUNG, у боссов, их напарников и помощников. Не те — названы страница, умение, было → стало."""
        want = {(slug, sid): sets for sid, sets, slugs in (row.split(' | ') for row in SWUNG.strip().splitlines()) for slug in slugs.split()}
        got = {}
        for slug, b in self.saved.items():
            cards = base.cards(b)
            shown = {p for a in cards for p in a['pieces']}
            aids = [i for a in cards for i in (a.get('mate'), *(a.get('scene') or {}).values(), *(
                self.T.helper(start) for by in (a.get('helpers') or {}).values() for start in by))]
            for m in [calc.Monster(self.T, i) for i in dict.fromkeys(b['ids'] + aids) if i and self.T.variety(i)]:
                for x in m.effects:
                    used = m._used(x)
                    if x['id'] in shown and used != [0]:
                        got.setdefault((slug, x['id']), []).append(', '.join(x['sets'][i]['id'] if i else 'главный' for i in used))
        got = {k: ' / '.join(dict.fromkeys(v)) for k, v in got.items()}
        self.assertEqual(['%s, %s: %s → %s' % (*k, want.get(k, 'главный'), got.get(k, 'главный'))
                          for k in sorted({*want, *got}) if want.get(k) != got.get(k)], [],
                         'взмахи сдвинулись. Новая версия игры — посмотреть числа этих ударов и вписать новые наборы в SWUNG. Версия та же — '
                         'наборы взмахов потеряны: заново marks.py из этого проекта, потом calc.py (RULES.md, правило 12)')


@there
@unittest.skipUnless(VERSION == '1.0.1.2.2', 'числа — для 1.0.1.2.2')
class RealTest(power.RealTables):
    """Таблицы игры (они есть только у автора) и числа раздела."""

    maxDiff = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manual = base.read(SRC / 'manual.json')

    def monster(self, slug):
        return calc.Monster(self.T, next(i for i in self.saved[slug]['ids'] if self.T.variety(i)))

    def recount(self, slugs, T, manual):
        """Удары боссов заново: {слаг: {ключ: удар}}."""
        out = {}
        for slug in slugs:
            row = dict(self.saved[slug], forms=not any(a.get('who') is not None for a in base.cards(self.saved[slug])))
            got, _hand, held, count = calc.attacks_of(T, row, manual)
            self.assertEqual(count['unplaced'], [], slug)
            out[slug] = {a['key']: a for a in got + held}
        return out

    def test_the_swings_measured(self):
        """Элзара и Сайро: снятое с героя сходится с набором взмаха, а главным набором столько не выходит. Броня героя — по другому
        удару того же боя: сколько она оставила от силы, которая у него в файлах."""
        def left(raw, armour):
            return raw * (1 - armour / (armour + 10 * raw))
        for slug, level, armour, seen, sets in (('elzarah-the-cobra-lord', 24, 542, (72, 51), {3: .8}),
                                                ('siro', 58, 2355, (122,), {2: .6})):
            m = self.monster(slug)
            (x,) = [x for x in m.effects if x['id'] == 'MeleeAtAnimationSpeedBoss']
            self.assertEqual(self.T.swings(m.id, x['id']), list(sets), slug)
            whole = m._set_damage(x, x['sets'][0], level)['types']['physical']
            for i, times in sets.items():
                part = m._set_damage(x, x['sets'][i], level)['types']['physical']
                self.assertAlmostEqual(part[1] / whole[1], times, places=3)
                self.assertTrue(all(left(part[0], armour) - 1 <= n <= left(part[1], armour) + 1 for n in seen), slug)
            self.assertLess(min(seen), left(whole[0], armour), slug)
            self.assertEqual([round(v) for v in m.piece(x, level)['types']['physical']], [round(v) for v in part])

    def test_the_mute_projectile_measured(self):
        """У Кабалы семь клинков прошли сквозь героя (gkN-b1225TM): попадания у клинка нет, хотя записано 285–427."""
        m = self.monster('kabala')
        blade, = [x for x in m.effects if x['id'] == 'DeceleratingProjectileSerpentClanBoss']
        self.assertIsNone(m.piece(blade, 21))
        with mock.patch.dict(calc.MUTE_KINDS, clear=True):
            self.assertEqual([round(v) for v in m.piece(blade, 21)['types']['physical']], [285, 427])

    def test_the_shards_of_yama_and_of_his_doubles(self):
        """Осколок самого Ямы снял столько, сколько один взрыв, а не взрыв с осколком; осколок двойника восемь раз — больше
        самого сильного взрыва, и карточка «Двойники Ямы: Снаряды» обещает ровно столько. Поэтому один флаг числа не решает."""
        def shown(key):
            return next(a for a in self.saved['yama-the-white']['attacks'] if a['key'] == key)['levels']['47']['types']['chaos']
        m, clone = self.monster('yama-the-white'), calc.Monster(self.T, 'Metadata/Monsters/YamaBoss/YamaBossClone')
        his, = [x for x in m.effects if x['id'] == 'MPSYamaJumpBackwardsProjectiles']
        its, = [x for x in clone.effects if x['id'] == 'MPSYamaCloneTotemStrike']
        self.assertEqual((his['skill'], calc.flagged(his), its['skill'], calc.flagged(its)), ('monster_projectile_spell', True) * 2)
        burst, both = shown('projectile-ground'), shown('doubles-projectile')
        for x, body, want in ((his, m, burst), (its, clone, [b - a for a, b in zip(burst, both)])):
            for a, b in zip(body.piece(x, 47)['types']['chaos'], want):
                self.assertAlmostEqual(a, b, delta=0.1)
        for whose, (least, most), seen in SHARDS:
            low, high = burst if whose == 'Яма' else both
            self.assertTrue(all(low * least <= n <= high * most for n in seen), (whose, seen))
            if whose == 'Яма':
                self.assertLess(max(seen), 2 * low * least)                 # со своим уроном осколка вышло бы вдвое
            else:
                self.assertGreater(min(seen), burst[1] * most)

    def test_only_the_named_hits_changed(self):
        """Правила 11 и 12 изменили ровно удары из CHANGED: у всех боссов, где есть взмахи других наборов, снаряды с флагом и запуски
        ручного слоя, прочие удары прежние. У остальных боссов правилам нечего менять."""
        class Before(calc.Tables):
            def swings(self, _mid, _sid):
                return None
        tied = {s for x in self.manual['launched'] for s in (x['hit'], *x['by'])}
        slugs = [slug for slug, b in self.saved.items() for m in [calc.Monster(self.T, i) for i in b['ids'] if self.T.variety(i)]
                 if any(calc.flagged(x) or x['id'] in tied or (self.T.swings(m.id, x['id']) or [0]) != [0] for x in m.effects)]
        slugs = list(dict.fromkeys(slugs))
        now = self.recount(slugs, self.T, self.manual)
        with mock.patch.dict(calc.MUTE_KINDS, clear=True):
            was = self.recount(slugs, Before(VERSION, ROOT), {k: v for k, v in self.manual.items() if k != 'launched'})

        def says(a, slug):
            e = a['levels'][str(self.saved[slug]['levels']['list'][-1])]
            return ' '.join('%s %d' % (t, round(calc.tidy(hi))) for t, (_lo, hi) in sorted(e['types'].items()))      # как на странице
        got = []
        for slug in slugs:
            old, new = was[slug], now[slug]
            self.assertEqual(list(new), [k for k in old if k in new], slug)           # новых карточек нет, порядок прежний
            for key, a in old.items():
                if key not in new:
                    got.append('%s | %s | %s → снят' % (slug, key, says(a, slug)))
                elif 'levels' in a and any(a['levels'][lv]['types'] != e['types'] or a['levels'][lv]['how'] != e['how']
                                           for lv, e in new[key]['levels'].items()):
                    got.append('%s | %s | %s → %s' % (slug, key, says(a, slug), says(new[key], slug)))
        self.assertEqual(sorted(got), sorted(CHANGED.strip().splitlines()))
        # и эти же числа стоят в сохранённом расчёте
        for slug in slugs:
            shown = {a['key']: a for a in self.saved[slug]['attacks']}
            for key, a in now[slug].items():
                if 'levels' in a and key in shown:
                    self.assertEqual(calc.tidy(copy.deepcopy(a['levels'])), shown[key]['levels'], (slug, key))

    def test_what_stays_on_the_safe_side(self):
        """Удары без записи — поимённо, как их называет расчёт: число со снаряда с флагом и главный набор вместо более слабых взмахов."""
        flags, mains = {}, set()
        for slug, b in self.saved.items():
            if not any(calc.flagged(x) or self.T.swings(m.id, x['id']) for m in (
                    calc.Monster(self.T, i) for i in b['ids'] if self.T.variety(i)) for x in m.effects):
                continue
            row = dict(b, forms=not any(a.get('who') is not None for a in base.cards(b)))
            count, shown = calc.attacks_of(self.T, row, self.manual)[3], {a['key']: a for a in b['attacks']}
            for key, _ids in count['flagged']:
                e = shown[key]['levels'][str(b['levels']['list'][-1])]
                flags['%s %s' % (slug, key)] = round(calc.total(e['types']))
            mains |= {'%s %s' % (slug, key) for key, _ids in count['unproven']}
        self.assertEqual((flags, mains), (FLAG_STAYS, MAIN_STAYS))

    def test_the_cooldown_of_the_launch(self):
        """Божественный арбитр: «Кружащий тотем» — раз в 21 с, «Взрыв молнии клона» — раз в 36 с, по приёмам, которые их выпускают."""
        rows = {a['key']: a['cd'] for a in self.saved['arbiter-of-divinity']['attacks']}
        self.assertEqual((rows['ao-d-p-orbit-totem-orbiter-fwd'], rows['ao-d-p-clone-bolt-detonate']), (21, 36))

    def test_every_record_works(self):
        """Каждая запись launched — у босса раздела и с причиной; запуск стоит в карточке своего удара или при своей."""
        cards = [{p: a['key'] for a in b['attacks'] + b['others'] for p in a['pieces']} for b in self.saved.values()]
        for x in self.manual['launched']:
            self.assertTrue(x['why'], x['hit'])
            for start in x['by']:
                self.assertTrue(any({x['hit'], start} <= set(c) for c in cards), (x['hit'], start))


if __name__ == '__main__':
    unittest.main()
