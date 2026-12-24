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
import pinned  # noqa: E402
import server  # noqa: E402

# числа боёв — на данных 0.5.5.10 (окно игры автора): каталог этой версии по её папке (pinned), нет её — пропуск
CATALOG = pinned.root(Path(__file__).resolve().parent.parent)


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

    def start(self, log, desk=None):
        self.log.write_text(log, encoding='utf-8')
        if CATALOG is None:
            self.skipTest('нет каталога 0.5.5.10 (catalog/data/0.5.5.10)')
        app = server.App(self.log, self.plan, self.runs, catalog_dir=CATALOG)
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
        self.assertEqual(bz['hero'], {'life': 956, 'es': 551, 'pool': 1507})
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
        self.assertEqual((row['before'], row['after']), ({'one': 60, 'may': 21, 'safe': 4}, {'one': 13, 'may': 29, 'safe': 43}))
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
        self.assertEqual(bz['hero'], {'life': 956, 'es': 854, 'pool': 1810})
        self.assertFalse({'biomes', 'groups'} & set(bz))                      # «Где безопаснее» — не в карточке камня
        # карты и удары: тот же счёт; у «Ручья» Тьерни «Удар по земле» — 118% с камнем, 92% без, «может убить» только
        # критом, физический и хаос камня; единица — словами сайта
        self.assertEqual(body['sig'], bz['sig'])
        creek = next(m for m in body['maps'] if m['map'] == 'Ручей' and 'Лес' in m.get('biomes', []))
        hit = body['hits'][creek['keys'][0]][0]
        self.assertEqual((hit['name'], round(hit['pct']), round(hit['pct0']), hit['cls'], hit['why'], hit['types'], hit['unit']),
                         ('Удар по земле', 118, 92, 'may', 'crit', ['physical', 'chaos'], ''))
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
