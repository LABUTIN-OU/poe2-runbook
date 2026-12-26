# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Петли ударов боссов из файлов установленной игры — набор для показа в программе и на страницах боссов сайта;
инструмент сборки каталога (только машина автора: программа и сайт ничего не рисуют, они показывают готовые ролики).

Слова автора 2026-12-19: «можно ли эти анимации понять к каким ударам относятся чтобы автоматизировать создание
презентации удара?»; 2026-12-20: «если мы сохраним в проекте все наработки при обновлениях, сможем перегенерировать
измененные части». Вид петли — принятый автором прогон пробы work/bestiary/hit-clips-probe/out-v3 («Узнаётся», «По
всем ударам», «Пол, камера за боссом»); устройство — work/bestiary/TASK-hit-clips-system-2026-12-20.md, формат набора —
договор work/bestiary/boss-clips/CONTRACT.md (формат 1).

Что получается — набор work/bestiary/boss-clips/<версия игры>/:
- bundles.json — связки всех страниц боссов сайта: страницы с одной моделью тела (AOFiles[0] монстров их ударов) и
  одним видом. Вид считается из того, из чего рисуется модель (как у картинок боссов): .ao с тем, что он наследует и
  навешивает, сетки и их материалы с цветными текстурами, броня и оружие разновидности, части, которые не рисуются
  (.ao прячет, сценарий .ot не показывает), масштаб (ModelSizeMultiplier) и стойка в бою (Idle общего блока файла
  действий). Удары связку не делят: её удары — объединение ударов страниц;
- <связка>/<стойка>-<анимация>.av1.mp4 и .h264.mp4 — петля удара в стойке (480 × 480, 30 к/с, рамка программы
  впечатана), still-<петля>.webp — кадр удара без своего движения; index.json — только у связки, которую автор принял
  (accepted её правила); manifest.json — камера связки и отпечатки файлов игры каждой петли (для пересборки), и с босса какой
  страницы снято (lead), если это уже не первая: новая страница в связке принятого не меняет.

Правило связки — catalog/clips-rules/<связка>.json — только то, чего нет в файлах: стойки по порядку показа (ключ,
слово в Id части с большой буквы, блок stance файла действий, состояние сценария .ot, в котором игра навешивает вещи
этой стойки, имена на 10 языках программы), ручные поправки (fixes) и accepted. Нет правила — одна стойка, петли
снимаются для листа, index.json не пишется.

Удар помощника. Сцена боя ставит у арены отдельных монстров, и часть ударов босса наносят они: хвост Пожирателя, муж
вдовы. В расчёте у такого удара есть scene — {умение: Id помощника}; его части без scene — приёмы босса, которые
помощника только зовут. Помощника называет поле правила helpers: {<короткое имя>: {monster: <Id>, …поля правила связки}}:
своё тело, свой файл действий, свои эффекты, рост и папка работы (<связка>/<помощник>); набор, index.json и manifest.json
у связки общие. Ролики — <помощник>-<анимация>, в index.json они под единственной безымянной стойкой босса, а у босса с
именами стоек имя на 10 языках нужно и помощнику. Удар помощника без своего тела (взрыв, снаряд) можно показать и приёмом
самого босса — тогда его ключ стоит в hits самой связки. Правило не сказало ни того, ни другого — отказ всей связке: чужое
движение под этим ударом хуже никакого.

Порядок на связку:
1. Удары её страниц (расчёт сайта calc-<версия>.json) — объединение: ключ, который есть на нескольких страницах, там
   значит одно и то же — те же части (pieces) и тот же разбор (ниже); у каждой страницы удары одного монстра — иначе
   связки в наборе нет, причина — в отчёте.
2. Удар → его части (GrantedEffects) → действие (Animation.Id) → строка файла действий (.act). Стойка — по слову
   правила в Id части; нет строки в её блоке — общий блок (вещи стойки остаются); у части без слова действие только
   в одном блоке stance — этот блок и его стойка; @Другое — ссылка; ChargeStart — цепочкой ChargeStart → Charge ×3 →
   ChargeEnd. Удар, у которого ни одна часть не двигает тело, — «без своего движения»: по названию (слова Id его частей
   в имени анимации или в событиях петли ровно одного другого удара) — часть того удара, иначе приём выбирает сервер.
3. Петля: модель и материалы — catalog/boss_model.Reader (правила картинок боссов), ключи анимации — плавно (между
   ключами линейно, повороты нормированно); вещи стойки — AddAttached её состояния из .ot разновидности; события
   анимаций тела (.ao): попадания (contact, smash, geotrigger*, hit_ground; ближе 0,15 с — одно), метка «нельзя
   заблокировать» (unblockable.epk), следы взмахов (TrailsEffects по группам костей, кусок живёт 0,1 с), перемещение
   (MoveEventType). Разбег — бег файла действий × (1 + base_movement_velocity_+% частей ударов связки), удар на обычном ходу
   (Run) — просто бег; наскок —
   1,5 роста общей стойки между leave_ground и hit_ground (дальности в файлах нет — условно).
4. Камера — одна на связку: держит 97 % кадров всех ударов всех стоек (образец — каждый 3-й кадр каждой петли без
   перемещения, каждая 6-я вершина); снимок — Blender (catalog/boss_clips_blend.py) по 60 кадров, перед каждым
   запуском — идёт ли игра: идёт — 2 потока, нет — 12. Ролики — ffmpeg: AV1 и H.264 (настройки — AV1, AV1_MORE, H264),
   фон рамки впечатан, как его рисует браузер.
5. Проверки (правила, не имена) — петли нет, причина в отчёте и в manifest.json: анимации нет в скелете или поза не
   прочиталась, часть модели не собралась или встала в стороне от тела, вершины улетели, части меняются по ходу петли,
   фигура пустая или тёмная, петля короче 0,3 с. Лучше без петли, чем неверная; удар, у которого не осталось ни одной
   петли, снимает index.json связки.
6. Пересборка: отпечаток петли — её разбор (цепочка анимаций, стойка, вещи, скорости, вид) и прочитанные ею файлы
   игры (у скелета — кости и её анимации, у .ao — он без событий и события её анимаций, остальные — целиком). Совпал с
   manifest.json набора (или прежней версии игры — тогда ролики берутся оттуда) — петля не переснимается. Иначе
   выгружаются все петли связки (образец камеры); камера сдвинулась больше чем на 0,5 % — переснимаются все, нет —
   только изменённые. Заменённые ролики остаются в рабочей папке (was/) — для листа «было / стало».

    python -X utf8 catalog/boss_clips.py                          # bundles.json и все связки с правилами
    python -X utf8 catalog/boss_clips.py --bundle crowbell --sheet <папка листа> [--was <набор «было»>]
