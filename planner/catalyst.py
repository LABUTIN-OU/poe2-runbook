# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Катализаторы: качество кольца, амулета и «Цепкой кольчуги (Grasping Mail)» — на сколько процентов больше становятся свойства одного вида.
Надетой вещи «Крафт» и окно F2 зовут тот, с которым герой сильнее всего (step), и говорят, где его берут (where).

Что говорит игра (таблицы клиента 1.0.1.2.2):
  Чему     — кольцу и амулету (AlternateQualityTypes: ItemClass; в тексте каждого — «on a ring or amulet»); нательному доспеху — только со
             свойством базы «Catalysts can be applied to this item». Поясу и колчану — никогда.
  Что      — свойства с меткой катализатора (Mods: ImplicitTags): и свои у базы, и с ремесла, и расколотые, и очернённые. «+10% к сопротивлению
             всем стихиям» растёт от огненного, холодного и молнии: у него все три метки. Зачарования не растут. Сверено на 64 кольцах и амулетах
             героев лестницы: «Радужное кольцо (Prismatic Ring)» с 20% огня — +12% ко всем стихиям, а сама база даёт не больше +10%.
  Сколько  — до 20% (KeywordPopups: MaximumQuality); «+N% к максимуму качества» (кольца Разлома, Сущность Разлома) поднимает предел, но не выше
             50% (заметки 1.0.0). Число — бросок × (1 + качество / 100), дробь отброшена (itemstats.share_line): «+2 к уровню умений» остаётся +2.
  Прежнее  — качество другого вида пропадает целиком («Replaces other quality types»). Осквернённую вещь не изменить.
  Копия    — числа в ней уже с качеством; само оно — строкой «Качество (защитные свойства): +20% (augmented)» (WORDS — её слова у каждого клиента).

