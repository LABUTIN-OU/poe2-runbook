# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Паспорт вещи: всё, что на ней есть, суммой по статам героя.

Билду нужны не аффиксы, а итог: сколько здоровья, сопротивления холоду, духа даёт вещь целиком. Один
и тот же стат приходит с вещи разными путями — чистым аффиксом, гибридом («броня и здоровье»),
собственным свойством базы, руной в гнезде, свойством самой вещи («Броня: 358»). Паспорт складывает
их все. Что считать статом и из каких свойств игры он складывается — таблица каталога (stats); какая
строка текста какому свойству игры отвечает — слой языка каталога. Поэтому паспорт не зависит ни от
плана, ни от языка клиента.

Свойства, которые меняют саму вещь («+36 к броне» на доспехе, «% увеличение духа» на скипетре), в сумму
не идут: они уже внутри числа из блока свойств вещи — в сумму идёт оно. Числа оружия (урон удара, атак в
секунду) — своей записью паспорта (weapondmg): урон оружия складывается из нескольких строк подсказки разом.
"""
import functools
import math
import re

import hands
import weapondmg

RE_SIGN = re.compile(r'[+\-−]#')
RE_MINUS = re.compile(r'^[^#]*[-−]#')
RE_INT = re.compile(r'\d+')
RE_PLACE = re.compile(r'#|\d+(?:[.,]\d+)?')     # в форме строки: место числа или число самого текста («… в радиусе 3 м»)
RE_NOTE = re.compile(r'\([^)]*\)')      # пометка в скобках: (augmented)
UNMET = '(unmet)'      # пометка игры у требования, до которого герою не хватает: «94 (unmet) Сила»; у клиента на любом языке — одна
RE_COLON = re.compile(r'\s*[:：]\s*')     # «Броня: 358»; в китайском и японском клиенте двоеточие широкое
RE_LIST = re.compile(r'[,，、]')           # «Уровень 36, 54 Сила»: запятая — и восточная тоже
SOURCES = {'explicit': None, 'implicit': 'implicit', 'rune': 'rune', 'enchant': 'enchant', 'unique': 'unique'}
FLASK_CLASSES = ('LifeFlask', 'ManaFlask', 'UtilityFlask')      # классы игры флакона жизни, маны и оберега
WORN = ('Body Armour', 'Helmet', 'Gloves', 'Boots', 'Belt', 'Amulet', 'Ring', 'Quiver', 'Focus')    # надетое без оружия и щитов
RE_LEVEL = re.compile(r'gem_level_\+$')     # свойство игры «+# к уровню всех … умений» (spell_skill_gem_level_+)
# строки самоцвета, что усиливают свойства его стороны: сами герою ничего не дают, они — внутри чисел этих свойств (modeffect)
LIFTS = {'local_non_unique_item_explicit_prefix_mod_magnitudes_+%': 'prefix',
         'local_non_unique_item_explicit_suffix_mod_magnitudes_+%': 'suffix'}
BLANK = '\u3164'                            # невидимый знак, с которого португальский клиент начинает «+53% de dano» — «больше»
SHARED_MAX = 4096                           # паспортов «долей» в памяти shared, не больше


RE_MARK = re.compile(r'\[(?:[^\[\]]*\|)?([^\[\]|]*)\]')            # разметка игры: [Ключ|слово], [Ключ]; слов два — последнее
RE_MARK_OUT = re.compile(r'\[[A-Za-z]\w*\]\|?([^\[\]{}|]+)\]')     # слово осталось за скобкой ключа: «[Block]막아낼]»
RE_MARK_KEY = re.compile(r'[\[{]?[A-Za-z]\w*\|')                   # ключ без пары: «[CullingStrike|…», «{Fire|…», «Cold|…»


def unmark(text):
    """Текст без разметки игры: «[Resistances|холоду]» → «холоду», «[Spirit]» → «Spirit». В самом переводе игры разметка местами
    сломана — скобка потеряна, лишняя, не та или вложена («[CullingStrike|İnfaz Darbesi», «{Fire|fogo]»; 33 фразы версии
    1.0.1.2), — и от неё тоже остаётся одно слово. Места чисел («{0:+d}») — как были."""
    s = text or ''
    if not any(c in s for c in '[]|'):
        return s
    if s.count(']') > s.count('['):
        s = RE_MARK_OUT.sub(r'\1', s)
    while True:
        bare = RE_MARK.sub(r'\1', s)
        if bare == s:
            break
        s = bare
    return re.sub(r'[\[\]|]', '', RE_MARK_KEY.sub('', s)) if any(c in s for c in '[]|') else s


@functools.lru_cache(maxsize=4096)
def cut_line(text):
    """Строка подсказки «Броня: 358» — [слово, значение]; двоеточия нет — [строка]. Одни и те же строки счёт крафта читает
    тысячи раз."""
    return tuple(RE_COLON.split(text or '', maxsplit=1))


def norm(shape):
    """Форма строки без знака перед числом: «+# к броне» и «# к броне» — одна строка. Перенос строки и пробелы вокруг него —
    просто пробел: фраза каталога пишет «… Wasting ⏎ grant …» с пробелом после переноса, копия вещи — без него."""
    return ' '.join(RE_SIGN.sub('#', shape or '').split())


norm_line = functools.lru_cache(maxsize=4096)(norm)       # то же для строк предметов: у счёта крафта они повторяются


# --- строка вещи — фразой игры -------------------------------------------------------------------------------------------
# Копия вещи отдаёт строку с числами, не разбирая, чьи они: и число свойства, и число самого текста («… в радиусе 3 метров»,
# «раз в 6 секунд»). Во фразах каталога (слой языка: stats, less) «#» — только место числа свойства, числа самого текста —
# текстом (catalog/build.py, settle_phrases). Поэтому фразу ищут по форме, где «#» — любое число (search_form), а годится та,
# чьи числа текста стоят в строке; после этого в числах строки остаются одни числа свойства (own_line).

def search_form(text):
    """Форма строки для поиска фразы: любое число — «#», плюс перед ним снят, пробелы и переносы — один пробел."""
    return ' '.join(RE_PLACE.sub('#', (text or '').replace('\\n', '\n')).replace('+#', '#').split())


def _told(x):
    return float(x.replace(',', '.'))


def phrases(cat, lang):
    """Фразы клиента языка lang по форме поиска: {форма: [(ключ строки каталога, {номер числа в строке: число самого текста,
    как его пишет фраза})]}. Раз на каталог и язык."""
    cache = cat.setdefault('_line_index', {}).setdefault('phrases', {})
    if lang not in cache:
        out = {}
        for key, shapes in (((cat.get('lang') or {}).get(lang) or {}).get('stats') or {}).items():
            for sh in shapes:
                spots = RE_PLACE.findall(sh)
                out.setdefault(search_form(sh), []).append((key, {n: x for n, x in enumerate(spots) if x != '#'}))
        cache[lang] = out
    return cache[lang]


def broken(cat, lang):
    """Фразы языка lang, которые игра пишет не одной строкой: {форма первой строки: [(форма всей фразы, сколько в ней строк)]},
    длинные впереди; формы — search_form. «Накладываемые поджоги распространяются ⏎ на других врагов, находящихся в радиусе
    1.5 м …» — одно свойство, а копия вещи отдаёт его двумя строками (собирает их itemcopy.join_lines). Порознь они ничьи
    или, хуже, похожи на другое свойство: по-японски вторая строка «… урона случайной стихией за каждую руну» — обычное
    «… урона случайной стихией».

    Нет здесь свойств из двух сообщений, где первое — целая фраза другого свойства: «#% increased Rarity of Items found ⏎
    Your other Modifiers to Rarity of Items found do not apply». Такие строки читаются порознь, и редкость идёт в счёт. Целая
    фраза того же свойства не в счёт: «В области можно встретить круг призыва» — один круг, а со второй строкой — их больше.
    Узнаём их и по английскому тексту — по нему игра и переводит: по-тайски целой фразой выглядит и первая строка «… урона
    случайной стихией ⏎ за каждую руну». Раз на каталог и язык."""
    cache = cat.setdefault('_line_index', {}).setdefault('broken', {})
    if lang not in cache:
        packs = cat.get('lang') or {}
        own, en = ((packs.get(x) or {}).get('stats') or {} for x in (lang, 'en'))
        said, known, out = {}, phrases(cat, lang), {}
        for key, shapes in en.items():
            for sh in shapes:
                said.setdefault(sh, set()).add(key)
        for key, shapes in own.items():
            for sh in (x for x in shapes if '\n' in x):
                head, form = search_form(sh.split('\n')[0]), (search_form(sh), sh.count('\n') + 1)
                if head in known and any('\n' in x and said.get(x.split('\n')[0].strip(), {key}) - {key} for x in en.get(key) or ()):
                    continue
                if form not in out.setdefault(head, []):
                    out[head].append(form)
        cache[lang] = {head: sorted(rows, key=lambda x: -x[1]) for head, rows in out.items()}
    return cache[lang]


def seconds(cat, lang):
    """Вторые сообщения двойных строк (broken их не держит: первое — целая фраза другого свойства, и читаются они порознь) —
    {форма поиска: ключ}: «Ваши другие свойства редкости находимых предметов не применяются», «Чары выпускают снаряды кольцом».
    Только без чисел: чьё число, без первого сообщения не сказать. Раз на каталог и язык."""
    cache = cat.setdefault('_line_index', {}).setdefault('seconds', {})
    if lang not in cache:
        whole, out = {form for rows in broken(cat, lang).values() for form, _n in rows}, {}
        for key, shapes in (((cat.get('lang') or {}).get(lang) or {}).get('stats') or {}).items():
            for head, tail in (x.split('\n') for x in shapes if x.count('\n') == 1):
                if '#' not in tail and search_form('%s\n%s' % (head, tail)) not in whole:
                    out.setdefault(search_form(tail), key)
        cache[lang] = out
    return cache[lang]


def fitting(cat, lang, shape, values):
    """Фразы игры, которыми написана строка вещи: ([(ключ, числа самого текста)], форма с «#» на каждом числе, все числа строки
    по порядку). shape и values — из копии (itemcopy.stat_line: «#» — любое число) или уже фразой игры (own_line). Число
    самого текста сверяется числом («0.5» и «0,5» — одно); числа, которого у строки не дали, — не спорят. Не сошлось ни у
    одной, а форма такая — у одной-единственной строки каталога: это она, просто игра сменила число текста раньше, чем
    обновился каталог. Минус перед числом («… за заряд -10%») — знак числа, если фразы с ним самим («-# секунды к
    задержке …») в игре нет."""
    left, nums = list(values or ()), []

    def put(m):
        nums.append(_told(m.group(0)) if m.group(0) != '#' else left.pop(0) if left else None)
        return '#'
    full = RE_PLACE.sub(put, shape or '')
    known, form = phrases(cat, lang), search_form(full)
    like = known.get(form) or known.get(norm(form)) or []
    found = [(key, told) for key, told in like
             if all(nums[n] is None or abs(nums[n] - _told(x)) < 1e-9 for n, x in told.items())]
    return found or (like if len({key for key, _ in like}) == 1 else []), full, nums


def own_line(cat, lang, shape, values, allowed=None):
    """Строка вещи фразой игры: (форма, числа) — «#» остаётся на местах чисел свойства, число самого текста стоит в форме
    текстом, и в числах его нет: «Дарует оборону на 4 секунды в размере #% от …», [12]. Годных фраз несколько — фраза
    строк allowed (опознанное семейство), иначе та, где чисел самого текста меньше. Фразы такой каталог не знает — все числа
    остаются числами. Второй раз — то же самое."""
    found, full, nums = fitting(cat, lang, shape, values)
    if not found:
        return full, [x for x in nums if x is not None]
    told = min((t for _k, t in [x for x in found if x[0] in (allowed or ())] or found), key=len)
    pieces = full.split('#')
    text = pieces[0] + ''.join(told.get(n, '#') + piece for n, piece in enumerate(pieces[1:]))
    return text, [x for n, x in enumerate(nums) if n not in told and x is not None]


def places(cat, lang, key, shape):
    """Где во фразе shape числа свойств ключа key — слой языка, places: [место на каждое свойство игры ключа] — номер «#»,
    число, которое фраза говорит словами («Невозможно заморозить» — 100: строкой), или None — фраза его не называет. Нет
    записи — i-е свойство в i-м «#»."""
    cache = cat.setdefault('_line_index', {}).setdefault('places', {})
    if lang not in cache:
        cache[lang] = {(k, norm(sh)): spots for k, by in
                       ((((cat.get('lang') or {}).get(lang) or {}).get('places')) or {}).items() for sh, spots in by.items()}
    got = cache[lang].get((key, norm_line(shape)))
    return got if got is not None else list(range(len(key.split())))


def line_index(cat, lang):
    """Форма строки на языке клиента -> [(ключ строки каталога, знак)]. У одного текста бывает несколько ключей (броня
    доспеха и броня пояса). Знак — с каким число идёт в стат, когда минуса в тексте нет: −1 — написание «наоборот»
    («снижение …»); минус в тексте (RE_MINUS) его переворачивает: «-10% к сопротивлению» — это −10. Бывает минус и в самих
    словах игры: «-0.3 секунды к задержке перезарядки щита» — это «раньше на 0.3», число стата +0.3. У такого написания
    знак здесь уже перевёрнут: минус текста вернёт его. Есть у строки и написание без минуса — знак по нему."""
    cache = cat.setdefault('_line_index', {})
    if lang not in cache:
        pack = (cat.get('lang') or {}).get(lang) or {}
        less = pack.get('less') or {}
        idx = {}
        for key, shapes in (pack.get('stats') or {}).items():
            back = set(less.get(key) or ())
            for sh in sorted(shapes, key=lambda s: bool(RE_MINUS.match(s))):
                own = bool(RE_MINUS.match(sh))
                idx.setdefault(norm(sh), []).append((key, -1 if (sh in back) != own else 1))
        cache[lang] = idx
    return cache[lang]


def _item_recs(cat):
    """Записи каталога со строками предметов (lines, у многих и fmt — вид числа): семейства свойств, страницы весов крафта и
    самоцветов (сущности, очернённое, ремесленное), вставки, неявные."""
    yield from (cat.get('mods') or {}).values()
    for page in [*((cat.get('craft') or {}).get('pages') or {}).values(), cat.get('jewels') or {}]:
        for part in page.values():
            yield from (rec for rec in part if isinstance(rec, dict)) if isinstance(part, list) else ()
    for a in (cat.get('augments') or {}).values():
        yield from (a.get('on') or {}).values()
    yield from (cat.get('implicits') or {}).values()


def item_lines(cat):
    """Строки игры (ключи каталога), что бывают на предметах. «+30 к духу» клиент пишет и у предмета, и у узла дерева, а
    по-английски это разные строки. Раз на каталог."""
    if cat.get('_item_lines') is None:
        cat['_item_lines'] = {key for rec in _item_recs(cat) for key in rec.get('lines') or ()}
    return cat['_item_lines']


def lines_here(cat, item):
    """Строки игры (ключи каталога), какие бывают у предмета item: собственные свойства его базы, вставки в его гнёзда, свойства, что
    выпадают на такой базе. Раз на базу."""
    import basepick
    import gamedata
    base, cls, tags = basepick.of_item(cat, item) or {}, item.get('cls_id'), tuple(item.get('tags') or ())
    memo, at = cat.setdefault('_lines_here', {}), (base.get('name'), cls, tags)
    if at not in memo:
        recs = [(cat.get('implicits') or {}).get(mid) or {} for mid in base.get('implicits') or ()]
        recs += [body for a in (cat.get('augments') or {}).values() for category, body in (a.get('on') or {}).items()
                 if gamedata.augment_fits(category, cls, tags, a.get('on'))]
        recs += [fam for fam in (cat.get('mods') or {}).values() if any(gamedata.fits(m, tags) for m in fam.get('mods') or ())]
        memo[at] = frozenset(key for rec in recs for key in rec.get('lines') or ())
    return memo[at]


def stat_index(cat):
    """Свойство игры -> [(стат героя, 'ids' или 'local')]."""
    cache = cat.get('_stat_index')
    if cache is None:
        cache = {}
        for sid, s in ((cat.get('stats') or {}).get('stats') or {}).items():
            for field in ('ids', 'local'):
                for i in s.get(field) or []:
                    cache.setdefault(i, []).append((sid, field))
        cat['_stat_index'] = cache
    return cache


def table_index(cat):
    """Таблица статов, разложенная для паспорта предмета, — раз на таблицу: {own — статы со свойством самой вещи и её базы
    [(стат, prop, base)], granted — статы уровня дарованного умения, arm — статы урона оружия {стат: виды урона}}, всё в
    порядке таблицы. Счёт пути крафта читает десятки тысяч паспортов, а таблица у него одна."""
    table = ((cat.get('stats') or {}).get('stats')) or {}
    got = cat.get('_table_index')
    if got is None or got[0] is not table or got[1] != len(table):
        got = cat['_table_index'] = (table, len(table), {
            'own': [(sid, s.get('prop'), s.get('base')) for sid, s in table.items() if s.get('prop') or s.get('base')],
            'granted': [sid for sid, s in table.items() if s.get('granted')],
            'arm': {sid: tuple(s[weapondmg.KEY]) for sid, s in table.items() if s.get(weapondmg.KEY)}})
    return got[2]


# слои стата героя в таблице статов (heromodel.py) — списки свойств игры; zero — стата у героя нет, idle — урона такой стат не
# принимает, spent — герой тратит его сам (строка — о трате, а не о числе стата), capSet — число строки и есть порог стата, ofWeapon —
# доля урона самого оружия: её число — сразу частью стата (passport), до модели она не доходит
LAYERS = ('inc', 'more', 'capUp', 'capSet', 'zero', 'idle', 'spent', 'ofWeapon')
# слои, где у каждого свойства игры своё правило, — и ключ слоя само свойство: от числа на надетом предмете (byItem), от
# итога героя (byHero), от его уровня (perLevel: частью стата её делает at_level), во сколько раз строка множит стат (times) и
# то, что герой получает за единицу атрибута (inherent)
RULED = ('byItem', 'byHero', 'perLevel', 'times', 'inherent')
# слои с ключом: from и fromMore — класс надетого предмета, convert и convertAll — в какой стат, gain и capGain — из какого, aura — умение,
# которое дарует предмет (auras)
KEYED = ('from', 'fromMore', 'convert', 'convertAll', 'gain', 'capGain', 'aura') + RULED
# слои, чью строку игра пишет без числа («У вас отсутствует мана», «Кровь гиганта»): она есть или её нет — единица
FLAGS = ('zero', 'idle', 'convertAll', 'capGain', 'times', 'inherent')
# слои, чьё число стату не прибавка: признаки, трата («Атаки расходуют 5% от вашего максимума рунического барьера»), порог числом
# («Ваш максимум сопротивлений: 78%»), вычет за уровень («-1 ко всем характеристикам за уровень») и аура: её даёт умение, а не свойство предмета
ASIDE = FLAGS + ('spent', 'capSet', 'perLevel', 'aura')
# слои, что берут один стат из другого: итоги таких статов считают вместе
LINKS = ('convert', 'convertAll', 'gain', 'capGain')
# слои, где число строки — не число и не процент самого стата («… за каждые 8 брони …», «… превращается в …», признак):
# такую строку называют словами игры
WORDED = ('zero', 'idle', 'spent', 'capSet', 'fromMore', 'aura') + LINKS + RULED
# что даёт герою аура, которую дарует предмет: свойство игры -> стат. У энергощита это прибавка к итогу («total»): проценты героя её не растят
AURA = {'base_skill_buff_fire_damage_resistance_%_to_apply': 'res_fire', 'base_skill_buff_cold_damage_resistance_%_to_apply': 'res_cold',
        'base_skill_buff_lightning_damage_resistance_%_to_apply': 'res_lightning', 'base_skill_buff_chaos_damage_resistance_%_to_apply': 'res_chaos',
        'base_skill_buff_total_maximum_energy_shield_+_to_apply': 'es'}
AURA_TOTAL = ('es',)
# сколько ауре, которую дарует предмет, прибавляет процент его качества (таблица игры GrantedEffectQualityStats, целым вниз): стат -> число.
# «Дисциплине» качество ускоряет перезарядку щита, а не растит его
AURA_QUALITY = {'res_fire': 0.4, 'res_cold': 0.4, 'res_lightning': 0.4, 'res_chaos': 0.3}
AURA_UP = 'aura_effect_+%'          # «#% увеличение силы умений аур»
# защита от постоянного умения героя, что само копит ступени, а удар по герою снимает все: свойство игры -> (стат, сколько ступеней бывает,
# за сколько миллисекунд прибывает ступень). Умений, чья прибавка ждёт другого случая (разрушенной брони врага, зарядов), здесь нет
STAGES = {'wind_dancer_evasion_rating_+%_final_per_stage': ('evasion', 'wind_dancer_maximum_number_of_stages', 'wind_dancer_stages_gained_every_x_ms'),
          'arctic_tomb_armour_+%_final_per_stage': ('armour', 'arctic_tomb_maximum_number_of_stages', 'arctic_tomb_stages_gained_every_x_ms')}


def auras(cat):
    """Ауры, что меняют статы героя: {английское имя умения: [(стат, {уровень: число})]} — по данным игры об умениях (damage.json.gz).
    Проклятия с теми же свойствами («Отчаяние») — не ауры героя. Раз на каталог: паспортов «Крафт» читает тысячи, а load_cat каждый раз
    смотрит, не сменился ли файл."""
    if not cat or '_auras' in cat:
        return (cat or {}).get('_auras') or {}
    import herodamage
    data = herodamage.load_cat(cat)
    if data:
        out = {}
        for rec in data['skills'].values():
            if {'Aura', 'Buff', 'Persistent'} <= set(rec.get('types') or ()) and 'AppliesCurse' not in rec['types']:
                for part in rec.get('sets') or ():
                    # строку чисел игра берёт по уровню действия (ActorLevel), а не по номеру: у «Спасения от хаоса» 15 уровня он 1, и
                    # сопротивления столько, сколько у первого, — 10%, а не 24% (окно умения у автора, 01.01.2027)
                    lv, per = part.get('lv') or {}, rec.get('per') or {}
                    acts = {x.get('actor'): x for x in lv.values()}
                    rows = {n: acts.get((per.get(n) or {}).get('actor'), x) for n, x in lv.items()}
                    for gid, sid in AURA.items():
                        by = {int(n): x['stats'][gid] for n, x in rows.items() if (x.get('stats') or {}).get(gid)}
                        if by:
                            out.setdefault(rec['name'], []).append((sid, by))
        cat['_auras'] = out
    return cat.get('_auras') or {}


def stages(cat):
    """Умения, что копят ступени защиты (STAGES): {id умения у игры: [(стат, на сколько процентов «больше» за ступень, сколько ступеней,
    {уровень: за сколько секунд ступень})]} — по данным игры об умениях, раз на каталог."""
    if not cat or '_stages' in cat:
        return (cat or {}).get('_stages') or {}
    import herodamage
    data = herodamage.load_cat(cat)
    if data:
        out = {}
        for key, rec in data['skills'].items():
            for part in rec.get('sets') or ():
                fixed = part.get('const') or {}
                for gid, (sid, most, every) in STAGES.items():
                    by = {int(n): x['stats'][every] / 1000.0 for n, x in (part.get('lv') or {}).items() if (x.get('stats') or {}).get(every)}
                    if fixed.get(gid) and fixed.get(most) and by:
                        out.setdefault(key, []).append((sid, fixed[gid], fixed[most], by))
        cat['_stages'] = out
    return cat.get('_stages') or {}


def stat_feeds(cat):
    """ОДНО знание «стат считает строку»: стат -> свойства игры, которыми он берёт число с вещи, — числом (ids таблицы
    статов, свои статы плана тоже) или слоем модели героя (LAYERS и KEYED — layer_index). Строка-признак и
    строка о трате (ASIDE: «У вас отсутствует дух») числа не дают — их здесь нет.
    Тем же знанием паспорт вещи раскладывает её строки по статам (passport: stat_index, layer_index). Строки, меняющие
    саму вещь (local), — внутри её числа, не здесь. Считается раз на каталог (gamedata.with_stats собирает заново)."""
    cache = cat.get('_stat_feeds')
    if cache is None:
        cache = {}
        for i, rows in stat_index(cat).items():
            for sid, field in rows:
                if field == 'ids':
                    cache.setdefault(sid, set()).add(i)
        for i, rows in layer_index(cat).items():
            for sid, layer, _cls in rows:
                if layer not in ASIDE:
                    cache.setdefault(sid, set()).add(i)
        cat['_stat_feeds'] = cache
    return cache


def fed_with(cat, sid):
    """Какие ещё статы таблицы берут число из тех же строк, что стат sid: свойством героя, своим числом вещи («увеличение брони и
    энергетического щита» — внутри чисел предмета) или слоем модели героя."""
    ids = game_ids((((cat.get('stats') or {}).get('stats')) or {}).get(sid))
    return ({s for i in ids for s, _field in stat_index(cat).get(i, ())}
            | {s for i in ids for s, layer, _cls in layer_index(cat).get(i, ()) if layer not in ASIDE}) - {sid}


def game_ids(st):
    """Свойства игры, через которые строка даёт стат st (запись таблицы статов): ids, local и слои модели героя — списки, списки
    по ключу (from, convert, gain) и слои, где свойство — ключ своего правила (fromMore, RULED). beside — статы таблицы, не свойства."""
    out = {i for k, v in (st or {}).items() if k != 'beside' for x in (v.values() if isinstance(v, dict) else [v])
           if isinstance(x, list) for i in x if isinstance(i, str)}
    return out.union(*((st or {}).get(k) or () for k in RULED), *((st or {}).get('fromMore') or {}).values())


def layer_index(cat):
    """Свойство игры -> [(стат героя, слой, ключ слоя или None)]: слои модели героя — inc («увеличение» стата героя), more,
    capUp (прибавка к порогу), capSet (сам порог), zero (стата у героя нет), idle (стат урона не принимает), spent (герой тратит его
    сам), ofWeapon (доля урона самого оружия), from (увеличение защиты одного надетого предмета: ключ — его класс), fromMore («больше» одного
    надетого предмета: класс), convert и convertAll (доля стата или весь он, что игра превращает в другой: ключ — в какой
    стат), gain (прибавка от другого стата, которого это не убавляет: ключ — от какого; capGain — к порогу от прибавок к его
    порогу) и RULED — byItem (прибавка от числа на надетом предмете), byHero (от итога героя), perLevel (за уровень героя), times,
    inherent: ключ — само свойство, его правило — в таблице статов."""
    cache = cat.get('_layer_index')
    if cache is None:
        cache = {}
        for sid, s in ((cat.get('stats') or {}).get('stats') or {}).items():
            for layer in LAYERS:
                for i in s.get(layer) or []:
                    cache.setdefault(i, []).append((sid, layer, None))
            for layer in (x for x in KEYED if x not in RULED):
                for key, ids in (s.get(layer) or {}).items():
                    for i in ids:
                        cache.setdefault(i, []).append((sid, layer, key))
            for layer in RULED:
                for i in s.get(layer) or ():
                    cache.setdefault(i, []).append((sid, layer, i))
        cat['_layer_index'] = cache
    return cache


def asked(cat):
    """Свойства игры, чьи числа правила берут по имени, а не через сумму стата: строки о том, как удар ложится на героя (раздел
    taken таблицы статов), повышение атрибута (pct: «5% увеличение силы» — атрибуты считает wearcheck), строки только об одном
    стате (pure: «+30% к сопротивлению огню», а не «… всем стихиям») и сила аур (AURA_UP). Паспорт вещи несёт их списком asked."""
    cache = cat.get('_asked') if cat else ()
    if cache is None:
        part = cat.get('stats') or {}
        cache = cat['_asked'] = frozenset(part.get('taken') or ()).union(
            (AURA_UP,),
            *(s.get(k) or () for s in (part.get('stats') or {}).values() for k in ('pct', 'pure')))
    return cache


def whose(cat, item, props=None):
    """Что у предмета item своё — чтобы у фразы, под которой у игры два свойства, самой вещи (local_…) и героя, выбрать верное
    (_pick): {have — статы, чьё число написано на самом предмете («Броня: 358»), arm — он оружие, worn — он надетое, но не
    оружие, и блок свойств на нём есть: своё у него — только то, что в have; у самоцвета своих чисел нет вовсе: «4% повышение скорости
    атаки» на нём — скорость героя}. props — его числа (_props), если уже прочитаны."""
    import gamedata
    cls, plain = item.get('cls_id'), item.get('plain')
    if props is None:
        props = _props((cat.get('lang') or {}).get(item.get('lang')) or {}, plain)[0]
    arm = cls in weapondmg.classes(cat)
    return {'have': {sid for sid, prop, _base in table_index(cat)['own'] if prop in props}, 'arm': arm,
            'worn': bool(plain) and not arm and cls in WORN + gamedata.SHIELDS or cls == 'Jewel'}


def _pick(cands, allowed, by_id, have, layers=None, arm=False, worn=False):
    """Ключ строки из нескольких с одним текстом («+# к броне» — броня самой вещи или героя).
    У опознанного аффикса — ключ его семейства. Иначе: если вещь сама несёт это свойство числом
    (have — статы, у которых на вещи есть своё свойство: «Броня: 358»), строка меняет её; потом —
    свойство, которое идёт в стат героя (числом или слоем модели героя: «#% increased Armour» на амулете —
    броня героя); потом любое. arm — предмет — оружие: строка урона и скорости атаки меняет его само (weapondmg), и из двух
    равных свойство — его («#% increased Critical Hit Chance» булавы). worn — надетое, но не оружие (whose): свойства самой вещи,
    которого на ней числом нет, у неё не бывает — «10% повышение скорости атаки» колчана и перчаток — скорость героя."""
    if allowed:
        for key, sign in cands:
            if key in allowed:
                return key, sign

    def rank(key):
        if arm and all(i in weapondmg.CHANNELS for i in key.split()):
            return 3
        best = 0
        for i in key.split():
            for sid, kind in by_id.get(i, ()):
                best = max(best, 3 if kind == 'local' and sid in have else 2 if kind == 'ids' else 1)
            if (layers or {}).get(i):
                best = max(best, 2)
        if best < 3 and (arm or worn) and all(i.startswith('local_') for i in key.split()):
            return best + 0.5 if arm else -1
        return best
    return max(cands, key=lambda c: rank(c[0]))


RE_RADIUS = re.compile(r'^radius_(small|notable):(\S+)$')      # ключ строки самоцвета с радиусом (catalog/build.py: RADIUS_KEY)
RADIUS_KEY = 'radius_%s:%s'
SEAT = ('local_jewel_display_radius_change', 'local_jewel_effect_base_radius', 'local_jewel_small_passive_in_radius_effect_+%',
        'local_jewel_notable_passive_in_radius_effect_+%')      # свойства самоцвета о его гнезде (jewelradius.STIRS)


def unwrap(gid):
    """Свойство игры gid без обёртки «… пассивные умения в радиусе также дают …»: какое получает каждый узел."""
    m = RE_RADIUS.match(gid or '')
    return m[2] if m else gid


def radius_wraps(cat, lang):
    """Чем игра оборачивает строку самоцвета с радиусом на языке клиента: {'small': (начало, конец), 'notable': …} — «Малые
    пассивные умения в радиусе также дают: » и пусто. Слова — из самих фраз каталога: фраза ключа «radius_small:…» без фразы
    того же свойства без обёртки; у разных свойств она одна, берётся самая частая. Раз на каталог и язык."""
    cache = cat.setdefault('_line_index', {}).setdefault('wraps', {})
    if lang not in cache:
        texts, seen = ((cat.get('lang') or {}).get(lang) or {}).get('stats') or {}, {}
        for key, shapes in texts.items():
            m = RE_RADIUS.match(key)
            for bare in texts.get(m[2]) or () if m else ():
                for sh in shapes:
                    head, _bare, tail = sh.partition(bare)
                    if _bare:
                        rows = seen.setdefault(m[1], {})
                        rows[head, tail] = rows.get((head, tail), 0) + 1
        cache[lang] = {kind: max(rows, key=rows.get) for kind, rows in seen.items()}
    return cache[lang]


def unwrapped(cat, lang, shape):
    """Строка самоцвета с радиусом без обёртки: ('small' | 'notable', строка, какую получает каждый такой узел); обёртки нет —
    (None, shape). Нужна строкам, которых среди свойств самоцветов каталога нет: у «Противления тьме (Against the Darkness)»
    они свои («Значимые пассивные умения в радиусе также дают: 3% повышение силы»)."""
    for kind, (head, tail) in radius_wraps(cat, lang).items():
        if shape.startswith(head) and shape.endswith(tail) and len(shape) > len(head) + len(tail):
            return kind, shape[len(head):len(shape) - len(tail)]
    return None, shape


def read_line(cat, lang, shape, values, allowed=None, by_id=None, have=(), layers=None, arm=False, worn=False):
    """Строка вещи — ключом каталога и числами его свойств: (ключ, [число | None на каждое свойство игры ключа], знак) или
    None — такой строки каталог не знает. Число — со знаком: написание «наоборот» («снижение …») и минус в тексте —
    отрицательное; число, которое фраза говорит словами, — тоже число; None — числа этого свойства в строке нет. Все None —
    строка без числа («… удачлив»): она на вещи есть, и знак говорит, какая («… неудачлив» — -1). Ключ из нескольких — по
    _pick (allowed, by_id, have, layers, arm, worn — его; have, arm и worn предмета — whose)."""
    idx = line_index(cat, lang)
    cands = idx.get(norm_line(shape)) or ()
    if not cands or allowed and not any(k in allowed for k, _sign in cands):
        shape, values = own_line(cat, lang, shape, values, allowed)        # предмет не проходил identify: строка как в копии
        cands = idx.get(norm(shape))
    if not cands:
        kind, inner = unwrapped(cat, lang, shape)
        got = read_line(cat, lang, inner, values, by_id=by_id, layers=layers, worn=True) if kind else None
        return got and (' '.join(RADIUS_KEY % (kind, k) for k in got[0].split()),) + got[1:]
    key, sign = _pick(cands, allowed, by_id or {}, have, layers, arm, worn)
    if RE_MINUS.match(shape):
        sign = -sign
    out = []
    for spot in places(cat, lang, key, shape):
        if isinstance(spot, str):
            out.append(_number(_told(spot.lstrip('-')) * (-1 if spot.startswith('-') else 1)))
        else:
            out.append(sign * values[spot] if spot is not None and spot < len(values) else None)
    return key, out, sign


def _grant_text(cat, item, skill):
    """Строка предмета, что дарует умение skill, — текстом копии; у предмета без текста игры — название умения."""
    import gamedata
    plain = item.get('plain') or ()
    return next((plain[i]['text'] for i, g in gamedata.grant_lines(cat, item) if g['skill'] == skill and i is not None), None) or gamedata.skill_title(cat, skill)


def _number(x):
    return int(x) if x == int(x) else x


RE_KIND = re.compile(r'^(.*?)\s*[(（]([^()（）]+)[)）]$')      # «Качество (…)»: свойство и его вид в скобках


def _props(pack, plain, kinds=None):
    """Блок свойств вещи: числа («Броня: 358»), гнёзда («Гнезда: S S») и требования
    («Требуется: Уровень 36, 54 Сила»). Слова — из слоя языка каталога. У свойства с видом в скобках («Качество (…): +20%»
    — качество от катализатора) число — в props, а вид, как его пишет клиент, — в kinds (если дан словарь). Числа оружия
    («Физический урон: 15-38») сюда не идут: их две границы, читает их weapondmg.printed."""
    names, words = pack.get('props') or {}, pack.get('words') or {}
    props, req, sockets = {}, {}, 0
    for p in plain or []:
        cut = cut_line(p['text'])
        if len(cut) < 2:
            continue
        name, rest = cut
        name, rest = name.strip(), rest.strip()
        if names.get(name) in weapondmg.PROPS:
            continue
        m = RE_KIND.match(name) if name not in names else None
        if m and m.group(1).strip() in names and p['values']:
            props[names[m.group(1).strip()]] = _number(p['values'][0])
            if kinds is not None:
                kinds[names[m.group(1).strip()]] = m.group(2).strip()
        elif name in names and p['values']:
            props[names[name]] = _number(p['values'][0])
        elif name == words.get('sockets'):
            sockets = len(rest.split())
        elif name == words.get('requires'):
            req.update((field, n) for field, n, _met in _requires(rest, words))
    return props, req, sockets


def _requires(rest, words):
    """Требования из строки подсказки: [(поле, число, хватает ли его герою — по пометке игры)]."""
    out = []
    for chunk in RE_LIST.split(rest):
        # пометка стоит в середине строки: «40 (augmented) Сила» — требование изменено, «94 (unmet) Сила» — герою не хватает
        bare = RE_NOTE.sub(' ', chunk)
        n, word = RE_INT.search(bare), RE_INT.sub('', bare).strip()
        out += [(field, int(n.group(0)), UNMET not in chunk) for field in ('level', 'str', 'dex', 'int')
                if n and any(word.startswith(w) for w in words.get(field) or ())]
    return out


def required(cat, item):
    """Требования предмета, как их написала игра: ({поле: число}, {поля, которых герою не хватает — с пометкой «(unmet)»})."""
    words = (((cat or {}).get('lang') or {}).get((item or {}).get('lang')) or {}).get('words') or {}
    got = [x for p in (item or {}).get('plain') or () for cut in [cut_line(p['text'])] if len(cut) > 1 and cut[0].strip() == words.get('requires')
           for x in _requires(cut[1].strip(), words)]
    return {field: n for field, n, _met in got}, {field for field, _n, met in got if not met}


def carried(cat, item):
    """Статы, которые вещь несёт хоть одной строкой с плюсом — числом или слоем модели героя (stat_feeds, паспорт):
    «40% увеличение энергетического щита от фокуса в руках» несёт энергощит, сколько бы он ни дал герою сейчас. Строка, что
    стат убирает, тратит или отдаёт другому («У вас отсутствует мана», превращение), его не несёт."""
    p = passport(cat, item) or {}
    return ({sid for sid, v in (p.get('stats') or {}).items() if (v or 0) > 0}
            | {x['stat'] for x in p.get('layered') or () if (x.get('v') or 0) > 0 and x['layer'] not in ASIDE + LINKS})


def passport(cat, item, printed=()):
    """Паспорт разобранной вещи (itemcopy.parse + identify); None — нет каталога или его таблицы статов.

    stats — стат героя -> сумма с вещи; parts — из чего она сложилась (стат -> [{v, src, text}], src —
    prefix / suffix / implicit / rune / enchant / unique / property / base); props — свойства вещи числом, req —
    требования, sockets — гнёзд всего, runes — из них занято, affixes — сколько префиксов и суффиксов
    на вещи, other — строки, которые ни в один стат не идут (их число), otherLines — они же: [{shape, text, values, src}]
    (окно сравнения называет их «не в счёт» текстом игры, задание 23); weapon — у оружия: его числа и прибавки к ним
    (weapondmg.record; у предмета без строк подсказки — одни прибавки); boosts — строки, что усиливают бонусы других
    надетых предметов («#% усиление бонусов, полученных от левого надетого кольца»): [{gid, v, src, text}], нет таких —
    поля нет (hands.shares); asked — строки, чьё число правило берёт по имени свойства (asked): [{gid, v, src, text}], нет — поля нет.
    У утерянного самоцвета в гнезде строка «… пассивные умения в радиусе также дают …» — числом всех узлов в радиусе (in_radius).

    printed — какие свойства предмет пишет числом, когда строк свойств в item нет (одна его строка отдельно от него:
    craftdesk._own_adds): по ним строка с двумя смыслами меняет сам предмет, а не героя (_pick).

    Число свойства «меньше — лучше» (gamedata.way) в статах — размер уменьшения: «15% уменьшение используемого количества
    зарядов флакона» — 15, а не −15 игры; прибавка — с минусом. Так же его держит каталог в памяти (gamedata.turn).
    """
    import gamedata
    table = ((cat or {}).get('stats') or {}).get('stats')
    if not table or not item:
        return None
    lang = item.get('lang')
    pack = (cat.get('lang') or {}).get(lang) or {}
    by_id, layers = stat_index(cat), layer_index(cat)
    parts, other, other_lines = {}, 0, []
    affixes = {'prefix': 0, 'suffix': 0}
    runes = 0
    local = {}       # стат -> строки, которые меняют саму вещь: проценты и числа, отдельно — от вставок
    # Строки слоёв модели героя (heromodel.py): «#% увеличение максимума ЭЩ» на амулете — не число, а процент ко всему
    # ЭЩ героя; «… с надетого щита» — процент к защите щита; «+1 к здоровью за каждые 8 брони на надетом шлеме» — от числа
    # шлема. [{stat, layer, cls — ключ слоя (layer_index), v, src, text}]
    layered = []

    # Предмет, чьи бонусы усиливает свойство игры (hands.boosted_classes: колчан, кольцо, амулет): строка помнит своё
    # свойство игры (gid) — по нему доля строки считается целым числом (shared); fixed — строка без числа, доля её не меняет
    own_gid = item.get('cls_id') in hands.boosted_classes(cat)
    twins = {}       # одна и та же фраза на предмете дважды («+13 к духу» и «+34 к духу») — одно свойство, у каталога их бывает два
    bonuses, boosts = hands.bonus_rules(cat), []    # строки самого предмета, что усиливают бонусы других (hands.shares)
    of_arm = []      # доли урона самого оружия (слой ofWeapon): [(стат, процент, откуда, строка)] — считаются по его записи
    names, named = asked(cat), []                   # строки, чьё число берут по имени свойства (asked)

    def put(sid, value, src, text, key=None, gid=None, fixed=False):
        part = {'v': _number(value), 'src': src, 'text': text}
        if key is not None and table[sid].get('above'):
            part['key'] = key           # стат с «больше»: строка игры части — для подсказки паспорта (view)
        if own_gid and gid is not None:
            part['gid'] = gid
            if fixed:
                part['fixed'] = True
        parts.setdefault(sid, []).append(part)

    kinds = {}
    props, req, sockets = _props(pack, item.get('plain'), kinds)
    if item.get('cls_id') in FLASK_CLASSES:
        # флакон и оберег: числа подсказки (восстановление за глоток, длительность, заряды…) — свойства самого предмета,
        # их считает flasks.numbers (задание 1) из базы, качества и строк (flaskplaces.item_props)
        import flaskplaces
        props.update(flaskplaces.item_props(cat, item))
    own_nums = whose(cat, item, set(props).union(printed))
    arm = own_nums['arm']
    adds, arm_adds = weapondmg.nothing(), weapondmg.nothing()       # что меняет само оружие: вставки и всё остальное

    opens = (item.get('around') or {}).get('opens') or {}

    def line(shape, text, values, src, allowed=None):
        """Одна строка свойства: её числа — в статы героя. False — строка ни в один стат не идёт."""
        if text in opens:
            # родство: бонусы, что открыли надетые предметы (affinity); каких герой не читает — своими строками
            for gid, v in opens[text]:
                if not gives(gid, [v], 1 if v > 0 else -1, gid, text, src):
                    said = write_line(cat, gid, [gamedata.way(cat, gid) * v], lang)
                    other_lines.append({'shape': said[1], 'text': said[0], 'values': said[2], 'src': src, 'of': text} if said else
                                       {'shape': shape, 'text': text, 'values': list(values), 'src': src})
            return True
        got = read_line(cat, lang, shape, values, allowed, by_id, layers=layers, **own_nums)
        near = in_radius(cat, item, got[0], got[1]) if got is not None else None
        if near is None:
            return False
        hit = not LIFTS.keys().isdisjoint(near[0].split()) or seat_line(item, near[0])
        return gives(near[0], near[1], got[2], shape, text, src) or hit

    def gives(key, nums, sign, shape, text, src):
        """Свойства игры key с числами игры nums — в статы героя (line)."""
        # число игры -> число стата: у «меньше — лучше» — размер уменьшения
        nums = [None if v is None else gamedata.way(cat, gid) * v for gid, v in zip(key.split(), nums)]
        hit = False
        for n, (stat_id, v) in enumerate(zip(key.split(), nums)):
            same = twins.setdefault((norm(shape), n), stat_id) if own_gid else None
            if arm and v is not None:
                weapondmg.take(adds if src == 'rune' else arm_adds, stat_id, v)
            if stat_id in bonuses:
                hit = True
                boosts.append({'gid': stat_id, 'v': sign if v is None else _number(v), 'src': src, 'text': text})
            if stat_id in names:
                # строка без числа («… неудачлив») — знаком: какая из двух
                named.append({'gid': stat_id, 'v': sign if v is None else _number(v), 'src': src, 'text': text})
            for sid, layer, cls in layers.get(stat_id, ()):
                hit = True
                if layer == 'ofWeapon':
                    of_arm.append((sid, v or 0, src, text))
                    continue
                if v is None and layer in RULED:
                    v = sign                        # правило без числа в строке («+1 к броне за единицу силы»): она на вещи есть — единица
                if layer in FLAGS:
                    layered.append({'stat': sid, 'layer': layer, 'cls': cls, 'v': 1, 'src': src, 'text': text, 'gid': stat_id,
                                    'fixed': True})
                elif v is not None:
                    x = {'stat': sid, 'layer': layer, 'cls': cls, 'v': _number(v), 'src': src, 'text': text}
                    if layer in ('more', 'fromMore'):
                        x['gid'] = stat_id          # «больше» одного свойства игры складываются, разных — перемножаются
                    elif own_gid:
                        x['gid'] = same
                    elif layer in LINKS or layer == 'spent':
                        x['gid'] = stat_id          # ключ слоя — не свойство игры: строку узнают по свойству
                    if layer == 'more' and (table.get(sid) or {}).get('above'):
                        x['key'] = key              # строка игры — для подсказки паспорта (view)
                    layered.append(x)
            for sid, field in by_id.get(stat_id, ()):
                hit = True
                if table[sid].get(weapondmg.KEY):
                    continue            # урон оружия: строка уже среди прибавок к нему (weapondmg)
                if v is None:
                    if field == 'ids' and all(x is None for x in nums) and table[sid].get('unit') != '%':
                        # строка без числа («Физический урон от ударов удачлив»): она на вещи есть — единица, как в данных
                        # игры (vals [1, 1]; «неудачлив» — -1). Процентной строке («Невозможно заморозить» вместо «#% шанс…»,
                        # чьего числа каталог не знает) единица не годится — её, как прежде, не считаем
                        put(sid, sign, src, text, key, same, True)
                    continue
                if field == 'ids':
                    # scale — у строки из двух чисел («Добавляет от 3 до 9 урона») в стат идёт их среднее
                    put(sid, v * table[sid].get('scale', 1), src, text, key, same)
                else:
                    # Строка меняет саму вещь: она уже внутри числа из блока свойств. Запоминаем её
                    # отдельно — чтобы снять вклад вставки (bare): проценты складываются с процентами
                    # аффиксов, числа — с базой. Процентная строка — «#%», у турецкого клиента «%#»; у стата в процентах
                    # число — и она («+5% к шансу блока» щита), если это не «увеличение»
                    bucket = local.setdefault(sid, dict({'pct': 0, 'flat': 0, 'rune_pct': 0, 'rune_flat': 0},
                                                        **({'floor': True} if table[sid].get('floor') else {})))
                    pct = ('#%' in shape or '%#' in shape) and (table[sid].get('unit') != '%' or stat_id.endswith('+%'))
                    bucket[('rune_' if src == 'rune' else '') + ('pct' if pct else 'flat')] += v
        return hit

    for m in item.get('mods') or []:
        kind = m.get('kind')
        if kind == 'other' and item.get('rarity') == 'unique':
            kind = 'unique'           # запись надетого, сделанная до 2026-11-23: свойство уникального читалось «прочим»
        if kind == 'explicit' and m.get('gen') in affixes:
            affixes[m['gen']] += 1
        if kind == 'rune':
            runes += 1
        # свойство простой копии (Ctrl+C) — без стороны, и игра уже сложила в нём одинаковые: источник — «аффиксы»
        src = m.get('gen') or 'affix' if kind == 'explicit' else SOURCES.get(kind) or kind
        fam = (cat.get('mods') or {}).get(m.get('fam')) if m.get('fam') else None
        allowed = set(fam['lines']) if fam and fam.get('lines') else None
        for shape, text, values in zip(m['shapes'], m['lines'], m['values']):
            if not line(shape, text, values, src, allowed):
                other += 1
                other_lines.append({'shape': shape, 'text': text, 'values': list(values), 'src': src})
    # самоцвет в гнезде усиливает или ослабляет узлы дерева вокруг него: разница с тем, что в счёте героя уже есть (jewelradius.seated)
    for gid, v in (item.get('around') or {}).get('nodes') or ():
        gives(gid, [v], 1 if v > 0 else -1, gid, '', 'radius')
    # Строки без заголовка, которых разбор свойствами не назвал (itemcopy.own_mods): что даёт сама база («На вашу скорость
    # не влияют замедления» оберега). Строки блока свойств («Броня: 358») разобраны выше, прочие строки
    # (подсказки, описания) ни с каким свойством не совпадут.
    for p in item.get('plain') or []:
        if ':' not in p['text']:
            line(p['shape'], p['text'], p['values'], 'affix')
    own = item.get('own') or {}
    # уровень умения, которое дарует вещь («Дарует умение: Разрыв души 12 уровня»; строки нет — по уровню предмета), —
    # число самой вещи у стата с пометкой granted («Уровень дарованного умения»), как её свойство
    index = table_index(cat)
    granted = index['granted']
    if granted:
        level = gamedata.grant_level(cat, item)
        if level:
            for sid in granted:
                put(sid, level, 'property', None)
    # аура, что дарует сам предмет, духа не занимает: герой получает её, пока предмет надет (слой aura; сила аур — heromodel.totals), и качество
    # предмета — её качество
    polish = 0 if 'quality' in kinds else props.get('quality') or 0
    for skill, level in gamedata.grants_now(cat, item) if item.get('grants') else ():
        for sid, by in auras(cat).get(skill) or ():
            if sid in table:
                layered.append({'stat': sid, 'layer': 'aura', 'cls': skill, 'v': (by.get(level) or by[max(by)]) + math.floor(polish * AURA_QUALITY.get(sid, 0) + 1e-9),
                                'src': 'base', 'text': _grant_text(cat, item, skill)})
    rec = weapondmg.of_item(cat, item, pack.get('props') or {}, arm_adds, adds, props.get('quality')) if arm else None
    if rec:
        for sid, (value, mine, rune) in weapondmg.values(cat, item, rec).items():
            if value:
                put(sid, value, 'property', None)
            if mine or rune:
                # сколько урона строки прибавляют белой базе — как «числа» у брони: ими меряют одну строку против другой
                local[sid] = {'pct': 0, 'flat': mine, 'rune_pct': 0, 'rune_flat': rune}
        # «Дарует максимум рунического щита в размере 15% максимального урона этого оружия»: верх урона всех видов, как в
        # подсказке; дробь отбрасывается
        top = sum(hi for _lo, hi in (rec['dmg'] or {}).values())
        for sid, v, src, text in of_arm:
            if top * v >= 100:
                put(sid, math.floor(top * v / 100.0 + 1e-9), src, text)
    for sid, prop, base in index['own']:
        if prop in props:
            put(sid, props[prop], 'property', None)
        # свойство базы, которого на вещи не написано: штраф скорости нательного доспеха и щита
        if base and own.get(base):
            put(sid, own[base], 'base', None)
    stats = {sid: _number(sum(p['v'] for p in ps)) for sid, ps in parts.items()}
    out = {'stats': stats, 'parts': parts, 'props': props, 'req': req, 'sockets': sockets, 'runes': runes,
           'affixes': affixes, 'other': other, 'otherLines': other_lines, 'local': local, 'layered': layered}
    # статы с «больше» (запись таблицы с above: свой стат, свойство-стат): число вещи — по правилу числа стата (above_value)
    above = sorted({x['stat'] for x in layered if x['layer'] == 'more' and (table.get(x['stat']) or {}).get('above')})
    if above:
        out['above'] = above
        restat(out, out['stats'])
    if boosts:
        out['boosts'] = boosts
    if named:
        out['asked'] = named
    if rec:
        out[weapondmg.KEY] = rec
    if kinds:
        out['kinds'] = kinds        # вид свойства в скобках, как пишет клиент: качество от катализатора — {quality: «…»}
    return out


def above_value(add, more):
    """Число стата с «больше» (gamedata.layers_of): на сколько процентов итог выше базы — (100 + add) × произведение
    (1 + m / 100) − 100, целым (половина — вверх, как итог в окне героя). add — сумма строк, что складываются; more —
    {свойство игры: сумма его «больше»}: одно свойство складывается, разные перемножаются."""
    total = 100.0 + add
    for v in more.values():
        total *= 1 + v / 100.0
    return _number(float(math.floor(total - 100 + 0.5)))


def more_of(p, sid, keep=None):
    """«Больше» стата sid на вещи (слой more паспорта): {свойство игры: сумма}; keep — какие строки брать (по записи слоя)."""
    out = {}
    for x in (p or {}).get('layered') or ():
        if x['stat'] == sid and x['layer'] == 'more' and (keep is None or keep(x)):
            k = x.get('gid') or id(x)
            out[k] = out.get(k, 0) + x['v']
    return out


def restat(p, stats):
    """Числа статов с «больше» (p['above']) в stats — по правилу (above_value): сумма частей стата (что складываются) и его
    «больше» на этой вещи. Стат, у которого на вещи «больше» нет, — как был (сумма частей). Меняет и возвращает stats."""
    for sid in (p or {}).get('above') or ():
        more = more_of(p, sid)
        if more:
            stats[sid] = above_value(sum(x['v'] for x in ((p.get('parts') or {}).get(sid) or ())), more)
    return stats


def number(p, sid, keep=None):
    """Число стата sid на вещи по паспорту p из строк, что берёт keep (по части и по записи слоя; None — все): сумма частей,
    у стата с «больше» (p['above']) — по правилу (above_value). Так одной строкой предмета меряют её ступень и планку
    «Крафта»: «больше» на ней — число строки, а не ноль."""
    add = sum(x['v'] for x in ((p or {}).get('parts') or {}).get(sid) or () if keep is None or keep(x))
    if sid in ((p or {}).get('above') or ()):
        more = more_of(p, sid, keep)
        if more:
            return above_value(add, more)
    return add


def floored(core, pct):
    """Своё число предмета, которое игра держит целым (floor таблицы статов: шанс блока щита): база с прибавками core,
    увеличенная на pct процентов, без дроби и без качества: 26 и 15% — 29."""
    return max(0, math.floor(core * (1 + pct / 100.0) + 1e-9))


def floored_core(value, pct):
    """Обратно к floored: база с прибавками по числу value на предмете. Она целая, поэтому ответ точен: 29 при 15% — 26."""
    return math.ceil(value / (1 + pct / 100.0) - 1e-9)


def prop_text(cat, prop, value):
    """Своё число предмета, как его пишет клиент: «297», а шанс блока — «25%»."""
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    return '%s%%' % value if any(st.get('prop') == prop and st.get('unit') == '%' for st in table.values()) else '%s' % value


def bare(p):
    """Та же вещь без вставок в гнёздах (руны, сердцевины душ): паспорт без их строк, а свойство самой
    вещи («Энергетический щит: 249») — без их вклада. Собственные свойства базы остаются: они часть вещи.

    Так вещи сравнивают друг с другом: руны в новую вещь ещё только предстоит вставить, и ответ нужен
    до того, как их потратят.

    Число из блока свойств игра считает так: (база + числа) × (1 + проценты) × (1 + качество); проценты
    аффиксов и вставок складываются между собой. Вклад вставки снимается обратным счётом; у числа, что игра держит
    целым (шанс блока), — своим (floored). Урон оружия — по его записи (weapondmg.bare).
    """
    if not p:
        return p
    quality = 1 + (p.get('props') or {}).get('quality', 0) / 100.0
    arm = weapondmg.bare(p.get(weapondmg.KEY))
    parts = {}
    for sid, ps in (p.get('parts') or {}).items():
        loc = (p.get('local') or {}).get(sid) or {}
        keep = []
        for part in ps:
            if part['src'] == 'rune':
                continue
            if part['src'] == 'property' and arm and sid in arm['stats']:
                part = dict(part, v=weapondmg.shown(arm, arm['stats'][sid]))
            elif part['src'] == 'property' and loc.get('floor') and (loc.get('rune_pct') or loc.get('rune_flat')):
                core = floored_core(part['v'], loc['pct'] + loc['rune_pct']) - loc['rune_flat']
                part = dict(part, v=_number(floored(core, loc['pct'])))
            elif part['src'] == 'property' and (loc.get('rune_pct') or loc.get('rune_flat')):
                core = part['v'] / (1 + (loc['pct'] + loc['rune_pct']) / 100.0) / quality - loc['rune_flat']
                part = dict(part, v=_number(round(max(0.0, core) * (1 + loc['pct'] / 100.0) * quality)))
            keep.append(part)
        if keep:
            parts[sid] = keep
    out = dict(p, parts=parts, stats={sid: _number(sum(x['v'] for x in ps)) for sid, ps in parts.items()},
               layered=[x for x in p.get('layered') or () if x['src'] != 'rune'])
    if p.get('asked'):
        out['asked'] = [x for x in p['asked'] if x['src'] != 'rune']
    if arm:
        out[weapondmg.KEY] = arm
    restat(out, out['stats'])
    return out


def inserts(p):
    """Что вещи дают вставки в гнёздах: стат -> число (у свойства самой вещи — их вклад в него)."""
    if not p:
        return {}
    plain = bare(p)['stats']
    out = {}
    for sid, v in (p.get('stats') or {}).items():
        d = round(v - plain.get(sid, 0), 1)
        if d:
            out[sid] = _number(d)
    return out


_SHARED = {}        # shared: (id паспорта, доля, at_least, whole) -> (паспорт, паспорт долей)


def share_number(cat, sid, v, share, at_least=None):
    """Число v стата sid вещи, чьи бонусы герой получает долей share: половина и т. п.; у стата «+# к уровню всех …
    умений» (все свойства игры стата — RE_LEVEL) — вниз до целого, но не ниже at_least (вики «Instruments of Power»).
    Так же — мера лучшего аффикса слота с долей (herostats.compare)."""
    ids = ((((cat or {}).get('stats') or {}).get('stats') or {}).get(sid) or {}).get('ids') or ()
    return share_part(ids, v, share, at_least)


def in_radius(cat, item, key, nums):
    """Строка утерянного самоцвета «Малые пассивные умения в радиусе также дают …» числом героя: (свойства без обёртки, числа ×
    сколько узлов этого вида в радиусе его гнезда) — item['around'], его ставит jewelradius.seated. Самоцвет не в гнезде или таких
    узлов нет — None: герою строка не даёт ничего. Любая другая строка — как есть."""
    got = [RE_RADIUS.match(k) for k in key.split()]
    if not any(got):
        return key, nums
    near = (item or {}).get('around') or {}
    n = near.get(got[0][1]) if all(got) else 0
    if not n:
        return None
    ids = [m[2] for m in got]
    return ' '.join(ids), [None if v is None else node_line(cat, gid, v, near, got[0][1]) * n for gid, v in zip(ids, nums)]


def node_line(cat, gid, v, near, kind):
    """Сколько узел вида kind в радиусе самоцвета получает от его строки с числом v свойства игры gid: число узла самоцвет усиливает
    или ослабляет («21% усиление эффекта значимых пассивных умений в радиусе»), дробь игра отбрасывает (share_line)."""
    up = (near.get('effect') or {}).get(kind)
    return share_line(cat, gid, v, 1 + up / 100.0) if up and v else v


def seat_line(item, key):
    """Строка key самоцвета в гнезде — о самом гнезде: его радиус и эффект узлов в нём. Она посчитана: узлами в радиусе (around)."""
    return bool((item or {}).get('around') is not None and any(gid.startswith(SEAT) for gid in key.split()))


def share_part(ids, v, share, at_least=None):
    """То же для числа v свойств игры ids (share_number): половина и т. п.; «+# к уровню …» — целое, не ниже at_least."""
    if not v:
        return v
    if at_least is not None and ids and all(RE_LEVEL.search(str(i)) for i in ids):
        n = max(at_least, math.floor(abs(v) * share))
        return n if v > 0 else -n
    return _number(v * share)


def share_line(cat, gid, v, share):
    """Сколько герой получает от числа v свойства игры gid, когда бонусы предмета усилены до доли share. Число свойства у игры
    целое, дробь она отбрасывает: 27% с долей 1,25 — это 33%, а не 33,75. Так считает Path of Building, так было в окне героя
    первой Path of Exile (форум игры, тема 3130661); слова разработчика нет. У свойства, чьё число строка пересчитывает
    (units каталога: «3,4 в секунду» — 204 в минуту), целое — число игры, а не строки."""
    unit = (((cat or {}).get('stats') or {}).get('units') or {}).get(gid)
    k = unit[0] if unit else 1
    n = math.floor(abs(v) * k * share + 1e-6)
    return _number((n if v > 0 else -n) / k)


def _strong(cat, p, share):
    """Строки паспорта p числами героя, когда бонусы предмета усилены до доли share (hands.shares): (parts, layered). Числа
    одного свойства игры на предмете складываются, и дробь отбрасывается у суммы (share_line): две строки по +1 с долей 3,5 —
    это +7. Доля идёт строкам предмета — встроенным, аффиксам, порче и вставкам. Как есть остаются: строка без числа, число
    самой вещи (её свойство, уровень дарованного умения) и «+1 … за каждые N …» (byItem: N — не бонус, а делитель). Доля 0
    («Все бонусы … применяются к вашим приспешникам вместо вас») — от строк герою не остаётся ничего."""
    if not share:
        parts = {sid: [x for x in ps if x['src'] in ('property', 'base')] for sid, ps in (p.get('parts') or {}).items()}
        return {sid: ps for sid, ps in parts.items() if ps}, [x for x in p.get('layered') or () if x['layer'] == 'aura']
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    sums = {}       # (стат или слой, свойство игры) -> (сумма строк до этой, сколько от неё уже отдано герою)

    def line(at, x, k=1):
        """Сколько к отданному герою добавит число строки x (k — множитель числа строки в стате: scale)."""
        if x.get('fixed') or x.get('gid') is None or x['src'] in ('property', 'base'):
            return x
        was, gave = sums.get(at, (0, 0))
        was += x['v'] / k
        now = share_line(cat, x['gid'], was, share)
        sums[at] = (was, now)
        return dict(x, v=_number(round((now - gave) * k, 6)))

    def layer(x):
        if x['layer'] == 'byItem' and (((table.get(x['stat']) or {}).get('byItem') or {}).get(x['cls']) or {}).get('per') == 'x':
            return x
        return line((x['stat'], x['layer'], x['cls'], x.get('gid')), x)
    return ({sid: [line((sid, x.get('gid')), x, (table.get(sid) or {}).get('scale', 1)) for x in ps]
             for sid, ps in (p.get('parts') or {}).items()}, [layer(x) for x in p.get('layered') or ()])


def shared(cat, p, share, at_least=None, whole=False):
    """Паспорт вещи, чьи бонусы герой получает долей share. Два рода долей (hands.shares, hands.take):

    whole — свойство игры усиливает бонусы предмета («20% увеличение бонусов, полученных от надетого колчана» — 1,2) или
    отдаёт их не герою («Талисман некроманта» — 0): каждая строка — целым числом (_strong).

    Правило рук (фокус при посохе с «Орудиями власти» — 0.5): числа того, что вещь даёт герою, — части статов (и свойство
    самой вещи: энергощит фокуса), слои модели героя, плоские числа самой вещи (local flat) — умножены на долю; проценты
    самой вещи (local pct) — как есть: это доля внутри её свойства, а не бонус, — так снятие вставок (bare) от доли не
    зависит. Строка стата «+# к уровню всех … умений» (все свойства игры стата — RE_LEVEL) — вниз до целого, но не ниже
    at_least (вики «Instruments of Power»: «cannot round down below 1»).

    Требования, гнёзда, свойства вещи (props) — как есть: долей идёт то, что вещь даёт герою, а не она сама. У ответа —
    share: такой паспорт второй раз долей не берётся. Доля 1, нет паспорта или он уже долей — он сам. Тот же паспорт с той
    же долей — тот же ответ (память на SHARED_MAX паспортов)."""
    if not p or share == 1 or p.get('share') is not None:
        return p
    key = (id(p), share, at_least, whole)
    got = _SHARED.get(key)
    if got is not None and got[0] is p:
        return got[1]
    local = p.get('local') or {}
    if whole:
        parts, layered = _strong(cat, p, share)
    else:
        parts = {sid: [dict(x, v=share_number(cat, sid, x['v'], share, at_least)) for x in ps]
                 for sid, ps in (p.get('parts') or {}).items()}
        layered = [x if x['layer'] == 'aura' else dict(x, v=_number(x['v'] * share)) for x in p.get('layered') or ()]
        local = {sid: dict(b, flat=b.get('flat', 0) * share, rune_flat=b.get('rune_flat', 0) * share) for sid, b in local.items()}
    out = dict(p, parts=parts, local=local, share=share,
               stats={sid: _number(sum(x['v'] for x in ps)) for sid, ps in parts.items()}, layered=layered)
    if p.get('asked'):
        out['asked'] = [dict(x, v=share_line(cat, x['gid'], x['v'], share) if whole else _number(x['v'] * share)) for x in p['asked']]
    restat(out, out['stats'])
    _remember(key, p, out)
    return out


def by_level(ps):
    """Есть ли среди паспортов ps строка «… за уровень» (слой perLevel): её число зависит от уровня героя (at_level)."""
    return any(x['layer'] == 'perLevel' for p in ps for x in (p or {}).get('layered') or ())


def at_level(cat, p, level):
    """Паспорт вещи у героя уровня level: строка «-1 ко всем характеристикам за уровень» (слой perLevel) — уже частью стата, числом
    (90 уровень — −90): дальше она идёт, как любая прибавка предмета, и второй раз уровень не считается. Нет такой строки или
    уровень не известен — тот же паспорт. Тот же паспорт на том же уровне — тот же ответ (память shared)."""
    if not level or not by_level((p,)):
        return p
    key = (id(p), 'perLevel', level)
    got = _SHARED.get(key)
    if got is not None and got[0] is p:
        return got[1]
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    parts, stats = dict(p.get('parts') or {}), dict(p.get('stats') or {})
    for x in (x for x in p['layered'] if x['layer'] == 'perLevel'):
        sid, v = x['stat'], _number(x['v'] * table[x['stat']]['perLevel'][x['cls']] * level)
        parts[sid] = [*(parts.get(sid) or ()), {'v': v, 'src': x['src'], 'text': x['text']}]
        stats[sid] = _number(stats.get(sid, 0) + v)
    out = dict(p, parts=parts, stats=stats, layered=[x for x in p['layered'] if x['layer'] != 'perLevel'])
    _remember(key, p, out)
    return out


def _remember(key, p, out):
    """Запомнить посчитанный паспорт (shared, at_level): не больше SHARED_MAX."""
    if len(_SHARED) >= SHARED_MAX:
        _SHARED.clear()
    _SHARED[key] = (p, out)


def _splits(total, cands, limit):
    """Наборы вставок, которыми набирается число строки: [набор] — набор из 1…limit вставок cands [(числа, название,
    сколько строк у вставки)], суммы чисел набора равны total. Знак строка клиента пишет словами — сравнение по модулю."""
    from itertools import combinations_with_replacement
    out = []
    for n in range(1, max(1, limit) + 1):
        for combo in combinations_with_replacement(sorted(set(cands)), n):
            if all(abs(sum(abs(c[0][k]) for c in combo) - abs(total[k])) < 1e-6 for k in range(len(total))):
                out.append(combo)
    return out


def _together(rows, sockets):
    """Сколько вставок за каждой из строк предмета, чтобы вместе их было не больше, чем гнёзд: [(сколько, одно ли это число)]. rows — наборы каждой
    строки (_splits; пусто — данные игры её не объясняют: одна вставка), строка вставки из нескольких строк — её доля. Вставок берут побольше; не
    помещаются никак — сколько есть."""
    from itertools import product
    each = [sorted({_size(f) for f in found}) or [1.0] for found in rows]
    most = tuple(x[-1] for x in each)
    if not sockets or sum(most) <= sockets + 1e-6:
        return [(x[-1], len(x) == 1) for x in each]
    fit = [ks for ks in product(*each) if sum(ks) <= sockets + 1e-6]
    best = max(fit, key=sum, default=most)
    return [(k, len(x) == 1 or bool(fit) and all(ks[n] == k for ks in fit)) for n, (k, x) in enumerate(zip(best, each))]


def _size(found):
    """Сколько гнёзд занимает набор вставок (_splits)."""
    return round(sum(1.0 / c[2] for c in found), 6)


def rune_parts(cat, item):
    """Вставки в гнёздах предмета, по одной: [{mod — номер свойства в mods, line — номер его строки, vals — числа этой
    вставки, name — её английское название в данных игры (None — строку данные игры не объясняют), sure — число
    вставок за строкой одно, exact — и сами вставки одни (34% — это 14 + 20 или 16 + 18: число вставок точное, какие
    они — нет; 36% — две одинаковых по 18), kin — обычная руна того же рода (самое короткое название из годных строке):
    ею называют вставку, когда точной не знают}].

    Одинаковые вставки игра пишет ОДНОЙ строкой с суммой («32% повышение брони, уклонения и энергетического щита» —
    две руны железа по 16%), а строка «Гнезда: S S» не говорит, какие из них заняты. Сколько вставок стоит за строкой,
    видно только по данным игры: сколькими вставками, годными этому предмету, набирается её число. Наборов бывает
    несколько (12 — Большая руна или две Малых по 6): берётся тот, где вставок больше, — свободным гнездо называют,
    только когда оно свободно наверняка; из равных по числу — набор из одинаковых. Строку, которую данные игры не
    объясняют, считают одной вставкой. Больше, чем гнёзд у предмета, вставок не бывает: «+22% к сопротивлению огню» и «+90 к максимуму
    здоровья» в двух гнёздах — по руне, хотя 90 — это и 30 + 60 (_together)."""
    import gamedata
    if not cat or not item:
        return []
    sockets = (passport(cat, item) or {}).get('sockets') or 0
    cls, tags = item.get('cls_id'), tuple(item.get('tags') or ())
    cache = cat.setdefault('_augment_lines', {})
    if (cls, tags) not in cache:
        by_line = {}
        for a in (cat.get('augments') or {}).values():
            for category, body in (a.get('on') or {}).items():
                stats, vals, lines = body.get('stats') or [], body.get('vals'), body.get('lines') or []
                if not a.get('name') or not vals or len(vals) != len(stats) or not gamedata.augment_fits(
                        category, cls, tags, a.get('on')):
                    continue
                pos = 0
                for key in lines:
                    n = len(key.split())
                    nums = vals[pos:pos + n]
                    if gamedata.way(cat, key) < 0:
                        nums = [abs(x) for x in nums]       # в строке предмета — без минуса: увеличение или уменьшение — словом
                    by_line.setdefault(key, []).append((tuple(nums), a['name'], len(lines)))
                    pos += n
        cache[(cls, tags)] = by_line
    by_line = cache[(cls, tags)]
    idx = line_index(cat, item.get('lang'))
    rows, out = [], []
    for i, m in enumerate(item.get('mods') or ()):
        if m.get('kind') != 'rune':
            continue
        for j, (shape, values) in enumerate(zip(m.get('shapes') or (), m.get('values') or ())):
            keys = [k for k, _sign in idx.get(norm(shape)) or ()]
            cands = [c for k in keys for c in by_line.get(k, ()) if len(c[0]) == len(values)]
            found = _splits(tuple(values), cands, max(sockets, 1)) if values else []
            if not values:
                # своего числа в строке нет, только числа самого текста («+1 к броне за единицу силы»): они же — числа
                # вставки в каталоге (по её английскому тексту); на ином языке чисел в тексте бывает и больше («힘 1당 방어도 +1»)
                told = {_told(x) for x in RE_PLACE.findall(shape) if x != '#'}
                cands = sorted({c for k in keys for c in by_line.get(k, ()) if told and all(abs(x) in told for x in c[0])})
                found = [(c,) for c in cands]
            rows.append((i, j, tuple(values), found, min((c[1] for c in cands), key=lambda name: (len(name), name)) if found else None))
    for (i, j, values, found, kin), (size, sure) in zip(rows, _together([r[3] for r in rows], sockets)):
        if not found:
            out.append({'mod': i, 'line': j, 'vals': values, 'name': None, 'sure': False, 'exact': False, 'kin': None, 'whole': 1})
            continue
        found = [f for f in found if _size(f) == size]
        best = max(found, key=lambda f: (len(f), len(set(f)) == 1))
        # набор из одинаковых (36% — две по 18%) — так их и ставят: вставку зовут её именем и тогда, когда число набирается ещё иначе (16 + 20)
        out += [{'mod': i, 'line': j, 'vals': v, 'name': name, 'sure': sure, 'exact': sure and (len(found) == 1 or len(best) > 1 == len(set(best))),
                 'kin': kin, 'whole': whole} for v, name, whole in best]
    # вставка из нескольких строк (идол с двумя свойствами) — одна вставка, а не по одной на строку
    seen, parts = {}, []
    for p in out:
        if p['whole'] > 1 and p['name']:
            seen[p['name']] = seen.get(p['name'], 0) + 1
            if (seen[p['name']] - 1) % p['whole']:
                continue
        parts.append(p)
    return parts[:sockets] if sockets else parts


def line_signs(cat, lang='en'):
    """Ключ строки -> номера его свойств, чьё число игра на языке lang пишет со знаком «+». Знак у каждого языка свой — «+20% к бонусу
    критического урона», «20% increased Critical Damage Bonus», — и берётся из описаний игры (слой языка: plus — catalog/build.py,
    settle_phrases). Каталог старше, без них, — у всех языков по английскому виду числа (fmt записи: «+#», «+#%»): со знаком первое число.
    Раз на каталог и язык."""
    memo = cat.setdefault('_line_signs', {})
    if lang not in memo:
        pack = (cat.get('lang') or {}).get(lang) or {}
        if pack.get('plus'):
            got = {key: tuple(pack['plus'].get(key) or ()) for key in pack.get('stats') or ()}
        else:
            got = {}
            for rec in _item_recs(cat):
                for key, fmt in zip(rec.get('lines') or (), rec.get('fmt') or ()):
                    got.setdefault(key, (0,) if str(fmt).startswith('+') else ())
        memo[lang] = got
    return memo[lang]


def game_phrase(cat, key, lang, below=False, nums=None, own=False):
    """Фраза, которой игра пишет строку key на языке lang (_phrase): (фраза, места чисел, стоит ли число с обратным знаком) или None."""
    got = _phrase(cat, key, lang, below, nums, own)
    return got and got[:3]


def _phrase(cat, key, lang, below, nums, own):
    """Фраза, которой игра пишет строку key на языке lang: (фраза с «#» на местах чисел, эти места по свойствам ключа — places,
    стоит ли в ней число с обратным знаком, номера свойств со знаком «+» у числа — line_signs) — своя строка языка у любого ключа
    свойства (gamedata.prop_keys), нет — английская (own — только своя), нет и её — None. below — число отрицательное: фраза «меньше» (less слоя); у строки её нет — обычная, и минус пишет
    само число.

    nums — числа свойств ключа (число, (от, до) или None — не знаем): фраза — та, что говорит именно их. Написаний у строки
    бывает несколько, и первым на ином языке стоит то, где число сказано словами: «весь заблокированный урон — маной» (100%),
    «на одно проклятие меньше» (−1), «заряжает дополнительный болт» (1). Оно годится только своему числу, и его игра так и
    пишет. И «1 ячейку», но «2 ячейки»: какому числу какая фраза, говорят условия самой игры (gamedata.phrase_for)."""
    import gamedata
    for code in ((lang,) if own else (lang, 'en')):
        pack = (cat.get('lang') or {}).get(code) or {}
        twins = [k for k in gamedata.prop_keys(cat, key) if (pack.get('stats') or {}).get(k)]
        if not twins:
            continue
        # слова убыли перевод даёт не каждому ключу свойства: «Verliert bei Tötung 1% des Manas», а не «Stellt … -1% … wieder her»
        mine = next((k for k in twins if below and (pack.get('less') or {}).get(k)), twins[0])
        every, less = pack['stats'][mine], (pack.get('less') or {}).get(mine) or []
        said = gamedata.phrase_for(cat, code, mine, nums)
        sure = said is not None and None not in nums        # числа известны все: фразу по ним выбрала сама игра

        def rank(text):
            """Порядок фраз: та, что игра пишет этим числам, когда известны все; без чужого числа словами, со своим знаком (своё
            число словами — уже с ним: «Не наносит физический урон» — это −100), без неназванного числа, та, что программа узнаёт на
            копии вещи (в stats; одно лишь less — написание прежних данных), та, что игра пишет этому числу, со своим числом
            словами."""
            wrong = unsaid = worded = 0
            spots = places(cat, code, mine, text)
            for spot, x in zip(spots, nums or ()):
                if x is None:
                    continue
                ends = set(x) if isinstance(x, (list, tuple)) else {x}
                if isinstance(spot, str):
                    wrong, worded = wrong + (ends != {_told(spot)}), worded + (ends == {_told(spot)})
                elif '#' not in text and len(spots) == 1 and ends == {1}:
                    worded += 1             # «дополнительный снаряд» — единица (places такую фразу не записывает)
                elif spot is None or spot >= text.count('#'):
                    unsaid += 1
            return (sure and text != said, wrong, (text in less) != below and not worded, unsaid, text not in every,
                    said is not None and text != said, -worded)
        text = min(less + every if below else every, key=rank)
        turned = text in less
        if turned and not below:
            # число больше нуля переворачивает лишь строка, у которой иной фразы нет («-1 ко всем характеристикам за уровень»). Судит
            # английская: на другом языке и «больше», и «меньше» бывают одной фразой
            english = (cat.get('lang') or {}).get('en') or {}
            turned = set((english.get('stats') or {}).get(mine) or every) <= set((english.get('less') or {}).get(mine) or less)
        return text, places(cat, code, mine, text), turned, line_signs(cat, code).get(mine) or ()
    return None


def write_line(cat, key, nums, lang, say=None, own=False):
    """Строка игры key с числами её свойств nums (по порядку ключа: число, (от, до) или None — не знаем) на языке lang — какой
    её пишет игра: (текст, форма, числа). Числа nums — какими их держит каталог в памяти: у «меньше — лучше» — размер
    уменьшения (gamedata.way). Форма и числа — какими эту строку отдаёт её же копия (itemcopy.stat_line, own_line):
    прочитанная обратно (read_line), она даёт те же числа с тем же знаком; у диапазона число — ближнее к нулю.

    Минус — словами игры («25% уменьшение …»), а нет у строки таких слов — у самого числа («-20% к сопротивлению …»); «+» —
    там, где его пишет игра (line_signs, BLANK). say(n, от, до) — как писать число n-го свойства ключа (иначе «20» и «20–30»);
    у минуса словами — уже без знака. own — только на языке lang (вещь скопирована на нём), иначе, если на нём строки нет, —
    по-английски. Строки нет или на её «#» числа не хватает — None."""
    import gamedata
    spans = [x if x is None else gamedata.said_span(cat, gid, *(x if isinstance(x, (list, tuple)) else (x, x)))
             for gid, x in zip(key.split(), nums)]
    ends = [v for x in spans if x is not None for v in x]
    got = _phrase(cat, key, lang, bool(ends) and max(ends) <= 0 and min(ends) < 0, spans, own)
    if got is None:
        return None
    phrase, spots, less, plus = got
    at = {spot: x for spot, x in zip(spots, spans) if isinstance(spot, int) and x is not None}
    text, *rest = phrase.split('#')
    shape, values = text, []
    for n, piece in enumerate(rest):
        if n not in at and len(spots) == 1 and at:      # одно число дважды: «#% увеличение брони ⏎ #% увеличение уклонения»
            at[n] = at[spots[0]]
        if n not in at:
            return None
        lo, hi = (0 - v for v in at[n]) if less else at[n]
        stat = spots.index(n) if n in spots else 0
        num = say(stat, lo, hi) if say else '%g' % lo if lo == hi else '%g–%g' % tuple(sorted((lo, hi)))
        sign = ''
        if num.startswith(('-', '+')):
            sign, num = num[0], num[1:]
            if text.endswith('+'):      # «+» стоит в самой фразе
                text, shape = text[:-1], shape[:-1]
        elif hi > 0 and (text.endswith(BLANK) or stat in plus and not less and not text.endswith(('+', '-'))):
            sign = '+'
        text += sign + num + piece
        shape += sign + '#' + piece
        values.append(float(min(abs(lo), abs(hi))))
    return text, shape, values


def game_line(cat, key, v, lang):
    """Строка игры key с числом v на языке lang — как её пишет игра («50% увеличение урона от чар», «На 54% больше урона от
    чар», отрицательное — фразой «меньше», если она есть): текст write_line, нет его — None. v — число, у строки нескольких —
    список чисел по её свойствам; (от, до) — диапазон."""
    got = write_line(cat, key, v if isinstance(v, list) else [v], lang)
    return got and got[0]


def game_parts(cat, parts, lang):
    """Части стата с «больше» на вещи для подсказки паспорта (решение автора 16.12, вариант Б): [{v, src, text, line, more?}] —
    line — строка игры с числом на языке страницы (game_line), more — часть-множитель. Части одной строки игры от одного
    источника сложены (две руны игра и так пишет одной строкой). Порядок — как на вещи: что складывается, потом «больше»."""
    out, at = [], {}
    for x in parts:
        key = x.get('key')
        k = (key, x['src'], x.get('layer') == 'more') if key else (id(x),)
        if k in at:
            out[at[k]]['v'] = _number(out[at[k]]['v'] + x['v'])
            continue
        at[k] = len(out)
        rec = {'v': x['v'], 'src': x['src'], 'text': x['text']}
        if x.get('layer') == 'more':
            rec['more'] = True
        out.append(rec)
        rec['_key'] = key
    for rec in out:
        key = rec.pop('_key')
        line = game_line(cat, key, rec['v'], lang) if key else None
        if line:
            rec['line'] = line
    return out


def view(cat, item, lang='ru'):
    """Паспорт для страницы: статы в порядке каталога, с названиями на языке страницы.
    [{id, name, short, value, unit, parts}] — только те, что на вещи есть."""
    import itemcopy
    p = passport(cat, item)
    if p is None:
        return None
    # строка части — на языке страницы, с пределами броска, как в копии
    here = itemcopy.lines_on(cat, item, lang)
    said = lambda text: text and here(text)                                                                            # noqa: E731
    packs = cat.get('lang') or {}
    names = (packs.get(lang) or {}).get('statNames') or (packs.get('ru') or {}).get('statNames') or {}
    table = cat['stats']['stats']
    order = cat['stats'].get('order') or list(table)
    rows = []
    for sid in order:
        if p['stats'].get(sid):
            full, short = names.get(sid) or (sid, sid)
            ps = [{'v': x['v'], 'src': x['src'], 'text': said(x['text'])} for x in p['parts'].get(sid) or ()]
            more = [x for x in p.get('layered') or () if x['stat'] == sid and x['layer'] == 'more'] \
                if sid in (p.get('above') or ()) else []
            if more:
                # среди частей — «больше»: число не сумма частей (above_value), и подсказка паспорта называет части строками
                # игры (game_parts; решение автора 16.12 — вариант Б)
                ps = game_parts(cat, (p['parts'].get(sid) or []) + more, lang)
            rows.append({'id': sid, 'name': full, 'short': short, 'value': p['stats'][sid],
                         'unit': table[sid].get('unit') or '', 'parts': ps})
    # проценты к стату героя (heromodel.py) — своей строкой: «ЭЩ 12%» у амулета с «12% увеличение максимума ЭЩ»
    pct = {}
    for x in p.get('layered') or ():
        if x['layer'] == 'inc' and x['stat'] in table:
            pct.setdefault(x['stat'], []).append({'v': x['v'], 'src': x['src'], 'text': said(x['text'])})
    for sid in order:
        if sid in pct and sum(x['v'] for x in pct[sid]):
            full, short = names.get(sid) or (sid, sid)
            rows.append({'id': sid, 'name': full, 'short': short, 'value': _number(sum(x['v'] for x in pct[sid])),
                         'unit': '%', 'layer': 'inc', 'parts': pct[sid]})
    return {'rows': rows, 'req': p['req'], 'sockets': p['sockets'], 'runes': p['runes'],
            'affixes': p['affixes'], 'other': p['other'], 'otherLines': p['otherLines']}