--set — корень наборов (по умолчанию work/bestiary/boss-clips), --dry — только сказать, что будет переснято,
--force — переснять всё, --bundles-only — только bundles.json, --work / --keep — рабочая папка (по умолчанию во
временной, удаляется без --keep), --calc, --dat, --game, --oodle, --blender — как у boss_pics.py. Пока идёт игра —
один такой процесс."""
import argparse
import contextlib
import copy
import ctypes
import hashlib
import json
import math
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
import boss_model  # noqa: E402
import boss_pics  # noqa: E402
import boss_sway  # noqa: E402
import game_files  # noqa: E402

Refused = boss_model.Refused
FORMAT = 1                  # формат index.json (договор)
RECIPE = 2                  # вид петли; другой номер — каждая петля переснимается. 1 — прогон пробы out-v3; 2 — в
                            # ролике каждый снятый кадр (на 1 каждый шестой повторялся), 64 пробы на точку
FPS = 30                    # кадров в секунду: ключи анимаций игры — номера кадров при 30 к/с
SIDE = 480                  # сторона ролика
PITCH, YAW = 40.0, 200.0    # камера: наклон сверху и поворот, градусы
LIGHT = boss_pics.LIGHT     # свет ярче пробы картинок во столько раз
OPTIONS = ('floor', 'follow')   # пол с сеткой; камера едет за перемещением
CHUNK = 60                  # кадров на один запуск Blender: между запусками — проверка, идёт ли игра
THREADS_GAME, THREADS_FREE = 2, 12      # потоки Blender: игра идёт — 2, не идёт — 12 (из 32)
FFMPEG_GAME, FFMPEG_FREE = 2, 8         # потоки ffmpeg
FX_GB = 3                   # столько памяти держит процесс, который рисует эффекты: таблицы игры, картинки петли, кадр
SPARE_GAME, SPARE_FREE = 20, 6          # столько ГБ остаётся игре и другим программам
CHARGE_LOOPS = 3            # разбег: столько пробежек между началом и концом
LEAP_SHARE = 1.5            # наскок: дальность — столько ростов общей стойки (условно: в игре — до игрока)
TRAIL_SEG = 0.1             # сколько живёт кусок следа, с (segment_duration слоя дуги в .trl игры)
TRAIL_SUB = 8               # выборок следа на кадр
TRAIL_ACROSS = 7            # точек поперёк ленты (между костями группы — по ломаной)
TRAIL_FINE = 25             # … у следа с текстурой игры: по столбцам её рисунка
TRAIL_ALPHA = ([0.0, 0.143, 0.286, 0.429, 0.571, 0.714, 1.0], [0.18, 1.0, 0.42, 0.23, 0.16, 0.1, 0.0])  # color_a дуги
HIT_NAMES = ('contact', 'smash', 'hit_ground')  # события попадания (и всё, что начинается с geotrigger)
HIT_MERGE = 0.15            # попадания ближе — одно, с
WINDOW = 0.1                # попадание удара в упор — середина его окна урона, но не позже стольких секунд от начала
UNDER = '_under'            # звено цепочки правила: тело уходит под пол и едет под ним
SINK, HIDE = 0.3, 0.5       # … столько секунд уходит и столько его не видно
CLOSE = 10                  # отрезок правила замыкается в петлю: столько последних кадров поза переходит в начало
AFTER = 100000.0            # время ключей этого перехода в дорожках анимации (после всех её кадров)
SUNK = 0.05                 # общая стойка ниже пола больше чем на такую долю роста — босс стоит в земле
DIVE = 0.25                 # … или петля уходит под пол глубже такой доли роста — ныряет
GROUND = 1                  # как снято то, что под полом (его не видно); другой номер — такие петли переснимаются
MIN_LEN = 0.3               # петля короче — не петля, с
REF_STEP, REF_VERTS = 3, 6  # образец камеры: каждый 3-й кадр петли, каждая 6-я вершина
REF_SEEN = 40               # … у петли с полом кадр в счёт, когда над полом столько её вершин
HALF = math.tan(math.atan(18.0 / 50.0))     # полуширина кадра на единицу глубины (объектив 50 мм, кадр 36 мм)
X_IN, Y_TOP, Y_BOT = 0.92, 0.94, 0.94       # поля кадра: доля полукадра по сторонам, сверху, снизу
SHARE = 97                  # камера держит столько процентов кадров всех ударов (вершина наскока может коснуться края)
CAMERA_TOL = 0.005          # камера связки сдвинулась меньше чем на столько от размера кадра — прежняя
DARK = boss_pics.DARK       # средняя яркость фигуры ниже — «тёмная» (как у картинок боссов)
BG = (0x1b, 0x1e, 0x21)     # рамка программы: #15181c + белый 6/255 (её .bz-shot над разделом)
GLOW = ((127, 178, 255), 0.07, 0.8)     # radial-gradient(closest-side, rgba(127,178,255,.07), transparent 80%)
LANGS = ('ru', 'en', 'de', 'es', 'fr', 'pt', 'ja', 'ko', 'th', 'tr')     # языки программы (имена стоек)
SECTIONS = ['act1', 'act2', 'act3', 'act4', 'interlude', 'act5', 'act6', 'maps', 'pinnacle']   # порядок страниц связки
GENERIC_WORDS = {'ga', 'gs', 'eaa', 'trigger', 'tc', 'dtt', 'melee'}    # слова Id частей, которые ничего не называют
SKIP_EVENT_TYPES = ('SoundEventType', 'HapticEventType', 'FadeFloat', 'TimelineParameterEventType', 'PoiseEventType')
AV1 = ['-c:v', 'libsvtav1', '-preset', '2', '-crf', '24', '-g', '300']
AV1_MORE = 'enable-variance-boost=1:tune=0'      # иначе сжатие замыливает то, из чего состоят эффекты: брызги, лучи, пыль на тёмном
H264 = ['-c:v', 'libx264', '-preset', 'veryslow', '-tune', 'film', '-crf', '18']
# цвета названы в самом ролике: без этого браузер читает AV1 по другой таблице, чем он записан, и красное светлеет
# Оси игры левые: z вниз, а правая рука модели лицом к −y — со стороны −x. Blender и эффекты считают в правых, поэтому всё в папке
# работы (кадры тела, кадры с эффектами, check-*.png) — зеркальное; лицом его поворачивает сжатие. С записью боя сверять ролик
MIRROR = 'hflip'
COLOR = (MIRROR + ',scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,'
         'setparams=colorspace=bt709:color_primaries=bt709:color_trc=iec61966-2-1:range=tv')
CODING = {'av1': ' '.join(AV1[1:] + [AV1_MORE]), 'h264': ' '.join(H264[1:]), 'color': COLOR}      # в manifest.json: сжато иначе — ролики заново
FILES = {'av1': '{file}.av1.mp4', 'h264': '{file}.h264.mp4'}
RULES = HERE / 'clips-rules'
SET_ROOT = ROOT / 'work' / 'bestiary' / 'boss-clips'


# ---------- мелочи

def sha(data):
    return hashlib.sha256(data if isinstance(data, (bytes, bytearray, memoryview)) else data.encode('utf-8')).hexdigest()


def canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str)


def write_json(path, obj):
    """JSON с отступом 1, концы строк LF (как у набора образца)."""
    Path(path).write_bytes((json.dumps(obj, ensure_ascii=False, indent=1) + '\n').encode('utf-8'))


def version_key(v):
    return tuple(int(x) for x in re.findall(r'\d+', v))


def game_running():
    """Идёт ли игра (процесс PathOfExile…): тогда Blender и ffmpeg берут меньше потоков."""
    r = subprocess.run(['tasklist', '/fo', 'csv', '/nh'], capture_output=True, text=True, errors='replace')
    return 'pathofexile' in r.stdout.lower()


def free_gb():
    """Сколько памяти Windows ещё даст программам, ГБ: свободная или остаток общего предела (память и файл подкачки) — что
    меньше. Предел кончается и при свободной памяти: его занимает всё, что программы запросили."""
    class Status(ctypes.Structure):
        _fields_ = [('length', ctypes.c_ulong), ('load', ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in (
            'phys', 'phys_free', 'limit', 'limit_free', 'virtual', 'virtual_free', 'extended')]
    m = Status()
    m.length = ctypes.sizeof(m)
    try:
        ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    except (AttributeError, OSError):
        return math.inf
    return min(m.phys_free, m.limit_free) / 2 ** 30 if ok else math.inf


def fx_workers():
    """Сколько процессов рисуют эффекты: не больше, чем задано в boss_fx, и столько, на сколько хватит памяти."""
    import boss_fx
    game = game_running()
    most, spare = (boss_fx.WORKERS_GAME, SPARE_GAME) if game else (boss_fx.WORKERS_FREE, SPARE_FREE)
    return int(max(1, min(most, (free_gb() - spare) / FX_GB)))


# ---------- данные игры

def own_hits(bosses):
    """Удары самого босса на каждой странице расчёта. Напарника босса (mate в расчёте сайта: Эсси у Паулиуса) играет другое тело, а
    связка — одна модель одного монстра."""
    return {slug: dict(b, attacks=[a for a in b['attacks'] if not a.get('mate')]) for slug, b in bosses.items()}


class Game:
    """Файлы игры (game_files.Files или такой же объект с get / text / image / oodle), таблицы клиента и расчёт сайта."""

    def __init__(self, files, dat, calc):
        self.files, self.dat, self.calc_file = files, dat, calc
        self.tables = boss_pics.Tables(dat)
        self.mv = self.tables.mv
        body = json.loads(Path(calc).read_text(encoding='utf-8'))
        self.version = (body.get('head') or {}).get('game') or Path(calc).stem.split('-', 1)[-1]
        self.calc = own_hits(body['bosses'])
        self._t = {}

    def table(self, name):
        if name not in self._t:
            self._t[name] = self.tables.load(name)
        return self._t[name]

    @property
    def ge(self):
        if 'ge' not in self._t:
            self._t['ge'] = {r['Id']: r for r in self.table('GrantedEffects')}
        return self._t['ge']


def as_text(raw):
    """Текст файла игры: UTF-16 (с меткой или без) или UTF-8."""
    if raw[:2] == b'\xff\xfe':
        return raw[2:].decode('utf-16-le')
    if len(raw) > 1 and raw[1] == 0:
        return raw.decode('utf-16-le')
    return (raw[3:] if raw[:3] == b'\xef\xbb\xbf' else raw).decode('utf-8')


def dust_in(text):
    """Цвет пыли в настройках зоны (.env) или None."""
    try:
        dust = (json.loads(text[text.index('{'):]).get('area') or {}).get('dust_color')
    except ValueError:
        return None
    return [float(x) for x in dust] if dust else None


def print_of(path, data):
    """Отпечаток файла игры — sha256 его байтов. Из настроек зоны (.env) петли берут один цвет пыли — в отпечатке только он: свет,
    туман и звуки зон патчи правят часто (1.0.1 — Кровавый лес), а петля от этого та же."""
    return sha(canon(dust_in(as_text(data)))) if path.lower().endswith('.env') else sha(data)


class Recorder:
    """Файлы игры с записью прочитанного: {путь: отпечаток (print_of)} — отпечаток петли для пересборки. shared — общий кэш
    отпечатков (и байтов скелетов и .ao) между петлями; touch — записать файл, уже прочитанный раньше (кэш скелетов)."""

    KEEP = ('.ast', '.ao')

    def __init__(self, files, shared=None):
        self.files = files
        self.oodle = files.oodle
        self.shared = shared if shared is not None else {}
        self.shared.setdefault('sha', {})
        self.shared.setdefault('raw', {})
        self.read = {}

    def get(self, path, high_first=False):
        data = self.files.get(path, high_first)
        key = (path, high_first)
        if key not in self.shared['sha']:
            self.shared['sha'][key] = print_of(path, data)
            if path.lower().endswith(self.KEEP):
                self.shared['raw'][path] = data
        self.read[path] = self.shared['sha'][key]
        return data

    def touch(self, path):
        key = (path, False)
        if key in self.shared['sha']:
            self.read[path] = self.shared['sha'][key]
        else:
            self.get(path)

    def text(self, path):
        return as_text(self.get(path))

    def dds(self, path):
        """Текстура байтами: полная, а нет её — малая из заголовка (как Files.dds)."""
        try:
            raw = self.get(path, high_first=True)
            if raw[:4] == b'DDS ':
                return raw
        except KeyError:
            pass
        raw = self.get(path + '.header')
        at = raw.find(b'DDS ')
        if at < 0:
            raise KeyError(path)
        return raw[at:]

    def image(self, path):
        return game_files.open_dds(self.dds(path))

    def touch_image(self, path):
        """Прочитать текстуру, как image, но без разбора картинки — только запись в отпечаток."""
        try:
            if self.get(path, high_first=True)[:4] == b'DDS ':
                return
        except KeyError:
            pass
        self.get(path + '.header')


class Reader(boss_model.Reader):
    """Reader картинок боссов + кэш скелетов (общий для петель связки) и запись анимаций, взятых из каждого скелета."""

    def __init__(self, files, log=None, cache=None):
        super().__init__(files, log)
        self.cache = cache if cache is not None else {}
        self.used = {}           # скелет -> анимации петли из него

    def plain(self, path, anim=None, add=None):
        """Скелет, как он записан: ключи — на кадрах самой анимации. Так его читают объекты эффектов: у них свои часы (boss_fx.Thing)."""
        if hasattr(self.files, 'touch'):
            self.files.touch(path)
        for a in (anim, add):
            if a:
                self.used.setdefault(path, set()).add(a)
        key = (path, anim, add)
        if key not in self.cache:
            self.cache[key] = super().skeleton(path, anim, add)
        return self.cache[key]

    def skeleton(self, path, anim=None, add=None):
        """Он же с ключами на кадрах петли — для тела."""
        sk, key = self.plain(path, anim, add), ('на кадрах петли', path, anim, add)
        if key not in self.cache:
            self.cache[key] = in_frames(sk, add)
        return self.cache[key]

    def put(self, path, anim, sk):
        """Анимацией anim тела дальше служит sk — уже на кадрах петли; только у этого читателя, не у общего кэша."""
        self.cache = dict(self.cache)
        self.cache['на кадрах петли', path, anim, None] = sk


def in_frames(sk, add=None):
    """Скелет с ключами на кадрах петли: у четверти боссов есть удары, записанные на 60 или 24 кадрах в секунду, а не на FPS."""
    rate = {a['name']: float(a['fps'] or FPS) for a in sk['anims'] or []}
    own = rate.get((sk.get('anim') or {}).get('name'), float(FPS))
    more = {'tracks': own} if own != FPS else {}
    more.update({'add': rate[add]} if add and sk.get('add') is not None and rate.get(add, float(FPS)) != FPS else {})
    if not more:
        return sk
    on = lambda keys, r: None if keys is None else np.concatenate([keys[:, :1] * (FPS / r), keys[:, 1:]], 1).astype(keys.dtype)
    out = dict(sk, **{k: {b: tuple(on(q, r) for q in tr) for b, tr in sk[k].items()} for k, r in more.items()})
    return dict(out, anim=dict(sk['anim'], fps=FPS)) if 'tracks' in more else out


def smooth(keys, t, n):
    """Значение ключа в момент t плавно: между ключами — линейно, повороты — нормированно (у картинок — ступенькой)."""
    if keys is None:
        return None
    ts = keys[:, 0]
    if t <= ts[0] or len(ts) == 1:
        return keys[0, 1:1 + n].astype(np.float64)
    if t >= ts[-1]:
        return keys[-1, 1:1 + n].astype(np.float64)
    i = int(np.searchsorted(ts, t, side='right') - 1)
    a, b = keys[i, 1:1 + n].astype(np.float64), keys[i + 1, 1:1 + n].astype(np.float64)
    u = (t - ts[i]) / max(ts[i + 1] - ts[i], 1e-9)
    if n == 4 and float(a @ b) < 0:
        b = -b
    v = a + (b - a) * u
    return v / np.linalg.norm(v) if n == 4 else v


@contextlib.contextmanager
def smooth_keys(cache=None):
    """На время выгрузки петли: ключи анимаций плавно и сетки (.smd) из кэша — модуль boss_model возвращается как был."""
    old_sample, old_smd = boss_model.sample, boss_model.smd
    cache = cache if cache is not None else {}

    def smd_cached(data, path='', box=None):
        k = (path, tuple(box) if box else None)
        if k not in cache:
            cache[k] = old_smd(data, path, box)
        return cache[k]
    boss_model.sample, boss_model.smd = smooth, smd_cached
    try:
        yield
    finally:
        boss_model.sample, boss_model.smd = old_sample, old_smd


# ---------- файл действий и разбор ударов

def parse_act(text):
    """{действие: {блок: (анимация, эффект .ao или None)}} файла действий: блок — 'common' (общий) или имя stance;
    «@Другое» — ссылка на действие (разрешает plan_variety)."""
    out, stack, pending = {}, [], None
    for raw in text.splitlines():
        line = raw.split('//')[0].strip()
        if not line:
            continue
        if re.match(r'animated_object\s+"', line):
            pending = 'common'
            continue
        m = re.match(r'stance\s+(\w+)', line)
        if m:
            pending = m.group(1)
            continue
        if line == '{':
            stack.append(pending or (stack[-1] if stack else 'common'))
            pending = None
            continue
        if line in ('}', '};'):
            if stack:
                stack.pop()
            continue
        m = re.match(r'^(\w+)\s*=\s*"([^"]*)"(.*)$', line)
        if m:
            e = re.search(r'effect(?:_detached)?\s+"([^"]+)"', m.group(3))
            out.setdefault(m.group(1), {})[stack[-1] if stack else 'common'] = (m.group(2), e.group(1) if e else None)
    return out


def movement_speed(text):
    """Бег файла действий (movement_speed), единиц игры в секунду; нет — 0."""
    m = re.search(r'movement_speed\s+([\d.]+)', text)
    return float(m.group(1)) if m else 0.0


def walks_of(acts):
    """Анимации обычного хода (Run файла действий), кроме тех, что идут в разбеге: удар, который играет сам ход, едет со скоростью бега."""
    names = lambda action: {r[0].split(',')[0].strip() for r in (acts.get(action) or {}).values()}
    return names('Run') - names('Charge')


def walk_speed(plan):
    """Скорость обычного хода в петле, единиц в секунду: из файла действий, а названа в правиле (walk) — оттуда."""
    return plan.get('walk') or movement_speed(plan['act_text'])


def walk_of(rules):
    """walk правила — {"speed", "why"}: своя скорость хода, чтобы за петлю пол прошёл целое число клеток и сетка на стыке не дёргалась."""
    w = rules['walk']
    if set(w) != {'speed', 'why'} or not w['why'] or not float(w['speed']) > 0:
        raise Refused('правило: walk — нужны speed больше нуля и why')
    return float(w['speed'])


def word_in(word, piece):
    """Слово стойки в Id части — с большой буквы и целым словом: «Bell» есть в «CrowbellBellCharge», но не в
    «Crowbell» (имя босса) и не в «Bellow»."""
    return re.search(r'%s(?![a-z])' % re.escape(word), piece) is not None


def load_rules(name, folder=RULES):
    """Правило связки (catalog/clips-rules/<связка>.json) или {} — правила нет. like — связка с тем же скелетом и теми же
    ударами: чего в этом правиле нет, берётся из её правила, кроме accepted и folder (принимают и заменяют каждую связку
    отдельно). Свои эффекты у такой связки — только effects.hits названных в нём анимаций: остальные эффекты общие."""
    p = Path(folder) / ('%s.json' % name)
    if not p.is_file():
        return {}
    rules = json.loads(p.read_text(encoding='utf-8'))
    if rules.get('like'):
        base = json.loads((Path(folder) / ('%s.json' % rules['like'])).read_text(encoding='utf-8'))
        if base.get('like'):
            raise Refused('правило %s берётся из %s, а оно само — из %s' % (name, rules['like'], base['like']))
        own, shared = rules.get('effects'), base.get('effects') or {}
        rules = dict({k: v for k, v in base.items() if k not in ('accepted', 'folder')}, **rules)
        if own is not None:
            if set(own) != {'hits'}:
                raise Refused('правило %s: при like своими бывают только effects.hits' % name)
            rules['effects'] = dict(shared, hits=dict(shared.get('hits') or {}, **own['hits']))
    return rules


def stances_of(rules):
    """Стойки связки по порядку показа: [{key, word, act, state, names}]. Стойка без слова — общий блок (одна); нет
    стоек в правиле — одна стойка main (имён нет: строка стоек пустая)."""
    st = [dict(s) for s in (rules.get('stances') or [{'key': 'main', 'act': 'common', 'names': {}}])]
    plain = [s for s in st if not s.get('word')]
    if len(plain) != 1:
        raise Refused('правило: стойка без слова (общий блок) должна быть одна, а их %d' % len(plain))
    for s in st:
        s.setdefault('act', 'common')
        s.setdefault('names', {})
    return st


def hit_fixes(rules, stances):
    """Поправки правила по ударам: {ключ удара: {clips: [[звено цепочки, …], …], stance, events: [имена событий],
    after: секунды}}. clips — петли удара вместо действий его частей: имя анимации, отрезка игры (view_of) или отрезка
    правила (parts) либо цепочка имён; пустой список — своего движения у удара нет, хотя действие у его части записано (приём,
    который игра больше не играет); звено «_under» — тело уходит под пол и едет под ним. Отрезок правила в конце
    цепочки — хвост: босс уже в покое, а его удар на полу ещё бьёт; конец хвоста переходит в начало петли. events —
    какие события анимаций считать попаданиями этого удара (у двух ударов может быть одна петля и разные мгновения),
    after — через сколько секунд после них он достаёт (объект на полу бьёт не сразу)."""
    keys = {s['key'] for s in stances}
    plain = next(s['key'] for s in stances if not s.get('word'))
    out = {}
    for key, fix in (rules.get('hits') or {}).items():
        unknown = set(fix) - {'clips', 'stance', 'events', 'after', 'why'}
        if unknown:
            raise Refused('правило: у удара %s неизвестные поля %s' % (key, ', '.join(sorted(unknown))))
        if 'after' in fix and not (fix.get('events') and float(fix['after']) > 0):
            raise Refused('правило: у удара %s after — секунды после его events' % key)
        if fix.get('stance', plain) not in keys:
            raise Refused('правило: у удара %s нет такой стойки — %s' % (key, fix['stance']))
        clips = [[c] if isinstance(c, str) else list(c) for c in fix.get('clips') or []]
        if any(not c or UNDER in (c[0], c[-1]) for c in clips):
            raise Refused('правило: цепочка удара %s должна начинаться и кончаться анимацией' % key)
        out[key] = {'clips': clips, 'stance': fix.get('stance', plain), 'events': fix.get('events'), 'after': fix.get('after'), 'still': 'clips' in fix and not clips}
    return out


def stance_by_word(piece, stances):
    for s in stances:
        if s.get('word') and word_in(s['word'], piece):
            return s
    return None


def moving(game, pieces, acts):
    """Части удара, которые двигают тело: [(часть, действие)] — у части есть действие, и оно есть в файле действий.
    Часть с «Trigger» в Id запускает другая часть, само тело её не играет: она в счёт, только если других нет."""
    an = game.table('Animation')
    out = []
    for p in pieces:
        g = game.ge.get(p)
        if g and g.get('Animation') is not None and acts.get(an[g['Animation']]['Id']):
            out.append((p, an[g['Animation']]['Id']))
    return [x for x in out if 'Trigger' not in x[0]] or out


def swings(game, piece):
    """Бьёт ли часть в упор (умение melee): урон такой части идёт по окнам melee_data её анимации. У остальных
    (по области, рывок, прыжок, снаряды) — по событиям contact, smash, geotrigger."""
    g = game.ge.get(piece) or {}
    return g.get('ActiveSkill') is not None and game.table('ActiveSkills')[g['ActiveSkill']].get('Id') == 'melee'


def plan_variety(game, vid, attacks, stances, fixes=None):
    """Разбор ударов одной разновидности -> (петли {ключ: петля}, удары без своего движения [ключ удара], отказы
    [(ключ удара, часть, почему)], текст файла действий). Петля: {key, stance, act, seq: [[анимация, повторы]],
    action, effect, hits: [ключи ударов]}. Удар без петель, у которого часть не разобралась (отказ), — не «без своего
    движения»: в index.json ему записи нет (связка остаётся без index.json, причина — отказ). fixes — поправки правила
    (hit_fixes): удар с clips берёт петли из них."""
    v = game.mv[vid]
    act_path = (v.get('ACTFiles') or [None])[0]
    if not act_path:
        raise Refused('у разновидности %s нет файла действий (ACTFiles)' % vid)
    text = game.files.text(act_path)
    acts = parse_act(text)
    by_block = {s['act']: s for s in stances}
    plain = next(s for s in stances if not s.get('word'))
    loops, silent, refused = {}, [], []
    for a in attacks:
        got = False
        bad = len(refused)
        fix = (fixes or {}).get(a['key']) or {}
        for chain in fix.get('clips') or []:
            st = next(s for s in stances if s['key'] == fix['stance'])
            key = '%s-%s' % (st['key'], '-'.join(c for c in chain if c != UNDER))
            lp = loops.setdefault(key, {'key': key, 'stance': st['key'], 'act': st['act'], 'seq': [[c, 1] for c in chain],
                                        'action': None, 'effect': None, 'hits': [], 'melee': False})
            if a['key'] not in lp['hits']:
                lp['hits'].append(a['key'])
            lp['melee'] |= any(swings(game, p) for p in a['pieces'])
            got = True
        for p, action in [] if got or fix.get('still') else moving(game, a['pieces'], acts):
            rows = acts[action]
            st = stance_by_word(p, stances)
            if st is not None:
                block = st['act'] if st['act'] in rows else ('common' if 'common' in rows else None)
                if block is None:
                    refused.append((a['key'], p, 'действия %s нет ни в блоке %s, ни в общем' % (action, st['act'])))
                    continue
            elif 'common' in rows:
                st, block = plain, 'common'
            else:
                only = sorted(rows)
                if len(only) != 1 or only[0] not in by_block:
                    refused.append((a['key'], p, 'действие %s только в блоках %s, слова стойки в Id нет'
                                    % (action, ', '.join(only))))
                    continue
                block = only[0]
                st = by_block[block]
            clip, eff = rows[block]
            for _ in range(8):                # «@Другое» — строка другого действия той же стойки
                if not clip.startswith('@'):
                    break
                ref = acts.get(clip[1:]) or {}
                if block not in ref and 'common' not in ref:
                    break
                clip, eff = ref.get(block, ref.get('common'))
            if clip.startswith('@') or not clip:
                refused.append((a['key'], p, 'ссылка %s не разрешилась' % clip))
                continue
            clip = clip.split(',')[0].strip()
            seq = [[clip, 1]]
            if action == 'ChargeStart':
                for name, rep in (('Charge', CHARGE_LOOPS), ('ChargeEnd', 1)):
                    row = acts.get(name) or {}
                    got_row = row.get(block) or row.get('common')
                    if got_row:
                        seq.append([got_row[0].split(',')[0].strip(), rep])
            key = '%s-%s' % (st['key'], clip)
            lp = loops.setdefault(key, {'key': key, 'stance': st['key'], 'act': block, 'seq': seq, 'action': action,
                                        'effect': eff, 'hits': [], 'melee': False})
            if a['key'] not in lp['hits']:
                lp['hits'].append(a['key'])
            lp['melee'] |= swings(game, p)
            got = True
        if not got and len(refused) == bad:
            silent.append(a['key'])
    return loops, silent, refused, text


def charge_speed(game, act_text, attacks):
    """Скорость разбега, единиц в секунду: бег файла действий × (1 + base_movement_velocity_+% / 100) — наибольший у
    частей ударов связки (у вороны +45 стоит на части удара «Рывок», а цепочку разбега играет «Таранный разбег»)."""
    ss, st = game.table('GrantedEffectStatSets'), game.table('Stats')
    pct = 0.0
    for a in attacks:
        for p in a['pieces']:
            g = game.ge.get(p)
            if not g or g.get('StatSet') is None:
                continue
            s = ss[g['StatSet']]
            for i, v in zip(s.get('ConstantStats') or [], s.get('ConstantStatsValues') or []):
                if st[i]['Id'] == 'base_movement_velocity_+%':
                    pct = max(pct, float(v))
    return movement_speed(act_text) * (1 + pct / 100)


def state_attachments(files, variety, state):
    """Вещи, которые сценарий монстра навешивает в состоянии state: «on_state_<state>_1 / create_state_<state>_1 =
    { AddAttached( '<объект>', <кость>, … ) }» в .ot разновидности (BaseMonsterTypeIndex, InheritsFrom) и в том, что он
    наследует. -> [(кость, объект)] по порядку файла."""
    out, seen = [], set()
    pat = re.compile(r'(?:on|create)_state_%s_1\s*=\s*\{([^{}]*)\}' % re.escape(state))

    def read(path):
        if path.lower() in seen:
            return
        seen.add(path.lower())
        try:
            t = files.text(path)
        except KeyError:
            return
        t = re.sub(r'//[^\n]*', '', t)
        for body in pat.findall(t):
            for obj, bone in re.findall(r"AddAttached\(\s*'([^']+)'\s*,\s*(\w+)", body):
                if (bone, obj) not in out:
                    out.append((bone, obj))
        for m in re.finditer(r'^\s*extends\s+"([^"]+)"', t, re.M):
            if m.group(1).lower() not in ('metadata/parent', 'nothing'):
                read(m.group(1) + '.ot')
    for ot in [variety.get('BaseMonsterTypeIndex') or variety['Id']] + list(variety.get('InheritsFrom') or []):
        read(ot + '.ot')
    return out


def weapons_of(game, variety):
    extra = []
    for col, bone in (('Weapon1_ItemVisualIdentity', 'R_Weapon'), ('Weapon2_ItemVisualIdentity', 'L_Weapon')):
        for k in variety.get(col) or []:
            obj = game.tables.visual(k).get('AOFile2') or ''
            if obj:
                extra.append((bone, obj))
    return extra


def armour_of(game, variety):
    if variety.get('MonsterArmour') is not None:
        return game.tables.armour(variety['MonsterArmour']).get('ArtString_SMFile') or None
    return None


HELPER_KEYS = {'monster', 'stances', 'hits', 'parts', 'share', 'zones', 'trail', 'effects', 'size', 'walk', 'cloth', 'top', 'why'}


def helper_rules(rules, who):
    """Правило помощника who (helpers правила связки) — как у отдельного босса: поля те же, что у связки, и monster — id из расчёта. Стойка,
    если своих нет, одна и без имени; её ключ — имя помощника: по нему названы файлы его петель."""
    own = rules['helpers'][who]
    unknown = set(own) - HELPER_KEYS
    if unknown or not own.get('monster') or not re.fullmatch(r'[a-z][a-z0-9]*', who):
        raise Refused('правило: у помощника %s нужны monster и имя строчными буквами%s' % (
            who, ', а поля %s неизвестны' % ', '.join(sorted(unknown)) if unknown else ''))
    return dict(own, stances=own.get('stances') or [{'key': who, 'act': 'common', 'names': {}}])


def cast_of(game, pages, rules):
    """Чьи удары на страницах связки: {None: игра, где у страниц только удары самого босса, <помощник>: игра, где только его удары}.
    Помощника ставит сцена боя (хвост Пожирателя выходит из-под земли отдельно от головы): тело и действия у него свои, а у удара в
    расчёте есть поле scene — {умение: id помощника}. Искать такое умение у босса нельзя: его там нет либо под тем же именем
    стоит чужое движение. Часть удара, которой в scene нет, — приём босса, что помощника зовёт: предупреждение, а не удар. Показать
    удар этим приёмом может только правило: ключ удара стоит в hits самой связки, и тогда умения помощника в счёт не идут."""
    names = {helper_rules(rules, who)['monster']: who for who in rules.get('helpers') or {}}
    if len(names) != len(rules.get('helpers') or {}):
        raise Refused('правило: два помощника с одним monster')
    own = set(rules.get('hits') or {})
    hits = {who: {p: [] for p in pages} for who in [None, *names.values()]}
    for p in pages:
        for a in game.calc[p]['attacks']:
            scene = a.get('scene') or {}
            if not scene or a['key'] in own:
                hits[None][p].append(dict(a, pieces=[x for x in a['pieces'] if x not in scene]) if scene else a)
                continue
            for monster in dict.fromkeys(scene.values()):
                if monster not in names:
                    raise Refused('удар %s наносит помощник %s: правило должно описать его (helpers) или назвать движение самого босса (hits)'
                                  % (a['key'], monster))
                hits[names[monster]][p].append(dict(a, monster=monster, pieces=[x for x in a['pieces'] if scene.get(x) == monster]))
    out = {}
    for who, by_page in hits.items():
        if who and not any(by_page.values()):     # помощник описан, а его ударов в расчёте (ещё) нет — снимать нечего
            continue
        out[who] = copy.copy(game)
        out[who].calc = {p: dict(game.calc[p], attacks=by_page[p]) for p in pages}
    return out


def plan_bundle(game, name, pages, rules):
    """Разбор связки: удары самого босса (plan_body) и helpers — {помощник: такой же разбор его ударов}. Удар, на который у помощника
    нет движения (взрыв, снаряд, земля), решает правило: hits с пустым clips — «без своего движения», а без записи это отказ."""
    cast = cast_of(game, pages, rules)
    plan = plan_body(cast.pop(None), name, pages, rules)
    plan['helpers'], taken = {}, {lp['key']: 'босса' for lp in plan['loops']}
    for who, part in cast.items():
        own = helper_rules(rules, who)
        sub = plan_body(part, name, [p for p in pages if part.calc[p]['attacks']], own)
        told = [k for k in sub['silent_keys'] if 'clips' in (own.get('hits') or {}).get(k, {})]
        sub['refused'] += [(k, who, 'у помощника нет движения на этот удар: что показать, решает правило') for k in sub['silent_keys'] if k not in told]
        sub['silent_keys'] = told
        for lp in sub['loops']:
            if taken.setdefault(lp['key'], who) != who:
                raise Refused('петля %s есть и у %s, и у помощника %s: его стойке нужен свой ключ' % (lp['key'], taken[lp['key']], who))
        plan['helpers'][who] = sub
    return plan


def plan_body(game, name, pages, rules):
    """Разбор ударов одного тела связки: {pages, vids, variety, stances, loops — по порядку стоек и ключей, silent_keys, refused,
    attacks — объединение ударов страниц (ключ — один раз, по порядку страниц), act_text, skin, weapons, charge}.
    Удары страниц — объединение (договор, п. 2): ключ, который есть на нескольких страницах, значит там одно и то же —
    те же части (pieces) в расчёте и тот же разбор (те же петли или «без своего движения»); вещи стоек, броня, оружие и
    бег (у разбега) — одни на всех страницах. Иначе связку не собрать честно — Refused с причиной."""
    stances = stances_of(rules)
    fixes = hit_fixes(rules, stances)
    if not pages:
        raise Refused('у связки нет страниц')
    union, first_page = [], {}
    for p in pages:
        for a in game.calc[p]['attacks']:
            if a['key'] not in first_page:
                first_page[a['key']] = p
                union.append(a)
                continue
            was = next(x for x in union if x['key'] == a['key'])
            if sorted(was['pieces']) != sorted(a['pieces']):
                raise Refused('ключ %s на страницах %s и %s — разные части (pieces): общий ключ должен значить одно и '
                              'то же' % (a['key'], first_page[a['key']], p))
    extra = set(fixes) - set(first_page)
    if extra:
        raise Refused('правило: ударов %s у связки нет' % ', '.join(sorted(extra)))
    pages_plan, vids = [], []
    for p in pages:
        attacks = game.calc[p]['attacks']
        mons = list(dict.fromkeys(a['monster'] for a in attacks))
        if len(mons) != 1 or mons[0] not in game.mv:
            raise Refused('удары страницы %s — у %d монстров: связка петель — одна модель одного монстра' % (p, len(mons)))
        vids.append(mons[0])
        loops, silent, refused, text = plan_variety(game, mons[0], attacks, stances, fixes)
        attach = {}
        for s in stances:
            if s.get('state'):
                got = state_attachments(game.files, game.mv[mons[0]], s['state'])
                if not got:
                    raise Refused('правило: в состоянии %s сценарий %s ничего не навешивает (AddAttached)'
                                  % (s['state'], mons[0]))
                attach[s['key']] = got
        by_hit = {a['key']: sorted(k for k, lp in loops.items() if a['key'] in lp['hits']) for a in attacks}
        pages_plan.append({'page': p, 'vid': mons[0], 'loops': loops, 'silent': silent, 'refused': refused,
                           'text': text, 'attach': attach, 'by_hit': by_hit,
                           'gear': [armour_of(game, game.mv[mons[0]]), weapons_of(game, game.mv[mons[0]])]})
    first = pages_plan[0]
    loops, silent, refused, seen = {}, [], [], {}
    for pp in pages_plan:
        for what, key in (('вещи стоек', 'attach'), ('броня и оружие', 'gear')):
            if canon(pp[key]) != canon(first[key]):
                raise Refused('%s на страницах %s и %s разные — петли не общие' % (what, first['page'], pp['page']))
        for hit, keys in pp['by_hit'].items():
            if hit in seen and seen[hit][1] != keys:
                raise Refused('удар %s на страницах %s и %s разобран по-разному (петли %s и %s)'
                              % (hit, seen[hit][0], pp['page'], seen[hit][1] or 'нет', keys or 'нет'))
            seen.setdefault(hit, (pp['page'], keys))
        for k, lp in pp['loops'].items():
            if k in loops and canon({x: lp[x] for x in ('stance', 'act', 'seq')}) != canon(
                    {x: loops[k][x] for x in ('stance', 'act', 'seq')}):
                raise Refused('петля %s на страницах связки разная' % k)
            loops.setdefault(k, dict(lp, hits=[]))
            loops[k]['hits'] += [h for h in lp['hits'] if h not in loops[k]['hits']]
            loops[k]['melee'] |= lp['melee']
        silent += [h for h in pp['silent'] if h not in silent]
        refused += [r for r in pp['refused'] if r not in refused]
    charge = charge_speed(game, first['text'], union)
    chained = {lp['seq'][1][0] for lp in loops.values() if len(lp['seq']) > 1}
    if chained and len({movement_speed(pp['text']) for pp in pages_plan}) > 1:
        raise Refused('бег (movement_speed) у страниц связки разный — разбег в петле не общий')
    order = {s['key']: n for n, s in enumerate(stances)}
    ordered = []
    for key in sorted(loops, key=lambda k: (order[loops[k]['stance']], k)):
        lp = dict(loops[key])
        lp['hits'] = [a['key'] for a in union if a['key'] in lp['hits']]
        lp['attach'] = [list(x) for x in first['attach'].get(lp['stance'], [])]
        ordered.append(lp)
    skin, weapons = first['gear']
    signs = {}
    for event, clip in sorted((e, c) for e, c in plays_of(game.files, game.mv[first['vid']]) if c):
        signs.setdefault(clip, []).append(event)
    more = {}                                     # новые поля — только у связок, где они есть: прежние не переснимать
    if rules.get('size'):
        sizes = {float(game.mv[v].get('ModelSizeMultiplier') or 100) / 100.0 for v in vids}
        if len(sizes) > 1:
            raise Refused('рост (ModelSizeMultiplier) у страниц связки разный: %s' % ', '.join('%.2f' % x for x in sorted(sizes)))
        more['size'] = sizes.pop()
    holds = holds_of(rules)
    if holds:
        more['holds'] = holds
    if rules.get('walk'):
        more['walk'] = walk_of(rules)
    if rules.get('cloth'):
        more['cloth'] = int(rules['cloth'])
    if rules.get('top'):
        more['top'] = float(rules['top'])
        if not 0.5 <= more['top'] <= Y_TOP:
            raise Refused('правило: верх поз в кадре (top) — от 0.5 до %s, а не %s' % (Y_TOP, rules['top']))
    late = {k: float(v['after']) for k, v in fixes.items() if v.get('after')}
    if late:
        more['late'] = late
    return {'name': name, 'pages': list(pages), 'vids': vids, 'variety': game.mv[first['vid']], 'stances': stances,
            'loops': ordered, 'silent_keys': sorted(silent), 'refused': refused, 'attacks': union,
            'act_text': first['text'], 'skin': skin, 'weapons': [list(x) for x in weapons], 'charge': charge,
            'parts': {k: list(v) for k, v in (rules.get('parts') or {}).items()},
            'marks': {k: list(v['events']) for k, v in fixes.items() if v.get('events')},
            'share': rules.get('share', SHARE), 'zones': rules.get('zones') or {}, 'trail': trail_look(rules), 'signs': signs,
            'ribbons': bool(rules.get('effects')) and not rules.get('trail'), **more}      # следы рисуют эффекты по их файлам, а не съёмка


def holds_of(rules):
    """Места ударов из effects.places, которые обязан видеть кадр (hold — радиус на полу): [[x, y, радиус]] от босса, вперёд — −y."""
    places = (rules.get('effects') or {}).get('places') or {}
    return [[float(x[0]), float(x[1]), float(p['hold'])] for _n, p in sorted(places.items()) if p.get('hold') for x in p['at']]


def trail_look(rules):
    """Вид следов связки из правила: trail {mask — текстура следа из .trl игры (вдоль — возраст куска, поперёк — ширина
    ленты), power — степень (Alpha Power материала), color — цвет 0…1, strength — непрозрачность}; нет поля — общий
    светлый след (ворона)."""
    t = rules.get('trail')
    if t is None:
        return None
    unknown = set(t) - {'mask', 'power', 'color', 'strength', 'why'}
    if unknown or not t.get('mask') or len(t.get('color') or ()) != 3:
        raise Refused('правило: trail — нужны mask и color из трёх чисел%s' % (
            ', а поля %s неизвестны' % ', '.join(sorted(unknown)) if unknown else ''))
    return {'mask': t['mask'], 'power': float(t.get('power', 1.0)), 'color': [float(x) for x in t['color']],
            'strength': float(t.get('strength', 0.75))}


def trail_of(plan, body, loop):
    """Вид следов этой петли: правило связки, если в её анимациях есть следы, иначе None."""
    if not plan.get('trail'):
        return None
    clips = [c for c, _r in loop['seq'] if c != UNDER]
    return plan['trail'] if any(e.get('type') == 'TrailsEffectEventType' for c in clips for e in body.events(c)) else None


# ---------- события анимаций тела (.ao)

def ao_events(text):
    """События анимаций файла .ao: {анимация: [событие JSON игры]} — все списки animations = '[…]' по порядку файла."""
    out = {}
    for m in re.finditer(r"animations\s*=\s*'(\[.*?\])'", text, re.S):
        try:
            arr = json.loads(m.group(1))
        except ValueError:
            continue
        for a in arr:
            if not isinstance(a, dict) or not a.get('name'):
                continue
            for e in a.get('events') or []:
                if isinstance(e, dict) and isinstance(e.get('bone_groups'), list):        # одно событие на несколько групп костей
                    out.setdefault(a['name'], []).extend(dict({k: v for k, v in e.items() if k != 'bone_groups'}, bone_group=g) for g in e['bone_groups'])
                elif isinstance(e, dict):
                    out.setdefault(a['name'], []).append(e)
            out.setdefault(a['name'], [])
    return out


def bone_groups(text):
    """Группы костей тела: {имя: [кости]} — «bone_group = "<имя> true|false <кости>"» (следы взмахов идут по ним)."""
    return {g: names.split() for g, names in re.findall(r'bone_group = "(\S+) (?:true|false) ([^"]+)"', text)}


def skin_groups(files, ao):
    """Группы костей, записанные в самой сетке тела (.sm, блок BoneGroups): {имя: [кости]}. События эффектов называют и их, хотя в .ao
    таких нет: у Раздутого омерзения там ни головы, ни лап."""
    out = {}
    for path in [p for text in ao_chain(files, ao) for p in re.findall(r'^\s*skin\s*=\s*"([^"]+\.sm)"', text, re.M)]:
        rows = files.text(path).splitlines()
        first = next((i for i, r in enumerate(rows) if re.fullmatch(r'BoneGroups \d+\s*', r)), None)
        for row in rows[first + 1:first + 1 + int(rows[first].split()[1])] if first is not None else ():
            name, *bones = re.findall(r'"([^"]+)"', row)
            out.setdefault(name, bones)
    return out


def ao_chain(files, path, seen=None):
    """Тексты .ao от дальнего предка до самого файла (extends): события, отрезки и группы костей предка — тоже его."""
    seen = set() if seen is None else seen
    if path.lower() in seen:
        return []
    seen.add(path.lower())
    try:
        text = files.text(path)
    except KeyError:
        return []
    out = []
    for base in re.findall(r'^\s*extends\s+"([^"]+)"', re.sub(r"'\[.*?\]'", "''", text, flags=re.S), re.M):
        if base.lower() not in ('metadata/parent', 'metadata/fmtparent', 'nothing'):
            out += ao_chain(files, base if base.lower().endswith('.ao') else base + '.ao', seen)
    return out + [text]


def ao_views(text):
    """Отрезки анимаций .ao (view_of): {имя: (анимация, с, по | None — мс, {типы событий, которых у отрезка нет})}."""
    out = {}
    flat = re.sub(r"'\[.*?\]'", "''", text, flags=re.S)
    for m in re.finditer(r'view_of\s*=\s*"([^"]+)"((?:\s*view_(?!of\b)\w+\s*=\s*(?:"[^"]*"|[^\s"]+))*)', flat):
        props = {}
        for k, v in re.findall(r'view_(\w+)\s*=\s*("[^"]*"|[^\s"]+)', m.group(2)):
            props.setdefault(k, []).append(v.strip('"'))
        if props.get('name'):
            out[props['name'][0]] = (m.group(1), float((props.get('begin') or [0])[0]),
                                     float(props['end'][0]) if props.get('end') else None,
                                     {x if x.endswith('Type') else x + 'Type' for x in props.get('exclude_event') or []})
    return out


def ao_melee(text):
    """Окна урона ударов в упор (melee_data → damage_patterns → key_frames): {анимация: [(начало, конец) — доли её
    длины]}. Урон идёт от первого ключа (область ещё пустая) до последнего (вся)."""
    out = {}
    for m in re.finditer(r"animations\s*=\s*'(\[.*?\])'", text, re.S):
        try:
            arr = json.loads(m.group(1))
        except ValueError:
            continue
        for a in arr:
            for p in ((a.get('melee_data') or {}).get('damage_patterns') or []) if isinstance(a, dict) else []:
                if p.get('key_frames'):
                    out.setdefault(a.get('name'), []).append((float(p['key_frames'][0][0]), float(p['key_frames'][-1][0])))
    return out


class Body:
    """Анимации тела связки с тем, что наследует его .ao: события, окна урона, группы костей и отрезки — view_of игры и
    parts правила ({имя: [анимация или отрезок, с, по | null] — секунды}). Имя в цепочке петли — анимация скелета,
    отрезок или «_under»."""

    def __init__(self, files, ao, parts=None):
        self.raw, self.melee, self.groups, self.views = {}, {}, {}, {}
        for text in ao_chain(files, ao):
            for clip, evs in ao_events(text).items():
                have = self.raw.setdefault(clip, [])
                have += [e for e in evs if e not in have] if have else evs
            for clip, w in ao_melee(text).items():
                have = self.melee.setdefault(clip, [])
                have += [x for x in w if x not in have]
            self.groups.update(bone_groups(text))
            for name, (clip, t0, t1, skip) in ao_views(text).items():
                self.views[name] = (clip, t0 * FPS / 1000.0, None if t1 is None else t1 * FPS / 1000.0, skip)
        self.parts = {}
        for name, (clip, t0, t1) in (parts or {}).items():
            base, shift, end, skip = self.views.get(clip) or (clip, 0.0, None, set())
            self.views[name] = (base, shift + (t0 or 0.0) * FPS, end if t1 is None else shift + t1 * FPS, skip)
            self.parts[name] = [clip, t0, t1]

    def span(self, clip):
        """Имя -> (анимация скелета, с кадра, по кадр | None — до конца)."""
        return self.views[clip][:3] if clip in self.views else (clip, 0.0, None)

    def names(self, seq):
        """Имена цепочки и анимации скелета, из которых они взяты (для отпечатка .ao)."""
        clips = {c for c, _r in seq if c != UNDER}
        return clips | {self.span(c)[0] for c in clips}

    def events(self, clip):
        """События имени, время — от его начала, с: у отрезка — события его анимации в его окне (без исключённых типов)
        и свои."""
        if clip not in self.views:
            return self.raw.get(clip, [])
        base, a, b, skip = self.views[clip]
        lo, hi = a / FPS, float('inf') if b is None else b / FPS
        out = []
        for e in self.raw.get(base, []):
            t = float(e.get('time', 0.0))
            if e.get('type') in skip or not lo <= t < hi:
                continue
            e = dict(e, time=t - lo)
            if 'end_time' in e:
                e['end_time'] = min(float(e['end_time']), hi) - lo
            out.append(e)
        return out + [e for e in self.raw.get(clip, []) if e.get('type') not in skip]

    def windows(self, clip, full):
        """Мгновения попадания ударов в упор от начала имени, с: середина окна урона, но не позже WINDOW от его начала.
        full — длина анимации скелета в кадрах."""
        base, a, b = self.span(clip)
        ts = [t0 * full / FPS + min((t1 - t0) * full / FPS / 2, WINDOW) for t0, t1 in self.melee.get(base, [])]
        return [round(t - a / FPS, 3) for t in ts if a / FPS <= t and (b is None or t < b / FPS)]


def is_hit(name):
    return name in HIT_NAMES or name.startswith('geotrigger')


def frame_list(lengths, seq):
    """[(анимация, время в кадрах)] подряд для цепочки [(анимация, повторы)]; у одиночной петли последний кадр не
    повторяет первый, у цепочки последняя анимация доигрывает свой последний кадр."""
    out = []
    for n, (clip, rep) in enumerate(seq):
        last = n == len(seq) - 1
        for _r in range(rep):
            stop = lengths[clip] + (1 if (last and len(seq) > 1) else 0)
            out += [(clip, float(t)) for t in range(0, int(stop))]
    return out


def hit_moments(seq, lengths, events, windows=None, names=None):
    """Моменты попадания от начала петли, с: события попадания каждой анимации цепочки (в её длине), ближе 0,15 с —
    одно; по три знака. windows — {анимация: [мгновения окон урона]}: окно, у которого рядом (ближе 0,15 с) есть
    событие попадания, — оно же. names — считать попаданиями только события с этими именами (поправка правила)."""
    out, at = [], 0
    for n, (clip, rep) in enumerate(seq):
        last = n == len(seq) - 1
        for _r in range(rep):
            k = lengths[clip] + (1 if (last and len(seq) > 1) else 0)
            mine = []
            for e in events.get(clip, []):
                t = round(float(e.get('time', 0.0)), 3)
                name = e.get('name') or ''
                if (name in names if names else is_hit(name)) and t * FPS < k:
                    mine.append(t)
            mine += [t for t in (() if names else (windows or {}).get(clip, []))
                     if t * FPS < k and all(abs(t - x) >= HIT_MERGE for x in mine)]
            out += [at / FPS + t for t in mine]
            at += k
    merged = []
    for t in sorted(out):
        if not merged or t - merged[-1] >= HIT_MERGE - 0.002:      # игра ставит события и ровно через 0,15 с
            merged.append(t)
    return [round(t, 3) for t in merged]


class Motion:
    """Перемещение тела в петле: записи MoveEventType анимаций, разбег (скорость бега на анимацию), наскок (отрыв и
    касание), рост общей стойки и подкоп (dives — [(с, по)] петли, когда тела нет над полом: ставит выгрузка)."""

    def __init__(self, events, charge=None, height=0.0):
        self.moves = {}
        self.leaps = {}
        for clip, evs in events.items():
            for e in evs:
                if e.get('type') == 'MoveEventType' and e.get('position'):
                    t0 = float(e['time'])
                    self.moves.setdefault(clip, []).append((t0, float(e.get('end_time', t0)),
                                                            np.array(e['position'], dtype=np.float64)))
            names = {}
            for e in evs:
                if e.get('name') in ('leave_ground', 'hit_ground'):
                    names[e['name']] = round(float(e['time']), 3)
            if 'leave_ground' in names and 'hit_ground' in names and names['hit_ground'] > names['leave_ground']:
                self.leaps[clip] = (names['leave_ground'], names['hit_ground'])
        self.charge = charge or {}
        self.height = height
        self.dives = []

    def root_at(self, seg, T):
        """Сдвиг тела (оси Blender) в мгновение T петли: записи перемещения — линейно по своему окну; бег разбега — со
        скоростью charge; наскок — LEAP_SHARE роста между отрывом и касанием; подкоп — столько же, пока тела не видно
        (плавно). Вперёд — −y игры (туда смотрит модель)."""
        off = np.zeros(3)
        ends = [s for s, _c in seg[1:]] + [float('inf')]
        for (s0, clip), s1 in zip(seg, ends):
            for t0, t1, pos in self.moves.get(clip, []):
                a, b = s0 + t0, s0 + t1
                k = 1.0 if T >= b else 0.0 if T <= a else (T - a) / max(b - a, 1e-6)
                off += pos * k
            if clip in self.charge and T > s0:
                off += np.array([0.0, -1.0, 0.0]) * self.charge[clip] * (min(T, s1) - s0)
            span = self.leaps.get(clip)
            if span and self.height > 0:
                a, b = s0 + span[0], s0 + span[1]
                k = 1.0 if T >= b else 0.0 if T <= a else (T - a) / (b - a)
                off += np.array([0.0, -1.0, 0.0]) * LEAP_SHARE * self.height * k
        for a, b in self.dives:
            k = 1.0 if T >= b else 0.0 if T <= a else (T - a) / (b - a)
            off += np.array([0.0, -1.0, 0.0]) * LEAP_SHARE * self.height * (k * k * (3 - 2 * k))
        return off * [1, -1, -1]


# ---------- связки страниц (bundles.json)

def model_tree(reader, ao, seen=None, depth=0, skin_sm=None):
    """Из чего собирается модель .ao (без поз): сетки (у тела с бронёй — сетка брони) и их материалы с цветными
    текстурами, подмены материалов частей, части, которые не рисуются (.ao прячет, сценарий не показывает), навесные
    вещи (их модели — так же), неподвижная сетка. Имени самого .ao здесь нет: он только обёртка, и одну модель босса
    акта и босса карт игра держит в двух таких файлах; по имени названа лишь вещь без сетки — свет, частицы (thing)."""
    seen = set() if seen is None else seen
    if ao.lower() in seen:
        return {'loop': True}
    seen.add(ao.lower())
    info = reader.ao_info(ao)
    drawn = [skin_sm] if skin_sm else info['skins']
    attach = []
    for bone, obj in info['attach']:
        attach.append([bone, model_tree(reader, obj, seen, depth + 1) if obj.lower().endswith('.ao') else obj])
    out = {'skins': [sm_tree(reader, sm) for sm in drawn], 'fixed': info['fixed'],
           'shape_mats': {k: [m, reader.colour_texture(m)] for k, m in sorted(info['shape_mats'].items())},
           'hidden': {sm: sorted(reader.hidden_of(info, sm, depth)) for sm in drawn}, 'attach': attach}
    if not drawn and not info['fixed'] and not attach:
        out['thing'] = ao.lower()
    return out


def sm_tree(reader, sm):
    try:
        smd_path, mats, _box = reader.sm_info(sm)
    except (KeyError, AttributeError):
        return {'sm': sm, 'missing': True}
    return {'sm': sm, 'smd': smd_path, 'mats': [[m, n, reader.colour_texture(m), reader.material_kind(m)] for m, n in mats]}


def combat_stance(files, variety):
    """Стойка в бою, как её берут картинки боссов: Idle общего блока первого файла действий разновидности, где она
    есть, — {idle, subs (держимые вещи и их анимации), append (добавочный слой)} или None."""
    for act in variety.get('ACTFiles') or []:
        try:
            idle, subs, add = boss_pics.act_idle(files.text(act))
        except KeyError:
            continue
        if idle:
            return {'idle': idle, 'subs': sorted(subs.items()), 'append': add}
    return None


def variety_look(game, vid):
    """Вид разновидности — то, из чего рисуется её модель (как у картинок боссов): модель (с бронёй и частями, которые
    сценарий показывает), материалы, оружие и навешенные части, масштаб и стойка в бою — у болотных ведьм «битвы
    карг» (Эльвара, Игнация) она phase2_idle_01, а не idle_01: модель та же, вид другой. -> словарь (для вида связки)."""
    v = game.mv[vid]
    reader = boss_model.Reader(game.files)
    ao = (v.get('AOFiles') or [None])[0]
    reader.shows = reader.script_shows([x for x in [v.get('BaseMonsterTypeIndex') or v.get('Id')]
                                        + list(v.get('InheritsFrom') or []) if x])
    return {'model': model_tree(reader, ao, skin_sm=armour_of(game, v)) if ao else None, 'skeleton': skeleton_of(reader, ao),
            'weapons': [[bone, model_tree(reader, obj, depth=1) if obj.lower().endswith('.ao') else obj]
                        for bone, obj in weapons_of(game, v)],
            'scale': v.get('ModelSizeMultiplier'), 'stance': combat_stance(game.files, v)}


def skeleton_of(reader, ao):
    return (reader.ao_info(ao).get('skeleton') or '').lower() if ao else ''


def motions(files, aos, clips):
    """Отпечаток того, что у моделей aos показывают анимации clips: события (без их номеров и без звука), окна урона,
    отрезки и кости следов."""
    out = []
    for ao in aos:
        body = Body(files, ao)
        for clip in sorted(clips):
            events = [{k: v for k, v in e.items() if k != 'id'} for e in body.events(clip) if e.get('type') not in SKIP_EVENT_TYPES]
            out.append([clip, list(body.span(clip)), sorted(canon(e) for e in events), body.melee.get(body.span(clip)[0]) or [],
                        {g: body.groups.get(g) for g in sorted({e.get('bone_group') or '' for e in events})}])
    return sha(canon(out))


def hit_clips(game, slug):
    """Анимации петель страницы (стойка одна, без правила связки)."""
    attacks, out = [a for a in game.calc[slug]['attacks'] if not a.get('scene')], set()      # удары помощников — у другого тела
    for vid in dict.fromkeys(a['monster'] for a in attacks):
        if (game.mv.get(vid) or {}).get('AOFiles'):
            loops = plan_variety(game, vid, [a for a in attacks if a['monster'] == vid], stances_of({}), {})[0]
            out |= {c for lp in loops.values() for c, _r in lp['seq'] if c != UNDER}
    return out


def same_model(game, group):
    """Страницы одного вида {слаг: модели} -> [такие же группы]: файлов .ao у вида несколько — вместе остаются те, у кого
    анимации ударов показывают одно и то же (у Аурелиана нет красной метки, которая есть у Бенедикта: петли разные)."""
    if len(set(group.values())) < 2:
        return [group]
    clips, own, out = set(), [], {}
    for slug in group:
        try:
            clips |= hit_clips(game, slug)
        except (Refused, KeyError):
            own.append(slug)                      # ударов не разобрать — и сравнивать нечего
    prints = {aos: motions(game.files, aos, clips) for aos in set(group.values())}
    for slug, aos in group.items():
        out.setdefault((prints[aos], aos if slug in own else ''), {})[slug] = aos
    return list(out.values())


def bundles(game, log=None, before=None):
    """Связки всех страниц боссов сайта (формат договора): {"game", "models": {связка: {ao, look, pages[, kin]}},
    "pages": {слаг: связка}} и страницы без модели. Связка — страницы с одним видом (variety_look: модель, материалы,
    навешенные части, масштаб, стойка в бою) и одними движениями ударов (same_model); удары связку не делят (договор,
    поправка ведущей 2026-12-20: у Графа Жеонора акта и карт ударов 24 и 25 — одна связка). look — первые 12 знаков
    SHA-256 вида. Имя — по файлу модели первой страницы (основа имени, при совпадении — с папкой; вторая связка той же
    модели — «-2»), а у связки из прежнего набора (before — страницы его bundles.json) — прежнее: по имени названы правило,
    папка роликов и адрес на сервере. Порядок страниц — кампания по актам, карты, вершинные; внутри — по слагу. kin — связки с тем же
    скелетом и ровно теми же ударами, но другим видом (Гориан — Пожиратель и Анундр): снимают и выпускают их вместе,
    на сайте они — версии друг друга. Удары статуй и другой обстановки боя (by_scene) не сравниваются: они у арены, не у босса."""
    looks, kinds = {}, {}
    groups, no_model = {}, []
    reader = boss_model.Reader(game.files)
    for slug, b in game.calc.items():
        if not b.get('page'):
            continue
        aos, vids = [], []
        for m in dict.fromkeys(a['monster'] for a in b['attacks']):
            row = game.mv.get(m)
            files = (row or {}).get('AOFiles') or []
            if files:
                vids.append(m)
                if files[0] not in aos:
                    aos.append(files[0])
        if not aos:
            no_model.append(slug)
            continue
        descr = []
        for vid in vids:
            if vid not in looks:
                looks[vid] = canon(variety_look(game, vid))
            if looks[vid] not in descr:
                descr.append(looks[vid])
        look = sha(canon(sorted(descr)))[:12]
        groups.setdefault(look, {})[slug] = tuple(sorted(aos))
        kinds[slug] = canon([sorted({skeleton_of(reader, ao) for ao in aos}), sorted({a['key'] for a in b['attacks'] if not by_scene(a)})])
    found = [(look, g) for look, group in groups.items() for g in same_model(game, group)]
    models, pages = name_groups(found, {s: b.get('section') for s, b in game.calc.items()}, before)
    kin_of(models, pages, kinds)
    return {'game': game.version, 'models': models, 'pages': pages}, no_model


def by_scene(attack):
    """Удар целиком наносит обстановка боя (scene расчёта: статуи зала испытания), а не босс: у него же на другой арене такого удара нет."""
    return bool(attack.get('scene')) and set(attack['scene']) >= set(attack.get('pieces') or ())


def kin_of(models, pages, kinds):
    """Вписать kin — родственные связки: у их страниц одно и то же kinds (скелет и набор ударов). Порядок — как у связок."""
    kin = {}
    for slug, name in pages.items():
        kin.setdefault(kinds[slug], set()).add(name)
    for names in kin.values():
        for name in names if len(names) > 1 else ():
            models[name]['kin'] = [n for n in models if n != name and (n in names or n in models[name].get('kin', ()))]


def pages_before(set_dir):
    """{слаг: связка} прежнего набора: bundles.json папки версии, а в новой версии — самой поздней из прежних; нет — {}."""
    olds = sorted((p for p in set_dir.parent.glob('*/bundles.json') if p.parent != set_dir),
                  key=lambda p: [int(x) for x in re.findall(r'\d+', p.parent.name)], reverse=True)
    path = next((p for p in [set_dir / 'bundles.json'] + olds if p.is_file()), None)
    return json.loads(path.read_text(encoding='utf-8')).get('pages') or {} if path else {}


def name_groups(groups, sections, before=None):
    """[(вид, {слаг: модели} по порядку расчёта)] -> (связки {имя: {ao, look, pages}}, {слаг: имя}). Имя — основа файла
    модели первой страницы строчными (знаки — «-»); основа есть у двух разных моделей — с папкой модели; несколько
    моделей у страницы — через «+»; вторая связка той же модели — «-2» (по первому слагу связки). Связка, страница которой
    есть в прежнем наборе (before — {слаг: связка}), имени не меняет, какая бы страница ни стала первой: новые страницы
    1.0.1 встали раньше прежних и переименовали бы шесть связок; разошлась на две — прежнее у той, где первая из прежних
    страниц. Страницы — по SECTIONS, внутри по слагу; ao — модели страниц в том же порядке."""
    stems = {}
    for key in {aos for _look, group in groups for aos in group.values()}:
        for ao in key:
            s = Path(ao).stem.lower()
            stems[s] = stems.get(s, 0) + 1

    def name(ao):
        p = Path(ao)
        stem = re.sub(r'[^a-z0-9]+', '-', p.stem.lower()).strip('-')
        return stem if stems[p.stem.lower()] == 1 else re.sub(r'[^a-z0-9]+', '-', p.parent.name.lower()) + '-' + stem

    order = {s: i for i, s in enumerate(SECTIONS)}
    models, pages, before = {}, {}, before or {}
    place = lambda s: (order.get(sections.get(s), 99), s)      # noqa: E731
    found = [(look, group, sorted(group, key=place)) for look, group in sorted(groups, key=lambda g: next(iter(g[1])))]
    kept = {}                                                   # прежнее имя -> первая из его страниц
    for s in sorted((s for _look, group, _slugs in found for s in group if s in before), key=place):
        kept.setdefault(before[s], s)
    for look, group, slugs in found:
        model = next((before[s] for s in slugs if s in before and kept[before[s]] == s), None)
        base, n = '+'.join(name(ao) for ao in group[slugs[0]]), 2
        if model is None:
            model = base
            while model in models or model in kept:
                model = '%s-%d' % (base, n)
                n += 1
        models[model] = {'ao': list(dict.fromkeys(ao for s in slugs for ao in group[s])), 'look': look, 'pages': slugs}
        for s in slugs:
            pages[s] = model
    return models, pages


# ---------- выгрузка петли

def reader_for(game, plan, shared, files=None):
    rec = Recorder(files or game.files, shared)
    rd = Reader(rec, cache=shared.setdefault('sk', {}))
    v = plan['variety']
    rd.shows = rd.script_shows([x for x in [v.get('BaseMonsterTypeIndex') or v.get('Id')]
                                + list(v.get('InheritsFrom') or []) if x])
    return rec, rd


def extras(plan, loop):
    return [tuple(x) for x in plan['weapons']] + [tuple(x) for x in loop['attach']]


def lengths_of(rd, skeleton, seq, body=None):
    """Длина каждого звена цепочки в кадрах: анимация — её последний ключ, отрезок (body) — его часть, «_under» — SINK и
    HIDE; анимации нет в скелете — Refused."""
    if body is not None:
        full = lengths_of(rd, skeleton, [[body.span(c)[0], r] for c, r in seq if c != UNDER])
        out = {}
        for clip, _r in seq:
            if clip == UNDER:
                out[clip] = int(round((SINK + HIDE) * FPS))
                continue
            base, a, b = body.span(clip)
            out[clip] = int(round(min(full[base] if b is None else b, full[base]) - a))
            if out[clip] < 1:
                raise Refused('отрезок %s пустой: %s с кадра %.1f, а кадров %d' % (clip, base, a, full[base]))
        return out
    sk0 = rd.skeleton(skeleton)
    names = {x['name']: x for x in sk0['anims']}
    out = {}
    for clip, _r in seq:
        if clip not in names:
            raise Refused('анимации %s нет в скелете %s' % (clip, skeleton))
        sk = rd.skeleton(skeleton, clip)
        keys = [float(k[:, 0].max()) for tr in sk['tracks'].values() for k in tr if k is not None]
        if not keys:
            raise Refused('у анимации %s нет ключей' % clip)
        out[clip] = int(round(max(keys)))
    return out


def body_of(files, plan):
    return Body(files, plan['variety']['AOFiles'][0], plan.get('parts'))


def stance_height(game, plan, shared):
    """Рост общей стойки над полом — мера наскока и подкопа."""
    lo, hi = stance_box(game, plan, shared)
    return hi if sunk(lo, hi) else hi - lo


def sunk(lo, hi):
    """Стоит ли босс в земле: общая стойка уходит ниже пола больше чем на долю SUNK её роста."""
    return hi > 0 and lo < -SUNK * (hi - lo)


def stance_box(game, plan, shared):
    """Низ и верх общей стойки (Idle общего блока, без вещей стоек): 0,5-я и 99,5-я доли высот вершин."""
    acts = parse_act(plan['act_text'])
    idle = ((acts.get('Idle') or {}).get('common') or (None, None))[0]
    if not idle:
        return 0.0, 0.0
    _rec, rd = reader_for(game, plan, shared)
    ao = plan['variety']['AOFiles'][0]
    with smooth_keys(shared.setdefault('smd', {})):
        parts = rd.parts_of(ao, idle.split(',')[0].strip(), 0.0, skin_sm=plan['skin'],
                            extra=[tuple(x) for x in plan['weapons']])
    if not parts:
        return 0.0, 0.0
    pos = np.concatenate([p['pos'][np.unique(p['faces'])] for p in parts]) * [1, -1, -1] * plan.get('size', 1.0)
    return float(np.percentile(pos[:, 2], 0.5)), float(np.percentile(pos[:, 2], 99.5))


def loop_plan(plan, loop, height, trail=None, effects=None):
    """Разбор петли для отпечатка: всё, что решает её вид, кроме файлов игры. effects — эффекты удара (boss_fx.facts)."""
    clips = {c for c, _r in loop['seq']}
    acts = parse_act(plan['act_text'])
    run = (acts.get('Charge') or {})
    runs = {r[0].split(',')[0].strip() for r in run.values()}
    out = {'recipe': RECIPE, 'side': SIDE, 'fps': FPS, 'pitch': PITCH, 'yaw': YAW, 'light': LIGHT,
           'options': list(OPTIONS), 'stance': loop['stance'], 'act': loop['act'], 'seq': loop['seq'],
           'attach': loop['attach'], 'skin': plan['skin'], 'weapons': plan['weapons'],
           'charge': round(plan['charge'], 3) if clips & runs else None,
           'height': round(height, 1), 'leap': LEAP_SHARE}
    parts = {c: plan['parts'][c] for c in sorted(clips) if c in (plan.get('parts') or {})}
    if parts:                                     # новые поля — только у петель, где они есть: прежние не переснимать
        out.update(parts=parts, close=CLOSE)
    if clips & walks_of(acts):
        out['walk'] = walk_speed(plan)
    if plan.get('size'):
        out['size'] = plan['size']
    if plan.get('cloth'):
        out['cloth'] = plan['cloth']
    if UNDER in clips:
        out['under'] = [SINK, HIDE]
    signs = {c: plan['signs'][c] for c in sorted(clips) if c in (plan.get('signs') or {})}
    if signs:
        out['signs'] = signs
    if trail:
        out['trail'] = trail
    if effects:
        out['effects'] = effects
    return out


def ast_print(rec, path, used):
    """Отпечаток скелета для петли: его кости и данные взятых петлёй анимаций (у вещи без анимаций — их список)."""
    cache = rec.shared.setdefault('ast', {})
    if path not in cache:
        data = rec.shared['raw'].get(path)
        if data is None:
            data = rec.files.get(path)
        r, al, base = boss_model.ast_directory(data)
        parts = {'bones': sha(bytes(data[:r['end']])), 'anims': {}}
        if al:
            u = rec.files.oodle.unbundle(data[base:])
            for a in al:
                parts['anims'][a['name']] = sha(u[a['off']:a['off'] + a['size']])
        cache[path] = parts
    parts = cache[path]
    body = {'bones': parts['bones'], 'anims': {n: parts['anims'].get(n) for n in sorted(used)}}
    if not used:
        body['names'] = sorted(parts['anims'])
    return sha(canon(body))


def ao_print(rec, path, clips):
    """Отпечаток .ao для петли: файл без встроенных списков событий и события её анимаций."""
    cache = rec.shared.setdefault('ao', {})
    if path not in cache:
        data = rec.shared['raw'].get(path)
        if data is None:
            data = rec.files.get(path)
        if data[:2] == b'\xff\xfe':
            text = data[2:].decode('utf-16-le')
        elif len(data) > 1 and data[1] == 0:
            text = data.decode('utf-16-le')
        else:
            text = data.decode('utf-8-sig')
        cache[path] = (sha(re.sub(r"'\[.*?\]'", "''", text, flags=re.S)), ao_events(text))
    model, events = cache[path]
    return sha(canon({'model': model, 'events': {c: events.get(c, []) for c in sorted(clips)}}))


def prints_of(rec, rd, loop, body):
    """{путь: отпечаток} файлов игры, прочитанных петлёй."""
    clips = body.names(loop['seq'])
    out = {}
    for path, digest in sorted(rec.read.items()):
        low = path.lower()
        if low.endswith('.ast'):
            out[path] = ast_print(rec, path, rd.used.get(path, set()))
        elif low.endswith('.ao'):
            out[path] = ao_print(rec, path, clips)
        else:
            out[path] = digest
    return out


def probe(game, plan, loop, shared, files=None):
    """Отпечаток петли без выгрузки кадров: те же файлы, что читает выгрузка (модель в первом кадре каждой анимации
    цепочки, скелет с её анимациями, текстуры частей). -> ({путь: отпечаток}, части первого кадра, заметки разбора,
    моменты попадания — moments_of: в снимок они не входят и считаются заново при каждом запуске)."""
    rec, rd = reader_for(game, plan, shared, files)
    ao = plan['variety']['AOFiles'][0]
    body = body_of(rec, plan)
    with smooth_keys(shared.setdefault('smd', {})):
        info = rd.ao_info(ao)
        lengths = lengths_of(rd, info['skeleton'], loop['seq'], body)
        first = None
        for clip, _r in loop['seq']:
            if clip == UNDER:
                continue
            base, a, _b = body.span(clip)
            parts = rd.parts_of(ao, base, a, skin_sm=plan['skin'], extra=extras(plan, loop))
            first = first or parts
            for tex in dict.fromkeys(p['texture'] for p in parts):
                rec.touch_image(tex)
        if trail_of(plan, body, loop):
            rec.touch_image(plan['trail']['mask'])
        marks = moments_of(rd, info['skeleton'], plan, loop, lengths, body)
    return prints_of(rec, rd, loop, body), first, list(rd.notes), marks


def moments_of(rd, skeleton, plan, loop, lengths, body):
    """Моменты попадания петли: {'hits': [с], 'by_hit': {ключ удара: [с]} — у ударов, которым правило назвало события}."""
    clips = [c for c, _r in loop['seq'] if c != UNDER]
    events = {c: body.events(c) for c in clips}
    full = lengths_of(rd, skeleton, [[body.span(c)[0], 1] for c in clips])
    windows = {c: body.windows(c, full[body.span(c)[0]]) for c in clips} if loop.get('melee') else {}
    out = {'hits': hit_moments(loop['seq'], lengths, events, windows)}
    by_hit = {h: hit_moments(loop['seq'], lengths, events, None, plan['marks'][h]) for h in loop['hits']
              if h in (plan.get('marks') or {})}
    for h, late in (plan.get('late') or {}).items():
        by_hit.update({h: [round(t + late, 3) for t in by_hit[h]]} if h in by_hit else {})
        if by_hit.get(h) and by_hit[h][-1] * FPS >= len(frame_list(lengths, loop['seq'])):
            raise Refused('правило: удар %s достаёт на %.2f с, а петля уже кончилась' % (h, by_hit[h][-1]))
    return dict(out, by_hit=by_hit) if by_hit else out


def mask_at(mask, across, age):
    """Непрозрачность следа по его текстуре: across — поперёк ленты, age — возраст куска, оба 0…1 (между точками — по
    прямой)."""
    h, w = mask.shape
    y, x = min(max(across, 0.0), 1.0) * (h - 1), min(max(age, 0.0), 1.0) * (w - 1)
    y0, x0 = min(int(y), h - 2), min(int(x), w - 2)
    fy, fx = y - y0, x - x0
    top = mask[y0, x0] * (1 - fx) + mask[y0, x0 + 1] * fx
    low = mask[y0 + 1, x0] * (1 - fx) + mask[y0 + 1, x0 + 1] * fx
    return float(top * (1 - fy) + low * fy)


def trails_geometry(rd, skeleton, frames, lengths, trails, groups, motion, body, look=None, mask=None, size=1.0):
    """Ленты следов: для каждого кадра петли — куски следа за последние TRAIL_SEG с по точкам костей группы (оси
    Blender), прозрачность по возрасту (кривая color_a дуги игры) и к краям ленты; с look (trail_of) — по текстуре
    следа mask. -> вершины, альфа, четырёхугольники и смещения по кадрам."""
    seg = [(n / FPS, clip) for n, (clip, t) in enumerate(frames) if t == 0.0]
    items = []
    for s0, clip in seg:
        for ts, te, grp in trails.get(clip, []):
            bones = groups.get(grp) or []
            if len(bones) >= 2:
                items.append((s0 + ts, s0 + te, clip, s0, bones))
    samples = []
    for st, en, clip, s0, bones in items:
        base_clip, shift, _end = body.span(clip)
        sk = rd.skeleton(skeleton, base_clip)
        names = [b['name'] for b in sk['bones']]
        idx = [names.index(b) for b in bones if b in names]
        pts = []
        n = int(round((en - st) * FPS * TRAIL_SUB)) + 1
        for k in range(n):
            tt = st + k / (FPS * TRAIL_SUB)
            W = boss_model.world(sk, shift + min((tt - s0) * FPS, lengths[clip]))
            poly = np.array([W[i][3, :3] for i in idx]) * [size, -size, -size] + motion.root_at(seg, tt)
            seglen = np.r_[0, np.cumsum(np.linalg.norm(np.diff(poly, axis=0), axis=1))]
            u = np.linspace(0, seglen[-1], TRAIL_FINE if look else TRAIL_ACROSS)
            pts.append((tt, np.stack([np.interp(u, seglen, poly[:, c]) for c in range(3)], 1)))
        samples.append(pts)
    V, A, Fq, voff, foff = [], [], [], [0], [0]
    nv = 0
    for i in range(len(frames)):
        T = i / FPS
        for pts in samples:
            vis = [(tt, p) for tt, p in pts if T - TRAIL_SEG <= tt <= T]
            if len(vis) < 2:
                continue
            k = len(vis[0][1])
            base = nv
            for tt, p in vis:
                a = float(np.interp((T - tt) / TRAIL_SEG, *TRAIL_ALPHA))
                for j in range(k):
                    V.append(p[j])
                    A.append(look['strength'] * mask_at(mask, j / (k - 1), (T - tt) / TRAIL_SEG) if look else
                             0.75 * a * np.sin(np.pi * j / (k - 1)) ** 1.5)
                    nv += 1
            for r in range(len(vis) - 1):
                for j in range(k - 1):
                    q = base + r * k + j
                    Fq.append((q, q + 1, q + 1 + k, q + k))
        voff.append(nv)
        foff.append(len(Fq))
    return (np.array(V, dtype=np.float32).reshape(-1, 3), np.array(A, dtype=np.float32),
            np.array(Fq, dtype=np.int64).reshape(-1, 4), np.array(voff), np.array(foff))


def under_floor(pos, height, in_ground):
    """Что петле делать с полом: (cut — то, что ниже пола, не видно; hidden — по кадрам, над полом нет ничего).
    cut — босс стоит в земле (in_ground) или петля уходит под пол глубже DIVE его роста."""
    lo, hi = pos[..., 2].min(1), pos[..., 2].max(1)
    cut = bool(in_ground or (height > 0 and float(lo.min()) < -DIVE * height))
    return cut, (hi <= 0) if cut else np.zeros(len(pos), bool)


def dives_of(hidden):
    """Промежутки [(первый, последний кадр)], когда тела не видно посреди петли: было, пропало и снова вышло."""
    out, start = [], None
    for i, h in enumerate(hidden):
        if h and start is None:
            start = i
        if not h and start is not None:
            if start > 0 and i - start > 1:
                out.append((start, i - 1))
            start = None
    return out


def seen_frames(pos, cut):
    """Два кадра для проверки фигуры: первый и средний; у петли, где тело уходит под пол, — первый и ближайший к середине
    из тех, где над полом больше половины того, что бывает видно."""
    mid = len(pos) // 2
    if not cut:
        return [0, mid]
    share = (pos[..., 2] > 0).mean(1)
    good = np.flatnonzero(share >= share.max() / 2)
    return [int(good[0]), int(good[np.argmin(abs(good - mid))])]


def plays_of(files, variety):
    """Объекты, которые монстр ставит по событиям анимаций (его .ot): {(событие, анимация | None): [объект]}."""
    out, seen = {}, set()

    def up(path):
        if path.lower() in seen:
            return
        seen.add(path.lower())
        try:
            text = files.text(path + '.ot')
        except KeyError:
            return
        for base in re.findall(r'^\s*extends\s+"([^"]+)"', text, re.M):
            up(base)
        for name, what in re.findall(r'on_event_(\w+)\s*=\s*\{([^{}]*)\}', text):
            event, _x, clip = name.partition('_for_')
            for obj in re.findall(r"PlayEffect\(\s*'([^']+)'", what):
                out.setdefault((event, clip or None), []).append(obj)
    if variety.get('BaseMonsterTypeIndex'):
        up(variety['BaseMonsterTypeIndex'])
    return out


def arrive(dives, signs):
    """Подкопы, которые кончаются раньше выхода: знак на земле (объект по событию анимации) стоит там, откуда тело выйдет, —
    к нему оно уже доехало. dives — [(с, по)], signs — мгновения знаков."""
    return [(a, min([s for s in signs if a + 0.2 < s < b] or [b])) for a, b in dives]


def signs_of(plan, seg, body):
    """Мгновения петли, когда монстр ставит на землю объект по событию анимации (plan signs)."""
    signs = plan.get('signs') or {}
    return [s0 + float(e.get('time') or 0.0) for s0, clip in seg if clip != UNDER for e in body.events(clip)
            if e.get('name') in signs.get(body.span(clip)[0], ())]


def closed(sk, a, end, n, to=None, start=0.0):
    """Скелет с ещё n ключами в дорожках его анимации, со времени AFTER: последние n кадров отрезка a…end, кость за
    костью переходящие в движение перед его началом, — отрезок становится петлёй без скачка. to, start — скелет с другой
    анимацией и её кадр: петля начинается с них."""
    tracks, to, a = {}, to or sk, a if to is None else start
    for i, tr in sk['tracks'].items():
        new = []
        for keys, goal, size in zip(tr, to['tracks'].get(i) or (None,) * 3, (3, 4, 3)):         # масштаб, поворот, смещение
            if keys is None or goal is None:
                new.append(keys)
                continue
            rows = []
            for j in range(n):
                w = (j + 1) / (n + 1)
                w = w * w * (3 - 2 * w)
                x, y = smooth(keys, end - n + j, size), smooth(goal, max(a - n + j, 0.0), size)
                if size == 4 and float(x @ y) < 0:
                    y = -y
                v = x * (1 - w) + y * w
                rows.append(np.r_[AFTER + j, v / np.linalg.norm(v) if size == 4 else v])
            new.append(np.concatenate([keys[:, :1 + size], np.array(rows, dtype=np.float32)]))
        tracks[i] = tuple(new)
    return dict(sk, tracks=tracks)


def turn_of(rd, skeleton, loop, lengths, body):
    """Петля кончается отрезком правила — его последние кадры переходят в её начало: (скелет с ключами перехода, анимация
    отрезка, сколько кадров) или (None, None, 0). Отрезок сам себе петля — переход короткий, CLOSE; хвост цепочки (босс в покое
    после удара) — две трети хвоста: в игре он успел бы уплыть, а петле надо вернуться."""
    seq = loop['seq']
    if seq[-1][0] not in body.parts:
        return None, None, 0
    name, a, _b = body.span(seq[-1][0])
    if len(seq) == 1 and seq[0][1] == 1:
        n = lengths[seq[0][0]]
        turn = min(CLOSE, n // 3)
        return closed(rd.skeleton(skeleton, name), a, a + n, turn), name, turn
    n = lengths[seq[-1][0]] + 1
    turn = n * 2 // 3
    first, start, _e = body.span(seq[0][0])
    return closed(rd.skeleton(skeleton, name), a, a + n, turn, rd.skeleton(skeleton, first), start), name, turn


def export(game, plan, loop, folder, shared, height, log=print, in_ground=False):
    """Кадры петли -> <folder>/anim.npz и tex<N>.png для boss_clips_blend.py. -> {frames, lengths, notes, parts — части
    первого кадра, prints, travel, trails, pulse, marks, cut}. in_ground — общая стойка босса стоит в земле. Не собрать
    честно — Refused."""
    folder.mkdir(parents=True, exist_ok=True)
    rec, rd = reader_for(game, plan, shared)
    ao = plan['variety']['AOFiles'][0]
    body = body_of(rec, plan)
    groups = body.groups
    clips = [c for c, _r in loop['seq'] if c != UNDER]
    events = {c: body.events(c) for c in clips}
    acts = parse_act(plan['act_text'])
    runs = {r[0].split(',')[0].strip() for r in (acts.get('Charge') or {}).values()}
    walks = walks_of(acts)
    motion = Motion({c: events.get(c, []) for c in clips},
                    {c: plan['charge'] if c in runs else walk_speed(plan) for c in clips if c in runs or c in walks}, height)
    trails = {}
    for c in () if plan.get('ribbons') else clips:
        for e in events.get(c, []):
            if e.get('type') == 'TrailsEffectEventType':
                t0 = float(e['time'])
                trails.setdefault(c, []).append((t0, float(e.get('end_time', t0 + 0.2)), e.get('bone_group') or ''))
    with smooth_keys(shared.setdefault('smd', {})):
        info = rd.ao_info(ao)
        lengths = lengths_of(rd, info['skeleton'], loop['seq'], body)
        marks = moments_of(rd, info['skeleton'], plan, loop, lengths, body)
        frames = frame_list(lengths, loop['seq'])
        if len(frames) < MIN_LEN * FPS:
            raise Refused('петля короче %.1f с (%d кадров)' % (MIN_LEN, len(frames)))
        base = maps = None
        P, U, F, M, texs, hung = [], [], [], [], [], []
        rd.cloths = [] if plan.get('cloth') else None

        def pose(clip, t, n=-1):
            name, a, _b = body.span(clip)
            at = AFTER + n - (len(frames) - turn) if turn and n >= len(frames) - turn else a + t
            return rd.parts_of(ao, name, at, skin_sm=plan['skin'], extra=extras(plan, loop))

        back, name, turn = turn_of(rd, info['skeleton'], loop, lengths, body)      # отрезок правила: столько последних кадров — переход в начало
        if turn:
            rd.put(info['skeleton'], name, back)  # дорожки с переходом — только этой выгрузке

        def points(parts):
            return np.concatenate([p['pos'][u] for p, u in zip(parts, maps)]) * [1, -1, -1] * plan.get('size', 1.0)
        before = None
        for n, (clip, t) in enumerate(frames):
            if clip == UNDER:                     # уходит вниз с той позы, на которой кончилась прошлая анимация
                if t == 0:
                    held = points(pose(before, float(lengths[before])))
                    depth = float(held[:, 2].max()) * 1.05 + 1.0
                k = min((t + 1) / (SINK * FPS), 1.0)
                P.append(held - [0.0, 0.0, depth * k * k])
                continue
            before = clip
            parts = pose(clip, t, n)
            if rd.cloths is not None:
                hung.append(rd.cloths)
                rd.cloths = []
            if base is None:
                base, maps, off = parts, [], 0
                for p in parts:
                    key = (p['texture'], p.get('cutout', False))
                    if key not in texs:
                        texs.append(key)
                    used = np.unique(p['faces'])
                    remap = -np.ones(len(p['pos']), dtype=np.int64)
                    remap[used] = np.arange(len(used)) + off
                    maps.append(used)
                    U.append(p['uv'][used])
                    F.append(remap[p['faces']])
                    M.append(np.full(len(p['faces']), texs.index(key)))
                    off += len(used)
                if not parts:
                    raise Refused('у модели нет частей с цветной текстурой')
            elif len(parts) != len(base) or any(len(a['faces']) != len(b['faces']) for a, b in zip(parts, base)):
                raise Refused('части модели меняются по ходу петли (%s, кадр %.0f)' % (clip, t))
            P.append(points(parts))
        seg = [(n / FPS, clip) for n, (clip, t) in enumerate(frames) if t == 0.0]
        cut, hidden = under_floor(np.stack(P), height, in_ground)
        motion.dives = arrive([(i / FPS, (j + 1) / FPS) for i, j in dives_of(hidden)], signs_of(plan, seg, body))
        root = np.array([motion.root_at(seg, n / FPS) for n in range(len(frames))])
        if len(hung) == len(frames) and boss_sway.same(hung):
            wave(P, hung, base, maps, root, motion.root_at(seg, len(frames) / FPS), plan.get('size', 1.0))
        rd.cloths = None
        pos = np.stack([p + r for p, r in zip(P, root)]).astype(np.float32)
        names = []
        for i, (tex, _c) in enumerate(texs):
            try:
                im = rec.image(tex)
            except (KeyError, NotImplementedError, OSError, ValueError):
                raise Refused('текстура не прочиталась: %s' % tex) from None
            boss_model.colour_of(im, tex, base).save(folder / ('tex%d.png' % i))
            names.append('tex%d.png' % i)
        look = trail_of(plan, body, loop)
        mask = np.asarray(rec.image(look['mask']).convert('L'), dtype=np.float64) / 255.0 if look else None
        tv, ta, tf, tv_off, tf_off = trails_geometry(rd, info['skeleton'], frames, lengths, trails, groups, motion, body,
                                                     look, mask ** look['power'] if look else None, plan.get('size', 1.0))
    # метка «нельзя заблокировать» (unblockable.epk): с какого мгновения петли идёт красная пульсация по краям тела
    pulse = []
    for s0, clip in seg:
        for e in events.get(clip, []):
            if 'unblockable' in (e.get('filename') or '').lower():
                pulse.append(s0 + round(float(e['time']), 3))
    np.savez(folder / 'anim.npz', frames=pos, uv=np.concatenate(U) * [1, -1], faces=np.concatenate(F),
             mats=np.concatenate(M), textures=np.array(names), cutout=np.array([cc for _t, cc in texs]),
             pulse=np.array(sorted(pulse), dtype=np.float64), fps=np.array(FPS),
             tv=tv, ta=ta, tf=tf, tv_off=tv_off, tf_off=tf_off, root=root.astype(np.float32),
             cut=np.array(cut), look=np.array(seen_frames(np.stack(P), cut)),
             **({'tcol': np.array(look['color'])} if look else {}))
    travel = float(np.linalg.norm(root[-1])) if len(root) else 0.0
    log('  %s: %d frames %s, travel %.0f, trails %d quads, pulse %s%s' % (
        loop['key'], len(frames), loop['seq'], travel, len(tf), ', '.join('%.2f' % x for x in sorted(pulse)) or '-',
        ', cut at the floor, hidden %s' % (['%.2f-%.2f' % x for x in motion.dives] or '-') if cut else ''))
    return {'frames': len(frames), 'lengths': lengths, 'notes': list(rd.notes), 'parts': base,
            'prints': prints_of(rec, rd, loop, body), 'travel': travel, 'trails': int(len(tf)), 'pulse': sorted(pulse),
            'marks': marks, 'events': events, 'cut': cut}


def wave(P, hung, base, maps, root, lap, size):
    """Ткань навесных вещей в движении (boss_sway): её вершины в кадрах P — на новых местах. hung — вещи с тканью по кадрам,
    base и maps — части первого кадра и их вершины в общем ряду, root и lap — ход босса по кадрам и за круг в осях Blender."""
    ends = np.cumsum([0] + [len(m) for m in maps])
    axes = np.array([1.0, -1.0, -1.0])
    for i in range(len(hung[0])):
        rows = [row[i] for row in hung]
        slots = [k for k, p in enumerate(base) if any(p is q for q in rows[0]['parts'])]
        for n, pos in enumerate(boss_sway.drape(rows, root * axes / size, lap * axes / size, FPS)):
            for k in slots:
                P[n][ends[k]:ends[k + 1]] = pos[maps[k]] * axes * size


def verdict(notes, parts, loop):
    """Причина не ставить петлю (правила, не имена) или None — заметки разбора первого кадра и части модели."""
    away = boss_pics.stray(parts or [])
    if away:
        return 'часть модели встала в стороне от тела: %s' % away
    mine = {obj.lower() for _b, obj in loop.get('attach') or []}
    for note in notes:
        kind = note[0]
        if kind == 'anim-not-read':
            return 'поза не прочиталась (%s)' % note[2]
        if kind == 'bind-pose' and note[2] == 0:
            return 'у скелета нет анимации — поза сборки, а не из игры'
        if kind in ('fly-off', 'bone-index'):
            return 'поза не легла на сетку (%s) — %s' % ('вершины улетели' if kind == 'fly-off' else 'номер кости вне скелета',
                                                     str(note[1]).rsplit('/', 1)[-1])
        if kind == 'attach-failed':
            return 'часть модели не собралась: %s' % str(note[1]).rsplit('/', 1)[-1]
        if kind == 'attach-bone-unknown' and str(note[1]).lower() in mine:
            return 'вещь стойки не навесилась: нет кости %s' % note[2]
        if kind == 'no-mesh' and note[1] in (loop.get('ao'),):
            return 'у модели нет сетки'
    return None


def figure_check(folder):
    """Снимки одной фигуры (check-0.png, check-1.png Blender'а): причина «пустая / тёмная» или None, и яркость."""
    from PIL import Image
    lums = []
    for n in (0, 1):
        p = folder / ('check-%d.png' % n)
        if not p.is_file():
            return 'нет снимка фигуры для проверки', 0.0
        px = np.asarray(Image.open(p).convert('RGBA')).astype(np.float64)
        seen = px[:, :, 3] > 128
        if (px[:, :, 3] > 10).sum() < 20 or not seen.any():
            return 'фигура пустая (кадр %d)' % n, 0.0
        lums.append(float((0.2126 * px[:, :, 0] + 0.7152 * px[:, :, 1] + 0.0722 * px[:, :, 2])[seen].mean() / 255))
    lum = min(lums)
    if lum < DARK:
        return 'фигура тёмная (яркость %.2f)' % lum, lum
    return None, lum


# ---------- камера связки

def camera_axes(pitch=PITCH, yaw=YAW):
    p, a = math.radians(pitch), math.radians(yaw)
    back = np.array([math.sin(a) * math.cos(p), -math.cos(a) * math.cos(p), math.sin(p)])     # от цели к камере
    fwd = -back
    right = np.cross(fwd, [0.0, 0.0, 1.0])
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    return back, fwd, right, up


def zones_of(plan, body):
    """Места ударов на полу, которые камера связки держит в кадре: вспышка шире оружия, что ударило в землю. Поле zones
    правила: {анимация: {имя события или файл объекта: радиус}}, и места с hold (holds_of) -> [круг на полу, 48×3, в осях кадров от
    места монстра]."""
    out, a, size = [], np.arange(48) * 2 * math.pi / 48, plan.get('size', 1.0)
    for clip, spots in sorted(plan['zones'].items()):
        for name, radius in sorted(spots.items()):
            at = [e.get('position') or e.get('offset') for e in body.raw.get(clip, [])
                  if name in (e.get('name'), str(e.get('ao_type') or '').rsplit('/', 1)[-1])]
            at = [p for p in at if p]
            if not at:
                raise Refused('правило: в кадре держат место «%s» анимации %s, а его в игре нет' % (name, clip))
            out += [np.stack([p[0] * size + radius * np.cos(a), -(p[1] * size + radius * np.sin(a)), np.zeros(48)], 1) for p in at]
    return out + [np.stack([x + r * np.cos(a), -(y + r * np.sin(a)), np.zeros(48)], 1) for x, y, r in plan.get('holds') or []]


def ref_poses(anim_paths):
    """Образец камеры: каждый REF_STEP-й кадр каждой петли без перемещения тела, каждая REF_VERTS-я вершина; у петель,
    где то, что под полом, не видно, — только вершины над полом (их меньше REF_SEEN — кадр не в счёт)."""
    poses = []
    for path in anim_paths:
        d = np.load(path)
        f, root = d['frames'], d['root']
        cut = 'cut' in d.files and bool(d['cut'])
        for n in range(0, len(f), REF_STEP):
            p = (f[n] - root[n])[::REF_VERTS]
            if cut:
                p = p[p[:, 2] > 0]
                if len(p) < REF_SEEN:
                    continue
            poses.append(p)
    return poses


def fit_camera(poses, pitch=PITCH, yaw=YAW, share=SHARE, top=Y_TOP, near=0.0):
    """Камера связки по образцу (позы — кадры всех ударов): перспектива на самом снимке; по сторонам — 3-я и 97-я доля
    рамок поз, сверху — 97-я, снизу — целиком (ноги на полу); поля X_IN / Y_TOP / Y_BOT. Камера сдвигается и отходит,
    пока рамка не встанет в поля. share — другая доля вместо 97 (поле share правила: 100 — в поля встаёт каждый кадр
    целиком, с кончиками лап); top — верх поз в полукадре вместо Y_TOP (поле top правила: дуги взмахов поднимаются
    выше тела, а камера считает по телу); near — ближе этого камера не подходит (у помощника масштаб тот же, что у босса).
    -> {look, dist, size}."""
    back, fwd, right, up = camera_axes(pitch, yaw)
    pts = [p[::2].astype(np.float64) for p in poses]
    lo = np.min([np.percentile(f, 0.5, axis=0) for f in pts], axis=0)
    hi = np.max([np.percentile(f, 99.5, axis=0) for f in pts], axis=0)
    look = (lo + hi) / 2
    size = float(np.max(hi - lo))
    dist = size * 2.0
    tip_x, tip_y = (0.5, 0.1) if share < 100 else (0.0, 0.0)      # сколько процентов точек позы не в счёт: кончики
    edge = 100 - share

    def extents(look, dist):
        cam = look + back * dist
        xs, ys = [], []
        for f in pts:
            d = f - cam
            z = d @ fwd
            x, y = (d @ right) / z / HALF, (d @ up) / z / HALF
            xs.append((np.percentile(x, tip_x), np.percentile(x, 100 - tip_x)))
            ys.append((np.percentile(y, tip_y), np.percentile(y, 100 - tip_y)))
        xs, ys = np.array(xs), np.array(ys)
        return np.percentile(xs[:, 0], edge), np.percentile(xs[:, 1], share), ys[:, 0].min(), np.percentile(ys[:, 1], share)

    for _ in range(8):
        x0, x1, y0, y1 = extents(look, dist)
        look = look + right * ((x0 + x1) / 2) * HALF * dist + up * ((y0 + y1) / 2 - (top - Y_BOT) / 2) * HALF * dist
        k = max((x1 - x0) / (2 * X_IN), (y1 - y0) / (top + Y_BOT))
        dist = max(dist * k, near)
    return {'look': [float(x) for x in look], 'dist': float(dist), 'size': size}


def camera_moved(old, new, tol=CAMERA_TOL):
    """Камера сдвинулась заметно: цель или отстояние — больше чем на tol от размера кадра."""
    if not old:
        return True
    size = max(float(old['size']), 1e-6)
    shift = float(np.linalg.norm(np.array(old['look']) - np.array(new['look'])))
    return shift > tol * size or abs(float(old['dist']) - float(new['dist'])) > tol * size \
        or abs(float(old['size']) - float(new['size'])) > tol * size


# ---------- снимок и ролик

def anim_stamp(path):
    """Отпечаток содержимого anim.npz (массивы по именам): сам файл — zip со временем записи, его байты каждый раз другие."""
    h = hashlib.sha256()
    with np.load(path) as d:
        for k in sorted(d.files):
            a = d[k]
            h.update(('%s %s %s|' % (k, a.dtype.str, a.shape)).encode())
            h.update(np.ascontiguousarray(a).tobytes())
    return h.hexdigest()


def frames_stamp(folder, camera_path):
    """Отпечаток снимка: сценарий съёмки, камера, поза каждого кадра и картинки тела. Другой — кадры в папке не от него."""
    with np.load(Path(folder, 'anim.npz')) as d:
        skins = [Path(folder, str(n)) for n in d['textures']] if 'textures' in d.files else []
    return sha((HERE / 'boss_clips_blend.py').read_bytes() + Path(camera_path).read_bytes()
               + anim_stamp(Path(folder, 'anim.npz')).encode() + b''.join(p.read_bytes() for p in skins))


def render(folder, frames_dir, total, camera_path, blender=boss_pics.BLENDER, log=print, check=True, stop=None):
    """Кадры петли Blender'ом по CHUNK за запуск; перед каждым запуском — идёт ли игра (потоки). Продолжение после
    обрыва: отпечаток снимка (сценарий съёмки, камера и anim.npz) тот же, что у кадров в папке, — готовые куски не
    переснимаются."""
    t0 = time.time()
    total = total if stop is None else min(total, stop)
    stamp = frames_stamp(folder, camera_path)
    mark = Path(frames_dir) / 'stamp.txt'
    if not mark.is_file() or mark.read_text(encoding='utf-8') != stamp:
        if Path(frames_dir).is_dir():
            shutil.rmtree(frames_dir)
        Path(frames_dir).mkdir(parents=True)
        for n in (0, 1):
            Path(folder, 'check-%d.png' % n).unlink(missing_ok=True)
        mark.write_text(stamp, encoding='utf-8')
    for start in range(0, total, CHUNK):
        end = min(start + CHUNK, total)
        if all((Path(frames_dir) / ('f%04d.png' % i)).is_file() for i in range(start, end)) and (
                not (check and start == 0) or Path(folder, 'check-1.png').is_file()):
            log('    frames %d-%d: already there' % (start, end - 1))
            continue
        threads = THREADS_GAME if game_running() else THREADS_FREE
        args = [str(blender), '-b', '--factory-startup', '-t', str(threads), '-P', str(HERE / 'boss_clips_blend.py'),
                '--', str(folder), str(frames_dir), repr(LIGHT), str(SIDE), str(start), str(min(start + CHUNK, total)),
                str(threads), repr(PITCH), str(camera_path), ','.join(sorted(OPTIONS))]
        if check and start == 0:
            args.append('check')
        r = subprocess.run(args, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=3600)
        if r.returncode != 0 or 'RENDERED' not in r.stdout:
            raise RuntimeError('blender: ' + (r.stderr or r.stdout)[-800:])
        log('    frames %d-%d: %d threads' % (start, min(start + CHUNK, total) - 1, threads))
    log('    rendered in %.0f s' % (time.time() - t0))


def background(side=SIDE):
    """Фон рамки, как его рисует браузер: основа BG + голубое свечение от центра к прозрачному на 80 % радиуса
    (radial-gradient(closest-side, …)) — numpy float side×side×3."""
    y, x = np.mgrid[0:side, 0:side] + 0.5
    r = np.hypot(x - side / 2, y - side / 2) / (side / 2)
    a = np.clip(1 - r / GLOW[2], 0, 1)[..., None] * GLOW[1]
    return np.array(BG, float) * (1 - a) + np.array(GLOW[0], float) * a


def encode(frames_dir, bg_png, out_base, threads, log=print):
    """Ролики петли: AV1 и H.264 (фон впечатан, yuv420p, без звука, +faststart) -> {кодек: путь}."""
    out = {}
    for codec, args in (('av1', AV1 + ['-svtav1-params', '%s:lp=%d' % (AV1_MORE, threads)]), ('h264', H264 + ['-threads', str(threads)])):
        target = Path('%s.%s.mp4' % (out_base, codec))
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-framerate', str(FPS), '-loop', '1', '-i', str(bg_png),
                        '-framerate', str(FPS), '-i', str(frames_dir / 'f%04d.png'), '-filter_complex',
                        '[0][1]overlay=shortest=1:format=rgb,' + COLOR, '-r', str(FPS)] + args
                       + ['-an', '-movflags', '+faststart', str(target)], check=True)
        out[codec] = target
    return out


