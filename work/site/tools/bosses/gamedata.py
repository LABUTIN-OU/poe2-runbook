# -*- coding: utf-8 -*-
"""Таблицы игры для расчёта ударов боссов (раздел сайта «Боссы»).

Откуда таблицы. `fetch.py` выгружает их из файлов игры инструментами каталога программы (`catalog/dat_fetch.py`:
pathofexile-dat, схема poe-tool-dev) в `work/bestiary/gamedata/<версия игры>/<Таблица>.json.gz` — массив строк, ссылка
на строку другой таблицы = её номер, список ссылок = список номеров. Таблицы в открытый репозиторий не идут (как
`catalog/sources`): там только сохранённый расчёт `work/site/src/bosses/calc-<версия>.json`. Рядом с ними —
`UnblockableMarks.json.gz` (красные метки «нельзя заблокировать» из файлов анимаций клиента) и `Helpers.json.gz` (какого
невидимого помощника выпускает умение вида move_daemon, чего тело босса сыграть не может, статы урона из файлов тел и
какими наборами статов бьют взмахи): обе пишет `marks.py`.

Имена на языках клиента берутся у каталога программы, ничего не перекачивая: `catalog/sources/<версия>/dat/
MonsterVarieties.json.gz` и `NPCTextAudio.json.gz` (столбцы по языкам), `world_areas.json` (зона → её боссы),
`catalog/data/<версия>/lang-<код>.json` (названия зон). Нет полного каталога версии — те же файлы раннего
(`catalog/sources|data/<версия>-early/`: зоны и названия — из таблиц игры этой версии; так в день новой версии).
Чего о зоне нет в каталоге — метки (арена вершинного босса), «это карта», «уникальная», место на атласе, флаги заданий,
что поднимают уровень зоны, — из полной выгрузки таблиц той же версии `work/dat/<версия>/` (steam_tables.py)."""
import gzip
import json
from collections import Counter
from functools import lru_cache
from pathlib import Path

from biomes import read_source                               # тот же разбор SOURCE.txt, что у биомов

HERE = Path(__file__).resolve().parent                       # work/site/tools/bosses
ROOT = HERE.parents[3]                                       # корень проекта
MARKS = 'UnblockableMarks.json.gz'                           # красные метки «нельзя заблокировать» (marks.py)
HELPERS = 'Helpers.json.gz'                                  # невидимые помощники боссов и статы тел (marks.py)


def gamedata_dir(root, version):
    return Path(root) / 'work' / 'bestiary' / 'gamedata' / version


def catalog_path(root, kind, version, name):
    """Файл каталога программы этой версии игры: catalog/<kind>/<версия>/<name>, а нет его там — у раннего каталога
    той же версии (catalog/<kind>/<версия>-early/: зоны, названия на языках, боссы зон — из таблиц игры этой версии,
    до полных данных). kind — 'sources' или 'data'. Нет нигде — путь полной версии (ошибку чтения скажет читающий)."""
    for folder in (version, version + '-early'):
        path = Path(root) / 'catalog' / kind / folder / name
        if path.is_file():
            return path
    return Path(root) / 'catalog' / kind / version / name


