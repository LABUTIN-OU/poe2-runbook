# -*- coding: utf-8 -*-
"""Таблицы игры для расчёта ударов боссов: выгрузка инструментами каталога программы (catalog/dat_fetch.py —
pathofexile-dat, его схема и Node во временной папке).

    python -X utf8 work/site/tools/bosses/fetch.py <проект>          сказать, что будет скачано, и ничего не качать
    python -X utf8 work/site/tools/bosses/fetch.py <проект> --yes    скачать (только с согласия автора: ~155 МБ с CDN игры)
        [--tables A,B]      только эти таблицы (остальные в папке версии не трогаются)
        [--expect 0.5.5.10] CDN отдаёт другую версию игры — стоп, ничего не качается и не пишется
    python -X utf8 work/site/tools/bosses/fetch.py <проект> --from work/dat/<версия> [--tables A,B]
                        без загрузки: таблицы, уже прочитанные из установленного клиента (их читает
                        work/dat/tools/steam_tables.py), — версия = имя папки

Пишет `work/bestiary/gamedata/<версия игры>/<Таблица>.json.gz` (только английский: имена на языках берутся у каталога
программы) и `SOURCE.txt` — версия, инструменты, дата, столбцы. Таблицы в открытый репозиторий не идут."""
import gzip
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent

