# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Картинки боссов из моделей установленной игры — общий набор для программы и сайта и значки программы; инструмент
сборки каталога (только машина автора).

Слова автора 2026-12-18: «знать какой босс очень важно… я вспоминаю по ударам, а что это за босс такой»; готовых
картинок боссов в игре нет (проба work/bestiary/boss-preview-probe), поэтому снимок делается из модели. 2026-12-19:
«эти превью подойдут на сайт… а в список боссов на картах, также превью вставить как в программе перед его именем».
Программа ничего не рисует: картинки лежат рядом со страницей.

Что получается:
- общий набор work/bestiary/boss-pics/<версия игры>/ — <Id MonsterVarieties, «/» -> «_»>.webp (длинное имя — только последняя
  часть Id), квадрат 512×512, фон прозрачный, ноги на нижнем крае, и index.json {Id: {file, ao — объект модели, ok, why}} на
  каждый Id боссов страниц сайта и программы (у отказа файл, если снимок есть, остаётся для глаза, ok — false);
- значки программы planner/static/icons/boss-<слаг>.webp — 112×112 (2× от 56 px; для 40 px страница уменьшает тот же
  файл) из набора; у записи из нескольких названных боссов («Ранбу… и Гаркам…») — картинка на каждого по порядку имени:
  вторая — boss-<слаг>--2.webp. Страница рисует картинку только у боссов, чей файл есть (сервер говорит это в данных
  боссов);
- рядом со значком — картинка набора как есть, байт в байт (boss-<слаг>[--2]-512.webp): кадр в развёрнутых ударах
  (задание work/bestiary/TASK-boss-big-picture-2026-12-19.md; слова автора 2026-12-19: «качество не нужно занижать»);
  рядом с ними — boss-512.json: рамка фигуры каждой картинки 512 (непрозрачные точки) — по ней страница ставит пару и
  тройку в один кадр (правка ведущей: каждая фигура по своему контуру, все одной высоты).

Боссы — записи файла ударов каталога (bosses.json.gz); Id их частей и порядок — из расчёта сайта
(work/site/src/bosses/calc-<версия>.json, name.parts[].id: из него собран и файл ударов), без расчёта — разновидность
записи (её ключ, если это Id разновидности, иначе первый id). Разновидности с одной и той же моделью (объект, броня,
оружие, файл действий) снимаются один раз. Порядок на модель:
1. Модель: AOFiles[0]; MonsterArmour -> сетка брони вместо своей; Weapon1 / Weapon2_ItemVisualIdentity -> оружие в
   правой / левой руке; навесные части .ao. Все сетки SkinMesh (у костяного змея их семь).
2. Поза — стойка в бою: Idle общего блока файла действий разновидности (ACTFiles; блоки stance — стойки до боя и
   особые), у держимых вещей — их анимация из той же строки (subanim), добавочный слой строки (append_anim) — поверх
   (у Дориани стойка — неподвижная заготовка, позу даёт слой). Нет такой анимации у скелета — по названию. Навесная
   вещь с костями тела (attachment_bones: браслеты, юбки) встаёт по позе тела, а не по своей анимации; вещь, что крепится
   группой костей (attachment_groups: плащ Медведя, полы Олрота), — тоже, а ткань её ложится на тело.
3. Над землёй: что модель держит под землёй (z игры > 0), не рисуется — как и в игре (черви, выходящие из земли). Вся под
   землёй — следующая стойка той же строки Idle (Ануб, пиньята: закопан, потом на земле).
   Вещь в руках (оружие: навешено на кость оружия или само так названо, или оружие разновидности) раздувает кадр так,
   что тело без неё меньше двух третей его стороны (посох ведьм-болотниц в два их роста) — кадр строится по телу, вещь
   уходит за край. Части сетки берут материал, который им назначает .ao (Сульфирокс — сернистый, не как Магманор).
   Часть, которую .ao прячет (hide_segments), не рисуется, если сценарий монстра (.ot) её нигде не показывает: колокол
   вороны в боевой стойке не виден, а призрак Лакланна сценарий с началом боя показывает весь.
4. Снимок — Blender без окна (Cycles на процессоре, 2 потока), свет ярче пробы, камера 3/4 спереди чуть сверху.
   Тело, чьи петли сняты с материалами (поле coat правила связки: металл, блеск, рельеф, порог шерсти — boss_coat.py), и на
   картинке такое же, и стоит она к игроку тем же боком (yaw): coats_of. Прочие — одной цветной картинкой, как были.
   Снимок темнее порога, а у материала есть свечение со своей таблицей цвета (GlowAdd, «Color Look Up RGB»: у Морвака
   огненные прожилки) — снимается ещё раз со свечением по этой таблице.
5. Проверки (правила, не имена): поза не прочиталась, вершины улетели, часть с сеткой не собралась, навесная часть
   встала в стороне от модели, снимок тёмный, пустой — картинки нет (у значка прежний файл убирается), причина — в
   index.json и отчёте. Лучше без картинки, чем неверная. Полный прогон убирает и файлы, которым больше нет босса.

    python -X utf8 catalog/boss_pics.py                     # все боссы: набор, значки и картинки 512 программы, отчёт
    python -X utf8 catalog/boss_pics.py --only anundr,tor-gul --set <папка> --out <папка> --keep