class Tables:
    """Таблицы одной версии игры. table(имя) — список строк (словари) выгрузки pathofexile-dat. marks=False — без
    красных меток (mark отвечает «нет») и без помощников (helper отвечает «никого»): версия, клиента которой уже нет."""

    def __init__(self, version, root=ROOT, marks=True):
        self.version = version
        self.root = Path(root)
        self.marks = marks
        self.folder = gamedata_dir(root, version)
        if not (self.folder / 'MonsterVarieties.json.gz').is_file():
            raise SystemExit('нет таблиц игры %s в %s: их выгружает work/site/tools/bosses/fetch.py' % (
                version, self.folder))
        self._cache = {}

    def table(self, name):
        if name not in self._cache:
            with gzip.open(self.folder / (name + '.json.gz'), 'rt', encoding='utf-8') as f:
                self._cache[name] = json.load(f)
        return self._cache[name]

    # --- каталог программы: имена на языках клиента -----------------------------------------------------------------

    def catalog_table(self, name):
        """Таблица каталога программы с именами по языкам: {'Id': [...], <столбец>: {язык: [...]}}."""
        key = 'cat:' + name
        if key not in self._cache:
            path = self.catalog('sources', 'dat/%s.json.gz' % name)
            with gzip.open(path, 'rt', encoding='utf-8') as f:
                self._cache[key] = json.load(f)['columns']
        return self._cache[key]

    @lru_cache(maxsize=None)
    def _name_rows(self):
        return {mid: i for i, mid in enumerate(self.catalog_table('MonsterVarieties')['Id'])}

    def catalog_name(self, mid, lang):
        """Имя монстра на языке клиента (каталог программы); None — такой разновидности нет."""
        i = self._name_rows().get(mid)
        return self.catalog_table('MonsterVarieties')['Name'][lang][i] if i is not None else None

    def world_areas(self):
        key = 'world_areas'
        if key not in self._cache:
            data = json.loads(self.catalog('sources', 'world_areas.json').read_text(encoding='utf-8'))
            self._cache[key] = data if isinstance(data, dict) else {a['id']: a for a in data}
        return self._cache[key]

    def area_names(self, lang):
        key = 'areas:' + lang
        if key not in self._cache:
            path = self.catalog('data', 'lang-%s.json' % lang)
            self._cache[key] = json.loads(path.read_text(encoding='utf-8')).get('areas') or {}
        return self._cache[key]

    def catalog(self, kind, name):
        """Файл каталога программы этой версии (catalog_path: полная версия, нет файла — ранний каталог той же)."""
        return catalog_path(self.root, kind, self.version, name)

    # --- полная выгрузка таблиц версии (work/dat/<версия>/): зоны и атлас --------------------------------------------

    def dat(self, name):
        """Строки таблицы из полной выгрузки той же версии игры (work/dat/<версия>/, её пишет steam_tables.py) — для
        таблиц, которых нет среди таблиц расчёта (SPEC в fetch.py). None — выгрузки этой версии нет или ширина строки
        таблицы не сошлась со схемой (SOURCE.txt): её столбцам верить нельзя."""
        key = 'dat:' + name
        if key not in self._cache:
            folder, rows = self.root / 'work' / 'dat' / self.version, None
            if (folder / 'SOURCE.txt').is_file():
                ok, off, _how, _when = read_source(folder)
                if name in ok and name not in off:
                    with gzip.open(folder / (name + '.json.gz'), 'rt', encoding='utf-8') as f:
                        rows = json.load(f)
            self._cache[key] = rows
        return self._cache[key]

    def zone_tags(self, code):
        """Метки зоны (WorldAreas.Tags: pinnacle_boss — арена вершинного босса). В зонах раннего каталога меток нет (их
        выгрузка — без этого столбца): тогда — из таблиц игры той же версии (dat); нет и их — метки той же зоны у основы
        раннего каталога (early.json, base). Основа — прежняя версия игры: метки, поставленной позже, она не знает (так
        до 1.0.1 в разделе не было Севиры: её арену игра пометила только в 1.0.1). Какая версия дала метки —
        tags_version."""
        if 'tags' not in self._cache:
            areas = self.world_areas()
            self.tags_version = self.version
            tags = {c: a.get('tags') or [] for c, a in areas.items()}
            if not any('tags' in a for a in areas.values()):
                world, names = self.dat('WorldAreas'), self.dat('Tags')
                if world and names:
                    tags = {r['Id']: [names[i]['Id'] for i in r.get('Tags') or ()] for r in world}
                else:
                    tags, self.tags_version = {}, None
                    early = self.root / 'catalog' / 'sources' / (self.version + '-early') / 'early.json'
                    base = json.loads(early.read_text(encoding='utf-8')).get('base') if early.is_file() else None
                    path = self.root / 'catalog' / 'sources' / str(base) / 'world_areas.json'
                    if base and path.is_file():
                        data = json.loads(path.read_text(encoding='utf-8'))
                        data = data if isinstance(data, dict) else {a['id']: a for a in data}
                        tags = {c: data[c].get('tags') or [] for c in areas if c in data}
                        self.tags_version = base
            self._cache['tags'] = tags
        return self._cache['tags'].get(code) or []

    def zone_facts(self):
        """{код зоны: {map — зона-карта (IsMapArea), unique — уникальная карта (IsUniqueMapArea), atlas — у неё есть место
        на атласе (EndgameMapLocations → EndgameMaps), flags — на сколько поднимает её уровень каждый флаг заданий
        (QuestFlags: +1 за флаг, а стоит он в списке дважды — +2)}} из таблиц игры той же версии (dat); None — их нет:
        тогда список боссов — только по коду зоны, а уровень зоны кампании — один, младший."""
        if 'facts' not in self._cache:
            world, maps, places = self.dat('WorldAreas'), self.dat('EndgameMaps'), self.dat('EndgameMapLocations')
            facts = None
            if world and maps and places:
                atlas = {maps[x['Map']]['WorldArea'] for x in places if x.get('Map') is not None}
                facts = {r['Id']: {'map': bool(r.get('IsMapArea')), 'unique': bool(r.get('IsUniqueMapArea')),
                                   'atlas': i in atlas, 'flags': sorted(Counter(r.get('QuestFlags') or ()).values())}
                         for i, r in enumerate(world)}
            self._cache['facts'] = facts
        return self._cache['facts']

    # --- строки таблиц ------------------------------------------------------------------------------------------------

    @lru_cache(maxsize=None)
    def stat_id(self, i):
        return self.table('Stats')[i]['Id'] if i is not None else None

    @lru_cache(maxsize=None)
    def variety_index(self):
        return {r['Id']: r for r in self.table('MonsterVarieties')}

    def variety(self, mid):
        return self.variety_index().get(mid)

    @lru_cache(maxsize=None)
    def _effect_levels(self):
        out = {}
        for r in self.table('GrantedEffectsPerLevel'):
            out.setdefault(r['GrantedEffect'], []).append(r)
        return out

    @lru_cache(maxsize=None)
    def _set_levels(self):
        out = {}
        for r in self.table('GrantedEffectStatSetsPerLevel'):
            out.setdefault(r['StatSet'], []).append(r)
        return out

    @lru_cache(maxsize=None)
    def effect_by_id(self):
        return {r['Id']: i for i, r in enumerate(self.table('GrantedEffects'))}

    def stat_set(self, i):
        s = self.table('GrantedEffectStatSets')[i]
        return {
            'id': s['Id'],
            'implicit': [self.stat_id(x) for x in s['ImplicitStats']],
            'constant': dict(zip([self.stat_id(x) for x in s['ConstantStats']], s['ConstantStatsValues'])),
            'baseEff': s['BaseEffectiveness'], 'incEff': s['IncrementalEffectiveness'],
            'dmgIncEff': s['DamageIncrementalEffectiveness'],
            'levels': [self.set_level(e) for e in self._set_levels().get(i, [])],
        }

    def set_level(self, e):
        return {
            'gemLevel': e['GemLevel'], 'actorLevel': e['ActorLevel'], 'baseMultiplier': e['BaseMultiplier'],
            'attackCrit': e['AttackCritChance'], 'spellCrit': e['SpellCritChance'],
            'float': dict(zip([self.stat_id(x) for x in e['FloatStats']], e['FloatStatsValues'])),
            'additional': dict(zip([self.stat_id(x) for x in e['AdditionalStats']], e['AdditionalStatsValues'])),
            'flags': [self.stat_id(x) for x in e['AdditionalFlags']],
            'triggers': list(e['GrantedEffects'] or []),
        }

    @lru_cache(maxsize=None)
    def skill_types(self, active):
        """Типы умения игры (ActiveSkills.ActiveSkillTypes → ActiveSkillType.Id: Attack, Spell, Projectile…); None —
        в таблицах этой версии типов нет (тогда атаку отличает список видов в calc.py)."""
        if active is None or not (self.folder / 'ActiveSkillType.json.gz').is_file():
            return None
        row = self.table('ActiveSkills')[active]
        if 'ActiveSkillTypes' not in row:
            return None
        names = self.table('ActiveSkillType')
        return tuple(names[i]['Id'] for i in row['ActiveSkillTypes'] or [])

    @lru_cache(maxsize=None)
    def effect(self, index):
        """Умение (GrantedEffects) в читаемом виде: id, вид (ActiveSkills: geometry_spell, empty_action_attack…), его
        название в игре, время применения, строки по уровням (перезарядка), наборы статов с их строками по уровням."""
        g = self.table('GrantedEffects')[index]
        act = self.table('ActiveSkills')[g['ActiveSkill']] if g['ActiveSkill'] is not None else {}
        sets = ([g['StatSet']] if g['StatSet'] is not None else []) + list(g['AdditionalStatSets'] or [])
        return {
            'index': index, 'id': g['Id'], 'skill': act.get('Id'), 'name': act.get('DisplayedName'),
            'types': self.skill_types(g['ActiveSkill']),
            'castTime': g['CastTime'],
            'perLevel': [{k: r[k] for k in ('Level', 'Cooldown', 'StoredUses', 'AttackSpeedMultiplier', 'AttackTime',
                                            'ActorLevel')} for r in self._effect_levels().get(index, [])],
            'sets': [self.stat_set(s) for s in sets],
        }

    def mark(self, mid, effect_id):
        """Красная метка «нельзя заблокировать» на анимации, из которой бьёт умение этого монстра (marks.py, RULES.md
        «Красная метка»): True — стоит, False — нет или анимации в файлах нет (shown), None — стоит не во всех стойках,
        и его ли она, файлы не говорят."""
        return self._red(mid)['monsters'][mid].get(effect_id, {'own': False})['own'] if self.marks else False

    # из чего calc.py доказывает, что красной вспышки у удара нет; без таблицы меток (marks=False) не доказано ничего
    def shown(self, mid, effect_id):
        """Анимация умения (или его запуска) есть в файлах, и красной метки в ней нет."""
        return self.marks and self.mark(mid, effect_id) is False and effect_id in self._red(mid)['seen'][mid]

    def no_red(self, mid):
        """У монстра нет ни одного следа красных приёмов: ни метки, ни стата (marks.py, clean)."""
        return self.marks and mid in self._red(mid)['clean']

    def red_clips(self, mid, effect_id=None):
        """Всё с красной меткой у тела монстра — анимации и вещи, которые они ведут; или те анимации, что играет умение."""
        if not self.marks:
            return set()
        red = self._red(mid)
        if effect_id is None:
            return set(red['marks'][mid])
        rows = red['monsters'][mid].get(effect_id, {'rows': {}})['rows']
        return {clip for block in rows.values() for clip, at, _hit in block if at}

    # невидимые помощники (marks.py; RULES.md, «Удары невидимых помощников»)
    def helper(self, effect_id):
        """Кого выпускает умение вида move_daemon: id монстра-помощника; None — в таблице игры MoveDaemon строки нет."""
        return self._aids()['helpers'].get(effect_id) if self.marks else None

    def unplayed(self, mid, effect_id):
        """Действия этого умения в файле действий монстра нет: само тело босса его не сыграет."""
        return self.marks and effect_id in self._aids(mid)['unplayed'][mid]

    def body(self, mid):
        """Статы урона из файла тела монстра (.ot) и его предков: {стат: значение} (marks.py, body_stats)."""
        return self._aids(mid, 'bodies')['bodies'][mid] if self.marks else {}

    def swings(self, mid, effect_id):
        """Номера наборов статов, которыми бьют взмахи удара вблизи у тела этого монстра (marks.py, blows); None — не найдено."""
        return self._aids(mid, 'swings')['swings'][mid].get(effect_id) if self.marks else None

    def _aids(self, mid=None, part='unplayed'):
        """Таблица помощников (её пишет marks.py). Нет её или этого монстра в её части part — стоп."""
        redo = 'python -X utf8 work/site/tools/bosses/marks.py <проект> --version %s' % self.version
        if 'aids' not in self._cache:
            path = self.folder / HELPERS
            if not path.is_file():
                raise SystemExit('нет таблицы невидимых помощников (%s): без неё у боссов пропали бы удары, которые наносят '
                                 'помощники. Прочесть из установленной игры: %s' % (path, redo))
            with gzip.open(path, 'rt', encoding='utf-8') as f:
                self._cache['aids'] = json.load(f)
        aids = self._cache['aids']
        if mid is not None and mid not in aids.get(part, ()):
            raise SystemExit('монстра %s нет в таблице помощников (%s): список боссов новее её. Заново: %s' % (
                mid, HELPERS, redo))
        return aids

    def _red(self, mid):
        """Таблица красных меток (её пишет marks.py). Нет её, этого монстра в ней или она прежнего вида — стоп."""
        redo = 'python -X utf8 work/site/tools/bosses/marks.py <проект> --version %s' % self.version
        if 'marks' not in self._cache:
            path = self.folder / MARKS
            if not path.is_file():
                raise SystemExit('нет красных меток «нельзя заблокировать» (%s): без них сайт обещал бы блок там, где '
                                 'игра его не даёт. Прочесть из установленной игры: %s' % (path, redo))
            with gzip.open(path, 'rt', encoding='utf-8') as f:
                red = json.load(f)
            if not {'seen', 'marks', 'clean'} <= set(red):
                raise SystemExit('%s — прежнего вида, без списка известных анимаций. Заново: %s' % (path, redo))
            red['seen'] = {m: set(sids) for m, sids in red['seen'].items()}
            self._cache['marks'] = red
        red = self._cache['marks']
        if mid not in red['monsters']:
            raise SystemExit('монстра %s нет среди красных меток (%s): список боссов новее её. Заново: %s' % (
                mid, MARKS, redo))
        return red

    def mod(self, index):
        m = self.table('Mods')[index]
        stats = []
        for i in range(1, 9):
            s = m.get('Stat%d' % i)
            if s is not None:
                stats.append((self.stat_id(s), m.get('Stat%dValue' % i)))
        return {'id': m['Id'], 'stats': stats, 'effects': list(m.get('GrantedEffectsPerLevel') or [])}

    @lru_cache(maxsize=None)
    def monster_stats(self, level):
        for r in self.table('DefaultMonsterStats'):
            if str(r['DisplayLevel']) == str(level):
                return r
        raise KeyError(level)

    def monster_type(self, variety):
        return self.table('MonsterTypes')[variety['MonsterType']]

    RARITIES = ('normal', 'magic', 'rare', 'unique')

    def resists(self, variety, rarity='unique'):
        """Сопротивления монстра {стихия: %}: профили его типа (MinorColdResist, MinorColdVuln…), столбец «<Стихия>4» —
        по редкости [обычный, волшебный, редкий, уникальный]; у босса — последнее, одно число — для всех. Так же считает
        poe2db (сверено: Азиния и Жеонор — холод 45, Арбитр пепла — огонь 45 и холод −15). Командир, которого игра ставит на
        арену редким монстром (rarity: ручной слой, placed), — третье: огонь Бортола — 20, а не 45. Нули не пишутся."""
        out = {}
        for ri in self.monster_type(variety)['MonsterResistances']:
            r = self.table('MonsterResistances')[ri]
            for el in ('Fire', 'Cold', 'Lightning', 'Chaos'):
                col = r.get(el + '4') or []
                v = col[self.RARITIES.index(rarity)] if len(col) >= 4 else (col[0] if col else 0)
                if v:
                    out[el.lower()] = out.get(el.lower(), 0) + v
        return out
