# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Шанс блока: число на щите, шанс героя и его максимум, доля в «Живучести героя» и строка в окне F2. Каталог — текущий (данные
игры 1.0), числа посчитаны рукой по правилам игры и Path of Building (CalcDefence, Block).
Запуск: python -X utf8 -m unittest planner.test_block"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import craftcore  # noqa: E402
import craftdesk  # noqa: E402
import heromodel  # noqa: E402
import herostats  # noqa: E402
import invest  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import itemtext  # noqa: E402
import test_craftcore  # noqa: E402
import test_craftdesk as tc  # noqa: E402
import test_toughness  # noqa: E402
import toughness  # noqa: E402
from test_ward import AR, EV, PLAN, Case, text  # noqa: E402

BLOCK, WHOLE = toughness.BLOCK, herostats.SURVIVAL
CHANCE = 'Шанс блока: %d%%'
OF_BASE = {'TowerShield': 26, 'CrestShield': 25, 'Targe': 25, 'Buckler': 20}        # шанс блока баз, что падают
INC, ADD, OWN = '%d%% увеличение шанса блока', '+%d%% к шансу блока', '+%d%% шанс блока (rune)'
PAST, LUCKY = 'Вы получаете %d%% урона от заблокированных ударов', 'Шанс блокировать урон удачлив'
MAIL, HELM = 'Полные латы', 'Фамильная тиара'


def crest(block, *lines, props=()):
    return text('Гербовые щиты', 'Гербовый щит ваал', *lines, props=[*props, CHANCE % block])


def tower(block, *lines, props=()):
    return text('Ростовые щиты', 'Ростовой щит ваал', *lines, props=[*props, CHANCE % block])


def focus(*lines):
    return text('Фокусы', 'Священный фокус', *lines, props=['Энергетический щит: 90'])


def ring(*lines):
    return text('Кольца', 'Кольцо с сапфиром', *lines)


class ItemTest(Case):
    """Что о блоке говорит предмет."""

    def shields(self):
        return [b for b in self.cat['bases'].values() if b['class'] in OF_BASE]

    def test_the_number_of_every_base(self):
        """Шанс блока несёт каждая база щита, что падает, — число данных игры; у прочих классов его нет."""
        falls = {(b['class'], (b.get('props') or {}).get(BLOCK)) for b in self.shields() if b.get('drop') == 'n'}
        self.assertEqual(falls, set(OF_BASE.items()))
        self.assertEqual({b['class'] for b in self.cat['bases'].values() if (b.get('props') or {}).get(BLOCK)}, set(OF_BASE))

    def test_the_line_of_the_client_in_every_language(self):
        """«Шанс блока: 25%» щита — на каждом языке клиента."""
        base = next(b for b in self.shields() if b['name'] == 'Vaal Crest Shield')
        for lang in self.cat['lang']:
            with self.subTest(lang=lang):
                client = itemtext.Client(self.cat, lang)
                item = itemcopy.identify(self.cat, itemcopy.parse(client.copy(base)))
                self.assertIn('%s: 25%%' % client.props[BLOCK], [x['text'] for x in item['plain']])
                self.assertEqual(itemstats.passport(self.cat, item)['stats'][BLOCK], 25)

    def test_the_game_drops_the_fraction(self):
        """Щиты героев poe.ninja (30.12.2026): база, увеличение, число на щите — с качеством 20% и без него одно. 26 с 15% — 29,9, а щит
        пишет 29. По числу щита и увеличению база узнаётся точно."""
        for base, inc, shown in ((26, 15, 29), (26, 17, 30), (26, 19, 30), (26, 28, 33), (26, 30, 33), (25, 17, 29), (25, 20, 30), (25, 25, 31), (25, 28, 32),
                                 (20, 16, 23), (20, 27, 25), (20, 29, 25), (20, 40, 28), (26, 0, 26)):
            self.assertEqual((itemstats.floored(base, inc), itemstats.floored_core(shown, inc)), (shown, base), (base, inc))
        self.assertEqual([(b, i) for b in range(1, 60) for i in range(200) if itemstats.floored_core(itemstats.floored(b, i), i) != b], [])

    def test_a_rune_is_inside_the_printed_number(self):
        """База 25, аффикс 15%, руна «+5%», руна 15%, качество 20%: (25 + 5) × 1,3 = 39. Без рун — 25 × 1,15 = 28,75, то есть 28; база — 25."""
        for shown, lines, bare in ((28, [INC % 15], 28), (30, [OWN % 5], 25), (32, [INC % 15, INC % 15 + ' (rune)'], 28),
                                   (39, [INC % 15, OWN % 5, INC % 15 + ' (rune)'], 28)):
            with self.subTest(lines=lines):
                item = self.item(crest(shown, *lines, props=['Качество: +20% (augmented)']))
                p = itemstats.passport(self.cat, item)
                self.assertEqual((p['stats'][BLOCK], itemstats.bare(p)['stats'][BLOCK]), (shown, bare))
                # и у щита, чьей базы каталог не знает
                self.assertEqual([herostats.base_value(self.cat, BLOCK, item, base, p) for base in (None, {})], [25, 25])

    def test_the_heros_line_on_a_shield(self):
        """«+5% к шансу блока» — строка героя, не щита: к числу щита она прибавляется."""
        self.assertEqual(self.p(crest(25, ADD % 5))['stats'][BLOCK], 30)