--dat — папка таблиц (по умолчанию work/dat/<версия каталога>), --calc — расчёт сайта, --set — папка набора, --out —
папка значков и картинок 512, --game — папка игры, --oodle — oo2core_8_win64.dll, --blender — blender.exe, --light —
во сколько раз свет ярче пробы, --work — рабочая папка (по умолчанию во временной; удаляется, кроме отчёта, если не
--keep), --sheet — лист всех снимков с подписями (PNG) для глаза. Пока идёт игра — один такой процесс; память выше
8 ГБ — выход."""
import argparse
import ctypes
import gzip
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent            # catalog/
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import boss_coat  # noqa: E402
import boss_model  # noqa: E402
import game_files  # noqa: E402

BLENDER = Path(r'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe')
SET_SIDE = 512              # сторона картинки общего набора (программа и сайт)
SIDE = 112                  # сторона значка программы (2× от 56 px строки «Босс карты»)
BOXES = 'boss-512.json'     # рамки фигур картинок 512 программы, рядом с ними: {имя без «boss-»: [x0, y0, x1, y1]}
ALPHA = 8                   # точка фигуры — непрозрачность от 8 из 255: край сглаживания — да, еле видная кайма — нет
FRAME = (720, 900)          # кадр снимка, точки: модель в нём — около 570 по большей стороне, для 512 без растяжения
AWAY = 2.2                  # камера — на стольких размерах модели от её середины
LIGHT = 2.4                 # свет ярче пробы во столько раз (подобран по шести боссам: яркость как в макете, где снимки
                            # пробы подняли в 1,45 раза)
DARK = 0.20                 # средняя яркость видимых точек снимка ниже — «тёмный» (доля от белого, sRGB): подсветка под
                            # картинкой на странице — около 0,16, темнее неё модель на ней не читается
GROUND = 2.0                # треугольник целиком ниже земли больше чем на столько (единицы игры) — не рисуется
BODY_SHARE = 2 / 3          # тело без вещи в руках меньше этой доли стороны кадра — кадр по телу
YAW, PITCH = 200.0, 20.0    # камера снимка (boss_blend.py): поворот и наклон, градусы
WEAPON = re.compile(r'weapon', re.I)        # вещь в руках: кость оружия или объект, названный оружием
MEMORY_GB = 8.0             # память процесса выше — выход (правило проб на машине автора)
TIMEOUT = 300               # снимок одного босса дольше — Blender снят


# ---------- данные

def catalog_dir(root=ROOT):
    cur = (root / 'catalog' / 'data' / 'current.txt').read_text(encoding='utf-8').strip()
    return root / 'catalog' / 'data' / cur


def bosses(root=ROOT):
    """Записи файла ударов каталога: {слаг: запись}."""
    with gzip.open(catalog_dir(root) / 'bosses.json.gz', 'rt', encoding='utf-8') as f:
        return json.load(f)['bosses']


def stem(version):
    """'1.0.0.5-early' -> '1.0.0.5'."""
    return version.split('-')[0]


def dat_dir(root=ROOT):
    """Таблицы клиента той же версии игры, что каталог: work/dat/<версия>."""
    return root / 'work' / 'dat' / stem(catalog_dir(root).name)


def calc_path(root=ROOT):
    """Расчёт сайта той же версии игры, что каталог: work/site/src/bosses/calc-<версия>.json."""
    return root / 'work' / 'site' / 'src' / 'bosses' / ('calc-%s.json' % stem(catalog_dir(root).name))


def set_dir(root=ROOT):
    """Общий набор картинок этой версии игры: work/bestiary/boss-pics/<версия>."""
    return root / 'work' / 'bestiary' / 'boss-pics' / stem(catalog_dir(root).name)


def phase_ids(path):
    """Тела фаз боссов страниц сайта (phases расчёта): {слаг: [Id разновидности, …]} — их картинки стоят в строке «Фазы»."""
    path = Path(path)
    body = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}
    return {slug: [p['id'] for p in b['phases']] for slug, b in (body.get('bosses') or {}).items() if b.get('phases')}


def site_parts(path):
    """Названные части боссов страниц сайта по порядку имени: {слаг: [Id разновидности, …]}; нет расчёта — {}."""
    path = Path(path)
    if not path.is_file():
        return {}
    body = json.loads(path.read_text(encoding='utf-8'))
    out = {}
    for slug, b in (body.get('bosses') or {}).items():
        ids = [p.get('id') for p in ((b.get('name') or {}).get('parts') or []) if p.get('id')]
        if ids:
            out[slug] = ids
    return out


def coats_of(tables, root=ROOT, rules=None):
    """{объект модели: (coat, поворот, вещи в руках)} — кого снимать с материалами тела: тела, чьи петли так сняты (catalog/clips-rules: свои
    поля coat, yaw и holds стойки у связки и у каждого её второго тела, form: меч графа Жеонора ему даёт сценарий боя, в таблице
    разновидностей оружия у него нет). Петля и картинка — один и тот же босс; остальные картинки прежние."""
    at = root / 'work' / 'bestiary' / 'boss-clips' / stem(catalog_dir(root).name) / 'bundles.json'
    models = json.loads(at.read_text(encoding='utf-8'))['models'] if at.is_file() else {}
    out = {}
    for p in sorted(Path(rules or root / 'catalog' / 'clips-rules').glob('*.json')):
        rule = json.loads(p.read_text(encoding='utf-8'))
        bodies = [((models.get(rule['bundle']) or {}).get('ao') or [None])[0]]
        looks = [rule]
        for h in (rule.get('helpers') or {}).values():
            if h.get('form') and h.get('monster') in tables.mv:
                bodies.append((tables.mv[h['monster']].get('AOFiles') or [None])[0])
                looks.append(h)
        for ao, x in zip(bodies, looks):
            if ao and x.get('coat'):
                stance = (x.get('stances') or [{}])[0]
                holds = [tuple(h[:2]) for h in stance.get('holds') or ()] + ([stance['riders']] if stance.get('riders') else [])
                out.setdefault(ao, (x['coat'], float((x.get('yaw') or {}).get('turn', YAW)), holds))
    return out


NAME_LIMIT = 72         # знаков в имени файла набора: длиннее — путь к нему в комплекте переноса выходит за 259 знаков, предел Windows


def id_file(vid):
    """Имя файла набора: Id разновидности, «/» -> «_»; длиннее NAME_LIMIT — последняя часть Id. Кто читает набор, берёт имя из index.json."""
    name = vid.replace('/', '_') + '.webp'
    return name if len(name) <= NAME_LIMIT else vid.rsplit('/', 1)[-1] + '.webp'


def icon_name(slug, k):
    """Значок программы k-й части записи (с 0): boss-<слаг>.webp, вторая и дальше — boss-<слаг>--<номер>.webp."""
    return 'boss-%s.webp' % slug if k == 0 else 'boss-%s--%d.webp' % (slug, k + 1)


def big_name(slug, k):
    """Картинка 512 k-й части записи — рядом с её значком: boss-<слаг>[--<номер>]-512.webp."""
    return icon_name(slug, k)[:-len('.webp')] + '-%d.webp' % SET_SIDE


class Tables:
    """Нужные таблицы игры: разновидности монстров, броня монстров, вид предметов (оружие в руках)."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.mv = {r['Id']: r for r in self.load('MonsterVarieties')}
        self.by_short = {}
        for i in self.mv:
            self.by_short.setdefault(i.rsplit('/', 1)[-1], []).append(i)
        self._armours = self._visuals = None

    def load(self, name):
        with gzip.open(self.folder / (name + '.json.gz'), 'rt', encoding='utf-8') as f:
            return json.load(f)

    def armour(self, row):
        if self._armours is None:
            self._armours = self.load('MonsterArmours')
        return self._armours[row]

    def visual(self, row):
        if self._visuals is None:
            self._visuals = self.load('ItemVisualIdentity')
        return self._visuals[row]

    def variety(self, rec):
        """Разновидность монстра записи: ключ записи — Id разновидности (боссы карт), иначе первый id записи."""
        if rec.get('key') in self.mv:
            return self.mv[rec['key']]
        for short in rec.get('ids') or ():
            full = self.by_short.get(short) or []
            if len(full) > 1:
                raise boss_model.Refused('id монстра %s неоднозначен: %d разновидностей' % (short, len(full)))
            if full:
                return self.mv[full[0]]
        raise boss_model.Refused('у записи нет монстра в таблице разновидностей')

    def look(self, vid):
        """Что делает снимок: объект модели, броня, оружие, файл действий — у одинаковых снимок один."""
        v = self.mv[vid]
        return (tuple(v.get('AOFiles') or ()), v.get('MonsterArmour'), tuple(v.get('Weapon1_ItemVisualIdentity') or ()),
                tuple(v.get('Weapon2_ItemVisualIdentity') or ()), tuple(v.get('ACTFiles') or ()))


