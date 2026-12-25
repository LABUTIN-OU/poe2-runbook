# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Раздел «Боссы»: удары помощников, которых ставит сама сцена боя.

Часть помощников босса не выпускает ни одно умение вида move_daemon: их ставит сценарий боя, и в таблицах игры этой связи нет.
До 25.12.2026 их ударов не было ни на сайте, ни в программе — у Душекорня (Rootgrasp) это взрыв «Гремучего растения (Volatile
Orchard)», который до защит героя сильнее всех прочих его ударов. Связь, удары и записи боёв названы в ручном слое
(manual.json, scene). Проверяется: чьей силой бьёт помощник, что прежние удары босса от него не меняются, откуда перезарядка и
красная вспышка, как удар зовётся, и что запись, которой таблицы игры не верны, удара не даёт и названа.
Правила — work/site/tools/bosses/RULES.md, «Помощники, которых ставит сцена боя».

Запуск: python -X utf8 -m unittest catalog.test_boss_scene"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_boss_helpers as base  # noqa: E402  (игра для проверки: Game, attack, launch, attacks)
import test_boss_pieces as pieces  # noqa: E402  (check.py раздела)
import test_boss_strength as power  # noqa: E402  (чары: spell)

ROOT, SRC, VERSION, calc, marks, there = base.ROOT, base.SRC, base.VERSION, base.calc, base.marks, base.there
attack, launch, attacks, spell, BOSS = base.attack, base.launch, base.attacks, power.spell, base.BOSS
TREE = 'Metadata/Monsters/Test/Tree'


def scene(*hits, who=TREE, ids=(BOSS,), **more):
    """Ручной слой с одним помощником сцены: hits — (имя, умения помощника[, приёмы босса]) или готовая запись удара."""
    rows = [h if isinstance(h, dict) else dict({'name': h[0], 'pieces': h[1]}, **({'launch': h[2]} if len(h) > 2 else {}))
            for h in hits]
    return {'scene': [dict({'ids': list(ids), 'who': who, 'hits': rows, 'why': '…', 'seen': '…'}, **more)]}


class Bodies(base.Game):
    """Та же игра, но у каждого монстра своё тело: красная вспышка — только на теле того, чьё это умение (red). animated —
    умения помощника, чья анимация есть в его файлах; у босса — все."""

    animated = frozenset()

    def of(self, mid):
        return {x['id'] for x in self.monsters[mid][2]}

    def shown(self, mid, sid):
        return sid in self.of(mid) and sid not in self.red and (mid != TREE or sid in self.animated)

    def no_red(self, mid):
        return not self.red & self.of(mid)

    def red_clips(self, mid, sid=None):
        return {s for s in self.red & self.of(mid) if sid in (None, s)}