# таблицы и столбцы, которые читают calc.py и сборщик урона героя catalog/build_damage.py (имена — по схеме dat-schema
# poe2/_Core.gql; столбца, которого в схеме нет, здесь быть не может: загрузка откажет вся)
SPEC = {'tables': [
    {'name': 'MonsterVarieties', 'columns': [
        'Id', 'Name', 'MonsterType', 'Mods', 'GrantedEffects', 'Mods2', 'DamageMultiplier', 'LifeMultiplier',
        'AttackSpeed', 'Special_Mods', 'Part1_Mods', 'Part2_Mods', 'Endgame_Mods', 'BossHealthBar', 'AttackCrit',
        'InheritsFrom', 'TauntGrantedEffect', 'PoiseThreshold',
        # размер монстра: ObjectSize — размер для столкновений, ModelSizeMultiplier — масштаб модели в % (сколько частей
        # умения вроде «Извержения» попадает по боссу; добавлено 04.12.2026 к дню 1.0)
        'ObjectSize', 'ModelSizeMultiplier',
        # приручаемые звери героя (часть beasts файла урона; добавлено 30.12.2026)
        'MonsterCategory', 'NotSpectre', 'ExperienceMultiplier', 'MaximumAttackDistance', 'MainHand_ItemClass']},
    # IsSummoned — «призванный» вид: его атака считается от DefaultMonsterStats.MinionDamage (RULES.md, правило 9; добавлено
    # 26.12.2026 по записям боёв)
    {'name': 'MonsterTypes', 'columns': ['Id', 'Armour', 'Evasion', 'EnergyShieldFromLife', 'DamageSpread',
                                         'MonsterResistances', 'IsSummoned', 'BaseDamageIgnoresAttackSpeed']},
    {'name': 'MonsterResistances', 'columns': ['Id'] + ['%s%d' % (e, i) for e in ('Fire', 'Cold', 'Lightning', 'Chaos')
                                                       for i in range(1, 6)]},
    {'name': 'DefaultMonsterStats', 'columns': [
        'DisplayLevel', 'Damage', 'Evasion', 'Accuracy', 'MonsterLife', 'Experience', 'Armour', 'Difficulty',
        'MinionDamage', 'AilmentThreshold', 'PoiseThreshold', 'MoreElementalDamage', 'MoreChaosDamage']},
    {'name': 'GrantedEffects', 'columns': ['Id', 'IsSupport', 'CastTime', 'ActiveSkill', 'StatSet',
                                           'AdditionalStatSets']},
    {'name': 'GrantedEffectsPerLevel', 'columns': ['GrantedEffect', 'Level', 'Cooldown', 'StoredUses',
                                                   'AttackSpeedMultiplier', 'AttackTime', 'ActorLevel']},
    {'name': 'GrantedEffectStatSets', 'columns': ['Id', 'ImplicitStats', 'ConstantStats', 'ConstantStatsValues',
                                                  'BaseEffectiveness', 'IncrementalEffectiveness',
                                                  'DamageIncrementalEffectiveness']},
    {'name': 'GrantedEffectStatSetsPerLevel', 'columns': [
        'StatSet', 'GemLevel', 'SpellCritChance', 'AttackCritChance', 'BaseResolvedValues', 'AdditionalStatsValues',
        'GrantedEffects', 'AdditionalFlags', 'FloatStats', 'InterpolationBases', 'AdditionalStats',
        'StatInterpolations', 'FloatStatsValues', 'ActorLevel', 'BaseMultiplier']},
    # типы умения (Attack, Spell, Projectile…): ими игра и poe2db отличают атаку от чар
    {'name': 'ActiveSkills', 'columns': ['Id', 'DisplayedName', 'Description', 'ShortDescription', 'ActiveSkillTypes']},
    {'name': 'ActiveSkillType', 'columns': ['Id']},
    {'name': 'Stats', 'columns': ['Id']},
    {'name': 'Mods', 'columns': ['Id', 'Domain', 'GenerationType'] + ['Stat%d' % i for i in range(1, 9)]
     + ['Stat%dValue' % i for i in range(1, 9)] + ['GrantedEffectsPerLevel']},
    {'name': 'MonsterMapDifficulty', 'columns': ['MapLevel', 'LifePercentIncrease', 'DamagePercentIncrease', 'Stat1',
                                                 'Stat2', 'Stat3', 'Stat3Value', 'Stat4', 'Stat4Value']},
    {'name': 'MonsterMapBossDifficulty', 'columns': ['MapLevel', 'BossLifePercentIncrease',
                                                     'BossDamagePercentIncrease', 'Stat1', 'Stat2', 'Stat3',
                                                     'BossIncItemQuantity', 'Stat4', 'BossIncItemRarity', 'Stat5',
                                                     'BossAilmentPercentDecrease']},
    {'name': 'EffectivenessCostConstants', 'columns': ['Id', 'Multiplier']},
    # уровень приспешника по уровню камня (planner/herodamage.py считает «2 × уровень камня»; таблица — на случай, если
    # в новой версии правило другое; добавлено 04.12.2026 к дню 1.0)
    {'name': 'MinionGemLevelScaling', 'columns': ['GemLevel', 'MinionLevel']},
    # вид монстра (зверь — Beast), каким зверем становится приручённый и чем он бьёт (часть beasts; добавлено 30.12.2026)
    {'name': 'MonsterCategories', 'columns': ['Name']},
    {'name': 'SpectreOverrides', 'columns': ['Monster', 'Spectre']},
    {'name': 'ItemClasses', 'columns': ['Id']},
]}


def chosen(argv):
    """SPEC или только таблицы ключа --tables; таблицы, которой в SPEC нет, — None (и сказано)."""
    if '--tables' not in argv:
        return SPEC
    want = set(argv[argv.index('--tables') + 1].split(','))
    spec = {'tables': [t for t in SPEC['tables'] if t['name'] in want]}
    if {t['name'] for t in spec['tables']} != want:
        print('нет таких таблиц в SPEC: %s' % ', '.join(sorted(want - {t['name'] for t in spec['tables']})))
        return None
    return spec


