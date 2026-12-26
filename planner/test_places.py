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
            'weapon': places.takes(CAT, 'weapon'), 'offhand': slot['takes'], 'flask-life': ['LifeFlask'], 'flask-mana': ['ManaFlask']}})
        # узел взял герой, а план о нём молчит: место шире для ответа о вещи, сам план прежний
        wide = places.widened(plain, hands.Rules(cat, active={'giants-blood'}))
        self.assertEqual(set(next(s for s in wide['slots'] if s['id'] == 'offhand')['takes']), set(slot['takes']))
        self.assertEqual(off(['jewel_slot1'])[0], plain)
        for plan, on in ((giant, {'giants-blood'}), (plain, ())):
            self.assertIs(places.widened(plan, hands.Rules(cat, active=on)), plan)

    def test_a_wand_beside_a_bow_with_the_node(self):
        """«Колдовская стрельба» в плане: вторая рука берёт и жезлы, период выводится из цели, проверка о руках молчит. Узел
        только с карт, а жезл нужен раньше, или узла нет вовсе — проверка называет узел; так же о двуручном во второй руке."""
        import buildcheck
        import core
        steps = [{'id': 'start', 'zone': 'G1_1', 'name': 'Берег'}, {'id': 'trial', 'zone': 'G1_2', 'name': 'Испытание'},
                 {'id': 'maps', 'zone': 'G1_4', 'name': 'Карты'}]
        node, blood = 'passive_keystone_arcane_archery', 'passive_keystone_giants_blood'
        lines = {node: ['You can equip a Wand while wielding a Bow'], blood: ['You can wield Two-Handed Axes, Maces and Swords in one hand']}
        cat = dict(CAT, _handNodes=hands.exception_nodes(CAT, lines))

        def plan(main, off, *stages):
            raw = {'title': 'проба', 'steps': steps, 'slots': [], 'goals': [
                {'id': 'w', 'slot': 'weapon', 'title': main, 'need': 'start'}, {'id': 'o', 'slot': 'offhand', 'title': off, 'need': 'start'}],
                'stages': [{'id': 's%d' % i, 'name': 'Этап %d' % i, 'tree': 't%d' % i, **({'from': at} if at else {})}
                           for i, (at, _) in enumerate(stages)],
                'tree': {'phases': [{'id': 't%d' % i, 'name': str(i), 'nodes': [{'id': x} for x in ids]} for i, (_, ids) in enumerate(stages)]}}
            made, _ = core.norm_plan(raw, cat)
            slot = next(s for s in made['slots'] if s['id'] == 'offhand')
            return 'Wand' in slot['takes'], slot['wear'], list(dict.fromkeys(
                (f['text'], f['detail'], f['where']) for f in buildcheck.hand_findings(cat, made, lines)))

        bow, wand, sword = 'Луки (Bow)', 'Жезлы (Wand)', 'Двуручные мечи (Two Hand Sword)'
        both = 'Оружие [Луки] и Вторая рука [Жезлы] вместе не надеть'
        need = 'нужен узел «Колдовская стрельба (Arcane Archery)»'
        self.assertEqual(plan(bow, wand, (None, [node])), (True, [{'classes': ['Wand']}], []))
        self.assertEqual(plan(bow, wand, (None, []), ('maps', [node])),
                         (True, [{'classes': ['Wand']}], [(both, need, 'шаги «Берег» — «Испытание»')]))
        self.assertEqual((plan(bow, wand, (None, []))[0], plan(bow, wand, (None, []))[2]),
                         (False, [(both, need, 'шаги «Берег» — «Карты»')]))
        self.assertEqual(plan(sword, sword, (None, []))[2], [('Оружие [Двуручные мечи] и Вторая рука [Двуручные мечи] вместе не надеть',
                                                              "нужен узел «Кровь гиганта (Giant's Blood)»", 'шаги «Берег» — «Карты»')])
        self.assertEqual(plan(sword, sword, (None, [blood]))[2], [])
        # узел во вторую руку такого не пустит — так и сказано; посох рядом с жезлом план назвал сам
        self.assertEqual(plan(bow, 'Посохи (Staff)', (None, [node]))[2], [
            ('Оружие [Луки] и Вторая рука [Посохи] вместе не надеть', 'Посохи во вторую руку не надеть', 'шаги «Берег» — «Карты»')])

    def test_a_unique_item_that_changes_the_rule_of_hands(self):
        """«Кровь гиганта» от предмета плана («Древохваты», «Несущий дождь»), узла в плане нет: вторая рука берёт двуручное с
        шага, где предмет по плану надевают, и до следующего предмета этого места. До него и после — проверка называет шаги,
        а рука, о которой план молчит, свободна только пока предмета нет."""
        import buildcheck
        import core
        steps = [{'id': 'start', 'zone': 'G1_1', 'name': 'Берег'}, {'id': 'trial', 'zone': 'G1_2', 'name': 'Испытание'},
                 {'id': 'maps', 'zone': 'G1_4', 'name': 'Карты'}]
        node = 'passive_keystone_giants_blood'
        cat, lines = dict(CAT, _handNodes={'giants-blood': [node]}), {node: ['You can wield Two-Handed Axes, Maces and Swords in one hand']}

        def item(gid, slot, title, use=None, **more):
            return dict({'id': gid, 'slot': slot, 'title': title}, **dict({'use': use} if use else {}, **more))

        def plan(*goals, big=('weapon', 'offhand')):
            raw = {'title': 'проба', 'steps': steps, 'slots': [], 'goals': [
                item('b-' + pid, pid, 'Двуручные мечи (Two Hand Sword)', need='start') for pid in big] + list(goals)}
            made, _ = core.norm_plan(raw, cat)
            slot = next(s for s in made['slots'] if s['id'] == 'offhand')
            return ('Two Hand Mace' in slot['takes'], [x for x in places.hand_takes(cat, made)['on'] if x == 'giants-blood'],
                    [p.get('gaps') or p.get('cut') for p in slot['wear']],
                    list(dict.fromkeys((f['detail'], f['where']) for f in buildcheck.hand_findings(cat, made, lines))))

        gloves, helm = 'Древохваты (Treefingers)', 'Несущий дождь (The Bringer of Rain)'
        need = "нужен узел «Кровь гиганта (Giant's Blood)»"
        ok = (True, ['giants-blood'], [None], [])
        self.assertEqual(plan(item('g', 'gloves', gloves)), ok)
        self.assertEqual(plan(item('h', 'helmet', helm)), ok)
        self.assertEqual(plan(item('g', 'gloves', 'Клёпаные рукавицы (Riveted Mitts)')),
                         (False, [], [None], [(need, 'шаги «Берег» — «Карты»')]))
        # предмет надевают позже, снимают раньше; стат того же места его не снимает, а любой другой предмет — да
        self.assertEqual(plan(item('g', 'gloves', gloves, 'maps')), ok[:3] + ([(need, 'шаги «Берег» — «Испытание»')],))
        self.assertEqual(plan(item('g', 'gloves', gloves), item('x', 'gloves', 'любые', 'maps', any=True)), ok[:3] + ([(need, 'шаг «Карты»')],))
        self.assertEqual(plan(item('g', 'gloves', gloves), item('l', 'gloves', 'от 40', 'maps', part='life', stat='life', min=40)), ok)
        # вторая рука, о которой план молчит: свободна, пока предмета нет
        two = {'at': 'start', 'why': 'оружие двуручное'}
        self.assertEqual(plan(big=('weapon',))[2:], ([two], []))
        self.assertEqual(plan(item('g', 'gloves', gloves), big=('weapon',))[2:], ([None], []))
        self.assertEqual(plan(item('g', 'gloves', gloves, 'maps'), big=('weapon',))[2:], ([[dict(two, to='maps')]], []))
        self.assertEqual(plan(item('g', 'gloves', gloves), item('x', 'gloves', 'любые', 'maps', any=True), big=('weapon',))[2:],
                         ([dict(two, at='maps')], []))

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

    def test_an_off_hand_the_plan_is_silent_about(self):
        """План о второй руке молчит: её период — всё, что пускает игра, а не желание автора. Пока в неё ничего не надеть, она
        свободна — хоть с первого шага — и до шага, с которого основная рука или узел этапа снова что-то пускают, и так сколько
        угодно раз; проверка билда о руках молчит, а «Игра» говорит, почему рука свободна. Названный предмет или стат второй
        руки — по-прежнему ошибка."""
        import buildcheck
        import core
        steps = [{'id': 'start', 'zone': 'G1_1', 'name': 'Берег'}, {'id': 'trial', 'zone': 'G1_2', 'name': 'Испытание'},
                 {'id': 'maps', 'zone': 'G1_4', 'name': 'Карты'}]
        node = 'passive_keystone_giants_blood'
        cat = dict(CAT, _handNodes={'giants-blood': [node]})
        lines = {node: ['You can wield Two-Handed Axes, Maces and Swords in one hand']}

        def item(gid, title, use=None, slot='weapon', **more):
            return dict({'id': gid, 'slot': slot, 'title': title}, **dict({'use': use} if use else {}, **more))

        def plan(*goals, stages=()):
            raw = {'title': 'проба', 'steps': steps, 'slots': [], 'goals': list(goals), 'stages': [
                {'id': 's%d' % i, 'name': 'Этап %d' % i, 'tree': 't%d' % i, **({'from': at} if at else {})} for i, (at, _) in enumerate(stages)],
                'tree': {'phases': [{'id': 't%d' % i, 'name': str(i), 'nodes': [{'id': x} for x in ids]} for i, (_, ids) in enumerate(stages)]}}
            made, _ = core.norm_plan(raw, cat)
            wear = next(s for s in made['slots'] if s['id'] == 'offhand')['wear']
            return ([(p.get('from'), p.get('until'), p.get('cut'), p.get('gaps')) for p in wear],
                    [f['text'] for f in buildcheck.hand_findings(cat, made, lines) if f.get('kind') == 'hands'], made)

        def off(at, **to):
            return dict({'at': at, 'why': 'оружие двуручное'}, **to)

        wand, staff = 'Жезлы (Wand)', 'Посохи (Staff)'
        for title in ('Боевые посохи (Quarterstaff)', 'Посохи (Staff)', 'Двуручные булавы (Two Hand Mace)', 'Самострелы (Crossbow)',
                      'Талисманы (Talisman)'):
            self.assertEqual(plan(item('w', title))[:2], ([(None, None, off('start'), None)], []), title)
        # основная рука берёт двуручное позже, а потом снова одноручное; узел появился с этапом — рука снова нужна
        self.assertEqual(plan(item('a', wand), item('b', staff, 'trial'))[:2], ([(None, 'start', off('trial'), None)], []))
        self.assertEqual(plan(item('a', wand), item('b', staff, 'trial'), item('c', wand, 'maps'))[:2],
                         ([(None, None, None, [off('trial', to='maps')])], []))
        self.assertEqual(plan(item('w', 'Двуручные булавы (Two Hand Mace)'), stages=[(None, []), ('maps', [node])])[:2],
                         ([(None, None, None, [off('start', to='maps')])], []))
        # двуручное, одноручное и снова двуручное: рука свободна дважды
        thrice = plan(item('a', staff), item('b', wand, 'trial'), item('c', staff, 'maps'))
        self.assertEqual(thrice[:2], ([(None, 'trial', off('maps'), [off('start', to='trial')])], []))
        # у второй руки свой период с карт: до него она свободна
        self.assertEqual(plan(item('a', 'Посохи (Staff)'), item('b', wand, 'maps'), item('o', 'Фокусы (Focus)', 'maps', 'offhand'))[:2],
                         ([(None, None, off('start'), None), ('maps', None, None, None)], []))
        # чего план во второй руке ждёт, то проверка и судит
        self.assertEqual(plan(item('w', 'Посохи (Staff)'), item('o', 'Гербовые щиты (CrestShield)', slot='offhand'))[:2],
                         ([(None,) * 4], ['Оружие [Посохи] и Вторая рука [Гербовые щиты] вместе не надеть']))
        wear, found, _ = plan(item('w', 'Посохи (Staff)'), item('o', 'от 40', slot='offhand', part='es', stat='es', min=40))
        self.assertEqual((wear, len(found)), ([(None,) * 4], 1))

        def free(made, *zones):
            run = core.Run('r', 100)
            run.events = [{'type': 'zone', 'ts': 100 + 600 * i, 'code': code, 'level': i + 1, 'name': code, 'seed': 1}
                          for i, code in enumerate(zones)]
            v = core.derive(made, run, 100 + 600 * len(zones), hand_rules=hands.Rules(CAT, made['hands']))
            return next(r for r in v['holders'] if r.get('slot') == 'offhand').get('free')

        zones, why = ('G1_1', 'G1_2', 'G1_4'), 'оружие двуручное'
        for made, told in ((plan(item('a', staff), item('b', wand, 'maps'))[2], [why, why, None]), (thrice[2], [why, None, why]),
                           (plan(item('a', wand), item('b', staff, 'trial'), item('c', wand, 'maps'))[2], [None, why, None])):
            self.assertEqual([free(made, *zones[:n]) for n in (1, 2, 3)], told)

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

    def test_a_node_without_its_item_is_from_the_amulet(self):
        """Место узла с предмета не записано — это амулет: место игры, а у слотов автора — его слот амулета."""
        def plan(items, *slots):
            return {'slots': list(slots), 'tree': {'attr': 'int', 'phases': [{'id': 'a', 'nodes': [], 'items': items}, {'id': 'b', 'nodes': []}, None]}}

        def spots(build):
            return [x.get('slot') for x in places.with_amulet(build)['tree']['phases'][0]['items']]
        bare = [{'id': 'n'}, {'id': 'm', 'slot': None}, {'id': 'k', 'slot': 'ring1'}]
        neck, ring = {'id': 'neck', 'wear': [{'classes': ['Amulet']}]}, {'id': 'ring', 'wear': [{'classes': ['Ring']}]}
        build = plan(bare)
        self.assertEqual(spots(build), ['amulet', 'amulet', 'ring1'])
        self.assertEqual((build, places.with_amulet(build)['tree']['attr']), (plan(bare), 'int'))        # сам билд прежний
        self.assertEqual(spots(plan(bare, ring, neck)), ['neck', 'neck', 'ring1'])
        # записано всё, амулета в билде нет, дерева нет, раздел чужого вида — тот же билд
        for same in (plan([{'id': 'n', 'slot': 'ring1'}]), plan(bare, ring), {}, None, {'tree': []}, {'tree': {'phases': 'x'}}, plan('x'), plan([7])):
            self.assertIs(places.with_amulet(same), same)

    def test_file_version_of_a_plan_in_places(self):
        build = {'version': 2, 'title': 'т', 'slots': [], 'stages': [], 'goals': [{'id': 'g', 'slot': 'weapon', 'title': 'Жезлы (Wand)'}]}
        self.assertEqual(planlib.file_version(json.dumps(build, ensure_ascii=False)), 6)
        self.assertEqual(planlib.file_version(json.dumps(dict(build, goals=[]))), 1)
        # места игры и места, что есть не у всякого плана («Монеты» Убийцы: places.OPTIONAL) — цель в них не «нет слота»
        self.assertEqual(places.ids_of(build), set(places.IDS) | set(places.OPTIONAL))


if __name__ == '__main__':
    unittest.main()