def probe_video(path):
    """Ролик глазами ffprobe: {codec, w, h, pix, frames, audio} или None (нет ffprobe)."""
    try:
        r = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-show_entries',
                            'stream=codec_type,codec_name,width,height,pix_fmt,nb_read_frames', '-of', 'json', str(path)],
                           capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode:
        return None
    streams = json.loads(r.stdout).get('streams') or []
    v = next((s for s in streams if s.get('codec_type') == 'video'), {})
    return {'codec': v.get('codec_name'), 'w': v.get('width'), 'h': v.get('height'), 'pix': v.get('pix_fmt'),
            'frames': int(v.get('nb_read_frames') or 0), 'audio': any(s.get('codec_type') == 'audio' for s in streams)}


def still(frame_png, bg, target):
    """Кадр удара без своего движения: кадр петли на фоне рамки, webp q90."""
    from PIL import Image
    fr = np.asarray(Image.open(frame_png).convert('RGBA'), float)
    a = fr[..., 3:4] / 255.0
    img = fr[..., :3] * a + bg * (1 - a)
    Image.fromarray(np.round(img).astype(np.uint8)).transpose(Image.Transpose.FLIP_LEFT_RIGHT).save(target, quality=90)      # как MIRROR


# ---------- удары без своего движения, index.json

