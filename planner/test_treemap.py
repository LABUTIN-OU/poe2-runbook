# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Карта «Дерева» редактора и узлы с условием: игра даёт взять такой узел, когда взяты ВСЕ названные ему узлы (treegeo.needed) — другие узлы
того же дерева или узел восхождения («Незримый путь (The Unseen Path)» Оракула открывает 176 узлов).

Здесь — функции настоящей страницы в настоящем браузере: путь по нажатию идёт мимо закрытых узлов, сам такой узел берут вместе с нужными, снятый
нужный уносит его с собой, а версия, записанная раньше, чем программа узнала об условиях, правится по-прежнему. Что страница собрала, судит
программа (treeplan). Нажатия настоящей мышью — в edit_pages.py.

Запуск: python -m unittest planner.test_treemap
"""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gamedata  # noqa: E402
import server  # noqa: E402
import treeplan  # noqa: E402
from test_press import Hand  # noqa: E402

STATIC = Path(__file__).resolve().parent / 'static'
J = json.dumps
DUELIST, ORACLE, WALKER = ({'class': c, 'ascendancy': a} for c, a in (('Duelist', 'Gladiator'), ('Druid', 'Oracle'), ('Huntress', 'Spirit Walker')))
UNSEEN = 'AscendancyDruid1Notable2'         # «Незримый путь (The Unseen Path)»
RENEGADE, ITS = 'armour_and_evasion45', ['armour_and_evasion37', 'armour_and_evasion41', 'armour_and_evasion44']     # «Путь отступника» и три нужных ему
ENTWINED = 'AscendancyDruid1Notable1'       # «Переплетённые реальности (Entwined Realities)»: вокруг взятого ключевого узлы берут без пути
SEAT, STORM = 'jewel_slot2012', 'elemental33'                                                       # гнездо и «Напитанный бурей (Stormcharged)»
MIND, BOND = 'passive_keystone_mind_over_matter', 'passive_keystone_ancestral_bond'                 # в его кольце и за всеми кольцами гнезда
GROVE, AUTUMN, SPRING, BOON = 'jewel_slot1966', 'flasks6', 'flasks7', 'flasks26'                    # гнездо, «Осенний лес» в его кольце, «Весенний лес», «Дар Вириди»
FOREST, NEST, CHALICE = 'jewel_slot1958', 'jewel_slot1967', 'life_flasks63'                         # ещё два гнезда и «Закалённая чаша (Tempered Chalice)»
UNITY, SPIRITS = 'AscendancyHuntress2Notable9', ['AscendancyHuntress2Notable%d' % n for n in (1, 3, 5)]             # «Священное единство»

# Функции карты живут внутри startPage, снаружи их не видно: программа отдаёт тесту ту же страницу, а за этой её строкой стоит вход в них — MAP.
# Нажатие — по узлу, а не по месту на экране.
BESIDE = 'const teGeo = () => TG[TE.kind];'
HOOK = '''
window.MAP = {
  ready: () => !!(TG.tree && ASC_ALL && document.querySelector('#app .mn')),
  at: id => teGeo().at.get(id),
  name: id => teName(MAP.at(id)),
  put(hero, kind, nodes, marked) {
    teNodeAt = i => i;
    S.hero = hero; ascSync();
    const [t, a] = ['tree', 'ascendancy'].map(k => S[k].versions[0]);
    t.items = []; a.items = [];
    t.nodes = (kind === 'tree' ? nodes : []).map(id => tnode(id)); a.nodes = (kind === 'tree' ? marked : nodes).map(id => tnode(id));
    Object.assign(TE, {kind, ver: (kind === 'tree' ? t : a).id, msg: null, menu: null, hover: -1});
    render(); return MAP.seen();
  },
  arm(hero, weapon) {
    // одна версия дерева и оружие, которому нужна сила: такой план программа принимает целиком и считает
    S.tree.versions = [Object.assign(S.tree.versions[0], {without: ''})];
    Object.assign(S.goals.find(g => g.slot === 'weapon'), {title: weapon, probe: undefined});
    return MAP.put(hero, 'tree', [], []);
  },
  lines: () => ({card: document.querySelector('#tattrs').textContent, said: F.filter(f => f.since).map(f => fndFrom(f) + f.text)}),
  path: id => { const r = teRoute(MAP.at(id)); return r.path && r.path.map(j => teGeo().nodes[j][0]); },
  tip(id) { TE.hover = MAP.at(id); teAim(); teInfo(); return ['.mc', '.mw'].map(x => [...document.querySelectorAll('#minfo ' + x)].map(y => y.textContent).join('|')); },
  before(nodes) {
    // версия прежнего этапа: первый этап называет её, остальные — открытую
    const cur = teCur();
    S.tree.versions = [Object.assign({}, cur, {id: 'was', name: 'Прежняя', nodes: nodes.map(id => tnode(id)), without: ''}), cur];
    S.stages.forEach((st, n) => { st.tree = n ? cur.id : 'was'; });
    render(); return MAP.seen();
  },
  bare() { teAct('bare'); render(); return MAP.seen(); },
  hero(ids) { const run = RUN; RUN = {tree: {have: ids}}; teAct('copy:@hero'); RUN = run; render(); return MAP.seen(); },        // «взять дерево героя»
  press(id) { TE.msg = TE.menu = null; teClick(MAP.at(id), 0, 0, 0); TE.menu = null; return MAP.seen(); },
  seen: () => ({now: teCur().nodes.map(n => n.id), msg: TE.msg && TE.msg.text, card: [...document.querySelectorAll('#app .medit .msum .todo')].map(x => x.textContent),
    sums: [...document.querySelectorAll('#app .medit .msum')].map(x => x.textContent)}),
};
'''


def hooked(name, real=server.page_body):
    """Страница программы (server.page_body); у редактора — со входом MAP."""
    head, line, tail = real(name).partition(BESIDE.encode('utf-8'))
    if name == 'admin.html' and (not line or BESIDE.encode('utf-8') in tail):
        raise AssertionError('в редакторе нет строки «%s»: поправьте BESIDE' % BESIDE)
    return head + line + (HOOK.encode('utf-8') if line else b'') + tail


class MapTest(Hand):
    """Редактор открыт на «Дереве»; план пробной папки цел: правки страница не записывает."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tree, forest = (treeplan.load_geo(STATIC / (k + '.json')) for k in ('tree', 'ascendancy'))
        cls.unity = treeplan.one_tree(forest, WALKER['ascendancy'])
        page = mock.patch.object(server, 'page_body', hooked)
        page.start()
        cls.addClassCleanup(page.stop)

    def open(self, lang='ru'):
        self.tab.call('Page.navigate', url='http://127.0.0.1:%d/api/about' % self.port)
        self.until('document.readyState === "complete"', 'адрес программы не открылся')
        self.js('localStorage.setItem("lang", %s), 1' % J(lang))
        self.addCleanup(self.js, 'localStorage.removeItem("lang"), 1')          # память браузера одна на все тесты
        self.tab.call('Page.navigate', url='http://127.0.0.1:%d/admin#tree' % self.port)
        self.until('window.MAP && MAP.ready() && I18N.lang === %s' % J(lang), 'карта не нарисована')

    def put(self, hero, nodes=(), marked=(), kind='tree'):
        return self.js('MAP.put(%s, %s, %s, %s)' % (J(hero), J(kind), J(list(nodes)), J(list(marked))))

    def path(self, nid):
        return self.js('MAP.path(%s)' % J(nid))

    def tip(self, nid):
        """Подсказка под курсором: [условие, что сделает нажатие]."""
        return self.js('MAP.tip(%s)' % J(nid))

    def press(self, nid):
        return self.js('MAP.press(%s)' % J(nid))

    def name(self, nid):
        return self.js('MAP.name(%s)' % J(nid))

    def fits(self, ids, held=()):
        """Программа такую версию запишет, и каждый её узел игра даст взять в свою очередь."""
        problems = []
        treeplan._nodes('Zz', [{'id': x} for x in ids], self.tree, problems)
        self.assertEqual((problems, treeplan.locked(ids, self.tree, held)), ([], {}))

    def test_the_path_goes_round_locked_nodes(self):
        """Путь к любому значимому узлу, ключевому, гнезду самоцвета и узлу с условием — у каждого класса: игра даст пройти его весь."""
        self.open()
        kind, open_ = self.tree['kind'], {n for n, need in self.tree['needs'].items() if UNSEEN in need}
        goals = [n for n, k in kind.items() if n not in self.tree['hidden'] and n not in open_
                 and (k in (treeplan.NOTABLE, treeplan.KEYSTONE, treeplan.SOCKET) or n in self.tree['needs'])]
        for cls in sorted(self.tree['classes']):
            self.put({'class': cls, 'ascendancy': self.tree['classes'][cls]['ascendancies'][0]['name']})
            roads = dict(zip(goals, self.js('%s.map(id => MAP.path(id) || [])' % J(goals))))
            self.assertEqual([n for n, way in roads.items() if way[-1:] != [n]], [], cls)
            self.assertEqual({n: bad for n, way in roads.items() for bad in [treeplan.locked(way, self.tree)] if bad}, {}, cls)

    def test_a_locked_node_comes_with_what_it_needs(self):
        """«Путь отступника (Path of the Renegade)»: одно нажатие берёт и три узла, без которых игра его не даст; сняли один из них — уходит и он."""
        self.open()
        self.put(DUELIST)
        need = 'Требуется %s' % ', '.join('«%s»' % self.name(x) for x in self.tree['needs'][RENEGADE])
        self.assertEqual(sorted(self.tree['needs'][RENEGADE]), ITS)
        (cond, does), now = self.tip(RENEGADE), self.press(RENEGADE)['now']
        self.assertEqual((cond, does.rpartition(' ')[0]), (need, 'нажать — взять %d' % len(now)))
        self.assertEqual(now[-1], RENEGADE)
        self.assertLessEqual(set(ITS), set(now))
        self.fits(now)
        # подсказка обещает столько узлов, сколько уйдёт
        tip, left = self.tip(ITS[0]), self.press(ITS[0])['now']
        self.assertNotIn(RENEGADE, left)
        self.assertIn('нажать — убрать %d ' % (len(now) - len(left)), tip[1])
        self.fits(left)
        self.assertEqual(set(self.press(RENEGADE)['now']), set(now))

    def test_the_nodes_the_oracle_opens(self):
        """Узлы, которые открывает узел восхождения Оракула: взять даёт, когда он отмечен в плане Оракула; иначе сказано, чего не хватает."""
        self.open()
        far = min((n for n, need in self.tree['needs'].items() if need == [UNSEEN]), key=lambda n: self.tree['at'][n])
        need = 'Требуется «Незримый путь» (Оракул)'
        for hero, marked in ((ORACLE, []), (DUELIST, []), (DUELIST, [UNSEEN])):
            with self.subTest(hero=hero, marked=marked):
                self.put(hero, marked=marked)
                self.assertEqual((self.path(far), self.tip(far)), (None, [need, '']))
                got = self.press(far)
                self.assertEqual((got['now'], got['msg']), ([], need))
        self.put(ORACLE, marked=[UNSEEN])
        self.assertEqual(self.tip(far)[0], need)
        now = self.press(far)['now']
        self.assertEqual(now[-1:], [far])
        self.fits(now, held=[UNSEEN])

    def test_one_node_is_taken_with_the_jewel_of_the_plan(self):
        """Оракул с «Переплетёнными реальностями (Entwined Realities)» взял «Напитанный бурей» без пути: от гнезда до него достаёт только
        «Управляемый метаморфоз (Controlled Metamorphosis)». «Разум превыше материи (Mind Over Matter)» — в том же кольце: его берут одного, и
        подсказка называет самоцвет плана. «Связь с предками (Ancestral Bond)» дальше всех колец, взял бы её другой самоцвет, «Из ничего (From
        Nothing)»; самоцвет и тогда был бы один — «Напитанный бурей» открыл бы сам ключевой узел, — но в плане его нет: нажатие берёт путь."""
        self.open()
        self.put(ORACLE, marked=[ENTWINED])
        self.put(ORACLE, self.path(SEAT) + [STORM], [ENTWINED])
        self.assertEqual((self.path(MIND), self.tip(MIND)[1]),
                         ([MIND], 'нажать — взять без пути, с самоцветом «Управляемый метаморфоз (Controlled Metamorphosis)»'))
        way = self.path(BOND)
        self.assertGreater(len(way), 1)
        self.assertRegex(self.tip(BOND)[1], '^нажать — взять %d ' % len(way))
        self.assertLessEqual({STORM, *way}, set(self.press(BOND)['now']))

    def test_a_locked_node_between_a_jewel_and_a_path(self):
        """«Дар Вириди (Viridi's Boon)» стоит между двумя нужными ему узлами. Один взят с «Управляемым метаморфозом (Controlled
        Metamorphosis)», к другому дошёл путь: взят и сам «Дар», и программа такую версию записывает — первый в ней раньше, карточка
        называет самоцвет. Дальше путь растёт и от него."""
        self.open()
        geo = dict(self.tree, loose=[r for r in self.app.loose() if not r.get('asc')])
        self.put(DUELIST)
        self.put(DUELIST, self.path(GROVE) + [AUTUMN])
        got = self.press(BOON)
        self.assertEqual((got['now'][-1], sorted(self.tree['needs'][BOON])), (BOON, sorted([AUTUMN, SPRING])))
        self.assertLess(got['now'].index(AUTUMN), got['now'].index(SPRING))
        self.assertTrue(any(x.startswith('узлов без пути: 1 — нужно: самоцвет «Управляемый метаморфоз (Controlled Metamorphosis)»') for x in got['sums']), got['sums'])
        taken, near = set(got['now']), self.tree['near']
        past = next(n for n in sorted(near[AUTUMN]) if n not in taken and n not in self.tree['needs']
                    and not any(taken & set(near[x]) for x in near[n] if x != AUTUMN))      # с другой стороны к нему не ближе
        self.assertEqual(self.path(past), [past])
        for now in (got['now'], self.press(past)['now']):
            problems = []
            treeplan._nodes('Zz', [{'id': x} for x in now], geo, problems)
            self.assertEqual((problems, treeplan.locked(now, self.tree)), ([], {}))
        self.assertEqual(self.press(AUTUMN)['now'], [x for x in got['now'] if x not in (AUTUMN, BOON)])

    def test_the_second_jewel_sits_where_the_first_let_it(self):
        """«Закалённую чашу» взяли без пути из единственного гнезда. Другое гнездо без пути даёт только «Управляемый метаморфоз (Controlled
        Metamorphosis)», и ему нужно первое: «Из ничего (From Nothing)» сядет во второе. Поэтому в версии второе гнездо стоит раньше «Чаши». Сняли
        его — «Чаша» остаётся: первое снова свободно."""
        self.open()
        self.put(DUELIST)
        own = self.path(NEST) + [CHALICE]
        self.put(DUELIST, own)
        self.assertGreater(len(self.press(FOREST)['now']), len(own) + 1)
        got = self.js('MAP.bare()')
        self.assertEqual(got['now'], own[:-1] + [FOREST, CHALICE])
        said = next(x for x in got['sums'] if x.startswith('узлов без пути: 2 — нужно: '))
        self.assertEqual([x in said for x in ('(From Nothing)', '(Controlled Metamorphosis)', ' или ')], [True, True, False])
        problems = []
        treeplan._nodes('Zz', [{'id': x} for x in got['now']], dict(self.tree, loose=[r for r in self.app.loose() if not r.get('asc')]), problems)
        self.assertEqual(problems, [])
        self.assertEqual(self.press(FOREST)['now'], own)

    def test_the_path_to_a_needed_node_is_given_back(self):
        """«Дар Вириди (Viridi's Boon)» взят, к обоим нужным ему узлам шёл свой путь. Путь к одному сняли: в игре этот узел держится через сам «Дар» —
        уходит только снятое. Программа версию записывает; карточка говорит, после чего игра даёт «Дар», пока прежняя версия плана не покажет,
        что он уже взят. «Дерево героя» таких узлов не теряет, а нужный узел, снятый сам, «Дар» уносит."""
        self.open()
        self.put(DUELIST)
        whole, todo = self.press(BOON)['now'], lambda got: [x for x in got['card'] if 'без атрибута' not in x]        # noqa: E731
        self.fits(whole)
        own = {x: self.tree['near'][x] & set(whole) - {BOON} for x in (AUTUMN, SPRING)}
        self.assertEqual({len(v) for v in own.values()}, {1})                       # у каждого своя дорога
        back = next(x for x in (AUTUMN, SPRING) if {AUTUMN, SPRING, BOON} <= self.linked(whole, own[x]))
        tip, got = self.tip(*own[back])[1], self.press(*own[back])
        self.assertEqual(set(got['now']), self.linked(whole, own[back]))
        self.assertLessEqual({AUTUMN, SPRING, BOON}, set(got['now']))
        self.assertIn('нажать — убрать', tip)
        problems = []
        treeplan._nodes('Zz', [{'id': x} for x in got['now']], self.tree, problems)
        self.assertEqual((problems, treeplan.locked(got['now'], self.tree)), ([], {BOON: [back]}))
        self.assertEqual(todo(got), ['узел «%s» игра даёт взять только после «%s»' % (self.name(BOON), self.name(back))])
        self.assertEqual(todo(self.js('MAP.before(%s)' % J(whole))), [])
        self.assertEqual(set(self.js('MAP.hero(%s)' % J(got['now'][::-1]))['now']), set(got['now']))
        self.assertNotIn(BOON, self.press(back)['now'])

    def linked(self, ids, gone=()):
        """Узлы ids без gone, которые со стартом Дуэлянта соединены: столько игра и оставляет."""
        ids, out, queue = set(ids) - set(gone), set(), [self.tree['classes']['Duelist']['start']]
        while queue:
            new = self.tree['near'][queue.pop()] & ids - out
            out |= new
            queue += new
        return out

    def test_a_version_written_before_is_edited_as_it_was(self):
        """Версия, где узел с условием уже стоит без нужных ему: карточка говорит, после каких его даёт игра; правка в другом месте его не снимает и
        порядок остальных не меняет, а взятые нужные узлы ставят его на место."""
        self.open()
        self.put(DUELIST)
        roads = {n: self.path(n) for n in ITS + ['duelist35']}
        gate = next(n for n in ITS if self.tree['near'][n] & {RENEGADE})            # сосед: через него к узлу подошли
        old = roads[gate] + [RENEGADE]
        lack = [n for n in self.tree['needs'][RENEGADE] if n != gate]
        said = 'узел «%s» игра даёт взять только после %s' % (self.name(RENEGADE), ', '.join('«%s»' % self.name(x) for x in lack))
        card = lambda got: [x for x in got['card'] if 'без атрибута' not in x]        # какой атрибут взяли «Характеристики», тесту всё равно     # noqa: E731
        self.assertEqual(card(self.put(DUELIST, old)), [said])
        more = self.press('duelist35')
        self.assertEqual((more['now'][:len(old)], more['now'][-1], card(more)), (old, 'duelist35', [said]))
        self.assertEqual(self.press('duelist35')['now'], more['now'][:-1])
        for x in lack:
            got = self.press(x)
        self.assertEqual(card(got), [])
        self.assertEqual(set(old) - set(got['now']), set())
        self.fits(got['now'])

    def test_a_locked_node_of_the_ascendancy(self):
        """«Священное единство (Sacred Unity)» Ходящей среди духов стоит у самого старта и очка не стоит, а игра даёт его после трёх узлов духов."""
        self.open()
        self.put(WALKER, kind='ascendancy')
        need = 'Требуется %s' % ', '.join('«%s»' % self.name(x) for x in self.unity['needs'][UNITY])
        got = self.press(UNITY)
        self.assertEqual((got['now'], got['msg'], self.tip(UNITY)), ([], need, [need, '']))
        for x in SPIRITS + [UNITY]:
            got = self.press(x)
        self.assertEqual(got['now'][-1], UNITY)
        self.assertEqual(treeplan.locked(got['now'], self.unity), {})
        self.assertNotIn(UNITY, self.press(SPIRITS[1])['now'])

    def test_giants_blood_and_the_weapon(self):
        """«Кровь гиганта (Giant's Blood)» утраивает требования боевого оружия: это говорят карточка версии и замечание — с шага, где узел точно
        взят."""
        self.open()
        self.js('MAP.arm(%s, %s)' % (J({'class': 'Warrior', 'ascendancy': 'Titan'}), J('Освинцованный молот (Leaden Greathammer)')))
        self.press('passive_keystone_giants_blood')
        self.until('MAP.lines().card.includes("требования боевого оружия ×3")', 'карточка версии об утроении молчит')
        got = self.js('MAP.lines()')
        self.assertRegex('|'.join(got['said']), '^с шага «[^»]+» — Сила: нужно 180, есть [0-9]+ — не хватает [0-9]+$')

    def test_the_condition_in_other_languages(self):
        """Условие — фраза клиента на языке страницы, названия узлов и восхождения — тоже его, кавычки — языка."""
        for lang, text in (('en', 'Requires “%s” (Oracle)'), ('de', 'Erfordert „%s“ (Orakel)')):
            with self.subTest(lang):
                self.open(lang)
                said = text % (gamedata.names_pack(self.app.catalog, lang) or {'nodes': {}})['nodes'].get(UNSEEN, 'The Unseen Path')
                far = next(n for n, need in self.tree['needs'].items() if need == [UNSEEN])
                self.put(DUELIST)
                self.js('MAP.tip(%s)' % J(far))
                self.until('document.querySelector("#minfo .mc").textContent === %s' % J(said), 'условие не то: %s' % self.tip(far))


if __name__ == '__main__':
    unittest.main()
