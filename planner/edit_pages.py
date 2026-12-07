# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверка редактора плана настоящими нажатиями — одной командой, на пробной странице:

    python -X utf8 planner/edit_pages.py [--port N] [--planner <папка>] [--project <папка>] [--out <папка>] [--keep]

Зачем. Поле названия цели (предмет слота, умение, камень поддержки) — оно же поиск по вещам игры: набранное сразу
становится названием, строка выдачи называет цель вещью игры. Ошибка, найденная 2026-12-01: у уже записанной цели
выбранная строка держалась мгновение, а названием вставал набранный запрос — «Средо» вместо «Средоточие (Concentrated
Area)». Причина: когда страница в фокусе, браузер шлёт полю, которое уходит (курсор увели, поле убрала перерисовка),
событие «правка закончена» с тем, что в нём набрано. Проверка, которая ставит значение поля из кода или работает в
странице без фокуса, этого не видит вовсе. Поэтому здесь страница в фокусе, как окно программы у игрока
(Emulation.setFocusEmulationEnabled), буквы печатаются клавишами, строка выдачи нажимается мышью или берётся стрелкой
и Enter (Input.dispatchKeyEvent, Input.dispatchMouseEvent).

Что делает. Пробная папка (временная, как у hostile_pages.py): план проекта с вымышленными фильтрами — свой план героя
«Проба»; сервер программы (server.py этой папки или --planner) на свободном порту 4771–4779; Chrome без окна. На каждый
случай план возвращается к исходному и редактор открывается заново. После действия нажимается «Сохранить» — название
читается из записанного файла плана: верно то, что записалось.

Случаи (цели берутся из плана сами: первое умение с камнем поддержки, первый предмет, названный базой игры):
  * записанный камень поддержки, умение, предмет: набрать начало другого названия и взять строку выдачи — мышью и
    стрелкой с Enter; названием становится строка, курсор из поля уходит, выдача закрыта;
  * предмет: база другого класса (её класс добавляется в период слота);
  * новый камень поддержки («Добавить камень поддержки»): то же;
  * своё название: набрать и уйти по Tab или Enter — остаётся набранное;
  * запрос и Esc — название, каким было; сохранять нечего;
  * камень поддержки, которого игра не знает: строка-замечание под ним; выбрана строка выдачи — замечания нет;
  * выдача камней без служебных записей игры («[DNT…] …», «Playtest …»);
  * шаг цели по стату буквами названия: список находит шаг целиком, строка встаёт на своё место по маршруту, когда
    клавиши стихли, курсор остаётся в её списке шага;
  * список-действие («Добавить период: с какого шага…») буквами: одно действие, с найденным шагом;
  * буквы в списке шага и сразу «Сохранить»: записан найденный шаг;
  * свой список слота на «Этапах» (самоцветы, слот вещей): по фокусу — статы, которые на слоте бывают, и ниже все
    свойства игры, которые несут предметы слота (у самоцветов — вид словом: «Сапфир»), без обрезки; набор сужает
    выдачу; свойство, которое список слота уже считает, — без выбора («уже в списке слота»); строка, которую стат
    считает слоем модели героя («…от фокуса в руках»), помечена «уже в стате «…»», а если список слота этот стат уже
    держит — стоит без выбора; выбранное свойство — мышью и стрелкой
    с Enter — новый свой стат в списке этого слота, общий список этапа — как был.