class CraftTest(test_craftcore.NewCoreCase):
    """Щит в «Крафте»: белый щит программы и пересчёт его числа."""

    def test_a_white_shield_blocks(self):
        """Белый щит, который программа пишет сама, несёт шанс блока базы: без него любой путь крафта щита был бы хуже надетого."""
        core = self.core()
        for name, block in (('Vaal Tower Shield', 26), ('Vaal Crest Shield', 25), ('Soaring Targe', 25), ('Ancient Buckler', 20)):
            with self.subTest(name=name):
                self.assertEqual(itemstats.passport(self.cat, core.white(name, 75))['stats'][BLOCK], block)

    def test_an_affix_changes_the_number(self):
        """Каждая ступень «#% увеличение шанса блока» на белом щите: число — по правилу игры; снять строку — снова число базы."""
        core, seen = self.core(), 0
        for name, own in (('Vaal Tower Shield', 26), ('Vaal Crest Shield', 25), ('Ancient Buckler', 20)):
            white = dict(core.white(name, 82), rarity='rare', advanced=True)
            for rec in core.pool(white, 'P'):
                if not any(x[0] == 'local_block_chance_+%' for x in rec.get('st') or ()):
                    continue
                for low in (True, False):
                    item = craftdesk.with_rec(self.cat, white, rec, None, low=low)
                    pct, seen = item['mods'][-1]['values'][0][0], seen + 1
                    self.assertEqual(itemstats.passport(self.cat, item)['stats'][BLOCK], math.floor(own * (100 + pct) / 100 + 1e-9), (name, pct))
                    self.assertIn('%d%%' % math.floor(own * (100 + pct) / 100 + 1e-9), ' '.join(x['text'] for x in item['plain']))
                    back = craftdesk.without(self.cat, item, len(item['mods']) - 1)
                    self.assertEqual(itemstats.passport(self.cat, back)['stats'][BLOCK], own)
        self.assertGreaterEqual(seen, 18)


