# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Кусок карты в окне новых очков дерева (mapFocus в static/index.html). Узлы, которые брать дальше, бывают в разных
концах дерева, а карта в окне маленькая и мельче своего предела не бывает: середина кадра приходилась между узлами, и на
карте не было ни одного из них. Кадр держит первый узел и столько следующих, сколько с ним помещается; когда очки
потрачены — последний взятый. Страница и сервер настоящие, Chrome без окна.

Запуск: python -X utf8 -m unittest planner.test_mapframe"""
import itertools
import json
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hostile_pages as hp  # noqa: E402
import test_page_ready as pages  # noqa: E402

# что в кадре карты окна очков: nums — номера, now — узлы, которые брать, have — взятые (названиями); rows — сколько строк в окне
FRAME = """(() => {
  const s = document.querySelector('#pts .ptm svg');
  if (!s) return null;
  const W = +s.getAttribute('width'), H = +s.getAttribute('height'), n = (e, k) => +e.getAttribute(k);
  const inside = (x, y, r) => x - r >= 0 && y - r >= 0 && x + r <= W && y + r <= H;
  const at = c => [...s.querySelectorAll('circle.mn.' + c)].filter(e => inside(n(e, 'cx'), n(e, 'cy'), n(e, 'r')))
    .map(e => e.querySelector('title').textContent.split('\\n')[0]).sort();
  const nums = [...s.querySelectorAll('.mnum')].filter(e => inside(n(e, 'x'), n(e, 'y'), 6)).map(e => +e.textContent).sort();
  return {nums, now: at('now'), have: at('have'), rows: document.querySelectorAll('#pts .ptn').length};
})()"""


class MapFrameTest(pages.Pages):
    gains = itertools.count(1000)       # время очков: у каждого окна своё — закрытое однажды само не откроется

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        geo = json.loads((hp.HERE / 'static' / 'tree.json').read_text(encoding='utf-8'))
        nodes, near = geo['nodes'], {}
        for e in geo['edges']:
            near.setdefault(e[0], []).append(e[1])
            near.setdefault(e[1], []).append(e[0])
        hidden = set(geo['hidden'])
        plain = [i for i, n in enumerate(nodes) if n[3] in (0, 1) and n[0] not in hidden and near.get(i)]
        side = sorted(plain, key=lambda i: nodes[i][1])
        cls.west, cls.east = nodes[side[0]][0], nodes[side[-1]][0]                         # два конца дерева
        beside = next(j for j in near[side[0]] if j in plain)
        cls.beside, cls.next = nodes[beside][0], nodes[next(j for j in near[beside] if j != side[0])][0]    # соседи западного

    def state(self, plan, free, have=(), at=None):
        """Состояние программы, у которого в дереве: по плану — узлы plan, взяты have, свободно free очков, пришли они в at."""
        with self.app.cond:
            state = json.loads(self.app.view_json('ru'))
        nodes = [{'id': nid, 'name': 'Узел %d' % i, 'kind': 'small'} for i, nid in enumerate(plan, 1)]
        state['tree'].update(plan=nodes, have=list(have), free=free, now=True, gainAt=at or next(self.gains), held=[], skip=[], anoint=[])
        return json.dumps(state)

    def frame(self, ready):
        end = time.time() + 60
        while True:
            got = self.tab.js(FRAME)
            if got and ready(got):
                return got
            if time.time() > end:
                self.fail('окно очков не дождалось своей карты: %s' % got)
            self.tab.pump(0.05)

    def opened(self, *plan):
        """Окно очков героя, которому дальше по плану брать plan, а очков у него — по числу узлов."""
        with mock.patch.object(self.app, 'view_json', lambda lang, said=self.state(plan, len(plan)): said):
            self.tab.call('Page.navigate', url='http://127.0.0.1:%d/?ov=tree' % self.port)
            return self.frame(lambda f: f['rows'] == len(plan))

    def test_what_is_next_is_on_the_map(self):
        """Первый узел на карте всегда, следующие — сколько помещается."""
        self.door.close()
        self.door.opened.set()
        for plan, nums in (((self.west, self.beside, self.next), [1, 2, 3]),        # рядом — видны все
                           ((self.west, self.east), [1]),                           # второй — на другом конце
                           ((self.west, self.east, self.beside), [1, 3]),
                           ((self.west, self.beside, self.east), [1, 2])):
            with self.subTest(plan=plan):
                got = self.opened(*plan)
                self.assertEqual((got['nums'], got['now']), (nums, ['Узел %d' % i for i in nums]))

    def test_what_was_taken_last_is_on_the_map(self):
        """Очки потрачены: карта держит последний взятый узел, номеров на ней нет."""
        self.door.close()
        self.door.opened.set()
        plan, at = (self.west, self.east), next(self.gains)
        now = [self.state(plan, 2, at=at)]
        with mock.patch.object(self.app, 'view_json', lambda lang: now[0]):
            self.tab.call('Page.navigate', url='http://127.0.0.1:%d/?ov=tree' % self.port)
            self.assertEqual(self.frame(lambda f: f['rows'] == 2)['nums'], [1])
            now[0] = self.state(plan, 0, have=(self.east, self.west), at=at)
            with self.app.cond:
                self.app._bump()
            got = self.frame(lambda f: not f['now'])
        self.assertEqual((got['nums'], got['have']), ([], ['Узел 1']))


if __name__ == '__main__':
    unittest.main()