def boss_ids(recs, tables, parts):
    """Id разновидностей каждой записи по порядку её имени: части сайта (только известные таблице), иначе разновидность
    записи; у записи без монстра — [] и причина. -> ({слаг: [Id]}, {слаг: причина})."""
    out, why = {}, {}
    for slug, rec in recs.items():
        ids = [i for i in parts.get(slug, ()) if i in tables.mv]
        if not ids:
            try:
                ids = [tables.variety(rec)['Id']]
            except boss_model.Refused as e:
                why[slug] = str(e)
                ids = []
        out[slug] = ids
    return out, why


# ---------- поза: файл действий

def act_block(text):
    """Общий блок файла действий (.act) — строки вне блоков stance: (текст блока, текст до него)."""
    text = re.sub(r'//[^\n]*', '', text)
    i = text.find('{')
    if i < 0:
        return '', text
    depth, out = 0, []
    for ch in text[i:]:
        if ch == '{':
            depth += 1
            continue
        if ch == '}':
            depth -= 1
            if depth == 0:
                break
            continue
        if depth == 1:
            out.append(ch)
    return ''.join(out), text[:i]


def act_idle(text):
    """Стойка в бою из файла действий: (анимация Idle общего блока или None, {держимая вещь .ao: её анимация},
    добавочный слой append_anim или None)."""
    block, _head = act_block(text)
    m = re.search(r'(?<![\w@])Idle\s*=\s*"([^"]*)"([^;]*);', block)
    if not m:
        return None, {}, None
    idle = m.group(1).split(',')[0].strip() or None
    if idle and idle.startswith('@'):
        idle = None
    subs = {a.lower(): n for a, n in re.findall(r'subanim(?:_continue)?\s+"([^"]+)"\s+"([^"]+)"', m.group(2))}
    add = re.search(r'append_anim\s+"([^"]+)"', m.group(2))
    return idle, subs, add.group(1) if add else None


def act_idles(text):
    """Все стойки строки Idle общего блока по порядку: у кого их несколько, какая сейчас — решает состояние (Ануб: под
    землёй, на земле, на хвосте)."""
    m = re.search(r'(?<![\w@])Idle\s*=\s*"([^"]*)"', act_block(text)[0])
    return [x for x in (y.strip() for y in m.group(1).split(',')) if x and not x.startswith('@')] if m else []


# ---------- модель разновидности

def above(parts, ground=GROUND):
    """Есть ли у модели над землёй хоть что-то: то, что целиком ниже, снимок не рисует."""
    return any((p['pos'][:, 2][p['faces']] <= ground).any() for p in parts)


def assemble(files, tables, variety, log=None, holds=()):
    """Части разновидности в позе стойки: (части, reader — с заметками о пропущенном, анимация, держимые вещи). В первой
    стойке босс весь под землёй — берётся следующая из той же строки (у Ануба первая — закопан)."""
    first = None
    for idle in [None] + _idles(files, variety)[1:]:
        got = _assemble(files, tables, variety, log, idle, holds)
        first = first or got
        if above(got[0]):
            return got
    return first


def _idles(files, variety):
    for act in variety.get('ACTFiles') or []:
        try:
            got = act_idles(files.text(act))
        except KeyError:
            continue
        if got:
            return got
    return []


