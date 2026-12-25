# -*- coding: utf-8 -*-
"""Рисунки биомов раздела «Боссы»: из картинок установленной игры — квадраты 120×120 WebP для карточек карт, строки «Биомы»
страницы босса и отбора над картами (на странице они 60 точек — рисунок вдвое плотнее).

    python -X utf8 work/site/tools/bosses/biome_pics.py <проект>            записать src/bosses/biomes/
    python -X utf8 work/site/tools/bosses/biome_pics.py <проект> --check    ничего не писать; сказать, что отличается

Только на машине автора: картинки читаются из пакетов установленной игры (catalog/game_files.py), ничего не качается.

Откуда рисунок (PICTURES). Воде, горе, траве, лесу, болоту и пустыне игра нарисовала значок сама — узлы дерева атласа; «Все
биомы» — узел мастерства биомов того же дерева; Крепость Разлома — значок Разлома на карте атласа. Океану, острову и трём
городам своего значка в игре нет: им — кусок загрузочного экрана кампании, где нарисовано такое место. Кадр и свет подобраны
на глаз по показу 60 точек; вид принят автором 2026-12-25.

Имя файла — адрес биома (slug в maps-<версия>.json), у «Все биомы» — all. Биом, которого нет в PICTURES (его добавила новая
версия игры), останавливает запись: рисунок ему сначала подбирают здесь. Лишние файлы папки убираются."""
import io
import json
import re
import sys
from pathlib import Path

SIZE, QUALITY, METHOD = 120, 82, 6
GROUND = '#14161a'          # фон рамки карточки (boss.css, .bc-pic) — под прозрачными углами узла мастерства
NODE = 'Art/2DArt/SkillIcons/passives/AtlasTrees/%s.dds'
SCREEN = 'Art/Textures/Interface/LoadingImages/%s.dds'
SHEET = 'Art/UIImages1.txt'     # значки окон игры: «имя» «общая картинка» x1 y1 x2 y2
ICON = 'AtlasIconContentBreach'
# адрес биома: (файл игры, кадр — отступ от края или (x, y, сторона), (яркость, контраст, цвет))
PICTURES = {
    'all': (NODE % 'AtlasMasteryBiome', 14, (1.5, 1, 1)),
    'water': (NODE % 'WaterBiomeNode', 3, (1, 1, 1)),
    'mountain': (NODE % 'MountainBiome', 14, (1.35, 1, 1)),
    'grass': (NODE % 'GrassBiomeNode', 8, (1.15, 1, 1)),
    'forest': (NODE % 'ForestBiomeNode', 3, (1, 1, 1)),
    'swamp': (NODE % 'SwampBiomeNode', 3, (1, 1, 1)),
    'desert': (NODE % 'DesertBiome', 10, (1.25, 1, 1)),
    'ocean': (SCREEN % 'Act4DeadShipsIsland', (1590, 60, 620), (1, 1.3, 1.6)),
    'island': (SCREEN % 'Act4Whakapanu', (1660, 10, 520), (1.15, 1, 1)),
    'ezomyte-city': (SCREEN % 'CastleLoadingScreen', (620, 130, 460), (1.4, 1, 1)),
    'faridun-city': (SCREEN % 'CaravanLandscape', (1180, 230, 680), (1.05, 1, 1)),
    'vaal-city': (SCREEN % 'Act3Sacrifice', (700, 90, 900), (1.25, 1, 1)),
    'breach-stronghold': (ICON, 14, (1, 1, 1)),
}


def icon(files, name):
    """Значок окна игры — кусок общей картинки."""
    for line in files.text(SHEET).splitlines():
        m = re.match(r'"(?:[^"]*/)?%s"\s+"([^"]+)"\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)' % re.escape(name), line.strip())
        if m:
            x1, y1, x2, y2 = map(int, m.groups()[1:])
            return files.image(m.group(1)).crop((x1, y1, x2 + 1, y2 + 1))
    raise SystemExit('%s: no picture %s' % (SHEET, name))


def picture(files, source, frame, light):
    """Рисунок одного биома — байты WebP."""
    from PIL import Image, ImageEnhance
    im = icon(files, source) if source == ICON else files.image(source)
    if source == NODE % 'AtlasMasteryBiome':
        im = im.convert('RGBA')
        ground = Image.new('RGBA', im.size, GROUND)
        ground.alpha_composite(im)
        im = ground
    im = im.convert('RGB')
    x, y, side = frame if isinstance(frame, tuple) else (frame, frame, im.size[0] - 2 * frame)
    if x + side > im.size[0] or y + side > im.size[1]:
        raise SystemExit('%s is %d×%d now: the frame %s does not fit it' % (source, *im.size, frame))
    im = im.crop((x, y, x + side, y + side)).resize((SIZE, SIZE), Image.LANCZOS)
    for kind, k in zip((ImageEnhance.Brightness, ImageEnhance.Contrast, ImageEnhance.Color), light):
        im = kind(im).enhance(k)
    buf = io.BytesIO()
    im.save(buf, 'WEBP', quality=QUALITY, method=METHOD)
    return buf.getvalue()


def main(argv):
    if not argv:
        raise SystemExit(__doc__)
    project = Path(argv[0]).resolve()
    src = project / 'work' / 'site' / 'src' / 'bosses'
    out = src / 'biomes'
    version = (src / 'current.txt').read_text(encoding='utf-8').strip()
    maps = json.loads((src / ('maps-%s.json' % version)).read_text(encoding='utf-8'))
    unknown = [bm['slug'] for bm in maps['biomes'] if bm['slug'] not in PICTURES]
    if unknown:
        raise SystemExit('no picture is chosen for the biome %s: add it to PICTURES' % ', '.join(unknown))
    sys.path.insert(0, str(project / 'catalog'))
    from game_files import Files
    files = Files()
    made = {n + '.webp': picture(files, *PICTURES[n]) for n in ['all'] + [bm['slug'] for bm in maps['biomes']]}
    have = {p.name: p.read_bytes() for p in out.glob('*.webp')}
    other = sorted(n for n in made if have.get(n) != made[n])
    extra = sorted(set(have) - set(made))
    if '--check' in argv:
        print('%d pictures of biomes, %d bytes: %s' % (len(made), sum(map(len, made.values())), 'as written' if not other and not extra else
              'differ: %s; not needed: %s' % (', '.join(other) or 'none', ', '.join(extra) or 'none')))
        return 1 if other or extra else 0
    out.mkdir(parents=True, exist_ok=True)
    for n in other:
        (out / n).write_bytes(made[n])
    for n in extra:
        (out / n).unlink()
    print('%d pictures of biomes, %d bytes -> %s: written %d, removed %d' % (
        len(made), sum(map(len, made.values())), out, len(other), len(extra)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
