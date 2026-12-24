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
карте и входит уже в новую её копию: «Разбор» показывает «Где больше попыток»). До неё играли ещё тремя: «Vega» погибла,
«Lyra» удалили и создали снова — «Разбор» сравнивает с ними. Строки лога — на языке клиента
(--client, по умолчанию русский и английский по очереди) и только из данных игры этого языка: шаблоны системных
строк, названия зон, классов и узлов. Сервер программы (server.py папки --planner) — на свободном порту 4771–4779,
Chrome — без окна (как у hostile_pages.py). Для каждого языка клиента и каждого языка страницы открываются виды (SCENES):
  * «Игра» (раскрыты плитки, карты дерева с меню узлов, каждый шаг ленты с его боями и ударами босса), «Крафт», «Разбор» (каждая
    часть игры и каждый акт, каждый шаг, каждый порядок; рядом с другими героями и о том, кто погиб), окна под мышью на обеих,
    список шага поверх игры (раскрыт, как под Alt), счётчик опыта, все вкладки «Редактора» (раскрыта каждая карточка; со своей
    вкладки проверка не уходит); меню шапки «Игры» и «Редактора»: «Настройки», «О программе», «Герои и планы», «Новый план»;
  * герой взял ещё уровень — окно дерева;
  * герой надел вещи и копирует по одной (THINGS — обычную, волшебную, редкую, очернённую, расколотую, уникальную, самоцвет,
    оберег, флакон, монету, кольцо и колчан, которых на герое нет, ресурсы, путевой камень; текст — каким его пишет клиент,
    itemtext.py): «Крафт» с предметом — и «Возможные свойства» каждой стороны с поиском, окно F2 с предметом и с ресурсом, окно
    путевого камня с поиском карты;
  * герой дошёл до карт — их боссы, тиры и поиск карты на «Игре», счёт этих боссов в окне F2;
  * герой огранил умения плана и ни одного не снял — карточка каждого на «Игре», камни, которые встают в умение надетого жезла, список
    шага с тем, что пора снять, и окно F2 с камнем или сферой (GEMS): какому умению они дадут уровень, гнездо, поддержку;
  * «Редактор» в правке, каждая вкладка на своей копии плана: испробованы кнопка, список и поле каждого вида (ответы программы,
    «точно удалить?», варианты списков, меню узлов карт), вопрос при уходе, проверка правок и запись;
  * пришёл новый герой — шапка спрашивает, по какому он плану.
С вида берётся то, что видит игрок, — до нажатий и после каждого: текст страницы, подсказки (title), подписи узлов на картах,
значения полей, подписи групп в списках, заголовок окна. Слова соседних элементов страница ставит и вплотную («шаг» и «Серый лес»),
прочитаны они врозь: слипшееся название проверка не узнала бы. Буквы — какими их записала страница: «ORB OF ALCHEMY» из «Orb of
Alchemy» делает оформление. Вид читается, когда он нарисован и страница получила всё, что спросила у программы
(hostile_pages.read_view); не дождались, страница упала или не записала правку «Билда» и «Маршрута» — вид «не готов», а не «чисто».
Чего проверка искала и не встретила ни на одном виде, она назовёт: слов там не видела, и «чисто» о них не говорится.

Слово не на том языке:
  * страница не по-русски — кириллица (кроме названия языка в его списке);
  * страница не по-английски — английское название из игры, когда у клиента этого языка у названия есть своё: зона, узел
    дерева, предмет, камень, класс героя, монстр, задание (данные игры: catalog/data — слой языка и names-<язык>; русская
    страница так ловит «Spell Critical Damage», немецкая при английском клиенте — «Clearfell»). Сверяется целая латинская
    фраза (и её части до и после «, » и «: »), а не слово внутри неё. Верно английское рядом с местным именем той же вещи:
    в скобках за ним («Местное (English)»), второй строкой под ним (плитки умений, окно F2), в его подсказке («Возможные
    свойства»); в скобках — и за словом игры о ней: класс предмета, защита базы, монета. В скобках за чужим названием — в
    счёт: «Brutalität II (Brutality I)». Слово, которым пользуется сам перевод программы на этот язык («Build»), — не в счёт. И что
    клиент хоть у одной вещи с этим названием оставил по-английски: какая из них на странице, видно не всегда;
  * страница с другим письмом (OTHER: русская, японская, корейская, тайская) — любое латинское слово, которого не писали ни перевод
    программы, ни клиент игры на этом языке, ни люди (kind 'latin'): название, которого таблицы игры не знают («Kelari»), код вместо
    имени («skill-new»). На немецкой или турецкой странице такое слово от своих не отличить: ту же ошибку назовут страницы с другим
    письмом;
  * подпись узла на карте дерева, атласа, Восхождения (подсказка кружка, надпись у узла) — с названием этого же
    узла по его id в таблицах игры языка страницы (names-<язык>, nodes), а не с любым названием игры с тем же
    английским текстом: «Decay» у узла на французской карте — название самой игры (её французская таблица так и
    называет узлы decay*), а не карта MapDecay («Déclin») и не камень («Décomposition»). У страницы id узла нет —
    подпись сверяется с узлами карты, у которых это английское название: она верна, если хоть у одного из них
    название на языке страницы то же самое (таблица языка оставила английское — это не находка);
  * строка узла (что он даёт) — текст самой игры на этом языке (planner/static/treestats.<язык>.json,
    atlasstats.<язык>.json): с названиями игры она не сверяется — английское слово внутри неё написала игра
    («เมื่อคุณได้รับ Charge …» у узла Conduit тайского клиента), а не программа, и опечатки в разметке («[Rarity|nadirlik}») — её же.
    Но строка, которая сама и есть название, — в счёт.