@there
class HitTest(unittest.TestCase):
    """Удар помощника сцены — своя карточка босса."""

    OWN = [attack('GAGolemSlam', cd=4), launch('GTGolemTrees', 'geometry_trigger', cd=32.5)]

    def test_the_strength_is_its_own(self):
        """Атака — множителем самого помощника (50 %), а не босса (200 %), на каждом уровне; чары — 0,67 у любого. Тело на странице —
        босса, помощник назван рядом."""
        burst = spell('GSTreeBurst', high=150)
        got, count = attacks(self.OWN, {}, {TREE: [attack('GATreeWhip'), burst]},
                             scene(('Whip', ['GATreeWhip']), ('Burst', ['GSTreeBurst'])))
        self.assertEqual(list(got), ['slam', 'whip', 'burst'])
        self.assertEqual({lv: e['types'] for lv, e in got['whip']['levels'].items()},
                         {'10': {'physical': [500, 500]}, '20': {'physical': [1000, 1000]}})
        self.assertEqual(got['burst']['levels']['10']['types']['physical'][1], round(150 * 3.885209 * 0.67, 2))
        self.assertEqual((got['whip']['monster'], got['whip']['scene']), (BOSS, {'GATreeWhip': TREE}))
        self.assertEqual((count['placed'], count['silent'], count['unplaced'], count['lost']), (3, 1, [], []))

    def test_the_other_hits_do_not_change(self):
        """Прежние удары босса — те же до последнего поля, хотя слова умения помощника те же, что у них: карточка — своя."""
        own = self.OWN + [attack('GAGolemRoar'), launch('MDGolemFan')]
        sent = {'MDGolemFan': 'Head'}, {'Head': [attack('GAGolemRay')]}
        plain = attacks(own, *sent)[0]
        got, _count = attacks(own, sent[0], {**sent[1], TREE: [attack('GSGolemSlam')]}, scene(('SlamOfTree', ['GSGolemSlam'])))
        self.assertEqual({k: a for k, a in got.items() if k in plain}, plain)
        self.assertEqual(set(got) - set(plain), {'slam-of-tree'})

    def test_the_launch_gives_the_cooldown_and_the_flash(self):
        """Приём босса, который ставит помощника, стоит в кусках удара: от него перезарядка (не своя у помощника) и красная вспышка."""
        whip = {TREE: [attack('GATreeWhip', cd=3)]}, scene(('Whip', ['GATreeWhip'], ['GTGolemTrees']))
        calm, red = attacks(self.OWN, {}, *whip)[0]['whip'], attacks(self.OWN, {}, *whip, red=['GTGolemTrees'])[0]['whip']
        self.assertEqual((calm['pieces'], calm['cd'], calm['helpers']),
                         (['GATreeWhip', 'GTGolemTrees'], 32.5, {'GATreeWhip': ['GTGolemTrees']}))
        self.assertEqual([calm['def'], red['def']], [[1, 1, 0], [0, 0, 0]])
        # приём бьёт и сам: он остаётся в своей карточке, а перезарядка и вспышка его анимации — и у удара помощника
        kit = {TREE: [attack('GATreeWhip', cd=3)]}, scene(('Whip', ['GATreeWhip'], ['GAGolemSlam']))
        calm, red = attacks(self.OWN, {}, *kit)[0], attacks(self.OWN, {}, *kit, red=['GAGolemSlam'])[0]
        self.assertEqual({k: (a['pieces'], a['cd']) for k, a in calm.items()}, {'slam': (['GAGolemSlam'], 4), 'whip': (['GATreeWhip'], 4)})
        self.assertEqual([[got[k]['def'] for k in ('slam', 'whip')] for got in (calm, red)], [[[1, 1, 0]] * 2, [[0, 0, 0]] * 2])

    def test_the_launch_is_not_found(self):
        """Не найдено, каким приёмом босс ставит помощника: перезарядка — самого помощника. Своей анимации у помощника нет, а у босса
        вспышки бывают — про уклонение и блок «не найдено», а не обещание."""
        def whip(red, animated=()):
            T = Bodies({BOSS: (200, 0, self.OWN), TREE: (50, 0, [attack('GATreeWhip', cd=3)])}, {}, red=red)
            T.animated = set(animated)
            row = {'ids': [BOSS], 'levels': {'list': [10]}}
            a = {a['key']: a for a in calc.attacks_of(T, row, scene(('Whip', ['GATreeWhip'])))[0]}['whip']
            return a['def'], a['cd']
        self.assertEqual(whip(['GAGolemSlam']), ([None, None, 0], 3))
        self.assertEqual(whip([]), ([1, 1, 0], 3))                                  # у босса ни следа красных приёмов
        self.assertEqual(whip(['GAGolemSlam'], ['GATreeWhip']), ([1, 1, 0], 3))     # помощник бьёт из своей анимации, метки на ней нет
        self.assertEqual(whip(['GATreeWhip'], ['GATreeWhip']), ([0, 0, 0], 3))      # вспышка — на теле самого помощника

    def test_two_helpers_of_one_hit(self):
        """Два помощника под одним именем удара — одна карточка: число — наибольшее, а кусок другого типа — рядом с ним."""
        dark = dict(attack('GAOrbDark', 'is_area_damage'), sets=[dict(attack('GAOrbDark')['sets'][0], constant={
            'active_skill_base_physical_damage_%_to_convert_to_lightning': 100})])
        manual = scene(('Orb', ['GAOrbDark']))
        manual['scene'] += scene(('Orb', ['GAOrbLight']), who='Light')['scene']
        got, count = attacks(self.OWN, {}, {TREE: [dark], 'Light': [attack('GAOrbLight', percent=80)]}, manual)
        orb = got['orb']
        self.assertEqual(orb['scene'], {'GAOrbDark': TREE, 'GAOrbLight': 'Light'})
        self.assertEqual(orb['levels']['10']['types'], {'lightning': [500, 500]})
        self.assertEqual([p['types'] for p in orb['levels']['10']['more']], [{'physical': [400, 400]}])
        self.assertEqual(count['unplaced'], [])

    def test_the_name_is_taken(self):
        """Имя удара босса или его же умение в записи — стоп с именем: карточка молча не сливается с чужой."""
        for hit, kit in ((('Slam', ['GATreeWhip']), [attack('GATreeWhip')]), (('Whip', ['GAGolemSlam']), [attack('GAGolemSlam')])):
            with self.assertRaisesRegex(SystemExit, 'scene.*%s.*Golem' % hit[0]):
                attacks(self.OWN, {}, {TREE: kit}, scene(hit))

    def test_a_silent_skill_is_an_error(self):
        """Умение помощника с признаком урона, о котором запись молчит, — как кусок босса без места; названное в not — нет."""
        kit = {TREE: [attack('GATreeWhip'), attack('GATreeRoot'), launch('EASTree', 'empty_action_spell')]}
        self.assertEqual(attacks(self.OWN, {}, kit, scene(('Whip', ['GATreeWhip'])))[1]['unplaced'], ['GATreeRoot'])
        self.assertEqual(attacks(self.OWN, {}, kit, scene(('Whip', ['GATreeWhip']), **{'not': {'GATreeRoot': 'в бою нет'}}))[1]
                         ['unplaced'], [])

    def test_the_game_has_changed(self):
        """Помощника, его умения или запуска в таблицах нет — удара на странице нет, а чего не хватает, названо."""
        kit = {TREE: [attack('GATreeWhip')]}
        for manual, lack in ((scene(('Whip', ['GATreeWhip']), who='Metadata/Monsters/Test/Gone'), ['GATreeWhip']),
                             (scene(('Whip', ['GATreeWhip', 'GATreeRoot'])), ['GATreeRoot']),
                             (scene(('Whip', ['GATreeWhip'], ['GTGolemRoots'])), ['GTGolemRoots'])):
            got, count = attacks(self.OWN, {}, kit, manual)
            self.assertEqual((list(got), count['lost']), (['slam'], [(manual['scene'][0]['who'], lack)]))
        # запись о другом боссе — не про этого
        self.assertEqual(attacks(self.OWN, {}, kit, scene(('Whip', ['GATreeWhip']), ids=['Other']))[1]['lost'], [])

    def test_forms_and_a_pair(self):
        """Формы одного босса — одна карточка; у пары разных боссов удар стоит у того, чей помощник."""
        other = 'Metadata/Monsters/Test/Imp'
        T = base.Game({BOSS: (200, 0, [attack('GAGolemSlam')]), other: (100, 0, [attack('GAImpSlam')]),
                       TREE: (50, 0, [attack('GATreeWhip')])}, {})
        row, manual = {'ids': [BOSS, other], 'levels': {'list': [10]}}, scene(('Whip', ['GATreeWhip']), ids=[BOSS, other])
        got = calc.attacks_of(T, dict(row, forms=True), manual)[0]
        self.assertEqual([(a['key'], a['pieces']) for a in got if 'scene' in a], [('whip', ['GATreeWhip'])])
        manual['scene'][0]['ids'] = [other]
        got = calc.attacks_of(T, row, manual)[0]
        self.assertEqual([(a['key'], a['who'], a['monster']) for a in got if 'scene' in a], [('2-whip', 1, other)])