def words(piece):
    """Слова Id части строчными (по большим буквам и цифрам), без ничего не называющих."""
    return {x.lower() for x in re.findall(r'[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+', piece)} - GENERIC_WORDS


def silent_links(plan, events, fixes=None):
    """Удар без своего движения -> запись index.json: по названию — часть удара, в имени анимации или в событиях петли
    которого есть слово Id его частей (слова стоек правила не в счёт), если такой удар один; иначе — приём выбирает
    сервер. fixes — ручные поправки правила {ключ: {part_of} | {reason: server}}."""
    fixes = fixes or {}
    skip = {s['word'].lower() for s in plan['stances'] if s.get('word')}
    by_key = {a['key']: a for a in plan['attacks']}
    out = {}
    for key in plan['silent_keys']:
        fix = fixes.get(key)
        if fix:
            out[key] = dict(fix)
            continue
        ws = set()
        for p in by_key[key]['pieces']:
            ws |= words(p)
        ws -= skip
        owners = []
        for lp in plan['loops']:
            for clip, _r in lp['seq']:
                names = set(clip.lower().replace('_', ' ').split())
                names |= {(e.get('name') or e.get('type') or '').lower() for e in events.get(clip, [])
                          if e.get('type') not in SKIP_EVENT_TYPES}
                if ws & names:
                    for h in lp['hits']:
                        if h not in owners:
                            owners.append(h)
        out[key] = {'part_of': owners[0]} if len(owners) == 1 else {'reason': 'server'}
    return out


