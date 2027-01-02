# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""«Ищем» на месте в крафте: шаги, шансы, белая база и строка «искать» — сперва ради того, что назвал автор плана (seek.py), потом расчёт.
Запуск: python -X utf8 -m unittest planner.test_craftseek"""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import basepick  # noqa: E402
import craftcore  # noqa: E402
import invest  # noqa: E402
import seek  # noqa: E402
import test_craftdesk as tc  # noqa: E402
import test_craftrunes as tr  # noqa: E402
import test_craftworn as tw  # noqa: E402
import test_invest as ti  # noqa: E402
import test_pathonce as once  # noqa: E402
from test_craftrunes import BOLT, CHAOS, COLD, FIRE  # noqa: E402


class Case(tw.Case):
    """Герой test_craftworn: урон и выживаемость посчитаны. places — что автор плана ищет на местах."""

    def seek(self, **places):
        with self.app.cond:
            self.app.plan = dict(self.app.plan, seek=[{'slot': s, 'stats': list(ids)} for s, ids in places.items()])
            self.app._bump()

    def lines(self, core, slot, key, item):
        return [(rec, g) for side in 'PS' for rec, g in core.side_lines(slot, key, item, side) if g.get('new') is not None]

    def gives(self, rec, sid):
        return not {x[0] for x in rec.get('st') or ()}.isdisjoint(self.core.ids_on(sid, self.worn.get('cls_id')))


class MeasureTest(Case):
    def test_the_sought_is_ahead_of_the_count(self):
        """На кольце ищут хаос: строка, что даёт его хоть пятую часть лучшей, — впереди всякой другой, сколько бы герой ни выиграл с той; больше
        хаоса — раньше. Прочие строки — своим расчётом."""
        self.seek(ring=[CHAOS])
        self.own(ring=self.ring((BOLT, 6, 32)))
        self.assertEqual((self.core.wish_of('ring'), self.core.wish_of('belt'), self.core.want_of('ring')[0]), ((CHAOS,), (), CHAOS))
        got = self.lines(self.core, 'ring', self.key, self.worn)
        dark = [(rec, g) for rec, g in got if self.gives(rec, CHAOS)]
        rest = [(rec, g) for rec, g in got if not self.gives(rec, CHAOS)]
        self.assertGreater(min(len(dark), sum(1 for _r, g in rest if g['cls'] == 1)), 3)
        self.assertEqual({(g['cls'], g['stats'][0]) for _r, g in dark}, {(1, CHAOS)})
        self.assertEqual({g['tier'] for _r, g in got}, {0})        # ступень одна: шанс шага — всё, с чем вещь станет лучше
        key = self.core.order_key
        self.assertLess(max(key(g) for _r, g in dark), min(key(g) for _r, g in rest))
        row = sorted(dark, key=lambda x: key(x[1]))
        tops = [max(hi for _s, _lo, hi in rec['st']) for rec, _g in row]
        self.assertEqual(tops, sorted(tops, reverse=True))
        self.assertTrue(0.7 < row[0][1]['amount'] < 1.05, row[0][1]['amount'])          # лучшая строка места — единица меры, а это кольцо 70 уровня

    def test_less_of_it_is_never_a_success(self):
        """Вещь, на которой искомого меньше, не «лучше», какой бы сильной ни была; поровну — решает расчёт."""
        self.seek(ring=[CHAOS])
        self.own(ring=self.ring((CHAOS, 5, 22), ('life', 4, 60)))
        strong = next(x for x in [self.core.put(self.core.off(self.worn, 0), rec, low=True) for rec, _g in self.lines(self.core, 'ring', self.key, self.core.off(self.worn, 0))
                                  if self.gives(rec, 'life')][::-1] if x is not None)
        self.assertEqual((self.core.versus('ring', self.key, strong, self.worn), self.core.clearly('ring', self.key, strong, self.worn)), ('worse', False))
        self.assertLess(self.core.total('ring', self.key, strong, self.worn), -50)
        more = [(rec, g) for rec, g in self.lines(self.core, 'ring', self.key, self.worn) if self.gives(rec, FIRE)][-1]
        self.assertEqual(self.core.versus('ring', self.key, more[1]['new'], self.worn), 'better')

    def test_the_short_count_is_the_whole_one(self):
        """Счёт пути складывает ответ из строк — с «Ищем» та же польза, то же слово и то же «заметно лучше», что у сравнения предмета целиком."""
        self.seek(ring=[CHAOS], gloves=[COLD, 'evasion'], belt=[FIRE, COLD, BOLT])
        d = self.own()
        for slot in ('ring', 'gloves', 'belt'):
            key = d.keys[slot]
            worn = d.worn[key]['item']
            white = d.white_of(worn['base_en'])
            core, fast = (craftcore.Core(d.for_white(slot, key, white), (), memo={}) for _n in range(2))
            fast.brief = True
            want = core.want_of(slot)
            capped = [s for s in want if s in core.caps and s not in core.late]
            ahead = 0
            for rec, g in self.lines(core, slot, key, white):
                new, m = g['new'], g['new']['mods'][-1]
                named = lambda c, x: c.line_stat(slot, x['stats'], d._touched(new, m), new, m) if x['cls'] else None      # noqa: B023, E731
                whole, short = core._by_hero(slot, key, new, white, (new, white), None, want, capped), fast.gain(slot, key, new, white)
                for c, x in ((core, g), (fast, short)):
                    self.assertEqual((x['cls'], x['tier'], named(c, x)), (whole['cls'], whole['tier'], named(core, whole)), (slot, rec['id']))
                    self.assertAlmostEqual(x['amount'], whole['amount'], 6, (slot, rec['id']))
                self.assertEqual([f(slot, key, new, worn) for f in (core.versus, core.clearly)], [f(slot, key, new, worn) for f in (fast.versus, fast.clearly)], (slot, rec['id']))
                ahead += g['cls'] == 1 and g['value'][0] > 0
            self.assertGreater(ahead, 3, slot)

    def test_an_empty_word_changes_nothing(self):
        """Автор ничего не назвал: ни меры, ни места впереди — всё решает расчёт."""
        self.own(ring=self.ring((BOLT, 6, 32)))
        self.assertEqual((self.core.wish_of('ring'), self.core._wish('ring', self.worn, self.core.off(self.worn, 0), self.f.gauge)), ((), None))
        self.assertEqual({(g['tier'], len(g['value'])) for _r, g in self.lines(self.core, 'ring', self.key, self.worn) if g['cls'] == 1}, {(0, 3)})


class StepTest(Case):
    def test_the_step_catches_the_sought_first(self):
        """Перчаткам с местами шаг тот же, а первым ловят хаос, которого на них ищут; число «на 5% и больше» причина не обещает."""
        worn = self.piece('gloves', (BOLT, 7, 37), ('life', 9, 150), evasion=280)
        self.own('gloves', gloves=worn)
        plain = self.rows(self.answer())
        self.seek(gloves=[CHAOS])
        self.own('gloves', gloves=worn)
        a = self.answer()
        rows = self.rows(a)
        self.assertRegex(rows[0][1], '^сопротивление хаосу от')
        self.assertFalse(plain and plain[0][1].startswith('сопротивление хаосу'))
        if a.get('luck'):
            self.assertNotIn('и больше', tw.said(a['luck']['why']))

    def test_a_find_with_less_of_it_is_asked_too(self):
        """Находка, на которой искомого меньше, — не «продать» без счёта: сущность, что даёт искомое, — верный шаг, и причина называет его."""
        self.seek(ring=[FIRE])
        self.own(ring=self.ring((FIRE, 4, 20), ('life', 8, 130)))
        blue = self.core.turn(self.core.clean(self.worn), 'magic')
        base = basepick.of_item(self.cat, blue)
        self.assertEqual(base['name'], 'Ruby Ring')
        d = self.d.for_found('ring', self.key, blue)
        got = d.core.essence('ring', self.key, blue)
        self.assertEqual(got[1]['stats'][0], FIRE)
        res = d.with_sure('ring', self.key, blue)
        self.assertEqual((res['verdict'], res['by']['id']), ('better', seek.LINE))
        self.assertIn('ищем сопротивление огню', tw.said(d.why_of(self.key, res)))

    def test_the_white_base_can_carry_it(self):
        """На сапогах ищут энергетический щит, а поле «Защита» — ловкость: белая база — ловкость и интеллект. Щит нигде не назван — прежняя."""
        kind = lambda d: next(t for t in basepick.of_item(self.cat, d.core.slot_white('boots', d.keys['boots']))['tags'] if t.endswith('_armour'))      # noqa: E731
        self.assertEqual(kind(self.own('boots')), 'dex_armour')
        self.seek(boots=['es'])
        d = self.own('boots')
        self.assertEqual((d.core.wish_of('boots'), kind(d)), (('es',), 'dex_int_armour'))
        self.assertGreater(seek.best(self.cat, d.at, 'boots', 'es'), 0)
        self.seek(boots=[FIRE])
        self.assertEqual(kind(self.own('boots')), 'dex_armour')

    def test_a_resource_goes_where_the_item_asks_for_it(self):
        """Кость ответ о ней зовёт первым делом в перчатки, где не хватает молнии и хаоса из того, что на них ищут, — туда же, куда её зовёт окно
        самих перчаток (порог шанса здесь ниже: без предзнаменования кость ловит их в одном случае из девяти). Вместо средней прибавки сказано,
        что ищут. А перчатки, на которых искомого нет вовсе, лучше заменить: белая база с сущностью даст его наверняка."""
        def asked(*mods):
            d, view = self.own('gloves', gloves=self.piece('gloves', *mods, ('life', 9, 150), evasion=280)), self.app.view()
            hin = (self.app._dmg or (None, {}))[1].get('hin')
            with mock.patch.object(invest, 'LUCK', 0.1):
                got = invest.answer(d, ti.resource(self.cat, 'Preserved Rib'), view, hin, ())
            return [(tw.said(r['sub']), tw.said(r['note'])) for r in got['rows']], got['verdict']
        two = (FIRE, 8, 44), (COLD, 7, 37)
        self.assertNotIn('Перчатки', str(asked(*two)))
        self.seek(gloves=[FIRE, COLD, BOLT, CHAOS])
        rows, verdict = asked(*two)
        self.assertEqual((rows[0], verdict), (('Перчатки', 'ищем на перчатках'), 'put'), rows)
        self.assertRegex(tw.said(self.answer('gloves').get('answer')), 'ребро')
        self.seek(gloves=[CHAOS])
        self.assertNotIn('Перчатки', str(asked(*two)))

    def test_the_ring_with_its_own_line(self):
        """Кольцу, на котором ищут холод, белая база — с собственным сопротивлением холоду; автор плана молчит — та, с которой герой сильнее."""
        base = lambda d: basepick.of_item(self.cat, d.core.slot_white('ring', d.keys['ring']))['name']      # noqa: E731
        was = base(self.own())
        self.seek(ring=[COLD])
        d = self.own()
        self.assertEqual((was, base(d)), ('Topaz Ring', 'Sapphire Ring'))
        self.assertGreater(seek.best(self.cat, d.at, 'ring', COLD), 30)


class ResourceTest(ti.HeroCase):
    """Ответ F2 о ресурсе у плана с «Ищем» (31.12.2026: на пробном плане редактора «не посчитано» говорили сферы и кости)."""
    ORBS = ('Orb of Transmutation', 'Orb of Alchemy', 'Regal Orb', 'Exalted Orb', 'Chaos Orb', 'Preserved Collarbone')

    def dress(self, rarity='Редкий', *mods, ilvl=80):
        """Герой 31 уровня с кольцом, на котором ищут сопротивление огню; часть свойств такого кольца ему ещё не по уровню."""
        self.wear(self.dagger())
        name = ('Проба', 'Железное кольцо') if rarity == 'Редкий' else ('Железное кольцо', None)
        self.wear(tc.item_text('Кольца', rarity, *name, ilvl=ilvl, mods=[tc.mod_text(self.cat, m) for m in mods]))
        with self.app.cond:
            self.app.plan = dict(self.app.plan, seek=[{'slot': 'ring', 'stats': [FIRE]}])
            self.app._bump()

    def test_an_item_out_of_reach_takes_the_sought_away(self):
        """Кольцо, которое со свойством не по уровню перестанет действовать, меряют пустым местом: искомого там нет вовсе."""
        self.dress('Редкий', 'FireResist3', 'IncreasedLife4')
        h, _view = self.hero()
        key = h.d.keys['ring']
        worn, core = h.item_at(key), h.d.core
        self.assertEqual(core.wish_of('ring'), (FIRE,))
        off = tc.craftdesk.without(self.cat, worn, next(n for n, m in enumerate(worn['mods']) if FIRE in (h.d.passport(dict(worn, mods=[m])) or {}).get('stats', {})))
        self.assertLess(core.wished('ring', None, worn), -seek.EVEN)
        self.assertAlmostEqual(core.wished('ring', None, worn), core.wished('ring', off, worn))
        self.assertEqual(core.wished('ring', None, off), 0.0)
        self.assertLess(h.effect('ring', key, None)['zones'], -invest.WISHED * invest.BEST * seek.EVEN)

    def test_every_orb_answers(self):
        """Слово автора плана весит столько, что множитель героя без искомого — ноль: на него не делят, а прибавку дают зоны."""
        for rarity, mods in (('Редкий', ('FireResist3', 'IncreasedLife4')), ('Волшебный', ('FireResist3',)), ('Обычный', ())):
            self.dress(rarity, *mods)
            for weight in (invest.WISHED, 1000.0):
                for en in self.ORBS:
                    with self.subTest(rarity=rarity, weight=weight, en=en), mock.patch.object(invest, 'WISHED', weight):
                        got = self.ask(en)
                        self.assertIn(got['verdict'], ('put', 'hold', 'needless'))
                        self.assertTrue(got['rows'] or got['why'])

    def test_the_zones_say_the_same(self):
        """Прибавка одними зонами (by_zones) — та же мера: без «Ищем» оба счёта называют один шанс и одну сторону."""
        self.dress('Обычный')
        with self.app.cond:
            self.app.plan = dict(self.app.plan, seek=[])
            self.app._bump()

        def outs(lost):
            h, view = self.hero()
            with mock.patch.object(invest, 'LOST', lost), mock.patch.object(invest.Invest, 'best', lambda i, opts: opts):
                return {way: next(o for o in getattr(invest.Invest(h, ti.resource(self.cat, en), view, only=h.d.keys['ring']), way)() if o['slot'] == 'ring')
                        for en, way in (('Orb of Transmutation', 'do_transmute'), ('Orb of Alchemy', 'do_alchemy'))}
        usual, plain = outs(invest.LOST), outs(float('inf'))
        for way, o in usual.items():
            self.assertEqual((plain[way]['p'], plain[way]['z']), (o['p'], o['z']), way)
            self.assertGreater(o['mean'], 0)
            self.assertTrue(0.5 < plain[way]['mean'] / o['mean'] < 2, (way, plain[way]['mean'], o['mean']))


class PathTest(Case):
    """Полный крафт белой базы со словом автора плана (craftpath): счёт складывает ответы из строк и предметы без неслышных строк."""
    place, path = once.OnceCase.place, once.OnceCase.path
    whole, questions, check = once.SameTest.whole, once.SameTest.questions, once.SameTest.check

    def test_the_path_answers_as_the_window(self):
        """Каждый восьмой вопрос счёта — заново ядру, что сравнивает предметы целиком: тот же ответ, та же польза, то же «заметно лучше»."""
        self.seek(gloves=[CHAOS, COLD])
        d = self.own('gloves')
        core = d.for_white('gloves', self.key, d.white_of(self.worn['base_en'], d.ilvl)).core
        self.assertEqual((core.priced, core.wish_of('gloves')), (True, (CHAOS, COLD)))
        self.check(core, 'gloves', 8)


class UnlistedTest(tr.Case):
    """План нового вида без единого списка статов, и урона героя программа не считает: пусто — подбирает программа."""
    stages = [dict(tr.Case.stages[0], stats={'order': [], 'sum': [], 'tie': []})]

    def test_the_program_picks_by_itself(self):
        d = self.dress(**self.suit(gloves=self.piece('gloves', (BOLT, 7, 37), ('life', 9, 150), evasion=280)))
        self.assertIsNone((d.hero or {}).get('meter'))
        self.assertEqual((d.listed(), d.known(), d.core.priced, d.nothing_sought('gloves')), (False, True, True, False))
        key = d.keys['gloves']
        core = d.for_worn('gloves', key).core
        up = [g for side in 'PS' for _r, g in core.side_lines('gloves', key, d.worn[key]['item'], side) if g['cls'] == 1]
        self.assertTrue({COLD, CHAOS, 'evasion'} <= {g['stats'][0] for g in up}, {g['stats'][0] for g in up})         # огонь у героя уже у предела

    def test_a_plan_with_lists_keeps_them(self):
        """Списки есть, а урон не посчитан: судят они, как прежде."""
        self.tearDown()
        self.stages = tr.Case.stages
        self.setUp()
        d = self.dress(**self.suit())
        self.assertEqual((d.listed(), d.known(), d.core.priced), (True, False, False))


if __name__ == '__main__':
    unittest.main()
