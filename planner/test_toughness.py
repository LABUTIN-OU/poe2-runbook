# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Выживаемость героя одним числом (toughness) и ответ окна F2 по ней: запас, уклонение, отклонение и броня вместе. Каталог — текущий.
Запуск: python -X utf8 -m unittest planner.test_toughness"""
import math
import os
import random
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bossdanger  # noqa: E402
import craftplan  # noqa: E402
import herodamage  # noqa: E402
import heromodel  # noqa: E402
import herostats  # noqa: E402
import test_herostats  # noqa: E402
import toughness  # noqa: E402
from test_ward import AR, CAT, ES, EV, PLAN, WARD, Case, lists, text  # noqa: E402

DEFLECT, BLOCK = toughness.DEFLECT, toughness.BLOCK
CAPPED = {'res_fire': 75, 'res_cold': 75, 'res_lightning': 75}      # стихии на пределе, хаоса нет
WHOLE = herostats.SURVIVAL
ROBE, JACKET, MAIL = 'Нечестивое облачение', 'Плащ подпольщика', 'Кольчуга'


def body(base, *lines, props=()):
    return text('Нательные доспехи', base, *lines, props=props)


class NumberTest(unittest.TestCase):
    """Число живучести: меткость монстра 1000, броня гасит столько процентов физического удара, сколько её самой / 100."""

    def setUp(self):
        self.firm = toughness.Toughness(1000, lambda v: v / 10000.0)

    def at(self, **kw):
        return dict(dict.fromkeys(toughness.STATS, 0), **{'life': 1000, **CAPPED, **kw})

    def times(self, a, b):
        return math.exp(self.firm.worth(self.at(**b)) - self.firm.worth(self.at(**a)))

    def test_the_formulas_of_the_game(self):
        """Шанс уклониться от монстра — 95% × уклонение / (уклонение + 4 × 1000), с первой же точки и не выше 95%. Отклонение 5000 —
        шанс 150% − 150% × 1000 / 1600 = 56,25%, такой удар слабее на 40%."""
        for evasion, want in ((0, 1), (1000, 0.81), (4000, 0.525), (12000, 0.2875), (10 ** 12, 0.05)):
            self.assertAlmostEqual(self.firm.hit(evasion), want, places=6)
        self.assertEqual([self.firm.deflected(x) for x in (0, 5000, 10 ** 9)], [0, 0.5625, 0.95])
        self.assertAlmostEqual(self.times({'evasion': 10000}, {'evasion': 10000, DEFLECT: 50}), 1 / (1 - 0.4 * 0.5625))

    def test_the_site_of_other_heroes(self):
        """Герои лестницы, числа poe.ninja (меткость монстра 82 уровня — 2114): уклонение, шанс уклониться; отклонение, шанс отклонить."""
        firm = toughness.Toughness(2114, None)
        for evasion, evade in ((191, 2), (960, 10), (1923, 18), (3027, 25), (5726, 38), (8683, 48), (12118, 56), (28612, 73)):
            self.assertAlmostEqual(100 * (1 - firm.hit(evasion)), evade, delta=0.51)
        for rating, chance in ((596, 5), (2113, 16), (5937, 38), (9712, 53), (18837, 78), (29670, 94)):
            self.assertAlmostEqual(100 * firm.deflected(rating), chance, delta=0.51)

    def test_what_it_counts(self):
        """Удар обычного монстра: 60% физический, 37% стихиями — четверть его при пределе сопротивлений, 3% хаосом. Вдвое больше здоровья или
        барьера — вдвое больше ударов; энергощит чуть слабее: хаос снимает его вдвое. Броня гасит физическую часть."""
        for level in range(1, 101):
            self.assertAlmostEqual(sum(x for _t, x in toughness.mix(level)), 1)
        self.assertAlmostEqual(math.exp(self.firm.worth(self.at())), 1000 / 0.7225)
        self.assertAlmostEqual(self.times({}, {'life': 2000}), 2)
        self.assertAlmostEqual(self.times({}, {'ward': 1000}), 2)
        self.assertAlmostEqual(self.times({}, {'es': 1000}), 1 + 0.7225 / 0.7525)
        self.assertAlmostEqual(self.times({}, {'armour': 5000}), 0.7225 / 0.4225)
        self.assertAlmostEqual(self.times({}, {'evasion': 4000}), 1 / 0.525)

    def test_the_parts_make_the_whole(self):
        """Вклады статов в сумме — вся перемена живучести, знак у каждого свой; «туда» и «обратно» — с разным знаком."""
        rnd = random.Random(7)
        for _ in range(300):
            a, b = (dict({'life': rnd.randint(1, 3000), 'es': rnd.randint(0, 4000), 'ward': rnd.randint(0, 300), 'evasion': rnd.randint(0, 6000),
                          DEFLECT: rnd.choice((0, 30, 50)), 'armour': rnd.randint(0, 5000), BLOCK: rnd.choice((0, 25, 50))}, **{r: rnd.randint(-60, 80) for r in toughness.RES})
                    for _i in range(2))
            parts, back = self.firm.parts(a, b, toughness.STATS), self.firm.parts(b, a, toughness.STATS)
            self.assertAlmostEqual(sum(parts.values()), self.firm.worth(b) - self.firm.worth(a), places=9)
            for sid, x in parts.items():
                self.assertAlmostEqual(x, -back[sid], places=9)
                self.assertGreaterEqual(x * (b[sid] - a[sid]), 0)

    def test_a_stat_nobody_looks_for_stays(self):
        """Стат, которого слот не ищет, в счёт не идёт — и чужого вклада не меняет."""
        a, b = self.at(es=500, evasion=2000), self.at(es=900, evasion=100, armour=3000)
        parts = self.firm.parts(a, b, {'es', 'life'})
        self.assertAlmostEqual(parts['es'], self.firm.worth(dict(a, es=900)) - self.firm.worth(a))
        self.assertEqual({s for s, x in parts.items() if x}, {'es'})

    def test_whose_rows_change_together(self):
        """LINKED: у героя без черт вклад стата зависит только от названных рядом — по этому «Крафт» берёт строки у «родителя»."""
        rnd = random.Random(5)
        for _ in range(200):
            a, b, c = (dict({'life': rnd.randint(1, 3000), 'es': rnd.randint(0, 4000), 'ward': rnd.randint(0, 300), 'evasion': rnd.randint(0, 6000),
                             DEFLECT: rnd.choice((0, 30, 50)), 'armour': rnd.randint(0, 5000), BLOCK: rnd.choice((0, 25, 50))}, **{r: rnd.randint(-60, 80) for r in toughness.RES})
                       for _i in range(3))
            whole = self.firm.parts(a, b, toughness.STATS)
            for sid, near in toughness.LINKED.items():
                same = self.firm.parts(dict(a, **{s: c[s] for s in toughness.STATS if s not in near}), b, toughness.STATS)
                self.assertAlmostEqual(whole[sid], same[sid], places=9)

    def test_chaos_takes_the_shield_twice(self):
        """Хаос снимает щит вдвое быстрее (подсказка игры «Energy Shield»), и на картах его в ударе вдвое больше. У героя без
        сопротивления хаосу точка щита на картах T16 стоит на 10% меньше точки здоровья, с 75% — на 3%; прибавка с нуля до 50% убирает у героя
        на здоровье 3% удара, у героя на щите — 6%."""
        shield = {'life': 0, 'es': 1000}
        for level, body, chaos in ((64, 0.6925, 0.03), (80, 0.4525, 0.06)):
            self.firm = toughness.Toughness(1000, lambda v: v / 10000.0, level)
            for res in (0, 50, 75):
                with self.subTest(level=level, res=res):
                    dark = chaos * (1 - res / 100.0)
                    self.assertAlmostEqual(math.exp(self.firm.worth(self.at(res_chaos=res))), 1000 / (body + dark))
                    self.assertAlmostEqual(math.exp(self.firm.worth(self.at(res_chaos=res, **shield))), 1000 / (body + 2 * dark))
            parts = self.firm.parts(self.at(es=1000, res_chaos=20), self.at(es=1000, res_chaos=60), toughness.STATS)
            self.assertEqual({s for s, x in parts.items() if x}, {'res_chaos'})

    def test_the_elements_grow_with_the_zone(self):
        """Игра прибавляет стихиям монстров 17% на входе в карты, 200% на T11 и 300% с T16: чем выше зона, тем больше стихий в ударе и тем
        дороже сопротивление. Огонь 75 → 40% на входе в карты — 5% выживаемости, на T11 — 12%, на T16 — 15%, а +10% здоровья стоят 10%
        везде. Между записанными уровнями — по прямой, выше последнего — он же."""
        shares = [dict(toughness.mix(n)) for n in range(65, 81)]
        self.assertEqual([x['physical'] for x in shares], sorted((x['physical'] for x in shares), reverse=True))
        for kind in ('fire', 'cold', 'lightning'):
            self.assertEqual([x[kind] for x in shares], sorted(x[kind] for x in shares), kind)
        self.assertAlmostEqual(dict(toughness.mix(66))['physical'], 0.66 - 0.08 / 3)
        self.assertEqual([toughness.mix(n) for n in (1, 82, 99)], [toughness.mix(64), toughness.mix(80), toughness.mix(80)])
        got, life = [], []
        for level in (65, 75, 80):
            self.firm = toughness.Toughness(1000, None, level)
            now = {'res_cold': 50, 'res_lightning': 37}
            got.append(round(100 * (1 - self.times(now, dict(now, res_fire=40)))))
            life.append(round(100 * (self.times(now, dict(now, life=1100)) - 1)))
        self.assertEqual((got, life), ([5, 12, 15], [10, 10, 10]))

    def test_the_best_affix(self):
        """Мера — лучший аффикс: +100 здоровья из 1000 — 10%, +100 уклонения с нуля — 2,3% (шанс уклониться 95% × 100 / 4100)."""
        self.assertAlmostEqual(self.firm.best(self.at(), {'life': 100, 'evasion': 100, 'es': None}), math.log(1.1))
        self.assertAlmostEqual(self.firm.best(self.at(), {'evasion': 100}), -math.log(1 - 0.95 / 41))
        # сопротивление — до предела героя: огонь 65% до 75% — 10 из 45, на пределе — ничего, с пределом 80% — ещё 5
        for fire, cap, more in ((65, 75, 10), (75, 75, 0), (75, 80, 5)):
            now = self.at(res_fire=fire, caps={'fire': cap})
            self.assertAlmostEqual(self.firm.best(now, {'res_fire': 45}), self.firm.worth(dict(now, res_fire=fire + more)) - self.firm.worth(now))


class FoesTest(unittest.TestCase):
    """Вторая половина живучести — сильнейшие удары боссов впереди (toughness.Foes), поровну с ударами обычных монстров."""
    ROWS = [[('hit', 1, [('fire', 900)]), ('dot', 1, [('chaos', 300)])], [('hit', 3, [('physical', 200), ('cold', 100)]), ('beam', 1, [('lightning', 700)])]]

    def firm(self, rows=None):
        return toughness.Toughness(1000, lambda v: v / 10000.0, foes=toughness.Foes(1.3, rows) if rows else None)

    def at(self, **kw):
        return dict(dict.fromkeys(toughness.STATS, 0), **{'life': 1000, **kw})

    def test_the_number_is_the_damage_he_takes(self):
        """У героя без всякой защиты число — его здоровье, какие бы боссы ни ждали впереди: обе половины считают урон."""
        for rows in (None, self.ROWS, self.ROWS[:1], self.ROWS[1:]):
            for life in (100, 1000, 2500):
                self.assertAlmostEqual(math.exp(self.firm(rows).worth(self.at(life=life))), life)

    def test_both_halves_weigh_the_same(self):
        """Огонь 75% против босса, чей удар весь из огня: от него герой держит вчетверо больше, от монстров — на столько, сколько в их ударе
        огня; число — их среднее геометрическое."""
        for life in (400, 1000):
            at = self.at(life=life, res_fire=75)
            both = math.sqrt(4 * life * math.exp(self.firm().worth(at)))
            self.assertAlmostEqual(math.exp(self.firm([[('hit', 1, [('fire', 900)])]]).worth(at)), both)

    def test_the_parts_make_the_whole(self):
        """Вклады статов — и о боссах: их сумма — вся перемена живучести."""
        firm, a, b = self.firm(self.ROWS), self.at(es=200, evasion=3000, res_fire=20), self.at(life=1200, evasion=4000, res_fire=45, res_chaos=10)
        self.assertAlmostEqual(sum(firm.parts(a, b, toughness.STATS).values()), firm.worth(b) - firm.worth(a), places=9)

    def test_a_companion_is_beside_only_among_common_monsters(self):
        """Рядом компаньон (near): среди обычных монстров герой — как с большими числами, у боссов — с прежними. Вклады статов и тут в
        сумме дают всю перемену."""
        mobs, both, at = self.firm(), self.firm(self.ROWS), self.at(es=500, evasion=3000, armour=1000, res_fire=30)
        near, more = dict(at, near=(1.3, 1.1, 1.2)), dict(at, es=600, evasion=3900, armour=1100)
        self.assertAlmostEqual(mobs.worth(near), mobs.worth(more))
        self.assertAlmostEqual(both.worth(near), both.worth(at) + (mobs.worth(more) - mobs.worth(at)) / 2)
        then = dict(near, evasion=4000, life=900, near=(1.25, 1.1, 1.2))
        for was in (at, near):
            self.assertAlmostEqual(sum(both.parts(was, then, toughness.STATS).values()), both.worth(then) - both.worth(was), places=9)

    def test_the_quick_count_for_the_runes_is_the_same_number(self):
        """Счёт для перебора рун (race) — то же число, что worth: с боссами и без них, один герой или рядом с компаньоном."""
        rnd = random.Random(7)
        for rows in (None, self.ROWS):
            firm = self.firm(rows)
            for near in (None, (1.2, 1.1, 1.15)):
                for _ in range(30):
                    at = self.at(es=rnd.choice((0, 300, 900)), evasion=rnd.randint(0, 9000), armour=rnd.randint(0, 3000), ward=rnd.choice((0, 200)),
                                 near=near, **{s: rnd.randint(-60, 75) for s in toughness.RES})
                    got = firm.race(at)(at['evasion'], at['armour'], at['es'], at['life'] + at['ward'])(*(at[s] for s in toughness.RES[:3]))
                    self.assertAlmostEqual(got * (firm.foes.raw if rows else 1) / math.exp(2 * firm.worth(at)), 1)


class SkinCase(unittest.TestCase):
    """Герой с чертами (heromodel.traits). Меткость монстра 1000; всё, что работает как броня, гасит удар на одну сотую за 100."""
    PHYS, ELEM, CHAOS = 0.6, 0.0925, 0.03       # что доходит от удара до героя без брони: стихии — четвертью

    def setUp(self):
        self.firm = toughness.Toughness(1000, lambda v: v / 10000.0)

    def at(self, traits=None, deflect=0, block=0, **kw):
        tot = dict({'life': 1000, 'es': 0, 'armour': 0, 'evasion': 0}, **{**CAPPED, **kw})
        return self.firm.at(bossdanger.hero_of(dict(tot, traits=traits), None), tot['evasion'], deflect, block)

    def times(self, traits, base=None, **kw):
        """Во сколько раз больше ударов выдержит герой, если к его чертам base добавить traits."""
        return math.exp(self.firm.worth(self.at(dict(base or {}, **traits), **kw)) - self.firm.worth(self.at(base, **kw)))


class SkinTest(SkinCase):
    """Черты, что меняют сам удар."""

    def test_what_works_as_armour(self):
        """40% брони и 44% уклонения против хаоса: 400 + 2200 — 26% его; половина брони против стихий — до сопротивления; «сверх
        брони» — вместе с ней. Предел — 90%, у физического — свой."""
        chaos = {'soak': (('armour', 'chaos', 40), ('evasion', 'chaos', 44))}
        phys = self.PHYS * 0.9
        self.assertAlmostEqual(self.times(chaos, armour=1000, evasion=5000), (phys + self.ELEM + self.CHAOS) / (phys + self.ELEM + self.CHAOS * 0.74))
        elements = {'soak': tuple(('armour', t, 50) for t in ('cold', 'fire', 'lightning'))}
        phys = self.PHYS * 0.8
        self.assertAlmostEqual(self.times(elements, armour=2000), (phys + self.ELEM + self.CHAOS) / (phys + self.ELEM * 0.9 + self.CHAOS))
        self.assertAlmostEqual(self.times({'less': 10}, armour=2000), (phys + self.ELEM + self.CHAOS) / (self.PHYS * 0.7 + self.ELEM + self.CHAOS))
        for cap, most in ((None, 0.9), ({'armourCap': 50}, 0.5)):
            got = self.firm.blows(self.at(dict(cap or {}, soak=(('armour', 'chaos', 100),)), armour=20000))
            self.assertAlmostEqual(got, 1000 / (self.PHYS * (1 - most) + self.ELEM + self.CHAOS * 0.1))

    def test_the_roll_of_the_damage(self):
        """Урон бросают дважды и берут меньший: разброс от двух третей до целого — в среднем слабее на 1/15, у молнии (от трети) — на 1/6;
        «удачлив» — настолько же сильнее; шанс больше 100% — то же, что 100%."""
        whole, bolt = self.PHYS + self.ELEM + self.CHAOS, self.ELEM / 3
        for rolls, want in (((('physical', 100),), self.PHYS / 15), ((('physical', 120),), self.PHYS / 15), ((('physical', 50),), self.PHYS / 30),
                            ((('physical', -100),), -self.PHYS / 15), ((('lightning', 100),), bolt / 6)):
            with self.subTest(rolls=rolls):
                self.assertAlmostEqual(self.times({'rolls': rolls}), whole / (whole - want))

    def test_the_boss_rolls_it_twice_too(self):
        """Удар босса, его луч и частые попадания слабеют так же, как удар монстра, даже когда часть урона принимается другим видом. Урона во
        времени никто не бросает, а о другом виде урона черта молчит."""
        phys, turn = (('physical', 100),), {'turn': (('physical', 'lightning', 40, True),)}
        for how, n, kind, rolls, base, want in (('hit', 1, 'physical', phys, None, 1 / 15), ('hit', 3, 'physical', phys, None, 1 / 15), ('beam', 1, 'physical', phys, None, 1 / 15),
                                                ('often', 4, 'physical', phys, None, 1 / 15), ('hit', 1, 'physical', phys, turn, 1 / 15), ('hit', 1, 'physical', (('physical', -100),), None, -1 / 15),
                                                ('hit', 1, 'lightning', (('lightning', 50),), None, 1 / 12), ('dot', 1, 'physical', phys, None, 0), ('hit', 1, 'fire', phys, None, 0)):
            with self.subTest(how=how, n=n, kind=kind, rolls=rolls, base=base):
                got = []
                for foes in (None, toughness.Foes(1.3, [[(how, n, [(kind, 600)])]])):
                    self.firm = toughness.Toughness(1000, lambda v: v / 10000.0, foes=foes)
                    got.append(self.times({'rolls': rolls}, base))
                # число — среднее геометрическое монстров и боссов: в квадрате — их произведение
                self.assertAlmostEqual(got[1] ** 2, got[0] / (1 - want))

    def test_projectiles(self):
        """Снаряд — каждый пятый удар: «33% шанс избежать снаряда» — на 6,6% меньше ударов, «Избегает снаряды» — на 20%."""
        self.assertAlmostEqual(self.times({'avoid': 33}), 1 / 0.934)
        self.assertAlmostEqual(self.times({'avoid': 133}), 1 / 0.8)

    def test_deflection_of_the_hero(self):
        """Отклонение — от уклонения, брони и барьера, каждое своей долей, со своим увеличением: 5000 — шанс 56,25%. «+6% к предотвращаемому
        урону» — отклонённый удар слабее на 46%. Стат плана «отклонение от уклонения» — та же строка: дважды она не считается."""
        want, half = 1 / (1 - 0.4 * 0.5625), (('evasion', 50),)
        self.assertAlmostEqual(self.times({'deflect': half}, evasion=10000), want)
        self.assertAlmostEqual(self.times({'deflect': (('armour', 50),)}, armour=10000), want)
        self.assertAlmostEqual(self.times({'deflect': (('ward', 500),)}, ward=1000), want)
        self.assertAlmostEqual(self.times({'deflect': half, 'deflectInc': 100}, evasion=5000), want)
        self.assertAlmostEqual(self.times({'deflect': half, 'deflectMore': 6}, evasion=10000), 1 / (1 - 0.46 * 0.5625))
        self.assertEqual(self.firm.worth(self.at({'deflect': half}, evasion=10000)), self.firm.worth(self.at({'deflect': half}, evasion=10000, deflect=50)))

    def test_the_limit_of_evading(self):
        """«Максимальный шанс уклонения — 50%» и «Невозможно уклониться»."""
        self.assertAlmostEqual(self.times({'evadeCap': 50}, evasion=36000), 0.145 / 0.5)
        self.assertAlmostEqual(self.times({'evadeCap': 0}, evasion=36000), 0.145)

    def test_what_the_blow_of_a_boss_knows_too(self):
        """Черты, которые знает и удар босса: 40% физического урона молнией (и броня против меньшего удара сильнее), сопротивление, что не
        помогает, урон сильнее на 10%, иммунитет к хаосу с одним здоровьем, пятая часть урона мимо щита."""
        whole = self.PHYS + self.ELEM + self.CHAOS
        turn = {'turn': (('physical', 'lightning', 40, True),)}
        self.assertAlmostEqual(self.times(turn), whole / (self.PHYS * 0.6 + self.PHYS * 0.4 / 4 + self.ELEM + self.CHAOS))
        self.assertAlmostEqual(self.firm.blows(self.at(turn, armour=3000)), 1000 / (self.PHYS * 0.6 * 0.5 + self.PHYS * 0.1 + self.ELEM + self.CHAOS))
        self.assertAlmostEqual(self.times({'noRes': ('lightning',)}), whole / (whole + self.ELEM))
        self.assertAlmostEqual(self.times({'more': 10}), 1 / 1.1)
        self.assertAlmostEqual(self.firm.blows(self.at({'ci': 1}, es=3000)), 3001 / (self.PHYS + self.ELEM))
        shield = 3000 / (whole + self.CHAOS)
        for life, want in ((1000, shield + 1000 / whole), (500, 500 / (0.2 * whole))):
            self.assertAlmostEqual(self.firm.blows(self.at({'bypass': 20}, life=life, es=3000)), want)

    def test_the_resistances_of_the_hero(self):
        """Сопротивления героя: молния 0% — она бьёт вчетверо против предела; хаос 50% — вполовину; выше предела не гасят ничего."""
        whole = self.PHYS + self.ELEM + self.CHAOS
        for res, want in (({}, whole), ({'res_fire': 90}, whole), ({'res_lightning': 0}, whole + self.ELEM), ({'res_cold': -25}, whole + self.ELEM * 4 / 3),
                          ({'res_chaos': 50}, whole - self.CHAOS / 2)):
            with self.subTest(res=res):
                self.assertAlmostEqual(self.firm.blows(self.at(**res)), 1000 / want)

    def test_whose_part_it_is(self):
        """Что меняет черта, — у стата, через который она спасает: уклонения, нет его в списке слота — брони, запаса. Сумма вкладов — вся
        перемена, «туда» и «обратно» — с разным знаком."""
        some = [None, {'avoid': 33, 'rolls': (('physical', 100),)}, {'soak': (('armour', 'chaos', 40), ('evasion', 'chaos', 44))},
                {'deflect': (('evasion', 89),), 'deflectMore': 6}, {'armourCap': 50, 'evadeCap': 50}, {'bypass': 15},
                {'blocked': 20, 'blockLuck': 1}]
        same = dict(life=1000, es=300, evasion=3000, armour=500)
        for listed, who in ((toughness.STATS, 'evasion'), (('es', 'armour'), 'armour'), (('es', 'life'), 'life'), ((DEFLECT,), DEFLECT)):
            parts = self.firm.parts(self.at(**same), self.at(some[1], **same), listed)
            self.assertEqual([s for s, x in parts.items() if x], [who])
        parts = self.firm.parts(self.at(**same), self.at(some[3], **same), {'evasion', 'life'})
        self.assertEqual([s for s, x in parts.items() if x], ['evasion'])
        self.assertEqual(set(self.firm.parts(self.at(**same), self.at(some[1], **same), ()).values()), {0.0})
        rnd = random.Random(3)
        for _ in range(300):
            a, b = (self.at(rnd.choice(some), block=rnd.choice((0, 25, 50)), life=rnd.randint(1, 3000), es=rnd.randint(0, 4000), ward=rnd.randint(0, 300),
                            evasion=rnd.randint(0, 9000), armour=rnd.randint(0, 5000), **{r: rnd.randint(-60, 80) for r in toughness.RES}) for _i in range(2))
            parts, back = self.firm.parts(a, b, toughness.STATS), self.firm.parts(b, a, toughness.STATS)
            self.assertAlmostEqual(sum(parts.values()), self.firm.worth(b) - self.firm.worth(a), places=9)
            self.assertEqual(set(parts), set(toughness.STATS))
            for sid, x in parts.items():
                self.assertAlmostEqual(x, -back[sid], places=9)


class HeroTest(Case):
    """Числа героя из модели."""

    def firm(self, hero):
        return toughness.of(self.cat, hero, lambda v: 0)

    def test_the_monster_of_the_heros_level(self):
        """Меткость — монстра уровня героя, из таблицы игры. Нет уровня или каталога — нет и числа."""
        row = herodamage.load_cat(self.cat)['levels']['accuracy']
        self.assertEqual([self.firm(self.hero(level=n)).accuracy for n in (1, 65, 81)], [row[0], row[64], row[80]])
        self.assertIsNone(toughness.of(self.cat, None, None))
        self.assertIsNone(toughness.of(None, self.hero(), None))
        self.assertIsNone(toughness.of(self.cat, dict(self.hero(), level=None), None))

    def test_no_monster_is_above_the_maps(self):
        """Монстров выше 82 уровня на картах нет: героя 95 и 100 уровня меряют тем же, что героя 82, — и меткость, и удар, который гасит броня."""
        row = herodamage.load_cat(self.cat)['levels']['accuracy']
        self.assertEqual({self.firm(self.hero(level=n)).accuracy for n in (82, 95, 100)}, {row[81]})
        self.assertEqual([toughness.foe({'level': n}) for n in (1, 82, 83, 100, None)], [1, 82, 82, 82, None])
        self.assertIsNone(toughness.foe(None))

    def test_the_table_of_monsters_is_read_once(self):
        """«Крафт» сравнивает вещи тысячами: таблица монстров — раз на каталог; файла пока не прочесть — спрашивается снова."""
        cat = {k: v for k, v in self.cat.items() if k != '_monster_levels'}
        with mock.patch.object(toughness.herodamage, 'load_cat', side_effect=[None, {'levels': {'accuracy': [10, 20]}}]) as read:
            got = [toughness.of(cat, {'level': 2}, None) for _ in range(3)]
        self.assertEqual(([x and x.accuracy for x in got], read.call_count), ([None, 20.0, 20.0], 2))

    def test_the_pool_the_hero_really_has(self):
        """Барьер, который урон обходит, не защищает; занятая умениями часть здоровья — тоже."""
        tot = {'life': {'total': 1000}, 'es': {'total': 500}, 'ward': {'total': 80}, 'evasion': {'total': 40}, 'armour': {'total': None}}
        firm = self.firm(self.hero())
        self.assertEqual({k: v for k, v in firm.state(tot).items() if v and k != toughness.CAPS}, {'life': 1000, 'es': 500, 'ward': 80, 'evasion': 40})
        self.assertEqual(firm.state(dict(tot, ward={'total': 80, 'idle': True}))['ward'], 0)
        self.assertEqual(firm.state(dict(tot, ward={'total': 80, 'spent': True}))['ward'], 80)
        self.assertEqual(firm.state(tot, {'reserved': 25})['life'], 750)
        self.assertEqual(firm.state(tot, {'mana': (20, 700)})['life'], 1250)      # пятую часть урона принимает мана
        # на сколько руна здоровья поднимет такой запас, заранее не сказать: мана может и кончиться
        self.assertIsNone(firm.eased({'mana': (20, 700)}))
        self.assertIsNone(firm.state({}))

    def test_the_resistances_and_their_limits(self):
        """Сопротивление — не выше предела героя: 90% при пределе 80% — 80, без своего предела — 75. Хаос — такое же."""
        firm = self.firm(self.hero())
        tot = {'life': {'total': 1000}, 'res_fire': {'total': 90, 'cap': 80}, 'res_cold': {'total': 90}, 'res_lightning': {'total': -20, 'cap': 75},
               'res_chaos': {'total': 30, 'cap': 75}}
        self.assertEqual([firm.state(tot)[r] for r in toughness.RES], [80, 75, -20, 30])

    def test_the_blow_of_the_maps(self):
        """Состав удара — монстра его уровня: с 65 — карт (взрывы редких, путевой камень), выше 82 обычных монстров нет."""
        self.assertEqual(toughness.MAPS, craftplan.MAPS_FROM)
        self.assertEqual([self.firm(dict(self.hero(), level=n)).level for n in (1, 64, 65, 99)], [1, 64, 65, 82])
        self.assertEqual(min(toughness.MIX), toughness.MAPS - 1)
        self.assertNotEqual(toughness.mix(toughness.MAPS), toughness.mix(toughness.MAPS - 1))


class AnswerCase(Case):
    """Ответ окна F2 герою с деревом: два предмета одного слота, «туда» и «обратно»."""
    lists = {'body': ([], ['es', 'evasion', 'life', DEFLECT, 'res_fire'], [])}
    plan = PLAN

    def answer(self, worn, new, inc=100, level=65, hero=None, slot='body', floors=None, lowered=None, **kw):
        """Ответ F2: надето worn, скопировано new; дерево героя даёт inc процентов энергощита и уклонения."""
        plan = dict(self.plan, lists=lists(**self.lists), floors=floors or {}, lowered=lowered or {})
        key = herostats.hero_keys(plan)[slot]
        node = {'тест': [['maximum_energy_shield_+%', inc], ['evasion_rating_+%', inc], [DEFLECT, kw.pop('deflect', 0)]] + kw.pop('tree', [])}
        hero = self.hero('тест', extra=node, level=level) if hero is None else hero or None
        return herostats.compare(self.cat, plan, slot, key, self.item(new), {key: {'at': 1.0, 'item': self.item(worn)}}, {}, 79, hero=hero, **kw)

    def both(self, worn, new, want, **kw):
        """Ответ «туда» — want, «обратно» — обратный; строки «туда» по статам."""
        back = {'better': 'worse', 'worse': 'better', 'same': 'same'}
        st = self.answer(worn, new, **kw)
        self.assertEqual((st['verdict'], self.answer(new, worn, **kw)['verdict']), (want, back[want]))
        return st, {ln['id']: ln for ln in st['lines']}

    def adds_up(self, st, row):
        """Слово, процент в нём и строка «Выживаемость героя» — одно число, и статы под ней в сумме дают его же."""
        firm = [ln for ln in row.values() if ln.get('firm')]
        self.assertEqual((st['whole']['total'], st['whole']['life']), (row[WHOLE]['rel'],) * 2)
        self.assertAlmostEqual(st['score'] * herostats.LONE, sum(ln['worth'] for ln in firm), delta=0.002)
        self.assertAlmostEqual(row[WHOLE]['d'], sum(ln['d'] for ln in firm), delta=0.03)


class AnswerTest(AnswerCase):
    """Сколько ударов герой выдержит с новой вещью — против того, сколько с надетой."""

    def test_a_little_evasion_against_much_shield(self):
        """Герой 76 уровня меняет облачение на плащ: энергощит 3756 → 2656, уклонение 16 → 598. Меткость монстра 1694: уклоняется он теперь от
        8 ударов из ста — плащ хуже, хотя уклонения у него «на два лучших аффикса» больше."""
        st, row = self.both(body(ROBE, props=[ES % 1878, EV % 1]), body(JACKET, props=[ES % 1328, EV % 292]), 'worse', level=76)
        self.assertEqual([(row[s]['hero'], row[s]['heroNew']) for s in ('es', 'evasion')], [(3756, 2656), (16, 598)])
        self.assertEqual((0 < row['evasion']['d'] < -row['es']['d'] / 2, row['evasion']['delta'], st['by']['id']), (True, 1, WHOLE))

    def test_the_worn_rune_goes_into_the_new_item_too(self):
        """Сопротивление, которого надетая вещь добирает до предела руной, новой вещи прибавкой не считается: руну вставят и в неё. Огонь
        героя 57%, руна надетой +18% — на новой вещи +39%, а у героя те же 75%. Надетая без руны — это прибавка 57 → 75. Здоровья у героя
        много: руна здоровья прибавит ему меньше огненной. У героя без него она выгоднее, и огненную сменит у обеих вещей."""
        self.lists = {'body': ([], ['evasion', 'life', 'res_fire'], [])}
        fire, tree = '+%d%% к сопротивлению огню', [['base_fire_damage_resistance_%', 57]]
        new, rich, rune = body(JACKET, fire % 39, props=[EV % 300]), [['base_maximum_life', 1500]], fire % 18 + ' (rune)'
        for rune, more, now, swap in ((rune, rich, 75, [('res_fire', 'res_lightning', ['body/'])]), (None, rich, 57, None), (rune, [], 57, [('res_fire', 'life', ['body/'])])):
            with self.subTest(rune=rune, more=more):
                st = self.answer(body(JACKET, *filter(None, [rune]), props=[EV % 300]), new, level=80, tree=tree + more)
                row = next(ln for ln in st['lines'] if ln['id'] == 'res_fire')
                self.assertEqual((st['verdict'], row['hero'], row['heroNew'] >= 75, row['noRunes']), ('better', now, True, False))
                self.assertEqual(st.get('swap') and st['swap']['runes'], swap)

    def test_every_point_of_evasion_counts(self):
        """Уклонение спасает с первой точки: 200 → 580 — лучше, где бы план его ни назвал, и решило оно. За треть энергощита — уже хуже."""
        old, new = body(JACKET, props=[ES % 300, EV % 100]), body(JACKET, props=[ES % 300, EV % 290])
        for order, rest in (([], ['es', 'evasion']), (['evasion'], ['es'])):
            with self.subTest(order=order):
                self.lists = {'body': (order, rest, [])}
                st, row = self.both(old, new, 'better', level=76)
                self.assertEqual((row['evasion']['d'] > herostats.TIE, st['by']['id'], row[WHOLE]['minor']), (True, WHOLE, False))
                self.assertEqual(self.answer(old, body(JACKET, props=[ES % 200, EV % 290]), level=76)['verdict'], 'worse')

    def test_lines_that_soften_the_blow(self):
        """Доспех автора: «33% шанс избежать снаряда» и «физический урон… неудачлив». Уклонения на новом плаще больше, а строк этих
        нет — героя он бережёт хуже; у обоих они есть — лучше."""
        lines = '33(30-40)% шанс избежать снаряда', 'Физический урон наносящих по вам удары врагов неудачлив'
        worn, new, both = (body(JACKET, *x, props=[ES % 300, EV % n]) for n, x in ((900, lines), (1100, ()), (1100, lines)))
        self.both(worn, new, 'worse')
        self.both(worn, both, 'better')

    def test_one_line_about_the_blow_decides(self):
        """Два плаща разнятся одной строкой об ударе: живучесть меняет она, и ответ — по ней. Уклонения, у которого стоит её доля, на плащах
        поровну — своей строки в окне у него нет; стат, что тоже другой, складывается с ней."""
        line = '33(30-40)% шанс избежать снаряда'
        plain, shot, life = (body(JACKET, *x, props=[ES % 300, EV % 900]) for x in ((), (line,), ('+20 к максимуму здоровья',)))
        for listed in (['es', 'evasion', 'life'], ['life', 'res_fire'], ['dex', 'es']):
            with self.subTest(listed=listed):
                self.lists = {'body': ([], listed, [])}
                st, row = self.both(plain, shot, 'better')
                self.assertEqual((list(row), row[WHOLE]['rel'], st['by']['id'], st['up'], st['down']), ([WHOLE], 7, WHOLE, 1, 0))
                self.assertEqual(st['whole']['total'], 7)
        self.lists = {'body': ([], ['es', 'evasion', 'life'], [])}
        st, row = self.both(life, shot, 'better')
        self.assertEqual((list(row), row['life']['delta']), ([WHOLE, 'life'], -1))
        self.assertEqual(st['whole']['total'], row[WHOLE]['rel'])

    def test_lines_about_the_blow_are_parts_of_the_whole(self):
        """Строка об ударе, что уходит с надетой или приходит с новой вещью, — часть «Выживаемости героя»: словами игры и своей долей. Одна
        и та же на обеих не названа, с другим числом — одной строкой."""
        shot, weak, luck = '33(30-40)% шанс избежать снаряда', '30(30-40)% шанс избежать снаряда', 'Физический урон наносящих по вам удары врагов неудачлив'
        coat = lambda n, *x: body(JACKET, *x, props=[ES % 300, EV % n])       # noqa: E731
        for worn, new, want in (((shot, luck), (), [('33% шанс избежать снаряда', False), (luck, False)]), ((), (shot,), [('33% шанс избежать снаряда', True)]),
                                ((shot,), (shot,), []), ((shot, luck), (shot,), [(luck, False)])):
            with self.subTest(worn=worn, new=new):
                st = self.answer(coat(900, *worn), coat(1400, *new))
                of = next(ln for ln in st['lines'] if ln['id'] == WHOLE).get('of') or []
                self.assertEqual(sorted((x['text'], x['up']) for x in of), sorted(want))
                self.assertTrue(all((x['rel'] > 0) == x['up'] and abs(x['rel']) < 20 for x in of), of)
        # строка одна меняет всё — её доля и есть весь процент
        st = self.answer(coat(900), coat(900, shot))
        row = next(ln for ln in st['lines'] if ln['id'] == WHOLE)
        self.assertEqual([x['rel'] for x in row['of']], [row['rel']])
        # то же свойство с другим числом — одной строкой
        st = self.answer(coat(900, shot), coat(1400, weak))
        self.assertEqual(next(ln for ln in st['lines'] if ln['id'] == WHOLE)['of'], [{'text': '33 → 30% шанс избежать снаряда', 'up': False, 'rel': -1}])

    def test_a_pool_that_outweighs_the_evasion(self):
        """Герой 65 уровня: энергощит 1190 → 2682, уклонение 3852 → 2178. Уклоняется он теперь реже, а ударов выдержит больше — лучше."""
        st, row = self.both(body(JACKET, props=[ES % 595, EV % 1919]), body(ROBE, props=[ES % 1341, EV % 1082]), 'better')
        self.assertEqual([(row[s]['hero'], row[s]['heroNew']) for s in ('es', 'evasion')], [(1190, 2682), (3852, 2178)])
        self.assertEqual((st['by']['id'], row['evasion']['d'] < 0), (WHOLE, True))
        self.adds_up(st, row)

    def test_the_hero_decides_and_not_the_goal(self):
        """Порог цели плана у того, что меряют героем, не решает: «уклонение от 1500» есть только у надетой, а лучше всё равно новая; то же
        сопротивление. У духа решает, как прежде."""
        old, new = body(JACKET, props=[ES % 595, EV % 1919]), body(ROBE, props=[ES % 1341, EV % 1082])
        for stat, at, want in (('evasion', 1500, 'better'), ('es', 1000, 'better'), ('life', 50, 'better')):
            with self.subTest(stat=stat):
                self.assertEqual(self.answer(old, new, floors={'body/': [{'stat': stat, 'min': at}]})['verdict'], want)
        self.lists = {'body': ([], ['es', 'evasion', 'life', 'res_fire', 'spirit'], [])}
        for stat, line, want in (('res_fire', '+30% к сопротивлению огню', ('better', WHOLE)), ('spirit', '+30 к духу', ('worse', 'spirit'))):
            with self.subTest(stat=stat):
                got = self.answer(body(JACKET, line, props=[ES % 595, EV % 1926]), new, floors={'body/': [{'stat': stat, 'min': 25}]})
                self.assertEqual((got['verdict'], got['by']['id']), want)

    def test_a_trade_inside_the_defence_is_one_number(self):
        """Энергощит за уклонение — не «смешанный обмен»: живучесть выросла, и этого хватает, сколько бы ни весила каждая сторона."""
        st, row = self.both(body(JACKET, props=[ES % 700, EV % 2300]), body(ROBE, props=[ES % 1150, EV % 1050]), 'better')
        gain, loss = row['es']['d'], -row['evasion']['d']
        self.assertTrue(herostats.TIE <= gain - loss and gain < herostats.MIXED * loss, (gain, loss))

    def test_the_shares_make_the_change(self):
        """Строки защиты в сумме — перемена живучести в лучших аффиксах; отклонение и броня — в ней же."""
        self.lists = {'body': ([], ['es', 'evasion', 'life', DEFLECT, 'armour'], [])}
        st, row = self.both(body(JACKET, props=[ES % 300, EV % 900]), body(MAIL, '+60 к максимуму здоровья', props=[AR % 900, EV % 1200]), 'worse', deflect=50)
        self.assertEqual({'es', 'evasion', 'life', 'armour'} & row.keys(), {'es', 'evasion', 'life', 'armour'})
        self.adds_up(st, row)
        self.assertGreater(row['armour']['d'], 0)

    def test_life_where_the_plan_looks_for_the_shield(self):
        """Запас один: на амулете план ищет энергощит, а новый даёт здоровье — строка здоровья есть и в счёт идёт; уклонение, которого герой
        лишается, — тоже. Ищет слот только то, что к защите не относится, — ответ тот же: судит итог героя, а не список."""
        old, new = (text('Амулеты', 'Солнечный амулет', *x) for x in (('+20 к максимуму энергетического щита', '+90 к уклонению'),
                                                                     ('+140 к максимуму здоровья',)))
        for named, ids in (('es', [WHOLE, 'es', 'life', 'evasion']), ('spirit', [WHOLE, 'life', 'es', 'evasion'])):
            with self.subTest(named=named):
                self.lists = {'amulet': ([], [named], [])}
                st, row = self.both(old, new, 'better', slot='amulet')
                self.assertEqual((list(row), row['life']['group'], row['life']['cls'], st['whole']['total']), (ids, 'sum', 'grow', 8))

    def test_a_hero_above_the_maps(self):
        """Герою 95 уровня с теми же числами защиты предмет даёт столько же живучести, сколько герою 82: монстры карт у них одни."""
        self.lists = {'body': ([], ['es', 'evasion', 'life', 'armour'], [])}
        worn, new, real = body(JACKET, props=[ES % 300, EV % 900]), body(MAIL, props=[AR % 1500, EV % 1400]), heromodel.hero_base
        with mock.patch.object(heromodel, 'hero_base', lambda cat, sid, level, *a: real(cat, sid, 82, *a)):
            low, high = ([(ln['id'], ln['now'], ln['new'], ln['d'], ln.get('rel')) for ln in self.answer(worn, new, level=n)['lines']] for n in (82, 95))
        self.assertEqual((low, {ln[0] for ln in low} >= {WHOLE, 'evasion', 'armour'}), (high, True))

    def test_the_row_where_the_defence_comes_first(self):
        """План ставит здоровье первым — место и номер у строки живучести, а здоровье под ней; решил итог героя."""
        self.lists = {'body': (['life', 'spirit'], ['es', 'evasion'], [])}
        st, row = self.both(body(ROBE, '+20 к максимуму здоровья', '+40 к духу', props=[ES % 100, EV % 100]),
                            body(ROBE, '+90 к максимуму здоровья', '+40 к духу', props=[ES % 100, EV % 190]), 'better')
        self.assertEqual([(ln['id'], ln.get('group'), ln.get('n')) for ln in st['lines']],
                         [(WHOLE, 'order', 1), ('life', 'order', 1), ('evasion', 'sum', None), ('spirit', 'order', 2)])
        self.assertEqual((st['by']['id'], [ln['id'] for ln in st['lines'] if ln.get('decides')]), (WHOLE, []))

    def test_the_row_of_a_line_about_the_blow(self):
        """Меняет живучесть одна строка об ударе: своих статов под «Живучестью героя» нет, а стоит она на том же месте."""
        self.lists = {'body': (['spirit'], ['es', 'mana'], [])}
        old = body(JACKET, '+30 к духу', '+40 к максимуму маны', props=[ES % 300])
        new = body(JACKET, '+40 к духу', '+60 к максимуму маны', '33(30-40)% шанс избежать снаряда', props=[ES % 300])
        st, row = self.both(old, new, 'better')
        self.assertEqual([(ln['id'], ln['group']) for ln in st['lines']], [('spirit', 'order'), (WHOLE, 'sum'), ('mana', 'sum')])
        self.assertEqual((row[WHOLE]['rel'], row[WHOLE]['delta']), (7, 1))

    def test_the_defence_stands_in_one_group(self):
        """Группа у защиты одна, и ответ — за тем, куда весь процент: вся она в «если остальное равно» — судит всё равно живучесть;
        уклонение оттуда складывается со щитом, хотя щит один тянет в другую сторону."""
        mana = '+60 к максимуму маны'
        for lists, old, new, want in (
                (([], ['spirit'], ['es', 'evasion']), body(JACKET, props=[ES % 300, EV % 100]), body(JACKET, props=[ES % 300, EV % 400]), 'better'),
                (([], ['es', 'mana'], ['evasion']), body(JACKET, mana, props=[ES % 300, EV % 300]), body(JACKET, mana, props=[ES % 320, EV % 100]), 'worse')):
            with self.subTest(lists=lists):
                self.lists = {'body': lists}
                st, row = self.both(old, new, want)
                self.assertEqual((st['by']['id'], st['byTie'], row[WHOLE].get('decides', False), row[WHOLE]['minor']), (WHOLE, False, False, False))
                self.assertEqual({row[s]['group'] for s in (WHOLE, 'evasion')}, {'sum'})
                self.assertEqual(row[WHOLE]['delta'], 1 if want == 'better' else -1)

    def test_the_order_of_the_plan_does_not_split_the_defence(self):
        """«Первым щит, сопротивления потом», «первым огонь» — порядок плана живучести не делит: огонь, что спасает больше потерянного
        щита, — внутри процента при любом порядке, и ответ один."""
        old, new = body(ROBE, props=[ES % 300]), body(ROBE, '+60% к сопротивлению огню', props=[ES % 276])
        for lists, ids in (((['es'], ['res_fire', 'life'], []), [WHOLE, 'es', 'res_fire']), (([], ['es', 'res_fire', 'life'], []), [WHOLE, 'es', 'res_fire']),
                           ((['res_fire'], ['es', 'life'], []), [WHOLE, 'res_fire', 'es'])):
            with self.subTest(lists=lists):
                self.lists = {'body': lists}
                st, row = self.both(old, new, 'better')
                self.assertEqual((st['by']['id'], st['whole']['total'], [ln['id'] for ln in st['lines']]), (WHOLE, 4, ids))
                self.assertEqual((row['res_fire'].get('firm'), row['res_fire']['minor'], row[WHOLE].get('sub')), (True, True, None))

    def test_first_is_what_the_slot_can_carry(self):
        """«Первым щит, сопротивления потом» — на всех слотах, а на кольце щита не бывает: решать первым там нечему, и сопротивления внутри
        живучести, как у плана, где решает вся защита вместе."""
        rings, got = [text('Кольца', 'Кольцо с рубином', x) for x in ('+40% к сопротивлению огню', '+30 к максимуму здоровья')], []
        self.plan = dict(PLAN, slots=PLAN['slots'] + [{'id': 'ring1', 'name': 'Кольцо', 'gear': 'Ring'}])
        for order, rest in ((['es'], ['res_fire', 'life']), ([], ['es', 'res_fire', 'life'])):
            self.lists = {'ring1': (order, rest, [])}
            got.append(self.answer(*rings, slot='ring1'))
        self.assertEqual(got[0], got[1])
        row = {ln['id']: ln for ln in got[0]['lines']}
        self.assertEqual((row[WHOLE].get('sub'), row[WHOLE]['group'], sorted(row)), (None, 'sum', [WHOLE, 'life', 'res_fire']))

    def test_a_stat_the_tree_will_cancel(self):
        """Здоровье, которое отменит узел дерева этапа (впереди «Maximum Life is 1»): пока узел не взят, герой теряет его на деле — оно в
        итоге, где бы ни стояло в списке, и ответ тот же, что без узла. У героя с узлом здоровья 1 (test_heropool), и весить ему нечем."""
        self.lists = {'body': ([], ['es', 'evasion'], ['life'])}
        old, new = body(ROBE, '+140 к максимуму здоровья', props=[ES % 100]), body(ROBE, props=[ES % 130])
        for lowered in ({'life': {'node': 'проба'}}, None):
            with self.subTest(lowered=lowered):
                st, row = self.both(old, new, 'worse', lowered=lowered)
                self.assertEqual([(ln['id'], ln['group'], ln.get('firm', False)) for ln in st['lines']],
                                 [(WHOLE, 'sum', False), ('es', 'sum', True), ('life', 'sum', True)])
                self.assertAlmostEqual(row[WHOLE]['d'], sum(row[s]['d'] for s in ('es', 'life')), delta=0.011)

    def test_a_plainer_item_that_guards_better(self):
        """Белая вещь против жёлтой: расчёта «при одной защите баз» у слова по итогу героя нет — ответ не спорит с процентом. «Туда» +1% — уже лучше,
        «обратно» −1% — почти так же: у потери свой порог."""
        self.lists = {'body': ([], ['es', 'evasion', 'life', 'res_fire', 'res_cold'], [])}
        lines = '+60 к максимуму здоровья', '+30% к сопротивлению огню', '+30% к сопротивлению холоду'
        white = test_herostats.text('Нательные доспехи', ROBE, props=[ES % 171], rarity='Обычный')
        for base, es, back, rel in (('Обетное одеяние', 100, 'same', 1), ('Шёлковое платье', 80, 'worse', 5)):
            with self.subTest(base=base):
                yellow = body(base, *lines, props=[ES % es])
                st = self.answer(yellow, white)
                row = {ln['id']: ln for ln in st['lines']}
                self.assertEqual((st['verdict'], self.answer(white, yellow)['verdict']), ('better', back))
                self.assertEqual((row[WHOLE]['rel'], st['whole']['total'], st['even'], st['byEven'], st['basis']), (rel, rel, None, False, None))
                self.assertEqual(st['by']['id'], WHOLE)

    def test_what_is_over_the_limit_decides_nothing(self):
        """Огня сверх предела больше: живучести он не прибавит — и слова не меняет."""
        self.lists = {'body': ([], ['es', 'res_fire'], [])}
        fire = '+%d%% к сопротивлению огню'
        for es, ids in ((300, ['res_fire']), (303, [WHOLE, 'es', 'res_fire'])):
            with self.subTest(es=es):
                st, row = self.both(body(JACKET, fire % 100, props=[ES % 300]), body(JACKET, fire % 150, props=[ES % es]), 'same')
                self.assertEqual(([ln['id'] for ln in st['lines']], st['by'], st['byTie']), (ids, None, False))
                self.assertEqual(([ln['id'] for ln in st['lines'] if ln.get('decides')], row['res_fire']['cls']), ([], 'over'))
                self.assertNotIn('sub', row.get(WHOLE, {}))        # сопротивления в проценте, просто этого уже хватает

    def test_a_limit_of_the_list_does_not_split_the_defence(self):
        """Список слота меряет сопротивление своим пределом (до 40%): в живучести оно всё равно — урон держит предел героя."""
        self.lists = {'body': ([], ['es', {'id': 'res_fire', 'cap': 40}], [])}
        old, new = body(ROBE, props=[ES % 100]), body(ROBE, '+30% к сопротивлению огню', props=[ES % 130])
        st, row = self.both(old, new, 'better')
        self.assertEqual([(ln['id'], ln['minor']) for ln in st['lines']], [(WHOLE, False), ('es', True), ('res_fire', True)])
        self.adds_up(st, row)

    def test_a_little_resistance(self):
        """Доспех с 8% молнии против такого же без них, кампания: живучести это 1%, и строка молнии на виду. Терять нечего — «лучше на 1%», и руна
        на надетом слова не меняет: её вставят заново. Хаос даёт там доли процента. 30 здоровья взамен — лучше и того, и другого."""
        self.lists = {'body': ([], ['es', 'evasion', 'life', 'res_fire', 'res_lightning', 'res_chaos'], [])}
        bolt, dark, life = '+%d%% к сопротивлению молнии', '+%d%% к сопротивлению хаосу', '+%d к максимуму здоровья'
        plain, runed = body(ROBE, props=[ES % 40]), body(ROBE, '+14% к сопротивлению холоду (rune)', props=[ES % 40])
        for line, sid, want in ((bolt % 8, 'res_lightning', ('better', 'лучше на 1%')), (dark % 8, 'res_chaos', ('same', 'почти так же'))):
            with self.subTest(sid=sid):
                for worn in (plain, runed):
                    st = self.answer(worn, body(ROBE, line, props=[ES % 40]), level=12)
                    self.assertEqual((st['verdict'], str(herostats.said(st))), want)
                    self.assertGreater(next(ln for ln in st['lines'] if ln['id'] == sid)['worth'], 0)
                self.assertEqual(self.answer(body(ROBE, line, props=[ES % 40]), plain, level=12)['verdict'], 'same')
                self.both(body(ROBE, life % 30, props=[ES % 40]), body(ROBE, line, props=[ES % 40]), 'worse', level=12)
        self.assertFalse(self.answer(plain, body(ROBE, dark % 8, props=[ES % 40]), level=12)['lines'][-1]['minor'])

    def test_chaos_does_not_outweigh_the_elements(self):
        """Лучший аффикс хаоса за две дыры в стихиях — хуже: все сопротивления весят одной мерой."""
        self.lists = {'body': ([], ['es', 'evasion', 'life', 'res_fire', 'res_cold', 'res_chaos'], [])}
        old = body(ROBE, '+30% к сопротивлению огню', '+30% к сопротивлению холоду', props=[ES % 300])
        st, row = self.both(old, body(ROBE, '+27% к сопротивлению хаосу', props=[ES % 300]), 'worse')
        self.assertTrue(0 < row['res_chaos']['d'] < -row['res_fire']['d'] - row['res_cold']['d'], row)

    def test_chaos_alone_is_inside_too(self):
        """Из защиты слот ищет один хаос: живучесть меряет и его, и 40 здоровья, которых список не назвал, — ответ один при любом списке. Мера
        места — лучший аффикс всей защиты, а не хаоса: тот двигает живучесть на долю процента, и доли строк вышли бы в разы больше."""
        dark, life = '+%d%% к сопротивлению хаосу', '+%d к максимуму здоровья'
        old, new = body(ROBE, dark % 8, life % 40, props=[ES % 100]), body(ROBE, dark % 27, props=[ES % 100])
        for lists in (([], ['res_chaos'], []), ([], ['res_chaos'], ['life']), ([], ['res_chaos', 'life'], []), ([], ['life'], ['res_chaos']),
                      ([], [], ['life', 'res_chaos'])):
            with self.subTest(lists=lists):
                self.lists = {'body': lists}
                st, row = self.both(old, new, 'worse')
                self.assertEqual((st['by']['id'], row['res_chaos'].get('firm'), st['whole']['total']), (WHOLE, True, -3))
                self.assertLess(abs(row[WHOLE]['d']), 0.25)

    def test_the_first_by_order_is_the_whole_defence(self):
        """План ставит здоровье первым: решает не само здоровье, а сколько герой выдержит. Энергощита прибавилось втрое больше, чем
        убыло здоровья, — лучше, и решил энергощит."""
        self.lists = {'body': (['life'], ['es'], [])}
        st = self.answer(body(ROBE, '+60 к максимуму здоровья', props=[ES % 100]), body(ROBE, props=[ES % 400]))
        self.assertEqual((st['verdict'], st['by']['id']), ('better', WHOLE))
        st = self.answer(body(ROBE, '+90 к максимуму здоровья', props=[ES % 100]), body(ROBE, props=[ES % 110]))
        self.assertEqual((st['verdict'], st['by']['id']), ('worse', WHOLE))

    def test_the_row_of_the_whole(self):
        """Строка «Выживаемость героя»: сколько урона обычного монстра он выдержит с одной и с другой вещью и на сколько процентов это больше.
        Стоит над статами, из которых сложена, и цвет — у неё одной; у «Крафта» её нет, и нет её, когда ничего не меняется."""
        self.lists = {'body': (['spirit'], ['es', 'evasion', 'life', 'res_fire'], [])}
        old, new = body(JACKET, '+30 к духу', props=[ES % 300, EV % 100]), body(JACKET, '+30 к духу', '+30% к сопротивлению огню', props=[ES % 300, EV % 290])
        st, row = self.both(old, new, 'better')
        self.assertEqual([ln['id'] for ln in st['lines']], ['spirit', WHOLE, 'evasion', 'res_fire'])
        whole = row[WHOLE]
        self.assertEqual((whole['rel'], whole['d'] > 0, st['by'], whole['group'], whole['cls'], whole['arm']),
                         (round(100 * whole['new'] / whole['now'] - 100), True, {'id': WHOLE, 'short': 'Выживаемость героя', 'own': False}, 'sum', 'grow', True))
        self.assertEqual([row[s]['minor'] for s in (WHOLE, 'evasion', 'res_fire')], [False, True, True])
        self.assertAlmostEqual(whole['d'], row['evasion']['d'] + row['res_fire']['d'], delta=0.011)
        self.assertEqual(self.answer(new, old)['lines'][1]['rel'], round(100 * whole['now'] / whole['new'] - 100))
        self.assertNotIn(WHOLE, [ln['id'] for ln in self.answer(old, new, prep={'lean': True})['lines']])
        self.assertNotIn(WHOLE, [ln['id'] for ln in self.answer(old, old)['lines']])
        self.assertNotIn(WHOLE, [ln['id'] for ln in self.answer(old, new, hero={})['lines']])

    def test_without_the_hero_the_measure_is_the_affix(self):
        """Уровня героя программа ещё не знает — мера прежняя: каждый стат долей своего лучшего аффикса."""
        st = self.answer(body(ROBE, props=[ES % 100, EV % 4]), body(JACKET, props=[ES % 100, EV % 299]), hero={})
        self.assertEqual((st['verdict'], 'hero' in st['lines'][0]), ('better', False))

    def test_a_unique_the_plan_names(self):
        """Уникальный предмет — цель слота (wish): место он держит, пока живучесть с другим не больше на 5%. «Туда» и «обратно» — один
        ответ: предмет, который надели вместо него, окно назад не меняет. База, которую план зовёт по имени, решает первой и при
        живучести вдвое больше."""
        worn, seen = body(JACKET, props=[ES % 300, EV % 900]), {}
        for es in (150, 305, 325, 350, 600):
            new = body(JACKET, props=[ES % es, EV % 900])
            for base in (True, False):
                row = {'now': 'названный', 'new': 'любой', 'wish': base}
                there, back = self.answer(worn, new, base=dict(row, delta=-1)), self.answer(new, worn, base=dict(row, delta=1))
                rel = next(ln['rel'] for ln in there['lines'] if ln['id'] == WHOLE)
                seen[es, base] = there['verdict'], rel, there['by']['id']
                self.assertEqual({there['verdict'], back['verdict']}, {'better', 'worse'}, (es, base))
                for st in (there, back):
                    first = st['lines'][0]
                    self.assertEqual((first['id'], bool(first.get('decides'))), ('base', st['by']['id'] == 'base'))
        self.assertEqual({es: seen[es, False][::2] for es in (150, 305, 325, 350, 600)}, dict.fromkeys((150, 305, 325, 350, 600), ('worse', 'base')))
        for es in (150, 305, 325, 350, 600):
            verdict, rel, by = seen[es, True]
            self.assertEqual((verdict, by), ('better', WHOLE) if rel >= herostats.WISH + 1 else ('worse', 'base'), (es, rel))
        self.assertTrue(seen[325, True][1] < herostats.WISH < seen[350, True][1], seen)

    def test_a_unique_against_the_whole_hero(self):
        """Против уникального предмета плана говорят живучесть и урон вместе: +30% живучести при −25% урона — не лучше, и он держит место. То
        же, что он (или ничего), — тоже он. Ступень без wish — прежняя."""
        bar = math.log(1.1)         # лучший аффикс — 10% живучести

        def rows(firm, hurt, delta=-1, **wish):
            worth = math.log(1 + firm / 100)
            d = round(worth / bar, 2)
            return [dict({'id': 'base', 'cls': 'base', 'd': delta, 'delta': delta}, **wish),
                    {'id': 'life', 'cls': 'grow', 'group': 'sum', 'firm': True, 'worth': worth, 'd': d, 'delta': (d > 0) - (d < 0), 'minor': False},
                    {'id': herostats.DAMAGE, 'cls': 'grow', 'group': 'sum', 'worth': math.log(1 + hurt / 100), 'd': round(hurt / 20, 2), 'delta': (hurt > 0) - (hurt < 0), 'minor': False}]
        for firm, hurt, want in ((30, 0, 'better'), (0, 30, 'better'), (30, -10, 'better'), (4, 0, 'worse'), (0, 4, 'worse'), (3, 3, 'better'),
                                 (30, -25, 'worse'), (-10, 8, 'worse'), (-30, 0, 'worse'), (0, 0, 'worse')):
            with self.subTest(firm=firm, hurt=hurt):
                self.assertEqual(herostats.tally(rows(firm, hurt, wish=True))[0], want)
                self.assertEqual(herostats.tally(rows(firm, hurt))[0], 'worse')
                back = rows(100 / (1 + firm / 100) - 100, 100 / (1 + hurt / 100) - 100, 1, wish=True)
                self.assertEqual(herostats.tally(back)[0], {'better': 'worse', 'worse': 'better'}[want])

    def test_the_craft_takes_the_rows_of_the_parent(self):
        """«Крафт» берёт строки тех статов, где новый предмет и «родитель» одинаковы, у родителя: ответ — тот же, что целиком, какой бы
        стат защиты ни сменился — и тот, которого список слота не назвал."""
        worn, fire, life = body(JACKET, props=[ES % 300, EV % 900]), '+30% к сопротивлению огню', '+60 к максимуму здоровья'
        first = body(JACKET, fire, props=[ES % 200, EV % 700])
        key, node = herostats.hero_keys(PLAN)['body'], {'тест': [['maximum_energy_shield_+%', 100], ['evasion_rating_+%', 100], [DEFLECT, 40]]}
        for named in (['es', 'evasion', 'life', DEFLECT, 'armour', 'res_fire'], ['es', 'res_fire']):
            self.lists = {'body': ([], named, [])}
            parent = self.answer(worn, first, prep={'lean': True}, deflect=40), self.item(first)
            for new in (body(JACKET, fire, props=[ES % 260, EV % 700]), body(JACKET, fire, props=[ES % 200, EV % 1300]),
                        body(JACKET, fire, life, props=[ES % 200, EV % 700]), body(JACKET, fire, life, props=[ES % 420, EV % 100])):
                with self.subTest(named=named, new=new):
                    whole = self.answer(worn, new, prep={'lean': True}, deflect=40)
                    short = herostats.compare(self.cat, dict(PLAN, lists=lists(**self.lists), floors={}), 'body', key, self.item(new),
                                              {key: {'at': 1.0, 'item': parent[0]['_raw']['ref']}}, {}, 79,
                                              hero=self.hero('тест', extra=node, level=65), prep={'lean': True}, prior=parent)
                    self.assertEqual(dict(short, _raw=None), dict(whole, _raw=None))
