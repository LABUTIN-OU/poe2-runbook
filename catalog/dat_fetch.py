# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Таблицы игры прямо с сервера обновлений GGG — одной командой, не дожидаясь открытых выгрузок.

После выхода версии игры repoe-fork выкладывает свои таблицы через 8–24 часа (0.4.0, 0.5.0), а файлы самой игры лежат
на сервере обновлений GGG с первой минуты. Команда делает весь порядок из описания catalog/dat_pack.py:

    python -I -X utf8 catalog/dat_fetch.py --expect 1.0.0

1. Версия патча — у сервера обновлений GGG (patch.pathofexile2.com:13060: тот же ответ, что получает клиент игры);
   для сверки — ggpk.exposed и poe-versions.obsoleet.org (сторонние, спрашивают тот же сервер, с задержкой). Расходятся —
   берётся ответ GGG. --expect: версия игры другая (сервер ещё отдаёт прежнюю) — код 4. --patch — назвать самому.
2. Рабочая папка вне проекта (по умолчанию <TEMP>/poe2-dat-fetch): Node.js (архив nodejs.org, SHA-256 сверяется с
   записанным ниже) и pathofexile-dat (npm, без установочных скриптов). Уже стоят — не качаются; --node — свой node.
3. Схема таблиц (dat-schema; тот же файл, что берёт pathofexile-dat): каждая таблица и каждый столбец из
   catalog/extra/dat-export.json в ней есть — иначе отказ (код 3) до загрузки файлов игры.
4. pathofexile-dat: индекс и пакеты с patch-poe2.poecdn.com/<версия>/Bundles2 (кэш — в рабочей папке: повтор их заново
   не качает), таблицы на 11 языках, файлы игры и сами файлы таблиц. Программе выгрузки подаётся проверенная схема.
   Языки, которых программа выгрузки не знает (EXTRA_LANGS — турецкий: у игры он с 1.0, у pathofexile-dat 16.0.1 его
   нет), дописываются в её список языков при запуске; их таблиц после выгрузки нет — отказ.
5. Ширина строки каждой таблицы по схеме = ширине строки в файле игры. Нет — схема ещё не догнала патч: pathofexile-dat
   этого не замечает и читает столбцы со сдвигом. Код 4 и какие таблицы — повторить позже (dat-schema правят от часа до
   суток после выхода); --accept-width ТАБЛИЦА[,…] — принять, посмотрев глазами. Ширина, проверенная раньше, записана у
   таблицы в dat-export.json (width): ровно она проходит сама, другая — тот же отказ.
6. catalog/dat_pack.py -> <dest> (по умолчанию catalog/sources/<версия патча>/dat; запись — dat/SOURCE.txt), проверки:
   refresh.check_dat (вид значений, опоры) и связи зон (catalog/dat_world.py: по ним catalog/refresh.py --early собирает
   ранний каталог). Не прошло — отказ, <dest> не тронут.
7. Рабочая папка удаляется (--keep — оставить; после отказа она остаётся сама — кэш для повтора; --clean — убрать).

