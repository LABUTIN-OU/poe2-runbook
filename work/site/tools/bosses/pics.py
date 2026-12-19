# -*- coding: utf-8 -*-
"""Картинки боссов для сайта: из общего набора снимков программы и сайта — два размера страниц раздела «Боссы».

    python -X utf8 work/site/tools/bosses/pics.py <проект>                   набор версии игры раздела → src/bosses/pics/
    python -X utf8 work/site/tools/bosses/pics.py <проект> --set <набор>     другой набор, названный версией игры
    python -X utf8 work/site/tools/bosses/pics.py <проект> --set <набор> --out <папка>
                                                                             проба: в свою папку; сборка сайта берёт её
                                                                             только пробной (build_site.py . --trial <сборка>
                                                                             --boss-pics <папка>)

Общий набор — work/bestiary/boss-pics/<набор>/ (его делает сборка каталога программы; только читается): на каждый Id
MonsterVarieties квадрат 512×512 (прозрачный фон, ноги на нижнем крае) и index.json {Id: {file, ao, ok, why}}. Набор по
умолчанию — версии игры, которую показывает раздел (src/bosses/current.txt); <набор> — имя папки или путь.

Что делается. У каждого босса расчёта (calc-<версия>.json) берутся снимки частей имени (name.parts[].id) с ok: true;
у пары — только оба сразу: одна фигура пары на месте двух выглядела бы одним боссом. Из снимка — два размера WebP:
  360/<имя>.webp — 360×360, только у боссов со страницей: рамка страницы босса (во всю высоту рамки 180 точек — вдвое
                   плотнее);
  112/<имя>.webp — 112×112: строка списка боссов и строки страницы «Карты» (40–56 точек — вдвое плотнее и больше).
<имя> — адрес страницы босса, у второго из пары — «<адрес>-2». Рядом — index.json: набор, версия раздела, у кого какие
картинки, у кого их нет и почему. Лишние файлы прежних наборов из 360/ и 112/ убираются.

Раздел держит свои картинки у себя (src/bosses/pics): в открытый репозиторий идут только work/site/src и tools, а сайт
собирается из своих исходников. В src/bosses/pics пишется только набор, названный версией игры (папка вида 1.0.0.5):
временный набор пробы (probe-…) — только с --out в другую папку; он для вёрстки и в site/ не попадает (сборка сайта
без --trial такой набор не берёт)."""
import io
import json
import re
import sys
from pathlib import Path

SIZES = {'360': 360, '112': 112}
# WebP: качество 80 на тёмном фоне на глаз не отличается ни от снимка, ни от 90 (сравнено 2026-12-19), а 90 на ~20 %
# больше; способ сжатия 4 (как у Pillow по умолчанию): 6 даёт на ~4 % меньше и в ~80 раз медленнее
QUALITY, METHOD = 80, 4
VERSION = re.compile(r'\d+(\.\d+)+')


def stop(text):
    raise SystemExit(text)


def main(argv):
    if not argv:
        stop(__doc__)
    project = Path(argv[0]).resolve()
    args = argv[1:]

    def value(key):
        if key not in args:
            return None
        i = args.index(key)
        if i + 1 >= len(args):
            stop('%s: no value' % key)
        return args[i + 1]
    src = project / 'work' / 'site' / 'src' / 'bosses'
    sets = project / 'work' / 'bestiary' / 'boss-pics'
    version = (src / 'current.txt').read_text(encoding='utf-8').strip()
    name = value('--set') or version
    folder = Path(name) if ('/' in name or '\\' in name) else sets / name
    folder = folder.resolve()
    if not (folder / 'index.json').is_file():
        have = sorted(p.name for p in sets.iterdir() if (p / 'index.json').is_file()) if sets.is_dir() else []
        stop('no set %s (no index.json): the section shows game data %s; sets there: %s' % (
            folder, version, ', '.join(have) or 'none'))
    out = Path(value('--out')).resolve() if value('--out') else src / 'pics'
    own = out == (src / 'pics').resolve()
    if own and not VERSION.fullmatch(folder.name):
        stop('the set %s is not named by a game version: src/bosses/pics takes only such a set (it goes into site/); '
             'a probe set — with --out <folder> and build_site.py --trial … --boss-pics <folder>' % folder.name)

    from PIL import Image
    index = json.loads((folder / 'index.json').read_text(encoding='utf-8'))
    calc = json.loads((src / ('calc-%s.json' % version)).read_text(encoding='utf-8'))
    bosses, none = {}, {}
    made = {k: {} for k in SIZES}
    for slug, b in calc['bosses'].items():
        parts = b['name']['parts']
        why = []
        for p in parts:
            rec = index.get(p.get('id') or '')
            if not p.get('id'):
                why.append('%s: no id of the game' % p['en'])
            elif rec is None:
                why.append('%s: not in the set' % p['en'])
            elif not rec.get('ok'):
                why.append('%s: %s' % (p['en'], rec.get('why') or 'ok: false'))
            elif not (folder / rec['file']).is_file():
                why.append('%s: no file %s' % (p['en'], rec['file']))
        if why:
            none[slug] = '; '.join(why)
            continue
        names = [slug if n == 0 else '%s-%d' % (slug, n + 1) for n in range(len(parts))]
        bosses[slug] = names
        for n, p in zip(names, parts):
            with Image.open(folder / index[p['id']]['file']) as im:
                im = im.convert('RGBA')
                for key, size in SIZES.items():
                    if key == '360' and not b['page']:
                        continue                    # рамка есть только на странице босса
                    small = im.resize((size, size), Image.LANCZOS)
                    buf = io.BytesIO()
                    small.save(buf, 'WEBP', quality=QUALITY, method=METHOD)
                    made[key][n] = buf.getvalue()
    # запись: только изменившиеся файлы; лишние — прочь (только *.webp в 360/ и 112/ этой папки)
    written = removed = 0
    total = {}
    for key, files in made.items():
        d = out / key
        d.mkdir(parents=True, exist_ok=True)
        for n, data in files.items():
            f = d / (n + '.webp')
            if not f.is_file() or f.read_bytes() != data:
                f.write_bytes(data)
                written += 1
        for f in d.glob('*.webp'):
            if f.stem not in files:
                f.unlink()
                removed += 1
        total[key] = sum(len(x) for x in files.values())
    info = {'set': folder.name, 'game': version, 'sizes': list(SIZES), 'quality': QUALITY, 'method': METHOD,
            'bosses': bosses, 'none': none}
    text = json.dumps(info, ensure_ascii=False, indent=1) + '\n'
    ip = out / 'index.json'
    if not ip.is_file() or ip.read_text(encoding='utf-8') != text:
        ip.write_text(text, encoding='utf-8', newline='\n')
    print('set %s -> %s: %d of %d bosses with a picture (pairs: %d), %d without' % (
        folder.name, out, len(bosses), len(calc['bosses']), sum(1 for v in bosses.values() if len(v) > 1), len(none)))
    for key in SIZES:
        print('  %s/: %d files, %d bytes' % (key, len(made[key]), total[key]))
    print('  files written %d, removed %d' % (written, removed))
    for slug, why in sorted(none.items()):
        print('  no picture: %s — %s' % (slug, why))


if __name__ == '__main__':
    main(sys.argv[1:])
