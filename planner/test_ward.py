# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Рунический барьер (Runic Ward): число на предмете, проценты и узлы, строка сравнения и карточки слота, руны и качество
«Крафта», запас героя у боссов. Каталог — текущий (данные игры 1.0), числа посчитаны рукой по правилу игры.
Запуск: python -X utf8 -m unittest planner.test_ward"""
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import basepick  # noqa: E402
import bossdanger  # noqa: E402
import core  # noqa: E402
import craftcore  # noqa: E402
import craftdesk  # noqa: E402
import craftplan  # noqa: E402
import gamedata  # noqa: E402
import heroinput  # noqa: E402
import heromodel  # noqa: E402
import herostats  # noqa: E402
import invest  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import itemtext  # noqa: E402
import server  # noqa: E402
import slotstats  # noqa: E402
import test_craftdesk  # noqa: E402
import test_herostats  # noqa: E402

CAT = gamedata.load(Path(HERE).parent / 'catalog' / 'data')
WARD, ES, EV, AR = 'Рунический барьер: %d', 'Энергетический щит: %d', 'Уклонение: %d', 'Броня: %d'
RUNE = '+%d к максимуму рунического барьера (rune)'
FROM_LIFE = 'Дарует %d%% от максимума здоровья в виде дополнительного максимума рунического барьера (rune)'
LIFE_TO_WARD = ('На 15% меньше максимума здоровья (rune)', FROM_LIFE % 15)
PAST = 'Весь получаемый урон обходит рунический барьер (rune)'
SPEND = 'Атаки расходуют 5% от вашего максимума рунического барьера, если возможно, и наносят дополнительный физический урон (rune)'
OF_ARM = 'Дарует максимум рунического щита в размере 15% максимального урона этого оружия (rune)'
# узлы дерева игры: по 5% увеличения максимума барьера; «+1 … за каждые 5 брони и уклонения» и «+2 … за каждые 5 энергетического
# щита на надетом нательном доспехе»
SMALL, FORGE = ('AscendancyShadow2Small3', 'AscendancyShadow2Small9'), 'AscendancyShadow2Notable3'


def text(cls, base, *lines, props=()):
    return test_herostats.text(cls, base, *lines, props=props)


def hat(*lines, props=()):
    return text('Шлемы', 'Руннокованая фамильная тиара', *lines, props=props)


def gloves(*lines, props=()):
    return text('Перчатки', 'Руннокованые перчатки из чешуи сирены', *lines, props=props)


def vest(*lines, props=()):
    return text('Нательные доспехи', 'Руннокованая кольчуга тана', *lines, props=props)


def amulet(*lines):
    return text('Амулеты', 'Солнечный амулет', *lines)


def tree():
    """Числа узлов дерева программы (planner/static)."""
    return json.loads((Path(HERE) / 'static' / 'treevalues.json').read_text(encoding='utf-8'))


@unittest.skipIf(CAT is None, 'каталога данных игры нет')
class Case(unittest.TestCase):
    cat = CAT

    def item(self, txt):
        return itemcopy.identify(self.cat, itemcopy.parse(txt))

    def p(self, txt):
        return itemstats.passport(self.cat, self.item(txt))

    def hero(self, *nodes, extra=None, level=62):
        """Герой 62 уровня без атрибутов: здоровья без вещей 28 + 12 × 61 = 760."""
        return heromodel.context(self.cat, dict(tree(), **(extra or {})), nodes, [], level=level)

    def totals(self, *items, nodes=(), extra=None, **kw):
        pairs = [(self.p(x), cls) for x, cls in items]
        return heromodel.totals(self.cat, self.hero(*nodes, extra=extra), pairs, **kw)


class ItemTest(Case):
    """Что о барьере говорит предмет."""

    def test_the_printed_number_in_every_language(self):
        """«Рунический барьер: 56» на шлеме — на каждом языке клиента, слова — из данных игры."""
        for lang, pack in self.cat['lang'].items():
            with self.subTest(lang=lang):
                word = next((k for k, v in pack['props'].items() if v == 'ward'), None)
                self.assertTrue(word)
                got = itemstats.passport(self.cat, {'lang': lang, 'cls_id': 'Helmet', 'mods': [], 'plain': [
                    {'text': '%s: 56' % word, 'shape': '%s: #' % word, 'values': [56.0]}]})
                self.assertEqual(got['stats'], {'ward': 56})

    def test_its_name_on_every_page_language(self):
        """Имя стата — слово игры на всех языках страниц."""
        want = {'ru': 'Рунический барьер', 'en': 'Runic Ward', 'de': 'Runenschutz', 'fr': 'Sauvegarde runique', 'es': 'Barrera rúnica',
                'pt': 'Salvaguarda Rúnica', 'ja': 'ルーンワード', 'ko': '룬 수호', 'th': 'วอร์ดอักขระ', 'tr': 'Rünik Koruma'}
        self.assertEqual({lang: (self.cat['lang'][lang]['statNames'].get('ward') or [None])[0] for lang in want}, want)

    def test_a_rune_is_inside_the_printed_number(self):
        """База 60, руна +15, качество 20%: (60 + 15) × 1,2 = 90 — столько и пишет предмет, руна второй раз не считается. Без руны —
        60 × 1,2 = 72; «20% увеличение рунического барьера» — 60 × 1,2 × 1,2 = 86."""
        p = self.p(hat(RUNE % 15, props=['Качество: +20% (augmented)', WARD % 90]))
        self.assertEqual((p['stats']['ward'], itemstats.bare(p)['stats']['ward'], itemstats.inserts(p)), (90, 72, {'ward': 18}))
        p = self.p(hat('20% увеличение рунического барьера (rune)', props=['Качество: +20% (augmented)', WARD % 86]))
        self.assertEqual((p['stats']['ward'], itemstats.bare(p)['stats']['ward']), (86, 72))

    def test_the_same_line_on_an_amulet_is_the_heros(self):
        """Та же строка игры на предмете без своего барьера (амулет, посох) — барьер героя."""
        self.assertEqual(self.p(amulet('+36 к максимуму рунического барьера (implicit)'))['stats'], {'ward': 36})

    def test_a_share_of_the_weapons_damage(self):
        """Руна оружия: 15% наибольшего урона самого оружия, всех видов. Верх 80 + 90 = 170 — 25,5, целым 25. Без руны — ничего."""
        p = self.p(text('Боевые посохи', 'Простой боевой посох', OF_ARM,
                        props=['Физический урон: 40-80', 'Урон от молнии: 1-90', 'Атак в секунду: 1,40']))
        self.assertEqual((p['stats']['ward'], itemstats.bare(p)['stats'].get('ward', 0)), (25, 0))


class HeroTest(Case):
    """Барьер героя: сумма предметов, проценты и строки, что дают его от другого числа."""

    def test_pieces_add_up_and_nodes_multiply(self):
        """Два предмета 216 + 361 = 577 — как в окне героя без узлов; два узла по 5% — 577 × 1,10 = 634,7, игра пишет 635."""
        worn = [(hat(props=[WARD % 216]), 'Helmet'), (gloves(props=[WARD % 361]), 'Gloves')]
        self.assertEqual([self.totals(*worn, nodes=n)['ward']['total'] for n in ((), SMALL)], [577, 635])

    def test_the_body_armour_node(self):
        """Доспех 1356 брони и 1235 уклонения: узел даёт (1356 + 1235) / 5 = 518; с узлами по 5% — 518 × 1,10 = 569,8, то есть 570.
        Числа складываются до деления: 123 + 124 = 247 — это 49, а не 24 + 24. Энергощит доспеха — по 2 за каждые 5: от 101 — 40.
        Чужой предмет узел не читает; без узла доспех барьера не даёт."""
        def ward(*props, nodes=(FORGE,), cls='Body Armour', make=vest):
            return self.totals((make(props=props), cls), nodes=nodes)['ward']['total']
        mail = (AR % 1356, EV % 1235)
        self.assertEqual([ward(*mail), ward(*mail, nodes=(FORGE,) + SMALL), ward(*mail, nodes=())], [518, 570, 0])
        self.assertEqual([ward(AR % 123, EV % 124), ward(ES % 101), ward(AR % 123, EV % 124, ES % 101)], [49, 40, 89])
        self.assertEqual(ward(*mail, cls='Helmet', make=hat), 0)
        # свой барьер доспеха — сверх того
        self.assertEqual(ward(*mail, WARD % 65), 583)

    def test_a_share_of_life_as_extra_ward(self):
        """Руна доспеха «Дарует 5% от максимума здоровья в виде … барьера»: плоское здоровье 760 героя + 90 с предмета = 850, 5% —
        42,5, целым к ближайшему — 43, как у энергощита от здоровья (test_heropool). Здоровье ничего не теряет: 850 × 1,2 = 1020.
        Проценты барьера действуют и на эту прибавку: 43 × 1,10 = 47."""
        rows = [(amulet('+90 к максимуму здоровья'), 'Amulet'), (vest(FROM_LIFE % 5), 'Body Armour')]
        up = {'more-life': [['maximum_life_+%', 20]]}
        t = self.totals(*rows, nodes=('more-life',), extra=up)
        self.assertEqual((t['life']['total'], t['life']['flat'], t['ward']['total']), (1020, 850, 43))
        self.assertEqual((t['life']['parts']['convert'], t['ward']['parts']['convert']), ([], [(43, 'life')]))
        self.assertEqual(self.totals(*rows, nodes=SMALL)['ward']['total'], 47)

    def test_a_share_of_life_beside_a_conversion(self):
        """Вместе с «5% максимума здоровья превращается в энергощит» обе доли — от одной и той же суммы 850, 42,5: превращение —
        целым вниз, 42, прибавка — к ближайшему, 43; здоровье теряет только превращённое — 808."""
        rows = [(amulet('+90 к максимуму здоровья'), 'Amulet'), (vest(FROM_LIFE % 5), 'Body Armour')]
        t = self.totals(*rows, nodes=('turn',), extra={'turn': [['maximum_life_%_to_convert_to_maximum_energy_shield', 5]]})
        self.assertEqual([t[s]['total'] for s in ('life', 'es', 'ward')], [808, 42, 43])

    def test_the_rune_that_trades_life_for_ward(self):
        """Руна посоха «На 15% меньше максимума здоровья» и «Дарует 15% …»: плоское здоровье 760 + 40 = 800. Здоровья 800 × 0,85 = 680,
        барьера — 15% от тех же 800, 120: «меньше» его не касается."""
        rows = [(amulet('+40 к максимуму здоровья'), 'Amulet'), (text('Посохи', 'Ясеневый посох', *LIFE_TO_WARD), 'Staff')]
        self.assertEqual([self.totals(*rows)[s]['total'] for s in ('life', 'ward')], [680, 120])

    def test_the_rune_that_lets_damage_past(self):
        """«Весь получаемый урон обходит рунический барьер»: барьер у героя есть, но урона не принимает — итог с пометкой idle."""
        wand = text('Жезлы', 'Увядший жезл', PAST)
        rows = [(hat(props=[WARD % 56]), 'Helmet')]
        t = self.totals(*rows, (wand, 'Wand'))['ward']
        self.assertEqual((t['total'], t.get('idle')), (56, True))
        self.assertNotIn('idle', self.totals(*rows)['ward'])

    def test_some_stats_alone_are_the_same(self):
        """Счёт части статов (скорость «Крафта») — те же числа, что целиком: строка «от здоровья» связывает статы."""
        rows = [(vest(FROM_LIFE % 5, props=[AR % 123, EV % 124, WARD % 65]), 'Body Armour'), (amulet('+90 к максимуму здоровья'), 'Amulet')]
        full = self.totals(*rows, nodes=(FORGE,) + SMALL, detail=False)
        for only in ({'ward'}, {'life'}, {'ward', 'es'}):
            got = self.totals(*rows, nodes=(FORGE,) + SMALL, detail=False, only=only)
            self.assertEqual({s: got[s] for s in only}, {s: full[s] for s in only})
        # 65 + 49 + 43 = 157, × 1,10 = 172,7
        self.assertEqual(full['ward']['total'], 173)


PLAN = {'slots': [{'id': 'helmet', 'name': 'Шлем', 'gear': 'Helmet int_armour'}, {'id': 'gloves', 'name': 'Перчатки', 'gear': 'Gloves int_armour'},
                  {'id': 'body', 'name': 'Нательный доспех', 'gear': 'Body Armour'}, {'id': 'amulet', 'name': 'Амулет', 'gear': 'Amulet'}],
        'stats': [{'id': 'es'}, {'id': 'res_cold'}, {'id': 'life'}], 'goals': []}


def lists(**slots):
    """Действующие списки слотов: у каждого — группы «по порядку», «складываются», «если остальное равно»; стат — его id или запись
    целиком (свой предел)."""
    return {s: {'own': True, **{g: [x if isinstance(x, dict) else {'id': x} for x in ids] for g, ids in zip(('order', 'sum', 'tie'), groups)}}
            for s, groups in slots.items()}


class CompareTest(Case):
    """Окно F2 и карточка слота: барьер — строкой рядом с энергощитом."""

    def setUp(self):
        self.worn, self.plan = {}, dict(PLAN)
        self.keys = herostats.hero_keys(PLAN)

    def wear(self, slot, txt):
        self.worn[self.keys[slot]] = {'at': 1.0, 'item': self.item(txt)}

    def cmp(self, slot, txt, hero=None, **kw):
        return herostats.compare(self.cat, self.plan, slot, self.keys[slot], self.item(txt), self.worn, {}, 70, hero=hero, **kw)

    def row(self, st, sid='ward'):
        return next((ln for ln in st['lines'] if ln['id'] == sid), None)

    def test_a_ward_the_hero_spends_weighs_the_same(self):
        """Герой тратит барьер сам — ответ F2 тот же до буквы: барьер нужен ему и на цену умений, и пока он полон."""
        self.wear('helmet', hat(props=[ES % 60]))
        got = [self.cmp('helmet', hat(props=[ES % 47, WARD % 56]), dict(self.hero(), spent=spent)) for spent in (set(), {'ward'})]
        self.assertEqual(*(json.dumps(st, ensure_ascii=False, default=str, sort_keys=True) for st in got))
        self.assertEqual(self.row(got[1])['heroNew'], 56)

    def test_the_row_stands_after_the_energy_shield(self):
        """Надеты перчатки с барьером 24, новые — без него, с большим энергощитом: строка есть, сразу за энергощитом, числа —
        предмета и героя (шлем даёт ещё 56); над ними — «Выживаемость героя». Ни на одном из двух предметов барьера нет — нет и строки."""
        self.wear('helmet', hat(props=[ES % 47, WARD % 56]))
        self.wear('gloves', gloves(props=[ES % 21, WARD % 24]))
        new = gloves('+20 к максимуму здоровья', props=[ES % 60])
        st = self.cmp('gloves', new, self.hero())
        self.assertEqual([ln['id'] for ln in st['lines']], [herostats.SURVIVAL, 'es', 'ward', 'life'])
        w = self.row(st)
        self.assertEqual((w['name'], w['now'], w['new'], w['hero'], w['heroNew'], w['delta'], w['cls']),
                         ('Рунический барьер', 24, 0, 80, 56, -1, 'grow'))
        self.wear('gloves', gloves(props=[ES % 21]))
        self.assertIsNone(self.row(self.cmp('gloves', new, self.hero())))

    def marks(self, old, new, hero):
        """Ответ и веса строк: надеты перчатки old, скопированы new."""
        self.wear('gloves', old)
        st = self.cmp('gloves', new, hero)
        return st['verdict'], {ln['id']: ln['d'] for ln in st['lines']}

    def test_a_point_that_replaces_a_point_of_the_pool(self):
        """Аффиксов на барьер в игре нет — своей меры у него нет. Точка, что встала вместо точки энергощита или здоровья, весит столько
        же: 90 барьера за 90 энергощита или 90 здоровья ответа не меняют, и обратно. С героем и без него (уровня программа ещё не знает).
        У героя точка энергощита чуть легче: хаос снимает его вдвое (toughness), — на несколько сотых, ответа это не меняет."""
        shield, life = gloves(props=[ES % 120]), gloves('+90 к максимуму здоровья', props=[ES % 30])
        half = gloves(props=[ES % 30, WARD % 90])
        for hero in (self.hero(), None):
            for sid, other in (('es', shield), ('life', life)):
                for old, new, sign in ((other, half, 1), (half, other, -1)):
                    with self.subTest(hero=bool(hero), sid=sid, sign=sign):
                        verdict, d = self.marks(old, new, hero)
                        self.assertEqual((verdict, d['ward'] * sign > 0.4), ('same', True))
                        lighter = 0.06 * abs(d['ward']) if hero and sid == 'es' else 0
                        self.assertAlmostEqual(abs(d[sid]), abs(d['ward']) - lighter / 2, delta=lighter / 2 + 0.001)
                        self.assertLess(d[sid] * d['ward'], 0)

    def test_a_point_more_weighs_as_the_lighter_of_the_two(self):
        """Герой известен — запас один, и точка его весит одинаково: 90 барьера и 90 здоровья — одно и то же, 90 энергощита — чуть меньше
        (хаос снимает его вдвое). Без героя лишняя точка весит, как та из точек энергощита и здоровья, что на этом слоте легче: 90 барьера —
        столько же, сколько 90 здоровья, а 90 энергощита на перчатках — больше. 100 барьера за 60 энергощита — 60 по его мере и 40 по мере
        здоровья."""
        bare = gloves(props=[ES % 60])
        for hero in (self.hero(), None):
            with self.subTest(hero=bool(hero)):
                one = lambda new, old=bare: self.marks(old, new, hero)[1]                       # noqa: E731
                life, ward = one(gloves('+90 к максимуму здоровья', props=[ES % 60]))['life'], one(gloves(props=[ES % 60, WARD % 90]))['ward']
                shield = one(gloves(props=[ES % 150]))['es']
                self.assertEqual((ward, ward < shield), (life, not hero))
                self.assertGreater(shield, 0.94 * ward)
                d = one(gloves(props=[ES % 60, WARD % 100]), gloves(props=[ES % 120]))
                self.assertAlmostEqual(d['ward'], -d['es'] + ward * 40 / 90, delta=0.011 + 0.06 * abs(d['es']) * bool(hero))

    def test_the_craft_counts_it_again_when_the_pool_differs(self):
        """«Крафт» берёт строки тех статов, где новый предмет и предмет-«родитель» (prior) одинаковы, из ответа родителя. Барьер на них
        один, а энергощит разный — вес барьера другой: ответ тот же, что целиком."""
        self.wear('gloves', gloves(props=[ES % 60, WARD % 90]))

        def ask(txt, prior=None):
            it = self.item(txt)
            return self.cmp('gloves', txt, self.hero(), prep={'lean': True}, prior=prior), it
        parent = ask(gloves(props=[ES % 60, WARD % 30]))
        for new in (gloves(props=[ES % 110, WARD % 30]), gloves('+80 к максимуму здоровья', props=[ES % 60, WARD % 30])):
            whole, short = ask(new)[0], ask(new, parent)[0]
            self.assertEqual(dict(short, _raw=None), dict(whole, _raw=None))
        whole = ask(gloves(props=[ES % 110, WARD % 30]))[0]
        self.assertNotEqual(self.row(whole)['d'], self.row(parent[0])['d'])     # запас другой — точка его весит другое

    def test_more_ward_alone_decides(self):
        """Всё равно, а барьера больше: 90 против 10 — лучше."""
        self.wear('gloves', gloves(props=[ES % 60, WARD % 10]))
        self.assertEqual(self.cmp('gloves', gloves(props=[ES % 60, WARD % 90]), self.hero())['verdict'], 'better')

    def test_the_row_goes_by_the_slots_list(self):
        """Строка встаёт за энергощитом, нет его в списке слота — за здоровьем, и в той же группе; из «по порядку» — в «складываются»:
        решать первым барьер не может. Что бы ни искал список, строка есть: судит итог героя, и в нём вся защита."""
        self.wear('gloves', gloves(props=[WARD % 24]))
        for groups, want in (((['es'], ['res_cold', 'life'], []), ('ward', 'sum')), (([], ['res_cold', 'life'], []), ('ward', 'sum')),
                             (([], ['res_chaos'], ['life']), ('ward', 'sum')), (([], ['res_cold'], []), ('ward', 'sum')),
                             (([], ['res_chaos'], []), ('ward', 'sum'))):
            with self.subTest(groups=groups):
                self.plan = dict(PLAN, lists=lists(gloves=groups))
                w = self.row(self.cmp('gloves', gloves(props=[WARD % 90]), self.hero()))
                self.assertEqual(w and (w['id'], w['group']), want)
                self.assertEqual((w or {}).get('cls') == 'scarce', False)

    def test_a_plan_that_asks_for_the_ward(self):
        """Автор сам назвал барьер в списке слота: одна строка, на его месте, под «Живучестью героя»."""
        self.plan = dict(PLAN, lists=lists(gloves=([], ['ward', 'es'], [])))
        self.wear('gloves', gloves(props=[ES % 21, WARD % 24]))
        st = self.cmp('gloves', gloves(props=[ES % 60, WARD % 90]), self.hero())
        self.assertEqual([ln['id'] for ln in st['lines']], [herostats.SURVIVAL, 'ward', 'es'])

    def test_the_row_of_a_body_armour_without_its_own_ward(self):
        """У героя с узлом «от нательного доспеха» барьер меняется вместе с бронёй: на обоих доспехах его нет, а строка есть. Без
        узла её нет. Сравнивают без вставок, и руна «от здоровья» на новом доспехе — в ответе «как есть»: с ней лучше."""
        self.wear('body', vest(props=[AR % 500]))
        new = vest(props=[AR % 750])
        w = self.row(self.cmp('body', new, self.hero(FORGE)))
        self.assertEqual((w['now'], w['new'], w['hero'], w['heroNew'], w['byHero']), (0, 0, 100, 150, True))
        self.assertIsNone(self.row(self.cmp('body', new, self.hero())))
        st = self.cmp('body', vest(FROM_LIFE % 5, props=[AR % 500]), self.hero())
        self.assertEqual((st['verdict'], st['lines'], st['runes']['verdict']), ('same', [], 'better'))

    def test_life_moves_the_ward_of_a_rune_on_another_item(self):
        """Руна на нательном доспехе даёт барьером 5% здоровья. Меняют перчатки, барьера на них нет: +40 здоровья — 760 → 800, а
        барьер — 38 → 40. Самого здоровья руна не меняет: среди его слоёв на доспехе её нет."""
        body = vest(FROM_LIFE % 5, props=[AR % 500])
        self.wear('body', body)
        self.wear('gloves', gloves(props=[ES % 21]))
        w = self.row(self.cmp('gloves', gloves('+40 к максимуму здоровья', props=[ES % 21]), self.hero()))
        self.assertEqual((w['now'], w['new'], w['hero'], w['heroNew'], w['byHero']), (0, 0, 38, 40, True))
        self.assertEqual([heromodel.item_layers(self.p(body), sid) for sid in ('life', 'ward')], [{}, {('gain', 'life'): 5}])

    def test_a_ward_that_damage_goes_past_weighs_nothing(self):
        """У героя с руной «Весь получаемый урон обходит рунический барьер» барьер — число без защиты: строка есть, веса у неё нет."""
        keys = dict(self.keys, weapon='weapon/')
        self.worn[keys['weapon']] = {'at': 1.0, 'item': self.item(text('Жезлы', 'Увядший жезл', PAST))}
        self.plan = dict(PLAN, slots=PLAN['slots'] + [{'id': 'weapon', 'name': 'Оружие', 'gear': 'Wand'}])
        self.wear('gloves', gloves(props=[ES % 21, WARD % 90]))
        st = self.cmp('gloves', gloves(props=[ES % 21]), self.hero())
        w = self.row(st)
        self.assertEqual((w['hero'], w['heroNew'], w['d'], st['verdict']), (90, 0, 0, 'same'))

    def test_the_slot_card(self):
        """Карточка надетого: барьер предмета и героя с ним и без него; на предмете без барьера строки нет."""
        self.wear('helmet', hat(props=[ES % 47, WARD % 56]))
        self.wear('gloves', gloves(props=[ES % 21, WARD % 24]))
        card = lambda slot: [(ln['id'], ln['value'], ln['hero'], ln['without']) for ln in herostats.slot_item(          # noqa: E731
            self.cat, self.plan, slot, self.keys[slot], self.worn, {}, 70, hero=self.hero())['lines']]
        self.assertEqual(card('gloves'), [('es', 21, 68, 47), ('ward', 24, 80, 56)])
        self.wear('gloves', gloves(props=[ES % 21]))
        self.assertEqual(card('gloves'), [('es', 21, 68, 47)])

    def test_the_protection_of_a_base_is_known_from_the_item(self):
        """Белая база против жёлтого предмета: защиту базы сравнивают одинаковой, и барьер базы — тоже её защита. Число — из таблицы игры:
        у руннокованых перчаток из чешуи сирены 128. Базы программа не узнала — обратным счётом из предмета: 60 × 1,2 качества = 72,
        без качества — 60."""
        rich = self.item(gloves('+20 к максимуму здоровья', props=['Качество: +20% (augmented)', ES % 25, WARD % 72]))
        self.assertEqual(herostats.base_value(self.cat, 'ward', rich), 128)
        rich = {k: v for k, v in rich.items() if k not in ('base', 'base_en', 'base_id')}
        self.assertEqual(round(herostats.base_value(self.cat, 'ward', rich)), 60)
        self.assertIn('ward', herostats.guard_stats(self.cat))


class BaseTest(Case):
    """Барьер баз — таблица игры ArmourTypes, столбец Ward: его несут руннокованые базы доспехов, щитов и фокусов."""

    def test_a_white_item_has_the_ward_of_its_base(self):
        """Белый предмет, который «Крафт» пишет сам, несёт барьер базы, и программа читает его обратно: числа — с предметов игры. У обычной
        базы того же вида барьера нет."""
        desk = types.SimpleNamespace(cat=self.cat, game=craftplan.Game(self.cat, 'ru'), rule=craftplan.rules(self.cat))
        for en, want in (('Runeforged Vermeil Circlet', {'es': 68, 'ward': 56}), ('Runeforged Stitched Gloves', {'es': 18, 'ward': 17}),
                         ('Runeforged Spiral Wraps', {'evasion': 43, 'es': 15, 'ward': 24}), ('Stitched Gloves', {'es': 18})):
            with self.subTest(en):
                self.assertEqual(itemstats.passport(self.cat, craftcore.Core.white(desk, en, 82))['stats'], want)

    def test_only_the_forged_bases_have_it(self):
        have = [b for b in self.cat['bases'].values() if (b.get('props') or {}).get('ward') and basepick.real(b)]
        self.assertEqual({b['name'].split()[0] for b in have}, {'Runeforged', 'Runemastered', "Runefather's"})
        self.assertGreater(len(have), 400)

    def test_the_slots_that_carry_it(self):
        """Где стат бывает (выбор стата в «Билде», «решают по порядку»): доспехи, щиты и фокус — базой и рунами; украшения, пояс и оружие —
        нет."""
        armour = ('Helmet', 'Body Armour', 'Gloves', 'Boots', 'Buckler', 'Targe', 'TowerShield', 'CrestShield', 'Focus')
        got = slotstats.carriers(self.cat, [(c, None, c) for c in armour + ('Amulet', 'Ring', 'Belt', 'Sceptre', 'Bow')], 82)['ward']
        self.assertEqual({c for c, f in got.items() if slotstats.is_sure(f)}, set(armour))


class SearchTest(test_craftdesk.NewDeskCase):
    """«Поиск экипировки» у героя, чей барьер урон обходит: пометка idle среди итогов героя счёту не мешает."""
    slots = [dict(test_craftdesk.SLOTS[0], wear=[{'classes': ['Sceptre', 'Wand']}])] + test_craftdesk.SLOTS[1:]

    def test_the_search_answers(self):
        self.wear(test_craftdesk.item_text('Жезлы', 'Обычный', 'Увядший жезл', extra=[['Гнезда: S'], [PAST]]), 'weapon')
        d = self.served()
        self.assertEqual(d.totals()[0]['idle'], ('ward',))
        self.assertIn(d.find_of('helmet')['state'], ('odds', 'sure', 'nothing'))


class CraftTest(Case):
    """Руны и качество: числа предмета после вставки — как их напишет игра."""

    def rune(self, aid):
        return self.cat['augments'][aid]['on']['Armour']

    def props(self, item):
        return itemstats.passport(self.cat, item)['props'].get('ward')

    def test_a_rune_changes_the_items_own_number(self):
        """Перчатки: база 60, качество 20% — «Рунический барьер: 72». Руна +15 — (60 + 15) × 1,2 = 90; вместо неё руна «20% увеличение
        рунического барьера» — 60 × 1,2 × 1,2 = 86; герою — столько же, руна вторым числом не идёт."""
        item = self.item(gloves(props=['Качество: +20% (augmented)', WARD % 72]))
        one = craftdesk.rune_swap(self.cat, item, None, self.rune('RuneWard1Lesser'))
        self.assertEqual((self.props(one), itemstats.passport(self.cat, one)['stats']['ward']), (90, 90))
        part = itemstats.rune_parts(self.cat, one)[0]
        other = craftdesk.rune_swap(self.cat, one, part, self.rune('RuneWardSpecial1'))
        self.assertEqual((self.props(other), itemstats.passport(self.cat, other)['stats']['ward']), (86, 86))

    def test_a_rune_on_an_item_without_a_ward(self):
        """Предмет барьера не несёт — руна даёт его герою своей строкой; энергощит предмета прежний."""
        item = self.item(gloves(props=[ES % 21]))
        one = itemstats.passport(self.cat, craftdesk.rune_swap(self.cat, item, None, self.rune('RuneWard1Lesser')))
        self.assertEqual(one['stats'], {'es': 21, 'ward': 15})

    def test_the_percent_of_an_alloy_is_inside_the_printed_number(self):
        """«Державный сплав (Sovereign Alloy)» растит защиту самого доспеха: 27% к барьеру 56 — 71 в числе предмета, на всех языках
        клиента. Герою — эти 71, второй раз проценты не идут."""
        itemcopy.use_catalog(self.cat)              # подписи копии на всех языках клиента
        self.addCleanup(itemcopy.use_catalog, None)
        base = basepick.named(self.cat, 'Runeforged Vermeil Circlet')
        for lang in self.cat['lang']:
            with self.subTest(lang):
                item = self.item(itemtext.Client(self.cat, lang).copy(base, rarity='rare', more=27))
                p = itemstats.passport(self.cat, item)
                self.assertEqual((len(item['mods']), p['stats'], [x for x in p.get('layered') or () if x['stat'] == 'ward']),
                                 (2, {'es': 86, 'ward': 71}, []))

    def test_quality_raises_it(self):
        """Качество доспеха растит и барьер (подсказка игры «Качество»): 75 без качества — 90 с 20%."""
        item = self.item(hat(props=[WARD % 75]))
        self.assertEqual(self.props(invest.with_quality(self.cat, item)), 90)


class PoolTest(Case):
    """Запас героя у боссов: здоровье, энергощит и барьер."""
    CAPS = {'res_' + e: 75 for e in bossdanger.ELEMS}

    def hero_of(self, ward=174, ci=False, **kw):
        return bossdanger.hero_of(dict({'life': 904, 'es': 859, 'ward': ward}, **kw), self.CAPS, ci=ci)

    def test_the_pool(self):
        """904 здоровья + 859 энергощита + 174 барьера = 1937. С «Иммунитетом к хаосу» здоровье — 1: 1 + 859 + 174 = 1034. Барьер,
        который урон обходит, запаса не прибавляет: 1763."""
        self.assertEqual([self.hero_of()['pool'], self.hero_of(ci=True)['pool'], self.hero_of(idle=('ward',))['pool'], self.hero_of(0)['pool']],
                         [1937, 1034, 1763, 1763])
        self.assertEqual((self.hero_of()['ward'], self.hero_of(idle=('ward',))['ward']), (174, 0))

    def test_a_blow_that_kills_without_it(self):
        """Удар 1820: без барьера — 103% запаса, смерть; с ним — 94%."""
        self.assertEqual([round(100 * bossdanger.through('hit', 1820, 0, h) / h['pool']) for h in (self.hero_of(0), self.hero_of())], [103, 94])

    def test_chaos_takes_the_shield_twice_and_the_ward_once(self):
        """Удар 300 холодом и 400 хаосом снимает 300 + 400 + 400 (щит — вдвое) = 1100 с барьером и без. Хаос во времени, 100 в секунду:
        щит 859 уходит за 8,59 / 2 = 4,295 с, здоровье и барьер 1078 — за 10,78 с; запас 1937 за 15,075 с — 128,5 в секунду."""
        for h in (self.hero_of(0), self.hero_of()):
            self.assertEqual(bossdanger.through('hit', 300, 400, h), 1100)
        self.assertAlmostEqual(bossdanger.through('dot', 0, 100, self.hero_of()), 1937 / 15.075, places=6)

    def test_answers_are_remembered_by_the_ward_too(self):
        self.assertNotEqual(bossdanger.hero_key(self.hero_of()), bossdanger.hero_key(self.hero_of(20)))

    def test_the_desk_hands_it_over(self):
        """Итоги «Крафта» (Desk.totals): число барьера и пометка idle — от модели героя до запаса у босса."""
        wand = (text('Жезлы', 'Увядший жезл', PAST), 'Wand')
        rows = [(hat(props=[ES % 47, WARD % 56]), 'Helmet')]
        for more, want in ((), 863), ((wand,), 807):                                # 760 + 47 + 56 и 760 + 47
            desk = craftdesk.Desk.__new__(craftdesk.Desk)
            desk.cat, desk.hero, desk._tot = self.cat, self.hero(), None
            desk.pairs = lambda swap=None: ()
            desk.hero_totals = lambda _pairs, rows=rows + list(more): self.totals(*rows)
            desk.reserve = lambda lims=None: {}
            self.assertEqual(bossdanger.hero_of(*desk.totals())['pool'], want)



NOVA, FALL, INFUSION = 'Кольцо льда (Ice Nova)', 'Падение небес (Skyfall)', 'Рунное насыщение (Runic Infusion)'
LINES = 'Силовые линии (Leylines)'
STEPS = [{'id': 'a', 'zone': 'G1_1', 'name': 'Берег', 'act': 1}, {'id': 'b', 'zone': 'G1_2', 'name': 'Роща', 'act': 1}]
SKILLS = [{'id': 'nova', 'kind': 'skill', 'title': NOVA, 'need': 'a'}, {'id': 'fall', 'kind': 'skill', 'title': FALL, 'need': 'a'},
          {'id': 'lines', 'kind': 'skill', 'title': LINES, 'need': 'a'},
          {'id': 'infusion', 'kind': 'support', 'title': INFUSION, 'for': 'nova', 'need': 'a'}]


class SpentTest(Case):
    """Барьер, который герой тратит сам: к удару его может не быть. В запас у боссов он не идёт, остальные числа — прежние."""

    def spent(self, *done, grants=None, nodes=(), item_skills=()):
        """Что тратит герой, у которого отмечены цели done."""
        plan, problems = core.norm_plan(gamedata.with_facts(self.cat, {'title': 'проба', 'steps': STEPS, 'goals': [dict(g) for g in SKILLS]}), self.cat)
        self.assertEqual(problems, [])
        run = core.Run('r', 100)
        run.events = [{'type': 'zone', 'ts': 100, 'code': 'G1_1', 'level': 1, 'name': 'Берег', 'seed': 1}]
        run.marks = [{'goal': g, 'status': 2, 'ts': 150} for g in done]
        view = dict(core.derive(plan, run, 1000), itemSkills=list(item_skills))
        return heroinput.spent(self.cat, self.cat['gems'], view, dict(plan, ascGrants=grants or {}), nodes)

    def test_a_skill_or_a_support_with_a_price_in_ward(self):
        """«Падение небес» платит барьером само, «Рунное насыщение» — 20% максимума за применение поддержанного умения, «Силовые линии»
        истощают его, пока герой на них стоит. Чего герой ещё не взял, то барьера не тратит."""
        self.assertEqual([self.spent(), self.spent('nova'), self.spent('fall'), self.spent('nova', 'infusion'), self.spent('lines')],
                         [set(), set(), {'ward'}, {'ward'}, {'ward'}])

    def test_skills_of_the_tree_and_of_worn_items(self):
        """Умение узла Восхождения и умение надетого предмета с вставленной поддержкой — тоже умения героя."""
        self.assertEqual(self.spent(grants={'n': {'skill': 'Conductive Runes'}}, nodes=['n']), {'ward'})
        self.assertEqual(self.spent(grants={'n': {'skill': 'Conductive Runes'}}), set())
        row = {'skill': 'Ice Nova', 'title': NOVA, 'level': 3, 'slot': 'weapon', 'supports': []}
        self.assertEqual([self.spent(item_skills=[row]), self.spent(item_skills=[dict(row, supports=[INFUSION])])], [set(), {'ward'}])

    def test_the_number_stays(self):
        """Барьер героя — те же 56: в окне персонажа максимум прежний. Пометка — отдельно от барьера, который урон обходит."""
        rows = [(self.p(hat(props=[WARD % 56])), 'Helmet')]
        for spent, flag in (((), None), (('ward',), True)):
            t = heromodel.totals(self.cat, heromodel.context(self.cat, {}, [], [], level=62, spent=spent), rows)['ward']
            self.assertEqual((t['total'], t.get('spent'), t.get('idle')), (56, flag, None))

    def test_the_forge_of_the_infiltrator(self):
        """Узел «Кузня Кадигана» даёт барьер и умение на выбор: три из четырёх барьер тратят, а какое взято, журнал игры не пишет. Число —
        прежнее: 200 брони и 100 энергощита дают 200 / 5 + 2 × 100 / 5 = 80, — но в запас оно не идёт."""
        got = self.totals((vest(props=['Броня: 200', ES % 100]), 'Body Armour'), nodes=[FORGE])
        self.assertEqual((got['ward']['total'], got['ward'].get('spent'), got['ward'].get('idle')), (80, True, None))

    def test_a_line_of_the_weapon(self):
        """«Атаки расходуют 5% …» (руна оружия и свойство уникального предмета): 5 — это трата, а не барьер."""
        club = text('Одноручные булавы', 'Деревянная дубинка', SPEND)
        self.assertEqual(self.p(club)['stats'].get('ward', 0), 0)
        t = self.totals((hat(props=[WARD % 56]), 'Helmet'), (club, 'Mace'))['ward']
        self.assertEqual((t['total'], t.get('spent'), t.get('idle')), (56, True, None))

    def desk(self, *rows, spent=()):
        d = craftdesk.Desk.__new__(craftdesk.Desk)
        d.cat, d.hero, d._tot = self.cat, heromodel.context(self.cat, {}, [], [], level=62, spent=spent), None
        d.pairs = lambda swap=None: [(self.p(x), cls) for x, cls in rows]
        d.hero_totals = lambda pairs: heromodel.totals(self.cat, d.hero, pairs)
        d.reserve = lambda lims=None: {}
        return d

    def test_the_pool_does_not_count_it(self):
        """760 здоровья + 47 энергощита + 56 барьера = 863; с умением или строкой оружия, что тратит барьер, — 807."""
        helm, club = (hat(props=[ES % 47, WARD % 56]), 'Helmet'), (text('Одноручные булавы', 'Деревянная дубинка', SPEND), 'Mace')
        got = [bossdanger.hero_of(*d.totals()) for d in (self.desk(helm), self.desk(helm, spent=('ward',)), self.desk(helm, club))]
        self.assertEqual([(h['ward'], h['pool']) for h in got], [(56, 863), (0, 807), (0, 807)])


@unittest.skipIf(CAT is None, 'каталога данных игры нет')
class SpentServerTest(unittest.TestCase):
    """Тот же путь целиком: план, забег, надетый шлем и отметки — до запаса на странице боссов."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def app(self, slot, cls):
        """Программа на своём журнале и плане с одним слотом; номер папки — свой у каждого пуска."""
        root = Path(self.tmp.name) / str(len(os.listdir(self.tmp.name)))
        root.mkdir()
        (root / 'Client.txt').write_text(
            '2026/11/11 20:00:00 1 a [DEBUG Client 1] Generating level 1 area "G1_1" with seed 1\n'
            '2026/11/11 20:00:00 1 a [INFO Client 1] [SCENE] Set Source [Берег]\n', encoding='utf-8')
        (root / 'plan.json').write_text(json.dumps({
            'title': 'проба', 'steps': STEPS, 'slots': [{'id': slot, 'name': 'Слот', 'wear': [{'classes': [cls]}]}],
            'stats': {'order': ['es', 'life'], 'min': {}}, 'goals': SKILLS}, ensure_ascii=False), encoding='utf-8')
        app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs', catalog_dir=Path(HERE).parent / 'catalog' / 'data')
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        return app

    def pool(self, *done):
        app = self.app('helmet', 'Helmet')
        with app.cond:
            app.run.worn['helmet/'] = {'item': itemcopy.identify(app.catalog, itemcopy.parse(hat(props=[ES % 47, WARD % 56]))), 'at': 100.0}
            app.run.marks += [{'goal': g, 'status': 2, 'ts': 150} for g in done]
            app.state_version += 1
            hero = app.view('ru')['bz']['hero']
        return hero['pool'] - hero['life'], hero['es'], hero['ward']

    def test_the_window_says_the_line_of_the_item(self):
        """Строка оружия о трате — в «не в счёт» словами игры: её 5% — не прибавка к барьеру."""
        app, line = self.app('weapon', 'One Hand Mace'), SPEND.replace(' (rune)', '')
        item = itemcopy.identify(app.catalog, itemcopy.parse(text('Одноручные булавы', 'Деревянная дубинка', line)))
        self.assertEqual([(o['kind'], str(o['text'])) for o in app._offs(item, {}, [], 'ru')[0]], [('text', 'не в счёт: ' + line)])

    def test_the_boss_page(self):
        """Шлем: 47 энергощита и 56 барьера. Запас сверх здоровья — 103, а с умением, что платит барьером, — 47."""
        self.assertEqual([self.pool('nova'), self.pool('fall'), self.pool('nova', 'infusion')], [(103, 47, 56), (47, 47, 0), (47, 47, 0)])


if __name__ == '__main__':
    unittest.main()
