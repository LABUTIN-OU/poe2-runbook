# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверка языка страниц: план из комплекта программы на каждом её языке — одной командой.

    python -X utf8 planner/lang_pages.py [--client ru,en] [--langs ru,en,de,…] [--views play,ov=list,…]
                                         [--upto grotto] [--port N] [--planner <папка>] [--project <папка>]
                                         [--data-root <папка с catalog/data и knowledge>] [--out <папка>]

Что делает. Пробная папка (временная): план из комплекта (первый план в plans/ проекта) лежит в библиотеке так, как
его получает игрок, — «пришёл с программой», только просмотр; коды и названия фильтров вымышленные. Герой «Proba»
идёт по маршруту плана до шага --upto (по умолчанию «Грот Титанов»): заходит в зоны шагов, растёт в уровне, берёт
узлы дерева из плана, в испытании Сехем — узлы Восхождения, на двух картах прерывает попытку (выходит из игры на
карте и входит уже в новую её копию: «Разбор» показывает «Где больше попыток»). Строки лога — на языке клиента
(--client, по умолчанию русский и английский по очереди) и только из данных игры этого языка: шаблоны системных
строк, названия зон, классов и узлов. Сервер программы (server.py папки --planner) — на свободном порту 4771–4779,
Chrome — без окна (как у hostile_pages.py). Для каждого языка клиента и каждого языка страницы открываются виды (SCENES):
  * «Игра» (раскрыты плитки, карты дерева и каждый шаг ленты с его боями), «Крафт», «Разбор» (каждая часть игры и каждый акт,
    каждый шаг, каждый порядок), список шага поверх игры (раскрыт, как под Alt), счётчик опыта, все вкладки «Редактора» (раскрыта каждая карточка;
    со своей вкладки проверка не уходит); меню шапки «Игры» и «Редактора»: «Настройки», «О программе», «Герои и планы»,
    «Новый план»;
  * герой взял ещё уровень — окно дерева;
  * герой надел вещи и копирует по одной (THINGS — обычную, волшебную, редкую, очернённую, расколотую, уникальную, самоцвет,
    оберег, флакон, монету, ресурсы, путевой камень; текст — каким его пишет клиент, itemtext.py): «Крафт» с предметом — и
    «Возможные свойства» каждой стороны, окно F2 с предметом и с ресурсом, окно путевого камня;
  * герой дошёл до карт — их боссы, тиры и поиск карты на «Игре», счёт этих боссов в окне F2;
  * пришёл новый герой — шапка спрашивает, по какому он плану.
С вида берётся то, что видит игрок, — до нажатий и после каждого: текст страницы, подсказки (title), подписи узлов на картах,
значения полей. Вид читается, когда он нарисован и страница получила всё, что спросила у программы
(hostile_pages.read_view); не дождались — вид «не готов», а не «чисто».

Слово не на том языке:
  * страница не по-русски — кириллица (кроме названия языка в его списке);
  * страница не по-английски — английское название из игры вне скобок пары «Местное (English)», когда у клиента
    этого языка у названия есть своё: зона, узел дерева, предмет, камень, класс героя, монстр, задание
    (данные игры: catalog/data — слой языка и names-<язык>; русская страница так ловит «Spell Critical Damage»,
    немецкая при английском клиенте — «Clearfell»). Сверяется целая латинская фраза (и её части до и после «, » и
    «: »), а не слово внутри неё; слово, которым пользуется сам перевод программы на этот язык («Build»), и
    английское название второй строкой под местным (плитки умений, окно F2) или в его подсказке («Возможные свойства») —
    не в счёт.
  * подпись узла на карте дерева, атласа, Восхождения (подсказка кружка, надпись у узла) — с названием этого же
    узла по его id в таблицах игры языка страницы (names-<язык>, nodes), а не с любым названием игры с тем же
    английским текстом: «Decay» у узла на французской карте — название самой игры (её французская таблица так и
    называет узлы decay*), а не карта MapDecay («Déclin») и не камень («Décomposition»). У страницы id узла нет —
    подпись сверяется с узлами карты, у которых это английское название: она верна, если хоть у одного из них
    название на языке страницы то же самое (таблица языка оставила английское — это не находка);
  * строка узла (что он даёт) — текст самой игры на этом языке (planner/static/treestats.<язык>.json,
    atlasstats.<язык>.json): с названиями игры она не сверяется — английское слово внутри неё написала игра
    («เมื่อคุณได้รับ Charge …» у узла Conduit тайского клиента), а не программа.
Что слово стоит не на месте, а нарочно (название плана, имя героя, названия фильтров — их дали люди), сюда не
попадает: в пробе они латиницей и не совпадают с названиями игры. И слова самих вещей — имя волшебного предмета и строки
свойств из его копии (Trial.own): страница на любом языке показывает их, как написал клиент. Имя уникального предмета — в счёт.
Несобранная строка — «[object Object]», undefined, {0} — в счёт на любом языке (kind 'broken').

