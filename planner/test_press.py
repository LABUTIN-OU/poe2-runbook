# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Щелчок не пропадает, когда страница перерисовывается сама (HAND в static/pick.html; слово автора 25.12.2026: «Исправить»).

Браузер засчитывает щелчок, только если кнопку мыши нажали и отпустили на одном и том же элементе, а перерисовка ставит на
его место новый. Поэтому перерисовка, которую страница начинает сама — после правки, по ответу программы, по времени, — ждёт,
пока кнопку отпустят или закроют открытый список, и не застревает, если отпускания страница не увидела.

Здесь: само правило в настоящем браузере; «Игра» и «Редактор» с настоящей программой; и по тексту страниц — что ничего не
рисует само, не спросив руку. Кнопку мыши нажимает и отпускает тест, часы страницы стоят, пока он их не переведёт: занятая
машина его не роняет.

И соседние беды той же перерисовки. Курсор клавиатуры остаётся на месте на всех страницах (CURSOR в static/pick.html), а выбор, сделанный
в списке клавишами, страница принимает один раз и последним значением (KEYED там же). «Редактор»: нажатие, пришедшее раньше новой
страницы, — о своей строке, а не о соседней (renumber в admin.html).

Запуск: python -m unittest planner.test_press
"""
import json
import os
import re
import sys
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core  # noqa: E402
import hostile_pages as hp  # noqa: E402
import itemtext  # noqa: E402
from test_page_ready import Pages  # noqa: E402

STATIC = Path(__file__).resolve().parent / 'static'
J = json.dumps


def page(name):
    """Страница строками, без слов программиста («// …»)."""
    text = (STATIC / name).read_text(encoding='utf-8').replace('\r\n', '\n')
    return [re.sub(r'(^|\s)//.*$', '', line) for line in text.split('\n')]


class SelfDrawTest(unittest.TestCase):
    """Кто рисует страницу сам — спрашивает HAND."""
    # рисует без спроса — почему можно
    MAY = {
        'load': 'страница ещё открывается: нажимать не на что',
        'startPage': 'страница ещё открывается: нажимать не на что',
        'leaveTo': 'вопрос встаёт поверх страницы, под ним ничего не меняется',
        'ovRender': 'окна поверх игры: своей мыши у них нет, нажимает программа (ovClick)',
        'tick': 'время раз в секунду: на плитки времени не нажимают',
        'bzMvPaint': 'ролик удара и полоса под ним: строки ударов, на которые нажимают, остаются',
        'bzMvTick': 'ролик удара: то же',
    }
    ALSO = {'PICK.paint'}       # рисует, хотя по тексту страницы этого не видно: выдача под полем (pick.html)
    WRITES = re.compile(r"\.(?:innerHTML|outerHTML) = |insertAdjacentHTML\(|replaceWith\(|replaceChildren\(|\.append\(|\.textContent = ''|\.remove\(\)")
    STARTS = re.compile(r"\.then\(|\.catch\(|setTimeout\(|setInterval\(|requestAnimationFrame\(|\.on(?:message|error) = |"
                        r"addEventListener\('(?:focus|visibilitychange|storage|message|ended|error)'")

    @staticmethod
    def asked(text):
        """Текст без того, что стоит под HAND.free(…): оно подождёт."""
        while True:
            m = re.search(r'HAND\.free\(', text)
            if not m:
                return text
            depth, k = 1, m.end()
            while k < len(text) and depth:
                depth += {'(': 1, ')': -1}.get(text[k], 0)
                k += 1
            text = text[:m.start()] + text[k:]

    @staticmethod
    def owner(lines, i):
        """Имя функции, внутри которой стоит строка i."""
        depth = len(lines[i]) - len(lines[i].lstrip())
        for line in reversed(lines[:i]):
            if line.strip() and len(line) - len(line.lstrip()) < depth:
                depth = len(line) - len(line.lstrip())
                m = re.match(r'\s*(?:async )?function (\w+)\(', line) or re.match(r'\s*(?:const|let) (\w+) = .*=> \{$', line)
                if m:
                    return m.group(1)
        return 'разметка на месте'

    @staticmethod
    def functions(lines):
        """{имя функции страницы: её текст}."""
        out = {}
        for i, line in enumerate(lines):
            m = re.match(r'(?:async )?function (\w+)\(', line) or re.match(r'(?:const|let) (\w+) = (?:async )?(?:\([^)]*\)|\w+) =>', line)
            if m:
                last = i if re.search(r'[;}]\s*$', line) else next((k for k in range(i + 1, len(lines)) if re.match(r'\}|.*;\s*$', lines[k])
                                                                    and not lines[k].startswith(' ')), i)
                out[m.group(1)] = '\n'.join(lines[i:last + 1])
        return out

    def test_who_rebuilds_the_page_tells_the_cursor(self):
        """Страницу собирают заново — сперва CURSOR.before(): место с курсором ушло за край экрана — страница идёт за ним."""
        for name, n in (('index.html', 3), ('admin.html', 1)):
            draws = re.findall(r"if \(HAND\.busy\((?:redraw|draw|render)\)\) return;\n((?:.*\n){12})", '\n'.join(page(name)))
            self.assertEqual((len(draws), [x for x in draws if 'CURSOR.before(' not in x]), (n, []), name)

    def loose(self, lines):
        """[(номер строки, кто рисует)] — дела, которые страница делает сама (ответ программы, время, фокус окна) и в которых
        рисует, не спросив руку."""
        body = self.functions(lines)
        waits = {n for n, t in body.items() if 'HAND.busy(' in '\n'.join(t.split('\n')[:6])}
        draws = self.ALSO | {n for n, t in body.items() if n not in waits and self.WRITES.search(self.asked(t))}
        call = lambda names, text: {n for n in names if re.search(r"(?<![\w.'])%s\(|[(,] ?%s[),]" % (re.escape(n), re.escape(n)), text)}     # noqa: E731
        while True:
            more = {n for n, t in body.items() if n not in waits | draws and call(draws, self.asked(t.partition('(')[2]))}
            if not more:
                break
            draws |= more
        out = []
        for i, line in enumerate(lines):
            m = self.STARTS.search(line)
            if not m:
                continue
            depth, text = len(line) - len(line.lstrip()), line[m.start():]
            if re.search(r'[{(]\s*$', line):
                last = next((k for k in range(i + 1, len(lines)) if lines[k].strip() and len(lines[k]) - len(lines[k].lstrip()) <= depth), i)
                text += '\n' + '\n'.join(lines[i + 1:last + 1])
            text = self.asked(text)
            out += [(i + 1, n) for n in sorted(call(draws, text)) + ([self.owner(lines, i)] if self.WRITES.search(text) else [])]
        return waits, out

    def test_every_page_asks_before_it_draws(self):
        for name, need in (('admin.html', {'render', 'ctxBar', 'ctxPaint'}), ('index.html', {'render', 'ctxBar', 'ctxPaint'})):
            with self.subTest(name):
                waits, loose = self.loose(page(name))
                self.assertLessEqual(need, waits)
                self.assertEqual([x for x in loose if x[1] not in self.MAY], [],
                                 'страница рисует сама, а кнопка мыши может быть нажата: HAND.free(…) или HAND.busy(…) первой строкой рисующего')

    def test_review_and_craft_ask_too(self):
        """У «Разбора» и «Крафта» рисует своя draw внутри их страниц."""
        text = '\n'.join(page('index.html'))
        draws = re.findall(r'(?m)^  function draw\(\) \{\n(.*)$', text)
        self.assertEqual([x.strip() for x in draws], ['if (HAND.busy(draw)) return;'] * 2)

    def test_the_answer_of_the_check_leaves_the_typed_text(self):
        """Ответ проверки приходит, когда уже печатают: вкладку с полем он не собирает заново (render), а ждёт, пока из поля уйдут
        (calm). На «Умениях» так пропадало набранное, когда предмет дал плану новое умение (25.12.2026)."""
        said = self.functions(page('admin.html'))['queueCheck']
        self.assertIn("if (tab === 'gems') calm();", said)
        self.assertNotIn('render(', said)

    def test_what_draws_past_the_hand_is_found(self):
        """Проверка видит то, что ищет: и прямую разметку, и рисующего через другого, и дело на несколько строк."""
        lines = '''function paint() { box.innerHTML = text(); }
function show() {
  paint();
}
function calm() {
  if (HAND.busy(calm)) return;
  paint();
}
fetch(url).then(d => { D = d; show(); });
fetch(url).then(d => { D = d; HAND.free(show); calm(); });
setTimeout(() => {
  box.innerHTML = '';
}, 50);
setInterval(paint, 1000);
box.addEventListener('click', () => show());
function ask() {
  return fetch(url)
    .then(calm)
    .catch(() => { box.textContent = ''; });
}'''.split('\n')
        self.assertEqual(self.loose(lines), ({'calm'}, [(9, 'show'), (11, 'разметка на месте'), (14, 'paint'), (19, 'ask')]))


class Hand(Pages):
    """Вкладка, на которой тест сам нажимает и отпускает кнопку мыши."""
    WAIT = 60       # дольше стольких секунд ждать нечего: страница не ответит

    def setUp(self):
        super().setUp()
        self.door.close()
        self.addCleanup(self.leave)

    def js(self, text):
        return self.tab.js(text)

    def until(self, text, why):
        """Ждать, пока выражение страницы не станет верным; не дождались — why."""
        end = time.monotonic() + self.WAIT
        while time.monotonic() < end:
            try:
                got = self.js('!!(%s)' % text)      # сам элемент страница не отдаёт
            except RuntimeError:
                got = None                  # страница ещё открывается
            if got:
                return got
            time.sleep(0.05)
        self.fail('%s: %s' % (why, text))

    def leave(self):
        """Уйти на пустую страницу. Несохранённое — «Отменить правки»: иначе браузер спросил бы, уходить ли."""
        self.js('(b => { if (b && !b.disabled) b.click(); })(document.getElementById("reset"))')
        self.tab.call('Page.navigate', url='about:blank')
        self.until('location.href === "about:blank" && document.readyState === "complete"', 'пустая страница не открылась')

    def mouse(self, kind, at, buttons, **kw):
        self.tab.call('Input.dispatchMouseEvent', type=kind, x=at[0], y=at[1], buttons=buttons, **kw)

    def at(self, el):
        """Середина элемента, который теперь на экране; он — window.__el."""
        got = self.js('(() => { const el = window.__el = %s; if (!el) return "нет элемента"; el.scrollIntoView({block: "center"}); '
                      'const b = el.getBoundingClientRect(), at = [b.left + b.width / 2, b.top + b.height / 2]; '
                      'const top = document.elementFromPoint(...at); '
                      'return el.contains(top) ? at : "закрыт другим: " + (top && top.outerHTML.slice(0, 80)); })()' % el)
        self.assertIsInstance(got, list, '%s: %s' % (got, el))
        return got

    def press(self, el):
        at = self.at(el)
        self.mouse('mouseMoved', at, 0)
        self.mouse('mousePressed', at, 1, button='left', clickCount=1)
        return at

    def release(self, at):
        self.mouse('mouseReleased', at, 0, button='left', clickCount=1)

    def key(self, name, code, **kw):
        for kind in ('keyDown', 'keyUp'):
            self.tab.call('Input.dispatchKeyEvent', type=kind, key=name, code=name, windowsVirtualKeyCode=code, **kw)


# часы страницы стоят, пока их не переведёт тест
CLOCK = 'window.shift = 0, (at => { Date.now = () => at + window.shift; })(Date.now())'


class HandTest(Hand):
    """Само правило: пустая страница с кнопкой, полем и списком. draw() ставит на место кнопки новую и пишет в log, что рисовала."""
    STUB = '''(() => { %s;
      document.body.innerHTML = '<div id="box"></div><input id="f"><select id="s"><option>1</option><option>2</option></select>';
      const button = '<button id="b" style="width:200px;height:60px">Щелчок</button>';
      window.log = []; window.state = 0;
      window.draw = () => { document.getElementById('box').innerHTML = button; log.push('рисую ' + state); };
      draw(); log.length = 0;
      document.addEventListener('click', e => log.push('щелчок: ' + e.target.id)); %s
      window.HAND = %s; window.drawn = () => log.some(x => x.startsWith('рисую')); return 1; })()'''
    B = 'document.getElementById("b")'

    def stub(self, before=''):
        text = '\n'.join(page('pick.html'))
        hand = re.search(r'(?ms)^const HAND = (\(\(\) => \{\n.*?^\}\)\(\));$', text).group(1)
        self.leave()
        self.js(self.STUB % (CLOCK, before, hand))

    def test_page_waits_for_the_click(self):
        """Кнопка нажата — перерисовки ждут; отпущена — сперва щелчок, потом страница: один раз и с последним, что пришло."""
        self.stub()
        at = self.press(self.B)
        self.assertEqual(self.js('[1, 2, 3].map(n => { state = n; return HAND.busy(draw); })'), [True] * 3)
        self.assertEqual(self.js('[__el.isConnected, log]'), [True, []])
        self.release(at)
        self.until('drawn()', 'страница не собралась после щелчка')
        self.assertEqual(self.js('log'), ['щелчок: b', 'рисую 3'])

    def test_free_hand_does_not_wait(self):
        self.stub()
        self.assertEqual(self.js('(HAND.free(draw), log)'), ['рисую 0'])
        self.assertFalse(self.js('HAND.busy(draw)'))
        self.release(self.press(self.B))
        self.assertEqual(self.js('(log.length = 0, HAND.free(draw), log)'), ['рисую 0'])

    def test_what_was_drawn_is_not_drawn_again(self):
        """Кнопку отпустили, и программа ответила раньше, чем дождалась отложенная перерисовка: второй раз рисовать нечего."""
        self.stub()
        at = self.press(self.B)
        self.js('HAND.free(draw)')
        self.assertEqual(self.js("""new Promise(done => addEventListener('mouseup', () => {
          state = 1; HAND.free(draw); setTimeout(() => setTimeout(() => done(log.filter(x => x.startsWith('рисую'))), 0), 0); }))
          .then(x => { window.got = x; }), 0"""), 0)
        self.release(at)
        self.until('window.got', 'кнопку отпустили, а страница не собралась')
        self.assertEqual(self.js('got'), ['рисую 1'])

    def test_button_released_elsewhere(self):
        """Кнопку отпустили там, где странице не видно: окно не в фокусе, нажатие отменено, мышь вернулась без кнопки."""
        for way, deed in (('окно не в фокусе', lambda at: self.js('dispatchEvent(new Event("blur"))')),
                          ('нажатие отменено', lambda at: self.js('document.body.dispatchEvent(new PointerEvent("pointercancel", {bubbles: true}))')),
                          ('мышь вернулась без кнопки', lambda at: self.mouse('mouseMoved', [at[0] + 5, at[1] + 5], 0))):
            with self.subTest(way):
                self.stub()
                at = self.press(self.B)
                self.js('HAND.free(draw)')
                self.assertFalse(self.js('drawn()'))
                deed(at)
                self.until('drawn()', way + ', а страница стоит')
                self.release(at)

    def test_silence_ends_the_wait(self):
        """Ни отпускания, ни мыши: через 5 секунд молчания страница рисует. Мышь с нажатой кнопкой — не молчание."""
        self.stub()
        at = self.press(self.B)
        self.js('HAND.free(draw)')
        for step in (1, 2, 3):
            self.js('shift += 4000')
            self.mouse('mouseMoved', [at[0] + step, at[1]], 1)
            self.assertTrue(self.js('HAND.busy(draw)'))
        self.js('shift += 5001')
        self.until('drawn()', 'кнопку не отпустили, и страница застряла')
        self.release(at)

    def test_leaving_a_field_is_not_leaving_the_window(self):
        """Нажатие на кнопку уводит курсор из поля — «ушли из поля» не значит «ушли из окна»."""
        self.stub()
        self.release(self.press('document.getElementById("f")'))
        self.assertEqual(self.js('document.activeElement.id'), 'f')
        at = self.press(self.B)
        self.assertNotEqual(self.js('document.activeElement.id'), 'f')
        self.assertTrue(self.js('HAND.busy(draw)'))
        self.release(at)

    def test_space_is_a_press_too(self):
        """Пробел браузер засчитывает, когда его отпустили на той же кнопке: пока он нажат, страница ждёт. Пробел в поле — буква."""
        space = lambda kind, **kw: self.tab.call('Input.dispatchKeyEvent', type=kind, key=' ', code='Space', windowsVirtualKeyCode=32, **kw)    # noqa: E731
        self.stub()
        self.js(self.B + '.focus()')
        space('keyDown', text=' ')
        self.assertEqual(self.js('[HAND.busy(draw), log]'), [True, []])
        space('keyUp')
        self.until('drawn()', 'пробел отпустили, а страница стоит')
        self.assertEqual(self.js('log'), ['щелчок: b', 'рисую 0'])
        self.js('document.getElementById("f").focus()')
        space('keyDown', text=' ')
        self.assertFalse(self.js('HAND.busy(draw)'))
        space('keyUp')

    def test_open_list_is_not_taken_away(self):
        """Список ждут, пока он открыт, а не пока в нём курсор; забытый открытый — не дольше минуты."""
        if not self.js('CSS.supports("selector(select:open)")'):
            self.skipTest('этот браузер не говорит, открыт ли список')
        self.stub()
        for how in ('закрыли', 'забыли'):
            with self.subTest(how):
                self.js('log.length = 0')
                self.release(self.press('document.getElementById("s")'))
                self.until('document.querySelector("select:open")', 'список не открылся')
                self.assertTrue(self.js('HAND.busy(draw)'))
                self.js('shift += 59000')
                self.assertTrue(self.js('HAND.busy(draw)'))
                if how == 'закрыли':
                    self.key('Escape', 27)
                else:
                    self.js('shift += 1001')
                self.until('drawn()', 'список %s, а страница стоит' % how)
                self.assertEqual(self.js('document.activeElement.id'), 's')
                self.key('Escape', 27)
                self.until('!document.querySelector("select:open")', 'список не закрылся')
                self.assertFalse(self.js('HAND.busy(draw)'))

    def test_browser_that_does_not_know_open_lists(self):
        """Браузер не говорит, открыт ли список, — ждут тот, в котором курсор; курсор ушёл — страница рисует."""
        self.stub('CSS.supports = () => false;')
        self.js('document.getElementById("s").focus()')
        self.assertTrue(self.js('HAND.busy(draw)'))
        self.js('document.getElementById("f").focus()')
        self.until('drawn()', 'курсор ушёл из списка, а страница стоит')


class PagesTest(Hand):
    """Настоящие страницы: пока кнопка нажата, приходит то, что их перерисовывает."""
    # seen: сколько перерисовок страница отложила, сколько раз собралась заново и по каким кнопкам пришёл щелчок. Окна «Дерево» и
    # «Сравнение» встают поверх целей — здесь их не видно
    WATCH = '''(() => { window.seen = {held: 0, drawn: 0, clicks: []};
      const busy = HAND.busy; HAND.busy = draw => { const on = busy(draw); window.seen.held += on; return on; };
      new MutationObserver(() => window.seen.drawn++).observe(document.getElementById('app'), {childList: true});
      addEventListener('click', e => { const d = (e.target.closest('button') || e.target).dataset; window.seen.clicks.push(d.goal || d.more || ''); }, true);
      document.styleSheets[0].insertRule('#pts, #cmp { display: none !important }');
      return 1; })()'''

    def open(self, url, ready):
        self.tab.call('Page.navigate', url='http://127.0.0.1:%d%s' % (self.port, url))
        self.until('document.readyState === "complete" && !!(%s)' % ready, 'страница не нарисована')
        self.js('(%s, %s)' % (CLOCK, self.WATCH))

    def push(self):
        """Программа прислала новое состояние, как на каждую строку лога."""
        with self.app.cond:
            self.app.version += 1
            self.app.cond.notify_all()

    def test_marks_in_a_row(self):
        """«Игра»: отметки подряд, и во время каждой приходит новое состояние — программа получила все."""
        marks = '[...document.querySelectorAll("#app [data-goal]")].filter(x => x.getClientRects().length)'
        goal = lambda gid: marks + '.find(x => x.dataset.goal === %s)' % J(gid)      # noqa: E731
        self.open('/', 'document.querySelector("#app [data-goal]")')
        goals = self.js('[...new Set(%s.map(x => x.dataset.goal))]' % marks)
        self.assertGreater(len(goals), 2)
        for gid in goals:
            was, held = self.js('[%s.dataset.status, window.seen.held]' % goal(gid))
            at = self.press(goal(gid))
            self.push()
            self.until('window.seen.held > %d' % held, 'состояние пришло, а страница его не отложила')
            self.assertTrue(self.js('__el.isConnected'), 'страница собралась заново под нажатой кнопкой')
            self.release(at)
            self.assertEqual(self.js('window.seen.clicks.at(-1)'), gid)
            self.until('(x => !x || x.dataset.status !== %s)(%s)' % (J(was), goal(gid)), 'отметка не дошла до программы')

    def test_mark_without_an_answer_stays_pressed(self):
        """«Игра»: на отметку программа ещё не ответила, а страница, которая ждала щелчка, собралась заново — отметка на ней нажата."""
        mark = 'document.querySelector("#app [data-goal=skill-a]")'
        self.open('/', mark)
        self.js('(real => { window.fetch = (url, ...a) => (String(url).startsWith("/api/mark") ? new Promise(() => {}) : real(url, ...a)); '
                'return 1; })(window.fetch.bind(window))')
        at = self.press(mark)
        self.push()
        self.until('window.seen.held', 'состояние пришло, а страница его не отложила')
        self.release(at)
        self.until('!__el.isConnected', 'страница не собралась заново')
        self.assertTrue(self.js(mark + '.classList.contains("busy")'))

    def test_button_that_was_never_released(self):
        """«Игра»: кнопка нажата и не отпущена — страница снова обновляется сама."""
        self.open('/', 'document.querySelector("#app [data-peek]")')
        at = self.press('document.querySelector("#app [data-peek]")')
        self.push()
        self.until('window.seen.held', 'состояние пришло, а страница его не отложила')
        drawn = self.js('(window.shift += 5001, window.seen.drawn)')
        self.until('window.seen.drawn > %d' % drawn, 'страница застряла')
        drawn = self.js('window.seen.drawn')
        self.push()
        self.until('window.seen.drawn > %d' % drawn, 'страница застряла на следующем состоянии')
        self.release(at)

    def test_map_is_redrawn_at_once(self):
        """«Игра»: карту протянули мышью — страница собирается по отпусканию сразу, а не ждёт саму себя."""
        self.open('/', 'document.querySelector("#app .mbox svg")')
        at = self.press('document.querySelector("#app .mbox")')
        self.mouse('mouseMoved', [at[0] + 40, at[1] + 20], 1)
        self.js('addEventListener("mouseup", () => { window.atOnce = !__el.isConnected; }, true)')
        self.release([at[0] + 40, at[1] + 20])
        self.assertTrue(self.js('window.atOnce'))

    def test_first_click_after_an_edit(self):
        """«Редактор»: предмету вписали название и сразу щёлкнули по его «⋯». Новому предмету — тоже: его номер меняется вместе с
        названием, а щелчок — о нём же."""
        name = lambda gid: 'document.querySelector(%s)' % J('[data-pick="nb:%s"]' % gid)      # noqa: E731
        self.open('/admin#items', 'document.querySelector("#app [data-smore]")')
        self.release(self.press('document.querySelector("#app [data-smore=weapon]")'))
        self.until(name('wand'), 'карточка слота не раскрылась')
        self.release(self.press('document.querySelector("#app [data-add^=\\"base:weapon\\"]")'))
        self.until(name('weapon-new'), 'нового предмета нет')
        for gid, title, now in (('wand', 'мой жезл', 'wand'), ('weapon-new', 'Короткий меч (Shortsword)', 'weapon-shortsword')):
            with self.subTest(gid):
                self.release(self.press(name(gid)))
                self.js('document.activeElement.select()')
                for ch in title:
                    self.tab.call('Input.dispatchKeyEvent', type='char', text=ch)
                held, more = self.js('window.seen.held'), 'document.querySelector(%s)'
                at = self.press(more % J('[data-more="%s"]' % gid))
                self.until('window.seen.held > %d' % held, 'правка закончена, а страница не отложила перерисовку')
                # страница прежняя, а номер на ней уже новый — и там, где он в паре с другим словом
                self.assertEqual(self.js('[__el.isConnected, __el.dataset.more, !!%s]' % name(now)), [True, now, True])
                self.release(at)
                self.assertEqual(self.js('window.seen.clicks.at(-1)'), now)
                self.until('!__el.isConnected && !!%s' % (more % J('select[data-id="%s"][data-f="from"]' % now)), 'карточка не раскрылась')
                self.assertEqual(self.js(name(now) + '.value'), title)

    def test_typing_begins_before_the_redraw(self):
        """«Редактор»: ответ программы о названии пришёл, пока в поле ещё не печатали, а первая буква встала раньше самой перерисовки: та идёт
        следующим делом. Поле — то же, и набранное в нём; страница собирается, когда поле отпустят. До 26.12.2026 поле подменяли под рукой:
        правка заканчивалась раньше времени, и щелчок по «⋯» доставался кнопке с прежним номером."""
        name = 'document.querySelector(\'[data-pick="nb:wand"]\')'
        self.open('/admin#items', 'document.querySelector("#app [data-smore]")')
        # answer() отпускает ответы о названиях; soon — дела, которые страница поставила следующими: пока список заведён, ждут в нём
        self.js('''(() => { const ask = window.fetch, timer = window.setTimeout, gate = new Promise(r => { window.answer = r; });
          window.fetch = (url, ...a) => (String(url).startsWith('/api/named') ? ask(url, ...a).then(r => { window.asked = 1; return gate.then(() => r); })
            : ask(url, ...a));
          window.setTimeout = (f, ms, ...a) => (window.soon && !ms ? (window.soon.push(f), -1) : timer(f, ms, ...a));
          return 1; })()''')
        self.release(self.press('document.querySelector("#app [data-smore=weapon]")'))
        self.until(name, 'карточка слота не раскрылась')
        self.release(self.press(name))
        self.js('document.activeElement.select()')
        for ch in 'мой жезл':
            self.tab.call('Input.dispatchKeyEvent', type='char', text=ch)
        self.js('(e => { window.__el = e; e.blur(); return 1; })(document.activeElement)')
        self.until('window.asked && !__el.isConnected && !!%s' % name, 'название вписали, а страница о нём не спросила')
        self.release(self.press(name))                      # поле снова открыто, в нём ещё не печатают
        self.js('(window.soon = [], window.__el = document.activeElement, window.answer(), 1)')
        self.until('window.soon.length', 'ответ пришёл, а перерисовка не назначена')
        self.tab.call('Input.dispatchKeyEvent', type='char', text='ы')
        self.js('(list => { window.soon = null; list.forEach(f => f()); return 1; })(window.soon)')
        self.assertEqual(self.js('[__el.isConnected, document.activeElement === __el, __el.value.includes("ы")]'), [True, True, True])
        typed = self.js('__el.value')
        self.js('(__el.blur(), 1)')
        self.until('!__el.isConnected && !!%s' % name, 'поле отпустили, а страница не собралась')
        self.assertEqual(self.js(name + '.value'), typed)

    def test_cursor_stays_in_the_field(self):
        """«Редактор»: щёлкнули в следующее поле, и страница собралась заново — курсор в этом поле, на той же букве. Так у каждого
        вида поля на каждой вкладке."""
        kinds = '''(() => {
          const all = q => [...document.querySelectorAll('#app ' + q)].filter(x => x.getClientRects().length);
          for (const q of ['[data-smore]', '[data-rmore]', '[data-more]']) {
            for (let b, n = 0; n < 60 && (b = all(q).find(x => x.textContent.trim() === '⋯')); n++) b.click();
          }
          const data = e => e.getAttributeNames().filter(a => a.startsWith('data-'));
          const addr = e => data(e).map(a => a + '=' + e.getAttribute(a)).join(' ');
          const fields = () => all('input, textarea').filter(e => ['text', 'number', 'textarea'].includes(e.type) && !e.disabled);
          const caret = e => {
            if (e.type !== 'number') return e.selectionStart;
            getSelection().modify('extend', 'backward', 'lineboundary');
            return getSelection().toString().length;
          };
          const out = {}, one = {}; for (const e of fields()) one[e.type + ' ' + data(e).join(' ')] ??= addr(e);
          for (const [kind, where] of Object.entries(one)) {
            const e = fields().find(x => addr(x) === where); if (!e) continue;
            e.focus();
            if (e.type === 'number') getSelection().modify('move', 'forward', 'lineboundary'); else e.setSelectionRange(1, 1);
            const want = e.type === 'number' ? e.value.length : Math.min(1, e.value.length);
            document.querySelector('[data-tab].on').click();
            const now = document.activeElement;
            out[kind] = e.isConnected ? 'страница не собралась заново' : addr(now) !== where ? 'курсора в поле нет'
              : caret(now) !== want ? 'курсор не на той букве' : '';
            now.blur();
          }
          return out; })()'''
        met = set()
        for tab in ('build', 'tree', 'route', 'stages', 'items', 'gems', 'other'):
            with self.subTest(tab):
                self.open('/admin#' + tab, 'document.querySelector("#app [data-more], #app [data-smore], #app input")')
                got = self.js(kinds)
                self.assertEqual({k: v for k, v in got.items() if v}, {})
                met |= {k.split()[0] for k in got}
                self.leave()
        self.assertEqual(met, {'text', 'number'})


class DropsTest(unittest.TestCase):
    """Кнопки, на которые курсор сам не встаёт (CURSOR, DROPS в pick.html): второе нажатие на том же месте их дела не отменит. Список
    сверяется со страницами: новая удаляющая кнопка, которой в нём нет, — следующий Enter после удаления строки удалил бы ещё одну."""
    # «Игра»: что страница сообщает программе -> кнопка, если второе нажатие этого не отменит
    MARKS = {'moveTo': 'move', 'wear.row': 'wear', 'wear.forget': 'forget', 'wear.drop': 'copydrop', 'socket.off': 'sock', 'socket.on': '',
             'wear.choose': '', 'hold': '', 'goal': '', 'set': '', 'gemLevel': '', 'gemSockets': '', 'off': '', 'pick': '', 'atlasFrom': '',
             'atlasHad': '', 'lost': 'lost'}
    # меню «Герои и планы»
    MENU = {'cxrun': 1, 'cxgone': 1, 'cxrm': 1, 'cxyes': 1, 'cxpick': 1, 'cxsame': 'replace', 'cxcat': 'get:', 'cxall': 0, 'cxno': 0, 'cxadd': 0,
            'cxnew': 0}

    @staticmethod
    def names():
        known = re.search(r"const DROPS = ((?:'[^\n]*'(?: \+\n\s*)?)+);", '\n'.join(page('pick.html'))).group(1)
        return re.findall(r'\[data-([a-z]+)(?:(\^?=)"([^"]+)")?\]', known)

    def test_every_mark_of_the_run_page_is_known(self):
        text, met = '\n'.join(page('index.html')), set()
        for kind, how, rest in re.findall(r'\bsend\(\{(\w+): (?:\{(\w+): )?([^\n]*)', text):
            met.add('socket.' + ('off' if 'on: false' in rest else 'on') if kind == 'socket' else 'wear.' + how if kind == 'wear' else kind)
        self.assertEqual(met, set(self.MARKS), 'новая отметка: отменит ли её второе нажатие')
        names = {n for n, *_ in self.names()}
        self.assertEqual({b for b in self.MARKS.values() if b} - names, set())

    def test_button_says_what_it_is_about(self):
        """Шаг сменяет лог, а надетый предмет — клавиша в игре: у кнопок о них data-of говорит, о каком шаге и предмете они сейчас, и на
        чужой курсор не ждёт (CURSOR, still)."""
        text = '\n'.join(page('index.html'))
        got = [bool(of) for of in re.findall(r'data-forget="\$\{[^}]*\}"( data-of="\$\{esc\(name\)\}")?', text)]
        self.assertEqual(set(got), {True}, 'у «Снять» не сказано, что снимают')
        for me in ('nx', 'go'):
            self.assertRegex(text, r'data-move="\$\{esc\((\w+)\.id\)\}" data-k="move" data-me="%s" data-of="\$\{esc\(\1\.id\)\}"' % me)

    def test_every_button_of_the_menu_is_known(self):
        self.assertIn(('upd', '', ''), self.names(), '«Обновить» закрывает программу')
        for name in ('index.html', 'admin.html'):
            pick = re.search(r"const el = t\.closest\('(\[data-cxall\][^;]*)\);", '\n'.join(page(name))).group(1)
            self.assertEqual(set(re.findall(r'data-(\w+)', pick)), set(self.MENU), name + ': новая кнопка меню — отменит ли её второе нажатие')
        for name, want in self.MENU.items():
            self.assertEqual([v for n, _, v in self.names() if n == name][:1], [want if isinstance(want, str) else ''] if want else [], name)

    def test_every_deleting_button_is_known(self):
        lines, names = page('admin.html'), self.names()
        self.assertGreater(len(names), 15)
        met = 0
        for line in lines:
            # кнопка — от своего тега до закрывающего; удаляет та, на которой так написано
            for tag, face in re.findall(r'(<button\b.*?)>(.*?)</button>', line):
                if not re.search(r"^[×✕]$|T\('(?:Удалить|Убрать|убрать)|точно (?:удалить|убрать)", face) or "T('Закрыть')" in tag:
                    continue
                own = re.findall(r'\bdata-([a-z]+)(?:="([^"]*)")?', tag)
                met += 1
                self.assertTrue(any(n == name and (not how or (value.startswith(want) if how == '^=' else value == want))
                                    for name, value in own for n, how, want in names), 'кнопки нет в DROPS: ' + tag[:120])
        self.assertGreater(met, 15)
        # и все красные кнопки страницы
        red = next(x for x in lines if x.startswith('button[data-rsx],') and 'border-color' in x)
        for name, value in re.findall(r'button\[data-([a-z]+)(?:="([a-z]+)")?\]', red):
            self.assertTrue(any(n == name and (not how or want == value) for n, how, want in names) or name == 'sx', name)


class Keys(Hand):
    """Вкладка, на которой тест нажимает ещё и клавиши и смотрит, где курсор."""
    KEYS = {'Tab': 9, 'Enter': 13, 'Escape': 27, ' ': 32, 'PageDown': 34, 'End': 35, 'Home': 36, 'ArrowUp': 38, 'ArrowDown': 40, 'Shift': 16, 'Alt': 18,
            'Delete': 46}
    # чей элемент: вид и data-*, кроме того, что в поле сейчас
    WHO = '''((e, own) => !e || e === document.body ? "" : e.tagName.toLowerCase() + own(e).getAttributeNames()
      .filter(a => a.startsWith("data-") && !["data-cur", "data-idle", "data-pkfull", "data-next", "data-of"].includes(a))
      .map(a => " " + a.slice(5) + "=" + own(e).getAttribute(a)).join(""))(%s, e => e.tagName === "SUMMARY" ? e.parentNode : e)'''
    CAN = '''[...document.querySelectorAll('button, a[href], select, input, textarea, summary, [tabindex="0"]')].filter(x =>
      x.getClientRects().length && !x.disabled && x.tabIndex >= 0)'''

    def who(self, el='document.activeElement'):
        return self.js(self.WHO % el)

    def hit(self, name, held=1, shift=False):
        """Нажать клавишу; held — сколько раз её повторил браузер, пока её держали."""
        kw = {'key': name, 'code': 'Space' if name == ' ' else name, 'windowsVirtualKeyCode': self.KEYS[name], 'modifiers': 8 if shift else 0}
        text = {'Enter': {'text': '\r'}, ' ': {'text': ' '}}.get(name, {})
        for n in range(held):
            self.tab.call('Input.dispatchKeyEvent', type='keyDown', autoRepeat=n > 0, **kw, **text)
        self.tab.call('Input.dispatchKeyEvent', type='keyUp', **kw)

    def go(self, el):
        """Курсор — на el, как с клавиатуры: на соседа ставит код, на сам элемент переходит Tab."""
        back = self.js('(el => { const all = %s, i = all.indexOf(el); el.scrollIntoView({block: "center"}); all[i ? i - 1 : 1].focus(); return !i; })(%s)' % (
            self.CAN, el))
        self.hit('Tab', shift=back)
        self.assertTrue(self.js('document.activeElement === ' + el), 'курсор не дошёл до %s: %s' % (el, self.who()))
        return self.who()

    def drawn(self, do):
        """Сделать и дождаться, пока страница соберётся заново."""
        self.js('window.__was = document.querySelector("#app").firstElementChild, 1')
        do()
        self.until('!window.__was.isConnected', 'страница не собралась заново')

    def visible(self):
        """Курсор виден: он на экране, ничем не закрыт (полоса сохранения — внизу, шапка — вверху), а кольцо рисует браузер."""
        return self.js('(e => { const r = e.getBoundingClientRect(); return e !== document.body && e.matches(":focus-visible") && '
                       'e.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); })(document.activeElement)')

    def after(self, el):
        """Что в обходе Tab стоит за элементом."""
        return self.who('(all => all[all.indexOf(%s) + 1])(%s)' % (el, self.CAN))

    def letters(self, text):
        for ch in text:
            self.tab.call('Input.dispatchKeyEvent', type='char', text=ch)

    def write(self, text):
        self.js('document.activeElement.select()')
        self.hit('Delete')
        self.letters(text)

    # --- шапка: она одна на всех страницах
    def menus(self):
        """«Герои и планы», «Настройки» и язык открыли клавишей, прошли внутрь и закрыли клавишей Esc: курсор — на той же кнопке."""
        for name, box in (('data-ctx', '#ctx:not([hidden])'), ('data-cfg', '.setp'), ('data-lgt', '.lgm')):
            with self.subTest(name):
                opener = 'document.querySelector("#hbar [%s]")' % name
                self.go(opener)
                there = 'document.querySelector("%s")' % box
                self.hit('Enter')
                self.until(there + ' && %s.querySelectorAll("button").length > 1' % there, 'не открылось')
                self.hit('Tab')
                self.hit('Tab')
                self.assertTrue(self.js(there + '.contains(document.activeElement)'), self.who())
                self.hit('Escape')
                self.assertEqual((self.js('!' + there), self.js('document.activeElement === ' + opener), self.visible()), (True, True, True), self.who())

    def menu(self):
        """Открыть «Герои и планы»."""
        self.js('(document.querySelector("#hbar [data-ctx]").click(), 1)')
        self.until('document.querySelector("#ctx:not([hidden]) [data-cxnew]")', 'меню не открылось')

    def plans(self):
        """Ещё три плана в библиотеке: Бета, Берег, Бездна -> их id."""
        own, ids = hp.state(self.port, '/api/plans')['plans']['current'], []
        data = json.loads(urllib.request.urlopen('http://127.0.0.1:%d/api/plan-file?plan=%s' % (self.port, own)).read())
        for n, title in enumerate(('Бета', 'Берег', 'Бездна')):
            build = json.dumps(dict(json.loads(data['build']), title=title))
            got = hp.post(self.port, '/api/plans', {'import': dict(data, uid='f0e0d0c0b0%02d' % n, build=build), 'file': 'x.json'})
            self.addCleanup(hp.post, self.port, '/api/plans', {'remove': got['plan']})
            ids.append(got['plan'])
        return ids

    def plans_menu(self):
        """Открыть «Герои и планы» клавишей и дождаться новых планов."""
        self.go('document.querySelector("#hbar [data-ctx]")')
        self.hit('Enter')
        self.until('(x => x && ["Бета", "Берег", "Бездна"].every(t => x.textContent.includes(t)))(document.querySelector("#ctx:not([hidden])"))', 'новых планов нет')

    def questions(self):
        """«Герои и планы» спрашивают. «Отмена» — курсор на строке плана, о котором спросили. План убран — не на «Убрать» соседнего и не
        на строке другого плана: следующий Enter ничего не уберёт и не сменит. «Нет героя» и «вернуть» — одна и та же кнопка."""
        beta = self.plans()[0]
        self.plans_menu()
        one = lambda x: 'document.querySelector(\'#ctx %s\')' % x         # noqa: E731
        row = self.go(one('[data-cxpick="%s"]' % beta))
        self.hit('Enter')
        self.until(one('[data-cxno]'), 'о плане героя в игре не спросили')
        self.assertEqual(self.who(), row)
        self.go(one('[data-cxno]'))
        self.hit('Enter')
        self.assertEqual((self.who(), self.js('!!' + one('[data-cxno]'))), (row, False))
        rm = one('[data-cxrm="%s"]' % beta)
        self.go(rm)
        self.hit('Enter')
        self.assertEqual((self.who(), self.js(rm + '.classList.contains("arm")')), ('button cxrm=' + beta, True))
        self.hit('Enter')
        self.until('!' + rm, 'план не убран')
        self.assertRegex(self.who(), r'^button (?!cxrm|cxpick)')
        self.assertTrue(self.visible())
        self.go(one('[data-cxall]'))
        self.hit('Enter')
        self.go(one('[data-cxgone$=":on"]'))
        self.hit('Enter')
        self.hit('Enter')
        self.until(one('[data-cxgone$=":off"]'), 'героя не отметили')
        self.assertRegex(self.who(), r'^button cxgone=\S+:off me=gone:')
        self.hit('Enter')
        self.until('!' + one('[data-cxgone$=":off"]'), 'героя не вернули')
        self.assertRegex(self.who(), r'^button cxgone=\S+:on me=gone:')

    def new_plan(self):
        """Окно «Новый план»: основу ищут в списке буквами её названия, а на первую букву начинаются несколько. Страница ждёт, пока наберут,
        и Tab сразу после букв идёт дальше списка, а щелчок не пропадает. Esc — курсор на кнопке, с которой всё начали."""
        self.plans()
        self.plans_menu()
        self.go('document.querySelector("#ctx [data-cxnew]")')
        self.hit('Enter')
        self.until('document.activeElement.dataset.nw === "title"', 'окно «Новый план» не открылось')
        self.hit('Tab')
        base = 'document.querySelector("#ctxnew select")'
        self.js('window.first = %s, 1' % base)
        self.letters('Бер')
        self.assertEqual(self.js('[first === %s, document.activeElement === first, first.selectedOptions[0].text.slice(0, 5)]' % base), [True, True, 'Берег'])
        self.hit('Tab')
        self.assertEqual(self.js('[first.isConnected, %s.selectedOptions[0].text.slice(0, 5)]' % base), [False, 'Берег'])
        self.assertEqual(self.who(), 'button nw=create')
        # назад к названию, не дожидаясь, пока буквы стихнут: печатают вместо прежнего, а не перед ним
        self.js(base + '.focus()')
        self.letters('Бета')
        self.hit('Tab', shift=True)
        self.letters('Мой')
        self.assertEqual(self.js('[document.activeElement.value, %s.selectedOptions[0].text.slice(0, 4)]' % base), ['Мой', 'Бета'])
        # и щёлкнули в название мышью — печатают там, где щёлкнули
        self.js(base + '.focus()')
        self.letters('Без')
        name = 'document.querySelector("#ctxnew [data-nw=title]")'
        self.js('window.first = %s, 1' % name)
        self.release(self.press(name))
        self.until('!first.isConnected && %s.selectedOptions[0].text.startsWith("Без")' % base, 'основа не выбрана')
        self.letters('Мышь')
        self.assertEqual(self.js('[document.activeElement === %s, %s.value.replace("Мышь", "")]' % (name, name)), [True, 'Мой'])
        self.js(base + '.focus()')
        self.letters('Без')
        self.assertEqual(self.js('document.querySelector("#ctxnew .on").dataset.nw'), 'take:route')
        self.release(self.press('document.querySelector(\'#ctxnew [data-nw="take:all"]\')'))
        self.until('%s.selectedOptions[0].text.startsWith("Без") && document.querySelector("#ctxnew .on").dataset.nw === "take:all"' % base, 'щелчок пропал')
        self.go(base)
        self.hit('Escape')
        self.assertEqual((self.who(), self.js('!!document.getElementById("ctxnew")')), ('button ctx=toggle', False))


class KeyedTest(Keys):
    """Выбор в списке клавишами (KEYED, pick.html) на простой странице: got — что она приняла, drawn — сколько раз собиралась."""
    STUB = '''(() => { %s; document.body.innerHTML = '<select id="s">' + ['Акт', 'Бета', 'Берег', 'Бездна'].map(x => '<option>' + x + '</option>').join('') +
        '</select><input id="f">';
      window.got = []; window.drawn = 0; window.draw = () => { drawn++; }; window.told = 0;
      window.KEYED = %s; KEYED.onhold(() => { told++; });
      document.addEventListener('change', e => { if (e.target.id === 's') got.push(e.target.value); });
      document.getElementById('s').focus(); return 1; })()'''

    def setUp(self):
        super().setUp()
        self.leave()
        self.js(self.STUB % (CLOCK, re.search(r'(?ms)^const KEYED = (\(\(\) => \{\n.*?^\}\)\(\));$', '\n'.join(page('pick.html'))).group(1)))

    def test_letters_are_one_choice(self):
        """Страница ждёт, пока клавиши стихнут, и берёт выбор один раз; перерисовка, пришедшая за это время, — сразу за ним."""
        self.letters('Бер')
        waits = self.js('new Promise(done => setTimeout(() => done([got, KEYED.held && KEYED.held.id, told > 0, KEYED.busy(draw), drawn])))')
        self.assertEqual(waits, [[], 's', True, True, 0])
        self.js('(shift += 1200, 1)')
        self.until('got.length', 'клавиши стихли, а выбор не принят')
        self.assertEqual(self.js('[got, drawn, KEYED.held, KEYED.busy(draw)]'), [['Берег'], 1, None, False])

    def test_choice_is_taken_at_once(self):
        """Не ждёт, когда ждать нечего: нажали Enter, ушли из списка, страница сохраняет, выбрали мышью."""
        ways = ('Enter', lambda: self.hit('Enter')), ('ушли', lambda: self.hit('Tab')), ('сохраняет', lambda: self.js('(KEYED.release(), 1)'))
        for how, do in ways:
            with self.subTest(how):
                self.js('(s => { got.length = 0; s.selectedIndex = 0; s.focus(); shift += 5000; return 1; })(document.getElementById("s"))')
                self.letters('Б')
                self.assertEqual(self.js('got'), [])
                do()
                self.assertEqual(self.js('[got, KEYED.held]'), [['Бета'], None])
        self.js('(s => { got.length = 0; shift += 5000; s.selectedIndex = 3; s.dispatchEvent(new Event("change", {bubbles: true})); return 1; })'
                '(document.getElementById("s"))')
        self.assertEqual(self.js('got'), ['Бездна'])


class CursorRuleTest(Keys):
    """Само правило CURSOR (pick.html) на простой странице: разметку заменили другой — где курсор."""
    STUB = '''(() => { document.body.innerHTML = '<nav class="tabs"><button class="on" data-tab="a">Вкладка</button></nav><div id="app"></div>' +
        '<div id="w" role="dialog" hidden><button data-in="1">в окне</button></div>';
      window.draw = html => { document.getElementById('app').innerHTML = html; };
      window.accept = true;
      document.addEventListener('click', e => { const b = e.target.closest('button'); if (b && accept) CURSOR.sent(b); });
      window.CURSOR = %s; return 1; })()'''
    # окно программы не впереди; focused — сколько раз страница за это время ставила курсор
    GONE = '''(() => { window.focused = 0; document.hasFocus = () => false; const own = HTMLElement.prototype.focus;
      HTMLElement.prototype.focus = function (...a) { focused++; return own.apply(this, a); }; return 1; })()'''
    BACK = '(delete document.hasFocus, dispatchEvent(new Event("focus")), 1)'

    def setUp(self):
        super().setUp()
        self.leave()
        self.js(self.STUB % re.search(r'(?ms)^const CURSOR = (\(\(\) => \{\n.*?^\}\)\(\));$', '\n'.join(page('pick.html'))).group(1))

    @staticmethod
    def row(text):
        """Разметка по словам: «rm=1» — кнопка с data-rm, «up=1,me=x» — ещё и с data-me, «!up=1» — не нажимается, «~up=1» — не видна, «f=1» —
        поле, «·» — кнопка мимо Tab, «(» и «)» — ряд, «{» и «}» — карточка."""
        out = []
        for word in text.split():
            data = ''.join(' data-%s="%s"' % tuple(x.split('=', 1)) for x in word.lstrip('!~').split(',') if '=' in x)
            how = {'!': ' disabled', '~': ' style="visibility: hidden"'}.get(word[0], '')
            out.append({'(': '<div>', ')': '</div>', '{': '<div data-card="1">', '}': '</div>', '·': '<button tabindex="-1">·</button>'}.get(word) or
                       ('<input%s>' % data if word.startswith('f=') else '<button%s%s>%s</button>' % (data, how, word)))
        return ''.join(out)

    CASES = (       # что проверяется, было (курсор — на слове в скобках), стало, где курсор: слово и какое оно по счёту
        ('та же кнопка', 'up=1 [down=1] up=2 down=2', 'up=1 down=1 up=2 down=2', 'down=1', 0),
        ('строка переехала', 'up=1 [down=1] up=2 down=2', 'up=2 down=2 up=1 down=1', 'down=1', 0),
        ('одинаковых три — вторая по счёту', 'a=1 x=0 [x=0] x=0 b=1', 'a=2 x=0 x=0 x=0 b=2', 'x=0', 1),
        ('строку удалили — следующая', 'open=0 rm=1 open=0 [rm=2] open=0 rm=3', 'open=0 rm=1 open=0 rm=3', 'open=0', 1),
        ('и когда вокруг изменилось всё', 'a=1 open=0 up=1 open=0 up=2 [rm=2] open=0 up=3 open=0 up=4 b=1',
         'a=2 open=0 up=1 open=0 up=3 open=0 up=4 b=2', 'up=3', 0),
        ('удалили последнюю — та, что перед ней', 'open=0 rm=1 open=0 [rm=2]', 'open=0 rm=1', 'open=0', 0),
        ('нажать её больше нельзя — соседняя', 'up=1 [up=2] down=2', 'up=1 !up=2 down=2', 'down=2', 0),
        ('поле и кнопка мимо Tab не годятся', '[rm=1] · f=1 add=1', '· f=1 add=1', 'add=1', 0),
        ('ничего похожего — кнопка вкладки', 'a=1 [b=1]', 'c=1 d=1', 'tab=a', 0),
        ('нажатие сменило всё, кроме имени', 'a=1 [show=1,me=x] a=2', 'a=2 a=1 hide=1,me=x', 'hide=1,me=x', 0),
        ('имя нажатия, а не то, что изменилось', 'b=1 [on=1,k=x] c=1', 'c=1 on=0,k=x b=1', 'on=0,k=x', 0),
        ('кнопки больше нет — та, что названа', 'open=1 a=1 [shut=1,next=open=1] b=1', 'open=1 a=1 b=1', 'open=1', 0),
        ('а названной нет — соседняя', 'a=1 [shut=1,next=open=1] b=1', 'a=1 b=1', 'b=1', 0),
        ('в своей карточке, хоть и перед ней', '( a=1 [x=1] ) b=1', '( a=1 ) b=1', 'a=1', 0),
        ('в карточке нажимать нечего — рядом с ней', '( f=1 [x=1] ) b=1', '( f=1 ) b=1', 'b=1', 0),
        ('шаг сам не закроется', 'a=1 [x=1] move=2 b=1', 'a=1 move=2 b=1', 'b=1', 0),
        ('надели — крестик карточки', '{ drop=1,me=shut:x a=1 [wear=1] b=1 } c=1', '{ shut=1,me=shut:x forget=1 b=1 } c=1', 'shut=1,me=shut:x', 0),
        ('шаг сменился сам — к шагу в полоске', 'peek=2 [move=2,me=nx,of=2,next=peek=2] b=1', 'peek=2 move=3,me=nx,of=3,next=peek=3 b=1', 'peek=2', 0),
        ('шаг тот же — и кнопка та же', 'peek=2 [move=2,me=nx,of=2,next=peek=2] b=1', 'peek=2 c=1 move=2,me=nx,of=2,next=peek=2 b=1', 'move=2,me=nx', 0),
        ('надето уже другое — крестик, а не «Снять»', '{ shut=1,me=shut:x [forget=1,of=a,k=f] }', '{ shut=1,me=shut:x forget=1,of=b,k=f }', 'shut=1,me=shut:x', 0),
        ('надето то же — «Снять»', '{ shut=1,me=shut:x [forget=1,of=a,k=f] }', '{ shut=1,me=shut:x c=1 forget=1,of=a,k=f }', 'forget=1,k=f', 0),
        ('скопировали другое — «Надеть» о нём и говорит', '{ drop=1,me=shut:x [wear=1,k=w] }', '{ drop=1,me=shut:x c=1 wear=2,k=w }', 'wear=2,k=w', 0),
        ('а с другой её кнопки — на соседнюю', '{ drop=1,me=shut:x a=1 [x=1] b=1 } c=1', '{ shut=1,me=shut:x a=1 b=1 } c=1', 'b=1', 0),
    )

    def put(self, was):
        """Собрать страницу -> элемент на слове в скобках."""
        n = next(i for i, x in enumerate(x for x in was.split() if x not in '(){}') if x.startswith('['))
        self.js('draw(%s)' % J(self.row(was.replace('[', '').replace(']', ''))))
        return 'document.querySelectorAll("#app button, #app input")[%d]' % n

    def test_place_after_a_change(self):
        for what, was, now, word, nth in self.CASES:
            with self.subTest(what):
                self.go(self.put(was))
                self.js('draw(%s)' % J(self.row(now)))
                one = '[...document.querySelectorAll(\'[data-%s="%s"]\')].indexOf(document.activeElement)' % tuple(word.split(',')[0].split('='))
                self.assertEqual((self.who(), self.js(one)), ('button ' + word.replace(',', ' '), nth))

    def test_deed_changed_by_its_own_press(self):
        """«Шаг пройден» нажали — курсор на ней и у следующего шага, хоть строка лога и пришла раньше ответа. Дальше шаг сменился сам — уже
        нет. И нет, если нажатие страница не приняла (второе подряд) или на него так и не ответили, а шаг сменился сам."""
        strip = lambda n: J(self.row('peek=1 peek=2 peek=3 move=%d,me=nx,of=%d,next=peek=%d b=1' % (n, n, n)))         # noqa: E731
        start = lambda: self.go(self.put('peek=1 peek=2 peek=3 [move=2,me=nx,of=2,next=peek=2] b=1'))         # noqa: E731
        start()
        self.hit('Enter')
        for n, want in ((2, 'button move=2 me=nx'), (3, 'button move=3 me=nx'), (4, 'button peek=3')):
            self.js('draw(%s)' % strip(n))
            self.assertEqual(self.who(), want)
        start()
        self.js('(accept = false, 1)')
        self.hit('Enter')
        self.js('(accept = true, draw(%s))' % strip(3))
        self.assertEqual(self.who(), 'button peek=2')
        start()
        self.hit('Enter')
        self.js('(own => { Date.now = () => own() + 6000; Date.own = own; return 1; })(Date.now)')
        self.addCleanup(self.js, '(Date.now = Date.own, 1)')
        self.js('draw(%s)' % strip(3))
        self.assertEqual(self.who(), 'button peek=2')

    def test_button_that_is_gone_for_a_moment(self):
        """Скопировали другой предмет: окно считает, и «Надеть» в нём нет — курсор ждёт на крестике. Она вернулась — он на ней, сколько бы раз
        окно ни собралось за это время. Нажали что-нибудь или надели сами — остаётся на крестике; и снятого без нас он не ждёт."""
        full, wait = '{ drop=1,me=shut:x a=1 [wear=1,k=w] } b=1', '{ drop=1,me=shut:x a=1 } b=1'
        cross, wear = 'button drop=1 me=shut:x', 'button wear=1 k=w'
        for what, act, want in (('ничего', lambda: None, wear), ('Shift', lambda: self.hit('Shift'), wear), ('стрелка', lambda: self.hit('ArrowDown'), cross),
                                ('щёлкнули', lambda: self.js('(document.body.dispatchEvent(new Event("pointerdown", {bubbles: true})), 1)'), ''),
                                ('страница перешла сама', lambda: self.js('(document.querySelector("[data-b]").focus(), 1)'), 'button b=1'),
                                ('надели', None, cross)):
            with self.subTest(what):
                self.go(self.put(full))
                if not act:
                    self.js('(CURSOR.sent(document.activeElement), 1)')
                for _ in range(2):
                    self.js('draw(%s)' % J(self.row(wait)))
                    self.assertEqual(self.who(), cross)
                if act:
                    act()
                self.js('draw(%s)' % J(self.row(full.replace('[', '').replace(']', ''))))
                self.assertEqual(self.who(), want)
        worn = '{ shut=1,me=shut:x [forget=1,of=%s,k=f] } b=1'
        self.go(self.put(worn % 'a'))
        for now, want in (('{ shut=1,me=shut:x } b=1', 'button shut=1 me=shut:x'), (worn % 'b', 'button shut=1 me=shut:x')):
            self.js('draw(%s)' % J(self.row(now.replace('[', '').replace(']', ''))))
            self.assertEqual(self.who(), want)
        # «Надеть» две, по одной на кольцо: курсор — на той же. Второе — не кольцо, и «Надеть» одна: понять, которая, нельзя
        two = '{ drop=1,me=shut:x wear=1,k=w %s } b=1'
        for then, want in (('wear=2,k=w', 'button wear=2 k=w'), ('', 'button drop=1 me=shut:x')):
            self.go(self.put(two % '[wear=2,k=w]'))
            for now in ('{ drop=1,me=shut:x } b=1', two % then):
                self.js('draw(%s)' % J(self.row(now)))
            self.assertEqual(self.who(), want)
        # обычную кнопку не ждёт: курсор уже на соседней. И не ждёт того, что было в окне, которое закрылось
        self.go(self.put('a=1 [b=1] c=1'))
        for now in ('a=1 c=1', 'a=1 b=1 c=1'):
            self.js('draw(%s)' % J(self.row(now)))
            self.assertEqual(self.who(), 'button c=1')
        self.go(self.put('a=1 [open=1] b=1'))
        self.js('(w => { w.innerHTML = %s; w.hidden = false; w.querySelector("[data-wear]").focus(); return 1; })(document.getElementById("w"))' % J(self.row('wear=1,k=w')))
        self.js('(document.getElementById("w").hidden = true, 1)')
        self.js('draw(%s)' % J(self.row('a=1 open=1 wear=1,k=w b=1')))
        self.assertEqual(self.who(), 'button open=1')

    def test_wheel_is_not_undone(self):
        """Страница едет за курсором, только когда его место было видно целиком, а перерисовка его увела. Курсор в закреплённой шапке,
        наполовину под ней или наполовину под нижней полосой, а колесо прокрутили — страница стоит, сколько её ни собирай."""
        html = lambda high: J('<div style="position: sticky; top: 0; height: 60px; background: #333"><button data-h="1">в шапке</button></div>'         # noqa: E731
                              '<p style="height: %dpx; margin: 0"></p><button data-b="1" style="display: block; height: 40px">b</button>'
                              '<p style="height: 3000px"></p><div style="position: fixed; left: 0; right: 0; bottom: 0; height: 50px; background: #222"></div>' % high)
        self.js('(document.documentElement.style.scrollPadding = "68px 0 58px", draw(%s))' % html(1500))
        self.addCleanup(self.js, '(document.documentElement.style.scrollPadding = "", 1)')
        edge = 'document.querySelector("[data-b]").getBoundingClientRect()'
        for what, el, wheel, high, moved in (
                ('в шапке', '[data-h]', 'scrollTo(0, 700)', 1500, 0), ('наполовину под шапкой', '[data-b]', 'scrollBy(0, %s.top - 40)' % edge, 1500, 0),
                ('наполовину под полосой', '[data-b]', 'scrollBy(0, %s.top + 20 - (innerHeight - 50))' % edge, 1500, 0),
                ('видно целиком, и увели вниз', '[data-b]', 'scrollBy(0, %s.bottom + 2 - (innerHeight - 50))' % edge, 1530, 36),
                ('видно целиком, и увели вверх', '[data-b]', 'scrollBy(0, %s.top - 62)' % edge, 1470, -36)):
            with self.subTest(what):
                self.js('draw(%s)' % html(1500))
                where = self.go('document.querySelector("%s")' % el)
                self.js('(%s, 1)' % wheel)
                was, once = self.js('scrollY'), 'CURSOR.before(), draw(%s)' % html(high)
                for js in (once + ', ' + once, once):         # собрали дважды подряд, и ещё раз
                    self.js('(%s)' % js)
                self.assertEqual((self.who(), self.js('Math.round(scrollY)') - round(was)), (where, moved))

    def test_window_over_the_page_moves_nothing(self):
        """Окно открылось поверх места с курсором или закрылось, а место, с которого в него ушли, за краем экрана — страница стоит."""
        html = J('<div style="position: sticky; top: 0; height: 60px; background: #333"><button data-h="1">в шапке</button></div>'
                 '<p style="height: 1500px"></p><button data-b="1">b</button><p style="height: 3000px"></p>')
        window = lambda on: self.js('(document.getElementById("w").hidden = %s, 1)' % J(not on))         # noqa: E731
        self.js('(document.documentElement.style.scrollPadding = "68px 0 58px", draw(%s))' % html)
        self.js('(document.getElementById("w").style.cssText = "position: fixed; inset: 0 0 auto; height: 200px; background: #555; z-index: 9", 1)')
        self.addCleanup(self.js, '(document.documentElement.style.scrollPadding = "", 1)')
        where = self.go('document.querySelector("[data-h]")')
        self.js('(scrollTo(0, 700), CURSOR.before(), document.getElementById("w").hidden = false, draw(%s))' % html)
        self.assertEqual((self.who(), self.js('scrollY')), (where, 700))
        window(False)
        self.go('document.querySelector("[data-b]")')
        window(True)
        self.js('(document.querySelector("#w button").focus(), scrollTo(0, 0), CURSOR.before(), 1)')
        window(False)
        self.assertEqual((self.who(), self.js('scrollY')), ('button b=1', 0))

    def test_window_with_its_own_wheel(self):
        """Место в самом окне ушло под его же нижнюю строку — окно листает к нему."""
        fill = lambda high: self.js('(CURSOR.before(), document.getElementById("w").innerHTML = %s, 1)' % J(         # noqa: E731
            '<div style="overflow: auto; flex: 1"><p style="height: %dpx; margin: 0"></p><button data-in="1" style="display: block; height: 30px">в окне</button>'
            '<p style="height: 3000px"></p></div><div style="height: 60px">низ окна</div>' % high))
        self.js('(document.getElementById("w").style.cssText = "position: fixed; inset: 0 0 auto; height: 260px; display: flex; flex-direction: column", '
                'document.getElementById("w").hidden = false, 1)')
        fill(150)
        where = self.go('document.querySelector("[data-in]")')
        for high, bottom in ((160, 190), (185, 200)):
            fill(high)
            self.assertEqual((self.who(), self.js('Math.round(document.activeElement.getBoundingClientRect().bottom)')), (where, bottom))

    def test_field_returned_by_the_page(self):
        """Поле страница вернула сама и без прокрутки: перерисовка увела его за край — страница едет за ним, хоть в поле и щёлкнули мышью; увели
        колесом — стоит."""
        html = lambda high: J('<p style="height: %dpx; margin: 0"></p><input data-f="1"><p style="height: 3000px"></p>' % high)         # noqa: E731
        again = lambda high: self.js(         # noqa: E731
            '(CURSOR.before(), draw(%s), document.querySelector("[data-f]").focus({preventScroll: true}), 1)' % html(high))
        self.js('draw(%s)' % html(300))
        self.go('document.querySelector("[data-f]")')
        for high in (2000, 3000):
            again(high)
            self.assertEqual((self.who(), self.visible()), ('input f=1', True))
            self.js('(document.body.dispatchEvent(new Event("pointerdown", {bubbles: true})), 1)')
        self.js('(scrollTo(0, 0), 1)')
        again(3100)
        self.assertEqual((self.who(), self.js('scrollY')), ('input f=1', 0))

    def test_place_moved_and_not_redrawn(self):
        """Выше места с курсором стало длиннее, а само оно прежнее: после клавиш страница едет за ним, после мыши — стоит."""
        for what, there in (('клавиши', self.go), ('мышь', lambda el: self.release(self.press(el)))):
            with self.subTest(what):
                self.js('(scrollTo(0, 0), draw(\'<div id="top"></div><p style="height: 200px"></p><button data-b="1">b</button><p style="height: 4000px"></p>\'))')
                there('document.querySelector("[data-b]")')
                self.js('(CURSOR.before(), document.getElementById("top").innerHTML = \'<p style="height: 2000px"></p>\', 1)')
                self.assertEqual((self.who(), self.js('scrollY > 0')), ('button b=1', what == 'клавиши'))

    def test_letter_in_the_field(self):
        """Поле вернула не страница, а правило: курсор на той же букве. Дойти до поля он не успел — выделено всё, как после Tab."""
        at = '[document.activeElement.selectionStart, document.activeElement.selectionEnd]'
        self.js("""(() => { window.low = () => { document.getElementById('low').innerHTML = '<input data-f="1" value="один два"><input type="checkbox" data-c="1">'; };
          window.bad = []; addEventListener('error', e => { bad.push(e.message); });
          draw('<button data-a="1">a</button><div id="low"></div>'); low(); return 1; })()""")
        self.go('document.querySelector("[data-f]")')
        self.js('(document.activeElement.setSelectionRange(2, 4), low(), 1)')
        self.assertEqual((self.who(), self.js(at)), ('input f=1', [2, 4]))
        self.go('document.querySelector("[data-c]")')
        self.js('(low(), 1)')
        self.assertEqual((self.who(), self.js('bad')), ('input c=1', []))
        self.js('(document.querySelector("[data-a]").addEventListener("focusout", low), 1)')
        self.go('document.querySelector("[data-a]")')
        self.hit('Tab')
        self.assertEqual((self.who(), self.js(at)), ('input f=1', [0, 8]))

    def test_fold_is_known_by_its_box(self):
        """У самой складки имени нет — оно у её коробки: строка над ней ушла, под ней встала другая, а курсор на той же."""
        fold = lambda *names: J(''.join('<details data-s="%d"><summary>x</summary></details>' % n for n in names))         # noqa: E731
        self.js('draw(%s)' % fold(1, 2, 3, 4))
        self.go('document.querySelector(\'[data-s="3"] > summary\')')
        self.js('draw(%s)' % fold(5, 3, 2, 6))
        self.assertEqual(self.who(), 'summary s=3')

    def test_item_is_worn_in_a_window(self):
        """«Надеть» в окне: в нём уже другое, а крестик — тот же, хоть и убирает теперь не то. Окна самого больше нет — откуда в него зашли."""
        self.go(self.put('a=1 [open=1] b=1'))
        inside = lambda text: self.js('document.getElementById("w").innerHTML = %s' % J(self.row(text)))         # noqa: E731
        inside('copydrop=1,me=shut:w wear=1')
        self.js('(document.getElementById("w").hidden = false, document.querySelector("#w [data-wear]").focus(), 1)')
        self.js('dispatchEvent(new Event("keydown"))')
        inside('shut=1,me=shut:w')
        self.assertEqual(self.who(), 'button shut=1 me=shut:w')
        self.js('(document.getElementById("w").hidden = true, 1)')
        self.assertEqual(self.who(), 'button open=1')

    def test_list_opened_by_the_mouse(self):
        """Список открыли мышью, а выбирают стрелками — это уже клавиши: курсор остаётся в списке."""
        html = J('<button data-a="1">a</button><select data-s="1"><option>1</option><option>2</option></select>')
        self.js('(draw(%s), document.body.dispatchEvent(new Event("pointerdown", {bubbles: true})), document.querySelector("#app select").focus(), 1)' % html)
        self.hit('ArrowDown')
        self.js('draw(%s)' % html)
        self.assertEqual(self.who(), 'select s=1')

    def test_after_the_mouse_only_the_place(self):
        """Щёлкнули мышью: курсора нет, а Tab идёт с того же места — к следующему, хоть это и поле. Клавиши, которыми не ходят, курсора
        не ставят."""
        for was, now, want in (('a=1 [b=1] f=1', 'a=1 b=1 f=1', 'input f=1'), ('a=1 [rm=1] f=1 b=1', 'a=1 f=1 b=1', 'input f=1')):
            for name in ('', 'Shift', 'Alt', 'PageDown', 'Escape'):
                with self.subTest(was, name=name):
                    self.release(self.press(self.put(was)))
                    if name:
                        self.hit(name)
                    for _ in range(2):
                        self.js('draw(%s)' % J(self.row(now)))
                        self.assertEqual(self.who(), '')
                    self.hit('Tab')
                    self.assertEqual(self.who(), want)
        # щёлкнули ещё раз, уже мимо кнопок: Tab — оттуда
        self.js('(document.body.insertAdjacentHTML("beforeend", \'<p id="t">текст</p><button data-z="1">z</button>\'), 1)')
        self.release(self.press(self.put('a=1 [b=1] f=1')))
        self.js('draw(%s)' % J(self.row('a=1 b=1 f=1')))
        self.release(self.press('document.getElementById("t")'))
        self.hit('Tab')
        self.assertEqual(self.who(), 'button z=1')

    def test_cursor_that_was_taken_away(self):
        """Поле отпустили сами — перерисовка курсор в него не возвращает. Отпустила страница (название выбрали) — тоже, а Tab идёт с того же
        места."""
        self.go(self.put('a=1 [f=1] b=1'))
        self.js('document.activeElement.blur()')
        self.js('draw(%s)' % J(self.row('a=1 f=1 b=1')))
        self.assertEqual(self.who(), '')
        self.go(self.put('a=1 [f=1] b=1'))
        self.js('(CURSOR.before(true), draw(%s))' % J(self.row('a=1 f=1 b=1')))
        self.assertEqual(self.who(), '')
        self.hit('Tab')
        self.assertEqual(self.who(), 'button b=1')

    def test_window_that_was_hidden(self):
        """Окно не убрали, а спрятали: курсор — на том, с чего его открыли, хоть страницу под ним и собрали заново."""
        self.go(self.put('a=1 [open=1] b=1'))
        self.js('(document.getElementById("w").hidden = false, document.querySelector("#w button").focus())')
        self.js('draw(%s)' % J(self.row('open=1 a=1 b=1')))
        self.assertEqual(self.who(), 'button in=1')
        self.js('document.getElementById("w").hidden = true')
        self.assertEqual(self.who(), 'button open=1')

    def test_step_changed_under_the_window(self):
        """В окно ушли с «Шаг пройден», а шаг за это время сменился сам: окно закрылось — курсор на прежнем шаге в полоске."""
        strip = lambda n: 'peek=2 [move=%d,me=nx,of=%d,next=peek=%d] b=1' % (n, n, n)         # noqa: E731
        for now, want in ((2, 'button move=2 me=nx'), (3, 'button peek=2')):
            with self.subTest(now):
                self.go(self.put(strip(2)))
                self.js('(document.getElementById("w").hidden = false, document.querySelector("#w button").focus())')
                self.put(strip(now))
                self.js('document.getElementById("w").hidden = true')
                self.assertEqual(self.who(), want)

    def test_nobody_is_at_the_window(self):
        """Играют: окно программы не впереди. Страница собирается заново, а курсора не ставит и не двигается; вернулись к окну — курсор на
        своём месте."""
        for want, *seen in (('b=1', 'b=1 a=1 c=1', 'c=1 b=1'), ('c=1', 'a=1 !b=1 c=1'), ('c=1', 'a=1 ~b=1 c=1')):
            with self.subTest(seen[-1]):
                self.go(self.put('a=1 [b=1] c=1'))
                self.js(self.GONE)
                for now in seen:
                    self.js('(CURSOR.before(), draw(%s))' % J('<p style="height: 3000px"></p>' + self.row(now)))
                    self.assertEqual((self.who(), self.js('[focused, scrollY]')), ('', [0, 0]))
                self.js(self.BACK)
                self.assertEqual((self.who(), self.js('scrollY')), ('button ' + want, 0))

    def test_windows_over_the_game(self):
        """Окна поверх игры: клавиатуру им даёт программа, и курсора страница не ставит."""
        self.js('(document.documentElement.classList.add("ov"), 1)')
        self.addCleanup(self.js, '(document.documentElement.classList.remove("ov"), 1)')
        self.go(self.put('a=1 [b=1] c=1'))
        self.js('draw(%s)' % J(self.row('a=1 b=1 c=1')))
        self.assertEqual(self.who(), '')

    def test_place_redrawn_on_the_way(self):
        """Уход из поля собирает заново то, что под ним стоит, и вместе с ним место, куда идёт Tab, — а Tab доводит, и страница идёт за ним."""
        self.js('''(() => { draw('<input data-f="1"><p style="height: 3000px"></p><div id="low"></div>');
          const low = () => { document.getElementById('low').innerHTML = '<button data-x="1">Дальше</button>'; };
          low(); document.querySelector('[data-f]').addEventListener('focusout', low); return 1; })()''')
        self.go('document.querySelector("[data-f]")')
        self.hit('Tab')
        self.assertEqual((self.who(), self.visible()), ('button x=1', True))

    def test_key_held_on_a_row(self):
        """Строка списка — не кнопка, а нажимают и её: Enter держат — нажатие одно."""
        self.js('''(() => { draw('<div tabindex="0" data-t="1">строка</div>'); window.got = 0;
          document.querySelector('[data-t]').addEventListener('keydown', e => { got += e.key === 'Enter'; }); return 1; })()''')
        self.go('document.querySelector("[data-t]")')
        self.hit('Enter', held=4)
        self.assertEqual(self.js('got'), 1)



class CursorTest(Keys):
    """«Редактор»: курсор остаётся на месте, когда страница собирается заново (CURSOR; слово автора 25.12.2026: «Исправить»).
    Время шага вписано, Tab — и страница собралась под курсором: кнопки, на которой он стоял, уже не было, Enter не делал ничего,
    а следующий Tab начинал с верха вкладки. И правка, пришедшая раньше перерисовки, — о своей строке."""
    WATCH, open = PagesTest.WATCH, PagesTest.open

    def test_every_control_keeps_the_cursor(self):
        """По одной кнопке, ссылке и списку каждого вида на каждой вкладке, из одинаковых — последняя: страница собралась заново —
        курсор там же."""
        probe = '''(async () => {
          const can = q => [...document.querySelectorAll(q)].filter(x => x.getClientRects().length && !x.disabled && x.tabIndex >= 0);
          for (const q of ['[data-smore]', '[data-rmore]', '[data-more]']) {
            for (let b, n = 0; n < 60 && (b = can('#app ' + q).find(x => x.textContent.trim() === '⋯')); n++) b.click();
          }
          const data = e => e.getAttributeNames().filter(a => a.startsWith('data-'));
          const addr = e => e.tagName + data(e).map(a => ' ' + a + '=' + e.getAttribute(a)).join('');
          const all = () => can('#hbar button, #hbar a[href], #app button, #app a[href], #app select');
          const last = {}; for (const e of all()) last[e.tagName + ' ' + data(e).join(' ')] = addr(e);
          const out = {};
          for (const [kind, where] of Object.entries(last)) {
            const twins = () => all().filter(x => addr(x) === where), n = twins().length - 1, e = twins()[n];
            if (!e) { out[kind] = 'пропал сам'; continue; }
            e.focus();
            document.querySelector('[data-tab].on').click();
            await 0;
            const now = document.activeElement;
            out[kind] = e.isConnected ? 'страница не собралась заново' : now === document.body ? 'курсора нет'
              : now !== twins()[n] ? 'курсор не там: ' + addr(now) : '';
            now.blur();
            await 0;
          }
          return out; })()'''
        met = {}
        for tab in ('build', 'tree', 'route', 'stages', 'items', 'gems', 'other'):
            with self.subTest(tab):
                self.open('/admin#' + tab, 'document.querySelector("#app [data-more], #app [data-smore], #app input")')
                self.hit('Tab')
                got = self.js(probe)
                self.assertEqual({k: v for k, v in got.items() if v}, {})
                met.update(got)
                self.leave()
        self.assertGreater(len(met), 50)
        self.assertEqual({k.split()[0] for k in met}, {'BUTTON', 'A', 'SELECT'})

    def test_tab_after_a_step_time(self):
        """Время шага вписано, Tab: курсор на следующей кнопке и остаётся на ней, Enter её нажимает, Tab идёт дальше."""
        self.open('/admin#route', 'document.querySelector("#app [data-pt]")')
        order = '[...document.querySelectorAll("#app [data-rmore]")].map(x => x.dataset.rmore)'
        steps = self.js(order)
        self.release(self.press('document.querySelectorAll("#app [data-pt]")[1]'))
        self.write('7')
        self.drawn(lambda: self.hit('Tab'))
        self.assertEqual(self.who(), 'button rmv=%s:-1' % steps[1])
        self.assertTrue(self.visible())
        self.drawn(lambda: self.hit('Tab') or self.hit('Enter'))
        self.assertEqual(self.js(order), [steps[0], steps[2], steps[1]] + steps[3:])
        self.assertEqual(self.who(), 'button rmv=%s:1' % steps[1])          # строка переехала — курсор на той же стрелке
        self.hit('Tab')
        self.assertEqual(self.who(), 'button rmore=' + steps[1])
        self.assertEqual(self.js('document.querySelector(\'#app [data-pt="%s"]\').value' % steps[1]), '7:00')

    def test_part_of_the_page_is_redrawn(self):
        """Проверка билда пересчитана, и её список собран заново без остальной страницы — курсор на том же замечании."""
        self.open('/admin#build', 'document.querySelector("#checkbody button")')
        el = '[...document.querySelectorAll("#checkbody button")].at(-1)'
        where = self.go(el)
        self.js('(i => { window.__row = document.activeElement; i.value += "!"; i.dispatchEvent(new Event("input", {bubbles: true})); return 1; })'
                '(document.querySelector("[data-btitle]"))')
        self.until('!window.__row.isConnected', 'проверка билда не пересчитана')
        self.assertEqual((self.who(), self.js('document.activeElement === ' + el)), (where, True))

    def test_place_is_gone(self):
        """Кнопки больше нет или она не нажимается: курсор — на ближайшей другой, но не на удаляющей."""
        self.open('/admin#route', 'document.querySelector("#app [data-rmv]")')
        up = self.go('document.querySelectorAll(\'#app [data-rmv$=":-1"]\')[1]')
        self.drawn(lambda: self.hit('Enter'))
        self.assertEqual(self.who(), up[:-2] + '1')          # «↑» у первой строки не нажимается — рядом «↓» той же
        self.assertTrue(self.visible())
        self.js('(() => { for (let b, n = 0; n < 9 && (b = [...document.querySelectorAll("#app [data-rmore]")].find(x => x.textContent.trim() === "⋯")); n++) b.click(); })()')
        # точек у шага две, и зовутся они по номеру: убрали первую — вторая теперь зовётся, как она
        self.js('(sid => { window.__points = \'#app [data-rtx^="\' + sid + \':"]\'; document.querySelector(\'#app [data-rta="\' + sid + \'"]\').click(); return 1; })'
                '(document.querySelector("#app [data-rtx]").dataset.rtx.split(":")[0])')
        points = 'document.querySelectorAll(window.__points).length'
        self.assertEqual(self.js(points), 2)
        self.go('document.querySelector(window.__points)')
        self.drawn(lambda: self.hit('Enter'))
        self.assertEqual(self.js(points), 1)
        self.assertRegex(self.who(), r'^button (?!rtx)')
        self.leave()

        # и свой стат: их тоже зовёт номер. Новый, которого ещё нигде нет, удаляется без вопроса
        self.open('/admin#build', 'document.querySelector("#app [data-sdx]")')
        stats = 'document.querySelectorAll("#app [data-sdx]").length'
        for n in (2, 3):
            self.release(self.press('document.querySelector(\'#app [data-pick="new:0"]\')'))
            self.until('document.querySelector("#pk-open [data-pkrow]")', 'список свойств не открылся')
            self.hit('ArrowDown')
            self.hit('Enter')
            self.until(stats + ' === %d' % n, 'своего стата нет')
        self.go('document.querySelectorAll("#app [data-sdx]")[1]')
        self.drawn(lambda: self.hit('Enter'))
        self.assertEqual(self.js(stats), 2)
        self.assertRegex(self.who(), r'^button (?!sdx)')
        self.leave()

        self.open('/admin#items', 'document.querySelector("#app [data-smore]")')
        self.js('(document.querySelector("#app [data-smore=weapon]").click(), document.querySelector("#app [data-more=wand]").click())')
        there = '!!document.querySelector("#app [data-rm=wand]")'
        self.assertEqual(self.go('document.querySelector("#app [data-rm=wand]")'), 'button rm=wand')
        self.drawn(lambda: self.hit('Enter'))
        self.assertEqual((self.who(), self.js(there)), ('button rm=wand', True))        # спрашивает — и ждёт ответа тут же
        self.drawn(lambda: self.hit('Enter'))
        self.assertFalse(self.js(there))
        self.assertRegex(self.who(), r'^button (?!rm=)')
        self.assertTrue(self.visible())
        self.leave()

        self.open('/admin#stages', 'document.querySelector("#app [data-del]")')
        self.js('document.querySelector("#app [data-add=stage]").click()')
        cards = '[...document.querySelectorAll("#app .stage")].map(x => x.dataset.anchor)'
        was = self.js(cards)
        self.go('document.querySelectorAll("#app [data-del]")[1]')
        self.drawn(lambda: self.hit('Enter'))
        self.assertEqual(self.js(cards), [was[0]] + was[2:])
        self.assertRegex(self.who(), r'^button (?!del=)')
        self.assertIn(self.js('document.activeElement.closest(".stage").dataset.anchor'), was[2:])       # строка, что встала на место

    def test_socket_that_moved(self):
        """Гнездо умения стрелкой — ниже: их зовёт номер, а курсор — на стрелке того же гнезда."""
        self.open('/admin#gems', 'document.querySelector("#app [data-more]")')
        self.js('document.querySelector("#app [data-more]").click()')
        for _ in range(2):
            self.js('document.querySelector("#app [data-add^=\\"support:\\"]").click()')
        gems = '[...document.querySelectorAll("#app [data-pick^=\\"nu:\\"]")].map(x => x.dataset.pick)'
        was = self.js(gems)
        self.assertEqual(len(was), 3)
        where = self.go('document.querySelector(\'#app [data-smv$=":0:1"]\')')
        self.drawn(lambda: self.hit('Enter'))
        self.assertEqual(self.js(gems), [was[1], was[0], was[2]])
        self.assertEqual(self.who(), where.replace(':0:1', ':1:1'))
        self.drawn(lambda: self.hit('Enter'))
        self.assertEqual(self.js(gems), [was[1], was[2], was[0]])

    def test_list_chosen_by_keys(self):
        """В списке шага выбрали стрелкой, страница подождала и приняла — курсор в том же списке, хотя выбрано уже другое."""
        self.open('/admin#items', 'document.querySelector("#app [data-smore]")')
        self.js('document.querySelector("#app [data-smore=weapon]").click()')
        self.js('(s => { s.value = [...s.options].filter(o => o.value && o.value !== "-")[0].value; s.dispatchEvent(new Event("change", {bubbles: true})); return 1; })'
                '(document.querySelector("#app [data-wadd=weapon]"))')
        sel = 'document.querySelectorAll("#app select[data-wfrom^=\\"weapon|\\"]")[1]'
        self.until('!!' + sel, 'периода нет')
        self.go(sel)
        seen = [self.js(sel + '.dataset.cur')]
        for _ in range(2):
            self.drawn(lambda: (self.hit('ArrowDown'), self.js('window.shift += 1200')))
            self.assertTrue(self.js('document.activeElement === ' + sel), self.who())
            seen.append(self.js(sel + '.dataset.cur'))
        self.assertEqual(len(set(seen)), 3, seen)

    def test_page_follows_the_row(self):
        """Стрелка увела строку за край экрана — страница идёт за ней; а перерисовка сама страницу не двигает."""
        self.open('/admin#route', 'document.querySelector("#app [data-rmv]")')
        self.js('document.querySelector("#app").style.padding = "1500px 0 3000px"')
        down = self.go('document.querySelectorAll(\'#app [data-rmv$=":1"]\')[0]')
        # строка — у самого низа: ниже её уже полоса сохранения
        self.js('scrollBy(0, document.activeElement.getBoundingClientRect().bottom - document.querySelector(".bar").getBoundingClientRect().top + 4)')
        self.assertTrue(self.visible())
        y = self.js('scrollY')
        self.drawn(lambda: self.hit('Enter'))
        self.assertEqual(self.who(), down)
        self.assertTrue(self.visible())
        self.assertGreater(self.js('scrollY'), y)
        self.js('scrollTo(0, 2500)')
        self.assertFalse(self.visible())
        y = self.js('scrollY')
        self.drawn(lambda: self.js('document.querySelector("[data-tab=route]").dispatchEvent(new Event("nothing")), window.dispatchEvent(new HashChangeEvent("hashchange")), '
                                   'document.querySelector("#app [data-pt]").dispatchEvent(new Event("change", {bubbles: true})), 1'))
        self.assertEqual((self.who(), self.js('scrollY')), (down, y))

    def test_key_held_is_one_press(self):
        """Клавишу держат: курсор остаётся на кнопке, и браузер нажимал бы её снова и снова — а нажатие одно."""
        order = '[...document.querySelectorAll("#app [data-rmore]")].map(x => x.dataset.rmore)'
        for name in ('Enter', ' '):
            with self.subTest(name):
                self.open('/admin#route', 'document.querySelector("#app [data-rmv]")')
                steps = self.js(order)
                self.go('document.querySelectorAll(\'#app [data-rmv$=":1"]\')[0]')
                self.drawn(lambda: self.hit(name, held=3))
                self.assertEqual(self.js(order), [steps[1], steps[0]] + steps[2:])
                self.leave()

    def test_mouse_leaves_no_cursor(self):
        """Щёлкнули мышью — курсора на кнопке нет, как и прежде: пробел листает страницу. А Tab идёт с того места, где щёлкнули."""
        self.open('/admin#route', 'document.querySelector("#app [data-rmore]")')
        el = 'document.querySelectorAll("#app [data-rmore]")[1]'
        self.drawn(lambda: self.release(self.press(el)))
        self.assertEqual(self.who(), '')
        want = self.after(el)
        self.hit('Tab')
        self.assertEqual(self.who(), want)
        # и там, где строки больше нет
        self.js('document.querySelector("#app").querySelectorAll("[data-rtx]").length')
        el = 'document.querySelector("#app [data-rtx]")'
        if not self.js('!!' + el):
            self.js('document.querySelector("#app [data-rta]").click()')
        want = self.after(el)
        self.drawn(lambda: self.release(self.press(el)))
        self.assertEqual(self.who(), '')
        self.hit('Tab')
        self.assertEqual(self.who(), want)

    def test_name_is_chosen(self):
        """Название выбрано в списке клавишей Enter: поле отпущено, и список закрыт — а Tab идёт дальше, за это поле."""
        self.open('/admin#items', 'document.querySelector("#app [data-smore]")')
        self.js('document.querySelector("#app [data-smore=weapon]").click()')
        name = 'document.querySelector(\'#app [data-pick="nb:wand"]\')'
        self.release(self.press(name))
        self.until('PICK.cur && document.querySelector("#pk-open [data-pkrow]")', 'список не открылся')
        self.hit('ArrowDown')
        self.drawn(lambda: self.hit('Enter'))
        self.assertEqual((self.who(), self.js('!!PICK.cur')), ('', False))
        want = self.after(name)
        self.hit('Tab')
        self.assertEqual(self.who(), want)
        # у нового предмета вместе с названием меняется и номер
        self.js('document.querySelector("#app [data-add^=\\"base:weapon\\"]").click()')
        self.release(self.press('document.querySelector(\'#app [data-pick="nb:weapon-new"]\')'))
        self.until('PICK.cur && document.querySelector("#pk-open [data-pkrow]")', 'список не открылся')
        self.hit('ArrowDown')
        self.drawn(lambda: self.hit('Enter'))
        self.assertEqual(self.js('document.querySelectorAll(\'#app [data-pick="nb:weapon-new"]\').length'), 0)
        self.hit('Tab')
        new = self.js('document.activeElement.dataset.id')
        self.assertRegex(new or '', '^weapon-')
        self.assertEqual(self.who(), self.after('document.querySelector(\'#app [data-pick="nb:%s"]\')' % new))

    def test_tab_out_of_an_open_list(self):
        """Поле названия открыло свой список, и список длиннее своего окна: Tab идёт сразу к следующему полю, а не в сам список."""
        self.open('/admin#items', 'document.querySelector("#app [data-smore]")')
        self.js('document.querySelector("#app [data-smore=weapon]").click()')
        name = 'document.querySelector(\'#app [data-pick="nb:wand"]\')'
        for back in (False, True):
            with self.subTest('назад' if back else 'вперёд'):
                self.js('(el => { const all = %s; window.__want = all[all.indexOf(el) %s 1]; el.focus(); return 1; })(%s)' % (self.CAN, '-' if back else '+', name))
                self.until('(l => l && l.scrollHeight > l.clientHeight + 9)(document.getElementById("pk-open"))', 'списка с прокруткой нет')
                self.hit('Tab', shift=back)
                self.assertEqual((self.js('document.activeElement === window.__want'), self.js('!!document.getElementById("pk-open")')), (True, False), self.who())

    def test_window_is_closed(self):
        """Окно поверх страницы закрыли — курсор там, откуда его открыли."""
        self.open('/admin#build', 'document.querySelector("[data-plancopy]")')
        where = self.go('document.querySelector("[data-plancopy]")')
        self.hit('Enter')
        self.until('document.activeElement.dataset.nw === "title"', 'окно «Новый план» не открылось')
        self.hit('Escape')
        self.assertEqual((self.who(), self.visible()), (where, True))
        self.js('(i => { i.value += "!"; i.dispatchEvent(new Event("input", {bubbles: true})); return 1; })(document.querySelector("[data-btitle]"))')
        where = self.go('document.querySelector("#hbar [data-mode=play]")')
        self.hit('Enter')
        self.until('document.activeElement.dataset.leave === "save"', 'вопрос о правках не задан')
        self.hit('Tab')
        self.hit('Tab')
        self.assertEqual(self.who(), 'button leave=stay')
        self.hit('Enter')
        self.assertEqual((self.who(), self.visible()), (where, True))

    def test_menu_of_the_header_is_closed(self):
        self.open('/admin#build', 'document.querySelector("#hbar [data-ctx]")')
        self.menus()

    def test_list_left_by_the_wheel(self):
        """В списке выбрали стрелкой и прокрутили колесом, пока выбор ждёт: его приняли, а страница осталась, где смотрят."""
        self.open('/admin#gems', 'document.querySelector("#app [data-more]")')
        self.js('(document.querySelector("#app").style.padding = "1500px 0 3000px", document.querySelector("#app [data-more]").click(), 1)')
        where = self.go('document.querySelector("#app select[data-id][data-f]")')
        self.drawn(lambda: (self.hit('ArrowDown'), self.js('(scrollBy(0, 1200), window.low = scrollY, window.shift += 1200, 1)')))
        self.assertEqual((self.who(), self.js('scrollY - low')), (where, 0))

    def test_waiting_choice_is_an_edit(self):
        """Выбор в списке ещё ждёт, пока клавиши стихнут, а «Сохранить» уже нажимается — и сохраняет его."""
        sel, off = 'document.querySelector("#app select[data-hero]")', 'document.getElementById("save").disabled'
        self.open('/admin#build', sel)
        was = self.js(sel + '.value')
        for name in ('ArrowDown', 'ArrowUp'):           # и назад, как было
            self.assertTrue(self.js(off))
            self.go(sel)
            self.hit(name)
            self.assertEqual(self.js('[!!KEYED.held, %s]' % off), [True, False])
            want = self.js(sel + '.value')
            self.release(self.press('document.getElementById("save")'))
            self.until('document.getElementById("msg").textContent.startsWith("сохранено")', 'правка не сохранена')
            self.leave()
            self.open('/admin#build', sel)
            self.assertEqual((self.js(sel + '.value'), want == was), (want, name == 'ArrowUp'))

    def test_questions_of_the_menu(self):
        self.open('/admin#build', 'document.querySelector("#hbar [data-ctx]")')
        self.questions()

    def test_new_plan_by_letters(self):
        """И выбор основы — не правка открытого плана: «Сохранить» он не включает."""
        self.open('/admin#build', 'document.querySelector("#hbar [data-ctx]")')
        self.js('new MutationObserver(() => { window.lit = window.lit || !document.getElementById("save").disabled; }).observe(document.body, '
                '{subtree: true, childList: true, attributes: true}), window.lit = false, 1')
        self.new_plan()
        self.assertFalse(self.js('lit'))

    def test_place_the_page_went_to(self):
        """Замечание проверки ведёт к строке — курсор у неё; к дереву — на кнопке вкладки."""
        self.open('/admin#build', 'document.querySelector("#checkbody button")')
        rows = self.js('[...document.querySelectorAll("#checkbody button")].map(x => x.dataset.goto)')
        seen = set()
        for n, to in enumerate(rows):
            tab, _, gid = to.partition(':')
            if tab in seen:
                continue
            seen.add(tab)
            with self.subTest(to):
                self.open('/admin#build', 'document.querySelector("#checkbody button")')
                self.go('document.querySelectorAll("#checkbody button")[%d]' % n)
                self.drawn(lambda: self.hit('Enter'))
                self.assertTrue(self.visible(), self.who())
                self.assertEqual(self.js('location.hash'), '#' + tab)
                self.assertTrue(self.js('document.activeElement.matches("#app *")') or not gid or tab == 'tree', self.who())
                self.leave()
        self.assertGreater(len(seen), 1)

    def by(self, how, el):
        """Нажать el мышью — страница под нажатой кнопкой ещё прежняя — или клавишами: Tab с того места, где курсор, и Enter."""
        if how == 'мышь':
            return self.release(self.press(el))
        for _ in range(12):
            self.hit('Tab')
            if self.js('document.activeElement === %s' % el):
                return self.hit('Enter')
        self.fail('Tab не дошёл до ' + el)

    def test_stage_that_moved(self):
        """Этапу клавишами сменили шаг начала, он переехал в ряду, и сразу нажали защиту в нём же — она у него, а не у соседнего."""
        kinds = 'Object.fromEntries([...document.querySelectorAll("#app .stage")].map(c => [c.dataset.anchor, [...c.querySelectorAll("[data-kind].on")].map(b => b.dataset.kind.split(":")[1]).join()]))'
        for how in ('мышь', 'клавиши'):
            with self.subTest(how):
                self.open('/admin#stages', 'document.querySelector("#app [data-from]")')
                self.js('document.querySelector("#app [data-add=stage]").click()')
                was, me = self.js(kinds), self.js('[...document.querySelectorAll("#app .stage")].at(-1).dataset.anchor')
                card = 'document.querySelector(\'#app [data-anchor="%s"]\')' % me
                self.go(card + '.querySelector("[data-from]")')
                self.hit('Home')
                if self.js('document.activeElement.selectedIndex') == 0:
                    self.hit('ArrowDown')
                want = self.js('[...%s.querySelectorAll("[data-kind]")].find(b => !b.classList.contains("on")).dataset.kind.split(":")[1]' % card)
                self.drawn(lambda: self.by(how, card + '.querySelector(\'[data-kind$=":%s"]\')' % want))
                self.assertNotEqual(self.js('[...document.querySelectorAll("#app .stage")].at(-1).dataset.anchor'), me, 'этап не переехал')
                self.until('%s[%s] === %s' % (kinds, J(me), J(want)), 'защита не у того этапа: %r → %r' % (was, self.js(kinds)))
                self.assertEqual({k: v for k, v in self.js(kinds).items() if k != me}, {k: v for k, v in was.items() if k != me})
                self.leave()

    def test_page_that_waits_has_new_names(self):
        """Кнопку мыши держат на защите последнего этапа, а второй в это время убран: страница ещё прежняя, но защита достаётся
        последнему, а новое нажатие «Удалить» у убранного не убирает больше никого."""
        self.open('/admin#stages', 'document.querySelector("#app [data-from]")')
        self.js('for (let n = 0; n < 2; n++) document.querySelector("#app [data-add=stage]").click()')
        ids = '[...document.querySelectorAll("#app .stage")].map(c => c.dataset.anchor)'
        was, card = self.js(ids), 'document.querySelectorAll("#app .stage")[%d]'
        self.assertGreater(len(was), 3)
        at = self.press('window.kind = [...%s.querySelectorAll("[data-kind]")].find(b => !b.classList.contains("on"))' % (card % (len(was) - 1)))
        want = self.js('kind.dataset.kind.split(":")[1]')
        self.js('for (let n = 0; n < 2; n++) %s.querySelector("[data-del]").click()' % (card % 1))
        self.assertEqual(self.js(ids), was, 'страница не подождала')
        self.drawn(lambda: self.release(at))
        self.assertEqual(self.js(ids), was[:1] + was[2:])
        self.assertEqual(self.js('[...document.querySelectorAll("#app .stage")].filter(c => c.querySelector(\'[data-kind$=":%s"].on\')).map(c => c.dataset.anchor)' % want),
                         was[-1:])

    def test_period_that_moved(self):
        """Периоду слота клавишами сменили шаг начала и сразу нажали «Добавить стат» в нём — стат в этом периоде."""
        for how in ('мышь', 'клавиши'):
            with self.subTest(how):
                self.open('/admin#items', 'document.querySelector("#app [data-smore]")')
                self.js('document.querySelector("#app [data-smore=weapon]").click()')
                self.js('(s => { s.value = [...s.options].filter(o => o.value && o.value !== "-")[0].value; s.dispatchEvent(new Event("change", {bubbles: true})); return 1; })'
                        '(document.querySelector("#app [data-wadd=weapon]"))')
                pers = '[...document.querySelectorAll("#app select[data-wfrom^=\\"weapon|\\"]")].map(s => [s.dataset.wfrom, s.closest(".per").querySelectorAll("[data-f=min]").length])'
                self.until(pers + '.length === 2', 'периода нет')
                sel = 'document.querySelectorAll("#app select[data-wfrom^=\\"weapon|\\"]")[1]'
                was = self.js(pers)
                self.go(sel)
                self.hit('End')
                self.drawn(lambda: self.by(how, sel + '.closest(".per").querySelector("[data-add^=stat]")'))
                now = self.js(pers)
                self.assertNotEqual(now[1][0], was[1][0], 'период не переехал')
                self.assertEqual([x[1] for x in now], [was[0][1], was[1][1] + 1])
                self.leave()

    def test_row_that_is_gone(self):
        """«Даёт герою»: стёрли число — строки больше нет, и «×» рядом с ним следующую строку не убирает."""
        rows = '[...document.querySelectorAll("#app [data-gs]")].filter(s => s.dataset.gs.startsWith(window.__goal + ":")).map(s => s.value)'
        for how in ('мышь', 'клавиши'):
            with self.subTest(how):
                self.open('/admin#route', 'document.querySelector("#app [data-rmore]")')
                # слова фраз и статов страница спрашивает, раскрывая карточки, и, получив их, собирается заново сама
                self.js('''(real => { window.words = 0; window.fetch = (url, ...a) => { const got = real(url, ...a);
                  if (!/api.(speech|stats)/.test(url)) return got;
                  window.words++;
                  return got.then(r => ({ok: r.ok, status: r.status, json: () => r.json().finally(() => setTimeout(() => window.words--))})); }; return 1; })(window.fetch.bind(window))''')
                self.js('''(() => { for (const q of ['[data-rmore]', '[data-more]'])
                  for (let b, n = 0; n < 60 && (b = [...document.querySelectorAll('#app ' + q)].find(x => x.textContent.trim() === '⋯')); n++) b.click();
                  window.__goal = document.querySelector('#app [data-ga]').dataset.ga;
                  while (document.querySelectorAll('#app [data-gs^="' + window.__goal + ':"]').length < 3) document.querySelector('#app [data-ga]').click();
                  return 1; })()''')
                self.until('window.words === 0', 'слов фраз и статов нет')
                was = self.js(rows)
                line = 'document.querySelectorAll(\'#app [data-g%%s^="\' + window.__goal + \':"]\')[%d]'
                self.release(self.press(line % 0 % 'n'))
                self.write('')
                if how == 'мышь':
                    self.drawn(lambda: self.release(self.press(line % 0 % 'x')))
                else:
                    self.drawn(lambda: self.hit('Tab'))
                self.assertEqual(self.js(rows), was[1:])
                self.assertRegex(self.who() or 'button', r'^button(?! gx)')
                # стат в строке сменили — «×» убирает её же, а не ту, что так звалась
                self.go(line % 0 % 's')
                self.hit('End')
                self.drawn(lambda: self.by(how, line % 0 % 'x'))
                self.assertEqual(self.js(rows), was[2:])
                self.leave()


class PlayPages(Keys):
    """«Игра», «Крафт» и «Разбор» с планом, в котором есть что нажимать: шагов больше, чем помещается в полоску, у камня умения —
    уровни и гнёзда, у предмета — своё умение."""
    # calls — ответы программы, которых страница ещё ждёт; asked — что она сообщала; ver — какое состояние программы показано; held —
    # сколько перерисовок отложено
    WATCH = '''(() => { const real = window.fetch.bind(window), parse = JSON.parse, busy = HAND.busy;
      Object.assign(window, {calls: [], asked: [], ver: 0, held: 0});
      window.fetch = (url, o) => { const call = {url}, done = () => setTimeout(() => calls.splice(calls.indexOf(call), 1));
        calls.push(call); if (o && o.body) asked.push(o.body);
        return real(url, o).then(r => r.text().then(text => { done();
          return {ok: r.ok, status: r.status, text: async () => text, json: async () => JSON.parse(text)}; }), e => { done(); throw e; }); };
      JSON.parse = (...a) => { const got = parse(...a); if (got && got.ver) ver = got.ver; return got; };
      HAND.busy = draw => { const on = busy(draw); held += on; return on; };
      return 1; })()'''
    open = PagesTest.open
    push = PagesTest.push
    READY = {'/': 'document.querySelector("#app [data-goal]")', '/craft': 'document.querySelector("#app [data-pm]")',
             '/review': 'document.querySelector("#rv-rows tr")'}

    @classmethod
    def plan(cls):
        route, build, groups = super().plan()
        route['steps'][2:2] = [{'id': 'level-%d' % n, 'level': n, 'name': 'Уровень %d' % n} for n in range(10, 30)]
        for i, kind, title, need, part in (
                ('spark', 'skill', 'Искра (Spark)', 'beach', None), ('spark-3', 'gem', '3', 'beach', 'level'), ('spark-5', 'gem', '5', 'clearfell', 'level'),
                ('spark-a', 'support', 'Магнетическое ускорение (Acceleration I)', 'beach', 'Гнездо I'),
                ('spark-b', 'support', 'Мастерство (Arcane Tempo)', 'clearfell', 'Гнездо II'),
                ('spark-c', 'support', 'Прободение (Pierce I)', 'clearfell', 'Гнездо III')):
            build['goals'].append({k: v for k, v in {'id': i, 'kind': kind, 'title': title, 'group': 'Навыки', 'need': need, 'part': part,
                                                     'for': part and 'spark'}.items() if v})
        return route, build, groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        own = cls.app.view_json         # состояние с номером: по нему видно, что показано уже новое
        cls.app.view_json = lambda *a: '{"ver": %d, ' % cls.app.version + own(*a)[1:]
        cls.mark(goal='spark', status=2)
        cls.app.take_copy(itemtext.Client(cls.app.catalog, 'ru').item('Attuned Wand', 'normal'))
        cls.mark(wear={'row': hp.wait_state(cls.port, lambda v: (v.get('copy') or {}).get('pick'))['copy']['pick']})

    @classmethod
    def mark(cls, **deed):
        assert hp.post(cls.port, '/api/mark', deed).get('ok'), deed

    def page(self, url='/', holder='', skill='', windows=False):
        """Открыть страницу; раскрыта карточка места holder и умения skill, больше ничего не помнится. windows — и окна «Дерево» и
        «Сравнение», что встают поверх страницы сами."""
        self.tab.call('Page.navigate', url='http://127.0.0.1:%d/api/about' % self.port)
        self.until('location.pathname === "/api/about" && document.readyState === "complete"', 'память страницы не достать')
        self.js('(localStorage.clear(), localStorage.setItem("openHolder", %s), localStorage.setItem("openSkill", %s), 1)' % (J(holder), J(skill)))
        self.open(url, self.READY[url])
        if not windows:
            self.js('document.styleSheets[0].insertRule("#pts, #cmp { display: none !important }")')
        self.push()
        self.calm()

    def calm(self):
        """Дождаться: программа ответила на всё, и «Игра» показала её последнее состояние. Номер состояния спрашиваем после ответов:
        до них он прежний, и страница, где он уже есть, казалась готовой — на занятой машине сбой раз в сто нажатий (26.12.2026)."""
        self.until('!calls.length', 'программа не ответила')
        self.until('!calls.length && (ver >= %d || !window.timeApply) && !document.querySelector(".busy")' % self.app.version, 'программа не ответила')

    def again(self):
        """Страница собирается заново сама: «Игра» — как на строку лога, остальные — по ответу программы."""
        self.js('(window.timeApply ? timeApply(false) : CTX.after(), 1)')
        self.calm()

    def enter(self, el='', name='Enter'):
        """Дойти до el клавишей Tab (без него — остаться на месте), нажать и дождаться программы -> где курсор. Второе такое же нажатие
        подряд страница 0,7 с не берёт — поэтому часы идут."""
        if el:
            self.go(el)
        self.js('(shift += 1000, 1)')
        self.hit(name)
        self.calm()
        return self.who()


class SeekTest(Keys):
    """«Ищем» на «Предметах»: свойства берут подряд клавишами, плашку убирает нажатие, у периода места — своё."""
    WATCH, open = PagesTest.WATCH, PagesTest.open
    CHIPS = '[...document.querySelectorAll("#app [data-seekx]")].filter(b => b.dataset.seekx.startsWith(%s)).map(b => b.dataset.seekx.split("|")[2])'

    def card(self, slot):
        """Открыть «Предметы» и карточку места."""
        self.open('/admin#items', 'document.querySelector(\'#app [data-smore="hero"]\')')
        self.js('(document.querySelector(\'[data-smore="%s"]\').click(), 1)' % slot)

    def field(self, slot, start=''):
        return 'document.querySelector(\'[data-pick="seek:%s|%s"]\')' % (slot, start)

    def chips(self, slot, start=''):
        return self.js(self.CHIPS % J('%s|%s|' % (slot, start)))

    def how(self, slot):
        return self.js('document.querySelector(\'[data-smore="%s"]\').closest(".grow").querySelector(".how").textContent' % slot)

    def test_properties_in_a_row(self):
        """Набрали слово, Enter — плашка встала, курсор в пустом поле: следующее берут сразу. Второй раз того же не предлагают. Плашка — кнопка: Enter
        убирает её, и строка места говорит прежнее."""
        self.card('boots')
        free = self.how('boots')
        self.assertEqual((self.chips('boots'), free), ([], 'как у героя'))
        where = self.go(self.field('boots'))
        for n, (word, sid) in enumerate((('сопротивление огню', 'res_fire'), ('сопротивление молнии', 'res_lightning')), 1):
            self.letters(word)
            self.until('document.querySelector(".pk-list .pk-row")', 'выдачи нет')
            self.hit('Enter')
            self.until('%s.length === %d' % (self.CHIPS % J('boots||'), n), 'плашка не встала')
            self.assertEqual((self.who(), self.js('document.activeElement.value'), self.chips('boots')[-1]), (where, '', sid))
        self.assertEqual(self.how('boots'), 'ищем: огонь, молния')
        self.letters('сопротивление огню')
        self.until('document.querySelector(".pk-list .pk-g")', 'выдачи нет')
        self.assertFalse(self.js('[...document.querySelectorAll(".pk-list .pk-row .pk-n")].some(x => x.textContent === "Сопротивление огню")'))
        self.hit('Escape')
        for left in (['res_lightning'], []):
            self.go('document.querySelector(\'[data-seekx^="boots|"]\')')
            self.hit('Enter')
            self.until('%s.length === %d' % (self.CHIPS % J('boots||'), len(left)), 'плашка не ушла')
            self.assertEqual(self.chips('boots'), left)
        self.assertEqual(self.how('boots'), free)

    def offered(self, slot, word):
        """Что поле места предлагает по слову word: [названия]."""
        self.card(slot)
        self.go(self.field(slot))
        self.letters(word)
        self.until('document.querySelector(".pk-list .pk-row, .pk-list .pk-note")', 'выдачи нет')
        got = self.js('[...document.querySelectorAll(".pk-list .pk-row .pk-n")].map(x => x.textContent)')
        self.hit('Escape')
        self.leave()
        return got

    def test_only_what_the_place_has(self):
        """Скорость передвижения бывает на сапогах, а на шлеме — нет; у «Героя» есть всё, что бывает хоть где-нибудь. Род базы не важен: «Защита»
        этапа — энергощит, а сапоги с уклонением в игре есть, и искать его на них можно."""
        for slot, there in (('boots', True), ('helmet', False), ('hero', True)):
            with self.subTest(slot):
                self.assertEqual('Скорость передвижения' in self.offered(slot, 'скорость передвижения'), there)
        self.assertIn('Уклонение', self.offered('boots', 'уклонение'))

    def test_half_of_the_hero_goes_first(self):
        """У «Героя» первыми — урон и выживаемость целиком, у мест их нет. Выбран урон — места без своего слова идут за героем, а флаконы, обереги и монеты
        герой не меряет: их подбирает программа."""
        import seek
        self.assertEqual([(x, seek.AIMS[x]) for x in re.findall(r"id: '(hero_\w+)'", '\n'.join(page('admin.html')))], list(seek.AIMS.items()))
        self.card('hero')
        self.go(self.field('hero'))
        self.until('document.querySelector(".pk-list .pk-row")', 'выдачи нет')
        first = self.js('[...document.querySelector(".pk-list:not([hidden])").children].slice(0, 3).map(x => x.className.split(" ")[0] + " " + x.textContent)')
        self.assertEqual(first[:2] + [first[2][:4]], ['pk-row Урон героя', 'pk-row Выживаемость героя', 'pk-g'])
        self.hit('Enter')
        self.until('%s.includes("hero_damage")' % (self.CHIPS % J('hero||')), 'плашка не встала')
        self.assertEqual((self.how('hero'), self.how('helmet'), self.how('flask-life')), ('ищем: энергощит, СС, урон героя', 'как у героя', 'подбирает программа'))
        for sid in ('es', 'own_stat'):
            self.js('(document.querySelector(\'[data-seekx="hero||%s"]\').click(), 1)' % sid)
        self.until('%s.length === 1' % (self.CHIPS % J('hero||')), 'плашки не ушли')
        self.assertEqual((self.how('hero'), self.how('helmet'), self.how('boots'), self.how('flask-mana')),
                         ('ищем: урон героя', 'как у героя', 'как у героя', 'подбирает программа'))
        self.leave()
        self.assertNotIn('Урон героя', self.offered('boots', 'урон героя'))

    def test_no_more_than_the_file_takes(self):
        """Свойств у места — не больше, чем принимает файл плана: набрали столько — поля больше нет, убрали одно — оно вернулось."""
        import seek
        self.assertIn('SEEK_MAX = %d;' % seek.MAX, '\n'.join(page('admin.html')))
        self.card('body')
        self.go(self.field('body'))
        self.letters('сопротивление хаосу')
        self.until('document.querySelector(".pk-list .pk-row")', 'выдачи нет')
        self.hit('Enter')
        self.until('%s.length === 12' % (self.CHIPS % J('body||')), 'плашка не встала')
        self.assertFalse(self.js('!!' + self.field('body')))
        self.js('(document.querySelector(\'[data-seekx="body||life"]\').click(), 1)')
        self.until(self.field('body'), 'поле не вернулось')

    def test_each_period_has_its_own(self):
        """У места с двумя периодами — две строки «Ищем»; свёрнутая строка говорит обе по порядку. Период перенесли — «Ищем» идёт за ним, убрали —
        уходит и оно."""
        self.card('body')
        first, second = self.chips('body'), self.chips('body', 'trial')
        self.assertEqual((len(first), second), (11, ['life']))
        self.assertTrue(self.how('body').endswith(' → здоровье · Полные латы'), self.how('body'))
        self.assertRegex(self.how('body'), '^ищем: здоровье, броня, уклонение')
        choose = '((s, v) => { s.value = v; s.dispatchEvent(new Event("change", {bubbles: true})); return 1; })(document.querySelector(%s), %s)'
        self.js(choose % (J('[data-wfrom="body|trial"]'), J('maps')))
        self.until('document.querySelector(%s)' % J('[data-wfrom="body|maps"]'), 'период не переехал')
        self.assertEqual((self.chips('body'), self.chips('body', 'trial'), self.chips('body', 'maps')), (first, [], ['life']))
        self.js('(document.querySelector(%s).click(), 1)' % J('[data-wrm="body|maps"]'))
        self.until('!document.querySelector(%s)' % J('[data-wfrom="body|maps"]'), 'период не убран')
        self.assertEqual((self.chips('body'), self.chips('body', 'maps')), (first, []))
        self.assertNotIn('→', self.how('body'))

    def test_place_without_its_own(self):
        """Своего у места нет — строка говорит, чьё слово действует: героя, если его свойство на этом месте бывает, иначе — подбирает программа."""
        self.card('hero')
        self.assertEqual((self.how('hero'), self.how('helmet')), ('ищем: энергощит, СС', 'как у героя'))
        self.js('(document.querySelector(\'[data-seekx="hero||es"]\').click(), 1)')
        self.until('%s.length === 1' % (self.CHIPS % J('hero||')), 'плашка не ушла')
        self.assertEqual((self.how('helmet'), self.how('body').startswith('ищем: ')), ('подбирает программа', True))

    def test_step_that_is_sought_from(self):
        """Шаг, с которого на месте ищут своё, не убрать: сказано, кто на него ссылается."""
        self.open('/admin#route', 'document.querySelector("#app [data-rmore=trial]")')
        self.js('(document.querySelector("[data-rmore=trial]").click(), document.querySelector("[data-rsx=trial]").click(), 1)')
        self.assertIn('«Ищем» места «Нательный доспех»', self.js('document.getElementById("msg").textContent'))

    def test_finding_opens_the_place(self):
        """«Проверка билда»: свойства на месте не бывает — «открыть» ведёт в карточку этого места."""
        self.open('/admin#build', 'document.querySelector("#app [data-goslot=body]")')
        self.assertIn('Не получить: Мана на месте «Нательный доспех» не бывает', self.js('document.getElementById("checkbody").textContent'))
        self.js('(document.querySelector("#app [data-goslot=body]").click(), 1)')
        self.until(self.field('body'), 'карточка места не открыта')
        self.assertIn('Не получить: Мана', self.js('document.querySelector(\'[data-fndp="body"]\').textContent'))


class PlaySweepTest(PlayPages):
    """Каждая кнопка «Игры», «Крафта» и «Разбора»: страница собралась заново — курсор на ней же; её нажали — он на странице не пропал.
    До 25.12.2026 его теряли десять видов кнопок «Игры» из тринадцати («Исправить»)."""
    LIB = '''(() => { const own = e => (e.tagName === 'SUMMARY' ? e.parentNode : e);
      const data = e => own(e).getAttributeNames().filter(a => a.startsWith('data-') && !['data-me', 'data-next', 'data-pkfull'].includes(a));
      window.kindOf = e => (e.closest('#hbar') ? 'шапка' : (e.closest('section[id], #cmp, #pts, #way, #ctx') || {id: ''}).id) + ' ' + e.tagName.toLowerCase() +
        (data(e).map(a => ' ' + a.slice(5)).join('') || ' ' + (e.dataset.me || e.id).split(':')[0]);
      window.lastOf = k => %(can)s.filter(e => kindOf(e) === k).at(-1);
      window.kinds = () => [...new Set(%(can)s.map(kindOf))];
      return 1; })()'''
    # Enter уводит со страницы: режим, язык, название нового плана
    AWAY = re.compile(r' mode$| lang$|^шапка a | input nw$')

    def scene(self, url):
        self.page(url, 'slot:weapon:', 'skill:spark', windows=True)
        self.js(self.LIB % {'can': self.CAN})
        self.hit('Tab')

    def sweep(self, url, least):
        self.copy()
        self.scene(url)
        met, lost, queue = {}, {}, self.js('kinds()')
        while queue:
            kind = queue.pop(0)
            el, met[kind] = 'lastOf(%s)' % J(kind), None
            if not self.js('!!' + el):
                self.copy()
                self.scene(url)
                if kind.startswith('ctx '):
                    self.menu()
                if not self.js('!!' + el):
                    continue            # его убрало нажатие, а не перерисовка: было на прежнем шаге
            was = self.js('(e => { e.scrollIntoView({block: "center"}); e.focus(); return %s; })(%s)' % (self.WHO % 'e', el))
            twin = '%s.filter(e => %s === %s).indexOf(document.activeElement)' % (self.CAN, self.WHO % 'e', J(was))
            n = self.js(twin)
            self.again()
            if (self.who(), self.js(twin)) != (was, n):
                lost[kind + ', страница собралась сама'] = self.who() or 'нигде'
            if not self.AWAY.search(kind):
                self.js('(window.shift += 1000, 1)')         # «Шаг пройден» нажимается не сразу, как встал
                self.hit('ArrowDown' if ' select' in kind else 'Enter')
                self.js('(window.shift += 1200, 1)')
                self.calm()
                if ' input ' in kind:        # строка выбрана — поле отпущено, а дальше идёт Tab
                    self.hit('Tab')
                met[kind] = self.who()
                if not met[kind]:
                    lost[kind + ', нажата'] = 'нигде'
            # что раскрыло это нажатие — сразу, пока открыто
            queue = [k for k in self.js('kinds()') if k not in met and k not in queue] + queue
        self.assertEqual(lost, {})
        self.assertGreaterEqual(len(met), least, sorted(met))
        return met

    def test_every_control_of_the_run_page(self):
        met = self.sweep('/', 30)
        for word in ('strip', 'peek', 'move', 'goal', 'hold', 'open', 'skill', 'shut', 'set', 'holes', 'lvsel', 'map', 'ctx', 'cfg', 'lgt', 'jump', 'cxnew', 'nw'):
            self.assertTrue([k for k, to in met.items() if word in k.split() and to], word)

    def test_every_control_of_the_craft_page(self):
        met = self.sweep('/craft', 12)
        self.assertTrue([k for k, to in met.items() if 'pm' in k.split() and to])

    def test_every_control_of_the_review(self):
        met = self.sweep('/review', 14)
        for word in ('step', 'run', 'act', 'part', 'cmp', 'rvo', 'lag'):
            self.assertTrue([k for k, to in met.items() if word in k.split() and to], word)


class PlayCursorTest(PlayPages):
    """Где именно курсор «Игры», «Крафта» и «Разбора»: после нажатия, пока страница собирается сама и пока играют."""
    GONE, BACK = CursorRuleTest.GONE, CursorRuleTest.BACK

    def undo(self, *goals):
        for g in goals:
            self.mark(goal=g, status=0)

    def test_steps_are_turned(self):
        """«…» полоски шагов: Enter за Enter листает дальше, а некуда — курсор на крайнем шаге. «К текущему» — на текущем."""
        self.page()
        for me, last in (('strip:on', 'maps'), ('strip:back', 'beach')):
            self.go('document.querySelector(\'[data-me="%s"]\')' % me)
            seen = []
            while self.js('document.activeElement.dataset.me') == me and len(seen) < 9:
                seen.append(self.js('document.activeElement.dataset.strip'))
                self.hit('Enter')
            self.assertGreater(len(set(seen)), 1)
            self.assertEqual((self.who(), self.visible()), ('button peek=' + last, True))
        for away, home in (('[data-me="strip:on"]', 'strip:home'), ('[data-peek="level-12"]', 'peek')):
            self.enter('document.querySelector(\'#s-route %s\')' % away)
            self.assertEqual(self.enter('document.querySelector(\'[data-me="%s"]\')' % home), 'button peek=clearfell', away)

    def test_goals_are_marked(self):
        """Цель шага отмечена и осталась на карточке — курсор на ней, и Enter отметку снимает. Цель прежнего шага отмечена и с карточки ушла
        — курсор на следующей такой же, а после последней — где угодно, но не на «Шаг пройден»."""
        self.page()
        goals = lambda how: self.js('[...document.querySelectorAll("#s-route [data-goal]%s")].map(x => x.dataset.goal)' % how)      # noqa: E731
        now, late = goals(':not(.u-overdue)'), goals('.u-overdue')
        self.assertGreater(min(len(now), len(late)), 1)
        self.addCleanup(self.undo, *now, *late)
        el = 'document.querySelector(\'#s-route [data-goal="%s"]\')'
        for goal in now:
            self.go(el % goal)
            for done in (True, False):
                self.enter()
                self.assertEqual(self.js('[document.activeElement === %s, document.activeElement.matches(".u-done")]' % el % goal), [True, done], self.who())
        self.go(el % late[0])
        for left in (late[1:][n:] for n in range(len(late))):
            self.enter()
            self.assertEqual(goals('.u-overdue'), left)
            self.assertRegex(self.who(), '^button goal=%s ' % left[0] if left else r'^(?!.* move=)\S')

    def test_gems_and_sockets(self):
        """Камень вставили и вынули, гнездо открыли и закрыли — курсор всё время на нём: Enter отменяет то, что сделал."""
        self.page(skill='skill:spark')
        for me, on in (('gem:spark-a', '.u-done'), ('hole3', ':not(.sk-shut)')):
            with self.subTest(me):
                el = 'document.querySelector(\'#s-skills [data-me$=":%s"]\')' % me
                self.go(el)
                for want in (True, False):
                    self.enter()
                    self.assertEqual(self.js('[document.activeElement === %s, document.activeElement.matches(%s)]' % (el, J(on))), [True, want], self.who())

    def test_cards(self):
        """Карточку закрыли её крестиком — курсор на плитке; сравнение в ней убрали, предмет надели или сняли — на крестике карточки."""
        for kind, tile in (('open', 'slot:weapon:'), ('skill', 'skill:spark')):
            with self.subTest(tile):
                self.page()
                self.assertEqual(self.enter('document.querySelector(\'[data-%s="%s"]\')' % (kind, tile)), 'button %s=%s' % (kind, tile))
                self.assertEqual(self.enter('document.querySelector("#app [data-shut]")'), 'button %s=%s' % (kind, tile))
        self.copy()
        row = hp.state(self.port)['copy']['pick']
        self.page(holder=row)
        self.assertEqual(self.enter('document.querySelector("#app [data-copydrop]")'), 'button shut=item me=shut:item')
        self.copy()
        self.page(holder=row)
        for deed in ('wear', 'forget'):
            self.assertEqual(self.enter('document.querySelector("#app [data-%s]")' % deed), 'button shut=item me=shut:item')

    def test_item_is_worn_in_the_window(self):
        """«Надеть» в окне сравнения — курсор на его крестике: окно уже говорит «Надето». Закрыли и его — курсор там, где был до окна. Надели
        клавишей в игре, а курсор был на крестике, — он там и остался. Скопировали то, чего не наденешь, — «Надеть» нет, курсор на крестике."""
        for kind, name in (('wear', 'Острый'), ('copydrop', 'Прочный')):
            with self.subTest(kind):
                self.copy(name=name)
                self.page(windows=True)
                self.until('document.querySelector("#cmp:not([hidden]) [data-wear]") && !document.querySelector("#cmp .cx-spin")', 'окна нет')
                self.calm()
                was = self.go('(all => all[all.indexOf(document.querySelector("#cmp .pshut")) - 1])(%s)' % self.CAN)
                self.go('document.querySelector("#cmp [data-%s]")' % kind)
                if kind == 'wear':
                    self.enter()
                else:
                    self.mark(wear={'row': hp.state(self.port)['copy']['pick']})
                    self.calm()
                self.assertEqual(self.who(), 'button cmpclose= me=shut:cmp')
                self.assertEqual((self.enter(), self.js('document.getElementById("cmp").hidden')), (was, True))
        # курсор на «Надеть», и скопировали другой предмет: кнопка — о предмете в окне, и курсор на ней. Строка лога — тоже
        self.copy(name='Крепкий')
        self.until('document.querySelector("#cmp:not([hidden]) [data-wear]")', 'окна нет')
        self.calm()
        where = self.go('document.querySelector("#cmp [data-wear]")')
        self.push()
        self.again()
        self.assertEqual(self.who(), where)
        self.copy(name='Быстрый')
        self.until('document.querySelector("#cmp [data-wear]") && document.getElementById("cmp").textContent.includes("Быстрый")', 'второго предмета нет')
        self.calm()
        self.assertEqual(self.who(), where)
        self.app.take_copy(itemtext.Client(self.app.catalog, 'ru').item('Broadhead Quiver', 'normal'))
        self.until('!document.querySelector("#cmp [data-wear], #cmp .cx-spin")', 'ответа нет')
        self.assertEqual(self.who(), 'button copydrop= k=copydrop me=shut:cmp')

    def test_atlas_question(self):
        """«Атлас уже открыт?»: ответили — курсор на кнопке у карты, которой вопрос открывают снова."""
        self.addCleanup(self.mark, moveTo='clearfell')
        self.mark(moveTo='maps')
        self.mark(atlasFrom={'run': ''})
        self.page()
        other, ask = next(r['id'] for r in hp.state(self.port)['runs'] if not r['current']), 'button atlasask='
        self.js('''(real => { JSON.parse = (...a) => { const got = real(...a);
          if (got && got.atlas) got.atlas.offers = [{run: %s, names: ['Лира'], nodes: 3, last: 0}]; return got; }; return 1; })(JSON.parse)''' % J(other))
        self.push()
        self.calm()
        for run in (other, ''):
            self.assertEqual(self.enter('document.querySelector("[data-atlasask]")'), ask)
            self.assertEqual(self.enter('document.querySelector(\'[data-afrom="%s"]\')' % run), ask, run)

    def test_list_of_the_craft_page(self):
        """«Крафт»: «Показать» и «Скрыть» — одна и та же кнопка."""
        self.page('/craft')
        self.go('document.querySelector("#app [data-pm=open]")')
        for to in ('shut', 'open'):
            self.assertEqual(self.enter(), 'button pm=%s me=pm' % to)

    def test_page_follows_the_cursor(self):
        """Строка лога сменила шаг, и карточка шага стала выше: то, на чём курсор, ушло бы за край экрана — страница идёт за ним."""
        self.addCleanup(self.mark, moveTo='clearfell')
        self.mark(moveTo='level-12')
        self.page()
        where = self.go('document.querySelector("#s-skills [data-skill]")')
        top = 'document.activeElement.getBoundingClientRect().top'
        self.js('(scrollBy(0, document.activeElement.getBoundingClientRect().bottom - innerHeight + 4), 1)')
        self.assertTrue(self.visible())
        was = self.js(top + ' + scrollY')
        self.mark(moveTo='clearfell')
        self.calm()
        self.assertGreater(self.js(top + ' + scrollY'), was + 20)
        self.assertEqual((self.who(), self.visible()), (where, True))

    def test_wheel_is_not_undone(self):
        """Курсор в закреплённой шапке или наполовину под ней, страницу прокрутили колесом — строка лога её не двигает."""
        for url, head in (('/', '[data-jump="s-skills"]'), ('/craft', '[data-ctx]'), ('/review', '[data-ctx]')):
            with self.subTest(url):
                self.page(url)
                self.js('(document.body.style.paddingBottom = "3000px", 1)')
                where = self.go('document.querySelector(\'#hbar %s\')' % head)
                if url == '/':
                    self.enter()            # страница ушла к разделу
                self.js('(scrollBy(0, 150), 1)')
                was = self.js('scrollY')
                self.assertGreater(was, 100)
                for _ in range(2):
                    self.again()
                    self.assertEqual((self.who(), self.js('scrollY')), (where, was))
        self.page()
        where = self.go('document.querySelector("#s-skills [data-skill]")')
        self.js('(e => { const b = e.getBoundingClientRect(); scrollBy(0, b.top + b.height / 2 - document.getElementById("hbar").getBoundingClientRect().bottom); })'
                '(document.activeElement), 1')
        was = self.js('scrollY')
        self.assertGreater(was, 100)
        self.again()
        self.assertEqual((self.who(), self.js('scrollY')), (where, was))

    def test_step_is_done(self):
        """«Шаг пройден»: курсор на той же кнопке следующего шага, а второе нажатие подряд его не закрывает. «Сделать текущим» — курсор
        на шаге полоски, а не на «Шаг пройден», который встал на то же место. Последний шаг не закрывают — курсор на нём в полоске."""
        self.addCleanup(self.mark, moveTo='clearfell')
        now = lambda: hp.state(self.port)['step']['id']         # noqa: E731
        self.page()
        self.js('(shift += 1000, 1)')
        self.go('document.querySelector("#s-route .nx")')
        self.hit('Enter', held=3)
        self.until('document.querySelector("#s-route .nx").dataset.move === "level-11"', 'шаг не сменился')
        self.hit('Enter')
        self.calm()
        self.assertEqual((now(), self.who()), ('level-10', 'button move=level-11 k=move me=nx'))
        # второго нажатия страница не приняла, и тут же шаг сменил лог: это не ответ на него
        self.mark(moveTo='level-11')
        self.calm()
        self.assertEqual(self.who(), 'button peek=level-11')
        self.mark(moveTo='level-10')
        self.calm()
        self.enter('document.querySelector(\'#s-route [data-peek="level-12"]\')')
        self.assertEqual(self.enter('document.querySelector(\'#s-route [data-me="make"]\')'), 'button peek=level-12')
        self.assertEqual(now(), 'level-12')
        self.mark(moveTo='trial')
        self.calm()
        self.assertEqual((self.enter('document.querySelector("#s-route .nx")'), now()), ('button peek=maps', 'maps'))
        # ушли играть с курсором на «Шаг пройден», и шаги сменил лог: вернулись — Enter и пробел чужой шаг не закроют
        self.mark(moveTo='clearfell')
        self.calm()
        self.go('document.querySelector("#s-route .nx")')
        self.js(self.GONE)
        for step in ('level-10', 'level-11'):
            self.mark(moveTo=step)
            self.calm()
        self.js(self.BACK)
        self.assertEqual(self.who(), 'button peek=level-10')

    def test_window_over_the_page(self):
        """Окно сравнения или карточку камня закрыли — крестиком, клавишей Esc: курсор там, где был, пока в окно не зашли."""
        self.addCleanup(self.mark, moveTo='clearfell')
        self.mark(moveTo='maps')
        words = itemtext.Client(self.app.catalog, 'ru')
        stone = lambda n: self.app.take_copy(words.stone(n, 'MapMonsterDamageAsFire'))          # noqa: E731
        item = lambda n: self.copy(name='Острый' + 'ый' * n)            # noqa: E731
        for box, take, says in (('cmp', item, lambda n: 'Острый' + 'ый' * n + ' '), ('way', stone, lambda n: 'Камень %d ' % n)):
            for n, name in enumerate(('Enter', 'Escape'), 3):
                with self.subTest(box, name=name):
                    self.page(windows=True)
                    self.js('(shift += 1000, 1)')           # новое окно — сверху, его и закрывает Esc
                    take(n)
                    shut = 'document.querySelector("#%s:not([hidden]) .pshut")' % box
                    self.until('%s && document.getElementById("%s").innerText.includes(%s) && !document.querySelector("#%s .cx-spin")' % (
                        shut, box, J(says(n)), box), 'окна нет')
                    self.calm()
                    was = self.js(self.WHO % '(all => all[all.indexOf(%s) - 1])(%s)' % (shut, self.CAN))
                    self.go(shut)
                    self.hit(name)
                    self.assertEqual((self.js('!' + shut), self.who(), self.visible()), (True, was, True))

    def test_level_is_chosen_by_keys(self):
        """Уровень камня выбирают стрелками: страница ждёт, пока они стихнут, спрашивает программу один раз — и курсор в том же списке. Enter
        принимает выбор сразу, и второй сразу за ним не пропадает."""
        self.page(skill='skill:spark')
        sel = 'document.querySelector("#app select.lvs")'
        where, was = self.go(sel), self.js(sel + '.value')
        self.hit('ArrowUp')
        self.hit('End')
        want = self.js(sel + '.value')
        self.push()
        self.js('(window.old = %s, timeApply(false), 1)' % sel)
        self.assertEqual(self.js('[old.isConnected, asked.length]'), [True, 0])
        self.js('(shift += 1200, 1)')
        self.until('!old.isConnected', 'выбор не принят')
        self.calm()
        self.assertEqual(self.js('asked.map(x => JSON.parse(x).set.to)'), [want])
        self.assertEqual((self.who(), self.js(sel + '.value')), (where, want))
        self.assertNotIn(want, ('', was))
        for n, name in enumerate(('ArrowUp', 'End'), 2):
            self.hit(name)
            self.hit('Enter')
            self.calm()
            self.assertEqual((self.js('asked.length'), self.who()), (n, where))
        self.assertEqual(self.js(sel + '.value'), want)
        # выбрали мышью — из списка вышли, как и прежде
        self.js('(s => { shift += 5000; document.body.dispatchEvent(new Event("pointerdown", {bubbles: true})); s.focus(); s.selectedIndex = 1; '
                's.dispatchEvent(new Event("change", {bubbles: true})); return 1; })(%s)' % sel)
        self.calm()
        self.assertEqual(self.who(), '')

    def test_nobody_is_at_the_window(self):
        """Играют: окно программы не впереди. На строки лога страница не ставит курсора и не двигается; вернулись — он на своём месте."""
        self.page(skill='skill:spark')
        where = self.go('document.querySelector(\'#s-skills [data-me$=":gem:spark-b"]\')')
        self.js(self.GONE)
        self.js('(scrollTo(0, 0), 1)')
        for _ in range(3):
            self.again()
        self.assertEqual((self.who(), self.js('[focused, scrollY]')), ('', [0, 0]))
        self.js(self.BACK)
        self.assertEqual(self.who(), where)

    def test_after_the_mouse(self):
        """Щёлкнули мышью: курсора нет, сколько бы раз страница ни собралась, и клавиши, которыми не ходят, его не ставят. А Tab идёт
        дальше с того места, где щёлкнули."""
        self.page()
        el = 'document.querySelector("#s-skills [data-skill]")'
        self.release(self.press(el))
        for name in ('Shift', 'Alt', 'PageDown', 'Escape'):
            self.hit(name)
            self.again()
            self.assertEqual(self.who(), '', name)
        want = self.after(el)
        self.hit('Tab')
        self.assertEqual(self.who(), want)
        self.again()
        self.assertEqual(self.who(), want)

    def test_gem_field(self):
        """«Вставить камень поддержки»: курсор в поле, и строки лога его там оставляют. Ушли клавишей Tab — не возвращают. Камень выбран
        или поле закрыто — курсор на кнопке, с которой начали; вынут — тоже, хоть все гнёзда и были заняты и кнопки не было."""
        self.page(skill='isk:Mana Drain')
        add = 'document.querySelector("#app [data-sockadd]")'
        field = lambda: self.js('document.activeElement.matches(".isk-q") && [document.activeElement.value, document.activeElement.selectionStart]')      # noqa: E731
        button = self.enter(add)
        self.assertEqual(field(), ['', 0])
        self.write('а')
        self.again()
        self.assertEqual(field(), ['а', 1])
        self.js(self.GONE)
        self.again()
        self.assertEqual(self.js('focused'), 0)
        self.js(self.BACK)
        self.assertEqual(field(), ['а', 1])
        self.hit('Tab')
        there = self.who()
        self.assertIn('sockpick=', there)
        self.again()
        self.assertEqual(self.who(), there)
        self.hit('Enter')               # вставлен
        self.calm()
        button = self.who()
        self.assertEqual(self.js('document.activeElement === ' + add), True, button)
        self.hit('Enter')
        self.calm()
        self.hit('Escape')
        self.assertEqual(self.who(), button)
        for _ in range(9):
            if not self.js('!!' + add):
                break
            self.enter(add)
            self.hit('Tab')
            self.enter()
            self.assertTrue(self.who())
        self.assertGreater(self.js('document.querySelectorAll("#app [data-sock]").length'), 2)
        self.assertEqual(self.enter('document.querySelector("#app [data-sock]")'), button)       # вынут
        # щёлкнули мышью — курсор в поле и так, и строка лога его там оставляет
        self.release(self.press(add))
        self.calm()
        for _ in range(2):
            self.assertEqual(field(), ['', 0])
            self.again()

    def test_boss_field(self):
        """«Карта или босс»: пока курсор в поле, строки лога страницу не двигают. Уход из поля собирает строки под ним заново, а Tab всё
        равно доводит — до того, что под полем стоит."""
        self.addCleanup(self.mark, moveTo='clearfell')
        self.mark(moveTo='level-14')
        self.page()
        self.js('(document.querySelector(\'details[data-bz^="t:"] > summary\').click(), 1)')
        self.calm()
        field = 'document.querySelector(".bz-find input[data-pick]")'
        where = self.go(field)
        self.js('(scrollBy(0, 40), 1)')
        was = self.js('scrollY')
        self.assertGreater(was, 20)
        for _ in range(3):
            self.again()
            self.assertEqual((self.who(), self.js('scrollY')), (where, was))
        self.hit('ArrowDown')
        self.hit('Enter')
        self.calm()
        self.until('document.querySelector(".bz-res button, .bz-res summary")', 'боя карты нет')
        self.assertEqual(self.who(), '')
        want = self.after(field)
        self.go(field)
        self.hit('Tab')
        self.assertEqual((self.who(), self.visible()), (want, True))
        self.assertTrue(self.js('!!document.activeElement.closest(".bz-res")'))

    def test_space_is_not_lost(self):
        """Пробел нажат, и до того, как его отпустили, пришла строка лога: страница ждёт, и нажатие засчитано."""
        self.page()
        tile = 'document.querySelector("#s-skills [data-skill]")'
        where = self.go(tile)
        for kind, text in (('keyDown', {'text': ' '}), ('keyUp', {})):
            if kind == 'keyUp':
                self.push()
                self.until('held', 'состояние пришло, а страница его не отложила')
            self.tab.call('Input.dispatchKeyEvent', type=kind, key=' ', code='Space', windowsVirtualKeyCode=32, **text)
        self.until('document.querySelector("#s-skills [data-card]")', 'нажатие пропало')
        self.assertEqual(self.who(), where)

    def test_review_lists(self):
        """«Разбор»: герой и акт выбраны в списке клавишей Enter — курсор на кнопке, что его открыла. Героев для сравнения отмечают
        подряд: список открыт, и курсор на том же герое."""
        self.page('/review')
        rows = lambda box, n: 'document.querySelectorAll("#%s button:not(:disabled)")[%d]' % (box, n)        # noqa: E731
        for opener, box in (('rv-hpick', 'rv-hlist'), ('rv-actb', 'rv-alist')):
            with self.subTest(box):
                self.enter('document.getElementById(%s)' % J(opener))
                self.enter(rows(box, 0))
                self.assertEqual(self.js('[document.activeElement.id, !!document.querySelector("#%s:not([hidden])")]' % box), [opener, False])
        self.page('/review')
        self.enter('document.getElementById("rv-cmph")')
        for on in ('true', 'false'):
            where = self.enter(rows('rv-blist', 1))
            self.assertRegex(where, '^button me=run:')
            self.assertEqual(self.js('[document.activeElement === %s, document.activeElement.ariaSelected]' % rows('rv-blist', 1)), [True, on])
        self.hit('Escape')
        self.assertEqual(self.js('document.activeElement.id'), 'rv-cmph')

    def test_review_is_taken_anew(self):
        """«Разбор» после захода в игру берётся заново: сверху встал ход отставания, снизу новый шаг — а курсор на том же."""
        self.page('/review')
        self.js('''(real => { window.cut = true; JSON.parse = (...a) => { const got = real(...a);
          if (cut && got && got.hero && got.hero.steps) { got.hero.steps.pop(); got.hero.steps[0].g = 0; }
          return got; }; return 1; })(JSON.parse)''')
        for me in ('again', 'cmp:plan', 'acts:', 'step:beach'):
            with self.subTest(me):
                self.js('(cut = true, 1)')
                self.again()
                self.assertFalse(self.js('!!document.querySelector(\'[data-me="lag"]\')'))
                where = self.go('document.querySelector(\'#app [data-me^="%s"]\')' % me)
                self.js('(cut = false, 1)')
                self.again()
                self.assertTrue(self.js('!!document.querySelector(\'[data-me="lag"]\')'))
                self.assertEqual(self.who(), where)

    def test_header_menus(self):
        """«Герои и планы», «Настройки» и язык — те же, что в «Редакторе»: Esc возвращает на кнопку, что открыла."""
        self.page()
        self.menus()

    def test_questions_of_the_menu(self):
        self.page()
        self.questions()

    def test_new_plan_by_letters(self):
        self.page()
        self.new_plan()


class PlayPendingTest(PlayPages):
    """Герой зашёл на карту шага впереди: страница показывает её карточку и отсчёт до смены шага."""

    @classmethod
    def plan(cls):
        route, build, groups = super().plan()
        route['steps'][-1:-1] = [{'id': 'vale', 'zone': 'G1_5', 'name': 'Красная долина'}]
        return route, build, groups

    def test_early_step(self):
        """«К текущему» и «показать её» — одна и та же кнопка; «Сменить шаг» — курсор на этом шаге полоски, а не на «Шаг пройден», который
        встал на то же место."""
        self.enterContext(mock.patch.object(core, 'TOUCH_SECONDS', 3600))       # за время теста отсчёт не выйдет
        with self.app.cond:
            with open(self.app.log_path, 'a', encoding='utf-8') as log:
                log.write(''.join(time.strftime('%Y/%m/%d %H:%M:%S') + ' 1 a [' + x + '\n' for x in (
                    'DEBUG Client 1] Generating level 5 area "G1_5" with seed 9', 'INFO Client 1] [SCENE] Set Source [Красная долина]')))
            self.app.poll_log()
        self.page()
        pend = 'document.querySelector(\'#s-route [data-me="pend"]\')'
        self.until(pend, 'карточки карты впереди нет')
        self.go(pend)
        for want in ('show', 'hide'):
            self.enter()
            self.assertEqual(self.who(), 'button pendoff=%s me=pend' % want)
        self.assertEqual(self.enter('document.querySelector(\'#s-route [data-me="go"]\')'), 'button peek=vale')
        self.assertEqual(hp.state(self.port)['step']['id'], 'vale')


class RowNumberTest(Keys):
    """Строку на странице зовут по id, а не по номеру. Правка сдвигает номера сразу, а новая страница приходит чуть позже, и
    нажатие, пришедшее раньше неё, достаётся соседней строке: так «Удалить» на «Этапах» убирал соседний этап (25.12.2026).
    Номер в разметке есть — его имя стоит здесь, с причиной, почему он верен и на прежней странице."""
    WATCH, open = PagesTest.WATCH, PagesTest.open
    MAY = {
        'место этапа в ряду: renumber пишет новое сразу после правки':
            'name from del kind ver',
        'порядок этих строк меняет только кнопка, а она собирает страницу сама, в том же деле':
            'smv rtx sdn sdx sdlx pick:tz pick:def pick:new',
        'не номер строки: куда сдвинуть (−1, 1), вариант награды или узла, атрибут, дерево':
            'mv rmv gmv opt topt tattr tact tkind',
    }
    # все имена с голым числом; у поля выбора — вид поля. pk — то же имя, что pick, для курсора
    SHOWN = '''(() => {
      const can = q => [...document.querySelectorAll(q)].filter(x => x.getClientRects().length && !x.disabled && x.tabIndex >= 0);
      for (const q of ['[data-smore]', '[data-rmore]', '[data-more]']) {
        for (let b, n = 0; n < 60 && (b = can('#app ' + q).find(x => x.textContent.trim() === '⋯')); n++) b.click();
      }
      return [...new Set([...document.querySelectorAll('#app *')].flatMap(e => [...e.attributes])
        .filter(a => a.name.startsWith('data-') && a.name !== 'data-pk' && /(^|[:|])-?\\d+(?=$|[:|])/.test(a.value))
        .map(a => (a.name === 'data-pick' ? 'pick:' + a.value.split(':')[0] : a.name.slice(5))))]; })()'''

    @staticmethod
    def written(text):
        """Имена, в которые страница пишет номер в ряду: второе имя у .map((x, i) => …)."""
        number = set(re.findall(r'\.(?:map|forEach|flatMap)\(\((?:\[[^\]]*\]|\{[^}]*\}|\w+), (\w+)\)', text))
        return {name for name, value in re.findall(r'data-([a-z]+)="((?:[^"$]|\$\{(?:[^{}]|\{[^{}]*\})*\}|\$)*)"', text)
                if number & set(re.findall(r'\$\{(?:esc\()?(\w+)(?: \+ 1)?\)?\}', value))}

    def test_new_button_with_a_row_number_is_named(self):
        known = {x for names in self.MAY.values() for x in names.split()}
        met = self.written('\n'.join(page('admin.html')))
        self.assertLessEqual({'del', 'smv', 'rtx'}, met)
        for tab in ('build', 'tree', 'route', 'stages', 'items', 'gems', 'other'):
            self.open('/admin#' + tab, 'document.querySelector("#app [data-more], #app [data-smore], #app input")')
            met |= set(self.js(self.SHOWN))
            self.leave()
        self.assertLessEqual({'kind', 'ver', 'pick:tz', 'gmv'}, met)
        self.assertEqual(met - known, set(), 'строку зовут по номеру: зовите по id, или пусть renumber пишет новый сразу, — и впишите в MAY')

    def test_waiting_page_is_called_as_the_new_one(self):
        """Этап сменил шаг начала и переехал: каждое имя в карточках на прежней странице — уже то, каким его соберёт новая."""
        self.open('/admin#stages', 'document.querySelector("#app [data-from]")')
        self.js('document.querySelector("#app [data-add=stage]").click()')
        self.js(self.SHOWN)
        # {карточка: {имя без чисел: значения}}: вид, которого на новой странице у этапа нет (атлас до карт), не в счёт
        self.js('''window.names = () => Object.fromEntries([...document.querySelectorAll('#app .stage')].map(c => {
          const out = {};
          for (const e of c.querySelectorAll('*')) for (const a of e.attributes) {
            if (a.name.startsWith('data-') && !['data-cur', 'data-idle'].includes(a.name)) (out[a.name + '=' + a.value.replace(/\\d+/g, '#')] ??= new Set()).add(a.value);
          }
          return [c.dataset.anchor, Object.fromEntries(Object.entries(out).map(([k, v]) => [k, [...v].sort()]))]; })), 1''')
        self.drawn(lambda: self.js('''(s => { window.was = names(); s.value = [...s.options].filter(o => o.value)[0].value;
          s.dispatchEvent(new Event('change', {bubbles: true})); window.old = names(); return 1; })([...document.querySelectorAll('#app [data-from]')].at(-1))'''))
        was, old, new = self.js('was'), self.js('old'), self.js('names()')
        self.assertNotEqual(list(was), list(new), 'этап не переехал')
        self.assertGreater(sum(old[c][k] != was[c][k] for c in old for k in old[c]), 8)
        for card in new:
            same = [k for k in old[card] if k in new[card]]
            self.assertGreater(len(same), 8)
            self.assertEqual({k: old[card][k] for k in same}, {k: new[card][k] for k in same}, card)


if __name__ == '__main__':
    unittest.main()
