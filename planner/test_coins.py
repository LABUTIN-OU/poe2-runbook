# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Монеты Просперо Убийцы — место плана (работа «Монеты Просперо», 2026-12-19; макет принят: «Да, строить»): каталог
(база, семейства домена игры 40, уровень появления ступени, имена суффиксов), чтение копии, место «Монеты» (есть только у
плана с узлом «Клинок Просперо» или с целями-монетами), ячейки (2 — от узла: у плана — с шага восхождения, у героя — по
журналу), цели по суффиксу, окно на копию, «Надеть», ряд «Игры», статы героя.
Копии — собраны из строк самой игры (русский клиент) по образцу копий вещей: настоящей копии монеты ещё нет ни у кого из
нас; её вид — прочитать на первой монете автора (заголовок префикса без имени здесь — в обоих вероятных видах).
Запуск: python -X utf8 -m unittest planner.test_coins"""
import gzip
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buildcheck  # noqa: E402
import buildplan  # noqa: E402
import coins  # noqa: E402
import craftdesk  # noqa: E402
import gamedata  # noqa: E402
import herostats  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import itemtext  # noqa: E402
import places  # noqa: E402
import server  # noqa: E402
import slotwear  # noqa: E402

ROOT = os.path.dirname(HERE)
_CAT = []


def catalogue():
    if not _CAT:
        _CAT.append(gamedata.load(os.path.join(ROOT, 'catalog', 'data')))
    return _CAT[0]


def need_coins(case):
    cat = catalogue()
    if not cat or not (cat.get('coins') or {}).get('names'):
        case.skipTest('в каталоге нет монет Просперо')
    return cat


TOX = 'AssassinCoinOverwhelmingToxicity|suffix|number_of_additional_poison_stacks pathfinder_poison_duration_+%_final|40'
MERCY = 'PoisonMagnitudePerShade|suffix|poison_effect_+%_per_shade_you_have|40'
HARMONY = 'DamageRemovedFromManaBeforeLife|suffix|base_damage_removed_from_mana_before_life_%|40'
SMITH_ES = 'MaximumEnergyShieldFromBodyArmour|suffix|maximum_energy_shield_from_body_armour_+%|40'
REAPER = ('AssassinCoinReaper|suffix|consume_all_power_charges_on_entering_stealth_to_gain_reapers_touch_per_power_charge_'
          'consumed|40')


def coin(suffix_name, suffix_lines, prefix_line, ilvl=79, quoted=False):
    """Копия монеты (Ctrl+Alt+C, русский клиент): префикс без имени — без кавычек или с пустыми (quoted)."""
    head = '{ Префикс "" (Уровень: 1) }' if quoted else '{ Префикс (Уровень: 1) }'
    return '\n'.join(['Класс предмета: Монеты', 'Редкость: Волшебный', 'Монета Просперо - %s' % suffix_name, '--------',
                      'Уровень предмета: %d' % ilvl, '--------', head, prefix_line,
                      '{ Суффикс "- %s" (Уровень: 1) }' % suffix_name] + list(suffix_lines) + ['--------', 'Осквернено', ''])


TOX_DEX = coin('Чрезвычайная токсичность', ['На цели одновременно может действовать +1 ваших ядов',
                                           'Длительность яда на 20% меньше'], '+19 к ловкости')
TOX_STR = coin('Чрезвычайная токсичность', ['На цели одновременно может действовать +1 ваших ядов',
                                           'Длительность яда на 20% меньше'], '+12 к силе', quoted=True)
TOX_INT = TOX_STR.replace('+12 к силе', '+12 к интеллекту')
HARMONY_CHAOS = coin('Внутренняя гармония', ['22% от получаемого урона берется сначала из маны вместо здоровья'],
                     '+9% к сопротивлению хаосу')
MERCY_LIFE = coin('No Mercy', ['9% увеличение силы накладываемого вами яда за каждую имеющуюся у вас тень'],
                  '5% увеличение максимума здоровья')
HARMONY_DEX = coin('Внутренняя гармония', ['22% от получаемого урона берется сначала из маны вместо здоровья'], '+19 к ловкости')
SMITH_CHAOS = coin("Smith's Masterwork", ['64% увеличение энергетического щита от надетого нательного доспеха'], '+5% к сопротивлению хаосу')
LUCKY_ID = 'physical_damage_is_lucky'
LUCKY = coin('Weapon Mastery: Conviction', ['Физический урон от ударов удачлив'], '+12 к силе')
LUCKY_DEX = coin('Weapon Mastery: Conviction', ['Физический урон от ударов удачлив'], '+19 к ловкости')
LUCKY_CHAOS = coin('Weapon Mastery: Conviction', ['Физический урон от ударов удачлив'], '+9% к сопротивлению хаосу')
ATTACK_KEY = 'attack_damage_+%'
HARMONY_ATTACK = coin('Внутренняя гармония', ['22% от получаемого урона берется сначала из маны вместо здоровья'],
                      '18(15-20)% увеличение урона от атак')
SPLASH_ID = 'melee_splash'
PLAN_CHAOS = coin('A Solid Plan', ['35% увеличение эффективности удержания ресурсов умениями'], '+11% к сопротивлению хаосу')


class CatalogueTest(unittest.TestCase):
    """Каталог: база монеты с меткой раздела игры, семейства монет садятся только на неё, ступень — с уровня появления."""

    def test_coin_base_and_families(self):
        cat = need_coins(self)
        base = next(b for b in cat['bases'].values() if b['class'] == coins.CLASS)
        self.assertEqual(base['tags'], ['default', 'domain:40'])
        fams = {k: f for k, f in cat['mods'].items() if k.endswith('|40')}
        self.assertGreater(len(fams), 200)
        ring = next(b for b in cat['bases'].values() if b['class'] == 'Ring')
        # свойство монеты не бывает на кольце, свойство кольца — на монете
        self.assertTrue(gamedata.fits(fams[TOX]['mods'][0], base['tags']))
        self.assertFalse(gamedata.fits(fams[TOX]['mods'][0], ring['tags']))
        self.assertFalse(any(gamedata.fits(m, base['tags']) for k, f in cat['mods'].items() if not k.endswith('|40')
                             for m in f['mods']))
        # вторая ступень префикса — с уровня появления (Mods.SpawnLevel_Override), первая — с 1
        life = fams['MaximumLifeIncreasePercent|prefix|maximum_life_+%|40']
        self.assertEqual([(m['level'], m['vals']) for m in life['mods']], [(1, [[3, 5]]), (79, [[4, 7]])])
        self.assertEqual(coins.level(cat, REAPER), 76)
        self.assertEqual(coins.level(cat, TOX), 1)

    def test_names_from_the_client(self):
        cat = need_coins(self)
        self.assertEqual(coins.title(cat, TOX), 'Чрезвычайная токсичность (Overwhelming Toxicity)')
        # русский клиент пишет имя по-английски — одно английское
        self.assertEqual(coins.title(cat, MERCY), 'No Mercy')
        self.assertEqual(coins.name(cat, REAPER, 'de'), 'Sensenmann')
        # имя монеты, которого нет в таблицах имён игры, — в пакете имён языка (по нему страница называет пару); имя,
        # что таблицы уже знают (узел восхождения с тем же английским: «Far Shot» — у узла и у монеты переводы разные), — своё
        de = gamedata.names_pack(cat, 'de')['names']
        self.assertEqual(de.get('Reaper'), 'Sensenmann')
        raw = json.loads(gzip.decompress((Path(cat['dir']) / 'names-de.json.gz').read_bytes()))['names']
        self.assertEqual(de.get('Far Shot'), raw.get('Far Shot'))
        self.assertEqual(coins.lines(cat, MERCY, 'ru'), ['8–10% увеличение силы накладываемого вами яда за каждую имеющуюся у вас тень'])
        self.assertEqual(coins.lines(cat, TOX, 'en'), ['Targets can be affected by +1 of your Poisons at the same time',
                                                       '20% less Poison Duration'])
        # одно имя — три свойства: три строки выбора (русское имя клиент получил в 1.0.1)
        smith = [o for o in coins.options(cat, 'ru') if o['name'] == 'Шедевр кузнеца']
        self.assertEqual(len(smith), 3)
        self.assertIn(SMITH_ES, [o['fam'] for o in smith])


class CopyTest(unittest.TestCase):
    """Копия монеты: класс, база, семейства префикса и суффикса, уровень предмета, осквернена."""

    def test_both_prefix_heads(self):
        cat = need_coins(self)
        itemcopy.use_catalog(cat)
        for text, fam, stats in ((TOX_DEX, TOX, {'dex': 19}), (TOX_STR, TOX, {'str': 12})):
            it = itemcopy.identify(cat, itemcopy.parse(text))
            self.assertTrue(coins.is_coin(it))
            self.assertEqual((it['ilvl'], it['corrupted']), (79, True))
            self.assertEqual(coins.fam_of(it), fam)
            self.assertEqual([m['gen'] for m in it['mods']], ['prefix', 'suffix'])
            self.assertEqual(itemstats.passport(cat, it)['stats'], stats)

    def test_turkish_client_copy(self):
        """Копия турецкого клиента (у игры 1.0 он есть): подписи — слой языка каталога (copy), строки свойств — шаблоны
        игры этого языка; класс монет у турецкого клиента — «Coin», база — «Prospero'nun Sikkesi»."""
        cat = need_coins(self)
        tr = (cat.get('lang') or {}).get('tr')
        if not tr or not (tr.get('copy') or {}).get('class'):
            self.skipTest('в каталоге нет турецкого клиента')
        c, st = tr['copy'], tr['stats']

        def line(key, n):
            return st[key][0].replace('#', str(n), 1)
        name = coins.name(cat, HARMONY, 'tr')
        word = next(w for w, cid in tr['classes'].items() if cid == coins.CLASS)
        text = '\n'.join(['%s: %s' % (c['class'], word), '%s: Büyülü' % c['rarity'],
                          '%s - %s' % (tr['bases']["Prospero's Coin"], name), '--------', '%s: 79' % c['ilvl'], '--------',
                          '{ %s (%s) }' % (c['prefix'].replace(' "{0}"', ''), c['rank'].format(1).strip('()')),
                          line('base_chaos_damage_resistance_%', 9),
                          '{ %s (%s) }' % (c['suffix'].format('- ' + name), c['rank'].format(1).strip('()')),
                          line('base_damage_removed_from_mana_before_life_%', 22), '--------', c['corrupted'], ''])
        itemcopy.use_catalog(cat)
        it = itemcopy.identify(cat, itemcopy.parse(text))
        self.assertEqual((it.get('cls_id'), it.get('base_en'), it.get('rarity'), it.get('ilvl'), it.get('corrupted')),
                         (coins.CLASS, "Prospero's Coin", 'magic', 79, True))
        self.assertEqual(coins.fam_of(it), HARMONY)


