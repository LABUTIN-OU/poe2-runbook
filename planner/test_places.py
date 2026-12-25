# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Места предметов из игры (places.py): десять мест в любом плане, периоды — из целей-предметов, руки — по месту,
предмет вне плана находит своё место, план прежнего вида (слоты записал автор) переводится без потерь.
Запуск: python -X utf8 -m unittest planner.test_places"""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gamedata  # noqa: E402
import hands  # noqa: E402
import itemcopy  # noqa: E402
import places  # noqa: E402
import planlib  # noqa: E402

CAT = gamedata.load(HERE.parent / 'catalog' / 'data')
HAVE = bool(CAT and (CAT.get('hands') or {}).get('classes') and CAT.get('bases'))
STEPS = [{'id': 'riverbank'}, {'id': 'clearfell'}, {'id': 'ascension'}, {'id': 'maps'}]


def wear(slots, pid):
    s = next(x for x in slots if x['id'] == pid)
    return [(p.get('from'), p['classes'], p.get('kind')) for p in s['wear']]


@unittest.skipUnless(HAVE, 'каталог данных игры не собран')
class PlacesTest(unittest.TestCase):

    def test_every_plan_has_the_ten_places_of_the_game(self):
        slots = places.derive(CAT, [], STEPS)
        self.assertEqual([s['id'] for s in slots], list(places.IDS))
        self.assertEqual([s['name'] for s in slots][:3], ['Оружие', 'Вторая рука', 'Шлем'])
        weapon, off = slots[0], slots[1]
        # в руки — что пускает таблица рук: посох и жезл — в оружие, фокус и щиты (в 1.0 — три класса) — во вторую руку,
        # скипетр — в обе
        self.assertTrue({'Wand', 'Staff', 'Sceptre'} <= set(weapon['takes']) and 'Focus' not in weapon['takes'])
        self.assertTrue({'Focus', 'TowerShield', 'Targe', 'CrestShield', 'Sceptre'} <= set(off['takes'])
                        and 'Staff' not in off['takes'])
        self.assertEqual((weapon['hand'], off['hand']), ('main', 'off'))
        # пока план о месте молчит, в нём носят всё, что пускает игра
        self.assertEqual(wear(slots, 'weapon'), [(None, weapon['takes'], None)])
        self.assertEqual(wear(slots, 'ring2'), [(None, ['Ring'], None)])

    def test_periods_come_from_item_goals(self):
        goals = [{'id': 'w1', 'slot': 'weapon', 'title': 'любое', 'any': True, 'need': 'clearfell'},
                 {'id': 'w2', 'slot': 'weapon', 'title': 'Жезлы (Wand)', 'need': 'ascension'},
                 {'id': 'w3', 'slot': 'weapon', 'title': 'Гремящий скипетр (Rattling Sceptre)', 'use': 'ascension'},
                 {'id': 'o1', 'slot': 'offhand', 'title': 'Гербовые щиты (CrestShield)'},
                 {'id': 'b1', 'slot': 'body', 'title': 'Нательные доспехи · Энергощит (Body Armour · Energy Shield)'},
                 {'id': 'o2', 'slot': 'offhand', 'part': 'es', 'stat': 'es', 'min': 200, 'title': 'от 200', 'use': 'maps'},
                 {'id': 'h1', 'slot': 'helmet', 'title': 'любой', 'any': True}]
        slots = places.derive(CAT, goals, STEPS)
        # «любое» класса не называет — период берёт то, что назвали другие цели; скипетр — свой период с шага use
        self.assertEqual(wear(slots, 'weapon'), [(None, ['Wand'], None), ('ascension', ['Sceptre'], None)])
        # группа класса даёт класс (у гербовых щитов 1.0 один род — группа его не называет), группа с родом — и род;
        # период только со статами носит то же, что прошлый
        self.assertEqual(wear(slots, 'offhand'), [(None, ['CrestShield'], None), ('maps', ['CrestShield'], None)])
        self.assertEqual(wear(slots, 'body'), [(None, ['Body Armour'], 'int_armour')])
        self.assertEqual(wear(slots, 'helmet'), [(None, ['Helmet'], None)])

    def test_off_hand_follows_the_main_hand(self):
        """Вторая рука по правилам рук (их решение 2026-12-15): период второй руки кончается на шаге, с которого основная
        рука берёт то, с чем его не надеть, — дальше она свободна; исключения — по узлам версий дерева и Восхождения
        этапа; период, который не надеть уже на его первом шаге, не трогается (ошибка плана — её скажет проверка)."""
        nodes = {'giants-blood': ['passive_keystone_giants_blood'], 'instruments-of-power': ['AscendancySorceress3Notable5_']}
        cat = dict(CAT, _handNodes=nodes)

        def plan(main, off, tree=(), asc=()):
            slots = places.derive(cat, [], STEPS)
            for s in slots:
                if s['id'] == 'weapon':
                    s['wear'] = [dict({'from': f} if f else {}, classes=c) for f, c in main]
                if s['id'] == 'offhand':
                    s['wear'] = [dict({'from': f} if f else {}, classes=c) for f, c in off]
            raw = {'steps': STEPS, 'goals': [], 'stages': [{'id': 's', 'name': 'Этап', 'tree': 't', 'ascendancy': 'a'}],
                   'tree': {'phases': [{'id': 't', 'nodes': [{'id': n} for n in tree]}]},
                   'ascendancy': {'phases': [{'id': 'a', 'nodes': [{'id': n} for n in asc]}]}}
            return {s['id']: s for s in places.free_hand(cat, raw, slots)}['offhand']['wear']

        # их случай: жезл, с «восхождения» — двуручный посох; во второй руке скипетр, с карт — фокус
        main = [(None, ['Wand']), ('ascension', ['Staff'])]
        off = [(None, ['Sceptre']), ('maps', ['Focus'])]
        got = plan(main, off, asc=['AscendancySorceress3Notable5_'])
        self.assertEqual((got[0]['until'], got[0]['cut']), ('clearfell', {'at': 'ascension', 'why': 'оружие двуручное'}))
        self.assertNotIn('cut', got[1])                         # фокус рядом с посохом — «Орудия власти» в плане
        # без «Орудий власти» фокус рядом с посохом не надеть уже на его первом шаге: период остаётся, как записан
        got = plan(main, off)
        self.assertEqual([('cut' in p, p.get('until')) for p in got], [(True, 'clearfell'), (False, None)])
        # «Кровь гиганта» (ключевой узел дерева): двуручная булава в одной руке — щит остаётся
        main = [(None, ['One Hand Mace']), ('ascension', ['Two Hand Mace'])]
        off = [(None, ['CrestShield'])]
        self.assertNotIn('cut', plan(main, off, tree=['passive_keystone_giants_blood'])[0])
        self.assertEqual(plan(main, off)[0]['cut']['at'], 'ascension')
        # основная рука, с которой вторую можно носить, период не обрезает
        self.assertNotIn('cut', plan([(None, ['Wand']), ('ascension', ['Sceptre'])], [(None, ['Focus'])])[0])

    def test_the_node_an_off_hand_needs_is_named(self):
        """Скипетр во второй руке, а оружие дальше — талисман: причина называет узел «Царь дикой природы», а не его запись."""
        cat = dict(CAT, _handNodes={'lord-of-the-wilds': ['passive_keystone_lord_of_the_wilds']})
        raw = {'steps': STEPS, 'slots': [], 'goals': [
            {'id': 'w1', 'slot': 'weapon', 'title': 'Жезлы (Wand)'},
            {'id': 'w2', 'slot': 'weapon', 'title': 'Талисманы (Talisman)', 'use': 'maps'},
            {'id': 'o1', 'slot': 'offhand', 'title': 'Скипетры (Sceptre)'}]}
        off = next(s for s in places.apply(cat, raw)['slots'] if s['id'] == 'offhand')
        self.assertEqual(off['wear'][0]['cut'], {'at': 'maps', 'why': 'нужен узел «Царь дикой природы (Lord of the Wilds)»'})

    def test_two_handed_in_the_off_hand_with_the_node(self):
        """«Кровь гиганта» в плане: игра пускает во вторую руку двуручные топоры, булавы и мечи — место их принимает, цель
        даёт период; плана без узла это не касается."""
        node = 'passive_keystone_giants_blood'
        cat, big = dict(CAT, _handNodes={'giants-blood': [node]}), ['Two Hand Axe', 'Two Hand Mace', 'Two Hand Sword']

        def off(tree, cat=cat):
            raw = {'steps': STEPS, 'slots': [], 'goals': [
                {'id': 'w', 'slot': 'weapon', 'title': 'Двуручные мечи (Two Hand Sword)'},
                {'id': 'o', 'slot': 'offhand', 'title': 'Двуручные мечи (Two Hand Sword)'}],
                'tree': {'phases': [{'id': 't', 'nodes': [{'id': n} for n in tree]}]}}
            return places.apply(cat, raw), next(s for s in places.apply(cat, raw)['slots'] if s['id'] == 'offhand')
        plain, slot = off(['jewel_slot1'])
        self.assertEqual((slot['takes'], places.hand_takes(cat, plain)['on']), (places.takes(CAT, 'offhand'), []))
        self.assertEqual(off([node], CAT)[1]['takes'], slot['takes'])              # каталог узлов исключений не знает — как прежде
        giant, slot = off([node])
        self.assertEqual(sorted(set(slot['takes']) - set(places.takes(CAT, 'offhand'))), big)
        self.assertEqual([p['classes'] for p in slot['wear']], [['Two Hand Sword']])
        self.assertEqual(places.hand_takes(cat, giant), {'on': ['giants-blood'], 'takes': {
            'weapon': places.takes(CAT, 'weapon'), 'offhand': slot['takes']}})
        # узел взял герой, а план о нём молчит: место шире для ответа о вещи, сам план прежний
        wide = places.widened(plain, hands.Rules(cat, active={'giants-blood'}))
        self.assertEqual(set(next(s for s in wide['slots'] if s['id'] == 'offhand')['takes']), set(slot['takes']))
        self.assertEqual(off(['jewel_slot1'])[0], plain)
        for plan, on in ((giant, {'giants-blood'}), (plain, ())):
            self.assertIs(places.widened(plan, hands.Rules(cat, active=on)), plan)

    def test_play_page_says_the_off_hand_is_free(self):
        """«Игра»: после шага, с которого в основной руке по плану двуручное, вторая рука свободна — без предмета плана
        (скипетр не ждёт «пока оружие двуручное»), с причиной; со своим следующим периодом — снова по плану; проверка
        билда о руках молчит: окно — правило игры, а не ошибка плана."""
        import buildcheck
        import core
        steps = [{'id': 'start', 'zone': 'G1_1', 'name': 'Берег'}, {'id': 'trial', 'zone': 'G1_2', 'name': 'Испытание'},
                 {'id': 'after', 'zone': 'G1_4', 'name': 'После вознесения'}, {'id': 'maps', 'zone': 'G1_5', 'name': 'Карты'}]
        goals = [{'id': 'w-wand', 'slot': 'weapon', 'title': 'Жезлы (Wand)', 'need': 'start'},
                 {'id': 'w-staff', 'slot': 'weapon', 'title': 'Раздирающий посох (Rending Staff)', 'use': 'trial', 'need': 'trial'},
                 {'id': 'o-sc', 'slot': 'offhand', 'title': 'Гремящий скипетр (Rattling Sceptre)', 'need': 'start'},
                 {'id': 'o-focus', 'slot': 'offhand', 'title': 'Фокусы (Focus)', 'use': 'maps', 'need': 'maps'}]
        plan, problems = core.norm_plan({'title': 'проба', 'steps': steps, 'slots': [], 'goals': goals}, CAT)

        def off(zones):
            run = core.Run('r', 100)
            run.events = [{'type': 'zone', 'ts': 100 + 600 * i, 'code': code, 'level': i + 1, 'name': code, 'seed': 1}
                          for i, code in enumerate(zones)]
            run.worn = {'weapon/': {'item': {'cls_id': 'Staff', 'tags': ['staff', 'twohand']}, 'at': 50}} if len(zones) > 1 else {}
            v = core.derive(plan, run, 100 + 600 * len(zones), hand_rules=hands.Rules(CAT, plan['hands']))
            row = next(r for r in v['holders'] if r.get('slot') == 'offhand')
            b = row['base'] or {}
            return row.get('free'), [g['id'] for g in (b.get('have'), b.get('next'), b.get('later')) if g]

        self.assertEqual(off(('G1_1',)), (None, ['o-sc']))                       # до посоха — скипетр по плану
        self.assertEqual(off(('G1_1', 'G1_2')), ('оружие двуручное', []))        # посох: вторая рука свободна
        self.assertEqual(off(('G1_1', 'G1_2', 'G1_4', 'G1_5'))[0], None)          # карты: её следующий период
        found = [f for f in buildcheck.hand_findings(CAT, plan) if f.get('kind') == 'hands']
        self.assertEqual([f['text'] for f in found], ['Оружие [Посохи] и Вторая рука [Фокусы] вместе не надеть'])

    def test_hands_are_named_by_the_place(self):
        plan = places.apply(CAT, {'steps': STEPS, 'goals': [], 'slots': []})
        self.assertEqual(hands.which(CAT, plan['slots']), {'main': 'weapon', 'off': 'offhand'})

    def test_an_item_off_the_plan_finds_its_place(self):
        """Посох, когда план хочет жезл: окно сравнения предлагает «Оружие» — надеть его можно, план о нём просто молчит."""
        goals = [{'id': 'w2', 'slot': 'weapon', 'title': 'Жезлы (Wand)', 'need': 'ascension'}]
        plan = places.apply(CAT, {'steps': STEPS, 'goals': goals, 'slots': []})
        self.assertEqual(wear(plan['slots'], 'weapon'), [(None, ['Wand'], None)])
        view = {'holders': [{'id': 'slot:' + s['id'], 'slot': s['id']} for s in plan['slots']]}
        staff = {'name': 'x', 'base': 'Звенящий посох', 'base_en': 'Chiming Staff', 'cls': 'Посохи', 'cls_id': 'Staff',
                 'tags': ['staff', 'twohand']}
        cmp = itemcopy.compare(plan, view, staff)
        self.assertEqual(([r['slot'] for r in cmp['rows']], cmp['note']), (['weapon'], None))
        ring = {'name': 'y', 'base': 'Железное кольцо', 'base_en': 'Iron Ring', 'cls': 'Кольца', 'cls_id': 'Ring', 'tags': ['ring']}
        self.assertEqual([r['slot'] for r in itemcopy.compare(plan, view, ring)['rows']], ['ring1', 'ring2'])

    def test_a_plan_with_slots_of_its_author_is_left_to_upgrade(self):
        raw = {'steps': STEPS, 'goals': [], 'slots': [{'id': 'weapon', 'name': 'Оружие', 'wear': [{'classes': ['Wand']}]}]}
        self.assertIs(places.apply(CAT, raw), raw)
        self.assertIs(places.apply(None, {'steps': STEPS, 'goals': []}).get('slots'), None)

    def test_upgrade_keeps_what_the_periods_said(self):
        """Прежний вид: класс и род, которые говорил период, а цели — нет, становятся целями-группами без срока; классы рядом
        с названными целями (скипетр в оружии до жезла) — разрешение, целью не становятся."""
        build = {'slots': [
            {'id': 'weapon', 'name': 'Оружие', 'wear': [{'classes': ['Sceptre', 'Wand']}, {'from': 'ascension', 'classes': ['Sceptre']}]},
            {'id': 'offhand', 'name': 'Вторая рука', 'wear': [{'classes': ['Sceptre']}, {'from': 'maps', 'classes': ['Focus']}]},
            {'id': 'helmet', 'name': 'Шлем', 'wear': [{'classes': ['Helmet'], 'kind': 'int_armour'}]},
            {'id': 'body', 'name': 'Нательный доспех', 'wear': [{'classes': ['Body Armour']}]}],
            'goals': [{'id': 'wand', 'slot': 'weapon', 'title': 'Жезлы (Wand)', 'need': 'clearfell'},
                      {'id': 'sc', 'slot': 'weapon', 'title': 'Скипетры (Sceptre)', 'use': 'ascension'},
                      {'id': 'osc', 'slot': 'offhand', 'title': 'Скипетры (Sceptre)'},
                      {'id': 'oes', 'slot': 'offhand', 'part': 'es', 'stat': 'es', 'min': 200, 'title': 'от 200', 'use': 'maps'},
                      {'id': 'hany', 'slot': 'helmet', 'title': 'любой', 'any': True}],
            'stages': [{'id': 's', 'name': 'Этап', 'slotStats': {'body': {'order': ['es'], 'sum': [], 'tie': []}}}]}
        new = places.upgrade(CAT, build, STEPS)
        self.assertEqual(new['slots'], [])
        added = [g for g in new['goals'] if g['id'] not in {x['id'] for x in build['goals']}]
        self.assertEqual(added, [{'id': 'offhand-focus', 'slot': 'offhand', 'title': 'Фокусы (Focus)', 'use': 'maps'},
                                 {'id': 'helmet-helmet-int-armour', 'slot': 'helmet', 'title': 'Шлемы · Энергощит (Helmet · Energy Shield)'}])
        # цель-группа — за последней целью своего места
        ids = [g['id'] for g in new['goals']]
        self.assertEqual(ids.index('offhand-focus'), ids.index('oes') + 1)
        slots = places.derive(CAT, new['goals'], STEPS)
        self.assertEqual(wear(slots, 'offhand'), [(None, ['Sceptre'], None), ('maps', ['Focus'], None)])
        self.assertEqual(wear(slots, 'helmet'), [(None, ['Helmet'], 'int_armour')])
        self.assertEqual(wear(slots, 'weapon'), [(None, ['Wand'], None), ('ascension', ['Sceptre'], None)])
        self.assertEqual(new['stages'], build['stages'])
        # переводить нечего — тот же файл
        self.assertIs(places.upgrade(CAT, new, STEPS), new)

    def test_upgrade_maps_slots_of_other_names_to_places(self):
        """Слоты, которые редактор называл по первому классу (wand, focus, ring, ring-2), — в места игры; за ними цели, свои
        списки статов этапов и узлы с амулета в версиях дерева."""
        build = {'slots': [
            {'id': 'wand', 'name': 'Жезл', 'wear': [{'classes': ['Wand']}]},
            {'id': 'focus', 'name': 'Фокус', 'wear': [{'classes': ['Focus']}]},
            {'id': 'ring', 'name': 'Кольцо', 'wear': [{'classes': ['Ring']}]},
            {'id': 'ring-2', 'name': 'Кольцо 2', 'wear': [{'classes': ['Ring']}]},
            {'id': 'neck', 'name': 'Амулет', 'wear': [{'classes': ['Amulet']}]}],
            'goals': [{'id': 'g1', 'slot': 'wand', 'title': 'Жезлы (Wand)'}, {'id': 'g2', 'slot': 'ring-2', 'title': 'любое', 'any': True}],
            'stages': [{'id': 's', 'name': 'Этап', 'slotStats': {'focus': {'order': ['es'], 'sum': [], 'tie': []}}}],
            'tree': {'phases': [{'id': 'v', 'nodes': [], 'items': [{'id': 'n', 'slot': 'neck'}]}]}}
        self.assertEqual(places.mapping(CAT, build['slots']),
                         {'wand': 'weapon', 'focus': 'offhand', 'ring': 'ring1', 'ring-2': 'ring2', 'neck': 'amulet'})
        new = places.upgrade(CAT, build, STEPS)
        # фокус второй руки предметом не назван — его класс хранит цель-группа «Фокусы (Focus)»
        self.assertEqual([(g['id'], g['slot']) for g in new['goals']], [('g1', 'weapon'), ('g2', 'ring2'), ('offhand-focus', 'offhand')])
        self.assertEqual(list(new['stages'][0]['slotStats']), ['offhand'])
        self.assertEqual(new['tree']['phases'][0]['items'], [{'id': 'n', 'slot': 'amulet'}])

    def test_file_version_of_a_plan_in_places(self):
        build = {'version': 2, 'title': 'т', 'slots': [], 'stages': [], 'goals': [{'id': 'g', 'slot': 'weapon', 'title': 'Жезлы (Wand)'}]}
        self.assertEqual(planlib.file_version(json.dumps(build, ensure_ascii=False)), 6)
        self.assertEqual(planlib.file_version(json.dumps(dict(build, goals=[]))), 1)
        # места игры и места, что есть не у всякого плана («Монеты» Убийцы: places.OPTIONAL) — цель в них не «нет слота»
        self.assertEqual(places.ids_of(build), set(places.IDS) | set(places.OPTIONAL))


if __name__ == '__main__':
    unittest.main()
