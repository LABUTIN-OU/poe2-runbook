# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""«Выживаемость героя» одним блоком в окне F2 (cxLines в static/index.html): её строка — заголовок, под ней, в той же рамке, —
статы, из которых сложен процент, со своими числами. Страница настоящая, Chrome без окна; строки — те, что пишет herostats.

Запуск: python -X utf8 -m unittest planner.test_survivalbox"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import herostats  # noqa: E402
import test_page_ready as pages  # noqa: E402

WHOLE = herostats.SURVIVAL
# строки списка, как их нарисовала страница: у каждой — в блоке ли она, имя, числа, разница, обведена ли и цвет разницы;
# рядом — сколько блоков, обведён ли блок и та же строка сама по себе (cxLine) — числа у неё те же
DRAWN = """(([lines, dec]) => {
  const put = html => { const e = document.createElement('div'); e.innerHTML = html; return e; }, text = (row, sel) => row.querySelector(sel).textContent;
  const seen = row => [text(row, '.pname'), text(row, '.cx-h'), text(row, '.cx-d')], box = put(cxLines(lines, dec)), boxes = [...box.querySelectorAll('.cx-box')];
  return {rows: [...box.querySelectorAll('.pline')].map(row => ({part: !!row.closest('.cx-parts'), head: !!row.closest('.cx-box') && !row.closest('.cx-parts'), seen: seen(row),
            dec: row.classList.contains('cx-dec'), tone: ['cx-pu', 'cx-pd', 'c-up', 'c-dn', 'cx-q'].filter(c => row.classList.contains(c)).join(' ')})),
          alone: lines.map(ln => seen(put(cxLine(ln)))), boxes: boxes.map(b => b.className)};
})(%s)"""

# те же строки на самой странице, где у них есть вид: имя, стрелка перед ним, того же ли она цвета, что разница у края, где начинается
# название и сколько до него от стрелки
SIGNS = """(([lines, dec]) => {
  const box = document.createElement('div');
  box.className = 'cxp';
  box.innerHTML = '<div class="plist cmp">' + cxLines(lines, dec) + '</div>';
  document.body.append(box);
  const got = [...box.querySelectorAll('.pline')].map(row => {
    const sign = getComputedStyle(row, '::before'), name = row.querySelector('.pname'), text = document.createRange();
    text.selectNodeContents(name);
    const at = text.getBoundingClientRect().left - row.getBoundingClientRect().left, on = sign.content !== 'none';
    return {name: name.textContent, sign: on ? sign.content.replace(/"/g, '') : '', same: !on || sign.color === getComputedStyle(row.querySelector('.cx-d')).color,
            at: Math.round(at), left: on ? parseFloat(sign.left) : null, gap: on ? at - parseFloat(sign.left) - parseFloat(sign.width) : null,
            high: row.getBoundingClientRect().height};
  });
  box.remove();
  return got;
})(%s)"""


def line(sid, short, a, b, unit='', **kw):
    return dict({'id': sid, 'short': short, 'name': short, 'now': 0, 'new': 0, 'hero': a, 'heroNew': b, 'unit': unit, 'delta': (b > a) - (b < a), 'minor': False,
                 'cls': 'grow', 'group': 'sum', 'cap': None}, **kw)


def part(*a, **kw):
    return line(*a, **dict({'firm': True, 'minor': True}, **kw))


def whole(now, new, rel, **kw):
    """Строка всей живучести: числа — программы, разница — процентом."""
    return dict({'id': WHOLE, 'short': 'Выживаемость героя', 'name': 'Выживаемость героя', 'now': now, 'new': new, 'rel': rel, 'unit': '', 'cap': None, 'arm': True,
                 'delta': (rel > 0) - (rel < 0), 'minor': False, 'cls': 'grow', 'group': 'sum'}, **kw)


SPEED = line('speed', 'Скорость', 30, 35, '%')
LIFE, EVASION = part('life', 'Здоровье', 1480, 1595), part('evasion', 'Уклонение', 9150, 8420)
COLD = part('res_cold', 'Холод', 44, 75, '%', limit=75)