def plan_doc(goals=(), node=True, first_asc='clearfell'):
    steps = [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'}, {'id': 'clearfell', 'zone': 'G1_2', 'name': 'Клирфелл'},
             {'id': 'grelwood', 'zone': 'G1_4', 'name': 'Грельвуд'}]
    nodes = [{'id': 'AscendancyShadow1Notable1'}, {'id': 'AscendancyShadow1Notable5' if node else 'AscendancyShadow1Notable6'}]
    return {'steps': steps,
            'hero': {'class': 'Shadow', 'ascendancy': 'Assassin'},
            'stages': [{'id': 'all', 'name': 'Общий', 'tree': 'none', 'ascendancy': 'asc', 'kind': 'dex_armour',
                        'stats': {'order': [], 'sum': ['res_fire'], 'tie': []},
                        'slotStats': {'coins': {'order': ['life'], 'sum': ['dex', 'res_chaos'], 'tie': []}}}],
            'tree': {'phases': [{'id': 'none', 'name': 'Без узлов', 'nodes': []}]},
            'ascendancy': {'phases': [{'id': 'asc', 'name': 'Восхождение', 'nodes': nodes}]},
            'goals': [{'id': 'asc1', 'kind': 'ascension', 'title': 'Восхождение (Ascendancy)', 'need': first_asc}] + list(goals)}


class PlaceTest(unittest.TestCase):
    """Место «Монеты» — только у плана с узлом или с целями-монетами; ячейки плана — с шага восхождения."""

    def test_place_only_when_wanted(self):
        cat = need_coins(self)
        with_node = places.apply(cat, plan_doc())
        self.assertIn(coins.ID, [s['id'] for s in with_node['slots']])
        self.assertEqual(next(s for s in with_node['slots'] if s['id'] == coins.ID)['takes'], [coins.CLASS])
        bare = places.apply(cat, plan_doc(node=False))
        self.assertNotIn(coins.ID, [s['id'] for s in bare['slots']])
        goal = {'id': 'c1', 'slot': coins.ID, 'fam': TOX, 'title': coins.title(cat, TOX), 'need': 'grelwood'}
        self.assertIn(coins.ID, [s['id'] for s in places.apply(cat, plan_doc([goal], node=False))['slots']])
        self.assertIn(coins.ID, places.ids_of({'slots': []}))

    def test_plan_cells_from_the_ascension_step(self):
        cat = need_coins(self)
        plan = plan_doc()
        self.assertEqual(coins.open_at(plan, cat), 1)
        self.assertEqual([coins.plan_cells(plan, p, cat) for p in range(3)], [0, 2, 2])
        self.assertIsNone(coins.open_at(plan_doc(node=False), cat))
        # строка «Ячейки» карточки редактора: узел парой названий клиентов, шаг — по восхождению плана
        cells = buildplan.coin_cells(cat, plan)
        self.assertEqual((cells['title'], cells['n'], cells['at']),
                         ("Клинок Просперо (Prospero's Blade)", 2, plan['steps'][1]['id']))

    def test_goal_fits_by_suffix(self):
        cat = need_coins(self)
        itemcopy.use_catalog(cat)
        it = itemcopy.identify(cat, itemcopy.parse(TOX_DEX))
        goal = {'id': 'c1', 'slot': coins.ID, 'fam': TOX, 'title': 'Чрезвычайная токсичность (Overwhelming Toxicity)'}
        self.assertTrue(slotwear.fits(goal, it))
        self.assertFalse(slotwear.fits(dict(goal, fam=MERCY), it))