def _assemble(files, tables, variety, log, stand, holds=()):
    """То же в одной стойке: stand — её имя, None — первая из файла действий. holds — [(кость, вещь)], которые дают в руки сверх таблицы;
    словарь среди них — riders, тела на его теле (boss_model.riders_of), каждое в своей стойке."""
    reader = boss_model.Reader(files, log)
    ao = (variety.get('AOFiles') or [None])[0]
    if not ao:
        raise boss_model.Refused('у разновидности нет модели (AOFiles)')
    skin = None
    if variety.get('MonsterArmour') is not None:
        skin = tables.armour(variety['MonsterArmour']).get('ArtString_SMFile') or None
    extra = []
    for col, bone in (('Weapon1_ItemVisualIdentity', 'R_Weapon'), ('Weapon2_ItemVisualIdentity', 'L_Weapon')):
        for k in variety.get(col) or []:
            obj = tables.visual(k).get('AOFile2') or ''
            if obj:
                extra.append((bone, obj))
    riders = [r for h in holds if isinstance(h, dict) for r in boss_model.riders_of(files, h)]
    extra += [h for h in [h for h in holds if not isinstance(h, dict)] + [r[:2] for r in riders] if h not in extra]
    idle, subs, add = None, {}, None
    for act in variety.get('ACTFiles') or []:
        try:
            idle, subs, add = act_idle(files.text(act))
        except KeyError:
            continue
        if idle:
            break
    idle = stand or idle
    reader.subs, reader.append = dict(subs, **{obj.lower(): clip for _b, obj, clip in riders}), add
    # части, которые .ao прячет, а сценарий монстра где-то показывает (у призрака Лакланна — все с началом боя), рисуются
    reader.shows = reader.script_shows([x for x in [variety.get('BaseMonsterTypeIndex') or variety.get('Id')]
                                        + list(variety.get('InheritsFrom') or []) if x])

    def pick(anims, info):
        names = [a['name'] for a in anims]
        if idle in names:
            return idle
        if idle:
            reader.notes.append(('act-idle-missing', idle))
        return boss_model.idle_name(anims, info)

    parts = reader.parts_of(ao, None, 0.0, skin_sm=skin, extra=extra, pick=pick)
    return parts, reader, idle, extra


# ---------- снимок

def glow_image(files, glow):
    """Свечение материала картинкой: маска Glow_TEX -> цвет по таблице материала (кривые R, G, B) — то, что добавляет
    сама маска: значение таблицы минус её значение при пустой маске (основу дают маски шума и шкала времени боя, их
    снимок не знает; у «боссового» материала Морвака таблица с нуля красная — иначе светится весь). -> (картинка, сила):
    цвет хранится делённым на силу (наибольшее значение), чтобы влезть в 8 бит."""
    from PIL import Image
    path, table = glow
    mask = np.asarray(files.image(path).convert('RGB')).astype(np.float64)[:, :, 0] / 255.0

    def lookup(x, k):
        return np.interp(x, [p['time'] for p in table[k]], [p['value'] for p in table[k]])
    rgb = np.stack([np.clip(lookup(mask, k) - lookup(0.0, k), 0, None) for k in 'RGB'], -1)
    k = max(1.0, float(rgb.max()))
    return Image.fromarray((np.clip(rgb / k, 0, 1) * 255).round().astype(np.uint8), 'RGB'), k


def export(parts, files, folder, ground=GROUND, glow=False, body=None, coat=None, reader=None, whole=False):
    """Части -> <folder>/mesh.npz + tex<N>.png для boss_blend.py (glow — и свечение материалов: emit<N>.png; body —
    [часть — тело?]: кадр по телу, frame в mesh.npz; coat — материалы тела, их читает reader; whole — в кадре всё до
    последней точки). Треугольники целиком под землёй (z игры > ground) не берутся.
    Возвращает {vertices, faces, cut — сколько треугольников под землёй не взято, height, glows — у скольких материалов
    нарисовано свечение}."""
    if not parts:
        raise boss_model.Refused('у модели нет частей с цветной текстурой')
    P, U, F, M, texs, B = [], [], [], [], [], []
    base = cut = 0
    for n, p in enumerate(parts):
        faces = p['faces']
        z = p['pos'][:, 2]
        under = (z[faces] > ground).all(1)
        cut += int(under.sum())
        faces = faces[~under]
        if not len(faces):
            continue
        key = (p['texture'], p.get('cutout', False), p.get('glow') if glow else None, p.get('mat') if coat else None)
        if key not in texs:
            texs.append(key)
        used = np.unique(faces)
        remap = -np.ones(len(p['pos']), dtype=np.int64)
        remap[used] = np.arange(len(used)) + base
        P.append(p['pos'][used])
        U.append(p['uv'][used])
        B.append(np.full(len(used), bool(body[n]) if body else True))
        F.append(remap[faces])
        M.append(np.full(len(faces), texs.index(key)))
        base += len(used)
    if not P:
        raise boss_model.Refused('над землёй у модели ничего нет')
    pos = np.concatenate(P) * [1, -1, -1]          # z игры растёт вниз -> Blender z вверх; оси игры левые, и снимок выходит зеркальным (fit)
    uv = np.concatenate(U) * [1, -1]               # v DirectX -> v Blender (текстуры повторяются)
    faces = np.concatenate(F)
    mats = np.concatenate(M)
    names, emit, emit_k, coats = [], [], [], []
    for i, (t, cut_out, g, mat) in enumerate(texs):
        try:
            im = files.image(t)
        except (KeyError, NotImplementedError, OSError, ValueError):
            raise boss_model.Refused('текстура не прочиталась: %s' % t) from None
        name = 'tex%d.png' % i
        im = boss_model.colour_of(im, t, parts)
        if coat:
            im, own = boss_coat.dress(reader, files, mat, im, cut_out, folder, i, coat)
            coats.append(own)
        im.save(folder / name)
        names.append(name)
        e, k = '', 0.0
        if g:
            try:
                em, k = glow_image(files, g)
                e = 'emit%d.png' % i
                em.save(folder / e)
            except (KeyError, NotImplementedError, OSError, ValueError):
                e, k = '', 0.0
        emit.append(e)
        emit_k.append(k)
    extra = {'frame': np.concatenate(B)} if body else {}
    if coats:
        extra['coat'] = np.array(json.dumps(coats))
    if whole:
        extra['whole'] = np.array(True)
    np.savez(folder / 'mesh.npz', pos=pos, uv=uv, faces=faces, mats=mats, textures=np.array(names),
             cutout=np.array([x[1] for x in texs]), emit=np.array(emit), emit_k=np.array(emit_k), **extra)
    return {'vertices': len(pos), 'faces': len(faces), 'cut': cut, 'height': float(pos[:, 2].max() - pos[:, 2].min()),
            'glows': sum(1 for e in emit if e)}