Что слово стоит не на месте, а нарочно (название плана, имя героя, названия фильтров — их дали люди: Trial.people), сюда не
попадает. И слова самих вещей — имя волшебного предмета и строки
свойств из его копии (Trial.own): страница на любом языке показывает их, как написал клиент. Имя уникального предмета — в счёт.
И слова самого плана в полях правки, если перевода на язык страницы у программы для них нет (Trial.said).
Несобранная строка — «[object Object]», undefined, {0}, знаки HTML («&#39;»), разметка игры «[Rarity|nadirlik]», — служебная вещь
игры («[DNT] Ship») и код вместо названия — «LiquidEnvy», «AssassinCoin», «узел «jewel_slot1969»» — в счёт на любом языке (kind 'broken').

Итог — по языку клиента и языку страницы: сколько разных слов не на том языке и первые примеры с видом; подробности —
в JSON (--out). Код выхода 0 — чисто, 1 — найдены слова не на том языке, 2 — проверка не прошла: есть неготовые виды, что-то не
встретилось ни на одном виде, программа чего-то не посчитала, порт занят, сервер или Chrome не запустились, сама проверка
оборвалась на ошибке.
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
import about  # noqa: E402
import buildplan  # noqa: E402
import coins  # noqa: E402
import core  # noqa: E402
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
# Найдено, а не надето: кольцу программа называет, чего с ним не хватит и чем раскрыть свойство, колчану — без какого оружия его не носят
FOUND = {
    'ring': lambda c: c.item('Ruby Ring', 'rare', 'IncreasedLife', 'LightningResistance', 'suffix'),
    'quiver': lambda c: c.item('Broadhead Quiver', 'magic', 'ColdDamage', 'Dexterity')}
# Ресурсы: у каждого свой ответ «куда вложить» или «почему не тратить» (invest.py)
ORES = {
    'exalt': lambda c: c.thing('StackableCurrency', 'Exalted Orb'),
    'essence': lambda c: c.thing('StackableCurrency', 'Essence of the Body'),
    'rune': lambda c: c.thing('SoulCore', 'Glacial Rune'),
    'bone': lambda c: c.thing('StackableCurrency', 'Preserved Rib'),
    'quality': lambda c: c.thing('StackableCurrency', "Armourer's Scrap"),
    'links': lambda c: c.thing('StackableCurrency', "Lesser Jeweller's Orb"),
    'uncut': lambda c: c.thing('UncutSkillGemStackable', 'Uncut Skill Gem (Level 14)'),
    'omen': lambda c: c.thing('Omen', 'Omen of Whittling'),
    'white': lambda c: c.thing('StackableCurrency', 'Orb of Transmutation'),
    'chaos': lambda c: c.thing('StackableCurrency', 'Chaos Orb')}
# Того же рода, что камень умения и руна, а слова в ответе другие
ALIKE = {
    'support': lambda c: c.thing('UncutSupportGemStackable', 'Uncut Support Gem (Level 5)'),
    'spirit': lambda c: c.thing('UncutReservationGemStackable', 'Uncut Spirit Gem (Level 14)'),
    'core': lambda c: c.thing('SoulCore', 'Soul Core of Jiquani'),
    'storm': lambda c: c.thing('SoulCore', 'Lesser Storm Rune')}
GEMS = ('links', 'uncut', 'support', 'spirit')      # что вкладывают в умения: взял их герой — и ответы другие
STONE = {'waystone': lambda c: c.stone(4, 'MapMonsterDamageAsFire', 'MapMonsterCritIncrease', 'MapMonsterBleeding')}
THINGS = {**GEAR, **FOUND, **ORES, **ALIKE, **STONE}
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
     + [v for n in (*GEAR, *FOUND) for v in (('craft:' + n, '/craft', 'craft', n), ('ov=answer:' + n, '/?ov=answer', 'answer', n))]
     + [('ov=answer:' + n, '/?ov=answer', 'answer', n) for n in (*ORES, *ALIKE)]),
    ('maps', [('play:maps', '/', 'tiles', 'normal'), ('ov=answer:maps', '/?ov=answer', 'answer', 'normal')]),
    ('learn', [('play:skills', '/', 'skills', None), ('ov=list:skills', '/?ov=list', 'list', None)]
     + [('ov=gem:' + n, '/?ov=answer', 'answer', n) for n in GEMS]),
    ('', [('edit#' + t, '/admin#' + t, 'edit', None) for t in TABS]),
    ('another', [('menu:new', '/', 'menu', None)]))
VIEWS = [v for _, views in SCENES for v in views]

# Что видит игрок: текст страницы, подсказки, подписи узлов на картах, значения полей. Список языков в шапке —
# названия языков на их же языке: не в счёт. Подпись узла на карте (первая строка подсказки кружка .mn, надпись .mlab
# у узла) — отдельно (nodes): её сверяют с названием этого же узла (node_names), а не с любым названием игры.
# Невидимые знаки в начале строк текста ставит READ: NODE — название узла в его карточке, UNDER — вторая строка под местным
# названием, где страница нарочно пишет и английское (строка списка, карточка узла), GEM — такая же у камня умения в окне F2.
NODE, UNDER, GEM = '\u2064', '\u2063', '\u2062'
READ = r'''(at) => {
  // английское название второй строкой под местным (плитки умений: .ce) — часть пары «Местное (English)»
  for (const e of (at || document).querySelectorAll('.ce')) if (e.textContent && !/^\(.*\)$/.test(e.textContent)) e.textContent = '(' + e.textContent + ')';
  // слова соседних элементов страница ставит и вплотную: «Шаг» и «Серый лес». На время чтения между ними знак: в тексте он — точка
  const glued = [], walk = document.createTreeWalker(at || document.documentElement, NodeFilter.SHOW_TEXT);
  for (let was = null, t = walk.nextNode(); t; t = walk.nextNode()) {
    const el = t.parentNode;
    if (!t.data || el.localName === 'textarea' || el.ownerSVGElement || !el.checkVisibility()) continue;
    if (was && /[\p{L}\p{M}\d]$/u.test(was.data) && /^[\p{L}\d]/u.test(t.data)) glued.push(t);
    was = t;
  }
  for (const t of glued) t.data = '\u2061' + t.data;
  const apart = s => s.replace(/([^\s\u2062-\u2064])([\u2062-\u2064]*)\u2061/g, '$1 · $2').replace(/\u2061/g, '');
  for (const [mark, sel] of [['\u2064', '#minfo b'], ['\u2063', '.pk-d, #minfo .mk'], ['\u2062', '.iv-n + .iv-s']]) {
    for (const e of (at || document).querySelectorAll(sel)) if (!e.textContent.startsWith(mark)) e.prepend(mark);
  }
  // надписи у узлов на картах: в текст страницы они не идут — они подписи узлов (номер очереди перед названием — не в счёт)
  const nodes = [];
  for (const t of (at || document).querySelectorAll('svg text.mlab')) {
    const own = Array.from(t.childNodes).filter(c => !(c.classList && c.classList.contains('mord'))).map(c => c.textContent).join('').trim();
    if (own) nodes.push(own);
    t.textContent = '';
  }
  const out = {text: apart((at || document.body || {innerText: ''}).innerText), attrs: [], tips: [], svg: [], fields: [], nodes};
  const lang = el => el.closest('[data-lang], .lgm, .lgl');
  if (!at) out.attrs.push(document.title);
  for (const g of (at || document).querySelectorAll('optgroup[label]')) out.attrs.push(g.label);
  for (const el of (at || document).querySelectorAll('[title], [aria-label], [placeholder]')) {
    if (lang(el)) continue;
    // подсказка на коротком тексте — вместе с ним: английское название в подсказке местного — такая же пара
    const own = apart(el.textContent).replace(/[\u2062-\u2064]/g, '').trim().replace(/\s+/g, ' '), tip = el.getAttribute('title');
    if (tip && own && own.length < 100) out.tips.push(own + '\t' + tip); else if (tip) out.attrs.push(tip);
    for (const a of ['aria-label', 'placeholder']) if (el.getAttribute(a)) out.attrs.push(el.getAttribute(a));
  }
  for (const t of (at || document).querySelectorAll('svg title')) {
    if (!t.textContent) continue;
    // подсказка узла карты: первая строка — его название, дальше — что он даёт и пометки программы
    const at = t.parentElement && t.parentElement.classList && t.parentElement.classList.contains('mn') ? t.textContent.indexOf('\n') : -2;
    if (at === -2) { out.svg.push(t.textContent); continue; }
    out.nodes.push(at < 0 ? t.textContent : t.textContent.slice(0, at));
    if (at >= 0) out.svg.push(t.textContent.slice(at + 1));
  }
  for (const f of (at || document).querySelectorAll('input, textarea')) {
    if (['hidden', 'checkbox', 'radio', 'button', 'submit', 'range', 'number', 'color', 'file'].includes(f.type)) continue;
    if (f.value && f.offsetParent !== null) out.fields.push(f.value);
  }
  for (const t of glued) t.data = t.data.slice(1);
  return out;
}'''