class HeroTest(Case):
    """Шанс блока героя: (число щита + прибавки) × увеличения, не больше максимума."""

    def block(self, *items, **kw):
        nodes = {'тест': [list(x) for x in kw.pop('tree', ())]}
        return self.totals(*items, nodes=('тест',), extra=nodes, **kw)[BLOCK]

    def test_the_shield_and_what_adds_to_it(self):
        """26 и узлы на 61% — 41,86, окно героя пишет 42; 26 + 15 и 15% — 47,15. Увеличение без щита не блокирует ничего."""
        big = (tower(26), 'TowerShield')
        for tree, want in (((), 26), ((('block_chance_+%', 61),), 42), ((('additional_block_%', 15), ('block_chance_+%', 15)), 47)):
            self.assertEqual(self.block(big, tree=tree)['total'], want, tree)
        self.assertEqual(self.block((crest(25), 'CrestShield'), (ring(INC % 6), 'Ring'))['total'], 27)
        self.assertEqual(self.block((ring(INC % 60), 'Ring'))['total'], 0)

    def test_the_maximum(self):
        """Больше 50% шанса не бывает; максимум поднимают строки «к максимуму шанса блока», но не выше 90%; «Идеальное построение» ставит 75%."""
        big, much = (tower(26), 'TowerShield'), ('block_chance_+%', 300)
        for tree, want in (((('block_chance_+%', 100),), 50), ((much, ('additional_maximum_block_%', 2)), 52), ((much, ('additional_maximum_block_%', 60)), 90),
                           ((much, ('maximum_block_chance_override', 75)), 75)):
            self.assertEqual(self.block(big, tree=tree)['total'], want, tree)

    def test_another_chance_instead_of_the_shields_own(self):
        """«35% базового шанса блока от надетого щита вместо его собственного»: 35, без щита — ничего. «Нельзя блокировать» — ноль."""
        node = (('block_chance_from_equipped_shield_is_%', 35),)
        self.assertEqual([self.block(*x, tree=node)['total'] for x in ([(tower(33), 'TowerShield')], [(ring(), 'Ring')])], [35, 0])
        self.assertEqual(self.block((tower(26, 'Нельзя блокировать'), 'TowerShield'))['total'], 0)

    def test_lines_about_what_is_worn(self):
        """«+20% к шансу блока с фокусом в руках» — только с фокусом; «3% увеличение за каждые 100 суммарной брони»: 384 — на 9% (полные сотни)."""
        line = '+20% к шансу блока с фокусом в руках'
        self.assertEqual([self.block((ring(line), 'Ring'), *x)['total'] for x in ([], [(focus(), 'Focus')])], [0, 20])
        mail = text('Нательные доспехи', MAIL, '3% увеличение шанса блока за каждые 100 суммарной брони на одетых доспехах', props=[AR % 384])
        self.assertEqual(self.block((crest(25), 'CrestShield'), (mail, 'Body Armour'))['total'], 27)

    def test_the_traits_of_the_block(self):
        """Строки о самом блоке — черты героя: сколько проходит и удачлив ли шанс."""
        pairs = [(self.p(tower(26, LUCKY, PAST % 20)), 'TowerShield')]
        got = heromodel.traits(self.cat, self.hero(), pairs)
        self.assertEqual({k: v for k, v in got.items() if v}, {'blocked': 20, 'blockLuck': 1})


class BlowTest(test_toughness.SkinCase):
    """Блок в «Живучести героя»: заблокированный удар урона не наносит, и блокируют все удары, кроме красной вспышки."""

    def test_how_much_longer_the_hero_lives(self):
        """25% — в 1 / 0,75 раза больше ударов, 50% — вдвое; четверть урона проходит — 1 / 0,625; удачливые 25% — это 43,75%."""
        for block, traits, want in ((25, None, 0.75), (50, None, 0.5), (50, {'blocked': 25}, 0.625), (25, {'blockLuck': 1}, 0.75 ** 2), (0, {'blockLuck': 1}, 1)):
            with self.subTest(block=block, traits=traits):
                self.assertAlmostEqual(self.firm.worth(self.at(traits, block=block)) - self.firm.worth(self.at()), -math.log(want))

    def test_it_multiplies_with_the_evasion(self):
        """Уклонился или заблокировал: 4000 уклонения — 52,5% ударов доходят, с блоком 50% — 26,25%."""
        self.assertAlmostEqual(self.firm.missed(self.at(block=50, evasion=4000)), 0.525 * 0.5)

    def test_the_share_of_the_block(self):
        """В сумме вкладов блок — своей строкой, и черты о блоке — ею же."""
        was, now = self.at(block=25, es=300), self.at({'blocked': 20}, block=40, es=500)
        parts = self.firm.parts(was, now, toughness.STATS)
        self.assertEqual({s for s, x in parts.items() if x}, {BLOCK, 'es'})
        self.assertAlmostEqual(parts[BLOCK], math.log(0.75 / (1 - 0.4 * 0.8)))

    def test_the_best_affix_stops_at_the_maximum(self):
        """Аффикс на 10% блока у героя с 45% прибавляет 5: максимум — 50%, с узлами — свой."""
        for most, more in ((50, 5), (52, 7), (75, 10)):
            now = dict(self.at(block=45), caps={BLOCK: most})
            self.assertAlmostEqual(self.firm.best(now, {BLOCK: 10}), math.log(0.55 / (0.55 - more / 100)))