def held(part):
    """Часть — вещь в руках: навесная вещь верхнего уровня на кости оружия (R_Weapon, aux_R_Weapon_attachment…;
    оружие разновидности из таблицы — туда же) или объект, названный оружием (посох ведьмы — на кости aux_attach)."""
    att = part.get('attach')
    return bool(att) and bool(WEAPON.search(att[0] or '') or WEAPON.search((att[1] or '').rsplit('/', 1)[-1]))


def view(pts, yaw=YAW):
    """Точки игры -> плоскость снимка (вправо, вверх): камера boss_blend.py, без перспективы — для долей хватает."""
    import math
    a, p = math.radians(yaw), math.radians(PITCH)
    fwd = -np.array([math.sin(a) * math.cos(p), -math.cos(a) * math.cos(p), math.sin(p)])
    right = np.cross(fwd, [0.0, 0.0, 1.0])
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    b = pts * [1, -1, -1]
    return np.stack([b @ right, b @ up], 1)


def body_frame(parts, ground=GROUND, share=BODY_SHARE, yaw=YAW):
    """Кадр по телу: [часть — тело?] по частям или None — кадр по всей модели. Вещь в руках раздувает кадр, если без
    неё большая сторона рамки на снимке меньше share от рамки всей модели (над землёй)."""
    def side(sel):
        pts = []
        for p in sel:
            used = np.unique(p['faces'])
            q = p['pos'][used]
            q = q[q[:, 2] <= ground]
            if len(q):
                pts.append(view(q, yaw))
        if not pts:
            return 0.0
        pts = np.concatenate(pts)
        return float((pts.max(0) - pts.min(0)).max())
    hands = [held(p) for p in parts]
    if not any(hands) or all(hands):
        return None
    whole = side(parts)
    if not whole or side([p for p, h in zip(parts, hands) if not h]) >= share * whole:
        return None
    return [not h for h in hands]


def render(folder, png, blender=BLENDER, light=LIGHT, threads=2, frame=FRAME, away=AWAY, yaw=YAW):
    """Снимок Blender'ом (boss_blend.py): PNG frame с прозрачным фоном."""
    r = subprocess.run([str(blender), '-b', '--factory-startup', '-t', str(threads), '-P', str(HERE / 'boss_blend.py'),
                        '--', str(folder), str(png), repr(light), str(frame[0]), str(frame[1]), repr(away), repr(yaw)],
                       capture_output=True, text=True, timeout=TIMEOUT, encoding='utf-8', errors='replace')
    if r.returncode != 0 or 'RENDERED' not in r.stdout or not Path(png).is_file():
        raise RuntimeError('blender: ' + (r.stderr or r.stdout)[-600:])


def shrink(im, w, h):
    """Уменьшение на умноженной альфе: без тёмной каймы по краю модели."""
    from PIL import Image
    return im.convert('RGBa').resize((w, h), Image.LANCZOS).convert('RGBA')


