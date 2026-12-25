# -*- coding: utf-8 -*-
"""Раздел «Свойства»: какие классы предметов стоят на сайте и из каких страниц весов берутся их свойства — одно правило
для fetch.py (что качать), data.py (что собирать) и check.py (что сверять).

Класс стоит на сайте, если у него есть база, что падает белой (каталог игры: bases.json, drop == 'n'); род доспеха, где не
падает ни одна (сила, ловкость и интеллект), — по базам, что получают особым путём (drop == 'r'). Страница весов —
страница poe2db `https://poe2db.tw/us/<имя>`: имя — английское название класса из таблицы классов игры (пробелы —
«_»), у доспеха с несколькими родами — страница на каждый род («Helmets_str_int»); у класса с одним родом (фокус,
баклер, щиты) суффикса рода нет. Самоцветы — страницы каталога по виду (Jewel_Ruby …): их собирает catalog/build.py из
данных игры, poe2db здесь не нужен."""

LANGS = ['en', 'ru', 'de', 'es', 'fr', 'ja', 'ko', 'pt', 'th', 'tr']
# пять групп первой страницы и порядок плиток в группе (Макет 4): оружие — сначала одноручное, потом двуручное
GROUPS = (('weapon', ('Wand', 'Sceptre', 'Dagger', 'One Hand Sword', 'One Hand Mace', 'Spear', 'TrapTool', 'Staff', 'Bow',
                      'Crossbow', 'Warstaff', 'Two Hand Sword', 'Two Hand Mace', 'Talisman')),
          ('offhand', ('Focus', 'Quiver', 'Buckler', 'TowerShield', 'Targe', 'CrestShield')),
          ('armour', ('Helmet', 'Body Armour', 'Gloves', 'Boots')),
          ('jewellery', ('Amulet', 'Ring', 'Belt')),
          ('jewel', ('Jewel',)))
# род доспеха (метка игры без «_armour»): порядок кнопок вида защиты — как в игре: сила, ловкость, интеллект, связки
KINDS = ('str', 'dex', 'int', 'str_dex', 'str_int', 'dex_int', 'str_dex_int')
ARMOUR = '_armour'
JEWEL_ORDER = ('strjewel', 'dexjewel', 'intjewel')        # метки вида самоцвета: сила, ловкость, интеллект


def white(cat):
    """{класс: [база]} — базы, что падают белыми. Род доспеха, где не падает ни одна, — базы, что получают особым путём;
    сделанные рунами (метка runeforged) — не в счёт: их куют из этих же."""
    bases = [b for b in (cat.get('bases') or {}).values() if isinstance(b, dict) and b.get('class')]
    falls = {(b['class'], kind_of(b)) for b in bases if b.get('drop') == 'n'}
    out = {}
    for b in bases:
        if b.get('drop') == 'n' or (b.get('drop') == 'r' and kind_of(b) and (b['class'], kind_of(b)) not in falls
                                    and 'runeforged' not in (b.get('tags') or ())):
            out.setdefault(b['class'], []).append(b)
    return out


def kind_of(base):
    """Род доспеха базы: «str_int» — или None (не доспех)."""
    return next((t[:-len(ARMOUR)] for t in base.get('tags') or () if isinstance(t, str) and t.endswith(ARMOUR)), None)


def plan(cat):
    """[{cls, kind, page, bases}] в порядке первой страницы: kind — род доспеха («int»), вид самоцвета (английское
    название базы: «Ruby») или None; page — имя страницы весов (у самоцвета — страница каталога); bases — английские
    названия баз этого рода из white. Класса без базы, что падает белой, здесь нет."""
    by = white(cat)
    plural = ((cat.get('lang') or {}).get('en') or {}).get('classNames') or {}
    out = []
    for _group, classes in GROUPS:
        for cls in classes:
            bases = by.get(cls)
            if not bases:
                continue
            if cls == 'Jewel':
                # виды — в порядке атрибутов, как роды доспехов: рубин (сила), изумруд (ловкость), сапфир (интеллект)
                rank = lambda b: next((n for n, t in enumerate(JEWEL_ORDER) if t in (b.get('tags') or ())), 99)   # noqa: E731
                for b in sorted(bases, key=lambda b: (rank(b), b.get('name') or '')):
                    out.append({'cls': cls, 'kind': b['name'], 'page': 'Jewel_' + b['name'], 'bases': [b['name']]})
                continue
            kinds = sorted({kind_of(b) for b in bases if kind_of(b)}, key=lambda k: KINDS.index(k) if k in KINDS else 99)
            name = (plural.get(cls) or cls).replace(' ', '_')
            if len(kinds) > 1:
                for k in kinds:
                    out.append({'cls': cls, 'kind': k, 'page': '%s_%s' % (name, k),
                                'bases': sorted(b['name'] for b in bases if kind_of(b) == k)})
            else:
                out.append({'cls': cls, 'kind': kinds[0] if kinds else None, 'page': name,
                            'bases': sorted(b['name'] for b in bases)})
    return out


def group_of(cls):
    return next((g for g, classes in GROUPS if cls in classes), None)
