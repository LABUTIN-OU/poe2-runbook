# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Выжимка весов «Крафта» из сохранённых страниц классов poe2db: <источники>/poe2db/<Класс>.json и SOURCE.txt — то, что
читает catalog/build.py (read_digest, build_craft).

    python -I -X utf8 catalog/poe2db_digest.py --pages ПАПКА --sources catalog/sources/<версия> [--out ПАПКА]
        [--compare ПАПКА] [--estimate ПАПКА] [--classes Wands,Staves,…] [--note «согласие: …»]
    python -I -X utf8 catalog/poe2db_digest.py --tune --sources catalog/sources/<версия>
    python -I -X utf8 catalog/poe2db_digest.py --pages ПАПКА --fetch [--yes]        — загрузка страниц

Страница — https://poe2db.tw/us/<Класс>; данные — объект скрипта страницы `new ModsView({...})`:
  baseitem.cn — класс предмета в данных игры; списки normal, essence, perfect_essence, desecrated (и другие — не берутся);
  у строки Name, Level, ModGenerationTypeID (1 — префикс P, 2 — суффикс S), ModFamilyList (группы), DropChance (вес —
  оценка poe2db, в файлах игры его нет), str (текст строки, HTML); у сущностей ещё Code (id свойства игры), reqlvl,
  Removes, IsAlloy; у очернённых — метка владыки (<владыка>_mod). С 1.0.1 (24.12.2026) Code на страницах нет: id строки
  сущности даёт таблица игры (essence_ids; ключ --essences).
Выжимка (как 19.11): slug, url, class, attr (род доспеха из имени страницы: «int» → Int, «str_int» → StrInt; нет — null),
  normal [{id, name, lvl, side, w, fams, text}], essence [{essence, slug, id, lvl, side, fams, text, req, removes, alloy}]
  — сущности и совершенные сущности вместе, desecrated [{id, name, lvl, side, w, fams, text, lord}].
Id игры у обычных и очернённых свойств страница не даёт (в 12.2026 его нет; 19.11 он был) — он ищется в mods.json той же
  папки источников по имени, уровню и стороне; при нескольких — по меткам выпадения (spawn_no строки страницы = метки
  spawn_weights свойства в mods.json), по весу (свойство без веса на этих метках не выпадает) и по тексту строки: верно
  то, о котором игра пишет то же самое теми же числами (GameText; описания игры — dat/stat_descriptions.csd.gz той же
  папки, без них — без этой сверки); затем по группам, последним — по словам id свойств игры в тексте строки; не нашёлся
  однозначно — id null, это сказано в выводе. Для сборщика каталога id выжимки — подсказка: каждую строку он сверяет с
  таблицей игры сам (catalog/build.py, build_craft).
--compare — сверка с другой выжимкой как данные: где не сходится, строка и поле (сверка с 0.5.5 покажет, что изменилось
  в весах новой версии).

--essences ФАЙЛ — таблицы игры сущностей и сплавов: выжимка раздела сайта «Свойства»
  (work/site/src/mods/game/essences-<версия>.json, её пишет work/site/tools/mods/fetch.py game --from work/dat/<версия>).
  Без ключа — файл той же версии, что папка --sources (без «-early»), если он есть. Строки сущностей, у которых страница
  не дала Code, без него остаются с id null — это сказано в выводе.

--estimate ПАПКА — оценка веса свойствам, которым poe2db своей оценки ещё не дал (estimate): на странице у них w = 1 — это
  флаг таблицы игры «бывает на предмете» (в файлах игры веса только 0 и 1), так стоят все свойства, новые в версии игры.
  С таким «весом» шанс поймать новое свойство был бы около нуля, а шансы остальных завышены. ПАПКА — выжимка прежней
  версии: вес берётся у прежнего свойства с тем же текстом строки (свойство сменило сторону или числа) — est «same»; нет
  его — у прежних свойств той же группы (fams) на той же странице (несколько — медиана по ступеням) — est «family»;
  нет и их — типичный вес той же ступени на этой странице (typical_table) — est «typical». Строка с оценкой помечена
  полем est; сколько их — в SOURCE.txt и в выводе.
  Чужие строки: страница класса показывает и свойства других классов. Чужая — та, что по таблице игры на классе страницы
  не выпадает (own_ids: mods.json и base_items.json папки --sources); из набора класса она убирается (сколько — в
  SOURCE.txt), а своя строка с флагом оценивается всегда. Нет base_items.json — чужих не определить: не убирается
  ничего, а флаг, что стоял и в прежней выжимке, не оценивается. До 16.12.2026 чужой считалась строка с флагом, у
  которой на другой странице есть оценка poe2db, — так уходили и свои строки (задание 3 работы «База знаний модификаций
  крафта»). Набор свойств страницы каталога всё равно решает таблица игры: сборщик (catalog/build.py, game_set) добавит
  то, чего на странице poe2db нет, и не возьмёт чужое.

--tune — поправить готовую выжимку папки --sources по словам GGG, без страниц. GGG называет в заметках, на сколько чаще или
  реже стало свойство, а poe2db показывает прежние веса, пока не перечитает игру. До этого вес такой строки — прежний,
  умноженный по словам GGG (таблица CHANGES, функция tune): est «ggg», рядом прежний вес (was) и его пометка (wasEst), а что
  и по каким словам — в SOURCE.txt. Новая выжимка поправляет себя сама, после --estimate. Считается всегда от прежнего веса —
  дважды не умножается; дал poe2db свойству новый вес — остаётся его число.

