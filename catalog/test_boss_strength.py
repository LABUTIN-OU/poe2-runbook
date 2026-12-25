# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Раздел «Боссы»: чьей силой бьёт удар.

Атака бьёт силой своего монстра (множитель урона разновидности), а чары и урон в секунду — одной и той же у всех: 0,67. К
стихиям и хаосу прибавляется ещё и уровень монстра. До 25.12.2026 чары считались силой монстра, и в сюжете они были на
странице в 2–6 раз больше, чем в игре. В файлах игры этого нет: закон измерен по записям боёв с числами жизни героя. Проверяется: сам
закон, удар, о котором файлы не говорят, чары он или атака (большее из двух), помощники, и что каждый замер сходится с
числом раздела, а с силой монстра — нет.
Правила — work/site/tools/bosses/RULES.md, «Правила движка», 1, 2 и 9, «Сила чар: замеры».

Запуск: python -X utf8 -m unittest catalog.test_boss_strength"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_boss_helpers as base  # noqa: E402  (игра для проверки: Game, attack, attacks)

ROOT, SRC, VERSION, calc, there = base.ROOT, base.SRC, base.VERSION, base.calc, base.there
STRONG, WEAK = 'Metadata/Monsters/Test/Golem', 'Metadata/Monsters/Test/Imp'
TO_FIRE = 'active_skill_base_physical_damage_%_to_convert_to_fire'


class Later(base.Game):
    """Та же игра на высоком уровне: стихиям монстра +100 %, хаосу +34 % (как у игры на 70-м)."""

    def monster_stats(self, level):
        return {'Damage': 100 * level, 'MoreElementalDamage': 100, 'MoreChaosDamage': 34}


def game(cls=base.Game, strong=200, weak=50):
    """Два монстра, сильный и слабый: множители в процентах, разброса нет."""
    return cls({STRONG: (strong, 0, []), WEAK: (weak, 0, [])}, {})


def spell(sid='GSGolemNova', kind='physical', low=100, high=150, a_minute=0, types=('Spell',), **constant):
    """Чары: попадание от low до high (доли из файла) и, если a_minute, урон в минуту — в одном наборе статов."""
    row = {'spell_minimum_base_%s_damage' % kind: low, 'spell_maximum_base_%s_damage' % kind: high} if high else {}
    if a_minute:
        row['base_%s_damage_to_deal_per_minute' % kind] = a_minute
    level = {'actorLevel': 1, 'baseMultiplier': 0, 'float': row, 'additional': {}, 'flags': []}
    return {'id': sid, 'skill': 'geometry_spell', 'name': None, 'types': types, 'perLevel': [{'Cooldown': 0}],
            'sets': [{'implicit': ['is_area_damage'], 'constant': constant, 'levels': [level], 'baseEff': 1, 'incEff': 0, 'dmgIncEff': 0}]}


def number(T, who, x, level=10):
    """(чем бьёт, {тип: верх}) умения x у монстра who."""
    p = calc.Monster(T, who).piece(x, level)
    return p['how'], {t: round(v[1], 2) for t, v in p['types'].items()}