def index_of(game, plan, loops_done, links, stills, rules):
    """index.json связки (договор, формат 1) или (None, причина): каждый ключ удара — ровно одна запись."""
    acc = rules.get('accepted')
    if not acc:
        return None, 'связку автор ещё не принял (accepted в правиле) — index.json не пишется'
    cast = [plan, *(plan.get('helpers') or {}).values()]
    names = {s['key']: s.get('names') or {} for part in cast for s in part['stances']}
    hits, used = {}, set()
    order = {k: n for n, k in enumerate(names)}
    bare = [s['key'] for s in plan['stances'] if not s.get('names')] if len(plan['stances']) == 1 else []     # стойка одна и без имени —
    for part in cast:                                                                                         # под ней и петли помощников
        for lp in part['loops']:
            rec = loops_done.get(lp['key'])
            if not rec:
                continue
            stance = lp['stance'] if names[lp['stance']] else (bare or [lp['stance']])[0]
            used.add(stance)
            for h in lp['hits']:
                hits.setdefault(h, {'loops': []})['loops'].append(
                    {'stance': stance, 'file': lp['key'], 'len': rec['len'],
                     'hits': (rec.get('by_hit') or {}).get(h, rec['hits'])})
    for v in hits.values():
        v['loops'].sort(key=lambda x: order[x['stance']])
    for key, link in links.items():
        if key in hits:                           # один удар двух помощников: у второго движение есть
            continue
        if link.get('part_of') and link['part_of'] in hits and stills.get(key):
            hits[key] = {'silent': {'reason': 'name', 'part_of': link['part_of'], 'still': stills[key]}}
        else:
            hits[key] = {'silent': {'reason': 'server'}}
    keys = sorted({a['key'] for part in cast for a in part['attacks']})
    missing = [k for k in keys if k not in hits]
    if missing:
        return None, 'у ударов %s не осталось ни одной петли — index.json не пишется' % ', '.join(missing)
    used = sorted(used, key=lambda k: order[k])
    lacking = [k for k in used if set(LANGS) - set(names[k]) and (names[k] or len(used) > 1)]
    if lacking:
        return None, 'у стоек %s нет имён на всех 10 языках' % ', '.join(lacking)
    return {
        'format': FORMAT, 'game': game.version, 'bundle': plan['name'], 'pages': plan['pages'],
        'accepted': {'date': acc['date'], 'game': acc['game']},
        'frame': {'side': SIDE, 'bg': '#%02x%02x%02x' % BG, 'glow': {'rgb': list(GLOW[0]), 'alpha': GLOW[1], 'to': GLOW[2]}},
        'files': dict(FILES),
        'stances': [{'key': k, 'names': {lang: names[k].get(lang, '') for lang in LANGS}} for k in used],
        'hits': {k: hits[k] for k in keys},
    }, None


