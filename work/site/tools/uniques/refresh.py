# -*- coding: utf-8 -*-
"""Раздел «Уникальные предметы»: пересчитать данные одной командой — после нового каталога игры, новых страниц poe2db
или нового чтения вики. Ничего не качает.

    python -I -X utf8 work/site/tools/uniques/refresh.py <проект> [--pages <папка>] [--wiki <дата> <ответ.json> …]

По порядку:
  --pages <папка>   страницы poe2db, уже скачанные в папку (Unique_item.<код>.html) → poe2db.json (fetch.py pages
                    --offline: в сеть не ходит);
  --wiki <дата> …   ответы вики, сохранённые из браузера → wiki-uniques-<дата>.txt, wiki-bases-<дата>.txt (wiki.py);
  названия игры     names.py: таблица Words на языках из источников каталога → game-names.json (нет источников каталога
                    или таблиц work/dat этой версии — остаётся прежний файл, это говорится);
  данные            data.py → data-<версия каталога>.json, current.txt, pics-needed.json, bases-extra.json;
                    прежний файл данных и файлы вики старше самых новых убираются (data.py называет их);
  картинки          fetch.py: каких не хватает — если не хватает, стоп: их качают по слову автора (fetch.py pics --yes),
                    потом эту команду запускают снова; хватает — fetch.py shrink (картинки страницы).
Дальше — сборка сайта и проверки (check.py, browser_check.py); их эта команда не делает."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
TOOLS = Path(__file__).resolve().parent


def run(tool, *args):
    print('— %s %s' % (tool, ' '.join(str(a) for a in args)), flush=True)
    done = subprocess.run([sys.executable, '-I', '-X', 'utf8', str(TOOLS / tool), str(ROOT), *[str(a) for a in args]],
                          capture_output=True, text=True, encoding='utf-8')
    sys.stdout.write(done.stdout)
    if done.returncode:
        sys.stdout.write(done.stderr)
        raise SystemExit('%s остановился (код %d)' % (tool, done.returncode))
    return done.stdout


def after(flag, count=None):
    if flag not in sys.argv:
        return None
    at = sys.argv.index(flag) + 1
    rest = sys.argv[at:]
    stop = next((n for n, a in enumerate(rest) if a.startswith('--')), len(rest))
    return rest[:stop] if count is None else rest[:count]


def main():
    pages, wiki = after('--pages', 1), after('--wiki')
    if pages:
        run('fetch.py', 'pages', '--yes', '--cache', pages[0], '--offline')
    if wiki:
        run('wiki.py', *wiki)
    sources = ROOT / 'catalog' / 'sources'
    if (sources / 'current.txt').is_file():
        words = sources / (sources / 'current.txt').read_text(encoding='utf-8').strip() / 'dat' / 'Words.json.gz'
        if words.is_file():
            run('names.py')
        else:
            print('— названия игры: в источниках каталога нет %s — остаётся прежний game-names.json' % words)
    else:
        print('— названия игры: источников каталога нет (открытый репозиторий) — остаётся прежний game-names.json')
    run('data.py')
    lack = run('fetch.py')
    if 'не хватает: 0' not in lack:
        raise SystemExit('картинок не хватает — их качают по слову автора (fetch.py pics --yes), потом refresh.py снова')
    run('fetch.py', 'shrink')
    print('данные раздела пересчитаны; дальше — сборка сайта, check.py и browser_check.py')


if __name__ == '__main__':
    main()