@there
class PageCheckTest(unittest.TestCase):
    """check.py: удар помощника сцены — на странице каждого босса записи."""

    def said(self, *cards, ids=(BOSS,)):
        """Что скажет проверка о боссе BOSS с этими карточками, если запись говорит об ударе «Whip» у боссов ids."""
        out, sec = [], SimpleNamespace(bosses={'golem': {'ids': [BOSS], 'attacks': list(cards), 'others': []}})
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'work' / 'site' / 'src' / 'bosses'
            folder.mkdir(parents=True)
            (folder / 'manual.json').write_text(json.dumps(scene(('Whip', ['GATreeWhip']), ids=ids)), encoding='utf-8')
            pieces.check.check_scene(Path(tmp), sec, lambda kind, text: out.append(text))
        return out

    def test_a_lost_hit_is_an_error(self):
        whip = {'name': 'Whip', 'pieces': ['GATreeWhip', 'GTGolemTrees']}
        self.assertEqual(self.said(whip), [])
        for cards in ((), (dict(whip, name='Slam'),), (dict(whip, pieces=['GTGolemTrees']),)):
            self.assertRegex(' '.join(self.said(*cards)), 'golem: the hit Whip')
        self.assertRegex(' '.join(self.said(whip, ids=[BOSS, 'Other'])), '^Other: the hit Whip')     # босса записи в разделе нет