class CheckTest(unittest.TestCase):
    """«Проверка» о монетах (лист 4 макета): только то, чего в игре не сделать, и одно к сведению."""

    def test_findings(self):
        cat = need_coins(self)

        def mk(gid, fam, need):
            return {'id': gid, 'slot': coins.ID, 'fam': fam, 'title': coins.title(cat, fam), 'need': need}

        def run(goals, node=True):
            return buildcheck.coin_findings(cat, places.apply(cat, plan_doc(goals, node=node)))
        # три монеты на две ячейки к шагу «Грельвуд»: одна строка, все три цели — её кнопками
        three = run([mk('a', TOX, 'grelwood'), mk('b', MERCY, 'grelwood'), mk('c', HARMONY, 'grelwood')])
        self.assertEqual([(f['goal'], f['level'], f['text'], f['where']) for f in three],
                         [(g, 'bad', '3 монеты вместе не надеть: ячеек 2', 'шаг «Грельвуд»') for g in 'abc'])
        # монета раньше узла: план берёт «Клинок Просперо» на шаге «Клирфелл»
        self.assertEqual([(f['goal'], f['text']) for f in run([mk('e', TOX, 'riverbank')])],
                         [('e', 'Монету раньше узла «Клинок Просперо» не надеть: план берёт его на шаге «Клирфелл»')])
        # узла в плане нет вовсе
        self.assertEqual([f['text'] for f in run([mk('f', TOX, 'grelwood')], node=False)],
                         ['Монету не надеть: план не берёт узел «Клинок Просперо»'])
        # название набрано, суффикса из данных игры у цели нет
        self.assertEqual([f['text'] for f in run([{'id': 'g', 'slot': coins.ID, 'title': 'Монета мечты', 'need': 'grelwood'}])],
                         ['Монеты с таким названием в данных игры нет — выберите её из списка'])
        # к сведению: «Жнец» бывает только с уровня предмета 76, а боссы с монетой до шага ниже уровнем
        self.assertEqual([(f['goal'], f['level'], f['text']) for f in run([mk('h', REAPER, 'grelwood')])],
                         [('h', 'note', 'Такая монета бывает только с уровня предмета 76: у боссов с монетой до шага «Грельвуд» '
                                        'уровень ниже')])
        # две монеты плана после узла — замечаний нет
        self.assertEqual(run([mk('a', TOX, 'grelwood'), mk('b', MERCY, 'grelwood')]), [])


LOG = [
    '2026/11/11 20:07:03 1 a [DEBUG Client 1] Generating level 1 area "G1_1" with seed 1',
    '2026/11/11 20:07:03 1 a [INFO Client 1] [SCENE] Set Source [Берег реки]',
    '2026/11/11 20:08:00 1 a [INFO Client 1] : Проба (Тень) достигает 2 уровня',
    '2026/11/11 20:09:00 1 a [INFO Client 1] : Проба (Тень) достигает 40 уровня',
    '2026/11/11 20:10:55 1 a [DEBUG Client 1] Generating level 2 area "G1_2" with seed 5',
    '2026/11/11 20:10:56 1 a [INFO Client 1] [SCENE] Set Source [Клирфелл]']
TAKE = '2026/11/11 20:11:00 1 a [INFO Client 1] Successfully allocated passive skill id: %s, name: Клинок Просперо'