def fit(png, side=SET_SIDE, box=None):
    """Снимок -> квадрат side×side: модель целиком, по центру, ноги на нижнем крае; box — рамка тела на снимке (кадр по
    телу): квадрат по ней, ноги тела на нижнем крае, вещь в руках уходит за край. (картинка, яркость видимых точек)."""
    from PIL import Image
    im = Image.open(png).convert('RGBA').transpose(Image.Transpose.FLIP_LEFT_RIGHT)      # правая рука — правая: см. export
    box = (im.width - box[2], box[1], im.width - box[0], box[3]) if box else None
    a = np.asarray(im)[:, :, 3]
    ys, xs = np.nonzero(a > 10)
    if not len(xs):
        raise boss_model.Refused('снимок пустой')
    if box:
        x0, y0, x1, y1 = box
        s = max(x1 - x0, y1 - y0) * 1.04          # чуть свободы над головой и по бокам
        cx = (x0 + x1) / 2
        left, top = int(round(cx - s / 2)), int(round(y1 - s))
        sq = Image.new('RGBA', (int(round(s)), int(round(s))), (0, 0, 0, 0))
        sq.paste(im, (-left, -top))
        im = sq
        ys, xs = np.nonzero(np.asarray(im)[:, :, 3] > 10)
        if not len(xs):
            raise boss_model.Refused('снимок пустой')
        k = side / im.width
        small = shrink(im, side, side) if k < 1 else im.resize((side, side), Image.LANCZOS)
        px = np.asarray(im).astype(np.float64)
        seen = px[:, :, 3] > 128
        lum = (0.2126 * px[:, :, 0] + 0.7152 * px[:, :, 1] + 0.0722 * px[:, :, 2])[seen].mean() / 255 if seen.any() else 0.0
        return small, float(lum)
    im = im.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    k = min(side / im.width, side / im.height)
    w, h = max(1, round(im.width * k)), max(1, round(im.height * k))
    small = shrink(im, w, h) if k < 1 else im.resize((w, h), Image.LANCZOS)
    out = Image.new('RGBA', (side, side), (0, 0, 0, 0))
    out.alpha_composite(small, ((side - w) // 2, side - h))
    px = np.asarray(im).astype(np.float64)
    seen = px[:, :, 3] > 128
    lum = (0.2126 * px[:, :, 0] + 0.7152 * px[:, :, 1] + 0.0722 * px[:, :, 2])[seen].mean() / 255 if seen.any() else 0.0
    return out, float(lum)


def stray(parts):
    """Навесная часть встала в стороне от остальной модели (дальше её размера от её рамки: у тела Арбитра пепла торс —
    само тело, а хвост и полы — навесные, поэтому меряется по всем остальным частям) — имя её сетки или None."""
    boxes = []
    for p in parts:
        if len(p['faces']):
            q = p['pos'][np.unique(p['faces'])]
            boxes.append((p['from'], p.get('depth', 0), q.min(0), q.max(0)))
    for src, depth, plo, phi in boxes:
        if depth == 0:
            continue
        rest = [(lo, hi) for s, _d, lo, hi in boxes if s != src]
        if not rest:
            continue
        lo = np.min([b[0] for b in rest], 0)
        hi = np.max([b[1] for b in rest], 0)
        size = float((hi - lo).max())
        if (plo < lo - size).any() or (phi > hi + size).any():
            return src.rsplit('/', 1)[-1]
    return None


def verdict(reader, lum, dark=DARK, parts=()):
    """Причина не ставить картинку (правила) или None."""
    away = stray(parts)
    if away:
        return 'часть модели встала в стороне от тела: %s' % away
    for note in reader.notes:
        kind = note[0]
        if kind == 'anim-not-read':
            return 'стойка не прочиталась (%s) — поза сборки, а не из игры' % note[2]
        if kind == 'bind-pose' and note[2] == 0:
            return 'у скелета нет анимации стойки — поза сборки, а не из игры'
        if kind in ('fly-off', 'bone-index'):
            return 'поза не легла на сетку (%s) — %s' % ('вершины улетели' if kind == 'fly-off' else 'номер кости вне скелета',
                                                     note[1].rsplit('/', 1)[-1])
        if kind == 'attach-failed':
            return 'часть модели не собралась: %s' % note[1].rsplit('/', 1)[-1]
    if lum < dark:
        if any(n[0] == 'glow' for n in reader.notes):
            return 'снимок тёмный (яркость %.2f): цвет модели в игре даёт свечение, которое снимок не рисует' % lum
        return 'снимок тёмный (яркость %.2f)' % lum
    return None


def rss_gb():
    """Память этого процесса, ГБ (Windows)."""
    class Counters(ctypes.Structure):
        _fields_ = [('cb', ctypes.c_ulong), ('PageFaultCount', ctypes.c_ulong), ('PeakWorkingSetSize', ctypes.c_size_t),
                    ('WorkingSetSize', ctypes.c_size_t), ('QuotaPeakPagedPoolUsage', ctypes.c_size_t),
                    ('QuotaPagedPoolUsage', ctypes.c_size_t), ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t),
                    ('QuotaNonPagedPoolUsage', ctypes.c_size_t), ('PagefileUsage', ctypes.c_size_t),
                    ('PeakPagefileUsage', ctypes.c_size_t)]
    c = Counters()
    c.cb = ctypes.sizeof(c)
    try:
        ok = ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(c), c.cb)
    except (AttributeError, OSError):
        return 0.0
    return c.WorkingSetSize / 2 ** 30 if ok else 0.0


def unique_notes(notes):
    """Заметки разбора без повторов, по порядку (в заметке бывают и списки — сравнение по записи JSON)."""
    seen, out = set(), []
    for n in notes:
        key = json.dumps(n, ensure_ascii=False, default=str)
        if key not in seen:
            seen.add(key)
            out.append(list(n))
    return out


# картинки, которых набор не ставит, хотя модель собирается: {Id разновидности: почему}
HELD_BACK = {'Metadata/Monsters/LeagueIncursionNew/AtziriBossPhaseOne':
             'модель почти без одежды: на открытый сайт — только по слову автора'}