@there
class SavedTest(unittest.TestCase):
    """Записи ручного слоя, сохранённый расчёт сайта и файл ударов программы."""

    @classmethod
    def setUpClass(cls):
        cls.manual = base.read(SRC / 'manual.json')
        cls.saved = base.read(SRC / ('calc-%s.json' % VERSION))
        cls.bosses = cls.saved['bosses']
        cls.of = {mid: slug for slug, b in cls.bosses.items() for mid in b['ids']}

    def test_every_record_is_proven(self):
        """У каждого помощника названо, чем доказано, что он из этого боя, и на каких записях его видно; удар — на странице
        каждого босса записи."""
        self.assertTrue(self.manual['scene'])
        for x in self.manual['scene']:
            self.assertTrue(x['why'].strip() and x['seen'].strip() and x['hits'], x['who'])
            for mid in x['ids']:
                cards = {a['name']: a for a in base.cards(self.bosses[self.of[mid]]) if a.get('pieces')}
                for h in x['hits']:
                    self.assertTrue(set(h['pieces']) | set(h.get('launch') or ()) <= {p for a in cards.values() for p in a['pieces']},
                                    (mid, h['name']))
                    self.assertTrue(set(h['pieces']) <= set(cards[h['name']]['pieces']), (mid, h['name']))

    def test_the_name_from_the_client(self):
        """Удар, который зовётся именем помощника, назван на каждом языке сайта, и это имя, а не служебное слово клиента."""
        seen = 0
        for slug, b in self.bosses.items():
            for a in b['attacks']:
                if a.get('called'):
                    names = a['gameNames']
                    self.assertEqual(set(names), set(self.saved['head']['langs']), (slug, a['key']))
                    self.assertTrue(all(names.values()), (slug, a['key']))
                    self.assertNotRegex(names['en'], r'^(Daemon|Invisible|N/A|\(DNT\).*)$')
                    seen += 1
        self.assertGreater(seen, 0)

    @unittest.skipUnless(VERSION == '1.0.1.2.2', 'числа — для 1.0.1.2.2')
    def test_known_hits(self):
        """«Гремучее растение» — у Жуткого колючника и Душекорня: хаос, раз в 32,5 с; до защит героя он сильнее прочих их ударов."""
        for slug, level, top in (('brambleghast', '4', 66), ('rootgrasp', '65', 1088), ('rootgrasp', '80', 3393)):
            rows = {a['key']: a for a in self.bosses[slug]['attacks']}
            a = rows['tree-volatile']
            self.assertEqual({t: round(hi) for t, (_lo, hi) in a['levels'][level]['types'].items()}, {'chaos': top}, slug)
            self.assertEqual((a['cd'], a['avoid'], a['gameNames']['ru']), (32.5, 'area', 'Гремучее растение'), slug)
            self.assertGreater(top, max(calc.total(x['levels'][level]['types']) for k, x in rows.items() if k != 'tree-volatile'))