class WindowTest(test_toughness.AnswerCase):
    """Щит в окне F2: блок — строкой под «Живучестью героя», а не отдельной мерой рядом с ней."""
    plan = dict(PLAN, slots=PLAN['slots'] + [{'id': 'offhand', 'name': 'Вторая рука', 'gear': 'CrestShield'}])
    lists = {'offhand': ([], ['es', 'life', 'evasion', BLOCK], [])}

    def rows(self, worn, new, want, **kw):
        return self.both(worn, new, want, slot='offhand', **kw)

    def test_the_row_stands_under_the_whole(self):
        """25% → 33% — на 12% живучее (0,75 / 0,67). Строка блока серая и под общей; без щита в счёте её доля — вся перемена."""
        st, row = self.rows(crest(25), crest(33, INC % 32), 'better')
        self.assertEqual([(ln['id'], ln['minor']) for ln in st['lines']], [(WHOLE, False), (BLOCK, True)])
        self.assertEqual((row[WHOLE]['rel'], row[BLOCK]['hero'], row[BLOCK]['heroNew'], st['by']['id']), (12, 25, 33, WHOLE))
        self.assertAlmostEqual(row[WHOLE]['d'], row[BLOCK]['d'], delta=0.011)

    def test_the_shares_make_the_change(self):
        """Блока меньше, здоровья больше — одно число: 25% → 0 стоит столько же, сколько четверть живучести."""
        st, row = self.rows(crest(25, '+20 к максимуму здоровья'), focus('+20 к максимуму здоровья'), 'worse')
        self.assertAlmostEqual(row[WHOLE]['d'], sum(row[s]['d'] for s in (BLOCK, 'es') if s in row), delta=0.021)
        self.assertEqual((row[BLOCK]['hero'], row[BLOCK]['heroNew']), (25, 0))

    def test_above_the_maximum_nothing_changes(self):
        """У героя с узлами на 100% блок уже 50% — щит с бо́льшим шансом живучести не прибавит."""
        tree = [['block_chance_+%', 100]]
        st = self.answer(crest(25), crest(33, INC % 32), slot='offhand', tree=tree)
        self.assertEqual((st['verdict'], [ln['id'] for ln in st['lines'] if ln['delta']]), ('same', []))

    def test_the_plan_puts_the_block_first(self):
        """План называет блок первым на всех слотах. Решает всё равно итог героя, а блок — часть живучести; в окне сопротивления у щита стоят
        отдельно, на шлеме, где блока не бывает, — внутри живучести, как у плана, который блока не называет."""
        named, plain = ([BLOCK], ['es', 'life', 'res_fire'], []), ([], ['es', 'life', 'res_fire'], [])
        self.lists = {'offhand': named}
        fire = '+30% к сопротивлению огню'
        st, row = self.rows(crest(25, fire), crest(33, INC % 32), 'better')
        self.assertEqual((row[WHOLE]['cls'], 'sub' in row[WHOLE], st['by']['id']), ('scarce', False, WHOLE))
        helm = [text('Шлемы', HELM, *x, props=['Энергетический щит: %d' % es]) for es, x in ((100, (fire,)), (140, ()))]
        got = []
        for x in (named, plain):
            self.lists = {'helmet': x}
            got.append(self.answer(*helm, slot='helmet'))
        self.assertEqual(got[0], got[1])
        whole = next(ln for ln in got[0]['lines'] if ln['id'] == WHOLE)
        self.assertEqual((whole['group'], 'sub' in whole, [ln['id'] for ln in got[0]['lines']]), ('sum', False, [WHOLE, 'es', 'res_fire']))

    def test_a_shield_that_lets_the_blow_through(self):
        """Строка «Вы получаете 20% урона от заблокированных ударов» — часть блока: щит с ней при том же шансе хуже."""
        st, row = self.rows(tower(30), tower(30, PAST % 20), 'worse')
        self.assertEqual((row[WHOLE]['delta'], st['by']['id']), (-1, WHOLE))


class AdviceTest(Case):
    """Советы о ресурсах меряют опасность тем же блоком."""

    def test_the_danger_of_the_hero(self):
        """Герой с щитом теряет от обычного монстра на четверть меньше."""
        firm = toughness.of(self.cat, self.hero(), lambda v: 0)
        h = type('H', (), {'firm': firm, 'caps': None, 'ci': False, '_at': invest.Hero._at})()
        bare = {'life': 1000, 'es': 0, 'armour': 0, 'evasion': 0, 'res_fire': 75, 'res_cold': 75, 'res_lightning': 75, 'res_chaos': 0}
        got = [invest.Hero.danger(h, dict(bare, block=x))[1] for x in (0, 25)]
        self.assertAlmostEqual(got[1] / got[0], 0.75)


if __name__ == '__main__':
    unittest.main()