@there
class LawTest(unittest.TestCase):
    """Закон — на игре для проверки: 150 — доля верха из файла, 3,885209 — множитель игры для чар монстров."""

    ONE = round(150 * 3.885209 * 0.67, 2)

    def test_an_attack_is_as_strong_as_its_monster(self):
        """Атака — урон монстра этого уровня его множителем: у сильного вчетверо больше, чем у слабого."""
        T, x = game(), base.attack('GAGolemSlam')
        self.assertEqual([number(T, who, x) for who in (STRONG, WEAK)], [('hit', {'physical': 2000}), ('hit', {'physical': 500})])

    def test_a_spell_is_the_same_at_every_monster(self):
        """Чары — одно число у сильного и у слабого: множитель разновидности — только у атак."""
        T = game()
        self.assertEqual([number(T, who, spell()) for who in (STRONG, WEAK)], [('hit', {'physical': self.ONE})] * 2)

    def test_damage_per_second_too(self):
        """Урон в секунду — той же силой: и у чар, и у атаки, после которой горит земля («Пылающее копьё» Дрейвена)."""
        T, a_minute = game(), 6000
        want = ('dot', {'fire': round(6000 / 60 * 3.885209 * 0.67 / 0.06, 2)})
        pool = spell(kind='fire', high=0, a_minute=a_minute)
        self.assertEqual([number(T, who, pool) for who in (STRONG, WEAK)], [want] * 2)
        lance = dict(base.attack('GAGolemLance'), sets=[dict(pool['sets'][0], levels=[dict(pool['sets'][0]['levels'][0])])])
        for who in (STRONG, WEAK):
            parts = {p['how']: p['types'] for p in calc.Monster(T, who).parts(lance, 10)}
            self.assertEqual((sorted(parts), parts['dot']['fire'][1]), (['dot', 'hit'], want[1]['fire']))

    def test_the_level_makes_elements_and_chaos_stronger(self):
        """Прибавка уровня — ко всем стихиям и хаосу, каким бы урон ни был сначала: у чар, у урона в секунду и у атаки, ставшей
        огнём; физический урон её не получает."""
        T = game(Later)
        for kind, more in (('physical', 1), ('fire', 2), ('cold', 2), ('lightning', 2), ('chaos', 1.34)):
            how, types = number(T, STRONG, spell(kind=kind))
            self.assertEqual((how, list(types)), ('hit', [kind]))
            self.assertAlmostEqual(types[kind], 150 * 3.885209 * 0.67 * more, delta=0.1, msg=kind)
            how, types = number(T, STRONG, spell(kind=kind, high=0, a_minute=6000))
            self.assertEqual((how, list(types)), ('dot', [kind]))
            self.assertAlmostEqual(types[kind], 6000 / 60 * 3.885209 * 0.67 / 0.06 * more, delta=0.1, msg=kind)
        slam = base.attack('GAGolemSlam')
        slam['sets'][0]['constant'] = {TO_FIRE: 50}
        self.assertEqual(number(T, STRONG, slam), ('hit', {'physical': 1000, 'fire': 2000}))
        turned = number(T, STRONG, spell(**{TO_FIRE: 50}))[1]
        self.assertAlmostEqual(turned['fire'], 2 * turned['physical'], delta=0.1)

    def test_the_files_do_not_say_which(self):
        """Тип умения «атака», а число попадания — чар: чем оно бьёт, файлы не говорят, и берётся большее из двух чтений — на
        каждом уровне своё. Слабому монстру больше даёт сила чар, сильному — своя; высокий уровень с его прибавкой к стихиям
        склоняет к силе чар."""
        beam = spell('GAGolemBeam', kind='fire', types=('Attack', 'Hit'))
        own = round(150 * 3.885209 * 2, 2)
        self.assertEqual([number(game(), who, beam)[1]['fire'] for who in (STRONG, WEAK)], [own, self.ONE])
        self.assertEqual(number(game(Later), STRONG, beam)[1]['fire'], own)                     # 2 против 0,67 × 2
        self.assertAlmostEqual(number(game(Later, strong=100), STRONG, beam)[1]['fire'], 2 * self.ONE, delta=0.1)      # 1 против 1,34

    def test_what_nobody_measured(self):
        """Чары, которые ни одна запись не застала на герое, а прежнее число — смертельное, названы поимённо: тоже большее."""
        self.assertTrue(calc.UNMEASURED and all(calc.UNMEASURED.values()))
        for sid in calc.UNMEASURED:
            self.assertEqual([number(game(), who, spell(sid))[1]['physical'] for who in (STRONG, WEAK)],
                             [round(150 * 3.885209 * 2, 2), self.ONE], sid)

    def test_a_helper_casts_the_same(self):
        """Чары невидимого помощника — та же сила, чей бы он ни был; атака помощника — силой босса (test_boss_helpers.py)."""
        for skill, want in ((spell('GSGolemWave'), {'physical': [round(100 * 3.885209 * 0.67, 2), self.ONE]}),
                            (base.attack('GAGolemWave'), {'physical': [1600, 2400]})):
            got, _count = base.attacks([base.launch('MDGolemFan')], {'MDGolemFan': 'Head'}, {'Head': [skill]})
            self.assertEqual(got['wave']['levels']['10']['types'], want)


# Замеры по записям боёв игры 1.0, посмотренным целиком (RULES.md, «Сила чар: замеры»): босс, умение, уровень, чем бьёт, сколько
# снято с героя (от и до; в секунду — вместе с тем, что герой восстановил) и какую долю удара самое большее сняла его защита:
# 0 — число игры до защит, 0,75 — потолок сопротивлений, половина — броня героя этого уровня, 0,82 — потолок сопротивлений и
# 16 551 брони от стихий (окно того же героя на день позже, Lr57OhOqfV8, 300,5 с), 0,7 — огонь у героя 10 уровня: с самим
# потолком сошлось бы и прежнее число
CASTS = (
    ('beast', 'GSTheBeastPhase1RetreatBeam', 64, 'hit', (481, 481), 0),                 # «Сводка гибели»: bZI0zlgTvfQ, 38,0–38,6 с
    ('asinia', 'GSWifeMonsterDelayedBlast', 8, 'hit', (32, 43), .5),                    # hSXZNrIUQa8, 126,35 и 127,35 с
    ('draven', 'HusbandMonsterBlazingLance', 9, 'dot', (45, 46), .7),                   # NG3EgWpmTQ8, 60,60–61,43 с: 40 и 5
    ('kabala', 'GSSerpentClanSpellNovaBoss', 21, 'hit', (72, 98), .5),                  # gkN-b1225TM, 36,12 и 76,45 с
    ('tor-gul', 'CGEGiantSnakeBossVomit', 30, 'dot', (57, 58), .75),                    # ocZFAw3MH4g, 48,7–50,1 с: щит вдвое быстрее
    ('viper-napuatzi', 'GSViperNapuatziSpinSlam', 43, 'hit', (348, 348), .5),           # HjO0iadN6Wg, 41,04 с
    ('captain-hartlin', 'MMSCaptainRothSoulMortar', 47, 'hit', (63, 81), .75),          # ykhfvQI4sBI, 49,17–56,23 с
    ('yama-the-white', 'GSYamaDelayedEyeBlast', 47, 'hit', (271, 271), .75),            # LO3zzquLlHg, 10,05 с
    ('lumerius', 'GSLumeriusBossP2FireDonutOfDestructionFlamethrower', 60, 'dot', (238, 340), .75),     # NTCBHvtMJL0, 112–124 с
    ('arbiter-of-ash', 'MPSDemonClawBossPulsingBall', 74, 'hit', (364, 491), .82),      # G-KXmDsRdOA, 94,82 и 89,35 с
    ('sevira', 'CGEVQCBleedingGround', 80, 'dot', (610, 680), .5),                      # DxoD5CKDIp0, 232,2–234,1 с, уже 1.0.1
)
# Во сколько раз снятое может быть больше закона. 2 % — чтение кадров. У Дрейвена видно на 8 % больше, и откуда, запись не говорит
OVER = {'draven': 1.1}


