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
  * предмет: база другого класса, который игра пускает в слот (посох в оружие, где план называет жезлы);
  * новый камень поддержки («Добавить камень поддержки»): то же;
  * своё название: набрать и уйти по Tab или Enter — остаётся набранное;
  * запрос и Esc — название, каким было; сохранять нечего;
  * стрелки камней поддержки (их решение 2026-12-15: гнёзда по порядку): у гнезда — гнездо целиком выше соседнего, у
    камня — камень ниже внутри гнезда; записанный файл держит камни в том же порядке, что страница;
  * стрелка умения (список умений группами: от камней, «Постоянное», от восхождения, от предметов): умение ниже соседа
    по своей группе, мимо умений других групп; в файле остальные умения стоят как стояли;
  * умение предмета плана, которого в файле нет (granted.py), — в своей группе само; стрелка «Выше» записывает его в план
    перед соседом, без шагов «Надеть» и «Снять»;
  * мета-умение («Богохульство» новым умением): блок «Гнёзда» и «Добавить в гнездо»; выдача нового гнезда — сначала
    камни умений, которые оно принимает (проклятия), потом камни поддержки; «Путы времени» — «камень умения · с 7 ур.»,
    в файле камень гнезда этого умения;
  * уникальный предмет: в выдаче предмета слота группа «уникальные»; выбранный — в файле его название, а его умения
    программа выводит сама (granted: by — этот предмет);
  * новая монета Просперо: «Добавить монету», набрать «Harmony», строка «… (Harmony Within)» мышью и стрелкой с Enter —
    в файле новая цель места «Монеты» с семейством суффикса (fam), прежние цели-монеты как были (ошибка 1.0.0.35–37: «поле
    «fam» со страницы не правится»); у плана без места «Монеты» его даёт цель-монета, записанная в копию плана;
  * камень поддержки, которого игра не знает: строка-замечание под ним; выбрана строка выдачи — замечания нет;
  * выдача камней без служебных записей игры («[DNT…] …», «Playtest …»);
  * шаг цели по стату буквами названия: список находит шаг целиком, строка встаёт на своё место по маршруту, когда
    клавиши стихли, курсор остаётся в её списке шага;
  * список-действие («Добавить период: с какого шага…») буквами: одно действие, с найденным шагом;
  * буквы в списке шага и сразу «Сохранить»: записан найденный шаг;
  * удалено умение, которым отмечалась цель шага (ссылка grantedBy у цели маршрута): ссылка снята, план сохранён;
  * свой список слота на «Этапах» (самоцветы, слот вещей): по фокусу — статы, которые на слоте бывают, и ниже все
    свойства игры, которые несут предметы слота (у самоцветов — вид словом: «Сапфир»), без обрезки; набор сужает
    выдачу; свойство, которое список слота уже считает, — без выбора («уже в списке слота»); строка, которую стат
    считает слоем модели героя («…от фокуса в руках»), помечена «уже в стате «…»», а если список слота этот стат уже
    держит — стоит без выбора; выбранное свойство — мышью и стрелкой с Enter — встаёт в список этого слота своим id
    (стат программы, своей записи у него нет), названо строкой игры; общий список этапа — как был;
  * свойства игры — статы программы: (а) план открыт — «Сохранить» не горит, записей своих статов, которые на деле
    свойства игры, в «Своих статах» нет (пустой раздел говорит, зачем он), в списках этапов они названы строками игры;
    (б) свойство выбрано в общий список этапа (в выдаче — группы «псевдо — суммы свойств игры» и «свойства игры») —
    в файле его id в списке и никакой записи своего стата; (в) свой стат заведён полем раздела и получил вторую строку —
    в файле запись «own_…» с двумя строками;
  * запись и связь (22.12.2026: план записан, а «Сохранить» горит): после записи странице нечего спрашивать у программы —
    чтение плана срывается, а «Сохранить» погасла и следующая правка записывается; ответ на запись потерян по дороге —
    страница повторяет запись, программа узнаёт повтор и второй раз не пишет;
  * правки, сделанные, пока программа записывает план (стрелка, выбор из списка, своё название с Enter, название, которое ещё
    набирают, новый период слота), остаются на странице: «Сохранить» горит, следующая запись их записывает; курсор,
    поставленный в поле в это время, из него не уходит, а что записанное изменило на других вкладках, страница уже знает;
  * «Сохранить» и сразу «Игра»: уход после записи, без отказа — и когда она кончилась раньше, чем ответили на вопрос; Esc,
    нажатый, пока записывают по этому вопросу, оставляет в редакторе; правку вернули, пока шла запись, — вопрос после неё;
  * уход, который не состоялся (23.12.2026): план в шапке сменить не вышло или новый план не создан, а правки на вопрос
    велено отменить, — они на странице, и закрыть её молча браузер не даёт; вышло — второго вопроса нет. Окно программы
    закрывают мимо страницы: оно спрашивает её само (closeGuard), и страница отвечает, закрывать ли, — и с шагом, набранным
    буквами только что, и с временем шага, вписанным не временем; вопрос — над любым окном страницы. Закроет программу
    обновление — страница сперва уходит в «Игру», а вопрос, появившийся под руками, Enter не принимает за ответ;
  * название предмета, вписанное руками (25.12.2026): база с припиской — одна база, слово класса на любом языке — весь класс,
    общее слово — все базы с ним, слова не из игры — ни одной; в карточке «Из игры» и под пустым списком — ровно то, что
    понимает программа (gamedata.item_reading), и после «Сохранить» с новым открытием — то же. Ответ программы задержался —
    карточка дописывается сама, а спрашивает страница не о каждой букве; потерялся — спрашивает следующая буква или перерисовка;
  * первый щелчок после правки поля (25.12.2026): кнопку мыши держат, как рука (HELD), и страница за это время не собирается
    заново — щелчок доходит до «⋯», «Удалить», вкладки, этапа, шага, версии, открытый список остаётся под рукой, и выбор в нём
    записан, хотя номер новой цели сменился вместе с названием; курсор в следующем поле — там, куда щёлкнули, и в числе.
    Щелчок, которым вернулись в окно, и щелчок в «Настройках», пока программа отвечает на прошлый, — тоже. Кнопку отпустили
    там, где странице не видно, — она всё равно собирается заново;
  * курсор остаётся на месте (25.12.2026): время шага вписано — клавишей Tab до его «⋯», Enter раскрывает шаг, и Tab идёт дальше
    внутрь него; из поля названия с открытым списком Tab идёт сразу к следующему полю. И нажатие сразу после правки — о своей
    строке: этап, которому клавишами сменили шаг, переехал — защита записана ему; у «даёт герою» стёрли число — «×» той же строки
    следующую не трогает;
  * «Отменить правки»: умения, которое давал отменённый предмет, на «Умениях» больше нет;
  * «Дерево» (24.12.2026): восхождение героя сменили, а узлы в версии отмечены для прежнего — вкладка открывается, карточка
    версии и «Проверка билда» говорят, сколько таких узлов, узел нового восхождения отмечается на карте и записывается, а
    «убрать» убирает прежние; в версии дерева героя узел, которого в игре больше нет, и ветка за ним — счёт того и другого, и
    одно нажатие на место разрыва возвращает путь;
  * правила игры в чужом билде (25.12.2026), план — Мастера оружия: вариант узла выбора очка не стоит, и восемь узлов с ним — «8 из 8»;
    узлы, которые самоцвет или узел восхождения дают без пути, — не разрыв, версия записывается с ними; ключевой узел «Кровь гиганта» взят на карте — и
    двуручное предлагают во вторую руку, «Колдовская стрельба» — и жезл; перчатки «Древохваты» названы — то же, что узел «Кровь
    гиганта»; имя стата в списке этапа по буквам не рвётся;
  * посох с первого шага, а о второй руке план молчит (25.12.2026): проверка о руках молчит, карточка говорит, что рука свободна;
  * «Умения», набирают название, а ответ проверки принёс умение нового предмета: набранное и список остаются, умение встаёт на
    вкладку, когда из поля ушли;
  * программа не ответила, пока редактор открывался, — план и карта дерева открываются сами, когда она ответит;
  * план в шапке меняется не вмиг — правок страница в это время не берёт;
  * по-французски внутри кавычек «» всюду стоит неразрывный пробел.