def from_folder(root, folder, spec, out=None):
    """Без загрузки: таблицы, уже прочитанные из установленного клиента, — папка вида work/dat/<версия>/ (её пишет
    work/dat/tools/steam_tables.py: строки того же вида, что у выгрузки, со всеми столбцами схемы). Оставляет столбцы
    SPEC и пишет их в work/bestiary/gamedata/<имя папки>/ (out — другая папка: проба). Таблица, у которой ширина строки
    не сошлась со схемой или число строк не то (SOURCE.txt папки), или без столбца из SPEC — стоп, ничего не пишется."""
    sys.path.insert(0, str(HERE))
    from biomes import read_source  # noqa: E402  (тот же разбор SOURCE.txt, что у таблиц биомов)
    folder = Path(folder).resolve()
    if not (folder / 'SOURCE.txt').is_file():
        print('нет %s: это не папка таблиц из клиента' % (folder / 'SOURCE.txt'))
        return 2
    ok, off, how, when = read_source(folder)
    tables = {}
    for t in spec['tables']:
        name = t['name']
        if name in off or name not in ok:
            print('%s: %s — стоп, ничего не записано' % (name, 'ширина строки не сошлась со схемой' if name in off
                                                       else 'нет среди таблиц, у которых ширина сошлась'))
            return 3
        with gzip.open(folder / (name + '.json.gz'), 'rt', encoding='utf-8') as f:
            rows = json.load(f)
        keep = ['_index'] + t['columns']
        missing = [c for c in keep if rows and c not in rows[0]]
        if len(rows) != ok[name] or missing:
            print('%s: %s — стоп, ничего не записано' % (name, 'строк %d, в SOURCE.txt %d' % (len(rows), ok[name])
                                                       if len(rows) != ok[name] else 'нет столбцов ' + ', '.join(missing)))
            return 3
        want = set(keep)
        tables[name] = [{k: v for k, v in r.items() if k in want} for r in rows]
    out = Path(out) if out else root / 'work' / 'bestiary' / 'gamedata' / folder.name
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        raw = json.dumps(rows, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        with open(out / (name + '.json.gz'), 'wb') as fh:
            with gzip.GzipFile(filename=name + '.json', mode='wb', fileobj=fh, mtime=0, compresslevel=9) as gz:
                gz.write(raw)
    try:
        where = folder.relative_to(root).as_posix()
    except ValueError:
        where = str(folder)
    note = ('Взяты %s без загрузки из %s (там — таблицы из установленного клиента: %s; %s); оставлены только столбцы '
            'ниже.\nСтолбцы: %s\n' % (time.strftime('%Y-%m-%d %H:%M'), where, how, when,
                                      '; '.join('%s: %s' % (t['name'], ', '.join(t['columns'])) for t in spec['tables'])))
    source = out / 'SOURCE.txt'
    if spec is SPEC or not source.is_file():
        source.write_text('Таблицы игры %s для расчёта ударов боссов (work/site/tools/bosses/calc.py).\n' % folder.name
                          + note, encoding='utf-8')
    else:
        with open(source, 'a', encoding='utf-8') as f:
            f.write('\nДобавлены: %s.\n' % ', '.join(tables) + note)
    print('таблицы %s: %s (%s) — из %s, без загрузки' % (folder.name, out, ', '.join(tables), folder))
    return 0


def main(argv):
    root = Path(argv[0]).resolve()
    if '--from' in argv:
        spec = chosen(argv)
        return 2 if spec is None else from_folder(root, argv[argv.index('--from') + 1], spec)
    sys.path.insert(0, str(root / 'catalog'))
    import dat_fetch  # noqa: E402  (инструменты каталога программы)
    if '--yes' not in argv:
        names = argv[argv.index('--tables') + 1] if '--tables' in argv else ', '.join(t['name'] for t in SPEC['tables'])
        print('скачано будет во временную папку %s (после — убирается целиком):\n'
              '  Node.js %s для Windows — %s, %.1f МБ (размер и SHA-256 сверяются), если его там нет;\n'
              '  pathofexile-dat %s — registry.npmjs.org, несколько МБ;\n'
              '  схема таблиц — по адресу, который даёт установленный pathofexile-dat-schema (обычно %s), ~3 МБ;\n'
              '  таблицы игры (%s), только английский — CDN игры: индекс и пакеты с этими таблицами, до ~155 МБ.\n'
              'В проект — сжатый JSON в work/bestiary/gamedata/<версия>/. Качать — с согласия автора, с ключом --yes.'
              % (Path(tempfile.gettempdir()) / 'poe2-dat-fetch', dat_fetch.NODE_VERSION, dat_fetch.NODE_URL,
                 dat_fetch.NODE_SIZE / 1e6, dat_fetch.DAT_VERSION if hasattr(dat_fetch, 'DAT_VERSION') else '',
                 dat_fetch.SCHEMA_URL, names))
        return 0
    spec = chosen(argv)
    if spec is None:
        return 2
    expect =argv[argv.index('--expect') + 1] if '--expect' in argv else None
    work = Path(tempfile.gettempdir()) / 'poe2-dat-fetch'
    work.mkdir(parents=True, exist_ok=True)
    node, _ = dat_fetch.ensure_node(work)
    cli, versions = dat_fetch.ensure_package(work, node)
    # схема таблиц — тем же путём, что catalog/dat_fetch.py --prepare: адрес — у установленного pathofexile-dat-schema
    schema_path = work / 'schema.min.json'
    if not schema_path.is_file():
        import urllib.request
        url, fmt = dat_fetch.schema_source(work / 'pkg')
        req = urllib.request.Request(url, headers={'User-Agent': dat_fetch.AGENT})
        with urllib.request.urlopen(req, timeout=60) as r:
            schema_path.write_bytes(r.read())
        print('== схема таблиц: %s (%.1f МБ)' % (url, schema_path.stat().st_size / 1e6))
    else:
        url, fmt = dat_fetch.schema_source(work / 'pkg')
    schema = json.loads(schema_path.read_text(encoding='utf-8'))
    found, widths = dat_fetch.check_schema(schema, spec, fmt)
    if found:
        print('схема не сходится с таблицами:\n  ' + '\n  '.join(found))
        return 3
    patch, notes = dat_fetch.choose_patch(dat_fetch.patch_answers())
    if expect and patch != expect:
        print('CDN отдаёт версию %s, ждали %s: стоп, таблицы не скачаны' % (patch, expect))
        shutil.rmtree(work, ignore_errors=True)
        return 4
    export = work / 'export'
    export.mkdir(exist_ok=True)
    config = dat_fetch.config_for(patch, spec)
    config['translations'] = ['English']
    (export / 'config.json').write_text(json.dumps(config, ensure_ascii=False, indent=1), encoding='utf-8')
    code, bundles = dat_fetch.run_export(node, cli, schema_path, export, work / 'export.log')
    if code != 0:
        print((work / 'export.log').read_text(encoding='utf-8', errors='replace')[-3000:])
        return 1
    shifted = dat_fetch.check_widths(export / 'files', widths)
    if shifted:
        print('ширина строк не сходится со схемой: %s' % shifted)
        return 3
    out = root / 'work' / 'bestiary' / 'gamedata' / patch
    out.mkdir(parents=True, exist_ok=True)
    for f in sorted((export / 'tables' / 'English').glob('*.json')):
        raw = f.read_bytes()
        json.loads(raw)
        with open(out / (f.name + '.gz'), 'wb') as fh:
            with gzip.GzipFile(filename=f.name, mode='wb', fileobj=fh, mtime=0, compresslevel=9) as gz:
                gz.write(raw)
    note = ('Выгружены %s инструментами каталога программы (catalog/dat_fetch.py): %s; язык — английский; '
            'пакетов CDN — %s.\nСтолбцы: %s\n' % (time.strftime('%Y-%m-%d %H:%M'), json.dumps(versions), bundles,
                                                 '; '.join('%s: %s' % (t['name'], ', '.join(t['columns']))
                                                           for t in spec['tables'])))
    source = out / 'SOURCE.txt'
    if spec is SPEC or not source.is_file():
        source.write_text('Таблицы игры %s для расчёта ударов боссов (work/site/tools/bosses/calc.py).\n' % patch + note,
                          encoding='utf-8')
    else:
        with open(source, 'a', encoding='utf-8') as f:
            f.write('\nДокачано: %s.\n' % ', '.join(t['name'] for t in spec['tables']) + note)
    # рабочая папка загрузки (Node, pathofexile-dat, пакеты CDN) — убирается целиком
    shutil.rmtree(work, ignore_errors=True)
    print('таблицы %s: %s (%s); рабочая папка загрузки убрана' % (patch, out, ', '.join(t['name'] for t in spec['tables'])))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
