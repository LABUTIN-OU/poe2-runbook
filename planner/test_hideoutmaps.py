# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Зоны, где убежище ещё отвоёвывают (коды «MapHideout…_Claimable»; слова игры: «Area can be claimed as a Hideout when cleared»): там
бой, а город — само убежище. Десять таких зон — карты атласа. Одиннадцатая, «Убежище на берегу» (Shoreline Hideout), стоит в четвёртом
акте: код у неё, как у карты, а карт у героя ещё нет. Герой входит в зоны строками лога, как их пишет игра.

Запуск: python -X utf8 -m unittest planner.test_hideoutmaps"""
import copy
import gzip
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bossdanger  # noqa: E402
import buildcheck  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402
import landmarks  # noqa: E402
import review  # noqa: E402
import server  # noqa: E402
import test_craftdesk  # noqa: E402
from test_bossview import Desk, WEAK  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA, KNOW = ROOT / 'catalog' / 'data', ROOT / 'knowledge'
SHORE = 'MapHideoutShoreline_Claimable'
CHAR_SCREEN = '[SCENE] Set Source [(unknown)]'
PLAN = {
    'title': 'Проба', 'slots': [{'id': 'weapon', 'name': 'Оружие'}],
    'steps': [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
              {'id': 'caverns', 'zone': 'G4_3_2', 'name': 'Поющие пещеры'},
              {'id': 'prison', 'zone': 'G4_5_1', 'name': 'Заброшенная тюрьма'},
              {'id': 'refuge', 'zone': 'G_Endgame_Town', 'name': 'Выход на карты'},
              {'id': 'maps-65', 'level': 65, 'name': 'Карты 1–5'},
              {'id': 'maps-70', 'level': 70, 'name': 'Карты 6–10'}],
    'goals': [{'id': 'claim', 'title': 'Убежище на берегу (Shoreline Hideout)', 'need': 'caverns'}],
}
# тот же маршрут, как его даёт шаблон кампании: берег — «ещё зона» «Поющих пещер»
WITH_SHORE = dict(PLAN, steps=[dict(s, also=[SHORE]) if s['id'] == 'caverns' else s for s in PLAN['steps']])


def ln(sec, text):
    return '2026/11/11 %02d:%02d:%02d 1 a [INFO Client 1] %s\n' % (sec // 3600, sec // 60 % 60, sec % 60, text)


class RuleTest(unittest.TestCase):
    """Сами правила — по всем зонам текущего каталога."""

    def setUp(self):
        self.cat = gamedata.load(DATA)
        if self.cat is None:
            self.skipTest('нет каталога (catalog/data)')
        self.areas = self.cat['areas']

    def test_hideout_to_claim_is_a_fight(self):
        """Убежище, которое ещё отвоёвывают, — бой; отвоёванное — город. Правило одно на обоих, кто его спрашивает."""
        claim = {c for c in self.areas if c.endswith('_Claimable')}
        self.assertGreaterEqual(len(claim), 11)
        self.assertIn(SHORE, claim)
        homes = {c for c in self.areas if 'hideout' in c.lower()} - claim
        self.assertLessEqual({'HideoutShoreline', 'HideoutFelled', 'PersonalHideout', 'GuildHideout__', 'PlayerAtlasHideout'}, homes)
        for town in (core.is_town, lambda c: bool(gamedata.RE_TOWN.search(c))):
            self.assertEqual([c for c in sorted(claim) if town(c)], [])
            self.assertEqual([c for c in sorted(homes) if not town(c)], [])
        self.assertEqual([c for c in sorted(claim) if c in gamedata.special_zones(self.cat)], [])

    def test_campaign_zone_with_the_code_of_a_map(self):
        """Код карты («Map…») открывает атлас и этапы карт. Каждая такая зона каталога стоит за городом карт, кроме названных в
        gamedata.CAMPAIGN_MAPS: они — зоны кампании, и место в сюжете у них — место города, из которого в них входят. Новая зона
        кампании с кодом карты (обновление игры) — сюда же, иначе атлас откроется посреди кампании."""
        home = 'G_Endgame_Town'
        self.assertEqual([c for c, a in sorted(self.areas.items()) if core.is_endgame(c) and c != home and a.get('parent') != home], [])
        self.assertIn(SHORE, gamedata.CAMPAIGN_MAPS)
        for code, town in gamedata.CAMPAIGN_MAPS.items():
            self.assertEqual((self.areas[code]['parent'], self.areas[code]['links']), (town, [town]), code)
            self.assertFalse(core.is_endgame(code))
            self.assertEqual((str(core.act_of(code)), core.act_rank(code)), (str(core.act_of(town)), core.act_rank(town)))
        self.assertEqual((str(core.act_of(SHORE)), core.act_rank(SHORE)), ('Акт 4', 4))
        # шаг плана с такой зоной — шаг четвёртого акта: ни атласа, ни раздела «Карты» он не открывает
        steps = [{'id': 'a', 'zone': 'G4_3_2'}, {'id': 'b', 'zone': SHORE}, {'id': 'c', 'zone': 'G4_5_1'}]
        self.assertIsNone(core.endgame_from(steps))
        self.assertEqual([str(x) for x in core.step_acts(steps)], ['Акт 4'] * 3)
        # карты атласа, где отвоёвывают убежище, — карты, как и были
        self.assertEqual((str(core.act_of('MapHideoutFelled_Claimable')), core.endgame_from([{'zone': 'MapHideoutFelled_Claimable'}])),
                         ('Карты', 0))

    def test_editor_knows_the_same(self):
        """Редактор считает разделы маршрута сам (admin.html: actOf, actRank, stepList) — по той же записи, что программа."""
        page = (Path(__file__).resolve().parent / 'static' / 'admin.html').read_text(encoding='utf-8')
        got = re.search(r'const CAMPAIGN_MAPS = new Map\(\[(.*?)\]\);', page)
        self.assertIsNotNone(got)
        self.assertEqual(dict(re.findall(r"\['(\w+)', '(\w+)'\]", got.group(1))), gamedata.CAMPAIGN_MAPS)

    def test_resistance_penalty(self):
        """Штраф сопротивлений — по самому дальнему месту: убежище четвёртого акта — ещё не карты."""
        go = lambda *codes: herostats.res_penalty([{'type': 'zone', 'code': c, 'level': self.areas[c]['level']} for c in codes])      # noqa: E731
        self.assertEqual((go('G4_3_2', 'G4_town'), go('G4_3_2', 'G4_town', SHORE)), (30, 30))
        self.assertEqual((go(SHORE, 'MapHideoutFelled_Claimable'), go('G4_3_2', 'MapRugosa')), (60, 60))


class LogTest(unittest.TestCase):
    """Герой идёт по зонам строками лога."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.areas = (gamedata.load(DATA) or {}).get('areas') or {}
        if SHORE not in self.areas:
            self.skipTest('в каталоге нет зон, где отвоёвывают убежище')

    def tearDown(self):
        self.tmp.cleanup()

    def start(self, plan=PLAN):
        """Программа на текущем каталоге; герой начал игру и вошёл в «Поющие пещеры»."""
        log = self.root / 'Client.txt'
        (self.root / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        self.clock, self.seed = 10 * 3600, 0
        log.write_text('', encoding='utf-8')
        self.log = log
        self.write(('G1_1', 1, 1), ('G4_3_2', 47, 9))
        app = server.App(log, self.root / 'plan.json', self.root / 'runs', catalog_dir=DATA)
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        app._desk_args['ru'] = ('stub',)
        app.desk_for = lambda lang: Desk(WEAK)
        self.app = app

    def write(self, *zones):
        """Строки лога: герой вошёл в зону и пробыл в ней столько минут — [(код, уровень, минут)]."""
        with open(self.log, 'a', encoding='utf-8') as f:
            for code, level, minutes in zones:
                self.seed += 1
                f.write(ln(self.clock, 'Generating level %d area "%s" with seed %d' % (level, code, self.seed)).replace('INFO', 'DEBUG')
                        + ln(self.clock, '[SCENE] Set Source [%s]' % self.areas[code]['name']))
                self.clock += minutes * 60

    def go(self, *zones):
        """Герой пошёл дальше, в зоны zones; страница «Игра» — с последней из них."""
        self.write(*zones)
        with self.app.cond:
            self.app.poll_log()
            return self.app.view()

    def spent(self):
        """Герой вышел к списку героев; время его шагов: {шаг: (в зонах, в городе, вне маршрута)} в минутах."""
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(ln(self.clock, CHAR_SCREEN))
        with self.app.cond:
            self.app.poll_log()
            hero = self.app.review_view()['hero']
        return {s['id']: (s['z'] / 60, s['t'] / 60, s['o'] / 60) for s in hero['steps']}

    def test_every_hideout_to_claim(self):
        """Каждая такая зона — бой: герой в ней не в городе, опыт — по её уровню. Отвоевал и вошёл в само убежище — город, а опыт
        остаётся по последнему бою. Прежде опыт показывался по прошлой карте."""
        self.start()
        claim = sorted(c for c in self.areas if c.endswith('_Claimable'))
        self.assertGreaterEqual(len(claim), 11)
        bad = []
        for n, code in enumerate(claim):
            level = 46 if code == SHORE else 66 + n
            v = self.go(('MapRugosa', 65, 1), (code, level, 1))
            if (v['zone']['code'], v['zone']['town'], v['xp']['zone']) != (code, False, level):
                bad.append((code, v['zone']['town'], v['xp']['zone']))
            home = code[len('Map'):-len('_Claimable')]
            if home in self.areas:
                v = self.go((home, 65, 1))
                self.assertEqual((v['zone']['town'], v['xp']['zone']), (True, level), home)
        self.assertEqual(bad, [])

    def test_time_of_a_map(self):
        """Время на карте, где отвоёвывают убежище, — время этапа карт; в отвоёванном убежище — город."""
        self.start()
        self.go(('G_Endgame_Town', 65, 2), ('MapRugosa', 65, 6), ('G_Endgame_Town', 65, 1), ('MapHideoutFelled_Claimable', 66, 5),
                ('HideoutFelled', 65, 3))
        self.assertEqual(self.spent()['maps-65'], (11, 4, 0))

    def test_stage_tier_and_levels(self):
        """Такая карта — карта своего тира: открывает этап по уровню, даёт тир счётчику опыта, «Боссам карт», проверке фильтра и
        уровню вещей, что падают."""
        self.start()
        v = self.go(('G_Endgame_Town', 65, 1), ('MapRugosa', 65, 5))
        self.assertEqual((v['step']['id'], v['xp']['tier'], v['bz']['tiers']['maps-65']['tier'], v['filter']['level']), ('maps-65', 1, 1, 65))
        v = self.go(('G_Endgame_Town', 65, 1), ('MapHideoutCanal_Claimable', 72, 5))
        self.assertEqual((v['step']['id'], v['onStep'], v['beyond']), ('maps-70', True, False))
        self.assertEqual((v['xp']['maps'], v['xp']['tier'], v['xp']['next']['tier']), (True, 8, 9))
        self.assertEqual((v['bz']['tiers']['maps-70']['tier'], v['filter']['level']), (8, 72))
        self.assertEqual(gamedata.drop_level(self.app.run.events, self.app.special_zones), 72)
        # в убежище — всё то же по последней карте: в город ходят между картами
        v = self.go(('HideoutCanal', 65, 1))
        self.assertEqual((v['step']['id'], v['xp']['tier'], v['bz']['tiers']['maps-70']['tier'], v['filter']['level']), ('maps-70', 8, 8, 72))
        self.assertEqual(gamedata.drop_level(self.app.run.events, self.app.special_zones), 72)

    def test_pause_and_the_abyss_inside(self):
        """Бой снимает паузу, а Глубины бездны на такой карте — часть её, а не прошлой карты."""
        self.start()
        self.go(('G_Endgame_Town', 65, 1), ('MapRugosa', 65, 5), ('G_Endgame_Town', 65, 1))
        with self.app.cond:
            self.app.run.hold = [{'ts': core.line_ts(ln(self.clock - 30, '')), 'on': True}]
        self.assertTrue(self.app.view()['run']['held'])
        v = self.go(('MapHideoutPrison_Claimable', 67, 5))
        self.assertFalse(v['run']['held'])
        v = self.go(('Abyss_Depths2', 68, 2))
        self.assertEqual((v['zone']['code'], v['zone']['side']), ('MapHideoutPrison_Claimable', 'Abyss_Depths2'))

    def test_shoreline_in_the_campaign(self):
        """«Убежище на берегу» отвоёвывают в четвёртом акте: бой на своём уровне, а карт у героя ещё нет — ни атласа, ни счётчика
        опыта карт, ни этапа карт, ни части «Карты» в «Разборе». Зона — тупик из города: шаг остаётся на странице, как бы план
        её ни обошёл."""
        self.start()
        was = self.go(('G4_town', 53, 1))
        v = self.go((SHORE, 46, 4))
        self.assertEqual((v['zone']['town'], v['fieldZone'], v['filter']['level']), (False, 'Убежище на берегу', 46))
        self.assertEqual((v['xp']['maps'], v['xp']['zone'], v['xp']['off']), (False, 46, False))
        self.assertEqual((v['step']['id'], v['beyond'], v['onStep']), (was['step']['id'], False, False))
        self.assertEqual([g['urgency'] for g in v['step']['goals']], [g['urgency'] for g in was['step']['goals']])
        self.assertEqual(v['bz']['tiers'], {})
        self.assertIsNone(review.maps_at(self.app.run.events, 10 ** 12))
        self.assertEqual(herostats.res_penalty(self.app.run.events), 30)
        self.assertEqual(gamedata.drop_level(self.app.run.events, self.app.special_zones), 47)
        # отвоевал и вернулся в город: врагов в той зоне больше нет — за опытом туда не зовут
        v = self.go(('HideoutShoreline', 65, 2), ('G4_town', 53, 1))
        self.assertEqual((v['step']['id'], v['beyond'], v['xp']['maps']), ('caverns', False, False))
        self.assertEqual((v['xp']['best']['name'], v['xp']['best']['level']), ('Поющие пещеры', 47))
        # следующая зона плана — следующий шаг
        v = self.go(('G4_5_1', 47, 3))
        self.assertEqual((v['step']['id'], v['onStep'], v['xp']['maps']), ('prison', True, False))
        self.assertEqual(self.spent(), {'riverbank': (1, 0, 0), 'caverns': (9, 4, 4), 'prison': (3, 0, 0)})

    def test_shoreline_from_the_maps(self):
        """Вернулся за ним с карт: тир «Боссов карт» и этап — по последней карте, а не по зоне 46-го уровня."""
        self.start()
        self.go(('G_Endgame_Town', 65, 1), ('MapRugosa', 72, 5), ('G4_town', 53, 1))
        v = self.go((SHORE, 46, 4))
        self.assertEqual((v['step']['id'], v['zone']['town'], v['bz']['tiers']['maps-70']['tier']), ('maps-70', False, 8))
        self.assertEqual((v['xp']['maps'], v['xp']['zone'], v['xp']['tier'], v['xp']['next']), (True, 46, None, None))

    def test_shoreline_is_a_zone_of_its_step(self):
        """По шаблону кампании берег — зона «Поющих пещер»: герой там на шаге, и время его — время шага, а не «вне маршрута». Вернулся
        за ним позже — шаг на странице прежний, а время всё равно у «Поющих пещер»: ни шаг героя, ни этап карт оно не растит."""
        self.start(WITH_SHORE)
        v = self.go(('G4_town', 53, 1), (SHORE, 46, 4))
        self.assertEqual((v['step']['id'], v['onStep'], v['beyond'], v['xp']['maps']), ('caverns', True, False, False))
        v = self.go(('HideoutShoreline', 65, 2), ('G4_town', 53, 1))
        self.assertEqual((v['xp']['best']['name'], v['xp']['best']['level']), ('Поющие пещеры', 47))
        v = self.go(('G4_5_1', 47, 3), ('G4_town', 53, 1), (SHORE, 46, 5))
        self.assertEqual((v['step']['id'], v['onStep'], v['pending']), ('prison', False, None))
        v = self.go(('G4_town', 53, 1), ('G_Endgame_Town', 65, 1), ('MapRugosa', 65, 6), ('G4_town', 53, 1), (SHORE, 46, 5))
        self.assertEqual((v['step']['id'], v['pending'], v['bz']['tiers']['maps-65']['tier']), ('maps-65', None, 1))
        got = self.spent()
        self.assertEqual({k: got[k][0] for k in got}, {'riverbank': 1, 'caverns': 9 + 4 + 5 + 5, 'prison': 3, 'refuge': 1, 'maps-65': 6})
        self.assertEqual([got[k][2] for k in got], [0] * 5)

    def test_a_glance_at_the_next_step(self):
        """Заглянул в зону следующего шага и пошёл к Анге: шаг снова «Поющие пещеры» — как с любой зоной шага, в которую вернулись.
        Вошёл в следующую зону опять — следующий шаг, ничего не потеряно."""
        self.start(WITH_SHORE)
        self.assertEqual(self.go(('G4_5_1', 47, 0))['step']['id'], 'prison')
        v = self.go(('G4_town', 53, 1), (SHORE, 46, 4))
        self.assertEqual((v['step']['id'], v['onStep'], v['pending']), ('caverns', True, None))
        v = self.go(('G4_town', 53, 1), ('G4_5_1', 47, 3))
        self.assertEqual((v['step']['id'], v['onStep']), ('prison', True))

    def test_the_goal_says_where_to_go(self):
        """Цель стоит на «Поющих пещерах», а идти за ней — к Анге в Кингсмарш: это стоит в самом названии после двоеточия, и список поверх
        игры показывает его справа. Берег игра открывает, когда Диамора убита: до того цель называет и её."""
        marks = landmarks.load(KNOW / 'landmarks.json')[0]
        goals = [{'id': i, 'need': 'caverns'} for i in ('boss-diamora', 'camp-shoreline-hideout')]
        self.start(dict(WITH_SHORE, goals=landmarks.resolve(goals, marks)[0]))
        said = lambda v: next((str(g['title']), g['fact'] and str(g['fact'])) for g in v['step']['goals'] if g['id'] == 'camp-shoreline-hideout')    # noqa: E731
        name = 'Убежище на берегу (Shoreline Hideout): к Анге в Кингсмарш'
        self.assertEqual(said(self.go(('G4_town', 53, 1))), (name, 'сначала: %s' % marks['boss-diamora']['title']))
        with self.app.cond:
            self.app.run.marks.append({'ts': core.line_ts(ln(self.clock, '')), 'goal': 'boss-diamora', 'status': 2})
        self.assertEqual(said(self.go(('G4_town', 53, 1))), (name, None))


class TemplateTest(unittest.TestCase):
    """«Убежище на берегу» в шаблоне кампании и справочнике игры."""

    def setUp(self):
        self.cat = gamedata.load(DATA)
        if SHORE not in (self.cat or {}).get('areas') or {}:
            self.skipTest('в каталоге нет «Убежища на берегу»')
        self.steps = json.loads((KNOW / 'campaign.json').read_text(encoding='utf-8'))['steps']

    def test_every_other_step_is_kept(self):
        """Герой ушёл за берегом с любого другого шага — на полминуты или надолго, ещё там или уже вернулся: шаг тот же, и смены его
        программа не ждёт."""
        plan = core.norm_plan({'title': 'Проба', 'slots': [], 'steps': self.steps, 'goals': []})[0]
        zone = lambda ts, code, level: {'ts': ts, 'type': 'zone', 'code': code, 'level': level, 'name': code}         # noqa: E731
        self.assertEqual([s['id'] for s in plan['steps'] if SHORE in (s.get('also') or [])], ['caverns'])
        lost, seen = [], 0
        for s in plan['steps']:
            for stay in (30, 900) if s['id'] != 'caverns' else ():
                run = core.Run('1', 1)
                run.moves.append({'ts': 10, 'step': s['id']})
                run.events += [zone(20, 'G4_town', 53), zone(40, SHORE, 46)]
                for back in ([], [zone(40 + stay, 'G4_town', 53)]):
                    run.events += back
                    v = core.derive(plan, run, 40 + stay)
                    seen += 1
                    if (v['step']['id'], v['pending']) != (s['id'], None):
                        lost.append((s['id'], stay, bool(back), v['step']['id'], v['pending']))
        self.assertEqual(lost, [])
        self.assertEqual(seen, 4 * (len(plan['steps']) - 1))

    def test_an_optional_zone_leaves_no_doubt(self):
        """Проверка плана: берег необязателен, и герои, что туда не пошли, уровня шагов после «Поющих пещер» под сомнение не ставят
        (ошибка плана осталась бы «к сведению»): уровень у него один и не старше пройденного. Остальные зоны, где никто не был, —
        ставят, как и прежде: у острова уровень растёт с флагами, у испытания он от предмета-входа, у карты — от камня."""
        areas = self.cat['areas']
        been = {c: areas[c]['level'] for s in self.steps for c in [s.get('zone')] + list(s.get('also') or []) if c in areas and c != SHORE}
        reach = buildcheck.step_reach(self.cat, self.steps, been)
        self.assertEqual([s['id'] for s, (_top, sure) in zip(self.steps, reach) if not sure], [])
        self.assertEqual(reach, buildcheck.step_reach(self.cat, self.steps, dict(been, **{SHORE: areas[SHORE]['level']})))
        self.assertFalse(areas[SHORE].get('raise'))
        after = lambda code: buildcheck.step_reach(self.cat, [{'zone': 'G4_3_2'}, {'zone': code}], {'G4_3_2': 47})[1]     # noqa: E731
        self.assertEqual([after(c) for c in (SHORE, 'G4_1_1', 'Sanctum_1_Foyer_1', 'MapCrypt')], [(47, True), (47, False), (47, False), (65, False)])
        self.assertEqual(buildcheck.step_reach(self.cat, [{'zone': SHORE}], {}), [(46, False)])

    def test_the_place_in_every_language(self):
        """Куда идти, названо именами из таблиц игры: убежище и город — как их зовёт карта мира, Анге — как её зовут в городе."""
        rec = landmarks.load(KNOW / 'landmarks.json')[0]['camp-shoreline-hideout']
        dat = ROOT / 'catalog' / 'sources' / self.cat['version'] / 'dat'
        if not dat.is_dir():
            self.skipTest('нет исходных таблиц игры (catalog/sources)')
        table = lambda name: json.loads(gzip.decompress((dat / (name + '.json.gz')).read_bytes()).decode('utf-8'))['columns']            # noqa: E731
        people, places, pins = table('NPCs'), table('WorldAreas'), table('MapPins')
        who = people['Id'].index('Metadata/NPC/Four_Act4/AngeKingsmarch')
        # у французского клиента зона — «Repaire : Littoral», а метка на карте мира — «Repaire Littoral»: цель зовут словом карты
        shore, town = pins['Id'].index('G4_3_2_Hideout'), places['Id'].index(gamedata.CAMPAIGN_MAPS[SHORE])
        self.assertNotEqual(pins['Name']['fr'][shore], places['Name']['fr'][places['Id'].index(SHORE)])
        langs = [x['code'] for x in i18n.languages()]
        self.assertGreaterEqual(len(langs), 10)
        for lang in langs:
            said = rec['title'] if lang == i18n.SOURCE else i18n.Names(lang, self.cat, {}, gamedata.names_pack(self.cat, lang)).of(rec['title'])
            name, act = said.rsplit(': ', 1)
            self.assertTrue(name.startswith(pins['Name'][lang][shore]), (lang, said))
            self.assertIn(people['Name'][lang][who], act, lang)
            # предлог и окончание — от языка («Kral Yolu'nda»), сами имена — из таблиц
            self.assertIn(places['Name'][lang][town], act, lang)
            self.assertEqual(bool(i18n.CYR.search(act)), lang == i18n.SOURCE, lang)


class CraftTest(test_craftdesk.NewDeskCase):
    """«Крафт» называет, где искать базу и с какой зоны падает средство."""

    def test_no_bases_from_the_shore(self):
        """Берег зачищают один раз — за базами туда не зовут, как не зовёт за опытом «Лучше всего»: ни «ещё зоной» шага, ни своим шагом."""
        areas = self.cat['areas']
        if SHORE not in areas:
            self.skipTest('в каталоге нет «Убежища на берегу»')
        d = self.served()
        page = d.slot_base('ring')['page']
        own = [{'id': 'shore', 'zone': SHORE, 'name': 'Берег'}]
        for steps in (WITH_SHORE['steps'][:3], PLAN['steps'][:2] + own + PLAN['steps'][2:3]):
            d.plan = dict(d.plan, steps=copy.deepcopy(steps))
            d.levels = {c: areas[c]['level'] for c in ('G1_1', 'G4_3_2', 'G4_5_1', SHORE)}
            d.ilvl, d.pos, d._reach, d._catch = 47, len(steps) - 1, None, {}
            self.assertEqual([(c['code'], c['ok']) for c in d.spots(page, None, None, 1) if c['kind'] == 'zone'],
                             [('G4_3_2', True), ('G4_5_1', True)])
            d.pos = next(n for n, s in enumerate(steps) if SHORE in [s['zone']] + (s.get('also') or []))
            d.levels = {'G4_3_2': 45, 'G4_5_1': 47, SHORE: 46}
            self.assertEqual(d.zone_ahead(46), 'G4_5_1')


if __name__ == '__main__':
    unittest.main()