Итог — строка на случай и «верно N из M»; код выхода 0 — всё верно, 1 — есть ошибки, 2 — проверка не прошла
(сервер, браузер, на странице не нашлось нужной цели)."""
import argparse
import contextlib
import itertools
import json
import math
import re
import shutil
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import buildplan  # noqa: E402
import gamedata  # noqa: E402
import hostile_pages as hp  # noqa: E402
import places  # noqa: E402
import planlib  # noqa: E402
import treeplan  # noqa: E402

KEYS = {'Enter': 13, 'Escape': 27, 'Tab': 9, 'ArrowDown': 40, 'Home': 36, 'End': 35, 'Backspace': 8, 'Delete': 46}
UNKNOWN = 'Камня поддержки с таким названием в данных игры нет'
ANY = 'подойдёт любая'          # строка группы баз в выдаче и строка «Из игры» предмета, названного группой
UNNAMED = 'базы с таким названием в данных игры нет'          # под пустым списком: названия игра не знает
G_PROPS = 'свойства игры'                       # группа свойств игры в выдаче поля «Ищем»
G_STATS = 'псевдо — суммы свойств игры'         # группа статов (готовые и свои) в той же выдаче
G_DEAD = 'уже есть'                             # группа свойств, которые на месте уже ищут
EMPTY_OWN = 'свой стат складывает несколько свойств игры в одно'     # строка пустого раздела «Свои статы»
# задание 5: свойство из трёх строк игры с одним текстом (жезл, посох, фокус) и подпись под статом с «больше»
MORE = 'На #% больше урона от чар'
MORE_KEYS = ['foci_mod_all_spell_damage_+%_final', 'staff_mod_all_spell_damage_+%_final', 'wand_mod_all_spell_damage_+%_final']
MORE_NOTE = 'увеличение складывается, «больше» умножает итог'
# страница — по-русски (язык страницы помнит браузер): тексты замечаний сверяются как есть
RU_PAGE = "try { localStorage.setItem('lang', 'ru'); } catch (e) { }"
FR_PAGE = RU_PAGE.replace("'ru'", "'fr'")
DE_PAGE = RU_PAGE.replace("'ru'", "'de'")
HELD = 0.08         # столько секунд рука держит кнопку мыши: щелчок без этого не видел бы, что страница собралась заново под ней
SAVED, UNSAVED = 'сохранено: ', 'есть несохранённые правки'     # слова страницы внизу: запись прошла; есть что записать
# Связь страницы с программой — в руках проверки (Editor.net). Запрос плана доходит до программы и выполняется, а страница видит:
# cut — чтение плана сорвалось; deaf — проверка несохранённых правок сорвалась, late — её ответ задержан до go(); mute — ответ о
# названиях задержан до go(), dumb — сорвался (asked — сколько раз о них спрошено); lose — ответ на запись потерян (столько раз);
# hold — ответ на запись задержан до go(). Срыв — как у браузера: fetch отклонён с TypeError. Счёт: reads — чтений, posts —
# записей, got — на сколько из них программа ответила, sent — проверок правок, checks — на сколько из них ответила.
NET = '''(opt => {
  const real = window.fetch.bind(window), lost = () => Promise.reject(new TypeError('Failed to fetch'));
  const N = window.__net = Object.assign({reads: 0, posts: 0, got: 0, sent: 0, checks: 0, asked: 0, wait: [], go: () => { N.hold = N.mute = N.late = false; N.wait.splice(0).forEach(f => f()); }}, opt);
  window.fetch = (url, o) => {
    if (String(url).includes('/api/check')) {
      N.sent++;
      return N.deaf ? lost() : real(url, o).then(r => { N.checks++; return N.late ? new Promise(done => N.wait.push(() => done(r))) : r; });
    }
    if (String(url).includes('/api/named')) {
      N.asked++;
      N.open = (N.open || 0) + 1;                                   // вопросов, ответа на которые страница ещё не прочла
      const over = () => setTimeout(() => N.open--, 30);
      if (N.dumb) { over(); return lost(); }
      return real(url, o).then(r => (N.mute ? new Promise(done => N.wait.push(() => done(r))) : r))
        .then(r => r.clone().text().then(() => { over(); return r; }));
    }
    if (!String(url).includes('/api/build')) return real(url, o);
    if (!o || o.method !== 'POST') { N.reads++; return N.cut ? lost() : real(url, o); }
    N.posts++;
    return real(url, o).then(r => r.clone().text().then(() => {
      N.got++;
      if (N.lose > 0) { N.lose--; return lost(); }
      return N.hold ? new Promise(done => N.wait.push(() => done(r))) : r;
    }));
  };
})(%s)'''


# Программа не отвечает на первые запросы страницы, пока та открывается: на чтение плана — дважды, на карту дерева — раз. __late —
# что стояло на странице, когда она спрашивала план: [первый раз, второй, третий].
LATE = '''(() => {
  const real = window.fetch.bind(window), left = {'/api/build': 2, '/tree.json': 1}, seen = window.__late = [];
  window.fetch = (url, o) => {
    const key = Object.keys(left).find(k => String(url).includes(k) && (!o || o.method !== 'POST'));
    if (key === '/api/build') seen.push((document.querySelector('#app .alert') || {}).textContent || '');
    return key && left[key]-- > 0 ? Promise.reject(new TypeError('Failed to fetch')) : real(url, o);
  };
})()'''
# План в шапке меняется не вмиг: запрос смены ждёт __go()
SLOW_SWITCH = '''(() => {
  const real = window.fetch.bind(window);
  window.fetch = (url, o) => (String(url).includes('/api/plans') && o && o.method === 'POST'
    ? new Promise(done => { window.__go = () => done(real(url, o)); }) : real(url, o));
})()'''
# Кавычки «» на странице, в подсказках и в пустых полях: [сколько с пробелом внутри, [слитные — кусками строк]]
QUOTES = r'''(() => {
  const glued = [], look = s => {
    for (const m of s.matchAll(/«(?!\s)|(?<!\s)»/g)) glued.push(s.slice(Math.max(0, m.index - 40), m.index + 12));
    return (s.match(/\s»/g) || []).length;
  };
  let fine = 0;
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = w.nextNode(); n; n = w.nextNode()) if (!n.parentElement.closest('script, style')) fine += look(n.nodeValue);
  for (const el of document.querySelectorAll('[title], [placeholder], [aria-label]'))
    for (const a of ['title', 'placeholder', 'aria-label']) if (el.hasAttribute(a)) fine += look(el.getAttribute(a));
  return [fine, glued];
})()'''

# «Дерево» и руки чужого билда: у Мастера оружия вариант узла «Традиции боя» — «Артефакты ваал» — очка не стоит
ARMS = {'class': 'Duelist', 'ascendancy': 'Master at Arms'}
OPTION = 'AscendancyDuelist1Style3Choice3Notable1'
TOO_MANY = 'больше, чем очков восхождения в игре'
LOOSE = 'узлов без пути: {0} — нужно: {1}'
ALONE = 'нажать — взять без пути, с {0}'
BARE = 'Узлы пути уйдут, останется «{0}». Нужно: {1}'
# Чем берут узлы без пути: фраза карточки, название источника и фраза подсказки — самоцвет вокруг ключевого узла, самоцвет-кольцо, узел
# Восхождения
LOOSE_BY = {'keystone': ('самоцвет «{0}»', 'Из ничего', 'From Nothing', 'самоцветом «{0}»'),
            'socket': ('самоцвет «{0}»', 'Управляемый метаморфоз', 'Controlled Metamorphosis', 'самоцветом «{0}»'),
            'taken': ('узел восхождения «{0}»', 'Переплетённые реальности', 'Entwined Realities', 'узлом восхождения «{0}»')}
ORACLE = {'class': 'Druid', 'ascendancy': 'Oracle'}
# Докуда они достают, в единицах дерева (каталог: jewels.rules.loose): «Из ничего», узел Оракула и наибольшее кольцо «Управляемого
# метаморфоза» — внутренний край, край предыдущего кольца, внешний
KEY_R, TAKEN_R, RING_R = 840, 1260, (1512, 1638, 1764)
# Плашки «Ищем», у которых слово стоит на двух строках или которые вылезли из карточки: [слова, сколько плашек]
TORN = r'''(() => {
  const torn = [], all = [...document.querySelectorAll('#app [data-seekx]')];
  for (const b of all) {
    const w = document.createTreeWalker(b, NodeFilter.SHOW_TEXT), box = b.closest('.rstep').getBoundingClientRect();
    for (let t; (t = w.nextNode());) for (const m of t.data.matchAll(/\S+/g)) {
      const r = document.createRange();
      r.setStart(t, m.index);
      r.setEnd(t, m.index + m[0].length);
      const at = [...r.getClientRects()].filter(x => x.width);
      if (new Set(at.map(x => Math.round(x.top))).size > 1 || at.some(x => x.right > box.right)) torn.push(m[0]);
    }
  }
  return [torn, all.length];
})()'''


def J(v):
    return json.dumps(v, ensure_ascii=False)


def Q(sel):
    return 'document.querySelector(%s)' % J(sel)


def P(pick):
    """Поле выбора по его data-pick."""
    return Q('[data-pick=%s]' % J(pick))


def lists_of(build):
    """Что программа перечитывает вместе со статами плана: списки статов этапов и «Ищем» мест (build — файл билда или ответ /api/build)."""
    return stage_lists(build.get('stages')), build.get('seek') or []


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

    def __init__(self, dt, port, plan_dir, orig, log=None, data=None):
        self.dt, self.base, self.plan_dir, self.orig = dt, 'http://127.0.0.1:%d' % port, plan_dir, orig
        self.log = log          # журнал пробного сервера: его конец — в след записи, на которую нет ответа
        self.data, self.cat = data, None        # папка каталога; сам каталог читается, когда понадобится (shown)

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
        want = lists_of(json.loads((self.orig / 'build.json').read_text(encoding='utf-8')))
        for _ in range(80):
            view = json.loads(urllib.request.urlopen(self.base + '/api/build?lang=ru', timeout=120).read().decode('utf-8'))
            if lists_of(view) == want:
                return
            time.sleep(0.25)
        raise RuntimeError('программа не перечла возвращённый план')

    def leave(self):
        """Уйти со страницы на пустую: несохранённое сначала отменяется «Отменить правки» — иначе браузер спросил бы, уходить
        ли со страницы, и переход ждал бы ответа."""
        try:
            self.dt.js('(() => { const b = %s; if (b && !b.disabled) b.click(); })()' % Q('#reset'))
        except Exception:
            pass
        self.dt.call('Page.navigate', url='about:blank')
        self.dt.pump(0.2)

    def open(self, tab, ready=None, restore=True):
        """Редактор заново на вкладке tab, план — исходный. Несохранённое прошлого случая сначала отменяется: иначе
        браузер спросил бы, уходить ли со страницы. ready — селектор, по которому видно, что вкладка нарисована (у вкладки
        «Билд» строк с «⋯» нет). restore=False — план не возвращается к исходному (случай сам подготовил файл)."""
        dt, seen = self.dt, len(self.dt.events)
        self.leave()
        if restore and self.restore():
            self.reread()
        dt.call('Page.navigate', url=self.base + '/admin#' + tab)
        wait = ready or '#app section [data-more], #app section [data-smore], #app section [data-ver]'
        for _ in range(120):
            dt.pump(0.25)
            try:
                if dt.js('document.querySelectorAll(%s).length' % J(wait)):
                    break
            except Exception:
                pass
        else:
            raise RuntimeError('редактор не открылся: вкладка %s · %s' % (tab, self.scene(seen)))
        dt.pump(0.3)
        if not dt.js('document.hasFocus()'):
            raise RuntimeError('страница не в фокусе — проверка ничего бы не показала')

    def scene(self, seen):
        """Что на странице, которая не открылась: seen — сколько событий её браузера было до перехода."""
        if any(ev['method'] == 'Page.javascriptDialogOpening' for ev in self.dt.events[seen:]):
            return 'браузер спрашивает, уходить ли с прежней страницы'
        try:
            return 'адрес %r, на странице %r, внизу %r, ответов программы: %r' % tuple(self.dt.js(
                '[location.pathname + location.hash, (%s || document.body || {innerText: ""}).innerText.slice(0, 160), (%s || {}).textContent || "", '
                'performance.getEntriesByType("resource").map(e => [e.name.replace(location.origin, "").slice(0, 40), e.responseStatus, Math.round(e.responseEnd)])]'
                % (Q('#app'), Q('#msg')), timeout=10))
        except Exception as e:
            return 'страница не ответила: %s: %s' % (type(e).__name__, e)

    @contextlib.contextmanager
    def early(self, source):
        """Пока открыт этот блок, каждая новая страница сначала выполняет source — раньше своего кода."""
        key = self.dt.call('Page.addScriptToEvaluateOnNewDocument', source=source)['identifier']
        try:
            yield
        finally:
            self.dt.call('Page.removeScriptToEvaluateOnNewDocument', identifier=key)

    # --- настоящий ввод ---
    def press_at(self, x, y):
        """Нажать кнопку мыши и держать её HELD секунд."""
        self.dt.call('Input.dispatchMouseEvent', type='mouseMoved', x=x, y=y)
        self.dt.call('Input.dispatchMouseEvent', type='mousePressed', x=x, y=y, button='left', buttons=1, clickCount=1)
        self.dt.pump(HELD)

    def click_at(self, x, y, held=lambda: None):
        """Щелчок. held — что случается, пока кнопка нажата."""
        self.press_at(x, y)
        held()
        self.dt.call('Input.dispatchMouseEvent', type='mouseReleased', x=x, y=y, button='left', buttons=0, clickCount=1)

    def drag(self, a, b):
        """Потянуть мышью из точки a в точку b."""
        at = lambda k: {'x': a[0] + (b[0] - a[0]) * k, 'y': a[1] + (b[1] - a[1]) * k, 'button': 'left'}       # noqa: E731
        self.dt.call('Input.dispatchMouseEvent', type='mouseMoved', x=a[0], y=a[1])
        self.dt.call('Input.dispatchMouseEvent', type='mousePressed', buttons=1, clickCount=1, **at(0))
        for k in (0.3, 0.7, 1):
            self.dt.call('Input.dispatchMouseEvent', type='mouseMoved', buttons=1, **at(k))
        self.dt.call('Input.dispatchMouseEvent', type='mouseReleased', buttons=0, clickCount=1, **at(1))

    def spot(self, el_js):
        """Элемент — на экран; где он: [левый край, середина по ширине, середина по высоте]."""
        r = self.dt.js('(() => { const el = %s; if (!el) return null; el.scrollIntoView({block: "center"}); '
                       'const b = el.getBoundingClientRect(); return [b.left, b.left + b.width / 2, b.top + b.height / 2]; })()' % el_js)
        if not r:
            raise LookupError('нет элемента: %s' % el_js)
        return r

    def click(self, el_js, held=lambda: None):
        self.click_at(*self.spot(el_js)[1:], held=held)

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

    def listed(self, pick, before=()):
        """Выдача поля, когда страница её нарисовала: названия строк. before — выдача, которая стояла там прежде; за 10 секунд не
        сменилась — None."""
        for _ in range(40):
            rows = self.rows(pick)
            if rows != list(before):
                return rows
            self.dt.pump(0.25)
        return None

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

    def net(self, **opt):
        """Связь этой страницы с программой — в руках проверки, до следующего открытия страницы (NET)."""
        self.dt.js(NET % J(opt))

    def browser_asks(self):
        """Страницу закрывают (перезагрузка — закрытую вкладку проверка потеряла бы): спросил ли браузер о несохранённых правках.
        Ответ на его вопрос — остаться."""
        seen = len(self.dt.events)
        self.dt.js('window.__here = 1, setTimeout(() => location.reload(), 0), 1')
        for _ in range(80):
            self.dt.pump(0.25)
            now = [ev['method'] for ev in self.dt.events[seen:]]
            if 'Page.javascriptDialogOpening' in now:
                self.dt.call('Page.handleJavaScriptDialog', accept=False)
                self.dt.pump(0.3)
                return True
            if 'Page.loadEventFired' in now:
                return False
        raise RuntimeError('страница не закрылась, и браузер ни о чём не спросил')

    def shown(self, title):
        """Название предмета из файла плана — каким его пишет страница. Группу класса программа кладёт в файл с кодом игры,
        «Боевые посохи (Warstaff)»: так её читает и программа до 1.0.1.3 (gamedata.groups_stored), а на странице стоит слово
        клиента, «Боевые посохи (Quarterstaff)». Всё прочее — как записано."""
        if not isinstance(title, str) or not self.data:
            return title
        self.cat = self.cat or gamedata.load(self.data)
        return gamedata.group_now(self.cat, title)

    def goals(self):
        """Цели записанного файла билда."""
        return json.loads((self.plan_dir / 'build.json').read_text(encoding='utf-8'))['goals']

    def bar(self):
        """Полоса внизу: (горит ли «Сохранить», слова, отказ ли это)."""
        return self.dt.js('(() => { const m = %s; return [!%s.disabled, m.textContent, m.classList.contains("bad")]; })()' % (Q('#msg'), Q('#save')))

    def said(self):
        """Ждать, чем кончилась начатая запись: полоса внизу, когда страница написала «сохранено: …» или отказ; ни того ни
        другого минуту — None: на занятой машине запись шла и полминуты."""
        for _ in range(240):
            self.dt.pump(0.25)
            state = self.bar()
            if state[2] or state[1].startswith(SAVED):
                return state
        return None

    def written(self):
        """«Сохранить» и цели записанного файла билда; нечего сохранять — None; программа отказала — её слова. План записан, а
        «Сохранить» горит, или слов о записи нет минуту — так и сказано, со следом записи (trace).

        Конец записи — слова страницы «сохранено: …»: их она пишет по ответу программы, а программа отвечает, записав файлы
        плана. Погасшая кнопка концом записи не считается: страница гасит её сразу по нажатию, ещё до ответа, и на занятой
        машине файл, прочитанный по ней, бывал прежним (2026-12-17: случайные 40 из 41 — «записано []» у мета-умения, «Жезлы»
        вместо выбранного уникального). Правок после нажатия здесь нет — значит, кнопка обязана погаснуть (22.12.2026: план
        записан, а она горит). Журнал ресурсов перед нажатием очищается — переполненный новых записей не принимает."""
        dt = self.dt
        if dt.js('%s.disabled' % Q('#save')):
            return None
        dt.js('performance.clearResourceTimings()')
        t0 = dt.js('performance.now()')
        self.click(Q('#save'))
        end = self.said()
        if end is None:
            return 'ответа на «Сохранить» нет · ' + self.trace(t0)
        if end[2]:
            return end[1]
        return 'записано, а «Сохранить» горит · ' + self.trace(t0) if end[0] else self.goals()

    def trace(self, t0=None):
        """След записи, на которую страница не дождалась ответа: запросы /api/build со времени нажатия (t0 — по часам
        страницы) — начало и длительность ответа; ответ ждётся ещё до 40 секунд (опоздавший тоже виден с его временем), не
        пришёл — так и сказано; состояние кнопки и строки сообщения; конец журнала сервера."""
        js = ('performance.getEntriesByType("resource").filter(e => e.name.includes("/api/build") && e.startTime >= %s)'
              '.map(e => [e.name.split("?")[0].split("/").slice(-2).join("/"), Math.round(e.startTime - %s), '
              'Math.round(e.responseEnd - e.startTime)])' % ((t0 or 0) - 50, t0 or 0))
        try:
            reqs = []
            for _ in range(160):
                reqs = self.dt.js(js) or []
                if reqs:
                    break
                self.dt.pump(0.25)
            state = self.dt.js('(() => { const m = %s, s = %s; return [s ? s.disabled : null, m ? m.textContent : null]; })()' % (Q('#msg'), Q('#save')))
        except Exception as e:      # страница не ответила и на это
            reqs, state = 'страница не ответила: %s' % e, None
        reqs = reqs or 'ответа нет и за 60 секунд'
        tail = []
        if self.log is not None:
            try:
                tail = [x for x in Path(self.log).read_text(encoding='utf-8', errors='replace').splitlines() if x.strip()][-12:]
            except OSError as e:
                tail = ['журнал не прочитан: %s' % e]
        return ('/api/build со страницы [запрос, мс от нажатия, ответ за мс]: %r · «Сохранить» отключена, сообщение: %r · конец '
                'журнала сервера: %s' % (reqs, state, ' | '.join(tail) or 'пусто'))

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


def service_names(ed, finds):
    """Служебные записи игры («[DNT…] …», «Playtest …») в выдаче камней — у полей finds {что это: как найти поле}. -> (найденные,
    у чьих полей выдача не прочитана). До набора камни в ней есть всегда: пустая не нарисована, и о служебных записях она
    ничего не говорит. На «[» она сменится — пустой: названий с этим знаком у камней нет."""
    junk, bare = [], []
    for what, find in finds.items():
        ed.open('gems')
        pick = find()
        ed.click(P(pick))
        first = ed.listed(pick)
        ed.type('[')
        found = first and ed.listed(pick, first)
        bare += [what] if found is None else []
        junk += [n for n in (first or []) + (found or []) if n.startswith('[') or n.startswith('Playtest ')]
        ed.key('Escape')
    return junk, bare


def run(ed, say, only=None):
    """Все случаи (only='lich' — только случаи плана как у лича, задание 3; only='coins' — только новая монета Просперо; 'jewels' — только самоцвет в гнезде;
    only='press' — только первый щелчок после правки поля и курсор; only='saving' — только запись и связь с программой;
    only='guest' — только правила игры в билдах других игроков: руки, умения предметов).
    say(название случая, верно ли, подробности)."""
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
        ok = f0 == want and f1 == want and (wrote == want or ed.shown(wrote) == want) and not st['inField'] and not st['panels']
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
        """Предмет называют группой баз игры: по запросу «Скипетры» группа — первая строка выдачи («Скипетры (Sceptre)» —
        любая база класса, который игра пускает в слот); выбор записывает её название, строка «Из игры» карточки говорит,
        что подойдёт любая база."""
        ed.open('items')
        pick = ed.named_item()
        gid = pick.split(':', 1)[1]
        ed.click(Q('[data-more=%s]' % J(gid)))
        dt.pump(0.3)
        ed.click(P(pick))
        dt.pump(0.3)
        ed.type('Скипетры')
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
        ed.click(Q('#app [data-smore]:not([data-smore="hero"])'))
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

    def linked_skill_case(name):
        """Умение, которым отмечается цель шага (у цели маршрута поле grantedBy: босс закрывается, когда умение у героя),
        удалено на вкладке «Умения»: ссылка у цели шага уходит вместе с умением, план сохраняется. 11.12.2026 автор
        удалил «Келари» и получил «не сохранено: Цель «boss-balbala»: нет цели «skill-kelari» (grantedBy)» — удаление
        снимало ссылку только у целей билда. План пробы — проекта, под прежнюю версию игры: цели-ссылки на записи
        справочника, которых в игре больше нет, из его маршрута сначала убираются (с ними маршрут не сохранить вовсе)."""
        ed.leave()
        ed.restore()
        # Умение предмета или узла восхождения, которые в плане есть, не удаляют — оно уходит вместе с ними (их слова
        # 2026-12-15): ссылку цели шага проба ставит на умение из камня, первое в списке, как автор поставил бы её на любое.
        ed.open('gems')
        gem = dt.js('(() => { const el = document.querySelector("#app section .rstep.cd > .grow input[data-pick^=\\"ns:\\"]"); '
                    'return el ? el.dataset.id : null; })()')
        if not gem:
            raise LookupError('в плане нет умения из камня')
        ed.leave()
        import routeplan                # раскладка файла маршрута — как у программы: иную она со страницы не правит
        text = (ed.orig / 'route.json').read_bytes().decode('utf-8-sig')
        route = json.loads(text)
        link = next((g for g in route.get('goals') or [] if isinstance(g, dict) and g.get('grantedBy')), None)
        if not link:
            raise LookupError('в плане нет цели шага, которая отмечается целью билда (grantedBy)')
        link['grantedBy'] = sid = gem
        marks = {r.get('id') for r in json.loads((HERE.parent / 'knowledge' / 'landmarks.json').read_text(
            encoding='utf-8')).get('landmarks') or []}
        route['goals'] = [g for g in route['goals'] if g.get('ref') or 'title' in g or g.get('id') in marks]
        (ed.plan_dir / 'route.json').write_bytes(
            routeplan.render(text, {'steps': route['steps'], 'goals': route['goals']}).encode('utf-8'))
        for _ in range(80):
            view = json.loads(urllib.request.urlopen(ed.base + '/api/build?lang=ru', timeout=120).read().decode('utf-8'))
            if len(((view.get('route') or {}).get('goals')) or []) == len(route['goals']):
                break
            time.sleep(0.25)
        else:
            raise RuntimeError('программа не перечла маршрут пробы')
        ed.open('gems', restore=False)
        rm = Q('button[data-rm=%s]' % J(sid))
        if not dt.js('!!%s' % rm):
            ed.click(Q('[data-more=%s]' % J(sid)))
            dt.pump(0.3)
        ed.click(rm)                    # «Удалить умение»
        dt.pump(0.3)
        ed.click(rm)                    # «точно удалить умение вместе с …?»
        dt.pump(0.3)
        goals = ed.written()
        now = json.loads((ed.plan_dir / 'route.json').read_text(encoding='utf-8'))
        left = next((g for g in now.get('goals') or [] if g.get('id') == link['id']), None)
        gone = isinstance(goals, list) and all(g['id'] != sid for g in goals)
        free = left is not None and 'grantedBy' not in left
        say(name, gone and free, 'умение %s удалено · «Сохранить»: %s · цель шага %s: %s' % (
            sid, 'записано' if isinstance(goals, list) else goals, link['id'],
            'ссылки больше нет' if free else 'ссылка осталась' if left is not None else 'цели нет'))

    def socket_case(name):
        """Стрелки камней поддержки: первое умение, у которого не меньше двух гнёзд и в каком-то гнезде не меньше двух
        камней. Стрелка «Гнездо выше» у второго гнезда, потом «Ниже» у первого камня гнезда с заменами — мышью;
        «Сохранить»; камни умения в записанном файле идут так же, как их теперь показывает страница."""
        ed.open('gems')
        order_js = ('(() => { const c = document.querySelector(".rstep.cd.open"); if (!c) return null; const out = []; '
                    'let cur = null; for (const el of c.querySelectorAll(".sockh .ssub, .g .grow input.t")) { '
                    'if (el.classList.contains("ssub")) { cur = []; out.push(cur); } else cur.push(el.dataset.id); } '
                    'return out; })()')
        n = dt.js('document.querySelectorAll("#app .rstep.cd > .grow [data-more]").length')
        sk, before = None, None
        for i in range(n):
            more = dt.js('document.querySelectorAll("#app .rstep.cd > .grow [data-more]")[%d].dataset.more' % i)
            ed.click(Q('[data-more=%s]' % J(more)))
            dt.pump(0.3)
            got = dt.js(order_js) or []
            if len(got) >= 2 and any(len(x) >= 2 for x in got):
                sk, before = more, got
                break
            ed.click(Q('[data-more=%s]' % J(more)))
            dt.pump(0.2)
        if not sk:
            raise LookupError('в плане нет умения с двумя гнёздами, где в гнезде есть замена')
        ed.click(Q('button[data-smv=%s]' % J('%s:1:-1' % sk)))
        dt.pump(0.3)
        want = [before[1], before[0]] + before[2:]
        k = next(i for i, x in enumerate(want) if len(x) >= 2)
        ed.click(Q('button[data-gmv=%s]' % J('%s:1' % want[k][0])))
        dt.pump(0.3)
        want[k] = [want[k][1], want[k][0]] + want[k][2:]
        shown = dt.js(order_js)
        goals = ed.written()
        mine = [g['id'] for g in goals if g.get('for') == sk and g.get('kind') == 'support'] if isinstance(goals, list) else goals
        flat = [x for so in want for x in so]
        say(name, shown == want and mine == flat,
            'умение %s · было %r · стало на странице %r · в файле %r' % (sk, before, shown, mine))

    def skill_group_case(name):
        """Стрелка «Ниже» у умения группы, когда между ним и следующим умением той же группы в файле стоит умение
        другой группы (иначе — у любой группы из двух умений): на странице умение встаёт за соседом по группе; в записанном
        файле оно за ним же, а остальные умения стоят в прежнем порядке."""
        ed.open('gems')
        groups = dt.js('(() => { const out = [[]]; for (const el of document.querySelectorAll('
                       '"#app section .ssep.skg, #app section .rstep.cd > .grow input[data-pick^=\\"ns:\\"], '
                       '#app section .rstep.cd > .grow .nw-ro[data-sk]")) { '
                       'if (el.classList.contains("skg")) out.push([]); else out[out.length - 1].push(el.dataset.id || el.dataset.sk); } '
                       'return out.filter(x => x.length); })()')
        order = [g['id'] for g in json.loads((ed.plan_dir / 'build.json').read_text(encoding='utf-8'))['goals']
                 if g.get('kind') == 'skill']
        pick = None
        for grp in groups:
            for a, b in zip(grp, grp[1:]):
                apart = order.index(b) - order.index(a) > 1
                if apart or pick is None:
                    pick = (a, b, apart)
                if apart:
                    break
            if pick and pick[2]:
                break
        if not pick:
            raise LookupError('в плане нет группы умений из двух умений')
        a, b, apart = pick
        ed.click(Q('button[data-mv=%s]' % J('%s:1' % a)))
        dt.pump(0.3)
        after = dt.js('(() => { const out = [[]]; for (const el of document.querySelectorAll('
                      '"#app section .ssep.skg, #app section .rstep.cd > .grow input[data-pick^=\\"ns:\\"], '
                      '#app section .rstep.cd > .grow .nw-ro[data-sk]")) { '
                      'if (el.classList.contains("skg")) out.push([]); else out[out.length - 1].push(el.dataset.id || el.dataset.sk); } '
                      'return out.filter(x => x.length); })()')
        goals = ed.written()
        mine = [g['id'] for g in goals if g.get('kind') == 'skill'] if isinstance(goals, list) else goals
        grp = next(x for x in after if a in x) if isinstance(after, list) and any(a in x for x in after) else []
        page_ok = a in grp and b in grp and grp.index(a) == grp.index(b) + 1
        file_ok = isinstance(mine, list) and mine.index(a) == mine.index(b) + 1 and [x for x in mine if x != a] == [x for x in order if x != a]
        say(name, page_ok and file_ok, 'умение %s за %s (в файле между ними умения других групп: %s) · группа на странице %r · '
            'умения в файле %r' % (a, b, 'да' if apart else 'нет', grp, mine))

    def auto_skill_case(name):
        """Умение предмета плана, которого в файле нет (granted.py: их слова 2026-12-15 «они должна сами появляться когда в
        плане добавлен предмет»), стоит на странице в своей группе само, название — справкой, без поля выбора. Стрелка «Выше»
        записывает его в план на то место, что показывает страница: в файле оно перед соседом по группе, шагов «Надеть» и
        «Снять» у него нет — их даёт предмет."""
        ed.open('gems')
        groups = dt.js('(() => { const out = [[]]; for (const el of document.querySelectorAll('
                       '"#app section .ssep.skg, #app section .rstep.cd > .grow input[data-pick^=\\"ns:\\"], '
                       '#app section .rstep.cd > .grow .nw-ro[data-sk]")) { '
                       'if (el.classList.contains("skg")) out.push([]); else out[out.length - 1].push(el.dataset.id || el.dataset.sk); } '
                       'return out.filter(x => x.length); })()')
        order = [g['id'] for g in json.loads((ed.plan_dir / 'build.json').read_text(encoding='utf-8'))['goals']
                 if g.get('kind') == 'skill']
        pick = next(((a, grp) for grp in groups for a in grp[1:] if a not in order), None)
        if not pick:
            raise LookupError('в плане нет умения предмета, которого нет в файле, с соседом выше по группе')
        a, grp = pick
        above = grp[grp.index(a) - 1]
        ed.click(Q('button[data-mv=%s]' % J('%s:-1' % a)))
        dt.pump(0.3)
        goals = ed.written()
        mine = [g for g in goals if g.get('kind') == 'skill'] if isinstance(goals, list) else []
        ids = [g['id'] for g in mine]
        rec = next((g for g in mine if g['id'] == a), None)
        ok = rec is not None and above in ids and ids.index(a) < ids.index(above) and not rec.get('need') and not rec.get('until')
        say(name, ok, 'умение %s (в файле не было) — «Выше» мимо %s · записано %r · умения в файле %r'
            % (a, above, {k: v for k, v in (rec or {}).items() if k != 'id'}, ids if mine else goals))

    def meta_case(name):
        """Мета-умение (их тема 2026-12-15, макет одобрен 2026-12-16): новое умение «Богохульство» строкой выдачи; в его
        карточке блок «Гнёзда» и кнопка «Добавить в гнездо»; у нового гнезда выдача по фокусу — сначала группа камней
        умений, которые мета-умение принимает (пять проклятий), потом группа камней поддержки; «Путы времени» строкой
        выдачи — у камня «камень умения · с 7 ур.»; «Сохранить» — в файле камень гнезда этого умения с этим названием."""
        ed.open('gems')
        before = {p for p, _ in ed.names('ns')}
        ed.click(Q('[data-add="skill"]'))
        dt.pump(0.4)
        pick = next(p for p, _ in ed.names('ns') if p not in before)
        ed.click(P(pick))
        dt.pump(0.2)
        ed.type('Богохул')
        dt.pump(0.4)
        want = 'Богохульство (Blasphemy)'
        listed = ed.rows(pick)
        if want not in listed:
            return say(name, False, 'в выдаче умений нет %r: %r' % (want, listed[:5]))
        ed.click(ed.row(pick, listed.index(want)))
        dt.pump(0.8)
        sk = next(p for p, v in ed.names('ns') if v == want).split(':', 1)[1]
        # новое умение открыто сразу; закрыто — открыть
        if not dt.js('!!%s' % Q('[data-add=%s]' % J('support:' + sk))):
            ed.click(Q('[data-more=%s]' % J(sk)))
            dt.pump(0.4)
        labels = dt.js('[...document.querySelectorAll(".rstep.cd.open .rpar > .lab")].map(x => x.textContent)') or []
        button = dt.js('(%s || {}).textContent || ""' % Q('[data-add=%s]' % J('support:' + sk)))
        before = {p for p, _ in ed.names('nu')}
        ed.click(Q('[data-add=%s]' % J('support:' + sk)))
        dt.pump(0.4)
        sp = next(p for p, _ in ed.names('nu') if p not in before)
        ed.click(P(sp))
        dt.pump(0.4)
        shown = ed.entries(sp)
        groups = [e[1] for e in shown if e[0] == 'group']
        first = [e[1].rsplit('(', 1)[-1].rstrip(')') for e in shown if e[0] == 'row'][:5]
        ed.type('Путы')
        dt.pump(0.4)
        tc = 'Путы времени (Temporal Chains)'
        listed = ed.rows(sp)
        if tc not in listed:
            return say(name, False, 'в выдаче гнезда нет %r: %r · группы %r' % (tc, listed[:5], groups))
        ed.click(ed.row(sp, listed.index(tc)))
        dt.pump(0.8)
        got = next((p for p, v in ed.names('nu') if v == tc), None)
        mid = dt.js('((%s || document.body).closest(".grow") || {querySelector: () => null}).querySelector(".suplv")?.textContent || ""'
                    % (P(got) if got else 'null'))
        goals = ed.written()
        mine = [g for g in goals if g.get('kind') == 'support' and g.get('title') == tc] if isinstance(goals, list) else goals
        owner = next((g['id'] for g in goals if g.get('kind') == 'skill' and g.get('title') == want), None) if isinstance(goals, list) else None
        ok = ('Гнёзда' in labels and 'Камни поддержки' not in labels and button == 'Добавить в гнездо'
              and groups[:2] == ['камни умений — их принимает это мета-умение', 'камни поддержки']
              and first == ['Enfeeble', 'Elemental Weakness', 'Temporal Chains', 'Vulnerability', 'Despair']
              and mid == 'камень умения · с 7 ур.' and isinstance(mine, list) and len(mine) == 1 and mine[0].get('for') == owner)
        say(name, ok, 'блоки карточки %r · кнопка %r · группы выдачи %r · первые строки %r · у камня %r · записано %r (умение %s)'
            % (labels, button, groups, first, mid, mine, owner))

    def unique_case(name):
        """Уникальный предмет в плане (их заметка 2026-12-16): у предмета слота, названного базой, выдача по фокусу
        показывает группу «уникальные»; набрать начало имени первого из них и взять строку мышью; «Сохранить» — в файле
        название уникального, а умения, которые он даёт, программа выводит сама (granted в /api/build: by — этот предмет)."""
        ed.open('items')
        pick = ed.named_item()
        ed.click(P(pick))
        dt.pump(0.4)
        shown = ed.entries(pick)
        # строки после заголовка группы «уникальные»: название и мелкая строка («уникальный · база · даёт: …»)
        rows = dt.js('(() => { const L = %s.parentElement.querySelector(".pk-list"); let on = false; const out = []; '
                     'for (const x of L ? L.children : []) { if (x.classList.contains("pk-g")) on = x.textContent === "уникальные"; '
                     'else if (on && x.classList.contains("pk-row")) out.push([x.querySelector(".pk-n").textContent, '
                     '(x.querySelector(".pk-d") || {}).textContent || ""]); } return out; })()' % P(pick)) or []
        want = next((n for n, d in rows if 'даёт:' in d), None)
        if want is None:
            return say(name, False, 'в выдаче нет уникального, который даёт умение: группы %r, строки %r'
                       % ([e[1] for e in shown if e[0] == 'group'], rows[:4]))
        ed.key('Escape')
        dt.pump(0.2)
        ed.click(P(pick))
        dt.pump(0.2)
        ed.type(want.split(' (')[0][:9])
        dt.pump(0.4)
        listed = ed.rows(pick)
        if want not in listed:
            return say(name, False, 'запрос %r: строки %r нет (%r)' % (want.split(' (')[0][:9], want, listed[:5]))
        ed.click(ed.row(pick, listed.index(want)))
        dt.pump(0.8)
        goals = ed.written()
        gid = pick.split(':', 1)[1]
        wrote = next((g.get('title') for g in goals if g['id'] == gid), None) if isinstance(goals, list) else goals
        view = json.loads(urllib.request.urlopen(ed.base + '/api/build?lang=ru', timeout=120).read().decode('utf-8'))
        given = sorted(v.get('title') for v in (view.get('granted') or {}).values() if v.get('by') == want)
        say(name, wrote == want and bool(given), 'выбран %r · записано %r · умения от него: %r' % (want, wrote, given))

    # --- названия, вписанные руками ---
    def new_item(slot):
        """«Добавить предмет» в место slot: поле названия нового предмета."""
        ed.click(Q('[data-smore=%s]' % J(slot)))
        dt.pump(0.3)
        was = {p for p, _ in ed.names('nb')}
        ed.click(Q('[data-add^="base:%s"]' % slot))
        dt.pump(0.4)
        return next(p for p, _ in ed.names('nb') if p not in was)

    def item_card(title):
        """Предмет, чьё поле показывает title: (поле, строки «Из игры» его карточки); свёрнутая карточка раскрывается."""
        pick = next(p for p, v in ed.names('nb') if v == title)
        gid = pick.split(':', 1)[1]
        if not dt.js('!!%s' % Q('select[data-id=%s][data-f="from"]' % J(gid))):
            ed.click(Q('[data-more=%s]' % J(gid)))
            dt.pump(0.3)
        return pick, dt.js('[...%s.closest(".g").querySelectorAll(".fact")].map(x => x.textContent)' % P(pick))

    def as_said(facts, said):
        """Говорит ли карточка то же, что понимает программа (said — gamedata.item_reading)."""
        text = ' '.join(facts)
        if said.get('n'):
            return ANY in text and re.search(r'(?<!\d)%d баз' % said['n'], text) is not None
        return bool(facts) and ANY not in text if said.get('base') else not facts

    def heard(least):
        """Пауза least — и дальше, пока программа не ответит на всё, что страница спросила о названиях (Editor.net). Ответ идёт столько,
        сколько занята машина: 25.12.2026 рядом шли тесты, проверка прочла карточку раньше ответа и сказала об ошибке, которой нет."""
        dt.pump(least)
        until('ответ программы о названии', '!window.__net.open')

    def drawn(what, mark):
        """Ждать, пока страница получит всё, что спросила, и разложит. Счёт ведёт hostile_pages.WATCH, поставленный до неё (Editor.early)."""
        late = hp.wait_drawn(dt, hp.MARKS[mark])
        if late:
            raise LookupError('не дождались: %s: %s' % (what, late))

    def hand_case(name, slot, titles):
        """Названия руками одно за другим в новый предмет места slot: карточка и слова под пустым списком — то, что понимает
        программа. Последнее записывается: после нового открытия карточка говорит то же."""
        ed.cat = ed.cat or gamedata.load(ed.data)
        takes = places.takes(ed.cat, slot)
        ed.open('items')
        ed.net()
        pick, bad, seen = new_item(slot), [], []
        for title in titles:
            said = gamedata.item_reading(ed.cat, title, takes)
            ed.click(P(pick))
            dt.pump(0.2)
            ed.type(title)
            heard(0.4)
            listed = ed.entries(pick)
            note = '' if any(x[0] == 'row' for x in listed) else ' '.join(x[1] for x in listed)
            ed.key('Enter')
            heard(0.5)
            pick, facts = item_card(title)
            told = (str(said['n']) in note if said.get('n') else 'Из игры' in note if said else UNNAMED in note) if note else True
            seen.append('%r — %s' % (title, facts or 'не из игры'))
            if not as_said(facts, said) or not told:
                bad.append('%r: программа %r, карточка %r, под списком %r' % (title, said, facts, note))
        wrote = title_of(ed.written(), pick)
        ed.open('items', restore=False)
        ed.click(Q('[data-smore=%s]' % J(slot)))
        dt.pump(0.3)
        again = item_card(titles[-1])[1]
        say(name, not bad and wrote == titles[-1] and as_said(again, said), '; '.join(bad) or '%s · записано %r · после нового открытия %r'
            % ('; '.join(seen), wrote, again))

    def slow_name_case(name):
        """Ответ о названии задержался: страница не говорит, что такого в игре нет, спрашивает не о каждой букве, а карточку
        дописывает сама. Ответ потерян — спрашивает следующая буква, а букв больше нет — перерисовка."""
        ed.open('items')
        pick = new_item('boots')
        ed.net(mute=True)
        ed.click(P(pick))
        dt.pump(0.2)
        ed.type('Сапоги (Boots): жёлтые')
        dt.pump(0.4)
        note = ' '.join(x[1] for x in ed.entries(pick))
        ed.key('Enter')
        dt.pump(0.4)
        pick, before = item_card('Сапоги (Boots): жёлтые')
        dt.js('window.__net.go()')
        heard(0.6)
        after, asked = item_card('Сапоги (Boots): жёлтые')[1], dt.js('window.__net.asked')
        lost = []
        for title, more in (('Stiefe', 'l'), ('Bottes', '')):            # спрашивает следующая буква; букв больше нет — перерисовка
            dt.js('window.__net.dumb = true')
            ed.click(P(pick))
            dt.pump(0.2)
            ed.type(title)
            dt.pump(0.4)
            dt.js('window.__net.dumb = false')
            if more:
                ed.type(more)
                heard(0.4)
            ed.key('Enter')
            heard(0.6)
            pick, facts = item_card(title + more)
            lost.append(' '.join(facts))
        ok = UNNAMED not in note and not before and ANY in ' '.join(after) and asked <= 3 and all(ANY in x for x in lost)
        say(name, ok, 'пока ответа нет: под списком %r, в карточке %r · ответ пришёл: %r, спрошено раз: %s · после потерянного ответа: %r'
            % (note, before, after, asked, lost))

    def hand_cases():
        hand_case('название руками: сапоги', 'boots', ('жёлтые сапоги', 'Boots', 'Stiefel: gelb', 'Сапоги (жёлтые)'))
        hand_case('название руками: оружие', 'weapon', ('Короткий меч (Shortsword): с огнём', 'Короткий меч: с огнём', 'какой-то меч',
                                                       'Пепел (Ashrend): с жизнью', 'Shortsword: fire'))
        slow_name_case('название руками: ответ программы задержался, потерялся')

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

    def rename(pick, text, end='Enter'):
        """Набрать в поле названия text; end — клавиша, которой ввод закончен (None — курсор остаётся в поле)."""
        ed.click(P(pick))
        dt.pump(0.2)
        ed.type(text)
        dt.pump(0.2)
        if end:
            ed.key(end)
            dt.pump(0.5)

    def title_of(goals, pick):
        """Название цели поля pick в записанных целях; записи не вышло — чем она кончилась."""
        return next((g.get('title') for g in goals if g['id'] == pick.split(':', 1)[1]), None) if isinstance(goals, list) else goals

    def copies():
        """Копии прежних версий файла билда — по одной на каждую запись; старые программа убирает, поэтому считают новые имена."""
        return {p.name for p in (ed.plan_dir.parent.parent / 'backup' / 'plans' / ed.plan_dir.name).glob('build.build-*')}

    def answered(n=1):
        """Ждать, пока программа ответит на n записей этой страницы (ответ задержан — страница его ещё не видела)."""
        for _ in range(240):
            if dt.js('window.__net.got') >= n:
                return
            dt.pump(0.25)
        raise RuntimeError('программа не ответила на запись')

    def cut_read_case(name):
        """План записан, а читать его у программы странице больше нельзя: связь срывается. Записанное она знает из ответа на
        запись — «Сохранить» погасла, следующую правку программа принимает. Раньше страница перечитывала план отдельным
        запросом: он сорвался (22.12.2026) — «сохранено», «Сохранить» горит, а следующая запись отклонена."""
        ed.open('gems')
        pick = support()
        ed.net(cut=True)
        got = []
        for text in ('мой камень', 'другой камень'):
            rename(pick, text)
            got.append(title_of(ed.written(), pick))
        say(name, got == ['мой камень', 'другой камень'], 'записано: сначала %r, потом %r' % tuple(got))

    def lost_answer_case(name):
        """Ответ на запись потерян по дороге: план записан, страница этого не знает и повторяет. Программа узнаёт повтор:
        второй раз не пишет, отвечает «записано» — и следующую правку принимает. Раньше — «не сохранено: нет связи с
        программой», а следующая запись отклонена."""
        ed.open('gems')
        pick = support()
        ed.net(lose=1)
        was = copies()
        rename(pick, 'мой камень')
        first = title_of(ed.written(), pick)
        posts, wrote = dt.js('window.__net.posts'), len(copies() - was)
        rename(pick, 'другой камень')
        then = title_of(ed.written(), pick)
        say(name, (first, posts, wrote, then) == ('мой камень', 2, 1, 'другой камень'),
            'записано %r · запросов записи %d, файл записан раз: %d · следующая правка: %r' % (first, posts, wrote, then))

    def two_supports():
        """Раскрыть карточку умения из камня, у которого есть сосед ниже и два названных камня поддержки: (стрелка «Ниже», поле
        его шага, поля камней)."""
        for i in range(dt.js('document.querySelectorAll("#app [data-more]").length')):
            more = dt.js('document.querySelectorAll("#app [data-more]")[%d].dataset.more' % i)
            ed.click(Q('[data-more=%s]' % J(more)))
            dt.pump(0.2)
            sups = [p for p, v in ed.names('nu') if v.strip()]
            down, need = Q('#app [data-mv=%s]' % J(more + ':1')), Q('#app select[data-id=%s][data-f="need"]' % J(more))
            if len(sups) > 1 and dt.js('(() => { const b = %s; return !!b && !b.disabled && !!%s; })()' % (down, need)):
                return down, need, sups
            ed.click(Q('[data-more=%s]' % J(more)))
            dt.pump(0.1)
        raise LookupError('в плане нет умения с двумя камнями поддержки и соседом ниже')

    def while_saving_case(name):
        """Правки, сделанные, пока программа записывает план: стрелка умения, шаг из списка, своё название с Enter и название,
        которое ещё набирают. Ответ пришёл — они на странице, курсор в поле, внизу «сохранено: … · есть несохранённые
        правки»; следующая запись их записывает. Раньше их молча стирал план, перечитанный после записи."""
        ed.open('gems')
        down, need, (one, two) = (lambda d, n, s: (d, n, s[:2]))(*two_supports())
        gid = dt.js('%s.dataset.id' % need)
        order = lambda: [p.split(':', 1)[1] for p, _ in ed.names('ns')]      # noqa: E731
        now = lambda: (order(), dt.js('%s.value' % need), dict(ed.names('nu')).get(one), dict(ed.names('nu')).get(two))     # noqa: E731
        rename(one, 'мой камень')
        ed.net(hold=True)
        ed.click(Q('#save'))
        answered()
        was = order()
        mate = was[was.index(gid) + 1]
        ed.click(down)
        dt.pump(0.4)
        step = dt.js('(() => { const s = %s, o = [...s.options].map(x => x.value).filter(v => v && v !== s.value); s.value = o[0]; '
                     's.dispatchEvent(new Event("change", {bubbles: true})); return o[0]; })()' % need)
        dt.pump(0.4)
        rename(two, 'второй камень')
        rename(one, 'третий', end=None)
        want = now()
        wait = dt.js('%s.disabled && %s.disabled' % (Q('#save'), Q('#reset')))
        dt.js('window.__net.go()')
        end = ed.said()
        got, inside, first = now(), ed.look(one)['inField'], ed.goals()
        ed.key('Enter')
        dt.pump(0.5)
        goals = ed.written()
        lower = lambda ids: ids.index(mate) < ids.index(gid)     # noqa: E731
        wrote = goals
        if isinstance(goals, list):
            wrote = (lower([g['id'] for g in goals]), next(g.get('need') for g in goals if g['id'] == gid), title_of(goals, one), title_of(goals, two))
        done = (True, step, 'третий', 'второй камень')
        ok = (not lower(was) and (lower(want[0]),) + want[1:] == done and got == want and inside and wait and bool(end) and end[0]
              and not end[2] and end[1].endswith(UNSAVED) and title_of(first, one) == 'мой камень' and wrote == done)
        say(name, ok, 'кнопки %s · внизу %r · правки на странице: %s, курсор %s · в файле сначала %r · следующая запись: %s' % (
            'ждут' if wait else 'НЕ ждут', end, 'все на месте' if got == want else 'БЫЛИ %r, СТАЛИ %r' % (want, got), 'в поле' if inside else 'ВНЕ поля',
            title_of(first, one), 'все правки' if wrote == done else 'НЕ ВСЕ: %r' % (wrote,)))

    def cursor_while_saving_case(name, version=False):
        """Курсор, поставленный в поле, пока программа записывает план, остаётся в нём, когда ответ пришёл: набранное дальше
        ложится в это поле. Раньше страница перерисовывалась, название этапа уходило из-под курсора, и буквы пропадали.
        version — поле названия версии восхождения: точка «есть несохранённое» у её вкладки гаснет и без перерисовки."""
        sel = '#app input[data-tname]' if version else '#app input[data-name="0"]'
        ed.open('tree' if version else 'stages', ready=sel)
        if version:
            tree_tab('ascendancy')
        field, dot = Q(sel), lambda: dt.js('!!%s' % Q('#app .vtab.on .mdot'))
        ed.click(field)
        dt.pump(0.2)
        ed.type('Ъ')
        ed.key('Tab')
        dt.pump(0.4)
        ed.net(hold=True)
        lit = dot()
        ed.click(Q('#save'))
        answered()
        ed.click(field)
        dt.pump(0.2)
        was = dt.js('%s.value' % field)
        dt.js('window.__net.go()')
        end, left = ed.said(), dot()
        ed.type('Ы')
        ed.key('Tab')
        dt.pump(0.4)
        got = dt.js('%s.value' % field)
        wrote = ed.written()
        if isinstance(wrote, list):
            raw = json.loads((ed.plan_dir / 'build.json').read_text(encoding='utf-8'))
            wrote = [x['name'] for x in (raw['ascendancy']['phases'] if version else raw['stages'])]
        ok = (bool(end) and not end[0] and end[1].startswith(SAVED) and got != was and got.replace('Ы', '', 1) == was
              and got in wrote and (lit, left) == (version, False))
        say(name, ok, 'внизу %r · в поле было %r, набрали «Ы»: %r · записано %r%s' % (
            end, was, got, wrote, ' · точка у вкладки: до записи %s, после — %s' % ('есть' if lit else 'НЕТ', 'ЕСТЬ' if left else 'нет') if version else ''))

    def period_while_saving_case(name):
        """Период слота, заведённый, пока программа записывает план, остаётся на странице: предмета в нём ещё нет, и в плане
        его нет — знает о нём только страница. Раньше его стирал план, перечитанный после записи."""
        ed.open('items')
        ed.click(Q('[data-smore="weapon"]'))
        dt.pump(0.3)
        choose = lambda sel: dt.js('(() => { const s = %s, o = [...s.options].map(x => x.value).filter(v => v && v !== "-" && v !== s.value); '      # noqa: E731
                                   's.value = o[5]; s.dispatchEvent(new Event("change", {bubbles: true})); return o[5]; })()' % Q(sel))
        periods = lambda: dt.js('[...document.querySelectorAll(%s)].map(x => x.dataset.cur)' % J('#app select[data-wfrom^="weapon|"]'))      # noqa: E731
        choose('#app select[data-id][data-f="need"]')
        dt.pump(0.4)
        ed.net(hold=True)
        ed.click(Q('#save'))
        answered()
        was, step = periods(), choose('#app select[data-wadd="weapon"]')
        dt.pump(0.4)
        want = periods()
        dt.js('window.__net.go()')
        end, got = ed.said(), periods()
        for tab in ('gems', 'items'):        # вкладка нарисована заново
            ed.click(Q('[data-tab="%s"]' % tab))
            dt.pump(0.4)
        then = periods()
        ok = (step not in was and sorted(want) == sorted(was + [step]) and got == want and then == want and bool(end)
              and end[1].startswith(SAVED))
        say(name, ok, 'внизу %r · периоды «Оружия»: были %r, заведён с шага %r · после записи %r · вкладка открыта заново: %r' % (
            end, was, step, got, then))

    def known_after_saving_case(name):
        """Записано, а страница под курсором не перерисована: что записанное изменило на других вкладках, она уже знает из
        ответа на запись, а замечания проверки пересчитаны. В «Оружии», с середины плана, выбран посох: на «Умениях» —
        умение, которое он даёт, у «Второй руки» — до какого шага её носят, на «Билде» — сколько замечаний. Верно — как на
        той же странице, открытой заново."""
        text, bom = buildplan.read_text(ed.orig / 'build.json')
        late = {'id': 'weapon-late', 'slot': 'weapon', 'use': 'utzaal', 'need': 'utzaal', 'title': 'Жезлы (Wand)'}
        made = buildplan.render_sections(text, {'goals': json.loads(text)['goals'] + [late]})
        ed.leave()
        ed.restore()
        (ed.plan_dir / 'build.json').write_bytes(('\ufeff' if bom else '').encode('utf-8') + made.encode('utf-8'))
        for _ in range(80):
            v = json.loads(urllib.request.urlopen(ed.base + '/api/build?lang=ru', timeout=120).read().decode('utf-8'))
            if any(g.get('id') == late['id'] for g in v.get('goals') or ()):
                break
            time.sleep(0.25)
        else:
            raise RuntimeError('программа не перечла план с периодом оружия')

        def opened():
            ed.open('items', restore=False)
            for slot in ('weapon', 'offhand'):
                ed.click(Q('[data-smore="%s"]' % slot))
                dt.pump(0.3)

        opened()
        ends = lambda: dt.js('[...document.querySelectorAll(%s)].map(x => (x.parentElement.querySelector(".wend") || {}).textContent || "")'      # noqa: E731
                             % J('#app select[data-wfrom^="offhand|"]'))
        given = lambda: dt.js('[...document.querySelectorAll("#app .nw-ro[data-sk]")].map(x => x.dataset.sk)')      # noqa: E731
        count = lambda: dt.js('parseInt(%s.textContent) || 0' % Q('[data-tab="build"] .cnt'))      # noqa: E731

        def known():
            seen = []
            for tab, look in (('gems', given), ('items', ends)):
                ed.click(Q('[data-tab="%s"]' % tab))
                dt.pump(0.5)
                seen.append(look())
            return seen + [count()]

        was, pick = known(), 'nb:' + late['id']
        ed.net(hold=True, deaf=True)         # пока записи нет, узнать об этом странице неоткуда
        ed.click(P(pick))
        dt.pump(0.2)
        ed.type('Пепельный посох')
        dt.pump(0.4)
        ed.click(ed.row(pick, 0))
        dt.pump(0.6)
        field = next((p for p, v in ed.names('nb') if '(Ashen Staff)' in v), None)
        if field is None:
            return say(name, False, 'посох не выбран: поля предметов %r' % ed.names('nb'))
        ed.click(Q('#save'))
        answered()
        ed.click(P(field))
        dt.pump(0.2)
        dt.js('window.__net.deaf = false; window.__net.go()')
        end, inside = ed.said(), ed.look(field)['inField']
        for _ in range(60):          # замечания страница спрашивает у программы сама
            dt.pump(0.25)
            if dt.js('window.__net.checks'):
                break
        dt.pump(0.5)
        now = count()                # пока вкладку не сменили: смена нарисовала бы страницу заново
        ed.key('Escape')
        got = known()[:2] + [now]
        opened()
        want = known()
        say(name, bool(end) and not end[0] and inside and got == want and 'skill-firebolt' in got[0] and 'skill-firebolt' not in was[0],
            'внизу %r, курсор %s · умения предметов, сроки «Второй руки», замечаний: были %r, стали %r%s' % (
                end, 'в поле' if inside else 'ВНЕ поля', was, got, '' if got == want else ', а ВЕРНО %r' % want))

    def ask_leave():
        """«Игра» в шапке: спросил ли редактор о несохранённых правках."""
        ed.click(Q('#hbar a[data-mode]'))
        dt.pump(0.3)
        return dt.js('!!%s' % Q('[data-leave="save"]'))

    def landed(words):
        """Ждать, чем кончился вопрос об уходе: (адрес страницы, слова внизу) — ушла из редактора или написала words."""
        where = said = None
        for _ in range(80):
            dt.pump(0.25)
            try:
                where, said = dt.js('[location.pathname, (%s || {}).textContent || ""]' % Q('#msg'))
            except Exception:       # страница как раз меняется
                continue
            if where != '/admin' or words in said:
                break
        return where, said

    def leave_while_saving_case(name, late=False):
        """«Сохранить», ещё правка и сразу «Игра»: первая запись идёт, редактор спрашивает о правках — «Сохранить» дожидается её,
        записывает вторую и уходит. late — правок больше нет, а запись кончилась раньше, чем на вопрос ответили: записывать
        уже нечего, «Сохранить» просто уходит. Раньше вместо ухода — отказ: «не сохранено: План изменился…» и «не сохранено:
        нечего записывать…»."""
        ed.open('gems')
        one, two = two_supports()[2][:2]
        rename(one, 'мой камень')
        ed.net(hold=True)
        ed.click(Q('#save'))
        answered()
        if not late:
            rename(two, 'второй камень')
        asked = ask_leave()
        if late:
            dt.js('window.__net.go()')
            ed.said()
        if asked:
            ed.click(Q('[data-leave="save"]'))
        dt.pump(0.3)
        if not late:
            dt.js('window.__net.go()')
        where, said = landed('не сохранено')
        wrote = [title_of(ed.goals(), p) for p in ((one,) if late else (one, two))]
        say(name, asked and where == '/' and wrote == ['мой камень', 'второй камень'][:len(wrote)], 'вопрос о правках %s · открыта страница %r · записано %r%s' % (
            'задан' if asked else 'НЕ задан', where, wrote, ' · ' + said if 'не сохранено' in (said or '') else ''))

    def back_while_saving_case(name):
        """Правку вернули руками, пока программа её записывает, и сразу «Игра»: на странице уже то, что было до неё, а в план
        ляжет правка. Редактор ждёт ответа и спрашивает; «Сохранить» — и в плане то, что на странице. Раньше он уходил молча,
        и в плане оставалась правка, которую вернули."""
        ed.open('gems')
        need = two_supports()[1]
        gid, was = dt.js('[%s.dataset.id, %s.value]' % (need, need))
        other = dt.js('[...%s.options].map(x => x.value).find(v => v && v !== %s)' % (need, J(was)))
        choose = lambda v: dt.js('(() => { const s = %s; s.value = %s; s.dispatchEvent(new Event("change", {bubbles: true})); })()' % (need, J(v)))      # noqa: E731
        step = lambda: next(g.get('need') or '' for g in ed.goals() if g['id'] == gid)      # noqa: E731
        choose(other)
        dt.pump(0.4)
        ed.net(hold=True)
        ed.click(Q('#save'))
        answered()
        first = step()
        choose(was)
        dt.pump(0.4)
        early = ask_leave()
        left = dt.js('location.pathname') != '/admin'
        asked = False
        if not left:
            dt.js('window.__net.go()')
            for _ in range(60):
                dt.pump(0.25)
                asked = dt.js('!!%s' % Q('[data-leave="save"]'))
                if asked:
                    break
        if asked:
            ed.click(Q('[data-leave="save"]'))
            landed('не сохранено')
        where = dt.js('location.pathname')
        say(name, first == other and not early and asked and where == '/' and step() == was,
            '%s · открыта страница %r · шаг умения: был %r, записан %r, вернули %r, в плане %r' % (
                'спросил до ответа' if early else 'ушёл молча' if left else 'спросил после ответа' if asked else 'НЕ спросил',
                where, was, first, was, step()))

    def stay_while_saving_case(name, esc):
        """«Игра», на вопрос о правках — «Сохранить», и, пока идёт запись, передумали (esc — вопрос закрыт клавишей) или план
        за вопросом изменился. Редактор остаётся, а следующая правка записывается. Раньше страница уходила, как только запись
        кончалась, и всё сделанное за это время пропадало вместе с ней."""
        ed.open('gems')
        down, need, (one, two) = (lambda d, n, s: (d, n, s[:2]))(*two_supports())
        gid = dt.js('%s.dataset.id' % need)
        place = lambda goals: [g['id'] for g in goals if g.get('kind') == 'skill'].index(gid)     # noqa: E731
        was = place(ed.goals())
        rename(one, 'мой камень')
        ed.net(hold=True)
        asked = ask_leave()
        if asked:
            ed.click(Q('[data-leave="save"]'))
        answered()
        if esc:
            ed.key('Escape')
        else:
            dt.js('%s.click()' % down)
        dt.pump(0.4)
        closed = not dt.js('!!%s' % Q('.leave'))
        dt.js('window.__net.go()')
        where, said = landed(SAVED)
        try:
            rename(two, 'второй камень')
            goals = ed.written()
        except Exception:           # редактора уже нет
            goals = None
        where = dt.js('location.pathname')
        wrote = (title_of(goals, one), title_of(goals, two), place(goals) > was) if isinstance(goals, list) else goals
        say(name, asked and closed == esc and where == '/admin' and wrote == ('мой камень', 'второй камень', not esc),
            'вопрос %s%s · открыта страница %r · внизу %r · в файле после следующей записи: %r' % (
                'задан' if asked else 'НЕ задан', ', Esc его %s' % ('закрыл' if closed else 'НЕ закрыл') if esc else ', план за ним правили',
                where, said, wrote))

    def until(what, js):
        """Ждать, пока выражение js на странице не станет верным; его значение."""
        for _ in range(120):
            try:
                got = dt.js(js)
            except Exception:       # страница как раз меняется
                got = None
            if got:
                return got
            dt.pump(0.25)
        raise LookupError('не дождались: %s' % what)

    def library(body):
        """Запрос библиотеке планов мимо редактора — как с другой страницы. Ответ программы."""
        req = urllib.request.Request(ed.base + '/api/plans', data=json.dumps(body).encode('utf-8'), headers={'Content-Type': 'application/json'})
        return json.loads(urllib.request.urlopen(req, timeout=120).read().decode('utf-8'))

    def copies_of_plan(*titles):
        """Ещё планы в пробной библиотеке — копии плана героя: их id."""
        return [planlib.copy(ed.plan_dir.parent, ed.plan_dir.name, t) for t in titles]

    def drop_plans(*ids):
        """Герой — снова по плану пробы, лишних планов нет."""
        ed.leave()
        library({'use': ed.plan_dir.name})
        for pid in ids:
            shutil.rmtree(ed.plan_dir.parent / pid, ignore_errors=True)

    def ask_switch(pid, new=False, gone=False):
        """В шапке: выбрать план pid (new — «Новый план» на его основе; gone — его тем временем убрали), на вопрос о правках —
        «Отменить правки». Спросил ли редактор."""
        ed.click(Q('#hbar [data-ctx="toggle"]'))
        until('список планов', '!!%s' % Q('#ctx [data-cxpick="%s"]' % pid))
        if new:
            ed.click(Q('#ctx [data-cxnew]'))
            until('окно «Новый план»', '!!%s' % Q('#ctxnew [data-nw="base"]'))
            dt.js('(() => { const s = %s; s.value = %s; s.dispatchEvent(new Event("change", {bubbles: true})); })()' % (Q('#ctxnew [data-nw="base"]'), J(pid)))
            dt.pump(0.2)
        if gone:
            shutil.rmtree(ed.plan_dir.parent / pid)
        ed.click(Q('#ctxnew [data-nw="create"]' if new else '#ctx [data-cxpick="%s"]' % pid))
        dt.pump(0.3)
        if not new and dt.js('!!%s' % Q('#ctx [data-cxyes]')):        # герой в игре — выбор подтверждают
            ed.click(Q('#ctx [data-cxyes]'))
            dt.pump(0.3)
        asked = dt.js('!!%s' % Q('[data-leave="drop"]'))
        if asked:
            ed.click(Q('[data-leave="drop"]'))
        return asked

    def refused_case(name, new=False):
        """Сменить план не вышло: пока список был открыт, план убрали (new — новый план на его основе не создан). Редактор
        остался вместе с правками, которые на вопрос велено было отменить: закрыть страницу молча нельзя, герой, ушедший к
        третьему плану, замечен, правки записываются. Раньше страница считала себя ушедшей: браузер не спрашивал, и правки
        пропадали с вкладкой."""
        gone, third = copies_of_plan('Убранный план', 'Третий план')
        try:
            ed.open('gems')
            pick = support()
            rename(pick, 'мой камень')
            first = ask_switch(gone, new, gone=True)
            said = until('отказ программы', '(%s || {}).textContent' % Q('#ctxnew .cxmsg' if new else '#ctx .cxmsg'))
            ed.key('Escape')
            dt.pump(0.3)
            again = ed.browser_asks()
            library({'use': third})
            dt.js('dispatchEvent(new Event("focus")), 1')
            moved = until('слова о смене плана', '%s.textContent.startsWith("Герой идёт теперь по") || %s.disabled' % (Q('#msg'), Q('#save')))
            note = dt.js('%s.textContent' % Q('#msg'))
            wrote = title_of(ed.written(), pick)
            say(name, first and again and moved and 'Третий план' in note and wrote == 'мой камень',
                'вопрос редактора %s · отказ: %r · закрывают вкладку: браузер %s · герой ушёл к третьему плану: %r · записано %r' % (
                    'задан' if first else 'НЕ задан', said, 'спрашивает' if again else 'МОЛЧИТ', note, wrote))
        finally:
            drop_plans(gone, third)

    def switched_case(name, new=False):
        """Другой план в шапке (new — «Новый план» на его основе), на вопрос о правках — «Отменить правки»: редактор открывает его,
        браузер второй раз не спрашивает, а прежний план — каким был."""
        other, = copies_of_plan('Другой план')
        before = {p.name for p in ed.plan_dir.parent.iterdir()}
        try:
            ed.open('gems')
            pick = support()
            was = title_of(ed.goals(), pick)
            rename(pick, 'мой камень')
            seen = len(dt.events)
            asked, twice, now = ask_switch(other, new), False, None
            for _ in range(120):
                dt.pump(0.25)
                if any(ev['method'] == 'Page.javascriptDialogOpening' for ev in dt.events[seen:]):
                    twice = True
                    dt.call('Page.handleJavaScriptDialog', accept=True)
                    break
                try:
                    now = dt.js('document.querySelector("#app section") ? CTX.edit : null')
                except Exception:       # страница как раз меняется
                    continue
                if now and now != ed.plan_dir.name:
                    break
            made = {p.name for p in ed.plan_dir.parent.iterdir()} - before
            say(name, asked and not twice and (now in made if new else now == other) and title_of(ed.goals(), pick) == was,
                'вопрос редактора %s · вопрос браузера %s · в редакторе план %r, выбран %r · в прежнем записано %r' % (
                    'задан' if asked else 'НЕ задан', 'ЗАДАН' if twice else 'не задан', now, sorted(made) if new else other, title_of(ed.goals(), pick)))
        finally:
            drop_plans(other, *({p.name for p in ed.plan_dir.parent.iterdir()} - before))

    def stopped_case(name):
        """Уход не состоялся: «Игра» ещё не ответила, а загрузку остановили (Esc). Страница осталась вместе с правками, которые на вопрос
        велено было отменить, — закрыть её молча браузер не даёт, и окну программы она отвечает вопросом."""
        ed.open('gems')
        rename(support(), 'мой камень')
        dt.call('Fetch.enable', patterns=[{'urlPattern': '*', 'resourceType': 'Document', 'requestStage': 'Request'}])
        try:
            ed.click(Q('#hbar a[data-mode]'))
            until('вопрос редактора', '!!%s' % Q('[data-leave="drop"]'))
            seen = len(dt.events)
            ed.click(Q('[data-leave="drop"]'))
            for _ in range(80):
                if any(ev['method'] == 'Fetch.requestPaused' for ev in dt.events[seen:]):
                    break
                dt.pump(0.25)
            held = any(ev['method'] == 'Fetch.requestPaused' for ev in dt.events[seen:])
            dt.call('Page.stopLoading')
        finally:
            dt.call('Fetch.disable')
        dt.pump(6)
        got = [held, dt.js('location.pathname'), ed.browser_asks(), ask(1), boxes()]
        if got[1:4] == ['/admin', True, 'wait']:
            ed.key('Escape')
            dt.pump(0.3)
            rename(support(), 'другой камень')
            got.append(title_of(ed.written(), support()))
        say(name, got == [True, '/admin', True, 'wait', 1, 'другой камень'],
            'загрузка остановлена, страница, вопрос браузера, ответ окну, вопросов, записана правка: %r' % got)

    def ask(n, update=0):
        """Окно программы спрашивает страницу, можно ли закрывать (desktop.CloseGuard): n — номер вопроса; update — закроет
        обновление."""
        return dt.js('window.closeGuard ? closeGuard(%d, %d) : "НЕ СПРОСИТЬ"' % (n, update))

    def boxes():
        """Сколько вопросов о правках на экране."""
        return dt.js('document.querySelectorAll(".leave").length')

    def played(seen):
        """Страница ушла в «Игру», и браузер о правках не спросил (seen — сколько его событий было до ухода)."""
        for _ in range(80):
            dt.pump(0.25)
            if any(ev['method'] == 'Page.javascriptDialogOpening' for ev in dt.events[seen:]):
                dt.call('Page.handleJavaScriptDialog', accept=True)
                return False
            try:
                if dt.js('location.pathname + document.readyState') == '/complete':
                    return True
            except Exception:       # страница как раз меняется
                pass
        return False

    def window_case(name):
        """Закрывают окно программы. Браузер об этом страницу не спрашивает — спрашивает окно (desktop.CloseGuard), и повторяет,
        пока не услышит решение: go — закрывать, stay — остаться, wait — вопрос на экране. Правок нет — go сразу. Есть — вопрос
        один, сколько ни спрашивай; «Остаться» и Esc — stay, и в другой раз вопрос снова; «Сохранить» — go, когда записано.
        Шаг, набранный буквами только что (список его ещё держит), — тоже правка. Раньше окно закрывалось молча."""
        ed.open('gems')
        pick = support()
        field = dt.js('%s.value' % P(pick))
        clean = ask(1)
        rename(pick, 'мой камень')                  # окно вот-вот закроется: правки уже не принимаются
        late = [dt.js('%s.value' % P(pick)) == field, dt.js('%s.disabled' % Q('#save'))]
        ed.open('gems')                             # закрывают в другой раз
        pick = support()
        rename(pick, 'мой камень', end=None)        # курсор ещё в поле
        got = [ask(2), ask(2), boxes()]
        if boxes():
            ed.click(Q('[data-leave="stay"]'))
        got += [ask(2), ask(2), boxes(), ask(3)]
        ed.key('Escape')
        got += [ask(3), boxes(), ask(4)]
        ed.net(hold=True)
        if boxes():
            ed.click(Q('[data-leave="save"]'))
            answered()
        got.append(ask(4))
        dt.js('window.__net.go()')
        end = None
        for _ in range(80 if boxes() else 1):
            dt.pump(0.25)
            end = ask(4)
            if end != 'wait':
                break
        wrote = title_of(ed.goals(), pick)
        ed.open('gems')
        need = two_supports()[1]
        gid, was = dt.js('[%s.dataset.id, %s.value]' % (need, need))
        opts = [o for o in dt.js('[...%s.options].map(o => [o.value, o.textContent])' % need) if o[0] != was]
        dt.js('%s.focus()' % need)
        ed.type(unique_prefix(opts, 3, 5)[1][:5])
        typed = [ask(1), boxes(), 'билд' in dt.js('(%s || {}).textContent || ""' % Q('.leave p'))]        # что изменено, вопрос называет
        if boxes():
            ed.click(Q('[data-leave="drop"]'))
        typed.append(ask(1))
        left = next(g.get('need') or '' for g in ed.goals() if g['id'] == gid)
        want = ['wait', 'wait', 1, 'stay', 'stay', 0, 'wait', 'stay', 0, 'wait', 'wait']
        say(name, clean == 'go' and late == [True, True] and got == want and end == 'go' and wrote == 'мой камень' and typed == ['wait', 1, True, 'go'] and left == was,
            'без правок: %r, правка вдогонку не принята: %r · с правками: %r%s · записали: %r, в файле %r · шаг буквами: %r, в файле %r' % (
                clean, late, got, '' if got == want else ', а ВЕРНО %r' % want, end, wrote, typed, 'прежний' if left == was else left))

    def update_case(name):
        """Программу закроет обновление: оно скачалось, пока игрок в редакторе. Правок нет — страница сама уходит в «Игру»: установщик
        запускается не вмиг, а терять там нечего. Есть — вопрос; он появился сам, под руками: нажатие в тот же миг и Esc — ещё не ему, а
        Enter, нажатый следом, ничего не решает. «Остаться» — stay; «Отменить правки» — «Игра», и браузер второй раз не спрашивает."""
        ed.open('gems')
        seen = len(dt.events)
        first = [ask(1, 1), played(seen)]
        ed.open('gems')
        pick = support()
        was = title_of(ed.goals(), pick)
        rename(pick, 'мой камень', end=None)        # курсор ещё в поле
        got = [dt.js('(() => { const said = window.closeGuard ? closeGuard(1, 1) : "НЕ СПРОСИТЬ", b = %s; if (b) { b.click(); document.activeElement.'
                     'dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true})); } return said; })()' % Q('[data-leave="drop"]')), boxes()]
        dt.pump(0.8)
        ed.key('Enter')
        dt.pump(0.6)
        got += [ask(1, 1), boxes(), title_of(ed.goals(), pick) == was]
        if boxes():
            ed.click(Q('[data-leave="stay"]'))
        got += [ask(1, 1), boxes(), ask(2, 1)]
        dt.pump(0.8)
        seen = len(dt.events)
        if boxes():
            ed.click(Q('[data-leave="drop"]'))
        got += [played(seen), title_of(ed.goals(), pick) == was]
        want = ['wait', 1, 'wait', 1, True, 'stay', 0, 'wait', True, True]
        say(name, first == ['wait', True] and got == want, 'без правок: %r · с правками: %r%s' % (first, got, '' if got == want else ', а ВЕРНО %r' % want))

    def misread_case(name):
        """Время шага вписано не временем («x5:30» — оно не время ни в какой миг набора, и других правок нет): записать его нельзя, но
        потерять набранное молча — тоже. Окно закрывают — вопрос; «Сохранить» — остаёмся, внизу сказано, что не так; закрывают
        вкладку — спрашивает браузер. «Отменить правки» — уходить можно."""
        ed.open('route', ready='#app [data-pt]')
        field = Q('#app [data-pt]')
        ed.click(field)
        dt.js('%s.select()' % field)
        ed.type('x5:30')
        got = [ask(1), boxes()]
        text = dt.js('(%s || {}).textContent || ""' % Q('.leave p'))
        if boxes():
            ed.click(Q('[data-leave="save"]'))
            dt.pump(0.5)
        got += [boxes(), ask(1)]
        note, inside = dt.js('%s.textContent' % Q('#msg')), dt.js('%s.value' % field)
        got.append(ed.browser_asks())
        if got[-1]:                     # не спросил — страница открылась заново
            ed.click(Q('#reset'))
            dt.pump(0.4)
            got.append(ask(2))
        say(name, got == ['wait', 1, 0, 'stay', True, 'go'] and 'маршрут' in text and 'это не время' in note and inside == 'x5:30',
            'окно и вкладка: %r · вопрос: %r · внизу: %r · в поле %r' % (got, text, note, inside))

    def over_case(name):
        """Окно программы закрывают, а на странице уже открыто другое — список планов, «Новый план», «О программе»: вопрос о
        правках — над ним (по его кнопке попадает мышь), а Esc убирает только вопрос. Открыт вопрос об уходе в «Игру» — вопрос
        окна встаёт на его место."""
        ed.open('gems')
        rename(support(), 'мой камень')
        got = []
        for num, (what, clicks, on) in enumerate((('список планов', ['#hbar [data-ctx="toggle"]'], 'CTX.open'),
                                 ('«Новый план»', ['#ctx [data-cxnew]'], 'NW.open'),
                                 ('«О программе»', ['#ctxnew [data-nw="cancel"]', '#hbar [data-cfg="toggle"]', '[data-cfgv="about:open"]'],
                                  'ABOUT.open'))):
            for sel in clicks:
                if what == '«О программе»' and sel.startswith('#hbar') and dt.js('CTX.open'):
                    ed.key('Escape')            # список планов под «Новым планом» остался открыт — закрыть
                try:
                    until('кнопка %s' % sel, '!!%s' % Q(sel))
                except LookupError as e:        # Esc под вопросом закрыл и само окно
                    return say(name, False, '%s не открыть: %s' % (what, e))
                ed.click(Q(sel))
                dt.pump(0.4)
            was = dt.js(on)
            ask(num)
            top = dt.js('(() => { const b = %s; if (!b) return "вопроса нет"; const r = b.getBoundingClientRect(); const at = document.elementFromPoint('
                        'r.x + r.width / 2, r.y + r.height / 2); return at === b ? "" : at.id || at.className; })()' % Q('[data-leave="stay"]'))
            ed.key('Escape')
            dt.pump(0.3)
            got.append((what, was, top, boxes(), dt.js(on)))
        ed.key('Escape')                            # «О программе» — закрыть
        dt.pump(0.3)
        ed.click(Q('#hbar a[data-mode]'))
        until('вопрос об уходе в «Игру»', '!!%s' % Q('.leave'))
        own = [boxes(), ask(9), boxes()]            # вопрос на экране — один, о последнем уходе
        ed.key('Escape')
        own += [ask(9), boxes(), dt.js('location.pathname')]
        say(name, all(x[1:] == (True, '', 0, True) for x in got) and own == [1, 'wait', 1, 'stay', 0, '/admin'],
            ' · '.join('%s: %s, после Esc вопросов %s, окно %s' % (w, 'НЕ открыто' if not was else 'сверху вопрос' if not top else 'СВЕРХУ %s' % top,
                                                               n, 'открыто' if on else 'ЗАКРЫТО') for w, was, top, n, on in got) +
            ' · поверх вопроса об «Игре»: %r' % own)

    def undone_skill_case(name):
        """В «Оружии» выбран посох — на «Умениях» умение, которое он даёт; «Отменить правки» — его там снова нет, как на
        странице, открытой заново. Раньше оно оставалось, пока страницу не откроют снова."""
        given = lambda: dt.js('[...document.querySelectorAll("#app .nw-ro[data-sk]")].map(x => x.dataset.sk)')      # noqa: E731

        def come(want):
            """Умения предметов, когда программа ответила о посохе: пока набирали его название, страница спрашивала тоже."""
            for _ in range(80):
                if ('skill-firebolt' in given()) == want:
                    break
                dt.pump(0.25)
            return given()
        ed.open('gems')
        was = given()
        ed.click(Q('[data-tab="items"]'))
        dt.pump(0.4)
        pick = ed.named_item()
        ed.click(P(pick))
        dt.pump(0.2)
        ed.type('Пепельный посох')
        dt.pump(0.4)
        ed.click(ed.row(pick, 0))
        ed.click(Q('[data-tab="gems"]'))
        put = come(True)
        ed.click(Q('#reset'))
        got = come(False)
        dt.pump(1)
        say(name, 'skill-firebolt' in put and 'skill-firebolt' not in was and got == was == given(),
            'умения предметов: были %r, с посохом %r, правки отменены: %r' % (was, put, got))

    def versions(kind):
        """Версии дерева kind в записанном файле: [[узлы по порядку]]."""
        build = json.loads((ed.plan_dir / 'build.json').read_text(encoding='utf-8'))
        return [[n['id'] for n in ph['nodes']] for ph in (build.get(kind) or {}).get('phases') or ()]

    def asc_ids(title):
        """Узлы дерева восхождения title — из данных страницы."""
        geo = json.loads(urllib.request.urlopen(ed.base + '/ascendancy.json', timeout=60).read().decode('utf-8'))
        k = next(i for i, t in enumerate(geo['trees']) if t['name'] == title)
        return {n[0] for n in geo['nodes'] if n[5] == k}

    def todo():
        """Что в карточке версии дерева не так: «узлов …: N»."""
        return dt.js('[...document.querySelectorAll("#app .medit .msum .todo")].map(x => x.textContent)')

    def tree_tab(kind):
        """Перейти на «Дерево», к дереву kind: карта нарисована. Пока приходят данные деревьев, вкладка перерисовывается, и нажатие между
        двумя рисовками пропадает, — поэтому сперва дождаться всех."""
        ed.click(Q('[data-tab="tree"]'))
        until('данные деревьев', '["/tree.json", "/atlas.json", "/ascendancy.json", "/api/view"].every(x => '
              'performance.getEntriesByType("resource").some(e => e.name.includes(x) && e.responseEnd > 0))')
        for _ in range(8):
            dt.pump(0.5)
            if dt.js('%s.classList.contains("on") && !!%s' % (Q('[data-tkind="%s"]' % kind), Q('#app .mn'))):
                return
            ed.click(Q('[data-tkind="%s"]' % kind))
        raise LookupError('не открылось дерево %s' % kind)

    def ascendancy_case(name, do='node'):
        """Восхождение героя сменили, а узлы в версиях отмечены для прежнего. «Проверка билда» говорит о них, «Дерево» открывается, карточка
        версии — сколько таких узлов. do — что дальше: node — узел нового восхождения отмечен на карте и записан вместе с героем,
        прежних в файле нет; copy — «Добавить версию»: в новой их нет, а запись убирает их и из прежней, которой не касались;
        drop — восхождение записали, дерево открыли потом, «убрать» убирает их. Раньше вкладка не открывалась вовсе, а проверка
        молчала."""
        ed.open('build', ready='#app [data-hero="ascendancy"]')
        old = versions('ascendancy')
        to = dt.js('(() => { const s = %s; s.focus(); s.value = [...s.options].map(o => o.value).find(v => v && v !== s.value); '
                   's.dispatchEvent(new Event("change", {bubbles: true})); return s.value; })()' % Q('[data-hero="ascendancy"]'))
        told = until('замечание проверки', '[...document.querySelectorAll("#checkbody .crow")].map(x => x.textContent).find(t => t.includes("узлов другого восхождения"))')
        kept = None
        if do == 'drop':
            kept = isinstance(ed.written(), list) and versions('ascendancy') == old      # герой записан, узлы ещё в плане
            ed.open('tree', ready='#app .mn', restore=False)
        tree_tab('ascendancy')
        was = todo()
        if do != 'node':
            ed.click(Q('#app [data-tact="%s"]' % {'drop': 'own', 'copy': 'vadd'}[do]))
        else:
            # узлы карты, которые видны целиком: первый, что отметится нажатием
            spots = dt.js('(() => { const r = %s.getBoundingClientRect(); return [...document.querySelectorAll("#tmap .mn.rest")].map(x => x.getBoundingClientRect())'
                          '.map(b => [b.left + b.width / 2, b.top + b.height / 2]).filter(p => p[0] > r.left && p[0] < r.right && p[1] > r.top && p[1] < r.bottom - 30); })()'
                          % Q('#tmap .mbox'))
            for x, y in spots:
                ed.click_at(x, y)
                dt.pump(0.2)
                if dt.js('!!%s' % Q('#tmap .mn.ed')):
                    break
        dt.pump(0.3)
        left = todo()
        if do != 'copy':
            goals = ed.written()
        else:                       # курсор — в названии версии, пока план записывают: на странице остаётся её план, и в нём то же, что в файле
            ed.net(hold=True)
            ed.click(Q('#save'))
            answered()
            ed.click(Q('#app [data-tname]'))
            dt.js('window.__net.go()')
            end = ed.said()
            goals = ed.goals() if end and not end[2] else repr(end)
            ed.click(Q('#app [data-tver]'))
            dt.pump(0.3)
            left += todo()
        new, mine = versions('ascendancy'), asc_ids(to)
        ok = {'node': bool(new and new[0]), 'drop': new[:1] == [[]], 'copy': len(new) == len(old) + 1}[do] and all(set(v) <= mine for v in new)
        say(name, old and old[0] and was == ['узлов другого восхождения: %d' % len(old[0])] and told.count('— %d' % len(old[0])) and kept in (None, True)
            and left == [] and isinstance(goals, list) and ok,
            'проверка: %r · карточка: %r, потом %r · в файле было %r, стало %r%s' % (
                told, was, left, [len(v) for v in old], [len(v) for v in new], '' if isinstance(goals, list) else ' · ' + str(goals)))

    def tap_node(file, have, nid):
        """Нажать на узел nid карты — как автор: карту к нему перетащить, приблизить кнопкой «+» (середина карты стоит) и нажать. Где он на
        экране, говорят узлы версии have: их места в дереве (file) известны. Ответ — [строка под курсором о нажатии, сколько узлов карта
        подсветила], какими они были перед нажатием."""
        ed.click(Q('#tmap [data-tmap="fit"]'))      # вся версия: после прошлого нажатия карта стоит крупно
        dt.pump(0.2)
        places = {n[0]: n[1:3] for n in json.loads((HERE / 'static' / file).read_text(encoding='utf-8'))['nodes']}
        middle = '(() => { const m = %s; m.scrollIntoView({block: "center"}); const b = m.getBoundingClientRect(); ' % Q('#tmap .mbox')
        mid, size, dots = dt.js(middle + 'return [[b.left + b.width / 2, b.top + b.height / 2], [b.width, b.height], [...document.querySelectorAll("#tmap .mn.ed")]'
                                '.map(x => x.getBoundingClientRect()).map(c => [c.left + c.width / 2, c.top + c.height / 2])]; })()')
        side = lambda pts, k: (min(p[k] for p in pts), max(p[k] for p in pts))      # noqa: E731
        (x0, x1), (y0, _) = (side([places[x] for x in have], k) for k in (0, 1))
        scale = (side(dots, 0)[1] - side(dots, 0)[0]) / (x1 - x0)
        far = [side(dots, k)[0] + (places[nid][k] - (x0, y0)[k]) * scale - mid[k] for k in (0, 1)]
        while max(map(abs, far)) > 5:               # узел бывает и за краем карты: к нему — не дальше трети карты за раз
            step = [max(-size[k] / 3, min(size[k] / 3, far[k])) for k in (0, 1)]
            ed.drag([mid[k] + step[k] for k in (0, 1)], mid)
            far = [far[k] - step[k] for k in (0, 1)]
        while scale < 0.085:
            ed.click(Q('#tmap [data-tmap="in"]'))
            scale *= 1.35
        said = []
        ed.click_at(*dt.js(middle + 'return [b.left + b.width / 2, b.top + b.height / 2]; })()'), held=lambda: said.append(dt.js(
            '[(document.querySelector("#minfo .mw") || {}).textContent, document.querySelectorAll("#tmap .mn.pre").length]')))
        dt.pump(0.4)
        return said[0]

    def gone_node_case(name):
        """В версии дерева героя — узел, которого в игре больше нет (план прежней версии игры), а за ним ветка: карточка говорит, сколько
        узлов пропало и к скольким нет пути; нажатие на узел в разрыве — и путь снова есть, версия записывается."""
        geo = treeplan.load_geo(HERE / 'static' / 'tree.json')
        order = versions('tree')[0]
        starts = {nid for nid, kind in geo['kind'].items() if kind == treeplan.START}
        near = lambda nid, got: [x for x in order if x not in got and x in geo['near'][nid]]       # noqa: E731

        def cut_off(gap):
            """Сколько узлов версии без узла gap не достать от старта."""
            got, queue = {gap}, list(starts)
            while queue:
                new = near(queue.pop(), got)
                got.update(new)
                queue += new
            return len(order) - len(got)
        # «Характеристика» — не годится: у возвращённой карточка ещё спросит атрибут
        gap, lost = next((x, n) for x, n in ((x, cut_off(x)) for x in order if geo['kind'].get(x) != treeplan.ATTRIBUTE) if 0 < n < 12)
        path = ed.plan_dir / 'build.json'
        build = json.loads(path.read_text(encoding='utf-8'))
        # версия — одна: в плане прежней версии игры порядок узлов других может быть непроходим, а записываются все вместе
        one = build['tree']['phases'][0]
        build['tree']['phases'] = [{k: v for k, v in one.items() if k != 'without'}]
        for st in build.get('stages') or ():
            if st.get('tree'):
                st['tree'] = one['id']
        one['nodes'][order.index(gap)] = {'id': 'NoSuchNode77', 'name': 'Пропавший узел'}
        ed.leave()
        ed.restore()
        path.write_text(json.dumps(build, ensure_ascii=False, indent=2), encoding='utf-8')
        for _ in range(80):             # версии страница берёт из файла, а замечания — о плане, который программа перечитывает в своём цикле
            view = json.loads(urllib.request.urlopen(ed.base + '/api/build?lang=ru', timeout=60).read().decode('utf-8'))
            told = [f['text'] for f in view['findings'] if f['text'].startswith('Дерево «') and 'нет в игре' in f['text']]
            if told:
                break
            time.sleep(0.25)
        ed.open('tree', ready='#app .mn', restore=False)
        was = todo()
        tap_node('tree.json', [x for x in order if x != gap], gap)
        left, goals = todo(), ed.written()
        new = versions('tree')[0]
        say(name, len(told) == 1 and was == ['узлов, которых нет в игре: 1', 'узлов, к которым нет пути: %d' % lost] and left == []
            and isinstance(goals, list) and sorted(new) == sorted(order),
            'проверка: %r · карточка: %r, потом %r · узлов в файле: %d из %d%s' % (
                told, was, left, len(new), len(order), '' if isinstance(goals, list) else ' · ' + str(goals)))

    # --- «Дерево»: план Мастера оружия ---
    def arms(kind, hero=None):
        """Дерево героя (kind tree) или его восхождение (ascendancy) из данных страницы и узел его старта. hero — чьё: Мастера оружия."""
        geo, hero = treeplan.load_geo(HERE / 'static' / (kind + '.json')), hero or ARMS
        if kind == 'tree':
            # узлы с условием (treegeo.needed) для проб не берём: путь карты идёт мимо них, а нажатие на такой берёт и нужные ему
            shut = set(geo['needs'])
            geo.update(hidden=geo['hidden'] | shut, near={x: near - shut for x, near in geo['near'].items()})
            return geo, geo['classes'][hero['class']]['start']
        geo = treeplan.one_tree(geo, hero['ascendancy'])
        return geo, geo['root']

    def way_to(geo, start, goal):
        """Кратчайший путь по дереву от старта: узлы по порядку, последний — goal."""
        back, queue = {start: None}, [start]
        for x in queue:
            new = [y for y in sorted(geo['near'][x]) if y not in back and geo['kind'][y] != treeplan.START]
            back.update(dict.fromkeys(new, x))
            queue += new
        out = [goal]
        while back[out[-1]] != start:
            out.append(back[out[-1]])
        return out[::-1]

    def reach(geo, start):
        """Узлы, до которых от старта есть путь по дереву."""
        seen, queue = {start}, [start]
        for x in queue:
            new = [y for y in geo['near'][x] if y not in seen and geo['kind'][y] != treeplan.START]
            seen.update(new)
            queue += new
        return seen

    def beside(geo, taken, fits):
        """Первый узел рядом с уже взятыми, который подходит."""
        return next(y for x in taken for y in sorted(geo['near'][x]) if y not in taken and geo['kind'][y] != treeplan.START and fits(y))

    probe = itertools.count(1)

    def arms_plan(mark, tab='tree', hands=None, hero=None, seek=None, **versions_):
        """План — Мастеру оружия (или hero): версия дерева (tree) и версия восхождения (ascendancy) у него одна, узлы в ней — по порядку; hands — цели
        оружия и второй руки вместо прежних, seek — «Ищем» мест. Редактор открыт на вкладке tab, когда программа план перечла (первый этап называется mark)."""
        path = ed.plan_dir / 'build.json'
        ed.leave()
        ed.restore()
        build = json.loads(path.read_text(encoding='utf-8'))
        build['hero'] = dict(hero or ARMS)
        for kind in ('tree', 'ascendancy'):
            geo, one = arms(kind, hero)[0], build[kind]['phases'][0]
            nodes = [{'id': x, 'attr': 'str'} if kind == 'tree' and geo['kind'][x] == treeplan.ATTRIBUTE else {'id': x} for x in versions_.get(kind, ())]
            build[kind]['phases'] = [dict({k: v for k, v in one.items() if k != 'without'}, nodes=treeplan.records(nodes, {}, geo))]
            for st in build['stages']:
                if st.get(kind):
                    st[kind] = one['id']
        # у каждой пробы свой номер: по одному названию прошлая проба того же случая сошла бы за эту
        mark = '%s · %d' % (mark, next(probe))
        build['stages'][0].update({'name': mark}, **versions_.get('stage', {}))
        if seek is not None:
            build['seek'] = seek
        if hands is not None:
            build['goals'] = [g for g in build['goals'] if g.get('slot') not in places.HAND] + hands
            build.pop('slots', None)                # места прежнего вида: периоды у них — от автора, а не от целей
        path.write_text(json.dumps(build, ensure_ascii=False, indent=2), encoding='utf-8')
        for _ in range(80):
            view = json.loads(urllib.request.urlopen(ed.base + '/api/build?lang=ru', timeout=60).read().decode('utf-8'))
            if view['stages'][0]['name'] == mark:
                break
            time.sleep(0.25)
        else:                                       # страница взяла бы героя и этапы прежнего плана рядом с узлами нового
            raise RuntimeError('программа не перечла пробный план «%s»' % mark)
        ed.open(tab, ready={'tree': '#app .mn'}.get(tab), restore=False)

    def version_card():
        """Строки карточки версии дерева — счёт её узлов."""
        return dt.js('[...document.querySelectorAll("#app .medit .msum")].map(x => x.textContent)')

    def free_node_case(name):
        """Вариант узла выбора очка не стоит: восемь узлов за очки и вариант — «8 узлов из 8», вариант назван бесплатным, на кнопке версии тоже 8.
        Ещё один узел за очко — «больше, чем очков»."""
        geo, root = arms('ascendancy')
        row = way_to(geo, root, OPTION)
        while len(row) < 10:
            row.append(beside(geo, [root] + row, lambda x: x not in geo.get('free', ())))
        more = row.pop()
        arms_plan('Проба выбора', ascendancy=row)
        tree_tab('ascendancy')
        was, button = version_card(), dt.js('%s.textContent' % Q('#app [data-tver]'))
        tap_node('ascendancy.json', row, more)
        now = version_card()
        say(name, was[0].startswith('8 узлов из 8') and TOO_MANY not in was[0] and ' '.join(was).count('бесплатно') == 1 and button.endswith('· 8')
            and now[0].startswith('9 узлов из 8') and TOO_MANY in now[0], 'кнопка версии: %r · карточка: %r · ещё узел: %r' % (button, was, now[:1]))

    def loose_nodes_case(name, by='keystone'):
        """Узлы, которые игра даёт взять без пути (by — чем, LOOSE_BY): вокруг ключевого узла — самоцвет «Из ничего (From Nothing)», в кольце вокруг
        своего гнезда — «Управляемый метаморфоз (Controlled Metamorphosis)», вокруг взятого ключевого — узел Оракула «Переплетённые реальности (Entwined
        Realities)». Ещё один такой узел нажатие берёт один, без пути, и подсказка говорит, чем; у Оракула он первый: его узел отмечен в плане.
        Карточка говорит то же, правка версии таких узлов не роняет, план записывается. По-немецки кавычки другие, а фраза с названием внутри —
        целая."""
        hero = ORACLE if by == 'taken' else ARMS
        geo, start = arms('tree', hero)
        here = {kind: [x for x, k in geo['kind'].items() if k == kind and x not in geo['hidden']] for kind in (0, treeplan.KEYSTONE, treeplan.SOCKET)}
        off = lambda x, y: math.dist(geo['at'][x], geo['at'][y])                                          # noqa: E731
        goal, open_ = treeplan.KEYSTONE if by == 'taken' else treeplan.SOCKET, reach(geo, start)
        order = min((way_to(geo, start, x) for x in here[goal] if x in open_), key=len)                    # ближний ключевой узел или гнездо самоцвета
        free = [x for x in here[0] if x not in order and not geo['near'][x] & {start, *order}]
        if by == 'keystone':
            far = max(here[treeplan.KEYSTONE], key=lambda x: min(off(x, y) for y in order))
            area = sorted(free, key=lambda y: off(far, y))[:9]                                              # узлы вокруг дальнего ключевого
            loose = area[:2]
        elif by == 'socket':
            area = [x for x in free if RING_R[1] < off(order[-1], x) <= RING_R[2]]                                 # наибольшее кольцо, и только оно
            loose = max(([x, y] for x in area for y in area), key=lambda p: off(*p))                        # один круг таких двух не накроет
        else:
            area, loose = [x for x in free if KEY_R < off(order[-1], x) <= TAKEN_R], []                         # первый возьмёт нажатие: узел Оракула отмечен
        more = beside(geo, order, lambda x: geo['kind'][x] == 0 and x not in geo['hidden'] and x not in area)
        one, two = [x for x in area if x not in loose and not geo['near'][x] & {more, *loose}][:2]           # ещё два таких же: нажатием
        root = arms('ascendancy', hero) if by == 'taken' else None
        arms_plan('Проба узлов без пути', hero=hero, tree=order + loose,
                  ascendancy=way_to(*root, next(x for x, en in root[0]['en'].items() if en == LOOSE_BY[by][2])) if root else ())
        tree_tab('tree')                                        # узел Оракула — из данных восхождения: ждать и их
        bad = todo()
        hint = tap_node('tree.json', order + loose, one)
        tap_node('tree.json', order + loose + [one], more)
        was = version_card()
        goals, new = ed.written(), versions('tree')[0]
        with ed.early(DE_PAGE):
            ed.open('tree', ready='#app .mn', restore=False)
            tree_tab('tree')
            said = version_card()
            hint_de = tap_node('tree.json', order + loose + [one, more], two)
            ed.leave()
        de = json.loads((HERE / 'lang/de.json').read_text(encoding='utf-8'))['texts']
        what, ru_name, en_name, using = LOOSE_BY[by]
        foreign = '[^(„“А-яЁё]+'

        def put(words, key, *xs):
            """Фраза страницы — образцом для сверки: words — слова её языка, xs — что стоит на местах."""
            return re.sub(r'\\\{(\d)\\\}', lambda m: xs[int(m.group(1))], re.escape(words.get(key, key)))

        def card(words, title, ring):
            """Строка карточки целиком: words — фразы языка страницы, title и ring — название источника и строка кольца."""
            return put(words, LOOSE, str(len(loose) + 1), put(words, what, title + r' \(%s\)' % en_name) + (r' \(%s\)' % ring if by == 'socket' else ''))

        def alone(words, title, seen):
            """Подсказка перед нажатием: узел берут один и сказано чем, подсвечен он один."""
            return seen[1] == 1 and bool(re.fullmatch(put(words, ALONE, put(words, using, title + r' \(%s\)' % en_name)), seen[0] or ''))
        ok = [any(re.fullmatch(card(*x), line) for line in lines) for x, lines in (
            (({}, ru_name, 'Влияет только на пассивные умения внутри [^/]+ кольца'), was),
            ((de, foreign, 'Beeinflusst nur Passive in [^/]+ Ring'), said))]
        ok += [alone({}, ru_name, hint), alone(de, foreign, hint_de)]
        say(name, bad == [] and all(ok) and isinstance(goals, list) and new == order + loose + [one, more],
            'карточка: %r%s · нажатие: %r · по-немецки: %r, %r · в файле узлов %d из %d%s' % (
                was, ' · не так: %r' % bad if bad else '', hint, said, hint_de, len(new), len(order + loose) + 2, '' if isinstance(goals, list) else ' · ' + str(goals)))

    def path_case(name, joined=False):
        """Нажатие берёт путь. Самоцвета в плане нет — весь путь к узлу у дальнего ключевого, хотя гнездо взято: что самоцвет будет, план не
        говорит. joined — путь приходит к соседу узла, который стоит без пути: теперь он соединён со стартом и в записи встаёт за соседом,
        иначе программа версию не примет («узел … стоит раньше своих соседей»)."""
        geo, start = arms('tree')
        off = lambda x, y: math.dist(geo['at'][x], geo['at'][y])                                          # noqa: E731
        plain = lambda x: geo['kind'][x] == 0 and x not in geo['hidden']                                  # noqa: E731
        order = min((way_to(geo, start, x) for x, k in geo['kind'].items() if k == treeplan.SOCKET and x in reach(geo, start)), key=len)
        keys = [x for x, k in geo['kind'].items() if k == treeplan.KEYSTONE]
        far = max((x for x in keys if x not in geo['hidden']), key=lambda x: min(off(x, y) for y in order))
        # край круга и его сосед снаружи: вне кругов всех ключевых, иначе и сосед берётся без пути
        edge, goal = max(((x, y) for x in geo['near'] if plain(x) and off(far, x) <= KEY_R
                          for y in geo['near'][x] if plain(y) and min(off(k, y) for k in keys) > KEY_R), key=lambda p: (off(far, p[0]), p))
        if not joined:
            goal = edge
        arms_plan('Проба пути', tree=order + [edge] * joined)
        tree_tab('tree')
        hint = tap_node('tree.json', order + [edge] * joined, goal)
        goals, new = ed.written(), versions('tree')[0]
        way = [x for x in new if x not in order and x != edge or x == goal]
        say(name, isinstance(goals, list) and len(way) > 1 and (hint[0] or '').startswith('нажать — взять %d ' % len(way)) and new[:len(order)] == order
            and way[-1] == goal and new[len(order):] == way + [edge] * joined,
            'нажатие: %r · в файле узлов %d, из них пути %d%s' % (hint, len(new), len(way), '' if isinstance(goals, list) else ' · ' + str(goals)))

    def first_node_case(name):
        """Первый узел с самоцветом «Из ничего (From Nothing)»: что самоцвет будет, план не говорит, и нажатие берёт путь, а рядом со счётом встаёт
        «взять без пути: 1 узел». Узел — «Характеристика»: её меню открылось само, атрибут выбран — кнопка на месте. Нажали её — от пути остался один
        этот узел с атрибутом, и карточка говорит, с чем его берут; следующий узел того же круга — в одно нажатие, без кнопки. План записывается."""
        geo, start = arms('tree')
        off, open_ = (lambda x, y: math.dist(geo['at'][x], geo['at'][y])), reach(geo, start)
        order = min((way_to(geo, start, x) for x, k in geo['kind'].items() if k == treeplan.SOCKET and x in open_), key=len)
        lone = lambda kind, c: [x for x in sorted(open_) if geo['kind'][x] == kind and x not in geo['hidden'] and x not in order                    # noqa: E731
                                and not geo['near'][x] & {start, *order} and off(c, x) <= KEY_R]
        keys = sorted((x for x, k in geo['kind'].items() if k == treeplan.KEYSTONE and x not in geo['hidden']), key=lambda x: -min(off(x, y) for y in order))
        one, two = next((a, b) for c in keys for a in lone(treeplan.ATTRIBUTE, c) for b in lone(0, c) if b not in geo['near'][a])
        button = Q('#app [data-tact="bare"]')
        arms_plan('Проба первого узла', tree=order)
        tree_tab('tree')
        hint = tap_node('tree.json', order, one)
        asked = dt.js('(b => b && [b.textContent, b.title])(%s)' % button)
        ed.click(Q('#tmap [data-tattr="dex"]'))
        dt.pump(0.4)
        count = lambda: int(version_card()[0].split()[0])                                                # noqa: E731
        kept, path = bool(dt.js('!!' + button)), count()
        if kept:
            ed.click(button)
            dt.pump(0.4)
        card, left = version_card(), [count(), bool(dt.js('!!' + button))]
        next_ = tap_node('tree.json', order + [one], two)
        again = bool(dt.js('!!' + button))
        goals, new = ed.written(), versions('tree')[0]
        attrs = [n.get('attr') for n in json.loads((ed.plan_dir / 'build.json').read_text(encoding='utf-8'))['tree']['phases'][0]['nodes'] if n['id'] == one]
        gem = LOOSE_BY['keystone'][0].format('Из ничего (From Nothing)')
        say(name, asked == ['взять без пути: 1 узел', BARE.format('Характеристика', gem)] and kept and path > len(order) + 1 and left == [len(order) + 1, False]
            and LOOSE.format(1, gem) in card and next_[1] == 1 and next_[0].startswith('нажать — взять без пути') and not again
            and isinstance(goals, list) and new == order + [one, two] and attrs == ['dex'],
            'нажатие: %r · кнопка: %r, после атрибута %s · узлов в версии %d, потом %r · карточка: %r · следующий: %r%s · в файле %d из %d, атрибут %r%s' % (
                hint, asked, 'на месте' if kept else 'ПРОПАЛА', path, left, card, next_, ' · КНОПКА СНОВА' if again else '', len(new), len(order) + 2, attrs,
                '' if isinstance(goals, list) else ' · ' + str(goals)))

    def other_gem_case(name):
        """У Оракула с узлом «Переплетённые реальности (Entwined Realities)» один узел взят с «Управляемым метаморфозом (Controlled
        Metamorphosis)», а жмут на ключевой, до которого достаёт только «Из ничего (From Nothing)». Возьми он один, самоцвет остался бы один:
        прежний узел открыл бы сам ключевой. Но это другой самоцвет, план о нём не говорит — нажатие берёт путь, а рядом кнопка."""
        geo, start = arms('tree', ORACLE)
        off, open_ = (lambda x, y: math.dist(geo['at'][x], geo['at'][y])), reach(geo, start)
        seats, keys = ([x for x, k in geo['kind'].items() if k == kind and x not in geo['hidden'] and x in open_] for kind in (treeplan.SOCKET, treeplan.KEYSTONE))
        roads = sorted((way_to(geo, start, x) for x in seats), key=len)
        order, lone, goal = next((road, x, k) for road in roads if not {*road} & {*keys} for x in sorted(open_)
                                 if geo['kind'][x] == 0 and x not in geo['hidden'] and x not in road and not geo['near'][x] & {start, *road}
                                 and RING_R[1] < off(road[-1], x) <= RING_R[2] and min(off(k, x) for k in keys) > KEY_R
                                 for k in keys if off(k, x) <= TAKEN_R and off(road[-1], k) > RING_R[2])
        root = arms('ascendancy', ORACLE)
        arms_plan('Проба другого самоцвета', hero=ORACLE, tree=order + [lone],
                  ascendancy=way_to(*root, next(x for x, en in root[0]['en'].items() if en == LOOSE_BY['taken'][2])))
        tree_tab('tree')
        was = version_card()
        hint = tap_node('tree.json', order + [lone], goal)
        asked = dt.js('(b => b && b.title)(%s)' % Q('#app [data-tact="bare"]'))
        goals, new = ed.written(), versions('tree')[0]
        way = [x for x in new if x not in order and x != lone]
        say(name, any('Controlled Metamorphosis' in x for x in was) and len(way) > 1 and way[-1] == goal and (hint[0] or '').startswith('нажать — взять %d ' % len(way))
            and 'From Nothing' in (asked or '') and isinstance(goals, list) and lone in new,
            'карточка: %r · нажатие: %r · кнопка: %r · в файле узлов %d, из них пути %d%s' % (
                was, hint, asked, len(new), len(way), '' if isinstance(goals, list) else ' · ' + str(goals)))

    def seat_case(name):
        """Самоцветов два, у каждого своё гнездо: узел в кольце вокруг первого — «Управляемый метаморфоз», узел у ключевого — «Из ничего». Второе
        гнездо снято нажатием: оба в одно не встанут, и узел «Из ничего» уходит вместе с гнездом. Останься он — программа версию не примет."""
        geo, start = arms('tree')
        off = lambda x, y: math.dist(geo['at'][x], geo['at'][y])                                          # noqa: E731
        open_, keys = reach(geo, start), [x for x, k in geo['kind'].items() if k == treeplan.KEYSTONE]
        roads = sorted((way_to(geo, start, x) for x, k in geo['kind'].items() if k == treeplan.SOCKET and x in open_), key=len)
        two = next(r for r in roads[1:] if roads[0][-1] not in r and r[-1] not in roads[0])
        order, (first, second) = roads[0] + [x for x in two if x not in roads[0]], (roads[0][-1], two[-1])
        free = [x for x in sorted(open_) if geo['kind'][x] == 0 and x not in order and not geo['near'][x] & {start, *order}]
        ring = next(x for x in free if RING_R[0] <= off(first, x) <= RING_R[2] < off(second, x) and min(off(k, x) for k in keys) > KEY_R)
        lone = next(x for x in free if min(off(first, x), off(second, x)) > RING_R[2] and min(off(k, x) for k in keys) <= KEY_R)
        arms_plan('Проба двух гнёзд', tree=order + [ring, lone])
        tree_tab('tree')
        was = version_card()
        tap_node('tree.json', order + [ring, lone], second)
        goals, new = ed.written(), versions('tree')[0]
        say(name, isinstance(goals, list) and new == [x for x in order if x != second] + [ring],
            'карточка: %r · в файле узлов %d из %d%s' % (was, len(new), len(order), '' if isinstance(goals, list) else ' · ' + str(goals)))

    def twig_case(name):
        """План из файла: у Оракула рядом с ключевым взят узел без пути, а за ним — его сосед уже за кругом. Путь от узла без пути в игре не растёт:
        карточка говорит о разрыве; сосед снят нажатием — версия цела и записывается."""
        geo, start = arms('tree', ORACLE)
        off = lambda x, y: math.dist(geo['at'][x], geo['at'][y])                                          # noqa: E731
        open_ = reach(geo, start)
        order = min((way_to(geo, start, x) for x, k in geo['kind'].items() if k == treeplan.KEYSTONE and x in open_), key=len)
        plain = lambda x: geo['kind'][x] == 0 and x in open_ and x not in order and not geo['near'][x] & {start, *order}     # noqa: E731
        edge, twig = next((x, y) for x in sorted(open_) if plain(x) and off(order[-1], x) <= TAKEN_R
                          for y in sorted(geo['near'][x]) if plain(y) and off(order[-1], y) > TAKEN_R)
        root = arms('ascendancy', ORACLE)
        arms_plan('Проба ветки', hero=ORACLE, tree=order + [edge, twig],
                  ascendancy=way_to(*root, next(x for x, en in root[0]['en'].items() if en == LOOSE_BY['taken'][2])))
        tree_tab('tree')
        was = version_card()
        tap_node('tree.json', order + [edge, twig], twig)
        goals, new = ed.written(), versions('tree')[0]
        say(name, 'узлов, к которым нет пути: 1' in was and isinstance(goals, list) and new == order + [edge],
            'карточка: %r · в файле узлов %d из %d%s' % (was, len(new), len(order) + 1, '' if isinstance(goals, list) else ' · ' + str(goals)))

    def hand_node_case(name, node="Giant's Blood", word='Двуручные мечи', one=('Двуручные мечи (Two Hand Sword)',)):
        """Узел, который меняет правило рук (node), взят на карте — и на «Предметах» во вторую руку предлагают то, что он пускает (word —
        что набирают, one — строки списка: «Кровь гиганта» — двуручные мечи, «Колдовская стрельба» — жезлы), ещё до записи плана; снят —
        не предлагают. Правила рук и названия говорит программа, и ответ её приходит, когда уже печатают: в списке — то, что набрано."""
        geo, start = arms('tree')
        order = way_to(geo, start, next(x for x, title in geo['en'].items() if title == node))
        arms_plan('Проба второй руки', tree=order[:-1])
        tree_tab('tree')
        one = list(one)

        def shown():
            """Что в списке под полем предмета, пока в поле — набранное."""
            text = dt.js('%s.value' % P(pick))
            return ed.rows(pick) if text == word else 'в поле %r' % text

        def typed(want):
            """Набрать word в предмете второй руки: что в списке, когда программа ответила (ждать — want)."""
            if not dt.js('!!' + P(pick)):
                ed.click(Q('[data-smore="offhand"]'))
                dt.pump(0.3)
            ed.click(P(pick))
            dt.pump(0.3)
            ed.type(word)
            for _ in range(40):
                dt.pump(0.25)
                if shown() == want:
                    break
            return shown()

        def turn(have):
            """Название — какое было; нажать узел на карте: взять его или снять (have — узлы на карте сейчас) — и снова на «Предметы»."""
            ed.key('Escape')
            ed.click(Q('[data-tab="tree"]'))
            until('карта дерева', '!!' + Q('#app .mn.ed'))
            ed.click(Q('#tmap [data-tmap="fit"]'))              # узлы версии — на экране: по ним находят место узла
            dt.pump(0.5)
            tap_node('tree.json', have, order[-1])
            ed.click(Q('[data-tab="items"]'))
            dt.pump(0.4)

        ed.click(Q('[data-tab="items"]'))
        dt.pump(0.6)
        pick = new_item('offhand')
        ed.net()
        got = [typed([])]
        asked = dt.js('window.__net.mute = true, window.__net.asked')
        turn(order[:-1])
        for _ in range(40):                                     # правила рук программа назвала до набора, о названиях ответит — после
            if dt.js('window.__net.asked') > asked:
                break
            dt.pump(0.25)
        got.append(typed(one))
        dt.js('window.__net.go()')
        heard(0.6)
        got.append(shown())
        title, kept = None, False
        if got[-1] == one:                                      # не предложили — дальше и смотреть нечего
            ed.click(ed.row(pick, 0))
            dt.pump(0.5)
            pick = next(p for p, v in ed.names('nb') if v == one[0])            # предмет назван — и поле его зовётся по названию
            title = title_of(ed.written(), pick)
            kept = versions('tree')[0] == order
            for have, want in ((order, []), (None, []), (order[:-1], one)):     # набирают сразу: и о правилах рук ответят, когда уже печатают
                if have is None:                                # правки отменили и узел сняли снова — раньше, чем проверка ответила
                    ed.key('Escape')
                    dt.js('window.__net.deaf = true')
                    ed.click(Q('#reset'))
                    dt.pump(0.3)
                turn(have or order)
                dt.js('window.__net.deaf = false')
                got.append(typed(want))
        ed.key('Escape')                                        # набранное в поле не остаётся: следующий случай отменяет правки, не отпуская поля
        when = ('без узла', 'узел взят', 'ответ о названиях пришёл', 'узел снят', 'правки отменили, снят снова', 'взят снова')
        say(name, got == [[], one, one, [], [], one] and title == one[0] and kept,
            '%s · записано %r' % (' · '.join('%s: %s' % (w, x[:3]) for w, x in zip(when, got)), title))

    def stat_name_case(name):
        """Плашки «Ищем» не рвутся по буквам и не вылезают из карточки, как бы тесно им ни было: не влезли в строку — встают ниже."""
        arms_plan('Проба плашек', tab='items', seek=[{'slot': 'body', 'stats': ['life', 'armour', 'evasion', 'es', 'res_fire', 'res_cold', 'res_lightning']}])
        ed.click(Q('[data-smore="body"]'))
        dt.pump(0.3)
        torn, n = {}, 0
        for width in (1000, 700):
            dt.call('Emulation.setDeviceMetricsOverride', width=width, height=1300, deviceScaleFactor=1, mobile=False)
            dt.pump(0.4)
            torn[width], n = dt.js(TORN)
        dt.call('Emulation.setDeviceMetricsOverride', width=1000, height=1300, deviceScaleFactor=1, mobile=False)
        say(name, n == 7 and not any(torn.values()), 'плашек %d · разорвано: %r' % (n, torn))

    def hand_item_case(name, word='Двуручные мечи', one='Двуручные мечи (Two Hand Sword)'):
        """Перчатки названы «Древохваты (Treefingers)», узла в версии нет: их «Кровь гиганта» пускает двуручное во вторую руку, и его
        предлагают ещё до записи плана; назвали перчатки иначе — не предлагают."""
        arms_plan('Проба предмета с правилом рук', tab='items', hands=[])

        def field(slot, pick):
            """Щёлкнуть поле предмета pick: карточка его места открыта."""
            if not dt.js('!!' + P(pick)):
                ed.click(Q('[data-smore=%s]' % J(slot)))
                dt.pump(0.3)
            ed.click(P(pick))
            dt.pump(0.3)

        def offered(want):
            field('offhand', off)
            ed.type(word)
            for _ in range(40):
                dt.pump(0.25)
                if ed.rows(off) == want:
                    break
            got = ed.rows(off)
            ed.key('Escape')
            return got

        def gloves(pick, query, title):
            """Назвать перчатки строкой выдачи title: поле после выбора (его номер сменился вместе с названием)."""
            field('gloves', pick)
            ed.type(query)
            for _ in range(40):
                dt.pump(0.25)
                if title in ed.rows(pick):
                    break
            ed.click(ed.row(pick, ed.rows(pick).index(title)))
            dt.pump(0.5)
            return next(p for p, v in ed.names('nb') if v == title)

        off = new_item('offhand')
        got = [offered([])]
        pair = gloves(new_item('gloves'), 'Древохв', 'Древохваты (Treefingers)')
        got.append(offered([one]))
        gloves(pair, 'Клёпаные рук', 'Клёпаные рукавицы (Riveted Mitts)')
        got.append(offered([]))
        say(name, got == [[], [one], []], 'без предмета: %r · «Древохваты»: %r · другие перчатки: %r' % tuple(x[:3] for x in got))

    def silent_hand_case(name):
        """Посох с первого шага, а о второй руке план молчит: проверка билда о руках молчит, карточка второй руки говорит, почему она
        свободна, а с предметом в ней этих слов нет. Раньше — «Оружие [Посохи] и Вторая рука [двенадцать классов] вместе не надеть»."""
        arms_plan('Проба свободной руки', tab='items', hands=[{'id': 'w-probe', 'slot': 'weapon', 'title': 'Посохи (Staff)'}])
        notes = lambda: dt.js('[...document.querySelectorAll("#app .per .wnote")].map(x => x.textContent)')        # noqa: E731
        view = json.loads(urllib.request.urlopen(ed.base + '/api/build?lang=ru', timeout=60).read().decode('utf-8'))
        told = [f['text'] for f in view['findings'] if 'вместе не надеть' in f['text']]
        ed.click(Q('[data-smore="offhand"]'))
        dt.pump(0.3)
        was = notes()
        ed.click(Q('[data-add^="base:offhand"]'))
        dt.pump(0.4)
        now = notes()
        # посох, с шага a — жезл, с шага b — снова посох: рука свободна дважды, и карточка называет оба промежутка
        a, b = view['steps'][4], view['steps'][9]
        arms_plan('Проба свободной руки дважды', tab='items', hands=[
            dict({'id': 'w-probe%d' % n, 'slot': 'weapon', 'title': title}, **({'use': st['id'], 'need': st['id']} if st else {}))
            for n, (title, st) in enumerate((('Посохи (Staff)', None), ('Жезлы (Wand)', a), ('Посохи (Staff)', b)))])
        ed.click(Q('[data-smore="offhand"]'))
        dt.pump(0.3)
        twice, want = notes()[:2], ['до «%s» свободна: оружие двуручное' % a['name'], 'дальше свободна: оружие двуручное']
        say(name, told == [] and was == ['свободна: оружие двуручное'] and len(now) == 1 and 'в счёт идёт всё' in now[0] and twice == want,
            'проверка: %r · вторая рука: %r · с новым предметом: %r · посох, жезл, посох: %r' % (told, was, now, twice))

    def typed_while_granted_case(name):
        """На «Предметах» взяли посох, а ответ проверки — у плана новое умение предмета — пришёл, когда на «Умениях» уже печатают: в поле
        набранное, под ним список по нему, Esc возвращает прежнее название, и только тогда на вкладке встаёт умение предмета."""
        given = lambda: dt.js('[...document.querySelectorAll("#app .nw-ro[data-sk]")].map(x => x.dataset.sk)')      # noqa: E731
        ed.open('items')
        pick = ed.named_item()
        ed.net(late=True)
        ed.click(P(pick))
        dt.pump(0.2)
        ed.type('Пепельный посох')
        dt.pump(0.4)
        ed.click(ed.row(pick, 0))
        ed.click(Q('[data-tab="gems"]'))
        dt.pump(0.4)
        gem = skill()
        title = dt.js('%s.value' % P(gem))
        ed.click(P(gem))
        dt.pump(0.2)
        ed.type('Огнен')
        for _ in range(3):                                      # страница спрашивает, когда набор стих, — и до того могла спросить о посохе
            dt.pump(0.6)
            until('ответ проверки', 'window.__net.sent === window.__net.checks')
        want = ed.rows(gem)
        dt.js('window.__net.go()')
        dt.pump(0.8)
        seen, early = [dt.js('%s.value' % P(gem)), ed.rows(gem)], given()
        ed.key('Escape')
        back = dt.js('%s.value' % P(gem))
        for _ in range(40):
            if 'skill-firebolt' in given():
                break
            dt.pump(0.25)
        late = given()
        say(name, seen == ['Огнен', want] and want and back == title and 'skill-firebolt' not in early and 'skill-firebolt' in late,
            'набрано «Огнен», ответ пришёл: в поле %r, строк в списке %d из %d · Esc: %r (было %r) · умения предметов: %r, потом %r'
            % (seen[0], len(seen[1]), len(want), back, title, early, late))

    def late_program_case(name):
        """Программа не ответила, пока редактор открывался (занята, перезапускается): страница говорит об этом и открывает план сама, как только
        та ответит, — и карту дерева тоже. Раньше слова «Нет связи с программой» стояли, пока страницу не обновят."""
        with ed.early(LATE):
            try:
                ed.open('tree', ready='#app .mn')
            except RuntimeError as e:
                return say(name, False, str(e))
        seen, nodes = dt.js('window.__late'), dt.js('document.querySelectorAll("#app .mn.ed").length')
        say(name, seen == ['', 'Нет связи с программой', 'Нет связи с программой'] and nodes, 'план спрошен %d раза, на странице стояло %r · узлов версии на карте %d' % (
            len(seen), seen, nodes))

    def slow_switch_case(name):
        """Правок нет, в шапке выбран другой план, а программа меняет его не вмиг: правок страница в это время не берёт — вместе с ней они
        и пропали бы. Другой план открывается без вопроса браузера, прежний — каким был."""
        other, = copies_of_plan('Другой план')
        try:
            ed.open('gems')
            pick = support()
            was, field = title_of(ed.goals(), pick), dt.js('%s.value' % P(pick))
            dt.js(SLOW_SWITCH)
            asked = ask_switch(other)
            until('запрос о смене плана', '!!window.__go')
            rename(pick, 'мой камень')
            got = [asked, dt.js('%s.value' % P(pick)) == field, dt.js('%s.disabled' % Q('#save'))]
            seen = len(dt.events)
            dt.js('window.__go(), 1')
            now = until('другой план', 'document.querySelector("#app section") && CTX.edit !== %s ? CTX.edit : null' % J(ed.plan_dir.name))
            twice = any(ev['method'] == 'Page.javascriptDialogOpening' for ev in dt.events[seen:])
            rename(support(), 'мой камень')             # новая страница правки берёт
            then = dt.js('%s.disabled' % Q('#save'))
            say(name, got == [False, True, True] and now == other and not twice and not then and title_of(ed.goals(), pick) == was,
                'вопрос редактора, поле прежнее, «Сохранить» погашена: %r · открыт план %r%s · правка в нём %s' % (
                    got, now, ', браузер СПРОСИЛ' if twice else '', 'НЕ принята' if then else 'принята'))
        finally:
            drop_plans(other)

    def french_quotes_case(name):
        """По-французски внутри кавычек «» стоит неразрывный пробел — и там, где страница собрала строку из частей («Niveau de « Peau »»)."""
        glued, fine, langs = [], 0, set()
        with ed.early(FR_PAGE + hp.WATCH):
            for tab in ('build', 'tree', 'route', 'stages', 'items', 'gems', 'other'):
                ed.open(tab, ready='#app .mn' if tab == 'tree' else '#app section')
                drawn(tab, 'admin')
                n, bad = dt.js(QUOTES)
                fine, glued = fine + n, glued + ['%s: %s' % (tab, x) for x in bad]
                langs.add(dt.js('document.documentElement.lang'))
            ed.leave()
            dt.call('Page.navigate', url=ed.base + '/')
            drawn('«Игра»', 'play')
            n, bad = dt.js(QUOTES)
            fine, glued = fine + n, glued + ['«Игра»: %s' % x for x in bad]
        say(name, langs == {'fr'} and fine > 20 and not glued, 'язык страницы %s · с пробелом %d, слитных %d%s' % (
            '/'.join(sorted(langs)), fine, len(glued), ': %r' % glued[:4] if glued else ''))

    def tree_cases():
        ascendancy_case('сменили восхождение и сразу «Дерево»: узел нового')
        ascendancy_case('сменили восхождение, дерево потом: «убрать»', do='drop')
        ascendancy_case('сменили восхождение, «Добавить версию»: запись', do='copy')
        gone_node_case('узла больше нет в игре, за ним ветка: один щелчок')
        free_node_case('вариант узла выбора очка не стоит')
        loose_nodes_case('узлы самоцвета без пути: запись')
        path_case('гнездо взято, самоцвета в плане нет: нажатие берёт путь')
        path_case('путь пришёл к узлу без пути: запись', joined=True)
        first_node_case('первый узел с самоцветом: «взять без пути»')
        other_gem_case('в плане другой самоцвет: нажатие берёт путь')
        seat_case('самоцветов два, гнездо снято: запись')
        hand_node_case('«Кровь гиганта» на карте: двуручное во вторую руку')
        stat_name_case('плашки «Ищем» не рвутся по буквам')

    def guest_cases():
        silent_hand_case('посох с первого шага: вторая рука свободна')
        typed_while_granted_case('«Умения»: набранное и ответ проверки')
        hand_node_case('«Колдовская стрельба» на карте: жезл во вторую руку', 'Arcane Archery', 'Жезлы', ('Жезлы (Wand)',))
        hand_item_case('«Древохваты» в перчатках: двуручное во вторую руку')
        loose_nodes_case('узлы без пути в кольце вокруг гнезда самоцвета', 'socket')
        loose_nodes_case('узлы без пути вокруг взятого ключевого — у Оракула', 'taken')
        twig_case('ветка от узла без пути — разрыв')

    def saving_cases():
        cut_read_case('план записан, чтение срывается: «Сохранить» погасла')
        lost_answer_case('ответ на запись потерян: повтор, файл записан раз')
        while_saving_case('правки, пока идёт запись, остаются')
        cursor_while_saving_case('курсор в поле, пока идёт запись')
        cursor_while_saving_case('то же в названии версии: точка погасла', version=True)
        period_while_saving_case('период, заведённый во время записи, остаётся')
        known_after_saving_case('курсор в поле: другие вкладки знают записанное')
        leave_while_saving_case('«Сохранить», ещё правка и «Игра»')
        leave_while_saving_case('«Игра», а запись кончилась до ответа', late=True)
        back_while_saving_case('правку вернули, пока шла запись, и «Игра»')
        stay_while_saving_case('«Игра», «Сохранить» и Esc: остаёмся', esc=True)
        stay_while_saving_case('«Игра», «Сохранить», а план правят: остаёмся', esc=False)
        refused_case('план сменить не вышло: правки под защитой')
        refused_case('новый план не создан: правки под защитой', new=True)
        switched_case('другой план, «Отменить правки»: один вопрос')
        switched_case('новый план, «Отменить правки»: один вопрос', new=True)
        stopped_case('уход остановили: правки снова под защитой')
        window_case('закрывают окно программы: решает страница')
        update_case('обновление закроет программу: сперва «Игра»')
        misread_case('время шага не время: уход спрашивает')
        over_case('вопрос о правках — над любым окном страницы')
        undone_skill_case('«Отменить правки»: умения отменённого предмета нет')
        late_program_case('программа ответила не сразу: план открылся сам')
        slow_switch_case('план меняется не вмиг: правок страница не берёт')

    def under(entries, group, kind):
        """Записи вида kind под заголовком group (до следующего заголовка)."""
        out, inside = [], False
        for x in entries:
            if x[0] == 'group':
                inside = x[1] == group
            elif inside and x[0] == kind:
                out.append(x)
        return out

    def seek_field(slot, start=''):
        """Поле «Ищем» места slot в периоде с шага start; карточка места раскрыта."""
        pick = 'seek:%s|%s' % (slot, start)
        if not dt.js('!!' + P(pick)):
            ed.click(Q('[data-smore=%s]' % J(slot)))
            dt.pump(0.4)
        return pick

    def chips(slot, start=''):
        """Что на месте ищут — слова плашек, без крестика."""
        return dt.js('[...document.querySelectorAll("#app [data-seekx]")].filter(b => b.dataset.seekx.startsWith(%s)).map(b => b.textContent.replace(/ ✕$/, ""))'
                     % J('%s|%s|' % (slot, start))) or []

    def how_of(slot):
        """Свёрнутая строка места — слова у его названия."""
        return dt.js('%s.closest(".grow").querySelector(".how").textContent' % Q('[data-smore=%s]' % J(slot)))

    def seek_plan(rows, defs=(), tab='items'):
        """Копия плана с «Ищем» rows (и своими статами defs сверх прежних); страница открыта заново, когда программа его перечла."""
        text, bom = buildplan.read_text(ed.orig / 'build.json')
        raw = json.loads(text)
        ids = {d['id'] for d in defs}
        sections = {'seek': rows, 'statDefs': [d for d in raw.get('statDefs') or [] if d.get('id') not in ids] + list(defs)}
        made = buildplan.render_sections(text, sections)
        ed.leave()
        (ed.plan_dir / 'build.json').write_bytes(('\ufeff' if bom else '').encode('utf-8') + made.encode('utf-8'))
        for _ in range(80):
            v = view_now()
            have = {d.get('id'): d.get('lines') for d in v.get('statDefs') or []}
            if (v.get('seek') or []) == rows and all(have.get(d['id']) == d['lines'] or len(d['lines']) == 1 for d in defs):
                break
            time.sleep(0.25)
        else:
            raise RuntimeError('программа не перечла план с «Ищем»')
        ed.open(tab, ready={'build': '#app [data-pick^="new:"]', 'route': '#app [data-rmore]'}.get(tab), restore=False)

    def view_now():
        return json.loads(urllib.request.urlopen(ed.base + '/api/build?lang=ru', timeout=120).read().decode('utf-8'))

    def seek_now(slot, start=None):
        """Записанное «Ищем» места в период с шага start: id свойств; записи нет — None."""
        rows = [r for r in file_now().get('seek') or [] if r['slot'] == slot and r.get('from') == start]
        return rows[0]['stats'] if len(rows) == 1 else rows or None

    def seek_case(name, slot, query, want, how, kind=None, sought=(), marks=(), free=(), bare=()):
        """Поле «Ищем» места предлагает всё, что на нём бывает, и ничего больше. По фокусу выдача целиком: статы, ниже группа свойств
        игры без обрезки («и ещё N» нет), у самоцветов в строках — вид словом kind. Набранное query сужает выдачу: в каждой строке
        свойства есть это слово. Строка want (свойство) берётся мышью или стрелкой с Enter: у места — новая плашка, в свёрнутой строке —
        «ищем: …», в файле — её id у этого места; остальной план — как был. sought — что на месте уже ищут. marks — [(строка выдачи, слова её
        метки)]: строка, которую считает уже выбранный стат, помечена; free — строки, которые выбираются; bare — выбираются и без
        пометки «входит в». want=None — только выдача."""
        if sought:
            seek_plan([{'slot': slot, 'stats': list(sought)}])
        else:
            ed.open('items')
        pick = seek_field(slot)
        had = chips(slot)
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
        tagged = [(x[1], x[2]) for x in e1 if x[0] in ('row', 'dead')]
        marks_ok = all(any(t == line and any(word in g for g in tags) for t, tags in tagged) for line, word in marks)
        free_ok = all(any(x[1] == line for x in p1) for line in tuple(free) + tuple(bare))
        bare_ok = all(any(x[1] == line and not any('входит в' in g for g in x[2]) for x in p1) for line in bare)
        seen = ok = (len(had) == len(sought) and bool(p0) and not any('и ещё' in n for n in notes0) and (not kind or bool(kinds0))
                     and bool(p1) and not stray and marks_ok and free_ok and bare_ok)
        text = ('место %s, уже ищут %r · по фокусу: статов %d, свойств %d%s · %r: свойств %d %r'
                % (slot, had, stats0, len(p0), ' (виды: %s)' % ' | '.join(kinds0) if kind else '',
                   query, len(p1), [x[1] + (' [' + ', '.join(x[2]) + ']' if x[2] else '') for x in p1][:10]))
        if stray:
            text += ' · строки без слова запроса: %r' % stray[:4]
        if marks:
            text += ' · метки %r: %s' % ([m[0] for m in marks], 'есть' if marks_ok else 'НЕТ')
        if free or bare:
            text += ' · выбираются %r: %s%s' % (list(free) + list(bare), 'да' if free_ok else 'НЕТ',
                                                (' · без пометки %r: %s' % (list(bare), 'да' if bare_ok else 'НЕТ')) if bare else '')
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
            arrows_to(pick, at)
        dt.pump(0.8)
        names, line = chips(slot), how_of(slot)
        view = view_now()
        prop = next((r for r in view.get('props') or [] if r.get('text') == want), {})
        goals = ed.written()
        if not isinstance(goals, list):
            return say(name, False, text + ' · записано %r' % (goals,))
        was, now = json.loads((ed.orig / 'build.json').read_text(encoding='utf-8')), file_now()
        # что место несёт на своих этапах — по ответу программы (тот же, что у страницы)
        carried = {k for v in (view.get('stageView') or {}).values() for x in [(v.get('props') or {}).get(slot) or ()]
                   + [p['props'] for key, p in v['periods'].items() if key.split('|')[0] == slot] for k in x}
        # места, цели и свои статы план прежнего вида при первой записи получает новые сам — кто бы его ни правил
        other = [k for k in sorted(set(was) | set(now)) if k not in ('seek', 'slots', 'goals', 'statDefs', 'version') and was.get(k) != now.get(k)]
        ok = (seen and prop.get('id') and prop.get('key') in carried and names == had + [want] and line.startswith('ищем: ')
              and seek_now(slot) == list(sought) + [prop['id']] and not other)
        say(name, ok, text + ' · выбрано %r (%s) · плашки %r · строка места %r · в файле %r · остальной план %s' % (
            want, 'мышью' if how == 'mouse' else 'стрелкой и Enter', names, line, now.get('seek'), 'ИЗМЕНЁН: %s' % other if other else 'как был'))

    def seek_period_case(name):
        """«Ищем» меняется с шагом: у пояса заводят период, в нём выбирают подряд три сопротивления, не уходя из поля; план записан — и после
        нового открытия период стоит без единого предмета. Период перенесли на другой шаг — «Ищем» идёт за ним; плашку убирают нажатием;
        период удалили — записи нет."""
        ed.open('items')
        ed.click(Q('[data-smore="belt"]'))
        dt.pump(0.3)
        free = dt.js('[...%s.options].map(o => o.value).filter(v => v && v !== "-")' % Q('[data-wadd="belt"]'))
        first, second = free[-3], free[-2]

        def choose(sel, value):
            dt.js('(s => { s.value = %s; s.dispatchEvent(new Event("change", {bubbles: true})); })(%s)' % (J(value), Q(sel)))
            dt.pump(0.5)
        choose('[data-wadd="belt"]', first)
        pick = seek_field('belt', first)
        ed.click(P(pick))
        dt.pump(0.4)
        for word in ('Сопротивление огню', 'Сопротивление холоду', 'Сопротивление молнии'):
            ed.type(word)
            dt.pump(0.4)
            ed.key('Enter')
            dt.pump(0.4)
        stays, line = dt.js('document.activeElement === %s' % P(pick)), how_of('belt')
        res = ['res_fire', 'res_cold', 'res_lightning']
        ed.key('Escape')
        saved = ed.written()
        one = seek_now('belt', first)
        ed.open('items', restore=False)
        pick = seek_field('belt', first)
        again = chips('belt', first)
        choose('[data-wfrom=%s]' % J('belt|' + first), second)
        moved_to = chips('belt', second)
        gone = Q('[data-seekx=%s]' % J('belt|%s|res_cold' % second))
        ed.click(gone)
        dt.pump(0.4)
        saved2 = ed.written()
        two = (seek_now('belt', first), seek_now('belt', second))
        ed.click(Q('[data-wrm=%s]' % J('belt|' + second)))
        dt.pump(0.4)
        saved3 = ed.written()
        left = file_now().get('seek') or []
        ok = (stays and line.endswith('ищем: подбирает программа → огонь, холод, молния') and isinstance(saved, list) and one == res and len(again) == 3
              and len(moved_to) == 3 and isinstance(saved2, list) and two == (None, ['res_fire', 'res_lightning']) and isinstance(saved3, list) and left == [])
        say(name, ok, 'с шага %r: поле %s, строка %r, в файле %r (%r) · после открытия %r · перенесён на %r: %r · без холода в файле %r (%r) · период удалён: %r (%r)' % (
            first, 'в работе' if stays else 'ПОТЕРЯНО', line, one, saved if not isinstance(saved, list) else 'записано', again, second, moved_to, two,
            saved2 if not isinstance(saved2, list) else 'записано', left, saved3 if not isinstance(saved3, list) else 'записано'))

    def seek_aim_case(name):
        """«Герой»: первыми в списке — урон и выживаемость целиком; урон взят мышью, записан и после нового открытия стоит плашкой; места, у которых
        своего нет, говорят «как у героя»."""
        ed.open('items')
        pick = seek_field('hero')
        ed.click(P(pick))
        dt.pump(0.4)
        first = [x[:2] for x in ed.entries(pick)[:3]]
        ed.click(ed.row(pick, 0))
        dt.pump(0.6)
        goals = ed.written()
        if not isinstance(goals, list):
            return say(name, False, 'записано %r' % (goals,))
        got = file_now().get('seek')
        ed.open('items', restore=False)
        seek_field('hero')
        names, lines = chips('hero'), {x: how_of(x) for x in dt.js('[...document.querySelectorAll("#app [data-smore]")].map(b => b.dataset.smore)')}
        like = [x for x, line in lines.items() if line == 'как у героя']
        ok = (first == [['row', 'Урон героя'], ['row', 'Выживаемость героя'], ['group', G_STATS]] and got == [{'slot': 'hero', 'stats': ['hero_damage']}]
              and names == ['Урон героя'] and lines['hero'] == 'ищем: урон героя' and like and not set(like) & {'flask-life', 'flask-mana', 'charms', 'coins'}
              and lines['flask-life'] == 'подбирает программа')
        say(name, ok, 'первые строки %r · в файле %r · после открытия плашки %r, строка героя %r, «как у героя» — %r, флакон жизни %r' % (
            first, got, names, lines['hero'], like, lines['flask-life']))

    def seek_step_case(name):
        """Шаг, с которого на месте что-то ищут, не убрать: страница говорит, кто на него ссылается."""
        ed.open('items')
        ed.click(Q('[data-smore="belt"]'))
        dt.pump(0.3)
        step = dt.js('[...%s.options].map(o => o.value).filter(v => v && v !== "-")' % Q('[data-wadd="belt"]'))[-2]
        seek_plan([{'slot': 'belt', 'from': step, 'stats': ['life']}], tab='route')
        ed.click(Q('[data-rmore=%s]' % J(step)))
        dt.pump(0.4)
        ed.click(Q('[data-rsx=%s]' % J(step)))
        dt.pump(0.4)
        said = dt.js('(%s || {}).textContent || ""' % Q('#msg'))
        say(name, 'не убрать' in said and '«Ищем» места «Пояс»' in said, 'шаг %r: %r' % (step, said))

    def opened_case(name):
        """(а) План открыт: «Сохранить» не горит; записи своих статов, которые на деле свойства игры (их заводил редактор
        выбором свойства), в разделе «Свои статы» нет; пустой раздел говорит, зачем он, и даёт поле «Добавить свой стат»."""
        ed.open('build', ready='#app [data-pick^="new:"]')
        was = json.loads((ed.orig / 'build.json').read_text(encoding='utf-8'))
        kept = view_now().get('statDefs') or []
        gone = [d for d in was.get('statDefs') or [] if d['id'] not in {k['id'] for k in kept}]
        shown = dt.js('[...document.querySelectorAll("#app [data-sdn]")].map(el => el.value)') or []
        empty = dt.js('[...document.querySelectorAll("#app section")].some(s => s.textContent.includes(%s))' % J(EMPTY_OWN))
        save = dt.js('!%s.disabled' % Q('#save'))
        ok = not save and gone and len(shown) == len(kept) and all(d['name'] not in shown for d in gone) and (empty if not kept else True)
        say(name, ok, 'записей-свойств в файле %d (%r) · «Свои статы» на странице %r · строка пустого раздела %s · «Сохранить» %s' % (
            len(gone), [d['id'] for d in gone], shown, 'есть' if empty else 'НЕТ', 'ГОРИТ' if save else 'не горит'))

    def seek_prop_case(name, query, both):
        """(б) Свойство игры выбрано в «Ищем» героя: выдача поля по запросу both — две группы («псевдо — суммы свойств игры» и «свойства
        игры»); свойство по запросу query выбрано — после «Сохранить» в файле его id, записи своего стата для него нет."""
        ed.open('items')
        pick = seek_field('hero')
        ed.click(P(pick))
        dt.pump(0.4)
        ed.type(both)
        dt.pump(0.6)
        groups = [x[1] for x in ed.entries(pick) if x[0] == 'group']
        clear(pick)
        ed.type(query)
        dt.pump(0.6)
        e1 = ed.entries(pick)
        props = under(e1, G_PROPS, 'row')
        rows = [x for x in e1 if x[0] == 'row']
        if not props:
            return say(name, False, 'запрос %r: в группе %r строк нет (%r)' % (query, G_PROPS, [x[1] for x in e1 if x[0] == 'group']))
        want = props[0][1]
        ed.click(ed.row(pick, rows.index(props[0])))
        dt.pump(0.8)
        names, line = chips('hero'), how_of('hero')
        prop = next((r for r in view_now().get('props') or [] if r.get('text') == want), {})
        goals = ed.written()
        if not isinstance(goals, list):
            return say(name, False, 'выбрано %r · записано %r' % (want, goals))
        was, now = json.loads((ed.orig / 'build.json').read_text(encoding='utf-8')), file_now()
        new = [d for d in now.get('statDefs') or [] if d['id'] not in {x['id'] for x in was.get('statDefs') or []}]
        ok = G_STATS in groups and G_PROPS in groups and prop.get('id') and seek_now('hero') == [prop['id']] and not new and names == [want]
        say(name, ok, 'запрос %r: группы %r · запрос %r: выбрано %r (id %r) · плашки %r, строка %r · в файле %r, новых своих статов %r' % (
            both, groups, query, want, prop.get('id'), names, line, now.get('seek'), new))

    def own_stat_case(name, first, second):
        """(в) Свой стат — связка: заведён полем раздела «Свои статы» (свойство first), получил вторую строку (second) —
        после «Сохранить» в файле запись с двумя строками, id — «own_…»."""
        ed.open('build', ready='#app [data-pick^="new:"]')
        ed.click(P('new:0'))
        dt.pump(0.4)
        ed.type(first)
        dt.pump(0.6)
        rows = [x for x in ed.entries('new:0') if x[0] == 'row']
        if not rows:
            return say(name, False, 'запрос %r: строк нет' % first)
        ed.click(ed.row('new:0', 0))
        dt.pump(0.8)
        defs = dt.js('[...document.querySelectorAll("#app [data-pick^=\'def:\']")].map(el => el.dataset.pick)') or []
        if not defs:
            return say(name, False, 'свой стат не заведён: поля «Добавить свойство игры» нет')
        pick = defs[-1]
        ed.click(P(pick))
        dt.pump(0.4)
        ed.type(second)
        dt.pump(0.6)
        more = [x for x in ed.entries(pick) if x[0] == 'row']
        if not more:
            return say(name, False, 'запрос %r в поле своего стата: строк нет' % second)
        ed.click(ed.row(pick, 0))
        dt.pump(0.8)
        goals = ed.written()
        if not isinstance(goals, list):
            return say(name, False, 'записано %r' % (goals,))
        was = json.loads((ed.orig / 'build.json').read_text(encoding='utf-8'))
        now = json.loads((ed.plan_dir / 'build.json').read_text(encoding='utf-8'))
        new = [d for d in now.get('statDefs') or [] if d['id'] not in {x['id'] for x in was.get('statDefs') or []}]
        nd = new[0] if len(new) == 1 else {}
        # два свойства игры: свойство из нескольких строк одного текста («На #% больше урона от чар» — жезл, посох, фокус)
        # запись называет всеми его ключами (задание 5 работы «Возможные свойства») — считаются свойства, не ключи
        view = json.loads(urllib.request.urlopen(ed.base + '/api/build?lang=ru', timeout=120).read().decode('utf-8'))
        prop_of = {k: r['key'] for r in view.get('props') or [] for k in (r.get('keys') or [r['key']])}
        props = list(dict.fromkeys(prop_of.get(k, k) for k in nd.get('lines') or ()))
        ok = len(new) == 1 and nd['id'].startswith('own_') and len(nd['id']) <= 40 and len(props) == 2
        say(name, ok, 'взято %r, потом %r · в файле новых своих статов %d: %r · свойств %d' % (
            rows[0][1], more[0][1], len(new), {k: nd.get(k) for k in ('id', 'name', 'lines')} if nd else new, len(props)))

    def clear(pick):
        """Поле выбора pick — в фокус, набранное в нём стёрто клавишами (Esc закрывает выдачу, набранное остаётся)."""
        ed.click(P(pick))
        dt.pump(0.3)
        for _ in range(dt.js('(%s || {value: ""}).value.length' % P(pick)) or 0):
            ed.key('Backspace')
        dt.pump(0.3)

    def more_rows(pick, query):
        """Строки выдачи поля pick по запросу query, названные свойством «больше» (MORE: строки в группах и без выбора). Рядом стоят его
        родственники с условием («…больше урона от чар с оружием ближнего боя в руках») — у них своё название."""
        clear(pick)
        ed.type(query)
        dt.pump(0.6)
        got = [x for x in ed.entries(pick) if x[0] in ('row', 'dead') and x[1] == MORE]
        clear(pick)
        ed.key('Escape')
        dt.pump(0.2)
        return got

    def holder_of(pick):
        """Строки свойств и подпись своего стата, чьё поле добавления — pick: [строки], подпись или None."""
        return dt.js('(() => { const h = %s.closest(".holder"); return [[...h.querySelectorAll(".pline span")].map(x => x.textContent), '
                     '(h.querySelector(".pnote") || {}).textContent || null]; })()' % P(pick)) or [[], None]

    def more_case(name):
        """Задание 5 работы «Возможные свойства»: «На #% больше урона от чар» — три строки игры с одним текстом (жезл, посох,
        фокус) — одно свойство: одна строка в выдаче каждого поля выбора («Ищем» героя; «Ищем» оружия — там жезлы; «Добавить
        свой стат»; поле своего стата). Свой стат из «увеличение урона от чар» —
        без подписи; к нему добавлено «больше» — на странице две строки и подпись MORE_NOTE под ними; «×» у строки «больше»
        убирает свойство целиком (строка одна, подписи нет); снова «больше» и «Сохранить» — в файле все три ключа «больше»."""
        ed.open('items')
        n_hero, n_slot = (more_rows(seek_field(x), 'больше урона') for x in ('hero', 'weapon'))
        ed.open('build', ready='#app [data-pick^="new:"]')
        n_new = more_rows('new:0', 'больше урона')
        clear('new:0')
        ed.type('увеличение урона от чар')
        dt.pump(0.6)
        rows = [x for x in ed.entries('new:0') if x[0] == 'row']
        at = next((k for k, x in enumerate(rows) if x[1] == '#% увеличение урона от чар'), None)
        if at is None:
            return say(name, False, 'строки «#%% увеличение урона от чар» в выдаче «Добавить свой стат» нет: %r' % [x[1] for x in rows][:6])
        ed.click(ed.row('new:0', at))
        dt.pump(0.8)
        pick = (dt.js('[...document.querySelectorAll("#app [data-pick^=\'def:\']")].map(el => el.dataset.pick)') or [None])[-1]
        if not pick:
            return say(name, False, 'свой стат не заведён: поля «Добавить свойство игры» нет')
        lines0, note0 = holder_of(pick)
        n_def = more_rows(pick, 'больше урона')

        def add_more():
            clear(pick)
            ed.type('больше урона')
            dt.pump(0.6)
            got = [x for x in ed.entries(pick) if x[0] == 'row']
            at = next((k for k, x in enumerate(got) if x[1] == MORE), None)
            if at is None:
                return False
            ed.click(ed.row(pick, at))
            dt.pump(0.8)
            return True
        if not add_more():
            return say(name, False, 'строки «больше» в поле своего стата нет')
        lines1, note1 = holder_of(pick)
        # «×» у строки «больше»: свойство уходит целиком
        cross = dt.js('[...%s.closest(".holder").querySelectorAll("[data-sdlx]")].map(b => b.dataset.sdlx)' % P(pick)) or []
        gone = next((c for c in cross if c.split(':', 1)[1] in MORE_KEYS), None)
        if gone:
            ed.click(Q('[data-sdlx=%s]' % J(gone)))
            dt.pump(0.6)
        lines2, note2 = holder_of(pick)
        again = add_more()
        lines3, note3 = holder_of(pick)
        goals = ed.written()
        if not isinstance(goals, list):
            return say(name, False, 'записано %r' % (goals,))
        was = json.loads((ed.orig / 'build.json').read_text(encoding='utf-8'))
        now = json.loads((ed.plan_dir / 'build.json').read_text(encoding='utf-8'))
        new = [d for d in now.get('statDefs') or [] if d['id'] not in {x['id'] for x in was.get('statDefs') or []}]
        written = new[0].get('lines') if len(new) == 1 else new
        ok = (len(n_hero) == 1 and len(n_slot) == 1 and len(n_new) == 1 and len(n_def) == 1
              and lines0 == ['#% увеличение урона от чар'] and note0 is None
              and lines1 == ['#% увеличение урона от чар', MORE] and note1 == MORE_NOTE
              and gone and lines2 == ['#% увеличение урона от чар'] and note2 is None
              and again and lines3 == lines1 and note3 == MORE_NOTE and written == ['spell_damage_+%'] + MORE_KEYS)
        say(name, ok, 'строк «больше» в выдаче: героя %d, оружия %d, «Добавить свой стат» %d, поля своего стата %d · стат до: '
            '%r, подпись %r · с «больше»: %r, подпись %r · «×» у «больше» (%s): %r, подпись %r · снова «больше»: %r, подпись %r · '
            'в файле строки %r' % (
                len(n_hero), len(n_slot), len(n_new), len(n_def), lines0, note0,
                lines1, note1, 'есть' if gone else 'НЕТ', lines2, note2, lines3, note3, written))

    def cut_id_case(name, key, query):
        """(г) План держит свойство key своим статом под id, обрезанным до 34 знаков (так его заводил прежний редактор), и
        ищет его на оружии: выбор того же свойства у героя ставит id этой записи — id свойства в файле не встаёт, новой записи
        нет, сама запись — как была."""
        prop = next((r for r in view_now().get('props') or [] if r.get('key') == key), None)
        if not prop or not prop.get('id'):
            return say(name, False, 'свойства %r с id в данных страницы нет' % key)
        cut = re.sub(r'[^a-z0-9]+', '_', key).strip('_')[:34]
        words = re.sub(r'\s+', ' ', re.sub(r'[+#%]', ' ', prop['text'])).strip()
        rec = {'id': cut, 'name': (words[:1].upper() + words[1:])[:60], 'lines': [key]}
        if cut == prop['id']:
            return say(name, False, 'нужен ключ длиннее 34 знаков: id %r' % cut)
        seek_plan([{'slot': 'weapon', 'stats': [cut]}], [rec])
        defs = file_now().get('statDefs') or []
        pick = seek_field('hero')
        ed.click(P(pick))
        dt.pump(0.4)
        ed.type(query)
        dt.pump(0.6)
        e1 = ed.entries(pick)
        rows = [x for x in e1 if x[0] == 'row']
        hit = [x for x in under(e1, G_PROPS, 'row') if x[1] == prop['text']]
        if not hit:
            return say(name, False, 'запрос %r: строки свойства %r в группе %r нет (%r)' % (query, prop['text'], G_PROPS, [x[1] for x in rows][:6]))
        ed.click(ed.row(pick, rows.index(hit[0])))
        dt.pump(0.8)
        names = chips('hero')
        goals = ed.written()
        if not isinstance(goals, list):
            return say(name, False, 'выбрано %r · записано %r' % (prop['text'], goals))
        now, ids = file_now(), seek_now('hero')
        mine = [d for d in now.get('statDefs') or [] if d.get('id') == cut]
        new = [d['id'] for d in now.get('statDefs') or [] if d['id'] not in {x['id'] for x in defs}]
        same = len(mine) == 1 and {k: mine[0].get(k) for k in ('id', 'name', 'lines')} == rec
        # запись под обрезанным id — запись-свойство (задание 3: gamedata.def_prop): плашка названа строкой игры
        ok = ids == [cut] and not new and same and names == [prop['text']]
        say(name, ok, 'запись плана %r · выбрано свойство %r (id свойства %r) · плашки %r · в файле %r, новых записей %r, запись %s' % (
            cut, prop['text'], prop['id'], names, now.get('seek'), new, 'как была' if same else 'ИЗМЕНЕНА: %r' % mine))

    # --- задание 3: свойство отдельно от стата, в который оно входит (замечание автора 2026-12-08 на плане лича) ---
    BUNDLE = {'id': 'chaos_spell_skill_gem_level', 'name': 'Уровень камней хаоса',
              'lines': ['chaos_spell_skill_gem_level_+', 'spell_skill_gem_level_+']}
    SPELL, CHAOS = '# к уровню всех камней умений чар', '# к уровню всех камней умений чар хаоса'
    IN_BUNDLE = re.compile(r'входит в (?:«[^»]*», )*«Уровень камней хаоса»')      # свойство считает не один стат списка — названы все

    def pick_row(pick, query, want, how):
        """Набрать query в поле pick и выбрать строку want группы «свойства игры» (мышью / стрелкой и Enter). Ответ —
        (метки строки, все строки выдачи) или (None, строки), если такой строки нет."""
        ed.click(P(pick))
        dt.pump(0.4)
        ed.type(query)
        dt.pump(0.6)
        e1 = ed.entries(pick)
        rows = [x for x in e1 if x[0] == 'row']
        hit = [x for x in under(e1, G_PROPS, 'row') if x[1] == want]
        if not hit:
            ed.key('Escape')
            return None, e1
        at = rows.index(hit[0])
        if how == 'mouse':
            ed.click(ed.row(pick, at))
        else:
            arrows_to(pick, at)
        dt.pump(0.8)
        return hit[0][2], e1

    def arrows_to(pick, at):
        """Стрелкой вниз до строки at выдачи поля pick: от строки, которую список выделил сам (у поля статов после набора —
        первая), и Enter."""
        hi = dt.js('(() => { const L = %s.parentElement.querySelector(".pk-list"); if (!L) return -1; '
                   'return [...L.querySelectorAll(".pk-row")].findIndex(b => b.classList.contains("pk-on")); })()' % P(pick))
        for _ in range(at - hi if hi is not None and hi >= 0 else at + 1):
            ed.key('ArrowDown')
        ed.key('Enter')

    def file_now():
        return json.loads((ed.plan_dir / 'build.json').read_text(encoding='utf-8'))

    def lich_inside_case(name, how):
        """(д) Свойство, чью строку считает уже выбранная связка, — в «свойства игры» с пометкой «входит в «…»» и выбирается;
        в файле — id свойства, связка на месте."""
        seek_plan([{'slot': 'hero', 'stats': [BUNDLE['id']]}], [BUNDLE])
        tags, e1 = pick_row(seek_field('hero'), 'камней чар', SPELL, how)
        if tags is None:
            return say(name, False, 'строки %r в группе %r нет: %r' % (SPELL, G_PROPS, [x[1] for x in e1][:8]))
        names = chips('hero')
        goals = ed.written()
        if not isinstance(goals, list):
            return say(name, False, 'записано %r' % (goals,))
        ids, bundle = seek_now('hero'), next((d for d in file_now().get('statDefs') or [] if d.get('id') == BUNDLE['id']), None)
        ok = any(map(IN_BUNDLE.match, tags)) and ids == [BUNDLE['id'], 'spell_skill_gem_level'] and bundle == BUNDLE and SPELL in names
        say(name, ok, '%s · пометка %r · плашки %r · в файле %r, связка %s' % (
            'мышью' if how == 'mouse' else 'стрелкой и Enter', tags, names, ids, 'как была' if bundle == BUNDLE else 'ИЗМЕНЕНА: %r' % bundle))

    def lich_taken_case(name):
        """(е) Свойство, чей id занят связкой автора («# к уровню всех камней умений чар хаоса»), выбирается; в «Своих
        статах» новой строки нет; в файле — запись-свойство под другим id (из одной строки, с авто-именем), связка — как была, под своим
        id и ссылками; после нового открытия страницы плашка названа строкой игры."""
        seek_plan([{'slot': 'hero', 'stats': [BUNDLE['id']]}], [BUNDLE], tab='build')
        own0 = dt.js('[...document.querySelectorAll("#app [data-sdn]")].map(el => el.value)') or []
        ed.open('items', restore=False)
        tags, e1 = pick_row(seek_field('hero'), 'камней чар хаоса', CHAOS, 'keys')
        if tags is None:
            return say(name, False, 'строки %r в группе %r нет: %r' % (CHAOS, G_PROPS, [x[1] for x in e1][:8]))
        names1 = chips('hero')
        goals = ed.written()
        if not isinstance(goals, list):
            return say(name, False, 'записано %r' % (goals,))
        now, ids = file_now(), seek_now('hero')
        alias = [d for d in now.get('statDefs') or [] if d.get('lines') == [BUNDLE['lines'][0]] and d.get('id') != BUNDLE['id']]
        bundle = next((d for d in now.get('statDefs') or [] if d.get('id') == BUNDLE['id']), None)
        ed.open('items', restore=False)
        seek_field('hero')
        names2 = chips('hero')
        ed.open('build', ready='#app [data-pick^="new:"]', restore=False)
        own1 = dt.js('[...document.querySelectorAll("#app [data-sdn]")].map(el => el.value)') or []
        ok = (any(map(IN_BUNDLE.match, tags)) and len(alias) == 1 and ids == [BUNDLE['id'], alias[0]['id']]
              and bundle == BUNDLE and CHAOS in names1 and CHAOS in names2 and own1 == own0)
        say(name, ok, 'пометка %r · плашки %r · в файле: запись %r, «Ищем» %r, связка %s · после нового открытия %r, «Свои статы» %r → %r' % (
            tags, names1, alias, ids, 'как была' if bundle == BUNDLE else 'ИЗМЕНЕНА', names2, own0, own1))

    def lich_again_case(name):
        """(ж) То же свойство второй раз (после (е), план не возвращается): в «уже есть», без выбора и без пометки."""
        ed.open('items', restore=False)
        pick = seek_field('hero')
        ed.click(P(pick))
        dt.pump(0.4)
        ed.type('камней чар хаоса')
        dt.pump(0.6)
        e1 = ed.entries(pick)
        dead = under(e1, G_DEAD, 'dead')
        free = [x[1] for x in under(e1, G_PROPS, 'row')]
        ed.key('Escape')
        ok = any(x[1] == CHAOS and not x[2] for x in dead) and CHAOS not in free
        say(name, ok, 'без выбора %r · свойства игры %r' % ([(x[1], x[2]) for x in dead], free[:6]))

    def lich_slot_case(name):
        """(з) То же у места: на амулете уже ищут связку — свойство камней чар выбирается с пометкой «входит в «…»» и встаёт id
        свойства; второй раз — в «уже есть»."""
        seek_plan([{'slot': 'amulet', 'stats': [BUNDLE['id']]}], [BUNDLE])
        pick = seek_field('amulet')
        tags, e1 = pick_row(pick, 'камней чар', SPELL, 'keys')
        if tags is None:
            return say(name, False, 'строки %r в группе %r нет: %r' % (SPELL, G_PROPS, [(x[0], x[1]) for x in e1][:10]))
        names = chips('amulet')
        goals = ed.written()
        if not isinstance(goals, list):
            return say(name, False, 'записано %r' % (goals,))
        ids = seek_now('amulet')
        ed.open('items', restore=False)
        pick = seek_field('amulet')
        ed.click(P(pick))
        dt.pump(0.4)
        ed.type('камней чар')
        dt.pump(0.6)
        dead = [x[1] for x in under(ed.entries(pick), G_DEAD, 'dead')]
        ed.key('Escape')
        ok = any(map(IN_BUNDLE.match, tags)) and ids == [BUNDLE['id'], 'spell_skill_gem_level'] and SPELL in names and SPELL in dead
        say(name, ok, 'пометка %r · плашки %r · в файле %r · второй раз: без выбора %r' % (tags, names, ids, dead))

    def lich_cases():
        lich_inside_case('(д) свойство из выбранной связки: мышью, «входит в»', 'mouse')
        lich_inside_case('(д) свойство из выбранной связки: стрелкой и Enter', 'keys')
        lich_taken_case('(е) свойство под id связки: свойством, «Свои статы» те же')
        lich_again_case('(ж) то же свойство второй раз: без выбора')
        lich_slot_case('(з) «Ищем» места: свойство из связки')

    def seek_cases():
        """«Ищем» мест (задание автора 2026-12-30)."""
        seek_case('«Ищем» самоцветов: свойство мышью', 'jewels', 'приспеш', 'Приспешники имеют #% увеличение урона', 'mouse', kind='Сапфир')
        seek_case('«Ищем» места: свойство стрелкой и Enter', 'body', 'оглуш', '# к порогу оглушения', 'keys')
        # Задание 3 (замечание автора 2026-12-08): свойство, чью строку считает уже выбранный стат, выбирается — с пометкой «входит в «…»»; стат,
        # которого не ищут, пометки не даёт.
        res = ('#% к сопротивлению огню', '#% к сопротивлению холоду', '#% к сопротивлению молнии')
        seek_case('«Ищем» места: строка выбранного стата — «входит в»', 'body', 'сопротивлен', None, None, sought=('res_fire', 'res_cold', 'res_lightning'),
                  marks=tuple(zip(res, ('входит в «Сопротивление огню»', 'входит в «Сопротивление холоду»', 'входит в «Сопротивление молнии»'))), free=res)
        focus = '#% увеличение энергетического щита от фокуса в руках'
        seek_case('«Ищем» самоцветов: строка слоя выбранного стата — «входит в»', 'jewels', 'энергетическ', None, None, kind='Сапфир', sought=('es',),
                  marks=((focus, 'входит в «Энергетический щит»'),), free=(focus,))
        seek_case('«Ищем» самоцветов: строка невыбранного стата — без пометки', 'jewels', 'фокус', None, None, kind='Сапфир', bare=(focus,))
        seek_period_case('«Ищем» меняется с шагом: период, перенос, удаление')
        seek_aim_case('«Герой»: урон целиком, первой строкой списка')
        seek_step_case('шаг, с которого ищут: не убрать')
        seek_prop_case('(б) свойство в «Ищем» героя: в файле id', 'сотворения', 'урон')

    def coin_case(name, how):
        """Монета Просперо (ошибка 1.0.0.35–37: новая цель-монета не сохранялась — «поле «fam» со страницы не правится»):
        «Предметы» → карточка «Монеты» → «Добавить монету», набрать «Harmony» и взять строку «… (Harmony Within)» — мышью
        или стрелкой с Enter, — «Сохранить»: в файле новая цель места «Монеты» с названием строки и семейством её суффикса
        (fam), прежние цели-монеты — как были. Места «Монеты» у плана нет (план проекта — не Убийца) — его даёт цель-монета,
        записанная в копию плана прямо в файл, как в плане «Убийца · Яд» (coins.wanted)."""
        ed.open('items')
        view = json.loads(urllib.request.urlopen(ed.base + '/api/build?lang=ru', timeout=120).read().decode('utf-8'))
        opts = view.get('coinOptions') or []
        want = next((o for o in opts if o['title'].endswith('(Harmony Within)') or o['title'] == 'Harmony Within'), None)
        if want is None:
            return say(name, False, 'в списке монет нет «Harmony Within» (строк %d)' % len(opts))
        if not dt.js('!!%s' % Q('[data-smore="coins"]')):
            text, bom = buildplan.read_text(ed.orig / 'build.json')
            raw = json.loads(text)
            first = next(o for o in opts if o['fam'] != want['fam'])
            steps = [s['id'] for s in view.get('steps') or ()]
            coin = {'id': 'coin-first', 'slot': 'coins', 'title': first['title'], 'fam': first['fam'], 'need': steps[-1]}
            made = buildplan.render_sections(text, {'goals': list(raw.get('goals') or []) + [coin]})
            ed.leave()
            (ed.plan_dir / 'build.json').write_bytes(('﻿' if bom else '').encode('utf-8') + made.encode('utf-8'))
            for _ in range(80):
                v = json.loads(urllib.request.urlopen(ed.base + '/api/build?lang=ru', timeout=120).read().decode('utf-8'))
                if any(g.get('id') == coin['id'] for g in v.get('goals') or ()) and any(s.get('id') == 'coins' for s in v.get('slots') or ()):
                    break
                time.sleep(0.25)
            else:
                raise RuntimeError('программа не перечла план с целью-монетой')
            ed.open('items', restore=False)
        before = [g for g in json.loads((ed.plan_dir / 'build.json').read_text(encoding='utf-8'))['goals'] if g.get('slot') == 'coins']
        ed.click(Q('[data-smore="coins"]'))
        dt.pump(0.3)
        had = {p for p, _ in ed.names('nc')}
        add = next((k for k, t in enumerate(dt.js('[...document.querySelectorAll(\'[data-add^="base:coins|"]\')].map(b => b.textContent)') or [])
                    if t == 'Добавить монету'), None)
        if add is None:
            return say(name, False, 'в карточке «Монеты» нет кнопки «Добавить монету»')
        ed.click('document.querySelectorAll(\'[data-add^="base:coins|"]\')[%d]' % add)
        dt.pump(0.4)
        pick = next((p for p, _ in ed.names('nc') if p not in had), None)
        if pick is None:
            return say(name, False, '«Добавить монету»: нового поля монеты нет')
        ed.click(P(pick))
        dt.pump(0.2)
        ed.type('Harmony')
        dt.pump(0.4)
        listed = ed.rows(pick)
        if want['title'] not in listed:
            return say(name, False, 'запрос «Harmony»: строки %r в выдаче нет (%r)' % (want['title'], listed[:4]))
        if how == 'mouse':
            ed.click(ed.row(pick, listed.index(want['title'])))
        else:
            for _ in range(listed.index(want['title']) + 1):
                ed.key('ArrowDown')
            ed.key('Enter')
        dt.pump(0.8)
        # у новой цели id после выбора называется по имени: её поле — то, в котором стоит название
        field = next((p for p, v in ed.names('nc') if v == want['title'] and p not in had), None)
        st = ed.look(field or pick)
        goals = ed.written()
        if not isinstance(goals, list):
            return say(name, False, 'выбрано %r · записано %r' % (want['title'], goals))
        new = [g for g in goals if g.get('slot') == 'coins' and g['id'] not in {b['id'] for b in before}]
        kept = [g for g in goals if g.get('slot') == 'coins' and g['id'] in {b['id'] for b in before}]
        ok = (field is not None and len(new) == 1 and new[0].get('title') == want['title'] and new[0].get('fam') == want['fam']
              and kept == before and not st['inField'] and not st['panels'])
        say(name, ok, 'выбрано %r · в поле %r · курсор %s · открытых выдач %d · записано новых монет %r · прежние (%d) %s' % (
            want['title'], st['field'], 'в поле' if st['inField'] else 'вне поля', st['panels'],
            [(g.get('title'), (g.get('fam') or '')[:32]) for g in new], len(before), 'как были' if kept == before else 'ИЗМЕНЕНЫ: %r' % kept))

    def jewel_case(name, how):
        """Самоцвет в гнезде (решение автора 2026-12-31): «Предметы» → «Самоцветы» → «Добавить самоцвет», набрать «Demand» и взять уникальный «Наказ Бледного
        владыки (Pale Sovereign's Demand)» — мышью или стрелкой с Enter, назвать шаг, перенести в другое гнездо, «Сохранить»: в файле одна новая цель слота
        jewels с названием строки, гнездом и шагом, прежние самоцветы — как были."""
        ed.open('items')
        before = [g for g in json.loads((ed.plan_dir / 'build.json').read_text(encoding='utf-8'))['goals'] if g.get('slot') == 'jewels']
        ed.click(Q('[data-smore="jewels"]'))
        dt.pump(0.3)
        nests = [x.split(':', 1)[1] for x in dt.js('[...document.querySelectorAll(\'[data-add^="jewel:"]\')].map(b => b.dataset.add)') or []]
        if not nests:
            return say(name, False, 'в карточке «Самоцветы» нет кнопки «Добавить самоцвет»')
        had = {p for p, _ in ed.names('nb')}
        ed.click(Q('[data-add=%s]' % J('jewel:' + nests[0])))
        dt.pump(0.4)
        pick = next((p for p, _ in ed.names('nb') if p not in had), None)
        if pick is None:
            return say(name, False, '«Добавить самоцвет»: нового поля нет')
        ed.click(P(pick))
        dt.pump(0.2)
        ed.type('Demand')
        dt.pump(0.4)
        listed = ed.rows(pick)
        want = next((x for x in listed if x.endswith("(Pale Sovereign's Demand)")), None)
        if want is None:
            return say(name, False, 'запрос «Demand»: «Наказа» в выдаче нет (%r)' % (listed[:4],))
        if how == 'mouse':
            ed.click(ed.row(pick, listed.index(want)))
        else:
            for _ in range(listed.index(want) + 1):
                ed.key('ArrowDown')
            ed.key('Enter')
        dt.pump(0.6)
        gid = next((p.split(':', 1)[1] for p, v in ed.names('nb') if v == want and p not in had), None)
        step = dt.js('(() => { const s = document.querySelector(\'select[data-id=%s][data-f="need"]\'); if (!s) return null; s.value = [...s.options].pop().value; '
                     's.dispatchEvent(new Event("change", {bubbles: true})); return s.value; })()' % J(gid)) if gid else None
        dt.pump(0.4)
        said = dt.js('(() => { const g = document.querySelector(\'[data-id=%s]\').closest(".g"), x = g.querySelector(".gsub"); return x ? x.textContent : ""; })()' % J(gid)) if gid else ''
        nest = nests[0]
        if gid and len(nests) > 1:
            ed.click(Q('[data-more=%s]' % J(gid)))
            dt.pump(0.3)
            nest = nests[1]
            dt.js('(() => { const s = document.querySelector(\'select[data-jmove=%s]\'); s.value = %s; s.dispatchEvent(new Event("change", {bubbles: true})); })()' % (J(gid), J(nest)))
            dt.pump(0.4)
        goals = ed.written()
        if not isinstance(goals, list):
            return say(name, False, 'выбрано %r · записано %r' % (want, goals))
        goals = [g for g in goals if g.get('slot') == 'jewels']
        new, kept = [g for g in goals if g['id'] not in {b['id'] for b in before}], [g for g in goals if g['id'] in {b['id'] for b in before}]
        ok = new == [{'id': gid, 'slot': 'jewels', 'place': nest, 'title': want, 'need': step}] and kept == before and said.startswith('с босса: ')
        say(name, ok, 'выбрано %r · под названием %r · гнёзд %d · записано %r · прежние (%d) %s' % (
            want, said, len(nests), new, len(before), 'как были' if kept == before else 'ИЗМЕНЕНЫ'))

    def oil_case(name):
        """Эмоция самоцвета (решение автора 2026-12-31): новый «Сапфир (Sapphire)», его «⋯», поле «Эмоция» — «завист», стрелка и Enter: в поле «Жидкая
        зависть (Liquid Envy)», под названием «эмоция: …», в файле emotion; потом первая строка списка — выбор снова у программы, и поля в файле нет."""
        ed.open('items')
        ed.click(Q('[data-smore="jewels"]'))
        dt.pump(0.3)
        nest = dt.js('document.querySelector(\'[data-add^="jewel:"]\').dataset.add')
        had = {p for p, _ in ed.names('nb')}
        ed.click(Q('[data-add=%s]' % J(nest)))
        dt.pump(0.4)
        pick = next(p for p, _ in ed.names('nb') if p not in had)
        ed.click(P(pick))
        dt.pump(0.2)
        ed.type('Сапфир (Sapphire)')
        dt.pump(0.4)
        ed.click(ed.row(pick, ed.rows(pick).index('Сапфир (Sapphire)')))
        dt.pump(0.6)
        gid = next(p.split(':', 1)[1] for p, v in ed.names('nb') if v == 'Сапфир (Sapphire)' and p not in had)
        ed.click(Q('[data-more=%s]' % J(gid)))
        dt.pump(0.3)
        oil, seen = 'em:' + gid, []

        def choose(text, down):
            ed.click(P(oil))
            dt.pump(0.3)
            ed.type(text)
            dt.pump(0.3)
            for _ in range(down):
                ed.key('ArrowDown')
            ed.key('Enter')
            dt.pump(0.5)
            goals = ed.written()
            got = next((g for g in goals if g['id'] == gid), {}) if isinstance(goals, list) else goals
            seen.append((dict(ed.names('em')).get(oil), got.get('emotion') if isinstance(got, dict) else got))
        choose('завист', 1)
        ed.click(Q('[data-more=%s]' % J(gid)))
        dt.pump(0.3)
        said = dt.js('(() => { const x = document.querySelector(\'[data-id=%s]\').closest(".g").querySelector(".gsub"); return x ? x.textContent : ""; })()' % J(gid))
        ed.click(Q('[data-more=%s]' % J(gid)))
        dt.pump(0.3)
        choose('', 0)               # первая строка списка выделена сама
        want = [('Жидкая зависть (Liquid Envy)', 'Liquid Envy'), ('', None)]
        say(name, seen == want and said == 'эмоция: Жидкая зависть (Liquid Envy)', 'в поле и в файле %r · под названием %r' % (seen, said))

    MY_ITEM, STEP = 'Короткий меч (Shortsword)', 'select[data-id=%s][data-f="need"]'

    def fill(field, text):
        """Набрать text поверх того, что стоит в поле field."""
        ed.click(field)
        dt.pump(0.2)
        dt.js('document.activeElement.select()')
        ed.type(text)
        dt.pump(0.2)

    def press_cases():
        """Первый щелчок по странице сразу после правки поля. Курсор уходит из поля уже по нажатию, и страница собиралась заново
        под нажатой кнопкой: элемент на этом месте становился другим, и браузер щелчка не засчитывал (HAND в pick.html)."""
        def case(name, tab, field, text, target, got, ready=None, prep=lambda: None, kept=True):
            """field, target, got — функции от того, что приготовил prep: поле, куда щёлкнули и что от этого стало на странице;
            kept — осталась ли после щелчка правка, которую есть чем сохранить."""
            ed.open(tab, ready=ready)
            it = prep()
            there = lambda: dt.js('(() => { try { return !!(%s); } catch (e) { return false; } })()' % got(it))      # noqa: E731
            fill(field(it), text)
            before = there()
            ed.click(target(it))
            dt.pump(0.4)
            came, lit = there(), ed.bar()[0]
            say('первый щелчок: ' + name, came and not before and lit == kept, 'вписано %r · щелчок %s · «Сохранить» %s' % (
                text, 'НЕ ВИДЕН: это есть и до него' if before else 'дошёл' if came else 'ПРОПАЛ', 'горит' if lit else 'не горит'))

        def old_item():
            return ed.named_item().split(':', 1)[1]

        def new_card():
            """Новый предмет, его карточка раскрыта: её «Удалить»."""
            pick = new_item('weapon')
            ed.click(Q('[data-more=%s]' % J(pick.split(':', 1)[1])))
            dt.pump(0.3)
            return pick.split(':', 1)[1]

        def numbers():
            ed.click(Q('#app section [data-smore]:not([data-smore="hero"])'))
            dt.pump(0.3)
            return dt.js('[...document.querySelectorAll(\'#app input[type="number"][data-f="min"]\')].map(x => x.dataset.id)')

        pick, more = (lambda gid: P('nb:' + gid)), (lambda gid: Q('[data-more=%s]' % J(gid)))     # noqa: E731
        opened = lambda gid: '!!%s' % Q('#app select[data-id=%s][data-f="from"]' % J(gid))        # noqa: E731
        case('название предмета → «⋯»', 'items', pick, 'мой меч', more, opened, prep=old_item)
        case('название предмета → вкладка', 'items', pick, 'мой меч', lambda it: Q('[data-tab="gems"]'),
             lambda it: '%s.classList.contains("on")' % Q('[data-tab="gems"]'), prep=old_item)
        # номер новой цели сменился вместе с названием: кнопка удаляет её же
        case('новый предмет → «Удалить»', 'items', pick, MY_ITEM, lambda gid: Q('[data-rm=%s]' % J(gid)),
             lambda gid: '![...document.querySelectorAll(\'[data-pick^="nb:"]\')].some(x => x.value === %s)' % J(MY_ITEM), prep=new_card, kept=False)
        case('название этапа → база защиты', 'stages', lambda it: Q('#app [data-name]'), 'мой этап',
             lambda it: '[...document.querySelectorAll("#app [data-kind]:not(.on)")].find(x => window.__kind = x.dataset.kind)',
             lambda it: '%s.classList.contains("on")' % "document.querySelector('#app [data-kind=\"' + window.__kind + '\"]')", ready='#app [data-name]')
        case('название плана → вкладка', 'build', lambda it: Q('#app [data-btitle]'), 'мой план', lambda it: Q('[data-tab="items"]'),
             lambda it: '%s.classList.contains("on")' % Q('[data-tab="items"]'), ready='#app [data-btitle]')
        case('время шага → «⋯» шага', 'route', lambda it: Q('#app input[data-pt]'), '7:30', lambda it: Q('#app [data-rmore]'),
             lambda it: Q('#app .rstep.open [data-rmore]'), ready='#app input[data-pt]')
        case('название версии → дерево атласа', 'tree', lambda it: Q('#app input[data-tname]'), 'моя версия', lambda it: Q('#app [data-tkind="atlas"]'),
             lambda it: '%s.classList.contains("on")' % Q('#app [data-tkind="atlas"]'), ready='#app input[data-tname]')

        # открытый список остаётся под рукой, и выбранное в нём — о той же цели, хотя её номер уже новый
        ed.open('items')
        gid, listed = new_item('weapon').split(':', 1)[1], 'document.querySelector("select:open")'
        fill(pick(gid), MY_ITEM)
        ed.click(Q(STEP % J(gid)))
        dt.pump(0.6)
        until('ответ проверки', 'performance.getEntriesByType("resource").some(e => e.name.includes("/api/check") && e.responseEnd > 0)')
        dt.pump(0.3)
        mine = dt.js('(() => { const s = %s; return s && [s.dataset.id, s.options[3].value, s.options[3].textContent]; })()' % listed)
        for key in ('ArrowDown', 'ArrowDown', 'ArrowDown', 'Enter'):
            ed.key(key)
        dt.pump(0.6)
        after, goals = dt.js('!!' + listed), ed.written()
        new = next((g for g in goals if g.get('title') == MY_ITEM), {}) if isinstance(goals, list) else {'не записано': goals}
        say('первый щелчок: новый предмет → список шага', bool(mine) and mine[0] != gid and not after and new.get('need') == mine[1],
            'список через 0,6 с %s · выбран шаг %r · записано %r' % ('открыт' if mine else 'ЗАКРЫТ', mine and mine[2], new))

        # курсор — там, куда щёлкнули: в конце следующего числа и в названии другого этапа
        ed.open('items')
        a, b = numbers()[:2]
        field = lambda gid: Q('#app input[data-id=%s][data-f="min"]' % J(gid))       # noqa: E731
        was = dt.js(field(b) + '.value')
        fill(field(a), '7')
        left, _, y = ed.spot(field(b))
        ed.click_at(left + 14, y)
        dt.pump(0.3)
        ed.type('9')
        dt.pump(0.2)
        now = dt.js(field(b) + '.value')
        dt.js('document.activeElement.blur()')          # «Отменить правки» нажмёт код: курсор из поля, как мышь, он не уведёт
        dt.pump(0.3)
        ed.open('stages', ready='#app [data-name]')
        names = 'document.querySelectorAll("#app [data-name]")[%d]'
        fill(names % 0, 'мой этап')
        ed.click(names % 1)
        dt.pump(0.3)
        ed.type('щ')
        dt.pump(0.2)
        second = dt.js((names % 1) + '.value')
        dt.js('document.activeElement.blur()')
        dt.pump(0.3)
        say('первый щелчок: в следующее поле', now == was + '9' and 'щ' in second, 'в числе было %r, после щелчка в его конец и «9» — %r · в названии этапа, '
            'куда щёлкнули и нажали «щ», — %r' % (was, now, second))

        # окно снова в фокусе — страница спрашивает планы и собирает шапку заново; и «Настройки», пока идёт ответ
        ed.open('items')
        dt.js('''(real => { window.__got = 0; window.fetch = (...a) => real(...a).then(r => { setTimeout(() => window.__got++, 30); return r; });
                 return 1; })(window.fetch.bind(window))''')
        wait = '''new Promise(done => { const n = window.__got;
                  const t = setInterval(() => { if (window.__got > n) { clearInterval(t); done(1); } }, 10); %s; })'''
        ed.click(Q('[data-cfg="toggle"]'), held=lambda: dt.js(wait % 'window.dispatchEvent(new Event("focus"))'))
        dt.pump(0.5)
        shown = dt.js('!!document.querySelector(".setp")')
        if shown:
            until('строки «Настроек»', '!!' + Q('[data-cfgv="time:hide"]'))
            ed.click(Q('[data-cfgv="time:hide"]'), held=lambda: dt.js(wait % 'setLoad()'))
            dt.pump(0.3)
        hidden = shown and dt.js('%s.classList.contains("on")' % Q('[data-cfgv="time:hide"]'))
        dt.js('localStorage.removeItem("timeHidden")')
        say('первый щелчок: шапка, пока программа отвечает', shown and hidden, 'вернулись в окно щелчком по «Настройки»: окно %s · выбор в нём, пока идёт '
            'ответ: %s' % ('открыто' if shown else 'НЕ ОТКРЫЛОСЬ', 'сделан' if hidden else 'ПРОПАЛ'))

        # кнопку отпустили там, где странице не видно: мышь вернулась без неё — страница собрана заново, новое название — в шапке
        ed.open('items')
        gid = old_item()
        fill(pick(gid), 'мой меч')
        _, x, y = ed.spot(more(gid))
        dt.js('window.__more = %s' % more(gid))
        ed.press_at(x, y)
        kept = dt.js('window.__more.isConnected')
        dt.call('Input.dispatchMouseEvent', type='mouseMoved', x=x + 30, y=y + 40, buttons=0)
        dt.pump(0.4)
        drawn = not dt.js('window.__more.isConnected')
        dt.call('Input.dispatchMouseEvent', type='mouseReleased', x=x + 30, y=y + 40, button='left', buttons=0, clickCount=1)
        say('первый щелчок: кнопку отпустили мимо страницы', kept and drawn, 'пока держали, страница %s · мышь вернулась без кнопки — %s' % (
            'прежняя' if kept else 'СОБРАЛАСЬ ЗАНОВО', 'собрана заново' if drawn else 'СТОИТ'))

    def cursor_cases():
        """Курсор остаётся на месте, когда страница собирается заново (CURSOR в pick.html), и нажатие, пришедшее раньше этого, —
        о своей строке (renumber). Прежде после времени шага и Tab курсора не было нигде, следующий Tab начинал с верха вкладки, а
        защита этапа, который только что переехал в ряду, доставалась соседнему."""
        here = 'document.activeElement'
        who = lambda: dt.js('(e => e === document.body ? "нигде" : e.tagName.toLowerCase() + " " + JSON.stringify(e.dataset))(%s)' % here)     # noqa: E731

        def tab_to(el, most):
            """Клавишей Tab — до элемента, не больше most нажатий."""
            for _ in range(most):
                ed.key('Tab')
                dt.pump(0.15)
                if dt.js('%s === %s' % (here, el)):
                    return True
            return False

        # время шага вписано: Tab — до его «⋯», Enter раскрывает шаг, Tab идёт дальше внутрь него
        ed.open('route', ready='#app input[data-pt]')
        sid = dt.js('document.querySelectorAll("#app input[data-pt]")[1].dataset.pt')
        more = Q('#app [data-rmore=%s]' % J(sid))
        fill(Q('#app input[data-pt=%s]' % J(sid)), '7:30')
        came = tab_to(more, 3)
        ed.key('Enter')
        dt.pump(0.3)
        stays, opened = dt.js('%s === %s' % (here, more)), dt.js('!!' + Q('#app .rstep.open [data-rmore=%s]' % J(sid)))
        ed.key('Tab')
        dt.pump(0.2)
        inside, time_ = dt.js('!!%s.closest(".rstep.open")' % here), dt.js(Q('#app input[data-pt=%s]' % J(sid)) + '.value')
        say('курсор: время шага, Tab, Enter на «⋯»', came and stays and opened and inside and time_ == '7:30',
            'до «⋯» %s · шаг %s · курсор %s · потом Tab: %s · время %s' % ('дошёл' if came else 'НЕ ДОШЁЛ', 'раскрыт' if opened else 'НЕ РАСКРЫТ',
                                                                        'на ней же' if stays else 'УШЁЛ', who(), time_))

        # поле названия открыло список, а он длиннее своего окна: Tab — сразу к следующему полю, а не в список
        ed.open('items')
        gid = ed.named_item().split(':', 1)[1]
        ed.click(P('nb:' + gid))
        dt.pump(0.3)
        long = dt.js('(l => !!l && l.scrollHeight > l.clientHeight + 9)(document.getElementById("pk-open"))')
        ed.key('Tab')
        dt.pump(0.2)
        say('курсор: Tab из названия с открытым списком', long and dt.js('%s.dataset.id === %s && %s.dataset.f !== "title"' % (here, J(gid), here)),
            'список %s · курсор: %s' % ('с прокруткой' if long else 'БЕЗ ПРОКРУТКИ', who()))

        # этапу клавишами сменили шаг начала, он уехал в ряду, и сразу нажали защиту в нём же — она записана ему, а не соседнему
        ed.open('stages', ready='#app select[data-from]')
        kinds = lambda: {s['id']: s.get('kind') for s in json.loads((ed.plan_dir / 'build.json').read_text(encoding='utf-8-sig'))['stages']}     # noqa: E731
        order = lambda: dt.js('[...document.querySelectorAll("#app .stage")].map(x => x.dataset.anchor.slice(6))')      # noqa: E731
        was, row, me = kinds(), order(), dt.js('document.querySelector("#app select[data-from]").closest(".stage").dataset.anchor.slice(6)')
        dt.js(Q('#app select[data-from]') + '.focus()')
        ed.key('End')
        card = Q('#app .stage[data-anchor=%s]' % J('stage:' + me))
        want = dt.js('[...%s.querySelectorAll("[data-kind]")].find(b => !b.classList.contains("on")).dataset.kind.split(":")[1]' % card)
        ed.click('[...%s.querySelectorAll("[data-kind]")].find(b => !b.classList.contains("on"))' % card)
        dt.pump(0.4)
        moved, goals = order(), ed.written()
        now = kinds()
        say('своя строка: этап переехал, и сразу его защита', isinstance(goals, list) and moved != row and now == dict(was, **{me: want}),
            'этапы %s → %s · защита этапа «%s» → %s · записано %r' % (row, moved, me, want, now if isinstance(goals, list) else goals))

        # «даёт герою»: стёрли число и сразу «×» той же строки — следующая остаётся
        with ed.early(hp.WATCH):
            ed.open('route', ready='#app [data-rmore]')
        rows = '[...document.querySelectorAll("#app [data-gs]")].map(s => s.value)'
        found = dt.js('''(() => { const all = q => [...document.querySelectorAll('#app ' + q)];
          for (const st of all('[data-rmore]').map(b => b.dataset.rmore)) {
            all('[data-rmore]').find(b => b.dataset.rmore === st).click();
            for (const g of all('.rstep.open [data-more]').map(b => b.dataset.more)) {
              all('[data-more]').find(b => b.dataset.more === g).click();
              if (all('[data-ga]').length) { while (all('[data-gs]').length < 3) all('[data-ga]')[0].click(); return true; }
              all('[data-more]').find(b => b.dataset.more === g).click();
            }
            all('[data-rmore]').find(b => b.dataset.rmore === st).click();
          }
          return false; })()''')
        drawn('слова фраз и статов', 'admin')       # их страница спрашивает, раскрывая карточки, и рисуется заново, когда они пришли
        three = dt.js(rows)
        ed.click(Q('#app [data-gn]'))
        dt.js('document.activeElement.select()')
        ed.key('Delete')
        dt.pump(0.2)
        ed.click(Q('#app [data-gx]'))
        dt.pump(0.4)
        left = dt.js(rows)
        say('своя строка: «даёт герою», число и «×»', found and len(three) >= 3 and left == three[1:], 'было %r · осталось %r' % (three, left))

    support = lambda: ed.skill_with_support()[1]     # noqa: E731
    skill = lambda: next(p for p, v in ed.names('ns') if v.strip())      # noqa: E731

    def new_support():
        more = ed.skill_with_support()[0]
        before = {p for p, _ in ed.names('nu')}
        ed.click(Q('[data-add=%s]' % J('support:' + more)))
        dt.pump(0.4)
        return next(p for p, _ in ed.names('nu') if p not in before)

    if only == 'lich':
        lich_cases()
        return
    if only == 'coins':
        coin_case('новая монета: строка мышью, «Сохранить»', 'mouse')
        coin_case('новая монета: стрелка и Enter, «Сохранить»', 'keys')
        return
    if only == 'jewels':
        jewel_case('самоцвет в гнезде: строка мышью, шаг, другое гнездо, «Сохранить»', 'mouse')
        jewel_case('самоцвет в гнезде: стрелка и Enter, «Сохранить»', 'keys')
        oil_case('эмоция самоцвета: стрелка и Enter, потом снова программа')
        return
    if only == 'saving':
        saving_cases()
        return
    if only == 'names':
        hand_cases()
        return
    if only == 'press':
        press_cases()
        cursor_cases()
        return
    if only == 'tree':
        tree_cases()
        french_quotes_case('по-французски: внутри кавычек всюду пробел')
        return
    if only == 'guest':
        guest_cases()
        return
    pick_case('камень поддержки: строка мышью', 'gems', support, 'mouse')
    pick_case('камень поддержки: стрелка и Enter', 'gems', support, 'keys')
    pick_case('умение: строка мышью', 'gems', skill, 'mouse')
    pick_case('умение: стрелка и Enter', 'gems', skill, 'keys')
    pick_case('предмет: строка мышью', 'items', ed.named_item, 'mouse')
    pick_case('предмет: стрелка и Enter', 'items', ed.named_item, 'keys')
    pick_case('предмет: база по запросу «посох»', 'items', ed.named_item, 'mouse', query='посох')
    group_case('предмет: группа баз игры мышью', 'mouse')
    group_case('предмет: группа баз игры стрелкой и Enter', 'keys')
    pick_case('новый камень поддержки: строка мышью', 'gems', new_support, 'mouse', new=True)
    pick_case('новый камень поддержки: стрелка и Enter', 'gems', new_support, 'keys', new=True)
    type_case('своё название и Tab', support, 'мой камень', 'Tab')
    type_case('своё название и Enter', support, 'мой камень', 'Enter')
    type_case('запрос и Esc', support, 'Средо', 'Escape', back=True)
    socket_case('стрелки гнезда и камня: порядок в записанном файле')
    skill_group_case('стрелка умения: внутри своей группы')
    auto_skill_case('умение предмета: само, стрелка записывает его в план')
    meta_case('мета-умение: «Гнёзда», проклятия первой группой, «Путы времени» в гнезде')
    unique_case('уникальный предмет: группа в выдаче, название в файле, умения сами')
    hand_cases()
    press_cases()
    cursor_cases()
    coin_case('новая монета: строка мышью, «Сохранить»', 'mouse')
    coin_case('новая монета: стрелка и Enter, «Сохранить»', 'keys')
    jewel_case('самоцвет в гнезде: строка мышью, шаг, другое гнездо, «Сохранить»', 'mouse')
    jewel_case('самоцвет в гнезде: стрелка и Enter, «Сохранить»', 'keys')
    oil_case('эмоция самоцвета: стрелка и Enter, потом снова программа')
    order_case('шаг цели по стату буквами: строка на месте')
    action_case('«Добавить период» буквами: один период')
    save_case('буквы в списке шага и сразу «Сохранить»')
    linked_skill_case('удалено умение, которым отмечалась цель шага')
    saving_cases()
    tree_cases()
    guest_cases()
    french_quotes_case('по-французски: внутри кавычек всюду пробел')
    seek_cases()
    # свойства игры — статы программы (работа «свойства игры как статы программы»)
    opened_case('(а) план открыт: «изменён» не горит')
    own_stat_case('(в) свой стат полем раздела: две строки', 'урона хаосом', 'урона от чар')
    # задание 5 работы «Возможные свойства»: свойство из трёх строк игры — одна строка, подпись под статом с «больше»
    more_case('«больше»: одна строка в выдаче, подпись, три ключа')
    cut_id_case('(г) свойство своим статом плана: его id',
                'melee_damage_+%_if_youve_dealt_projectile_attack_hit_recently', 'ближнем бою снарядами')
    lich_cases()

    # камень поддержки, которого игра не знает: замечание под ним; назван строкой выдачи — замечания нет
    ed.open('gems')
    pick = support()
    gid = pick.split(':', 1)[1]
    line = lambda: dt.js('(%s || {}).textContent || ""' % Q('[data-fnd=%s]' % J(gid)))      # noqa: E731

    def told(want):
        """Строка замечания, когда программа ответила о правке: есть в ней UNKNOWN (want) или уже нет; минуту не дождались — какая есть."""
        for _ in range(240):
            dt.pump(0.25)
            if (UNKNOWN in line()) == want:
                break
        return line()
    l0 = line()
    ed.click(P(pick))
    dt.pump(0.2)
    ed.type('Средо')
    ed.key('Tab')
    l1 = told(True)
    ed.click(P(pick))
    dt.pump(0.2)
    want, q = another(pick)
    ed.type(q)
    dt.pump(0.3)
    ed.click(ed.row(pick, ed.rows(pick).index(want)))
    l2 = told(False)
    say('камень, которого игра не знает: замечание', UNKNOWN not in l0 and UNKNOWN in l1 and UNKNOWN not in l2,
        'до %r · «Средо» и Tab: %r · выбрана строка %r: %r' % (l0, l1, want, l2))

    junk, bare = service_names(ed, {'камень поддержки': support, 'умение': skill})
    say('выдача камней без служебных записей игры', not junk and not bare,
        'служебных строк: %r%s' % (junk[:4], ' · выдача не прочитана: ' + ', '.join(bare) if bare else ''))


def main(argv=None):
    ap = argparse.ArgumentParser(description='Проверка редактора плана настоящими нажатиями')
    ap.add_argument('--port', type=int, help='порт пробного сервера (по умолчанию — первый свободный из 4771–4779)')
    ap.add_argument('--planner', default=str(HERE), help='папка planner, чей сервер и страницы проверяются')
    ap.add_argument('--project', default=str(HERE.parent), help='папка проекта: план героя, каталог, справочник')
    ap.add_argument('--out', help='куда положить пробную папку (по умолчанию — временная)')
    ap.add_argument('--keep', action='store_true', help='не удалять пробную папку')
    ap.add_argument('--plan', help='папка плана (plan.json, маршрут, билд), на копии которого идут случаи; по умолчанию — '
                                   'первый план проекта')
    ap.add_argument('--cases', choices=('all', 'lich', 'coins', 'jewels', 'names', 'press', 'saving', 'tree', 'guest'), default='all',
                    help='lich — только случаи плана как у лича (задание 3: свойство отдельно от стата, в который оно входит); '
                         'coins — только новая монета Просперо (на копии плана Убийцы: --plan); names — только названия '
                         'предметов, вписанные руками; press — только первый щелчок после правки поля и курсор; saving — только запись и '
                         'связь с программой; tree — только «Дерево» и французские кавычки; guest — только билды других '
                         'игроков: свободная вторая рука, набранное на «Умениях»')
    args = ap.parse_args(argv)

    project, planner = Path(args.project).resolve(), Path(args.planner).resolve()
    out = Path(args.out).resolve() if args.out else Path(tempfile.mkdtemp(prefix='editpages-'))
    out.mkdir(parents=True, exist_ok=True)
    if args.plan:
        # план не из проекта: его копия — единственным планом временной «папки проекта» (фильтры — вымышленные, как у плана
        # проекта; сам план только читается)
        src = Path(args.plan).resolve()
        lib = out / 'plan.src'
        if lib.exists():
            shutil.rmtree(lib)
        shutil.copytree(src, lib / 'plans' / src.name)
        pid = hp.prepare(out, *hp.base_plan(lib))
    else:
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
        ed = Editor(dt, port, plan_dir, orig, log=out / 'server.log', data=project / 'catalog' / 'data')
        run(ed, say, only=None if args.cases == 'all' else args.cases)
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
