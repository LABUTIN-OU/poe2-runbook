# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Опасность боссов в состоянии страницы «Игра» (server.App._boss_view): бой у босса шага, босс зоны вне плана, «Боссы
карт T<N>» на шаге карт, строка окна сравнения, страница босса на сайте. Числа героя — подставной Desk «Крафта».

Запуск: python -X utf8 -m unittest planner.test_bossview"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bossdanger  # noqa: E402
import gamedata  # noqa: E402
import pinned  # noqa: E402
import server  # noqa: E402

# числа боёв — на данных 0.5.5.10 (окно игры автора): каталог этой версии по её папке (pinned), нет её — пропуск
CATALOG = pinned.root(Path(__file__).resolve().parent.parent)
# боссы, которых до 1.0.1 в разделе не было (арена Севиры, храм Атзири, контент карт), — в текущем каталоге
NOW = Path(__file__).resolve().parent.parent / 'catalog' / 'data'


def area(t, level, code, name):
    return ('2026/11/11 %s 1 a [DEBUG Client 1] Generating level %d area "%s" with seed 1\n' % (t, level, code)
            + '2026/11/11 %s 1 a [INFO Client 1] [SCENE] Set Source [%s]\n' % (t, name))


PLAN = {
    'slots': [{'id': 'weapon', 'name': 'Оружие'}],
    'steps': [{'id': 'mine', 'zone': 'G2_10_2', 'name': 'Шахта Маудун'},
              {'id': 'tomb', 'zone': 'G1_9', 'name': 'Супружеская гробница'},
              {'id': 'maps-65', 'level': 65, 'name': 'Карты 1–5'},
              {'id': 'maps-70', 'level': 70, 'name': 'Карты 6–10'}],
    'goals': [{'id': 'boss-rudja', 'kind': 'boss', 'title': 'Руджа, инженер ужаса (Rudja, the Dread Engineer)', 'need': 'mine',
               'must': True},
              {'id': 'boss-asinia', 'kind': 'boss', 'title': 'Азиния (Asinia)', 'need': 'tomb', 'must': True},
              {'id': 'boss-unknown', 'kind': 'boss', 'title': 'Кто-то', 'need': 'tomb'}],
}


class Desk:
    """Числа героя — как у Desk «Крафта»: totals (со сменой предмета — swap). Средств «Крафта» блоку не нужно: совет «чем
    добрать» — дело «Крафта»."""

    def __init__(self, tot, swap=None):
        self.tot, self.swap_tot = tot, swap

    def totals(self, swap=None):
        tot = self.swap_tot if swap is not None and self.swap_tot else self.tot
        return dict(tot), {'res_fire': 75, 'res_cold': 75, 'res_lightning': 75, 'res_chaos': 75}

    def solve(self, lacks):
        raise AssertionError('блок боссов средств «Крафта» не ищет')

    def needs(self):
        raise AssertionError('блок боссов «Нужд» не считает')


WEAK = {'life': 956, 'es': 551, 'armour': 533, 'res_fire': 25, 'res_cold': 0, 'res_lightning': 52, 'res_chaos': 0}


class BossViewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.log, self.plan, self.runs = root / 'Client.txt', root / 'plan.json', root / 'runs'
        self.plan.write_text(json.dumps(PLAN, ensure_ascii=False), encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def start(self, log, desk=None, catalog=CATALOG):
        self.log.write_text(log, encoding='utf-8')
        if catalog is None:
            self.skipTest('нет каталога 0.5.5.10 (catalog/data/0.5.5.10)')
        app = server.App(self.log, self.plan, self.runs, catalog_dir=catalog)
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        if bossdanger.load(app.catalog) is None:
            self.skipTest('в каталоге нет файла ударов (catalog/build_bosses.py)')
        if desk is not None:
            app._desk_args['ru'] = ('stub',)
            app.desk_for = lambda lang: desk
        return app

    def test_boss_of_the_step(self):
        """У босса шага — бой: страница сайта, имя, уровень боя по логу, сколько ударов какого вида, у каждого удара — чем
        бьёт, защита босса (его сопротивления); ни ступени «как защититься», ни числа урона «по вам» (слова автора после 102:
        у боя одна задача — показать сложность и риск). Босса нет в расчёте — «данных об ударах
        нет» (None). Пара Дрейвен — Азиния до входа — худший уровень."""
        desk = Desk(WEAK)
        app = self.start(area('20:00:00', 18, 'G2_10_2', 'Шахта Маудун'), desk)
        with app.cond:
            v = app.view()
        bz = v['bz']
        self.assertEqual(bz['hero'], {'life': 956, 'es': 551, 'ward': 0, 'pool': 1507})
        x = bz['goals']['boss-rudja']
        self.assertEqual((x['key'], x['name'], x['level'], x['sites']), ('rudja', 'Руджа, инженер ужаса', 18,
                                                                          [{'key': 'rudja', 'name': 'Руджа, инженер ужаса'}]))
        self.assertIsNone(x.get('map'))
        d = x['danger']
        self.assertEqual((d['c'], d['m']), ({k: sum(1 for r in d['rows'] if r['cls'] == k) for k in bossdanger.KINDS},
                                            len(d['rows'])))
        self.assertIn(d['lv'], bossdanger.LEVELS)
        self.assertIsNone(bz['goals']['boss-unknown'])
        self.assertEqual(bz['goals']['boss-asinia']['level'], 9)
        self.assertEqual(bz['zone'], [])                 # босс зоны — уже босс шага
        # чем бьёт — у каждого удара, словами типов, больший вклад первым
        self.assertTrue(all(r['types'] and set(r['types']) <= set(bossdanger.TYPES) for r in d['rows']))
        self.assertEqual(d['rows'][0]['types'], ['physical', 'fire'])
        # Руджа против героя 61 уровня: ни «убьёт», ни «может убить» — ступени нет; сопротивления — как в данных игры
        self.assertEqual((d['lv'], d['c']), ('fair', {'one': 0, 'may': 0, 'safe': 10}))
        self.assertNotIn('lever', d)
        self.assertFalse(any('value' in r for r in d['rows']))
        self.assertEqual(d['resist'], [{'name': 'Руджа, инженер ужаса', 'res': {'cold': -30, 'fire': 90}}])
        self.assertIsInstance(d['resist'][0]['name'], server.i18n.Raw)
        self.assertNotIn('levers', d)

    def test_zone_boss_and_map_tier(self):
        """На карте вне плана — «Босс карты» с названием карты и тиром; на шаге карт — «Боссы карт T<N>»: тир карты, где
        герой; у шага, где героя нет, — младший тир шага."""
        app = self.start(area('20:00:00', 65, 'MapRugosa', 'Кораллы'), Desk(WEAK))
        with app.cond:
            app.move_to('maps-65')
            v = app.view()
        bz = v['bz']
        z = bz['zone'][0]
        self.assertEqual((z['key'], z['name'], z['level'], z['map']), ('syvora', 'Сивора, Дочь глубин', 65,
                                                                         {'name': 'Кораллы', 'tier': 1}))
        self.assertIs(z.get('goal'), True)               # на карте эндгейма босс — цель карты
        # виды, чем бьёт, защита босса; ступени «как защититься» нет — улучшаться герой идёт в «Крафт»
        d = z['danger']
        self.assertEqual((d['lv'], d['c']), ('deadly', {'one': 2, 'may': 2, 'safe': 3}))
        self.assertNotIn('lever', d)
        self.assertEqual([r['cls'] for r in d['rows']], ['one', 'one', 'may', 'may', 'safe', 'safe', 'safe'])
        self.assertEqual(d['rows'][0]['types'], ['cold', 'physical'])
        self.assertEqual(d['resist'], [{'name': 'Сивора, Дочь глубин', 'res': {'cold': 90, 'lightning': -15}}])
        self.assertEqual(z['sites'], [{'key': 'syvora', 'name': 'Сивора, Дочь глубин'}])
        t = bz['tiers']['maps-65']
        self.assertEqual((t['tier'], t['level']), (1, 65))
        self.assertRegex(t['sig'], '^[0-9a-f]{8}$')
        self.assertEqual((t['danger']['m'], t['danger']['lv'], t['danger']['c']), (85, 'deadly', {'one': 60, 'may': 21, 'safe': 4}))
        self.assertEqual((bz['tiers']['maps-70']['tier'], bz['tiers']['maps-70']['level']), (6, 70))
        # название значка «мощный босс карты» — из файла ударов на языке страницы (нет его там — строки нет)
        data = bossdanger.load(app.catalog)
        self.assertEqual(bz['powerful'], data.powerful[data.lang('ru')] if data.powerful else None)
        # как защититься от боссов тира — у тира нет (совет «чем добрать» — дело «Крафта»)
        self.assertFalse({'levers', 'all', 'allShow'} & set(t['danger']))
        # поиск: строка — карта; у одноимённых — биомы (названия игры), слагов боссов странице не нужно
        if data.biomes:
            creek = [x for x in t['danger']['maps'] if x['map'] == 'Ручей']
            self.assertEqual(sorted(tuple(x['biomes']) for x in creek),
                             [('Лес', 'Остров', 'Крепость Разлома'), ('Пустыня', 'Крепость Разлома')])
            self.assertTrue(all(isinstance(b, server.i18n.Raw) for x in creek for b in x['biomes']))
            self.assertFalse(any('keys' in x for x in t['danger']['maps']))
            # английские названия — для поиска по-английски; как и остальные имена, без перевода (Raw)
            self.assertEqual(sorted(x['mapEn'] for x in creek), ['Creek', 'Spring'])
            self.assertTrue(all(isinstance(x[k], server.i18n.Raw) for x in t['danger']['maps'] for k in ('mapEn', 'bossEn')))

    def test_campaign_zone_boss_is_no_goal(self):
        """Босс зоны кампании вне плана — только оценка боя для страницы программы: цели (goal) у него нет, и список
        поверх игры его не показывает. Слова автора 2026-12-08 о «Сгнившем друиде» в «Мрачных зарослях»: «в оверлее
        этого не должно быть это читается как цель»."""
        app = self.start(area('20:00:00', 6, 'G1_6', 'Мрачные заросли'), Desk(WEAK))
        with app.cond:
            v = app.view()
        z = v['bz']['zone']
        self.assertEqual([x['key'] for x in z], ['rotten-druid'])
        self.assertNotIn('goal', z[0])
        self.assertIsNone(z[0].get('map'))
        self.assertIsNotNone(z[0]['danger'])             # оценка для страницы программы осталась

    def test_pinnacle_arena_boss_is_a_goal(self):
        """Арена вершинного босса — тоже зона «Map…» атласа: её босс, как и босс карты, — цель (goal), хоть он и не
        из раздела карт («Босс зоны» на странице)."""
        app = self.start(area('20:00:00', 74, 'MapUberBoss_Monolith', 'Горящий монолит'), Desk(WEAK))
        with app.cond:
            v = app.view()
        z = v['bz']['zone']
        self.assertEqual([(x['key'], x.get('goal')) for x in z], [('arbiter-of-ash', True)])
        self.assertIsNone(z[0].get('map'))

    def now(self):
        """Программа на текущем каталоге, герой на карте; боссов 1.0.1 в нём нет — пропуск."""
        app = self.start(area('20:00:00', 65, 'MapRugosa', 'Кораллы'), Desk(WEAK), NOW)
        if 'sevira' not in bossdanger.load(app.catalog).bosses:
            self.skipTest('в текущем каталоге нет боссов 1.0.1')
        return app

    def rows_at(self, app, code, level):
        """Строки «Босс зоны», когда герой в зоне code."""
        v = dict(app.view(), zone={'code': code, 'level': level})
        app._boss_view(v, 'ru')
        return v['bz']['zone']

    def test_boss_of_a_conquerors_place(self):
        """Код карт и арен 1.0 — не всегда «Map…»: на арене Севиры и на картах завоевателей, экспедиции и Колонии улья босс —
        такая же цель, у босса карты — её название и тир. Правило — по расчёту: он ставит туда вершинного или босса карт."""
        app = self.now()
        with app.cond:
            z = self.rows_at(app, 'Conquerors_Castle_Vampire_Arena', 80)
            self.assertEqual([(x['key'], x['name'], x['level'], x.get('goal'), x.get('map')) for x in z],
                             [('sevira', 'Севира, суверен Сайласа', 80, True, None)])
            self.assertEqual((z[0]['danger']['m'], z[0]['sites']), (9, [{'key': 'sevira', 'name': 'Севира, суверен Сайласа'}]))
            for code in ('Conquerors_FaridunGates_Endgame', 'Conquerors_Castle_Karui', 'ExpeditionSubArea_UhtredBoss', 'ChayulaLeague_TowerBoss'):
                z = self.rows_at(app, code, 70)
                self.assertEqual([(x['level'], x.get('goal'), x['map']['tier']) for x in z], [(70, True, 6)], code)

    def test_the_repeated_fight_is_stronger(self):
        """На арене вершинного босса бой — на уровне, который назвал лог: первый (по заданию) и повторный — разные, и числа ударов свои.
        До 30.12.2026 программа и на 82 уровне показывала удары 74-го. Лог уровня не назвал — показан больший."""
        app = self.now()
        with app.cond:
            hits = {}
            for code, key, first, again in (('MapUberBoss_Monolith', 'arbiter-of-ash', 74, 82), ('BreachDomain_01', 'xesht', 79, 82),
                                            ('Conquerors_Castle_Vampire_Arena', 'sevira', 80, 81)):
                for level, want in ((first, first), (again, again), (None, again)):
                    (row,) = self.rows_at(app, code, level)
                    self.assertEqual((row['key'], row['level'], row.get('goal')), (key, want, True))
                    hits[key, level] = {r['key']: r['pct'] for r in row['danger']['rows']}
                self.assertEqual(hits[key, None], hits[key, again])
                self.assertEqual(set(hits[key, first]), set(hits[key, again]))
                pairs = [(p, hits[key, again][k]) for k, p in hits[key, first].items()]
                self.assertTrue(all(late >= early for early, late in pairs), key)         # проценты целые: удар в 1% и повторно — 1%
                self.assertGreater(max(late for _, late in pairs), max(early for early, _ in pairs), key)
            fire = [hits['arbiter-of-ash', level]['bullet-hell'] for level in (74, 82)]
            self.assertGreater(fire[1], 1.7 * fire[0])                                     # огонь растёт сильнее всего: 74 → 82 — в 1,8 раза

    def test_boss_the_zone_table_does_not_name(self):
        """Босс, которого таблица зон игры не называет, виден там, где стоит: второй босс зоны кампании, комнаты храма Атзири.
        Это не карта: цели (goal) нет, решает план."""
        app = self.now()
        with app.cond:
            z = self.rows_at(app, 'G2_5_2', 23)
            self.assertEqual([(x['key'], x.get('goal'), x.get('map')) for x in z][1:], [('iktab', None, None)])
            z = self.rows_at(app, 'IncursionTemple', 72)
            self.assertEqual((len(z), {x['level'] for x in z}, {x.get('goal') for x in z}), (14, {75}, {None}))
            self.assertIn('Атзири, Красная царица', [x['name'] for x in z])
            self.assertEqual(self.rows_at(app, 'G1_town', 1), [])

    def walk(self, *zones):
        """Герой прошёл зоны zones — [(код, уровень)] — по строкам лога, как их пишет игра: первая зона, до которой программа
        дошла чтением лога, и каждая следующая — новыми строками. Строки «Босс зоны» последней."""
        app = self.now()
        with app.cond:
            for n, (code, level) in enumerate(zones):
                with open(self.log, 'a', encoding='utf-8') as f:
                    f.write(area('20:%02d:00' % (n + 1), level, code, code))
                app.poll_log()
            return app, app.view()

    def test_level_of_a_boss_in_a_growing_zone(self):
        """Зона босса растёт по ходу сюжета. Герой в ней — бой на её уровне; ещё придёт — на том, с каким игра её создаст: по
        плану и по тому, где герой уже был; босс убит — на том, на котором бились. До 25.12.2026 удары таких боссов
        считались на младшем уровне: в «Гроте Титанов» 27 уровня — на 22-м."""
        route = [('badlands', 'G2_5_1'), ('pits', 'G2_5_2'), ('keth', 'G2_4_1'), ('city', 'G2_4_2'), ('shrines', 'G2_4_3'),
                 ('titans', 'G2_6'), ('grotto', 'G2_7'), ('deshar', 'G2_8'), ('asala', 'G6_2'), ('doryani', 'G6_3')]
        boss = {'boss-ekbab': 'pits', 'boss-kabala': 'keth', 'boss-azarian': 'shrines', 'boss-zalmarath': 'grotto',
                'boss-asala-the-divine-sekhema': 'asala', 'boss-doryani-the-prodigium': 'doryani'}
        self.plan.write_text(json.dumps(dict(PLAN, steps=[{'id': i, 'zone': z, 'name': i} for i, z in route], goals=[
            {'id': g, 'kind': 'boss', 'title': g, 'need': s} for g, s in boss.items()]), ensure_ascii=False), encoding='utf-8')

        if not (gamedata.load(NOW)['areas'].get('G2_7') or {}).get('raise'):
            self.skipTest('в текущем каталоге нет флагов зон')
        levels = lambda v: [v['bz']['goals'][g]['level'] for g in boss]      # noqa: E731
        # по плану: ямы первыми (22), Грот последним (27); третьего сна («Сон Тавакаи») в плане нет — был ли там герой,
        # неизвестно: +1
        self.assertEqual(levels(self.walk(('G2_5_1', 21))[1]), [22, 23, 25, 27, 62, 63])
        # свернул в Грот раньше ветки Кет: он сам — на уровне лога; ямы, где босс остался, и Кет — на два выше: в Гроте
        # герой был, и босса Грота он, уходя, убьёт
        aside = ('G2_5_1', 21), ('G2_5_2', 22), ('G2_6', 23), ('G2_7', 23)
        app, v = self.walk(*aside)
        self.assertEqual(levels(v)[:4], [24, 25, 27, 23])
        hits = bossdanger.load(app.catalog).bosses['zalmarath']['attacks']
        self.assertEqual({r['key'] for r in v['bz']['goals']['boss-zalmarath']['danger']['rows']}, {a['key'] for a in hits})
        # вернулся в ямы — их уровень снова из лога
        self.assertEqual(levels(self.walk(*aside, ('G2_5_2', 22))[1])[0], 22)
        # босс убит — уровень того боя, сколько бы зона ни выросла потом
        app, v = self.walk(('G2_5_1', 21), ('G2_5_2', 22), ('G2_4_1', 23), ('G2_4_2', 24))
        self.assertEqual(levels(v)[:2], [23, 23])
        with app.cond:
            app.mark('boss-ekbab', 2)
            self.assertEqual(levels(app.view())[:2], [22, 23])

    def test_zone_inside_another_has_bosses_of_its_own(self):
        """Для маршрута зона внутри другой — зона входа (core.placed), и блок показывал в храме Атзири босса карты, с которой
        туда вошли, а боссов самого храма — нет. Свои боссы такой зоны — на месте; от зоны входа остаётся только цель:
        босс карты. Уровень зоны внутри — свой, а босс карты и «Боссы карт T<N>» — на уровне карты."""
        rows = lambda v: [(x['key'], x['level'], x['zone'], x.get('goal')) for x in v['bz']['zone']]      # noqa: E731
        syvora = ('syvora', 70, 'MapRugosa', True)
        # с карты — через «Руины ваал» карт (IncursionHubEndgame), как в их логе: и там босс карты остаётся целью
        app, v = self.walk(('MapRugosa', 70), ('IncursionHubEndgame', 71))
        self.assertEqual((v['zone']['code'], v['zone']['side'], rows(v)), ('MapRugosa', 'IncursionHubEndgame', [syvora]))
        app, v = self.walk(('MapRugosa', 70), ('IncursionHubEndgame', 71), ('IncursionTemple', 71))
        self.assertEqual((v['zone']['code'], v['zone']['side'], v['zone']['level']), ('MapRugosa', 'IncursionTemple', 71))
        got = rows(v)
        temple = {s for s, b in bossdanger.load(app.catalog).bosses.items() if b['section'] == 'temple'}
        self.assertEqual((len(got), {x[0] for x in got[:-1]}, {x[1:] for x in got[:-1]}, got[-1]),
                         (15, temple, {(75, 'IncursionTemple', None)}, syvora))
        # арены Бездны: Тасгул и Вандрот — цели, как любой вершинный босс у себя
        for code, key in (('Abyss_Boss1', 'tasgul'), ('Abyss_Boss2', 'vandroth')):
            got = rows(self.walk(('MapRugosa', 70), ('Abyss_Depths2', 71), (code, 79))[1])
            self.assertEqual(got, [(key, 79, code, True), syvora])
        # своих боссов нет — боссы зоны входа, как и были
        app, v = self.walk(('MapRugosa', 70), ('Abyss_Depths2', 71))
        self.assertEqual(rows(v), [syvora])
        with app.cond:
            app.move_to('maps-70')
            tier = app.view()['bz']['tiers']['maps-70']
        self.assertEqual((tier['tier'], tier['level']), (6, 70))
        # вход из кампании: её босс вне плана — не цель, в храме его строки нет
        got = rows(self.walk(('G1_6', 6), ('IncursionHub', 6), ('IncursionTemple', 6))[1])
        self.assertEqual({x[2] for x in got}, {'IncursionTemple'})
        self.assertEqual([x[0] for x in rows(self.walk(('G1_6', 6), ('Abyss_Depths1', 6))[1])], ['rotten-druid'])

    def test_every_zone_shows_its_bosses_by_the_log(self):
        """Каждая зона, где стоит босс, показывает его, как бы программа ни числила саму зону: герой входит в неё с карты
        строками лога. Храм Атзири и арены Бездны программа считала картой, откуда вошли, а Симулякр обмана — городом
        (в коде зоны — «Town»): восемнадцать боссов раздела «Игра» не показывала нигде."""
        self.plan.write_text(json.dumps(dict(PLAN, goals=[]), ensure_ascii=False), encoding='utf-8')
        app = self.now()
        data, areas = bossdanger.load(app.catalog), app.catalog['areas']
        near = {c: set(data.zone_bosses(c, a.get('bosses'))) for c, a in areas.items()}
        near = {c: s for c, s in near.items() if s}
        self.assertGreater(len(near), 250)
        self.assertLessEqual({'IncursionTemple', 'Abyss_Boss1', 'Abyss_Boss2', 'Delirium_Act1Town', 'Delirium_Act1Town_Quest',
                              'Conquerors_Castle_Vampire_Arena'}, set(near))
        lost = {}
        for n, code in enumerate(sorted(near)):
            host, at = 'MapSteppe' if code == 'MapRugosa' else 'MapRugosa', lambda s: '21:%02d:%02d' % divmod(n * 10 + s, 60)  # noqa: E731,B023
            with open(self.log, 'a', encoding='utf-8') as f:
                f.write(area(at(0), 70, host, host) + area(at(5), areas[code]['level'], code, code))
            with app.cond:
                app.poll_log()
                zone = app.view()['bz']['zone']
            shown = {s for x in zone if x['zone'] == code for s in [x['key']] + [y['key'] for y in x['sites']]}
            if shown != near[code]:
                lost[code] = sorted(near[code] ^ shown)
        self.assertEqual(lost, {})

    def test_content_boss_in_the_search(self):
        """Босс контента карт — в том же поле «Карта или босс»: где — название контента и тир, без слова «карта» (content), у
        одноимённых строк — имя босса (twin). Страница узнаёт бой строки по её названию: в списке тира и в боях тира (/api/bz)
        названия те же и все разные."""
        app = self.now()
        with app.cond:
            app.move_to('maps-65')
            tier = app.view()['bz']['tiers']['maps-65']
            fights = app.bz_view('ru', 65)
        title = lambda r: (r['map'], tuple(r.get('biomes') or ()), r['boss'] if r.get('twin') else '')      # noqa: E731
        names = [title(m) for m in tier['danger']['maps']]
        self.assertEqual((len(names), len(set(names)), fights['sig']), (len(fights['maps']), len(names), tier['sig']))
        self.assertEqual(sorted(names), sorted(title(m) for m in fights['maps']))
        found = {title(m): m['fight'] for m in fights['maps']}
        colossus = found[('Маяки ваал', (), 'Царский колосс')]
        self.assertEqual((colossus['key'], colossus['level'], colossus['map']),
                         ('royal-colossus-map', 65, {'name': 'Маяки ваал', 'tier': 1, 'content': True}))
        self.assertEqual(found[('Бездна', (), '')]['key'], 'igrulog')
        self.assertEqual(sum(1 for f in found.values() if f['map'].get('content')), 16)
        row = next(m for m in tier['danger']['maps'] if m.get('twin'))
        self.assertTrue(all(isinstance(row[k], server.i18n.Raw) for k in ('map', 'boss')))
        self.assertTrue(all(isinstance(m['boss'], server.i18n.Raw) for m in fights['maps'] if m.get('twin')))

    def test_found_map_is_the_map_boss(self):
        """Карта, найденная в поле «Карта или босс» (bz_view, /api/bz), — тот же бой, что «Босс карты», когда герой на ней:
        у каждой зоны карт с боссами на уровнях T1 и T6 — те же уровень, счёт видов, удары (имя, единица, доля, «по вам»,
        вид, почему, чем бьёт), защита босса, кнопки сайта, карта и тир. Пара и тройка боссов одной карты — кнопка на каждого, с именем; у
        одноимённых карт («Ручей») — свои бои; признак счёта — тот же, что у тира в состоянии."""
        app = self.start(area('20:00:00', 65, 'MapRugosa', 'Кораллы'), Desk(WEAK))
        areas = app.catalog['areas']
        with app.cond:
            app.move_to('maps-65')
            v = app.view()
            self.assertEqual(app.bz_view('ru', 65)['sig'], v['bz']['tiers']['maps-65']['sig'])
            self.assertEqual(app.bz_view('ru', 70)['sig'], v['bz']['tiers']['maps-70']['sig'])
            self.assertEqual(app.bz_view('ru', None), {'sig': None})
            seen = 0
            for level in (65, 70):
                found = {}
                for m in app.bz_view('ru', level)['maps']:
                    found.setdefault((m['map'], frozenset(s['key'] for s in m['fight']['sites'])), []).append(m['fight'])
                for code in sorted(c for c, a in areas.items() if c.startswith('Map') and a.get('bosses')):
                    here = dict(v, zone={'code': code, 'level': level})
                    app._boss_view(here, 'ru')
                    for z in here['bz']['zone']:
                        if not z.get('map') or z['level'] != level:
                            continue
                        got = found.get((z['map']['name'], frozenset(s['key'] for s in z['sites'])))
                        self.assertTrue(got, (code, level))
                        f = got[0]
                        rows = lambda x: sorted((str(r['name']), str(r['unit']), r['pct'], r['cls'], r['why'],  # noqa: E731
                                                 r['a'], r['b'], tuple(r['types'])) for r in x['danger']['rows'])
                        for k in ('lv', 'c', 'm', 'top', 'chaos', 'resist'):
                            self.assertEqual(f['danger'][k], z['danger'][k], (code, level, k))
                        self.assertEqual(rows(f), rows(z), (code, level))
                        # имя и кнопки сайта — в том же порядке (пара одной карты — по порядку строки поиска)
                        self.assertEqual((f['key'], str(f['name']), f['level'], f['map'], f['sites']),
                                         (z['key'], str(z['name']), z['level'], z['map'], z['sites']))
                        seen += 1
            self.assertGreater(seen, 150)
            maps = app.bz_view('ru', 65)['maps']
        # пара и тройка одной карты — кнопка на каждого, с именем; одноимённые — свои бои
        self.assertTrue(any(len(m['fight']['sites']) == 2 for m in maps))
        self.assertEqual(max(len(m['fight']['sites']) for m in maps), 3)
        creek = [m for m in maps if m['map'] == 'Ручей']
        self.assertEqual(len(creek), 2)
        self.assertNotEqual(creek[0]['fight']['sites'], creek[1]['fight']['sites'])
        self.assertTrue(all(m['fight']['map']['name'] == m['map'] for m in maps))

    def test_comparison_row_on_a_maps_step(self):
        """Окно сравнения на шаге карт: строка тира — только когда с предметом счёт видов другой (сколько боссов «убьёт»,
        сколько только «может убить»)."""
        desk = Desk(WEAK, swap=dict(WEAK, es=WEAK['es'] + 3000))
        app = self.start(area('20:00:00', 65, 'MapRugosa', 'Кораллы'), desk)
        with app.cond:
            app.move_to('maps-65')
            v = app.view()
            app.copied = {'identified': True}
            v['copy'] = {'rows': [{'row': 'r', 'st': {'lines': []}, 'key': 'body/', 'verdict': 'better'},
                                  {'row': 'w', 'st': {'lines': []}, 'key': 'ring1/', 'verdict': 'worn'}]}
            app._boss_view(v, 'ru')
        row = v['copy']['rows'][0]['bz']
        self.assertEqual((row['tier'], row['total']), (1, 85))
        self.assertEqual((row['before'], row['after']), ({'one': 60, 'may': 21, 'safe': 4, 'risk': 84}, {'one': 13, 'may': 29, 'safe': 43, 'risk': 29}))
        self.assertNotIn('bz', v['copy']['rows'][1])
        desk.swap_tot = None                              # то же число — строки нет
        with app.cond:
            v['copy']['rows'][0].pop('bz')
            app._boss_view(v, 'ru')
        self.assertNotIn('bz', v['copy']['rows'][0])

    def test_no_hero_numbers(self):
        """Чисел героя нет — бой без счёта (страница: «данных об ударах нет»)."""
        app = self.start(area('20:00:00', 18, 'G2_10_2', 'Шахта Маудун'))
        app._desk_args.clear()
        with app.cond:
            v = app.view()
            app._desk_args.clear()
            app._boss_view(v, 'ru')
        self.assertIsNone(v['bz']['hero'])
        self.assertIsNone(v['bz']['goals']['boss-rudja']['danger'])

    def test_waystone_window(self):
        """Окно путевого камня (задание work/bestiary/TASK-waystone-2026-12-03.md) на камне и герое макета: свойства, что
        меняют удар, — по числам героя (ТЯЖЕЛО 5 вместо СМЕРТЕЛЬНО 12 по таблице), под ними — боссы карт T2 с камнем: «убьёт»
        у 57 из 85, только «может убить» — 25 (без камня 48 и 30); карты и удары — отдельно (way_json, тот же sig). Чисел
        героя нет — по таблице и почему; камень не опознан — боссов нет."""
        from test_waystone import MOCK_STONE
        desk = Desk({'life': 956, 'es': 854, 'armour': 627, 'res_fire': 26, 'res_cold': 28, 'res_lightning': 45, 'res_chaos': 0})
        app = self.start(area('20:00:00', 18, 'G2_10_2', 'Шахта Маудун'), desk)
        with app.cond:
            app.load_know()
            app.take_copy(MOCK_STONE, ts=100.0)
            w = app.view()['way']
            body = json.loads(app.way_json('ru'))
        self.assertEqual((w['verdict'], w['score'], w['by'], w['why']), ('hard', 5, 'hero', None))
        self.assertEqual([(r['pts'], (r['note'] or {}).get('k')) for r in w['rows']],
                         [(2, 'more'), (2, None), (1, 'more'), (0, 'more'), (0, None), (0, 'res')])
        bz = w['bz']
        self.assertEqual((bz['tier'], bz['level'], bz['c'], bz['m'], bz['c0'], bz['lv']),
                         (2, 66, {'one': 57, 'may': 25, 'safe': 3}, 85, {'one': 48, 'may': 30, 'safe': 7}, 'deadly'))
        self.assertEqual(bz['used'], ['MapMonsterDamageAsChaos', 'MapMonsterCritIncrease', 'MapMonstersElementalPenetration',
                                      'MapPlayerMaximumResists'])
        self.assertEqual(bz['hero'], {'life': 956, 'es': 854, 'ward': 0, 'pool': 1810})
        self.assertFalse({'biomes', 'groups'} & set(bz))                      # «Где безопаснее» — не в карточке камня
        # карты и удары: тот же счёт; у «Ручья» Тьерни «Удар по земле» — 117% с камнем, 91% без, «может убить» только
        # критом, физический и хаос камня; единица — словами сайта
        self.assertEqual(body['sig'], bz['sig'])
        creek = next(m for m in body['maps'] if m['map'] == 'Ручей' and 'Лес' in m.get('biomes', []))
        hit = body['hits'][creek['keys'][0]][0]
        self.assertEqual((hit['name'], round(hit['pct']), round(hit['pct0']), hit['cls'], hit['why'], hit['types'], hit['unit']),
                         ('Удар по земле', 117, 91, 'may', 'crit', ['physical', 'chaos'], ''))
        # счёт карты с камнем и без, защита босса (у Тьерни сопротивлений нет), ступени нет; «Открыть на сайте» —
        # у каждого босса карты
        self.assertEqual((creek['c'], creek['c0']), ({'one': 0, 'may': 1, 'safe': 7}, {'one': 0, 'may': 0, 'safe': 8}))
        self.assertNotIn('lever', creek)
        self.assertFalse(any('value' in r for rows in body['hits'].values() for r in rows))
        self.assertEqual(creek['resist'], [{'name': 'Тьерни Возненавидевший', 'res': {}}])
        self.assertEqual([s['key'] for s in creek['sites']], creek['keys'])
        self.assertTrue(all(s['name'] for m in body['maps'] for s in m['sites']))
        # чисел героя нет (модель «Крафта» не посчиталась: _boss_view вернул None) — очки по таблице, и почему; боссов нет
        with app.cond:
            w = app._way_view(app.view(), 'ru', None)
        self.assertEqual((w['verdict'], w['score'], w['by'], w['why'], w['bz']), ('deadly', 12, 'table', 'hero', None))
        # камень не опознан — свойства скрыты: ни очков по герою, ни боссов, ни «почему»
        with app.cond:
            app.take_copy(MOCK_STONE.replace('Уровень предмета: 66\n', 'Уровень предмета: 66\n--------\nНеопознано\n')
                          .split('Монстры наносят')[0] + '--------\n', ts=200.0)
            w = app.view()['way']
        self.assertEqual((w['bz'], w['why']), (None, None))

    def test_site_page_of_a_boss(self):
        """Страница босса на сайте — адрес собирает программа: слаг из файла ударов, язык страницы; английский — с
        ?lang=en; пустой ключ — список боссов; чужой ключ — отказ."""
        app = self.start(area('20:00:00', 18, 'G2_10_2', 'Шахта Маудун'))
        opened = []
        app.opener = lambda url: opened.append(url) or True
        self.assertTrue(app.open_boss('rudja', 'ru'))
        self.assertTrue(app.open_boss('rudja', 'en'))
        self.assertTrue(app.open_boss('', 'de'))
        self.assertFalse(app.open_boss('../../evil', 'ru'))
        self.assertFalse(app.open_boss(None, 'ru'))
        self.assertEqual(opened, ['https://poe2.labutin.gg/ru/bosses/rudja/', 'https://poe2.labutin.gg/bosses/rudja/?lang=en',
                                  'https://poe2.labutin.gg/de/bosses/'])


if __name__ == '__main__':
    unittest.main()