# ---------- пересборка: прежний набор

def base_manifest(set_root, version, name):
    """Набор, с которым сверяться: manifest.json этой версии игры, иначе — самой поздней прежней. -> (манифест, папка
    связки) или ({}, None)."""
    here = Path(set_root) / version / name / 'manifest.json'
    if here.is_file():
        return json.loads(here.read_text(encoding='utf-8')), here.parent
    older = []
    for p in Path(set_root).glob('*/%s/manifest.json' % name):
        v = p.parent.parent.name
        if version_key(v) < version_key(version):
            older.append((version_key(v), p))
    if older:
        p = max(older)[1]
        return json.loads(p.read_text(encoding='utf-8')), p.parent
    return {}, None


def shelf(base, was, done, stills):
    """Версия, в папке которой ролики и кадры связки уже лежат на сервере, или None. base и was — manifest.json и index.json прежнего
    набора (нет index.json — его не выкладывали), done и stills — нынешние. После патча у нетронутой связки меняется только номер
    версии: те же файлы остаются на прежнем месте, выкладывать надо одни переснятые. Другой хоть один файл — вся связка в своей папке."""
    if not was:
        return None
    loops, frames = base.get('loops') or {}, base.get('stills') or {}
    same = all((loops.get(k) or {}).get(c) == rec[c] for k, rec in done.items() for c in FILES) and all(
        (frames.get(n) or {}).get('sha') == rec['sha'] for n, rec in stills.items())
    return was.get('folder') or was['game'] if same else None


