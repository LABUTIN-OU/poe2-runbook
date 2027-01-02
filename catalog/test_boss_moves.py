# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Раздел «Боссы»: движение босса и его удар.

«Пустое действие» — движение босса: само оно не ранит, хотя множитель атаки 100% в таблице игры стоит у каждого. До 26.12.2026 его число
спорило с числом настоящего удара и часто побеждало: «Ограда из стеклянных мечей» Яманры обещала удар на 150, а на записи боя герой теряет
от неё 9–16 каждую десятую долю секунды. Проверяется: движение не даёт числа удару, у которого есть настоящий кусок с числом; чем бьёт
движение и чей удар не найден, говорит ручной слой (moves); изменились ровно названные карточки, и сайт с программой показывают одно.
Правила — work/site/tools/bosses/RULES.md, «Движение и его удар».

Запуск: python -X utf8 -m unittest catalog.test_boss_moves"""
import copy
import html
import importlib.util
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_boss_helpers as base  # noqa: E402  (игра для проверки: Game, attack, launch, attacks)
import test_boss_partners as mates  # noqa: E402  (ручной слой с напарником: partners)
import test_boss_pieces as pieces  # noqa: E402  (pages.py и check.py раздела)
import test_boss_strength as power  # noqa: E402  (таблицы игры: RealTables)

ROOT, SRC, VERSION, calc, there = base.ROOT, base.SRC, base.VERSION, base.calc, base.there
attack, launch, attacks, BOSS = base.attack, base.launch, base.attacks, base.BOSS
TO_FIRE = power.TO_FIRE


def move(sid, percent=100, cd=0):
    """Движение босса: пустое действие, у которого в таблице стоит множитель атаки."""
    return dict(attack(sid, 'melee_range', cd=cd, percent=percent), skill='empty_action_attack', types=('Attack',))


def highs(e):
    """{тип урона: верх разброса} одного уровня удара."""
    return {t: round(v[1]) for t, v in e['types'].items()}


def record(*moves, hits=None, ids=(BOSS,)):
    """Ручной слой с одной записью о движении."""
    x = {'ids': list(ids), 'move': list(moves), 'why': '…', 'seen': '…'}
    return {'moves': [dict(x, hits=list(hits)) if hits else x]}


@there
class RuleTest(unittest.TestCase):
    """Правило на игре для проверки: удар «Slam» собран из движения и настоящего куска."""

    def test_the_movement_gives_no_number(self):
        """Движение втрое сильнее настоящего удара — число всё равно его, на каждом уровне, и рядом ничего не записано. Сам кусок
        остаётся в ударе: с ним перезарядка приёма."""
        alone, _count = attacks([attack('GAGolemSlam')], {}, {})
        got, count = attacks([move('EAAGolemSlam', 300, cd=9), attack('GAGolemSlam')], {}, {})
        self.assertEqual(got['slam']['levels'], alone['slam']['levels'])
        self.assertEqual((got['slam']['pieces'], got['slam']['cd']), (['EAAGolemSlam', 'GAGolemSlam'], 9))
        self.assertEqual((count['idle'], count['unfound'], count['moved']), ([('slam', ['EAAGolemSlam'])], [], []))

    def test_no_second_line_of_the_movement(self):
        """Настоящий удар больше, но огнём: движение встало бы рядом с числом вторым куском («ещё»). Его там нет."""
        fire = attack('GAGolemSlam', 'is_area_damage', percent=500)
        fire['sets'][0]['constant'] = {TO_FIRE: 100}
        got, _count = attacks([move('EAAGolemSlam', 300), fire], {}, {})
        self.assertEqual({lv: (highs(e), e.get('more')) for lv, e in got['slam']['levels'].items()},
                         {'10': ({'fire': 12000}, None), '20': ({'fire': 24000}, None)})
        with mock.patch.object(calc, 'is_move', lambda _x: False), \
                mock.patch.object(calc, 'is_launch', lambda x: x['skill'] in ('empty_action_attack', 'geometry_trigger', 'move_daemon')):
            was, _count = attacks([move('EAAGolemSlam', 300), fire], {}, {})
        self.assertEqual([{t: round(v[1]) for t, v in m['types'].items()} for m in was['slam']['levels']['10']['more']], [{'physical': 7200}])

    def test_a_movement_without_a_hit_keeps_its_number(self):
        """Настоящего куска с числом нет — ни одного или только без урона: число прежнее, от движения. Снять его правило не может:
        нужны два доказательства (RULES.md, «Приёмы без урона»)."""
        for rest in ((), (launch('GSGolemSlam', 'geometry_spell'),)):
            got, count = attacks([move('EAAGolemSlam', 300), *rest], {}, {})
            self.assertEqual(highs(got['slam']['levels']['10']), {'physical': 7200})
            self.assertEqual((count['idle'], count['unplaced']), ([], []))

    def test_a_hit_that_is_not_on_every_level(self):
        """У настоящего куска число есть не на каждом уровне боя — число у движения на всех: карточка не меняет хозяина от уровня к
        уровню."""
        kit, piece = [move('EAAGolemSlam', 300), attack('GAGolemSlam')], calc.Monster.piece
        with mock.patch.object(calc.Monster, 'piece', lambda m, x, lv, *a: None if (x['id'], lv) == ('GAGolemSlam', 10) else piece(m, x, lv, *a)):
            got, count = attacks(kit, {}, {})
        self.assertEqual({lv: highs(e) for lv, e in got['slam']['levels'].items()}, {'10': {'physical': 7200}, '20': {'physical': 14400}})
        self.assertEqual(count['idle'], [])

    def test_what_saves_is_about_every_piece(self):
        """О движении файлы не говорят, спасёт ли от него уклонение, — карточка и дальше этого не обещает, хотя у самого удара ответ
        есть."""
        swing = dict(attack('GAGolemSlam', 'melee_range'), skill='melee')
        alone, _count = attacks([swing], {}, {})
        got, _count = attacks([move('EAAGolemSlam', 300), swing], {}, {})
        self.assertEqual((alone['slam']['avoid'], got['slam']['avoid']), ('strike', 'unknown'))
        self.assertEqual(got['slam']['levels'], alone['slam']['levels'])

    def test_a_sum_counts_its_own_list(self):
        """Удар с sum ручного слоя складывает ровно те куски, что в нём записаны: вписали туда и движение — считается и оно."""
        def high(*skills, **more):
            hit = dict({'key': 'slam', 'name': 'Slam', 'pieces': [x['id'] for x in skills]}, **more)
            got, count = attacks([attack('GAGolemSlam')], {}, {mates.MATE: list(skills)}, mates.partners(hit))
            return highs(got['mate-slam']['levels']['10'])['physical'], [key for key, _ids in count['idle']]
        swing, hit = move('EAAMateSlam', 300), attack('GAMateSlam')
        alone, _idle = high(hit)
        self.assertEqual((high(swing, hit, sum=True), high(swing, hit)), ((alone * 4, []), (alone, ['mate-slam'])))


@there
class RecordTest(unittest.TestCase):
    """Ручной слой (moves): удар движения из чужой карточки и движение, чей удар не найден."""

    KIT = [move('EAAGolemRoll', 300), attack('GAGolemRoll', percent=20), attack('GAGolemSlamFlip', percent=200), attack('GAGolemSlam')]

    def test_a_hit_from_another_attack(self):
        """Перекат: стая бьёт на 480, а босс телом — на 4 800, и этот удар слова id увели в «Slam». С записью он в карточке переката,
        а у «Slam» остаётся своё."""
        plain, _count = attacks(self.KIT, {}, {})
        self.assertEqual({k: highs(a['levels']['10']) for k, a in plain.items()}, {'roll': {'physical': 480}, 'slam': {'physical': 4800}})
        got, count = attacks(self.KIT, {}, {}, record('EAAGolemRoll', hits=['GAGolemSlamFlip']))
        self.assertEqual({k: (highs(a['levels']['10']), a['pieces']) for k, a in got.items()},
                         {'roll': ({'physical': 4800}, ['EAAGolemRoll', 'GAGolemRoll', 'GAGolemSlamFlip']),
                          'slam': ({'physical': 2400}, ['GAGolemSlam'])})
        self.assertEqual((count['moved'], count['idle'], count['lost'], count['unplaced']),
                         ([('EAAGolemRoll', 'GAGolemSlamFlip')], [('roll', ['EAAGolemRoll'])], [], []))
        self.assertEqual(count['placed'], 4)

    def test_the_other_card_is_gone_with_its_only_hit(self):
        """Кроме этого удара, в чужой карточке ничего не было — её больше нет: один удар не стоит на странице дважды."""
        got, count = attacks(self.KIT[:3], {}, {}, record('EAAGolemRoll', hits=['GAGolemSlamFlip']))
        self.assertEqual((list(got), count['unplaced']), (['roll'], []))

    def test_the_hit_is_not_found(self):
        """Запись без удара: число остаётся за движением, хотя кусок поменьше в карточке есть, и расчёт такие удары называет."""
        got, count = attacks(self.KIT, {}, {}, record('EAAGolemRoll'))
        self.assertEqual(highs(got['roll']['levels']['10']), {'physical': 7200})
        self.assertEqual((count['unfound'], count['idle'], count['moved']), ([('roll', ['EAAGolemRoll'])], [], []))

    def test_whose_movement(self):
        """Запись — про названных монстров. Чужая ничего не меняет; у пары боссов с одними умениями — только у своего."""
        plain, _count = attacks(self.KIT, {}, {})
        for of in (record('EAAGolemRoll', hits=['GAGolemSlamFlip'], ids=['Other']), record('EAAGolemRoll', ids=['Other'])):
            got, count = attacks(self.KIT, {}, {}, of)
            self.assertEqual((got, count['moved'], count['unfound'], count['lost']), (plain, [], [], []))
        twin = BOSS + 'Twin'
        T = base.Game({BOSS: (200, 20, self.KIT), twin: (200, 20, self.KIT)}, {})

        def pair(manual):
            got, _hand, _held, count = calc.attacks_of(T, {'ids': [BOSS, twin], 'levels': {'list': [10]}}, manual)
            return {(a['who'], a['name']): highs(a['levels']['10'])['physical'] for a in got}, count
        for mine, who in ((BOSS, 0), (twin, 1)):
            got, count = pair(record('EAAGolemRoll', hits=['GAGolemSlamFlip'], ids=[mine]))
            self.assertEqual(got, {(who, 'Roll'): 4800, (who, 'Slam'): 2400, (1 - who, 'Roll'): 480, (1 - who, 'Slam'): 4800})
            self.assertEqual(count['moved'], [('EAAGolemRoll', 'GAGolemSlamFlip')])
            got, count = pair(record('EAAGolemRoll', ids=[mine]))                   # удар не найден — тоже только у своего
            self.assertEqual(got, {(who, 'Roll'): 7200, (who, 'Slam'): 4800, (1 - who, 'Roll'): 480, (1 - who, 'Slam'): 4800})
            self.assertEqual((len(count['unfound']), len(count['idle'])), (1, 1))

    def test_the_game_has_changed(self):
        """Умения из записи у босса больше нет — оно названо, а прочее собрано как есть."""
        plain, _count = attacks(self.KIT, {}, {})
        got, count = attacks(self.KIT, {}, {}, record('EAAGolemRoll', hits=['GAGolemFlipNew']))
        self.assertEqual((got, count['lost'], count['moved']), (plain, [(BOSS, ['GAGolemFlipNew'])], []))
        _got, count = attacks(self.KIT, {}, {}, record('EAAGolemRollNew'))
        self.assertEqual((count['lost'], count['unfound']), ([(BOSS, ['EAAGolemRollNew'])], []))


@there
class CheckTest(unittest.TestCase):
    """check.py: движение ручного слоя стоит у каждого своего босса, и удар, который ему отдан, — с ним в одной карточке."""

    def said(self, manual, **bosses):
        out, sec = [], SimpleNamespace(bosses=bosses)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'work' / 'site' / 'src' / 'bosses'
            folder.mkdir(parents=True)
            (folder / 'manual.json').write_text(json.dumps(manual), encoding='utf-8')
            pieces.check.check_moves(Path(tmp), sec, lambda kind, text: out.append((kind, text)))
        self.assertEqual({kind for kind, _text in out} - {'6 pieces'}, set())
        return ' / '.join(text for _kind, text in out)

    def test_a_dead_record_is_an_error(self):
        def page(*cards):
            return {'ids': [BOSS], 'attacks': [{'pieces': list(c)} for c in cards], 'others': []}
        tied, blind = record('Roll', hits=['Flip']), record('Roll')
        self.assertEqual(self.said(tied, golem=page(('Roll', 'Pack', 'Flip'), ('Slam',)), imp={'ids': ['Other'], 'attacks': [], 'others': []}), '')
        self.assertEqual(self.said(blind, golem=page(('Roll',))), '')
        for cards in ((), (('Roll',), ('Slam', 'Flip')), (('Flip',),)):
            self.assertRegex(self.said(tied, golem=page(*cards)), r'^golem: the movement Roll with its hit Flip \(manual\.json, moves\)')
        self.assertRegex(self.said(blind, golem=page(('Slam',))), r'^golem: the movement Roll \(manual\.json, moves\)')
        self.assertRegex(self.said(blind, golem=page(('Roll',)), map=page()), '^map: the movement Roll')         # он же на картах
        self.assertRegex(self.said(blind), '^%s: the movement Roll' % BOSS)                                      # босса зовут иначе

    def test_check_py_asks_about_the_records(self):
        """check.py и правда зовёт эту проверку, до чтения страниц."""
        check, stop = pieces.check, RuntimeError('дальше — страницы')
        with mock.patch.object(check.P, 'Section', return_value=SimpleNamespace(bosses={})), mock.patch.object(check, 'check_scene'), \
                mock.patch.object(check, 'check_launched'), mock.patch.object(check, 'check_moves') as asked, \
                mock.patch.object(check, 'check_whole', side_effect=stop):
            self.assertRaises(RuntimeError, check.main, [str(ROOT), str(ROOT)])
        self.assertEqual(asked.call_count, 1)


# Все карточки, которые изменило правило, на 1.0.1.2.2: страница | удар | верх каждого типа на верхнем уровне, было → стало; «ещё» — кусок
# рядом с числом
CHANGED = '''
arbiter-of-divinity | ao-d-p-wing-flap-combo | physical 1141 + lightning 1956 ещё physical 1358 → physical 1141 + lightning 1956
blackjaw | fire-breath | physical 270 ещё fire 157 → fire 157
gozen | sword-rain | physical 1154 → physical 404 ×6
gressor-kul | wind-blast | physical 1001 → physical 501
jamanra-the-abomination | glass-sword-fence | physical 150 ещё lightning 18 → lightning 18 луч
jamanra-the-abomination-map | glass-sword-fence | physical 801 ещё lightning 285 → lightning 285 луч
lumerius | dash | physical 867 → physical 824
lumerius | holy-bolt-cascade | physical 867 → physical 1545
lumerius | holy-bolt-ground-slam | physical 1545 → снята
lythara-the-wayward-spear | dash | physical 314 → physical 220
morvak | multi-slam | physical 776 + fire 9312 ещё physical 2003 → physical 776 + fire 9312
morwyn | dash | physical 1001 → physical 701
oloton | fire-breath | fire 2189 ещё physical 1126 → fire 2189
pale-angel | axe-toss | physical 461 + lightning 2768 ещё physical 1154 → physical 461 + lightning 2768
phanos | lacerate | fire 836 ещё physical 477 → fire 836
rabid-king | rolling-slam | physical 1254 → physical 1254
rabid-king | slam | physical 1630 → physical 1630
rattlecage | rattle-cage-pulse | fire 204 ещё physical 124 → fire 204
rattlecage-the-earthbreaker | rattle-cage-pulse | fire 5473 ещё physical 1001 → fire 5473
remius | lacerate | fire 6008 ещё physical 1001 → fire 6008
royal-colossus | marker-slam | physical 180 + lightning 316 ещё physical 300 → physical 180 + lightning 316
royal-colossus-map | marker-slam | physical 721 + lightning 4326 ещё physical 1202 → physical 721 + lightning 4326
royal-sentinel | foot-slam | physical 826 + lightning 7710 ещё physical 1102 → physical 826 + lightning 7710
rust-king | sword-rain | physical 62 → physical 22 ×6
ryaldon | multi-slam | physical 776 + fire 9312 ещё physical 2003 → physical 776 + fire 9312
stormgore-the-guardian | fire-breath | lightning 2326 ещё physical 1001 → lightning 2326
uxmal | wind-blast | physical 1001 → physical 501
vasya | dash | physical 1001 → physical 701
vermin-lord | rolling-slam | physical 577 → physical 577
vermin-lord | slam | physical 750 → physical 750
viper-napuatzi | dash | physical 302 → physical 212
viper-napuatzi-map | dash | physical 1001 → physical 701
volkhar | rattle-cage-pulse | fire 5473 ещё physical 1001 → fire 5473
vornas-the-fell-flame | multi-slam | physical 101 + fire 354 ещё physical 260 → physical 101 + fire 354
xilozoma | wind-blast | physical 1001 → physical 501
xolotl | fire-breath | fire 2253 ещё physical 1163 → fire 2253
xolotl-the-forgotten | fire-breath | fire 2253 ещё physical 1163 → fire 2253
xyclucian | wind-blast | physical 231 → physical 116
yama-the-white | totem-relocate | physical 563 ещё physical 338 + chaos 225 → physical 338 + chaos 225
yama-the-white-map | totem-relocate | physical 812 + chaos 1083 ещё physical 1354 → physical 812 + chaos 1083
'''
# Карточки, у которых число верхнего уровня то же, а на младших его давало движение: с какого уровня по какой оно теперь другое
LOWER = {('oloton', 'fire-breath'): (65, 70), ('stormgore-the-guardian', 'fire-breath'): (65, 68), ('xolotl', 'fire-breath'): (10, 70),
         ('xolotl-the-forgotten', 'fire-breath'): (10, 70), ('yama-the-white-map', 'totem-relocate'): (65, 65)}
# Удары, которые ручной слой отдал карточке их движения, и движения, чей удар на записях не найден: число осталось прежним
MOVED = {'lumerius': [('EAALumeriusBossHolyBoltCascade', 'GALumeriusBossHolyBoltGroundSlam')],
         'rabid-king': [('EAARatKingRollingSlam', 'GARatKingSlamFlip')], 'vermin-lord': [('EAARatKingRollingSlam', 'GARatKingSlamFlip')]}
UNFOUND = {('doryanis-triumph', 'crab-combo-slam'), ('doryanis-triumph-g3-17', 'crab-combo-slam'), ('imitation-triumph', 'crab-combo-slam'),
           ('kosis-the-revelation', 'slash'), ('lumerius', 'anti-grav-proj')}


def says(a, b):
    """Удар одной строкой, как в CHANGED."""
    if a is None:
        return 'снята'
    e = a['levels'][str(b['levels']['list'][-1])]
    text = [' + '.join('%s %d' % (t, n) for t, n in highs(calc.tidy(dict(x))).items()) + {'dot': '/с', 'beam': ' луч'}.get(x['how'], '')
            for x in (e, *e.get('more', ()))]
    return ' ещё '.join(text) + (' ×%d' % a['hits'] if a.get('hits') else '')


# Что теряли герои на записях боёв 1.0 (RULES.md, «Движение и его удар»): страница, удар, снято за одно попадание, до брони и сопротивлений
# ли это (броню и сопротивления героя запись не показывает: снято меньше, чем стоит на карточке)
SEEN = (('rust-king', 'sword-rain', (16, 17, 18, 17), True),                                # C9tbJNNjkxQ, четыре меча за 0,36 с
        ('rust-king', 'sword-rain', (12, 11, 10, 9, 13, 9), False),                         # 0DqKteuauSU, шесть мечей за 0,2 с
        ('jamanra-the-abomination', 'glass-sword-fence', (9, 16, 10, 13), True),            # 5m9dqAPZ-IU, каждые 0,1 с
        ('vermin-lord', 'rolling-slam', (433,), True),                                      # pTb9gPxwR2k
        ('blackjaw', 'fire-breath', (101,), False),                                         # zbWwpYPoW3Y
        ('xyclucian', 'wind-blast', (62,), False),                                          # 4IGDRzQzpPg
        ('lumerius', 'holy-bolt-cascade', (407,), False),                                   # anFjUawS8nk
        ('oriana', 'basic-cleave', (340, 331, 316), False),                                 # W5d0x9rrCY4, три волны за 0,27 с
        ('eldra', 'basic-cleave', (812, 606, 623), False))                                  # RYySm4ATkSY, три волны за 0,2 с
REPEATS = {'glass-sword-fence': {'beam': 0.1, 'pages': {'jamanra-the-abomination', 'jamanra-the-abomination-map'}},
           'sword-rain': {'hits': 6, 'pages': {'rust-king', 'gozen'}},
           'basic-cleave': {'hits': 3, 'pages': {'oriana', 'eldra'}}}


@there
@unittest.skipUnless(VERSION == '1.0.1.2.2', 'числа — для 1.0.1.2.2')
class SavedTest(unittest.TestCase):
    """Сохранённый расчёт, страницы на всех языках и программа — таблицы игры не нужны."""

    @classmethod
    def setUpClass(cls):
        codes = base.read(SRC / ('calc-%s.json' % VERSION))['head']['langs']
        cls.langs = [{'code': c, 'dir': '' if c == 'en' else c + '/'} for c in codes]
        cls.sec = pieces.pages.Section(ROOT, cls.langs)

    def card(self, slug, key):
        return next(a for a in self.sec.bosses[slug]['attacks'] if a['key'] == key)

    def test_what_the_heroes_lost(self):
        """Ни один герой на записях не потерял за попадание больше, чем обещает карточка; где защиты у него не было — и не меньше."""
        for slug, key, lost, bare in SEEN:
            levels = self.card(slug, key)['levels']
            (low, high), = levels[max(levels, key=int)]['types'].values()
            self.assertLessEqual(max(lost), high, (slug, key))
            self.assertLessEqual(low if bare else 0, min(lost), (slug, key))
            self.assertLessEqual(len(lost), REPEATS.get(key, {}).get('hits', len(lost)), (slug, key))

    def test_hits_that_repeat(self):
        """Ограда бьёт, пока герой её касается, мечей дождя за полсекунды попадает до шести, а у взмаха Орианы (Oriana) и Эльдры (Eldra)
        три волны: у этих карточек, и ни у одной другой, — «≈ 0,1 с», «за шесть ударов» и «за три удара». Сколько из них попадает в
        героя, файлы не говорят, это с записей боёв."""
        for key, want in REPEATS.items():
            pages = {slug for slug, b in self.sec.bosses.items() for a in b['attacks'] if a['key'] == key}
            self.assertEqual(pages, want['pages'], key)
            for slug in pages:
                a = self.card(slug, key)
                self.assertEqual((a.get('hits'), a.get('rate'), {e['how'] for e in a['levels'].values()}),
                                 (want.get('hits'), want.get('beam'), {'beam' if 'beam' in want else 'hit'}), slug)
        for field, value, keys in (('hits', 6, {'sword-rain'}), ('hits', 3, {'basic-cleave'}), ('rate', 0.1, {'glass-sword-fence'})):
            self.assertEqual({a['key'] for b in self.sec.bosses.values() for a in b['attacks'] if a.get(field) == value}, keys)

    def test_the_page_says_it(self):
        """На каждом языке: у дождя мечей — один удар и все шесть, у взмаха Орианы — одна волна и все три, у ограды — «за попадание» и
        как часто; проверка раздела согласна."""
        for lang in self.langs:
            code, w = lang['code'], lambda k, **kw: self.sec.w(lang['code'], k, **kw)
            for own in ('u_hits_6', 'u_hits_3'):                # своё слово: недостающее страница взяла бы из английского
                self.assertIn(own, self.sec.words[code]['words'], code)
            for slug, key, words in (('rust-king', 'sword-rain', ('22', '130', w('u_hits_6'))),
                                     ('oriana', 'basic-cleave', ('749', pieces.pages.fmt_int(2247, code), w('u_hits_3'))),
                                     ('jamanra-the-abomination', 'glass-sword-fence', ('18', w('rate', n=pieces.pages.fmt_dec(0.1, code))))):
                b, out = self.sec.bosses[slug], []
                body = self.sec.boss_page(lang, slug, b)['body']
                host = 'https://files.poe2.labutin.gg'             # у страницы с петлями правило разрешает адрес роликов, у прочих его нет (build_site)
                page = '<meta http-equiv="Content-Security-Policy" content="%s">' % ('img-src %s; media-src %s' % (host, host) if 'hc-frame' in body else '') + body
                card = dict(re.findall(r'(?s)<article class="hc" id="atk-([^"]+)">(.*?)</article>', page))[key]
                for word in words:
                    self.assertIn(word.lower(), html.unescape(card).lower(), (code, key))
                pieces.check.check_page(self.sec, code, slug, page, lambda kind, text: out.append(text))
                pieces.check.check_numbers(self.sec, code, slug, pieces.check.attack_cards(page), lambda kind, text: out.append(text))
                self.assertEqual(out, [], code)

    def test_the_program_counts_every_sword(self):
        """Программа считает дождь мечей шестью попаданиями сразу: у героя с записи (114 здоровья, 85 энергощита), будь он без брони, шесть
        мечей критом сняли бы 85% запаса, и слово — «за шесть ударов». Ограда бьёт десять раз в секунду: её число — за
        секунду, и у героя с записи (579 здоровья, 57 энергощита) она снимает 28% — стоять в ней три с половиной секунды. Три волны
        взмаха Орианы — тоже одна беда: из 5 000 запаса без брони они критом снимают 58%, а не 19%."""
        spec = importlib.util.spec_from_file_location('bossdanger_of_moves', ROOT / 'planner' / 'bossdanger.py')
        bd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bd)
        body = base.read(ROOT / 'catalog' / 'data' / (ROOT / 'catalog' / 'data' / 'current.txt').read_text(encoding='utf-8').strip() / 'bosses.json.gz')
        if body['game'] != VERSION:
            self.skipTest('файл ударов программы — другой версии игры')
        data = bd.Data(body)

        def row(slug, key, level, life, es=0):
            hero = bd.hero_of({'life': life, 'es': es, 'armour': 0}, {})
            return next(r for r in bd.rows_of(data, data.bosses[slug], level, hero) if r['key'] == key)
        rain = row('rust-king', 'sword-rain', 5, 114, 85)
        self.assertEqual((round(rain['pct']), rain['unit'], data.unit('u_hits_6', data.langs.index('ru'))), (85, 'u_hits_6', 'за шесть ударов'))
        waves = row('oriana', 'basic-cleave', 63, 3000, 2000)
        self.assertEqual((round(waves['pct']), waves['unit'], data.unit('u_hits_3', data.langs.index('ru'))), (58, 'u_hits_3', 'за три удара'))
        fence = row('jamanra-the-abomination', 'glass-sword-fence', 31, 579, 57)
        self.assertEqual((round(fence['pct'], 1), fence['unit'], fence['cls']), (28.5, 'u_sec', 'safe'))
        weak = row('jamanra-the-abomination', 'glass-sword-fence', 31, 500)
        self.assertEqual((weak['cls'], weak['why'], round(weak['a'], 1), round(weak['b'], 1)), ('may', 'sec', 2.8, 8.3))


@there
class RealTest(power.RealTables):
    """Таблицы игры (они есть только у автора) и числа раздела."""

    maxDiff = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manual = base.read(SRC / 'manual.json')
        cls.index = cls.T.effect_by_id()

    def moving(self, sid):
        """Умение sid — движение босса. Имени в таблице нет (урон свойства монстра) — не движение."""
        return sid in self.index and calc.is_move(self.T.effect(self.index[sid]))

    def recount(self, manual):
        """({слаг: {ключ: удар}}, {слаг: счёт}) — все боссы заново."""
        out, counts = {}, {}
        for slug, b in self.saved.items():
            row = dict(b, forms=not any(a.get('who') is not None for a in base.cards(b)))
            got, _hand, held, counts[slug] = calc.attacks_of(self.T, row, manual)
            out[slug] = {a['key']: a for a in got + held}
        return out, counts

    def test_every_record_is_proven(self):
        """Слой moves: движение — пустое действие, удары — нет, боссы на страницах есть; сказано, что в файлах и что на записи боя игры 1.0,
        и запись можно открыть."""
        ours = {mid for b in self.saved.values() for mid in b['ids']}
        for m in self.manual['moves']:
            self.assertEqual(set(m) - {'hits'}, {'ids', 'move', 'why', 'seen'}, m['move'])
            self.assertTrue(m['why'].strip() and set(m['ids']) <= ours, m['move'])
            self.assertEqual([s for s in m['move'] if not self.moving(s)], [])
            self.assertEqual([s for s in m.get('hits', ()) if self.moving(s)], [])
            self.assertRegex(m['seen'], r'верси[ия] 1\.0.*YouTube: [\w-]{11}', m['move'])

    def test_no_number_of_a_movement(self):
        """В какой карточке есть настоящий удар с числом, там движение не названо ни у числа, ни рядом с ним. Кроме тех, где удар не найден."""
        blind = {(mid, s) for m in self.manual['moves'] if not m.get('hits') for mid in m['ids'] for s in m['move']}
        got = set()
        for slug, b in self.saved.items():
            for a in b['attacks']:
                for e in a['levels'].values():
                    named = {x['from'].split('@')[0] for x in (e, *e.get('more', ())) if x.get('from')}
                    got |= {(slug, a['key']) for s in named if self.moving(s) and not any((mid, s) in blind for mid in b['ids'])}
        self.assertEqual(got, set())

    @unittest.skipUnless(VERSION == '1.0.1.2.2', 'числа — для 1.0.1.2.2')
    def test_only_the_named_cards_changed(self):
        """Правило, слой moves, ограда и дождь мечей изменили ровно карточки из CHANGED, и в них — только числа, куски и повторы: имя,
        перезарядка, «Что спасает» те же. Новых карточек нет, прочие удары прежние до последнего поля."""
        now, counts = self.recount(self.manual)
        plain = {k: v for k, v in self.manual.items() if k != 'moves'}
        plain['monsters'] = {k: v for k, v in plain['monsters'].items() if not re.search(r'/PerennialKingStage2/|/TheRustKingBoss', k)}
        self.assertEqual(len(self.manual['monsters']) - len(plain['monsters']), 4)
        move = calc.is_move
        with mock.patch.object(calc, 'is_launch', lambda x: move(x) or x['skill'] in ('geometry_trigger', 'move_daemon')), \
                mock.patch.object(calc, 'is_move', lambda _x: False):
            was, _counts = self.recount(plain)
        got, lower = [], {}
        for slug, b in self.saved.items():
            old, new = was[slug], now[slug]
            self.assertEqual(set(new) - set(old), set(), slug)
            for key, a in old.items():
                if a != new.get(key):
                    got.append('%s | %s | %s → %s' % (slug, key, says(a, b), says(new.get(key), b)))
                    if key in new:
                        self.assertLessEqual({f for f in {*a, *new[key]} if a.get(f) != new[key].get(f)}, {'levels', 'pieces', 'hits', 'rate'}, (slug, key))
                        other = [lv for lv in b['levels']['list'] if len({json.dumps(highs(x[key]['levels'][str(lv)])) for x in (old, new)}) > 1]
                        if other and other[-1] != b['levels']['list'][-1]:
                            lower[slug, key] = other[0], other[-1]
            shown = {a['key']: a for a in b['attacks']}
            for key, a in new.items():                      # и эти же числа стоят в сохранённом расчёте
                if 'levels' in a and key in shown:
                    self.assertEqual(calc.tidy(copy.deepcopy(a['levels'])), shown[key]['levels'], (slug, key))
                    self.assertEqual([a.get(f) for f in ('pieces', 'hits', 'rate')], [shown[key].get(f) for f in ('pieces', 'hits', 'rate')], (slug, key))
        self.assertEqual((sorted(got), lower), (sorted(CHANGED.strip().splitlines()), LOWER))
        self.assertEqual({slug: c['moved'] for slug, c in counts.items() if c['moved']}, MOVED)
        self.assertEqual({(slug, key) for slug, c in counts.items() for key, _ids in c['unfound']}, UNFOUND)
        self.assertEqual([slug for slug, c in counts.items() if c['lost'] or c['unplaced']], [])


if __name__ == '__main__':
    unittest.main()