class AppCoinTest(unittest.TestCase):
    """Путь на программе: копия → окно → «Надеть» → «Игра» — правила окна макета (лист 3): цель плана в пустую ячейку,
    вместо монеты не из плана, та же монета хуже, ячейки заняты монетами плана; до узла — «ПОЗЖЕ»."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.log, self.plan, self.runs = root / 'Client.txt', root / 'plan.json', root / 'runs'
        cat = catalogue()
        goals = [{'id': 'c-tox', 'slot': coins.ID, 'fam': TOX, 'title': coins.title(cat, TOX) if cat else 'x', 'need': 'clearfell'},
                 {'id': 'c-mercy', 'slot': coins.ID, 'fam': MERCY, 'title': coins.title(cat, MERCY) if cat else 'y',
                  'need': 'grelwood'}]
        self.plan.write_text(json.dumps(plan_doc(goals), ensure_ascii=False), encoding='utf-8')
        self.log.write_text('\n'.join(LOG) + '\n', encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def start(self, node=True):
        need_coins(self)
        if node:
            with open(self.log, 'a', encoding='utf-8') as fh:
                fh.write(TAKE % 'AscendancyShadow1Notable1' + '\n' + TAKE % 'AscendancyShadow1Notable5' + '\n')
        app = server.App(self.log, self.plan, self.runs)
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        if not any(s.get('id') == coins.ID for s in app.plan.get('slots') or ()):
            self.fail('у плана нет места «Монеты»')
        return app

    def start_with(self, lst, goals=()):
        """Программа с планом, где список монет — lst, а цели-монеты — goals: [(id, семейство, к какому шагу)]."""
        cat = need_coins(self)
        doc = json.loads(self.plan.read_text(encoding='utf-8'))
        doc['stages'][0]['slotStats'][coins.ID] = lst
        doc['goals'] = [g for g in doc['goals'] if g.get('slot') != coins.ID] + [
            {'id': gid, 'slot': coins.ID, 'fam': fam, 'title': coins.title(cat, fam), 'need': need} for gid, fam, need in goals]
        self.plan.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
        return self.start()

    def answers(self, app, text, ts, **on):
        """Что окно говорит о монете каждой ячейке: {N: (вид ответа, причина)}, и вся копия. on — что надеть сперва:
        c1, c2 — копии монет ячеек 1 и 2 (None — ячейка пуста)."""
        for n, name in ((1, 'c1'), (2, 'c2')):
            if name in on:
                with app.cond:
                    app.wear({'forget': coins.cell_key(n)})
        for n, name in ((1, 'c1'), (2, 'c2')):
            if on.get(name):
                self.copy(app, on[name], ts + n)
                with app.cond:
                    self.assertTrue(app.wear({'row': 'coin:%d' % n}))
        with app.cond:
            app.copy_pick = None
        cp = self.copy(app, text, ts + 9)
        return {r['cell']['n']: (r['answer']['kind'], r['answer']['why']) for r in cp['rows']}, cp

    def copy(self, app, text, ts):
        self.assertTrue(app.take_copy(text, ts=ts))
        t0 = time.time()
        while True:
            with app.cond:
                cp = app.view(bosses=False)['copy']
            if not cp.get('pending') or time.time() - t0 > 120:
                return cp
            time.sleep(0.05)

    def wear(self, app):
        with app.cond:
            cp = app.view(bosses=False)['copy']
            return app.wear({'row': cp['pick']})

    def test_before_the_node(self):
        app = self.start(node=False)
        cp = self.copy(app, TOX_DEX, 100.0)
        self.assertEqual(([r['row'] for r in cp['rows']], cp['answer']['kind']), (['coin:'], 'later'))
        self.assertIn('Клинок Просперо', cp['answer']['why'])
        with app.cond:
            v = app.view(bosses=False)
        self.assertEqual([(t['n'], t['open']) for t in v['coins']['tiles']], [(1, False), (2, False)])
        self.assertIn('Клинок Просперо', v['coins']['tiles'][0]['why'])

    def test_window_rules_and_wear(self):
        app = self.start()
        # цель плана — в пустую ячейку 1
        cp = self.copy(app, TOX_DEX, 100.0)
        self.assertEqual(cp['name'], 'Чрезвычайная токсичность')
        self.assertEqual((cp['pick'], cp['answer']['kind'], cp['answer']['why']),
                         ('coin:1', 'wear', 'цель плана · в пустую ячейку 1'))
        self.assertTrue(self.wear(app))
        self.assertIn('coins/1', app.run.worn)
        # та же монета, хуже по списку места — «ПРОДАТЬ · такая же в ячейке 1 лучше»
        cp = self.copy(app, TOX_INT, 200.0)
        self.assertEqual((cp['pick'], cp['answer']['kind'], cp['answer']['why']),
                         ('coin:1', 'sell', 'такая же в ячейке 1 лучше'))
        # с силой — лучше: первым в списке места здоровье, а 12 силы — это 24 здоровья
        cp = self.copy(app, TOX_STR, 250.0)
        life = next(ln for ln in cp['rows'][0]['st']['lines'] if ln['id'] == 'life')
        self.assertEqual((cp['pick'], cp['answer']['kind'], cp['answer']['why'], life['heroNew'] - life['hero']), ('coin:1', 'wear', 'лучше надетой', 24))
        # монета не из плана — в пустую ячейку 2: в ней есть сопротивление хаосу из списка места (ловкость сверх нужды плана
        # программа не считает — у этого плана нужды в ловкости нет)
        cp = self.copy(app, HARMONY_CHAOS, 300.0)
        self.assertEqual((cp['pick'], cp['answer']['kind'], cp['answer']['why']), ('coin:2', 'wear', 'в пустую ячейку 2'))
        self.assertTrue(self.wear(app))
        # вторая цель плана — вместо монеты не из плана (ячейка 2), хотя сопротивление хаосу уходит
        cp = self.copy(app, MERCY_LIFE, 400.0)
        self.assertEqual((cp['pick'], cp['answer']['kind'], cp['answer']['why']), ('coin:2', 'wear', 'цель плана'))
        row = next(r for r in cp['rows'] if r['row'] == cp['pick'])
        self.assertEqual(row['answer']['vs'][0]['name'], 'Внутренняя гармония')
        self.assertTrue(self.wear(app))
        # обе ячейки — монеты плана: монета не из плана — «ПРОДАТЬ · ячейки заняты монетами плана»
        cp = self.copy(app, PLAN_CHAOS, 500.0)
        self.assertEqual((cp['answer']['kind'], cp['answer']['why']), ('sell', 'ячейки заняты монетами плана'))
        with app.cond:
            v = app.view(bosses=False)
        self.assertEqual(v['coins']['fit'], {'c-tox': 1, 'c-mercy': 2})
        self.assertEqual([(t['n'], t['item']['name'], t['open']) for t in v['coins']['tiles']],
                         [(1, 'Чрезвычайная токсичность', True), (2, 'No Mercy', True)])
        # монеты — вещи героя: ловкость монеты в ячейке 1 идёт в его атрибуты
        self.assertIn('coins:1', herostats.hero_keys(app.plan))
        # «Снять» в карточке ячейки: цель этой монеты, отмеченная и рукой, снова не взята; цель другой — как была
        for gid in ('c-tox', 'c-mercy'):
            self.assertTrue(app.mark(gid, 2))
        with app.cond:
            self.assertTrue(app.wear({'forget': 'coins/2'}))
        self.assertNotIn('coins/2', app.run.worn)
        self.assertEqual((app._status('c-tox'), app._status('c-mercy')), (2, 0))

    def test_weaker_of_two_coins_outside_the_plan(self):
        """Обе ячейки — монеты не из плана: окно сразу предлагает ту, где монета слабее, а не первую по номеру. Раньше монета
        лучше второй и хуже первой получала «ПРОДАТЬ» (слово автора 2026-12-22: «всегда говорит что все плохие»)."""
        app = self.start()
        # не «Внутренняя гармония»: её урон из маны вместо здоровья с 1.0.1.45 — выживаемость героя, и она здесь сильнее обеих
        for n, (text, ts) in enumerate(((PLAN_CHAOS, 100.0), (LUCKY_DEX, 200.0)), 1):
            self.assertEqual(self.copy(app, text, ts)['pick'], 'coin:%d' % n)
            with app.cond:
                self.assertTrue(app.wear({'row': 'coin:%d' % n}))
        cp = self.copy(app, SMITH_CHAOS, 300.0)
        rows = {r['row']: r['answer']['kind'] for r in cp['rows']}
        self.assertEqual(rows, {'coin:1': 'sell', 'coin:2': 'wear'})
        self.assertEqual((cp['pick'], cp['answer']['kind'], cp['answer']['why']), ('coin:2', 'wear', 'лучше надетой'))

    def test_property_without_a_number(self):
        """«Физический урон от ударов удачлив» — свойство без числа: стоит в списке монет — считается (на монете есть или
        нет), в строке ответа — пометка flag (страница рисует стрелку, а не «нет → 1»)."""
        cat = need_coins(self)
        self.assertTrue(gamedata.is_flag(cat, LUCKY_ID))
        self.assertFalse(gamedata.is_flag(cat, 'attack_damage_+%'))
        app = self.start_with({'order': [LUCKY_ID], 'sum': ['res_chaos'], 'tie': []})
        cp = self.copy(app, LUCKY, 100.0)
        self.assertEqual((cp['pick'], cp['answer']['kind'], cp['answer']['why']), ('coin:1', 'wear', 'в пустую ячейку 1'))
        line = next(l for l in cp['rows'][0]['st']['lines'] if l['id'] == LUCKY_ID)
        self.assertEqual((line['now'], line['new'], line['d'], line.get('flag'), line['group']), (0, 1, 1.0, True, 'order'))
        self.assertTrue(self.wear(app))
        # карточка ячейки: у надетой монеты та же пометка (страница рисует галочку вместо «1 · сейчас до 1»)
        with app.cond:
            tile = app.view(bosses=False)['coins']['tiles'][0]
        self.assertEqual([(l['id'], l['value'], l.get('flag')) for l in tile['item']['lines']], [(LUCKY_ID, 1, True)])
        # монета с числом из «складываются» против удачливого урона из «решают по порядку» — хуже
        with app.cond:
            app.copy_pick = None
        cp = self.copy(app, PLAN_CHAOS, 200.0)
        row = next(r for r in cp['rows'] if r['row'] == 'coin:1')
        self.assertEqual((row['answer']['kind'], [l['id'] for l in row['st']['lines']][:1]), ('sell', [LUCKY_ID]))
        # в паспорте вещи — единица; строку с числом правка не трогает
        self.assertEqual(itemstats.number(itemstats.passport(app.catalog, itemcopy.identify(app.catalog, itemcopy.parse(LUCKY))), LUCKY_ID), 1)

    def test_a_coin_that_reads_the_worn_body_armour(self):
        """Монета «Получает дополнительный максимум здоровья в размере 35% от энергетического щита на надетом нательном доспехе» — та
        же строка игры, что у узла восхождения: прибавка — от щита надетого доспеха, целым (94 × 35% = 32), и меняется с ним. Здоровья
        в списке монет нет — строка названа в «не в счёт» словами игры, а не числом здоровья."""
        cat = need_coins(self)
        fam = next((k for k, f in cat['mods'].items() if k.endswith('|40') and 'gain_%_life_from_body_es' in (f.get('lines') or ())), None)
        if fam is None:
            self.skipTest('такой монеты в данных игры нет')
        said = 'Получает дополнительный максимум здоровья в размере 35% от энергетического щита на надетом нательном доспехе'
        blood = coin(coins.name(cat, fam, 'ru'), [said], '+19 к ловкости')

        def body(es):
            return '\n'.join(['Класс предмета: Нательные доспехи', 'Редкость: Редкий', 'Проба', 'Плащ подпольщика', '--------',
                              'Энергетический щит: %d' % es, '--------', 'Уровень предмета: 60', '--------',
                              '{ Префикс "Здоровый" (Уровень: 1) — Здоровье }', '+20(10-29) к максимуму здоровья', ''])
        app = self.start_with({'order': [], 'sum': ['life', 'res_chaos'], 'tie': []})
        for ts, es, gain in ((90.0, 94, 32), (190.0, 200, 70)):
            self.copy(app, body(es), ts)
            with app.cond:
                self.assertTrue(app.wear({'row': 'slot:body:'}))
            cp = self.copy(app, blood, ts + 10)
            life = next(ln for ln in cp['rows'][0]['st']['lines'] if ln['id'] == 'life')
            self.assertEqual((life['heroNew'] - life['hero'], life['now'], life['new'], life['byHero'], cp['answer']['kind']),
                             (gain, 0, 0, True, 'wear'))
            self.assertNotIn(said, [o.get('line') for o in cp['rows'][0]['answer']['offs']])
        app = self.start_with({'order': [], 'sum': ['res_chaos'], 'tie': []})
        offs = self.copy(app, blood, 400.0)['rows'][0]['answer']['offs']
        self.assertEqual([(o['kind'], str(o['text'])) for o in offs], [('stat', 'не в счёт: ловкость'), ('text', 'не в счёт: ' + said)])

    def test_a_coin_that_raises_the_armour_of_the_worn_body(self):
        """Монеты «На 24% больше брони от надетого нательного доспеха» и «80% увеличение брони от …»: своего числа брони на монете
        нет — разница строки показана числом героя (byHero), а не «+0». План держит в списке само свойство монеты — оно в
        строке о герое, и среди «не в счёт» его нет."""
        cat = need_coins(self)
        base = next(v for k, v in cat['lang']['ru']['bases'].items() if k == 'Rusted Cuirass')
        body = '\n'.join(['Класс предмета: Нательные доспехи', 'Редкость: Редкий', 'Проба', base[0] if isinstance(base, list) else base,
                          '--------', 'Броня: 1000', '--------', 'Энергетический щит: 200', '--------', 'Уровень предмета: 60', '--------',
                          '{ Префикс "Здоровый" (Уровень: 1) — Здоровье }', '+20(10-29) к максимуму здоровья', ''])
        for gid, sid in (('ascendancy_titan_damage_reduction_rating_from_body_armour_+%_final', 'armour'), ('body_armour_+%', 'armour'),
                         ('gain_%_life_from_body_es', 'life')):
            fam = next((k for k, f in cat['mods'].items() if k.endswith('|40') and gid in (f.get('lines') or ())), None)
            if fam is None:
                self.skipTest('монеты с %s в данных игры нет' % gid)
            v = cat['mods'][fam]['mods'][-1]['vals'][0][1]
            said = cat['lang']['ru']['stats'][gid][0].replace('#', str(v)).replace('  ', ' ')
            text = coin(coins.name(cat, fam, 'ru'), [said], '+19 к ловкости')
            for lst in ([sid, 'res_chaos'], [gamedata.prop_id(cat, gid), 'res_chaos']):
                app = self.start_with({'order': [], 'sum': lst, 'tie': []})
                self.copy(app, body, 90.0)
                with app.cond:
                    self.assertTrue(app.wear({'row': 'slot:body:'}))
                row = self.copy(app, text, 100.0)['rows'][0]
                self.assertEqual((row['answer']['kind'], [str(o['text']) for o in row['answer']['offs']]), ('wear', ['не в счёт: ловкость']),
                                 (gid, lst))
                if lst[0] != sid:
                    continue
                ln = next(ln for ln in row['st']['lines'] if ln['id'] == sid)
                gain = ln['heroNew'] - ln['hero']
                self.assertEqual((ln['now'], ln['new'], gain, ln['byHero']), (0, 0, 10 * v if sid == 'armour' else 2 * v, True), gid)
                # надели — плитка и карточка монеты говорят то же: сколько у героя с ней и без неё, и свойство работает на билд
                self.assertTrue(self.wear(app))
                with app.cond:
                    item = app.view(bosses=False)['coins']['tiles'][0]['item']
                self.assertEqual([(x['id'], x['hero'] - x['without'], x['byHero']) for x in item['lines']], [(sid, gain, True)], gid)
                self.assertEqual([c['stat'] for c in item['bar'] if c['q']], [sid], gid)
                with app.cond:
                    app.wear({'forget': coins.cell_key(1)})

    def test_a_line_of_several_stats_is_told_apart(self):
        """Префикс «10% увеличение глобальной брони, уклонения и энергетического щита» — строка на три стата. В списке одна броня —
        уклонение героя растёт тоже и внутри его выживаемости, а энергощита у него нет: «не в счёт» назван он один; в списке сама
        строка — она учтена вся, и «не в счёт» о ней нет."""
        cat, gid = need_coins(self), 'global_armour_evasion_energy_shield_+%'
        if not any(k.endswith('|40') and gid in (f.get('lines') or ()) for k, f in cat['mods'].items()):
            self.skipTest('монеты с такой строкой в данных игры нет')
        said = cat['lang']['ru']['stats'][gid][0].replace('#', '10')
        text = coin(coins.name(cat, MERCY, 'ru'), ['+12% к сопротивлению хаосу'], said)
        got = []
        for sid in ('armour', gamedata.prop_id(cat, gid)):
            row = self.copy(self.start_with({'order': [], 'sum': [sid], 'tie': []}), text, 100.0)['rows'][0]
            got.append(sorted(str(o['text']) for o in row['answer']['offs'] if 'хаос' not in str(o['text'])))
        self.assertEqual(got, [['не в счёт: энергетический щит'], []])

    def test_second_coin_with_a_property_without_a_number(self):
        """Случай 2026-12-24: в ячейке 1 — монета с «Физический урон от ударов удачлив», в ячейке 2 — с уроном от атак.
        Вторая такая же героя не усиливает: ячейке 2 — «хуже надетой», а не «лучше надетой»."""
        cat = need_coins(self)
        attack = gamedata.prop_id(cat, ATTACK_KEY)
        app = self.start_with({'order': [LUCKY_ID], 'sum': [attack, 'res_chaos'], 'tie': []})

        def line(cp, n, sid=LUCKY_ID):
            row = next(r for r in cp['rows'] if r['cell']['n'] == n)
            return next((ln for ln in row['st']['lines'] if ln['id'] == sid), None)
        # обе ячейки пусты — «надеть», в любую
        got, cp = self.answers(app, LUCKY_DEX, 100.0)
        self.assertEqual(got, {1: ('wear', 'в пустую ячейку 1'), 2: ('wear', 'в пустую ячейку 2')})
        # сам случай: урон от атак уйдёт, а удачливый урон у героя уже есть
        got, cp = self.answers(app, LUCKY_DEX, 200.0, c1=LUCKY, c2=HARMONY_ATTACK)
        self.assertEqual((cp['pick'], got), ('coin:1', {1: ('sell', 'такая же в ячейке 1 лучше'), 2: ('sell', 'хуже надетой')}))
        self.assertEqual((line(cp, 2)['now'], line(cp, 2)['new'], line(cp, 2)['delta'], line(cp, 2)['flag']), (0, 1, 0, True))
        self.assertEqual((line(cp, 2)['cap'], 'hero' in line(cp, 2), line(cp, 2, attack)['delta']), (None, False, -1))
        # в пустую ячейку вторую не зовут: ничего нового в ней нет; есть сопротивление хаосу — зовут
        got, cp = self.answers(app, LUCKY_DEX, 300.0, c2=None)
        self.assertEqual(got, {1: ('sell', 'такая же в ячейке 1 лучше'), 2: ('sell', 'такая же в ячейке 1 лучше')})
        got, cp = self.answers(app, LUCKY_CHAOS, 400.0)
        self.assertEqual(got, {1: ('wear', 'лучше надетой'), 2: ('wear', 'в пустую ячейку 2')})
        # единственная монета с этим свойством меняется на обычную — свойство считается потерей
        got, cp = self.answers(app, HARMONY_ATTACK, 500.0, c1=LUCKY, c2=PLAN_CHAOS)
        self.assertEqual((got[1], line(cp, 1)['delta'], line(cp, 1)['d']), (('sell', 'хуже надетой'), -1, -1.0))
        # свойство на обеих монетах — одну можно сменить на урон
        got, cp = self.answers(app, HARMONY_ATTACK, 600.0, c1=LUCKY, c2=LUCKY_DEX)
        self.assertEqual((got, line(cp, 2)['delta']), ({1: ('wear', 'лучше надетой'), 2: ('wear', 'лучше надетой')}, 0))

    def test_goal_closed_by_the_other_cell(self):
        """Цель плана, которую закрыла монета в ячейке 1, для второй такой же — не «цель плана»: ячейка 2 меряет её списком,
        монету другой цели она не вытесняет, даже если её цель — к шагу раньше."""
        cat = need_coins(self)
        attack = gamedata.prop_id(cat, ATTACK_KEY)
        fam = next(k for k, f in cat['mods'].items() if k.endswith('|40') and SPLASH_ID in (f.get('lines') or ()))
        name, said = coins.name(cat, fam, 'ru'), coins.lines(cat, fam, 'ru')
        splash, again = coin(name, said, '+12 к силе'), coin(name, said, '+19 к ловкости')
        app = self.start_with({'order': [SPLASH_ID], 'sum': [attack], 'tie': []},
                              [('c-splash', fam, 'clearfell'), ('c-mercy', MERCY, 'grelwood')])
        # цель ещё не закрыта — «цель плана» в обеих ячейках, вместо монет не из плана
        got, cp = self.answers(app, again, 100.0, c1=HARMONY_DEX, c2=HARMONY_ATTACK)
        self.assertEqual(got, {1: ('wear', 'цель плана'), 2: ('wear', 'цель плана')})
        # закрыта ячейкой 1: ячейка 2 с монетой не из плана — мера списка; пустая — у героя это уже есть
        got, cp = self.answers(app, again, 200.0, c1=splash, c2=HARMONY_ATTACK)
        self.assertEqual(got, {1: ('sell', 'такая же в ячейке 1 лучше'), 2: ('sell', 'хуже надетой')})
        with app.cond:
            self.assertEqual(app.view(bosses=False)['coins']['fit'], {'c-splash': 1})
        got, cp = self.answers(app, again, 300.0, c2=None)
        self.assertEqual(got[2], ('sell', 'такая же в ячейке 1 лучше'))
        # в ячейке 2 — монета цели к шагу позже: «нужна раньше» — только у цели, которая ещё не закрыта
        got, cp = self.answers(app, again, 400.0, c2=MERCY_LIFE)
        self.assertEqual(got[2], ('sell', 'ячейки заняты монетами плана'))
        got, cp = self.answers(app, again, 500.0, c1=HARMONY_DEX, c2=MERCY_LIFE)
        self.assertEqual((got[1], got[2][0]), (('wear', 'цель плана'), 'wear'))
        self.assertIn('нужна раньше', got[2][1])

    def test_second_coin_with_a_number_still_adds_up(self):
        """Суффикс с числом («+1 ваших ядов») складывается: вторую такую же монету закрытой цели окно по-прежнему зовёт в
        пустую ячейку — просто не «целью плана». Две цели с этим суффиксом — обе «цель плана»."""
        app = self.start_with({'order': ['res_chaos'], 'sum': [], 'tie': []}, [('c-tox', TOX, 'clearfell')])
        got, cp = self.answers(app, TOX_STR, 100.0, c1=TOX_DEX)
        self.assertEqual(got, {1: ('sell', 'такая же в ячейке 1 лучше'), 2: ('wear', 'в пустую ячейку 2')})
        # числа двух монет складываются и в сравнении: 9% к сопротивлению хаосу рядом с 11% другой монеты — прибавка
        got, cp = self.answers(app, HARMONY_CHAOS, 200.0, c1=PLAN_CHAOS)
        row = next(r for r in cp['rows'] if r['cell']['n'] == 2)
        self.assertEqual([(ln['id'], ln['hero'], ln['heroNew'], ln['delta']) for ln in row['st']['lines']],
                         [('res_chaos', 11, 20, 1)])
        self.assertEqual(got[2], ('wear', 'в пустую ячейку 2'))

    def test_a_plan_without_a_list(self):
        """План о монетах молчит (списка у него нет): пустая ячейка ничего не теряет — годится любая монета, а не «нет ничего из списка». Вторая
        такая же без числа герою и тут ничего не прибавит."""
        app = self.start_with({'order': [], 'sum': [], 'tie': []})
        got, cp = self.answers(app, HARMONY_CHAOS, 100.0)
        self.assertEqual(got, {1: ('wear', 'в пустую ячейку 1'), 2: ('wear', 'в пустую ячейку 2')})
        got, cp = self.answers(app, LUCKY_DEX, 200.0, c1=LUCKY)
        self.assertEqual(got[2], ('sell', 'такая же в ячейке 1 лучше'))

    def test_two_goals_with_one_suffix(self):
        app = self.start_with({'order': ['res_chaos'], 'sum': [], 'tie': []},
                              [('c-tox', TOX, 'clearfell'), ('c-tox-2', TOX, 'grelwood')])
        got, cp = self.answers(app, TOX_STR, 100.0, c1=TOX_DEX)
        self.assertEqual(got[2], ('wear', 'цель плана · в пустую ячейку 2'))

    def test_every_coin_property_without_a_number(self):
        """Правило — у каждого суффикса монет без числа, какой есть в данных игры (в 1.0.1 к ним добавилась «Огромная
        форма», has_hulking_form: игра прямо пишет, что она не складывается)."""
        cat = need_coins(self)
        fams = [(k, f['lines'][0]) for k, f in cat['mods'].items() if k.endswith('|40') and f.get('gen') == 'suffix'
                and len(f.get('lines') or ()) == 1 and gamedata.is_flag(cat, f['lines'][0])]
        self.assertIn(LUCKY_ID, [key for _fam, key in fams])
        hulking = [key for key in gamedata.affix_lines(cat) if key == 'has_hulking_form']
        self.assertEqual(hulking, [key for _fam, key in fams if key == 'has_hulking_form'])
        attack = gamedata.prop_id(cat, ATTACK_KEY)
        ids = {key: gamedata.prop_id(cat, key) for _fam, key in fams}
        table, problems = gamedata.with_stats(cat, None, [attack] + list(ids.values()))
        self.assertEqual(problems, [])
        read = lambda text: itemcopy.identify(table, itemcopy.parse(text))       # noqa: E731
        for fam, key in fams:
            sid = ids[key]
            plan = {'slots': [{'id': coins.ID, 'name': 'Монеты', 'gear': coins.CLASS}],
                    'lists': {coins.ID: {'order': [{'id': sid}], 'sum': [{'id': attack}], 'tie': []}}}
            new = read(coin(coins.name(table, fam, 'ru'), coins.lines(table, fam, 'ru'), '+19 к ловкости'))
            for first, want in ((LUCKY if key != LUCKY_ID else HARMONY_DEX, ('better', 1)),
                                (coin(coins.name(table, fam, 'ru'), coins.lines(table, fam, 'ru'), '+12 к силе'), ('worse', 0))):
                worn = {'coins/1': {'at': 1.0, 'item': read(first)}, 'coins/2': {'at': 1.0, 'item': read(HARMONY_ATTACK)}}
                st = herostats.compare(table, plan, coins.ID, 'coins/2', new, worn, {}, 79)
                ln = next(x for x in st['lines'] if x['id'] == sid)
                self.assertEqual((st['verdict'], ln['delta']), want, key)

    def test_craft_does_not_see_coins(self):
        app = self.start()
        self.copy(app, TOX_DEX, 100.0)
        self.assertTrue(self.wear(app))
        with app.cond:
            plan = app._craft_plan()
            app.view(bosses=False)
            lang = next(iter(app._desk_args))
            desk = craftdesk.Desk(*app._desk_args[lang], lang=lang, **app._desk_kw.get(lang, {}))
        self.assertNotIn(coins.ID, [s['id'] for s in plan.get('slots') or ()])
        # монета — не место крафта, но вещь героя: её числа в итогах «Крафта», как на «Игре»
        self.assertNotIn(coins.ID, [s['id'] for s in desk.at.get('slots') or ()])
        self.assertIn('coins/1', [k for k, _it in desk.items()])
        # «Верстак» о монете: не «класс не из плана» — монета в плане, но осквернена
        if (app.catalog or {}).get('craft'):
            self.copy(app, HARMONY_CHAOS, 200.0)
            self.assertEqual(app.craft_view('ru')['table'].get('none'), 'осквернён — изменить нельзя')


    def test_craft_counts_the_worn_coins_as_the_window_does(self):
        """Надетая монета даёт сопротивление хаосу: окно считает её среди остальных вещей героя, а крафт считал кольцо так, будто
        монеты нет, — итоги героя у одного и того же кольца были разные. Место монеты крафту по-прежнему не нужно."""
        doc = json.loads(self.plan.read_text(encoding='utf-8'))
        doc['stages'][0]['stats']['sum'] = ['res_fire', 'res_chaos']
        self.plan.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
        app = self.start()
        self.copy(app, HARMONY_CHAOS, 100.0)
        self.assertTrue(self.wear(app))
        client = itemtext.Client(app.catalog, 'ru')
        self.copy(app, client.item('Amethyst Ring', 'magic', 'ChaosResistance'), 200.0)
        self.assertTrue(self.wear(app))
        self.copy(app, client.item('Iron Ring', 'magic', 'FireResistance'), 300.0)
        with app.cond:
            app.view(bosses=False)
            ctx, desk, item = app._copy_ctx['ru'], app.desk_for('ru'), app.copied
        slot, key = next((s, k) for s, k in sorted(desk.keys.items()) if s.startswith('ring') and k in desk.worn)
        win = herostats.compare(ctx['cat'], ctx['plan'], slot, key, item, ctx['worn'], ctx['extra'], ctx['ilvl'], hero=ctx['hero'],
                                limits=ctx['lims'])
        res = desk.core.cmp(slot, key, item, desk.worn[key]['item'])
        show = lambda st: [(ln.get('id'), ln.get('hero'), ln.get('heroNew'), ln.get('d')) for ln in st['lines']]     # noqa: E731
        chaos = next(ln for ln in win['lines'] if ln.get('id') == 'res_chaos')
        self.assertEqual(chaos['heroNew'], 9)           # без кольца остаётся монета
        self.assertEqual(show(res), [x for x in show(win) if x[0] != herostats.SURVIVAL])       # её пишет только окно
        self.assertEqual([k for k in desk.keys if str(k).startswith(coins.ID)], ['coins:1'])
        self.assertNotIn(coins.ID, [s['id'] for s in desk.at.get('slots') or ()])


NOT_FOUND = 'цель «%s»: монеты с таким названием в данных игры нет — выберите её из списка'
NOT_COIN = 'цель «%s»: суффикс монеты бывает только у монеты'
PREFIX = 'MaximumLifeIncreasePercent|prefix|maximum_life_+%|40'


class GoalSaveTest(unittest.TestCase):
    """Цель-монета со страницы «Билд» (ошибка 1.0.0.35–37: новую цель-монету редактор не сохранял — «поле «fam» со
    страницы не правится»): fam принимается у цели места «Монеты», если это суффикс монет каталога — то, что предлагает
    список монет; неизвестное семейство, префикс монеты, свойство не монеты и fam у цели другого места — отказ с
    замечанием; цель-монета, записанная в файл раньше, пересохраняется как есть."""

    def check(self, goals, old=()):
        problems = []
        out = buildplan.check_goals(goals, {'goals': [dict(g) for g in old]}, plan_doc(), need_coins(self), problems)
        return out, problems

    def test_new_coin_goal_is_written_with_its_suffix(self):
        cat = need_coins(self)
        new = {'id': 'coin-harmony', 'slot': coins.ID, 'title': coins.title(cat, HARMONY), 'fam': HARMONY, 'use': 'clearfell',
               'need': 'grelwood'}
        self.assertEqual(self.check([dict(new)]), ([new], []))
        # любая строка списка монет (coins.options) проходит запись: список и правило записи одни
        self.assertEqual([o['fam'] for o in coins.options(cat, 'ru') if not coins.goal_family(cat, o['fam'])], [])
        # пустое поле — «ничего», как у других полей цели: монета без суффикса (название набрано, а не выбрано) записывается,
        # о ней скажет «Проверка»
        out, problems = self.check([dict(new, fam='')])
        self.assertEqual(('fam' in out[0], problems), (False, []))

    def test_what_is_refused(self):
        cat = need_coins(self)
        new = {'id': 'c1', 'slot': coins.ID, 'title': 'Монета', 'need': 'grelwood'}
        other = next(k for k, f in cat['mods'].items() if not k.endswith('|40') and f.get('gen') == 'suffix')
        for fam in ('NoSuchCoin|suffix|no_such_stat|40', PREFIX, other, 7):
            self.assertEqual(self.check([dict(new, fam=fam)]), ([new], [NOT_FOUND % 'Монета']), fam)
        # fam — только у монеты: у предмета другого места и у цели по стату места «Монеты» — отказ
        ring = {'id': 'r1', 'slot': 'ring1', 'title': 'Кольцо', 'fam': TOX}
        stat = {'id': 'cs', 'slot': coins.ID, 'part': 'life', 'stat': 'life', 'min': 10, 'title': 'от 10', 'fam': TOX}
        self.assertEqual(self.check([ring])[1], [NOT_COIN % 'Кольцо'])
        self.assertEqual(self.check([stat])[1], [NOT_COIN % 'от 10'])
        # и у прежней цели другого места, если fam ей приписали
        self.assertEqual(self.check([ring], [dict(ring, fam=None)])[1], [NOT_COIN % 'Кольцо'])

    def test_coin_goals_from_the_file_save_as_they_are(self):
        """Цели-монеты, записанные в файл раньше (план «Убийца · Яд» — прямо в файл, пока редактор их не сохранял), проходят
        как есть — и та, чьего суффикса в каталоге уже нет: о ней скажет «Проверка». Другая монета вместо прежней —
        проверяется как новая."""
        cat = need_coins(self)
        old = [{'id': 'coin-tox', 'slot': coins.ID, 'title': coins.title(cat, TOX), 'fam': TOX, 'use': 'clearfell', 'need': 'grelwood'},
               {'id': 'coin-gone', 'slot': coins.ID, 'title': 'Old Coin', 'fam': 'GoneCoin|suffix|gone_stat|40', 'need': 'grelwood'}]
        self.assertEqual(self.check([dict(g) for g in old], old), (old, []))
        out, problems = self.check([dict(old[0], fam=MERCY, title=coins.title(cat, MERCY)), dict(old[1])], old)
        self.assertEqual(([g['fam'] for g in out], problems), ([MERCY, old[1]['fam']], []))
        out, problems = self.check([dict(old[0], fam=PREFIX), dict(old[1])], old)
        self.assertEqual(problems, [NOT_FOUND % old[0]['title']])

    def test_check_names_the_same_coins(self):
        """«Проверка» судит монету тем же правилом, что запись: префикс монеты в цели (файл правили руками) — «Монеты с таким
        названием в данных игры нет»."""
        cat = need_coins(self)
        goal = {'id': 'p', 'slot': coins.ID, 'fam': PREFIX, 'title': 'Prefix', 'need': 'grelwood'}
        found = buildcheck.coin_findings(cat, places.apply(cat, plan_doc([goal])))
        self.assertEqual([(f['goal'], f['text']) for f in found],
                         [('p', 'Монеты с таким названием в данных игры нет — выберите её из списка')])


class GoalServerTest(unittest.TestCase):
    """«Сохранить» страницы «Билд» через программу (план из частей: маршрут и билд): новая цель-монета записывается в файл
    билда с семейством суффикса рядом с прежней; отказ ничего не пишет."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        cat = catalogue()
        doc = plan_doc([{'id': 'coin-tox', 'slot': coins.ID, 'fam': TOX, 'title': coins.title(cat, TOX) if cat else 'x',
                         'need': 'clearfell'}])
        (root / 'Client.txt').write_text('\n'.join(LOG) + '\n', encoding='utf-8')
        (root / 'plan.json').write_text(json.dumps({'version': 2, 'route': 'route.json', 'build': 'build.json'}), encoding='utf-8')
        route = {'id': 'r', 'steps': doc['steps'], 'goals': [g for g in doc['goals'] if g.get('kind') == 'ascension']}
        build = dict({'version': 3, 'title': 'Проба'}, **{k: doc[k] for k in ('hero', 'stages', 'tree', 'ascendancy')})
        build['goals'] = [g for g in doc['goals'] if g.get('kind') != 'ascension']
        (root / 'route.json').write_text(json.dumps(route, ensure_ascii=False, indent=2), encoding='utf-8')
        self.build = root / 'build.json'
        self.build.write_text(json.dumps(build, ensure_ascii=False, indent=2), encoding='utf-8')
        self.app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs', backup_dir=root / 'backup')

    def tearDown(self):
        self.tmp.cleanup()

    def test_new_coin_goal_is_saved(self):
        cat = need_coins(self)
        app = self.app
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
            goals = app.build_view()['goals']
            self.assertEqual([(g['id'], g.get('fam')) for g in goals], [('coin-tox', TOX)])
            new = {'id': 'coin-harmony', 'slot': coins.ID, 'title': coins.title(cat, HARMONY), 'fam': HARMONY, 'need': 'grelwood'}
            self.assertEqual(app.save_build({'goals': goals + [new]}), (True, []))
            saved = json.loads(self.build.read_text(encoding='utf-8'))['goals']
            self.assertEqual([(g['id'], g.get('fam')) for g in saved], [('coin-tox', TOX), ('coin-harmony', HARMONY)])
            self.assertEqual(saved[1], new)
            # план перечитан: обе монеты — цели места «Монеты»
            self.assertEqual([g['id'] for g in app.plan['goals'] if coins.is_goal(g)], ['coin-tox', 'coin-harmony'])
            # неизвестное семейство — отказ, файл прежний
            before = self.build.read_bytes()
            bad = dict(new, id='coin-bad', fam='NoSuchCoin|suffix|no_such_stat|40', title='Монета мечты')
            self.assertEqual(app.save_build({'goals': saved + [bad]}), (False, [NOT_FOUND % 'Монета мечты']))
            self.assertEqual(self.build.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