# Что сделать на странице, чтобы показалось всё, что она показывает (как у hostile_pages): ничего не отмечается и не
# надевается, а план правится только на видах edit#… — в копии. Нажатие убирает раскрытое раньше (плитка раскрыта одна, порядок
# «Разбора» один), поэтому страница читается до нажатий и после каждого (__look).
ACTIONS = hp.PRESS + r'''
  const seen = window.__seen = {text: new Set(), attrs: new Set(), tips: new Set(), svg: new Set(), nodes: new Set(), fields: new Set()};
  const read = ''' + READ + r''';
  // буквы — какими их записала страница: заголовок «ORB OF ALCHEMY» — прописными его сделало оформление
  const plain = new CSSStyleSheet();
  plain.replaceSync('* { text-transform: none !important }');
  document.adoptedStyleSheets = [...document.adoptedStyleSheets, plain];
  window.__look = at => {
    const now = read(at);
    // строка — с той, что над ней: одно и то же название стоит то под своим местным, то само по себе
    const rows = now.text.split('\n').filter(x => x.trim());
    now.text = rows.map((x, i) => (rows[i - 1] || '') + '\n' + x);
    for (const k in seen) for (const line of now[k]) seen[k].add(line);
  };
  window.__look();
  if (kind === 'play') {
    await click('[data-open]', 60);
    await steps(15);
    await peep();
    await menus(15);
    await click('[data-map]', 8, 80);
    await click('[data-skill], [data-jump]', 30);
  } else if (kind === 'review') {
    await review(15);
  } else if (kind === 'craft') {
    await craft(15);
  } else if (kind === 'menu') {
    await header();
  } else if (kind === 'tiles') {
    await tiles(15);
  } else if (kind === 'skills') {
    await skills(15);
  } else if (kind === 'way') {
    await seek(15);
  } else if (kind === 'edit') {
    await tryout([tab()], 15);
  } else if (kind === 'admin') {
    // кнопок, которые уводят на другую вкладку, здесь нет: у каждой вкладки свой вид
    await trees(15);
    await cards(15);
  } else if (kind === 'list' || kind === 'tree' || kind === 'xp') {
    if (window.ovArm) { window.ovArm(2); await wait(600); }
  }
  return true;
})
'''