Итог — строка на случай и «верно N из M»; код выхода 0 — всё верно, 1 — есть ошибки, 2 — проверка не прошла
(сервер, браузер, на странице не нашлось нужной цели)."""
import argparse
import json
import shutil
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hostile_pages as hp  # noqa: E402

KEYS = {'Enter': 13, 'Escape': 27, 'Tab': 9, 'ArrowDown': 40, 'Home': 36}
UNKNOWN = 'Камня поддержки с таким названием в данных игры нет'
ANY = 'подойдёт любая'          # строка группы баз в выдаче и строка «Из игры» предмета, названного группой
G_PROPS = 'свойства игры — выбранное станет своим статом'      # группа свойств в выдаче поля своего списка слота
G_SLOT_DEAD = 'уже в списке слота'                              # группа свойств, которые список слота уже считает
# страница — по-русски (язык страницы помнит браузер): тексты замечаний сверяются как есть
RU_PAGE = "try { localStorage.setItem('lang', 'ru'); } catch (e) { }"


def J(v):
    return json.dumps(v, ensure_ascii=False)


def Q(sel):
    return 'document.querySelector(%s)' % J(sel)


def P(pick):
    """Поле выбора по его data-pick."""
    return Q('[data-pick=%s]' % J(pick))


def stage_lists(stages):
    """Списки статов этапов — id по группам, как их отдаёт редактору программа (buildplan.describe) и как они лежат
    в файле: [(этап, общий список, {слот: свой список})]. Список прежнего вида — как есть."""
    def ids(lst):
        if not isinstance(lst, dict):
            return lst
        return {g: [x.get('id') if isinstance(x, dict) else x for x in lst.get(g) or ()] for g in ('order', 'sum', 'tie')}
    return [(st.get('id'), ids(st.get('stats')), {s: ids(lst) for s, lst in (st.get('slotStats') or {}).items()})
            for st in stages or () if isinstance(st, dict)]


class Editor:
    """Редактор пробной страницы: настоящие нажатия и то, что видно на странице."""

    def __init__(self, dt, port, plan_dir, orig):
        self.dt, self.base, self.plan_dir, self.orig = dt, 'http://127.0.0.1:%d' % port, plan_dir, orig

    # --- страница ---
    def restore(self):
        """План — снова исходный. True — какой-то файл пришлось вернуть."""
        back = False
        for f in self.orig.iterdir():
            if f.is_file() and (self.plan_dir / f.name).read_bytes() != f.read_bytes():
                shutil.copyfile(f, self.plan_dir / f.name)
                back = True
        return back

    def reread(self):
        """Ждать, пока программа перечтёт возвращённый план. Файлы она перечитывает в своём цикле (раз в полсекунды), а
        этапы страница получает из плана в её памяти: открытая раньше страница взяла бы этапы прошлого случая рядом со
        своими статами из файла — и её запись отказала бы («стата … нет в данных игры»)."""
        want = stage_lists(json.loads((self.orig / 'build.json').read_text(encoding='utf-8')).get('stages'))
        for _ in range(80):
            view = json.loads(urllib.request.urlopen(self.base + '/api/build?lang=ru', timeout=120).read().decode('utf-8'))
            if stage_lists(view.get('stages')) == want:
                return
            time.sleep(0.25)
        raise RuntimeError('программа не перечла возвращённый план')

    def open(self, tab):
        """Редактор заново на вкладке tab, план — исходный. Несохранённое прошлого случая сначала отменяется: иначе
        браузер спросил бы, уходить ли со страницы."""
        dt = self.dt
        try:
            dt.js('(() => { const b = %s; if (b && !b.disabled) b.click(); })()' % Q('#reset'))
        except Exception:
            pass
        dt.call('Page.navigate', url='about:blank')
        dt.pump(0.2)
        if self.restore():
            self.reread()
        dt.call('Page.navigate', url=self.base + '/admin#' + tab)
        for _ in range(120):
            dt.pump(0.25)
            try:
                if dt.js('document.querySelectorAll("#app section [data-more], #app section [data-smore], '
                         '#app section [data-sso]").length'):
                    break
            except Exception:
                pass
        else:
            raise RuntimeError('редактор не открылся: вкладка %s' % tab)
        dt.pump(0.3)
        if not dt.js('document.hasFocus()'):
            raise RuntimeError('страница не в фокусе — проверка ничего бы не показала')

    # --- настоящий ввод ---
    def click(self, el_js):
        r = self.dt.js('(() => { const el = %s; if (!el) return null; el.scrollIntoView({block: "center"}); '
                       'const b = el.getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; })()' % el_js)
        if not r:
            raise LookupError('нет элемента: %s' % el_js)
        x, y = r
        self.dt.call('Input.dispatchMouseEvent', type='mouseMoved', x=x, y=y)
        self.dt.call('Input.dispatchMouseEvent', type='mousePressed', x=x, y=y, button='left', buttons=1, clickCount=1)
        self.dt.call('Input.dispatchMouseEvent', type='mouseReleased', x=x, y=y, button='left', buttons=0, clickCount=1)

    def type(self, text):
        for ch in text:
            self.dt.call('Input.dispatchKeyEvent', type='char', text=ch)

    def key(self, name):
        code = KEYS[name]
        base = {'key': name, 'code': name, 'windowsVirtualKeyCode': code, 'nativeVirtualKeyCode': code}
        if name == 'Enter':
            self.dt.call('Input.dispatchKeyEvent', type='keyDown', text='\r', **base)
        else:
            self.dt.call('Input.dispatchKeyEvent', type='rawKeyDown', **base)
        self.dt.call('Input.dispatchKeyEvent', type='keyUp', **base)

    # --- что видно ---
    def names(self, kind):
        """Поля названия вида kind (nb — предмет, ns — умение, nu — камень поддержки): [[чьё поле, что в нём]]."""
        return self.dt.js('[...document.querySelectorAll(\'[data-pick^="%s:"]\')].map(el => [el.dataset.pick, el.value])' % kind)

    def look(self, pick):
        return self.dt.js('(() => { const el = %s, a = document.activeElement; '
                          'return {field: el ? el.value : null, inField: !!(a && a.dataset && a.dataset.pick), '
                          'panels: [...document.querySelectorAll(".pk-list")].filter(p => !p.hidden).length, '
                          'save: !%s.disabled}; })()' % (P(pick), Q('#save')))

    def rows(self, pick):
        return self.dt.js('(() => { const el = %s; if (!el) return []; '
                          'return [...el.parentElement.querySelectorAll(".pk-list .pk-row .pk-n")].map(x => x.textContent); })()' % P(pick)) or []

    def row(self, pick, n):
        return '%s.parentElement.querySelectorAll(".pk-list .pk-row")[%d]' % (P(pick), n)

    def entries(self, pick):
        """Открытая выдача поля по порядку: ['row', название, [метки], свойство ли игры] · ['group', слова] ·
        ['dead', название, [метки]] · ['note', слова]. Закрыта — []."""
        return self.dt.js(
            '(() => { const el = %s, L = el && el.parentElement.querySelector(".pk-list"); if (!L || L.hidden) return []; '
            'const tags = x => [...x.querySelectorAll(".pk-t")].map(t => t.textContent); '
            'return [...L.children].map(x => x.classList.contains("pk-row") '
            '? ["row", (x.querySelector("span") || x).textContent, tags(x), !x.querySelector(".pk-n")] '
            ': x.classList.contains("pk-g") ? ["group", x.textContent] '
            ': x.classList.contains("pk-dead") ? ["dead", x.firstChild ? x.firstChild.textContent : "", tags(x)] '
            ': ["note", x.textContent]); })()' % P(pick)) or []

    def written(self):
        """«Сохранить» и цели записанного файла билда; нечего сохранять — None; программа отказала — её слова."""
        dt = self.dt
        if dt.js('%s.disabled' % Q('#save')):
            return None
        self.click(Q('#save'))
        for _ in range(80):
            dt.pump(0.25)
            done, bad, said = dt.js('(() => { const m = %s; return [%s.disabled, m.classList.contains("bad"), m.textContent]; })()' % (Q('#msg'), Q('#save')))
            if bad:
                return said
            if done:
                return json.loads((self.plan_dir / 'build.json').read_text(encoding='utf-8'))['goals']
        return 'ответа на «Сохранить» нет'

    # --- цели плана на странице ---
    def skill_with_support(self):
        """Раскрыть карточку первого умения, у которого есть названный камень поддержки: (кнопка карточки, его поле)."""
        n = self.dt.js('document.querySelectorAll("#app [data-more]").length')
        for i in range(n):
            more = self.dt.js('document.querySelectorAll("#app [data-more]")[%d].dataset.more' % i)
            self.click(Q('[data-more=%s]' % J(more)))
            self.dt.pump(0.3)
            hit = next((p for p, v in self.names('nu') if v.strip()), None)
            if hit:
                return more, hit
            self.click(Q('[data-more=%s]' % J(more)))
            self.dt.pump(0.2)
        raise LookupError('в плане нет умения с камнем поддержки')

    def named_item(self):
        """Раскрыть карточку первого слота, где есть предмет, названный базой игры: его поле."""
        for i in range(self.dt.js('document.querySelectorAll("#app [data-smore]").length')):
            self.click('document.querySelectorAll("#app [data-smore]")[%d]' % i)
            self.dt.pump(0.3)
            hit = next((p for p, v in self.names('nb') if '(' in v), None)
            if hit:
                return hit
        raise LookupError('в плане нет предмета, названного базой игры')


def run(ed, say):
    """Все случаи. say(название случая, верно ли, подробности)."""
    dt = ed.dt

    def another(pick):
        """Строка выдачи, которой цель ещё не названа, и запрос — начало её названия. Выдача без запроса показывает,
        из чего можно выбрать; строка берётся не первая — чтобы запрос был нужен."""
        cur = ed.look(pick)['field']
        cand = [n for n in ed.rows(pick) if n != cur]
        if not cand:
            raise LookupError('выдача пуста: %s' % pick)
        want = cand[min(7, len(cand) - 1)]
        return want, want.split(' (')[0][:9]

    def pick_case(name, tab, find, how, query=None, new=False):
        """Набрать запрос и взять строку выдачи: мышью (how='mouse') или стрелкой и Enter."""
        ed.open(tab)
        pick = find()
        was = ed.look(pick)['field']
        ed.click(P(pick))
        dt.pump(0.2)
        if query:
            want, q = None, query
        else:
            want, q = another(pick)
        ed.type(q)
        dt.pump(0.3)
        listed = ed.rows(pick)
        if want is None:
            want = listed[0] if listed else None
        if want not in listed:
            return say(name, False, 'запрос %r: строки %r в выдаче нет (%r)' % (q, want, listed[:4]))
        if how == 'mouse':
            ed.click(ed.row(pick, listed.index(want)))
        else:
            for _ in range(listed.index(want) + 1):
                ed.key('ArrowDown')
            ed.key('Enter')
        kind = pick.split(':')[0]
        at0 = ed.names(kind)
        dt.pump(0.8)
        at1 = ed.names(kind)
        if new:
            # у новой цели id после выбора называется по имени: её поле — то, в котором стоит название или запрос
            f0 = next((v for p, v in at0 if v in (want, q)), None)
            f1 = next((v for p, v in at1 if v in (want, q)), None)
            st = ed.look(next((p for p, v in at1 if v in (want, q)), pick))
        else:
            f0, f1, st = dict(at0).get(pick), dict(at1).get(pick), ed.look(pick)
        goals = ed.written()
        if isinstance(goals, list):
            gid = pick.split(':', 1)[1]
            wrote = (next((g.get('title') for g in goals if g['id'] == gid), None) if not new
                     else next((g.get('title') for g in goals if g.get('title') == want), None))
        else:
            wrote = goals
        ok = f0 == want and f1 == want and wrote == want and not st['inField'] and not st['panels']
        say(name, ok, 'было %r · набрано %r · выбрано %r · в поле сразу %r, потом %r · курсор %s · открытых выдач %d · записано %r'
            % (was, q, want, f0, f1, 'в поле' if st['inField'] else 'вне поля', st['panels'], wrote))

    def type_case(name, find, text, end, back=False):
        """Набрать в поле названия text и отпустить клавишей end: остаётся набранное; back — прежнее (Esc)."""
        ed.open('gems')
        pick = find()
        was = ed.look(pick)['field']
        ed.click(P(pick))
        dt.pump(0.2)
        ed.type(text)
        dt.pump(0.2)
        ed.key(end)
        dt.pump(0.8)
        st = ed.look(pick)
        goals = ed.written()
        wrote = next((g.get('title') for g in goals if g['id'] == pick.split(':', 1)[1]), None) if isinstance(goals, list) else goals
        want = was if back else text
        ok = st['field'] == want and not st['panels'] and (wrote is None if back else wrote == want)
        say(name, ok, 'было %r · набрано %r и %s · в поле %r · открытых выдач %d · записано %r'
            % (was, text, end, st['field'], st['panels'], wrote))

    def group_case(name, how):
        """Предмет называют группой баз игры: без запроса группа — первая строка выдачи («Самострелы (Crossbow)» —
        любая база класса); выбор записывает её название, строка «Из игры» карточки говорит, что подойдёт любая база."""
        ed.open('items')
        pick = ed.named_item()
        gid = pick.split(':', 1)[1]
        ed.click(Q('[data-more=%s]' % J(gid)))
        dt.pump(0.3)
        ed.click(P(pick))
        dt.pump(0.3)
        first = dt.js('(() => { const r = %s; return r ? [r.querySelector(".pk-n").textContent, r.querySelector(".pk-d").textContent] : null; })()'
                      % ed.row(pick, 0))
        if not first or ANY not in first[1]:
            return say(name, False, 'первая строка выдачи — не группа: %r' % (first,))
        want = first[0]
        if how == 'mouse':
            ed.click(ed.row(pick, 0))
        else:
            ed.key('ArrowDown')
            ed.key('Enter')
        dt.pump(0.8)
        st = ed.look(pick)
        fact = dt.js('(() => { const el = %s, g = el && el.closest(".g"); return g ? [...g.querySelectorAll(".fact")].map(x => x.textContent).join(" | ") : ""; })()'
                     % P(pick)) or ''
        goals = ed.written()
        wrote = next((g.get('title') for g in goals if g['id'] == gid), None) if isinstance(goals, list) else goals
        ok = st['field'] == want and wrote == want and not st['inField'] and not st['panels'] and ANY in fact
        say(name, ok, 'выбрано %r (%s) · в поле %r · «Из игры»: %r · записано %r' % (want, first[1], st['field'], fact[:70], wrote))

    # цели одного стата в периоде слота, как стоят на странице: [[id по порядку строк группы], …]
    groups_js = ('[...document.querySelectorAll("#app .per")].flatMap(per => { const out = []; '
                 'for (const g of per.querySelectorAll(".g")) { const s = g.querySelector("select[data-f=need]"); '
                 'if (!g.querySelector("select.stat") || !s) continue; '
                 'if ((g.querySelector(".lead") || {}).textContent === "→" && out.length) out[out.length - 1].push(s.dataset.id); '
                 'else out.push([s.dataset.id]); } return out; })')

    def stat_group():
        """Раскрыть карточку слота, где у стата две цели в одном периоде: цели этой группы по порядку строк."""
        for i in range(dt.js('document.querySelectorAll("#app [data-smore]").length')):
            ed.click('document.querySelectorAll("#app [data-smore]")[%d]' % i)
            dt.pump(0.3)
            group = next((g for g in dt.js(groups_js) if len(g) > 1), None)
            if group:
                return group
        raise LookupError('в плане нет стата с двумя целями в одном периоде')

    def unique_prefix(options, start, n):
        """Строка списка (с места start), у которой начало названия из n букв не встречается ни у одной другой строки."""
        texts = [t.lower() for _, t in options]
        return next(((v, t) for v, t in options[start:] if len(t) >= n and sum(x.startswith(t[:n].lower()) for x in texts) == 1), None)

    def order_case(name):
        """Шаг цели по стату выбирают с клавиатуры (их замечания 2026-12-02: цели одного стата — вместе и по порядку
        маршрута; поиск по буквам в списке шага не работал — страница перерисовывалась после каждой буквы, и список забывал
        набранное). У последней цели стата набирают начало названия первого шага маршрута: пока клавиши идут, строка на
        месте, список уже нашёл шаг; клавиши стихли — строка встаёт первой в группе. Стрелка вниз — второй шаг. Курсор всё
        время в её списке шага; записывается шаг, выбранный последним; остальные цели группы — как были."""
        ed.open('items')
        group = stat_group()
        gid = group[-1]
        sel = Q('select[data-id=%s][data-f="need"]' % J(gid))
        steps = dt.js('[...%s.options].map(o => [o.value, o.textContent]).filter(o => o[0])' % sel)
        word = steps[0][1][:5]
        ed.click(Q('input[data-id=%s][data-f="min"]' % J(gid)))
        dt.pump(0.2)
        ed.key('Tab')
        dt.pump(0.2)
        ed.type(word)
        dt.pump(0.3)
        v0, at0 = dt.js('%s.value' % sel), next((g for g in dt.js(groups_js) if gid in g), [])
        dt.pump(1.8)
        v1, at1 = dt.js('%s.value' % sel), next((g for g in dt.js(groups_js) if gid in g), [])
        ed.key('ArrowDown')
        dt.pump(1.8)
        v2 = dt.js('%s.value' % sel)
        now = next((g for g in dt.js(groups_js) if gid in g), [])
        a = dt.js('(() => { const a = document.activeElement; return a && a.dataset ? [a.dataset.id, a.dataset.f] : null; })()')
        goals = ed.written()
        wrote = next((g.get('need') for g in goals if g['id'] == gid), None) if isinstance(goals, list) else goals
        # остальные цели группы — как были
        others = ([(g['id'], g.get('need')) for g in goals if g['id'] in group and g['id'] != gid] if isinstance(goals, list) else None)
        before = {g['id']: g.get('need') for g in json.loads((ed.orig / 'build.json').read_text(encoding='utf-8'))['goals']}
        ok = (v0 == steps[0][0] and at0 == group and v1 == steps[0][0] and at1[:1] == [gid] and v2 == steps[1][0]
              and now[:1] == [gid] and a == [gid, 'need'] and wrote == v2 and others == [(x, before.get(x)) for x in group if x != gid])
        say(name, ok, 'группа %r · набрано %r: сразу %r %r, клавиши стихли %r %r · вниз: %r %r · курсор %r · записано %r'
            % (group, word, v0, at0, v1, at1, v2, now, a, wrote))

    def action_case(name):
        """Список-действие с клавиатуры: в «Добавить период: с какого шага…» набирают начало названия шага (четыре буквы,
        таких больше ни у одной строки нет). Период добавляется один и с этого шага — когда клавиши стихли (раньше первая же
        буква добавляла период с первым подошедшим шагом)."""
        ed.open('items')
        ed.click('document.querySelectorAll("#app [data-smore]")[0]')
        dt.pump(0.3)
        sel = 'document.querySelector("#app select[data-wadd]")'
        opts = dt.js('[...%s.options].map(o => [o.value, o.textContent])' % sel)
        target = unique_prefix(opts, 10, 4)
        if not target:
            raise LookupError('в списке «Добавить период» нет шага с особым началом названия')
        periods = 'document.querySelectorAll("#app select[data-wfrom]").length'
        before = dt.js(periods)
        dt.js('%s.focus()' % sel)
        ed.type(target[1][:4])
        dt.pump(0.3)
        mid = dt.js(periods)
        dt.pump(1.8)
        after = dt.js('[...document.querySelectorAll("#app select[data-wfrom]")].map(s => s.value)')
        ok = mid == before and len(after) == before + 1 and target[0] in after
        say(name, ok, 'набрано %r (шаг %r) · периодов было %d, пока набирают %d, потом %d · с шагов %r'
            % (target[1][:4], target[0], before, mid, len(after), after))

    def save_case(name):
        """Буквы в списке шага — и сразу «Сохранить» мышью, не дожидаясь, пока клавиши стихнут: сохранение принимает выбор,
        который ещё ждал, и записывает его; нажатие не пропадает."""
        ed.open('items')
        gid = stat_group()[0]
        sel = Q('select[data-id=%s][data-f="need"]' % J(gid))
        opts = dt.js('[...%s.options].map(o => [o.value, o.textContent])' % sel)
        target = unique_prefix(opts, 3, 5)
        if not target:
            raise LookupError('в списке шага нет шага с особым началом названия')
        ed.click(Q('input[data-id=%s][data-f="min"]' % J(gid)))
        dt.pump(0.2)
        ed.key('Tab')
        dt.pump(0.2)
        ed.type(target[1][:5])
        dt.pump(0.2)
        goals = ed.written()
        wrote = next((g.get('need') for g in goals if g['id'] == gid), None) if isinstance(goals, list) else goals
        say(name, wrote == target[0], 'набрано %r (шаг %r) · сразу «Сохранить» · записано %r' % (target[1][:5], target[0], wrote))

    def under(entries, group, kind):
        """Записи вида kind под заголовком group (до следующего заголовка)."""
        out, inside = [], False
        for x in entries:
            if x[0] == 'group':
                inside = x[1] == group
            elif inside and x[0] == kind:
                out.append(x)
        return out

    def own_case(name, slot, query, want, how, kind=None, dead=(), marks=()):
        """Свой список слота на «Этапах» (замечание автора № 1, сборка 133): поле добавления находит и свойства игры,
        которые несут предметы слота. Этап — последний, где у слота есть строка «по слотам»; слот ещё берёт общий список
        — нажимается «свой» (он начинается пустым). По фокусу выдача целиком: статы, ниже группа свойств без обрезки
        («и ещё N» нет), у самоцветов в строках — вид словом kind. Набранное query сужает выдачу: в каждой строке
        свойства есть это слово; свойства dead список слота уже считает — они без выбора, в группе «уже в списке слота».
        Строка want (свойство) берётся мышью или стрелкой с Enter: в списке слота — новая строка, в файле — новый свой
        стат из этой строки свойства, и он в списке этого слота; общий список этапа и другие этапы — как были.
        marks — [(строка выдачи, слова её метки)]: строка, которую стат считает (числом или слоем модели героя), помечена.
        want=None — только выдача, ничего не выбирается."""
        ed.open('stages')
        keys = dt.js('[...document.querySelectorAll("#app [data-ssk]")].map(b => b.dataset.ssk)') or []
        mine = [k for k in keys if k.endswith('|own') and k.split('|')[1] == slot]
        if not mine:
            raise LookupError('на вкладке «Этапы» нет строки слота %s' % slot)
        i, btn = int(mine[-1].split('|')[0]), Q('[data-ssk=%s]' % J(mine[-1]))
        sid = dt.js('document.querySelectorAll("#app .stage")[%d].dataset.anchor.slice(6)' % i)
        took = not dt.js('%s.classList.contains("on")' % btn)
        if took:
            ed.click(btn)
            dt.pump(0.5)
        pick = 'own:%d|%s' % (i, slot)
        ed.click(P(pick))
        dt.pump(0.5)
        e0 = ed.entries(pick)
        p0 = under(e0, G_PROPS, 'row')
        notes0 = [x[1] for x in e0 if x[0] == 'note']
        stats0 = sum(1 for x in e0 if x[0] == 'row' and not x[3])
        kinds0 = sorted({t for x in p0 for t in x[2] if kind and kind in t})
        ed.type(query)
        dt.pump(0.5)
        e1 = ed.entries(pick)
        p1 = under(e1, G_PROPS, 'row')
        stray = [x[1] for x in p1 if query.lower() not in (x[1] + ' ' + ' '.join(x[2])).lower()]
        d1 = [x[1] for x in under(e1, G_SLOT_DEAD, 'dead')]
        dead_ok = all(d in d1 for d in dead) and not any(x[1] in dead for x in p1)
        tagged = [(x[1], x[2]) for x in e1 if x[0] in ('row', 'dead')]
        marks_ok = all(any(t == line and any(word in g for g in tags) for t, tags in tagged) for line, word in marks)
        seen = ok = (bool(p0) and not any('и ещё' in n for n in notes0) and (not kind or bool(kinds0))
                     and bool(p1) and not stray and dead_ok and marks_ok)
        text = ('этап %r, слот %s%s · по фокусу: статов %d, свойств %d%s · %r: свойств %d %r%s'
                % (sid, slot, ' (нажато «свой»)' if took else '', stats0, len(p0), ' (виды: %s)' % ' | '.join(kinds0) if kind else '',
                   query, len(p1), [x[1] + (' [' + ', '.join(x[2]) + ']' if x[2] else '') for x in p1][:10],
                   ' · без выбора: %r' % d1 if dead else ''))
        if stray:
            text += ' · строки без слова запроса: %r' % stray[:4]
        if marks:
            text += ' · метки %r: %s' % ([m[0] for m in marks], 'есть' if marks_ok else 'НЕТ')
        if want is None:
            ed.key('Escape')
            return say(name, ok, text)
        rows = [x for x in e1 if x[0] == 'row']
        at = next((n for n, x in enumerate(rows) if x[3] and x[1] == want), None)
        if at is None:
            return say(name, False, text + ' · строки %r в выдаче нет' % want)
        if how == 'mouse':
            ed.click(ed.row(pick, at))
        else:
            for _ in range(at + 1):
                ed.key('ArrowDown')
            ed.key('Enter')
        dt.pump(0.8)
        # строки списка слота: название без значка раскрытия («▸»)
        names = dt.js('[...document.querySelectorAll(%s)].map(b => [...b.childNodes].filter(n => !(n.classList && n.classList.contains("car"))).map(n => n.textContent).join(""))' % J('[data-strows="%d|%s"] .sname' % (i, slot))) or []
        goals = ed.written()
        if not isinstance(goals, list):
            return say(name, False, text + ' · записано %r' % (goals,))
        # что слот несёт на этапе — по ответу программы (тот же stageView, что у страницы)
        view = json.loads(urllib.request.urlopen(ed.base + '/api/build?lang=ru', timeout=120).read().decode('utf-8'))
        v = (view.get('stageView') or {}).get(sid) or {}
        sv = [(v.get('props') or {}).get(slot) or [], v.get('propKinds') or {}]
        was = json.loads((ed.orig / 'build.json').read_text(encoding='utf-8'))
        now = json.loads((ed.plan_dir / 'build.json').read_text(encoding='utf-8'))
        old = {d['id'] for d in was.get('statDefs') or []}
        new = [d for d in now.get('statDefs') or [] if d['id'] not in old]
        st0 = next(s for s in was['stages'] if s['id'] == sid)
        st1 = next(s for s in now['stages'] if s['id'] == sid)
        mine1 = (st1.get('slotStats') or {}).get(slot) or {}
        nd = new[0] if len(new) == 1 else {}
        line = (nd.get('lines') or [None])[0]
        others = ({k: v for k, v in (st1.get('slotStats') or {}).items() if k != slot}
                  == {k: v for k, v in (st0.get('slotStats') or {}).items() if k != slot})
        rest = [s for s in now['stages'] if s['id'] != sid] == [s for s in was['stages'] if s['id'] != sid]
        ok = (seen and len(new) == 1 and len(nd.get('lines') or []) == 1 and line in sv[0]
              and any(nd['id'] in (mine1.get(g) or []) for g in ('order', 'sum', 'tie')) and nd.get('name') in names
              and st1.get('stats') == st0.get('stats') and others and rest
              and (not kind or kind in (sv[1].get(line) or [])))
        say(name, ok, text + ' · выбрано %r (%s) · в списке слота %r · в файле: свой стат %r и он в %s слота; общий список этапа %s, '
            'другие слоты %s, другие этапы %s' % (want, 'мышью' if how == 'mouse' else 'стрелкой и Enter', names,
                                                  {k: nd.get(k) for k in ('id', 'name', 'lines')} if nd else new,
                                                  [g for g in ('order', 'sum', 'tie') if nd and nd['id'] in (mine1.get(g) or [])],
                                                  'как был' if st1.get('stats') == st0.get('stats') else 'ИЗМЕНЁН',
                                                  'как были' if others else 'ИЗМЕНЕНЫ', 'как были' if rest else 'ИЗМЕНЕНЫ'))

    def own_list_has(slot, stat):
        """Держит ли стат свой список слота на последнем этапе плана, каким он пришёл на проверку (до её правок)."""
        stages = json.loads((ed.orig / 'build.json').read_text(encoding='utf-8')).get('stages') or [{}]
        mine = (stages[-1].get('slotStats') or {}).get(slot) or {}
        return any(stat in (mine.get(g) or []) for g in ('order', 'sum', 'tie'))

    support = lambda: ed.skill_with_support()[1]     # noqa: E731
    skill = lambda: next(p for p, v in ed.names('ns') if v.strip())      # noqa: E731

    def new_support():
        more = ed.skill_with_support()[0]
        before = {p for p, _ in ed.names('nu')}
        ed.click(Q('[data-add=%s]' % J('support:' + more)))
        dt.pump(0.4)
        return next(p for p, _ in ed.names('nu') if p not in before)

    pick_case('камень поддержки: строка мышью', 'gems', support, 'mouse')
    pick_case('камень поддержки: стрелка и Enter', 'gems', support, 'keys')
    pick_case('умение: строка мышью', 'gems', skill, 'mouse')
    pick_case('умение: стрелка и Enter', 'gems', skill, 'keys')
    pick_case('предмет: строка мышью', 'items', ed.named_item, 'mouse')
    pick_case('предмет: стрелка и Enter', 'items', ed.named_item, 'keys')
    pick_case('предмет: база по запросу «кольцо»', 'items', ed.named_item, 'mouse', query='кольцо')
    group_case('предмет: группа баз игры мышью', 'mouse')
    group_case('предмет: группа баз игры стрелкой и Enter', 'keys')
    pick_case('новый камень поддержки: строка мышью', 'gems', new_support, 'mouse', new=True)
    pick_case('новый камень поддержки: стрелка и Enter', 'gems', new_support, 'keys', new=True)
    type_case('своё название и Tab', support, 'мой камень', 'Tab')
    type_case('своё название и Enter', support, 'мой камень', 'Enter')
    type_case('запрос и Esc', support, 'Средо', 'Escape', back=True)
    order_case('шаг цели по стату буквами: строка на месте')
    action_case('«Добавить период» буквами: один период')
    save_case('буквы в списке шага и сразу «Сохранить»')
    own_case('свой список самоцветов: свойство мышью', 'jewels', 'приспеш', 'Приспешники имеют #% увеличение урона', 'mouse',
             kind='Сапфир')
    own_case('свой список слота вещей: свойство стрелкой и Enter', 'body', 'оглуш', '# к порогу оглушения', 'keys')
    own_case('свой список слота: то, что список считает, — без выбора', 'body', 'сопротивлен', None, None,
             dead=('#% к сопротивлению огню', '#% к сопротивлению холоду', '#% к сопротивлению молнии'))
    # Строка слоя стата: пока свой список слота этот стат не держит, она помечена «уже в стате «…»»; держит — стоит без
    # выбора («уже в списке слота»). В плане комплекта с 0.5.5.135 энергощит — в своём списке самоцветов: его строка
    # «…от фокуса в руках» проверяется вторым видом, а метка — на строке сопротивления холоду, которого в списке нет.
    focus = '#% увеличение энергетического щита от фокуса в руках'
    if own_list_has('jewels', 'es'):
        own_case('свой список самоцветов: строка слоя стата из списка — без выбора', 'jewels', 'энергетическ', None, None,
                 kind='Сапфир', dead=(focus,))
        own_case('свой список самоцветов: строка слоя — «уже в стате»', 'jewels', 'максимальному', None, None, kind='Сапфир',
                 marks=(('#% к максимальному сопротивлению холоду', 'уже в стате «Сопротивление холоду»'),))
    else:
        own_case('свой список самоцветов: строка слоя — «уже в стате»', 'jewels', 'фокус', None, None, kind='Сапфир',
                 marks=((focus, 'уже в стате «Энергетический щит»'),))

    # камень поддержки, которого игра не знает: замечание под ним; назван строкой выдачи — замечания нет
    ed.open('gems')
    pick = support()
    gid = pick.split(':', 1)[1]
    line = lambda: dt.js('(%s || {}).textContent || ""' % Q('[data-fnd=%s]' % J(gid)))      # noqa: E731
    l0 = line()
    ed.click(P(pick))
    dt.pump(0.2)
    ed.type('Средо')
    ed.key('Tab')
    dt.pump(2.5)
    l1 = line()
    ed.click(P(pick))
    dt.pump(0.2)
    want, q = another(pick)
    ed.type(q)
    dt.pump(0.3)
    ed.click(ed.row(pick, ed.rows(pick).index(want)))
    dt.pump(2.5)
    l2 = line()
    say('камень, которого игра не знает: замечание', UNKNOWN not in l0 and UNKNOWN in l1 and UNKNOWN not in l2,
        'до %r · «Средо» и Tab: %r · выбрана строка %r: %r' % (l0, l1, want, l2))

    # выдача без служебных записей игры
    junk = []
    for tab, find in (('gems', support), ('gems', skill)):
        ed.open(tab)
        pick = find()
        ed.click(P(pick))
        dt.pump(0.3)
        first = ed.rows(pick)[:5]
        ed.type('[')
        dt.pump(0.3)
        junk += [n for n in first + ed.rows(pick) if n.startswith('[') or n.startswith('Playtest ')]
        ed.key('Escape')
    say('выдача камней без служебных записей игры', not junk, 'служебных строк: %r' % junk[:4])


def main(argv=None):
    ap = argparse.ArgumentParser(description='Проверка редактора плана настоящими нажатиями')
    ap.add_argument('--port', type=int, help='порт пробного сервера (по умолчанию — первый свободный из 4771–4779)')
    ap.add_argument('--planner', default=str(HERE), help='папка planner, чей сервер и страницы проверяются')
    ap.add_argument('--project', default=str(HERE.parent), help='папка проекта: план героя, каталог, справочник')
    ap.add_argument('--out', help='куда положить пробную папку (по умолчанию — временная)')
    ap.add_argument('--keep', action='store_true', help='не удалять пробную папку')
    args = ap.parse_args(argv)

    project, planner = Path(args.project).resolve(), Path(args.planner).resolve()
    out = Path(args.out).resolve() if args.out else Path(tempfile.mkdtemp(prefix='editpages-'))
    out.mkdir(parents=True, exist_ok=True)
    pid = hp.prepare(out, *hp.base_plan(project))
    plan_dir, orig = out / 'plans' / pid, out / 'plan.orig'
    port = args.port or hp.free_port()
    server = hp.start_server(planner, out, port, project)
    # «исходный» план — каким его держит запущенная программа: план прежнего вида она при запуске переводит в новый
    # и записывает (копия, снятая раньше, при возврате выглядела бы для страницы чужой записью)
    urllib.request.urlopen('http://127.0.0.1:%d/api/build' % port, timeout=60).read()
    if orig.exists():
        shutil.rmtree(orig)
    shutil.copytree(plan_dir, orig)
    chrome, ws = hp.start_chrome(out)
    results, failed = [], None

    def say(name, ok, text):
        results.append(bool(ok))
        print('  %-44s %s  %s' % (name, 'верно ' if ok else 'ОШИБКА', text), flush=True)

    try:
        dt = hp.DevTools(ws)
        for domain in ('Page', 'Runtime', 'Network'):
            dt.call(domain + '.enable')
        dt.call('Network.setBlockedURLs', urls=['*/api/open*', '*/api/game*', 'https://*', 'http://localhost*', 'ws://*'])
        dt.call('Page.addScriptToEvaluateOnNewDocument', source=RU_PAGE)
        dt.call('Emulation.setDeviceMetricsOverride', width=1000, height=1300, deviceScaleFactor=1, mobile=False)
        # страница — как окно программы, в котором работает игрок: в фокусе
        dt.call('Emulation.setFocusEmulationEnabled', enabled=True)
        ed = Editor(dt, port, plan_dir, orig)
        run(ed, say)
        errors = [((ev.get('params') or {}).get('exceptionDetails') or {}) for ev in dt.events if ev['method'] == 'Runtime.exceptionThrown']
        say('ошибок JavaScript на странице нет', not errors,
            '; '.join(((d.get('exception') or {}).get('description') or d.get('text') or '')[:160] for d in errors[:3]))
    except Exception as e:      # сервер, браузер, на странице не нашлось нужного
        failed = '%s: %s' % (type(e).__name__, e)
    finally:
        try:
            chrome.terminate()
        except Exception:
            pass
        server.terminate()
        try:
            server.wait(10)
            chrome.wait(10)
        except Exception:
            pass
        if not args.keep and not args.out:
            time.sleep(0.5)
            shutil.rmtree(out, ignore_errors=True)
    if failed:
        print('Проверка не прошла: %s' % failed)
        return 2
    print('Редактор, поля названия: верно %d из %d.' % (sum(results), len(results)))
    return 0 if all(results) else 1


if __name__ == '__main__':
    sys.exit(main())