def fresh_folder(rules, version):
    """Папка на сервере, которую называет правило (folder), или None. Нужна, когда ролики сняли заново, а версия игры та же: прежние
    остаются на месте — их просят страницы, выложенные раньше, и сутки помнят браузеры, — а новые ложатся в папку
    <версия игры>.<день замены ГГГГММДД>. Названная для прежней версии не в счёт: снятое после патча и так в новой папке."""
    named = rules.get('folder')
    if named is None:
        return None
    if not re.fullmatch(r'\d+(?:\.\d+)+\.20\d{6}', str(named)):
        raise Refused('правило: folder — <версия игры>.<день замены ГГГГММДД>, а не %s' % named)
    return named if named.rsplit('.', 1)[0] == version else None


def same_loop(base, key, entry, folder):
    """Петля в прежнем наборе та же: разбор и отпечатки файлов игры совпали, оба ролика на месте и те же байты."""
    old = (base.get('loops') or {}).get(key)
    if not old or folder is None or old.get('plan') != entry['plan'] or old.get('inputs') != entry['inputs']:
        return False
    if old.get('ground', GROUND) != GROUND or old.get('fx') != entry.get('fx'):
        return False
    for codec, pat in FILES.items():
        p = folder / pat.format(file=key)
        if not p.is_file() or sha(p.read_bytes()) != old.get(codec):
            return False
    return True


def changed_inputs(base, key, entry):
    """Чем петля разошлась с прежним набором: 'разбор', пути файлов игры (новые, другие, пропавшие)."""
    old = (base.get('loops') or {}).get(key) or {}
    if not old:
        return ['нет в наборе']
    out = []
    if old.get('plan') != entry['plan'] or old.get('ground', GROUND) != GROUND:
        out.append('разбор')
    for name in ('inputs', 'fx'):
        a, b = old.get(name) or {}, entry.get(name) or {}
        out += sorted(p for p in set(a) | set(b) if a.get(p) != b.get(p))
    return out


def prints_now(files, old):
    """Отпечатки тех же файлов игры сейчас: {путь: sha256 или None — файла больше нет}. Эффекты петли читают файлы один
    из другого, поэтому новый файл появляется в списке только вместе с переменой прежнего — хватает прежнего списка."""
    rec, out = Recorder(files), {}
    for path in old:
        try:
            if path.lower().endswith('.dds'):
                rec.dds(path)
            else:
                rec.get(path)
        except KeyError:
            pass
        out[path] = rec.read.get(path)
    return out


# ---------- связка целиком

def camera_for(plan, body, anims, boss=None):
    """Камера одного тела: по его позам из файлов anims и по местам ударов. Помощника снимают в масштабе босса — не ближе его камеры boss и с
    его клеткой пола: вещи на карточках одной страницы одного роста."""
    got = fit_camera(ref_poses(anims) + zones_of(plan, body), share=plan['share'], top=plan.get('top', Y_TOP), **({'near': boss['dist']} if boss else {}))
    return dict(got, size=boss['size']) if boss else got


class Actor:
    """Кого снимают: сам босс связки (who — None) или помощник из её правила (helpers). Тело, действия, эффекты, рост, камера и папка
    кадров у каждого свои, а ролики, index.json и manifest.json у связки общие: у петли помощника в manifest.json есть of — его имя."""

    def __init__(self, who, plan, rules, work, base):
        self.who, self.plan, self.rules, self.work = who, plan, rules, work
        was = base if who is None else dict((base.get('helpers') or {}).get(who) or {}, coding=base.get('coding'))
        self.base = dict(was, loops={k: v for k, v in (base.get('loops') or {}).items() if v.get('of') == who})
        self.camera, self.fx = self.base.get('camera'), rules.get('effects')
        self.entries, self.exported, self.keys, self.stale = {}, {}, [], []


def framing(plan):
    """Что из правила решает кадр тела, кроме его поз, — для manifest.json; обычное не пишется."""
    return {**({'share': plan['share']} if plan['share'] != SHARE else {}), **({'zones': plan['zones']} if plan['zones'] else {}),
            **({'holds': plan['holds']} if plan.get('holds') else {}), **({'top': plan['top']} if plan.get('top') else {})}


def build(game, name, models, set_root, work, args, rules_dir=RULES, log=print, files=None):
    """Связка: разбор, отпечатки, выгрузка, камера, снимок, ролики, index.json, manifest.json. -> отчёт. files — другие
    файлы игры (проверка пересборки: один файл подменён) — через них идёт всё чтение связки, иначе общий кэш отпечатков
    запомнил бы часть файлов прежними."""
    if files is not None:
        game = copy.copy(game)
        game.files = files
    rules = load_rules(name, rules_dir)
    report = {'bundle': name, 'rendered': [], 'kept': [], 'carried': [], 'refused': {}, 'stale': {}, 'index': None}
    pages = (models.get(name) or {}).get('pages') or []
    report['pages'] = pages
    base, base_dir = base_manifest(set_root, game.version, name)
    lead = base.get('lead') or (base.get('pages') or [None])[0]     # снято с босса этой страницы: новая страница связки (Иктаб
    order = sorted(pages, key=lambda s: s != lead)                  # у Повелителя Ямы) его не сменяет — принятое не переснимать
    try:
        fresh = fresh_folder(rules, game.version)
        plan = plan_bundle(game, name, order, rules)
    except (Refused, KeyError) as e:
        report['why'] = str(e)
        log('%s: no bundle — %s' % (name, e))
        return report
    out_dir, wdir, shared = Path(set_root) / game.version / name, Path(work) / name, {}
    cast = [Actor(None, plan, rules, wdir, base)] + [
        Actor(who, part, helper_rules(rules, who), wdir / who, base) for who, part in (plan.get('helpers') or {}).items()]
    if any(one.fx for one in cast):
        import boss_fx
    for one in cast:
        part, t0 = one.plan, time.time()
        for hit, piece, why in part['refused']:
            report['refused']['%s/%s' % (hit, piece)] = why
        box = stance_box(game, part, shared) if part['loops'] else (0.0, 0.0)
        one.in_ground = sunk(*box)
        one.height = box[1] if one.in_ground else box[1] - box[0]
        one.body = body_of(game.files, part)
        for lp in list(part['loops']):
            try:
                prints, _parts, _notes, marks = probe(game, part, lp, shared)
            except (Refused, KeyError, ValueError) as e:
                report['refused'][lp['key']] = str(e)
                log('  %s: refused — %s' % (lp['key'], e))
                part['loops'].remove(lp)
                continue
            look = trail_of(part, one.body, lp)
            try:
                fx = boss_fx.facts(game, part, lp, one.body, one.rules) if one.fx else None
            except KeyError as e:
                report['refused'][lp['key']] = 'правило эффектов называет то, чего нет в игре: %s' % e
                log('  %s: refused — effects: no %s in the game' % (lp['key'], e))
                part['loops'].remove(lp)
                continue
            one.entries[lp['key']] = {'plan': sha(canon(loop_plan(part, lp, one.height, look, fx))), 'inputs': prints, 'marks': marks}
            if one.fx:
                one.entries[lp['key']]['fx'] = prints_now(game.files, (one.base['loops'].get(lp['key']) or {}).get('fx') or {})
        log('%s: %d loops, %d silent; prints in %.0f s; base %s' % (
            '/'.join([name] + [one.who] * bool(one.who)), len(part['loops']), len(part['silent_keys']), time.time() - t0, base_dir or '-'))
        one.keys = [lp['key'] for lp in part['loops']]
        one.stale = [k for k in one.keys if args.force or not same_loop(one.base, k, one.entries[k], base_dir)]
        for k in one.stale:
            report['stale'][k] = changed_inputs(one.base, k, one.entries[k]) or ['нет роликов']
        for what, now, then in (('доля кадров камеры', part['share'], one.base.get('share', SHARE)),
                                ('верх поз в кадре', part.get('top', Y_TOP), one.base.get('top', Y_TOP)),
                                ('места ударов в кадре', [part['zones'], part.get('holds') or []], [one.base.get('zones') or {}, one.base.get('holds') or []]),
                                ('сжатие', CODING, one.base.get('coding'))):
            if one.base['loops'] and now != then:     # другой кадр или другое сжатие — все петли (готовые кадры в папке работы годятся)
                for k in one.keys:
                    report['stale'].setdefault(k, []).append(what)
                one.stale = list(one.keys)
    keys, stale = [k for one in cast for k in one.keys], [k for one in cast for k in one.stale]
    report['plan'] = {'loops': keys, 'silent': [k for one in cast for k in one.plan['silent_keys']]}
    if args.dry:
        log('%s: would re-shoot %d of %d: %s' % (name, len(stale), len(keys), ', '.join(stale) or '-'))
        return report
    out_dir.mkdir(parents=True, exist_ok=True)
    wdir.mkdir(parents=True, exist_ok=True)
    from PIL import Image
    bg, bg_png, was, done = background(), wdir / '_bg.png', Path(work) / 'was' / name, {}
    Image.fromarray(np.round(bg).astype(np.uint8)).save(bg_png)
    for one in cast:
        part = one.plan
        one.work.mkdir(parents=True, exist_ok=True)
        boss = cast[0].camera if one.who else None
        if one.who and one.camera and camera_moved(base.get('camera'), boss):
            one.stale = list(one.keys)
        if one.stale:
            for lp in part['loops']:
                try:
                    one.exported[lp['key']] = export(game, part, lp, one.work / lp['key'], shared, one.height, log, one.in_ground)
                except Refused as e:
                    report['refused'][lp['key']] = str(e)
                    log('  %s: refused — %s' % (lp['key'], e))
            for k, ex in one.exported.items():
                if ex['prints'] != one.entries[k]['inputs']:
                    log('  %s: WARNING files read by the export differ from the probe: %s' % (
                        k, sorted(set(ex['prints']) ^ set(one.entries[k]['inputs']))[:6]))
            new = camera_for(part, one.body, [one.work / k / 'anim.npz' for k in one.keys if k in one.exported], boss)
            if camera_moved(one.camera, new):
                if one.camera and set(one.stale) != set(one.keys):
                    log('  camera moved — every loop of the bundle is re-shot')
                one.stale = list(one.keys)
                one.camera = new
            log('  camera look %s dist %.1f size %.1f' % ([round(x, 1) for x in one.camera['look']], one.camera['dist'], one.camera['size']))
        cam_path = one.work / 'camera.json'
        cam_path.write_text(json.dumps(one.camera or {}), encoding='utf-8')
        shot = {}                                     # снятые кадры тела: {петля: яркость фигуры}
        for k in one.keys:
            lp = next(x for x in part['loops'] if x['key'] == k)
            old = one.base['loops'].get(k) or {}
            if k not in one.stale:
                if base_dir is not None and base_dir.resolve() != out_dir.resolve():
                    for pat in FILES.values():
                        shutil.copyfile(base_dir / pat.format(file=k), out_dir / pat.format(file=k))
                    report['carried'].append(k)
                else:
                    report['kept'].append(k)
                done[k] = dict({x: v for x, v in old.items() if x != 'by_hit'}, plan=one.entries[k]['plan'],
                               inputs=one.entries[k]['inputs'], **one.entries[k]['marks'])
                continue
            ex = one.exported.get(k)
            if ex is None:
                continue
            why = verdict(ex['notes'], ex['parts'], dict(lp, ao=part['variety']['AOFiles'][0]))
            if why:
                report['refused'][k] = why
                log('  %s: refused — %s' % (k, why))
                continue
            frames_dir = one.work / k / 'frames'
            log('  %s: rendering %d frames' % (k, ex['frames']))
            try:
                render(one.work / k, frames_dir, ex['frames'], cam_path, args.blender, log)
            except (RuntimeError, subprocess.TimeoutExpired, OSError) as e:
                report['refused'][k] = 'снимок не удался: %s' % str(e)[-300:]
                log('  %s: refused — %s' % (k, report['refused'][k]))
                continue
            why, lum = figure_check(one.work / k)
            if why:
                report['refused'][k] = why
                log('  %s: refused — %s' % (k, why))
                continue
            shot[k] = lum
        painted = {}
        if one.fx and shot:                              # снаряды, пыль, камни, слизь — поверх готовых кадров тела
            job = boss_fx.Job(name, order, rules, one.work, game.dat, game.calc_file, getattr(args, 'game', None), getattr(args, 'oodle', None), files, one.who)
            for k in shot:                            # петле — свои процессы: разобранные картинки прежних петель не копятся
                painted.update(boss_fx.paint(job, [k], workers=fx_workers(), log=log, plans={k: one.entries[k]['plan']}))
            report.setdefault('effects', {}).update({k: {'said': v['said'], 'skipped': v['skipped']} for k, v in painted.items()})
        for k, lum in shot.items():
            ex, old = one.exported[k], one.base['loops'].get(k) or {}
            threads = FFMPEG_GAME if game_running() else FFMPEG_FREE
            made = encode(one.work / k / (boss_fx.FRAMES if one.fx else 'frames'), bg_png, one.work / k / k, threads, log)
            bad = []
            for codec, path in made.items():
                got = probe_video(path)
                want = {'codec': {'av1': 'av1', 'h264': 'h264'}[codec], 'w': SIDE, 'h': SIDE, 'pix': 'yuv420p',
                        'frames': ex['frames'], 'audio': False}
                if got is not None and got != want:
                    bad.append('%s %s' % (codec, {x: got[x] for x in got if got[x] != want[x]}))
            if bad:
                report['refused'][k] = 'ролик не по договору: %s' % '; '.join(bad)
                log('  %s: refused — %s' % (k, report['refused'][k]))
                continue
            for codec, path in made.items():
                target = out_dir / FILES[codec].format(file=k)
                if target.is_file() and old:
                    was.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(target, was / target.name)
                shutil.copyfile(path, target)
            done[k] = {'plan': one.entries[k]['plan'], 'inputs': one.entries[k]['inputs'], 'frames': ex['frames'],
                       'len': round(ex['frames'] / FPS, 3), **ex['marks'], 'lum': round(lum, 3),
                       'travel': round(ex['travel'], 1), 'trails': ex['trails'], 'pulse': ex['pulse'],
                       'av1': sha(made['av1'].read_bytes()), 'h264': sha(made['h264'].read_bytes())}
            if ex['cut']:
                done[k]['ground'] = GROUND
            if one.fx:                                # то, что прочитано и телом, уже есть в inputs
                done[k]['fx'] = {p: s for p, s in sorted(painted[k]['files'].items()) if p not in one.entries[k]['inputs']}
            if one.who:
                done[k]['of'] = one.who
            report['rendered'].append(k)
    # удары без своего движения: по названию — кадр still из первого кадра первой петли удара, частью которого он назван
    one = cast[0]
    events = {c: one.body.events(c) for lp in plan['loops'] for c, _r in lp['seq'] if c != UNDER}
    links = silent_links(plan, events, (rules.get('fixes') or {}).get('silent'))
    links.update({k: {'reason': 'server'} for x in cast[1:] for k in x.plan['silent_keys']})
    stills, still_rec = {}, {}
    for key, link in links.items():
        parent = link.get('part_of')
        first = next((lp['key'] for lp in plan['loops'] if parent in lp['hits'] and lp['key'] in done), None)
        if not first:
            continue
        name_still = 'still-%s.webp' % first
        target = out_dir / name_still
        old = (base.get('stills') or {}).get(name_still) or {}
        prev = base_dir / name_still if base_dir is not None else None
        fresh = (first not in report['rendered'] and old.get('from') == done[first].get('h264') and prev is not None
                 and prev.is_file() and sha(prev.read_bytes()) == old.get('sha'))
        if fresh:
            if prev.resolve() != target.resolve():
                shutil.copyfile(prev, target)
        elif name_still not in still_rec:
            src_png = wdir / first / 'frames' / 'f0000.png'
            if not src_png.is_file():
                if first not in one.exported:
                    lp = next(x for x in plan['loops'] if x['key'] == first)
                    one.exported[first] = export(game, plan, lp, wdir / first, shared, one.height, log, one.in_ground)
                render(wdir / first, wdir / first / 'frames', 1, wdir / 'camera.json', args.blender, log, check=False, stop=1)
            if target.is_file():
                was.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(target, was / target.name)
            still(src_png, bg, target)
        stills[key] = name_still
        still_rec[name_still] = {'from': done[first].get('h264'), 'sha': sha(target.read_bytes())}
    report['silent'] = {k: dict(v, still=stills.get(k)) for k, v in links.items()}
    index, why = index_of(game, dict(plan, pages=list(pages)), done, links, stills, rules)
    acc = rules.get('accepted') or {}
    if index and acc.get('game') != game.version and report['rendered']:
        index, why = None, 'петли изменились после принятия на %s — нужен лист и слово автора' % acc.get('game')
    idx = out_dir / 'index.json'
    prev = base_dir / 'index.json' if base_dir is not None else None
    folder = shelf(base, json.loads(prev.read_text(encoding='utf-8')) if prev is not None and prev.is_file() else None, done, still_rec) or fresh
    if index and folder and folder != game.version:
        index['folder'] = folder
    if idx.is_file() and (report['rendered'] or not index):
        was.mkdir(parents=True, exist_ok=True)           # для листа «было / стало»
        shutil.copyfile(idx, was / 'index.json')
    if index:
        write_json(idx, index)
        report['index'] = str(idx)
    else:
        idx.unlink(missing_ok=True)
        report['index_why'] = why
        log('%s: no index.json — %s' % (name, why))
    keep = {FILES[c].format(file=k) for k in done for c in FILES} | set(still_rec) | {'index.json', 'manifest.json'}
    for p in out_dir.iterdir():
        if p.is_file() and p.name not in keep:
            was.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(was / p.name))
            log('  %s: no longer part of the bundle — moved to %s' % (p.name, was))
    stamp = getattr(game.files, 'stamp', None)
    write_json(out_dir / 'manifest.json', {
        'format': 1, 'game': game.version, 'bundle': name, 'recipe': RECIPE, 'coding': CODING, 'pages': list(pages),
        **({'lead': lead} if order != list(pages) else {}), 'game_index': stamp() if stamp else None, 'camera': one.camera, 'loops': {k: done[k] for k in keys if k in done},
        'stills': still_rec, 'refused': {k: v for k, v in report['refused'].items()},
        **framing(plan), **({'helpers': {x.who: {'camera': x.camera, **framing(x.plan)} for x in cast[1:]}} if cast[1:] else {})})
    report['loops'] = {k: {x: done[k].get(x) for x in ('frames', 'len', 'hits', 'lum', 'travel', 'trails', 'pulse')}
                       for k in keys if k in done}
    report['camera'] = one.camera
    return report