def shoot(vid, files, tables, folder, blender=BLENDER, light=LIGHT, log=None, coats=None):
    """Снимок одной разновидности: {id, ok, why, ao, idle, lum, seconds, parts, cut, notes, pic — картинка 512 или
    None}. Тёмный снимок у модели, чьё свечение можно нарисовать, — второй снимок со свечением."""
    t0 = time.time()
    folder.mkdir(parents=True, exist_ok=True)
    v = tables.mv[vid]
    row = {'id': vid, 'ok': False, 'why': '', 'ao': (v.get('AOFiles') or [None])[0], 'pic': None}
    try:
        if vid in HELD_BACK:
            raise boss_model.Refused(HELD_BACK[vid])
        coat, yaw, holds = (coats or {}).get(row['ao']) or (None, YAW, ())
        parts, reader, idle, hand = assemble(files, tables, v, log, holds)
        row.update(idle=idle, held=[o for _b, o in hand], parts=len(parts))
        body = None if holds else body_frame(parts, yaw=yaw)      # меч, который боссу даёт бой, — в кадре целиком: по нему его и узнают
        if body:
            reader.notes.append(('body-frame', tuple(sorted({p['attach'][1] for p, b in zip(parts, body) if not b}))))
        row.update(export(parts, files, folder, body=body, coat=coat, reader=reader, whole=bool(holds)))
        png = folder / 'render.png'

        def shot():
            render(folder, png, blender, light, yaw=yaw)
            boxf = Path(str(png) + '.box.json')
            box = json.loads(boxf.read_text(encoding='utf-8'))['box'] if body and boxf.is_file() else None
            return fit(png, box=box)
        pic, lum = shot()
        if lum < DARK and any(p.get('glow') for p in parts):
            got = export(parts, files, folder, glow=True, body=body, coat=coat, reader=reader, whole=bool(holds))
            if got['glows']:
                pic, lum = shot()
                reader.notes.append(('glow-drawn', got['glows']))
        row['lum'] = round(lum, 3)
        row['pic'] = pic
        why = verdict(reader, lum, parts=parts)
        row['notes'] = unique_notes(reader.notes)
        if why:
            row['why'] = why
        else:
            row['ok'] = True
    except boss_model.Refused as e:
        row['why'] = str(e)
    except (KeyError, ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        row['why'] = 'модель не разобралась: %s: %s' % (type(e).__name__, str(e)[:300])
    row['seconds'] = round(time.time() - t0, 1)
    return row


def icons_of(slug, ids, index, set_folder, out):
    """Значки записи из набора: k-я часть с ok — boss-<слаг>[--k].webp 112×112 и рядом картинка набора байт в байт,
    без пережатия (big_name: кадр в развёрнутых ударах); нет картинки — прежние файлы прочь.
    -> имена записанных файлов (значок, затем его картинка 512)."""
    from PIL import Image
    got = []
    for k, vid in enumerate(ids):
        target, big = Path(out) / icon_name(slug, k), Path(out) / big_name(slug, k)
        x = index.get(vid) or {}
        src = Path(set_folder) / (x.get('file') or '')
        if x.get('ok') and x.get('file') and src.is_file():
            with Image.open(src) as im:
                shrink(im, SIDE, SIDE).save(target, 'WEBP', quality=90, alpha_quality=100, method=6)
            shutil.copyfile(src, big)
            got += [target.name, big.name]
        else:
            target.unlink(missing_ok=True)
            big.unlink(missing_ok=True)
    return got


def figure_box(im, alpha=ALPHA):
    """Рамка фигуры на картинке — по её непрозрачным точкам (A ≥ alpha): [x0, y0, x1, y1] (x1, y1 — за краем) или
    None."""
    a = np.asarray(im.convert('RGBA').getchannel('A'))
    ys, xs = np.nonzero(a >= alpha)
    if not len(xs):
        return None
    return [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]


def write_boxes(out):
    """Рамки фигур всех картинок 512 папки значков — BOXES рядом с ними, заново по файлам папки (каждый запуск, и с
    --only): пару и тройку страница ставит в кадр по ним. Строка на картинку, концы строк LF. -> {имя: рамка}."""
    from PIL import Image
    boxes = {}
    for p in sorted(Path(out).glob('boss-*-%d.webp' % SET_SIDE)):
        with Image.open(p) as im:
            box = figure_box(im)
        if box:
            boxes[p.name[len('boss-'):-len('-%d.webp' % SET_SIDE)]] = box
    body = ',\n'.join('%s:%s' % (json.dumps(k), json.dumps(v, separators=(',', ':'))) for k, v in sorted(boxes.items()))
    (Path(out) / BOXES).write_bytes(('{\n%s\n}\n' % body).encode('utf-8'))
    return boxes


def sheet(rows, work, path, names):
    """Лист для глаза: все снимки по Id с именами (у отказа — его снимок, если он есть, и «нет картинки»)."""
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype(r'C:\Windows\Fonts\segoeui.ttf', 12)
    cw, ch, per = 150, 150, 10
    n = (len(rows) + per - 1) // per
    s = Image.new('RGBA', (per * cw + 16, n * ch + 16), (32, 33, 38, 255))
    d = ImageDraw.Draw(s)
    for i, r in enumerate(rows):
        x, y = 8 + (i % per) * cw, 8 + (i // per) * ch
        p = Path(work) / 'pics' / id_file(r['id'])
        if p.is_file():
            with Image.open(p) as big:
                im = shrink(big, SIDE, SIDE)
            s.alpha_composite(im, (x + (cw - im.width) // 2, y + 4))
        label = names.get(r['id'], r['id'].rsplit('/', 1)[-1])
        while d.textlength(label, font=font) > cw - 6 and len(label) > 4:
            label = label[:-2] + '…'
        d.text((x + cw // 2, y + 126), label, font=font, fill=(225, 225, 225) if r['ok'] else (230, 110, 100), anchor='mm')
        if not r['ok']:
            d.text((x + cw // 2, y + 140), 'нет картинки', font=font, fill=(230, 110, 100), anchor='mm')
    s.convert('RGB').save(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description='Картинки боссов из моделей установленной игры')
    ap.add_argument('--only', help='слаги через запятую (по умолчанию — все записи файла ударов)')
    ap.add_argument('--set', help='папка общего набора (по умолчанию work/bestiary/boss-pics/<версия>)')
    ap.add_argument('--out', default=str(ROOT / 'planner' / 'static' / 'icons'),
                    help='куда класть значки и картинки 512 программы')
    ap.add_argument('--dat', help='папка таблиц клиента (по умолчанию work/dat/<версия каталога>)')
    ap.add_argument('--calc', help='расчёт сайта (по умолчанию work/site/src/bosses/calc-<версия>.json)')
    ap.add_argument('--game', default=str(game_files.GAME))
    ap.add_argument('--oodle', default=str(game_files.OODLE))
    ap.add_argument('--blender', default=str(BLENDER))
    ap.add_argument('--light', type=float, default=LIGHT)
    ap.add_argument('--work', help='рабочая папка (по умолчанию — во временной)')
    ap.add_argument('--keep', action='store_true', help='не удалять рабочую папку')
    ap.add_argument('--sheet', help='лист снимков (PNG)')
    args = ap.parse_args(argv)
    recs = bosses()
    slugs = [s for s in args.only.split(',') if s] if args.only else sorted(recs)
    unknown = [s for s in slugs if s not in recs]
    if unknown:
        raise SystemExit('нет таких боссов в каталоге: %s' % ', '.join(unknown))
    tables = Tables(args.dat or dat_dir())
    calc = Path(args.calc) if args.calc else calc_path()
    parts = site_parts(calc)
    ids_of, no_monster = boss_ids({s: recs[s] for s in slugs}, tables, parts)
    if not args.only:
        # боссы страниц сайта, которых нет среди записей программы, — тоже в набор
        for slug, ids in parts.items():
            ids_of.setdefault(slug, [i for i in ids if i in tables.mv])
    # тела остальных фаз этих боссов — тоже в набор (строка «Фазы» страницы); значков программы у них нет
    for slug, ids in phase_ids(calc).items():
        if slug in ids_of:
            ids_of[slug + '#phases'] = [i for i in ids if i in tables.mv and i not in ids_of[slug]]
    coats = coats_of(tables)
    files = game_files.Files(args.game, args.oodle)
    work = (Path(args.work) if args.work else Path(tempfile.mkdtemp(prefix='poe2-boss-pics-'))).resolve()
    (work / 'pics').mkdir(parents=True, exist_ok=True)
    out, folder = Path(args.out), Path(args.set) if args.set else set_dir()
    out.mkdir(parents=True, exist_ok=True)
    folder.mkdir(parents=True, exist_ok=True)
    print('game files: %d (+%d HighQ), index %s; tables %s; calc %s (%d bosses); set %s; work %s' % (
        len(files.main[1]), len(files.high[1]), files.stamp(), tables.folder, calc, len(parts), folder, work), flush=True)
    # разновидности с одной и той же моделью снимаются один раз
    groups = {}
    for slug in sorted(ids_of):
        for vid in ids_of[slug]:
            groups.setdefault(tables.look(vid), [])
            if vid not in groups[tables.look(vid)]:
                groups[tables.look(vid)].append(vid)
    index_path = folder / 'index.json'
    index = {} if not args.only or not index_path.is_file() else json.loads(index_path.read_text(encoding='utf-8'))
    rows, t0 = [], time.time()
    for n, vids in enumerate(groups.values(), 1):
        if rss_gb() > MEMORY_GB:
            raise SystemExit('память процесса выше %.0f ГБ — выход (сделано %d из %d)' % (MEMORY_GB, n - 1, len(groups)))
        files.cache.clear()
        row = shoot(vids[0], files, tables, work / ('m%03d' % n), args.blender, args.light, coats=coats)
        pic = row.pop('pic')
        for vid in vids:
            x = dict(row, id=vid)
            if pic is not None:
                pic.save(work / 'pics' / id_file(vid), 'WEBP', quality=90, alpha_quality=100, method=6)
                shutil.copyfile(work / 'pics' / id_file(vid), folder / id_file(vid))
            else:
                (folder / id_file(vid)).unlink(missing_ok=True)
            index[vid] = {'file': id_file(vid) if pic is not None else None, 'ao': row['ao'], 'ok': row['ok'],
                          'why': row['why']}
            rows.append(x)
        print('%3d/%d %-62s %s %5.1f s%s' % (n, len(groups), vids[0].rsplit('/', 2)[-2] + '/' + vids[0].rsplit('/', 1)[-1]
                                            + (' +%d' % (len(vids) - 1) if len(vids) > 1 else ''),
                                            'ok ' if row['ok'] else 'NO ', row['seconds'],
                                            '' if row['ok'] else '  ' + row['why']), flush=True)
        index_path.write_text(json.dumps(index, ensure_ascii=False, indent=1, sort_keys=True), encoding='utf-8')
    icons = {slug: icons_of(slug, ids_of[slug], index, folder, out) for slug in slugs}
    if not args.only:
        # полный прогон: файлы набора и значки, которым больше нет босса (новая версия игры), — прочь
        keep = {x['file'] for x in index.values() if x.get('file')}
        for p in folder.glob('*.webp'):
            if p.name not in keep:
                p.unlink()
        mine = {name for got in icons.values() for name in got}
        for p in out.glob('boss-*.webp'):
            if p.name not in mine:
                p.unlink()
    # рамки фигур картинок 512 — по всем файлам папки, тем же запуском
    write_boxes(out)
    took = time.time() - t0
    report = {'light': args.light, 'frame': FRAME, 'game': files.stamp(), 'seconds': round(took),
              'ids': rows, 'slugs': [{'slug': s, 'ids': ids_of[s], 'icons': icons[s], 'why': no_monster.get(s, '')}
                                     for s in slugs]}
    (work / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    if args.sheet:
        # подписи — имена частей из расчёта сайта (по-русски), нет их — имя записи
        names = {}
        if calc.is_file():
            for b in (json.loads(calc.read_text(encoding='utf-8')).get('bosses') or {}).values():
                for p in (b.get('name') or {}).get('parts') or []:
                    if p.get('id'):
                        names.setdefault(p['id'], p.get('ru') or p.get('en') or '')
        for slug, rec in recs.items():
            for vid in ids_of.get(slug) or ():
                names.setdefault(vid, rec['name'][1] if isinstance(rec.get('name'), list) else slug)
        sheet(rows, work, args.sheet, names)
    ok = sum(1 for x in index.values() if x['ok'])
    made = [name for got in icons.values() for name in got]
    big = sum(1 for name in made if name.endswith('-%d.webp' % SET_SIDE))
    size = sum((out / name).stat().st_size for name in made)
    print('set %d Id, %d ok; models shot %d in %.0f s (%.1f s each); icons %d + pictures %d, %.1f KB; report %s' % (
        len(index), ok, len(groups), took, took / max(1, len(groups)), len(made) - big, big, size / 1024,
        work / 'report.json'))
    if not args.keep and not args.work:
        for p in work.iterdir():
            if p.is_dir() and p.name != 'pics':
                shutil.rmtree(p)
    return report


if __name__ == '__main__':
    main()
