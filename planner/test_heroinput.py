# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Герой из программы -> счёт урона (heroinput.py + herodamage.py): случай автора без подгонки.

Вход — testdata/hero-2026-12-04.json: то, что программа знала о герое автора в минуту, когда он читал окна умений
(2026-12-04 00:56): умения, поддержки и ступени уровня из состояния «Игры», цели плана с узлами Восхождения, события
дерева, надетое. Имени героя и фильтров в нём нет (снят work/damage/tools/hero_probe.py). Числа сверки — окна игры.

Запуск: python -X utf8 -m unittest planner.test_heroinput"""
import copy
import json
import math
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gamedata  # noqa: E402
import herodamage as hd  # noqa: E402
import heroinput  # noqa: E402
import invest  # noqa: E402
import pinned  # noqa: E402

ROOT = Path(HERE).parent
FIXTURE = Path(HERE) / 'testdata' / 'hero-2026-12-04.json'


def rnd(pair):
    return tuple(int(math.floor(x + 0.5)) for x in pair)


# числа сверки — окна игры автора и его живого боя на данных 0.5.5.10: мир этой версии по его папкам (pinned) — каталог
# (catalog/data/0.5.5.10) и что дают узлы дерева героя (treevalues.json дерева 0.5.5.10); классы помечены pinned.world
CATALOG = pinned.root(ROOT)


def tree_values():
    """Что дают узлы дерева мира 0.5.5.10 числами игры (treevalues.json) — узлы героя автора из входа 2026-12-04."""
    return json.loads((pinned.static(ROOT) / 'treevalues.json').read_text(encoding='utf-8'))


@pinned.world
@unittest.skipUnless(FIXTURE.is_file() and CATALOG, 'нет входа автора или каталога 0.5.5.10 рядом')
class AuthorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fx = json.loads(FIXTURE.read_text(encoding='utf-8'))
        cls.cat = gamedata.load(CATALOG)
        cls.gems = cls.cat['gems']
        cls.values = tree_values()
        cls.data = hd.load_cat(cls.cat)
        cls.hin = cls.input(cls.fx['worn'])

    @classmethod
    def input(cls, worn):
        fx = cls.fx
        return heroinput.hero_input(cls.cat, cls.gems, fx['view'], fx['plan'], fx['events'], worn, cls.values)

    def sources(self, hin, bound='low'):
        return hd.hero_sources(self.data, self.gems, hin['skills'], bound)

    def test_skills_from_program(self):
        # что программа знает: Келари — узел «Бария Келари», уровень по герою 70 — 16 (таблица игры «Used for Item
        # Implicit and Ascendancy Skill») + 3 с вещей (шлем +1, скипетр +2) = 19, как в окне; «Обман Келари» — узел
        # Восхождения, которого нет среди целей плана; снайпер — ступень «уровень 14» + 3 = 17, как в окне
        by = {s['gem']: s for s in self.hin['skills']}
        kel = by['SkillGemAscendancySummonSandDjinn']
        self.assertEqual((kel['how'], kel['level'], kel['levels']['own'], kel['levels']['items']), ('ascendancy', 19, 16, 3))
        self.assertEqual(sorted(self.gems[k]['name'] for k in kel['supports']),
                         ['Bidding II', 'Concentrated Area', 'Heft', 'Muster'])
        self.assertIn('SkillGemAscendancyCommandSandExplodeTeleport', by)
        sn = by['SkillGemSkeletalSniper']
        self.assertEqual((sn['how'], sn['level'], [self.gems[k]['name'] for k in sn['supports']]), ('gem', 17,
                                                                                                    ['Last Gasp']))
        # умение предмета (скелет-воин скипетра): действует ли «+3 к уровню» вещей — не проверено: в ширину
        war = by['SkillGemSkeletalWarriorWeaponSkill']
        self.assertEqual((war['how'], war['level'], war['levelHigh']), ('item', 10, 13))
        # Келари, воин, пять скелетов, клерик, призрак — 9 видов постоянных призывов («Сборище», узел «за каждый вид»)
        self.assertEqual(self.hin['context']['persistentTypes'], 9)
        self.assertEqual((self.hin['mods']['minion_damage_+%'], self.hin['mods']['minion_skill_gem_level_+']), (164, 3))

    def test_supports_of_a_skill_outside_the_plan(self):
        # «Обман Келари» — узел Восхождения, среди целей плана его нет: камень поддержки, что вставил в него игрок, программа
        # держит при умениях не из плана (itemSkills) — в счёт урона он идёт, а само умение остаётся одно
        fx = self.fx
        view = dict(fx['view'], itemSkills=[{'title': "Обман Келари (Kelari's Deception)", 'level': 16, 'supports': ['Сосредоточенная область (Concentrated Area)']}])
        rows = lambda v: [(s['how'], s['supports']) for s in heroinput.hero_input(self.cat, self.gems, v, fx['plan'], fx['events'], fx['worn'], self.values)['skills']     # noqa: E731
                          if s['gem'] == 'SkillGemAscendancyCommandSandExplodeTeleport']
        self.assertEqual((rows(fx['view']), rows(view)), ([('ascendancy', [])], [('ascendancy', ['SupportGemConcentratedEffect'])]))

    def test_kelari_window_without_fitting(self):
        # окно игры 00:56 (8 105–15 797 «Обмана» и т.д.); подгонки нет: всё из вещей, дерева, поддержек и «Сборища».
        # Ядро даёт ×8,6667 (4,09 «увеличения» × 1,3 «Приказание II» × 1,63 «Сборище» на 9 видов), окно — ×8,6708:
        # физический каждой части на 0,05% меньше (1 967 против 1 968 … 15 789 против 15 797), откуда 0,05% —
        # не знаю (целым числом процента ни один стат его не даёт); хаос, крит, перезарядка — как в окне
        window = {'Projectile': ((1968, 3832), (197, 295), 4939.22), 'Eruption': ((2559, 4982), (256, 383), 6421.3),
                  'Deception': ((8105, 15797), (810, 1215), 20352.7)}
        low, _ = self.sources(self.hin)
        brut = next(s for s in low if s['skill'] == 'KnifeThrowSandDjinn')
        dec = next(s for s in low if s['skill'] == 'ExplosiveTeleportSandDjinn')
        erup = hd.minion_skill_source(self.data, brut['minion'], 'KnifeThrowSandDjinn', 38, part='Eruption')
        erup['own'] = brut['own']
        self.assertEqual((brut['level'], dec['level']), (38, 38))
        for name, src in (('Projectile', brut), ('Eruption', erup), ('Deception', dec)):
            sc = hd.scaled(src, self.hin['mods'], self.hin['context'])
            p, c = rnd(sc['range']['physical']), rnd(sc['range']['chaos'])
            wp, wc, wa = window[name]
            self.assertEqual(c, wc, name)
            for got, want in zip(p, wp):
                self.assertLess(want - got, 0.0006 * want, name)
                self.assertGreaterEqual(want - got, 0, name)
            avg = (sum(p) + sum(c)) / 2 * (1 + sc['crit'] * sc['critBonus'])
            self.assertLess(abs(avg - wa), 0.0006 * wa)
            self.assertEqual((round(sc['crit'], 4), round(sc['critBonus'], 4), round(sc['cd'], 2)), (0.3, 1.9, 2.25))
            # сотворение: 0,8 / 1,06 = 0,755 с — окно пишет 0,76 (скорость +6% дерева; у снайпера то же +6% сходится)
            self.assertAlmostEqual(sc['time'], 0.8 / 1.06)

    def test_sniper_window_without_fitting(self):
        # окно игры 01:32: «Модификатор урона приспешников +164%» = дерево героя; атак в секунду 1,06 / 1,5 = 0,7067 —
        # окно пишет 0,71 и урон в секунду считает от 0,71: 526,68 × 0,71 = 373,94
        low, _ = self.sources(self.hin)
        sn = next(s for s in low if s['skill'] == 'MinionMeleeBow')
        sc = hd.scaled(sn, self.hin['mods'], self.hin['context'])
        p, c = rnd(sc['range']['physical']), rnd(sc['range']['chaos'])
        self.assertEqual((sn['level'], p, c), (34, (296, 544), (30, 54)))
        avg = (sum(p) + sum(c)) / 2 * (1 + sc['crit'] * sc['critBonus'])
        self.assertAlmostEqual(avg, 526.68, places=2)
        self.assertEqual(round(1 / sc['time'], 2), 0.71)
        self.assertAlmostEqual(avg * round(1 / sc['time'], 2), 373.94, places=2)

    def fight(self, hin, level=70):
        low, ctx = self.sources(hin, 'low')
        high, _ = self.sources(hin, 'high')
        geo = self.data['bosses']['BaronBossHumanFormMap'][0]
        return hd.fight_range(self.data, low, high, hin['mods'], geo, level, hin['context'], notes=ctx['notes'])

    def test_range(self):
        # Граф Жеонор на T6: low — только то, что попадает наверняка, high — 12 клинков «Извержения», «Обман» на
        # пределе роста, множитель разновидности на чарах — большее
        f = self.fight(self.hin)
        self.assertGreater(f['low']['seconds'], 5 * f['high']['seconds'])
        self.assertEqual(round(f['pool']), 960177)
        kel = next(r for r in f['rows'] if r['skill'] == 'KnifeThrowSandDjinn')
        self.assertEqual([(x['part'], x['count']) for x in kel['high']['parts']], [('Eruption', 12)])
        self.assertIn('djinn_damage_+%_final_per_teleport_in_sequence', f['highOnly'])
        self.assertTrue(any('Explosive Demise' in u['what'] for u in f['uncounted']))
        self.assertTrue(any('Spectre' in u['what'] for u in f['uncounted']))

    def test_progress_moves_both(self):
        # мерило прокачки: камень +1 уровень и вещь с бóльшим свойством — оба числа диапазона короче
        base = self.fight(self.hin)
        up = copy.deepcopy(self.hin)
        for s in up['skills']:
            if s['gem'] == 'SkillGemSkeletalSniper':
                s['level'] += 1
                s['levelHigh'] += 1
        gem = self.fight(up)
        worn = copy.deepcopy(self.fx['worn'])
        sceptre = worn['weapon/']['item']
        for m in sceptre['mods']:
            for i, sh in enumerate(m['shapes']):
                if 'уровню всех камней умений приспешников' in sh:
                    m['values'][i] = [x + 1 for x in m['values'][i]]
        item = self.fight(self.input(worn))
        for f in (gem, item):
            self.assertLess(f['low']['seconds'], base['low']['seconds'])
            self.assertLess(f['high']['seconds'], base['high']['seconds'])


if __name__ == '__main__':
    unittest.main()


CAMP = Path(HERE) / 'testdata' / 'hero-2026-12-01-camp.json'


@pinned.world
@unittest.skipUnless(FIXTURE.is_file() and CAMP.is_file() and CATALOG, 'нет входов автора или каталога 0.5.5.10 рядом')
class FightTimeTest(unittest.TestCase):
    """Бой одной атакой по шагам (herodamage.one_attack / attack_times / fight_time): только она, без промахов и
    остановок, с зарядами, перезарядкой и ростом. Числа — сверенные: «Обман» зажат — около 8 с (живой бой автора на
    Грибном исполине), медианы тиров — счёт ведущей (work/damage/lead/tiers_time.py)."""

    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(CATALOG)
        cls.gems = cls.cat['gems']
        cls.values = tree_values()
        cls.data = hd.load_cat(cls.cat)
        cls.fx = json.loads(FIXTURE.read_text(encoding='utf-8'))
        cls.camp = json.loads(CAMP.read_text(encoding='utf-8'))

    def hero(self, fx, worn=None):
        hin = heroinput.hero_input(self.cat, self.gems, fx['view'], fx['plan'], fx['events'],
                                   fx['worn'] if worn is None else worn, self.values)
        return self.prep(hin)

    def prep(self, hin):
        low, _ = hd.hero_sources(self.data, self.gems, hin['skills'], 'low')
        high, _ = hd.hero_sources(self.data, self.gems, hin['skills'], 'high')
        return hin, low, high, (hd.scale_all(low, hin['mods'], hin['context'], 'low', grow=False),
                                hd.scale_all(high, hin['mods'], hin['context'], 'high', grow=False))

    def attacks(self, h, boss, level):
        hin, low, high, pre = h
        return hd.attack_times(self.data, low, high, self.data['bosses'][boss][0], level, *pre)

    def name(self, a, lang='ru'):
        return heroinput.attack_name(self.cat, self.gems, a, lang)

    def test_fungus_behemoth_by_steps(self):
        # «Гниль» T1, уровень 65: «Обман Келари» зажат — 7,9 с (рост с ×1 до ×4, взрыв копии со второго); без взрыва
        # копии (медленная граница) — 14,7 с — время со словом «от»; «Жестокость»: нож и 12 клинков — 12,4 с
        at = self.attacks(self.hero(self.fx), 'FungusBehemothMap', 65)
        dec = next(a for a in at if a['skill'] == 'ExplosiveTeleportSandDjinn')
        brut = next(a for a in at if a['skill'] == 'KnifeThrowSandDjinn')
        self.assertEqual((round(dec['fast']['seconds'], 1), round(dec['slow']['seconds'], 1)), (7.9, 14.7))
        self.assertEqual((round(brut['fast']['seconds'], 1), round(brut['slow']['seconds'], 1)), (12.4, 233.1))
        t = hd.fight_time(at, self.name)
        self.assertEqual((t['best']['name'], round(t['best']['seconds'], 1), t['best']['from']), ('Обман Келари', 7.9, True))
        # у «Жестокости» своего названия среди камней каталога нет — имя её камня
        self.assertEqual([r['name'] for r in t['top']], ['Обман Келари', 'Келари, Порочные пески', 'Скелет-маг молний'])
        # одно правило на всех языках: по-английски — тоже камень, который даёт приказ
        self.assertEqual((self.name(brut, 'en'), self.name(brut, 'de')), ('Kelari, the Tainted Sands',
                                                                           'Kelari, der Verderbte Sand'))

    def test_sceptre_plus_three_after_fifth_use(self):
        # скипетр «+3 к уровню всех камней умений приспешников» вместо «+2»: после пятого «Обмана» у исполина остаётся
        # 5 157 (у ведущей — 6 161: там броня резала взрыв как удар ×1, а копию — как ×4; броня режет удар по его
        # величине — здесь каждый удар режется таким, какой он у этого применения)
        worn = copy.deepcopy(self.fx['worn'])
        for m in worn['weapon/']['item']['mods']:
            for i, sh in enumerate(m['shapes']):
                if 'уровню всех камней умений приспешников' in sh:
                    m['values'][i] = [x + 1 for x in m['values'][i]]
        at = self.attacks(self.hero(self.fx, worn), 'FungusBehemothMap', 65)
        dec = next(a for a in at if a['skill'] == 'ExplosiveTeleportSandDjinn')
        self.assertEqual(round(dec['fast']['left'][4]), 5157)
        self.assertEqual(dec['fast']['uses'], 6)

    def test_campaign_hero_level_12(self):
        # кампания: забег автора, обрезанный по времени на 2026-12-01 23:12 — герой 12-го уровня перед графом Жеонором
        # (уровень боя 15), надетое известно в 1 слоте из 10. Лучшая атака — «Похищение сущности»: одной атакой 133,6 с
        # (в счёте «всё вместе» ведущей — 148 с: там время героя делится с приказами приспешникам)
        h = self.hero(self.camp)
        self.assertEqual((h[0]['heroLevel'], heroinput.unknown_slots(self.camp['worn'])), (12, 9))
        at = self.attacks(h, 'BaronBossHumanForm', 15)
        t = hd.fight_time(at, self.name)
        self.assertEqual((t['best']['name'], round(t['best']['seconds'], 1), t['best']['from']),
                         ('Похищение сущности', 133.6, False))
        self.assertEqual([(r['name'], r['from']) for r in t['top']],
                         [('Похищение сущности', False), ('Скелет-поджигатель', True), ('Инфекция', False)])
        # через два уровня по плану: три узла (свободное очко и два новых) и ступени «уровень N», срок которых наступил
        later, what, why = heroinput.ahead_input(self.cat, self.gems, self.camp['view'], self.camp['plan'], h[0],
                                                 self.values)
        self.assertIsNone(why)
        self.assertEqual([w['name'] for w in what if w['kind'] == 'node'], ['Могучее заклинание', 'Характеристика',
                                                                           'Характеристика'])
        self.assertIn(('Essence Drain', 4), [(w['name'], w['level']) for w in what if w['kind'] == 'gem'])
        t2 = hd.fight_time(self.attacks(self.prep(later), 'BaronBossHumanForm', 15), self.name)
        self.assertEqual((t2['best']['name'], round(t2['best']['seconds'], 1)), ('Похищение сущности', 89.1))

    def test_no_damage_no_time(self):
        # урона нет — времени нет (не выдумывается); бесконечность в состояние не уходит
        self.assertIsNone(hd.fight_time([], self.name))
        s = {'skill': 'x', 'mode': 'cast', 'holder': 'hero', 'count': 1}
        x = {'hit': {}, 'dot': {}, 'crit': 0.0, 'critBonus': 1.0, 'pen': {}, 'ignore': [], 'time': 1.0, 'cd': 0.0}
        self.assertTrue(math.isinf(hd.one_attack(s, x, [], {}, 0.0, 1000.0)['seconds']))


class MinionTest(unittest.TestCase):
    """Кого зовёт умение, скольких и каким уровнем камня. Камни здесь учебные."""
    GEMS = {'G/Beast': {'name': 'Companion: {0}', 'reserve': {'types': ['Persistent'], 'count': 1}},
            'G/Ghost': {'name': 'Spectre: {0}', 'reserve': {'types': ['Persistent', 'MultipleReservation']}},
            'G/Bones': {'name': 'Skeletal Warrior', 'reserve': {'types': ['Persistent', 'MultipleReservation'], 'count': 2}},
            'G/Bolt': {'name': 'Bolt'}}

    def skills(self, title, level=None, planned=None, **goal):
        """Умение цели title, чей камень герой взял; level — отмеченный уровень."""
        parts = [{'have': {'part': 'level', 'title': str(level)}}] if level else []
        view = {'holders': [{'base': {'have': {'id': 'g', 'title': title}}, 'parts': parts}]}
        got, _unknown = heroinput.skills_of({}, self.GEMS, view, {'goals': [dict(goal, id='g')]}, (), 20, {}, planned)
        return got[0]

    def test_whom_the_player_chose(self):
        for title, whom in (('Компаньон: Чумной жнец (Companion: Plague Harvester)', 'Plague Harvester'), ('Призрак: Подвижник (Spectre: Zealot)', 'Zealot'),
                            ('Компаньон: {0} (Companion: {0})', '{0}'), ('Скелет-воин (Skeletal Warrior)', None), ('Разряд (Bolt)', None)):
            self.assertEqual(self.skills(title).get('monster'), whom, title)
        self.assertEqual([heroinput.chosen(self.GEMS['G/Beast'], x) for x in ('Companion: ', 'Beast')], ['', ''])       # кого — не сказано

    def test_stages_of_the_heros_skills(self):
        """Ступени защиты копят умения, что у героя есть: числа — по уровню камня, не отмечен — по первому."""
        gems = dict(self.GEMS, **{'G/Wind': {'name': 'Wind Dancer', 'skills': ['WindDancerPlayer', 'TriggeredWindDancerPlayer']}})
        cat = {'_stages': {'WindDancerPlayer': [('evasion', 10, 3, {1: 1.5, 10: 1.32, 17: 1.18})]}}
        level = lambda n: [{'have': {'id': 'l', 'title': str(n), 'part': 'level'}}] if n else []       # noqa: E731
        for title, n, want in (('Танцующий с ветром (Wind Dancer)', 17, [('evasion', 10, 3, 1.18)]), ('Танцующий с ветром (Wind Dancer)', 12, [('evasion', 10, 3, 1.32)]),
                               ('Танцующий с ветром (Wind Dancer)', None, [('evasion', 10, 3, 1.5)]), ('Скелет-воин (Skeletal Warrior)', 17, [])):
            view = {'holders': [{'base': {'have': {'id': 'g', 'title': title}}, 'parts': level(n)}]}
            self.assertEqual(heroinput.stages(cat, gems, view, {'goals': [{'id': 'g'}]}, ()), want, (title, n))
        self.assertEqual(heroinput.stages({}, gems, {'holders': []}, {'goals': []}, ()), [])

    def test_a_companion_of_the_hero(self):
        """Компаньон у героя есть, когда одно из его умений держит зверя при нём (CreatesCompanion): призрак, скелеты и сам камень, которым зверя
        приручают, — не компаньоны."""
        gems = dict(self.GEMS, **{'G/Beast': {'name': 'Companion: {0}', 'reserve': {'types': ['Persistent', 'CreatesCompanion']}}, 'G/Tame': {'name': 'Tame Beast'}})
        for title, have in (('Компаньон: Вепрь (Companion: Boar)', True), ('Призрак (Spectre: Zealot)', False), ('Скелет-воин (Skeletal Warrior)', False),
                            ('Приручение (Tame Beast)', False)):
            view = {'holders': [{'base': {'have': {'id': 'g', 'title': title}}, 'parts': []}]}
            self.assertIs(heroinput.companion({}, gems, view, {'goals': [{'id': 'g'}]}, ()), have, title)
        self.assertIs(heroinput.companion({}, gems, {'holders': []}, {'goals': []}, ()), False)
        cat = gamedata.load(ROOT / 'catalog' / 'data')
        if cat:
            keeps = {g['name'] for g in cat['gems'].values() if 'CreatesCompanion' in ((g.get('reserve') or {}).get('types') or ())}
            self.assertTrue({'Companion: {0}', 'Wolf Pack', 'Rhoa Mount'} <= keeps and not {'Tame Beast', 'Spectre: {0}'} & keeps, sorted(keeps))

    def test_how_many_minions(self):
        """Сколько назвал план — там, где каждый занимает свою цену; не назвал — как ставит игра."""
        for title, goal, count in (('Bones (Skeletal Warrior)', {}, 2), ('Bones (Skeletal Warrior)', {'minions': 5}, 5), ('Ghost (Spectre: Zealot)', {}, 1),
                                   ('Beast (Companion: Boar)', {'minions': 5}, 1), ('Bolt (Bolt)', {}, 1)):
            self.assertEqual(self.skills(title, **goal)['count'], count, (title, goal))

    def test_the_level_of_an_unmarked_gem(self):
        """Уровень камня — слово игрока; не сказал — уровень по плану, и спрашивают его только тогда."""
        asked = []
        plan = lambda goal: asked.append(goal['id']) or 11                             # noqa: E731
        self.assertEqual(self.skills('Bolt (Bolt)', 7, plan)['levels'], {'own': 7, 'items': 0, 'used': []})
        self.assertEqual(asked, [])
        self.assertEqual(self.skills('Bolt (Bolt)', None, plan)['levels'], {'own': None, 'items': 0, 'used': [], 'plan': 11})
        self.assertEqual(asked, ['g'])


# числа героя для счёта ударов боссов (bossdanger.hero_of) — как у test_bossview: на время боя они не влияют
TOT = {'life': 956, 'es': 551, 'armour': 533, 'res_fire': 25, 'res_cold': 0, 'res_lightning': 52, 'res_chaos': 0}
CAPS = {'res_fire': 75, 'res_cold': 75, 'res_lightning': 75, 'res_chaos': 75}


@pinned.world
@unittest.skipUnless(FIXTURE.is_file() and CATALOG, 'нет входа автора или каталога 0.5.5.10 рядом')
class MapFightTest(unittest.TestCase):
    """Бой — по монстрам его зоны (App._fight_zones, _zone_slots, herodamage.zone_slots). Сверка ведущей 2026-12-04 на
    сборке 105: варианты одного босса для разных карт складывались как два босса подряд — «Заросли · Тецкатль» 15,8 с,
    отношение 2, хотя босс на карте один. Герой — вход автора (testdata/hero-2026-12-04.json); бои карт T1 — как их
    отдаёт /api/bz (App.bz_view)."""

    @classmethod
    def setUpClass(cls):
        import tempfile
        import bossdanger
        import bossfight
        import server
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        log, plan = root / 'Client.txt', root / 'plan.json'
        log.write_text('', encoding='utf-8')
        plan.write_text(json.dumps({'slots': [{'id': 'weapon', 'name': 'Оружие'}],
                                    'steps': [{'id': 'maps-65', 'level': 65, 'name': 'Карты'}], 'goals': []},
                                   ensure_ascii=False), encoding='utf-8')
        app = cls.app = pinned.app(log, plan, root / 'runs')      # мир 0.5.5.10: каталог, дерево, справочник
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        cls.bzd, cls.data = bossdanger.load(app.catalog), hd.load_cat(app.catalog)
        if cls.bzd is None or cls.data is None:
            cls.tmp.cleanup()
            raise unittest.SkipTest('в каталоге нет файла ударов или урона')
        fx = json.loads(FIXTURE.read_text(encoding='utf-8'))
        hin = heroinput.hero_input(app.catalog, app.catalog['gems'], fx['view'], fx['plan'], fx['events'], fx['worn'],
                                   tree_values())
        cls.prep = app._damage_hero(cls.data, hin, 'author')
        cls.fighter = bossfight.Old(cls.data, cls.prep)
        cls.maps = {}
        with app.cond:
            app._dmg, app._fighter = (('author',), cls.prep), cls.fighter
            app._bz_last['ru'] = (bossdanger.hero_of(dict(TOT), dict(CAPS)), cls.bzd, cls.bzd.lang('ru'))
            for m in app.bz_view('ru', 65)['maps']:
                cls.maps.setdefault(m['map'], []).append(m['fight'])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def fight(self, name, boss=None):
        rows = [f for f in self.maps[name] if boss is None or boss in f['name']]
        self.assertEqual(len(rows), 1, (name, boss))
        return rows[0]

    def secs(self, f):
        t = f['time']
        return round(t['best']['seconds'], 1), round(t['ratio'], 2)

    def test_variant_of_the_map(self):
        # «Заросли» — Тецкатль один: вариант этой карты (…MAP2), 7,9 с — как обычный босс тира (в 105 — 15,8 с, ×2)
        f = self.fight('Заросли')
        self.assertEqual((f['name'], f['time']['best']['name']) + self.secs(f),
                         ('Тецкатль, Пылающий страж', 'Обман Келари', 7.9, 1.0))
        # Манасса — у каждой карты свой вариант, без удвоения; запас варианта «Ручья» больше на 10%, но «Обман» добивает
        # его тем же шестым применением
        names = ('Ручей', 'Стечение вод', 'Горячие источники')
        for name in names:
            self.assertEqual(self.secs(self.fight(name, 'Манасса')), (7.9, 1.0), name)
        li = self.bzd.lang('ru')
        zones = [self.app._fight_zones(self.data, self.bzd, self.fight(n, 'Манасса'), ['manassa'], None, li) for n in names]
        self.assertEqual(zones, [['MapSpring_'], ['MapSevenWaters'], ['MapSteamingSprings']])
        self.assertEqual([self.app._zone_slots(self.data, self.bzd, ['manassa'], z[0]) for z in zones],
                         [[['SerpentClanCasterBossMapSpring']], [['SerpentClanCasterBossMap']],
                          [['SerpentClanCasterBossMap']]])
        # варианты разной силы: Гориан «Траншей» (запас 594 997) — 10,2 с, «Кроволесья» (475 238) — 7,9 с
        self.assertEqual((self.secs(self.fight('Траншеи'))[0], self.secs(self.fight('Кроволесье'))[0]), (10.2, 7.9))

    def test_ratio_of_tier_one(self):
        # «Залы матриарха» — Файа 16,9 с, отношение к обычному 2,14
        self.assertEqual(self.secs(self.fight('Залы матриарха')), (16.9, 2.14))
        # с отношением от 1,5 на T1 — 12 карт: пары и тройки и три одиночных (в 105 — 28: 13 ложных одиночных и три пары
        # с лишним вариантом)
        high = [f for fs in self.maps.values() for f in fs if f['time'] and f['time']['ratio'] >= 1.5]
        self.assertEqual(len(high), 12)
        self.assertEqual(sorted(f['name'] for f in high if len(f['sites']) == 1),
                         sorted(['Файа, хранительница Колыбели', 'Фикс, хранитель Искры', 'Яманра, Чудовище']))
        # пары — без второго варианта: «Заброшенное поместье» (Эвелин и Варлок) — 2,0 (в 105 — 3,0); «Серные пещеры»
        # (Костяной колосс и Повелитель Ямы) — меньше 1,5 (в 105 — 2,43)
        self.assertEqual(self.secs(self.fight('Заброшенное поместье'))[1], 2.0)
        self.assertLess(self.fight('Серные пещеры')['time']['ratio'], 1.5)

    def test_tier_medians(self):
        # тиры шагов карт плана автора (T1 · T6 · T11 · T15, уровни 65 · 70 · 75 · 79): медиана лучшей атаки по боссам
        # карт — 7,9 · 12,4 · 19,2 · 25,9 с (счёт ведущей); босс с вариантами — по дольшему (Гориан — 10,2 с «Траншей»)
        got = [round(self.app._tier_usual(self.data, self.bzd, self.fighter, lv), 1) for lv in (65, 70, 75, 79)]
        self.assertEqual(got, [7.9, 12.4, 19.2, 25.9])
        rows = {s: sec for sec, s, _a in self.app._tier_boss_best(self.data, self.bzd, self.fighter, 65)}
        self.assertEqual(round(rows['gorian'], 1), 10.2)

    def test_campaign_forms_and_pairs(self):
        # кампания — как была: фазы, которых нет ни в одной зоне (их ставит бой), подряд — у Тавакая Вождь, «Павший» и
        # «Поглощённый» (poe2wiki: три фазы), у Короля в тумане две; пара одной записи — оба (Изольда и Хельдра)
        def slots(s, z):
            return self.app._zone_slots(self.data, self.bzd, [s], z)
        self.assertEqual(slots('tavakai', 'G4_11_2'),
                         [['KaruiCaptainBoss'], ['KaruiCaptainBoss_2'], ['KaruiCaptainBoss_3']])
        self.assertEqual(slots('king-in-the-mists', 'G1_12'), [['VoodooKingBoss2'], ['VoodooKingBoss3']])
        self.assertEqual(slots('isolde-and-heldra', 'P1_1'),
                         [['IgnagdukBogWitchHagBattleInterlude'], ['UrchinHagBossHagBattleInterlude']])

    def test_zone_of_the_hero(self):
        # бой зоны, где герой («Босс карты»), — по монстрам этой зоны: в «Зарослях» Тецкатль один — 7,9 с, отношение 1
        import server
        root = Path(self.tmp.name)
        log = root / 'Client-overgrown.txt'
        log.write_text('2026/12/04 02:00:00 1 a [DEBUG Client 1] Generating level 65 area "MapOvergrown" with seed 1\n'
                       '2026/12/04 02:00:00 1 a [INFO Client 1] [SCENE] Set Source [Заросли]\n', encoding='utf-8')
        app = pinned.app(log, root / 'plan.json', root / 'runs-overgrown')
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
            app._damage_prep = lambda v, data: self.prep
            z = app.view()['bz']['zone']
            # Path of Building здесь нет, а призрака героя прежний счёт не видит: сколько бьёт тот — не сказать, и времени нет
            self.assertEqual([f['time'] for f in z], [None])
            app._bump()
            with mock.patch.object(invest.Damage, 'unseen', return_value=False):
                app._meters = (None, {}, None, (None, None))
                z = app.view()['bz']['zone']
        self.assertEqual([(f['name'], round(f['time']['best']['seconds'], 1), round(f['time']['ratio'], 2)) for f in z],
                         [('Тецкатль, Пылающий страж', 7.9, 1.0)])