# ---------- лист на глаз

def sheet(game, name, set_dir, dst, was=None, rules_dir=RULES):
    """Лист для глаза: страница со всеми петлями связки по ударам (порядок расчёта) и стойкам, у каждой — полоса
    времени с моментами попадания, рядом — «было» (тот же ролик прежнего набора или образца), удары без своего
    движения — кадром still. dst — папка листа (для serve.py: index.html и media/)."""
    import html
    set_dir, dst = Path(set_dir), Path(dst)
    idx_path = set_dir / name / 'index.json'
    man = json.loads((set_dir / name / 'manifest.json').read_text(encoding='utf-8'))
    index = json.loads(idx_path.read_text(encoding='utf-8')) if idx_path.is_file() else None
    rules = load_rules(name, rules_dir)
    stance_names = {s['key']: (s.get('names') or {}).get('ru', s['key']) for s in stances_of(rules)}
    ru_path = ROOT / 'work' / 'site' / 'src' / 'bosses' / 'attacks.ru.json'
    ru = json.loads(ru_path.read_text(encoding='utf-8')) if ru_path.is_file() else {}
    pages = man['pages']
    attacks, seen = [], set()
    for p in pages:                          # удары связки — объединение страниц, по порядку страниц
        for a in game.calc[p]['attacks']:
            if a['key'] not in seen:
                seen.add(a['key'])
                attacks.append(a)
    was_dir = Path(was) / name if was else None
    was_index = None
    if was_dir and (was_dir / 'index.json').is_file():
        was_index = json.loads((was_dir / 'index.json').read_text(encoding='utf-8'))
    media = dst / 'media'
    if media.exists():
        shutil.rmtree(media)
    (media / 'now').mkdir(parents=True)
    (media / 'was').mkdir(parents=True)
    for p in (set_dir / name).iterdir():
        if p.suffix in ('.mp4', '.webp'):
            shutil.copyfile(p, media / 'now' / p.name)
    if was_dir and was_dir.is_dir():
        for p in was_dir.iterdir():
            if p.suffix in ('.mp4', '.webp'):
                shutil.copyfile(p, media / 'was' / p.name)

    def video(folder, file):
        return ('<video muted playsinline loop autoplay data-file="%s">'
                '<source src="media/%s/%s.av1.mp4" type=\'video/mp4; codecs="av01.0.05M.08"\'>'
                '<source src="media/%s/%s.h264.mp4" type=\'video/mp4; codecs="avc1.640020"\'></video>'
                % (file, folder, file, folder, file))

    def bar(length, hits):
        marks = ''.join('<i style="left:%.2f%%"></i>' % (100 * h / length) for h in hits)
        return '<div class="bar">%s</div>' % marks

    def sec(x):
        return ('%.3f' % x).rstrip('0').rstrip('.').replace('.', ',')

    rows = []
    hits = (index or {}).get('hits') or {}
    loops = man['loops']
    was_hits = (was_index or {}).get('hits') or {}
    for a in attacks:
        key = a['key']
        title = html.escape(ru.get(a['name']) or a['name'])
        rec = hits.get(key)
        cells = []
        if rec is None:
            cells.append('<div class="note">нет в index.json (связка не принята или удар без петель)</div>')
        elif 'loops' in rec:
            for lp in rec['loops']:
                old = next((x for x in (was_hits.get(key) or {}).get('loops', []) if x['stance'] == lp['stance']), None)
                have_was = old and (media / 'was' / ('%s.h264.mp4' % old['file'])).is_file()
                cells.append(
                    '<div class="cell"><div class="st">%s · %s с · попадания %s</div>'
                    '<div class="pair"><figure><div class="frame">%s</div>%s<figcaption>стало</figcaption></figure>%s</div>'
                    '<div class="file">%s</div></div>' % (
                        html.escape(stance_names.get(lp['stance'], lp['stance'])), sec(lp['len']),
                        ', '.join(sec(h) for h in lp['hits']) or '—', video('now', lp['file']), bar(lp['len'], lp['hits']),
                        ('<figure><div class="frame">%s</div>%s<figcaption>было%s</figcaption></figure>' % (
                            video('was', old['file']), bar(old['len'], old['hits']),
                            '' if (abs(old['len'] - lp['len']) < 1 / FPS and len(old['hits']) == len(lp['hits']) and all(
                                abs(x - y) <= 1 / FPS for x, y in zip(old['hits'], lp['hits'])))
                            else ' (длина или попадания другие)')) if have_was else '',
                        html.escape(lp['file'])))
        else:
            s = rec['silent']
            if s['reason'] == 'name':
                parent = next((b for b in attacks if b['key'] == s['part_of']), {'name': s['part_of']})
                cells.append('<div class="cell"><div class="st">без своего движения</div><div class="frame dim">'
                             '<img src="media/now/%s" alt=""></div><div class="note">Своего движения нет. По названию — '
                             'часть приёма «%s».</div></div>' % (s['still'], html.escape(ru.get(parent['name']) or parent['name'])))
            else:
                cells.append('<div class="cell"><div class="note">Своего движения нет; приём выбирает сервер.</div></div>')
        rows.append('<section><h2>%s <small>%s</small></h2><div class="cells">%s</div></section>' % (
            title, html.escape(key), ''.join(cells)))
    refused = man.get('refused') or {}
    head = ('<p>Связка <b>%s</b> · страницы %s · игра %s · петель %d · без своего движения %d · index.json: %s</p>' % (
        html.escape(name), ', '.join(html.escape(p) for p in pages), html.escape(man['game']), len(loops),
        sum(1 for v in hits.values() if 'silent' in v), 'есть' if index else 'нет'))
    if refused:
        head += '<p class="bad">Отказы: %s</p>' % '; '.join('%s — %s' % (html.escape(k), html.escape(v))
                                                         for k, v in refused.items())
    css = ('body{background:#15181c;color:#d8dbe0;font:14px/1.4 "Segoe UI",sans-serif;margin:16px}'
           'h1{font-size:20px}h2{font-size:16px;margin:18px 0 6px}h2 small{color:#7d8590;font-weight:400}'
           '.cells{display:flex;flex-wrap:wrap;gap:14px}.cell{background:#1e2227;padding:8px;border-radius:6px}'
           '.pair{display:flex;gap:8px}figure{margin:0}figcaption{color:#7d8590;font-size:12px}'
           '.frame{width:220px;height:220px;background:radial-gradient(closest-side,rgba(127,178,255,.07),'
           'transparent 80%),#1b1e21}.frame video,.frame img{width:100%;height:100%;object-fit:contain;'
           'object-position:bottom;display:block}.frame.dim img{opacity:.55}'
           '.bar{position:relative;height:6px;background:#3a3f46;margin:4px 0;width:220px}'
           '.bar i{position:absolute;top:-2px;width:3px;height:10px;background:#e0443a;margin-left:-1px}'
           '.st{font-weight:600;margin-bottom:4px}.file{color:#7d8590;font-size:12px}.note{color:#b9bec6;'
           'max-width:220px;font-size:13px}.bad{color:#e0776a}')
    page = ('<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8"><title>Петли ударов: %s</title>'
            '<style>%s</style></head><body><h1>Петли ударов — %s</h1>%s%s</body></html>' % (
                html.escape(name), css, html.escape(name), head, ''.join(rows)))
    dst.mkdir(parents=True, exist_ok=True)
    (dst / 'index.html').write_bytes(page.encode('utf-8'))
    return dst / 'index.html'


# ---------- запуск

def main(argv=None):
    ap = argparse.ArgumentParser(description='Петли ударов боссов из файлов установленной игры')
    ap.add_argument('--bundle', help='связки через запятую (по умолчанию — все, у которых есть правило)')
    ap.add_argument('--set', default=str(SET_ROOT), help='корень наборов (work/bestiary/boss-clips)')
    ap.add_argument('--rules', default=str(RULES), help='папка правил связок (catalog/clips-rules)')
    ap.add_argument('--dat', help='папка таблиц клиента (по умолчанию work/dat/<версия каталога>)')
    ap.add_argument('--calc', help='расчёт сайта (по умолчанию work/site/src/bosses/calc-<версия>.json)')
    ap.add_argument('--game', default=str(game_files.GAME))
    ap.add_argument('--oodle', default=str(game_files.OODLE))
    ap.add_argument('--blender', default=str(boss_pics.BLENDER))
    ap.add_argument('--work', help='рабочая папка (по умолчанию — во временной)')
    ap.add_argument('--keep', action='store_true', help='не удалять рабочую папку')
    ap.add_argument('--dry', action='store_true', help='только сказать, какие петли будут пересняты')
    ap.add_argument('--force', action='store_true', help='переснять все петли')
    ap.add_argument('--bundles-only', action='store_true', help='только bundles.json')
    ap.add_argument('--sheet', help='папка листа на глаз (index.html и media/)')
    ap.add_argument('--was', help='набор «было» для листа — папка с папкой связки внутри (например, образец '
                                  'boss-clips-sample/1.0.0.5); по умолчанию — заменённые ролики этого запуска (was/)')
    args = ap.parse_args(argv)
    files = game_files.Files(args.game, args.oodle)
    game = Game(files, args.dat or boss_pics.dat_dir(), args.calc or boss_pics.calc_path())
    set_root = Path(args.set)
    set_dir = set_root / game.version
    work = (Path(args.work) if args.work else Path(tempfile.mkdtemp(prefix='poe2-boss-clips-'))).resolve()
    work.mkdir(parents=True, exist_ok=True)
    log_f = open(work / 'log.txt', 'a', encoding='utf-8')

    def log(s):
        print(s, flush=True)
        log_f.write(s + '\n')
        log_f.flush()
    t0 = time.time()
    data, no_model = bundles(game, before=pages_before(set_dir))
    shared = sum(1 for v in data['models'].values() if len(v['pages']) > 1)
    log('game %s; index %s; pages %d, bundles %d, shared %d on %d pages; pages without a model %s (%.0f s)' % (
        game.version, files.stamp(), len(data['pages']), len(data['models']), shared,
        sum(len(v['pages']) for v in data['models'].values() if len(v['pages']) > 1), no_model, time.time() - t0))
    if not args.dry:
        set_dir.mkdir(parents=True, exist_ok=True)
        write_json(set_dir / 'bundles.json', data)
    reports = []
    if not args.bundles_only:
        names = [s for s in args.bundle.split(',') if s] if args.bundle else sorted(
            p.stem for p in Path(args.rules).glob('*.json'))
        for name in names:
            if name not in data['models']:
                log('%s: no such bundle in bundles.json' % name)
                reports.append({'bundle': name, 'why': 'нет такой связки'})
                continue
            rep = build(game, name, data['models'], set_root, work, args, Path(args.rules), log)
            reports.append(rep)
            log('%s: rendered %d, kept %d, carried %d, refused %d; index %s' % (
                name, len(rep.get('rendered', [])), len(rep.get('kept', [])), len(rep.get('carried', [])),
                len(rep.get('refused', {})), 'yes' if rep.get('index') else 'no'))
            if args.sheet and not args.dry and (set_dir / name / 'manifest.json').is_file():
                page = sheet(game, name, set_dir, Path(args.sheet), Path(args.was) if args.was else work / 'was',
                             Path(args.rules))
                log('sheet: %s' % page)
    (work / 'report.json').write_text(json.dumps({'game': game.version, 'bundles': reports}, ensure_ascii=False, indent=1,
                                                 default=str), encoding='utf-8')
    log('done in %.0f s; report %s' % (time.time() - t0, work / 'report.json'))
    if not args.keep and not args.work:
        for p in work.iterdir():
            if p.is_dir() and p.name != 'was':
                shutil.rmtree(p, ignore_errors=True)
    return reports


if __name__ == '__main__':
    main()
