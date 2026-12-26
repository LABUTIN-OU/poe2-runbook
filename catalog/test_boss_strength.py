# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Раздел «Боссы»: чьей силой бьёт удар.

Атака бьёт силой своего монстра (множитель урона разновидности), а чары и урон в секунду — одной и той же у всех: 0,67. К
стихиям и хаосу прибавляется ещё и уровень монстра. До 25.12.2026 чары считались силой монстра, и в сюжете они были на
странице в 2–6 раз больше, чем в игре. В файлах игры этого нет: закон измерен по записям боёв с числами жизни героя. Проверяется: сам
закон, удар, о котором файлы не говорят, чары он или атака (большее из двух), помощники, и что каждый замер сходится с
числом раздела, а с силой монстра — нет. И «увеличение урона», которое стоит не в таблицах, а в файле тела монстра (у Тракса и
Тривидона — +35 %): до 25.12.2026 его не читали, и их числа были меньше.
Правила — work/site/tools/bosses/RULES.md, «Правила движка», 1, 2, 9 и 10, «Сила чар: замеры».

Запуск: python -X utf8 -m unittest catalog.test_boss_strength"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_boss_helpers as base  # noqa: E402  (игра для проверки: Game, attack, attacks)

ROOT, SRC, VERSION, calc, marks, there = base.ROOT, base.SRC, base.VERSION, base.calc, base.marks, base.there
STRONG, WEAK = 'Metadata/Monsters/Test/Golem', 'Metadata/Monsters/Test/Imp'
TO_FIRE = 'active_skill_base_physical_damage_%_to_convert_to_fire'


class Later(base.Game):
    """Та же игра на высоком уровне: стихиям монстра +100 %, хаосу +34 % (как у игры на 70-м)."""

    def monster_stats(self, level):
        return {'Damage': 100 * level, 'MoreElementalDamage': 100, 'MoreChaosDamage': 34}


class Rare(base.Game):
    """Та же игра, но у каждого монстра есть мод разновидности: mods — его статы, [(стат, значение)]."""

    mods = ()

    def variety(self, mid):
        return dict(super().variety(mid), Mods=[0])

    def mod(self, _mi):
        return {'stats': self.mods}


def game(cls=base.Game, strong=200, weak=50, **more):
    """Два монстра, сильный и слабый: множители в процентах, разброса нет."""
    return cls({STRONG: (strong, 0, []), WEAK: (weak, 0, [])}, {}, **more)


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
        """Чары невидимого помощника — та же сила, чей бы он ни был; атака помощника — его множителем (test_boss_helpers.py)."""
        for skill, want in ((spell('GSGolemWave'), {'physical': [round(100 * 3.885209 * 0.67, 2), self.ONE]}),
                            (base.attack('GAGolemWave'), {'physical': [500, 500]})):
            got, _count = base.attacks([base.launch('MDGolemFan')], {'MDGolemFan': 'Head'}, {'Head': [skill]})
            self.assertEqual(got['wave']['levels']['10']['types'], want)