Итог — по языку клиента и языку страницы: сколько разных слов не на том языке и первые примеры с видом; подробности —
в JSON (--out). Код выхода 0 — чисто, 1 — найдены слова не на том языке, 2 — проверка не прошла: есть неготовые виды,
программа чего-то не посчитала, порт занят, сервер или Chrome не запустились, сама проверка оборвалась на ошибке.
"""
import argparse
import json
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gamedata  # noqa: E402
import hostile  # noqa: E402
import hostile_pages as hp  # noqa: E402
import i18n  # noqa: E402
import itemtext  # noqa: E402
import modsref  # noqa: E402
import planfiles  # noqa: E402
import planlib  # noqa: E402

HERO = 'Proba'
RESTART = ('mausoleum', 'keth')      # шаги, где герой прерывает попытку: «Разбор» показывает «Где больше попыток»
TAG = '0.5.5h'
TABS = ('build', 'tree', 'route', 'stages', 'items', 'gems', 'other')
# Что герой копирует: имя вида — вещь словами клиента c (itemtext.Client). Предметы разные нарочно: у каждого свои слова
# «Крафта» и окна F2 — гнёзда и вставка, расколотое, очернённое и нераскрытое, зачарование, осквернение, полный набор свойств;
# очернённые сандалии хуже надетых — найденный предмет, который не нужен.
GEAR = {
    'normal': lambda c: c.item('Vile Robe', 'normal', sockets=2),
    'magic': lambda c: c.item('Rattling Sceptre', 'magic', 'LocalIncreasedSpiritPercent'),
    'rare': lambda c: c.item('Full Plate', 'rare', 'IncreasedLife', 'LocalIncreasedArmourAndLife', 'LocalPhysicalDamageReductionRating',
                             'FireResistance', 'LocalAttributeRequirements', 'LifeRegeneration', sockets=2,
                             above=c.rune('Glacial Rune', 'Armour')),
    'crafted': lambda c: c.item('Plate Belt', 'rare', 'IncreasedLife', 'BeltIncreasedCharmDuration', ('FireResistance', 'crafted'),
                                'BeltReducedFlaskChargesUsed'),
    'desecrated': lambda c: c.item('Bound Sandals', 'rare', 'MovementVelocity', ('LocalEnergyShield', 'desecrated'), 'ColdResistance', 'suffix'),
    'fractured': lambda c: c.item('Bound Sandals', 'rare', ('MovementVelocity', 'fractured'), 'LocalEnergyShield', 'IncreasedMana',
                                  'ColdResistance', 'FireResistance', 'LightningResistance'),
    'unique': lambda c: c.unique('Blackflame', ('fire_damage_+%', (20, 30)), ('ignite_proliferation_radius_15', 1)),
    'jewel': lambda c: c.item('Sapphire', 'rare', 'GlobalEnergyShieldPercent', 'IgniteEffect', 'IncreasedCastSpeed', 'FreezeThreshold'),
    'amulet': lambda c: c.item('Pearlescent Amulet', 'rare', 'EnergyShield', 'GlobalEnergyShieldPercent',
                               'GlobalIncreaseMinionSpellSkillGemLevel', above=c.anoint(min(c.pack['anoint']['nodes']))),
    'charm': lambda c: c.item('Thawing Charm', 'magic', 'CharmGuardWhileActive', 'FlaskChargesUsed'),
    'flask': lambda c: c.item('Ultimate Life Flask', 'magic', 'FlaskIncreasedRecoveryAmount', 'FlaskChargesUsed'),
    'coin': lambda c: c.item("Prospero's Coin", 'magic', 'Dexterity', 'AssassinCoinOverwhelmingToxicity', below=[c.say['corrupted']]),
    'dagger': lambda c: c.item('Glass Shank', 'rare', 'LocalPhysicalDamagePercent', 'LocalFireDamage', 'LocalCriticalStrikeChance',
                               'LocalIncreasedAttackSpeed')}
ORES = {
    'exalt': lambda c: c.thing('StackableCurrency', 'Exalted Orb'),
    'essence': lambda c: c.thing('StackableCurrency', 'Essence of the Body'),
    'rune': lambda c: c.thing('SoulCore', 'Glacial Rune'),
    'bone': lambda c: c.thing('StackableCurrency', 'Preserved Rib'),
    'quality': lambda c: c.thing('StackableCurrency', "Armourer's Scrap"),
    'links': lambda c: c.thing('StackableCurrency', "Lesser Jeweller's Orb"),
    'uncut': lambda c: c.thing('UncutSkillGemStackable', 'Uncut Skill Gem (Level 14)'),
    'omen': lambda c: c.thing('Omen', 'Omen of Whittling')}
STONE = {'waystone': lambda c: c.stone(4, 'MapMonsterDamageAsFire', 'MapMonsterCritIncrease', 'MapMonsterBleeding')}
THINGS = {**GEAR, **ORES, **STONE}
STONE_STAYS = 16      # секунд после копии камня его окно стоит и на «Игре» (WAY_SECONDS страницы — 15)
# Виды по порядку: (что герой делает до них — метод Trial, [(имя вида, адрес, как раскрывать, что скопировано)]).
SCENES = (
    ('', [('play', '/', 'play', None), ('craft', '/craft', 'craft', None), ('review', '/review', 'review', None),
          ('ov=list', '/?ov=list', 'list', None), ('ov=xp', '/?ov=xp', 'xp', None)]
     + [('admin#' + t, '/admin#' + t, 'admin', None) for t in TABS]
     + [('menu', '/', 'menu', None), ('admin:menu', '/admin', 'menu', None)]),
    ('grow', [('ov=tree', '/?ov=tree', 'tree', None)]),
    # вид камня — сразу после «Игры»: до следующей десятки видов, и ждать, пока его окно с неё уйдёт, не приходится
    ('dress', [('play:worn', '/', 'tiles', 'rare'), ('ov=way', '/?ov=way', 'way', 'waystone')]
     + [v for n in GEAR for v in (('craft:' + n, '/craft', 'craft', n), ('ov=answer:' + n, '/?ov=answer', 'answer', n))]
     + [('ov=answer:' + n, '/?ov=answer', 'answer', n) for n in ORES]),
    ('maps', [('play:maps', '/', 'tiles', 'normal'), ('ov=answer:maps', '/?ov=answer', 'answer', 'normal')]),
    ('another', [('menu:new', '/', 'menu', None)]))
VIEWS = [v for _, views in SCENES for v in views]

# Что видит игрок: текст страницы, подсказки, подписи узлов на картах, значения полей. Список языков в шапке —
# названия языков на их же языке: не в счёт. Подпись узла на карте (первая строка подсказки кружка .mn, надпись .mlab
# у узла) — отдельно (nodes): её сверяют с названием этого же узла (node_names), а не с любым названием игры.
READ = r'''() => {
  // английское название второй строкой под местным (плитки умений: .ce) — часть пары «Местное (English)»
  for (const e of document.querySelectorAll('.ce')) if (e.textContent && !/^\(.*\)$/.test(e.textContent)) e.textContent = '(' + e.textContent + ')';
  // надписи у узлов на картах: в текст страницы они не идут — они подписи узлов (номер очереди перед названием — не в счёт)
  const nodes = [];
  for (const t of document.querySelectorAll('svg text.mlab')) {
    const own = Array.from(t.childNodes).filter(c => !(c.classList && c.classList.contains('mord'))).map(c => c.textContent).join('').trim();
    if (own) nodes.push(own);
    t.textContent = '';
  }
  const out = {text: document.body ? document.body.innerText : '', attrs: [], tips: [], svg: [], fields: [], nodes};
  const lang = el => el.closest('[data-lang], .lgm, .lgl');
  for (const el of document.querySelectorAll('[title], [aria-label], [placeholder]')) {
    if (lang(el)) continue;
    // подсказка на коротком тексте — вместе с ним: английское название в подсказке местного — такая же пара
    const own = el.textContent.trim().replace(/\s+/g, ' '), tip = el.getAttribute('title');
    if (tip && own && own.length < 100) out.tips.push(own + '\t' + tip); else if (tip) out.attrs.push(tip);
    for (const a of ['aria-label', 'placeholder']) if (el.getAttribute(a)) out.attrs.push(el.getAttribute(a));
  }
  for (const t of document.querySelectorAll('svg title')) {
    if (!t.textContent) continue;
    // подсказка узла карты: первая строка — его название, дальше — что он даёт и пометки программы
    const at = t.parentElement && t.parentElement.classList && t.parentElement.classList.contains('mn') ? t.textContent.indexOf('\n') : -2;
    if (at === -2) { out.svg.push(t.textContent); continue; }
    out.nodes.push(at < 0 ? t.textContent : t.textContent.slice(0, at));
    if (at >= 0) out.svg.push(t.textContent.slice(at + 1));
  }
  for (const f of document.querySelectorAll('input, textarea')) {
    if (['hidden', 'checkbox', 'radio', 'button', 'submit', 'range', 'number', 'color', 'file'].includes(f.type)) continue;
    if (f.value && f.offsetParent !== null) out.fields.push(f.value);
  }
  return out;
}'''

# Что сделать на странице, чтобы показалось всё, что она показывает (как у hostile_pages): ничего не отмечается, не
# надевается и не правится. Нажатие убирает раскрытое раньше (плитка раскрыта одна, порядок «Разбора» один), поэтому страница
# читается до нажатий и после каждого (__look).
ACTIONS = hp.PRESS + r'''
  const seen = window.__seen = {text: new Set(), attrs: new Set(), tips: new Set(), svg: new Set(), nodes: new Set(), fields: new Set()};
  const read = ''' + READ + r''';
  window.__look = () => {
    const now = read();
    // строка — с той, что над ней: одно и то же название стоит то под своим местным, то само по себе
    const rows = now.text.split('\n').filter(x => x.trim());
    now.text = rows.map((x, i) => (rows[i - 1] || '') + '\n' + x);
    for (const k in seen) for (const line of now[k]) seen[k].add(line);
  };
  window.__look();
  if (kind === 'play') {
    await click('[data-open]', 60);
    await steps(15);
    await click('[data-map]', 8, 80);
    await click('[data-skill], [data-jump], [data-atree]', 30);
  } else if (kind === 'review') {
    await review(15);
  } else if (kind === 'craft') {
    await craft(15);
  } else if (kind === 'menu') {
    await header();
  } else if (kind === 'tiles') {
    await click('[data-open]', Infinity, 15);
    await click('details.bz > summary', Infinity, 15);
  } else if (kind === 'admin') {
    // кнопок, которые уводят на другую вкладку, здесь нет: у каждой вкладки свой вид
    await trees(15);
    await cards(15);
  } else if (kind === 'list' || kind === 'tree' || kind === 'xp') {
    if (window.ovArm) { window.ovArm(2); await wait(600); }
    await click('[data-open], [data-peek]', 20);
  }
  return true;
})
'''

# Что собрать с вида: то, что на нём сейчас, и то, что стояло до нажатий и между ними (before).
COLLECT = '(() => { const now = (' + READ + r''')(), before = Object.assign({}, window.__seen);
  for (const k in before) before[k] = [...before[k]];
  return Object.assign(now, {before});
})()'''


# --- план из комплекта и герой «Proba» ---------------------------------------------------------------------

def bundled(project):
    """План из комплекта (первый в plans/ проекта): маршрут, билд, группы, метка. Коды фильтров — вымышленные
    (TrialAaN), названия — «Qx N»: их дали люди на сайте игры, и в пробе они не похожи ни на один язык."""
    lib = planlib.scan(project / 'plans')
    if not lib:
        hp.stop('в %s нет плана' % (project / 'plans'))
    rec = lib[0]
    parts = planfiles.read_parts(rec['path'], rec['manifest'])
    route, build = parts['route'], parts['build']
    codes = {}
    for s in route.get('steps') or []:
        if s.get('filter') and s['filter'] != 'none':
            s['filter'] = codes.setdefault(s['filter'], 'TrialAa%d' % (len(codes) + 1))
        if 'filterName' in s:
            s['filterName'] = 'Qx %s' % (s.get('filter') or '')[-1:]
    return route, build, list(rec['manifest'].get('groups') or []), rec['manifest'].get('uid') or 'a1b2c3d4e5f6'


def client_words(cat, client, geo):
    """Слова клиента из данных игры: (названия зон {код: …}, классы героя {English: …}, узлы {id: …})."""
    layer = ((cat or {}).get('lang') or {}).get(client) or {}
    areas = {code: ((layer.get('areas') or {}).get(code) if client != 'en' else None) or a.get('name') or code
             for code, a in ((cat or {}).get('areas') or {}).items() if isinstance(a, dict)}
    classes = dict(layer.get('heroClasses') or {})
    english = {n[0]: n[4] for n in (geo or {}).get('nodes') or () if isinstance(n, list) and len(n) > 4}
    local = ((gamedata.names_pack(cat, client) or {}).get('nodes') or {}) if client != 'en' else {}
    nodes = {nid: local.get(nid) or en for nid, en in english.items()}
    return areas, classes, nodes


def trial_log(cat, route, build, client, upto, geo, now=None):
    """Строки лога героя HERO: от первого шага маршрута до шага upto, на языке клиента client."""
    msg = gamedata.log_msgs(cat).get(client) or {}
    level_t = msg.get('LevelUp') or '{0} ({1}) is now level {2}'
    areas, classes, nodes = client_words(cat, client, geo)
    cat_areas = cat.get('areas') or {}
    hero = build.get('hero') or {}
    word = classes.get(hero.get('class'), hero.get('class') or 'Sorceress')
    asc_word = classes.get(hero.get('ascendancy'), hero.get('ascendancy') or word)
    phases = (build.get('tree') or {}).get('phases') or []
    plain = [n['id'] for ph in phases[:1] for n in ph.get('nodes') or () if isinstance(n, dict)
             and not str(n.get('id', '')).startswith('Ascendancy')]
    ascend = [n['id'] for ph in phases for n in ph.get('nodes') or () if isinstance(n, dict)
              and str(n.get('id', '')).startswith('Ascendancy')][:2]
    steps = route.get('steps') or []
    end = next((i for i, s in enumerate(steps) if s.get('id') == upto), len(steps) - 1)
    t = (now or time.time()) - 95 * (end + 2) - 60
    stamp = lambda x: time.strftime('%Y/%m/%d %H:%M:%S', time.localtime(x))      # noqa: E731
    lines = [stamp(t) + ' 1 a [INFO Client 1] [HTTP2] User agent: PoE poe2_production/tags/%s Windows x64' % TAG]
    level, queue = 1, list(plain)
    for i, s in enumerate(steps[:end + 1]):
        code = s.get('zone')
        if code and code in cat_areas:
            t += 90
            lvl = (cat_areas[code] or {}).get('level') or 1
            lines += [stamp(t) + ' 1 a [DEBUG Client 1] Generating level %d area "%s" with seed %d' % (lvl, code, 1000 + i),
                      stamp(t + 1) + ' 1 a [INFO Client 1] [SCENE] Set Source [%s]' % areas.get(code, code)]
            if s.get('id') in RESTART:
                # прерванная попытка: выход на экран персонажей на карте и вход уже в новую её копию
                t += 40
                lines += [stamp(t) + ' 1 a [INFO Client 1] [SCENE] Set Source [(unknown)]',
                          stamp(t + 20) + ' 1 a [DEBUG Client 1] Generating level %d area "%s" with seed %d' % (lvl, code, 5000 + i),
                          stamp(t + 21) + ' 1 a [INFO Client 1] [SCENE] Set Source [%s]' % areas.get(code, code)]
                t += 20
            town = bool((cat_areas[code] or {}).get('town'))
            while not town and level < min(lvl + 1, 60):
                level += 1
                t += 2
                lines.append(stamp(t) + ' 1 a [INFO Client 1] : ' + level_t.format(HERO, word, level))
                if queue:
                    nid = queue.pop(0)
                    lines.append(stamp(t + 1) + ' 1 a [INFO Client 1] Successfully allocated passive skill id: %s, name: %s'
                                 % (nid, nodes.get(nid, nid)))
        if s.get('event') == 'ascend' and ascend:
            for nid in ascend:
                t += 2
                lines.append(stamp(t) + ' 1 a [INFO Client 1] Successfully allocated passive skill id: %s, name: %s'
                             % (nid, nodes.get(nid, nid)))
            word = asc_word
            ascend = []
    return lines


def prepare(out, project, cat, client, upto, geo):
    """Пробная папка одного языка клиента: библиотека с планом из комплекта (пришёл с программой), фильтры,
    настройки игры с языком клиента, лог героя."""
    for d in ('plans', 'runs', 'archive', 'OnlineFilters', 'logs'):
        (out / d).mkdir(parents=True, exist_ok=True)
    route, build, groups, uid = bundled(project)
    planlib.add(out / 'plans', hostile.bundle(route, build, groups, title=build.get('title') or 'Plan', uid=uid), '',
                uid=uid, extra={'received': {'file': '', 'at': planlib.stamp_text(), 'by': 'program'}})
    codes = sorted({s['filter'] for s in route.get('steps') or [] if s.get('filter') and s['filter'] != 'none'})
    for i, code in enumerate(codes, 1):
        (out / 'OnlineFilters' / code).write_text('#name:Qx %d\n#type:filter\nShow\n' % i, encoding='utf-8')
    (out / 'config.ini').write_text('[UI]\nitem_filter=%s\nlanguage=%s\n' % (codes[0] if codes else 'None', client),
                                    encoding='utf-8')
    lines = trial_log(cat, route, build, client, upto, geo)
    (out / 'logs' / 'Client.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return len(lines)


class Trial:
    """Пробный забег на ходу: дела героя, без которых части видов показать нечего."""

    def __init__(self, port, out, project, words):
        self.port, self.out, self.project, self.words = port, out, project, words
        self.log = out / 'logs' / 'Client.txt'

    def thing(self, name):
        try:
            return THINGS[name](self.words)
        except LookupError as e:
            hp.stop('вещи «%s» в каталоге нет: %s' % (name, e))

    def tell(self, lines, ready, why):
        """Игра дописала в лог строки lines; программа их прочла, когда ready говорит «да» о её состоянии."""
        now = time.strftime('%Y/%m/%d %H:%M:%S')
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(''.join(now + x[len(now):] + '\n' for x in lines))
        if not hp.wait_state(self.port, ready):
            hp.stop(why)

    def told(self):
        """Строки лога и номера тех, где герой взял уровень."""
        lines = self.log.read_text(encoding='utf-8').splitlines()
        return lines, [i for i, x in enumerate(lines) if ': %s (' % HERO in x]

    def grow(self):
        """Ещё уровень: есть свободное очко, и окну дерева есть что показать."""
        lines, levels = self.told()
        self.tell([re.sub(r'\d+(?=\D*$)', lambda m: str(int(m.group()) + 1), lines[levels[-1]])],
                  lambda v: (v.get('tree') or {}).get('free'), 'у героя нет свободного очка дерева')

    def dress(self):
        bare = [name for name in GEAR if not hp.put_on(self.port, self.out, self.thing(name))]
        if len(bare) == len(GEAR):
            hp.stop('герой не надел ни одной вещи')
        print('  не надето, места нет: ' + (', '.join(bare) or '—'), flush=True)

    def maps(self):
        """Герой дошёл до карт: их боссов, переход на другой тир и поиск карты программа показывает только там. Карт в плане нет —
        он остаётся, где стоял."""
        step = next((s['id'] for s in bundled(self.project)[0]['steps'] if isinstance(s.get('level'), int)), None)
        if not step:
            print('  карт в плане нет: виды карт — на прежнем шаге', flush=True)
            return
        hp.post(self.port, '/api/mark', {'moveTo': step})
        if not hp.wait_state(self.port, lambda v: (v.get('step') or {}).get('id') == step):
            hp.stop('шаг карт не стал текущим')

    def another(self):
        """Новый герой, а планов два: программа спрашивает, по какому он идёт. Скопированное игрок убрал: иначе окно вещи стояло
        бы на странице ещё минуту, и слова вида зависели бы от скорости машины."""
        hp.post(self.port, '/api/mark', {'wear': {'drop': True}})
        route, build, groups, uid = bundled(self.project)
        hp.post(self.port, '/api/plans', {'import': hostile.bundle(route, build, groups, title='Qx', uid=uid[::-1]), 'file': 'qx.json'})
        lines, levels = self.told()
        self.tell([x.replace(HERO, 'Nova') for x in lines[1:levels[0] + 1]],
                  lambda v: (v.get('plans') or {}).get('ask'), 'программа не спросила о плане нового героя')

    def own(self):
        """Слова самих вещей: их страница на любом языке показывает, как написал клиент, — имя волшебного предмета и строки
        свойств (в копии — под своими заголовками «{ … }»), без разброса «(60-79)»."""
        out = set()
        for name in GEAR:
            rows = self.thing(name).splitlines()
            out |= {rows[2]} if rows[1].endswith(self.words.rarities['magic']) else set()
            for i, x in enumerate(rows):
                if x.startswith('{'):
                    for line in rows[i + 1:]:
                        if line.startswith(('{', '---')):
                            break
                        out.add(RE_SPREAD.sub('', line))
        return out


# --- что считается словом не на том языке -------------------------------------------------------------------

RE_CYR = re.compile(r'[А-Яа-яЁё][А-Яа-яЁё\-]*(?:[  ]+[А-Яа-яЁё][А-Яа-яЁё\-]*)*')
RE_PAREN = re.compile(r'\([^()]*\)')
# латиница — с буквами европейских языков: «Portões» — одно слово, а не «Port» и «ões»
LAT = "A-Za-zÀ-ÖØ-öø-ÿĀ-ſ"
RE_WORD = re.compile(r"[%s][%s0-9'’\-]*" % (LAT, LAT))
RE_PHRASE = re.compile(r"[%s][%s0-9'’\-]*(?:(?:, |: | )[%s][%s0-9'’\-]*)*" % (LAT, LAT, LAT, LAT))
RE_SPREAD = re.compile(r'(?<=\d)\([\d.,-]+\)')                 # разброс числа в строке предмета: «+61(60-79)»
RE_BROKEN = re.compile(r'\[object \w+\]|\b(?:undefined|NaN)\b|\{\d\}|(?<![\w%])%[sd]\b')      # вместо слова — запись программы
RE_OPTION = re.compile(r'^(?:\d+\)|[^\d:]+ \d+:) ')                # номер варианта узла атласа: «1) …», «вариант 2: …»
RE_PATH = re.compile(r'\S*[\\/]\S*|\S+\.(?:txt|json|exe|md|ini)\b|https?://\S+|\w+_\w+')      # и код: «G_Endgame_Town»


def game_names(cat, lang, geos):
    """{английское название из игры: название на языке lang} — только где они разные: зоны, узлы деревьев (по id),
    базы, камни, уникальные предметы, классы героя и всё, что знают таблицы игры этого языка (names-<язык>)."""
    if lang == 'en':
        return {}
    out = {}
    layer = ((cat or {}).get('lang') or {}).get(lang) or {}
    pack = gamedata.names_pack(cat, lang) or {}
    for code, a in ((cat or {}).get('areas') or {}).items():
        loc = (layer.get('areas') or {}).get(code)
        if isinstance(a, dict) and a.get('name') and loc:
            out.setdefault(a['name'], loc)
    nodes = pack.get('nodes') or {}
    for geo in geos:
        for n in (geo or {}).get('nodes') or ():
            if isinstance(n, list) and len(n) > 4 and nodes.get(n[0]):
                out.setdefault(n[4], nodes[n[0]])
    for part in ('bases', 'gems', 'heroClasses'):
        for en, loc in (layer.get(part) or {}).items():
            if isinstance(loc, str):
                out.setdefault(en, loc)
    for loc, en in (layer.get('uniques') or {}).items():
        for e in (en if isinstance(en, list) else [en]):
            out.setdefault(e, loc)
    for en, loc in (pack.get('names') or {}).items():
        out.setdefault(en, loc)
    # слово, которым пользуется сам перевод программы на этот язык («Build» в немецком и португальском), — не чужое. Название в
    # скобках — вторая половина пары «Местное (English)»: словом перевода оно от этого не стало
    own = set()
    tab = i18n.table(lang) or {}
    for text in list((tab.get('texts') or {}).values()) + list((tab.get('plan') or {}).values()):
        for m in RE_PHRASE.finditer(RE_PAREN.sub(' ', str(text))):
            own.add(m.group())
            own.update(w.group() for w in RE_WORD.finditer(m.group()))
    # местное, которое отличается от английского только знаками («Mana :» во французских строках интерфейса), — то же слово
    same = lambda en, loc: re.sub(r'[\s:：.,]+', '', loc) == re.sub(r'[\s:：.,]+', '', en)      # noqa: E731
    return {en: loc for en, loc in out.items() if isinstance(en, str) and isinstance(loc, str) and loc and not same(en, loc)
            and len(en) >= 4 and RE_WORD.match(en) and en not in own}


def node_names(cat, lang, geos):
    """{английское название узла: {его названия на языке lang по id узла}} — узлы карт geos (дерево героя, атлас,
    Восхождение); название — из таблиц игры этого языка (names-<язык>, nodes), а где таблица узла не знает —
    английское (страница его так и покажет). Одно английское название бывает у нескольких узлов, а на языке у них
    разные: французская таблица называет «Movement Speed while Stealthed» узел criticals19 по-французски, а
    shadow_stealth16 и AscendancyShadow1Small9 — по-английски. По-английски — {}: английская страница названий не
    сверяет."""
    if lang == 'en':
        return {}
    nodes = (gamedata.names_pack(cat, lang) or {}).get('nodes') or {}
    out = {}
    for geo in geos:
        for n in (geo or {}).get('nodes') or ():
            if isinstance(n, list) and len(n) > 4 and isinstance(n[4], str) and n[4]:
                loc = nodes.get(n[0])
                out.setdefault(n[4], set()).add(loc if isinstance(loc, str) and loc else n[4])
    return out


def node_lines(planner, lang):
    """Строки узлов на языке lang — текст самой игры: что даёт узел дерева героя и Восхождения
    (planner/static/treestats.<язык>.json) и узел атласа (atlasstats.<язык>.json), каждая строка целиком. Английское
    слово внутри такой строки написала игра: тайский клиент пишет у Conduit «เมื่อคุณได้รับ Charge …», и «Charge»
    там — не название, которое программа оставила непереведённым. По-английски — пусто: английская страница названий
    не сверяет."""
    if lang == 'en':
        return frozenset()
    out = set()

    def walk(x):
        if isinstance(x, str):
            out.update(s.strip() for s in x.splitlines() if s.strip())
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    for name in ('treestats.%s.json' % lang, 'atlasstats.%s.json' % lang):
        try:
            walk(json.loads((Path(planner) / 'static' / name).read_text(encoding='utf-8')))
        except (OSError, ValueError):
            continue
    return frozenset(out)


def chunks(res):
    """Строки вида: (где, строка, что над ней) — текст страницы по строкам, подсказки, подписи узлов на картах, поля; сначала те, что
    на нём сейчас, потом те, что стояли до нажатий и между ними (before). У подсказки на тексте (tips) строка — «текст, табуляция,
    подсказка». Что над ней — у строк текста."""
    for state in (res, res.get('before') or {}):
        text = state.get('text') or ''
        if isinstance(text, str):
            text = [x.strip() for x in text.splitlines() if x.strip()]
            text = ['\n'.join(x) for x in zip([''] + text, text)]
        for x in text:
            over, _, line = x.partition('\n')
            yield 'text', line.strip(), over.strip()
        for kind in ('attrs', 'svg', 'nodes', 'fields'):
            for s in state.get(kind) or ():
                for line in str(s).splitlines():
                    if line.strip():
                        yield kind, line.strip(), ''
        for s in state.get('tips') or ():
            own, _, tip = s.partition('\t')
            for line in tip.splitlines():
                if line.strip():
                    yield 'tips', own + '\t' + line.strip(), ''


def wrong_words(res, lang, names, allow=(), nodes=None, game=frozenset(), own=()):
    """Слова не на языке lang в собранном с вида res: [{kind: 'cyr' | 'name' | 'broken', word, where, line}]. nodes — названия
    узлов по id (node_names): подпись узла на карте (where = 'nodes') сверяется с ними; game — строки узлов, текст
    самой игры на этом языке (node_lines): такая строка с названиями не сверяется, и под номером варианта; own — слова самих вещей (Trial.own): они —
    на языке клиента."""
    found = []
    langs = {x['name'] for x in i18n.languages()}
    nodes = nodes or {}
    own = sorted(own, key=len, reverse=True)
    for where, line, over in chunks(res):
        for m in RE_BROKEN.finditer(line):
            found.append({'kind': 'broken', 'word': m.group(), 'where': where, 'line': line.replace('\t', ' · ')[:160]})
        if where == 'tips':
            on, _, line = line.partition('\t')
            if on in (names.get(line), modsref.of_name(names.get(line), lang)):
                continue                    # пара «Местное (English)»: английское — в подсказке местного, хоть и в падеже
            where = 'attrs'
        if own:
            line = RE_SPREAD.sub('', line)
            for x in own:
                line = line.replace(x, ' ')
        if lang != i18n.SOURCE:
            for m in RE_CYR.finditer(line):
                w = m.group()
                if w in langs or any(w in a for a in allow):
                    continue
                found.append({'kind': 'cyr', 'word': w, 'where': where, 'line': line[:160]})
        if line in game or RE_OPTION.sub('', line) in game or (not names and not (where == 'nodes' and nodes)):
            continue
        # Название из игры — целая латинская фраза (или её часть до / после «, » и «: »: «Ancient Ruin: Ring»), а не
        # слово внутри фразы: «Elemental» в «Elemental Offering» или «Passage» в немецком «Lichtlose Passage» — не оно.
        bare = RE_PATH.sub(' ', RE_PAREN.sub(' ', line))
        for m in RE_PHRASE.finditer(bare):
            phrase = m.group()
            for cand in [phrase] + [p for p in re.split(r', |: ', phrase) if p != phrase]:
                if cand in allow or over and line.startswith(cand) and names.get(cand) == over:
                    continue                # разрешено или стоит второй строкой под своим местным названием
                if where == 'nodes' and cand in nodes:
                    # подпись узла: верна, если это название узла на языке страницы — у одного из узлов с этим
                    # английским названием (таблица языка оставила английское — тоже его название)
                    if cand in nodes[cand]:
                        if cand == phrase:
                            break
                        continue
                    found.append({'kind': 'name', 'word': cand, 'want': ' / '.join(sorted(nodes[cand])), 'where': where,
                                  'line': line[:160]})
                    if cand == phrase:
                        break
                elif cand in names:
                    found.append({'kind': 'name', 'word': cand, 'want': names[cand], 'where': where, 'line': line[:160]})
                    if cand == phrase:
                        break
    return found


# --- проход ------------------------------------------------------------------------------------------------

def visit(dt, port, url, kind, item=None, out=None):
    """Вид; item — что герой скопировал перед ним. Вид вещи не отстаивает пауз: перерисовывают его только ответы программы, а их
    он дожидается."""
    if item is not None and not hp.lay(port, out, item):
        return {'late': 'программа не взяла скопированное', 'ready': False}
    pauses = {'before': 0, 'after': 0} if item is not None else {}
    res = hp.read_view(dt, port, url, kind, ACTIONS, COLLECT, item is not None, **pauses)
    if not (res['late'] or (res.get('text') or '').strip()):
        res['late'] = 'на странице нет текста'       # герой стоит на шаге --upto: показать есть что каждому виду
    res['ready'] = not res['late']
    return res


def run_client(args, project, planner, cat, geos, client, langs, views):
    out = Path(tempfile.mkdtemp(prefix='langpages-%s-' % client, dir=args.out))
    n = prepare(out, project, cat, client, args.upto, geos[0])
    port = args.port or hp.free_port()
    server = hp.start_server(planner, out, port, Path(args.data_root))
    chrome, ws = hp.start_chrome(out)
    rows = []
    try:
        dt = hp.DevTools(ws)
        for domain in ('Page', 'Runtime', 'Log', 'Network'):
            dt.call(domain + '.enable')
        dt.call('Network.setBlockedURLs', urls=['*/api/open*', '*/api/game*', 'https://*', 'http://localhost*', 'ws://*'])
        dt.call('Emulation.setDeviceMetricsOverride', width=1280, height=900, deviceScaleFactor=1, mobile=False)
        trial = Trial(port, out, project, itemtext.Client(cat, client))
        own = trial.own()
        words = {lang: (game_names(cat, lang, geos), node_names(cat, lang, geos), node_lines(planner, lang)) for lang in langs}
        script, stone = None, 0
        for deed, scene in SCENES:
            scene = [v for v in scene if v[0] in views]
            if scene and deed:
                getattr(trial, deed)()
            for lang in langs if scene else ():
                if script:
                    dt.call('Page.removeScriptToEvaluateOnNewDocument', identifier=script)
                script = dt.call('Page.addScriptToEvaluateOnNewDocument',
                                 source="try { localStorage.setItem('lang', %s); } catch (e) {}" % json.dumps(lang))['identifier']
                names, nodes, game = words[lang]
                for name, url, kind, thing in scene:
                    if url == '/':
                        time.sleep(max(0, stone - time.monotonic()))        # иначе слова вида зависели бы от скорости машины
                    res = visit(dt, port, url, kind, thing and trial.thing(thing), out)
                    if thing == 'waystone':
                        stone = time.monotonic() + STONE_STAYS
                    bad = wrong_words(res, lang, names, args.allow, nodes, game, own if thing else ())
                    rows.append({'client': client, 'lang': lang, 'view': name, 'ready': res['ready'], 'late': res['late'],
                                 'chars': len(res.get('text') or ''), 'found': bad})
                    uniq = sorted({(b['kind'], b['word']) for b in bad})
                    said = (['не на том языке: %d — %s' % (len(uniq), ', '.join(w for _, w in uniq[:6]))] if uniq else []) + (
                        [] if res['ready'] else ['СТРАНИЦА НЕ ГОТОВА: ' + res['late']])
                    print('  клиент %-2s · страница %-2s · %-20s %s' % (
                        client, lang, name, ' · '.join(said) or 'чисто'), flush=True)
    finally:
        try:
            chrome.terminate()
        except Exception:     # noqa: BLE001
            pass
        server.terminate()
        try:
            server.wait(10)
            chrome.wait(10)
        except Exception:     # noqa: BLE001
            pass
        shutil.rmtree(out / 'chrome', ignore_errors=True)
    return rows, n, out


def main(argv=None):
    ap = argparse.ArgumentParser(description='Проверка языка страниц: план из комплекта на каждом языке программы')
    ap.add_argument('--planner', default=str(HERE), help='папка planner, чей сервер и страницы проверяются')
    ap.add_argument('--project', default=str(HERE.parent), help='папка проекта: план из комплекта (plans/)')
    ap.add_argument('--data-root', help='папка с catalog/data и knowledge (по умолчанию — --project)')
    ap.add_argument('--client', default='ru,en', help='языки клиента игры через запятую (по умолчанию ru,en)')
    ap.add_argument('--langs', help='языки страницы через запятую (по умолчанию все языки программы)')
    ap.add_argument('--views', help='только эти виды (через запятую): ' + ', '.join(v[0] for v in VIEWS))
    ap.add_argument('--upto', default='grotto', help='шаг маршрута, до которого дошёл герой (id)')
    ap.add_argument('--port', type=int, help='порт пробного сервера (по умолчанию — первый свободный из 4771–4779)')
    ap.add_argument('--out', help='куда положить пробные папки и отчёт (по умолчанию — временная папка)')
    ap.add_argument('--allow', default='', help='слова, которые не в счёт (через |)')
    args = ap.parse_args(argv)
    views = {v[0] for v in hp.chosen(ap, args.views, VIEWS)}
    args.allow = tuple(x for x in args.allow.split('|') if x)
    project, planner = Path(args.project).resolve(), Path(args.planner).resolve()
    args.data_root = str(Path(args.data_root).resolve() if args.data_root else project)
    if args.out:
        Path(args.out).mkdir(parents=True, exist_ok=True)
    else:
        args.out = tempfile.mkdtemp(prefix='langpages-')
    cat = gamedata.load(Path(args.data_root) / 'catalog' / 'data')
    # карты: дерево героя (по нему идёт и лог героя), атлас и деревья Восхождения — их узлы подписаны на картах
    geos = [json.loads((planner / 'static' / f).read_text(encoding='utf-8')) for f in ('tree.json', 'atlas.json', 'ascendancy.json')]
    codes = [(x['code'],) for x in i18n.languages()]
    langs, clients = ([x for x, in hp.chosen(ap, names, codes, 'языка')] for names in (args.langs, args.client))
    report, total = {'planner': str(planner), 'catalog': cat.get('version'), 'upto': args.upto, 'rows': [], 'failures': []}, 0
    for client in clients:
        rows, n, folder = run_client(args, project, planner, cat, geos, client, langs, views)
        report['rows'] += rows
        report['failures'] += hp.failures(folder)
        print('клиент %s: строк лога %d, пробная папка %s' % (client, n, folder), flush=True)
    summary = {}
    for r in report['rows']:
        key = '%s/%s' % (r['client'], r['lang'])
        s = summary.setdefault(key, {'words': set(), 'views': 0, 'notReady': 0})
        s['views'] += 1
        s['notReady'] += 0 if r['ready'] else 1
        s['words'] |= {(b['kind'], b['word']) for b in r['found']}
    print('\nИтог (клиент/страница: разных слов не на том языке):')
    for key, s in summary.items():
        total += len(s['words'])
        print('  %-6s %4d%s%s' % (key, len(s['words']), '' if not s['words'] else '  — ' + ', '.join(
            w for _, w in sorted(s['words'])[:8]), '' if not s['notReady'] else '  · не готово видов: %d' % s['notReady']))
    report['summary'] = {k: {'words': sorted(list(w) for w in s['words']), 'views': s['views'], 'notReady': s['notReady']}
                         for k, s in summary.items()}
    path = Path(args.out) / 'lang-report.json'
    path.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    not_ready = sum(s['notReady'] for s in summary.values())
    print('Всего разных слов не на том языке: %d; видов, которые не нарисовались: %d. Отчёт: %s' % (total, not_ready, path))
    return 2 if not_ready or report['failures'] else (1 if total else 0)


if __name__ == '__main__':
    sys.exit(hp.exit_code(main))