class SurvivalBoxTest(pages.Pages):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tab.call('Page.navigate', url='http://127.0.0.1:%d/' % cls.port)

    def drawn(self, lines, dec=None, how=DRAWN):
        end = 200
        while not self.tab.js("typeof cxLines === 'function' && document.readyState === 'complete'"):
            self.tab.pump(0.05)
            end -= 1
            self.assertTrue(end, 'страница не открылась')
        return self.tab.js(how % json.dumps([lines, dec], ensure_ascii=False))

    def test_the_parts_stand_inside(self):
        """Заголовок — живучесть, под ним её части; остальные строки — вне блока и на своих местах. Числа у каждой строки те же, что без блока."""
        mana = line('mana', 'Мана', 700, 690)
        lines = [SPEED, whole(4180, 4430, 6), LIFE, EVASION, COLD, mana]
        got = self.drawn(lines, WHOLE)
        self.assertEqual([(r['seen'][0], r['head'], r['part']) for r in got['rows']], [
            ('Скорость', False, False), ('Выживаемость героя', True, False), ('Здоровье', False, True), ('Уклонение', False, True), ('Холод', False, True), ('Мана', False, False)])
        self.assertEqual([r['seen'] for r in got['rows']], got['alone'])
        self.assertEqual(got['rows'][4]['seen'], ['Холод', '44 → 75%из 75', '+31'])
        self.assertEqual(got['boxes'], ['cx-box c-up cx-dec'])

    def test_a_part_has_no_color_of_the_answer(self):
        """Цвет ответа — у заголовка; у части цветом только разница: больше или меньше. Стат, что не изменился или сверх предела, — без цвета."""
        same, over = part('es', 'Энергощит', 90, 90), part('res_fire', 'Огонь', 118, 141, '%', limit=75, cls='over')
        got = self.drawn([whole(4180, 3720, -11), LIFE, EVASION, same, over], WHOLE)
        self.assertEqual([r['tone'] for r in got['rows']], ['c-dn', 'cx-pu cx-q', 'cx-pd cx-q', 'cx-q', ''])
        self.assertEqual(got['boxes'], ['cx-box c-dn cx-dec'])

    def test_a_part_shows_its_side_by_the_name(self):
        """Сторона части видна у названия: ▲ — живучести в плюс, ▼ — в минус, цвет — как у разницы. Не изменилась, сверх предела, заголовок
        и строка вне блока — без стрелки. Стоит стрелка правее названия в заголовке, название — за ней; без стрелки названия на том же месте."""
        same, over = part('es', 'Энергощит', 90, 90), part('res_fire', 'Огонь', 118, 141, '%', limit=75, cls='over')
        got = self.drawn([SPEED, whole(4180, 3720, -11), LIFE, EVASION, same, over], WHOLE, SIGNS)
        self.assertEqual([(r['name'], r['sign']) for r in got[:4]] + [(r['name'][:9], r['sign']) for r in got[4:]], [
            ('Скорость', ''), ('Выживаемость героя', ''), ('Здоровье', '▲'), ('Уклонение', '▼'), ('Энергощит', ''), ('Огоньсвер', '')])
        self.assertTrue(all(r['same'] for r in got), got)
        self.assertEqual((len({r['at'] for r in got[2:]}), len({r['high'] for r in got[2:]})), (1, 1), got)
        self.assertGreater(min(r['gap'] for r in got[2:4]), 2, got)
        self.assertGreater(min(r['left'] for r in got[2:4]), got[1]['at'] + 8, got)

    def test_lines_about_the_blow_stand_with_the_parts(self):
        """Строка вещи об ударе по герою («33% шанс избежать снаряда») — в том же блоке за статами: словами игры и своей долей, стрелка — как у них.
        Статов нет — блок держится на ней одной."""
        of = [{'text': '33% шанс избежать снаряда', 'up': False, 'rel': -5}]
        got = self.drawn([whole(4180, 3720, -11, of=of), LIFE], WHOLE)
        self.assertEqual([(r['seen'], r['part'], r['tone']) for r in got['rows'][1:]],
                         [(['Здоровье', '1480 → 1595', '+115'], True, 'cx-pu cx-q'), (['33% шанс избежать снаряда', '', '−5%'], True, 'cx-pd cx-q')])
        got = self.drawn([whole(4180, 3970, -5, of=of)], WHOLE)
        self.assertEqual((got['boxes'], [r['seen'][0] for r in got['rows']]), (['cx-box c-dn cx-dec'], ['Выживаемость героя', '33% шанс избежать снаряда']))

    def test_a_sure_step_is_no_try(self):
        """Исход «попробовать» известен точно — слово «УЛУЧШИТЬ» и ни одного процента рядом; обычная удача — «ПОПРОБОВАТЬ» с шансом."""
        self.drawn([])
        block = "(a => { const e = document.createElement('div'); e.innerHTML = cxBlock({name: 'Пояс', base: 'Пояс'}, a, a, {})[0]; return e.querySelector('.cpv').textContent; })(%s)"
        for more, want in (({'sure': True, 'oddsText': '100%'}, 'УЛУЧШИТЬ'), ({'oddsText': '40%'}, 'ПОПРОБОВАТЬ40%')):
            with self.subTest(want=want):
                self.assertEqual(self.tab.js(block % json.dumps(dict({'kind': 'try', 'why': 'x'}, **more))), want)

    def test_what_decided_is_outlined(self):
        """Обведено то, что решило: весь блок, часть внутри него или строка рядом."""
        for dec, box, rows in ((WHOLE, 'cx-box c-up cx-dec', []), ('life', 'cx-box c-up', ['Здоровье']), ('speed', 'cx-box c-up', ['Скорость']), (None, 'cx-box c-up', [])):
            with self.subTest(dec=dec):
                got = self.drawn([SPEED, whole(4180, 4430, 6), LIFE, COLD], dec)
                self.assertEqual((got['boxes'], [r['seen'][0] for r in got['rows'] if r['dec']]), ([box], rows))

    def test_no_box_without_parts(self):
        """Живучесть меняет одна строка об ударе — частей нет, и строка стоит сама; без живучести строки — как были."""
        for lines, dec, rows in (([SPEED, whole(4180, 5010, 20)], WHOLE, ['Выживаемость героя']), ([SPEED, LIFE], 'speed', ['Скорость'])):
            with self.subTest(dec=dec):
                got = self.drawn(lines, dec)
                self.assertEqual((got['boxes'], [r['seen'] for r in got['rows']], [r['seen'][0] for r in got['rows'] if r['dec']]), ([], got['alone'], rows))

    def test_a_small_change_is_quiet(self):
        """Живучесть почти та же — рамка серая, как строка."""
        self.assertEqual(self.drawn([whole(4180, 4196, 0.4, minor=True), LIFE], None)['boxes'], ['cx-box'])


if __name__ == '__main__':
    unittest.main()