@there
class BodyTest(unittest.TestCase):
    """Статы урона из файла тела монстра (.ot) — на игре для проверки."""

    HITS = base.attack('GAGolemSlam'), spell(), spell(kind='fire', high=0, a_minute=6000)       # атака, чары, урон в секунду

    def types(self, T, who=STRONG):
        return [number(T, who, x)[1] for x in self.HITS]

    def times(self, more, plain, got):
        """got — это plain, умноженное на more, у каждого вида удара и каждого типа."""
        self.assertEqual([list(t) for t in got], [list(t) for t in plain])
        for a, b in zip(plain, got):
            for t in a:
                self.assertAlmostEqual(b[t], a[t] * more, delta=.02)

    def test_the_increase_is_on_every_hit(self):
        """Увеличение урона из файла тела — у атаки, у чар и у урона в секунду; у другого монстра — ничего."""
        plain, got = game(), game(bodies={STRONG: {calc.INCREASED: 35}})
        self.times(1.35, self.types(plain), self.types(got))
        self.assertEqual(self.types(got, WEAK), self.types(plain, WEAK))
        self.assertEqual(self.types(game(bodies={STRONG: {calc.INCREASED: 35}}, marks=False)), self.types(plain))     # --no-marks: проба

    def test_increases_add_up(self):
        """Увеличения урона складываются, а не умножаются: 30 % от мода и 35 % от тела — это 65 %, а не 75,5 %."""
        T = game(Rare, bodies={STRONG: {calc.INCREASED: 35}})
        T.mods = [(calc.INCREASED, [30, 30])]
        self.times(1.65, self.types(game()), self.types(T))
        self.times(1.3, self.types(game(), WEAK), self.types(T, WEAK))

    def test_an_unknown_stat_is_a_doubt(self):
        """Стат урона, которого формулы не знают, числа не меняет, но оно под сомнением и названо, что не учтено. Статы, которые есть у
        каждого монстра игры и удара не меняют (оглушение, крит, защита его самого), — не сомнение."""
        for body, doubt in (({'monster_rarity_damage_+%_final': -70}, ['monster_rarity_damage_+%_final']),
                            (dict.fromkeys(calc.BODY_IGNORE, 30), [])):
            T = game(bodies={STRONG: body})
            self.assertEqual(self.types(T), self.types(game()))
            self.assertEqual([calc.Monster(T, STRONG).piece(x, 10)['doubt'] for x in self.HITS], [doubt] * 3)

    def test_how_the_file_is_read(self):
        """Файл тела: статы урона из блока Stats — своего и предков, своё значение важнее; «set_» — не часть имени; закомментированное и
        то, что стоит в других блоках, — не статы."""
        parent = 'extends "nothing"\r\n\r\nStats\r\n{\r\n\tset_damage_+% = 10\r\n\tbase_critical_hit_damage_bonus = 30\r\n}\r\n'
        own = ('extends "Metadata/Monsters/BossBase"\n\nStats\n{\n\t// set_damage_+% = 99\n\t/* set_chaos_damage_+% = 5\n\t*/\n'
               '\tset_damage_+% = 35 // у босса\n\tset_monster_rarity_damage_+%_final = -70.5\n\tmovement_velocity_cap = 128\n}\n\n'
               'Life\n{\n\tdamage_taken = 7\n}\n')
        self.assertEqual(marks.body_stats([parent]), {'damage_+%': 10, 'base_critical_hit_damage_bonus': 30})
        self.assertEqual(marks.body_stats([parent, own]),
                         {'damage_+%': 35, 'base_critical_hit_damage_bonus': 30, 'monster_rarity_damage_+%_final': -70.5})
        self.assertEqual(marks.body_stats(['version 3\n']), {})
        self.assertEqual(marks.parents(own, '.ot'), ['Metadata/Monsters/BossBase.ot'])

    def test_which_file_is_the_body(self):
        """Путь тела в таблице — без расширения, а у огненной статуи Хади записан дважды подряд; не назван — файла нет."""
        self.assertEqual([marks.object_of(p) for p in ('Metadata/Monsters/Golem/Golem', 'Metadata/Metadata/Monsters/Golem/Golem', '')],
                         ['Metadata/Monsters/Golem/Golem.ot'] * 2 + [''])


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
    ('captain-hartlin', 'MMSCaptainRothSoulMortar', 47, 'hit', (57, 78), .75),          # ykhfvQI4sBI, 55,64–57,67 с
    ('yama-the-white', 'GSYamaDelayedEyeBlast', 47, 'hit', (271, 271), .75),            # LO3zzquLlHg, 10,05 с
    ('lumerius', 'GSLumeriusBossP2FireDonutOfDestructionFlamethrower', 60, 'dot', (238, 340), .75),     # NTCBHvtMJL0, 112–124 с
    ('arbiter-of-ash', 'MPSDemonClawBossPulsingBall', 74, 'hit', (364, 491), .82),      # G-KXmDsRdOA, 94,82 и 89,35 с
    ('sevira', 'CGEVQCBleedingGround', 80, 'dot', (610, 680), .5),                      # DxoD5CKDIp0, 232,2–234,1 с, уже 1.0.1
)
# Во сколько раз снятое может быть больше закона. 2 % — чтение кадров. У Дрейвена видно на 8 % больше, и откуда, запись не говорит
OVER = {'draven': 1.1}
# Файл тела: +35 % к урону (RULES.md, правило 10). Босс, нижний уровень страницы, {удар: (верх без прибавки, верх с ней)}
RAISED = (
    ('thrax', 56, {'combo': (1087.13, 1467.62), 'throw-fire-slam': (1087.13, 1467.62), 'hulk-smash': (1036.95, 1399.88),
                   'throw-slam': (1036.95, 1399.88), 'flame-smash': (991.86, 1339.01), 'ball-fire': (190.33, 256.95)}),
    ('trividon', 65, {'combo': (1453.15, 1961.76), 'throw-fire-slam': (1453.15, 1961.76), 'hulk-smash': (1386.07, 1871.2),
                      'throw-slam': (1386.07, 1871.2), 'flame-smash': (1320.01, 1782.01), 'ball-fire': (253.3, 341.96)}),
)