Заранее, без файлов игры: --prepare — Node, pathofexile-dat и проверка схемы; рабочая папка остаётся.
Из установленного клиента, без загрузки: --steam <папка игры> --patch <версия>. Программа выгрузки читает те же файлы с
диска (её режим «steam»), остальной порядок тот же: схема, ширина строк, упаковка, проверки. Версию называет вызов — сам
клиент её не называет, сервер обновлений не спрашивается; в dat/SOURCE.txt пишутся размер и время записи индекса
пакетов клиента. Файлы игры не качаются; схема таблиц (~2,7 МБ) и здесь берётся свежая — или из сохранённого файла
(--schema ФАЙЛ: та же схема, что у прежней выгрузки этой версии, — тогда без загрузки вовсе). Рабочую папку с Node и
пакетом лучше оставлять (--keep). Так таблицы берутся после правки игры (хотфикса), когда клиент уже обновился.
Загрузки: Node ~41 МБ (если его нет), npm-пакеты ~0,3 МБ, схема ~2,5 МБ, индекс ~115 МБ, пакеты игры ~300 МБ.
Коды выхода: 0 — готово (или уже выгружено); 2 — неверный вызов; 3 — отказ; 4 — данных ещё нет (версия, схема).
"""
import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent            # catalog/
sys.path.insert(0, str(HERE))
import dat_world  # noqa: E402
import refresh  # noqa: E402 — Refused, коды выхода, check_dat, stem

OK, USAGE, REFUSED, NOT_YET = refresh.OK, refresh.USAGE, refresh.REFUSED, refresh.NOT_YET
Refused = refresh.Refused

PATCH_SERVER = ('patch.pathofexile2.com', 13060)
THIRD_PARTY = (('ggpk.exposed', 'https://ggpk.exposed/version?poe=2'),
               ('poe-versions.obsoleet.org', 'https://poe-versions.obsoleet.org/'))
RE_PATCH = re.compile(r'\d+(?:\.\d+){2,5}')
RE_CDN = re.compile(r'https?://patch-poe2\.poecdn\.com/(\d+(?:\.\d+){2,5})/')
CDN = 'patch-poe2.poecdn.com/%s/Bundles2'
# Node.js: LTS «Lithium» 2026-11-10 (pathofexile-dat 16.0.1 просит node >= 22). SHA-256 — из SHASUMS256.txt nodejs.org,
# прочитан 2026-11-26; архив другой — отказ.
NODE_VERSION = 'v26.13.1'
NODE_ZIP = 'node-%s-win-x64.zip' % NODE_VERSION
NODE_URL = 'https://nodejs.org/dist/%s/%s' % (NODE_VERSION, NODE_ZIP)
NODE_SHA256 = 'e2edda75bfb089654705cf65a13b58933bfd5f57148e8ebda916f58a2474f1f7'
NODE_SIZE = 41166246
DAT_PACKAGE = 'pathofexile-dat'
DAT_VERSION = '16.0.1'      # им выгружены таблицы 0.5.5.10 (2026-11-22/23); новее — --dat-version (latest — последняя)
PACKAGES = ('pathofexile-dat', 'pathofexile-dat-schema', 'ooz-wasm')
# как в pathofexile-dat-schema 8.0.0 (dist/index.js, dist/types.js); у установленного пакета берётся его собственное
SCHEMA_URL = 'https://github.com/poe-tool-dev/dat-schema/releases/download/latest/schema.min.json'
SCHEMA_FORMAT = 7
POE2 = 2                    # validFor в схеме: 1 — PoE1, 2 — PoE2, 3 — обе
WORK = Path(tempfile.gettempdir()) / 'poe2-dat-fetch'
MARK = '.poe2-dat-fetch'    # метка рабочей папки: удаляется только папка с ней
EXPORT_TIMEOUT = 3600       # выгрузка дольше часа — сеть встала: снять (репетиция 2026-11-26: 22 с)
# строки pathofexile-dat, которые показываются сразу: ошибки Node («TypeError: …»), отказы программы выгрузки
# (таблица BackendErrors — не ошибка: «Exporting table "…/BackendErrors"»)
RE_TROUBLE = re.compile(r"\b\w*Error:|Failed|doesn't have|Should specify|No schema|Invalid file|Schema has format")
AGENT = 'generic-reader/1.0'
# Код, которым pathofexile-dat запускается: схема таблиц подаётся из проверенного файла, а не качается второй раз —
# между проверкой и выгрузкой dat-schema могла обновиться.
RUNNER = r'''// catalog/dat_fetch.py: запуск pathofexile-dat с проверенной схемой таблиц
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const [cli, schemaFile] = process.argv.slice(2);
const schema = readFileSync(schemaFile, 'utf-8');
const realFetch = globalThis.fetch;
globalThis.fetch = (url, init) => String(url).endsWith('/schema.min.json')
  ? Promise.resolve(new Response(schema, { status: 200, headers: { 'content-type': 'application/json' } }))
  : realFetch(url, init);
// Списки спрайтов (Art/UI…Images….txt) pathofexile-dat читает всегда, даже когда картинок не просят. Списка в новой
// версии игры нет (1.0.0.1: Art/UIDivinationImages.txt) — выгрузка падала вся. Наши файлы в спрайтах не лежат:
// вместо отсутствующего списка — список из одной пустой записи. Другого файла нет — отказ, как и был.
const SPRITE_LIST = /^Art\/UI\w*Images\d*\.txt$/;
try {
  const util = await import(new URL('../bundles/load-util.js', pathToFileURL(cli)).href);
  const realContents = util.FileLoader.prototype.getFileContents;
  util.FileLoader.prototype.getFileContents = async function (fullPath) {
    try {
      return await realContents.call(this, fullPath);
    } catch (e) {
      if (e && e.name === 'NoFileInfoError' && SPRITE_LIST.test(fullPath)) {
        console.log(`Sprite list is absent in this patch, skipped: ${fullPath}`);
        return '"-" "-" 0 0 0 0';
      }
      throw e;
    }
  };
} catch (e) {
  console.log(`Sprite list guard is not set: ${e && e.message}`);
}
// Языки клиента, которых нет в списке языков PoE2 у pathofexile-dat (16.0.1 знает десять; турецкий у игры — с 1.0):
// дописываются в конец этого списка, когда модуль выгрузки таблиц загружается (английский остаётся первым — он подставляется
// там, где таблицы на языке нет). Язык там уже есть (новая версия пакета) — не трогается. Не вышло — строка в журнале,
// а catalog/dat_fetch.py, не найдя таблиц этого языка, откажет.
const EXTRA_LANGS = __EXTRA_LANGS__;
if (EXTRA_LANGS.length) {
  try {
    const { registerHooks } = await import('node:module');
    registerHooks({
      load(url, context, nextLoad) {
        const done = nextLoad(url, context);
        if (!String(url).endsWith('/cli/export-tables.js')) return done;
        let src = typeof done.source === 'string' ? done.source : new TextDecoder().decode(done.source);
        const start = src.indexOf('const TRANSLATIONS_POE2 = [');
        const end = start < 0 ? -1 : src.indexOf('];', start);
        if (end < 0) {
          console.log(`Extra languages are not set: no list of PoE2 languages in ${url}`);
          return done;
        }
        const add = EXTRA_LANGS.filter(l => !src.slice(start, end).includes(`'${l.name}'`));
        if (!add.length) return done;
        let head = src.slice(0, end).trimEnd();
        if (head.endsWith(',')) head = head.slice(0, -1);
        src = head + add.map(l => `,\n    { name: ${JSON.stringify(l.name)}, path: ${JSON.stringify(l.path)} }`).join('')
          + '\n' + src.slice(end);
        console.log(`Extra languages: ${add.map(l => l.name).join(', ')}`);
        return { ...done, source: src };
      }
    });
  } catch (e) {
    console.log(`Extra languages are not set: ${e && e.message}`);
  }
}
await import(pathToFileURL(cli).href);
'''
# Языки клиента, которых pathofexile-dat не знает: имя папки таблиц (как у программы выгрузки) и путь таблиц в игре.
# Код языка — catalog/dat_pack.py (LANGS).
EXTRA_LANGS = (('Turkish', 'Data/Balance/Turkish'),)
# размер в байтах столбца строки таблицы (pathofexile-dat: dat/header.js, dat/reader.js)
TYPE_SIZE = {'bool': 1, 'string': 8, 'row': 8, 'foreignrow': 16, 'i16': 2, 'u16': 2, 'i32': 4, 'u32': 4, 'f32': 4,
             'enumrow': 4}
NUMBERS = ('i16', 'u16', 'i32', 'u32', 'f32', 'enumrow')
VDATA = b'\xbb' * 8


def say(text=''):
    print(text, flush=True)


def spec_of(root=None):
    return json.loads(((Path(root) / 'catalog' if root else HERE) / 'extra' / 'dat-export.json').read_text(encoding='utf-8'))


# --- версия патча -------------------------------------------------------------------------------------------------

def parse_patch_answer(data):
    """Версия из ответа сервера обновлений: [2][32 байта][длина][адрес CDN, UTF-16LE]…; адрес …/<версия>/. Нет — None."""
    texts = []
    if len(data) > 35 and data[0] == 2:
        texts.append(data[35:35 + 2 * data[34]].decode('utf-16le', 'replace'))
    texts += [data[k:].decode('utf-16le', 'replace') for k in (0, 1)]
    for text in texts:
        m = RE_CDN.search(text)
        if m:
            return m.group(1)
    return None


def ask_patch_server(address=PATCH_SERVER, timeout=10.0, connect=socket.create_connection):
    """Версия патча у сервера обновлений GGG (запрос [1, 7] — как у лаунчера). Не ответил — OSError."""
    with connect(address, timeout=timeout) as s:
        s.sendall(b'\x01\x07')
        data = b''
        while len(data) < 8192:
            chunk = s.recv(4096)
            if not chunk:
                break
            data += chunk
            version = parse_patch_answer(data)
            if version:
                return version
    return parse_patch_answer(data)


def fetch_text(url, timeout=20):
    req = urllib.request.Request(url, headers={'User-Agent': AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(65536).decode('utf-8', 'replace')


def parse_third_party(body):
    """Ответ ggpk.exposed (адрес CDN текстом) или poe-versions.obsoleet.org ({"poe2": "…"}) -> версия или None."""
    body = (body or '').strip()
    version = None
    if body.startswith('{'):
        try:
            version = json.loads(body).get('poe2')
        except (ValueError, AttributeError):
            return None
    else:
        m = RE_CDN.search(body)
        version = m.group(1) if m else None
    return version if isinstance(version, str) and RE_PATCH.fullmatch(version) else None


def patch_answers(ask=ask_patch_server, get=fetch_text):
    """{источник: версия или «нет: …»}: сервер GGG и сторонние."""
    out = {}
    try:
        out['GGG'] = ask() or 'нет: в ответе нет адреса CDN'
    except OSError as e:
        out['GGG'] = 'нет: не ответил (%s)' % e
    for name, url in THIRD_PARTY:
        try:
            out[name] = parse_third_party(get(url)) or 'нет: ответ не того вида'
        except (OSError, ValueError) as e:
            out[name] = 'нет: не ответил (%s)' % e
    return out


def choose_patch(answers):
    """(версия, [замечание]). Главный — сервер GGG; без него — совпавшие сторонние; иначе отказ."""
    good = {k: v for k, v in answers.items() if RE_PATCH.fullmatch(v or '')}
    if 'GGG' in good:
        other = sorted({v for k, v in good.items() if k != 'GGG' and v != good['GGG']})
        return good['GGG'], (['сторонние называют %s — они повторяют ответ GGG с задержкой: взят ответ GGG'
                              % ', '.join(other)] if other else [])
    values = sorted(set(good.values()))
    if len(values) == 1:
        return values[0], ['сервер GGG не ответил: версия — по сторонним']
    if not values:
        raise Refused('версию патча не назвал никто (%s): назвать самому — --patch'
                      % '; '.join('%s — %s' % kv for kv in answers.items()))
    raise Refused('сервер GGG не ответил, а сторонние расходятся (%s): назвать версию самому — --patch'
                  % ', '.join('%s %s' % kv for kv in sorted(good.items())))


# --- рабочая папка, Node, pathofexile-dat --------------------------------------------------------------------------

def inside(path, folder):
    try:
        Path(path).resolve().relative_to(Path(folder).resolve())
        return True
    except ValueError:
        return False


def open_work(work, root):
    """Рабочая папка: вне проекта; своя (с меткой) или новая. Папку с чужим содержимым не трогаем."""
    work = Path(work)
    if inside(work, root) or inside(root, work):
        raise Refused('рабочая папка %s — в папке проекта или вокруг неё: нужна папка вне проекта (--work)' % work, USAGE)
    if work.exists() and not (work / MARK).is_file():
        if not work.is_dir() or any(work.iterdir()):
            raise Refused('%s уже есть, и это не рабочая папка dat_fetch: другая папка — --work' % work, USAGE)
    work.mkdir(parents=True, exist_ok=True)
    (work / MARK).write_text('catalog/dat_fetch.py: рабочая папка, её можно удалить\n', encoding='utf-8')
    return work


def remove_work(work):
    """Удаляет рабочую папку — только свою (с меткой)."""
    work = Path(work)
    if work.is_dir() and (work / MARK).is_file():
        shutil.rmtree(work, ignore_errors=True)
        return not work.exists()
    return False


def folder_size(path):
    return sum(f.stat().st_size for f in Path(path).rglob('*') if f.is_file()) if Path(path).is_dir() else 0


def download_to(url, path, timeout=60):
    """Файл из сети на диск кусками. Возвращает размер."""
    req = urllib.request.Request(url, headers={'User-Agent': AGENT})
    size = 0
    with urllib.request.urlopen(req, timeout=timeout) as r, open(path, 'wb') as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            size += len(chunk)
    return size


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def node_home(work):
    return Path(work) / 'node' / NODE_ZIP[:-len('.zip')]


def ensure_node(work, get=download_to):
    """node.exe в рабочей папке: есть — он; нет — архив nodejs.org (SHA-256 и размер сверяются). -> (путь, скачано байт)."""
    exe = node_home(work) / 'node.exe'
    if exe.is_file():
        return exe, 0
    if sys.platform != 'win32':
        raise Refused('Node.js качается здесь только для Windows; на этой системе — --node <путь к node>', USAGE)
    archive = Path(work) / NODE_ZIP
    say('== Node.js %s: %s (%.1f МБ)' % (NODE_VERSION, NODE_URL, NODE_SIZE / 1e6))
    size = get(NODE_URL, archive)
    digest = sha256_of(archive)
    if digest != NODE_SHA256 or size != NODE_SIZE:
        archive.unlink()
        raise Refused('архив Node.js не тот: %d байт, SHA-256 %s (ждали %d, %s)' % (size, digest, NODE_SIZE, NODE_SHA256))
    with zipfile.ZipFile(archive) as z:
        for name in z.namelist():
            if name.startswith(('/', '\\')) or '..' in Path(name).parts or ':' in name:
                raise Refused('в архиве Node.js путь вне папки: %s' % name)
        z.extractall(Path(work) / 'node')
    archive.unlink()
    if not exe.is_file():
        raise Refused('в архиве Node.js нет %s' % exe.relative_to(work))
    return exe, size


def npm_cli(node):
    """npm-cli.js рядом с node (архив Node.js для Windows, обычная установка в Linux)."""
    node = Path(node)
    for cand in (node.parent / 'node_modules' / 'npm' / 'bin' / 'npm-cli.js',
                 node.parent.parent / 'lib' / 'node_modules' / 'npm' / 'bin' / 'npm-cli.js'):
        if cand.is_file():
            return cand
    raise Refused('рядом с %s нет npm (node_modules/npm/bin/npm-cli.js)' % node, USAGE)


def package_versions(pkg):
    """{пакет: версия} того, что стоит в pkg/node_modules."""
    out = {}
    for name in PACKAGES:
        try:
            out[name] = json.loads((Path(pkg) / 'node_modules' / name / 'package.json').read_text(encoding='utf-8'))['version']
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return out


def node_env():
    env = {k: v for k, v in os.environ.items() if k.upper() not in ('NODE_OPTIONS', 'NODE_PATH')}
    env['npm_config_update_notifier'] = 'false'
    return env


def ensure_package(work, node, version=DAT_VERSION, run=subprocess.run):
    """pathofexile-dat в рабочей папке (npm, без установочных скриптов, свой кэш и пустой .npmrc).
    -> (run.js, {пакет: версия})."""
    pkg = Path(work) / 'pkg'
    cli = pkg / 'node_modules' / DAT_PACKAGE / 'dist' / 'cli' / 'run.js'
    have = package_versions(pkg)
    if cli.is_file() and version in ('latest', have.get(DAT_PACKAGE)):
        return cli, have
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / 'package.json').write_text('{"private": true}\n', encoding='utf-8')
    (Path(work) / 'npmrc').write_text('', encoding='utf-8')
    cmd = [str(node), str(npm_cli(node)), 'install', '%s@%s' % (DAT_PACKAGE, version), '--ignore-scripts', '--no-audit',
           '--no-fund', '--save-exact', '--registry', 'https://registry.npmjs.org/', '--cache', str(Path(work) / 'npm-cache'),
           '--userconfig', str(Path(work) / 'npmrc')]
    say('== npm: %s@%s (registry.npmjs.org, без установочных скриптов)' % (DAT_PACKAGE, version))
    done = run(cmd, cwd=str(pkg), capture_output=True, text=True, encoding='utf-8', errors='replace', env=node_env())
    if done.returncode != 0 or not cli.is_file():
        tail = '\n'.join(((done.stdout or '') + (done.stderr or '')).strip().splitlines()[-10:])
        raise Refused('npm не поставил %s@%s (код %d):\n%s' % (DAT_PACKAGE, version, done.returncode, tail))
    return cli, package_versions(pkg)


# --- схема таблиц ---------------------------------------------------------------------------------------------------

def schema_source(pkg):
    """(адрес схемы, формат схемы) — у установленного pathofexile-dat-schema; не прочитать — записанные здесь."""
    base = Path(pkg) / 'node_modules' / 'pathofexile-dat-schema' / 'dist'
    url, fmt = SCHEMA_URL, SCHEMA_FORMAT
    try:
        m = re.search(r"SCHEMA_URL\s*=\s*'(https://[^']+)'", (base / 'index.js').read_text(encoding='utf-8'))
        url = m.group(1) if m else url
        m = re.search(r'SCHEMA_VERSION\s*=\s*(\d+)', (base / 'types.js').read_text(encoding='utf-8'))
        fmt = int(m.group(1)) if m else fmt
    except OSError:
        pass
    return url, fmt


def table_schema(schema, name):
    """Описание таблицы в схеме — как его выбирает pathofexile-dat: для PoE2, иначе первое с этим именем."""
    found = [t for t in (schema or {}).get('tables') or [] if isinstance(t, dict) and t.get('name') == name]
    return next((t for t in found if (t.get('validFor') or 0) & POE2), found[0] if found else None)


def column_size(col):
    if col.get('array'):
        return 16
    size = TYPE_SIZE.get(col.get('type'))
    if size is not None and col.get('interval') and col.get('type') in NUMBERS:
        size *= 2
    return size


def schema_width(table):
    """Ширина строки таблицы по схеме, байт; столбец типа, который pathofexile-dat не читает, — None."""
    sizes = [column_size(c) for c in table.get('columns') or []]
    return None if any(s is None for s in sizes) else sum(sizes)


def check_schema(schema, spec, fmt=SCHEMA_FORMAT):
    """Схема против dat-export.json -> ([замечание], {таблица: ширина строки по схеме})."""
    if not isinstance(schema, dict) or not isinstance(schema.get('tables'), list):
        return ['схема: не тот файл (нет списка таблиц)'], {}
    if schema.get('version') != fmt:
        return ['схема формата %r, а pathofexile-dat читает формат %r: нужна новая pathofexile-dat (--dat-version latest)'
                % (schema.get('version'), fmt)], {}
    out, widths = [], {}
    for t in spec['tables']:
        sch = table_schema(schema, t['name'])
        if sch is None:
            out.append('схема: нет таблицы %s' % t['name'])
            continue
        names = {c.get('name') for c in sch.get('columns') or []}
        lost = [c for c in t['columns'] if c not in names]
        if lost:
            out.append('схема: в таблице %s нет столбцов %s (переименованы?)' % (t['name'], ', '.join(lost)))
        width = schema_width(sch)
        if width is None:
            out.append('схема: в таблице %s столбец типа, который pathofexile-dat не читает' % t['name'])
        else:
            widths[t['name']] = width
    return out, widths


def soft_known(schema, spec):
    """Мягкие столбцы (ключ soft в dat-export.json), которые схема знает: {таблица: [столбцы]}. Столбца нет в схеме —
    его нет и в запросе программе выгрузки (иначе встала бы вся выгрузка), и в таблицах: ни замечания, ни отказа —
    check_schema их не смотрит. Ключа soft нет — пусто: выгрузка как до 11.12.2026."""
    out = {}
    for t in spec['tables']:
        soft = list(t.get('soft') or ())
        sch = table_schema(schema, t['name']) if soft else None
        if sch is None:
            continue
        names = {c.get('name') for c in sch.get('columns') or []}
        have = [c for c in soft if c in names]
        if have:
            out[t['name']] = have
    return out


def soft_note(spec, soft):
    """Строка о мягких столбцах: какие выгружаются, каких в схеме нет; мягких в dat-export.json нет — None."""
    rows = ['%s.%s — %s' % (t['name'], c, 'выгружается' if c in (soft.get(t['name']) or ()) else 'в схеме нет')
            for t in spec['tables'] for c in t.get('soft') or ()]
    return 'мягкие столбцы: %s' % '; '.join(rows) if rows else None


def schema_note(schema, body):
    made = schema.get('createdAt')
    when = time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(made)) if isinstance(made, (int, float)) else '?'
    return 'dat-schema от %s, SHA-256 %s' % (when, hashlib.sha256(body).hexdigest())


# --- файлы таблиц ---------------------------------------------------------------------------------------------------

def table_file(name):
    """Файл таблицы PoE2 в пакетах игры (английский; на других языках — та же ширина строки)."""
    return 'Data/Balance/%s.datc64' % name


def exported_name(path):
    """Как pathofexile-dat называет выгруженный файл: «/» -> «@»."""
    return path.replace('/', '@')


def dat_shape(body):
    """(строк, ширина строки) файла таблицы .datc64 — как их находит pathofexile-dat (dat/dat-file.js)."""
    if len(body) < 12:
        raise ValueError('файл таблицы короче 12 байт')
    rows = int.from_bytes(body[:4], 'little')
    data = body[4:]
    at = data.find(VDATA)
    while at != -1 and rows and at % rows:
        at = data.find(VDATA, at + 1)
    if at == -1:
        raise ValueError('нет раздела переменных данных')
    return rows, (at // rows if rows else 0)


def check_widths(files_dir, widths):
    """[(таблица, ширина в файле, по схеме)] — где не совпало; файла нет — ширина None."""
    out = []
    for name, want in sorted(widths.items()):
        path = Path(files_dir) / exported_name(table_file(name))
        try:
            _, have = dat_shape(path.read_bytes())
        except (OSError, ValueError):
            have = None
        if have != want:
            out.append((name, have, want))
    return out


def known_widths(spec):
    """{таблица: ширина строки в файле игры, проверенная глазами раньше} — ключ width в dat-export.json: схема отстаёт от
    игры, а нужные столбцы читаются верно (новые столбцы — в конце строки)."""
    return {t['name']: t['width'] for t in spec['tables'] if t.get('width')}


def split_widths(shifted, known, accept):
    """Несовпавшие ширины строк (check_widths) — по трём кучам: (проверены раньше — known_widths, приняты вызовом —
    --accept-width, остальные — отказ)."""
    checked = [s for s in shifted if s[1] is not None and s[1] == known.get(s[0])]
    taken = [s for s in shifted if s not in checked and s[0] in accept]
    return checked, taken, [s for s in shifted if s not in checked and s not in taken]


def config_for(patch, spec, soft=None, steam=None):
    """config.json программы выгрузки: таблицы и файлы из dat-export.json и сами файлы таблиц (для сверки ширины); soft —
    мягкие столбцы, которые схема знает (soft_known): только они идут в запрос. steam — папка установленного клиента:
    программа выгрузки читает файлы из неё, а не с сервера обновлений (версии патча в запросе тогда нет)."""
    return {**({'steam': str(steam)} if steam else {'patch': patch}), 'tables': [{'name': t['name'], 'columns': list(t['columns']) + list((soft or {}).get(t['name']) or ())}
                                       for t in spec['tables']],
            'files': list(spec.get('files') or []) + [table_file(t['name']) for t in spec['tables']]}


def run_export(node, cli, schema_path, export, log, popen=subprocess.Popen, timeout=EXPORT_TIMEOUT):
    """pathofexile-dat в папке export (там config.json): вывод — в log, на экран — главное. Загрузки у него без
    тайм-аута: не уложился в timeout секунд — процесс снимается. -> (код, пакетов скачано)."""
    runner = Path(export).parent / 'run-export.mjs'
    runner.write_text(RUNNER.replace('__EXTRA_LANGS__', json.dumps([{'name': n, 'path': p} for n, p in EXTRA_LANGS])),
                      encoding='utf-8')
    bundles = 0
    with open(log, 'w', encoding='utf-8') as fh:
        proc = popen([str(node), str(runner), str(cli), str(schema_path)], cwd=str(export), stdout=subprocess.PIPE,
                     stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', env=node_env())
        fired = []

        def kill():
            fired.append(True)
            proc.kill()
        watchdog = threading.Timer(timeout, kill)
        watchdog.daemon = True
        watchdog.start()
        try:
            last = time.time()
            for line in proc.stdout:
                fh.write(line)
                if line.startswith('Loading from CDN'):
                    bundles += 1
                    if time.time() - last > 15:
                        say('   … скачано пакетов: %d' % bundles)
                        last = time.time()
                elif line.startswith(('Loading bundles index', 'Loading schema', 'Creating new bundle cache',
                                      'Sprite list', 'Extra languages')) \
                        or RE_TROUBLE.search(line):
                    say('   %s' % line.rstrip())
            code = proc.wait()
        finally:
            watchdog.cancel()
            close = getattr(proc.stdout, 'close', None)
            if close:
                close()
        if fired:
            fh.write('\n(catalog/dat_fetch.py: выгрузка снята — не уложилась в %d с)\n' % timeout)
            code = code or 1
    return code, bundles


def flatten_files(files_dir, names):
    """Файлы игры из выгрузки — под теми именами, которые ищет catalog/dat_pack.py (имя без папок)."""
    for name in names:
        src = Path(files_dir) / exported_name(name)
        if src.is_file():
            os.replace(src, Path(files_dir) / Path(name).name)


def packed_patch(dat_dir):
    """Версия патча таблиц в готовой папке dat/ (поле patch таблицы WorldAreas) или None."""
    try:
        return json.loads(gzip.decompress((Path(dat_dir) / 'WorldAreas.json.gz').read_bytes()).decode('utf-8')).get('patch')
    except (OSError, ValueError, EOFError):
        return None


def check_pack(pack):
    """Проверки готовых таблиц (папка с dat/): refresh.check_dat и связи зон. [замечание]."""
    found = refresh.check_dat(pack)
    try:
        found += ['связи зон: %s' % p for p in dat_world.check_world(dat_world.world_from_dat(pack))]
    except dat_world.WorldError as e:
        found.append('связи зон: %s' % e)
    return found


def put_dest(pack, dest, head, origin='с сервера обновлений GGG'):
    """Готовая dat/ -> dest (через соседнюю папку, чтобы dest не остался наполовину); запись — dest/SOURCE.txt."""
    dest = Path(dest)
    tmp = dest.with_name(dest.name + '.new')
    if tmp.exists():
        shutil.rmtree(tmp)
    shutil.copytree(Path(pack) / 'dat', tmp)
    lines = (Path(pack) / 'SOURCE.txt').read_text(encoding='utf-8') if (Path(pack) / 'SOURCE.txt').is_file() else ''
    (tmp / 'SOURCE.txt').write_text(head + '\n' + lines, encoding='utf-8')
    if dest.exists():
        shutil.rmtree(dest)
    os.replace(tmp, dest)
    upper = dest.parent / 'SOURCE.txt'
    if dest.name == 'dat' and upper.is_file():
        with open(upper, 'a', encoding='utf-8') as f:
            f.write('\ndat/ — таблицы игры %s (catalog/dat_fetch.py, %s): подробности — dat/SOURCE.txt\n'
                    % (origin, time.strftime('%Y-%m-%d %H:%M')))


# --- весь путь ------------------------------------------------------------------------------------------------------

def prepare_tools(args, work, timing, got):
    """Node, pathofexile-dat, схема -> (node, run.js, {пакет: версия}, схема, её байты, путь её файла, ширины строк)."""
    t = time.time()
    if args.node:
        node = Path(args.node)
        if not node.is_file():
            raise Refused('нет файла %s (--node)' % node, USAGE)
    else:
        node, got['node'] = ensure_node(work)
    cli, versions = ensure_package(work, node, args.dat_version)
    timing['tools'] = time.time() - t
    t = time.time()
    url, fmt = schema_source(Path(work) / 'pkg')
    path = Path(work) / 'schema.min.json'
    if getattr(args, 'schema', None):
        # схема из сохранённого файла (той же выгрузки прежде) — без загрузки
        try:
            body = Path(args.schema).read_bytes()
        except OSError as e:
            raise Refused('схему таблиц не прочитать (--schema): %s' % e, USAGE)
        got['schema'] = 0
        url = str(args.schema)
    else:
        req = urllib.request.Request(url, headers={'User-Agent': AGENT})
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read()
        got['schema'] = len(body)
    path.write_bytes(body)
    try:
        schema = json.loads(body.decode('utf-8'))
    except ValueError:
        raise Refused('схема таблиц (%s) — не JSON' % url)
    found, widths = check_schema(schema, spec_of(args.root), fmt)
    timing['schema'] = time.time() - t
    if found:
        raise Refused('Схема таблиц не подходит к catalog/extra/dat-export.json (%s):\n  %s' % (
            schema_note(schema, body), '\n  '.join(found)))
    say('== схема: %s%s; таблиц %d — все столбцы на месте' % (
        schema_note(schema, body), ' (из файла %s, без загрузки)' % url if getattr(args, 'schema', None) else '',
        len(widths)))
    return node, cli, versions, schema, body, path, widths


def fetch(args, root, timing):
    """Весь путь. Возвращает итог (словарь)."""
    got = {}
    spec = spec_of(args.root)
    t = time.time()
    answers = {}
    steam = Path(args.steam) if args.steam else None
    if steam is not None:
        if not args.patch:
            raise Refused('--steam: версию патча называет вызов (--patch) — сам клиент её не называет', USAGE)
        steam_index = steam / 'Bundles2' / '_.index.bin'
        if not steam_index.is_file():
            raise Refused('нет клиента игры: %s' % steam_index, USAGE)
    if args.patch:
        if not RE_PATCH.fullmatch(args.patch):
            raise Refused('странная версия патча: %r' % args.patch, USAGE)
        patch, notes = args.patch, ['версия названа вызовом (--patch)']
    else:
        answers = patch_answers()
        patch, notes = choose_patch(answers)
    timing['version'] = time.time() - t
    say('== версия патча: %s (%s)' % (patch, '; '.join(['%s %s' % kv for kv in answers.items()] + notes)))
    if args.expect and refresh.stem(patch) != refresh.stem(args.expect):
        raise Refused('сервер обновлений отдаёт версию %s, а ждём %s: игра ещё не вышла — повторить позже'
                      % (patch, args.expect), NOT_YET)
    dest = Path(args.dest) if args.dest else root / 'catalog' / 'sources' / patch / 'dat'
    if dest.exists() and not args.replace:
        have = packed_patch(dest)
        if have == patch:
            say('== уже выгружено: %s (патч %s); выгрузить заново — --replace' % (dest, patch))
            return {'patch': patch, 'dest': str(dest), 'already': True}
        raise Refused('%s уже есть (таблицы патча %s): другая папка — --dest, заменить — --replace' % (dest, have or '?'))
    work = open_work(args.work, root)
    say('== рабочая папка: %s' % work)
    node, cli, versions, schema, body, schema_path, widths = prepare_tools(args, work, timing, got)
    soft = soft_known(schema, spec)
    soft_line = soft_note(spec, soft)
    if soft_line:
        say('== %s' % soft_line)
    export = work / 'export'
    export.mkdir(exist_ok=True)
    (export / 'config.json').write_text(json.dumps(config_for(patch, spec, soft, steam), ensure_ascii=False, indent=1),
                                        encoding='utf-8')
    if steam is not None:
        say('== выгрузка: pathofexile-dat %s из установленного клиента %s — без загрузки' % (
            versions.get(DAT_PACKAGE, '?'), steam))
    else:
        say('== выгрузка: pathofexile-dat %s, %s (индекс ~115 МБ и пакеты ~300 МБ; кэш — %s)' % (
            versions.get(DAT_PACKAGE, '?'), CDN % patch, export / '.cache'))
    t = time.time()
    code, bundles = run_export(node, cli, schema_path, export, work / 'export.log')
    timing['export'] = time.time() - t
    if steam is not None:
        # из клиента ничего не качалось; кэш пакетов прежней загрузки этой же версии в рабочей папке — не в счёт
        got['cdn'], got['index'], got['bundles'], bundles = 0, 0, 0, 0
    else:
        cache = export / '.cache' / patch
        got['cdn'] = folder_size(cache)
        index = cache / '_.index.bin'
        got['index'] = index.stat().st_size if index.is_file() else 0
        got['bundles'] = bundles
    if code != 0:
        tail = '\n'.join((work / 'export.log').read_text(encoding='utf-8', errors='replace').strip().splitlines()[-12:])
        raise Refused('pathofexile-dat упал (код %d):\n%s' % (code, tail))
    if steam is not None:
        say('== выгружено за %.0f с: из клиента, без загрузки' % timing['export'])
    else:
        say('== выгружено за %.0f с: с CDN %.1f МБ (индекс %.1f МБ, пакетов %d)' % (
            timing['export'], got['cdn'] / 1e6, got['index'] / 1e6, bundles))
    t = time.time()
    lost = [tab['name'] for tab in spec['tables'] if not (export / 'tables' / 'English' / (tab['name'] + '.json')).is_file()]
    if lost:
        raise Refused('pathofexile-dat не выгрузил таблицы %s' % ', '.join(lost))
    # языки, которых программа выгрузки сама не знает (EXTRA_LANGS): их таблиц нет — дописать язык в её список не вышло
    lost = [name for name, _ in EXTRA_LANGS if not (export / 'tables' / name).is_dir()]
    if lost:
        raise Refused('pathofexile-dat не выгрузил таблицы на языке %s: дописать язык в его список не вышло (строка '
                      '«Extra languages» в %s)' % (', '.join(lost), work / 'export.log'))
    accept = {x for x in (args.accept_width or '').split(',') if x}
    checked, taken, shifted = split_widths(check_widths(export / 'files', widths), known_widths(spec), accept)
    odd = len(checked) + len(taken)
    checked_note = '; проверено раньше (dat-export.json, width): %s' % ', '.join(
        '%s — в файле %d байт, по схеме %d' % s for s in checked) if checked else ''
    timing['widths'] = time.time() - t
    if shifted:
        raise Refused('Схема dat-schema ещё не догнала патч %s: ширина строки в файле игры не та, что в схеме — столбцы '
                      'прочитались бы со сдвигом:\n  %s\nПовторить позже (выгруженное — в кэше, второй раз не качается); '
                      'принять, посмотрев глазами: --accept-width %s' % (
                          patch, '\n  '.join('%s: в файле %s байт в строке, по схеме %d' % (n, h if h is not None else '?', w)
                                             for n, h, w in shifted), ','.join(s[0] for s in shifted)), NOT_YET)
    say('== ширина строк: совпала у %d из %d таблиц%s%s' % (
        len(widths) - odd, len(widths), '; принято вручную: %s' % ', '.join(n for n, _, _ in taken) if taken else '',
        checked_note))
    flatten_files(export / 'files', spec.get('files') or [])
    t = time.time()
    pack = work / 'pack'
    if pack.exists():
        shutil.rmtree(pack)
    origin = 'pathofexile-dat %s, %s' % (versions.get(DAT_PACKAGE, '?'),
                                         'установленный клиент Steam (без загрузки)' if steam is not None else CDN % patch)
    done = subprocess.run([sys.executable, '-I', '-X', 'utf8', str(HERE / 'dat_pack.py'), str(export), str(pack), patch,
                           origin], capture_output=True, text=True, encoding='utf-8', errors='replace')
    timing['pack'] = time.time() - t
    if done.returncode != 0:
        raise Refused('catalog/dat_pack.py упал (код %d):\n%s' % (done.returncode, (done.stdout + done.stderr)[-1500:]))
    for line in done.stdout.strip().splitlines():
        say('   %s' % line)
    found = check_pack(pack)
    if found:
        raise Refused('Таблицы выгружены, но проверку не прошли (%s не тронут):\n  %s' % (dest, '\n  '.join(found)))
    say('== проверка: вид значений, опоры, связи зон — как ждёт сборщик')
    head = ['Таблицы игры %s с сервера обновлений GGG (catalog/dat_fetch.py), %s.' % (patch, time.strftime('%Y-%m-%d %H:%M')),
            'Версия патча: %s.' % ('; '.join(['%s — %s' % kv for kv in answers.items()] + notes)),
            'Программа выгрузки: %s, Node.js %s.' % (', '.join('%s %s' % kv for kv in sorted(versions.items())),
                                                     'свой (--node)' if args.node else NODE_VERSION),
            'Схема таблиц: %s%s; ширина строки по схеме совпала с файлом игры у %d из %d таблиц%s%s.' % (
                schema_note(schema, body), ' (из сохранённого файла, без загрузки)' if getattr(args, 'schema', None) else '',
                len(widths) - odd, len(widths),
                '; принято вручную (--accept-width): %s' % ', '.join(n for n, _, _ in taken) if taken else '', checked_note),
            'Скачано с %s: индекс %d байт, пакетов %d, всего %d байт.' % (CDN % patch, got['index'], bundles, got['cdn'])]
    if steam is not None:
        head[0] = 'Таблицы игры %s из установленного клиента Steam, без загрузки (catalog/dat_fetch.py --steam), %s.' % (
            patch, time.strftime('%Y-%m-%d %H:%M'))
        head[1] = ('Версия патча названа вызовом (--patch): сам клиент её не называет. Клиент: %s; индекс пакетов %d байт, '
                   'записан %s.' % (steam, steam_index.stat().st_size,
                                    time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(steam_index.stat().st_mtime))))
        head[-1] = 'Загрузки не было: файлы игры прочитаны с диска.'
    if soft_line:
        head.append(soft_line[0].upper() + soft_line[1:] + '.')
    put_dest(pack, dest, '\n'.join(head) + '\n',
             'из установленного клиента Steam, без загрузки' if steam is not None else 'с сервера обновлений GGG')
    say('== таблицы: %s' % dest)
    return {'patch': patch, 'dest': str(dest), 'versions': versions, 'schema': schema.get('createdAt'),
            'accepted': [n for n, _, _ in taken], 'soft': soft, 'downloaded': got, 'work': str(work),
            **({'steam': str(steam)} if steam is not None else {})}


def main(argv=None):
    ap = argparse.ArgumentParser(description='Таблицы игры с сервера обновлений GGG одной командой (pathofexile-dat)')
    ap.add_argument('--expect', help='какую версию игры ждём (1.0.0): сервер отдаёт другую — код 4')
    ap.add_argument('--patch', help='версия патча (иначе — у сервера обновлений GGG)')
    ap.add_argument('--steam', help='папка установленного клиента игры: таблицы читаются из неё, без загрузки '
                                    '(версию называет --patch)')
    ap.add_argument('--dest', help='куда положить таблицы (по умолчанию catalog/sources/<версия патча>/dat)')
    ap.add_argument('--replace', action='store_true', help='таблицы в --dest уже есть — заменить')
    ap.add_argument('--work', default=str(WORK), help='рабочая папка вне проекта (по умолчанию %(default)s)')
    ap.add_argument('--keep', action='store_true', help='оставить рабочую папку (Node, пакет, кэш файлов игры)')
    ap.add_argument('--prepare', action='store_true', help='только Node, pathofexile-dat и проверка схемы (без файлов игры)')
    ap.add_argument('--clean', action='store_true', help='удалить рабочую папку и выйти')
    ap.add_argument('--node', help='свой node (иначе — архив nodejs.org в рабочей папке)')
    ap.add_argument('--dat-version', default=DAT_VERSION, help='версия pathofexile-dat (по умолчанию %(default)s; latest)')
    ap.add_argument('--schema', help='схема таблиц из сохранённого файла (иначе — свежая dat-schema из сети)')
    ap.add_argument('--accept-width', help='таблицы, у которых несовпадение ширины строки принять (через запятую)')
    ap.add_argument('--root', help='папка проекта (для проверок)')
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    root = Path(args.root).resolve() if args.root else HERE.parent
    timing = {}
    work = Path(args.work)
    if args.clean:
        say('рабочая папка %s: %s' % (work, 'удалена' if remove_work(work) else 'нечего удалять'))
        return OK
    t0 = time.time()
    try:
        if args.prepare:
            work = open_work(work, root)
            node, cli, versions, _, _, _, widths = prepare_tools(args, work, timing, {})
            say('== готово заранее: %s; %s; таблиц в схеме %d. Рабочая папка остаётся: %s' % (
                node, ', '.join('%s %s' % kv for kv in sorted(versions.items())), len(widths), work))
            return OK
        res = fetch(args, root, timing)
    except Refused as e:
        say('ОТКАЗ: %s' % e)
        if work.is_dir() and (work / MARK).is_file():
            say('Рабочая папка оставлена для повтора (%.0f МБ): %s; убрать — --clean' % (folder_size(work) / 1e6, work))
        return e.code
    except OSError as e:
        say('ОТКАЗ: сеть или файл: %s' % e)
        if work.is_dir() and (work / MARK).is_file():
            say('Рабочая папка оставлена (%.0f МБ): %s; убрать — --clean' % (folder_size(work) / 1e6, work))
        return REFUSED
    if not res.get('already'):
        if args.keep:
            say('== рабочая папка оставлена (--keep, %.0f МБ): %s' % (folder_size(work) / 1e6, work))
        else:
            t = time.time()
            removed = remove_work(work)
            timing['clean'] = time.time() - t
            say('== рабочая папка %s: %s' % (work, 'удалена' if removed else 'НЕ удалена — убрать вручную или --clean'))
    timing['total'] = time.time() - t0
    res['timing'] = {k: round(v, 1) for k, v in timing.items()}
    say('== время, с: %s' % ', '.join('%s %.0f' % kv for kv in timing.items()))
    say(json.dumps(res, ensure_ascii=False))
    return OK


if __name__ == '__main__':
    sys.exit(main())
