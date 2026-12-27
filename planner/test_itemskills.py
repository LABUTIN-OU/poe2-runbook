# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Умение, которое даёт только предмет («Приспешник скелет-воин» у восьми скипетров): в плане его ставят как любое
умение, а на «Игре» оно есть, пока надет предмет, который его даёт, — отметок рукой нет, уровень от предмета, камни
поддержки в нём при снятом предмете снова не вставлены; умение надетого предмета, которого нет в плане, всё равно
видно; проверка плана говорит, где умения по плану не будет. Запуск: python -m unittest planner.test_itemskills"""
import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import attrneed  # noqa: E402
import basepick  # noqa: E402
import buildcheck  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import granted  # noqa: E402
import itemcopy  # noqa: E402

SW = 'Приспешник скелет-воин (Skeletal Warrior)'
STEPS = [{'id': 'start', 'zone': 'G1_1', 'name': 'Берег'}, {'id': 'trial', 'zone': 'G1_2', 'name': 'Испытание'},
         {'id': 'grim', 'zone': 'G1_3', 'name': 'Заросли'}, {'id': 'after', 'zone': 'G1_4', 'name': 'После вознесения'}]
RATTLING = ('Класс предмета: Скипетры\nРедкость: Обычный\nГремящий скипетр\n--------\nДух: 100\n--------\n'
            'Требуется: Уровень 1\n--------\nУровень предмета: 14\n--------\nДарует умение: Приспешник скелет-воин 9 уровня\n')
STOIC = ('Класс предмета: Скипетры\nРедкость: Обычный\nСкипетр стоика\n--------\nДух: 100\n--------\n'
         'Требуется: Уровень 6\n--------\nУровень предмета: 14\n')
WAND = 'Класс предмета: Жезлы\nРедкость: Обычный\nУвядший жезл\n--------\nТребуется: Уровень 1\n--------\nУровень предмета: 3\n'


class ItemSkillTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(Path(HERE).parent / 'catalog' / 'data')
        if not cls.cat or not cls.cat.get('bases') or not cls.cat.get('gems'):
            raise unittest.SkipTest('каталог данных игры не собран')

    def item(self, text):
        return itemcopy.identify(self.cat, itemcopy.parse(text))

    def plan(self, offhand='Гремящий скипетр (Rattling Sceptre)', extra=(), weapon='Увядший жезл (Withered Wand)', wear=None,
             skill=True):
        """План, собранный как на сервере: умения предметов — от предметов плана (granted.add), потом справка игры."""
        raw = {'title': 'проба', 'steps': STEPS, 'slots': [
            {'id': 'weapon', 'name': 'Оружие', 'wear': [{'classes': ['Wand']}]},
            {'id': 'offhand', 'name': 'Вторая рука', 'wear': wear or [{'classes': ['Sceptre']}]}],
            'goals': [{'id': 'w', 'slot': 'weapon', 'title': weapon, 'need': 'start'},
                      {'id': 'off', 'slot': 'offhand', 'title': offhand, 'need': 'trial'}]
            + ([{'id': 'sk', 'kind': 'skill', 'title': SW, 'gemFrom': 1, 'need': 'trial'},
                {'id': 'sup', 'kind': 'support', 'title': 'Последний вздох (Last Gasp)', 'for': 'sk', 'need': 'trial'}]
               if skill else [])
            + list(extra)}
        plan, problems = core.norm_plan(gamedata.with_facts(self.cat, granted.add(self.cat, raw)), self.cat)
        self.assertEqual(problems, [])
        return plan

    def view(self, plan, zones=2, worn=None, marks=()):
        run = core.Run('r', 100)
        run.events = [{'type': 'zone', 'ts': 100 + 100 * i, 'code': s['zone'], 'level': i + 1, 'name': s['zone'], 'seed': 1}
                      for i, s in enumerate(STEPS[:zones])]
        run.worn = worn or {}
        run.marks = [{'goal': g, 'status': st, 'ts': ts} for g, st, ts in marks]
        return core.derive(plan, run, 1000)

    def goal(self, v, gid):
        for c in v['cards']:
            for g in c.get('goals') or ():
                if g['id'] == gid:
                    return g
        for r in v['holders']:
            for lad in [r.get('base') or {}] + (r.get('parts') or []):
                for k in ('have', 'next', 'later', 'bag'):
                    if (lad.get(k) or {}).get('id') == gid:
                        return lad[k]
        return None

    def test_item_text_names_its_skill_and_level(self):
        self.assertEqual(self.item(RATTLING)['grants'], [{'skill': 'Skeletal Warrior', 'title': SW, 'level': 9}])
        en = RATTLING.replace('Класс предмета: Скипетры', 'Item Class: Sceptres').replace('Редкость: Обычный', 'Rarity: Normal') \
            .replace('Гремящий скипетр', 'Rattling Sceptre').replace('Дух: 100', 'Spirit: 100').replace('Требуется: Уровень 1', 'Requires: Level 1') \
            .replace('Уровень предмета: 14', 'Item Level: 14').replace('Дарует умение: Приспешник скелет-воин 9 уровня', 'Grants Skill: Level 9 Skeletal Warrior')
        self.assertEqual(self.item(en)['grants'], [{'skill': 'Skeletal Warrior', 'title': SW, 'level': 9}])
        # строки нет — что даёт сама база, без уровня
        self.assertEqual([g['skill'] for g in self.item(WAND)['grants']], ['Chaos Bolt'])

    def test_plan_marks_a_skill_only_an_item_gives(self):
        plan = self.plan()
        sk = next(g for g in plan['goals'] if g['id'] == 'sk')
        self.assertTrue(sk['fromItem'])
        self.assertNotIn('gemFrom', sk)                     # уровень — от предмета: стартового уровня камня нет
        # скипетров, что дают умение сами: в 1.0 — 7 (было 8: Pious Sceptre стал Chronal Sceptre с Transience — таблицы
        # игры 1.0.0.2, work/dat/reports/items-1.0.md)
        self.assertEqual(len(sk['grantBases']), 7)
        # узнаёт программа все семь, а игроку называет одну: остальных шести в игре не найти (признак drop каталога, 2026-12-24)
        self.assertEqual([n for n in sk['grantBases'] if any(basepick.real(b) for _at, b in basepick.rows(self.cat, n))], ['Rattling Sceptre'])
        # и уникальные скипетры, которые его дают (карточки poe2db, их заметка 2026-12-16), — после баз
        self.assertEqual(sk['grantUniques'], ['Hand of Weeping Black', 'The Dark Defiler'])
        self.assertEqual(sk['grantTitles'], ['Гремящий скипетр (Rattling Sceptre)', 'Рука Чёрного Плача (Hand of Weeping Black)',
                                             'Тёмный осквернитель (The Dark Defiler)'])
        # умение с камнем — не такое
        raw = gamedata.with_facts(self.cat, {'steps': STEPS, 'goals': [{'id': 'x', 'kind': 'skill', 'title': 'Искра (Spark)'}]})
        self.assertNotIn('fromItem', raw['goals'][0])

    def test_skill_comes_and_goes_with_the_item(self):
        plan = self.plan()
        rat, stoic = self.item(RATTLING), self.item(STOIC)
        # предмета нет — умения нет, срок горит; отметка рукой ничего не значит
        g = self.goal(self.view(plan, zones=3, marks=[('sk', 2, 150)]), 'sk')
        self.assertEqual((g['urgency'], g['locked']), ('overdue', True))
        self.assertIn('Гремящий скипетр', g['fact'])
        # надели — умение есть, уровень от предмета, слот назван
        g = self.goal(self.view(plan, zones=3, worn={'offhand/': {'item': rat, 'at': 200}}), 'sk')
        self.assertEqual((g['urgency'], g['locked'], g['itemLevel'], g['itemSlot']), ('done', True, 9, 'Вторая рука'))
        # надели скипетр, который его не даёт, — снова опаздываю
        g = self.goal(self.view(plan, zones=3, worn={'offhand/': {'item': stoic, 'at': 300}}), 'sk')
        self.assertEqual(g['urgency'], 'overdue')

    def test_supports_fall_out_with_the_item(self):
        plan = self.plan()
        rat = self.item(RATTLING)
        # вставлен, когда скипетр уже был надет, — стоит
        g = self.goal(self.view(plan, worn={'offhand/': {'item': rat, 'at': 200}}, marks=[('sup', 2, 250)]), 'sup')
        self.assertEqual(g['urgency'], 'done')
        # скипетр надели заново после того — камень снова не вставлен, как любой камень, которого нет (без «рюкзака»)
        g = self.goal(self.view(plan, worn={'offhand/': {'item': rat, 'at': 300}}, marks=[('sup', 2, 250)]), 'sup')
        self.assertNotEqual(g['urgency'], 'done')
        self.assertNotIn('dropped', g)
        self.assertFalse(g['noSkill'])
        # скипетра нет — вставить некуда
        g = self.goal(self.view(plan, marks=[('sup', 2, 250)]), 'sup')
        self.assertTrue(g['noSkill'] and g['locked'])
        self.assertIn('нет умения', g['fact'] or '')

    def test_supports_that_stand_in_item_skills(self):
        """Сколько камней поддержки стоит в умениях надетых предметов — и умения плана, и не из плана: столько уйдёт вместе с
        предметом. Камень, вставленный до того, как предмет надели, и уровень умения — не в счёт; умение из камня — тоже."""
        rat, wand = self.item(RATTLING), dict(self.item(WAND), grants=[{'skill': 'Chaos Bolt', 'title': 'Снаряд хаоса (Chaos Bolt)', 'level': 3}])
        extra = [{'id': 'gem5-sk', 'kind': 'gem', 'part': 'level', 'title': '5', 'for': 'sk', 'need': 'trial'},
                 {'id': 'own', 'kind': 'skill', 'title': 'Искра (Spark)', 'need': 'start'},
                 {'id': 'own-sup', 'kind': 'support', 'title': 'Пронзание I (Pierce I)', 'for': 'own', 'need': 'start'}]
        run = core.Run('r', 100)
        run.events = [{'type': 'zone', 'ts': 100, 'code': 'G1_1', 'level': 1, 'name': 'G1_1', 'seed': 1}]
        run.sockets = [{'ts': ts, 'skill': 'Chaos Bolt', 'support': x} for ts, x in ((150, 'Пронзание I (Pierce I)'), (250, 'Последний вздох (Last Gasp)'))]
        run.marks = [{'goal': g, 'status': 2, 'ts': 250} for g in ('sup', 'own', 'own-sup', 'gem5-sk')]
        got = []
        for worn in ({'offhand/': {'item': rat, 'at': 200}, 'weapon/': {'item': wand, 'at': 200}}, {'offhand/': {'item': rat, 'at': 300}}, {}):
            run.worn = worn
            got.append(attrneed.view_fitted(core.derive(self.plan(weapon='Жезлы (Wand)', extra=extra), run, 1000)))
        self.assertEqual(got, [{'Skeletal Warrior': (SW, 1), 'Chaos Bolt': ('Снаряд хаоса (Chaos Bolt)', 1)}, {}, {}])

    def test_level_of_the_skill_is_the_items(self):
        rung = {'id': 'gem10-sk', 'kind': 'gem', 'part': 'level', 'title': '10', 'for': 'sk', 'need': 'trial'}
        plan = self.plan(extra=[rung])
        rat = self.item(RATTLING)
        self.assertNotEqual(self.goal(self.view(plan, worn={'offhand/': {'item': rat, 'at': 200}}, marks=[('gem10-sk', 2, 250)]),
                                      'gem10-sk')['urgency'], 'done')
        high = dict(rat, grants=[dict(rat['grants'][0], level=12)])
        g = self.goal(self.view(plan, worn={'offhand/': {'item': high, 'at': 200}}), 'gem10-sk')
        self.assertEqual((g['urgency'], g['locked']), ('done', True))

    def test_skill_of_a_worn_item_not_in_the_plan_is_shown(self):
        # в оружии плана — любой жезл: умения, которое даёт именно этот жезл, в плане нет
        plan = self.plan(weapon='Жезлы (Wand)')
        wand = dict(self.item(WAND), grants=[{'skill': 'Chaos Bolt', 'title': 'Снаряд хаоса (Chaos Bolt)', 'level': 3}])
        run = core.Run('r', 100)
        run.events = [{'type': 'zone', 'ts': 100, 'code': 'G1_1', 'level': 1, 'name': 'G1_1', 'seed': 1}]
        run.worn = {'weapon/': {'item': wand, 'at': 200}}
        run.sockets = [{'ts': 150, 'skill': 'Chaos Bolt', 'support': 'Стремительность I (Swiftness I)'},
                       {'ts': 250, 'skill': 'Chaos Bolt', 'support': 'Последний вздох (Last Gasp)'}]
        v = core.derive(plan, run, 1000)
        self.assertEqual(v['itemSkills'], [{'skill': 'Chaos Bolt', 'title': 'Снаряд хаоса (Chaos Bolt)', 'level': 3, 'slot': 'weapon',
                                            'slotName': 'Оружие', 'supports': ['Последний вздох (Last Gasp)']}])
        # умение плана сюда не идёт
        run.worn['offhand/'] = {'item': self.item(RATTLING), 'at': 200}
        self.assertEqual([x['skill'] for x in core.derive(plan, run, 1000)['itemSkills']], ['Chaos Bolt'])

    def test_plan_check_says_where_the_item_is_missing(self):
        find = lambda plan: [(f['level'], f['text']) for f in buildcheck.item_skill_findings(self.cat, plan)]   # noqa: E731
        self.assertEqual(find(self.plan()), [])
        # любой скипетр к сроку умения — может дать, может нет: план неточен — надо править, с базами, которые дают
        got = buildcheck.item_skill_findings(self.cat, self.plan('Скипетры (Sceptre)'))
        self.assertEqual([f['level'] for f in got], ['bad'])
        self.assertIn('Гремящий скипетр', got[0]['detail'])
        self.assertEqual(got[0]['text'], 'Умение даёт только предмет — по плану такой предмет назван неточно')
        # скипетр, который умения не даёт, — надо править
        self.assertEqual(find(self.plan('Скипетр стоика (Stoic Sceptre)')),
                         [('bad', 'Умение даёт только предмет — в плане нет ни одного такого предмета')])

    # --- умение предмета плана: само, шаги от предмета (их слова 2026-12-15) -------------------------------------------
    def skill_goal(self, plan, en):
        return next((g for g in plan['goals'] if g.get('kind') == 'skill' and core.english_name(g.get('title')) == en), None)

    def test_skill_of_a_plan_item_comes_by_itself(self):
        """«они должны сами появляться когда в плане добавлен предмет»: умения скипетра и жезла плана — целями, хоть автор
        их и не ставил; шаг «Надеть» — срок предмета."""
        plan = self.plan(skill=False)
        sw, bolt = self.skill_goal(plan, 'Skeletal Warrior'), self.skill_goal(plan, 'Chaos Bolt')
        self.assertEqual((sw['id'], sw['need'], sw.get('until'), sw['fromItem']), ('skill-skeletal-warrior', 'trial', None, True))
        self.assertEqual(sw['given'], {'kind': 'item', 'by': 'Гремящий скипетр (Rattling Sceptre)', 'auto': True})
        self.assertEqual((bolt['need'], bolt['given']['by']), ('start', 'Увядший жезл (Withered Wand)'))
        # любой скипетр — умения не знаем: само оно не появляется
        self.assertIsNone(self.skill_goal(self.plan('Скипетры (Sceptre)', skill=False), 'Skeletal Warrior'))

    def test_a_skill_that_only_two_swords_give(self):
        """«Парирование (Parry)» меч даёт только вместе с другим мечом, баклер — с чем угодно (таблица игры CharacterMeleeSkills), а карточка
        poe2db пишет его у каждого меча. До 1.0.1.7 уникальный меч («Greentusk», «Redbeak», «Elysium»…) ставил в план цель-умение, и плитка
        «Парирование — нет» не закрывалась никогда."""
        uniques, parry = self.cat['uniques'], {'skill': 'Parry', 'level': None}
        gives = {u['class'] for u in uniques.values() if parry in (u.get('grants') or ())}
        self.assertEqual(gives, {'Shield'})
        title = lambda name: gamedata.unique_title(self.cat, name)         # noqa: E731
        for name in ('Greentusk', 'Elysium'):
            self.assertIsNone(self.skill_goal(self.plan(weapon=title(name), skill=False), 'Parry'), name)
        # собственное умение того же меча — на месте, и у баклера «Парирование» прежнее
        self.assertTrue(self.skill_goal(self.plan(weapon=title('Elysium'), skill=False), 'Siege of Sands')['fromItem'])
        shield = next(n for n, u in sorted(uniques.items()) if parry in (u.get('grants') or ()))
        plan = self.plan(weapon=title('Greentusk'), offhand=title(shield), wear=[{'classes': ['Buckler', 'Targe']}], skill=False)
        self.assertEqual(self.skill_goal(plan, 'Parry')['given'], {'kind': 'item', 'by': title(shield), 'auto': True})

    def test_steps_of_an_item_skill_come_from_the_item(self):
        """«надеть и снять отображать для справки … не позволять менять»: что записал автор, не берётся — шаги от предмета.
        Скипетр сменяет «Скипетр стоика» — на этом шаге умения больше нет, а «Дисциплина» стоика приходит сама."""
        wear = [{'classes': ['Sceptre']}, {'from': 'grim', 'classes': ['Sceptre']}]
        stoic = {'id': 'off2', 'slot': 'offhand', 'title': 'Скипетр стоика (Stoic Sceptre)', 'use': 'grim', 'need': 'grim'}
        plan = self.plan(extra=[stoic], wear=wear)
        sw = self.skill_goal(plan, 'Skeletal Warrior')
        self.assertEqual((sw['id'], sw['need'], sw['until'], sw['given']['kind']), ('sk', 'trial', 'grim', 'item'))
        self.assertNotIn('auto', sw['given'])
        disc = self.skill_goal(plan, 'Discipline')
        self.assertEqual((disc['need'], disc.get('until'), disc['given']['by']), ('grim', None, 'Скипетр стоика (Stoic Sceptre)'))
        # автор записал другие шаги — они не в счёт: шаги от скипетра
        own = {'id': 'sk', 'kind': 'skill', 'title': SW, 'need': 'after', 'until': 'start'}
        plan = self.plan(extra=[stoic, own], wear=wear, skill=False)
        sw = next(g for g in plan['goals'] if g['id'] == 'sk')
        self.assertEqual((sw['need'], sw['until']), ('trial', 'grim'))

    def test_item_skill_is_never_taken_off_by_hand(self):
        """Шаг «Снять» умения предмета — справка: «снять» на шаге его нет (снимает смена предмета), а пока предмет ещё
        надет, умение у героя и после этого шага."""
        wear = [{'classes': ['Sceptre']}, {'from': 'grim', 'classes': ['Sceptre']}]
        stoic = {'id': 'off2', 'slot': 'offhand', 'title': 'Скипетр стоика (Stoic Sceptre)', 'use': 'grim', 'need': 'grim'}
        plan = self.plan(extra=[stoic], wear=wear)
        v = self.view(plan, zones=4, worn={'offhand/': {'item': self.item(RATTLING), 'at': 200}})
        self.assertEqual([[d['id'] for d in c['drop']] for c in v['cards']], [[], [], [], []])
        g = self.goal(v, 'sk')
        self.assertEqual((g['urgency'], g['itemLevel']), ('done', 9))

    def socks(self, v, gid='sk'):
        row = next(r for r in v['holders'] if r['id'] == 'skill:' + gid)
        return [('o' if c['open'] else 'x') + str(c['n']) + {'close': '<', 'open': '+'}.get(c['click'], '')
                + ((':%s' % c['skill']) if c.get('skill') else '') for c in row['socks']['cols']]

    def test_item_worn_before_its_step_gives_its_skill_at_once(self):
        """Скипетр надет раньше плана — его умение в ходу сразу, с гнёздами; снят — снова ждёт своего шага."""
        plan = self.plan()
        sup = lambda row: next(p for p in row['parts'] if p['key'] == 'sup')['have']     # noqa: E731
        v = self.view(plan, zones=1, worn={'offhand/': {'item': self.item(RATTLING), 'at': 200}}, marks=[('sup', 2, 250)])
        self.assertEqual((v['step']['id'], v['stash']), ('start', []))
        self.assertEqual(self.socks(v), ['o1', 'o2', 'x3+', 'x4+', 'x5+'])
        row = next(r for r in v['holders'] if r['id'] == 'skill:sk')
        self.assertEqual((row['base']['have']['itemLevel'], sup(row)['id']), (9, 'sup'))
        # отметка рукой умения предмету не замена
        v = self.view(plan, zones=1, marks=[('sk', 2, 150)])
        self.assertEqual([r['id'] for st in v['stash'] for r in st['rows']], ['skill:sk'])
        self.assertFalse([r for r in v['holders'] if r['id'] == 'skill:sk'])

    def test_item_skill_sockets_follow_its_level_and_the_item(self):
        """«логика следовала игре»: гнёзда умения предмета сразу — по уровню умения (таблица игры GrantedSkillSocketNumbers:
        10 — три, 15 — четыре, 20 — пять); сфера добавляет их предмету — в счёт, пока надет тот же предмет."""
        plan = self.plan()
        rat = self.item(RATTLING)            # умение 9 уровня: два гнезда
        v = self.view(plan, worn={'offhand/': {'item': rat, 'at': 200}})
        self.assertEqual(self.socks(v), ['o1', 'o2', 'x3+', 'x4+', 'x5+'])
        high = dict(rat, grants=[dict(rat['grants'][0], level=16)])      # 16 уровня: четыре гнезда сразу, их не убрать
        v = self.view(plan, worn={'offhand/': {'item': high, 'at': 200}})
        self.assertEqual(self.socks(v), ['o1', 'o2', 'o3:10', 'o4:15', 'x5+'])
        # уровня на предмете не написано — по уровню предмета (правило каталога itemSkillLevel)
        bare = dict(rat, grants=[dict(rat['grants'][0], level=None)], ilvl=40)
        row = next(r for r in self.view(plan, worn={'offhand/': {'item': bare, 'at': 200}})['holders'] if r['id'] == 'skill:sk')
        self.assertEqual((row['socks']['level'], row['socks']['n']), (10, 3))

        def with_orb(at_item, said):
            run = core.Run('r', 100)
            run.events = [{'type': 'zone', 'ts': 100 + 100 * i, 'code': s['zone'], 'level': i + 1, 'name': s['zone'], 'seed': 1}
                          for i, s in enumerate(STEPS[:2])]
            run.worn = {'offhand/': {'item': rat, 'at': at_item}}
            run.gem_sockets, run.gem_sockets_at = {'sk': 4}, {'sk': said}
            return core.derive(plan, run, 1000)
        # сферу применили к этому скипетру — 4 гнезда; надели другой скипетр позже — снова его два
        self.assertEqual(self.socks(with_orb(200, 250)), ['o1', 'o2', 'o3<', 'o4<', 'x5+'])
        self.assertEqual(self.socks(with_orb(300, 250)), ['o1', 'o2', 'x3+', 'x4+', 'x5+'])


if __name__ == '__main__':
    unittest.main()