@there
class TablesTest(unittest.TestCase):
    """Сохранённый расчёт — против таблиц игры той же версии (они есть только у автора)."""

    @classmethod
    def setUpClass(cls):
        if not (ROOT / 'work' / 'bestiary' / 'gamedata' / VERSION).is_dir():
            raise unittest.SkipTest('нет таблиц игры %s (work/bestiary/gamedata)' % VERSION)
        cls.T = calc.Tables(VERSION, ROOT)
        cls.manual = base.read(SRC / 'manual.json')
        cls.bosses = base.read(SRC / ('calc-%s.json' % VERSION))['bosses']

    def recount(self, manual):
        """Удары всех боссов заново: {слаг: (удары, другие приёмы без числа, счёт)}."""
        out = {}
        for slug, b in self.bosses.items():
            row = dict(b, forms=not any(a.get('who') is not None for a in base.cards(b)))
            attacks_, _hand, held, count = calc.attacks_of(self.T, row, manual)
            out[slug] = attacks_, held, count
        return out

    def test_the_former_hits_are_the_same(self):
        """Главное: помощники сцены прибавили карточки и не изменили ни одной прежней — ни числа, ни имени, ни ответа «Что спасает»."""
        plain, now = self.recount({k: v for k, v in self.manual.items() if k != 'scene'}), self.recount(self.manual)
        added = 0
        for slug, (was, held, _count) in plain.items():
            mine, mine_held, count = now[slug]
            self.assertEqual([a for a in mine if 'scene' not in a], was, slug)
            self.assertEqual([a for a in mine_held if 'scene' not in a], held, slug)
            self.assertEqual((count['lost'], count['unplaced']), ([], []), slug)
            new = [a for a in mine + mine_held if 'scene' in a]
            added += len(new)
            self.assertEqual(bool(new), any(mid in x['ids'] for x in self.manual['scene'] for mid in self.bosses[slug]['ids']), slug)
        self.assertGreater(added, 0)

    def test_the_number_is_of_the_helper(self):
        """Число удара на каждом уровне — умения самого помощника: его множитель, его строки уровней."""
        index, seen = self.T.effect_by_id(), 0
        for slug, b in self.bosses.items():
            for a in b['attacks']:
                if 'scene' not in a:
                    continue
                own = {x['id'] for mid in b['ids'] if self.T.variety(mid) for x in calc.Monster(self.T, mid).effects}
                self.assertTrue({s for ids in a['helpers'].values() for s in ids} <= own and not set(a['scene']) & own, (slug, a['key']))
                self.assertEqual(sorted(a['levels'], key=int), [str(lv) for lv in b['levels']['list']], slug)
                for lv, e in a['levels'].items():
                    parts = [calc.Monster(self.T, who).piece(self.T.effect(index[p]), int(lv)) for p, who in a['scene'].items()]
                    best = max(calc.total(p['types']) * p.get('centre', 1) for p in parts if p)
                    self.assertAlmostEqual(calc.total(e['types']) / best, 1, delta=0.01, msg='%s %s %s' % (slug, a['key'], lv))
                    seen += 1
        self.assertGreater(seen, 0)

    def test_the_marks_know_the_helpers(self):
        """Тело каждого помощника — в таблице красных меток: без неё удар с красной вспышкой обещал бы блок."""
        for x in self.manual['scene']:
            self.T.no_red(x['who'])         # нет в таблице — стоп с командой marks.py


if __name__ == '__main__':
    unittest.main()