Сколько даёт одна штука, игра не говорит (по вики, чем выше уровень предмета, тем меньше), поэтому программа говорит только о полном качестве."""
import math
import re

import basepick
import craftdesk
import craftplan
import heroinput
import herostats
import i18n
import invest
import itemcopy
import itemstats
import modeffect
from i18n import tr

# катализатор -> метка свойств, которые он усиливает: порядок таблицы игры, он же — порядок WORDS
KINDS = {'Flesh Catalyst': 'life', 'Neural Catalyst': 'mana', 'Carapace Catalyst': 'defences', "Uul-Netol's Catalyst": 'physical', "Xoph's Catalyst": 'fire',
         "Tul's Catalyst": 'cold', "Esh's Catalyst": 'lightning', "Chayula's Catalyst": 'chaos', 'Reaver Catalyst': 'attack', 'Sibilant Catalyst': 'caster',
         'Skittering Catalyst': 'speed', 'Adaptive Catalyst': 'attribute', 'Necrotic Catalyst': 'minion'}
# строка качества на вещи — словами каждого клиента (AlternateQualityTypes: Description)
WORDS = {
    'en': ('Quality (Life Modifiers)', 'Quality (Mana Modifiers)', 'Quality (Defence Modifiers)', 'Quality (Physical Modifiers)', 'Quality (Fire Modifiers)', 'Quality (Cold Modifiers)', 'Quality (Lightning Modifiers)', 'Quality (Chaos Modifiers)', 'Quality (Attack Modifiers)', 'Quality (Caster Modifiers)', 'Quality (Speed Modifiers)', 'Quality (Attribute Modifiers)', 'Quality (Minion Modifiers)'),
    'ru': ('Качество (свойства здоровья)', 'Качество (свойства маны)', 'Качество (защитные свойства)', 'Качество (физические свойства)', 'Качество (свойства урона от огня)', 'Качество (свойства урона от холода)', 'Качество (свойства урона от молнии)', 'Качество (свойства урона хаосом)', 'Качество (свойства атак)', 'Качество (чародейские свойства)', 'Качество (свойства скорости)', 'Качество (свойства характеристик)', 'Качество (свойства приспешников)'),
    'de': ('Qualität (Lebens-Modifikatoren)', 'Qualität (Mana-Modifikatoren)', 'Qualität (Defensiv-Modifikatoren)', 'Qualität (physische Modifikatoren)', 'Qualität (Feuer-Modifikatoren)', 'Qualität (Kälte-Modifikatoren)', 'Qualität (Blitz-Modifikatoren)', 'Qualität (Chaos-Modifikatoren)', 'Qualität (Angriffs-Modifikatoren)', 'Qualität (Zauber-Modifikatoren)', 'Qualität (Geschwindigkeits-Modifikatoren)', 'Qualität (Attribut-Modifikatoren)', 'Qualität (Kreatur-Modifikatoren)'),
    'fr': ('Qualité (Modificateurs de Vie)', 'Qualité (Modificateurs de Mana)', 'Qualité (Modificateurs de Défense)', 'Qualité (Modificateurs Physiques)', 'Qualité (Modificateurs de Feu)', 'Qualité (Modificateurs de Froid)', 'Qualité (Modificateurs de Foudre)', 'Qualité (Modificateurs de Chaos)', "Qualité (Modificateurs d'Attaque)", 'Qualité (Modificateurs de Lanceur de sorts)', 'Qualité (Modificateurs de Vitesse)', "Qualité (Modificateurs d'Attribut)", 'Qualité (Modificateurs de Créature)'),
    'es': ('Calidad (mods. de vida)', 'Calidad (mods. de maná)', 'Calidad (mods. de defensa)', 'Calidad (mods. de físico)', 'Calidad (mods. de fuego)', 'Calidad (mods. de hielo)', 'Calidad (mods. de rayo)', 'Calidad (mods. de caos)', 'Calidad (mods. de ataque)', 'Calidad (mods. de lanzador de hechizos)', 'Calidad (mods. de velocidad)', 'Calidad (mods. de atributos)', 'Calidad (mods. de esbirros)'),
    'pt': ('Qualidade (Modificadores de Vida)', 'Qualidade (Modificadores de Mana)', 'Qualidade (Modificadores de Defesa)', 'Qualidade (Modificadores Físicos)', 'Qualidade (Modificadores de Fogo)', 'Qualidade (Modificadores de Frio)', 'Qualidade (Modificadores Elétricos)', 'Qualidade (Modificadores de Caos)', 'Qualidade (Modificadores de Ataque)', 'Qualidade (Modificadores de Conjurador)', 'Qualidade (Modificadores de Velocidade)', 'Qualidade (Modificadores de Atributos)', 'Qualidade (Modificadores de Lacaio)'),
    'ja': ('品質 (ライフモッド)', '品質 (マナモッド)', '品質(防御力モッド)', '品質 (物理モッド)', '品質 (火モッド)', '品質 (冷気モッド)', '品質 (雷モッド)', '品質(混沌モッド)', '品質 (アタックモッド)', '品質 (キャスターモッド)', '品質 (スピードモッド)', '品質 (能力値モッド)', '品質 (ミニオンモッド)'),
    'ko': ('퀄리티 (생명력 속성 부여)', '퀄리티 (마나 속성 부여)', '퀄리티 (방어 속성 부여)', '퀄리티 (물리 속성 부여)', '퀄리티 (화염 속성 부여)', '퀄리티 (냉기 속성 부여)', '퀄리티 (번개 속성 부여)', '퀄리티 (카오스 속성 부여)', '퀄리티 (공격 속성 부여)', '퀄리티 (시전 속성 부여)', '퀄리티 (속도 속성 부여)', '퀄리티 (능력치 속성 부여)', '퀄리티 (소환수 속성)'),
    'th': ('ค่าคุณภาพ (ม็อดพลังชีวิต)', 'ค่าคุณภาพ (ม็อดมานา)', 'ค่าคุณภาพ (ม็อดค่าป้องกัน)', 'ค่าคุณภาพ (ม็อดกายภาพ)', 'ค่าคุณภาพ (ม็อดไฟ)', 'ค่าคุณภาพ (ม็อดน้ำแข็ง)', 'ค่าคุณภาพ (ม็อดสายฟ้า)', 'ค่าคุณภาพ (ม็อดเคออส)', 'ค่าคุณภาพ (ม็อดโจมตี)', 'ค่าคุณภาพ (ม็อดนักเวท)', 'ค่าคุณภาพ (ม็อดความเร็ว)', 'ค่าคุณภาพ (ม็อดค่าคุณสมบัติ)', 'ค่าคุณภาพ (ม็อดมิเนียน)'),
    'zh-Hant': ('品質（生命詞綴）', '品質（魔力詞綴）', '品質（防禦詞綴）', '品質（物理詞綴）', '品質（火焰詞綴）', '品質（冰冷詞綴）', '品質（閃電詞綴）', '品質（混沌詞綴）', '品質（攻擊詞綴）', '品質（法術詞綴）', '品質（速度詞綴）', '品質（能力值詞綴）', '品質（召喚物詞綴）'),
    'tr': ('Kalite (Can Değiştiricileri)', 'Kalite (Mana Değiştiricileri)', 'Kalite (Savunma Değiştiricileri)', 'Kalite (Fiziksel Değiştiricileri)', 'Kalite (Ateş Değiştiricileri)', 'Kalite (Soğuk Değiştiricileri)', 'Kalite (Yıldırım Değiştiricileri)', 'Kalite (Kaos Değiştiricileri)', 'Kalite (Saldırı Değiştiricileri)', 'Kalite (Büyücü Değiştiricileri)', 'Kalite (Hız Değiştiricileri)', 'Kalite (Nitelik Değiştiricileri)', 'Kalite (Minyon Değiştiricileri)'),
}
CLASSES = ('Ring', 'Amulet')
BESIDE = 'ItemCanHaveBaseAndCatalystQuality'        # свойство базы, с которым катализатор берёт и нательный доспех
FULL, TOP = 20, 50                                  # полное качество — и выше чего его не поднять ничем
MORE, FIXED = 'local_maximum_quality_+', 'local_maximum_quality_is_%'
APART = ('enchant', 'rune')                         # строки, которых качество не касается
# метка «защита» у игры — на всём, что о броне, уклонении и энергощите; у подробной копии и таблицы каталога (affinity) они — порознь
GUARD = {'armour': 'defences', 'evasion': 'defences', 'energy_shield': 'defences'}
# чего нет в таблице меток каталога: в ней только метки родства, а характеристик и общей защиты среди них нет
ATTRIBUTE = re.compile(r'(additional_)?(strength|dexterity|intelligence|all_attributes)(_and_(dexterity|intelligence))?(_\+%)?')
GLOBAL = re.compile(r'(global|shield)_armour_evasion_energy_shield_\+%.*')


def takes(cat, item):
    """Берёт ли вещь item катализатор: кольцо, амулет или доспех, чья база это обещает. Осквернённая — нет."""
    if not item or item.get('corrupted') or item.get('lang') not in WORDS:
        return False
    return item.get('cls_id') in CLASSES or BESIDE in ((basepick.of_item(cat, item) or {}).get('implicits') or ())


def quality(cat, item):
    """Качество от катализатора на вещи: (метка его свойств, процент); нет его — (None, 0)."""
    tags = dict(zip(WORDS.get(item.get('lang')) or (), KINDS.values()))
    for p in item.get('plain') or ():
        name = itemstats.cut_line(p.get('text'))[0].strip()
        if name in tags and p.get('values'):
            return tags[name], p['values'][0]
    return None, 0


def _stats(cat, item, m):
    """Свойства игры строки m вещи item: {код: число}."""
    return heroinput.item_stats(cat, dict(item, mods=[m]), own=True)[0]


def tags_of(cat, item, m):
    """Метки катализаторов у свойства m вещи item. Подробная копия называет метки сама, в заголовке свойства; у простой и у того, что собрал
    «Крафт», они — по числам свойства, как у родства (affinity). Характеристики и общую защиту по-своему не знает ни та, ни другая."""
    if m.get('kind') in APART:
        return frozenset()
    ids, words = _stats(cat, item, m), (((cat.get('lang') or {}).get(item.get('lang')) or {}).get('affinity') or {}).get('tags') or {}
    of = (((cat.get('jewels') or {}).get('affinity') or {}).get('tags')) or {}
    said = {words[w] for w in m['tags'] if w in words} if m.get('tags') else {t for gid in ids for t in of.get(gid) or ()}
    said |= {'attribute'} if any(ATTRIBUTE.fullmatch(x) for x in ids) else set()
    said |= {'defences'} if any(GLOBAL.fullmatch(x) for x in ids) else set()
    return frozenset(GUARD.get(t, t) for t in said) & frozenset(KINDS.values())


def limit(cat, item):
    """До скольких процентов поднимают качество вещи: 20, а со свойством «+N% к максимуму качества» — больше."""
    got = {}
    for m in item.get('mods') or ():
        for gid, v in _stats(cat, item, m).items() if m.get('kind') not in APART else ():
            got[gid] = got.get(gid, 0) + v
    return min(TOP, int(got.get(FIXED) or FULL + got.get(MORE, 0)))


def _bare(cat, item, m, up):
    """Броски свойства m простой копии: в ней числа уже с качеством up%, а бросков нет. Берётся наименьший, из какого такое число выходит."""
    lines, units, out = ((cat.get('mods') or {}).get(m.get('fam')) or {}).get('lines'), (cat.get('stats') or {}).get('units') or {}, []
    for shape, vals in zip(m['shapes'], m['values']):
        got = itemstats.read_line(cat, item['lang'], shape, vals, lines)
        of = dict(zip(itemstats.places(cat, item['lang'], got[0], shape), got[0].split())) if got else {}
        row = []
        for n, v in enumerate(vals):
            k = (units.get(of.get(n)) or (1,))[0]           # целое у игры — её число, а не число строки (itemstats.share_line)
            low = math.ceil(abs(v) * k * 100 / (100.0 + up) - 1e-6) / k
            row.append(math.copysign(low, v) if itemstats.share_line(cat, of.get(n), low, 1 + up / 100.0) == abs(v) else v)
        out.append(row)
    return out


def _raised(cat, item, m, was, now):
    """Свойство m, чьё качество было was%, а стало now%: новой записью. Прочее, что его усиливает (up подробной копии), остаётся."""
    raw = m.get('raw') or (_bare(cat, item, m, was) if was else m['values'])
    return modeffect._strong(cat, item['lang'], dict(m, raw=raw), max(0, (m.get('up') or was) - was + now))


def _told(cat, item, name, q):
    """Строки блока свойств вещи с качеством q% катализатора name: прежняя строка о качестве от катализатора уходит."""
    words, plain = WORDS[item['lang']], [p for p in item.get('plain') or () if itemstats.cut_line(p.get('text'))[0].strip() not in WORDS[item['lang']]]
    line = itemcopy.stat_line('%s: +%d%%' % (words[list(KINDS).index(name)], q))
    return [dict(line, **({'sec': plain[0]['sec']} if plain and 'sec' in plain[0] else {})), *plain]


def grown(cat, item, name):
    """Вещь item с полным качеством катализатора name. None — ни одного её числа он не поднимет."""
    tag, (was, had), full = KINDS[name], quality(cat, item), limit(cat, item)
    if tag == was and had >= full:
        return None
    mods, up = [], False
    for m in item.get('mods') or ():
        tags = tags_of(cat, item, m)
        a, b = had if was in tags else 0, full if tag in tags else 0
        new = _raised(cat, item, m, a, b) if a != b else m
        up = up or b > a and new['values'] != m['values']
        mods.append(new)
    return dict(craftdesk.dup(item), mods=mods, plain=_told(cat, item, name, full)) if up else None


def step(desk, key, item):
    """Верный шаг надетому item места key: катализатор, с которым герой сильнее всего (выживаемость × урон), — видом Desk.quality_step. None —
    вещь его не берёт, до карт (раньше им взяться неоткуда), итога героя программа не знает или он растёт меньше чем на процент."""
    if (desk.ilvl or 0) < craftplan.MAPS_FROM or not takes(desk.cat, item) or desk.for_worn(desk.slot_of_key(key), key) is desk:
        return None

    def worth(x):
        """Герой с вещью x на этом месте: (выживаемость, урон против надетого) — логарифмами; выживаемости не посчитать — None."""
        life = desk.alive({key: x})
        return life if life is None else (life, (desk.ask_measure('dealt', key, x) or {}).get('worth') or 0)
    at, best = worth(item), None
    for name in KINDS if at is not None else ():
        new = grown(desk.cat, item, name)
        then = worth(new) if new is not None else None
        if then is None or then[0] - at[0] <= -invest.LEAST:            # выживаемости ради урона не отдают
            continue
        gain = sum(then) - sum(at)
        if best is None or gain > best[0] + 1e-9:
            best = gain, name, new
    if best is None or math.exp(best[0]) < 1 + invest.LEAST:
        return None
    _gain, name, new = best
    was, full = quality(desk.cat, item), limit(desk.cat, item)
    lines = desk.after_step(key, new)
    # что вырастет: части выживаемости — больше всех выросшие, и не выше предела («холод 72 → 75%»: лишнее герою ничего не даёт), — и урон
    parts = [dict(x, heroNew=x['heroNew'] if x['cap'] is None else min(x['heroNew'], x['cap'])) for x in lines if x.get('firm') and x['delta'] > 0]
    parts = sorted((x for x in parts if x['heroNew'] > x['hero']), key=lambda x: (x['hero'] - x['heroNew']) / max(1, abs(x['hero'])))[:2]
    told = [craftdesk.part_words(desk, parts)] if parts else []
    told += [craftdesk.gain_words([x for x in lines if x['id'] == herostats.DAMAGE and x['rel'] > 0])]
    return {'act': 'catalyst', 'side': None, 'sure': True, 'p': 1.0, 'uses': [name], 'after': new,
            'label': i18n.join(' · ', [x for x in told if x]) or tr('заметно усилит'), 'note': tr('качество %d → %d%%') % (was[1] if was[0] == KINDS[name] else 0, full)}


def where(game):
    """Где берут катализаторы — именами игры на языке страницы (game — craftplan.Game): «Разлом · Дерево зарождения». Из монстров Разлома падают
    дары утробы, из «Обильного дара утробы (Lavish Wombgift)» Дерево выращивает валюту, среди неё и катализаторы: с 0.5.0 их даёт только оно
    (официальные заметки 0.5.0; заметки 1.0.0 и 1.0.1 этого не меняют)."""
    return i18n.join(' · ', [game.name(x) for x in ('Breach', 'The Genesis Tree')])
