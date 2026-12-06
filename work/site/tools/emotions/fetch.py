# -*- coding: utf-8 -*-
"""Картинки раздела «Жидкие эмоции»: эмоции, древние эмоции, самоцветы и иконки узлов дерева — в src/emotions/pics.

    python -I -X utf8 work/site/tools/emotions/fetch.py <проект>          что есть, чего не хватает и откуда взять
    python -I -X utf8 work/site/tools/emotions/fetch.py <проект> --yes    скачать недостающее: только с согласия автора

Какие картинки нужны — говорят данные раздела (src/emotions/data-<версия>.json: иконка каждого узла — путь рисунка из
выгрузки дерева GGG) и таблица ниже (самоцветы, древние эмоции). 13 обычных эмоций не скачиваются: их картинки уже
лежат в программе (planner/static/icons, каталог: craft.json, icons) — копируются оттуда.

Источник остального — тот же, что у картинок программы (catalog/fetch_icons.py): CDN сайта poe2db,
https://cdn.poe2db.tw/image/<рисунок>.webp. Скачивается только то, чего в папке ещё нет; файл принимается, только если
это действительно WebP разумного размера. Запрос несёт общее имя клиента и ничего о пользователе.

Согласия автора, оба 2026-12-06: 21 картинка (4 самоцвета, 4 утерянных самоцвета, 13 древних эмоций, 91 014 байт; на
вопрос «Скачать для макета 21 картинку с cdn.poe2db.tw … — все вместе до 100 КБ?» — «Да, скачать») и 173 иконки узлов
(483 932 байта; на вопрос «Скачать 173 иконки узлов дерева с cdn.poe2db.tw для раздела «Жидкие эмоции» на сайте — все
вместе до 0,5 МБ?» — «Да, скачать»). О новых файлах (картинки новой версии игры) спрашивать заново, назвав число
файлов, источник и объём «до N».
После новой версии игры: сначала data.py, затем этот скрипт — он назовёт, чего не хватает."""
import json
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

PROJECT = Path(sys.argv[1]).resolve()
YES = '--yes' in sys.argv[2:]
SRC = PROJECT / 'work' / 'site' / 'src' / 'emotions'
PICS = SRC / 'pics'
CDN = 'https://cdn.poe2db.tw/image/'
MAX_BYTES = 400_000
JEWELS = 'Art/2DItems/Jewels/'
EMO = 'Art/2DItems/Currency/DistilledEmotions/'
# имя файла картинки -> рисунок игры (пути прочитаны 2026-12-06 на poe2db.tw/ru/Jewels и poe2db.tw/ru/Liquid_Emotions)
FIXED = {
    'j-ruby': JEWELS + 'RubyJewel', 'j-sapphire': JEWELS + 'SapphireJewel', 'j-emerald': JEWELS + 'EmeraldJewel',
    'j-diamond': JEWELS + 'DiamondJewel',
    'jl-ruby': JEWELS + 'SpecialRubyJewel', 'jl-sapphire': JEWELS + 'SpecialSapphireJewel',
    'jl-emerald': JEWELS + 'SpecialEmeraldJewel', 'jl-diamond': JEWELS + 'TimelostDiamondJewel',
    'a-ire': EMO + 'TimelostDilutedDistilledIre', 'a-guilt': EMO + 'TimelostDilutedDistilledGuilt',
    'a-greed': EMO + 'TimelostDilutedDistilledGreed', 'a-paranoia': EMO + 'TimelostDistilledParanoia',
    'a-envy': EMO + 'TimelostDistilledEnvy', 'a-disgust': EMO + 'TimelostDistilledDisgust',
    'a-despair': EMO + 'TimelostDistilledDespair', 'a-fear': EMO + 'TimelostConcentratedDistilledFear',
    'a-suffering': EMO + 'TimelostConcentratedDistilledSuffering',
    'a-isolation': EMO + 'TimelostConcentratedDistilledIsolation',
    # у древних густых рисунки названы так в самой игре (с опечаткой во втором)
    'a-melancholy': EMO + 'TimelessUniqueHumansEmotion', 'a-ferocity': EMO + 'TimlessUniqueConstructsEmotion',
    'a-contempt': EMO + 'TimelessUniqueBeastEmotion',
}


def is_webp(data):
    return len(data) > 200 and data[:4] == b'RIFF' and data[8:12] == b'WEBP'


def wanted():
    """(что скопировать из программы {имя: файл}, что взять с CDN {имя: рисунок})."""
    ver = (SRC / 'current.txt').read_text(encoding='utf-8').strip()
    data = json.loads((SRC / ('data-%s.json' % ver)).read_text(encoding='utf-8'))
    cat = PROJECT / 'catalog' / 'data' / (PROJECT / 'catalog' / 'data' / 'current.txt').read_text(encoding='utf-8').strip()
    icons = json.loads((cat / 'craft.json').read_text(encoding='utf-8')).get('icons') or {}
    own = {e['key']: PROJECT / 'planner' / 'static' / 'icons' / (icons[e['en']]['icon'] + '.webp') for e in data['emotions']}
    remote = dict(FIXED)
    for n in data['nodes']:
        if n['icon']:
            art = n['art'][:-4] if n['art'].lower().endswith('.png') else n['art']
            if remote.setdefault(n['icon'], art) != art:
                raise SystemExit('два рисунка на одно имя файла %s: %s и %s' % (n['icon'], remote[n['icon']], art))
    return own, remote


def main():
    own, remote = wanted()
    PICS.mkdir(parents=True, exist_ok=True)
    copied = 0
    for key, path in own.items():
        target = PICS / (key + '.webp')
        if not target.is_file():
            if not path.is_file():
                raise SystemExit('в программе нет картинки эмоции: %s' % path)
            shutil.copyfile(path, target)
            copied += 1
    need = {key: art for key, art in remote.items() if not (PICS / (key + '.webp')).is_file()}
    have = sorted(p.stem for p in PICS.glob('*.webp'))
    stray = [k for k in have if k not in own and k not in remote]
    print('картинок нужно %d: из программы %d (скопировано сейчас %d), с CDN %d · есть %d · не хватает %d · источник %s'
          % (len(own) + len(remote), len(own), copied, len(remote), len(have) - len(stray), len(need), CDN))
    if stray:
        print('  лишние файлы в %s: %s' % (PICS.relative_to(PROJECT), ' '.join(stray)))
    if not YES:
        for key, art in list(need.items())[:8]:
            print('  %s  <-  %s%s.webp' % (key, CDN, art))
        if len(need) > 8:
            print('  … и ещё %d' % (len(need) - 8))
        return 0
    got = size = 0
    for key, art in need.items():
        req = urllib.request.Request(CDN + art + '.webp', headers={'User-Agent': 'Mozilla/5.0'})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read(MAX_BYTES + 1)
        except (urllib.error.URLError, OSError) as exc:
            print('  нет: %s — %s' % (key, exc))
            continue
        if len(body) > MAX_BYTES or not is_webp(body):
            print('  отброшен: %s — не WebP или слишком велик (%d байт)' % (key, len(body)))
            continue
        (PICS / (key + '.webp')).write_bytes(body)
        got, size = got + 1, size + len(body)
        time.sleep(0.15)
    print('скачано %d из %d · %d байт · %s' % (got, len(need), size, PICS.relative_to(PROJECT)))
    return 0 if got == len(need) else 1


if __name__ == '__main__':
    sys.exit(main())
