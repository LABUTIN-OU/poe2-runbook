# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Слово F2 о предмете — по итогу героя (herostats.hero_word, said): живучесть × урон, «лучше» от 1%, «хуже» от 3%, что решает рядом с итогом,
причина словом и числом; «ПОПРОБОВАТЬ» найденного (craftdesk.Desk.fair) — шанс от 20% и выше, чем у белой базы места.

Запуск: python -X utf8 -m unittest planner.test_heroword"""
import math
import os
import re
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import craftdesk  # noqa: E402
import flaskplaces  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402

LIFE, HIT = herostats.SURVIVAL, herostats.DAMAGE
BAR = 0.08          # лучший аффикс защиты места: +8% живучести


def pct(n):
    """Логарифм разницы в n процентов."""
    return math.log(1 + n / 100.0)


def line(sid, d, cls='common', **more):
    """Строка сравнения: d — разница долей лучшего аффикса, cls — scarce («решают по порядку»), floor (порог), common, base, kind."""
    return dict({'id': sid, 'short': sid, 'd': d, 'delta': (d > 0) - (d < 0), 'cls': cls, 'minor': abs(d) < herostats.TIE}, **more)


def word(life=0, hit=0, *lines, bar=BAR, **kw):
    """hero_word героя, чья живучесть с предметом другая на life процентов, а урон — на hit."""
    return herostats.hero_word(list(lines), pct(life), pct(hit), bar, **kw)


def said(w):
    return str(i18n.render(herostats.said({'whole': w['shown'], 'verdict': w['verdict']}), 'ru'))


class TotalTest(unittest.TestCase):
    """Пункты 1, 2 и 6 правила: слово и процент — из одного числа."""

    def test_the_word_is_the_total_of_the_hero(self):
        for life, hit, verdict, text in ((3, 0, 'better', 'лучше на 3%'), (0, 3, 'better', 'лучше на 3%'), (4, -2, 'better', 'лучше на 2%'),
                                         (3, -2, 'better', 'лучше на 1%'),
                                         (0, 0, 'same', 'почти так же'), (-2, 0, 'same', 'почти так же: \u22122%'), (-3, 0, 'worse', 'хуже на 3%'),
                                         (-9, 0, 'worse', 'хуже на 9%'), (10, -12, 'worse', 'хуже на 3%'), (9, -4, 'better', 'лучше на 5%'),
                                         (-2, 8, 'better', 'лучше на 6%')):
            w = word(life, hit)
            self.assertEqual((w['verdict'], said(w), w['shown']['split']), (verdict, text, False), (life, hit))

    def test_the_word_and_the_number_never_disagree(self):
        """Порог — о том проценте, что на экране: «почти так же: +1%» бывает только у вещи, чья замена съест вложенное."""
        for costly, up in ((True, 3), (False, 1)):
            for n in range(-800, 801):
                w = herostats.hero_word([], n / 10000.0, 0.0, BAR, costly=costly)
                seen = w['shown']['total']
                self.assertEqual(w['verdict'], 'better' if seen >= up else 'worse' if seen <= -3 else 'same', (costly, n))

    def test_one_percent_is_enough(self):
        """Любой вещи хватает +1% итога, хоть она чем-то и платит: половиной итога или заметной строкой (решено 30.12.2026). Замена съест помазание
        надетого — нужно 3%."""
        for life, hit in ((1, 0), (0, 1), (2, 0), (1, 1), (2, -1), (-1, 2), (-2, 3)):
            w = word(life, hit)
            self.assertEqual((w['verdict'], said(w)), ('better', 'лучше на %d%%' % w['shown']['total']), (life, hit))
        self.assertEqual([word(*x)['verdict'] for x in ((0, 0), (0.4, 0), (1, -1), (-1, 0))], ['same'] * 4)
        for ln in (line('res_fire', -0.3), line('mana', -0.3, group='tie'), line('res_cold', 0.3)):
            self.assertEqual([word(n, 0, ln)['verdict'] for n in (0, 1)], ['same', 'better'], ln['id'])
        self.assertEqual((word(2, 0, costly=True)['verdict'], said(word(2, 0, costly=True))), ('same', 'почти так же: +2%'))
        self.assertEqual(word(3, 0, costly=True)['verdict'], 'better')

    def test_what_the_worn_item_would_lose(self):
        """Вложенное в надетый предмет, что пропадёт с заменой, — помазание амулета. Руны — нет: их ставят заново у обеих сторон сравнения."""
        self.assertEqual([herostats.spent({'cls_id': 'Amulet', 'mods': [{'kind': k}]})
                          for k in ('enchant', 'rune', 'implicit', 'prefix', 'suffix', 'crafted', 'fractured')], [True] + [False] * 6)
        self.assertFalse(herostats.spent({'cls_id': 'Gloves', 'mods': [{'kind': 'enchant'}, {'kind': 'rune'}]}))
        self.assertEqual([herostats.spent(x) for x in (None, {}, {'mods': None}, {'mods': []})], [False] * 4)

    def test_more_damage_for_less_life_is_the_choice_of_the_player(self):
        """Итог выше, а живучесть ниже на 3% и больше — решать игроку: оба числа; итог сам не выше — слово прежнее."""
        w = word(-33, 72)
        self.assertEqual((w['verdict'], w['shown']['split'], said(w)), ('same', True, 'выживаемость героя \u221233% · урон героя +72%'))
        self.assertEqual((word(-4, 5)['shown']['split'], word(-4, 4)['shown']['split'], word(-4, 4)['verdict']), (True, False, 'same'))
        self.assertEqual((word(-10, 5)['shown']['split'], word(-10, 5)['verdict']), (False, 'worse'))

    def test_what_decided_is_the_larger_half(self):
        self.assertEqual([word(*x)['by'] for x in ((5, 1), (1, 5), (-9, 2), (2, -9), (0, 0))], [LIFE, HIT, LIFE, HIT, None])

    def test_an_empty_place_has_no_threshold(self):
        """Пустое место: любая вещь, что усиливает героя, — лучше; живучесть при этом не падает на порог — и делить нечего."""
        self.assertEqual([word(n, 0, empty=True)['verdict'] for n in (2, 1, 0, -1)], ['better', 'better', 'same', 'worse'])
        self.assertFalse(word(-5, 20, empty=True)['shown']['split'])


class BesideTest(unittest.TestCase):
    """Пункт 3: рядом с итогом решает только то, чего он не видит, — список закрытый."""

    def test_the_closed_list(self):
        """Скорость бега, ячейки оберегов и дух — в обе стороны; прочее — только строки."""
        for sid in ('speed', flaskplaces.CELLS, 'spirit'):
            for d, verdict in ((0.5, 'better'), (-0.5, 'worse')):
                w = word(0, 0, line(sid, d, 'scarce'))
                self.assertEqual((w['verdict'], w['by'], w['shown']['own']), (verdict, sid, True), (sid, d))
        for ln in (line('strength', 0.9, 'scarce'), line('int', 0.9), line('mana', 0.9, 'scarce'), line('stun', 0.9), line('res_fire', 0.9, 'over'),
                   line('es', 0.9, 'scarce', firm=True), line('speed', 0.9, 'scarce', group='tie'), line('kind', 1, 'kind'), line('gem_level', 1, 'scarce')):
            w = word(0, 0, ln)
            self.assertEqual((w['verdict'], w['by']), ('same', None), ln['id'])

    def test_by_order_goes_before_the_total(self):
        """«По порядку»: лучше, а живучесть и итог не ниже на 3% — надеть; упало хоть одно — оба числа; хуже — продать при любом итоге."""
        up, down = line('speed', 0.5, 'scarce'), line('speed', -0.5, 'scarce')
        self.assertEqual((word(-2, 0, up)['verdict'], said(word(-2, 0, up))), ('better', 'лучше надетого'))
        w = word(-6, 0, up)
        self.assertEqual((w['verdict'], w['shown']['split'], said(w)), ('same', True, 'выживаемость героя \u22126%'))
        # живучесть почти та же, а урон упал: амулет с духом 60 → 104 — не «надеть»
        w = word(-2, -14, line('spirit', 0.5, 'scarce'))
        self.assertEqual((w['verdict'], w['shown']['split'], said(w)), ('same', True, 'выживаемость героя \u22122% · урон героя \u221214%'))
        self.assertEqual([word(x, y, up)['verdict'] for x, y in ((-2, 0), (0, -2), (-1, -1), (-2, -1), (5, -8), (5, -7))],
                         ['better', 'better', 'better', 'same', 'same', 'better'])
        self.assertEqual(word(-2, -14, up, empty=True)['verdict'], 'better')
        self.assertEqual((word(9, 0, down)['verdict'], said(word(9, 0, down))), ('worse', 'хуже надетого'))
        # разница меньше заметной по порядку не решает: слово — итога
        self.assertEqual(word(5, 0, line('speed', -0.05, 'scarce'))['verdict'], 'better')

    def test_the_first_of_the_order_decides(self):
        w = word(0, 0, line(flaskplaces.CELLS, -1, 'scarce'), line('speed', 0.9, 'scarce'))
        self.assertEqual((w['verdict'], w['by']), ('worse', flaskplaces.CELLS))

    def test_a_jewel_cannot_run_for_the_boots(self):
        """Лучшая скорость самоцвета — 2%, а не 30% ботинок: одна она слова не решает и идёт в итог мерой самоцвета. Порог автора решает и там."""
        speed, bar = line('speed', 0.5, 'scarce'), 0.02
        self.assertEqual([(w['verdict'], w['shown']['own'], w['shown']['total']) for w in (word(-2, 0, speed, bar=bar, small=s) for s in (False, True))],
                         [('better', True, -2), ('same', False, -1)])
        self.assertEqual(word(0, 0, line('speed', 1.0, 'scarce'), bar=bar, small=True)['verdict'], 'better')
        self.assertEqual(word(0, 0, line('speed', 0.01, 'floor'), bar=bar, small=True)['by'], 'speed')

    def test_a_threshold_of_the_author(self):
        """Порог автора у стата закрытого списка решает стороной; у прочих статов — только строка."""
        self.assertEqual([word(0, 0, line('spirit', d, 'floor'))['verdict'] for d in (0.01, -0.01)], ['better', 'worse'])
        self.assertEqual(word(4, 0, line('res_chaos', -0.01, 'floor'))['verdict'], 'better')

    def test_what_adds_up_weighs_as_a_tenth_of_the_hero(self):
        """«Складывается»: лучший аффикс скорости или духа весит как +10% силы героя (herostats.WORTH) — и в проценте, и в слове. Со скоростью
        причина всё равно с числом: её потерю она назовёт рядом (слово автора 01.01.2027, test_weigh); с духом — без: что решило, скажет он сам."""
        for sid, text in (('speed', 'лучше на 8%'), ('spirit', 'лучше надетого')):
            w = word(-2, 0, line(sid, 1.0))
            self.assertEqual((w['shown']['total'], w['verdict'], w['by'], said(w)), (8, 'better', sid, text))
        self.assertEqual(said(word(-2, 0, line('speed', 0.5), line('spirit', 0.5))), 'лучше надетого')
        self.assertEqual(word(-2, 0, line('speed', 0.2))['verdict'], 'same')

    def test_a_base_the_plan_names(self):
        """Предмет или база, что план зовёт по имени, — раньше итога; уникальный предмет плана держит место до итога на 5% лучше."""
        self.assertEqual([word(9, 0, line('base', d, 'base'))['verdict'] for d in (1, -1)], ['better', 'worse'])
        wish = line('base', -1, 'base', wish=True)
        self.assertEqual([word(n, 0, wish)['verdict'] for n in (4, 6)], ['worse', 'better'])


class BlindTest(unittest.TestCase):
    """Пункт 5: урон, которого программа не посчитала, решает строками списка — как скорость бега; старые правила не возвращаются."""

    def test_the_lines_of_damage_speak(self):
        up = line('gem_level', 0.5, 'scarce')
        self.assertEqual([word(0, 0, up, blind=b)['verdict'] for b in (False, True)], ['same', 'better'])
        self.assertTrue(word(-5, 0, up, blind=True)['shown']['split'])
        self.assertEqual(word(2, 0, line('spell_damage', 0.5), blind=True)['shown']['total'], 6)

    def test_the_old_rules_stay_silent(self):
        # и порог на здоровье, которое отменит узел дерева: защита — внутри живучести, сама она слова не решает
        for ln in (line('kind', 1, 'kind'), line('mana', 0.9, group='tie'), line('int', 0.9, 'scarce'), line('life', 0.9, 'floor')):
            self.assertEqual(word(0, 0, ln, blind=True)['verdict'], 'same', ln['id'])
        # характеристика, которой герою не хватает, — не излишек: решает
        self.assertEqual(word(0, 0, line('int', 0.9, 'scarce', limit=100), blind=True)['verdict'], 'better')

    def test_a_place_without_defence_has_a_measure(self):
        """У жезла и скипетра аффиксов защиты нет: заметная разница свойства — уже порог слова."""
        w = word(0, 0, line('spell_damage', herostats.TIE), bar=0, blind=True)
        self.assertEqual((w['shown']['total'], w['verdict']), (herostats.NOTED, 'better'))


class HeldTest(unittest.TestCase):
    """Герой с предметом сильнее, а слово не «НАДЕТЬ»: за числом причина называет, что помешало (craftdesk.differs_by, yet)."""

    @staticmethod
    def res(verdict='same', by=None, lines=(), **whole):
        whole = dict({'total': 2, 'life': 2, 'dealt': 0, 'whole': 2, 'split': False, 'own': False, 'blind': False, 'pure': True}, **whole)
        return {'verdict': verdict, 'whole': whole, 'lines': list(lines), 'by': by}

    def text(self, res, **kw):
        return str(i18n.render(craftdesk.differs_by(res, **kw), 'ru'))

    def test_every_step_of_the_rule_names_its_own(self):
        """По ступеням herostats.hero_word: предмет плана, стат «по порядку», упавшая выживаемость, зачарование надетого, размен за +1%."""
        speed = {'id': 'speed', 'short': 'Скорость', 'cls': 'scarce', 'd': -1.0, 'hero': 21, 'heroNew': 0, 'unit': '%'}
        base = {'id': 'base', 'short': 'База', 'cls': 'base', 'd': -1, 'now': 'Затонувшее судно', 'new': 'Матерчатый пояс'}
        amulet = {'cls_id': 'Amulet', 'mods': [{'kind': 'enchant', 'lines': ['Активирует Катаклизм']}]}
        for res, kw, want in (
                (self.res('worse', base, [base], total=3, own=True), {}, 'лучше на 3%, но по плану: Затонувшее судно'),
                (self.res('worse', speed, [speed], own=True), {}, 'почти так же: +2%, но скорость 21 → 0%'),
                (self.res(total=4, life=-5, dealt=9, split=True), {}, 'лучше на 4%, но выживаемость \u22125%'),
                (self.res(), {'worn': amulet}, 'почти так же: +2%, но уйдёт зачарование надетого')):
            self.assertEqual(self.text(res, **kw), want)

    def test_the_word_of_every_case(self):
        """«ПОЗЖЕ» (keep) — предмет чего-то ждёт, и причина с этого начинается; прибавку меньше 3% не ждут — «НЕ НУЖНО» (sell)."""
        tr, rite = craftdesk.tr, craftdesk.tr('перестанет работать «%s»') % 'Подношение боли'
        wit = tr('{0} интеллекта').format(12)
        need = lambda lacks=(), stops=(), level=None: {'level': level, 'lacks': list(lacks), 'stops': list(stops)}      # noqa: E731
        fine, trade = self.res('better', total=6), self.res(total=13, life=-8, dealt=22, split=True)
        for res, kw, want in (
                (fine, {}, ('wear', 'лучше на 6%')),
                (fine, {'empty': True}, ('wear', 'слот пуст')),
                (fine, {'lacking': need(level=84)}, ('keep', 'с 84 уровня героя: лучше на 6%')),
                (self.res('better', total=1), {'lacking': need(level=84)}, ('keep', 'с 84 уровня героя: лучше на 1%')),
                (fine, {'lacking': need([wit])}, ('keep', 'ждёт 12 интеллекта на другой вещи: лучше на 6%')),
                (fine, {'lacking': need([wit], [rite])}, ('keep', 'ждёт 12 интеллекта на другой вещи: лучше на 6%, но перестанет работать «Подношение боли»')),
                (fine, {'lacking': need([wit], level=84)}, ('keep', 'с 84 уровня героя, ждёт 12 интеллекта на другой вещи: лучше на 6%')),
                (fine, {'lacking': need([wit]), 'empty': True}, ('keep', 'ждёт 12 интеллекта на другой вещи: слот пуст')),
                (fine, {'lacking': need()}, ('keep', 'надеть пока нельзя: лучше на 6%')),
                (self.res('better', total=2), {'lacking': need([wit], [rite])}, ('sell', 'почти так же: +2%, но перестанет работать «Подношение боли»')),
                (self.res('better', total=2), {'lacking': need([wit])}, ('sell', 'почти так же: +2%, но не хватает 12 интеллекта')),
                (trade, {}, ('keep', 'ждёт выживаемость на другой вещи: урон +22%, выживаемость \u22128%')),
                (trade, {'lacking': need([wit])}, ('keep', 'ждёт выживаемость и 12 интеллекта на другой вещи: урон +22%, выживаемость \u22128%')),
                # о том, что перестанет работать, окно говорит своей янтарной строкой (told): причина кончается числом
                (fine, {'lacking': need([wit], [rite]), 'told': True}, ('keep', 'ждёт 12 интеллекта на другой вещи: лучше на 6%')),
                (fine, {'lacking': need([wit], [rite]), 'told': True, 'form': 'с сущностью — {0}'}, ('keep', 'ждёт 12 интеллекта на другой вещи: с сущностью — лучше на 6%')),
                (trade, {'lacking': need([wit], [rite]), 'told': True}, ('keep', 'ждёт выживаемость и 12 интеллекта на другой вещи: урон +22%, выживаемость \u22128%')),
                (self.res('better', total=2), {'lacking': need([wit], [rite]), 'told': True}, ('sell', 'почти так же: +2%')),
                (self.res('better', total=2), {'lacking': need([wit]), 'told': True}, ('sell', 'почти так же: +2%, но не хватает 12 интеллекта')),
                (self.res(total=1, life=-4, dealt=5, split=True), {}, ('sell', 'почти так же: +1%, но выживаемость \u22124%'))):
            kind, why = craftdesk.word_of(res, **kw)
            self.assertEqual((kind, str(i18n.render(why, 'ru'))), want)

    def test_what_the_wear_check_says_comes_last(self):
        stops = [craftdesk.tr('надеть пока нельзя')]
        self.assertEqual(self.text(self.res('better', total=7), stops=stops), 'лучше на 7%, но надеть пока нельзя')
        self.assertEqual(self.text(self.res(total=4, life=-5, dealt=9, split=True), stops=stops), 'лучше на 4%, но выживаемость \u22125%, надеть пока нельзя')
        # лучше по списку, а итога героя нет — без числа
        self.assertEqual(self.text({'verdict': 'better', 'lines': []}, stops=stops), 'лучше надетого, но надеть пока нельзя')

    def test_no_reason_no_but(self):
        """Нечего назвать или герой не сильнее — прежние слова."""
        self.assertEqual([self.text(x) for x in (self.res(total=1, life=1), self.res(total=-2, life=-2), self.res('better'), self.res('worse', total=-4, life=-4))],
                         ['почти так же: +1%', 'почти так же: \u22122%', 'лучше на 2%', 'хуже на 4%'])
        halves = self.res(total=-6, life=-33, dealt=40, split=True, own=True)
        self.assertEqual(self.text(halves), 'выживаемость героя \u221233% · урон героя +40%')


class WorseTest(unittest.TestCase):
    def test_worse_by_speed_says_how_much(self):
        """Сапоги автора 30.12.2026: «хуже» решила скорость передвижения (own), но и сам итог героя ниже — окно говорит, на сколько. Итог не
        изменился — слово без числа."""
        whole = {'life': -16, 'dealt': 0, 'whole': -20, 'split': False, 'own': True, 'blind': False, 'pure': True}
        text = lambda total: str(i18n.render(craftdesk.differs_by({'verdict': 'worse', 'whole': dict(whole, total=total)}), 'ru'))     # noqa: E731
        self.assertEqual([text(n) for n in (-16, 0)], ['хуже на 16%', 'хуже надетого'])


class TryTest(unittest.TestCase):
    """Пункт 4: «ПОПРОБОВАТЬ» — шанс от 20% и в полтора раза выше, чем у пустой белой базы места."""

    def desk(self, white=0.0, dear=None, sure='same'):
        """Заглушка Desk: white — шанс белой базы, dear — редкий шаг предмета, sure — каков верный шаг предмета против верного шага белой."""
        core = types.SimpleNamespace(sure=lambda *a: (None, []), versus=lambda *a, **k: sure)
        d = types.SimpleNamespace(core=core, least=craftdesk.Desk.least, dear=lambda *a: dear, est_item=lambda it: False, cat={}, forge_words=lambda base: None)
        d.white_word, d.white_name = lambda slot, key, sure=False: (d, {'rarity': 'normal'}, white), lambda it, slot=None: 'Кожаный пояс'
        d.white_told, d.easier = lambda slot, key: ({'rarity': 'normal'}, white), lambda h, slot, key: craftdesk.Desk.easier(d, h, slot, key)
        return d

    def fair(self, h, rarity='magic', **kw):
        h = dict({'dear': None, 'why': 'может стать лучше', 'got': {'after': {}}}, **h)
        got = craftdesk.Desk.fair(self.desk(**kw), 'belt', 'belt', {'rarity': rarity}, h)
        return got['kind'], got.get('p'), str(i18n.render(got['why'], 'ru')) if got['why'] is not None else None

    def test_the_chance_from_twenty_percent(self):
        self.assertEqual(self.fair({'kind': 'try', 'p': 0.20}), ('try', 0.20, 'может стать лучше'))
        self.assertEqual(self.fair({'kind': 'try', 'p': 0.18}), ('sell', None, 'шанс синими сферами 18%'))

    def test_a_white_base_is_the_easier_way(self):
        """Белая база с шансом 30%: синей нужно 45%; у самой белой — только порог."""
        self.assertEqual(self.fair({'kind': 'try', 'p': 0.40}, white=0.30), ('sell', None, 'проще взять белую базу: Кожаный пояс, 30%'))
        self.assertEqual(self.fair({'kind': 'try', 'p': 0.45}, white=0.30)[0], 'try')
        self.assertEqual(self.fair({'kind': 'try', 'p': 0.30}, rarity='normal', white=0.30)[0], 'try')

    def test_the_white_base_is_asked_only_beside_a_worthy_chance(self):
        """Счёт белой базы стоит до секунд: вещи, что порога не прошла, он не нужен, а верному шагу — только «наверняка ли»."""
        asked, d = [], self.desk(white=0.3)
        d.white_word = lambda slot, key, sure=False: asked.append(sure) or (d, {'rarity': 'normal'}, 0.3)
        h = {'dear': None, 'why': '', 'got': {'after': {}}}
        for kind, p, want in (('try', 0.18, []), ('sell', None, []), ('keep', None, [True]), ('try', 0.45, [False])):
            asked.clear()
            craftdesk.Desk.fair(d, 'belt', 'belt', {'rarity': 'magic'}, dict(h, kind=kind, p=p))
            self.assertEqual(asked, want, (kind, p))

    def test_the_rare_step_when_the_orbs_are_not_enough(self):
        dear = {'p': 0.5, 'step': {'act': 'bone'}, 'why': 'костью может стать лучше'}
        self.assertEqual(self.fair({'kind': 'try', 'p': 0.1}, dear=dear), ('try', 0.5, 'костью может стать лучше'))
        self.assertEqual(self.fair({'kind': 'try', 'p': 0.1}, dear=dear, white=0.4), ('sell', None, 'шанс синими сферами 10%'))

    def test_a_reveal_costs_nothing(self):
        """Раскрытие бесплатно: с белой базой его не сравнивают — порог только общий."""
        free = {'p': 0.25, 'step': {'act': 'bone', 'reveal': True}, 'why': 'после раскрытия может стать лучше'}
        self.assertEqual(self.fair({'kind': 'try', 'p': 0.25, 'dear': free, 'why': free['why']}, white=0.4)[0], 'try')

    def test_a_sure_step_beside_a_sure_white_base(self):
        """Верный шаг остаётся «УЛУЧШИТЬ», пока белая база верного шага не даёт или даёт не сильнее."""
        keep = {'kind': 'keep', 'p': None}
        self.assertEqual([self.fair(keep, white=w, sure=s)[0] for w, s in ((0.9, 'worse'), (1.0, 'same'), (1.0, 'worse'))], ['keep', 'keep', 'sell'])
        self.assertEqual(self.fair(keep, white=1.0, sure='worse')[2], 'проще взять белую базу: Кожаный пояс, наверняка')

    def test_the_step_of_one_and_a_half_is_of_the_chances_on_screen(self):
        """20% и 1,5 раза — о числах, что видит игрок: 48% белой базы — это 72% синей, а не 71,6%."""
        self.assertAlmostEqual(craftdesk.Desk.least(0.4785), 0.715, places=3)
        self.assertEqual(craftdesk.Desk.least(None), craftdesk.DEAR_FLOOR)
        self.assertEqual(craftdesk.Desk.least(0.05), craftdesk.DEAR_FLOOR)


class PageWordsTest(unittest.TestCase):
    """Слова ответа — одной системой: вид ответа программы -> слово и цвет, в одной таблице страницы (answerWord) и строчными (craftdesk.WORDS)."""
    # сейчас, после крафта, позже, нет, программа не знает — слова, принятые автором 30.12.2026
    WORDS = {'НАДЕТЬ': ('a-wear', {'wear'}), 'ВСТАВИТЬ': ('a-wear', {'insert'}), 'ВЛОЖИТЬ': ('a-wear', {'put'}), 'УЛУЧШИТЬ': ('a-up', {'improve'}),
             'ПОПРОБОВАТЬ': ('a-try', {'try'}), 'ПОЗЖЕ': ('a-later', {'keep', 'later', 'wait', 'hold'}),
             'НЕ НУЖНО': ('a-sell', {'sell', 'nowear', 'needless'}), 'ГОТОВО': ('a-done', {'done', 'noinvest', 'unchangeable', 'worn', 'inserted'}),
             'НА ЗАМЕНУ': ('a-sell', {'replace'}), 'НЕ СЧИТАЮ': ('a-sell', {'uncounted'})}

    def setUp(self):
        with open(os.path.join(HERE, 'static', 'index.html'), encoding='utf-8') as f:
            self.page = f.read()

    def table(self):
        i = self.page.index('const answerWord = kind =>')
        return re.findall(r"\['(\w+)', T\('([^']+)'\), '([\w-]+)'\]", self.page[i:self.page.index('[kind];', i)])

    def test_every_kind_has_its_word_and_colour(self):
        got = {}
        for kind, word, cls in self.table():
            got.setdefault(word, (cls, set()))[1].add(kind)
            self.assertEqual(got[word][0], cls, word)
        self.assertEqual(got, self.WORDS)

    def test_every_colour_is_drawn(self):
        for cls in {cls for cls, _kinds in self.WORDS.values()}:
            for rule in ('#cmp.cx.%s{' % cls, '.dt.cp-%s,' % cls):
                self.assertIn(rule, self.page)

    def test_every_language_and_the_same_words_in_lower_case(self):
        low = {'УЛУЧШИТЬ': 'next', 'ПОПРОБОВАТЬ': 'try', 'ПОЗЖЕ': 'keep', 'НЕ НУЖНО': 'sell', 'ГОТОВО': 'done', 'НА ЗАМЕНУ': 'replace'}
        for lang in [x['code'] for x in i18n.languages()]:
            texts = {w: str(i18n.render(craftdesk.tr(w), lang)) for w in self.WORDS}
            texts.pop('ВСТАВИТЬ')        # самоцвет в гнездо: в языке это бывает то же слово, что «надеть»
            self.assertEqual(len(set(texts.values())), len(texts), lang)
            for word, kind in low.items():
                if kind not in ('next', 'try'):          # у этих слов на кнопках и строках есть и другой вид
                    same = str(i18n.render(craftdesk.WORDS[kind], lang))
                    self.assertEqual(texts[word].casefold().replace('\u0307', ''), same.casefold().replace('\u0307', ''), (lang, word))     # турецкая İ


if __name__ == '__main__':
    unittest.main()