class RealTables(unittest.TestCase):
    """Таблицы игры (они есть только у автора) и числа раздела."""

    @classmethod
    def setUpClass(cls):
        if not (ROOT / 'work' / 'bestiary' / 'gamedata' / VERSION).is_dir():
            raise unittest.SkipTest('нет таблиц игры %s (work/bestiary/gamedata)' % VERSION)
        cls.T = calc.Tables(VERSION, ROOT)
        cls.saved = base.read(SRC / ('calc-%s.json' % VERSION))['bosses']


@there
@unittest.skipUnless(VERSION == '1.0.1.2.2', 'замеры сверены с таблицами 1.0.1.2.2')
class MeasuredTest(RealTables):
    """Замеры против таблиц игры."""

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


@there
@unittest.skipUnless(VERSION == '1.0.1.2.2', 'числа сверены с таблицами 1.0.1.2.2')
class RaisedTest(RealTables):
    """Прибавка из файла тела на таблицах игры."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.aids = base.read(ROOT / 'work' / 'bestiary' / 'gamedata' / VERSION / 'Helpers.json.gz')

    def test_who_has_it(self):
        """Прибавка — у двоих: у Тракса и у Тривидона. Каждое имя стата, прочитанное из файлов тел, есть в таблице статов игры."""
        self.assertEqual({mid.rsplit('/', 1)[1]: got[calc.INCREASED] for mid, got in self.aids['bodies'].items()
                          if calc.INCREASED in got}, {'CyclopsBoss_': 35, 'CyclopsBoss_MAP': 35})
        known = {s['Id'] for s in base.read(ROOT / 'work' / 'bestiary' / 'gamedata' / VERSION / 'Stats.json.gz')}
        self.assertEqual({k for got in self.aids['bodies'].values() for k in got} - known, set())

    def test_both_numbers(self):
        """Тракс и Тривидон: каждый удар на каждом уровне — в 1,35 раза больше, чем без прибавки, и то же число стоит в разделе."""
        class Without(calc.Tables):
            def body(self, _mid):
                return {}
        manual, plain = base.read(SRC / 'manual.json'), Without(VERSION, ROOT)
        for slug, first, hits in RAISED:
            row = self.saved[slug]
            was, now = ({a['key']: a['levels'] for a in calc.attacks_of(T, row, manual)[0]} for T in (plain, self.T))
            shown = {a['key']: a['levels'] for a in row['attacks']}
            self.assertEqual((sorted(was), sorted(shown)), (sorted(now), sorted(now)), slug)
            for key, levels in now.items():
                for lv, e in levels.items():
                    for t, (_low, high) in e['types'].items():
                        self.assertAlmostEqual(high, was[key][lv]['types'][t][1] * 1.35, delta=.02, msg=(slug, key, lv))
                        self.assertAlmostEqual(high, shown[key][lv]['types'][t][1], delta=.06, msg=(slug, key, lv))   # в файле — до 0,1
            top = {key: tuple(max(levels[key][str(first)]['types'].values())[1] for levels in (was, now)) for key in hits}
            self.assertEqual(top, hits, slug)

    def test_a_launched_helper_has_no_stats_of_its_own(self):
        """Удар помощника, которого выпускает умение, считается его телом (правило 9), а «увеличения урона» в файлах тел у тех из них,
        которые бьют, нет: появится — число сдвинется, и на него надо посмотреть."""
        for mid in sorted(set(self.aids['helpers'].values())):
            if set(self.aids['bodies'][mid]) - calc.BODY_IGNORE and self.T.variety(mid):
                m = calc.Monster(self.T, mid)
                self.assertEqual([x['id'] for x in m.effects if m.piece(x, 65) or calc.damage_sign(x)], [], mid)


if __name__ == '__main__':
    unittest.main()
