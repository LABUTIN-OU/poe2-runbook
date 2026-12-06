# -*- coding: utf-8 -*-
"""Таблицы игры для расчёта ударов боссов: выгрузка инструментами каталога программы (catalog/dat_fetch.py —
pathofexile-dat, его схема и Node во временной папке).

    python -X utf8 work/site/tools/bosses/fetch.py <проект>          сказать, что будет скачано, и ничего не качать
    python -X utf8 work/site/tools/bosses/fetch.py <проект> --yes    скачать (только с согласия автора: ~155 МБ с CDN игры)
        [--tables A,B]      только эти таблицы (остальные в папке версии не трогаются)
        [--expect 0.5.5.10] CDN отдаёт другую версию игры — стоп, ничего не качается и не пишется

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
        'ObjectSize', 'ModelSizeMultiplier']},
    {'name': 'MonsterTypes', 'columns': ['Id', 'Armour', 'Evasion', 'EnergyShieldFromLife', 'DamageSpread',
                                         'MonsterResistances']},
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
]}


def main(argv):
    root = Path(argv[0]).resolve()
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
    spec = SPEC
    if '--tables' in argv:
        want = set(argv[argv.index('--tables') + 1].split(','))
        spec = {'tables': [t for t in SPEC['tables'] if t['name'] in want]}
        if {t['name'] for t in spec['tables']} != want:
            print('нет таких таблиц в SPEC: %s' % ', '.join(sorted(want - {t['name'] for t in spec['tables']})))
            return 2
    expect = argv[argv.index('--expect') + 1] if '--expect' in argv else None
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