# Что собрать с вида: то, что на нём сейчас, и то, что стояло до нажатий и между ними (before).
COLLECT = '(() => { const now = (' + READ + r''')(), before = Object.assign({}, window.__seen);
  for (const k in before) before[k] = [...before[k]];
  return Object.assign(now, {before, met: window.__met || {}, unsaved: window.__unsaved || []});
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


def strings(x):
    """Все строки записи x (json), на любой глубине, — по строкам текста."""
    if isinstance(x, str):
        yield from (s.strip() for s in x.splitlines() if s.strip())
    for v in x.values() if isinstance(x, dict) else x if isinstance(x, (list, tuple)) else ():
        yield from strings(v)


def build_text(project):
    """Билд плана из комплекта текстом, знак в знак: «Редактор» правит файл построчно и не запишет тот, что записан иначе."""
    rec = planlib.scan(project / 'plans')[0]
    return buildplan.read_text(planfiles.part_paths(rec['path'], rec['manifest'])['build'])[0]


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


def trial_log(cat, route, build, client, upto, geo, now=None, name=HERO, pace=90):
    """Строки лога героя name: от первого шага маршрута до шага upto, по pace секунд на шаг, на языке клиента client."""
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
    t = (now or time.time()) - (pace + 5) * (end + 2) - 60
    stamp = lambda x: time.strftime('%Y/%m/%d %H:%M:%S', time.localtime(x))      # noqa: E731
    lines = [stamp(t) + ' 1 a [INFO Client 1] [HTTP2] User agent: PoE poe2_production/tags/%s Windows x64' % TAG]
    level, queue = 1, list(plain)
    for i, s in enumerate(steps[:end + 1]):
        code = s.get('zone')
        if code and code in cat_areas:
            t += pace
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
                lines.append(stamp(t) + ' 1 a [INFO Client 1] : ' + level_t.format(name, word, level))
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
    """Пробная папка одного языка клиента: библиотека с планом из комплекта (пришёл с программой) и вторым, присланным, фильтры,
    настройки игры с языком клиента, лог. До героя HERO играли тремя: одна шла по второму плану и погибла, другую удалили и создали
    снова под тем же именем."""
    for d in ('plans', 'runs', 'archive', 'OnlineFilters', 'logs'):
        (out / d).mkdir(parents=True, exist_ok=True)
    route, build, groups, uid = bundled(project)
    data = hostile.bundle(route, build, groups, title=build.get('title') or 'Plan', uid=uid)
    data['build'] = build_text(project)
    pid = planlib.add(out / 'plans', data, '', uid=uid, extra={'received': {'file': '', 'at': planlib.stamp_text(), 'by': 'program'}})
    other = planlib.add(out / 'plans', hostile.bundle(route, dict(build, title='Qx'), groups, title='Qx', uid=uid[::-1]), 'qx.json')
    codes = sorted({s['filter'] for s in route.get('steps') or [] if s.get('filter') and s['filter'] != 'none'})
    for i, code in enumerate(codes, 1):
        (out / 'OnlineFilters' / code).write_text('#name:Qx %d\n#type:filter\nShow\n' % i, encoding='utf-8')
    (out / 'config.ini').write_text('[UI]\nitem_filter=%s\nlanguage=%s\n' % (codes[0] if codes else 'None', client),
                                    encoding='utf-8')
    heroes, now, steps = [], time.time(), [s.get('id') for s in route['steps']]
    end = steps.index(upto) if upto in steps else len(steps) - 1
    for name, share, pace, plan in ((HERO, 1, 90, pid), ('Lyra', 2, 100, pid), ('Lyra', 4, 100, pid), ('Vega', 3, 80, other)):
        lines = trial_log(cat, route, build, client, steps[end // share], geo, now, name, pace)
        if name == 'Vega':
            slain = gamedata.log_msgs(cat).get(client, {}).get('PlayerSlain') or '{0} has been slain.'
            lines.append(time.strftime('%Y/%m/%d %H:%M:%S', time.localtime(now)) + ' 1 a [INFO Client 1] : ' + slain.format(name))
        heroes.insert(0, (lines, plan))
        now = core.line_ts(lines[0]) - 3600
    hp.play(out, heroes)
    return sum(len(lines) for lines, _ in heroes)


class Trial:
    """Пробный забег на ходу: дела героя, без которых части видов показать нечего."""

    def __init__(self, port, out, project, words):
        self.port, self.out, self.project, self.words = port, out, project, words
        self.log = out / 'logs' / 'Client.txt'
        self.mine = hp.Mine(port)       # копия плана, которую герой правит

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
        step = hp.first_map(bundled(self.project)[0])
        if step:
            hp.go(self.port, step)
        else:
            print('  карт в плане нет: виды карт — на прежнем шаге', flush=True)

    def learn(self):
        """Герой огранил каждое умение, которое план назвал к этому шагу, и ни одного не снял: окну F2 есть чему прибавить уровень и
        гнездо, «Игре» — что снять. В то, где камней поддержки ждут больше всего, он вставил два, в руку взял жезл, и в его умение — ещё
        один: в плане этого умения нет. Чего программа не приняла, того на видах не было бы: проверка на этом кончается."""
        route, build = bundled(self.project)[:2]
        at = {s.get('id'): i for i, s in enumerate(route['steps'])}
        now = at[hp.state(self.port)['step']['id']]
        mark = lambda **deed: hp.post(self.port, '/api/mark', deed).get('ok')      # noqa: E731
        must = lambda what, ok: ok or hp.stop('герой не взял: ' + what)             # noqa: E731
        took = {}
        for g in build['goals']:
            if g.get('kind') == 'skill' and at.get(g.get('need'), 0) <= now:
                en = core.english_name(g['title'])          # две цели об одном умении программа вправе свести в одну
                took[en] = mark(goal=g['id'], status=2) or took.get(en)
        for en, ok in took.items():
            must(en, ok)
        rows = [[p['next'] for p in r['parts'] if p['key'] != 'level' and p.get('next')] for r in hp.state(self.port)['holders']
                if (r.get('socks') or {}).get('by') == 'orb' and r['base'].get('have')]
        for part in max(rows, key=len, default=[])[:2]:
            must(part['title'], mark(goal=part['id'], status=2))
        if hp.put_on(self.port, self.out, self.words.item('Attuned Wand', 'normal')):
            skill = (hp.state(self.port).get('itemSkills') or [{}])[0].get('skill')
            supports = [g['title'] for g in build['goals'] if g.get('kind') == 'support'] + ['Brutality I']
            must('камень в умение жезла', any(mark(socket={'skill': skill, 'support': x, 'on': True}) for x in supports))
        else:
            print('  жезл не надет, места нет: и камней в его умении не будет', flush=True)

    def said(self, cat, lang):
        """Строки самого плана, которых программа на язык lang не переведёт: в полях правки они стоят, как записаны. Названиям из
        игры и словам программы перевод есть — их поле показывает на языке страницы."""
        shown = i18n.Names(lang, cat, {}, gamedata.names_pack(cat, lang))
        return frozenset(x for x in strings(bundled(self.project)[:2]) if lang == i18n.SOURCE or shown.of(x) == x)

    def people(self):
        """Что назвали люди: план (он первый), героев, фильтры, найденную вещь, — и что вписывает сама проверка."""
        return (bundled(self.project)[1].get('title') or HERO, HERO, 'Nova', 'Vega', 'Lyra', 'Zzyzx', 'Qx', 'TrialAa', 'TrialAa1', 'qzqz')

    def another(self):
        """Новый герой, а планов два: программа спрашивает, по какому он идёт. Скопированное игрок убрал: иначе окно вещи стояло
        бы на странице ещё минуту, и слова вида зависели бы от скорости машины. О прежнем герое он сказал, что того больше нет."""
        hp.post(self.port, '/api/mark', {'wear': {'drop': True}})
        lyra = next(r['id'] for r in hp.state(self.port, '/api/plans')['runs'] if r['name'] == 'Lyra' and r['fate'] == 'alive')
        hp.post(self.port, '/api/mark', {'gone': {'run': lyra, 'on': True}})
        self.mine.leave()
        lines, levels = self.told()
        born = max(i for i, x in enumerate(lines[:levels[0]]) if ' User agent: ' in x)
        self.tell([x.replace(HERO, 'Nova') for x in lines[born + 1:levels[0] + 1]],
                  lambda v: (v.get('plans') or {}).get('ask'), 'программа не спросила о плане нового героя')

    def own(self):
        """Слова самих вещей: их страница на любом языке показывает, как написал клиент, — имя волшебного предмета и строки
        свойств (в копии — под своими заголовками «{ … }», вставка и зачарование — с пометкой в конце), без разброса «(60-79)»."""
        out = set()
        for name in (*GEAR, *FOUND):
            rows = self.thing(name).splitlines()
            out |= {rows[2]} if rows[1].endswith(self.words.rarities['magic']) else set()
            for i, x in enumerate(rows):
                if x.endswith((' (rune)', ' (enchant)')):
                    out.add(RE_SPREAD.sub('', x.rpartition(' (')[0]))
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
SPACED = LAT + 'А-Яа-яЁё'         # письмо с пробелами между словами; японское и тайское название стоит и посреди слитной строки
RE_WORD = re.compile(r"[%s][%s0-9'’\-]*" % (LAT, LAT))
RE_PHRASE = re.compile(r"[%s][%s0-9'’\-]*(?:(?:, |: | )[%s][%s0-9'’\-]*)*" % (LAT, LAT, LAT, LAT))
RE_SPREAD = re.compile(r'(?<=\d)\([\d.,-]+\)')                 # разброс числа в строке предмета: «+61(60-79)»
# Японское, корейское и тайское слово стоит к латинскому вплотную, и для \w, \b и \S оба — одно слово: где кончается латинское, сказано прямо.
# Вместо слова — запись программы, знаки HTML («&#39;», «<b>»), несобранная разметка игры («[Rarity|nadirlik}») или её служебная вещь
RE_BROKEN = re.compile(r'\[object \w+\]|undefined|NaN|%%[sd](?![%s])' % LAT
                       + r'|\{\d\}|&(?:[a-z]+|#\w+);|</?[a-z][^<>]*>|\[DNT[^\]]*\]|\[?[^\s|\[\]]*[^\W\d_]\|[^\W\d_][^\s|\[\]]*[\]}]?')
RE_CODE = re.compile(r'(?<![%s\d_/\\.])[A-Z][a-z]+(?:[A-Z][a-z]*)+(?![%s\d_/\\]|\.\w)' % (LAT, LAT))      # код вещи: «LiquidEnvy», «AssassinCoin»
RE_OPTION = re.compile(r'^(?:\d+(?:\)| ·)|[^\d:]+ \d+:) ')         # номер варианта узла атласа: «1) …», «1 · …», «вариант 2: …»
LONE = r'(?!(?<=[IVX\d])[IVX\d])'      # за «Brutalität I» не идёт ещё одна «I»: то была бы другая вещь
# английское в скобках за местным: и того названия, которого нет в таблицах игры
RE_BESIDE = re.compile(r'([^\W\d_%s][^·→+:()]*)\([^()]*\)' % LAT)
# Окно «О программе» на любом языке пишет это по-английски
ABOUT = (about.NAME, about.AUTHOR, about.ATTRIBUTION, *about.LEGAL, 'Path of Exile',
         "This product isn't affiliated with or endorsed by Grinding Gear Games in any way")
RE_MARK = re.compile(r'[IVX]+|[A-Za-z]{1,2}\d*')               # не слово, а знак: «II», «T13», «F2», «x»
# Письмо не латиницей: английское слово на такой странице видно и тогда, когда названием из игры оно не было
OTHER = ('ru', 'ja', 'ko', 'th')
# адрес, папка Windows, папка программы — её имя со строчной («backup/removed»), файл. «Ring/Belt» и «武器のパーツ1/3» — не путь
RE_PATH = re.compile(r'https?://[!-~]+|[\w.~%:-]*\\[!-~…]*|(?<!\w)[a-z][\w.~-]*/[\w./~%-]*|[\w.~-]+\.(?:txt|json|exe|md|ini)\b', re.ASCII)
RE_ID = re.compile(r'(?<![\w-])[a-z][a-z\d]*_[\w+%-]+', re.ASCII)      # код узла или свойства: «jewel_slot1969», «spell_damage_+%»
RE_ZONE = re.compile(r'\w+_\w+', re.ASCII)                             # код зоны страница пишет нарочно: «G_Endgame_Town»


class Named(dict):
    """{английское название: местное} — те, что одни, без местного, стоят на странице не на том языке. Что клиент хоть у одной вещи
    оставил без перевода, верно и по-английски: местное у такого — оно само. every — {название: все его местные имена}: одно английское
    носят и разные вещи — узел «Convalescence» («Выздоровление») и камень («Оздоровление»). gems — {камень: его имена}; molds — [(начало,
    конец, местный шаблон)] камней, в которых сидит монстр: «Spectre: {0}»; pairs — {название: слова, верные только рядом с ним}: класс
    предмета («Körperrüstungen (Body Armour)»), защита базы («Энергощит (Energy Shield)»), монета Просперо в падеже; alone — те из них,
    что сами по себе не на том языке; whole — {первое слово: [названия, которые RE_PHRASE целиком не берёт]}: «Sic 'Em»; locals — все
    местные имена; latin и words — на странице с другим письмом (OTHER): {первое слово: [что клиент этого языка сам пишет латиницей]} и
    латинские слова перевода программы."""
    every, gems, molds, pairs, alone, whole, locals, latin, words = {}, {}, (), {}, {}, {}, frozenset(), {}, frozenset()

    def of(self, en, gem=False):
        """Все местные имена названия en; gem — только имена камня. Пусто — такого названия игра не знает."""
        for head, tail, local in self.molds:
            inner = en[len(head):len(en) - len(tail)]
            if inner and en == head + inner + tail:
                return {local.replace('{0}', x) for x in self.of(inner) or (inner,)}
        return self.gems.get(en, set()) if gem else self.every.get(en) or ({self[en]} if en in self else set())

    def beside(self, en, ore=False):
        """Имена, рядом с которыми английское en верно; ore — в окне F2 о ресурсе, где камень зовётся только именем камня."""
        return ore and self.of(en, True) or self.of(en) | self.pairs.get(en, set())

    def tail(self, text):
        """Самое длинное местное имя, которым text кончается."""
        return next((text[i:] for i in range(len(text)) if text[i:] in self.locals and stands(text[i:], text[max(0, i - 1):], '$')), '')

    def strange(self, text, left, people=()):
        """Латинские слова в text, которых на странице с другим письмом не писали ни перевод программы, ни клиент игры, ни люди. left — тот
        же text, где узнанное закрыто точками: клиент пишет «Endurance, Frenzy, Power Charge» целиком, а «Endurance» — ещё и название."""
        runs, at = [], 0
        while m := RE_WORD.search(text, at):
            word, at = m.group().rstrip("'’"), m.end()
            hit = next((x for x in (*self.latin.get(word, ()), *people) if text.startswith(x, m.start())
                        and not goes_on(text, m.start() + len(x))), '')
            if hit:
                at = m.start() + len(hit)
            elif not (left[m.start()] == '·' or word in self.words or RE_MARK.fullmatch(word)):
                if runs and not text[runs[-1][1]:m.start()].strip(' ,:'):
                    runs[-1][1] = at
                else:
                    runs.append([m.start(), at])
        return [text[a:b].rstrip("'’") for a, b in runs]


def stands(name, text, end=''):
    """Стоит ли name в text с начала слова; end — чем он там кончается ('$' — вместе со строкой)."""
    return re.search('(?<![%s])%s%s' % (SPACED, re.escape(name), end), text, re.I)


def goes_on(text, at):
    """Идёт ли латинское слово дальше места at: тайское и японское пишут и вплотную за ним."""
    return re.match('[%s0-9]' % LAT, text[at:at + 1])


def english_names(cat, geos):
    """Английские названия игры — на какой бы её язык они ни были переведены."""
    out = {a['name'] for a in ((cat or {}).get('areas') or {}).values() if isinstance(a, dict) and a.get('name')}
    out.update(n[4] for geo in geos for n in (geo or {}).get('nodes') or () if isinstance(n, list) and len(n) > 4 and isinstance(n[4], str))
    for lang, layer in ((cat or {}).get('lang') or {}).items():
        out.update(en for part in ('bases', 'gems', 'heroClasses') for en in layer.get(part) or ())
        out.update(en for x in (layer.get('uniques') or {}).values() for en in (x if isinstance(x, list) else [x]))
        out.update((gamedata.names_pack(cat, lang) or {}).get('names') or ())
    return out


def game_names(cat, lang, geos):
    """Named: английские названия из игры и их имена на языке lang — зоны, узлы деревьев (по id), базы, камни, уникальные предметы,
    классы героя и всё, что знают таблицы игры этого языка (names-<язык>)."""
    if lang == 'en':
        return Named()
    out, every = {}, {}

    def put(en, loc):
        if isinstance(en, str) and isinstance(loc, str) and loc:
            out.setdefault(en, loc)
            every.setdefault(en, set()).add(loc)
    layer = ((cat or {}).get('lang') or {}).get(lang) or {}
    pack = gamedata.names_pack(cat, lang) or {}
    for code, a in ((cat or {}).get('areas') or {}).items():
        loc = (layer.get('areas') or {}).get(code)
        if isinstance(a, dict) and a.get('name') and loc:
            put(a['name'], loc)
    nodes = pack.get('nodes') or {}
    for geo in geos:
        for n in (geo or {}).get('nodes') or ():
            if isinstance(n, list) and len(n) > 4 and nodes.get(n[0]):
                put(n[4], nodes[n[0]])
    for part in ('bases', 'gems', 'heroClasses'):
        for en, loc in (layer.get(part) or {}).items():
            put(en, loc)
    # базу клиент зовёт и именами других её записей (basesOther): предмет в окне назван именем, что стоит на нём самом
    for en, more in (layer.get('basesOther') or {}).items():
        for loc in more:
            put(en, loc)
    for loc, en in (layer.get('uniques') or {}).items():
        for e in (en if isinstance(en, list) else [en]):
            put(e, loc)
    for en, loc in (pack.get('names') or {}).items():
        put(en, loc)
    # слово, которым пользуется сам перевод программы на этот язык («Build» в немецком и португальском), — не чужое. Название в
    # скобках — вторая половина пары «Местное (English)»: словом перевода оно от этого не стало. И слово, которое стоит уже в
    # русском тексте («редкость — Normal, Magic»), перевод не выбирал: words — и такие
    own, words, tab = set(), set(), i18n.table(lang if lang != i18n.SOURCE else 'en') or {}
    for part in ('texts', 'plan'):
        for text, said in (tab.get(part) or {}).items():
            here = set(RE_WORD.findall(text))
            for phrase in RE_PHRASE.findall(RE_PAREN.sub(' ', str(said))) if lang != i18n.SOURCE else ():
                fresh = set(RE_WORD.findall(phrase)) - here
                own |= fresh | ({phrase} if fresh else set())
            words |= set(RE_WORD.findall(RE_PAREN.sub(' ', text)))
    # местное, которое отличается от английского только знаками («Mana :» во французских строках интерфейса), — то же слово
    same = lambda en, loc: re.sub(r'[\s:：.,]+', '', loc) == re.sub(r'[\s:：.,]+', '', en)      # noqa: E731
    names = Named((en, en if any(same(en, x) for x in every[en]) else loc) for en, loc in out.items()
                  if len(en) >= 3 and RE_WORD.match(en) and en not in own)
    # камень зовут и именами других его записей в игре (gemsOther): умение с тем же английским названием бывает названо иначе
    gems, other = layer.get('gems') or {}, layer.get('gemsOther') or {}
    names.every, names.gems = every, {en: {loc, *(other.get(en) or ())} for en, loc in gems.items() if isinstance(loc, str) and loc}
    for en, locs in names.gems.items():
        every.setdefault(en, set()).update(locs)
    names.molds = [(*en.split('{0}'), loc) for en, loc in gems.items() if en.count('{0}') == 1 and '{0}' in str(loc)]
    names.pairs, names.whole, names.latin = {}, {}, {}
    for en, loc in [(en, loc) for loc, en in (layer.get('classes') or {}).items()] + [
            (core.english_name(x['title']), x['name']) for x in coins.options(cat, lang)] + [
            x for one, two in zip(buildplan.kinds(cat, 'en'), buildplan.kinds(cat, lang))
            for x in zip(one['label'].split(' / '), two['label'].split(' / '))]:
        names.pairs.setdefault(en, set()).add(loc)
    names.alone = {en: locs for en, locs in names.pairs.items() if len(en) >= 3 and en not in own and not any(same(en, x) for x in locs)}
    names.locals = frozenset(x for part in (every, names.pairs) for locs in part.values() for x in locs)
    if lang in OTHER:
        names.words = frozenset(own | words | set((cat or {}).get('areas') or ()))
        client = {en for en in english_names(cat, geos) if en in (every.get(en) or names.pairs.get(en) or (en,))}
        client.update(x for s in names.locals for x in RE_PHRASE.findall(s))
        client.update(x for part in ('stats', 'less') for forms in (layer.get(part) or {}).values() for s in forms for x in RE_PHRASE.findall(s))
        client.update(x for s in ABOUT for x in RE_PHRASE.findall(s))
        for x in sorted(client, key=len, reverse=True):
            if m := RE_WORD.search(x):
                names.latin.setdefault(m.group().rstrip("'’"), []).append(x[m.start():])
    for en in names:
        if not (RE_PHRASE.fullmatch(en) or re.search(r'[(){}]|:$', en)):
            names.whole.setdefault(RE_WORD.match(en).group(), []).append(en)
    return names


def thing_codes(cat):
    """Коды, которыми данные игры зовут вещи и классы: название без пробелов («LiquidEnvy») и сам класс («AssassinCoin»). На странице
    любого языка, и английской, вместо кода стоит название."""
    out = set()
    for layer in ((cat or {}).get('lang') or {}).values():
        out.update(re.sub('[^A-Za-z]', '', en) for part in ('bases', 'gems') for en in layer.get(part) or ())
        out.update(cid for cid in (layer.get('classes') or {}).values())
    return frozenset(x for x in out if RE_CODE.fullmatch(x))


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
    for name in ('treestats.%s.json' % lang, 'atlasstats.%s.json' % lang):
        try:
            out.update(strings(json.loads((Path(planner) / 'static' / name).read_text(encoding='utf-8'))))
        except (OSError, ValueError):
            continue
    return frozenset(out)


def chunks(res):
    """Строки вида: (где, строка, местное название над ней) — текст страницы по строкам, подсказки, подписи узлов на картах, поля;
    сначала те, что на нём сейчас, потом те, что стояли до нажатий и между ними (before). У подсказки на тексте (tips) строка —
    «текст, табуляция, подсказка». Название над строкой — у второй строки под ним (UNDER) и у «(English)», у камня в окне F2 — с
    пометкой GEM."""
    for state in (res, res.get('before') or {}):
        text = state.get('text') or ''
        if isinstance(text, str):
            text = [x.strip() for x in text.splitlines() if x.strip()]
            text = ['\n'.join(x) for x in zip([''] + text, text)]
        for x in text:
            over, _, line = x.partition('\n')
            bare = lambda s: re.sub('[%s]' % (NODE + UNDER + GEM), '', s).strip()      # noqa: E731
            under = UNDER in line or RE_PAREN.fullmatch(bare(line))
            yield 'nodes' if NODE in line else 'text', bare(line), GEM + bare(over) if GEM in line else bare(over) if under else ''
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


def wrong_words(res, lang, names, allow=(), nodes=None, game=frozenset(), own=(), said=frozenset(), ore=False, codes=frozenset(),
                people=()):
    """Слова не на языке lang в собранном с вида res: [{kind: 'cyr' | 'name' | 'latin' | 'broken', word, where, line}]. nodes — названия
    узлов по id (node_names): подпись узла на карте (where = 'nodes') сверяется с ними; game — строки узлов, текст
    самой игры на этом языке (node_lines): такая строка с названиями не сверяется, и под номером варианта; own — слова самих вещей (Trial.own): они —
    на языке клиента; said — слова самого плана без перевода (Trial.said): в поле, где его правят, они стоят, как записаны. Английское
    название носят и разные вещи (Named): рядом с именем любой из них оно верно. Но ore — окно F2 говорит, куда вложить ресурс: камень
    оно обязано назвать именем камня, одного ли его или в паре «Местное (English)». codes — коды вещей (thing_codes): 'broken'. people —
    что назвали люди (Trial.people), первым — план: прочая латиница на странице с другим письмом (OTHER) — 'latin'."""
    found, nodes, names = [], nodes or {}, names if isinstance(names, Named) else Named(names)
    langs, local = {x['name'] for x in i18n.languages()}, names.locals or set(names.values())
    own, rows = sorted(own, key=len, reverse=True), list(chunks(res))
    # «Ricochet I» французского клиента — это «Chain I», а по-английски так зовут другой камень. Под ним стоит «(Chain I)»: верно
    paired = {over for _, line, over in rows if RE_PAREN.fullmatch(line) and over in names.of(line[1:-1])}
    for where, line, over in rows:
        gem, over = over.startswith(GEM), over.lstrip(GEM)

        def odd(en, right):
            found.append({'kind': 'name', 'word': en, 'want': ' / '.join(sorted(right)), 'where': where, 'line': line[:160]})
        ours = lambda x: x in game or RE_OPTION.sub('', x) in game      # noqa: E731
        for m in RE_BROKEN.finditer(line):
            # в своей строке игра и сама ошибается в разметке: «[Rarity|nadirlik}» так и стоит в её файле
            if not ('|' in m.group() and m.group()[-1] != ']' and ours(line)):
                found.append({'kind': 'broken', 'word': m.group(), 'where': where, 'line': line.replace('\t', ' · ')[:160]})
        if where == 'fields' and line in said and line not in names:
            continue
        if where == 'tips':
            on, _, line = line.partition('\t')
            if any(on in (x, modsref.of_name(x, lang)) for x in names.of(line)):
                continue                    # пара «Местное (English)»: английское — в подсказке местного, хоть и в падеже
            where = 'attrs'
        if people:
            line = line.replace(people[0], ' ')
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
        if line not in names and ours(line):
            continue
        for m in (*RE_CODE.finditer(line), *RE_ID.finditer(RE_PATH.sub(' ', line))) if codes else ():
            # подсказка из одних кодов («spell_damage_+%») у своего свойства — нарочно; код посреди фразы — нет
            if m.group() in codes or m.re is RE_ID and re.search(r'[^\W\d_]', RE_ID.sub(' ', line)):
                found.append({'kind': 'broken', 'word': m.group(), 'where': where, 'line': line[:160]})
        if line in paired or not (names or where == 'nodes' and nodes):
            continue
        rest = line
        en, _, step = line.partition(' · ')
        if gem and names.of(en, True):          # вторая строка под именем камня: «Viper Strike · 1 → 14»
            rest = step
            if over.lower() not in {x.lower() for x in names.of(en, True)} and en not in allow:
                odd(en, names.of(en, True))
        # «Местное (English)» — пара: уходит целиком. И у местного бывают скобки: «宝飾職人のオーブ (上級) (Greater Jeweller's Orb)»
        at = 0
        while m := RE_PAREN.search(rest, at):
            before, en = rest[:m.start()].rstrip(), m.group()[1:-1]
            near = before or over
            hit = max((x for x in names.beside(en, ore) if stands(x, near, '$')), key=len, default='')
            other = names.tail(near) if hit else ''         # «Zeitverlorener Rubin (Ruby)»: перед скобкой — имя другой вещи
            if len(other) > len(hit) and en not in allow:
                odd(en, names.beside(en, ore))
            rest, at = (before[:len(before) - max(len(hit), len(other))] + ' ' + rest[m.end():], 0) if hit else (rest, m.end())
        rest = left = RE_ZONE.sub(' ', RE_ID.sub(' ', RE_PATH.sub(' ', rest)))

        def named(en, at):
            """Название ли из игры то, что стоит в rest с места at: None — нет, иначе — чем ему там быть; пусто — стоит верно."""
            # в скобках английскому хватает своего местного где-нибудь перед ними, и с другой буквы: «Сапоги · Броня (Boots · Armour)»
            near = rest[:at]
            near = near + ' ' + over if near.count('(') > near.count(')') else ''
            # подпись узла верна, когда это имя узла на языке страницы — у одного из узлов с этим английским названием, а камень в
            # окне F2 — когда это имя камня; своё английское среди них — клиент оставил его без перевода, но не рядом с чужим
            stone = ore and names.of(en, True)
            right = (nodes.get(en) if where == 'nodes' else stone) or ({names[en]} if en in names else names.alone.get(en, ()))
            # разрешено или стоит второй строкой под своим местным названием: начинает её («Viper's Bite · новое») или, в
            # карточке узла, кончает («Атлас · значимый · Rotting Bones»)
            fine = en in allow or near and not stone and any(stands(x, near, LONE) for x in names.beside(en)) or over and any(
                line.startswith(en) and over.startswith(x) and over[len(x):][:2] in ('', ' ·', ' (')
                or over == x and line.endswith(' · ' + en) for x in names.of(en))
            return () if fine or en in right and not (stone and near) else right or (() if en in local else None)
        # Название из игры — целая латинская фраза или её часть между «, » и «: » («Ancient Ruin: Ring», «A Solid Plan, Weapon Mastery:
        # Ruin»), а не слово внутри неё: «Elemental» в «Elemental Offering» или «Passage» в немецком «Lichtlose Passage» — не оно
        at = 0
        while m := RE_PHRASE.search(rest, at):
            whole = max((x for x in names.whole.get(RE_WORD.match(m.group()).group(), ()) if rest.startswith(x, m.start())
                         and not goes_on(rest, m.start() + len(x))), key=len, default='')
            parts = [whole] if whole else [m.group()] + [m.group()[:x.start()] for x in re.finditer(', |: ', m.group())][::-1]
            for part in parts:
                en, at = part.rstrip("'’"), m.start() + len(part)
                right = named(en, m.start())
                if right is not None:
                    left = left[:m.start()] + '·' * len(part) + left[at:]
                    if right:
                        odd(en, right)
                    break
        if names.latin:
            left = RE_BESIDE.sub(lambda m: m.group(1) + '·' * (m.end() - m.end(1)), left)
            for word in names.strange(rest, left, people):
                if word not in allow and word not in codes:
                    found.append({'kind': 'latin', 'word': word, 'want': '', 'where': where, 'line': line[:160]})
    return found


# --- проход ------------------------------------------------------------------------------------------------

def visit(dt, port, url, kind, item=None, out=None):
    """Вид; item — что герой скопировал перед ним. Вид вещи и правка плана не отстаивают пауз: перерисовывают их только
    нажатия и ответы программы, а их вид дожидается."""
    if item is not None and not hp.lay(port, out, item):
        return {'late': 'программа не взяла скопированное', 'ready': False}
    pauses = {'before': 0, 'after': 0} if item is not None or kind == 'edit' else {}
    res = hp.read_view(dt, port, url, kind, ACTIONS, COLLECT, item is not None, **pauses)
    if not (res['late'] or (res.get('text') or '').strip()):
        res['late'] = 'на странице нет текста'       # герой стоит на шаге --upto: показать есть что каждому виду
    # страница упала или не записала правку: чего она не показала, не прочитано
    res['late'] = res['late'] or ' '.join(''.join(hp.thrown(dt)[:1] or res.get('unsaved') or ()).split())
    res['ready'] = not res['late']
    return res


SKILL = 'умение в ответе окна F2'


def run_client(args, project, planner, cat, geos, client, langs, views):
    out = Path(tempfile.mkdtemp(prefix='langpages-%s-' % client, dir=args.out))
    n = prepare(out, project, cat, client, args.upto, geos[0])
    port = args.port or hp.free_port()
    server = hp.start_server(planner, out, port, Path(args.data_root))
    chrome, ws = hp.start_chrome(out)
    rows = []
    try:
        dt = hp.DevTools(ws)
        hp.set_page(dt)
        trial = Trial(port, out, project, itemtext.Client(cat, client))
        own, people = trial.own(), trial.people()
        words = {lang: (game_names(cat, lang, geos), node_names(cat, lang, geos), node_lines(planner, lang), trial.said(cat, lang)) for lang in langs}
        codes = thing_codes(cat)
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
                names, nodes, game, plan = words[lang]
                for name, url, kind, thing in scene:
                    if url == '/':
                        time.sleep(max(0, stone - time.monotonic()))        # иначе слова вида зависели бы от скорости машины
                    if kind == 'edit':
                        trial.mine.take()
                    if kind == 'skills':        # прошлый язык кончил окном F2: его ответ стоял бы на «Игре» ещё минуту
                        hp.post(port, '/api/mark', {'wear': {'drop': True}})
                    res = visit(dt, port, url, kind, thing and trial.thing(thing), out)
                    if thing == 'waystone':
                        stone = time.monotonic() + STONE_STAYS
                    bad = wrong_words(res, lang, names, args.allow, nodes, game, own if thing or kind == 'skills' else (),
                                      plan if kind == 'edit' else (), thing in ORES or thing in ALIKE, codes, people)
                    dumb = False
                    if name.startswith('ov=gem:'):      # ответ без умения — отказ: названий камней на нём нет
                        dumb = not any(over.startswith(GEM) for *_, over in chunks(res))
                        res['met'] = dict(res.get('met') or {}, **{SKILL: not dumb})
                    rows.append({'client': client, 'lang': lang, 'view': name, 'ready': res['ready'], 'late': res['late'],
                                 'chars': len(res.get('text') or ''), 'found': bad, 'met': res.get('met') or {}})
                    uniq = sorted({(b['kind'], b['word']) for b in bad})
                    said = (['не на том языке: %d — %s' % (len(uniq), ', '.join(w for _, w in uniq[:6]))] if uniq else []) + (
                        ['умение не названо'] if dumb else []) + ([] if res['ready'] else ['СТРАНИЦА НЕ ГОТОВА: ' + res['late']])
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
    met = [r.pop('met') for r in report['rows']]
    report['absent'] = hp.absent(met) if len(views) == len(VIEWS) else []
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
    return 2 if not_ready or report['failures'] or report['absent'] else (1 if total else 0)


if __name__ == '__main__':
    sys.exit(hp.exit_code(main))
