# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Предмет выключает умения: «Не может использовать атаки снарядами» («Хватка тирании (Tyranny's Grip)», «Церемониальная алебарда
(Ceremonial Halberd)»), «…умения щитов» (The Wailing Wall), «…боевые кличи» (The Empty Roar). До 1.0.1.42 программа сама ставила цель «Бросок копья»
при копье, которое его запрещает, и звала искать другие копья; окно F2 о выключенном умении молчало. Правило одно на все места — bans таблицы
рук (hands.json): какие умения выключены, говорят типы умений игры, имён предметов и умений программа не знает.
Запуск: python -X utf8 -m unittest planner.test_skillbans"""
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import buildcheck  # noqa: E402
import craftdesk  # noqa: E402
import granted  # noqa: E402
import hands  # noqa: E402
import heroinput  # noqa: E402
import i18n  # noqa: E402
import limits  # noqa: E402
import places  # noqa: E402
import test_closedplaces as closed  # noqa: E402

CAT, HAVE, copy = closed.CAT, closed.HAVE, closed.copy
SAID = {'local_cannot_be_thrown': 'no-projectile-attacks', 'your_shield_skills_are_disabled': 'no-shield-skills', 'cannot_use_warcries': 'no-warcries'}
LINE, SHIELDS, CRIES = 'Не может использовать атаки снарядами', 'Не может использовать умения щитов', 'Не может использовать боевые кличи'
GRIP, SPEAR, HALBERD = "Хватка тирании (Tyranny's Grip)", 'Взрывное копьё (Explosive Spear)', 'Церемониальная алебарда (Ceremonial Halberd)'
LIFE = closed.LIFE         # этап учебного билда меряет вещи здоровьем
OLD = copy('Копья', 'Жало бури', 'Ironhead Spear', LIFE % 20)
GRIPPED = copy('Копья', 'Хватка тирании', 'Ironhead Spear', LIFE % 90, LINE, rare=False)
BANNED = copy('Копья', 'Жало горя', 'Ironhead Spear', LIFE % 90, LINE)           # такого в игре нет: строка на обычном предмете
SKILL = [{'id': 'boom', 'kind': 'skill', 'title': SPEAR, 'need': 's1'},
         {'id': 'boom-s1', 'kind': 'support', 'title': 'Живучесть I (Vitality I)', 'for': 'boom', 'part': 's1', 'need': 's1'}]


def ids(cat, item, field='bans'):
    return [e['id'] for e in hands.own(cat, item, field)]


def plan(*goals, steps=6):
    return {'steps': [{'id': 's%d' % n, 'name': 'Шаг %d' % n, 'zone': 'G1_1'} for n in range(1, steps + 1)], 'goals': list(goals)}


@unittest.skipUnless(HAVE, 'каталог данных игры не собран')
class RuleTest(unittest.TestCase):
    def test_the_line_in_every_language(self):
        for stat, eid in SAID.items():
            for lang, pack in CAT['lang'].items():
                line = pack['stats'][stat][0]
                self.assertEqual(ids(CAT, {'lang': lang, 'mods': [{'shapes': [line]}]}), [eid], (lang, line))
                e = next(e for e in hands.saying(CAT, 'bans') if e['id'] == eid)
                self.assertEqual(i18n.to(hands.ban_line(e), lang), line)
        self.assertEqual(hands.bans_on(CAT, [None, 'Spear', {'lang': 'ru', 'mods': [{'shapes': ['+# к духу']}]}]), [])
        self.assertEqual(hands.bans_on({}, [{'lang': 'ru', 'mods': [{'shapes': [LINE]}]}]), [])

    def test_kinds_of_skills_are_the_games_own(self):
        by = {e['id']: e['bans']['skills'] for e in hands.saying(CAT, 'bans')}
        shots, shields, cries = by['no-projectile-attacks'], by['no-shield-skills'], by['no-warcries']
        self.assertTrue({'Spear Throw', 'Explosive Spear', 'Lightning Spear', 'Storm Lance', 'Glacial Lance', 'Spear of Solaris', 'Twister', 'Whirlwind Lance'} <= set(shots))
        self.assertIn('Armour Piercing Rounds', shots)        # патроны: судит выстрел, а не зарядка
        self.assertNotIn('Ancestral Cry', shots)              # снаряд у клича есть, но он — клич
        self.assertIn('Ancestral Cry', cries)
        self.assertTrue({'Raise Shield', 'Parry', 'Shield Charge'} <= set(shields))
        # срабатывают сами — о них программа не судит; приспешники и метательные чары — не атаки героя
        self.assertFalse({'Bloodstalker', 'Conduit of the Stormy Seas', 'Skeletal Sniper', 'Spark'} & {*shots, *shields, *cries})

    def test_a_local_ban_is_about_attacks_with_this_item(self):
        e = next(e for e in hands.saying(CAT, 'bans') if e['bans'].get('local'))
        off = lambda en, cls: bool(hands.banned(en, [(cls, e)]))       # noqa: E731
        self.assertEqual([off(en, 'Spear') for en in ('Explosive Spear', 'Shield Throw', 'Ice Shot', 'Skeletal Sniper', 'Rapid Assault')], [True, False, False, False, False])
        self.assertFalse(off('Explosive Spear', 'Two Hand Axe'))
        wide = next(e for e in hands.saying(CAT, 'bans') if e['id'] == 'no-shield-skills')
        self.assertTrue(hands.banned('Shield Charge', [('TowerShield', wide)]) and hands.banned('Shield Charge', [('Ring', wide)]))

    def test_items_of_a_plan(self):
        of = lambda title, slot='weapon', **more: [(cls, e['id']) for cls, e in places.bans_of(CAT, dict({'id': 'w', 'slot': slot, 'title': title}, **more))]     # noqa: E731
        self.assertEqual(of(GRIP), [('Spear', 'no-projectile-attacks')])
        self.assertEqual(of(HALBERD), [('Two Hand Axe', 'no-projectile-attacks')])
        self.assertEqual(of('The Wailing Wall', 'offhand'), [('TowerShield', 'no-shield-skills')])
        self.assertEqual(of('The Empty Roar'), [('Two Hand Mace', 'no-warcries')])
        self.assertEqual([of('Копья (Spear)'), of('Любое', any=True), of(GRIP, part='x')], [[], [], []])


@unittest.skipUnless(HAVE, 'каталог данных игры не собран')
class PlanTest(unittest.TestCase):
    THROW = 'Spear Throw'

    def windows(self, *goals, **more):
        return {en: (w['need'], w['until']) for en, w in granted.item_windows(CAT, plan(*goals), **more).items()}

    def test_the_item_does_not_give_what_it_bans(self):
        grip = {'id': 'grip', 'slot': 'weapon', 'title': GRIP}
        self.assertEqual(self.windows(grip), {})
        self.assertEqual(self.windows(grip, free=True), {self.THROW: (0, None)})
        self.assertFalse([g for g in granted.add(CAT, plan(grip))['goals'] if g.get('kind') == 'skill'])

    def test_a_ban_that_comes_later_takes_the_skill_off(self):
        spear, grip = {'id': 'old', 'slot': 'weapon', 'title': "Atziri's Contempt"}, {'id': 'grip', 'slot': 'weapon', 'title': GRIP, 'need': 's4'}
        self.assertEqual(self.windows(spear, grip)[self.THROW], (0, 3))
        goal = next(g for g in granted.add(CAT, plan(spear, grip))['goals'] if self.THROW in g['title'])
        self.assertEqual((goal['title'], goal.get('need'), goal.get('until')), ('Бросок копья (Spear Throw)', 's1', 's4'))

    def test_another_item_bans(self):
        shield, hat = {'id': 'shield', 'slot': 'offhand', 'title': 'Aegis Aurora'}, {'id': 'hat', 'slot': 'helmet', 'title': 'Шлем', 'need': 's3'}
        self.assertEqual(self.windows(shield, hat), {'Raise Shield': (0, None)})
        wide = next(e for e in hands.saying(CAT, 'bans') if e['id'] == 'no-shield-skills')
        with mock.patch.object(places, 'bans_of', lambda cat, g: [('Helmet', wide)] if g['id'] == 'hat' else []):
            self.assertEqual(self.windows(shield, hat), {'Raise Shield': (0, 2)})

    def test_the_check_of_the_plan(self):
        boom = {'id': 'boom', 'kind': 'skill', 'title': SPEAR, 'need': 's2'}
        grip = {'id': 'grip', 'slot': 'weapon', 'title': GRIP, 'need': 's4'}
        rows = buildcheck.ban_findings(CAT, plan(boom, grip))
        self.assertEqual([(r['goal'], r['level'], r['tab'], r['what'], r['where'], r['text'], r['detail']) for r in rows],
                         [('boom', 'bad', 'gems', SPEAR, 'шаги «Шаг 4» — «Шаг 6»', 'Умение не работает: его выключает «%s»' % GRIP, LINE)])
        self.assertEqual(i18n.to(rows[0]['detail'], 'de'), 'Kann keine Projektilangriffe benutzen')
        # сняли на том самом шаге, другое оружие, приспешник — не о чем говорить
        self.assertEqual(buildcheck.ban_findings(CAT, plan(dict(boom, until='s4'), grip)), [])
        self.assertEqual(buildcheck.ban_findings(CAT, plan(dict(boom, title='Скелет-снайпер (Skeletal Sniper)'), grip)), [])
        self.assertEqual(buildcheck.ban_findings(CAT, plan(boom, {'id': 'old', 'slot': 'weapon', 'title': 'Копья (Spear)'})), [])

    def test_a_banned_skill_asks_for_nothing(self):
        boom = {'id': 'boom', 'kind': 'skill', 'title': SPEAR, 'need': 's2', 'gemFrom': 9}
        free, shut = (limits.Prep(CAT, plan(boom, *more)) for more in ((), ({'id': 'grip', 'slot': 'weapon', 'title': GRIP, 'need': 's4'},)))
        asks = lambda p, pos, **more: [x['goal'] for x in p.require(pos, (), **more)['dex']['parts'] if x.get('goal')]        # noqa: E731
        self.assertEqual([asks(free, n) for n in (0, 1, 4)], [[], ['boom'], ['boom']])
        self.assertEqual([asks(shut, n) for n in (0, 1, 4)], [[], ['boom'], []])
        # у самого героя решает надетое, а не план: запрета на нём нет — умение в ходу, есть — нет
        self.assertEqual([asks(shut, 4, off=()), asks(free, 4, off=('boom',))], [['boom'], []])


@unittest.skipUnless(HAVE, 'каталог данных игры не собран')
class GameTest(closed.Window):
    """Настоящая программа: камень в ходу, надели копьё с запретом, сняли."""

    def hero(self, *goals, worn=OLD):
        app = self.app(goals=[*SKILL, *goals])
        self.put(app, worn, 'weapon')
        with app.cond:
            app.mark('boom', 2)
            app.mark('boom-s1', 2)
        return app

    def seen(self, app, gid='skill:boom'):
        with app.cond:
            v = app.view(bosses=False)
        row = next((r for r in v['holders'] if r['id'] == gid), None)
        return v, row

    def test_worn_and_taken_off(self):
        app = self.hero()
        v, row = self.seen(app)
        self.assertEqual((row['base']['have']['id'], v['barred']), ('boom', {}))
        skills = lambda v: heroinput._skill_rows(v)       # noqa: E731
        before = [(h['title'], s, n) for h, s, n in skills(v)]
        self.put(app, GRIPPED, 'weapon')
        v, row = self.seen(app)
        why = 'пока: «Хватка тирании» · ' + LINE
        self.assertEqual(v['barred'], {'boom': why})
        self.assertEqual((row['base']['have'], row['state'], row['base']['later']['since']), (None, 'early', why))
        self.assertEqual([p['have'] for p in row['parts']], [None] * len(row['parts']))
        self.assertNotIn('Spear Throw', [x['skill'] for x in v['itemSkills']])
        # счёт урона камень видит: с другим оружием умение снова бьёт
        self.assertEqual([(h['title'], s, n) for h, s, n in skills(v)], before)
        self.put(app, OLD.replace('Жало бури', 'Жало моря'), 'weapon')
        v, row = self.seen(app)
        self.assertEqual((row['base']['have']['id'], v['barred']), ('boom', {}))
        self.assertTrue(any((p.get('have') or {}).get('id') == 'boom-s1' for p in row['parts']))

    def test_a_shield_that_bans_what_it_gives(self):
        """The Wailing Wall даёт «Поднять щит» и сам его запрещает: такого умения у героя нет."""
        for line, gives in ((SHIELDS, []), (LIFE % 9, ['Raise Shield'])):
            app = self.app(goals=[{'id': 'charge', 'kind': 'skill', 'title': 'Удар щитом (Shield Charge)', 'need': 's1'}])
            self.put(app, copy('Щиты', 'Стена плача', 'Effigial Tower Shield', line, rare=False), 'offhand')
            v = self.seen(app)[0]
            self.assertEqual([str(x['skill']) for x in v['itemSkills']], gives)
            self.assertEqual(v['barred'], {} if gives else {'charge': 'пока: «Стена плача» · ' + SHIELDS})

    def test_a_ban_for_the_whole_hero(self):
        """«Не может использовать боевые кличи» — о любом кличе, чем бы герой ни бил."""
        app = self.app(goals=[{'id': 'cry', 'kind': 'skill', 'title': 'Клич (Infernal Cry)', 'need': 's1'}, *SKILL])
        self.put(app, copy('Копья', 'Немое жало', 'Ironhead Spear', CRIES, rare=False), 'weapon')
        self.assertEqual(self.seen(app)[0]['barred'], {'cry': 'пока: «Немое жало» · ' + CRIES})

    def test_the_word_of_the_window(self):
        app = self.hero()
        answer, rows = self.ask(app, GRIPPED)
        self.assertEqual(answer['kind'], 'sell')
        self.assertIn('перестанет работать «%s»' % SPEAR, answer['why'])
        answer, rows = self.ask(app, BANNED)        # обычный предмет с той же строкой: и крафт его не спасёт
        self.assertEqual(answer['kind'], 'sell')
        self.assertIn('перестанет работать', answer['why'])
        answer, rows = self.ask(app, GRIPPED.replace(LINE + '\n', ''))
        self.assertNotIn('перестанет работать', str(answer['why']))

    def test_a_base_for_the_craft(self):
        """Под крафт базу, что выключит умение, не берут — ни белую, ни находку."""
        app = self.hero()
        items = []
        for text in (BANNED, BANNED.replace('Жало горя', 'Жало ночи').replace(LINE, LIFE % 5)):
            self.assertTrue(app.take_copy(text))
            items.append(app.copied)
        with app.cond:
            app.view('ru', bosses=False)
            desk = craftdesk.Desk(*app._desk_args['ru'], lang='ru', **app._desk_kw.get('ru', {}))
        self.assertEqual([desk.silences('weapon', 'weapon/', x) for x in items], [True, False])
        self.assertEqual([bool(desk.costs('weapon', 'weapon/', x)) for x in items], [True, False])

    def test_the_plan_itself_calls_the_item(self):
        app = self.hero({'id': 'grip', 'slot': 'weapon', 'title': GRIP, 'need': 's1'})
        answer, rows = self.ask(app, GRIPPED)
        self.assertEqual(answer['kind'], 'wear')
        wear = rows['weapon']['wear']
        self.assertEqual((wear['state'], wear['lacking']), ('check', None))
        self.assertIn('перестанет работать «%s» · %s' % (SPEAR, LINE), wear['lines'])

    def test_a_skill_that_is_not_in_use_does_not_matter(self):
        app = self.app(goals=SKILL)
        self.put(app, OLD, 'weapon')
        answer, rows = self.ask(app, GRIPPED)
        self.assertEqual((rows['weapon']['wear'] or {}).get('lacking'), None)
        self.assertEqual(answer['kind'], 'wear')


if __name__ == '__main__':
    unittest.main()
