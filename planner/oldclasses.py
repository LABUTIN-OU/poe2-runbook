# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Классы предметов прежней версии игры в старом плане — классами этой версии.

Бывает, игра делит класс предметов на несколько: в 1.0 класса Shield (0.5.5) нет — его базы разошлись по роду на
ростовые щиты (TowerShield, род str_armour), тарджеты (Targe, str_dex_armour) и гербовые щиты (CrestShield,
str_int_armour). Какой прежний класс на какие разделён — правило каталога classesBefore (catalog/extra/game.json, там
и источник). План, записанный при прежней версии, читается сам: upgrade переводит в нём такие классы.
  - Класс с родом базы — тот из новых классов, у чьих баз (без наград) этот род есть: по базам каталога. Такого нет —
    все новые классы, род остаётся (о нём скажет проверка плана, как и раньше).
  - Без рода — все новые классы. У цели (одно название, одно описание базы) все не записать — её род берётся у этапа,
    который действует на её шаге (use; правило программы «нет рода — как у этапа»). У этапа рода нет — цель остаётся
    как была, проверка плана её покажет.
Что переводится в файле билда:
  - слоты, записанные автором (прежний вид): классы периодов (wear[].classes; род — kind периода), список classes
    (все новые классы: это перечень того, что носят за забег) и описание базы gear слота (вид ещё старше; одним классом
    не назвать — gear уходит, и период берёт перечень classes, как у слота без gear);
  - описание базы у цели (gear): «Shield str_int_armour» -> «CrestShield str_int_armour»;
  - название цели-группы игры: «Щиты · Броня / Энергощит (Shield · Armour / Energy Shield)» -> «Гербовые щиты
    (CrestShield)» — род по английской подписи (buildplan.kinds), название — группа каталога (places._group);
    приписка после названия («: жёлтый») остаётся.