Загрузка: без --fetch команда ничего не качает. --fetch без --yes говорит, что откуда и куда скачает; --fetch --yes качает
по одной странице с паузой, печатает размер каждой и сумму. Запускает тот, в чьём окне автор дал согласие.
Содержимое poe2db — CC BY-NC-SA 3.0: страницы целиком в проект не кладутся, в выжимку идут только поля свойств.
Коды выхода: 0 — готово; 1 — сверка нашла расхождения или страница не разобрана; 2 — неверный вызов."""
import argparse
import hashlib
import html
import itertools
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASE_URL = 'https://poe2db.tw/us/'
ESSENCES = ROOT / 'work' / 'site' / 'src' / 'mods' / 'game'       # essences-<версия>.json — таблицы игры сущностей
PARTS = {'normal': ('normal',), 'essence': ('essence', 'perfect_essence'), 'desecrated': ('desecrated',)}
ATTRS = ('str', 'dex', 'int')
RE_TAG = re.compile(r'<[^>]+>')
RE_SPAN = re.compile(r'\((-?\d+(?:\.\d+)?)—(-?\d+(?:\.\d+)?)\)')       # промежуток чисел: «(10—20)»
RE_LORD = re.compile(r'^([a-z]+)_mod$')
RE_MARK = re.compile(r'\[(?:[^\]|]*\|)?([^\]]*)\]')         # разметка игры: [Spell|Spells] → Spells
PAUSE = 3.0


def model(text):
    """Объект ModsView страницы (dict); нет его — ValueError."""
    i = text.find('new ModsView(')
    if i < 0:
        raise ValueError('на странице нет new ModsView(')
    obj, _ = json.JSONDecoder().raw_decode(text, i + len('new ModsView('))
    if not isinstance(obj, dict) or not isinstance(obj.get('baseitem'), dict):
        raise ValueError('ModsView без baseitem')
    return obj


def plain(value):
    """Текст строки страницы без разметки: теги убираются (перенос строки — тоже, как в выжимке 19.11)."""
    return html.unescape(RE_TAG.sub('', value or '')).strip()


def in_order(text):
    """Промежутки чисел строки — от меньшего к большему: «(10—20)% reduced Cast Speed», «(-300—-200) to Accuracy Rating».
    Так poe2db писал их до 1.0.1; с 1.0.1 (24.12.2026) строка с отрицательным числом игры стоит на странице наоборот —
    «(20—10)% reduced»: по тексту она тогда не сходилась со своим же свойством (GameText.says)."""
    return RE_SPAN.sub(lambda m: '(%s—%s)' % tuple(sorted(m.groups(), key=float)), text)


def side(row):
    return {'1': 'P', '2': 'S'}.get(str(row.get('ModGenerationTypeID')))


def num(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def attr_of(slug):
    """Род доспеха из имени страницы: Body_Armours_str_int -> StrInt; нет — None."""
    parts = slug.split('_')
    tail = []
    while parts and parts[-1].lower() in ATTRS:
        tail.insert(0, parts.pop().lower())
    return ''.join(p.capitalize() for p in tail) or None


def mod_index(mods):
    """(имя, уровень, сторона) -> [id] среди свойств предметов (как build_craft)."""
    out = {}
    for mid, m in (mods or {}).items():
        if isinstance(m, dict) and m.get('domain') in ('item', 'desecrated') and m.get('generation_type') in ('prefix', 'suffix'):
            out.setdefault((m.get('name'), m.get('required_level'), m['generation_type'][0].upper()), []).append(mid)
    return out


def words(text):
    return set(re.findall(r'[a-z]+', (text or '').lower()))


# --- строка страницы и свойство игры: о нём ли она --------------------------------------------------------------------

RE_SIGNED = re.compile(r'-?\d+(?:\.\d+)?')


def item_tools():
    """catalog/dat_items.py — чтец описаний игры: read_descriptions, describe (строка свойства с числами)."""
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import dat_items
    return dat_items


def descriptions(sources):
    """Описания свойств игры папки источников (dat/stat_descriptions.csd.gz) — для GameText; файла нет — {}."""
    path = Path(sources) / 'dat' / 'stat_descriptions.csd.gz' if sources else None
    return item_tools().read_descriptions(path) if path and path.is_file() else {}


def ranged(lo, hi):
    """Строка игры при наименьшем и наибольшем числе — одной строкой, как пишет страница: «43% more» и «49% more» →
    «(43—49)% more». Слова у них разные — None."""
    if RE_SIGNED.sub('#', lo) != RE_SIGNED.sub('#', hi):
        return None
    pairs = zip(RE_SIGNED.findall(lo), RE_SIGNED.findall(hi))

    def one(_found):
        a, b = sorted(next(pairs), key=lambda v: abs(float(v)))
        return a if a == b else '(%s—%s)' % (a, b)
    return RE_SIGNED.sub(one, lo)


def squeezed(text):
    """Текст для сверки: без разметки игры, пробелов и плюсов. Страница склеивает строки одного свойства без пробела."""
    return re.sub(r'[\s+]+', '', RE_MARK.sub(r'\1', text or ''))


def made_of(text, lines):
    """Складывается ли text из строк lines — по одному написанию от каждой, в любом порядке."""
    if not lines:
        return not text
    return any(text.startswith(form) and made_of(text[len(form):], lines[:i] + lines[i + 1:])
               for i, forms in enumerate(lines) for form in forms)


class GameText:
    """Что игра пишет о своём свойстве — для сверки со строкой страницы. Страница называет строку именем, уровнем и
    стороной, а они те же и у прежнего свойства, оставленного в таблице игры без выпадения, и у соседнего: id по ним —
    подсказка. Верно то свойство, о котором игра пишет то же самое теми же числами. 1.0: «на (43—49)% больше урона чар,
    стоящих здоровья» жезла стояло с id прежнего «(74—89)% увеличение…», которого игра уже не даёт; у щитов «длительность
    ослабления» — с id соседней «силы ослабления» (22.12.2026).
    mods — mods.json, descs — описания игры (descriptions); описаний нет — сверять не с чем (says — None)."""

    def __init__(self, mods, descs):
        self.mods, self.descs, self.memo = mods, descs, {}

    def lines(self, mid):
        """Строки свойства: [[написание]] — первое то, что пишет сама игра при его числах, за ним прочие написания того же
        описания с теми же числами (страница пишет «+1 Cooldown Uses», игра — «+1 Cooldown Use»). Строки, которой игра на
        вещи не показывает, здесь нет. None — обработчик числа не знаком: строку не написать."""
        if mid not in self.memo:
            self.memo[mid] = self._lines((self.mods.get(mid) or {}).get('stats') or ())
        return self.memo[mid]

    def _lines(self, stats):
        describe = item_tools().describe
        val = {s.get('id'): (s.get('min') or 0, s.get('max') or 0) for s in stats}
        out, done = [], set()
        for sid in val:
            blocks = self.descs.get(sid) or ()
            if sid in done or not blocks:
                continue
            ids, variants = max([b for b in blocks if set(b[0]) <= set(val)] or blocks, key=lambda b: len(b[0]))
            done.update(ids)
            ends = [[val.get(i, (0, 0))[n] for i in ids] for n in (0, 1)]
            told = [describe((ids, variants), v) for v in ends]
            if None in told:
                return None
            if not any(told):
                continue
            forms = [ranged(*told)]
            for v in variants:
                pair = [describe((ids, [dict(v, conds=[])]), x) for x in ends]
                forms.append(ranged(*pair) if all(pair) else None)
            out.append([' '.join(RE_MARK.sub(r'\1', f).split()) for f in dict.fromkeys(forms) if f])
        return out

    def says(self, mid, text):
        """О свойстве ли mid строка страницы text: игра пишет те же слова и те же числа — True, другое — False. None —
        сказать нельзя: нет текста, описаний игры или обработчик числа не знаком."""
        lines = self.lines(mid) if text and self.descs else None
        return None if lines is None else made_of(squeezed(text), [[squeezed(f) for f in forms] for forms in lines])

    def counts(self, mid, text):
        """Те же ли числа у строки страницы text, что пишет игра о свойстве mid, — без слов: сущности страница пишет одну
        строку на все её исходы («to Strength, Dexterity or Intelligence» — у каждого из трёх). None — как у says."""
        lines = self.lines(mid) if text and self.descs else None
        return None if lines is None else any(
            sorted(RE_SIGNED.findall(text)) == sorted(x for form in pick for x in RE_SIGNED.findall(form))
            for pick in itertools.product(*lines))

    def said(self, mid):
        """Как пишет свойство сама игра — для замечаний."""
        lines = self.lines(mid)
        return 'строка не прочитана: обработчик числа не знаком' if lines is None else \
            ' / '.join(forms[0] for forms in lines if forms) or 'строки нет'


def find_id(index, mods, name, lvl, sd, fams, spawn=None, text=None, game=None):
    """Id игры по имени, уровню и стороне; при нескольких — по меткам выпадения (spawn_no строки страницы = метки
    spawn_weights свойства в mods.json) и весу на них, по тексту строки (game — GameText: игра пишет о свойстве то же
    самое), затем по группам (сначала все те же, потом хоть одна общая), последним — по словам: у какого кандидата доля
    общих слов id его свойств игры и текста строки (от всех их слов) больше — только явный победитель. (id или None,
    сколько кандидатов осталось)."""
    cands = index.get((name, lvl, sd)) or []
    if len(cands) > 1 and spawn:
        tags = set(spawn)
        same = [c for c in cands if {s.get('tag') for s in (mods.get(c) or {}).get('spawn_weights') or []} == tags]
        cands = same or cands
    if len(cands) > 1 and spawn:
        # Страница показывает то, что на классе выпадает. Кандидат, у которого ни на одной метке строки нет веса, — прежнее
        # свойство, оставленное в таблице игры без выпадения (1.0: «увеличение урона от чар» жезла и посоха — имя, уровень,
        # сторона, метки и группа те же, что у нового «больше урона от чар», веса 0; по словам текста выигрывало прежнее,
        # и строка получала id и числа свойства, которого в игре нет). До 22.12.2026 так судились только обычные свойства,
        # а у очернённых правила не было: пять строк фокуса, посоха и жезла получили id прежних свойств.
        tags = set(spawn)
        drops = [c for c in cands if any(s.get('weight') and s.get('tag') in tags
                                         for s in (mods.get(c) or {}).get('spawn_weights') or [])]
        cands = drops or cands
    if len(cands) > 1 and game is not None:
        cands = [c for c in cands if game.says(c, text)] or cands
    if len(cands) > 1 and fams:
        exact =[c for c in cands if set((mods.get(c) or {}).get('groups') or ()) == set(fams)]
        cands = exact if len(exact) == 1 else cands
    if len(cands) > 1 and fams:
        near = [c for c in cands if set(fams) & set((mods.get(c) or {}).get('groups') or ())]
        cands = near or cands
    if len(cands) > 1 and text:
        said = words(text)
        stat = lambda c: words(' '.join(s.get('id') or '' for s in (mods.get(c) or {}).get('stats') or []))  # noqa: E731
        score = sorted(((len(said & stat(c)) / float(len(said | stat(c)) or 1), c) for c in cands), reverse=True)
        if score[0][0] > score[1][0]:
            cands = [score[0][1]]
    return (cands[0] if len(cands) == 1 else None), len(cands)


def essence_mods(table):
    """Что дают сущности и сплавы по таблицам игры: (название, Id класса предметов) -> [id свойства] — Mod и исходы
    (OutcomeMods) строк EssenceMods, в их порядке. table — выжимка раздела сайта «Свойства» (essences-<версия>.json);
    None — {}."""
    if not table:
        return {}
    names, out = [e['BaseItemType']['Name'] for e in table['Essences']], {}
    for r in table['EssenceMods']:
        ids = [m for m in [r['Mod']] + list(r['OutcomeMods'] or ()) if m]
        for cls in table['EssenceTargetItemCategories'][r['TargetItemCategory']]['ItemClasses']:
            have = out.setdefault((names[r['Essence']], cls), [])
            have += [m for m in ids if m not in have]
    return out


def essence_ids(rows, cls, mods, table):
    """Id игры строкам сущностей, у которых страница его не дала (id — None): свойства этой сущности на классе cls по таблице
    игры (table — essence_mods) той же стороны и того же уровня. Их столько же, сколько строк у сущности, — по порядку:
    страница пишет исходы в порядке таблицы («Lesser Essence of Enhancement» — шесть строк одной группы); иначе — те, чьи
    группы те же. Не сошлось число — id остаётся None. Проверено на 48 страницах 1.0.0, где Code ещё был: 2351 строка из
    2351. Строки меняются на месте; ответ — сколько id найдено."""
    groups, found = {}, 0
    for r in rows:
        if r['id'] is None:
            groups.setdefault((r['essence'], r['side'], r['lvl'], tuple(r['fams'])), []).append(r)
    for (name, sd, lvl, fams), mine in groups.items():
        cands = [m for m in table.get((name, cls)) or () if (mods.get(m) or {}).get('required_level') == lvl
                 and ((mods.get(m) or {}).get('generation_type') or '')[:1].upper() == sd]
        if len(cands) != len(mine):
            cands = [m for m in cands if set(mods[m].get('groups') or ()) == set(fams)]
        if len(cands) == len(mine):
            for r, m in zip(mine, cands):
                r['id'], found = m, found + 1
    return found


def digest(slug, text, mods=None, descs=None, essences=None):
    """Выжимка одной страницы: (запись, {normal, essence, desecrated, ids, lost: [(часть, имя, уровень, кандидатов)]}).
    descs — описания игры (descriptions): id строки ищется и по её тексту (find_id). essences — таблица игры сущностей
    (essence_mods): id строк, у которых страница его не дала (essence_ids)."""
    obj = model(text)
    index, game = mod_index(mods), GameText(mods, descs) if mods and descs else None
    out = {'slug': slug, 'url': BASE_URL + slug, 'class': obj['baseitem'].get('cn'), 'attr': attr_of(slug)}
    info = {'ids': 0, 'lost': [], 'noCode': 0}
    for name in ('normal', 'essence', 'desecrated'):
        rows = []
        for part in PARTS[name]:
            for r in obj.get(part) or []:
                if not isinstance(r, dict):
                    continue
                lvl, sd, fams = num(r.get('Level')), side(r), [f for f in r.get('ModFamilyList') or [] if isinstance(f, str)]
                if name == 'essence':
                    link = r.get('Name') or ''
                    href = re.search(r'href="([^"]+)"', link)
                    rows.append({'essence': plain(link), 'slug': href.group(1) if href else None, 'id': r.get('Code'),
                                 'lvl': lvl, 'side': sd, 'fams': fams, 'text': in_order(plain(r.get('str'))),
                                 'req': num(r.get('reqlvl')), 'removes': bool(r.get('Removes')),
                                 'alloy': bool(r.get('IsAlloy'))})
                    continue
                label, line = plain(r.get('Name')), in_order(plain(r.get('str')))
                mid, n = find_id(index, mods or {}, label, lvl, sd, fams, r.get('spawn_no'), line,
                                 game) if mods else (None, 0)
                if mid:
                    info['ids'] += 1
                else:
                    info['lost'].append((name, label, lvl, n))
                row = {'id': mid, 'name': label, 'lvl': lvl, 'side': sd, 'w': num(r.get('DropChance')), 'fams': fams,
                       'text': line}
                if name == 'desecrated':
                    tags = list(r.get('spawn_no') or []) + list(r.get('fossil_no') or [])
                    lord = next((m.group(1) for m in map(RE_LORD.match, tags) if m and m.group(1) != 'unveiled'), None)
                    row['lord'] = lord
                rows.append(row)
        if name == 'essence':
            essence_ids(rows, out['class'], mods or {}, essences or {})
            info['noCode'] = sum(1 for r in rows if r['id'] is None)
        out[name] = rows
        info[name] = len(rows)
    return out, info


NO_ESTIMATE = 1            # w строки, которой poe2db своей оценки не дал: флаг таблицы игры, а не вес
RE_NUMBER = re.compile(r'\(?\d+(?:\.\d+)?(?:—\d+(?:\.\d+)?)?\)?')


def line_shape(text):
    """Текст строки свойства без чисел: «(20—23)% more Spell Damage» и «(52—57)% more Spell Damage» — одно свойство."""
    return RE_NUMBER.sub('#', text or '')


def _median(values):
    values = sorted(values)
    return values[len(values) // 2] if values else None


TUNED = 'ggg'              # est строки, чей вес — прежний, умноженный по словам GGG (tune)
# Частота, которую сменила GGG, а poe2db ещё не перечитал: since — с какой версии игры; pages — страницы весов; fams — группы
# свойств; by — во сколько раз чаще; was — вес poe2db до изменения, один у всех ступеней (None: своего веса poe2db не давал);
# said — что сказано в заметках GGG к этой версии. К строке подходит одна запись: сменит GGG её частоту ещё раз — правится она.
CHANGES = (
    {'since': '1.0.1', 'pages': ('Rings', 'Amulets'), 'fams': ('IncreasedCastSpeed',), 'by': 1.25, 'was': None,
     'said': 'скорость сотворения чар на кольцах и амулетах — чаще на 25%'},
    {'since': '1.0.1', 'pages': ('Rings',), 'by': 1.5, 'was': 500,
     'fams': ('FireDamagePercentage', 'ColdDamagePercentage', 'LightningDamagePercentage', 'IncreasedChaosDamage'),
     'said': 'увеличение урона огнём, холодом, молнией и хаосом на кольцах — чаще примерно на 50%'},
    {'since': '1.0.1', 'pages': ('Rings', 'Amulets'), 'fams': ('LifeRegeneration',), 'by': 0.8, 'was': 1000,
     'said': 'регенерация здоровья на кольцах и амулетах — реже на 20%'})


def untuned(r):
    """Строка без поправки частоты (tune): вес и пометка est — какими их дали страница poe2db и оценка выжимки. Поправки на
    строке нет — она сама."""
    if r.get('est') != TUNED:
        return r
    out = {k: v for k, v in r.items() if k not in ('est', 'was', 'wasEst')}
    out['w'] = r['was']
    if r.get('wasEst'):
        out['est'] = r['wasEst']
    return out


def rated(r):
    """Вес строки — оценка poe2db: число больше флага 1 и не оценка выжимки (est). Поправка частоты (tune) этого не меняет:
    решает строка до неё — своим весом её считают через untuned."""
    r = untuned(r)
    return isinstance(r.get('w'), (int, float)) and r['w'] > NO_ESTIMATE and not r.get('est')


def typical_table(rows, key=None):
    """Типичный вес ступени на странице — оценка «typical» свойству, которому poe2db своей оценки не дал (estimate; ею же
    сборщик каталога оценивает ступень, которую добавил из таблицы игры, — catalog/build.py game_set). Строки свойств
    страницы — по key (по умолчанию группы и текст строки без чисел), ступени строки — по уровню; медиана весов poe2db
    (rated) на той же ступени той же стороны; ступени глубже известных — медиана самой глубокой известной; нет и её —
    медиана всех весов стороны. Поправка частоты (tune) в счёт не идёт: она о своих свойствах, а не об остальных.
    -> функция (сторона, ступень с 0) -> вес или None."""
    rows = [untuned(r) for r in rows]
    key = key or (lambda r: (tuple(r.get('fams') or ()), line_shape(r.get('text'))))
    groups, by_rank = {}, {}
    for r in rows:
        if rated(r):
            groups.setdefault((r.get('side'),) + tuple(key(r)), []).append(r)
    for (sd, *_), group in groups.items():
        for i, r in enumerate(sorted(group, key=lambda r: (r.get('lvl') or 0))):
            by_rank.setdefault((sd, i), []).append(r['w'])
    side_all = {sd: _median([r['w'] for r in rows if r.get('side') == sd and rated(r)]) for sd in 'PS'}

    def weight(sd, i):
        return _median(by_rank.get((sd, i)) or by_rank.get((sd, max([k[1] for k in by_rank if k[0] == sd] or [0]))) or []) \
            or side_all.get(sd)
    return weight


def kind_tag(attr):
    """Метка рода доспеха по роду страницы (attr_of): StrInt -> str_int_armour; рода нет — None."""
    parts = re.findall(r'[A-Z][a-z]*', attr or '')
    return '_'.join(p.lower() for p in parts) + '_armour' if parts else None


def spawns(mod, tags):
    """Выпадает ли свойство (запись mods.json) на базе с метками tags: решает первая метка его списка выпадения
    (spawn_weights), что есть у базы, — вес больше нуля (то же правило, что planner/gamedata.fits)."""
    have = set(tags or ())
    for s in (mod or {}).get('spawn_weights') or ():
        if s.get('tag') in have:
            return (s.get('weight') or 0) > 0
    return False


def own_ids(rec, mods, items):
    """Что по таблице игры выпадает на классе страницы: {id} обычных свойств (mods.json: домен item, префикс или суффикс,
    не только сущностей), что выпадают (spawns) хотя бы на одной выпущенной базе класса страницы (base_items.json:
    item_class, у доспеха — и метка рода, kind_tag). Падает ли база обычным предметом, выжимка не судит — это решает
    сборщик каталога (catalog/build.py, game_set: базы с признаком n); здесь лишняя база не отнимает своё. Класса или его
    баз в таблице нет — None: чужих не определить."""
    cls, kind = (rec or {}).get('class'), kind_tag((rec or {}).get('attr'))
    tagsets = {frozenset(b.get('tags') or ()) for b in (items or {}).values()
               if isinstance(b, dict) and cls and b.get('item_class') == cls and b.get('domain') == 'item'
               and b.get('release_state') != 'unreleased' and (kind is None or kind in (b.get('tags') or ()))}
    if not tagsets:
        return None
    return {mid for mid, m in (mods or {}).items() if isinstance(m, dict) and m.get('domain') == 'item'
            and m.get('generation_type') in ('prefix', 'suffix') and not m.get('is_essence_only')
            and any(spawns(m, t) for t in tagsets)}


def estimate(pages, old, own=None):
    """Оценка веса свойствам без оценки poe2db (см. --estimate). pages и old — {страница: выжимка}; правит pages на месте.
    Веса old — до поправки частоты (untuned): иначе она пришла бы и с прежним весом, и ещё раз сама (tune).
    own — {страница: {id}}: что по таблице игры выпадает на классе страницы (own_ids); у страницы, о которой own молчит
    (own нет, страницы в нём нет или там None), чужих строк не определить.
    -> {страница: {same, family, typical[, foreign[, foreignRated]]}} — сколько строк чем оценено, сколько чужих строк
    убрано и сколько из них с оценкой poe2db (такая строка — повод сверить выжимку с таблицей игры)."""
    report = {}
    for slug, rec in sorted(pages.items()):
        rows = rec.get('normal') or []
        before = [untuned(r) for r in (old.get(slug) or {}).get('normal') or ()]
        mine = (own or {}).get(slug)
        if mine is not None:
            # Чужие строки: страница класса показывает и свойства других классов (на странице колец — «Flammability
            # Magnitude» жезлов и посохов). Чужая — та, что по таблице игры на классе не выпадает; строку без id игры не
            # судим. До 16.12.2026 чужой считалась строка с флагом, у которой на другой странице есть оценка poe2db, — так
            # уходили и свои: шанс критического удара перчаток (оценка — у шлемов и амулетов), перезарядка энергощита
            # нательных доспехов (оценка — у шлемов, перчаток, сапог, фокусов).
            foreign = [r for r in rows if r.get('id') and r['id'] not in mine]
            if foreign:
                rec['normal'] = rows = [r for r in rows if not (r.get('id') and r['id'] not in mine)]
                count = report.setdefault(slug, {'same': 0, 'family': 0, 'typical': 0})
                count['foreign'] = len(foreign)
                if any(rated(r) for r in foreign):
                    count['foreignRated'] = sum(1 for r in foreign if rated(r))
            # своя строка с флагом — без оценки poe2db: оценивается, даже если флаг стоял и в прежней выжимке (свойство
            # новое для класса: перезарядка энергощита на нательном доспехе в 0.5 не выпадала, а в 1.0 выпадает)
            todo = [r for r in rows if r.get('w') == NO_ESTIMATE]
        else:
            # таблицы игры нет: флаг, что стоял и в прежней выжимке, — скорее строка другого класса; не оценивается
            was_flag = {r.get('id') for r in before if r.get('w') == NO_ESTIMATE}
            todo = [r for r in rows if r.get('w') == NO_ESTIMATE and r.get('id') not in was_flag]
        if not todo:
            continue
        key = lambda r: (tuple(r.get('fams') or ()), line_shape(r.get('text')))       # noqa: E731
        ranked = lambda group: sorted(group, key=lambda r: (r.get('lvl') or 0))       # noqa: E731
        old_by_shape, old_by_fams = {}, {}
        for r in before:
            if isinstance(r.get('w'), (int, float)) and r['w'] > NO_ESTIMATE:
                old_by_shape.setdefault(line_shape(r.get('text')), []).append(r)
                old_by_fams.setdefault(tuple(r.get('fams') or ()), {}).setdefault(line_shape(r.get('text')), []).append(r)
        # типичный вес ступени: медиана по известным свойствам той же стороны этой страницы
        typical = typical_table(rows, key)
        new_groups = {}
        for r in todo:
            new_groups.setdefault(key(r), []).append(r)
        count = report.setdefault(slug, {'same': 0, 'family': 0, 'typical': 0})
        for (fams, shp), group in new_groups.items():
            group = ranked(group)
            src, how = None, None
            if old_by_shape.get(shp):
                src, how = ranked(old_by_shape[shp]), 'same'
            elif fams and old_by_fams.get(fams):
                # прежние свойства той же группы: одно — его веса по ступеням; несколько (уровень камней чар огня,
                # холода, хаоса…) — медиана их весов на каждой ступени
                kin = [ranked(g) for g in old_by_fams[fams].values()]
                depth = max(len(g) for g in kin)
                src = [{'lvl': None, 'w': _median([g[i]['w'] for g in kin if i < len(g)])} for i in range(depth)]
                how = 'family'
            for i, r in enumerate(group):
                w = None
                if src:
                    exact = [x['w'] for x in src if x.get('lvl') == r.get('lvl')] if how == 'same' else []
                    w = exact[0] if exact else src[min(i, len(src) - 1)]['w']
                    r['est'] = how
                else:
                    w = typical(r.get('side'), i)
                    r['est'] = 'typical'
                if w is None:
                    r.pop('est', None)
                    continue
                r['w'] = w
                count[r['est']] += 1
    return report


def tune(pages, version):
    """Поправка частоты по словам GGG (CHANGES, см. --tune) — последней, после оценок (estimate); правит pages ({страница:
    выжимка}) на месте. Вес строки = вес до поправки × by (целое), est — TUNED, прежний вес и его пометка — was и wasEst.
    Считается всегда от веса до поправки: повтор ничего не меняет. Показывает страница хоть у одной строки записи не тот вес
    poe2db, что был до изменения (was), — poe2db игру перечитал: остаются его числа. Строка с флагом вместо веса (её ничем не
    оценили) не поправляется: умножать нечего.
    version — версия игры выжимки (имя папки источников); старше записи (since) — запись не о ней.
    -> [{change — запись, page, rows — сколько строк поправлено, flags — сколько осталось с флагом, fresh — у poe2db уже новые
    веса}] — по страницам записи, где её свойства есть."""
    out = []
    for change in CHANGES:
        if version_key(version) < version_key(change['since']):
            continue
        for slug in change['pages']:
            rows = [r for r in (pages.get(slug) or {}).get('normal') or () if set(r.get('fams') or ()) & set(change['fams'])]
            if not rows:
                continue
            fresh = any(untuned(r)['w'] != change['was'] for r in rows if rated(r))
            done = {'change': change, 'page': slug, 'rows': 0, 'flags': 0, 'fresh': fresh}
            out.append(done)
            for r in () if fresh else rows:
                w, est = untuned(r).get('w') or 0, untuned(r).get('est')
                if w <= NO_ESTIMATE:
                    done['flags'] += 1
                    continue
                r.update(w=int(round(w * change['by'])), est=TUNED, was=w)
                if est:
                    r['wasEst'] = est
                done['rows'] += 1
    return out


TUNED_HEAD = 'ЧАСТОТА ПО СЛОВАМ GGG:'                       # запись о поправке в SOURCE.txt: строка сверху
TUNED_TAIL = '; частота поправлена по словам GGG у %d'      # и хвост строки файла


def tuned_head(report):
    """Строка SOURCE.txt о поправке частоты (report — ответ tune); поправлять было нечего — None."""
    done = [x for x in report if x['rows']]
    said = []
    for change in CHANGES:
        mine = ['%s: %d' % (x['page'], x['rows']) for x in done if x['change'] is change]
        if mine:
            said.append('%s: ×%g, группы %s (%s)' % (change['said'], change['by'], ', '.join(change['fams']), ', '.join(mine)))
    if not said:
        return None
    return ('%s у %d строк вес (w) — прежний, умноженный по словам GGG (поле est: %s; прежний вес — was, а его пометка, если он '
            'сам был оценкой, — wasEst): заметки GGG к игре %s называют новую частоту, а poe2db её ещё не показывает. Что '
            'сменилось: %s. Новая выжимка считает поправку заново от веса poe2db, а даст poe2db новые веса — возьмёт их '
            '(catalog/poe2db_digest.py: CHANGES, tune).' % (
                TUNED_HEAD, sum(x['rows'] for x in done), TUNED, ', '.join(sorted({x['change']['since'] for x in done})),
                '; '.join(said)))


def say_tuned(report):
    """Вывод поправки частоты: что поправлено, где у poe2db уже новые веса, где умножать нечего."""
    for x in report:
        print('частота по словам GGG, %s: %s: %s%s' % (
            x['page'], x['change']['said'], 'у poe2db уже новые веса, остаются они' if x['fresh'] else '×%g у %d строк' % (
                x['change']['by'], x['rows']),
            '; у %d вместо веса флаг — умножать нечего, нужна оценка (--estimate)' % x['flags'] if x['flags'] else ''))


def tune_ready(folder, version):
    """Поправка частоты в готовой выжимке folder (<источники>/poe2db), без страниц: поправленные файлы и их строки в SOURCE.txt
    (байты, SHA-256, сколько строк поправлено) и запись о поправке там же. -> отчёт tune."""
    folder = Path(folder)
    slugs = sorted({p for c in CHANGES for p in c['pages'] if (folder / ('%s.json' % p)).is_file()})
    pages = {p: json.loads((folder / ('%s.json' % p)).read_text(encoding='utf-8')) for p in slugs}
    report = tune(pages, version)
    with open(folder / 'SOURCE.txt', encoding='utf-8', newline='') as f:
        text = f.read()
    end = '\r\n' if '\r\n' in text else '\n'
    lines = text.split(end)
    head = tuned_head(report)
    lines = [x for x in lines if not x.startswith(TUNED_HEAD)]
    if head:
        # за строкой об оценке этого инструмента, а нет её — перед первой пустой строкой: дальше идут файлы
        at = next((i + 1 for i, x in enumerate(lines) if x.startswith('ВНИМАНИЕ:')), lines.index(''))
        lines.insert(at, head)
    for p in slugs:
        n = sum(x['rows'] for x in report if x['page'] == p)
        body = dumps(pages[p]).encode('utf-8')
        at = lines.index('%s.json' % p) + 1
        said = re.sub(re.escape(TUNED_TAIL).replace('%d', r'\d+'), '', lines[at])
        said = re.sub(r'выжимка \d+ байт, SHA-256 [0-9a-f]{64}', lambda m: 'выжимка %d байт, SHA-256 %s' % (
            len(body), hashlib.sha256(body).hexdigest()), said)
        lines[at] = said + (TUNED_TAIL % n if n else '')
        (folder / ('%s.json' % p)).write_bytes(body)
    with open(folder / 'SOURCE.txt', 'w', encoding='utf-8', newline='') as f:
        f.write(end.join(lines))
    return report


def dumps(rec):
    """Файл выжимки — как 19.11: json с переводом строки после каждого элемента, без отступов и без перевода в конце."""
    return json.dumps(rec, ensure_ascii=False, indent=0)


def compare(mine, theirs, slug):
    """Расхождения двух выжимок одной страницы как данных: [строка]."""
    out = []
    for key in ('slug', 'url', 'class', 'attr'):
        if mine.get(key) != theirs.get(key):
            out.append('%s: %s — было %r, стало %r' % (slug, key, theirs.get(key), mine.get(key)))
    for part in ('normal', 'essence', 'desecrated'):
        a, b = theirs.get(part) or [], mine.get(part) or []
        if len(a) != len(b):
            out.append('%s: %s — строк было %d, стало %d' % (slug, part, len(a), len(b)))
        for n, (x, y) in enumerate(zip(a, b)):
            for key in sorted(set(x) | set(y)):
                if x.get(key) != y.get(key):
                    out.append('%s: %s[%d] «%s» %s — было %r, стало %r' % (
                        slug, part, n, x.get('name') or x.get('essence'), key, x.get(key), y.get(key)))
    return out


def fetch(classes, pages, yes, pause=PAUSE, say=print, get=None):
    """Страницы классов poe2db в папку pages: по одной, с паузой. Без yes — только что и откуда. Ответ — байт всего."""
    get = get or (lambda url: urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'generic-reader/1.0'}),
                                                     timeout=120).read())
    if not yes:
        say('Скачаю %d страниц poe2db (%s…) в %s — по одной, пауза %g с. Скачать: --fetch --yes' % (
            len(classes), BASE_URL, pages, pause))
        for c in classes:
            say('  %s%s' % (BASE_URL, c))
        return 0
    Path(pages).mkdir(parents=True, exist_ok=True)
    total = 0
    for n, c in enumerate(classes):
        if n:
            time.sleep(pause)
        body = get(BASE_URL + c)
        (Path(pages) / ('%s.html' % c)).write_bytes(body)
        total += len(body)
        say('  %s — %d байт (всего %d байт, %.1f МБ)' % (c, len(body), total, total / 1e6))
    say('Скачано страниц: %d, %d байт' % (len(classes), total))
    return total


def version_key(name):
    return [int(x) for x in re.findall(r'\d+', name)]


def known_classes(sources=None, base=ROOT / 'catalog' / 'sources'):
    """Какие классы качать и разбирать по умолчанию: страницы выжимки папки sources, а нет её — самой новой выжимки
    среди папок источников (в день выхода у новой версии выжимки ещё нет)."""
    roots = [Path(sources) / 'poe2db'] if sources else []
    if Path(base).is_dir():
        roots += [d / 'poe2db' for d in sorted(Path(base).iterdir(), key=lambda d: version_key(d.name), reverse=True)]
    for root in roots:
        names = sorted(p.stem for p in root.glob('*.json')) if root.is_dir() else []
        if names:
            return names
    return []


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--pages', help='папка страниц <Класс>.html (вне проекта)')
    ap.add_argument('--sources', help='папка источников версии (catalog/sources/<версия>): её mods.json — id свойств')
    ap.add_argument('--out', help='куда писать выжимку (по умолчанию <sources>/poe2db)')
    ap.add_argument('--compare', help='папка другой выжимки — сверка как данных')
    ap.add_argument('--essences', help='таблицы игры сущностей (essences-<версия>.json раздела сайта «Свойства»): id строк, '
                    'у которых страница его не дала (по умолчанию — файл версии папки --sources)')
    ap.add_argument('--estimate', help='папка выжимки прежней версии: по ней — оценка веса свойствам без оценки poe2db')
    ap.add_argument('--tune', action='store_true', help='поправить частоту в готовой выжимке папки --sources по словам GGG '
                    '(CHANGES), без страниц')
    ap.add_argument('--classes', help='страницы через запятую (по умолчанию — как в прежней выжимке или в --pages)')
    ap.add_argument('--note', help='строка в SOURCE.txt: чьё согласие и когда')
    ap.add_argument('--fetch', action='store_true', help='скачать страницы (без --yes — только сказать что)')
    ap.add_argument('--yes', action='store_true', help='с --fetch: качать')
    args = ap.parse_args(argv)
    if args.tune:
        if not args.sources or args.pages:
            ap.error('--tune — одна, с --sources: она правит готовую выжимку без страниц')
        report = tune_ready(Path(args.sources) / 'poe2db', Path(args.sources).name)
        say_tuned(report)
        print('Поправлено строк: %d' % sum(x['rows'] for x in report))
        return 0
    if not args.pages:
        ap.error('нужна --pages (папка страниц) или --tune')
    pages = Path(args.pages)
    classes = [c for c in (args.classes or '').split(',') if c] or known_classes(args.sources) \
        or sorted(p.stem for p in pages.glob('*.html'))
    if args.fetch:
        fetch(classes, pages, args.yes)
        return 0
    if not args.sources:
        print('нужна --sources (папка источников версии: mods.json — id свойств, туда же ляжет выжимка)')
        return 2
    try:
        mods = json.loads((Path(args.sources) / 'mods.json').read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        print('mods.json не читается (%s): id свойств останутся пустыми' % e)
        mods = None
    descs = descriptions(args.sources) if mods else {}
    if mods and not descs:
        print('описаний игры (dat/stat_descriptions.csd.gz) в %s нет: id свойств ищутся без сверки с текстом игры' % args.sources)
    version = Path(args.sources).name
    tables = Path(args.essences) if args.essences else ESSENCES / ('essences-%s.json' % (
        version[:-len('-early')] if version.endswith('-early') else version))
    try:
        essences = essence_mods(json.loads(tables.read_text(encoding='utf-8')))
    except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
        if args.essences:
            print('таблицы сущностей не читаются (%s): %s' % (tables, e))
            return 2
        essences = {}
    out = Path(args.out) if args.out else Path(args.sources) / 'poe2db'
    out.mkdir(parents=True, exist_ok=True)
    stamp = None
    lines, diffs, bad, ids, rows = [], [], 0, 0, 0
    parsed = {}
    for c in classes:
        path = pages / ('%s.html' % c)
        try:
            raw = path.read_bytes()
            parsed[c] = digest(c, raw.decode('utf-8'), mods, descs, essences) + (len(raw), path)
        except (OSError, ValueError) as e:
            print('%s: не разобрана — %s' % (c, e))
            bad += 1
    guessed, own = {}, None
    if args.estimate:
        prior = {}
        for c in parsed:
            try:
                prior[c] = json.loads((Path(args.estimate) / ('%s.json' % c)).read_text(encoding='utf-8'))
            except (OSError, ValueError):
                prior[c] = {}
        # чужие строки — по таблице игры этой же папки источников: что выпадает на классе страницы (own_ids)
        try:
            items = json.loads((Path(args.sources) / 'base_items.json').read_text(encoding='utf-8'))
        except (OSError, ValueError) as e:
            print('base_items.json не читается (%s): чужие строки не определить — не убираются' % e)
            items = None
        if mods and items:
            own = {c: own_ids(v[0], mods, items) for c, v in parsed.items()}
            for c in sorted(c for c, ids_ in own.items() if ids_ is None):
                print('%s: класса «%s» нет среди баз base_items.json — чужие строки не определить' % (c, parsed[c][0].get('class')))
        guessed = estimate({c: v[0] for c, v in parsed.items()}, prior, own)
    tuned = tune({c: v[0] for c, v in parsed.items()}, version)
    for c in classes:
        if c not in parsed:
            continue
        rec, info, size, path = parsed[c]
        stamp = stamp or time.strftime('%Y-%m-%d %H:%M', time.localtime(path.stat().st_mtime))
        body = dumps(rec).encode('utf-8')
        (out / ('%s.json' % c)).write_bytes(body)
        ids += info['ids']
        rows += info['normal'] + info['desecrated']
        lines.append('%s.json\n    %s — страница %d байт; выжимка %d байт, SHA-256 %s; обычных %d, сущностей %d, очернённых %d' % (
            c, rec['url'], size, len(body), hashlib.sha256(body).hexdigest(), info['normal'], info['essence'],
            info['desecrated']))
        print('%s: обычных %d, сущностей %d, очернённых %d; id игры %d из %d%s' % (
            c, info['normal'], info['essence'], info['desecrated'], info['ids'], info['normal'] + info['desecrated'],
            '' if not info['lost'] else ' — без id: ' + '; '.join('%s «%s» %s (кандидатов %d)' % x for x in info['lost'][:6])
            + (' …' if len(info['lost']) > 6 else '')))
        if info['noCode']:
            print('    у %d строк сущностей нет id игры: на странице кода нет, таблица игры (--essences) их не назвала' % info['noCode'])
        if guessed.get(c):
            g = guessed[c]
            done = g['same'] + g['family'] + g['typical']
            rated_out = ' (из них с оценкой poe2db %d — сверить выжимку с таблицей игры)' % g['foreignRated'] \
                if g.get('foreignRated') else ''
            lines[-1] += ('; вес оценён (poe2db своей оценки не дал) у %d: по прежнему свойству с тем же текстом %d, по '
                          'прежней группе %d, по типичной ступени %d; строк чужих классов (по таблице игры на классе не '
                          'выпадают) убрано %d%s' % (done, g['same'], g['family'], g['typical'], g.get('foreign', 0), rated_out))
            print('    вес оценён у %d строк: тот же текст %d, та же группа %d, типичная ступень %d; чужих строк убрано %d%s' % (
                done, g['same'], g['family'], g['typical'], g.get('foreign', 0), rated_out))
        n = sum(x['rows'] for x in tuned if x['page'] == c)
        lines[-1] += TUNED_TAIL % n if n else ''
        if args.compare:
            try:
                theirs = json.loads((Path(args.compare) / ('%s.json' % c)).read_text(encoding='utf-8'))
            except (OSError, ValueError) as e:
                diffs.append('%s: в сверяемой выжимке нет (%s)' % (c, e))
            else:
                diffs += compare(rec, theirs, c)
    head = ['Выжимка poe2db.tw для режима «Крафт» (catalog/poe2db_digest.py); страницы от %s.' % (stamp or '?')]
    if args.note:
        head.append(args.note)
    if guessed:
        head.append('ВНИМАНИЕ: у %d строк вес (w) — оценка ЭТОГО инструмента, а не poe2db (поле est: same — вес прежнего '
                    'свойства с тем же текстом строки из выжимки %s, family — прежних свойств той же группы, typical — '
                    'типичный вес ступени на странице): poe2db своей оценки новым свойствам ещё не дал, на странице у них '
                    'флаг таблицы игры 1. Когда poe2db даст оценки — выжимку снять заново.' % (
                        sum(g['same'] + g['family'] + g['typical'] for g in guessed.values()), args.estimate))
    say_tuned(tuned)
    if tuned_head(tuned):
        head.append(tuned_head(tuned))
    if args.estimate:
        head.append('Чужие строки — по таблице игры этой папки (mods.json, base_items.json): строка, что на классе страницы '
                    'не выпадает, из выжимки убрана; своя строка с флагом оценена.' if own else
                    'Таблиц игры (mods.json и base_items.json) в папке нет: чужие строки не определены и не убраны.')
    head += ['Содержимое poe2db — CC BY-NC-SA 3.0. Веса (w) — оценка poe2db, в файлах игры их нет.',
             'Сохранены только поля свойств из скрипта ModsView страницы; сама страница не сохранялась.',
             'Id игры обычных и очернённых свойств — по mods.json этой папки (имя, уровень, сторона, метки и вес выпадения, %sгруппы, '
             'слова свойств): %d из %d.' % ('текст игры, ' if descs else '', ids, rows), '']
    (out / 'SOURCE.txt').write_text('\n'.join(head + lines) + '\n', encoding='utf-8')
    print('Записано: %s — страниц %d, не разобрано %d' % (out, len(lines), bad))
    if args.compare:
        print('Сверка с %s: расхождений %d' % (args.compare, len(diffs)))
        for d in diffs[:200]:
            print('  ' + d)
        if len(diffs) > 200:
            print('  … и ещё %d' % (len(diffs) - 200))
    return 1 if bad or diffs else 0


if __name__ == '__main__':
    sys.exit(main())
