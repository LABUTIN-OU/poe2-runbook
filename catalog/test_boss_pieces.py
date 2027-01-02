# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Раздел «Боссы»: удар из нескольких кусков.

Удар часто собран из нескольких умений: большой кусок холодом, поменьше — наполовину физический; попадание и горящая земля
после него. Число удара — кусок с наибольшим уроном, но герою с сопротивлениями больнее бывает другой. До 25.12.2026 его не
было видно ни на сайте, ни в программе. Проверяется: какие куски расчёт хранит рядом с числом, что урон в секунду стихией
не становится, что файл программы несёт те же куски и когда на карточке сайта две строки.
Правила — work/site/tools/bosses/RULES.md, «Куски, которых за числом не видно». Счёт для героя — planner/test_bossdanger.py.

Запуск: python -X utf8 -m unittest catalog.test_boss_pieces"""
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_boss_helpers as base  # noqa: E402  (игра для проверки: Game, attack, attacks)

ROOT, SRC, VERSION, calc, there = base.ROOT, base.SRC, base.VERSION, base.calc, base.there
TO_COLD = 'active_skill_base_physical_damage_%_to_convert_to_cold'
BURN = 'base_fire_damage_to_deal_per_minute'


def load_tools():
    """pages.py и check.py раздела. Такие имена есть и у других разделов сайта: на время загрузки они убираются, потом — как было."""
    path, held = list(sys.path), {n: sys.modules.pop(n, None) for n in ('pages', 'check')}
    sys.path.insert(0, str(base.TOOLS))
    try:
        import check
        import pages
        return pages, check
    finally:
        sys.path[:] = path
        for n, was in held.items():
            sys.modules.pop(n, None)
            if was is not None:
                sys.modules[n] = was


pages, check = load_tools() if (base.TOOLS / 'pages.py').is_file() else (None, None)


def skill(sid, percent=100, grows=None, **stats):
    """Умение-атака: percent — сколько от урона монстра (grows — {уровень: percent}, с уровнями растёт), stats — статы набора."""
    x = base.attack(sid, percent=percent)
    x['sets'][0]['constant'] = stats
    if grows:
        x['sets'][0]['levels'] = [dict(x['sets'][0]['levels'][0], actorLevel=lv, baseMultiplier=(p - 100) * 100)
                                  for lv, p in sorted(grows.items())]
    return x


def burning(x, a_minute):
    """Тому же умению — урон огнём в минуту в том же наборе статов (удар и горящая земля после него)."""
    x['sets'][0].update(baseEff=1, incEff=0, dmgIncEff=0)
    for lv in x['sets'][0]['levels']:
        lv['float'] = {BURN: a_minute}
    return x


def hit(*skills, **game):
    """Удар босса из умений skills с одним стеблем — единственная карточка."""
    got, _count = base.attacks(list(skills), {}, {}, **game)
    (a,) = got.values()
    return a


def pieces(a, level):
    """{(умение, чем бьёт): урон по типам} кусков рядом с числом удара."""
    return {(p['from'], p['how']): p['types'] for p in a['levels'][level].get('more', ())}


@there
class RuleTest(unittest.TestCase):
    """Какой кусок лишний: другой не слабее его ни в одном типе урона и бьёт так же."""

    COLD = {'how': 'hit', 'types': {'cold': [80, 100]}}

    def test_who_covers_whom(self):
        """Не слабее — в каждом типе и на обоих концах разброса; «в секунду» и «за удар» друг друга не заменяют."""
        p = lambda how='hit', **types: {'how': how, 'types': types}
        self.assertTrue(calc.covers(self.COLD, p(cold=[80, 100])))
        self.assertTrue(calc.covers(p(cold=[80, 100], fire=[1, 1]), p(cold=[70, 90])))
        self.assertFalse(calc.covers(self.COLD, p(cold=[10, 10], fire=[1, 1])))       # такого типа у него нет
        self.assertFalse(calc.covers(self.COLD, p(cold=[81, 100])))                   # слабейшее — меньше
        self.assertFalse(calc.covers(self.COLD, p(cold=[10, 101])))                   # сильнейшее — меньше
        self.assertFalse(calc.covers(self.COLD, p('dot', cold=[10, 10])))

    def test_what_is_kept(self):
        """Остаются те, кого не перекрывает ни число удара, ни другой оставшийся, — в каком бы порядке куски ни шли."""
        mixed, less, burn = ({'how': 'hit', 'types': {'cold': [40, 50], 'physical': [40, 50]}},
                             {'how': 'hit', 'types': {'physical': [30, 40]}}, {'how': 'dot', 'types': {'fire': [5, 5]}})
        parts = [('main', self.COLD), ('less', less), ('mixed', mixed), ('burn', burn), ('weak', {'how': 'hit', 'types': {'cold': [1, 2]}})]
        self.assertEqual(sorted(calc.hidden(self.COLD, parts)), ['burn', 'mixed'])
        self.assertEqual(sorted(calc.hidden(self.COLD, parts[::-1])), ['burn', 'mixed'])
        self.assertEqual(calc.hidden(self.COLD, parts[:1]), [])


@there
class HitTest(unittest.TestCase):
    """Какие куски стоят рядом с числом удара. Босс: урон 200 % при разбросе 20 % — на уровне 10 это 1600–2400."""

    def test_the_big_one_hides_another_type(self):
        """Большой кусок холодом, меньший физический: число удара прежнее, рядом — физический, и названо, чьё число чьё."""
        big, small = skill('GAGolemSlam', 100, **{TO_COLD: 100}), skill('GAGolemSlamStone', 60)
        a = hit(big, small)
        self.assertEqual(a['levels']['10']['types'], {'cold': [1600, 2400]})
        self.assertEqual(a['levels']['10']['from'], 'GAGolemSlam')
        self.assertEqual(pieces(a, '10'), {('GAGolemSlamStone', 'hit'): {'physical': [960, 1440]}})
        # число и всё остальное — те же, что без второго куска в счёте; кусок того же типа и слабее не хранится
        alone = hit(big, skill('GAGolemSlamStone', 60, **{TO_COLD: 100}))
        self.assertTrue(all('more' not in e and 'from' not in e for e in alone['levels'].values()))
        strip = lambda x: dict(x, levels={lv: {k: v for k, v in e.items() if k not in ('from', 'more')} for lv, e in x['levels'].items()})
        self.assertEqual(strip(a), alone)

    def test_the_blow_and_the_ground_after_it(self):
        """Одно умение бьёт и поджигает землю: в числе — большее, второе — рядом, под тем же умением, но «в секунду»."""
        a = hit(burning(skill('GAGolemSlam', 100), 230))
        self.assertEqual((a['levels']['10']['how'], a['levels']['10']['types']), ('hit', {'physical': [1600, 2400]}))
        got = pieces(a, '10')
        self.assertEqual(list(got), [('GAGolemSlam', 'dot')])
        self.assertEqual(list(got[('GAGolemSlam', 'dot')]), ['fire'])
        # земля больнее удара — наоборот; от неё спасает только уход, а три защиты удара — отдельно (blow)
        b = hit(burning(skill('GAGolemSlam', 100), 6e4))
        self.assertEqual((b['levels']['10']['how'], list(pieces(b, '10'))), ('dot', [('GAGolemSlam', 'hit')]))
        self.assertEqual((b['avoid'], b['def'], b['blow']), ('ground', None, a['def']))
        self.assertEqual(len(a['def']), 3)
        self.assertNotIn('blow', a)

    def test_the_ground_is_not_converted(self):
        """Перевод урона, «урон как дополнительный» и «больнее в центре» — только у попаданий: горящая земля остаётся огнём и
        без «у края», а удар того же умения — холодом и с центром."""
        centre = 'voll_slam_damage_+%_final_at_centre'
        plain = pieces(hit(burning(skill('GAGolemSlam', 100), 230)), '10')[('GAGolemSlam', 'dot')]
        turned = {TO_COLD: 100, 'active_skill_base_fire_damage_%_to_convert_to_chaos': 100, centre: 50}
        e = hit(burning(skill('GAGolemSlam', 100, **turned), 230))['levels']['10']
        self.assertEqual((e['types'], e['edge']), ({'cold': [2400, 3600]}, {'cold': [1600, 2400]}))
        self.assertEqual([(p['how'], p['types'], 'edge' in p) for p in e['more']], [('dot', plain, False)])

    def test_the_same_pieces_on_every_level(self):
        """На одном уровне больше один кусок, на другом — другой: оба записаны на каждом уровне, и на каждом названо, чьё
        число — удара. Иначе у бегунка уровня строка карточки меняла бы хозяина."""
        a = hit(skill('GAGolemSlam', grows={1: 100, 15: 100}, **{TO_COLD: 100}), skill('GAGolemSlamStone', grows={1: 90, 15: 150}))
        lo, hi = a['levels']['10'], a['levels']['20']
        self.assertEqual((lo['from'], list(pieces(a, '10'))), ('GAGolemSlam', [('GAGolemSlamStone', 'hit')]))
        self.assertEqual((hi['from'], list(pieces(a, '20'))), ('GAGolemSlamStone', [('GAGolemSlam', 'hit')]))
        # нужен хоть на одном уровне — записан и там, где его перекрывает другой
        a = hit(skill('GAGolemSlam', 100, **{TO_COLD: 100}), skill('GAGolemSlamStone', grows={1: 60, 15: 60}),
                skill('GAGolemSlamRock', grows={1: 50, 15: 70}))
        self.assertEqual([sorted(who for who, _how in pieces(a, lv)) for lv in ('10', '20')], [['GAGolemSlamRock', 'GAGolemSlamStone']] * 2)


@there
class SavedTest(unittest.TestCase):
    """Сохранённый расчёт сайта и файл ударов программы — таблицы игры не нужны."""

    @classmethod
    def setUpClass(cls):
        cls.saved = base.read(SRC / ('calc-%s.json' % VERSION))['bosses']
        cls.hits = [(slug, a) for slug, b in cls.saved.items() for a in b['attacks']]

    def test_a_kept_piece_is_needed(self):
        """Рядом с числом на каждом уровне удара один и тот же набор кусков; каждый из них хоть на одном уровне не перекрыт
        никем; число удара — наибольшее из попаданий. Куски есть — названо, чьё число; нет — ничего лишнего."""
        seen = 0
        for slug, a in self.hits:
            at = {lv: ([(e.get('from'), e['how'])] + [(p['from'], p['how']) for p in e.get('more', ())], [e] + e.get('more', []))
                  for lv, e in a['levels'].items()}
            if not any(len(who) > 1 for who, _es in at.values()):
                self.assertFalse(any('from' in e or 'more' in e for e in a['levels'].values()), (slug, a['key']))
                continue
            seen += 1
            free, first = set(), set()
            for lv, (who, es) in at.items():
                self.assertEqual(len(set(who)), len(who), (slug, a['key'], lv))
                self.assertEqual(set(who), set(at[max(at, key=int)][0]), (slug, a['key'], lv))
                # меньше урона в секунду число удара быть может: чары считаются по удару; до десятых — в записи числа округлены
                mine = [e for e in es if e['how'] != 'dot' or es[0]['how'] == 'dot']
                self.assertGreaterEqual(calc.total(es[0]['types']) + 0.1, max(calc.total(e['types']) for e in mine), (slug, a['key'], lv))
                first.add(who[0])
                free |= {w for w, e in zip(who, es) if not any(calc.covers(o, e) for o in es if o is not e)}
            self.assertEqual(set(at[max(at, key=int)][0]) - free - first, set(), (slug, a['key']))
        self.assertGreater(seen, 100)

    def test_the_blow_beside_the_ground(self):
        """Три защиты попадания записаны отдельно (blow) ровно там, где число удара — урон в секунду, а рядом есть попадание."""
        for slug, a in self.hits:
            e = a['levels'][max(a['levels'], key=int)]
            want = a['avoid'] == 'ground' and any(p['how'] != 'dot' for p in e.get('more', ()))
            self.assertEqual('blow' in a, want, (slug, a['key']))

    def test_the_program_has_the_same_pieces(self):
        """Файл ударов программы: четвёртым — те же куски, что у расчёта, верх и низ разброса; кусков нет — нет и места."""
        data = ROOT / 'catalog' / 'data'
        body = base.read(data / (data / 'current.txt').read_text(encoding='utf-8').strip() / 'bosses.json.gz')
        if body['game'] != VERSION:
            self.skipTest('файл ударов программы — другой версии игры')
        number = lambda e: [e['how']] + [{t: v[i] for t, v in e['types'].items()} for i in (1, 0)]
        seen = 0
        for slug, b in self.saved.items():
            mine = {a['key']: a['lv'] for a in body['bosses'][slug]['attacks']}
            for a in b['attacks']:
                for lv, e in a['levels'].items() if a['key'] in mine else ():
                    want = number(e) + ([[number(p) for p in e['more']]] if 'more' in e else [])
                    got = mine[a['key']][lv]
                    if got[0] == 'often':       # луч чаще трёх раз в секунду — за секунду (build_bosses.py, OFTEN)
                        got = ['beam'] + [{t: round(v * a['rate'], 1) for t, v in x.items()} for x in got[1:3]] + got[3:]
                    self.assertEqual(got, want, (slug, a['key'], lv))
                    seen += 'more' in e
        self.assertGreater(seen, 1000)

    @unittest.skipUnless(VERSION == '1.0.1.2.2', 'числа — для 1.0.1.2.2')
    def test_known_hits(self):
        """Удары, с которых это началось: «Зеркальный луч» Ворона-Плута, «Лунный луч» Жеонора, «Огненный рывок» Рейнора."""
        def got(slug, key, level):
            e = {a['key']: a for a in self.saved[slug]['attacks']}[key]['levels'][level]
            return [(p['how'], {t: round(v[1]) for t, v in p['types'].items()}) for p in [e] + e['more']]
        self.assertEqual(got('raven-trickster', 'mirror-beam-damage', '79'),
                         [('beam', x) for x in ({'lightning': 4548}, {'cold': 4042}, {'fire': 4042}, {'chaos': 1341}, {'physical': 1064})])
        self.assertEqual(got('count-geonor-map', 'moonbeam', '80'), [('hit', {'cold': 5605}), ('hit', {'cold': 2802, 'physical': 701})])
        # топот двойников в рывке (правило 9: от MinionDamage) на 80-м сильнее удара самого Рейнора, на 65-м — слабее: на странице оба
        for level, hits in (('80', [('dot', {'fire': 2230}), ('hit', {'physical': 1143}), ('hit', {'physical': 1001})]),
                            ('65', [('hit', {'physical': 637}), ('dot', {'fire': 418}), ('hit', {'physical': 533})])):
            self.assertEqual(got('raynor', 'harbor-charge', level), hits)


@there
class CardTest(unittest.TestCase):
    """Строки чисел карточки сайта: сколько их, чьи они и какое число у строки на каждом уровне."""

    @classmethod
    def setUpClass(cls):
        cls.sec = pages.Section.__new__(pages.Section)
        cls.sec.crit = 1.3
        cls.maps = {'section': 'maps', 'levels': {'kind': 'fixed', 'list': [80]}}             # герой — с 75% сопротивления
        cls.act = dict(cls.maps, section='act6')                                              # герой — без сопротивлений

    @staticmethod
    def level(first, *more, how='hit'):
        """Число уровня: первый кусок — урон по типам, остальные — (чем бьёт, урон по типам)."""
        full = lambda types: {t: [v, v] for t, v in types.items()}
        e = {'types': full(first), 'how': how, 'from': 'A'}
        if more:
            e['more'] = [{'types': full(types), 'how': kind, 'from': 'BCD'[i]} for i, (kind, types) in enumerate(more)]
        return e

    def read(self, *levels, boss=None, **a):
        """[(чьи куски строки, её числа по уровням)]; '' — число самого уровня. Уровни — от лёгкого к худшему."""
        lv = {str(80 + i): e for i, e in enumerate(levels)}
        a, boss = dict({'levels': lv}, **a), boss or self.maps
        return [(''.join(who[0] if who else '' for who, _own in line),
                 [round(self.sec.strongest(a, e, line, self.sec.res(boss, 80), 'ru')['top']) for e in levels])
                for line in self.sec.lines(a, boss, list(lv), 'ru')]

    def test_when_there_are_two_lines(self):
        """Другой тип урона и больнее показанного больше чем на десятую — вторая строка; иначе одна."""
        cold = {'cold': 1000}                                                                 # при 75% — 250
        self.assertEqual(self.read(self.level(cold)), [('', [250])])
        self.assertEqual(self.read(self.level(cold, ('hit', {'physical': 300}))), [('A', [250]), ('B', [300])])
        self.assertEqual(self.read(self.level(cold, ('hit', {'physical': 270}))), [('A', [250])])      # меньше чем на десятую
        self.assertEqual(self.read(self.level({'physical': 1000}, ('hit', {'cold': 900}))), [('A', [1000])])
        self.assertEqual(self.read(self.level(cold, ('hit', {'physical': 300})), hits=2), [('A', [500])])      # серия — вся

    def test_the_hero_of_an_act_page(self):
        """Страница акта: числа — герою без сопротивлений, а вторая строка — и для того, у кого их 75%."""
        self.assertEqual(self.read(self.level({'cold': 1000}, ('hit', {'physical': 300})), boss=self.act), [('A', [1000]), ('B', [300])])
        # земля огнём герою с 75% легче самого удара, а герою страницы — тяжелее
        burn = self.level({'physical': 1000}, ('dot', {'fire': 700}))
        self.assertEqual(self.read(burn, boss=self.act), [('A', [1000]), ('B', [700])])
        self.assertEqual(self.read(burn), [('A', [1000])])

    def test_the_ground_and_the_beam(self):
        """Земля считается за три секунды, луч — за шесть попаданий, как у порядка карточек. Само попадание рядом с уроном в
        секунду видно и тогда, когда три секунды на земле тяжелее: на карточке стоит урон за одну."""
        blow = {'physical': 1000}
        self.assertEqual(self.read(self.level(blow, ('dot', {'physical': 400}))), [('A', [1000]), ('B', [400])])
        self.assertEqual(self.read(self.level(blow, ('dot', {'physical': 360}))), [('A', [1000])])
        self.assertEqual(self.read(self.level(blow, ('beam', {'physical': 200}))), [('A', [1000]), ('B', [200])])
        self.assertEqual(self.read(self.level({'fire': 2000}, ('hit', {'physical': 1000}), how='dot')), [('A', [500]), ('B', [1000])])
        self.assertEqual(self.read(self.level({'fire': 2000}, ('hit', {'physical': 500}), how='dot')), [('A', [500])])

    def test_pieces_that_read_the_same(self):
        """Те же значки и бьёт так же — строка одна, и число её на каждом уровне — самого больного куска."""
        twin = ('hit', {'physical': 200, 'cold': 100})                                        # при 75% — 225
        early, late = {'physical': 100, 'cold': 400}, {'physical': 200, 'cold': 100}
        self.assertEqual(self.read(self.level(early, ('hit', {'cold': 300, 'physical': 150})), self.level({'cold': 900, 'physical': 100}, ('hit', {'cold': 600, 'physical': 200}))),
                         [('AB', [225, 350])])
        # значки сверяются на худшем уровне: на нём карточка открывается
        self.assertEqual(self.read(self.level(early, twin), self.level(late, twin)), [('AB', [225, 225])])

    def test_the_level_whose_number_is_another_piece(self):
        """На лёгком уровне наибольший — кусок с другими значками: строка одна — на этом уровне его число, как и было; больнее
        кусок карточки — число этого куска."""
        main, other = {'chaos': 2400, 'physical': 800}, ('hit', {'chaos': 2200})              # при 75% — 1400 и 550
        easy = lambda own, piece: dict(self.level(own), **{'from': 'B', 'more': [dict(self.level(piece), **{'from': 'A'})]})
        self.assertEqual(self.read(easy({'chaos': 1400}, {'chaos': 780, 'physical': 520}), self.level(main, other)), [('A', [715, 1400])])
        self.assertEqual(self.read(easy({'chaos': 1400}, {'chaos': 640, 'physical': 160}), self.level(main, other)), [('A', [350, 1400])])

    def test_the_line_that_hides_least(self):
        """Кусков другого вида несколько — на карточке тот, рядом с которым прочие ни на одном уровне не больнее; поровну —
        самый больной на худшем."""
        cold = {'cold': 1000}
        got = self.read(self.level(cold, ('hit', {'physical': 300}), ('hit', {'physical': 400, 'cold': 100})))
        self.assertEqual(got, [('A', [250]), ('C', [425])])
        easy = self.level(cold, ('hit', {'physical': 500}), ('hit', {'physical': 300, 'cold': 100}))
        self.assertEqual(self.read(easy, self.level(cold, ('hit', {'physical': 420}), ('hit', {'physical': 400, 'cold': 100}))),
                         [('A', [250, 250]), ('B', [500, 420])])

    def test_a_line_keeps_its_piece(self):
        """Число строки на каждом уровне — своего куска, хотя на одном уровне он показан первым, а на другом записан рядом."""
        e = self.level({'cold': 1000}, ('hit', {'physical': 300}))
        turned = dict(e['more'][0], more=[{k: e[k] for k in ('types', 'how', 'from')}])
        for who, types in ((('A', 'hit'), {'cold': [1000, 1000]}), (('B', 'hit'), {'physical': [300, 300]})):
            self.assertEqual([self.sec.piece(x, who)['types'] for x in (e, turned)], [types] * 2)
        self.assertIs(self.sec.piece(e, None), e)
        self.assertEqual(self.read(turned, e), [('A', [250, 250]), ('B', [300, 300])])


@there
@unittest.skipUnless(VERSION == '1.0.1.2.2', 'карточки — для 1.0.1.2.2')
class BossPageTest(unittest.TestCase):
    """Страница босса целиком: вторая строка на карточке, её числа на каждом уровне, порядок карточек, откуда уйти."""

    @classmethod
    def setUpClass(cls):
        cls.sec = pages.Section(ROOT, [{'code': 'ru', 'dir': 'ru/'}, {'code': 'en', 'dir': ''}])

    def cards(self, slug):
        """[(ключ, карточка)] «Ударов» по порядку."""
        html = self.sec.boss_page({'code': 'ru', 'dir': 'ru/'}, slug, self.sec.bosses[slug])['body']
        return re.findall(r'<article class="hc" id="atk-([^"]+)">(.*?)</article>', html, re.S)

    @staticmethod
    def lines(card):
        """[(значки типов, {подпись: числа по уровням})] строк карточки."""
        return [(re.findall(r'<span class="hc-ty t-(\w+)"', part), {
            k: (v or one).replace('\u202f', ' ').replace('\u00a0', ' ').split('|')
            for k, v, one in re.findall(r' data-k="([^"]+)"><span class="hc-v"><b class="num"(?: data-v="([^"]+)")?>([^<]+)</b>', part)})
            for part in card.split('<div class="hc-more">')]

    def test_two_lines(self):
        """«Лунный луч» Жеонора: холод и под ним холод с физическим. На T16 оба снимают 1 401 (критом — 1 822), а на T1 второй — 725
        против 328; у каждой строки все уровни карт — своего куска: второй нигде не меньше первого. У остальных ударов Жеонора
        строка одна."""
        cards = dict(self.cards('count-geonor-map'))
        self.assertEqual([k for k, c in cards.items() if len(self.lines(c)) > 1], ['moonbeam'])
        first, second = self.lines(cards['moonbeam'])
        self.assertEqual((first[0], second[0]), (['cold'], ['cold', 'physical']))
        self.assertEqual([(n['r_hit'][0], n['r_hit'][-1], n['r_crit'][-1], len(n['r_hit'])) for _t, n in (first, second)],
                         [('328', '1 401', '1 822', 16), ('725', '1 401', '1 822', 16)])
        whole = [[int(v.replace(' ', '')) for v in n['r_hit']] for _t, n in (first, second)]
        self.assertTrue(all(b >= a for a, b in zip(*whole)), whole)

    def test_the_order_of_the_cards(self):
        """Карточки — по опасности (луч — за шесть попаданий: «Зеркальный луч» Ворона-Плута с 1 137 выше «Падения колонны» с 2 128), у
        карточки из двух строк — по той, что больнее: «Отход со взрывом» Аурелиана с 547 на первой строке и 1 467 на второй —
        выше «Каменной бури» с 1 095."""
        keys = [k for k, _c in self.cards('raven-trickster')]
        self.assertEqual(keys[:5], ['refraction-beam', 'boy-beam', 'mirror-beam-damage', 'volatile-flame-blast', 'pillar-fall-damage'])
        cards = self.cards('aurelian')
        order, last = [k for k, _c in cards], {k: [n['r_hit'][-1] for _t, n in self.lines(c) if 'r_hit' in n] for k, c in cards}
        self.assertEqual((last['retreat'], last['rock']), (['547', '1 467'], ['1 095']))
        self.assertLess(order.index('retreat'), order.index('rock'))

    def test_where_to_leave(self):
        """«Огненные брызги» Шйклусиана: от попадания спасают уклонение, блок и кувырок, а от урона в секунду под ним — нет: сказано
        «уход из зоны». У ударов без него — прежнее."""
        cards = dict(self.cards('xyclucian'))
        spray = cards['fire-spray']
        self.assertEqual([list(n) for _t, n in self.lines(spray)], [['r_hit', 'r_crit'], ['r_sec']])
        self.assertEqual(spray.count('<li class="on"'), 3)
        self.assertIn('<span>уход из зоны</span>', spray)
        self.assertTrue(all('уход из зоны' not in c for k, c in cards.items() if ' data-k="r_sec"' not in c))

    def test_the_blow_under_the_ground(self):
        """«Огненный рывок» Рейнора: горящая земля — 557 в секунду, а сам удар — 1 143 физическим, и ни уклонение, ни блок, ни
        кувырок от него не спасают: полоса защит — о нём."""
        rush = dict(self.cards('raynor'))['harbor-charge']
        ground, blow = self.lines(rush)
        self.assertEqual((ground[0], ground[1]['r_sec'][-1]), (['fire'], '557'))
        self.assertEqual((blow[0], blow[1]['r_hit'][-1]), (['physical'], '1 143'))
        self.assertEqual(rush.count('<li class="off"'), 3)
        self.assertIn('<span>уход из зоны</span>', rush)

    def test_the_same_types_in_another_order(self):
        """«Взрыв гнойников» Тавакаи: видов три, строк на карточке две — 694 огнём и физическим и 221 в секунду. Третий вид —
        614 теми же двумя типами — проверка сайта спрятанным не считает; будь он больше показанного — назвала бы."""
        b, key = self.sec.bosses['tavakai'], 'pustule-pop'
        cards = check.attack_cards(self.sec.boss_page({'code': 'ru', 'dir': 'ru/'}, 'tavakai', b)['body'])
        got = self.lines(dict(self.cards('tavakai'))[key])
        self.assertEqual([(types, n.get('r_hit', n.get('r_sec'))) for types, n in got], [(['fire', 'physical'], ['694']), (['physical'], ['221'])])
        (_level, e), = next(a for a in b['attacks'] if a['key'] == key)['levels'].items()
        third = next(p for p in e['more'] if p['how'] == 'hit')
        self.assertEqual({t: round(v[1]) for t, v in third['types'].items()}, {'physical': 442, 'fire': 172})
        said, was = [], third['types']
        check.check_numbers(self.sec, 'ru', 'tavakai', cards, lambda kind, text: said.append(text))
        self.assertEqual(said, [])
        try:
            third['types'] = dict(was, physical=[400.0, 600.0])
            check.check_numbers(self.sec, 'ru', 'tavakai', cards, lambda kind, text: said.append(text))
        finally:
            third['types'] = was
        self.assertTrue(said and all('the card hides' in t and key in t for t in said), said)

    def test_the_number_is_of_the_worst_twin(self):
        """«Обычный удар» Разума ползущих: три куска огнём и физическим. На картах 65 уровня больнее не тот, у которого урон
        больше: 578, а не 422; на худшем уровне все три — 1 154."""
        got = self.lines(dict(self.cards('skittermind'))['melee'])
        self.assertEqual([(types, n['r_hit'][0], n['r_hit'][-1]) for types, n in got], [(['fire', 'physical'], '578', '1 154')])


if __name__ == '__main__':
    unittest.main()
