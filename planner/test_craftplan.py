# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверка движка крафта (craftplan.py): точный счёт шансов, набор свойств, десять примеров на настоящем каталоге,
предмет из копии и порог цели, которого к сроку в игре не бывает (проверка билда). Режим «Крафт» и строка
окна сравнения — test_craftdesk.py.

Запуск: python -X utf8 -m unittest planner.test_craftplan"""
import itertools
import json
import math
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import craftplan  # noqa: E402
import gamedata  # noqa: E402
import i18n  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import server  # noqa: E402
import test_server  # noqa: E402

VERSION = '0.5.5.10'      # ответы примеров посчитаны по каталогу этой версии и выжимке весов poe2db
PAIR = re.compile(r' \([A-Z][^()]*\)')      # «Сфера царей (Regal Orb)»: английская половина названия
# Примеры подсессии крафта (work/craft/examples.json) с ответами её прототипа. Четыре числа прототип получал
# случайными пробами (1,4%, 40%, 40%, 8,8%); здесь стоят точные (1,3%, 39%, 39%, 8,7%).


def mod(mid, lvl, side, w, fams):
    return {'id': mid, 'lvl': lvl, 'side': side, 'w': w, 'fams': list(fams)}


def brute(mods, pred, draws, cap=None, used=None):
    """Тот же шанс «все не те» в лоб: перебором самих свойств, как их тянула бы игра."""
    used = used or {'P': 0, 'S': 0}
    live = [m for m in mods if cap is None or used[m['side']] < cap]
    total = sum(m['w'] for m in live)
    if draws == 0 or not live or total <= 0:
        return 1.0
    acc = 0.0
    for m in live:
        if pred(m):
            continue
        rest = [x for x in mods if not set(x['fams']) & set(m['fams'])]
        acc += m['w'] / total * brute(rest, pred, draws - 1, cap, dict(used, **{m['side']: used[m['side']] + 1}))
    return acc


class MathTest(unittest.TestCase):
    def test_chance_of_all_misses_is_exact(self):
        """«Хотя бы одно нужное среди нескольких» считается точно: выпавшее свойство убирает из набора всю свою
        группу, у сферы алхимии — не больше трёх свойств на сторону. Сверено с перебором в лоб."""
        mods = [mod('a1', 1, 'P', 1000, ['A']), mod('a2', 30, 'P', 400, ['A']), mod('a3', 60, 'P', 100, ['A']),
                mod('b1', 1, 'P', 800, ['B']), mod('c1', 1, 'P', 500, ['C']), mod('d1', 1, 'P', 300, ['D']),
                mod('ab', 20, 'P', 250, ['A', 'B']),                                   # гибрид: убирает обе группы
                mod('e1', 1, 'S', 900, ['E']), mod('e2', 40, 'S', 200, ['E']), mod('f1', 1, 'S', 700, ['F']),
                mod('g1', 1, 'S', 50, ['G']), mod('x', 1, 'S', 120, [])]               # без группы: не убирает и себя
        for name, pred in (('a3', lambda m: m['id'] == 'a3'), ('e', lambda m: m['id'] in ('e2', 'g1')),
                           ('нет', lambda m: False), ('все', lambda m: True)):
            for draws in (1, 2, 3, 4):
                for cap in (None, 3, 2, 1):
                    self.assertAlmostEqual(craftplan.all_miss(mods, pred, draws, cap), brute(mods, pred, draws, cap),
                                           places=12, msg='%s, свойств %d, на сторону %s' % (name, draws, cap))
        self.assertEqual(craftplan.all_miss([], lambda m: True, 3), 1.0)
        self.assertEqual(craftplan.all_miss(mods, lambda m: True, 0), 1.0)
        # одно свойство из набора: шанс — доля веса
        self.assertAlmostEqual(craftplan.chance(mods, lambda m: m['side'] == 'S'), 1970 / 5320)

    def test_pool_and_the_threshold_of_greater_orbs(self):
        """Набор: не выше уровня предмета, на своей стороне, без занятых групп и без нулевого веса. Сфера с порогом
        убирает ступени ниже порога, а у семейства, которое всё ниже, оставляет высшую."""
        page = {'normal': [mod('a1', 1, 'P', 1000, ['A']), mod('a2', 30, 'P', 400, ['A']), mod('a3', 60, 'P', 100, ['A']),
                           mod('b1', 10, 'P', 800, ['B']), mod('b2', 50, 'P', 300, ['B']),
                           mod('e1', 1, 'S', 900, ['E']), mod('e2', 40, 'S', 200, ['E']), mod('z', 1, 'S', 0, ['Z'])]}
        ids = lambda mods: sorted(m['id'] for m in mods)        # noqa: E731
        self.assertEqual(ids(craftplan.pool(page, 55)), ['a1', 'a2', 'b1', 'b2', 'e1', 'e2'])
        self.assertEqual(ids(craftplan.pool(page, 55, 'S')), ['e1', 'e2'])
        self.assertEqual(ids(craftplan.pool(page, 55, None, frozenset(['A', 'E']))), ['b1', 'b2'])
        # порог 44: у A все доступные ступени ниже — остаётся высшая из них; у B — только 50-я; у E — высшая
        self.assertEqual(ids(craftplan.pool(page, 55, None, frozenset(), 44)), ['a2', 'b2', 'e2'])
        self.assertEqual(ids(craftplan.pool(page, 65, None, frozenset(), 44)), ['a3', 'b2', 'e2'])

    def test_each_line_of_one_group_keeps_its_top_tier(self):
        """Высшая ступень ниже порога остаётся у каждой строки свойства, даже когда строки — одна группа игры: у амулета
        «+# к уровню умений приспешников» и «… чар» вместе не бывают, но ступени у каждой свои. Раньше из группы
        оставалась одна строка — у «+2 приспешников» на амулете Большие сферы показывали «—»."""
        line = lambda mid, lvl, w, stat: dict(mod(mid, lvl, 'S', w, ['GemLevel']), st=[[stat, 1, 1]])     # noqa: E731
        page = {'normal': [line('m1', 5, 500, 'minion'), line('m2', 41, 250, 'minion'),
                           line('s1', 10, 500, 'spell'), line('s2', 41, 250, 'spell'), mod('e1', 1, 'S', 900, ['E'])]}
        ids = lambda mods: sorted(m['id'] for m in mods)        # noqa: E731
        self.assertEqual(ids(craftplan.pool(page, 50, None, frozenset(), 44)), ['e1', 'm2', 's2'])
        self.assertEqual(ids(craftplan.pool(page, 50, None, frozenset(['GemLevel']), 44)), ['e1'])

    def test_hybrid_base_finds_its_weights_page(self):
        """Страница весов гибридной базы: метка игры пишет род через «_» («str_int_armour»), страница — слитно, как
        poe2db («strint»). До 2026-11-27 они сверялись как есть, и у баз броня / энергощит страницы не было вовсе."""
        cat = {'craft': {'pages': {'a': {'class': 'Helmet', 'attr': 'int'}, 'b': {'class': 'Helmet', 'attr': 'strint'},
                                   'c': {'class': 'Ring', 'attr': None}, 'd': {'class': 'Boots', 'attr': 'str_int'}}}}
        base = lambda cls, *tags: {'class': cls, 'tags': list(tags)}        # noqa: E731
        attr = lambda b: (craftplan.page_of(cat, b) or {}).get('attr', 'нет')        # noqa: E731
        self.assertEqual(attr(base('Helmet', 'int_armour', 'helmet')), 'int')
        self.assertEqual(attr(base('Helmet', 'str_int_armour', 'helmet')), 'strint')
        self.assertEqual(attr(base('Boots', 'str_int_armour', 'boots')), 'str_int')      # и страница, записанная через «_»
        self.assertEqual(attr(base('Ring', 'ring')), None)                               # у класса с одной страницей рода нет
        self.assertEqual(attr(base('Helmet', 'dex_armour', 'helmet')), 'нет')            # страницы такого рода нет


def real():
    root = server.ROOT / 'catalog' / 'data'
    cat = gamedata.load(root)
    if not (cat and cat.get('version') == VERSION) and (root / VERSION / 'meta.json').is_file():
        # стоят данные новой версии игры, а папка этой остаётся на диске: примеры считаются по ней (полный путь в
        # current.txt — gamedata.load берёт папку версии как есть)
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'current.txt').write_text(str((root / VERSION).resolve()), encoding='utf-8')
            cat = gamedata.load(tmp)
    return cat if cat and (cat.get('craft') or {}).get('pages') and cat.get('version') == VERSION else None


class ExamplesTest(unittest.TestCase):
    def setUp(self):
        self.cat = real()
        if self.cat is None:
            self.skipTest('нет каталога версии %s с частью о крафте' % VERSION)

    def test_every_page_of_the_digest_is_found_by_its_bases(self):
        """У каждой страницы весов каталога есть база, которая её находит: гибридные (броня / энергощит) — тоже."""
        found = {(p['class'], p.get('attr')) for b in self.cat['bases'].values()
                 for p in [craftplan.page_of(self.cat, b)] if p}
        self.assertEqual(found, {(p['class'], p.get('attr')) for p in self.cat['craft']['pages'].values()})
        game = craftplan.Game(self.cat)
        self.assertEqual([craftplan.page_of(self.cat, game.base(n))['attr'] for n in (
            'Horned Crown', 'Ironclad Vestments', 'Kalguuran Cuffs', 'Weaver Leggings', 'Seer Crest Shield', 'Skycrown Tiara')],
            ['strint'] * 5 + ['int'])


def sceptre_text(cat, rarity, *mods, ilvl=55, base='Rattling Sceptre', cls='Sceptre'):
    """Копия предмета (без base и cls — Гремящего скипетра) из русского клиента (Ctrl+Alt+C): слова клиента — из
    слоя языка каталога. mods — (заголовок, строка свойства)."""
    ru = cat['lang']['ru']
    cls = next(w for w, cid in ru['classes'].items() if cid == cls)
    base = ru['bases'][base]
    head = ['Класс предмета: %s' % cls, 'Редкость: %s' % rarity] + (['Кровавая песнь', base] if rarity == 'Редкий' else [base])
    rows = ['--------', 'Уровень предмета: %d' % ilvl]
    if mods:
        rows.append('--------')
        for title, line in mods:
            rows += ['{ %s }' % title, line]
    return '\n'.join(head + rows) + '\n'


def line_of(cat, stat, value):
    """Строка свойства, как её пишет русский клиент: «+3 к уровню всех умений приспешников»."""
    shape = cat['lang']['ru']['stats'][stat][0]
    return ('+' if not shape.startswith('#%') else '') + shape.replace('#', str(value), 1)


class CopyTest(unittest.TestCase):
    def setUp(self):
        self.cat = real()
        if self.cat is None:
            self.skipTest('нет каталога версии %s с частью о крафте' % VERSION)

    def read(self, text):
        return itemcopy.identify(self.cat, itemcopy.parse(text))

    def test_item_from_the_copy(self):
        """Свойство копии находит свою ступень в игре: по диапазону чисел, у свойства с одним числом — по числу.
        Пометки «ремесленное» и «очернённое» доходят до помощника."""
        plus3 = line_of(self.cat, 'minion_skill_gem_level_+', 3)
        item = self.read(sceptre_text(self.cat, 'Волшебный', ('Суффикс "Надзирателя" (Уровень: 2) — Приспешник', plus3)))
        thing = craftplan.copied_item(self.cat, item)
        self.assertEqual((thing['base'], thing['ilvl'], thing['rarity'], thing['corrupted']), ('Rattling Sceptre', 55, 'magic', False))
        self.assertEqual([(m['id'], m['side'], m['how']) for m in thing['mods']],
                         [('GlobalMinionSpellSkillGemLevelWeapon3', 'S', None)])
        spirit = line_of(self.cat, 'local_spirit_+%', '28(27-32)')
        item = self.read(sceptre_text(self.cat, 'Редкий', ('Очернённый префикс "Маркиза" (Уровень: 5) — Дух', spirit),
                                      ('Суффикс "Надзирателя" (Уровень: 2) — Приспешник', plus3 + ' (crafted)')))
        thing = craftplan.copied_item(self.cat, item)
        self.assertEqual([(m['id'], m['side'], m['how']) for m in thing['mods']],
                         [('LocalIncreasedSpiritPercent2', 'P', 'desecrated'),
                          ('GlobalMinionSpellSkillGemLevelWeapon3', 'S', 'crafted')])
        # неопознанный и уникальный предмет помощнику не идут
        self.assertIsNone(craftplan.copied_item(self.cat, dict(item, identified=False)))
        self.assertIsNone(craftplan.copied_item(self.cat, dict(item, rarity='unique')))
        self.assertIsNone(craftplan.copied_item(self.cat, None))


# План для порогов целей к сроку: на шаге «Клирфелл» (он сейчас) скипетру нужен «+3» (а «+1» — уже с прошлого
# шага), дух от 120 (сумма на предмете); шлему — «+2» и энергощит от 300. Дальше по маршруту — «Утцааль» (зона 43) и
# «Карты 6–10» (уровень 70): к Утцаалю скипетру «+2» и урон союзников от 75% (сущность, что даёт его наверняка, ещё не
# падает), к картам — «+3» скипетру, «+2» шлему и тот же урон союзников (сущность уже падает); у сапог целей нет — их ключ
# (скорость передвижения) без порога. В логе после «Клирфелла» — карта 72-го уровня и 70-й уровень героя.
PATH_LOG = test_server.LOG + (
    '2026/11/11 21:00:00 1 a [DEBUG Client 1] Generating level 72 area "MapTrialRuins" with seed 9\n'
    '2026/11/11 21:00:01 1 a [INFO Client 1] [SCENE] Set Source [Пробные руины]\n'
    '2026/11/11 21:05:00 1 a [INFO Client 1] : Проба (Чародейка) достигает 70 уровня\n')
PATH_STEPS = test_server.PLAN['steps'] + [{'id': 'utzaal', 'zone': 'G3_14', 'name': 'Утцааль'},
                                          {'id': 'maps-70', 'level': 70, 'name': 'Карты 6–10'}]
PATH_GOALS = [
    {'id': 'w-sceptre', 'slot': 'weapon', 'title': 'Гремящий скипетр (Rattling Sceptre)', 'need': 'clearfell'},
    {'id': 'w-minion-1', 'slot': 'weapon', 'part': 'minion', 'label': 'уровень умений приспешников', 'stat': 'minion_level',
     'min': 1, 'title': 'от +1', 'need': 'riverbank'},
    {'id': 'w-minion-3', 'slot': 'weapon', 'part': 'minion', 'stat': 'minion_level', 'min': 3, 'title': 'от +3', 'need': 'clearfell'},
    {'id': 'w-minion-2u', 'slot': 'weapon', 'part': 'minion', 'stat': 'minion_level', 'min': 2, 'title': 'от +2', 'need': 'utzaal'},
    {'id': 'w-minion-3m', 'slot': 'weapon', 'part': 'minion', 'stat': 'minion_level', 'min': 3, 'title': 'от +3', 'need': 'maps-70'},
    {'id': 'w-spirit', 'slot': 'weapon', 'part': 'spirit', 'label': 'дух скипетра', 'stat': 'spirit', 'min': 120,
     'title': 'от 120', 'need': 'clearfell'},
    {'id': 'w-ally-u', 'slot': 'weapon', 'part': 'ally', 'label': 'урон союзников', 'stat': 'ally_damage', 'min': 75,
     'title': 'от 75%', 'need': 'utzaal'},
    {'id': 'w-ally', 'slot': 'weapon', 'part': 'ally', 'label': 'урон союзников', 'stat': 'ally_damage', 'min': 75,
     'title': 'от 75%', 'need': 'maps-70'},
    {'id': 'h-minion-2', 'slot': 'helmet', 'part': 'minion', 'label': 'уровень умений приспешников', 'stat': 'minion_level',
     'min': 2, 'title': 'от +2', 'need': 'clearfell'},
    {'id': 'h-minion-2m', 'slot': 'helmet', 'part': 'minion', 'label': 'уровень умений приспешников', 'stat': 'minion_level',
     'min': 2, 'title': 'от +2', 'need': 'maps-70'},
    {'id': 'h-es', 'slot': 'helmet', 'part': 'es', 'label': 'энергощит шлема', 'stat': 'es', 'min': 300, 'title': 'от 300',
     'need': 'clearfell'},
    {'id': 'h-minion-free', 'slot': 'helmet', 'part': 'minion2', 'label': 'уровень умений приспешников', 'stat': 'minion_level',
     'min': 2, 'title': 'от +2 без срока'},
    # у сапог цель по стату, которого в списке этапа нет: строка слота есть, а ключ — скорость передвижения, без цели
    {'id': 'b-life', 'slot': 'boots', 'part': 'life', 'label': 'здоровье сапог', 'stat': 'life', 'min': 50, 'title': 'от 50',
     'need': 'utzaal'},
]
# Уровни зон, какими их видели забеги (server.zones_seen): с ними уровень к шагу подтверждён
PATH_ZONES = {'G1_1': 1, 'G1_2': 2, 'G3_14': 43}


class EarlyTest(unittest.TestCase):
    """Порог цели по стату к сроку на странице «Билд» (buildcheck.stat_findings → craftplan.too_early): замечание —
    только когда к сроку его в игре ещё не бывает («Раньше, чем бывает в игре»). Как часто порог выпадает к сроку,
    проверка не судит (решение автора программы 2026-12-02: норма выпадения закрыта и меняется без обновления игры,
    а игра у каждого автора своя) — замечания «срок на удачу» больше нет."""

    def setUp(self):
        self.cat = real()
        if self.cat is None:
            self.skipTest('нет каталога версии %s с частью о крафте' % VERSION)
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.log, self.plan, self.runs = root / 'Client.txt', root / 'plan.json', root / 'runs'
        self.log.write_text(PATH_LOG, encoding='utf-8')
        ru = self.cat['lang']['ru']
        word = next(w for w, cid in ru['classes'].items() if cid == 'Sceptre')
        slots = [{'id': 'weapon', 'name': 'Оружие', 'classes': ['Sceptre', word], 'gear': 'Sceptre'},
                 {'id': 'helmet', 'name': 'Шлем', 'classes': ['Helmet'], 'gear': 'Helmet int_armour'},
                 {'id': 'boots', 'name': 'Сапоги', 'classes': ['Boots'], 'gear': 'Boots int_armour'}]
        plan = dict(test_server.PLAN, slots=slots, goals=PATH_GOALS, steps=PATH_STEPS,
                    stages=[{'id': 'start', 'name': 'Старт', 'kind': 'int_armour',
                             'stats': ['minion_level', 'spirit', 'ally_damage', 'ally_crit', 'speed', 'res_fire']}])
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        self.app = server.App(self.log, self.plan, self.runs)
        with self.app.cond:
            self.app.load_plan()
            self.app.poll_log(initial=True)
            self.app.attach_run()

    def tearDown(self):
        if getattr(self, 'tmp', None):
            self.tmp.cleanup()

    def test_only_what_the_game_cannot_give_by_the_deadline(self):
        """«+3» скипетру к «Клирфеллу» бывает только с карт, «+2» шлему — только к «Утцаалю»: замечания с шагом, откуда
        бывает. «+2» скипетру к «Утцаалю» (зона 43, ступень с ур. предмета 25), «+3» скипетру, «+2» шлему и урон
        союзников к «Картам 6–10» к сроку бывают — замечаний нет, как бы редко они ни выпадали (прежде здесь была цена в
        белых базах — ≈49, ≈46, ≈35). Нет его и у урона союзников от 75% к «Утцаалю»: одна строка столько даёт только в
        картах, а с идолом в гнезде набирается раньше. Не замечание и «+1», дух от 120 (сумма на предмете), цель без срока и
        стат, которого на сапогах нет."""
        import buildcheck
        import herostats
        cat, plan = self.app.catalog, self.app.plan
        found = {f['goal']: f for f in buildcheck.stat_findings(cat, plan, 'ru', PATH_ZONES)}
        self.assertEqual({g: (f['kind'], f['level']) for g, f in found.items()},
                         {'w-minion-3': ('game', 'bad'), 'h-minion-2': ('game', 'bad')})
        f = found['w-minion-3']
        self.assertEqual((f['tab'], f['what'], str(f['where'])), ('items', 'уровень умений приспешников от +3', 'не позже «Клирфелл»'))
        self.assertEqual(PAIR.sub('', str(f['text'])),
                         'Так рано не получить: уровень умений приспешников от +3 бывает только с шага «Карты 6–10»')
        self.assertEqual(PAIR.sub('', str(found['h-minion-2']['text'])),
                         'Так рано не получить: уровень умений приспешников от +2 бывает только с шага «Утцааль»')
        # ступень бывает к сроку — шанс не считается вовсе: too_early молчит, как бы мал он ни был
        pos = {s['id']: k for k, s in enumerate(plan['steps'])}
        goal = {g['id']: g for g in plan['goals']}
        at = herostats.at_step(cat, plan, pos['utzaal'])
        self.assertIsNone(craftplan.too_early(cat, at, goal['w-minion-2u'], 43 + 2))
        # одна строка 75% к сроку не даёт, строка и идол вместе — дают
        page = craftplan.page_of(cat, next(b for b in cat['bases'].values() if b.get('name') and b['class'] == 'Sceptre'))
        self.assertLess(max(m['st'][0][2] for m in page['normal']
                            if m['lvl'] <= 45 and m['st'][0][0] == 'allies_in_presence_damage_+%'), 75)
        self.assertIsNone(craftplan.too_early(cat, at, goal['w-ally-u'], 43 + 2))
        self.assertGreater(craftplan.too_early(cat, at, goal['w-ally-u'], 5)['early'], 5)
        self.assertIsNone(craftplan.too_early(cat, at, goal['w-ally-u'], None))      # уровень зоны к сроку неизвестен
        # уровень зоны к шагу только по данным игры (герои там не были) — к сведению, как у game_findings
        rough = {f['goal']: f['level'] for f in buildcheck.stat_findings(cat, plan, 'ru')}
        self.assertEqual(rough, {'w-minion-3': 'note', 'h-minion-2': 'note'})
        # то же — в проверке страницы «Билд» (уровни зон — по логу героя); замечаний «на удачу» нет вовсе
        findings = self.app.build_view('ru')['findings']
        self.assertEqual({x['goal']: x['kind'] for x in findings if x['kind'] == 'game'}, {g: 'game' for g in found})
        self.assertFalse([x for x in findings if x['kind'] == 'luck'])
        # срок программа не меняет
        self.assertEqual({g['id']: g.get('need') for g in plan['goals']}['w-minion-3'], 'clearfell')


class OwnLineTest(unittest.TestCase):
    """Порог стата, который стоит строкой самой вещи (щит, уклонение, броня, дух скипетра, блок), — про итог на предмете:
    «101–110% увеличение уклонения и энергетического щита» — не 100 щита (Game.gives). На текущих данных игры: у
    доспехов уклонения и щита веса есть с сборки 1.0.0.46."""

    def setUp(self):
        self.cat = gamedata.load(server.ROOT / 'catalog' / 'data')
        if not ((self.cat or {}).get('craft') or {}).get('pages'):
            self.skipTest('нет каталога с частью о крафте')
        self.game = craftplan.Game(self.cat)

    def at(self, gear):
        return {'slots': [{'id': 's', 'name': 's', 'classes': [], 'gear': gear}], 'goals': []}

    def early(self, gear, stat, least, drop):
        return craftplan.too_early(self.cat, self.at(gear), {'id': 'g', 'slot': 's', 'stat': stat, 'min': least}, drop)

    def test_shield_of_an_armour_is_a_sum(self):
        """Щит от 100 на доспехе уклонения и щита к картам 6–10 (вещи до 72-го уровня) бывает: база, прибавка и увеличение
        вместе дают больше. Замечания «раньше, чем бывает» нет ни при каком пороге: одной строкой щит не назвать."""
        gear = 'Body Armour dex_int_armour'
        page = self.cat['craft']['pages'].get('Body_Armours_dex_int')
        period = craftplan._period(self.cat, self.at(gear), 's')
        if not page or not period:
            self.skipTest('нет весов доспеха уклонения и щита')
        most = lambda sid: max(hi for m in page['normal'] if m['lvl'] <= 72 and len(m['st']) <= 2      # noqa: E731
                               for s, _lo, hi in m['st'] if s == sid)
        base = max((b.get('props') or {}).get('energy_shield') or 0 for b in period[0][2] if (b.get('level') or 1) <= 72)
        self.assertGreater((base + most('local_energy_shield')) * (100 + most('local_evasion_and_energy_shield_+%')) / 100, 200)
        for least in (40, 60, 100, 180, 200):
            for drop in (45, 60, 72):
                self.assertIsNone(self.early(gear, 'es', least, drop), (least, drop))
                self.assertIsNone(self.early(gear, 'evasion', least, drop), (least, drop))

    def test_a_number_of_the_item_itself_is_never_the_threshold(self):
        """На всех страницах весов: свойство, которое меняет саму вещь (local), стат даёт, но порога не закрывает; число
        самой строки (дух и щит на амулете) с порогом сверяется, как прежде."""
        table = (self.cat.get('stats') or {}).get('stats') or {}
        own = {sid: set(st['local']) for sid, st in table.items() if isinstance(st, dict) and st.get('local')}
        self.assertTrue({'es', 'armour', 'evasion', 'spirit', 'block'} <= set(own))
        local = plain = 0
        for page in self.cat['craft']['pages'].values():
            for m in page['normal'] + page['desecrated']:
                for sid, ids in own.items():
                    first = next((x for x in m.get('st') or () if x[0] in self.game.ids(sid)), None)
                    if first is None or first[1] is None:
                        continue
                    self.assertTrue(self.game.gives(m, sid), (m['id'], sid))
                    self.assertEqual(self.game.gives(m, sid, first[1]), first[0] not in ids, (m['id'], sid))
                    local, plain = local + (first[0] in ids), plain + (first[0] not in ids)
        self.assertGreater(local, 100)
        self.assertGreater(plain, 10)

    def test_only_an_ordinary_line_makes_a_threshold(self):
        """Судим порог, до которого дотягивает обычная ступень. Который дают одни осквернённые строки или сущность — нет."""
        line = lambda v: {'st': [['additional_dexterity', v, v + 3]]}                       # noqa: E731
        page = {'normal': [line(5), line(9)], 'desecrated': [line(20)], 'essence': [line(30)]}
        least = lambda x: craftplan.fit_form(self.game, page, [{'stat': 'dex', 'min': x}])[0].get('min')      # noqa: E731
        self.assertEqual([least(x) for x in (5, 9, 10, 20, 30)], [5, 9, None, None, None])

    def test_a_line_with_its_own_number_is_still_checked(self):
        """Уклонение на кольце — число самих строк: число старшей ступени раньше, чем его набрать, — замечание, с уровня
        этой ступени — нет."""
        rings = craftplan._period(self.cat, self.at('Ring'), 's')[0][2]
        page = craftplan.page_of(self.cat, rings[0], rings)
        tiers = sorted((self.game.span(m, 'evasion')[0], m['lvl']) for m in page['normal'] if self.game.span(m, 'evasion'))
        self.assertGreater(len(tiers), 1)
        (_low, first), (top, last) = tiers[0], tiers[-1]
        self.assertGreater(last, first)
        self.assertGreater(self.early('Ring', 'evasion', top, first)['early'], first)
        self.assertLessEqual(self.early('Ring', 'evasion', top, first)['early'], last)
        self.assertIsNone(self.early('Ring', 'evasion', top, last))


class WithBaseTest(unittest.TestCase):
    """Порог цели к сроку сверяется с тем, что бывает на вещи целиком, всё в лучшем броске (craftplan.Total). Прежде — с
    меньшим числом одной строки: «сопротивление огню от 40%» на кольце «падало только» с вещей 82-го уровня, а Кольцо с
    рубином 8-го уровня закрывает такую цель."""

    RING = ('Item Class: Rings\nRarity: Magic\nRuby Ring of the Whelpling\n--------\nRequires: Level 8\n--------\nItem Level: %d\n'
            '--------\n{ Implicit Modifier — Elemental, Fire, Resistance }\n+%d(20-30)%% to Fire Resistance (implicit)\n--------\n'
            '{ Suffix Modifier "of the Whelpling" (Tier: 8) — Elemental, Fire, Resistance }\n+%d(6-10)%% to Fire Resistance\n')

    def setUp(self):
        self.cat = gamedata.load(server.ROOT / 'catalog' / 'data')
        if not ((self.cat or {}).get('craft') or {}).get('pages') or not self.cat.get('implicits'):
            self.skipTest('нет каталога с частью о крафте')
        self.game = craftplan.Game(self.cat)

    def early(self, gear, stat, least, drop, goals=()):
        at = {'slots': [{'id': 's', 'name': 's', 'classes': [], 'gear': gear}], 'goals': list(goals)}
        got = craftplan.too_early(self.cat, at, {'id': 'g', 'slot': 's', 'stat': stat, 'min': least}, drop)
        return got and got['early']

    def tiers(self, gear, stat):
        """Ступени стата в слоте: (уровень, меньшее число, большее) — у строки из двух чисел их половина (scale)."""
        bases = craftplan._period(self.cat, {'slots': [{'id': 's', 'gear': gear}]}, 's')[0][2]
        page, k = craftplan.page_of(self.cat, bases[0], bases), self.game.stats[stat].get('scale', 1)
        ids = self.game.ids(stat)
        rows = [(m['lvl'], [x for x in m['st'] if x[0] in ids]) for m in page['normal']]
        return sorted((lvl, k * sum(x[1] for x in st), k * sum(x[2] for x in st)) for lvl, st in rows if st)

    def test_the_ring_gives_its_own_resistance(self):
        """Свойство Кольца с рубином и младшая строка вместе — с уровня самого кольца; раньше него — замечание с этим
        уровнем. Такая вещь цель и правда закрывает: столько у неё стата по копии."""
        ruby = self.game.base('Ruby Ring')
        own = self.cat['implicits'][ruby['implicits'][0]]['vals'][0][1]
        _lvl, _low, roll = next(t for t in self.tiers('Ring', 'res_fire') if t[0] <= ruby['level'])
        least = own + roll
        self.assertEqual(self.early('Ring', 'res_fire', least, ruby['level'] - 1), ruby['level'])
        for drop in (ruby['level'], 30, 60, 81):
            self.assertIsNone(self.early('Ring', 'res_fire', least, drop), drop)
        item = itemcopy.identify(self.cat, itemcopy.parse(self.RING % (ruby['level'], own, roll)))
        self.assertEqual(itemstats.passport(self.cat, item)['stats']['res_fire'], least)
        # одного свойства базы хватает и без строк
        self.assertEqual(self.early('Ring', 'res_fire', own, ruby['level'] - 1), ruby['level'])

    def test_a_named_base_counts_only_its_own(self):
        """Цель названа по базе: Кольцу с сапфиром огонь дают только строки, холод — и само кольцо."""
        blue = self.game.base('Sapphire Ring')
        named = [{'id': 'r', 'slot': 's', 'title': 'Кольцо с сапфиром (Sapphire Ring)'}]
        own = self.cat['implicits'][blue['implicits'][0]]['vals'][0][1]
        fire = self.tiers('Ring', 'res_fire')
        least = own + 10
        self.assertLess(max(top for lvl, _low, top in fire if lvl <= blue['level']), least)
        self.assertGreater(self.early('Ring', 'res_fire', least, blue['level'], named), blue['level'])
        self.assertIsNone(self.early('Ring', 'res_cold', least, blue['level'], named))
        self.assertIsNone(self.early('Ring', 'res_fire', least, blue['level']))      # любое кольцо: есть и с рубином

    def test_the_best_roll_of_a_line(self):
        """Строка дотягивает до порога и лучшим броском: как часто он выпадает, план не судит. На единицу больше — не позже
        следующей ступени. У скипетра и копья своих свойств с этими статами нет; урон «от и до» — среднее."""
        for gear, stat in (('Sceptre', 'ally_damage'), ('Boots int_armour', 'speed'), ('Spear', 'weapon_elem')):
            tiers = self.tiers(gear, stat)
            best = {}
            for lvl, _low, top in tiers:
                best[lvl] = max(top, best.get(lvl, 0))
            levels = sorted(best)
            self.assertGreater(len(levels), 3, gear)
            for a, b in zip(levels, levels[1:]):
                if best[b] > best[a]:
                    self.assertIsNone(self.early(gear, stat, best[a], a), (gear, best[a], a))
                    later = self.early(gear, stat, best[a] + 0.5, a)
                    self.assertTrue(later is None or a < later <= b, (gear, best[a], a, later))

    def test_a_kind_of_armour_is_any_of_them(self):
        """Слот «Сапоги» без рода доспеха: порог бывает, когда он бывает хоть на одном роде. Страница весов у каждого рода
        своя, а проверка считает по одной — первого рода со всеми базами класса: на данных игры ответ тот же. Разошёлся —
        считать каждый род по его странице."""
        kind = lambda b: next((t for t in b['tags'] if t in gamedata.ARMOUR_KINDS), None)      # noqa: E731
        checked = 0
        for gear in ('Body Armour', 'Boots', 'Gloves', 'Helmet'):
            bases = craftplan._period(self.cat, {'slots': [{'id': 's', 'gear': gear}]}, 's')[0][2]
            same = {}
            for b in bases:
                same.setdefault(kind(b), []).append(b)
            pages = [(craftplan.page_of(self.cat, rows[0], rows), rows) for rows in same.values()]
            self.assertGreater(len(pages), 3)
            for stat in ('str', 'res_fire', 'life', 'mana', 'speed'):
                for _lvl, low, top in self.tiers(gear, stat):
                    got = self.early(gear, stat, low, 0)
                    if got is not None:
                        every = [craftplan._from_level(self.cat, self.game, page, rows, stat, low) for page, rows in pages if page]
                        self.assertEqual(got, min(x for x in every if x is not None), (gear, stat, low))
                        checked += 1
        self.assertGreater(checked, 50)

    def plain(self, page, bases, ids, k, level):
        """Наибольшее число стата на предмете к уровню level — перебором: база × наборы строк × вставки × порча. Правила
        записаны здесь заново, числами; из модуля — только уровни средств (got_from: проверены TotalTest)."""
        cat, sockets, cls = self.cat, self.cat['craft']['sockets'], bases[0]['class']
        roll = (1.1 if cls in ('Ring', 'Amulet') and level >= 46 else 1) * (1.22 if level >= 80 else 1)
        quality = 1 + ({'Ring': .75, 'Amulet': .5, 'Body Armour': .3}.get(cls, 0) if level >= 65 else 0)

        def num(rows, raised=False):
            """Число стата от строк; raised — после множителей: половину игра округляет вверх, качество — вниз."""
            best = [max(a, b) for s, a, b in rows if s in ids and a is not None]
            if raised:
                whole = lambda x: math.floor(round(math.floor(round(x * roll + .5, 6)) * quality, 6))      # noqa: E731
                best = [x * roll * quality if x % 1 else whole(x) for x in best]
            return k * sum(best)

        def numbers(on):
            if on['vals']:
                return [(s, x, x) for s, x in zip(on['stats'], on['vals'])]
            return [(s, x, x) for key, n in zip(on['lines'] or (), on.get('nums') or ()) for s, x in zip(key.split(), n or [1])]

        def together(names, n):
            """Встают ли вставки names вместе в n гнёзд: у каждой свой предел, у рода — один на всех."""
            return all(names.count(x) <= sockets['limit'].get(x, n) for x in names) and all(
                sum(sockets['family'].get(x) == f for x in names) <= 1 for f in set(sockets['family'].values()))

        def fill(fit, n):
            return max(sum(v for v, _x in c) for c in itertools.combinations_with_replacement(fit, n)
                       if together([x for _v, x in c if x], n))
        rows = {}
        for part, tool in (('normal', None), ('essence', 'essence'), ('desecrated', None), ('crafted', 'emotion')):
            for m in page.get(part) or ():
                v = num(m['st'], True)
                if v > 0 and (craftplan.got_from(cat, m[tool]) if tool else m['lvl']) <= level:
                    key = m['side'], tuple(m['fams']) or (m['id'],), tool is not None
                    rows[key] = max(v, rows.get(key, 0))

        def lines(left):
            return max(sum(rows[x] for x in c) for n in range(sum(left) + 1) for c in itertools.combinations(rows, n)
                       if sum(x[0] == 'P' for x in c) <= left[0] and sum(x[0] == 'S' for x in c) <= left[1]
                       and sum(x[2] for x in c) <= 1 and len({f for x in c for f in x[1]}) == sum(len(x[1]) for x in c))
        sets, best = {}, -math.inf
        unlike = {json.dumps([b.get('implicits'), sorted(b['tags'])]): b for b in bases if (b.get('level') or 1) <= level}
        for b in unlike.values():
            own = [(s, *v) for i in b.get('implicits') or () for r in [cat['implicits'][i]]
                   for s, v in zip(r['stats'], r['vals'])]
            has = {s: hi for s, _lo, hi in own}
            left = tuple(max(0, 3 + has.get('local_maximum_%s_allowed_+' % x, 0)) for x in ('prefixes', 'suffixes'))
            if left not in sets:
                sets[left] = lines(left)
            like = [c for c in ('Helmet', 'Gloves', 'Boots') if has.get('local_item_benefit_socketable_as_if_' + c.lower())]
            most = sockets['max'].get(cls, 0)
            spots = max(most + has.get('local_item_max_sockets_+', 0), has.get('local_has_X_sockets', 0), len(like))
            fit = []
            for a in cat['augments'].values():
                v = max([num(numbers(on)) for c, on in a['on'].items() if gamedata.augment_fits(c, cls, b['tags'], a['on'])
                         or any(gamedata.augment_fits(c, x, ['armour'], a['on']) for x in like)] or [0])
                if v > 0 and craftplan.got_from(cat, a['name']) <= level:
                    fit.append((v, a['name']))
            fit = sorted(fit, reverse=True)[:8] + [(0, '')]
            spoil = [0]
            if level >= 35:
                spoil += [num(r['st']) for r in cat['craft']['corrupted']
                          if gamedata.fits(r, b['tags']) and (level >= 65 or not r.get('up'))]
                spoil += [fill(fit, spots + (most > 0)) - fill(fit, spots)]
            best = max(best, num(own, True) + sets[left] + fill(fit, spots) + max(spoil))
        return best

    def test_every_place_against_a_plain_search(self):
        """Места весов, статы, уровни: столько же, сколько даёт полный перебор, и не меньше, чем база с одной строкой
        (прежний счёт) — строже прежнего проверка не станет."""
        if not self.cat['craft'].get('corrupted'):
            self.skipTest('каталог без зачарований порчи')
        kind = lambda b: next((' ' + t for t in b.get('tags') or () if t in gamedata.ARMOUR_KINDS), '')      # noqa: E731
        gears = sorted({b['class'] + kind(b) for b in self.cat['bases'].values()
                        if b.get('name') and craftplan.class_page(self.cat, b)})
        checked = 0
        for n, gear in enumerate(gears):
            period = craftplan._period(self.cat, {'slots': [{'id': 's', 'gear': gear}]}, 's')
            page = period and craftplan.page_of(self.cat, period[0][2][0], period[0][2])
            if not page:
                continue
            bases, props = period[0][2], {x[0] for m in page['normal'] + page['desecrated'] for x in m['st']}
            stats = [s for s, st in sorted(self.game.stats.items()) if not st.get('above') and props & set(st.get('ids') or ())]
            for stat in stats[n % 5::5]:
                st = self.game.stats[stat]
                ids, k = set(st['ids']), st.get('scale', 1)
                total = craftplan.Total(self.cat, page, bases, ids, k)
                for level in (12, 24, 38, 50, 66, 81):
                    got = total.most(level)
                    self.assertAlmostEqual(got, self.plain(page, bases, ids, k, level), 6, (gear, stat, level))
                    here = [b for b in bases if (b.get('level') or 1) <= level]
                    if not here:                                  # такой базы ещё нет — нет и предмета: стат бывает с её уровня
                        self.assertEqual(got, -math.inf, (gear, stat, level))
                        continue
                    own = max(sum(k * v[1] for i in b.get('implicits') or () for r in [self.cat['implicits'][i]]
                                  for s, v in zip(r['stats'], r['vals']) if s in ids) for b in here)
                    one = max([k * sum(x[2] for x in m['st'] if x[0] in ids)
                               for m in page['normal'] if m['lvl'] <= level] or [0])
                    self.assertGreaterEqual(got + 1e-9, max(own, one), (gear, stat, level))
                    checked += 1
        self.assertGreater(checked, 300)


class TotalTest(unittest.TestCase):
    """Что игра складывает на одном предмете (craftplan.Total, решение автора программы 2026-12-23) — по правилу за раз, на
    каталоге из нескольких строк."""

    def total(self, normal=(), essence=(), cls='Boots', implicits=None, bases=None, augments=(), rules=None, drops=None,
              corrupted=(), limit=None, family=None, k=1):
        """Предмет класса cls: строки (уровень, число, сторона, роды[, сущность]), свойства баз {имя: {свойство: число}},
        вставки (имя, категория, число), зачарования порчи — числа, усиленные — вторыми в паре."""
        def line(m):
            lvl, v, side, fams = m[:4]
            return {'id': 'x', 'lvl': lvl, 'side': side, 'fams': list(fams), 'st': [['x', v, v]], 'essence': (m + (None,))[4]}
        cat = {'implicits': {n: {'stats': list(s), 'vals': [[v, v] for v in s.values()]} for n, s in (implicits or {}).items()},
               'augments': {n: {'name': n, 'on': {c: {'stats': ['x'], 'vals': [v]}}} for n, c, v in augments},
               'craft': {'rules': dict({'slots': {'rare': 3}}, **(rules or {})), 'drops': drops or {},
                         'sockets': {'max': {'Boots': 1, 'Body Armour': 2}, 'limit': limit or {}, 'family': family or {}},
                         'corrupted': [{'id': 'c', 'on': [['default', 1]], 'st': [['x', v, v]], 'up': up}
                                       for one in corrupted for up, v in enumerate(one if isinstance(one, tuple) else (one,))]}}
        plain = {'class': cls, 'name': 'База', 'level': 1, 'tags': ['default', 'armour'], 'implicits': []}
        page = {'normal': [line(m) for m in normal], 'essence': [line(m) for m in essence]}
        return craftplan.Total(cat, page, [dict(plain, **b) for b in bases or [{}]], {'x'}, k)

    def test_lines_of_different_groups_add_up(self):
        t = self.total([(1, 10, 'P', 'A'), (20, 15, 'P', 'A'), (1, 7, 'S', 'B'), (30, 5, 'S', 'C')])
        self.assertEqual([t.most(x) for x in (1, 19, 20, 30)], [17, 17, 22, 27])      # из ступеней рода — одна, лучшая
        self.assertEqual(t.levels(), {1, 20, 30})
        # строка двух родов не встаёт рядом со строкой одного из них
        self.assertEqual(self.total([(1, 10, 'P', 'A'), (1, 9, 'P', 'B'), (1, 12, 'P', 'AB')]).most(1), 19)
        self.assertEqual(self.total([(1, 10, 'P', 'A'), (1, 20, 'P', 'AB'), (1, 9, 'P', 'B')]).most(1), 20)
        # мест на стороне — три; строка без рода игры — сама себе род
        five = [(1, v, 'P', chr(65 + v)) for v in range(1, 6)]
        self.assertEqual(self.total(five + [(1, 100, 'S', '')]).most(1), 3 + 4 + 5 + 100)

    def test_one_crafted_line(self):
        """Сущность и сплав — ремесленная строка, она на предмете одна; уровень — самой сущности."""
        drops = {'Essence of A': 12, 'Essence of B': 5}

        def most(a):
            made = [(1, a, 'P', 'A', 'Essence of A'), (1, 20, 'S', 'B', 'Essence of B')]
            return [self.total([(1, 10, 'P', 'A')], made, drops=drops).most(x) for x in (1, 5, 12)]
        self.assertEqual(most(25), [10, 30, 30])
        self.assertEqual(most(45), [10, 30, 45])

    def test_own_property_and_places_of_the_base(self):
        """Свойство базы — в счёт с её уровня; «+1 допустимых префиксов» и «−3 суффикса» — места на сторонах."""
        lines = [(1, 10, 'P', 'A'), (1, 9, 'P', 'B'), (1, 8, 'P', 'C'), (1, 7, 'P', 'D'), (1, 6, 'S', 'E')]
        t = self.total(lines, implicits={'own': {'x': 25}}, bases=[{}, {'level': 8, 'implicits': ['own']}])
        self.assertEqual([t.most(x) for x in (0, 1, 8)], [-math.inf, 33, 58])
        places = {'local_maximum_prefixes_allowed_+': 1, 'local_maximum_suffixes_allowed_+': -3}
        self.assertEqual(self.total(lines, implicits={'dusk': places}, bases=[{'implicits': ['dusk']}]).most(1), 34)

    def test_inserts_fill_the_sockets(self):
        """Вставок — по гнёздам класса; «Limited to: 1» — одна, вставки рода с общим пределом — одна на всех."""
        kit = dict(augments=[('Руна', 'Armour', 10), ('Ядро', 'Armour', 14), ('Память 1', 'Armour', 12),
                             ('Память 2', 'Armour', 11), ('Клинок', 'Martial Weapon', 99)],
                   drops={'Руна': 5, 'Ядро': 35, 'Память 1': 40, 'Память 2': 40, 'Клинок': 1},
                   limit={'Ядро': 1, 'Память 1': 1, 'Память 2': 1}, family={'Память 1': 'Память', 'Память 2': 'Память'})

        def most(cls, own=None):
            base = dict(implicits={'own': own}, bases=[{'implicits': ['own']}]) if own else {}
            return [self.total(cls=cls, **kit, **base).most(x) for x in (1, 5, 35, 40)]
        self.assertEqual(most('Boots'), [0, 10, 14, 14])
        self.assertEqual(most('Body Armour'), [0, 20, 24, 26])
        self.assertEqual(most('Ring'), [0, 0, 0, 0])
        # у базы предел гнёзд выше; гнёзд ровно столько; вставки действуют как в шлеме
        self.assertEqual(most('Boots', {'local_item_max_sockets_+': 2}), [0, 30, 34, 36])
        self.assertEqual(most('Boots', {'local_has_X_sockets': 3}), [0, 30, 34, 36])
        self.assertEqual(most('Ring', {'local_item_benefit_socketable_as_if_helmet': 1}), [0, 10, 14, 14])

    def test_corruption_gives_an_enchantment_or_a_socket(self):
        kit = dict(augments=[('Руна', 'Armour', 10)], drops={'Vaal Orb': 35, 'Руна': 5})
        rules = {'corrupt': {'by': 'Vaal Orb', 'socket': 1}}
        most = lambda **more: [self.total(rules=rules, **kit, **more).most(x) for x in (34, 35)]      # noqa: E731
        self.assertEqual(most(corrupted=[4, 7]), [10, 20])                  # ещё гнездо лучше зачарования
        self.assertEqual(most(corrupted=[4, 13]), [10, 23])                 # зачарование лучше гнезда; вместе — нет
        self.assertEqual(most(corrupted=[4, 13], cls='Ring'), [0, 13])      # предмету без гнёзд порча гнезда не даёт
        self.assertEqual(most(cls='Ring'), [0, 0])
        self.assertEqual(self.total(corrupted=[4, 13], **kit).most(80), 10)      # правила нет — порчи нет
        # усиленные зачарования — со своего уровня; правило о них молчит — не в счёт
        t = self.total(corrupted=[(4, 9), (6, 8)], cls='Ring', rules={'corrupt': dict(rules['corrupt'], upgrade=65)}, **kit)
        self.assertEqual([t.most(x) for x in (34, 35, 64, 65)], [0, 6, 6, 9])
        self.assertTrue({35, 65} <= t.levels())
        self.assertEqual(self.total(corrupted=[(4, 9)], cls='Ring', rules=rules, **kit).most(80), 4)

    def test_quality_of_jewellery_and_sanctification(self):
        """Правило raise поднимает строки и свойство базы, вставки и зачарования — нет. Округляет игра каждое число: половину
        множителя самого числа (roll) — вверх, качество — вниз; дробное число остаётся дробным."""
        kit = dict(rules={'raise': [{'zone': 65, 'classes': ['Ring'], 'quality': 75}, {'by': 'Omen', 'roll': 22}],
                          'corrupt': {'by': 'Vaal Orb', 'socket': 1}},
                   drops={'Omen': 80, 'Vaal Orb': 35, 'Руна': 1}, augments=[('Руна', 'Armour', 10)])

        def most(v=3, **more):
            t = self.total([(1, v, 'P', 'A')], implicits={'own': {'x': 4}}, bases=[{'implicits': ['own']}], **kit, **more)
            return [t.most(x) for x in (1, 64, 65, 80)]
        self.assertEqual(most(cls='Ring', corrupted=[2]), [7, 9, 5 + 7 + 2, 7 + 8 + 2])      # 3 · 1,22 = 3,66 → 4; 4 · 1,75 = 7
        self.assertEqual(most(), [17, 27, 27, 4 + 5 + 20])
        self.assertEqual(most(2)[3], 2 + 5 + 20)                                             # 2 · 1,22 = 2,44 → 2
        self.assertAlmostEqual(most(2.5)[3], 2.5 * 1.22 + 5 + 20)
        self.assertEqual(self.total([(1, 3, 'P', 'A')], cls='Ring', k=.5, **kit).most(65), 2.5)      # половина от целых

    def test_means_made_of_a_lower_grade(self):
        """Верстак: три малых — обычная, три обычных — большая, с зоны, где он стоит; безупречную руну делают из большой."""
        rules = {'bench': {'in': 3, 'out': 1, 'zone': 22, 'grades': ['Lesser ', '', 'Greater ']},
                 'dropCeiling': {'Perfect Mind Rune': 0, 'Vision Rune': 0, 'Greater Mind Rune': 72},
                 'sockets': {'made': {'by': 'Masterwork Rune', 'from': 'Greater', 'to': 'Perfect'}}}
        cat = {'craft': {'rules': rules, 'drops': {
            'Lesser Mind Rune': 5, 'Mind Rune': 31, 'Greater Mind Rune': 52, 'Perfect Mind Rune': 65, 'Masterwork Rune': 37,
            'Lesser Late Rune': 25, 'Late Rune': 40, 'Greater Lone Rune': 50, 'Vision Rune': 41, 'Primate Idol': 35}}}
        got = lambda *names: [craftplan.got_from(cat, n) for n in names]                        # noqa: E731
        mind = [x + 'Mind Rune' for x in ('Lesser ', '', 'Greater ', 'Perfect ')]
        self.assertEqual(got(*mind), [5, 22, 22, 37])
        self.assertEqual(got('Late Rune', 'Greater Lone Rune', 'Primate Idol', 'Vision Rune'), [25, 50, 35, math.inf])
        del rules['bench'], rules['sockets']                        # правил нет — только выпадение
        self.assertEqual(got(*mind), [5, 31, 52, math.inf])

    def test_the_level_of_a_threshold(self):
        """Порог — с самого раннего уровня, где предмет его набирает; не набирает никогда — None. «Больше» — отдельно от
        суммы."""
        def early(st, least):
            lines = [(1, 'x', 'A', 10), (20, 'x', 'B', 10), (40, 'y', 'C', 50)]
            page = {'normal': [{'id': s, 'lvl': lvl, 'side': 'P', 'fams': [f], 'st': [[s, v, v]]} for lvl, s, f, v in lines]}
            game = type('Game', (), {'stats': {'st': st}})
            base = {'class': 'Ring', 'tags': [], 'level': 3}
            return craftplan._from_level({'craft': {'rules': {'slots': {'rare': 3}}}}, game, page, [base], 'st', least)
        self.assertEqual([early({'ids': ['x']}, n) for n in (0, 10, 10.5, 20, 21)], [3, 3, 20, 20, None])
        above = {'ids': ['x'], 'more': ['y'], 'above': 100}
        self.assertEqual([early(above, n) for n in (20, 21, 80, 81)], [20, 40, 40, None])      # (100 + 20) × 1,5 − 100


class CatchTest(unittest.TestCase):
    """Поправка 9 ведущей (задание 16): шанс ловли белой базы (craftplan.catch — «Ловить» в «Слотах», правило Б, окно
    уровня ловли) при целях на обеих сторонах — по сторонам, как шаг ловли «На столе» (Core.steps, одна функция
    catch_both): Сфера превращения попала; легла мимо на сторону — Сфера усиления на другую."""

    def setUp(self):
        self.cat = real()
        if self.cat is None:
            self.skipTest('нет каталога версии %s с частью о крафте' % VERSION)

    def test_both_sides_by_sides_and_one_side_as_before(self):
        """По всем страницам весов и уровням предмета, где меняется набор (уровни строк и ступеней сфер): цели на обеих
        сторонах — итог не больше 1 и равен расчёту по сторонам; цели на одной стороне — прежнее число."""
        cat = self.cat
        grades = craftplan.rules(cat).get('grades') or {}
        steps = [g[1] for g in grades.get('transmute') or ()]
        checked = 0
        for page in cat['craft']['pages'].values():
            normal = page.get('normal') or []
            both = {m['id'] for i, m in enumerate(normal) if i % 3 == 0}
            one = {m['id'] for i, m in enumerate(normal) if i % 2 == 0 and m['side'] == 'P'}
            if not ({m['side'] for m in normal if m['id'] in both} == {'P', 'S'} and one):
                continue
            hit_both, hit_one = (lambda m: m['id'] in both), (lambda m: m['id'] in one)
            for lv in sorted({m['lvl'] for m in normal} | set(steps)):
                for r, (_t, t_lvl) in zip(craftplan.catch(cat, page, lv, hit_both, None), grades['transmute']):
                    every = craftplan.pool(page, lv, None, frozenset(), t_lvl)
                    want = craftplan.chance(every, hit_both) + sum(
                        craftplan.chance(every, lambda m, s=s: m['side'] == s and not hit_both(m)) *
                        craftplan.chance(craftplan.pool(page, lv, craftplan.other_side(s), frozenset(), t_lvl), hit_both)
                        for s in ('P', 'S'))
                    self.assertLessEqual(r[4], 1 + 1e-9, (page.get('class'), lv))
                    self.assertAlmostEqual(r[4], want, places=12)
                    self.assertAlmostEqual(r[2] + r[5] * r[3], r[4], places=12)     # доля промахов × усиление
                    checked += 1
                for r, (_t, t_lvl) in zip(craftplan.catch(cat, page, lv, hit_one, 'P'), grades['transmute']):
                    every = craftplan.pool(page, lv, None, frozenset(), t_lvl)
                    old = craftplan.chance(every, hit_one) + craftplan.chance(every, lambda m: m['side'] != 'P') * \
                        craftplan.chance(craftplan.pool(page, lv, 'P', frozenset(), t_lvl), hit_one)
                    self.assertEqual(r[4], old)
        self.assertGreater(checked, 500)

    def test_example_in_numbers(self):
        """Две цели — префикс и суффикс, у каждой 60% веса своей стороны: прежде 0,6 + 1 × 0,6 = 1,2; по сторонам — 0,6 +
        0,2 × 0,6 + 0,2 × 0,6 = 0,84."""
        page = {'normal': [mod('p1', 1, 'P', 60, ['A']), mod('p2', 1, 'P', 40, ['B']),
                           mod('s1', 1, 'S', 60, ['C']), mod('s2', 1, 'S', 40, ['D'])]}
        rows = craftplan.catch(self.cat, page, 10, lambda m: m['id'] in ('p1', 's1'), None)
        self.assertAlmostEqual(rows[0][4], 0.84, places=12)
        self.assertAlmostEqual(rows[0][2], 0.6, places=12)
        self.assertAlmostEqual(rows[0][5], 0.4, places=12)          # после 40% превращений — Сфера усиления



class JewelPageTest(unittest.TestCase):
    """Самоцветы — страницы весов того же вида, что у вещей (кусок 3 работы «Самоцветы»): у каждой простой базы своя
    страница (bases), места — по классу (slots: 1 + 1, 2 + 2), варианты очернения — из очернённых свойств самоцвета (reveal),
    владык нет; у вещей всё как было."""

    def setUp(self):
        self.cat = real()
        if self.cat is None:
            self.skipTest('нет каталога версии %s с частью о крафте' % VERSION)

    def base(self, name):
        return craftplan.base_named(self.cat, name)

    def test_page_by_base_and_items_as_before(self):
        pages = self.cat['craft']['pages']
        for name, n in (('Ruby', (29, 21)), ('Emerald', (30, 44)), ('Sapphire', (23, 35)), ('Diamond', (70, 90))):
            page = craftplan.page_of(self.cat, self.base(name))
            self.assertEqual(page['bases'], [name])
            self.assertEqual(tuple(sum(1 for m in page['normal'] if m['side'] == s) for s in 'PS'), n, name)
            self.assertEqual({m['w'] for m in page['normal']}, {1}, name)            # равные веса — оценка
            self.assertTrue(page['equal'])
            self.assertEqual(page['slots'], {'magic': 1, 'rare': 2})
            self.assertEqual(craftplan.room(self.cat, page, 'normal'), 0)
            self.assertEqual(craftplan.reveal_part(page), 'desecrated')
            self.assertEqual(tuple(sum(1 for m in page['desecrated'] if m['side'] == s) for s in 'PS'), (29, 3))
            self.assertFalse(any(m.get('lord') for m in page['desecrated']))
        # утерянные (радиус — кусок 4) и вневременной (только уникальные) страниц не получают
        for name in ('Time-Lost Ruby', 'Time-Lost Diamond', 'Timeless Jewel'):
            self.assertIsNone(craftplan.page_of(self.cat, self.base(name)), name)
        # вещи: страница — та же, что по классу и роду (страниц с bases у вещей нет); места — общее правило
        for page in pages.values():
            if page['class'] != 'Jewel':
                self.assertNotIn('bases', page)
                self.assertEqual(craftplan.room(self.cat, page, 'rare'), 3)
                self.assertEqual(craftplan.room(self.cat, page, 'magic'), 1)
                self.assertEqual(craftplan.reveal_part(page), 'normal')
                self.assertTrue(all(m.get('lord') for m in page['desecrated']))
        ring = craftplan.page_of(self.cat, self.base('Ruby Ring'))
        self.assertEqual(ring['class'], 'Ring')
        self.assertEqual(craftplan.room(self.cat, None, 'rare'), 3)

    def test_one_tier_so_grades_give_the_same_pool(self):
        """Ступень у свойства самоцвета одна: порог Большой и Совершенной сферы оставляет ту же ступень — набор тот же,
        и ядро берёт младшую (keep_senior); у вещей порог набор меняет."""
        page = craftplan.page_of(self.cat, self.base('Sapphire'))
        ids = lambda lv: {m['id'] for m in craftplan.pool(page, 79, None, frozenset(), lv)}     # noqa: E731
        self.assertEqual(ids(0), ids(44))
        self.assertEqual(ids(0), ids(70))
        helmet = craftplan.page_of(self.cat, next(b for b in self.cat['bases'].values() if b['class'] == 'Helmet'
                                                  and 'int_armour' in b['tags']))
        self.assertNotEqual({m['id'] for m in craftplan.pool(helmet, 79, None, frozenset(), 0)},
                            {m['id'] for m in craftplan.pool(helmet, 79, None, frozenset(), 44)})

    def test_reveal_draws_three_jewel_options_without_lords(self):
        """Очернение самоцвета: три варианта из его очернённых свойств стороны (равные веса); шанс хоть одного нужного —
        перебором всех троек по порядку (не той же формулой)."""
        page = craftplan.page_of(self.cat, self.base('Sapphire'))
        self.assertEqual(craftplan.reveal_draws(self.cat, page, 79, 'P'), (3, False))
        pool = craftplan.pool(page, 79, 'P', frozenset(), 0, 'desecrated')
        self.assertEqual(len(pool), 29)
        aim = {m['id'] for m in pool if any(s[0] == 'maximum_energy_shield_+%' for s in m['st'])}
        self.assertTrue(aim)
        got = craftplan.reveal(self.cat, page, 79, 'P', frozenset(), lambda m: m['id'] in aim)
        hit = total = 0
        for a, b, c in __import__('itertools').permutations(range(len(pool)), 3):
            total += 1
            hit += any(pool[i]['id'] in aim for i in (a, b, c))
        self.assertAlmostEqual(got, hit / float(total), places=12)
        # без предзнаменования сторону выбирает случай: доля — вес набора очернённых стороны
        share = craftplan.side_share(page, 79, 'P', frozenset(), 0, ['P', 'S'])
        self.assertAlmostEqual(share, 29 / 32.0, places=12)
        self.assertEqual(craftplan.lord_lines(page, 79, 'P', None), [])
        self.assertEqual(len(craftplan.desecration_lines(page, 79, 'P')), 29)

    def test_one_more_place_while_the_crafted_line_stands(self):
        """Ремесленная «+1 допустимых свойств-суффиксов» (префикс эмоции Potent Liquid Contempt): пока она стоит, у
        суффиксов три места; уберут — свойство сверх предела остаётся, мест — 0 (не меньше)."""
        page = craftplan.page_of(self.cat, self.base('Sapphire'))
        game = craftplan.Game(self.cat)
        plus = next(r for r in page['crafted'] if r['id'] == 'CraftedJewelAdditionalSuffixAllowed')
        s1, s2, s3 = [r for r in page['normal'] if r['side'] == 'S'][:3]
        item = {'mods': [{'id': plus['id'], 'side': 'P', 'how': 'crafted', 'text': '?'},
                         {'id': s1['id'], 'side': 'S'}, {'id': s2['id'], 'side': 'S'}]}
        st = craftplan.state(game, item, page)
        self.assertEqual(st['more'], {'P': 0, 'S': 1})
        self.assertEqual(craftplan.free_of(self.cat, page, 'rare', st), {'P': 1, 'S': 1})
        over = {'mods': [{'id': x['id'], 'side': 'S'} for x in (s1, s2, s3)]}
        self.assertEqual(craftplan.free_of(self.cat, page, 'rare', craftplan.state(game, over, page)), {'P': 2, 'S': 0})


def new_catalog():
    """Текущий каталог проекта, если он — данные игры 1.0 (парные проверки); иначе None."""
    import pinned
    cat = gamedata.load(server.ROOT / 'catalog' / 'data') if pinned.new_world() else None
    return cat if cat and (cat.get('craft') or {}).get('pages') else None


def own_rows(cat, page, tags_list):
    """Какие строки страницы весов page бывают на базе с метками из tags_list — правилом, записанным заново (не вызовом
    craftplan.base_page): обычная и очернённая ступень каталога — gamedata.fits; исход сущности или жидкой эмоции — вариант
    средства с несколькими исходами на классе — fits, единственный исход — как есть; строка без записи в каталоге — как
    есть. {часть: [id]}."""
    index = {m['id']: m for fam in cat['mods'].values() for m in fam['mods']}
    fits = lambda rid: any(gamedata.fits(index[rid], tags) for tags in tags_list)        # noqa: E731
    out = {}
    for part in craftplan.PARTS:
        rows = page.get(part) or []
        field = {'essence': 'essence', 'perfect_essence': 'essence', 'crafted': 'emotion'}.get(part)
        many = {}
        for r in rows:
            if field and r['id'] in index:
                many[r.get(field) or r['id']] = many.get(r.get(field) or r['id'], 0) + 1
        out[part] = [r['id'] for r in rows if r['id'] not in index or fits(r['id'])
                     or (field and many[r.get(field) or r['id']] < 2)]
    return out


class BasePageTest(unittest.TestCase):
    """Набор страницы по базе предмета (задание 4 работы «Возможные свойства», 2026-12-16). Страница весов каталога — одна
    на класс (у доспеха — на класс и род): свойства всех баз класса вместе. С предметом «Крафт» считает по странице его
    базы (page_of): без ступеней, что на этой базе по таблице игры не выпадают (gamedata.fits: решает первая метка
    свойства, что есть у базы), и без вариантов сущности для другой базы. Сверка ведущей — на каждой падающей базе каждой
    страницы нет ни одной ступени, которой таблица игры говорит «нет», и есть все, которым «да»; на мире 0.5.5.10 и на
    данных игры 1.0."""

    def problems(self, cat):
        """Расхождения page_of с правилом own_rows на всех падающих базах всех страниц: [(страница, база, часть, лишние,
        недостающие)]; и сколько баз проверено."""
        index = {m['id']: m for fam in cat['mods'].values() for m in fam['mods']}
        out, n = [], 0
        for slug, page in sorted(cat['craft']['pages'].items()):
            for b in cat['bases'].values():
                if b.get('drop') != 'n' or craftplan.class_page(cat, b) is not page:
                    continue
                n += 1
                view, want = craftplan.page_of(cat, b), own_rows(cat, page, [b['tags']])
                for part in craftplan.PARTS:
                    have = [r['id'] for r in view.get(part) or ()]
                    extra = [i for i in have if i not in want[part]]
                    if part in ('normal', 'desecrated'):
                        # обычная и очернённая ступень — таблицей игры прямо: «нет» на странице базы не бывает
                        extra += [i for i in have if i in index and not gamedata.fits(index[i], b['tags'])]
                    miss = [i for i in want[part] if i not in have]
                    if extra or miss:
                        out.append((slug, b['name'], part, sorted(set(extra)), miss))
        return out, n

    def test_every_base_of_every_page_0_5_5_10(self):
        cat = real()
        if cat is None:
            self.skipTest('нет каталога версии %s с частью о крафте' % VERSION)
        bad, n = self.problems(cat)
        self.assertEqual(bad, [])
        self.assertGreater(n, 200)

    def test_every_base_of_every_page_1_0(self):
        cat = new_catalog()
        if cat is None:
            self.skipTest('текущие данные игры — не 1.0')
        bad, n = self.problems(cat)
        self.assertEqual(bad, [])
        self.assertGreater(n, 200)

    def test_staff_of_the_author_1_0(self):
        """«Раздирающий посох (Rending Staff)» автора на каталоге 1.0.0.3.2-early: на нём не бывает 20 из 73 ступеней префиксов
        страницы посохов (уровни камней чар огня, холода, молнии, физических) и 20 из 85 суффиксов (стихийные насыщения,
        заморозка, Горючесть, шок); у Сущности бесконечности — только интеллект. На уровне предмета 82 это 24,7% веса
        префиксов и 23,4% суффиксов. У «Звенящего посоха» без метки стихии — все ступени."""
        cat = new_catalog()
        if cat is None:
            self.skipTest('текущие данные игры — не 1.0')
        staff = craftplan.base_named(cat, 'Rending Staff')
        page, view = craftplan.class_page(cat, staff), craftplan.page_of(cat, staff)
        count = lambda p: tuple(sum(1 for m in p['normal'] if m['side'] == s) for s in 'PS')        # noqa: E731
        self.assertEqual((count(page), count(view)), ((73, 85), (53, 65)))
        weight = lambda p, s: sum(m['w'] for m in craftplan.pool(p, 82, s))        # noqa: E731
        self.assertEqual([round(100 * (1 - weight(view, s) / weight(page, s)), 1) for s in 'PS'], [24.7, 23.4])
        self.assertEqual(sorted(m['id'] for m in view['essence'] if 'Infinite' in m['essence']),
                         ['Intelligence2', 'Intelligence4', 'Intelligence6'])
        gone = {m['id'] for m in page['normal']} - {m['id'] for m in view['normal']}
        stats = lambda rows: {s[0] for m in rows for s in m['st']}        # noqa: E731
        self.assertIn('cold_spell_skill_gem_level_+', stats(m for m in page['normal'] if m['id'] in gone))
        self.assertNotIn('cold_spell_skill_gem_level_+', stats(view['normal']))
        self.assertIn('chaos_spell_skill_gem_level_+', stats(view['normal']))
        self.assertIs(craftplan.page_of(cat, craftplan.base_named(cat, 'Chiming Staff'))['normal'], page['normal'])

    def test_one_page_for_one_set_and_the_class_page_when_nothing_is_cut(self):
        """Тождество страницы — одно у баз с одним набором (память pool и прочих — по нему); ничего не убрано — сама страница
        класса (кольца, амулеты); у слота, где годится любая база набора (among), — ступени, что бывают хоть на одной.
        Мир 0.5.5.10."""
        cat = real()
        if cat is None:
            self.skipTest('нет каталога версии %s с частью о крафте' % VERSION)
        base = lambda name: craftplan.base_named(cat, name)        # noqa: E731
        for name in ('Iron Ring', 'Crimson Amulet', 'Ruby'):
            self.assertIs(craftplan.page_of(cat, base(name)), craftplan.class_page(cat, base(name)), name)
        self.assertIs(craftplan.page_of(cat, base('Chiming Staff')), craftplan.page_of(cat, base('Dark Staff')))
        self.assertIs(craftplan.page_of(cat, base('Withered Wand')), craftplan.page_of(cat, base('Withered Wand')))
        self.assertIsNot(craftplan.page_of(cat, base('Ashen Staff')), craftplan.page_of(cat, base('Gelid Staff')))
        staves = [b for b in cat['bases'].values() if b.get('class') == 'Staff' and b.get('drop') == 'n']
        page = craftplan.class_page(cat, base('Ashen Staff'))
        slot = craftplan.page_of(cat, base('Ashen Staff'), staves)
        self.assertEqual([m['id'] for m in slot['normal']], [m['id'] for m in page['normal']])
        self.assertEqual(slot['essence'], craftplan.page_of(cat, base('Chiming Staff'))['essence'])
        self.assertLess(len(craftplan.page_of(cat, base('Ashen Staff'))['normal']), len(slot['normal']))
        # чужой класс в among не в счёт: у кольца страница та же
        self.assertIs(craftplan.page_of(cat, base('Iron Ring'), staves), craftplan.class_page(cat, base('Iron Ring')))

    def test_essence_takes_the_variant_of_the_base_1_0(self):
        """Сущность, чей исход на классе — один из нескольких вариантов, даёт базе вариант, что на ней бывает: Сущность
        улучшения — рода доспеха базы (шлем на энергощит — энергощит), Сущность бесконечности — атрибут базы, Большая
        сущность битвы — меткость перчаток или оружия. Единственный исход средство даёт как есть, хоть на базе он сам не
        выпадает: Сущность истерии перчаткам — увеличение бонуса критического урона (по таблице игры — только амулеты),
        Малая сущность тела фокусу — здоровье, «Жидкое отвращение (Liquid Disgust)» Изумруду — свойство Сапфира. Каталог
        1.0.0.3.2-early (страницы poe2db 1.0 от 11.12.2026)."""
        cat = new_catalog()
        if cat is None:
            self.skipTest('текущие данные игры — не 1.0')
        view = lambda name: craftplan.page_of(cat, craftplan.base_named(cat, name))        # noqa: E731
        of = lambda name, word: sorted(m['id'] for m in view(name)['essence'] if word in m['essence'])        # noqa: E731
        self.assertEqual(of('Twig Circlet', 'Enhancement'),
                         ['LocalIncreasedEnergyShieldPercent2', 'LocalIncreasedEnergyShieldPercent4',
                          'LocalIncreasedEnergyShieldPercent5'])
        self.assertEqual(of('Twig Circlet', 'Infinite'), ['Intelligence2', 'Intelligence4', 'Intelligence6'])
        self.assertEqual(of('Iron Crown', 'Infinite'), ['Intelligence2', 'Intelligence4', 'Intelligence6',
                                                       'Strength2', 'Strength4', 'Strength6'])
        self.assertEqual(of('Torn Gloves', 'Greater Essence of Battle'), ['IncreasedAccuracy7'])
        self.assertEqual(of('Makeshift Crossbow', 'Greater Essence of Battle'), ['LocalIncreasedAccuracy7'])
        self.assertEqual(of('Torn Gloves', 'Hysteria'), ['CriticalMultiplier4'])
        self.assertEqual(of('Twig Focus', 'Essence of the Body'), ['IncreasedLife3'])
        self.assertEqual([m['id'] for m in view('Emerald')['crafted'] if m.get('emotion') == 'Liquid Disgust'], ['JewelLifeonKill'])
        self.assertIs(view('Emerald'), craftplan.class_page(cat, craftplan.base_named(cat, 'Emerald')))

    def test_item_lines_and_no_tags(self):
        """Свойство, что уже стоит на предмете, узнаётся по всей странице класса — со своими группами, даже если на этой
        базе его не бывает (отбор — о том, что может появиться). Меток нет — страница как есть; каталог без таблицы
        свойств (сверка сборщика catalog/test_build.py) — страница класса. Мир 0.5.5.10."""
        cat = real()
        if cat is None:
            self.skipTest('нет каталога версии %s с частью о крафте' % VERSION)
        staff = craftplan.base_named(cat, 'Reaping Staff')
        page, view = craftplan.class_page(cat, staff), craftplan.page_of(cat, staff)
        gone = next(m for m in page['normal'] if m['id'] not in {x['id'] for x in view['normal']})
        st = craftplan.state(craftplan.Game(cat), {'mods': [{'id': gone['id'], 'side': gone['side']}]}, view)
        self.assertEqual(st['mods'][0]['fams'], gone['fams'])
        self.assertEqual(st['taken'], frozenset(gone['fams']))
        self.assertIs(craftplan.class_of(view), page)
        self.assertIs(craftplan.base_page(cat, page, []), page)
        self.assertIs(craftplan.base_page(cat, page, [[]]), page)
        self.assertIs(craftplan.page_of({'craft': cat['craft']}, staff), page)
        self.assertIs(craftplan.base_page(cat, view, [staff['tags']]), view)        # отбор отобранной — она же


if __name__ == '__main__':
    unittest.main()