@there
@unittest.skipUnless(VERSION == '1.0.1.2.2', 'замеры сверены с таблицами 1.0.1.2.2')
class MeasuredTest(unittest.TestCase):
    """Замеры против таблиц игры (они есть только у автора)."""

    @classmethod
    def setUpClass(cls):
        if not (ROOT / 'work' / 'bestiary' / 'gamedata' / VERSION).is_dir():
            raise unittest.SkipTest('нет таблиц игры %s (work/bestiary/gamedata)' % VERSION)
        cls.T = calc.Tables(VERSION, ROOT)
        cls.saved = base.read(SRC / ('calc-%s.json' % VERSION))['bosses']

    def reading(self, slug, sid, level, how, own=False):
        """(низ, верх с «больнее в центре») умения sid босса slug: числом раздела или, own, силой монстра."""
        (m, x) = next((m, x) for i in self.saved[slug]['ids'] if self.T.variety(i) for m in [calc.Monster(self.T, i)]
                      for x in m.effects if x['id'] == sid)
        p = m._read_set(x, x['sets'][0], level, how, own=own)
        low, high = (sum(v[i] for v in p['types'].values()) for i in (0, 1))
        return low, high * p.get('centre', 1)

    def test_every_spell_measured(self):
        """Снятое с героя сходится с числом раздела, а силой монстра столько не выходит и при самой большой защите."""
        for slug, sid, level, how, (least, most), cut in CASTS:
            low, high = self.reading(slug, sid, level, how)
            self.assertTrue(low * (1 - cut) <= least and most <= high * OVER.get(slug, 1.02), (slug, sid, low, high))
            self.assertGreater(self.reading(slug, sid, level, how, own=True)[0] * (1 - cut), most, (slug, sid))

    def test_the_level_was_measured_on_map_bosses(self):
        """Прибавка уровня — по двум вершинным боссам, при сопротивлении 75 %. «Скачки с молниями» Божественного арбитра (79)
        сняли 888 и 972, без неё самый сильный бросок снял бы 432; «Пульсирующий шар» Арбитра пепла (74) — 491, а не 230."""
        for slug, sid, level, (least, most) in (('arbiter-of-divinity', 'GSAoDP2_StormBlinkBolt', 79, (888, 972)),
                                                ('arbiter-of-ash', 'MPSDemonClawBossPulsingBall', 74, (491, 491))):
            low, high = self.reading(slug, sid, level, 'hit')
            self.assertTrue(low <= least / .25 and most / .25 <= high, (slug, low, high))
            more = 1 + self.T.monster_stats(level)['MoreElementalDamage'] / 100
            self.assertLess(high / more, least / .25 / 1.3, slug)                              # и критический удар (+30 %) не объяснит

    def test_attacks_keep_the_strength_of_the_monster(self):
        """Атаки: мечи Арбитра пепла (1 339 и 1 480 — «Двойной рубящий удар», 1 043–1 134 — приземления) и обычный удар Белого
        Ямы (183–261, броня героя сняла не больше половины). Силой чар столько не вышло бы и у самого сильного броска."""
        for slug, sid, level, (least, most), cut in (('arbiter-of-ash', 'MASDemonClawBossDoubleSlash', 74, (1339, 1480), 0),
                                                     ('arbiter-of-ash', 'EAADemonClawBossChasmSlamMid', 74, (1043, 1134), 0),
                                                     ('yama-the-white', 'MeleeAtAnimationSpeedChaos', 47, (183, 261), .5)):
            low, high = self.reading(slug, sid, level, 'hit')
            self.assertTrue(low * (1 - cut) <= least and most <= high, (slug, sid, low, high))
            mult = self.T.variety(next(i for i in self.saved[slug]['ids'] if self.T.variety(i)))['DamageMultiplier'] / 100
            self.assertLess(high / mult * calc.SPELL_STRENGTH, least, (slug, sid))


if __name__ == '__main__':
    unittest.main()