Названия баз и общие названия («Гербовый щит (Crest Shield)») не трогаются: так базы называются и в новой версии.
Перевод действует, только когда каталог его называет, баз прежнего класса в каталоге нет, а у новых классов есть: с
каталогом прежней версии план идёт как есть. Образец — перевод слотов в места игры (places.upgrade); этот идёт раньше
него (server.load_plan, server.plan_parts): места читают классы периодов уже новыми.
"""
import buildstage
import gamedata
import places
import slotwear

RULE = 'classesBefore'      # правило каталога (часть rules): {прежний класс: [классы этой версии]}


def table(cat):
    """{прежний класс: [классы этой версии]} — что переводить с этим каталогом; {} — нечего."""
    if not isinstance(cat, dict):
        return {}
    if cat.get('_classes_before') is None:
        rule = (cat.get('rules') or {}).get(RULE)
        have = {b.get('class') for b in (cat.get('bases') or {}).values() if isinstance(b, dict)}
        cat['_classes_before'] = {
            old: list(new) for old, new in (rule.items() if isinstance(rule, dict) else ())
            if isinstance(old, str) and old not in have and isinstance(new, list) and new
            and all(isinstance(c, str) and c in have for c in new)}
    return cat['_classes_before']


def _kinds(cat, cls):
    """Роды баз класса (метки рода защиты) — у баз без наград (demigods)."""
    return {t for b in (cat.get('bases') or {}).values() if isinstance(b, dict) and b.get('class') == cls
            and 'demigods' not in (b.get('tags') or ()) for t in b.get('tags') or () if t in gamedata.ARMOUR_KINDS}


def targets(cat, old, kind=None):
    """Классы этой версии вместо прежнего класса old: с родом — те, у чьих баз он есть (нет таких — все), без рода —
    все. [] — old не переводится."""
    new = table(cat).get(old) or []
    mine = [c for c in new if kind and kind in _kinds(cat, c)]
    return mine or list(new)


def classes(cat, names, kind=None):
    """Список классов в классах этой версии: порядок тот же, без повторов. Переводить нечего — тот же список."""
    if not isinstance(names, list) or not any(isinstance(c, str) and c in table(cat) for c in names):
        return names
    out = []
    for c in names:
        for x in (targets(cat, c, kind) if isinstance(c, str) and c in table(cat) else [c]):
            if x not in out:
                out.append(x)
    return out


def spec(cat, text, kind=None):
    """Описание базы («Shield str_int_armour») в классах этой версии; kind — род, если описание его не называет (род
    этапа). Переводить нечего — text; одним описанием не назвать (классов несколько) — None."""
    cls, own = gamedata.spec_parts(text)
    if cls not in table(cat):
        return text
    new = targets(cat, cls, own or kind)
    if len(new) != 1:
        return None
    return '%s %s' % (new[0], own) if own else new[0]


def _old_group(cat, text):
    """Название цели — группа игры прежнего класса: (прежний класс, подпись рода по-английски или None); иначе None."""
    en = gamedata.title_names(text)[1] if isinstance(text, str) else ''
    parts = [p.strip() for p in en.split(gamedata.GROUP_SEP)] if en else []
    if not parts or parts[0] not in table(cat) or len(parts) > 2:
        return None
    return parts[0], (parts[1] if len(parts) == 2 else None)


def title(cat, text, kind=None):
    """Название цели-группы прежнего класса — группой этой версии: «Щиты · Броня / Энергощит (Shield · Armour / Energy
    Shield)» -> «Гербовые щиты (CrestShield)»; приписка после названия остаётся. kind — род, если группа его не называет
    (род этапа). Не такая группа или одной группой не назвать — None."""
    old = _old_group(cat, text)
    if not old:
        return None
    own = None
    if old[1]:
        import buildplan    # здесь: подписи родов — у страницы «Билд», а она сама стоит на gamedata и places
        own = {k['label']: k['id'] for k in buildplan.kinds(cat, 'en')}.get(old[1])
        if own is None:
            return None
    new = targets(cat, old[0], own or kind)
    grp = places._group(cat, new[0], own or kind) if len(new) == 1 else None
    if not grp:
        return None
    return grp[0] + text[text.index(')') + 1:]


def _slot(cat, s):
    """Слот, записанный автором (прежний вид), в классах этой версии; переводить нечего — тот же s."""
    if not isinstance(s, dict) or s.get('place'):
        return s
    out = s
    if isinstance(s.get('wear'), list):
        wear = []
        for p in s['wear']:
            if isinstance(p, dict) and isinstance(p.get('classes'), list):
                kind = p['kind'] if isinstance(p.get('kind'), str) and p['kind'].strip() else None
                cl = classes(cat, p['classes'], kind)
                if cl is not p['classes']:
                    p = dict(p, classes=cl)
            wear.append(p)
        if any(a is not b for a, b in zip(wear, s['wear'])):
            out = dict(out, wear=wear)
    if isinstance(s.get('classes'), list):
        cl = classes(cat, s['classes'])
        if cl is not s['classes']:
            out = dict(out, classes=cl)
    if isinstance(s.get('gear'), str):
        new = spec(cat, s['gear'])
        if new is None:
            out = {k: v for k, v in out.items() if k != 'gear'}
        elif new != s['gear']:
            out = dict(out, gear=new)
    return out


def _goal(cat, g, stage_kind):
    """Цель в классах этой версии: описание базы gear и название группы; переводить нечего — та же g."""
    if not isinstance(g, dict):
        return g
    out = g
    if isinstance(g.get('gear'), str) and gamedata.spec_parts(g['gear'])[0] in table(cat):
        new = spec(cat, g['gear'], stage_kind(g.get('use')))
        if new and new != g['gear']:
            out = dict(out, gear=new)
    if not (g.get('any') or g.get('stat') or g.get('part')) and _old_group(cat, g.get('title')):
        new = title(cat, g['title'], stage_kind(g.get('use')))
        if new and new != g['title']:
            out = dict(out, title=new)
    return out


def upgrade(cat, build, steps):
    """Файл билда в классах этой версии игры: слоты прежнего вида, описания баз и названия групп у целей (см. выше).
    steps — шаги маршрута (какой этап действует на шаге цели). Переводить нечего — тот же build."""
    if not isinstance(build, dict) or not table(cat):
        return build
    idx = slotwear.step_index(steps)
    stages = build.get('stages') if isinstance(build.get('stages'), list) else []
    route = {'stages': stages, 'steps': [{'id': s} for s in sorted(idx, key=idx.get)]}

    def stage_kind(use):
        # род базы защиты у этапа, который действует на шаге use (нет такого шага — с начала забега)
        try:
            st = buildstage.at(route, idx.get(use)) if stages else None
        except (KeyError, TypeError, IndexError, AttributeError):
            return None
        kind = (st or {}).get('kind')
        return kind if isinstance(kind, str) and kind else None

    out = build
    for key, one in (('slots', lambda x: _slot(cat, x)), ('goals', lambda x: _goal(cat, x, stage_kind))):
        if isinstance(build.get(key), list):
            new = [one(x) for x in build[key]]
            if any(a is not b for a, b in zip(new, build[key])):
                out = dict(out, **{key: new})
    return out
